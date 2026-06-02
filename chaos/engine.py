"""Chaos Engine v2 — class-based injection engine with Recovery Contracts & Scoring Hooks.

Chaos Agent does NOT call LLM. It's a deterministic injection engine that:
  1. Takes a ChaosScenario from the ScenarioRegistry
  2. Calls scenario.inject(sandbox) → InjectionResult
  3. Waits for SRE Agent to detect and recover
  4. Validates recovery against scenario.expected_recovery()
  5. Feeds scoring data via scenario.scoring_hook()

Upgrades from v1:
  - Scenarios are proper classes, not dicts of lambdas
  - RecoveryContract tells SRE what tool chain is expected
  - ScoringHook feeds blast_radius / min_recovery_s into scoring
  - SREObserver now validates tool calls against contract
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from .scenarios import (
    ChaosScenario,
    InjectionResult,
    RecoveryContract,
    ScoringHook,
    ScenarioRegistry,
    build_registry,
)


@dataclass
class ChaosRun:
    scenario_id: str
    round_num: int
    injected_at: float = 0.0
    injection_ok: bool = False
    injection_result: InjectionResult | None = None
    error: str = ""


@dataclass
class ChaosResult:
    scenario_id: str
    injected: bool
    detected: bool
    recovered: bool
    detection_time_s: float
    recovery_time_s: float
    llm_calls: int
    rule_hits: int
    blast_radius: str = "service-only"
    expected_fix_type: str = "rule"
    contract_matched: bool = False
    error: str = ""


class ChaosEngine:
    """Inject faults from the ScenarioRegistry, then observe SRE response."""

    def __init__(self, registry: ScenarioRegistry | None = None, scenario_ids: list[str] | None = None):
        self.registry = registry or build_registry()
        if scenario_ids and "all" not in scenario_ids:
            self.active = [self.registry.get(sid) for sid in scenario_ids if self.registry.get(sid)]
        else:
            self.active = list(self.registry)

    def get_scenario(self, scenario_id: str) -> ChaosScenario | None:
        return self.registry.get(scenario_id)

    def inject(self, scenario_id: str, sandbox: Any = None, emit=None) -> ChaosRun:
        """Inject a single fault into the sandbox. Returns ChaosRun with InjectionResult."""
        scenario = self.registry.get(scenario_id)
        if not scenario:
            return ChaosRun(scenario_id=scenario_id, round_num=0, error=f"Unknown scenario: {scenario_id}")

        run = ChaosRun(scenario_id=scenario_id, round_num=0)
        run.injected_at = time.time()

        try:
            result = scenario.inject(sandbox)
            run.injection_result = result
            run.injection_ok = result.success
            if not run.injection_ok:
                run.error = "injection returned success=false"
                return run

            if emit:
                emit(
                    "chaos_injected",
                    scenario=scenario_id,
                    detail=result.detail,
                    alert=result.alert,
                    wait_s=scenario.wait_s,
                    blast_radius=scenario.scoring_hook().blast_radius,
                )
        except Exception as e:
            run.error = str(e)

        return run

    def cleanup(self, scenario_id: str, sandbox: Any = None, emit=None) -> None:
        """After wait window, clean up injected fault and restore sandbox."""
        scenario = self.registry.get(scenario_id)
        if scenario:
            scenario.cleanup(sandbox)

    def validate_recovery(self, scenario_id: str, tools_used: list[str]) -> bool:
        """Check if the SRE Agent's tool call sequence matches the Recovery Contract."""
        scenario = self.registry.get(scenario_id)
        if not scenario:
            return False
        contract = scenario.expected_recovery()
        if not contract.primary_action:
            return False  # LLM-decided recovery — can't deterministically validate
        return contract.primary_action in tools_used


class SREObserver:
    """Watch SRE Agent's healing progress during the wait window.

    v2 additions:
      - Tracks which tools were called (for contract validation)
      - Separates detection time from recovery time
    """

    def __init__(self):
        self.rule_hits = 0
        self.llm_calls = 0
        self.tools_used: list[str] = []
        self._started = time.time()
        self._detected_at: float | None = None
        self._recovered_at: float | None = None

    def on_rule_healing(self, rule_id: str = "") -> None:
        self.rule_hits += 1
        self._detected_at = self._detected_at or time.time()

    def on_agent_healing_start(self) -> None:
        self.llm_calls += 1
        self._detected_at = self._detected_at or time.time()

    def on_tool_call(self, tool_name: str) -> None:
        self.tools_used.append(tool_name)

    def on_recovery(self) -> None:
        if self._recovered_at is None:
            self._recovered_at = time.time()

    @property
    def detection_time_s(self) -> float:
        ref = self._detected_at or time.time()
        return ref - self._started

    @property
    def recovery_time_s(self) -> float:
        if self._recovered_at is None:
            return 0.0
        return self._recovered_at - self._started

    @property
    def recovered(self) -> bool:
        return self._recovered_at is not None
