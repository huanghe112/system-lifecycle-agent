"""Agent — ReAct loop with LLM + tools + trace."""

from __future__ import annotations

import json
import os
from typing import Any, Callable

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel

from .llm import LLMClient
from .tool import Tool, get_tool, get_tools
from .trace import Trace

console = Console()

DEFAULT_SYSTEM_PROMPT = """You are an SRE AI agent diagnosing and fixing system failures.

Rules:
1. Read evidence FIRST (metrics, logs, events, config) — never guess.
2. Identify root cause in one sentence, then apply the smallest fix.
3. For known failure patterns, apply the matching remediation directly.
4. For unknown failures, use diagnostic tools to build a hypothesis.
5. Do NOT run exploratory shell commands unless necessary.
6. When done, end with HEALING_DONE.
7. Be concise."""

_MAX_TOOL_OUTPUT_CHARS = 4000


class Agent:
    def __init__(
        self,
        llm: LLMClient | None = None,
        tools: list[Tool] | None = None,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
        max_iterations: int | None = None,
        runs_dir: str = "runs",
        on_event: Callable[[dict[str, Any]], None] | None = None,
        quiet_console: bool = False,
    ):
        self.llm = llm or LLMClient()
        self.tools = tools if tools is not None else get_tools()
        self.system_prompt = system_prompt
        self.max_iterations = max_iterations or int(os.getenv("AGENT_MAX_ITERATIONS", "15"))
        self.trace = Trace(runs_dir=runs_dir)
        self.on_event = on_event
        self.quiet_console = quiet_console

    def _emit(self, event_type: str, **data: Any) -> None:
        self.trace.write(event_type, data)
        if self.on_event:
            try:
                self.on_event({"type": event_type, **data})
            except Exception:
                pass

    def _say(self, *args: Any, **kwargs: Any) -> None:
        if not self.quiet_console:
            console.print(*args, **kwargs)

    def run(self, user_input: str) -> str:
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": user_input},
        ]
        self._emit("start", task_id=self.trace.task_id, content=user_input)
        self._say(Panel(user_input, title="[bold cyan]SRE Agent[/bold cyan]"))

        tool_schemas = [t.to_openai_schema() for t in self.tools] or None

        for step in range(1, self.max_iterations + 1):
            try:
                response = self.llm.chat(messages, tools=tool_schemas)
            except Exception as e:
                err = f"LLM call failed: {type(e).__name__}: {e}"
                self._emit("error", step=step, message=err)
                self._say(f"[red]{err}[/red]")
                return err

            msg = response.choices[0].message
            assistant_msg: dict[str, Any] = {"role": "assistant", "content": msg.content}
            if msg.tool_calls:
                assistant_msg["tool_calls"] = [
                    {"id": tc.id, "type": "function", "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                    for tc in msg.tool_calls
                ]
            messages.append(assistant_msg)

            if msg.content:
                self._emit("think", step=step, content=msg.content)
                self._say(f"[blue][step {step} · think][/blue] {msg.content}")

            if not msg.tool_calls:
                final = msg.content or ""
                self._emit("final", step=step, content=final)
                self._say(Panel(Markdown(final) if final else "(empty)", title="[bold green]Final Answer[/bold green]"))
                self._emit("done", task_id=self.trace.task_id)
                return final

            for tc in msg.tool_calls:
                name = tc.function.name
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}

                self._emit("tool_call", step=step, name=name, args=args)
                self._say(f"[yellow][step {step} · tool][/yellow] {name}({json.dumps(args, ensure_ascii=False)})")

                tool_obj = get_tool(name)
                if tool_obj is None:
                    result = f"[Error] Unknown tool: {name}"
                else:
                    result = tool_obj.run(args)

                if len(result) > _MAX_TOOL_OUTPUT_CHARS:
                    result = result[:_MAX_TOOL_OUTPUT_CHARS] + f"\n... [truncated, total {len(result)} chars]"

                self._emit("tool_result", step=step, name=name, result=result)
                preview = result[:500] + "..." if len(result) > 500 else result
                self._say(f"[green][result][/green] {preview}")

                messages.append({"role": "tool", "tool_call_id": tc.id, "content": result})

        msg_text = f"[Agent] Reached max_iterations={self.max_iterations} without a final answer."
        self._emit("error", message=msg_text)
        self._emit("done", task_id=self.trace.task_id)
        self._say(f"[red]{msg_text}[/red]")
        return msg_text
