# 架构文档

## 系统架构层级

```
┌────────────────────────────────────────────────────────────┐
│                      CLI / Interface                       │
│                  (Click/Typer 命令行入口)                   │
└──────────────────────┬─────────────────────────────────────┘
                       │
┌──────────────────────▼─────────────────────────────────────┐
│                     Orchestrator                           │
│                (编排引擎 - 核心调度器)                       │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐      │
│  │ Adagent  │ │ Legagent │ │ Judagent │ │Teachagent│      │
│  └──────────┘ └──────────┘ └──────────┘ └──────────┘      │
└──────────────────────┬─────────────────────────────────────┘
                        │
┌──────────────────────▼─────────────────────────────────────┐
│              Message Bus (AgentMessage)                    │
│  JSON Schema: { message_id, sender, recipient,             │
│    message_type, payload, correlation_id, ... }             │
└──────────────────────┬─────────────────────────────────────┘
                        │
┌──────────────────────▼─────────────────────────────────────┐
│                     Sub-Agents                             │
│  ┌──────┐ ┌──────┐ ┌──────┐ ┌──────┐ ┌──────┐ ┌──────┐   │
│  │Coder │ │Deeper│ │Quick │ │Fron  │ │Liber │ │Mgr   │   │
│  └──────┘ └──────┘ └──────┘ └──────┘ └──────┘ └──────┘   │
└──────────────────────┬─────────────────────────────────────┘
                       │ call_tool()
                       ▼
┌────────────────────────────────────────────────────────────┐
│                 Plugin / MCP Layer                          │
│      (插件层 - Agent类型插件 + MCP工具插件 双层级)          │
│                                                             │
│  ┌──────────────────────────────────────────────────────┐  │
│  │              ToolCoordinator                          │  │
│  │        (工具协调 - 路由 + 调度 + 故障转移)            │  │
│  └──────────────────────┬───────────────────────────────┘  │
│                         │                                  │
│  ┌──────────────────────▼───────────────────────────────┐  │
│  │                  PluginRegistry                       │  │
│  │         (全局注册表 - 双层级插件管理)                   │  │
│  │                                                        │  │
│  │  ┌──────────────────┐  ┌───────────────────────────┐  │  │
│  │  │  Agent Type 侧    │  │    MCP Tool 侧            │  │  │
│  │  │                  │  │                           │  │  │
│  │  │  scan →          │  │  ┌────────┐ ┌────────┐   │  │  │
│  │  │  AgentTypePlugin │  │  │MCPClient│ │MCPClient│  │  │  │
│  │  │  → AgentTypeDef  │  │  │(drawio)│ │(vexp)  │   │  │  │
│  │  │                  │  │  └───┬────┘ └───┬────┘   │  │  │
│  │  │  agent_types:{}  │  │      │          │        │  │  │
│  │  │  agent_plugins:{}│  │  ┌───▼────┐ ┌───▼────┐  │  │  │
│  │  └──────────────────┘  │  │drawio  │ │vexp    │  │  │  │
│  │                        │  │MCP     │ │MCP     │  │  │  │
│  │                        │  │(子进程) │ │(子进程) │  │  │  │
│  │                        │  └────────┘ └────────┘  │  │  │
│  │                        └───────────────────────────┘  │  │
│  └────────────────────────────────────────────────────────┘  │
└──────────────────────┬─────────────────────────────────────┘
                       │
┌──────────────────────▼─────────────────────────────────────┐
│                   Memory System                             │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐      │
│  │ SQLite   │ │ChromaDB  │ │Keyword   │ │Forgetting│      │
│  │ 持久化    │ │ 向量索引  │ │ 关键词    │ │ 遗忘曲线  │      │
│  └──────────┘ └──────────┘ └──────────┘ └──────────┘      │
└──────────────────────┬─────────────────────────────────────┘
                        │
┌──────────────────────▼─────────────────────────────────────┐
│              Cost Control Layer                             │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐                   │
│  │Budget    │ │Rate      │ │Model     │                   │
│  │Manager   │ │Limiter   │ │Downgrader│                   │
│  └──────────┘ └──────────┘ └──────────┘                   │
└──────────────────────┬─────────────────────────────────────┘
                        │
┌──────────────────────▼─────────────────────────────────────┐
│              Security Layer                                 │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐                   │
│  │Perm     │ │Sandbox  │ │Audit    │                   │
│  │Registry │ │Executor │ │Logger   │                   │
│  └──────────┘ └──────────┘ └──────────┘                   │
└──────────────────────┬─────────────────────────────────────┘
                        │
┌──────────────────────▼─────────────────────────────────────┐
│                   Model Gateway                             │
│                (LiteLLM 统一模型接口)                        │
│  ┌──────┐ ┌──────┐ ┌──────┐ ┌──────┐ ┌──────┐             │
│  │OpenAI│ │Claude│ │Gemini│ │Local │ │Others│             │
│  └──────┘ └──────┘ └──────┘ └──────┘ └──────┘             │
└────────────────────────────────────────────────────────────┘

## 启动序列（Bootstrap Sequence）

系统启动时按以下顺序初始化各组件：

```
1. PluginRegistry.init() — scan plugins.yaml
2. MCPClient.connect_all() — handshake MCP servers
3. AgentFactory.register_plugins() — load plugin-defined Agent types
4. ManagerAgent.build_capability_index() — read model registry
5. TeachAgent.load_coldstart_memories() — seed memories
6. Orchestrator.ready()
```

## 核心数据流

### 消息协议（AgentMessage）

所有Agent之间通过统一的 `AgentMessage` 对象通信，协议定义如下：

```python
@dataclass
class AgentMessage:
    """Agent间通信的标准消息协议"""
    message_id: str                    # 唯一消息ID
    sender: str                        # 发送Agent名称
    recipient: str                     # 接收Agent名称 或 "broadcast"
    message_type: str                  # 消息类型: task_assignment | task_status | review_result | evolution_feedback | system_event
    payload: dict                      # 消息载荷
    correlation_id: str                # 关联ID（用于追踪任务链路）
    timestamp: str                     # ISO8601 时间戳
    priority: str                      # 优先级: high | normal | low
    ttl_seconds: int                   # 消息存活时间（秒）
```

**消息类型说明：**

| message_type | 说明 |
|---|---|
| `task_assignment` | Orchestrator → Agent 的任务分配 |
| `task_status` | Agent → Orchestrator 的状态更新 |
| `review_result` | Judagent → Orchestrator 的审查结果 |
| `evolution_feedback` | TeachAgent → Legagent 的记忆演化反馈 |
| `system_event` | 系统级事件广播 |

**JSON Schema:**

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "type": "object",
  "properties": {
    "message_id":     {"type": "string", "format": "uuid"},
    "sender":         {"type": "string"},
    "recipient":      {"type": "string"},
    "message_type":   {"type": "string", "enum": ["task_assignment", "task_status", "review_result", "evolution_feedback", "system_event"]},
    "payload":        {"type": "object"},
    "correlation_id": {"type": "string"},
    "timestamp":      {"type": "string", "format": "date-time"},
    "priority":       {"type": "string", "enum": ["high", "normal", "low"]},
    "ttl_seconds":    {"type": "integer", "minimum": 1}
  },
  "required": ["message_id", "sender", "recipient", "message_type", "payload", "timestamp"]
}
```

### 任务单元

```python
@dataclass
class TaskUnit:
    id: str                    # 任务ID
    description: str           # 任务描述
    assigned_agent: str        # 分配给哪个Agent
    dependencies: list[str]    # 依赖任务ID列表
    status: TaskStatus         # 状态
    acceptance_criteria: list[str]  # 验收标准
    deliverable: Any           # 交付物
```

### 工具调用协议

Agent通过插件层调用外部工具的协议：

```python
@dataclass
class ToolCall:
    """Agent 到 插件层的工具调用请求"""
    tool_name: str             # 工具名称
    arguments: dict            # 调用参数
    caller: str                # 调用者Agent名
    call_id: str               # 调用唯一ID
    timeout: float             # 超时时间

@dataclass
class ToolResult:
    """插件层 到 Agent 的工具调用结果"""
    call_id: str               # 对应请求ID
    success: bool              # 是否成功
    result: Any                # 结果数据
    error: str | None          # 错误信息
    duration: float            # 耗时(秒)
```

### 插件发现流程

#### MCP 工具插件发现

```
Orchestrator 启动
      │
      ▼
PluginManager.load_config("plugins.yaml")
      │
      ▼
为每个 enabled=true 的插件创建 MCPClient
      │
      ▼
MCPClient.connect() → 启动子进程 → MCP握手
      │
      ▼
通过 MCP list_tools() 获取工具列表
      │
      ▼
PluginRegistry 注册工具 → 构建能力到工具的索引
      │
      ▼
Agent system prompt 注入可用工具列表
```

#### Agent 类型插件发现

```
Orchestrator 启动
      │
      ▼
PluginRegistry.discover_agent_plugins("plugins/agents/")
      │
      ▼
扫描插件目录 → 发现 AgentTypePlugin 子类
      │
      ▼
实例化插件 → 调用 get_agent_type() 获取 AgentTypeDef
      │
      ▼
register_agent_type() → 注册到 PluginRegistry.agent_types
      │
      ▼
ManagerAgent 可以路由任务到插件定义的 Agent 类型
      │
      ▼
插件 Agent 实例化 → 继承 AbstractAgent → 可调用其 allowed_mcp_tools
```

## Agent生命周期

```
CREATED → REGISTERED → ACTIVE → [BUSY] → IDLE → DISABLED
                                 │
                                 ├─→ TOOL_CALLING (调用插件工具)
                                 │      │
                                 │      └─→ BUSY (继续任务)
                                 │
                                 ├─→ COMPLETED (任务完成)
                                 └─→ FAILED → RETRY → ACTIVE
```

新增 **TOOL_CALLING** 状态表示 Agent 正在等待插件工具返回结果。

## 插件层数据结构

```python
# 插件定义
@dataclass
class PluginDef:
    name: str                     # 唯一插件名
    type: str                     # mcp.stdio | mcp.sse | builtin
    description: str
    enabled: bool
    command: str | None           # MCP stdio 启动命令
    args: list[str]               # 命令参数
    env: dict[str, str]           # 环境变量
    server_url: str | None        # MCP SSE URL
    timeout: int                  # 超时(秒)
    auto_restart: bool            # 崩溃时自动重启
    capabilities: list[str]       # 提供的能力标签
    allowed_agents: list[str] # 允许调用工具的Agent

# 工具定义 (来自 MCP list_tools 响应)
@dataclass
class ToolDef:
    name: str                     # 工具名
    description: str              # 描述
    input_schema: dict            # 输入 JSON Schema
    plugin: str                   # 所属插件
    capabilities: list[str]       # 能力标签

# MCP 客户端状态
class ClientStatus(Enum):
    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    ERROR = "error"
    SHUTDOWN = "shutdown"
```

## Agent 类型插件协议

```python
@dataclass
class AgentTypeDef:
    """Agent 类型定义——由插件声明的 Agent 类型"""
    type_name: str                    # 唯一类型标识符
    display_name: str                 # 人类可读名称
    description: str                  # 能力描述
    model_preferences: list[str]      # 有序模型偏好（主选→备用）
    capabilities: list[str]           # 能力标签（用于 ManagerAgent 路由）
    personality_prompt: str           # 灵魂/人格/角色描述
    prompt_template: str              # 系统提示词模板，含 {task} 占位符
    memory_isolation: bool = True     # 每个 Agent 实例使用隔离记忆
    default_enabled: bool = True
    allowed_mcp_tools: list[str] | None = None  # 该 Agent 可调用的 MCP 工具列表

class AgentTypePlugin(ABC):
    """Agent 类型插件基类——插件通过实现此接口声明新的 Agent 类型"""

    @abstractmethod
    def get_agent_type(self) -> AgentTypeDef:
        """返回此插件提供的 Agent 类型定义"""
        pass

    async def on_register(self, registry: 'PluginRegistry') -> None:
        """插件注册到系统时调用"""
        pass

    async def on_unregister(self, registry: 'PluginRegistry') -> None:
        """插件注销时调用"""
        pass
```

### PluginRegistry（扩展）

```python
class PluginRegistry:
    """全局插件注册表——管理 Agent 类型插件和 MCP 工具插件"""

    # Agent 类型注册
    agent_types: dict[str, AgentTypeDef] = {}
    agent_plugins: dict[str, AgentTypePlugin] = {}

    def register_agent_type(self, plugin: AgentTypePlugin) -> bool:
        """注册新的 Agent 类型。type_name 冲突时返回 False。"""
        ...

    def unregister_agent_type(self, type_name: str) -> bool:
        """从系统中移除插件 Agent 类型。"""
        ...

    def get_agent_type(self, type_name: str) -> AgentTypeDef | None:
        """按名称获取 Agent 类型定义。"""
        ...

    def list_agent_types(self, capability: str | None = None) -> list[AgentTypeDef]:
        """列出所有注册的 Agent 类型，可按能力过滤。"""
        ...

    def match_agent_types(self, task_capabilities: list[str]) -> list[AgentTypeDef]:
        """查找能力与任务需求重叠的 Agent 类型。"""
        ...

    async def discover_agent_plugins(self, plugin_dirs: list[str]) -> list[AgentTypeDef]:
        """扫描插件目录，查找 AgentTypePlugin 子类的 Python 包。"""
        ...
```

### 内置 Agent 与插件 Agent 的区分

系统中预置的 10 个 Agent（Adagent、Legagent、Judagent、Teachagent、CoderAgent、DeeperAgent、QuickerAgent、FronterAgent、LiberAgent、ManagerAgent）是**内置 Agent**，它们直接由 Orchestrator 实例化，**不**经过 Agent 类型插件机制。内置 Agent 使用硬编码的灵魂提示词和能力映射。

插件 Agent 通过 `AgentTypePlugin` 接口声明，由 `PluginRegistry` 发现和注册，ManagerAgent 可以路由任务到这些插件 Agent。插件 Agent 的 `allowed_mcp_tools` 字段限制其可调用的 MCP 工具范围。

## 并发模型

系统基于 `asyncio` + `anyio` 实现异步并发：

```
┌─ Orchestrator ──────────────────────────────────────┐
│  async def dispatch(task):                          │
│      # fan-out: 并行分发到多个 Agent                │
│      results = await asyncio.gather(                │
│          agent1.process(task1),                     │
│          agent2.process(task2),                     │
│          ...                                        │
│          return_exceptions=True                     │
│      )                                              │
│      # 带超时的 fan-out                             │
│      results = await asyncio.wait_for(              │
│          asyncio.gather(...), timeout=30.0          │
│      )                                              │
└─────────────────────────────────────────────────────┘
```

**模式说明：**

| 模式 | 方法 | 适用场景 |
|---|---|---|
| **Fan-out** | `asyncio.gather` | 并行分发独立子任务 |
| **Pipeline** | 链式 await | 有依赖关系的串行任务 |
| **Race** | `asyncio.wait(return_when=FIRST_COMPLETED)` | 任意 Agent 先完成即返回 |
| **Timeout** | `asyncio.wait_for` | 硬超时兜底 |
| **AnyIO 兼容** | `anyio.create_task_group` | 结构化并发（取消传播） |

## 优雅降级（Graceful Degradation）

系统在资源不足或部分组件故障时按层级降级：

### 模型级降级

```
preferred_model 不可用
       │
       ▼
ModelRegistry.find_alternative(preferred, required_capabilities)
       │
       ├─→ 找到替代模型 → 使用替代模型（记录降级日志）
       │
       └─→ 无匹配模型 → 任务入队等待
                         │
                         └─→ 队列超时 → 通知 Legagent
```

### Agent 级降级

```
首选 Agent 不可用
       │
       ▼
ManagerAgent.route(task)
       │
       ├─→ 同能力 Agent 有空闲 → 重新分配
       │
       └─→ 无可用 Agent → 任务入队等待
                           │
                           └─→ 队列超时 → 返回 UNAVAILABLE
```

### 特性级降级

| 降级级别 | 关闭的功能 | 影响 |
|---|---|---|
| **L0（正常）** | 无 | 全功能运行 |
| **L1（轻度）** | 向量记忆检索 → 关键词检索 | 降低精度，保持可用 |
| **L2（中度）** | 持久记忆写入 → 只读模式 | 记忆不增长，不丢失 |
| **L3（重度）** | 工具调用 → 仅内置工具 | 失去 MCP 扩展能力 |
| **L4（紧急）** | 所有非核心功能 | 仅维持基本对话 |

## TTL 与任务超时

### 任务级别 TTL

每个任务根据难度设定不同的存活时间（TTL）：

```
难度分类:
  simple:      TTL = 30 秒
  special:     TTL = 120 秒
  difficult:   TTL = 600 秒
```

### 超时处理机制

```
Orchestrator 定时扫描活跃任务
       │
       ▼
检查 task.created_at + TTL > now()
       │
       ├─→ 未超时 → 继续执行
       │
       └─→ 超时 → 触发 Abort 流程
                    │
                    ├─→ 发送 abort 信号给执行 Agent
                    ├─→ Agent 中断当前处理
                    ├─→ 保存部分结果到 memory（如果有）
                    └─→ 返回 TIMEOUT 状态给调用方
```

**配置示例：**

```yaml
# config/task_timeout.yaml
task_ttl:
  simple: 30       # 简单任务 30 秒
  special: 120     # 特殊任务 2 分钟
  difficult: 600   # 困难任务 10 分钟

orchestrator_scan_interval: 10  # 扫描间隔（秒）
abort_on_timeout: true
partial_result_on_abort: true   # 超时时保存部分结果
```

