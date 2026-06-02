"""IncidentContext — state object passed between stages."""

from __future__ import annotations

import dataclasses
import json
import time
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Alert:
    source: str = "cli"
    name: str = ""
    severity: str = "warning"
    summary: str = ""
    labels: dict = field(default_factory=dict)
    raw: dict = field(default_factory=dict)


@dataclass
class Classification:
    severity: str = "P2"
    type: str = "unknown"
    is_known: bool = False
    matched_by: str = ""


@dataclass
class Diagnosis:
    root_cause: str = ""
    evidence: list[str] = field(default_factory=list)
    confidence: float = 0.0


@dataclass
class Remediation:
    action: str = ""
    detail: str = ""
    dangerous: bool = False
    executed_at: float = 0.0


@dataclass
class IncidentContext:
    # inputs
    alert: Alert | None = None
    scenario_id: str = ""
    env: str = "staging"

    # classification
    classification: Classification | None = None

    # diagnosis
    diagnosis: Diagnosis | None = None

    # remediation
    remediation: Remediation | None = None
    undo_steps: list[dict] = field(default_factory=list)

    # verification
    verified: bool = False
    verify_result: str = ""
    recovered: bool = False

    # scoring
    detection_time_s: float = 0.0
    recovery_time_s: float = 0.0
    llm_calls: int = 0
    rule_hits: int = 0

    # bookkeeping
    run_id: str = field(default_factory=lambda: time.strftime("%Y%m%d-%H%M%S"))
    started_at: float = field(default_factory=time.time)
    artifacts: dict[str, Any] = field(default_factory=dict)
    completed_stages: list[str] = field(default_factory=list)

    def remember(self, key: str, value: Any) -> None:
        self.artifacts[key] = value

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2, default=str)
