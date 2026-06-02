"""Pipeline framework — DAG execution with retry & rollback."""

from .context import IncidentContext, Alert, Classification, Diagnosis, Remediation
from .events import EventEmitter, NoopEmitter, wrap_callback
from .stage import RetryPolicy, Stage, StageFailed, StageResult, TransientError
from .runner import Pipeline, PipelineResult

__all__ = [
    "IncidentContext", "Alert", "Classification", "Diagnosis", "Remediation",
    "Stage", "StageFailed", "StageResult", "RetryPolicy", "TransientError",
    "EventEmitter", "NoopEmitter", "wrap_callback",
    "Pipeline", "PipelineResult",
]
