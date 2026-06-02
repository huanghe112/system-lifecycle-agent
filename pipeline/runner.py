"""Pipeline runner — execute stages in order, rollback on failure."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Callable

from .context import IncidentContext
from .events import wrap_callback
from .stage import Stage, StageFailed


@dataclass
class PipelineResult:
    status: str
    completed_stages: list[str]
    failed_stage: str | None
    error: str | None
    duration_s: float
    ctx: IncidentContext


class Pipeline:
    def __init__(self, name: str, stages: list[Stage], description: str = ""):
        self.name = name
        self.description = description
        self.stages = stages

    def execute(self, ctx: IncidentContext, on_event: Callable[[dict[str, Any]], None] | None = None) -> PipelineResult:
        emit = wrap_callback(on_event)
        emit("pipeline_start", pipeline=self.name, stages=[{"name": s.name} for s in self.stages])
        start = time.time()
        executed: list[Stage] = []

        try:
            for stage in self.stages:
                stage.execute(ctx, emit)
                executed.append(stage)
        except StageFailed as e:
            duration = round(time.time() - start, 2)
            failed_name = executed[-1].name if executed else "unknown"
            self._rollback(executed, ctx, emit)
            emit("pipeline_done", pipeline=self.name, status="rolled_back", failed_stage=failed_name, error=str(e), duration_s=duration)
            return PipelineResult(status="rolled_back", completed_stages=list(ctx.completed_stages), failed_stage=failed_name, error=str(e), duration_s=duration, ctx=ctx)

        duration = round(time.time() - start, 2)
        emit("pipeline_done", pipeline=self.name, status="success", duration_s=duration, recovered=ctx.recovered)
        return PipelineResult(status="success", completed_stages=list(ctx.completed_stages), failed_stage=None, error=None, duration_s=duration, ctx=ctx)

    def _rollback(self, executed: list[Stage], ctx: IncidentContext, emit) -> None:
        for stage in reversed(executed):
            try:
                stage.rollback(ctx, emit)
                emit("stage_rolled_back", stage=stage.name)
            except Exception as e:
                emit("stage_log", stage=stage.name, level="error", message=f"rollback failed: {e}")
