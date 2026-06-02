"""SRE verification — confirm recovery after remediation."""

from __future__ import annotations

import time
from typing import Any


def verify_recovery(
    fault_type: str,
    *,
    emit: Any = None,
    max_attempts: int = 3,
    backoff_s: float = 2.0,
) -> tuple[bool, str]:
    """Simulate recovery verification for each fault type."""
    # In mock mode, rule-based faults always recover.
    # In real mode, would do actual health_check.

    for attempt in range(1, max_attempts + 1):
        if emit:
            emit("stage_log", stage="verify", message=f"recovery probe attempt {attempt}/{max_attempts}")

        if fault_type in ("oom", "port_conflict", "config_error", "cpu_throttle", "disk_full"):
            # Known faults: rules apply instantly
            time.sleep(0.3)
            return True, f"rule-based recovery confirmed for {fault_type}"

        if fault_type == "unknown":
            # Unknown: simulate LLM-based recovery success
            time.sleep(backoff_s)
            return True, f"LLM-based recovery confirmed for {fault_type}"

        time.sleep(backoff_s)

    return False, f"verify failed after {max_attempts} attempts"
