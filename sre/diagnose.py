"""SRE Agent diagnosis orchestrator — runs L1 rules or L2 LLM Agent sub-loop."""

from __future__ import annotations

from typing import Any, Callable

from agent import Agent
from agent.tool import get_tool


SRE_SYSTEM_PROMPT = """You are an SRE AI agent diagnosing and fixing a system failure.

Rules:
1. Read metrics (read_metrics), logs (read_logs), and k8s events (read_k8s_events) FIRST.
2. Identify the root cause in one sentence.
3. Apply the SMALLEST fix: set_resource_limits / patch_env / restart_deployment / disk_cleanup / cert_renew.
4. After applying a fix, verify with health_check.
5. Do NOT run exploratory commands unless needed.
6. When recovery is confirmed, end with HEALING_DONE.
7. Be concise."""


def run_sre_agent(
    task: str,
    *,
    on_event: Callable[[dict[str, Any]], None] | None = None,
    max_iterations: int = 8,
) -> str:
    """Run SRE Agent sub-loop for unknown / LLM-required faults."""
    tools = [
        get_tool("read_metrics"),
        get_tool("read_logs"),
        get_tool("read_k8s_events"),
        get_tool("read_k8s_config"),
        get_tool("set_resource_limits"),
        get_tool("restart_deployment"),
        get_tool("patch_env"),
        get_tool("cert_renew"),
        get_tool("disk_cleanup"),
        get_tool("health_check"),
    ]
    tools = [t for t in tools if t is not None]

    agent = Agent(
        tools=tools,
        system_prompt=SRE_SYSTEM_PROMPT,
        max_iterations=max_iterations,
        on_event=on_event,
        quiet_console=False,
    )
    return agent.run(task)
