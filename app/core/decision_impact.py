"""
Deterministic review-impact summary for conversion and validation runs.
"""
from __future__ import annotations

from collections import Counter
from typing import Any, Dict, List, Optional

from .contracts import DecisionImpactSummary, to_dict


OVERRIDE_TRANSFORMS = {
    "developer_override",
    "promoted_rule_override",
    "workbook_derived_rule",
    "route_override_table_mapping",
    "promoted_route_rule_table_mapping",
}

GOVERNED_RULE_GAP_CATEGORIES = {
    "reviewed_unbound_override",
    "cross_table_column_mapping",
    "cross_table_binding",
    "missing_join_path",
    "missing_pattern_rule",
}


def build_decision_impact_summary(
    filename: str,
    conversion_result: dict,
    review_decisions: Optional[List[dict]] = None,
    test_result: Optional[dict] = None,
) -> dict:
    review_decisions = review_decisions or []
    rationalizations = conversion_result.get("rationalization_entries", []) or []
    gap_items = conversion_result.get("gap_items", []) or []
    quality = conversion_result.get("quality_score", {}) or {}
    triage = (test_result or {}).get("triage_recommendation", {}) or {}
    comparison = (test_result or {}).get("comparison", {}) or {}

    applied_decisions = [
        decision for decision in review_decisions
        if decision.get("status") in {"accepted", "reviewed", "promoted_to_kb"}
    ]
    applied_transforms = [
        entry for entry in rationalizations
        if entry.get("transform_type") in OVERRIDE_TRANSFORMS
    ]
    remaining_blockers = [gap for gap in gap_items if gap.get("blocking")]
    missing_governed_rules = _missing_governed_rules(remaining_blockers)
    score = float(quality.get("total_score", 0.0) or 0.0)
    review_ready = bool(quality.get("review_ready", False))
    execution_match = comparison.get("match") if comparison else None
    helped_by_review = bool(applied_decisions or applied_transforms)
    governed_rule_still_missing = bool(missing_governed_rules)

    summary = DecisionImpactSummary(
        current_score=score,
        review_ready=review_ready,
        execution_match=execution_match,
        applied_decision_count=len(applied_decisions),
        applied_transform_count=len(applied_transforms),
        helped_by_review=helped_by_review,
        can_reach_target_without_new_governed_rules=not governed_rule_still_missing,
        remaining_blocker_count=len(remaining_blockers),
        remaining_blockers=[
            {
                "source_span": item.get("source_span", ""),
                "category": item.get("category", ""),
                "recommended_action": item.get("recommended_action", ""),
            }
            for item in remaining_blockers[:8]
        ],
        missing_governed_rules=missing_governed_rules,
        accuracy_ceiling_reason=_accuracy_ceiling_reason(
            helped_by_review=helped_by_review,
            review_ready=review_ready,
            execution_match=execution_match,
            governed_rule_still_missing=governed_rule_still_missing,
            triage=triage,
        ),
        summary=_summary_text(
            filename=filename,
            score=score,
            helped_by_review=helped_by_review,
            review_ready=review_ready,
            execution_match=execution_match,
            governed_rule_still_missing=governed_rule_still_missing,
            remaining_blocker_count=len(remaining_blockers),
        ),
        recommended_next_actions=_next_actions(remaining_blockers, missing_governed_rules, triage),
    )
    return to_dict(summary)


def _missing_governed_rules(remaining_blockers: List[dict]) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    seen = set()
    for gap in remaining_blockers:
        category = gap.get("category", "")
        if category not in GOVERNED_RULE_GAP_CATEGORIES:
            continue
        rule_family = _rule_family_for_gap(category)
        candidate = {
            "rule_family": rule_family,
            "source_span": gap.get("source_span", ""),
            "reason": gap.get("missing_evidence", ""),
            "recommended_action": gap.get("recommended_action", ""),
        }
        signature = (rule_family, candidate["source_span"])
        if signature in seen:
            continue
        seen.add(signature)
        findings.append(candidate)
    return findings[:8]


def _rule_family_for_gap(category: str) -> str:
    if category in {"reviewed_unbound_override", "cross_table_column_mapping", "cross_table_binding", "missing_join_path"}:
        return "target_entity_or_join_path_rule"
    if category == "missing_pattern_rule":
        return "pattern_rule"
    return "governed_rule"


def _accuracy_ceiling_reason(
    *,
    helped_by_review: bool,
    review_ready: bool,
    execution_match: Optional[bool],
    governed_rule_still_missing: bool,
    triage: dict,
) -> str:
    if review_ready and execution_match in {True, None}:
        return "The current conversion is not capped by missing governed rules."
    if governed_rule_still_missing and helped_by_review:
        return (
            "Accepted reviewer decisions were applied, but one or more governed entity, join-path, "
            "or pattern rules are still missing. Accuracy is capped until those rules are published."
        )
    if governed_rule_still_missing:
        return (
            "The current conversion still depends on missing governed entity, join-path, or pattern rules. "
            "Review alone will not make it review-ready without those published rules."
        )
    if execution_match is False:
        fix_type = triage.get("recommended_fix_type")
        if fix_type:
            return f"Blocking governed rules are not the only issue; synthetic validation still indicates a {fix_type} problem."
        return "Blocking governed rules are not the only issue; synthetic validation still shows semantic divergence."
    return "The current score is limited by unresolved review items or validation failures."


def _summary_text(
    *,
    filename: str,
    score: float,
    helped_by_review: bool,
    review_ready: bool,
    execution_match: Optional[bool],
    governed_rule_still_missing: bool,
    remaining_blocker_count: int,
) -> str:
    if review_ready and execution_match in {True, None}:
        return f"{filename} is review-ready at {round(score, 1)} with no governed-rule blocker remaining."
    if helped_by_review and governed_rule_still_missing:
        return (
            f"Reviewer decisions were applied for {filename}, but {remaining_blocker_count} blocker(s) still require governed rules. "
            f"The current score is {round(score, 1)}."
        )
    if governed_rule_still_missing:
        return (
            f"{filename} remains below target because governed entity, join-path, or pattern rules are still missing. "
            f"The current score is {round(score, 1)}."
        )
    if execution_match is False:
        return f"{filename} executes, but synthetic validation still fails and keeps the score at {round(score, 1)}."
    return f"{filename} currently scores {round(score, 1)} and still needs review before signoff."


def _next_actions(remaining_blockers: List[dict], missing_governed_rules: List[dict], triage: dict) -> List[str]:
    actions: List[str] = []
    categories = Counter(item.get("category", "") for item in remaining_blockers)
    if categories.get("reviewed_unbound_override") or categories.get("cross_table_column_mapping") or categories.get("cross_table_binding"):
        actions.append("Publish a governed target-entity or join-path rule for the remaining cross-table bindings, then rerun conversion.")
    if categories.get("missing_join_path"):
        actions.append("Approve and publish the missing join-path candidate in KB Governance.")
    if categories.get("missing_pattern_rule"):
        actions.append("Add or publish the required pattern rule before treating the conversion as review-ready.")
    if triage.get("recommended_fix_type") and triage.get("recommended_fix_type") not in {"", "deterministic_rule_review"}:
        actions.append(f"Use synthetic test triage to address the remaining {triage['recommended_fix_type']} issue.")
    if not actions and missing_governed_rules:
        actions.append("Publish the remaining governed rules referenced in the review summary and rerun the workflow.")
    if not actions:
        actions.append("Proceed with the next review or validation step; no additional governed rule is currently required.")
    return actions[:5]
