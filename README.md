# OpenFind

> 多智能体编排框架 — 让合适的AI模型做合适的事

## 概述

OpenFind 是一个受 [OpenCode](https://github.com/opencode-ai/opencode) OMO 插件启发的**多智能体（Multi-Agent）编排框架**，核心能力包括：

- **难度感知路由** — 自动判断问题是简单、特殊还是困难，分配合适的Agent
- **三权分立治理** — 行政(Adagent)编排、立法(Legagent)监督、审批(Judagent)验收
- **进化记忆系统** — 基于艾宾浩斯遗忘曲线的周期/持久记忆
- **自我进化** — Teachagent 自动提取经验教训，持续优化系统

## 快速开始

```bash
# 安装
pip install -e .

# 运行
openfind ask "你的问题"

# 查看帮助
openfind --help
```

## Agent 架构

| Agent | 角色 | 灵魂 |
|-------|------|------|
| **Adagent** | 行政编排 — 问题识别与任务分解 | 细致细心 |
| **Legagent** | 立法监督 — 目标设定与进度监控 | 客观实用 |
| **Judagent** | 审批审判 — 测试验证与结果验收 | 严肃批判 |
| **Teachagent** | 进化教学 — 经验提取与系统优化 | 智慧进化 |
| **CoderAgent** | 后端代码开发 | - |
| **DeeperAgent** | 深度推理与数学分析 | - |
| **QuickerAgent** | 快速响应 | - |
| **FronterAgent** | 前端工程与创意设计 | - |
| **LiberAgent** | 研究与上下文扩展 | - |
| **ManagerAgent** | 任务路由与模型匹配 | - |

## 项目状态

**阶段**: MVP (最小可行产品)

详见 [PLAN.md](PLAN.md) 了解更多。

## 许可证

MIT
