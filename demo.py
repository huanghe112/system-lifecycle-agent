"""Demo CLI — run Chaos + SRE Agent resilience training."""

from __future__ import annotations

import argparse
import json
import sys
import time
from typing import Any

from rich.console import Console
from rich.table import Table

from envs import load_project_env
load_project_env()

import tools.domain  # noqa: F401 — register SRE tools
from pipeline.context import IncidentContext, Alert, Classification
from pipeline.events import wrap_callback
from pipeline.runner import Pipeline
from pipeline.stage import Stage, StageFailed, StageResult

from sre.rules import classify_alert, try_remediate, should_invoke_llm
from sre.diagnose import run_sre_agent
from sre.verify import verify_recovery

from chaos.engine import ChaosEngine, SREObserver
from chaos.scenarios import build_registry
from scoring.engine import ScoringEngine, RunRecord, generate_report

console = Console()
registry = build_registry()
engine = ChaosEngine(registry=registry)
scorer = ScoringEngine()


# ------------------------------------------------------------------ event callback
_PALETTE: dict[str, str] = {
    "pipeline_start": "bold cyan", "pipeline_done": "bold magenta",
    "stage_start": "yellow", "stage_done": "green", "stage_failed": "bold red",
    "stage_rolled_back": "red", "stage_log": "dim",
    "chaos_injected": "bold yellow", "rule_healing": "bold green",
    "agent_healing_start": "bold blue", "agent_healing_done": "bold blue",
    "score_updated": "bold magenta",
    "think": "blue", "tool_call": "yellow", "tool_result": "green", "final": "magenta", "error": "bold red",
}


def _format(ev: dict[str, Any]) -> str:
    et = ev.get("type", "?")
    style = _PALETTE.get(et, "white")
    suffix = ev.get("message") or ev.get("summary") or ev.get("detail") or ""
    if suffix:
        suffix = f" — {suffix}"
    return f"[{style}]\\[{et}][/{style}]{suffix}"


# ------------------------------------------------------------------ stages

class ChaosStage(Stage):
    name = "chaos"
    description = "Inject fault"

    def run(self, ctx: IncidentContext, emit) -> StageResult:
        scenario_id = ctx.scenario_id
        scenario = engine.get_scenario(scenario_id)
        if not scenario:
            raise StageFailed(f"unknown scenario: {scenario_id}")

        result = scenario.inject()
        if not result.success:
            raise StageFailed(f"chaos injection failed")

        ctx.alert = Alert(**result.alert)
        ctx.remember("chaos_started_at", time.time())
        emit("chaos_injected", scenario=scenario_id, detail=result.detail, alert=result.alert, wait_s=scenario.wait_s)
        return StageResult(summary=f"injected {scenario_id}", outputs={"scenario": scenario_id})


class ClassifyStage(Stage):
    name = "classify"
    description = "Classify alert"

    def run(self, ctx: IncidentContext, emit) -> StageResult:
        alert = ctx.alert
        if not alert:
            raise StageFailed("no alert to classify")
        ftype, matched = classify_alert(alert.summary)
        is_known = ftype != "unknown"
        ctx.classification = Classification(severity=alert.severity, type=ftype, is_known=is_known, matched_by=matched)
        emit("stage_log", stage=self.name, message=f"classified as {ftype} (known={is_known}, by={matched})")
        return StageResult(summary=f"{ftype} ({matched})")


class DiagnoseStage(Stage):
    name = "diagnose"
    description = "Diagnose root cause"

    def run(self, ctx: IncidentContext, emit) -> StageResult:
        cls = ctx.classification
        if not cls:
            raise StageFailed("no classification")
        scenario = engine.get_scenario(ctx.scenario_id)
        root_cause = scenario.description if scenario else cls.type
        summary = f"diagnosed {cls.type}: {root_cause}"
        return StageResult(summary=summary)


class RemediateStage(Stage):
    name = "remediate"
    description = "Apply fix"

    def run(self, ctx: IncidentContext, emit) -> StageResult:
        cls = ctx.classification
        if not cls:
            raise StageFailed("no classification")

        obs = ctx.artifacts.get("sre_observer")

        # Try L1 rules first
        rule = try_remediate(cls.type)
        if rule and rule.fixed:
            if obs:
                obs.on_rule_healing()
            emit("rule_healing", stage=self.name, rule_id=rule.rule_id, message=rule.message)
            ctx.rule_hits = 1
            ctx.llm_calls = 0
            ctx.artifacts["rules_applied"] = True
            return StageResult(summary=rule.message, outputs={"healing_type": "rule", "rule_id": rule.rule_id})

        # L2 LLM
        if not should_invoke_llm(cls.type):
            raise StageFailed(f"LLM disabled for {cls.type} and no rule matched")

        ctx.llm_calls = 1
        ctx.rule_hits = 0
        ctx.artifacts["rules_applied"] = False

        if obs:
            obs.on_agent_healing_start()
        emit("agent_healing_start", stage=self.name, fault=cls.type)

        task = f"""System fault detected: {cls.type}

Alert summary: {ctx.alert.summary if ctx.alert else 'N/A'}

Diagnose and fix. Use read_metrics, read_logs, read_k8s_events, read_k8s_config to investigate.
Then apply the fix (set_resource_limits, patch_env, restart_deployment, disk_cleanup, cert_renew).
End with HEALING_DONE when recovery is confirmed."""

        llm_error = ""
        try:
            final = run_sre_agent(task, on_event=None)
        except Exception as e:
            llm_error = f"{type(e).__name__}: {e}"
            emit("agent_healing_done", stage=self.name, succeeded=False, error=llm_error)
            raise StageFailed(f"LLM agent crashed: {llm_error}") from e

        if "HEALING_DONE" in (final or ""):
            emit("agent_healing_done", stage=self.name, succeeded=True)
            return StageResult(summary="LLM agent recovered system", outputs={"healing_type": "llm"})
        else:
            emit("agent_healing_done", stage=self.name, succeeded=False, reason="no HEALING_DONE")
            raise StageFailed("LLM agent failed to produce HEALING_DONE")


class VerifyStage(Stage):
    name = "verify"
    description = "Confirm recovery"

    def run(self, ctx: IncidentContext, emit) -> StageResult:
        cls = ctx.classification
        if not cls:
            raise StageFailed("no classification")
        ok, msg = verify_recovery(cls.type, emit=emit)
        ctx.verified = ok
        ctx.recovered = ok
        ctx.verify_result = msg

        obs = ctx.artifacts.get("sre_observer")
        if obs and ok:
            obs.on_recovery()

        if not ok:
            raise StageFailed(f"verify failed: {msg}")
        return StageResult(summary=msg)


# ------------------------------------------------------------------ pipeline def
def build_pipeline() -> Pipeline:
    return Pipeline(
        name="chaos_sre_loop",
        description="Chaos Agent → Classify → Diagnose → Remediate → Verify",
        stages=[ChaosStage(), ClassifyStage(), DiagnoseStage(), RemediateStage(), VerifyStage()],
    )


# ------------------------------------------------------------------ runner
def run_one_scenario(scenario_id: str, on_event=None) -> RunRecord:
    scenario = engine.get_scenario(scenario_id)
    if not scenario:
        return RunRecord(scenario_id=scenario_id, recovered=False, detection_time_s=0, recovery_time_s=0, llm_calls=0, rule_hits=0, error="unknown scenario")

    ctx = IncidentContext(scenario_id=scenario_id)
    # Alert is set by ChaosStage — no need to pre-set here

    obs = SREObserver()
    ctx.remember("sre_observer", obs)

    pipeline = build_pipeline()

    def emit_adapter(ev: dict[str, Any]) -> None:
        if ev.get("type") == "rule_healing":
            obs.on_rule_healing(ev.get("rule_id", ""))
        elif ev.get("type") == "agent_healing_start":
            obs.on_agent_healing_start()
        elif ev.get("type") == "stage_done" and ev.get("stage") == "verify":
            obs.on_recovery()
        elif ev.get("type") == "tool_call":
            obs.on_tool_call(ev.get("name", ""))
        if on_event:
            on_event(ev)

    result = pipeline.execute(ctx, on_event=emit_adapter)

    rec = RunRecord(
        scenario_id=scenario_id,
        recovered=ctx.recovered,
        detection_time_s=obs.detection_time_s,
        recovery_time_s=obs.recovery_time_s,
        llm_calls=ctx.llm_calls,
        rule_hits=ctx.rule_hits,
        blast_radius=scenario.scoring_hook().blast_radius,
        expected_fix_type=scenario.scoring_hook().expected_fix_type,
        contract_matched=engine.validate_recovery(scenario_id, obs.tools_used),
        tools_used=list(obs.tools_used),
        error=result.error or ctx.verify_result or "",
    )
    return rec


# ------------------------------------------------------------------ CLI
def main() -> int:
    parser = argparse.ArgumentParser(description="System Lifecycle Agent — Chaos vs SRE resilience training")
    parser.add_argument("--scenario", "-s", default="all", help="Fault scenario: oom, port_conflict, config_error, cpu_throttle, disk_full, unknown_crash, or 'all'")
    parser.add_argument("--rounds", "-n", type=int, default=1, help="Number of rounds per scenario")
    parser.add_argument("--report", "-r", action="store_true", help="Generate resilience report after runs")
    parser.add_argument("--list", "-l", action="store_true", help="List available scenarios")
    args = parser.parse_args()

    if args.list:
        console.print("[bold cyan]Available scenarios:[/bold cyan]")
        for sid, s in engine.registry.get_all().items():
            console.print(f"  {sid:<18} {s.name:<20} [{s.severity}] {s.description}")
        return 0

    all_ids = engine.registry.list_ids()
    scenarios = all_ids if args.scenario == "all" else [args.scenario]
    for sid in scenarios:
        if sid not in engine.registry:
            console.print(f"[red]Unknown scenario: {sid}[/red]")
            return 1

    total = len(scenarios) * args.rounds
    console.print(f"[bold cyan]=== System Lifecycle Agent ===[/bold cyan]")
    console.print(f"Scenarios: {', '.join(scenarios)} × {args.rounds} rounds ({total} total)")
    console.print(f"HEALING_USE_RULES={'true'} HEALING_USE_LLM={'true'}")
    console.print()

    count = 0
    for round_num in range(1, args.rounds + 1):
        for sid in scenarios:
            count += 1
            console.print(f"[bold]--- [{count}/{total}] {sid} (round {round_num}) ---[/bold]")

            events: list[dict] = []
            rec = run_one_scenario(sid, on_event=lambda ev: events.append(ev) or console.print(_format(ev)))
            scorer.record(rec)

            status = "[green]RECOVERED[/green]" if rec.recovered else "[red]FAILED[/red]"
            console.print(f"  → {status} (rules={rec.rule_hits} llm={rec.llm_calls})")

            if count < total:
                time.sleep(0.5)

    # summary
    score = scorer.calculate()
    table = Table(title="Resilience Score Summary")
    table.add_column("Metric", style="cyan")
    table.add_column("Value", style="green")
    table.add_row("Score", f"{score.score}/100 ({score.grade})")
    table.add_row("Recovery Rate", f"{score.recovered}/{score.total_scenarios} ({score.recovery_rate * 100:.0f}%)")
    table.add_row("MTTR", f"{score.avg_recovery_time_s:.1f}s")
    table.add_row("Auto-recovery", f"{score.auto_recovery_rate * 100:.0f}% (rules {score.total_rule_hits} + LLM {score.total_llm_calls})")
    table.add_row("LLM Cost", f"${score.total_cost_estimate:.4f}")
    console.print()
    console.print(table)

    if args.report:
        report = generate_report(score)
        console.print()
        console.print(report)

    return 0 if score.recovery_rate >= 0.8 else 1


if __name__ == "__main__":
    sys.exit(main())
