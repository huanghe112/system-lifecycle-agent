"""Structured event types for the incident response pipeline."""

from __future__ import annotations

import time
from typing import Any, Callable, Protocol


PIPELINE_START = "pipeline_start"
PIPELINE_DONE = "pipeline_done"
STAGE_START = "stage_start"
STAGE_ATTEMPT = "stage_attempt"
STAGE_DONE = "stage_done"
STAGE_SKIPPED = "stage_skipped"
STAGE_FAILED = "stage_failed"
STAGE_ROLLED_BACK = "stage_rolled_back"
STAGE_LOG = "stage_log"

AGENT_THINK = "think"
AGENT_TOOL_CALL = "tool_call"
AGENT_TOOL_RESULT = "tool_result"
AGENT_FINAL = "final"
AGENT_ERROR = "error"

CHAOS_INJECTED = "chaos_injected"
RULE_HEALING = "rule_healing"
AGENT_HEALING_START = "agent_healing_start"
AGENT_HEALING_DONE = "agent_healing_done"
SCORE_UPDATED = "score_updated"


class EventEmitter(Protocol):
    def __call__(self, event_type: str, /, **data: Any) -> None: ...


class NoopEmitter:
    def __call__(self, event_type: str, /, **data: Any) -> None:
        return None


def wrap_callback(cb: Callable[[dict[str, Any]], None] | None) -> EventEmitter:
    if cb is None:
        return NoopEmitter()
    def emitter(event_type: str, /, **data: Any) -> None:
        payload = {"type": event_type, "ts": round(time.time(), 3), **data}
        try:
            cb(payload)
        except Exception:
            pass
    return emitter
