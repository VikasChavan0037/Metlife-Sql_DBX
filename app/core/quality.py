"""
Quality scoring for conversion and testing outputs.
"""
from __future__ import annotations

from typing import Iterable, List

from .contracts import BenchmarkScore, GapItem, RationalizationEntry


def _clamp_100(value: float) -> float:
    return max(0.0, min(100.0, round(value, 1)))


def score_conversion(
    syntax_valid: bool,
    schema_valid: bool,
    coverage_pct: float,
    detected_pattern_count: int,
    unresolved_blocking_patterns: int,
    gaps: Iterable[GapItem],
    rationalization_entries: Iterable[RationalizationEntry],
    expected_rationalizations: int,
    execution_parity: float = 0.0,
) -> BenchmarkScore:
    gaps = list(gaps)
    rationalization_entries = list(rationalization_entries)

    schema_component = coverage_pct
    if not syntax_valid:
        schema_component *= 0.5
    if not schema_valid:
        schema_component *= 0.7

    if detected_pattern_count:
        resolved = max(detected_pattern_count - unresolved_blocking_patterns, 0)
        business_rules = resolved / detected_pattern_count * 100
    else:
        business_rules = 100.0

    blocking_gaps = [gap for gap in gaps if gap.blocking]
    if gaps:
        surfaced = len(gaps) - len([gap for gap in blocking_gaps if gap.confidence < 0.4])
        gap_recall = surfaced / len(gaps) * 100
    else:
        gap_recall = 100.0

    if expected_rationalizations:
        rationalization = len(rationalization_entries) / expected_rationalizations * 100
    else:
        rationalization = 100.0

    score = BenchmarkScore(
        schema_table_column=_clamp_100(schema_component),
        business_rules=_clamp_100(business_rules),
        synthetic_execution=_clamp_100(execution_parity),
        gap_recall=_clamp_100(gap_recall),
        rationalization=_clamp_100(rationalization),
    )

    total = (
        score.schema_table_column * 0.30
        + score.business_rules * 0.25
        + score.synthetic_execution * 0.20
        + score.gap_recall * 0.15
        + score.rationalization * 0.10
    )
    score.total_score = _clamp_100(total)
    score.review_ready = (
        syntax_valid
        and schema_valid
        and not blocking_gaps
        and score.total_score >= 90.0
        and score.gap_recall >= 95.0
    )
    return score


def execution_parity_from_checks(check_results: List[dict]) -> float:
    if not check_results:
        return 0.0
    passed = sum(1 for item in check_results if item.get("pass"))
    return _clamp_100(passed / len(check_results) * 100)
