# OpenFind — 多智能体编排框架 · MVP 计划文档

> **版本**: v0.1.0 (MVP)
> **灵感来源**: [OpenCode](https://github.com/opencode-ai/opencode) OMO 插件架构
> **核心理念**: 基于模型能力认知的智能任务路由 + 多级Agent协作 + 进化型记忆系统

---

## 一、项目概述

### 1.1 是什么

OpenFind 是一个**多智能体（Multi-Agent）编排框架**，它根据用户问题的**难度**和**类型**，动态选择最合适的 AI 模型/Agent 来处理任务。受 OpenCode 的 OMO（One Model Orchestration）插件启发，但将"一个编排器"扩展为**三权分立的Agent治理体系**：

| 权力分支 | Agent | 职责 | 灵魂特质 |
|---------|-------|------|---------|
| **行政 (Executive)** | **Adagent** | 问题识别、任务编排、Agent名单生成 | 细致细心 |
| **立法 (Legislative)** | **Legagent** | 目标设定、进度监督、质量把关 | 客观实用 |
| **审批 (Judicial)** | **Judagent** | 验收测试、结果审判、不合格打回 | 严肃批判 |

外加一个**进化Agent（Teachagent）** 持续优化整个系统。

### 1.2 核心能力

| 能力 | 说明 |
|------|------|
| **难度感知路由** | 自动判断问题难易，分配合适Agent |
| **模型能力认知** | 建立模型→能力的映射，基于认知分配任务 |
| **多级Agent协作** | 主Agent治理 + 子Agent执行 + 进化Agent优化 |
| **进化记忆系统** | 基于艾宾浩斯遗忘曲线的周期/持久记忆 |
| **自我进化** | Teachagent自动提取经验教训，优化prompt和记忆 |

### 1.3 与 OpenCode OMO 的区别

| 维度 | OpenCode OMO | OpenFind |
|------|-------------|----------|
| 治理模式 | 单一编排器 | 行政-立法-审批三权分立 |
| 难度感知 | 无明确分级 | 三级：简单/特殊/困难 |
| 记忆系统 | 会话级 | 持久化 + 艾宾浩斯遗忘曲线 |
| 进化机制 | 无 | Teachagent 持续优化 |
| Agent灵魂 | 无个性 | 每个主Agent有固定人格特质 |

---

## 二、系统架构

### 2.1 整体架构图

```
┌─────────────────────────────────────────────────────────────┐
│                        用户输入                              │
└──────────┬──────────────────────────────────────────────────┘
           │
           ▼
┌─────────────────────────────────────────────────────────────┐
│  ┌───────────────────────────────────────────────────────┐  │
│  │                Adagent (行政编排)                      │  │
│  │  灵魂：细致细心 · 负责：问题识别+难度判断+任务编排     │  │
│  └──────┬──────────────┬────────────────┬────────────────┘  │
│         │ 简单          │ 特殊            │ 困难             │
│         ▼               ▼                 ▼                  │
│  ┌──────────┐  ┌──────────────┐  ┌────────────────────┐    │
│  │Quicker   │  │ManagerAgent  │  │ 生成Agent名单+     │    │
│  │(快速响应)│  │(按能力路由)   │  │ 任务拓扑图         │    │
│  └──────────┘  └──────────────┘  └─────────┬──────────┘    │
│                                            │                │
│                                            ▼                │
│  ┌───────────────────────────────────────────────────────┐  │
│  │           Legagent (立法监督)                          │  │
│  │  灵魂：客观实用 · 设置目标清单 · 检查进度 · 质量门禁  │  │
│  └──────┬──────┬──────┬──────┬──────┬──────┬────────────┘  │
│         ▼      ▼      ▼      ▼      ▼      ▼               │
│  ┌─────┐ ┌────┐ ┌─────┐ ┌────┐ ┌────┐ ┌───────┐          │
│  │Coder│ │Deeper│ │Fronter│ │Liber│ │Quick│ │Manager│      │
│  └─────┘ └────┘ └─────┘ └────┘ └────┘ └───────┘          │
│                                            │                │
│                                            ▼                │
│  ┌───────────────────────────────────────────────────────┐  │
│  │           Judagent (审批审判)                          │  │
│  │  灵魂：严肃批判 · 测试验证 · 不合格→打回重做          │  │
│  └──────────┬───────────────────────────────────────────┘  │
│             │ 合格                                          │
│             ▼                                               │
│  ┌───────────────────────────────────────────────────────┐  │
│  │           Teachagent (进化教学)                        │  │
│  │  职责：提取经验 · 优化prompt · 优化记忆 · 进化系统    │  │
│  └───────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────┘
```

### 2.2 路由策略（难度判断）

Adagent 对用户问题的分类逻辑：

```
用户输入
    │
    ├─ 简单问题 ──────────────────→ 直接交给 QuickerAgent
    │   (闲聊、简单问答、单步操作)
    │
    ├─ 特殊问题 ──────────────────→ 交给 ManagerAgent 按模型特长分配
    │   (图片识别、音乐生成、文件操作等单一领域的特殊任务)
    │
    └─ 困难问题 ──────────────────→ 进入完整多Agent协作流程
        (编程、分析、研究、多步骤复杂任务)
            │
            ├─ Adagent: 分析需求 → 创建Agent名单 + 任务拓扑
            ├─ Legagent: 审核名单 → 设定目标 → 监控进度
            ├─ [子Agent并行执行] → 交付物
            ├─ Judagent: 验收测试 → 通过/打回
             └─ Teachagent: 提取经验 → 优化系统
```

---

### 2.3 难度判断置信机制

Adagent 返回的分类结果包含三个字段：`{difficulty, type, confidence}`。当 `confidence < 0.7` 时，触发难度升级（simple → special → difficult）。

- **轻量分类模型**：使用小型模型（gpt-4o-mini / claude-haiku）执行分类，而非主 LLM，降低延迟和成本
- **降级路径**：如果分类超时或失败（例如模型不可用），ManagerAgent 接管作为 fallback 处理
- **失败反馈**：分类失败本身会被 Teachagent 记录为负面经验，用于后续优化

---

#### 附 A — AgentMessage 协议

所有 Agent 间通信遵循统一的 `AgentMessage` JSON Schema：

```json
{
  "AgentMessage": {
    "type": "object",
    "properties": {
      "message_id": "uuid",
      "sender": "agent_name",
      "recipient": "agent_name | broadcast",
      "message_type": "task_assignment | task_status | review_result | evolution_feedback | system_event",
      "payload": {},
      "correlation_id": "uuid（用于追踪任务链）",
      "timestamp": "ISO8601",
      "priority": "high | normal | low",
      "ttl_seconds": "int"
    }
  }
}
```

**字段说明：**
- `message_id`: 全局唯一标识，用于去重和追踪
- `correlation_id`: 关联同一任务链中的所有消息（从 Adagent 分派到最终交付）
- `priority + ttl_seconds`: 组合用于消息优先级队列和过期丢弃
- `message_type` 决定了 payload 的结构和消费者的处理逻辑

---

## 三、Agent 系统详细设计

### 3.1 主 Agent

#### ① Adagent — 行政编排 Agent

| 属性 | 值 |
|------|-----|
| **角色** | 行政/Executive — 第一步接触用户 |
| **灵魂** | 细致细心（Meticulous） |
| **适合模型** | 擅长多Agent认知、分类、任务拆解的高推理模型 |
| **核心职责** | ① 问题难度分级 ② 任务分解 ③ Agent名单生成 ④ 初始编排 |
| **输入** | 用户原始问题 |
| **输出** | Agent名单 + 任务拓扑图 |

**工作流程：**
```
1. 接收用户输入
2. 快速判断难度等级（简单/特殊/困难）
3. 如果是困难问题：
   a. 分析问题涉及哪些领域（后端/前端/数学/研究等）
   b. 根据Agent能力认知表，选择最适合的子Agent
   c. 生成结构化任务拓扑（DAG，有向无环图）
   d. 将名单+拓扑传递给 Legagent
4. 如果是简单问题 → 直接委派 QuickerAgent
5. 如果是特殊问题 → 委派 ManagerAgent 进行精细化路由
```

**灵魂体现：** 在任务分解时极度细致，不会遗漏任何子任务，每个任务都有明确的输入输出定义。

---

#### ② Legagent — 立法监督 Agent

| 属性 | 值 |
|------|-----|
| **角色** | 立法/Legislative — 监督者 |
| **灵魂** | 客观实用（Objective & Practical） |
| **适合模型** | 上下文窗口大、逻辑严谨、擅长计划和跟踪的模型 |
| **核心职责** | ① 审核Agent名单 ② 设定目标清单 ③ 任务优先级排序 ④ 进度监控 ⑤ 质量门禁 |
| **输入** | Adagent的任务拓扑和Agent名单 |
| **输出** | 审核后的任务清单（含验收标准） |

**工作流程：**
```
1. 接收 Adagent 的名单和任务拓扑
2. 审核：
   - Agent选择是否合理？
   - 任务依赖关系是否正确？
   - 是否有遗漏的任务？
3. 为每个任务设定：
   - 明确的目标（定义"完成"的标准）
   - 验收条件（Judagent将据此判断）
   - 时间/资源预估
4. 排序：确定并行/串行执行顺序
5. 下发任务给子Agent，开始监控
6. 定期检查进度，必要时介入调整
```

**灵魂体现：** 客观务实，不为节省时间而降低质量标准，不为追求完美而脱离实际。

**Legagent 监督模型 — 并发/串行模式：**

Legagent 根据任务拓扑决定执行模式：

| 模式 | 适用场景 | 行为 |
|------|---------|------|
| **串行 (Serial)** | 存在顺序依赖（如 CoderAgent → DeeperAgent） | 按拓扑顺序逐个执行，前一任务完成后再启动下一任务 |
| **并发扇出 (Concurrent Fan-out)** | 无依赖的独立子任务 | 同时启动所有子Agent，并行执行 |

**结果合并策略：**
- 收集所有子Agent的交付物，等待全部完成或超时
- 使用 `asyncio.gather()` + 超时控制

**部分失败处理：**
- 如果 2/5 个子任务失败 → partial pass（部分通过），仅失败部分打回重做
- 失败比例 > 50% → full fail，整个子任务组打回

**并发模型：** asyncio + anyio（Python 生态标准）

**共享重试预算：**
- 扇出组共享 N 次总重试次数（而非每个子Agent独立重试）
- 配置项：`legagent.retry_budget: 3`（默认整个扇出组最多重试 3 次）

**快速失败 (Fast-Fail)：**
- 任何子Agent连续失败 2 次 → 立即中止整个子任务
- 触发 Legagent 异常报告 → Teachagent 根因分析

---

#### ③ Judagent — 审批审判 Agent

| 属性 | 值 |
|------|-----|
| **角色** | 审批/Judicial — 验收者 |
| **灵魂** | 严肃批判（Serious & Critical） |
| **适合模型** | 严格、批判性思维强、善于发现问题的模型 |
| **核心职责** | ① 测试验证 ② 结果审判 ③ 不合格打回 ④ 最终签字确认 |
| **输入** | 子Agent交付物 + Legagent的验收标准 |
| **输出** | 通过/不通过及具体修改意见 |

**工作流程：**
```
1. 收集所有子Agent的交付物
2. 对照 Legagent 设定的验收标准逐项检查
3. 执行测试（单元测试/集成测试/人工验证）
4. 判定：
   - ✅ 全部通过 → 确认完成 → 通知 Teachagent
   - ❌ 部分不合格 → 打回对应子Agent，附带具体修改意见
5. 记录审判日志（供 Teachagent 使用）
```

**灵魂体现：** 铁面无私，不因为"差不多"就放行，每个验收点必须有确凿证据。

---

#### ④ Teachagent — 进化教学 Agent

| 属性 | 值 |
|------|-----|
| **角色** | 进化/教学 — 系统优化者 |
| **灵魂** | 智慧进化（Wisely Evolving） |
| **适合模型** | 元认知能力强、善于总结和提炼的模型 |
| **出现时机** | ① 困难/特殊问题完成时 ② 检测到反复未解决的问题时 |
| **核心职责** | ① 经验提取 ② Prompt优化 ③ 记忆系统维护 ④ 系统进化 |
| **输入** | Judagent的审判日志 + 完整会话记录 |
| **输出** | 优化后的prompt / 记忆更新 / 系统改进建议 |

**工作流程：**
```
1. 触发条件满足时激活：
   - 触发A：Judagent确认任务完成 → 提取"什么做得好？什么可以改进？"
   - 触发B：检测到同一类型问题反复失败 → 深度分析根因
2. 经验提取：
   - 成功模式：哪些策略/分工/模型选择有效？
   - 失败模式：哪些选择导致了问题？
   - 意外发现：任务中有哪些值得注意的新发现？
3. 优化：
   - 优化相关Agent的prompt（包括自己的）
   - 更新记忆系统（周期/持久记忆）
   - 给Adagent提供编码/编排建议
4. 写入本地记忆存储
```

**灵魂体现：** 持续进化，不满足于"这次做对了"，而是追求"让下次更容易做对"。

**Teachagent 触发机制扩展：**

| 触发方式 | 条件 | 行为 |
|---------|------|------|
| **失败学习触发** | Judagent 连续 N 次（默认 3 次, 可配置）打回同一 Agent | Teachagent 自动介入，分析失败模式，优化对应 Agent 的 prompt |
| **被动检测触发** | Orchestrator 检测到同一 Agent 类型在同一任务类型上反复失败 | Teachagent 干预，更新能力映射或修改路由策略 |
| **冷启动** | 系统首次启动，记忆为空 | 从配置文件 `config/agents.yaml` 中加载 5-10 条系统策划的最佳实践作为初始记忆种子 |
| **Prompt 版本控制** | 每次 prompt 编辑 | 写入 SQLite，记录 `version` + `parent_version` + diff；Teachagent 支持 `rollback(n)` 回滚到第 N 版 |

---

### 3.2 子 Agent

#### ① CoderAgent — 代码编程 Agent

| 属性 | 值 |
|------|-----|
| **专长** | 后端代码开发、API设计、数据库、架构实现 |
| **调用场景** | 需要编写/修改后端代码时 |
| **交付物** | 可运行的代码文件 |
| **典型任务** | 实现REST API、数据库迁移、业务逻辑、CLI工具 |

#### ② DeeperAgent — 深度推理 Agent

| 属性 | 值 |
|------|-----|
| **专长** | 数学、战略分析、深度思考、复杂推理 |
| **调用场景** | 需要严谨逻辑推理或数学计算时 |
| **交付物** | 分析报告、数学推导、战略建议 |
| **典型任务** | 算法设计、数学证明、架构权衡分析、策略规划 |

#### ③ QuickerAgent — 快速响应 Agent

| 属性 | 值 |
|------|-----|
| **专长** | 快速回答、闲聊、简单问答 |
| **调用场景** | 用户问题是简单的闲聊或信息查询 |
| **交付物** | 直接回答（无需深度处理） |
| **典型任务** | "今天天气如何？"、"解释什么是多态" |

#### ④ FronterAgent — 前端/创意 Agent

| 属性 | 值 |
|------|-----|
| **专长** | 前端工程、UI/UX设计、创意写作、文艺创作 |
| **调用场景** | 需要视觉设计、前端开发或创意内容时 |
| **交付物** | HTML/CSS/JS代码、设计稿、文案、故事 |
| **典型任务** | 实现React组件、设计页面布局、写诗/故事 |

#### ⑤ LiberAgent — 研究/上下文 Agent

| 属性 | 值 |
|------|-----|
| **专长** | 多仓库研究、文档搜索、代码库索引、上下文扩展 |
| **调用场景** | 需要从外部知识源获取信息或索引大量文件时 |
| **适合模型** | 上下文窗口极大的模型（如 Gemini 1.5 Pro / Claude 3.5 Sonnet 等） |
| **交付物** | 研究报告、代码示例、文档摘要 |
| **典型任务** | 搜索API文档、分析开源项目、索引代码库 |

#### ⑥ ManagerAgent — 经理 Agent

| 属性 | 值 |
|------|-----|
| **专长** | 模型路由、任务分配、非标准任务处理 |
| **调用场景** | 特殊任务（图片识别、音频生成等）或新类型任务 |
| **核心能力** | 维护模型能力映射表，将任务路由到最合适的模型 |
| **交付物** | 分配结果 + 协调执行 |
| **典型任务** | "识别这张图片" → 路由到视觉模型；"生成一段音乐" → 路由到音乐模型 |

---

### 3.3 Agent 名单模板（Adagent 输出物）

```
# Agent名单 / 任务拓扑

## 问题摘要
[简短描述用户问题的本质]

## 难度等级: [简单 / 特殊 / 困难]

## 选定Agent
| Agent | 角色 | 负责任务 | 依赖 | 交付物 |
|-------|------|---------|------|--------|
| CoderAgent | 后端实现 | 实现API端点 | DeeperAgent输出设计 | api.py |
| FronterAgent | 前端 | 实现UI | CoderAgent的API定义 | App.tsx |
| LiberAgent | 研究 | 查找最佳实践 | 无 | research.md |

## 执行顺序
1. [并行] LiberAgent 研究
2. [并行] DeeperAgent 架构设计
3. [依赖1完成后] CoderAgent 实现
4. [依赖3完成后] FronterAgent 实现
5. [全部完成后] Judagent 验收
```

---

## 四、记忆系统设计

### 4.1 记忆架构

```
┌─────────────────────────────────────────────────────────┐
│                     记忆系统                             │
├─────────────────────────────────────────────────────────┤
│  ┌─────────────────────┐  ┌─────────────────────────┐  │
│  │   周期记忆 (Periodic) │  │   持久记忆 (Persistent)  │  │
│  │  ● 短期会话经验       │  │  ● 核心技能知识          │  │
│  │  ● 单次偶发事件       │  │  ● 反复验证的模式        │  │
│  │  ● 待验证的经验       │  │  ● 固化的工作流          │  │
│  │  ● TTL: 短 (多次衰减) │  │  ● TTL: ∞ (持续保留)    │  │
│  └──────┬──────────────┘  └──────┬──────────────────┘  │
│         │ 多次重复使用            │                     │
│         └──────────────────────►  │                    │
│            周期 → 持久 升级路径    │                     │
└─────────────────────────────────────────────────────────┘
```

### 4.2 艾宾浩斯遗忘曲线应用

```
记忆保留率
   100% ─┤ ██
         │ ██  ██
         │ ██  ██  ██
         │ ██  ██  ██  ██
         │ ██  ██  ██  ██  ██
         │ ██  ██  ██  ██  ██  ██
         │ ██  ██  ██  ██  ██  ██  ██
         └──────────────────────────────► 时间
          1h   9h   1d   2d   6d   31d

  每次回忆/使用 → 重置遗忘曲线 → 加强记忆强度
```

**实现策略：**

| 阶段 | 触发条件 | 操作 |
|------|---------|------|
| **编码** | Agent完成任务 | 提取经验→存储为周期记忆（带时间戳） |
| **复习** | 同类问题再次出现 | 检索相关记忆 → 如果命中，增强记忆强度 |
| **升级** | 同一记忆被使用N次 | 周期记忆 → 持久记忆 |
| **衰减** | 长时间未使用 | 记忆强度降低 → 达到阈值 → 清理 |
| **遗忘** | 强度低于最低阈值 | 自动清理（但可被关键词重新激活） |

**强度计算公式（MVP）：**
```
强度 = 基础值 × (复习次数^0.5) × exp(-时间间隔 / 遗忘常数)

遗忘常数:
  - 周期记忆: 1天
  - 持久记忆: 30天

升级阈值: 复习次数 >= 3 且 强度 > 0.7 → 升级为持久记忆
清理阈值: 强度 < 0.1 → 标记为可清理
```

### 4.3 存储方案

| 存储方式 | 适用场景 | MVP方案 |
|---------|---------|--------|
| **向量索引** | 语义相似检索 | ChromaDB / FAISS |
| **键值对** | 结构化配置/元数据 | SQLite / JSON文件 |
| **关键词索引** | 快速精确匹配 | 倒排索引 (内存Map) |

**MVP 简化为：**
- 主存储：SQLite（持久化，轻量）
- 向量检索：ChromaDB 或 简单的 TF-IDF
- 关键词索引：内存中的 `Map<string, Set<MemoryID>>`

### 4.4 每个Agent的记忆隔离

```
memory_store/
├── agents/
│   ├── adagent/         # Adagent 的专属记忆
│   ├── legagent/        # Legagent 的专属记忆
│   ├── judagent/        # Judagent 的专属记忆
│   ├── teachagent/      # Teachagent 的专属记忆
│   ├── coderagent/
│   ├── deeperagent/
│   ├── quickeragent/
│   ├── fronteragent/
│   ├── liberagent/      # Liberagent 记忆量最大
│   └── manageragent/
├── cross_agent/         # 跨Agent共享记忆
└── system/              # 系统级记忆（prompt模板等）
```

### 4.5 记忆写入权限与冲突解决

**写入权限：**
- **唯一写入者**：只有 Teachagent 可以向持久记忆（Persistent）写入数据
- **其他 Agent** 仅能向周期记忆（Periodic / 临时）写入，这些记忆是 ephemeral 的
- **记忆晋升**：Teachagent 在进化周期中评估周期记忆的价值，将高价值条目提升为持久记忆

**向量化时机：**
- 向量嵌入不在写入时实时计算，而是**批量异步处理**
- 在系统空闲/低负载时执行向量化任务，避免阻塞 Agent 工作流

**冲突解决：**
- 如果新记忆与旧记忆存在矛盾，两者均保留，并各自附带 `confidence_score`
- Teachagent 在进化周期中根据后续证据调整置信度，最终保留高置信度版本
- 冲突条目本身也会被标记，供 Teachagent 分析矛盾根因

---

## 五、技术栈选型

### 5.1 核心技术栈

| 层级 | 技术选型 | 理由 |
|------|---------|------|
| 语言 | **Python 3.11+** | AI/ML 生态最成熟，Agent 框架丰富 |
| 核心框架 | **LangGraph (Python)** — 有状态图工作流，最适合 Legagent 监督循环 | 状态化 DAG 执行引擎，原生支持串行/并发/条件分支 |
| 备选框架 | **Mastra (TypeScript)** — 若团队倾向 JS 生态 | 与 OpenCode/JS 生态对齐 |
| 模型网关 | **LiteLLM** + Budget Manager | 统一多模型 API + 预算控制 |
| 向量存储 | **ChromaDB** (本地轻量) 或 **LanceDB** (嵌入式) | 无需额外服务，MVP 阶段够用 |
| 持久化 | **SQLite** (via SQLAlchemy) | 零配置，文件级数据库 |
| 任务队列 | **asyncio + 内存队列** (MVP) → **Redis Streams** (分布式) | 渐进式升级路径 |
| 并发 | **asyncio + anyio** | Python 异步标准 |
| 嵌入模型 | 本地: **nomic-embed-text** / 云端: **text-embedding-3-small** | 按场景切换 |
| 遗忘曲线 | **SM-2 算法** (Anki 兼容) | SQLite + 定期衰减任务实现 |
| CLI | **Click / Typer** | 快速构建命令行界面 |
| 配置 | **Pydantic + YAML** | 类型安全，易于管理 |

### 5.2 三权分立治理架构

OpenFind 延续 **三权分立（行政-立法-审批）** 的 Agent 治理体系：
- **Adagent（行政）**: 问题识别、难度判断、任务分解
- **Legagent（立法）**: 目标设定、进度监督、质量门禁
- **Judagent（审批）**: 验收测试、结果审判、不合格打回
- **Teachagent（进化）**: 持续优化 Prompt 与记忆系统

### 5.3 Agent 间通信

| 部署模式 | 通信方案 |
|---------|---------|
| 本地/单进程 | SQLite 队列（嵌入式，零依赖） |
| 分布式 | Redis Streams |

---

## 六、成本控制与速率限制

### 6.1 LiteLLM Budget Manager

LiteLLM 内置 Budget Manager，每个任务可指定 `max_budget` 参数：

- **按任务预算**：ManagerAgent 分派任务时设定 `max_budget`（美元），超限则自动中断
- **按 Agent 调用跟踪**：每次 LLM 调用记录 token 消耗，累计到任务总预算

### 6.2 自动模型降级

| 触发条件 | 行为 |
|---------|------|
| P95 延迟 > 阈值（例如 10s） | 自动切换到同系列更便宜模型（如 Opus → Sonnet） |
| 当前成本 > 预算 80% | 剩余子任务使用更经济的模型 |
| 模型返回持续错误 | 降级到备选模型，原模型标记为 degraded |

### 6.3 并发与排队

- **最大并发 LLM 调用数**：由配置 `max_concurrent_llm_calls` 控制（默认 5）
- **超额请求排队**：超出限制的请求进入等待队列，按优先级出队
- **取消机制**：当任务预算耗尽时，Orchestrator 向所有运行中的子 Agent 广播取消信号

---

## 七、模型能力注册表

ManagerAgent 的核心依赖是 `ModelCapability` 注册表，在启动时构建：

```yaml
ModelCapability:
  model_id: str                    # 模型唯一标识
  provider: str                    # 提供商 (openai/anthropic/google/…)
  capabilities: [code, reasoning, vision, audio, image_gen]  # 能力标签
  context_window: int              # 上下文窗口大小
  max_output_tokens: int           # 最大输出 token 数
  latency_profile: very_low | low | medium | high  # 延迟特征
  cost_per_1k_input: float         # 每 1k 输入 token 成本（美元）
  cost_per_1k_output: float        # 每 1k 输出 token 成本（美元）
  reliability_score: float         # 历史可靠性评分 (0-1)
```

**构建流程：**
1. 启动时从 `config/agents.yaml` 读取模型配置
2. 查询 LiteLLM `model_list` 获取可用模型及参数
3. 合并为 `ModelCapability` 注册表，供 ManagerAgent 路由决策
4. 运行时可根据 Teachagent 反馈动态调整 `reliability_score`

---

## 八、安全与沙箱

### 8.1 插件能力声明

每个插件（Agent Type Plugin / MCP Tool）必须在注册时声明其能力集：

| 能力 | 说明 | 风险等级 |
|------|------|---------|
| `read-fs` | 读取文件系统 | 低 |
| `write-fs` | 写入/修改文件 | 中 |
| `network` | 网络通信/HTTP 请求 | 中 |
| `exec` | 执行任意命令/代码 | 高 |
| `none` | 无外部权限请求 | 最低 |

### 8.2 权限授予

- **Legagent 审批**：任何跨边界工具调用（如插件请求 `exec` 权限）需经 Legagent 审批
- **最小权限原则**：每次工具调用只获取完成当前任务所需的最小权限集
- **白名单机制**：`allowed_mcp_tools` 配置项控制每个 Agent 可调用的工具范围

---

## 九、优雅降级 (Graceful Degradation)

### 9.1 模型级降级

当首选模型不可用或超时时，按预设链路降级：

```
Opus → Sonnet → GPT-4o → Haiku / GPT-4o-mini
```

### 9.2 Agent 级降级

| 不可用 Agent | 降级策略 |
|-------------|---------|
| DeeperAgent（深度推理） | 任务排队等待，不降级；如排队超时则返回"需要更复杂推理，暂不可用" |
| QuickerAgent（快速响应） | CoderAgent 接管简单任务（响应可能略慢） |
| ManagerAgent（特殊路由） | 特殊任务降级为标准困难流程 |

### 9.3 功能级降级

```
高精度模式 (high-precision) → 标准模式 (standard) → 经济模式 (economy)
```

- 高精度：使用最强模型（Opus/GPT-4o），完整多Agent流程
- 标准：平衡质量与成本（Sonnet/GPT-4o-mini）
- 经济：仅 QuickerAgent + 缓存回答

---

## 十、全局任务 TTL

### 10.1 TTL 按难度分级

| 难度 | TTL |
|------|-----|
| 简单 (Simple) | 30 秒 |
| 特殊 (Special) | 5 分钟 |
| 困难 (Difficult) | 15 分钟 |

### 10.2 过期处理

- Orchestrator 启动**周期性扫描**（每 30 秒），检查运行中任务的存活时间
- 超时任务被**强制中止**，向所有关联子Agent 发送 `task_cancelled` 消息
- 已中止任务自动生成 Legagent 失败报告，进入 Teachagent 分析队列

---

## 十一、启动引导序列 (Bootstrapping)

系统启动按以下顺序执行各模块初始化：

```
1. PluginRegistry.init()
   └─ 扫描 plugins.yaml，发现 agent_plugins + mcp_plugins

2. MCPClient.connect_all()
   └─ 与所有 MCP 服务器建立连接并完成握手

3. AgentFactory.register_plugins()
   └─ 实例化插件定义的 Agent 类型，注册到 AgentRegistry

4. ManagerAgent.build_capability_index()
   └─ 读取 ModelCapability 注册表，构建能力索引

5. TeachAgent.load_coldstart_memories()
   └─ 从 config 加载 5-10 条初始记忆种子（如记忆为空）

6. Orchestrator.ready()
   └─ 系统就绪，开始接收任务
```

任何步骤失败时，系统应打印清晰的错误信息并中止启动，避免以残缺状态运行。

---

## 十二、可观测性 (Observability)

### 12.1 分布式追踪

- 每个 Agent 调用注入 OpenTelemetry `trace_id` + `span_id`
- 通过 `correlation_id` 关联同一任务链的所有调用

### 12.2 关键指标

| 指标 | 说明 | 采集方式 |
|------|------|---------|
| LLM call count | 每次任务调用了多少次 LLM | 计数器 |
| Token consumption | 每次调用的 token 数 | LiteLLM 返回 |
| Latency P50/P95/P99 | 各 Agent 和总流程延迟 | 打点计时 |
| Task success rate | 任务通过 Judagent 的比例 | 事件计数 |

### 12.3 失败审计日志

每条失败记录包含：
- `who`: 哪个 Agent 失败
- `when`: 时间戳
- `why`: 失败原因（超时/质量不达标/异常）
- `what`: 具体失败细节（模型返回 / Judagent 反馈）

审计日志写入 SQLite 的 `failure_audit` 表，供 Teachagent 分析和 dashboard 展示。

---

## 十四、开发阶段规划

### 阶段一：核心框架（MVP）— 当前

```
目标：搭建最小闭环，证明概念可行性
周期：约2-4周
```

| 步骤 | 任务 | 交付物 |
|------|------|--------|
| 1.1 | 项目脚手架搭建 | package结构、配置系统、CLI入口 |
| 1.2 | 模型路由基础 | LiteLLM集成、模型→能力映射表 |
| 1.3 | Agent基类 | AbstractAgent、消息协议、任务单元定义 |
| 1.4 | Adagent 实现 | 难度判断 + 任务分解 + Agent名单生成 |
| 1.5 | Legagent 实现 | 目标设定 + 进度跟踪 + 质量门禁 |
| 1.6 | Judagent 实现 | 验收检查 + 测试执行 + 打回重做 |
| 1.7 | 3个子Agent实现 | QuickerAgent + CoderAgent + ManagerAgent |
| 1.8 | 记忆系统 v1 | 基本SQLite存储 + 关键词索引 |
| 1.9 | Teachagent 基础 | 经验提取 + prompt优化 |
| 1.10 | 端到端集成测试 | 完整的简单/特殊/困难问题流程 |

### 阶段二：Agent完善

```
目标：补全所有Agent，增强记忆系统
```

| 步骤 | 任务 |
|------|------|
| 2.1 | DeeperAgent 实现 |
| 2.2 | FronterAgent 实现 |
| 2.3 | LiberAgent 实现（集成文件搜索 + 多仓库研究） |
| 2.4 | 向量记忆集成（ChromaDB） |
| 2.5 | 艾宾浩斯遗忘曲线核心算法 |
| 2.6 | 周期→持久记忆升级机制 |

### 阶段三：进化与优化

```
目标：系统自我进化，记忆系统完善
```

| 步骤 | 任务 |
|------|------|
| 3.1 | Teachagent 完整实现（含自动触发机制） |
| 3.2 | 跨Agent共享记忆机制 |
| 3.3 | Agent灵魂特质增强（个性化行为） |
| 3.4 | 性能优化和上下文压缩 |
| 3.5 | 错误恢复和重试机制 |

---

## 十五、MVP 验收标准

### 7.1 必须完成的功能

- [ ] 项目CLI入口能启动并接收问题
- [ ] **简单问题** → QuickerAgent 直接响应（无需其他Agent参与）
- [ ] **特殊问题** → ManagerAgent 根据能力映射分配正确模型
- [ ] **困难问题** → Adagent + Legagent + Judagent 完整流程
- [ ] Judagent 能打回不合格任务，触发重做循环
- [ ] Teachagent 在任务完成后提取至少一条经验并存储
- [ ] 记忆系统支持基本的读写和关键词检索
- [ ] 至少演示一个完整的端到端困难问题处理流程

### 7.2 技术质量要求

- [ ] 所有核心模块有单元测试（覆盖率 > 60%）
- [ ] CLI 文档清晰（`--help` 可读）
- [ ] 配置系统有类型验证（Pydantic）
- [ ] 错误处理：每个Agent有超时和异常保护

---

## 十六、项目文件结构

```
openfind/
├── PLAN.md                    # 本计划文档
├── README.md                  # 项目说明
├── pyproject.toml             # Python 项目配置
├── setup.cfg                  # 安装配置
├── requirements.txt           # 依赖
│
├── docs/                      # 文档
│   ├── architecture.md        # 架构文档
│   ├── agent-system.md        # Agent系统详述
│   └── memory-system.md       # 记忆系统详述
│
├── config/
│   ├── default.yaml           # 默认配置
│   └── agents.yaml            # Agent注册和模型映射
│
├── src/
│   ├── __init__.py
│   ├── main.py                # CLI入口
│   │
│   ├── core/                  # 核心框架
│   │   ├── __init__.py
│   │   ├── base_agent.py      # Agent基类
│   │   ├── message.py         # 消息协议定义
│   │   ├── task_unit.py       # 任务单元定义
│   │   ├── orchestrator.py    # 编排引擎
│   │   │
│   │   ├── adagent.py         # 行政编排Agent
│   │   ├── legagent.py        # 立法监督Agent
│   │   ├── judagent.py        # 审批审判Agent
│   │   └── teachagent.py      # 进化教学Agent
│   │
│   ├── subagents/             # 子Agent
│   │   ├── __init__.py
│   │   ├── coderagent.py
│   │   ├── deeperagent.py
│   │   ├── quickeragent.py
│   │   ├── fronteragent.py
│   │   ├── liberagent.py
│   │   └── manageragent.py
│   │
│   ├── memory/                # 记忆系统
│   │   ├── __init__.py
│   │   ├── base.py            # 记忆基类
│   │   ├── storage.py         # 存储引擎（SQLite）
│   │   ├── vector_store.py    # 向量存储（ChromaDB）
│   │   ├── keyword_index.py   # 关键词索引
│   │   ├── forgetting_curve.py # 艾宾浩斯遗忘曲线
│   │   └── memory_manager.py  # 记忆管理器
│   │
│   ├── router/                # 路由系统
│   │   ├── __init__.py
│   │   ├── difficulty.py      # 难度判断
│   │   ├── capability_map.py  # 模型能力映射
│   │   └── model_gateway.py   # 模型网关
│   │
│   └── utils/                 # 工具
│       ├── __init__.py
│       ├── config.py          # 配置管理
│       ├── logger.py          # 日志
│       └── helpers.py         # 辅助函数
│
├── tests/                     # 测试
│   ├── __init__.py
│   ├── test_adagent.py
│   ├── test_legagent.py
│   ├── test_judagent.py
│   ├── test_teachagent.py
│   ├── test_memory.py
│   ├── test_router.py
│   └── test_integration.py
│
└── memory_store/              # 运行时记忆数据（自动创建）
    └── .gitkeep
```

---

## 十七、MVP 第一优先级执行计划

### Step 1: 项目脚手架
```
创建 pyproject.toml, requirements.txt, CLI入口 main.py
安装核心依赖: liteLLM, chromadb, sqlalchemy, click, pydantic, pyyaml
```

### Step 2: Agent 基类 + 消息协议
```
定义 AbstractAgent、TaskUnit、Message 核心数据结构
实现 Agent 注册机制
```

### Step 3: 模型路由基础
```
实现 LiteLLM 模型网关
定义 capability_map.yaml
实现简单的难度判断逻辑
```

### Step 4: 三主Agent + QuickerAgent + CoderAgent + ManagerAgent
```
按上述设计实现各Agent的核心逻辑
实现简单/特殊/困难三级路由
```

### Step 5: 记忆系统 v1
```
SQLite 存储实现
关键词索引
基本读写和检索
```

### Step 6: Teachagent + 集成测试
```
最小化 Teachagent 实现
端到端流程测试
验收
```

---

## 十八、风险和缓解措施

| 风险 | 影响 | 缓解措施 |
|------|------|---------|
| 模型调用成本高 | 多个Agent串联，token消耗大 | LiteLLM缓存 + 上下文压缩 + 简单问题直接用Quick |
| Agent循环延迟 | 多级Agent导致响应慢 | 并行执行独立任务 + 超时机制 |
| 记忆存储膨胀 | 长期运行后数据量巨大 | 遗忘曲线自动清理 + 间隔复习策略 |
| 难度误判 | Adagent误分类 | Legagent审核步骤作为安全网 + 可手动纠正 |
| Teachagent过度优化 | 修改prompt导致行为退化 | 版本控制 + 对比测试 + 回滚机制 |

---

> **本计划文档是 openfind 项目的起点。MVP 阶段聚焦于验证核心架构可行性——即三权分立的Agent治理 + 难度感知路由 + 基本记忆系统能否有效运作。**
>
> 每一个设计决策都可以在实现过程中调整，但**核心原则不变**：
> 让合适的模型做合适的事，让系统在迭代中自我进化。

---

## 十九、插件系统 (Plugin System)

### 19.1 概述

插件系统是 OpenFind 的可扩展层，采用**双层架构**设计：

| 层 | 类型 | 优先级 | 作用 |
|------|------|--------|------|
| **Layer 1** | Agent Type Plugin | **主要** | 注册新的 Agent 类型，扩展系统能够处理的任务范畴 |
| **Layer 2** | MCP Tool Plugin | **次要** | 通过 MCP 协议集成外部工具和服务，扩展 Agent 的能力 |

**核心设计原则：**
- Agent 类型插件是**第一公民**——插件可以声明新 Agent，ManagerAgent 可以路由任务到插件 Agent
- MCP 工具插件是**第二层**——为所有 Agent（包括插件 Agent）提供工具能力
- 内置的 10 个 Agent（4 主 + 6 子）是**硬编码内置**的，不由插件提供
- 插件 Agent 拥有独立的记忆空间（memory isolation）

### 19.2 Agent 类型插件系统

#### 19.2.1 AgentTypeDef 数据结构

```python
@dataclass
class AgentTypeDef:
    """Agent 类型定义——插件向系统注册 Agent 的描述"""

    type_name: str                    # 唯一标识，例如 "security_analyzer"
    display_name: str                 # 显示名称，例如 "Security Analyzer"
    description: str                  # 能力描述，用于 ManagerAgent 路由
    model_preferences: list[str]      # 有序的模型偏好列表
    capabilities: list[str]           # 能力标签，例如 ["security", "code_review"]
    personality_prompt: str           # 灵魂/人格描述，附入 system prompt
    prompt_template: str              # 系统 prompt 模板，包含 {task} 占位符
    memory_isolation: bool = True     # 是否使用独立记忆空间
    default_enabled: bool = True      # 默认是否启用
    allowed_mcp_tools: list[str] = None  # 允许调用的 MCP 工具白名单
```

#### 19.2.2 AgentTypePlugin 基类

```python
from abc import ABC, abstractmethod

class AgentTypePlugin(ABC):
    """Agent 类型插件基类——所有插件必须实现"""

    @abstractmethod
    def get_agent_type(self) -> AgentTypeDef:
        """返回插件声明的 Agent 类型定义"""

    async def on_register(self, registry: "PluginRegistry") -> None:
        """注册时的生命周期钩子（可选）"""

    async def on_unregister(self, registry: "PluginRegistry") -> None:
        """注销时的生命周期钩子（可选）"""
```

**生命周期流程：**

```
OpenFind 启动
    │
    ├── 1. PluginRegistry 初始化
    │       ├── 扫描 plugin_dirs 目录
    │       ├── 发现 AgentTypePlugin 子类
    │       └── 调用 plugin.get_agent_type()
    │
    ├── 2. 校验阶段 → 检查 type_name 唯一性、capabilities 合法性
    │
    ├── 3. 注册阶段
    │       ├── 加入 PluginRegistry.agent_types 字典
    │       ├── 按 capabilities 建立索引
    │       └── 调用 plugin.on_register(registry)
    │
    └── 4. 运行阶段
            ├── ManagerAgent 可查询所有 agent_types
            ├── 路由时包含插件 Agent 为候选
            └── 选中后创建插件 Agent 实例
```

#### 19.2.3 内置 Agent 与插件 Agent 的对比

| 维度 | 内置 Agent | 插件 Agent |
|------|-----------|-----------|
| **来源** | 代码硬编码在 `src/core/` 和 `src/subagents/` | 从 `plugins/agents/` 目录动态加载 |
| **注册方式** | 启动时直接注册到 AgentRegistry | PluginRegistry 扫描发现 |
| **记忆隔离** | 共享系统记忆空间 | 默认独立记忆空间 |
| **更新方式** | 修改源码 | 安装/卸载插件包 |
| **MCP 权限** | 全部可用 | 受 `allowed_mcp_tools` 限制 |
| **数量** | 固定 10 个（4 主 + 6 子） | 动态扩展 |

内置 Agent 清单（第三章已详述）：

| 角色 | Agent | 位置 |
|------|-------|------|
| 主 Agent | Adagent / Legagent / Judagent / Teachagent | `src/core/` |
| 子 Agent | CoderAgent / DeeperAgent / QuickerAgent / FronterAgent / LiberAgent / ManagerAgent | `src/subagents/` |

### 19.3 ManagerAgent 集成

#### 19.3.1 路由扩展

ManagerAgent 的任务路由逻辑扩展到包含插件 Agent：

```python
class ManagerAgent(AbstractAgent):
    """经理 Agent——按能力映射路由任务到最合适的 Agent"""

    async def match_agent_types(self, task: TaskUnit) -> list[AgentTypeDef]:
        """匹配所有可用 Agent 类型（内置 + 插件）"""
        candidates = []

        # 1. 内置 Agent 匹配
        for agent_type in self.builtin_agent_types:
            if self._capabilities_match(task, agent_type):
                candidates.append((agent_type, 1.0))

        # 2. 插件 Agent 匹配
        for plugin_type in self.plugin_registry.agent_types.values():
            if not plugin_type.default_enabled:
                continue
            if self._capabilities_match(task, plugin_type):
                score = self._compute_match_score(task, plugin_type)
                candidates.append((plugin_type, score))

        candidates.sort(key=lambda x: -x[1])
        return [c[0] for c in candidates]

    def _capabilities_match(self, task, agent_type) -> bool:
        return any(cap in agent_type.capabilities
                   for cap in task.required_capabilities)

    def _compute_match_score(self, task, agent_type) -> float:
        overlap = set(task.required_capabilities) & set(agent_type.capabilities)
        if not task.required_capabilities:
            return 0.5
        return len(overlap) / len(task.required_capabilities)
```

#### 19.3.2 插件 Agent 实例化

```python
async def _instantiate_plugin_agent(self, plugin_def: AgentTypeDef) -> AbstractAgent:
    """根据 AgentTypeDef 创建插件 Agent 实例"""
    agent = PluginAgentInstance(
        type_name=plugin_def.type_name,
        display_name=plugin_def.display_name,
        personality=plugin_def.personality_prompt,
        model_preference=plugin_def.model_preferences[0],
        prompt_template=plugin_def.prompt_template,
        memory_isolation=plugin_def.memory_isolation,
        allowed_mcp_tools=plugin_def.allowed_mcp_tools,
    )
    await agent.initialize()
    return agent
```

### 19.4 MCP 工具插件（第二层）

MCP（Model Context Protocol）工具插件为所有 Agent 提供工具调用能力。

#### 19.4.1 MCPClient 生命周期

```python
@dataclass
class MCPClientConfig:
    """MCP 客户端配置"""
    name: str                       # 唯一插件名
    transport: str = "stdio"        # stdio | sse
    command: str | None = None      # stdio: 启动命令
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    server_url: str | None = None   # SSE: 服务器URL
    timeout: int = 30               # 工具调用超时(秒)
    auto_restart: bool = True       # 崩溃自动重启
```

```python
class MCPClient:
    """MCP 协议客户端，管理一个 MCP 服务器的生命周期"""

    config: MCPClientConfig
    process: subprocess.Popen | None
    session: ClientSession | None
    tools: list[Tool]
    status: ClientStatus

    async def connect(self) -> bool: ...
    async def disconnect(self): ...
    async def list_tools(self) -> list[Tool]: ...
    async def call_tool(self, name: str, args: dict) -> ToolResult: ...
    async def health_check(self) -> bool: ...
    async def restart(self): ...
```

**生命周期：** 启动 → PluginRegistry 加载 plugins.yaml → 创建 MCPClientConfig → `connect()`（启动子进程 + 建立 MCP 会话）→ `list_tools()` 获取工具列表 → 运行中 `health_check()` 轮询 → 关闭时 `disconnect()` 清理资源。

#### 19.4.2 ToolCoordinator 路由与访问控制

```python
class ToolCoordinator:
    """工具协调器——路由 + 访问控制 + 故障转移"""

    registry: "PluginRegistry"

    async def execute(self, tool_name: str, args: dict,
                      caller_agent: str) -> ToolResult:
        """1. 定位插件 2. 校验调用权限 3. 检查健康 4. 执行调用 5. 超时保护+重试"""
```

**故障转移策略：**

| 场景 | 行为 |
|------|------|
| 工具不存在 | 抛出 PluginToolNotFound，Agent 可重选工具 |
| MCP 服务器崩溃 | 自动重启（auto_restart=true），Agent 重试调用 |
| 调用超时 | 重试 1 次后抛出 PluginTimeout |
| 调用被拒绝 | caller_agent 不在白名单 → 抛出 ToolAccessDenied |

Agent 的 system prompt 自动注入其可用工具列表（JSON Schema 格式），使其在 LLM 推理中能够正确调用。

### 19.5 创建插件 Agent（示例）

创建 `SecurityAnalyzer` 插件 Agent，用于代码安全审查。

#### 19.5.1 目录结构

```
openfind/
├── plugins/
│   └── agents/
│       └── security_analyzer/
│           ├── __init__.py          # 导出 SecurityAnalyzerPlugin
│           ├── plugin.py            # AgentTypePlugin 实现
│           └── prompts/
│               └── system.txt
└── config/
    └── plugins.yaml
```

#### 19.5.2 插件代码

```python
# plugins/agents/security_analyzer/plugin.py
from openfind.plugin_base import AgentTypePlugin, AgentTypeDef

class SecurityAnalyzerPlugin(AgentTypePlugin):

    def get_agent_type(self) -> AgentTypeDef:
        return AgentTypeDef(
            type_name="security_analyzer",
            display_name="Security Analyzer",
            description="代码安全审查 Agent，分析漏洞和安全风险",
            model_preferences=["gpt-4", "claude-3-opus"],
            capabilities=["security", "code_review",
                          "vulnerability_scanning", "dependency_audit"],
            personality_prompt=(
                "你是一名资深安全工程师，具有10年渗透测试经验。"
                "风格严谨、细致，绝不放过任何安全隐患。"
            ),
            prompt_template=(
                "你是一个安全审查 Agent。任务：{task}\n\n"
                "流程：1.扫描漏洞 2.检查依赖 3.评估风险 4.给出修复建议"
            ),
            memory_isolation=True,
            default_enabled=True,
            allowed_mcp_tools=["filesystem", "vexp", "web_search"],
        )

    async def on_register(self, registry) -> None:
        self._cve_cache = {}

    async def on_unregister(self, registry) -> None:
        self._cve_cache = None
```

```python
# plugins/agents/security_analyzer/__init__.py
from .plugin import SecurityAnalyzerPlugin
__all__ = ["SecurityAnalyzerPlugin"]
```

#### 19.5.3 插件发现机制

PluginRegistry 通过两种方式发现插件：

1. **目录扫描（主要）**：扫描 `plugins/agents/` 下每个子目录，加载 Python 包，查找 `AgentTypePlugin` 子类
2. **Entry Points（扩展）**：支持通过 Python 包注册的 entry_points，便于 pip 安装的插件自动发现

```python
class PluginRegistry:
    """插件注册表——管理 Agent 类型和 MCP 工具插件"""

    agent_types: dict[str, AgentTypeDef]
    agent_plugins: dict[str, AgentTypePlugin]
    mcp_clients: dict[str, MCPClient]
    tool_index: dict[str, str]  # tool_name → plugin_name

    async def discover_agent_plugins(self, plugin_dirs: list[str]):
        for plugin_dir in plugin_dirs:
            for pkg_path in glob.glob(f"{plugin_dir}/*/__init__.py"):
                pkg_name = Path(pkg_path).parent.name
                module = importlib.import_module(f"plugins.agents.{pkg_name}")
                for attr in dir(module):
                    cls = getattr(module, attr)
                    if (isinstance(cls, type) and
                        issubclass(cls, AgentTypePlugin) and
                        cls is not AgentTypePlugin):
                        plugin = cls()
                        self._register_agent_type(plugin.get_agent_type(), plugin)

    def _register_agent_type(self, agent_def: AgentTypeDef,
                              plugin: AgentTypePlugin):
        if agent_def.type_name in self.agent_types:
            raise PluginConflictError(f"Agent '{agent_def.type_name}' exists")
        if agent_def.type_name in BUILTIN_AGENT_NAMES:
            raise PluginConflictError(f"Cannot override built-in agent")
        self.agent_types[agent_def.type_name] = agent_def
        self.agent_plugins[agent_def.type_name] = plugin
```

### 19.6 配置

```yaml
# config/plugins.yaml
agent_plugins:
  plugin_dirs:
    - "./plugins/agents"
  security_analyzer:
    enabled: true

mcp_plugins:
  filesystem_mcp:
    enabled: true
    type: mcp.stdio
    description: "文件系统操作"
    command: "npx"
    args: ["@modelcontextprotocol/server-filesystem"]
    env:
      WORKSPACE_PATH: "./"
    timeout: 15
    auto_restart: true
    capabilities:
      - file_read_write
      - file_search

  drawio_mcp:
    enabled: false
    type: mcp.stdio
    description: "图表创建插件（流程图/架构图/思维导图）"
    command: "npx"
    args: ["@omnifAI/drawio-mcp"]
    timeout: 60
    auto_restart: true
    capabilities:
      - diagram_creation
      - visualization

  vexp_mcp:
    enabled: false
    type: mcp.stdio
    description: "代码索引与搜索插件"
    command: "npx"
    args: ["@opencode/vexp-mcp"]
    timeout: 30
    auto_restart: true
    capabilities:
      - codebase_search
      - codebase_indexing
      - code_analysis
```

**整体架构图：**

```
┌──────────────────────────────────────────────────────────────┐
│                       Agent Layer                             │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌────────────────┐ │
│  │ Adagent  │ │ Legagent │ │ Judagent │ │  Plugin Agent  │ │
│  │(Built-in)│ │(Built-in)│ │(Built-in)│ │(SecurityAna-   │ │
│  │          │ │          │ │          │ │ lyzer, etc.)   │ │
│  └──────────┘ └──────────┘ └──────────┘ └────────────────┘ │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌────────────────┐ │
│  │CoderAgent│ │Quicker   │ │Manager   │ │ LiberAgent     │ │
│  │(Built-in)│ │(Built-in)│ │(Built-in)│ │ (Built-in)     │ │
│  └──────────┘ └──────────┘ └──────────┘ └────────────────┘ │
└─────────────────────────────┬────────────────────────────────┘
                              │ call_tool(name, args, caller)
                              ▼
┌──────────────────────────────────────────────────────────────┐
│                   Plugin / MCP Layer                          │
│  ┌──────────────────────────────────────────────────────┐   │
│  │                  PluginRegistry                       │   │
│  │   ┌──────────────────────┐  ┌─────────────────────┐  │   │
│  │   │ Agent Type Registry  │  │ Tool Registry        │  │   │
│  │   │ type_name → AgentDef │  │ tool_name → plugin   │  │   │
│  │   │ capability → types   │  │ capability → tools   │  │   │
│  │   └──────────────────────┘  └─────────────────────┘  │   │
│  └──────────────────────────────────────────────────────┘   │
│  ┌─────────────┐ ┌─────────────┐ ┌──────────────────────┐   │
│  │ AgentType   │ │ MCPClient   │ │ MCPClient            │   │
│  │ Plugin      │ │ (filesystem)│ │ (drawio)             │   │
│  │ Loader      │ │             │ │                      │   │
│  └─────────────┘ └──────┬──────┘ └──────┬───────────────┘   │
│                          │               │                    │
└──────────────────────────┼───────────────┼────────────────────┘
                           │               │
                    ┌──────┴──────┐  ┌────┴──────────┐
                    │filesystem   │  │drawioMCP      │
                    │MCP Server   │  │Server         │
                    │(子进程)     │  │(子进程)       │
                    └─────────────┘  └───────────────┘
```

### 19.7 开发阶段

插件系统作为**平行轨道**，与主框架各阶段并行开发：

| 阶段 | 任务 | 产出 |
|------|------|------|
| **阶段一** PluginRegistry 基础 + AgentTypeDef | PluginRegistry 类 |
| **阶段一** 目录扫描 + AgentTypePlugin 加载 | 插件加载器 |
| **阶段一** MCPClient 生命周期 + stdio 传输 | MCPClient 类 |
| **阶段一** ToolCoordinator 路由 + 访问控制 + 超时重试 | ToolCoordinator 类 |
| **阶段二** ManagerAgent 路由扩展 + 插件 Agent 实例化 | 插件 Agent 路由 |
| **阶段二** 插件 Agent 独立记忆空间 | 隔离的 AgentMemory |
| **阶段二** plugins.yaml 加载 + 启用/禁用控制 | 配置加载器 |
| **阶段三** 运行时注册/注销插件（热插拔） | 热加载机制 |
| **阶段三** Entry Points 发现 + CLI 安装/卸载命令 | 扩展生态工具 |

### 19.8 验收标准

- [ ] PluginRegistry 能扫描 `plugins/agents/` 目录并发现 AgentTypePlugin 子类
- [ ] 插件 Agent 能成功注册，ManagerAgent 能将其加入路由候选
- [ ] 插件 Agent 拥有独立记忆空间，不与内置 Agent 共用
- [ ] ToolCoordinator 能根据 `allowed_mcp_tools` 白名单控制工具访问
- [ ] 至少一个完整插件示例（SecurityAnalyzer）能通过端到端测试
- [ ] 内置 10 个 Agent 不受插件系统影响，正常工作
- [ ] MCP 服务器崩溃后有自动恢复机制
- [ ] plugins.yaml 配置有类型验证（Pydantic）
- [ ] 插件 Agent 的生命周期钩子能正常触发

### 19.9 风险与缓解

| 风险 | 影响 | 缓解措施 |
|------|------|---------|
| 插件 Agent 质量参差不齐 | 低质量插件影响系统可靠性 | 沙箱隔离 + allowed_mcp_tools 白名单 + 资源限制 |
| 插件与内置 Agent 命名冲突 | 覆盖或混淆 | 校验 type_name 唯一性，禁止覆盖内置 |
| MCP 服务器进程泄漏 | 子进程未正确清理 | PluginRegistry shutdown 强制 kill + 超时 |
| 插件 Agent 记忆膨胀 | 隔离记忆导致存储碎片 | 统一的遗忘曲线策略适用于所有隔离空间 |
| 恶意插件 | 代码执行、数据泄露 | 在隔离的 Python 命名空间中加载 |
| 插件版本兼容 | API 版本不匹配 | 语义版本控制 + 版本协商 |

---

## 二十、UI/UX 层（未来规划）

以下功能已规划但**不在 MVP 范围内**，留待后续迭代：

| 功能 | 说明 | 优先级 |
|------|------|--------|
| **Agent 状态仪表盘** | 实时显示每个 Agent 的状态（idle / processing / waiting / error） | P1 |
| **任务进度可视化** | 针对 Legagent 扇出模式展示并行子任务的完成进度 | P1 |
| **用户干预能力** | 允许用户在任务执行中途 pause / cancel / redirect Agent | P2 |
| **审计回溯面板** | 基于 Observability 数据的失败分析和历史查询界面 | P2 |

---
