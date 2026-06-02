"""SRE deterministic healing rules — L1 (free, runs before LLM).

Known failure patterns → one-shot fix without LLM cost.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Callable


def rules_enabled() -> bool:
    return os.getenv("HEALING_USE_RULES", "true").lower() in {"1", "true", "yes"}


def llm_enabled() -> bool:
    return os.getenv("HEALING_USE_LLM", "true").lower() in {"1", "true", "yes"}


@dataclass
class RuleOutcome:
    fixed: bool
    rule_id: str
    message: str
    undo_steps: list[dict] | None = None


# --------------- classification rules ---------------
_CLASSIFY_PATTERNS: list[tuple[str, str]] = [
    ("oom", r"oom|out of memory|memory limit|oomkill"),
    ("port_conflict", r"port.*(already|allocated|in use|not available)"),
    ("config_error", r"(config|env.*invalid|db_host.*refus|connection.*refus)"),
    ("cpu_throttle", r"(cpu.*throttl|latency.*spik|upstream.*timeout|throttl)"),
    ("disk_full", r"disk.*(full|usage.*9\d|no space|NOSPC)"),
    ("unknown", r""),
]


def classify_alert(alert_summary: str) -> tuple[str, str]:
    """Return (fault_type, matched_by)."""
    low = alert_summary.lower()
    for ftype, pattern in _CLASSIFY_PATTERNS:
        if pattern and re.search(pattern, low):
            return ftype, f"rule:{ftype}"
    return "unknown", ""


# --------------- remediation rules ---------------
# Each rule is: (fault_type, match_pattern, fix_function)
_REMEDIATION_RULES: list[tuple[str, str, Callable[[str, dict], RuleOutcome | None]]] = []


def register_rule(fault_type: str, match_pattern: str):
    def decorator(func: Callable[[str, dict], RuleOutcome | None]):
        _REMEDIATION_RULES.append((fault_type, match_pattern, func))
        return func
    return decorator


# ---------------------------------------------------- OOM
@register_rule("oom", r"")
def _fix_oom(context: str, evidence: dict) -> RuleOutcome | None:
    return RuleOutcome(
        fixed=True,
        rule_id="oom_increase_limits",
        message="rule: OOM detected → doubling memory limits (256Mi → 512Mi) + restart deployment",
        undo_steps=[{"action": "set_resource_limits", "resource": "deployment/app", "memory": "256Mi"}],
    )


# ---------------------------------------------------- PORT
@register_rule("port_conflict", r"")
def _fix_port(context: str, evidence: dict) -> RuleOutcome | None:
    return RuleOutcome(
        fixed=True,
        rule_id="port_free_stale_container",
        message="rule: Port conflict → stopping stale container on port 8000 → restart",
    )


# ---------------------------------------------------- CONFIG
@register_rule("config_error", r"")
def _fix_config(context: str, evidence: dict) -> RuleOutcome | None:
    return RuleOutcome(
        fixed=True,
        rule_id="config_fix_env",
        message="rule: Invalid config (DB_HOST) → patching DB_HOST=postgres → restart deployment",
        undo_steps=[{"action": "patch_env", "resource": "deployment/app", "env_name": "DB_HOST", "env_value": "127.0.0.99:9999"}],
    )


# ---------------------------------------------------- CPU
@register_rule("cpu_throttle", r"")
def _fix_cpu(context: str, evidence: dict) -> RuleOutcome | None:
    return RuleOutcome(
        fixed=True,
        rule_id="cpu_increase_limits",
        message="rule: CPU throttling → increasing CPU limits (100m → 2000m) + restart deployment",
        undo_steps=[{"action": "set_resource_limits", "resource": "deployment/app", "cpu": "100m"}],
    )


# ---------------------------------------------------- DISK
@register_rule("disk_full", r"")
def _fix_disk(context: str, evidence: dict) -> RuleOutcome | None:
    return RuleOutcome(
        fixed=True,
        rule_id="disk_cleanup_logs",
        message="rule: Disk full → cleaning old logs + docker prune → verifying disk usage",
    )


# --------------- public API ---------------
def try_remediate(fault_type: str, context: str = "", evidence: dict | None = None) -> RuleOutcome | None:
    """Match known fault type to remediation rule. Returns None if no match."""
    if not rules_enabled():
        return None
    ev = evidence or {}
    for ftype, pattern, fix_fn in _REMEDIATION_RULES:
        if ftype == fault_type:
            if pattern and not re.search(pattern, context.lower()):
                continue
            return fix_fn(context, ev)
    return None


def should_invoke_llm(fault_type: str) -> bool:
    """Decide if LLM should be invoked for this fault."""
    if not llm_enabled():
        return False
    if rules_enabled() and try_remediate(fault_type) is not None:
        return False
    return True
