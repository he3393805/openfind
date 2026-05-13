# 记忆系统设计

## 数据结构

```python
@dataclass
class MemoryItem:
    id: str                    # 唯一标识
    agent_name: str            # 所属Agent
    content: str               # 记忆内容
    memory_type: MemoryType    # periodic / persistent
    strength: float            # 记忆强度 (0.0 ~ 1.0)
    access_count: int          # 访问次数
    keywords: list[str]        # 关键词标签
    embedding: list[float] | None  # 向量嵌入
    created_at: datetime
    last_accessed_at: datetime
    ttl: timedelta             # 存活时间
```

## SM-2 遗忘曲线算法（Anki 兼容）

记忆系统中的每个条目附带以下 SM-2 元数据：

```python
# MemoryEntry SM-2 扩展字段:
#   - repetition: int           # 连续成功回忆次数
#   - interval: int             # 距下次复习的天数
#   - easiness_factor: float    # 轻松度（默认 2.5，最小 1.3）
#   - next_review: datetime     # 下次复习时间
#   - last_review: datetime     # 上次复习时间
#   - strength: float           # 计算得出的记忆强度 (0.0-1.0)
```

### SM-2 更新算法

```python
def sm2_update(entry, quality: int):
    """
    SM-2 算法核心更新函数
    
    参数:
        entry: 记忆条目（含 repetition, interval, easiness_factor 等字段）
        quality: 回忆质量评分 (0-5)
            5: 完美回忆
            4: 回忆有轻微犹豫
            3: 回忆有困难但正确
            2: 错误回忆——但答案感觉熟悉
            1: 错误回忆——答案陌生
            0: 完全遗忘
    """
    if quality >= 3:
        # 正确回忆
        if entry.repetition == 0:
            entry.interval = 1        # 首次正确 → 1天后复习
        elif entry.repetition == 1:
            entry.interval = 6        # 第二次正确 → 6天后复习
        else:
            entry.interval = round(entry.interval * entry.easiness_factor)
        entry.repetition += 1
    else:
        # 回忆失败 → 重置
        entry.repetition = 0
        entry.interval = 1            # 明天重新复习

    # 更新轻松度
    entry.easiness_factor = max(
        1.3,
        entry.easiness_factor + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
    )

    # 设定下次复习时间
    entry.next_review = datetime.now() + timedelta(days=entry.interval)

    # 计算记忆强度
    entry.strength = min(1.0, entry.repetition / (entry.repetition + 5))
```

### 复习判定

```python
def is_due_for_review(entry) -> bool:
    """判断记忆条目是否到期需要复习"""
    return datetime.now() >= entry.next_review

def should_promote_to_persistent(memory: MemoryItem) -> bool:
    """
    从 periodic 提升到 persistent 的条件：
    - SM-2 repetition >= 3（连续3次成功回忆）
    - strength > 0.6
    - 由 TeachAgent 在 evolution cycle 中确认
    """
    return memory.repetition >= 3 and memory.strength > 0.6

def should_cleanup(memory: MemoryItem) -> bool:
    """清理条件：strength < 0.1 且超过 30 天未访问"""
    days_since = (datetime.now() - memory.last_accessed_at).days
    return memory.strength < 0.1 and days_since > 30
```

## 存储引擎接口

```python
class MemoryStorage(ABC):
    """记忆存储抽象层"""
    
    @abstractmethod
    async def save(self, item: MemoryItem) -> str:
        """保存记忆项"""
        
    @abstractmethod
    async def get(self, id: str) -> MemoryItem | None:
        """根据ID获取"""
        
    @abstractmethod
    async def search_by_keywords(self, keywords: list[str], agent: str | None) -> list[MemoryItem]:
        """按关键词搜索"""
        
    @abstractmethod
    async def search_by_vector(self, query: str, top_k: int) -> list[MemoryItem]:
        """按向量相似度搜索"""
        
    @abstractmethod
    async def delete(self, id: str) -> bool:
        """删除记忆"""
        
    @abstractmethod
    async def cleanup_expired(self) -> int:
        """清理过期记忆"""
```

## 记忆写入权限（Memory Write Permissions）

| 写入操作 | 允许的 Agent | 说明 |
|---|---|---|
| 写入 periodic 记忆 | 任意 Agent | 在自己的命名空间内写入 |
| 写入 persistent 记忆 | 仅 TeachAgent | 持久记忆由 TeachAgent 统一管理 |
| Periodic → Persistent 提升 | 仅 TeachAgent | TeachAgent 在 evolution cycle 中审查 periodic 条目，将高价值条目提升为 persistent |
| 读取任意记忆 | 任意 Agent | 读取权限对所有 Agent 开放 |

## 向量化策略（Vectorization Strategy）

记忆的 embedding 向量化按以下策略执行：

| 模式 | 触发条件 | 说明 |
|---|---|---|
| **批量异步（默认）** | 空闲/低负载时段 | 可配置 cron 表达式，默认 `"*/5 * * * *"` |
| **按需** | Agent 需要即时召回，且新条目未向量化 | 同步执行，完成后立即召回 |
| **实时** | 仅高优先级系统事件 | 如：关键错误、安全告警等 |

配置示例：
```yaml
# config/memory_vectorization.yaml
vectorization:
  default_mode: batch_async
  batch_cron: "*/5 * * * *"      # 每5分钟批量处理一次
  on_demand_threshold: 10         # 新条目超过此数量时触发按需向量化
  realtime_event_types:           # 触发实时向量化的事件类型
    - critical_error
    - security_alert
    - system_crash
```

## 记忆冲突解决（Conflict Resolution）

当新记忆与已有记忆存在矛盾时：

```
检测到矛盾内容
       │
       ▼
1. 同时存储两条记录，各自附置信度分数
       │
       ├─→ 新条目基础置信度 = 0.5
       ├─→ 每次成功召回置信度 +0.1
       └─→ 旧条目置信度按 SM-2 算法衰减
       │
       ▼
2. 查询时按置信度降序返回
       │
       ▼
3. TeachAgent 在 evolution cycle 中审查冲突
       │
       ├─→ 合并：两条记忆合并为一条综合记录
       ├─→ 保留：两条均保留，分别标记适用场景
       └─→ 废弃：置信度过低的条目标记为 deprecated
```

## 冷启动策略（Cold Start Strategy）

首次运行时记忆为空，按以下步骤初始化：

```
1. TeachAgent 加载 5-10 条系统策划的种子记忆
   └─ 来源: config/seed_memories.yaml
   └─ 内容: 通用最佳实践（领域无关）
       │
       ▼
2. 种子记忆注入到各 Agent 的 memory 中
       │
       ▼
3. 系统开始处理任务
       │
       ▼
4. 首个 difficult 任务完成后
   └─ TeachAgent 审查该任务的经验
   └─ 将真实经验提升为 persistent 记忆
   └─ 逐步淘汰种子记忆
```

种子记忆配置示例：
```yaml
# config/seed_memories.yaml
seed_memories:
  - content: "任务分解应遵循单一职责原则"
    agent: "adagent"
    strength: 0.6
  - content: "验收标准必须可量化、可测试"
    agent: "legagent"
    strength: 0.6
  - content: "所有工具调用参数在调用前必须验证"
    agent: "all"
    strength: 0.5
```

## 上下文压缩策略

当需要将记忆注入Agent prompt时，按以下优先级压缩：

1. **高优先级**: 持久记忆 + 最近1小时内访问的周期记忆
2. **中优先级**: 过去24小时内访问的周期记忆
3. **低优先级**: 其他周期记忆（仅在上下文有余量时注入）

注入格式：
```
[记忆上下文 - 来自 {agent_name}]
- {记忆内容摘要} (强度: {strength}, 最近使用: {last_accessed})
- ...
```
