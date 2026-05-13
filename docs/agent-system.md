# Agent 系统设计

## 基类定义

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

@dataclass
class ClassificationResult:
    """任务分类结果——用于Confidence-Based Routing"""
    difficulty: str                    # simple | special | difficult
    task_type: str                     # 任务类型标签
    confidence: float                  # 置信度 0.0 - 1.0

    def should_escalate(self) -> bool:
        """置信度低于 0.7 时升级处理"""
        return self.confidence < 0.7

    def fallback_to(self) -> str:
        """低置信度→升级难度级别"""
        if self.difficulty == "simple":
            return "special"
        return "difficult"


class AbstractAgent(ABC):
    """所有Agent的基类"""

    name: str                          # Agent名称
    personality: str                   # 灵魂/人格描述
    model_preference: str              # 首选模型
    memory: AgentMemory                # 专属记忆实例
    max_retries: int = 3               # 最大重试次数
    tool_coordinator: ToolCoordinator  # 工具协调器（插件层入口）

    # Token / Cost 追踪
    total_input_tokens: int = 0        # 累计输入 token 数
    total_output_tokens: int = 0       # 累计输出 token 数
    task_budget: float = 0.0           # 当前任务最大预算
    accumulated_cost: float = 0.0      # 当前任务累计花费

    @abstractmethod
    async def process(self, task: TaskUnit) -> Result:
        """处理任务的核心方法"""
        pass

    async def track_llm_call(self, input_tokens: int, output_tokens: int, cost: float) -> bool:
        """追踪LLM调用并检查预算
        返回 False 表示预算已超支
        """
        self.total_input_tokens += input_tokens
        self.total_output_tokens += output_tokens
        self.accumulated_cost += cost
        return self.accumulated_cost <= self.task_budget

    async def send_message(self, msg: AgentMessage) -> None:
        """通过 Message Bus 发送消息给其他Agent"""
        pass

    async def receive_message(self) -> AgentMessage:
        """从 Message Bus 接收消息"""
        pass

    def save_memory(self, key: str, value: Any, memory_type: str = "periodic"):
        """保存记忆"""
        pass

    def recall_memory(self, query: str) -> list:
        """回忆记忆"""
        pass

    async def call_tool(self, tool_name: str, **kwargs) -> Any:
        """
        调用外部工具（通过插件层）

        这是 Agent 与插件系统的核心接口。
        Agent 在 LLM 推理过程中自主决定何时调用工具，
        通过此方法发起工具调用，等待结果返回后继续推理。

        参数:
            tool_name: 工具名（例如 "drawio_mcp_create_diagram"）
            **kwargs:  工具参数

        返回:
            工具执行结果

        异常:
            PluginToolNotFound: 工具不存在
            PluginTimeout: 调用超时
            PluginExecutionError: 执行错误
        """
        return await self.tool_coordinator.execute(
            tool_name=tool_name,
            args=kwargs,
            caller_agent=self.name
        )

    @property
    def tool_filter(self) -> list[str] | None:
        """
        工具过滤标签列表。

        内置 Agent 返回 None（使用能力标签匹配）；
        插件 Agent 应返回 allowed_mcp_tools 列表（精确限制可调用工具）。
        """
        return None

    def get_available_tools(self) -> list[dict]:
        """
        获取当前 Agent 可用的工具列表（格式化为 LLM prompt 用）

        返回值格式:
        [
            {
                "tool_name": "drawio_mcp_create_diagram",
                "description": "Create a diagram using draw.io",
                "input_schema": { ... }
            },
            ...
        ]
        """
        # 1. 从 PluginRegistry 获取所有已注册工具
        # 2. 过滤：只保留 allowed_agents 包含本 Agent 的工具
        # 3. 过滤：只保留能力标签与本 Agent 能力匹配的工具
        # 4. 若 tool_filter 不为 None，进一步过滤：只保留工具名在 tool_filter 中的工具
        # 5. 返回格式化的工具描述列表
        pass

    def build_prompt_with_tools(self, base_prompt: str) -> str:
        """
        将可用工具注入到 system prompt 中

        在 base_prompt 末尾追加可用工具描述。
        自动判断工具列表是否为空，为空则不追加。
        """
        tools = self.get_available_tools()
        if not tools:
            return base_prompt

        tools_section = "\n\n## Available Tools\n\n"
        for t in tools:
            tools_section += f"- `{t['tool_name']}`: {t['description']}\n"
            tools_section += f"  Input: `{json.dumps(t['input_schema'])}`\n"

        return base_prompt + tools_section
```

## Agent 工具调用生命周期

```
Agent 收到 TaskUnit
      │
      ▼
[Token 追踪] 记录输入 token → track_llm_call(input_tokens, 0, 0)
      │
      ▼
Agent 构造 LLM prompt (注入可用工具)
      │
      ▼
LLM 推理 → 决定调用某个工具
      │
      ▼
[Token 追踪] 记录推理输出 token → track_llm_call(0, output_tokens, llm_cost)
      │
      ├─→ 预算超支 (track_llm_call 返回 False)
      │       │
      │       ▼
      │   通知 Legagent → Cost Control 采取行动（降级模型/终止任务）
      │
      ▼
Agent.call_tool("drawio_mcp_create_diagram", {...})
      │
      ├─→ PluginRegistry 定位插件
      ├─→ MCPClient 调用远程工具
      ├─→ 等待结果
      │
      ▼
ToolResult 返回 Agent
      │
      ▼
[预算检查] accumulated_cost > task_budget ?
      │
      ├─→ 超支 → 通知 Legagent → Cost Control 行动
      │
      ▼
Agent 继续 LLM 推理（工具结果已注入上下文）
      │
      ▼
[Token 追踪] 记录最终输出 token → track_llm_call(0, output_tokens, final_cost)
      │
      ▼
Agent 输出最终结果 → 返回 TaskUnit 交付物
```

## Agent 与插件的能力绑定

### 能力映射

插件暴露的工具经语义分析后，产生能力标签。Agent 按能力标签自动发现可用工具：

```yaml
fronteragent:
  builtin_capabilities:
    - frontend_development
    - ui_ux_design
    - creative_writing
    - visual_design
  plugin_extended_capabilities:
    - diagram_creation         # 由 drawio_mcp 提供
    - visualization            # 由 drawio_mcp 提供

liberagent:
  builtin_capabilities:
    - multi_repo_research
    - documentation_search
    - codebase_indexing
    - context_expansion
  plugin_extended_capabilities:
    - codebase_search          # 由 vexp_mcp 提供
    - documentation_search     # 由 context7_mcp 提供
    - web_browsing             # 由 playwright_mcp 提供
```

### 工具注入规则

1. PluginRegistry 维护所有工具的扁平索引
2. Agent 的 `get_available_tools()` 按以下规则过滤：
   - 插件 `allowed_agents` 列表中包含本 Agent 名称
   - 或插件 `capabilities` 与 Agent 的 `builtin_capabilities` 有交集
   - 或插件 `allowed_agents` 为空（表示所有 Agent 均可使用）
3. 结果注入到 LLM system prompt 末尾
4. LLM 在推理过程中自主决策是否使用工具

## 注册机制

```python
class AgentRegistry:
    """全局Agent注册表"""
    _agents: dict[str, AbstractAgent]   # name -> Agent

    def register(self, agent: AbstractAgent):
        """注册Agent，自动绑定 PluginRegistry 中匹配的工具"""

    def get(self, name: str) -> AbstractAgent:
        """获取Agent"""

    def list_by_capability(self, capability: str) -> list[AbstractAgent]:
        """按能力列出Agent"""

    def route(self, task: TaskUnit) -> AbstractAgent:
        """为任务分配合适的Agent"""
```

## Agent 类型插件系统

### AgentTypeDef 数据结构

```python
from dataclasses import dataclass, field
from abc import ABC, abstractmethod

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

### PluginRegistry（扩展版）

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

    # 现有 MCP 工具注册保持不变
    # tools: dict[str, ToolDef] = {}
    # def register_tool(self, tool: ToolDef) -> None: ...
    # def get_tool(self, name: str) -> ToolDef | None: ...
    # def list_tools(self) -> list[ToolDef]: ...
```

### 内置 Agent 与插件 Agent 的区分

系统中预置的 10 个 Agent（Adagent、Legagent、Judagent、Teachagent、CoderAgent、DeeperAgent、QuickerAgent、FronterAgent、LiberAgent、ManagerAgent）是**内置 Agent**，它们直接由 Orchestrator 实例化，**不**经过 Agent 类型插件机制。内置 Agent 使用硬编码的灵魂提示词和能力映射，其 `tool_filter` 属性返回 `None`，表示使用能力标签匹配工具。

插件 Agent 通过 `AgentTypePlugin` 接口声明，由 `PluginRegistry` 发现和注册。插件 Agent 的 `tool_filter` 属性应返回 `allowed_mcp_tools` 列表，以限制其可调用的 MCP 工具范围。ManagerAgent 可以路由任务到这些插件 Agent。

### AbstractAgent 插件实现指南

插件 Agent 应覆盖 `tool_filter` 属性以限制可用工具：

```python
class MyPluginAgent(AbstractAgent):
    @property
    def tool_filter(self) -> list[str] | None:
        # 从该插件的 AgentTypeDef 中获取 allowed_mcp_tools
        return self.allowed_mcp_tools
```

未覆盖 `tool_filter` 时，行为与内置 Agent 一致：使用能力标签与工具的能力标签进行匹配。

## 模型能力映射

```yaml
# config/agents.yaml
capability_map:
  # 标准能力
  code_generation:
    preferred_agents: [coderagent]
    preferred_models: ["claude-3.5-sonnet", "gpt-4o"]
    fallback_models: ["claude-3-haiku"]

  deep_reasoning:
    preferred_agents: [deeperagent]
    preferred_models: ["o1-preview", "claude-3-opus"]

  quick_response:
    preferred_agents: [quickeragent]
    preferred_models: ["gpt-4o-mini", "claude-3-haiku"]

  frontend_design:
    preferred_agents: [fronteragent]
    preferred_models: ["claude-3.5-sonnet", "gpt-4o"]

  research:
    preferred_agents: [liberagent]
    preferred_models: ["gemini-1.5-pro", "claude-3.5-sonnet"]

  image_recognition:
    preferred_agents: [manageragent]
    preferred_models: ["gpt-4o", "gemini-1.5-pro"]

  music_generation:
    preferred_agents: [manageragent]
    preferred_models: ["external-music-api"]

  # 插件扩展的能力映射
  diagram_creation:
    preferred_agents: [fronteragent]
    preferred_plugins: [drawio_mcp]
    description: "由 drawio MCP 插件提供"

  codebase_search:
    preferred_agents: [liberagent, coderagent]
    preferred_plugins: [vexp_mcp]
    description: "由 vexp MCP 插件提供"

  web_browsing:
    preferred_agents: [manageragent, liberagent]
    preferred_plugins: [playwright_mcp]
    description: "由 Playwright MCP 插件提供"
```

## 模型能力注册表（Model Capability Registry）

```python
@dataclass
class ModelCapability:
    """单个模型的能力描述"""
    model_id: str                      # 模型标识符
    provider: str                      # 提供商（openai, anthropic, google, local）
    capabilities: list[str]            # 能力列表: code, reasoning, vision, audio, image_gen
    context_window: int                # 上下文窗口大小
    max_output_tokens: int             # 最大输出 token 数
    latency_profile: str               # 延迟特征: very_low | low | medium | high
    cost_per_1k_input: float           # 每千输入 token 成本（USD）
    cost_per_1k_output: float          # 每千输出 token 成本（USD）
    reliability_score: float           # 历史可靠性评分 0.0-1.0

class ModelRegistry:
    """模型注册表——由 ManagerAgent 用于任务路由"""

    models: dict[str, ModelCapability] = {}

    def register(self, cap: ModelCapability) -> None:
        """注册模型能力"""
        self.models[cap.model_id] = cap

    def get_best_model(self, required_capabilities: list[str], max_cost: float) -> str | None:
        """根据能力和成本约束选择最佳模型"""
        candidates = [
            m for m in self.models.values()
            if all(c in m.capabilities for c in required_capabilities)
            and m.cost_per_1k_input + m.cost_per_1k_output <= max_cost
        ]
        if not candidates:
            return None
        # 按可靠性降序排列
        candidates.sort(key=lambda m: m.reliability_score, reverse=True)
        return candidates[0].model_id

    def is_available(self, model_id: str) -> bool:
        """检查模型当前是否可用"""
        return model_id in self.models

    def find_alternative(self, preferred: str, required_capabilities: list[str]) -> str | None:
        """当首选模型不可用时寻找替代"""
        if self.is_available(preferred):
            return preferred
        return self.get_best_model(required_capabilities, max_cost=float('inf'))
```

## Retry Budget

同一 Legagent 下 fan-out 的所有 Sub-Agent 共享全局重试预算（非单个 Agent 独立预算）：

```
Sub-Agent1 → 失败
Sub-Agent2 → 失败  (累计第2次失败 → 触发 Fast-Fail)
Sub-Agent3 → 不会执行 (预算已耗尽)
```

**规则：**
- 全局预算 = `总 Sub-Agent 数 × max_retries`（默认每个 3 次）
- 任意 Agent 连续失败 2 次 → 触发 Fast-Fail，该 Agent 不再重试
- Fast-Fail 后通知 Legagent 重新评估任务分配
- 成功 Agent 的结果保留，失败部分由 Legagent 决定是否重试

## 优雅降级（Agent 生命周期）

当首选模型不可用时：

```
preferred_model 不可用
       │
       ▼
ModelRegistry.find_alternative(preferred, required_capabilities)
       │
       ├─→ 找到替代模型 → 使用替代模型（记录降级日志）
       │
       └─→ 无模型匹配所需能力
               │
               ▼
          任务入队等待
               │
               ▼
          队列超时 → 通知 Legagent → Legagent 重新评估或终止
```

## 主Agent灵魂实现

### Adagent 灵魂：细致细心

在prompt中注入：
- "在分解任务时，列出至少3个可能被忽略的边界情况"
- "每个子任务的输入输出必须明确定义"
- "检查是否有隐藏的依赖关系"
- "考虑哪些子任务可以通过插件工具加速完成"

### Legagent 灵魂：客观实用

在prompt中注入：
- "不要为追求完美而增加不必要的步骤"
- "每个验收标准必须可量化、可测试"
- "在时间和质量之间做出务实权衡"
- "检查Agent是否合理使用了已绑定的插件工具"

### Judagent 灵魂：严肃批判

在prompt中注入：
- "假设交付物有隐藏问题，主动寻找它们"
- "不要接受'差不多'的结果"
- "每个不合格点必须附带可操作的具体改进建议"
- "验证工具调用链是否完整、参数是否正确"
