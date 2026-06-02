"""Stage base class + retry / failure types."""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from .context import IncidentContext
from .events import EventEmitter, NoopEmitter


class StageFailed(Exception):
    """Hard failure."""


class TransientError(StageFailed):
    """Soft failure — eligible for retry."""


@dataclass
class StageResult:
    outputs: dict[str, Any] = field(default_factory=dict)
    summary: str = ""
    duration_s: float = 0.0


@dataclass
class RetryPolicy:
    max_attempts: int = 1
    backoff_seconds: float = 2.0
    backoff_multiplier: float = 2.0
    retry_on: tuple[type[Exception], ...] = (TransientError,)

    def sleep_before(self, attempt: int) -> float:
        if attempt <= 1:
            return 0.0
        return self.backoff_seconds * (self.backoff_multiplier ** (attempt - 2))


class Stage(ABC):
    name: str = "stage"
    description: str = ""
    retry_policy: RetryPolicy = RetryPolicy()

    def can_skip(self, ctx: IncidentContext) -> tuple[bool, str]:
        return False, ""

    @abstractmethod
    def run(self, ctx: IncidentContext, emit: EventEmitter) -> StageResult: ...

    def rollback(self, ctx: IncidentContext, emit: EventEmitter) -> None:
        return None

    def execute(self, ctx: IncidentContext, emit: EventEmitter | None = None) -> StageResult:
        emit = emit or NoopEmitter()
        skip, reason = self.can_skip(ctx)
        if skip:
            emit("stage_skipped", stage=self.name, reason=reason)
            return StageResult(summary=f"skipped: {reason}")

        emit("stage_start", stage=self.name, description=self.description)
        last_err: Exception | None = None
        start = time.time()
        for attempt in range(1, self.retry_policy.max_attempts + 1):
            if attempt > 1:
                time.sleep(self.retry_policy.sleep_before(attempt))
            emit("stage_attempt", stage=self.name, attempt=attempt)
            try:
                result = self.run(ctx, emit)
                result.duration_s = round(time.time() - start, 2)
                emit("stage_done", stage=self.name, outputs=result.outputs, summary=result.summary, duration_s=result.duration_s)
                ctx.completed_stages.append(self.name)
                return result
            except self.retry_policy.retry_on as e:
                last_err = e
                continue
            except StageFailed as e:
                emit("stage_failed", stage=self.name, error=str(e))
                raise
            except Exception as e:
                emit("stage_failed", stage=self.name, error=str(e))
                raise StageFailed(f"{self.name}: {type(e).__name__}: {e}") from e

        emit("stage_failed", stage=self.name, error=f"exhausted retries: {last_err}")
        raise StageFailed(f"{self.name}: exhausted retries: {last_err}")
