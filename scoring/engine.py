"""Scoring Engine — calculate system resilience scores from run history.

Dimensions:
  1. Recovery Rate (40%): recovered / attempted
  2. Response Speed (25%): baseline 60s, < 30s = perfect
  3. Auto-recovery Rate (20%): rule hits / total
  4. Cost Score (15%): fewer LLM calls = higher
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class RunRecord:
    scenario_id: str
    recovered: bool
    detection_time_s: float
    recovery_time_s: float
    llm_calls: int
    rule_hits: int
    blast_radius: str = "service-only"
    expected_fix_type: str = "rule"
    contract_matched: bool = False
    tools_used: list = field(default_factory=list)
    error: str = ""


@dataclass
class ResilienceScore:
    total_scenarios: int = 0
    recovered: int = 0
    recovery_rate: float = 0.0
    avg_detection_time_s: float = 0.0
    avg_recovery_time_s: float = 0.0
    auto_recovery_rate: float = 0.0
    total_llm_calls: int = 0
    total_rule_hits: int = 0
    total_cost_estimate: float = 0.0
    score: float = 0.0
    grade: str = "N/A"
    per_scenario: dict[str, dict[str, Any]] = field(default_factory=dict)
    records: list = field(default_factory=list)


class ScoringEngine:
    def __init__(self):
        self.records: list[RunRecord] = []

    def record(self, r: RunRecord) -> None:
        self.records.append(r)

    def calculate(self) -> ResilienceScore:
        if not self.records:
            return ResilienceScore()

        total = len(self.records)
        recovered = sum(1 for r in self.records if r.recovered)
        recovery_rate = recovered / total if total else 0.0

        rec = [r for r in self.records if r.recovered]
        avg_detection = sum(r.detection_time_s for r in rec) / len(rec) if rec else 0.0
        avg_recovery = sum(r.recovery_time_s for r in rec) / len(rec) if rec else 0.0

        total_rules = sum(r.rule_hits for r in self.records)
        total_llm = sum(r.llm_calls for r in self.records)
        auto_rate = total_rules / max(total_rules + total_llm, 1)

        cost_est = total_llm * 0.005

        # Composite score (0–100)
        recovery_score = recovery_rate * 40
        response_score = max(0, min(25, 30 - avg_recovery / 4)) if avg_recovery > 0 else 25
        auto_score = auto_rate * 20
        cost_score = max(0, 15 - min(total_llm / max(total, 1) * 15, 15))
        raw = recovery_score + response_score + auto_score + cost_score
        score = round(raw, 1)

        if score >= 85:
            grade = "优秀 Excellent"
        elif score >= 70:
            grade = "良好 Good"
        elif score >= 50:
            grade = "及格 Pass"
        else:
            grade = "待改进 Needs Work"

        # Per-scenario stats
        per: dict[str, dict[str, Any]] = {}
        for r in self.records:
            if r.scenario_id not in per:
                per[r.scenario_id] = {"total": 0, "recovered": 0, "avg_time_s": 0.0, "times": []}
            per[r.scenario_id]["total"] += 1
            if r.recovered:
                per[r.scenario_id]["recovered"] += 1
                per[r.scenario_id]["times"].append(r.recovery_time_s)
        for sid, stats in per.items():
            stats["rate"] = stats["recovered"] / stats["total"] if stats["total"] else 0
            stats["avg_time_s"] = sum(stats["times"]) / len(stats["times"]) if stats["times"] else 0

        return ResilienceScore(
            total_scenarios=total,
            recovered=recovered,
            recovery_rate=round(recovery_rate, 3),
            avg_detection_time_s=round(avg_detection, 1),
            avg_recovery_time_s=round(avg_recovery, 1),
            auto_recovery_rate=round(auto_rate, 3),
            total_llm_calls=total_llm,
            total_rule_hits=total_rules,
            total_cost_estimate=round(cost_est, 4),
            score=score,
            grade=grade,
            per_scenario=per,
            records=list(self.records),
        )


def generate_report(s: ResilienceScore) -> str:
    """Generate a Markdown resilience report."""
    lines = [
        "# 系统韧性评估报告",
        "",
        "## 概览",
        f"- **评分**：{s.score}/100（{s.grade}）",
        f"- **恢复率**：{s.recovered}/{s.total_scenarios}（{s.recovery_rate * 100:.0f}%）",
        f"- **平均修复时间 (MTTR)**：{s.avg_recovery_time_s:.1f}s",
        f"- **自动修复率**：{s.auto_recovery_rate * 100:.0f}%（规则 {s.total_rule_hits} 次 + LLM {s.total_llm_calls} 次）",
        f"- **LLM 预估成本**：${s.total_cost_estimate:.4f}",
        "",
    ]

    if s.per_scenario:
        lines.append("## 故障类型统计")
        lines.append("| 故障类型 | 注入 | 恢复 | 恢复率 | 平均耗时 |")
        lines.append("|---------|------|------|--------|---------|")
        for sid, stats in sorted(s.per_scenario.items()):
            lines.append(f"| {sid} | {stats['total']} | {stats['recovered']} | {stats['rate'] * 100:.0f}% | {stats['avg_time_s']:.1f}s |")
        lines.append("")

    # Failure analysis — explain WHY each failure happened
    failures = [r for r in s.records if not r.recovered]
    if failures:
        lines.append("## 失败分析")
        lines.append("| 故障 | 期望修复方式 | 实际修复方式 | 失败原因 |")
        lines.append("|------|------------|------------|---------|")
        for r in failures:
            actual = "LLM" if r.llm_calls > 0 else ("rule" if r.rule_hits > 0 else "none")
            reason = r.error or f"{r.expected_fix_type} agent not triggered (llm={r.llm_calls} rules={r.rule_hits})"
            lines.append(f"| {r.scenario_id} | {r.expected_fix_type} | {actual} | {reason} |")
        lines.append("")

    # Recommendations
    lines.append("## 改进建议")
    lines.append(f"1. **规则覆盖率**: {s.total_rule_hits}/{s.total_scenarios} 次规则命中（{s.auto_recovery_rate * 100:.0f}%）")

    unknown_fails = [r for r in s.records if r.scenario_id == "unknown_crash" and not r.recovered]
    if unknown_fails:
        lines.append(f"2. **unknown_crash 未闭环**: {len(unknown_fails)} 次失败 — 检查:\n"
                     "   -  `.env` 中 `DEEPSEEK_API_KEY` 是否已填入\n"
                     "   -  `HEALING_USE_LLM=true` 是否设置\n"
                     "   -  网络是否能访问 `api.deepseek.com`")

    if s.avg_recovery_time_s > 30:
        lines.append(f"3. **MTTR 偏高** ({s.avg_recovery_time_s:.1f}s) — 考虑优化检测心跳间隔")

    rule_fails = [r for r in s.records if r.expected_fix_type == "rule" and not r.recovered]
    if rule_fails:
        lines.append(f"4. **规则层漏修复**: {len(rule_fails)} 次已知故障未自动恢复 — 检查 `sre/rules.py` 规则覆盖")

    lines.append(f"5. **成本**: ${s.total_cost_estimate:.4f}（LLM 调用 {s.total_llm_calls} 次）；若 LLM 全关，0 成本")

    lines += [
        "",
        "## 评分细则",
        f"| 维度 | 权重 | 得分 | 说明 |",
        f"|------|------|------|------|",
        f"| 恢复率 | 40% | {s.recovery_rate * 40:.1f} | {s.recovered}/{s.total_scenarios} 恢复 |",
        f"| 响应速度 | 25% | {max(0, min(25, 30 - s.avg_recovery_time_s / 4)):.1f} | MTTR {s.avg_recovery_time_s:.1f}s |",
        f"| 自动化率 | 20% | {s.auto_recovery_rate * 20:.1f} | 规则 {s.total_rule_hits} + LLM {s.total_llm_calls} |",
        f"| 成本 | 15% | {max(0, 15 - min(s.total_llm_calls / max(s.total_scenarios, 1) * 15, 15)):.1f} | LLM 调用 {s.total_llm_calls} 次 |",
    ]

    return "\n".join(lines)
