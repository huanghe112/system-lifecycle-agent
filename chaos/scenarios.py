"""Fault scenario definitions — the inject/revert contract for each fault type.

v2: Full class-based Chaos Scenarios with Recovery Contracts & Scoring Hooks.

Each ChaosScenario MUST define:
  - inject(sandbox)      → InjectionResult (evidence + alert)
  - detect(metrics, logs) → bool (did the fault manifest?)
  - expected_recovery()   → RecoveryContract (what tools should fix it)
  - cleanup(sandbox)      → None (revert sandbox to clean state)

A RecoveryContract tells the SRE Agent what toolchain is expected —
if SRE's actual tool calls match the contract, recovery was "correct".
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


# ------------------------------------------------------------------ data types

@dataclass
class InjectionResult:
    success: bool
    alert: dict[str, Any]
    detail: str = ""
    mock_metrics: dict[str, Any] = field(default_factory=dict)
    mock_logs: str = ""


@dataclass
class RecoveryContract:
    """Expected SRE tool chain for this fault.

    tools: ordered list of tool names SRE Agent SHOULD call.
    primary_action: the one tool that actually fixes it.
    undo: how to revert the fix (for rollback).
    """
    tools: list[str]
    primary_action: str
    undo: dict[str, Any] = field(default_factory=dict)


@dataclass
class ScoringHook:
    """Data pushed to Scoring Engine after each run.

    blast_radius: "service-only" | "namespace" | "cluster"
    min_recovery_s: best-case recovery time (lower bound)
    expected_fix_type: "rule" (deterministic) | "llm" (needs Agent)
    """
    blast_radius: str = "service-only"
    min_recovery_s: float = 1.0
    expected_fix_type: str = "rule"


# ------------------------------------------------------------------ base class

class ChaosScenario(ABC):
    """One fault injection scenario — full lifecycle."""

    id: str
    name: str
    description: str
    severity: str  # "critical" | "warning"
    wait_s: int

    # ---------- contract ----------
    @abstractmethod
    def inject(self, sandbox: Any = None) -> InjectionResult: ...

    @abstractmethod
    def detect(self, metrics: dict, logs: str) -> bool:
        """Check if the injected fault actually manifested in observability data."""
        ...

    @abstractmethod
    def expected_recovery(self) -> RecoveryContract: ...

    @abstractmethod
    def cleanup(self, sandbox: Any = None) -> None: ...

    def scoring_hook(self) -> ScoringHook:
        return ScoringHook(expected_fix_type="rule")


# ------------------------------------------------------------------ OOM ----------
class OOMScenario(ChaosScenario):
    id = "oom"
    name = "OOMKilled"
    description = "Memory exhaustion → pod OOMKilled by kernel"
    severity = "critical"
    wait_s = 30

    def inject(self, sandbox: Any = None) -> InjectionResult:
        return InjectionResult(
            success=True,
            detail="Set container memory limit to 256Mi → workload exceeds → OOMKilled",
            alert={
                "source": "chaos-agent",
                "name": "PodOOMKilled",
                "severity": "critical",
                "summary": "Pod app OOMKilled: memory usage 99.6% of 256Mi limit. Container restarted.",
                "labels": {"fault_type": "oom", "target": "app"},
                "raw": {},
            },
            mock_metrics={"memory_usage_pct": 99.6, "memory_limit_mb": 256},
            mock_logs="[ERROR] MemoryError: container exceeded memory limit 256Mi\n[ERROR] OOMKilled — process terminated by kernel",
        )

    def detect(self, metrics: dict, logs: str) -> bool:
        return "oom" in logs.lower() or "memoryerror" in logs.lower()

    def expected_recovery(self) -> RecoveryContract:
        return RecoveryContract(
            tools=["read_metrics", "set_resource_limits", "restart_deployment", "health_check"],
            primary_action="set_resource_limits",
            undo={"action": "set_resource_limits", "resource": "deployment/app", "memory": "256Mi"},
        )

    def cleanup(self, sandbox: Any = None) -> None:
        pass


# ------------------------------------------------------------------ PORT ----------
class PortConflictScenario(ChaosScenario):
    id = "port_conflict"
    name = "Port Conflict"
    description = "Stale container holds port 8000 — new deployment can't bind"
    severity = "warning"
    wait_s = 15

    def inject(self, sandbox: Any = None) -> InjectionResult:
        return InjectionResult(
            success=True,
            detail="Port 8000 occupied by stale container → new deployment can't bind",
            alert={
                "source": "chaos-agent",
                "name": "PortConflict",
                "severity": "warning",
                "summary": "Port 8000 is already allocated. New container failed to start.",
                "labels": {"fault_type": "port_conflict", "target": "app", "port": "8000"},
                "raw": {},
            },
        )

    def detect(self, metrics: dict, logs: str) -> bool:
        return "port" in logs.lower() and ("already" in logs.lower() or "allocated" in logs.lower())

    def expected_recovery(self) -> RecoveryContract:
        return RecoveryContract(
            tools=["read_k8s_events", "health_check"],
            primary_action="restart_deployment",
        )

    def cleanup(self, sandbox: Any = None) -> None:
        pass

    def scoring_hook(self) -> ScoringHook:
        return ScoringHook(blast_radius="service-only", min_recovery_s=0.5)


# ------------------------------------------------------------------ CONFIG ----------
class ConfigErrorScenario(ChaosScenario):
    id = "config_error"
    name = "Config Error"
    description = "Wrong DB_HOST env var → connection refused → crash"
    severity = "warning"
    wait_s = 30

    def inject(self, sandbox: Any = None) -> InjectionResult:
        return InjectionResult(
            success=True,
            detail="Env var DB_HOST set to invalid '127.0.0.99:9999' → connection refused",
            alert={
                "source": "chaos-agent",
                "name": "ConfigError",
                "severity": "warning",
                "summary": "Application crash: DB_HOST=127.0.0.99:9999 — connection refused.",
                "labels": {"fault_type": "config_error", "target": "app", "env_var": "DB_HOST"},
                "raw": {},
            },
            mock_logs="[ERROR] psycopg2.OperationalError: could not connect to 127.0.0.99:9999\n[FATAL] Database connection failed — check DB_HOST",
        )

    def detect(self, metrics: dict, logs: str) -> bool:
        return "connection refused" in logs.lower() or "db_host" in logs.lower()

    def expected_recovery(self) -> RecoveryContract:
        return RecoveryContract(
            tools=["read_logs", "read_k8s_config", "patch_env", "restart_deployment", "health_check"],
            primary_action="patch_env",
            undo={"action": "patch_env", "resource": "deployment/app", "env_name": "DB_HOST", "env_value": "127.0.0.99:9999"},
        )

    def cleanup(self, sandbox: Any = None) -> None:
        pass


# ------------------------------------------------------------------ CPU ----------
class CPUThrottleScenario(ChaosScenario):
    id = "cpu_throttle"
    name = "CPU Throttling"
    description = "CPU limit too low (100m) → throttling → latency spike → 5xx errors"
    severity = "warning"
    wait_s = 30

    def inject(self, sandbox: Any = None) -> InjectionResult:
        return InjectionResult(
            success=True,
            detail="Set CPU limit to 100m (0.1 core) → throttling → latency spike",
            alert={
                "source": "chaos-agent",
                "name": "CPUThrottling",
                "severity": "warning",
                "summary": "Container CPU throttled: usage 100m/100m limit. 5xx errors increasing.",
                "labels": {"fault_type": "cpu_throttle", "target": "app"},
                "raw": {},
            },
            mock_metrics={"cpu_usage_pct": 100.0, "cpu_limit_m": 100, "avg_latency_ms": 4500},
            mock_logs="[WARN]  request processing time exceeded 3s threshold\n[ERROR] 503 Service Unavailable — upstream timeout",
        )

    def detect(self, metrics: dict, logs: str) -> bool:
        return "throttl" in logs.lower() or "503" in logs or metrics.get("cpu_usage_pct", 0) > 90

    def expected_recovery(self) -> RecoveryContract:
        return RecoveryContract(
            tools=["read_metrics", "read_logs", "set_resource_limits", "restart_deployment", "health_check"],
            primary_action="set_resource_limits",
            undo={"action": "set_resource_limits", "resource": "deployment/app", "cpu": "100m"},
        )

    def cleanup(self, sandbox: Any = None) -> None:
        pass


# ------------------------------------------------------------------ DISK ----------
class DiskFullScenario(ChaosScenario):
    id = "disk_full"
    name = "Disk Full"
    description = "Disk usage > 90% → application can't write logs/temp files"
    severity = "warning"
    wait_s = 30

    def inject(self, sandbox: Any = None) -> InjectionResult:
        return InjectionResult(
            success=True,
            detail="Disk usage 95% on /dev/sda1 — application can't write logs/temp files",
            alert={
                "source": "chaos-agent",
                "name": "DiskPressure",
                "severity": "warning",
                "summary": "Node disk usage 95% on /dev/sda1. Application writes failing.",
                "labels": {"fault_type": "disk_full", "target": "node-01"},
                "raw": {},
            },
            mock_metrics={"disk_usage_pct": 95.0, "disk_total_gb": 100, "disk_available_gb": 5},
            mock_logs="[ERROR] OSError: [Errno 28] No space left on device\n[FATAL] Cannot write to transaction log",
        )

    def detect(self, metrics: dict, logs: str) -> bool:
        return "no space" in logs.lower() or metrics.get("disk_usage_pct", 0) > 90

    def expected_recovery(self) -> RecoveryContract:
        return RecoveryContract(
            tools=["read_metrics", "disk_cleanup", "health_check"],
            primary_action="disk_cleanup",
        )

    def cleanup(self, sandbox: Any = None) -> None:
        pass


# ------------------------------------------------------------------ UNKNOWN ----------
class UnknownCrashScenario(ChaosScenario):
    id = "unknown_crash"
    name = "Unknown CrashLoop"
    description = "CrashLoopBackOff with no known pattern — forces LLM Agent diagnosis"
    severity = "critical"
    wait_s = 60

    def inject(self, sandbox: Any = None) -> InjectionResult:
        return InjectionResult(
            success=True,
            detail="CrashLoopBackOff with no known pattern in logs — forces LLM diagnosis",
            alert={
                "source": "chaos-agent",
                "name": "CrashLoopBackOff",
                "severity": "critical",
                "summary": "Pod app in CrashLoopBackOff with unknown exit code 137. Root cause unclear.",
                "labels": {"fault_type": "unknown_crash", "target": "app"},
                "raw": {},
            },
            mock_logs="[ERROR] Signal 11 (SIGSEGV) — segmentation fault at 0x7f8a0000\n[ERROR] Core dump written to /tmp/core.app.1234\n[ERROR] No matching handler for signal",
        )

    def detect(self, metrics: dict, logs: str) -> bool:
        return "sigsegv" in logs.lower() or "segmentation fault" in logs.lower()

    def expected_recovery(self) -> RecoveryContract:
        return RecoveryContract(
            tools=["read_logs", "read_k8s_events", "read_k8s_config"],
            primary_action="",  # LLM decides
        )

    def cleanup(self, sandbox: Any = None) -> None:
        pass

    def scoring_hook(self) -> ScoringHook:
        return ScoringHook(blast_radius="service-only", min_recovery_s=5.0, expected_fix_type="llm")


# ------------------------------------------------------------------ Scenario Registry

class ScenarioRegistry:
    """Central registry of all Chaos Scenarios.

    NOT a flat dict. A proper typed registry that knows how to:
      - list all scenarios
      - get by id
      - iterate in difficulty order
      - validate a scenario exists
    """

    def __init__(self):
        self._scenarios: dict[str, ChaosScenario] = {}

    def register(self, scenario: ChaosScenario) -> None:
        if scenario.id in self._scenarios:
            raise ValueError(f"Scenario id conflict: {scenario.id!r}")
        self._scenarios[scenario.id] = scenario

    def get(self, scenario_id: str) -> ChaosScenario | None:
        return self._scenarios.get(scenario_id)

    def get_all(self) -> dict[str, ChaosScenario]:
        return dict(self._scenarios)

    def list_ids(self) -> list[str]:
        return sorted(self._scenarios.keys())

    def by_severity(self, severity: str) -> list[ChaosScenario]:
        return [s for s in self._scenarios.values() if s.severity == severity]

    def __contains__(self, scenario_id: str) -> bool:
        return scenario_id in self._scenarios

    def __iter__(self):
        return iter(self._scenarios.values())

    def __len__(self) -> int:
        return len(self._scenarios)


# ------------------------------------------------------------------ build registry

def build_registry() -> ScenarioRegistry:
    """Create and populate the scenario registry.

    Each ChaosScenario subclass is instantiated once and registered.
    This is the "SCENARIOS dict" equivalent, but typed and lifecycle-aware.
    """
    reg = ScenarioRegistry()
    reg.register(OOMScenario())
    reg.register(PortConflictScenario())
    reg.register(ConfigErrorScenario())
    reg.register(CPUThrottleScenario())
    reg.register(DiskFullScenario())
    reg.register(UnknownCrashScenario())
    return reg
