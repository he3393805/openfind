"""CLI entry point for OpenFind.

Usage::

    python -m openfind.main run --task "hello" --difficulty simple
    python -m openfind.main agent
    python -m openfind.main config
    python -m openfind.main version
"""

from __future__ import annotations

import asyncio
import logging
import sys

import typer

from openfind.core.config import OpenFindConfig
from openfind.core.task_unit import Difficulty, TaskUnit

app = typer.Typer(
    name="openfind",
    help="OpenFind -- Multi-Agent Orchestration Framework",
    no_args_is_help=True,
)


def _load_config(config_path: str) -> OpenFindConfig:
    try:
        return OpenFindConfig.load(config_path)
    except Exception as exc:
        typer.echo(f"Error loading config from '{config_path}': {exc}", err=True)
        raise typer.Exit(code=1) from exc


def _setup_logging(cfg: OpenFindConfig) -> None:
    logging.basicConfig(
        level=getattr(logging, cfg.log_level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


@app.command()
def run(
    task: str = typer.Option(..., "--task", "-t", help="Task description to execute"),
    difficulty: str = typer.Option(
        "simple",
        "--difficulty",
        "-d",
        help="Task difficulty level",
    ),
    config: str = typer.Option(
        "config",
        "--config",
        "-c",
        help="Path to configuration directory or file",
    ),
) -> None:
    difficulty_map = {
        "simple": Difficulty.SIMPLE,
        "special": Difficulty.SPECIAL,
        "difficult": Difficulty.DIFFICULT,
    }
    try:
        diff = difficulty_map[difficulty.lower()]
    except KeyError:
        typer.echo(
            f"Invalid difficulty '{difficulty}'. Choose from: simple, special, difficult",
            err=True,
        )
        raise typer.Exit(code=1) from None

    cfg = _load_config(config)
    _setup_logging(cfg)
    logger = logging.getLogger("openfind.cli")

    task_unit = TaskUnit(description=task, difficulty=diff)

    try:
        result = asyncio.run(_async_run(cfg, task_unit))
    except Exception as exc:
        logger.exception("Fatal error during task execution")
        typer.echo(f"Task execution failed: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    status_label = result.status.value.upper()
    typer.echo(f"[{status_label}] {result.agent_name}: {result.output}")
    if result.metadata:
        for key, value in result.metadata.items():
            typer.echo(f"  {key}: {value}")

    if result.status.value != "success":
        raise typer.Exit(code=1)


@app.command()
def agent(
    config: str = typer.Option(
        "config",
        "--config",
        "-c",
        help="Path to configuration directory or file",
    ),
) -> None:
    cfg = _load_config(config)
    _setup_logging(cfg)

    from openfind.agents.main_agents import Adagent, Judagent, Legagent, Teachagent
    from openfind.agents.sub_agents import (
        CoderAgent,
        DeeperAgent,
        FronterAgent,
        LiberAgent,
        ManagerAgent,
        QuickerAgent,
    )
    from openfind.core.agent_types import AGENT_TYPE_CAPABILITIES, AgentType

    main_agents: list[tuple[str, type, str, str, list[str]]] = [
        (
            "Adagent",
            Adagent,
            "main",
            "Task classification & routing; classifies difficulty, routes to sub-agents",
            ["classification", "routing"],
        ),
        (
            "Legagent",
            Legagent,
            "main",
            "Task decomposition & fan-out; breaks complex tasks into sub-tasks",
            ["decomposition", "planning"],
        ),
        (
            "Judagent",
            Judagent,
            "main",
            "Result review & verification; checks outputs against criteria",
            ["review", "verification"],
        ),
        (
            "Teachagent",
            Teachagent,
            "main",
            "Prompt optimisation & failure learning; evolves system prompts",
            ["learning", "optimization"],
        ),
    ]

    sub_agent_classes: dict[str, type] = {
        "ManagerAgent": ManagerAgent,
        "CoderAgent": CoderAgent,
        "DeeperAgent": DeeperAgent,
        "QuickerAgent": QuickerAgent,
        "FronterAgent": FronterAgent,
        "LiberAgent": LiberAgent,
    }

    type_to_name = {
        AgentType.MANAGER: "ManagerAgent",
        AgentType.CODER: "CoderAgent",
        AgentType.DEEPER: "DeeperAgent",
        AgentType.QUICKER: "QuickerAgent",
        AgentType.FRONTIER: "FronterAgent",
        AgentType.LIBER: "LiberAgent",
    }

    typer.echo("Registered Agents")
    typer.echo("=" * 72)

    typer.echo("\n[ Main Agents ]")
    typer.echo("-" * 72)
    for name, cls, kind, description, capabilities in main_agents:
        personality = getattr(cls, "PERSONALITY_PROMPT", cls.__doc__ or "")
        model_pref = getattr(cls, "model_preference", "N/A")
        if hasattr(cls, "__init__"):
            import inspect

            sig = inspect.signature(cls.__init__)
            if "model_preference" in sig.parameters:
                default = sig.parameters["model_preference"].default
                if default is not inspect.Parameter.empty:
                    model_pref = default
        typer.echo(f"  {name:20s}  [{kind:>5s}]")
        typer.echo(f"  {'':20s}  Personality: {personality[:80].strip()}")
        typer.echo(f"  {'':20s}  Model: {model_pref}")
        if capabilities:
            typer.echo(f"  {'':20s}  Capabilities: {', '.join(capabilities)}")
        typer.echo()

    typer.echo("[ Sub Agents ]")
    typer.echo("-" * 72)
    for name, cls in sub_agent_classes.items():
        personality = getattr(cls, "personality", cls.__doc__ or "")
        model_pref = getattr(cls, "model_preference", "N/A")
        atype = None
        for at, cn in type_to_name.items():
            if cn == name:
                atype = at
                break
        caps = list(AGENT_TYPE_CAPABILITIES.get(atype, [])) if atype else []

        typer.echo(f"  {name:20s}  [sub  ]")
        typer.echo(f"  {'':20s}  Personality: {personality[:80].strip()}")
        typer.echo(f"  {'':20s}  Model: {model_pref}")
        if caps:
            typer.echo(f"  {'':20s}  Capabilities: {', '.join(caps)}")
        typer.echo()


@app.command()
def config(
    config: str = typer.Option(
        "config",
        "--config",
        "-c",
        help="Path to configuration directory or file",
    ),
) -> None:
    cfg = _load_config(config)
    _setup_logging(cfg)

    typer.echo("OpenFind Configuration")
    typer.echo("=" * 72)
    typer.echo()
    typer.echo(f"debug:     {cfg.debug}")
    typer.echo(f"log_level: {cfg.log_level}")
    typer.echo()
    typer.echo("[ Plugin System ]")
    typer.echo(f"  enable_agent_plugins: {cfg.plugin_system.enable_agent_plugins}")
    typer.echo(f"  enable_mcp_plugins:   {cfg.plugin_system.enable_mcp_plugins}")
    typer.echo(f"  max_concurrent_tools: {cfg.plugin_system.max_concurrent_tools}")
    typer.echo(f"  tool_retry_count:     {cfg.plugin_system.tool_retry_count}")
    typer.echo()
    typer.echo("[ Cost Control ]")
    typer.echo(f"  max_monthly_tokens:       {cfg.cost_control.max_monthly_tokens}")
    typer.echo(f"  max_concurrent_llm_calls: {cfg.cost_control.max_concurrent_llm_calls}")
    typer.echo(f"  warn_at_ratio:            {cfg.cost_control.warn_at_ratio}")
    typer.echo()
    typer.echo("[ Task TTL ]")
    for level, ttl in cfg.task_ttl.items():
        typer.echo(f"  {level}: {ttl}s")


@app.command()
def version() -> None:
    from openfind import VERSION, __version__

    typer.echo(f"openfind v{__version__}")
    typer.echo(f"Python {sys.version}")


async def _async_run(cfg: OpenFindConfig, task: TaskUnit) -> object:
    from openfind.agents.orchestrator import Orchestrator, OrchestratorConfig
    from openfind.memory.agent_memory import AgentMemory
    from openfind.memory.keyword_index import KeywordIndex
    from openfind.memory.storage import Storage
    from openfind.models.gateway import ModelGateway
    from openfind.models.registry import ModelRegistry
    from openfind.plugins.plugin_registry import PluginRegistry
    from openfind.plugins.tool_coordinator import ToolCoordinator

    storage = Storage(db_path="/tmp/openfind_memory.db")
    keyword_index = KeywordIndex()
    memory = AgentMemory(agent_name="cli-agent", storage=storage, keyword_index=keyword_index)

    registry = ModelRegistry()
    gateway = ModelGateway(registry=registry)
    plugin_registry = PluginRegistry()
    tools = ToolCoordinator(registry=plugin_registry)

    orch_cfg = OrchestratorConfig(
        default_model="deepseek-v4-flash-free",
        model_fallback_chain=[
            "deepseek-v4-flash-free",
            "gpt-4o-mini",
            "claude-3-haiku",
        ],
    )

    orchestrator = Orchestrator(
        config=orch_cfg,
        model_registry=registry,
        model_gateway=gateway,
        memory=memory,
        tool_coordinator=tools,
    )

    await orchestrator.bootstrap()
    try:
        result = await orchestrator.execute_task(task)
    finally:
        await orchestrator.shutdown()

    return result


if __name__ == "__main__":
    app()
