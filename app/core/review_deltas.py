"""
Helpers for summarizing how reviewed decisions changed compiled SQL and reports.
"""
from __future__ import annotations

import difflib

from .contracts import SqlDeltaSummary, to_dict


def build_sql_delta_summary(previous_result: dict | None, current_result: dict, previous_report: dict | None = None, current_report: dict | None = None) -> dict:
    current_resolution_counts = _resolution_counts(current_result.get("review_decisions", []))
    current_patch_counts = _patch_counts(current_result)
    if not previous_result:
        return to_dict(SqlDeltaSummary(
            previous_score=0.0,
            current_score=float((current_result.get("quality_score") or {}).get("total_score", 0.0) or 0.0),
            previous_gap_count=0,
            current_gap_count=len(current_result.get("gap_items", []) or []),
            previous_review_ready=False,
            current_review_ready=bool((current_result.get("quality_score") or {}).get("review_ready", False)),
            previous_report_score=0.0,
            current_report_score=float((current_report or {}).get("score", 0.0) or 0.0),
            sql_changed=False,
            changed_line_count=0,
            added_line_count=0,
            removed_line_count=0,
            changed_sections=[],
            previous_resolution_counts={},
            current_resolution_counts=current_resolution_counts,
            changed_patch_keys=[],
            previous_patch_counts={},
            current_patch_counts=current_patch_counts,
            changed_patch_details=[],
            summary="No prior compiled output exists for delta comparison.",
        ))

    previous_sql = str(previous_result.get("converted_sql", "") or "")
    current_sql = str(current_result.get("converted_sql", "") or "")
    previous_lines = previous_sql.splitlines()
    current_lines = current_sql.splitlines()
    diff_lines = list(difflib.unified_diff(previous_lines, current_lines, n=0))
    added = len([line for line in diff_lines if line.startswith("+") and not line.startswith("+++ ")])
    removed = len([line for line in diff_lines if line.startswith("-") and not line.startswith("--- ")])

    previous_sections = {section.get("title", ""): section.get("status", "") for section in (previous_report or {}).get("sections", [])}
    current_sections = {section.get("title", ""): section.get("status", "") for section in (current_report or {}).get("sections", [])}
    changed_sections = sorted({
        title for title in set(previous_sections) | set(current_sections)
        if previous_sections.get(title) != current_sections.get(title)
    })

    previous_resolution_counts = _resolution_counts(previous_result.get("review_decisions", []))
    previous_patch_counts = _patch_counts(previous_result)
    changed_patch_keys, changed_patch_details = _changed_patch_details(previous_result, current_result)
    summary = _build_summary(previous_result, current_result, added, removed, changed_sections, changed_patch_keys, changed_patch_details)
    return to_dict(SqlDeltaSummary(
        previous_score=float((previous_result.get("quality_score") or {}).get("total_score", 0.0) or 0.0),
        current_score=float((current_result.get("quality_score") or {}).get("total_score", 0.0) or 0.0),
        previous_gap_count=len(previous_result.get("gap_items", []) or []),
        current_gap_count=len(current_result.get("gap_items", []) or []),
        previous_review_ready=bool((previous_result.get("quality_score") or {}).get("review_ready", False)),
        current_review_ready=bool((current_result.get("quality_score") or {}).get("review_ready", False)),
        previous_report_score=float((previous_report or {}).get("score", 0.0) or 0.0),
        current_report_score=float((current_report or {}).get("score", 0.0) or 0.0),
        sql_changed=previous_sql != current_sql,
        changed_line_count=added + removed,
        added_line_count=added,
        removed_line_count=removed,
        changed_sections=changed_sections,
        previous_resolution_counts=previous_resolution_counts,
        current_resolution_counts=current_resolution_counts,
        previous_patch_counts=previous_patch_counts,
        current_patch_counts=current_patch_counts,
        changed_patch_keys=changed_patch_keys,
        changed_patch_details=changed_patch_details,
        summary=summary,
    ))


def _build_summary(previous_result: dict, current_result: dict, added: int, removed: int, changed_sections: list[str], changed_patch_keys: list[str], changed_patch_details: list[dict]) -> str:
    previous_score = float((previous_result.get("quality_score") or {}).get("total_score", 0.0) or 0.0)
    current_score = float((current_result.get("quality_score") or {}).get("total_score", 0.0) or 0.0)
    previous_gaps = len(previous_result.get("gap_items", []) or [])
    current_gaps = len(current_result.get("gap_items", []) or [])
    patch_types = sorted({detail.get("rule_type", "") for detail in changed_patch_details if detail.get("rule_type")})
    if previous_result.get("converted_sql") == current_result.get("converted_sql"):
        summary = f"Accepted review decisions did not change the compiled SQL. Score moved from {previous_score:.1f} to {current_score:.1f}; gaps moved from {previous_gaps} to {current_gaps}."
        if changed_patch_keys:
            summary += f" Effective patch changes were recorded for {len(changed_patch_keys)} items."
        return summary
    summary = (
        f"Accepted review decisions changed the compiled SQL by {added} added and {removed} removed lines. "
        f"Score moved from {previous_score:.1f} to {current_score:.1f}; gaps moved from {previous_gaps} to {current_gaps}."
    )
    if changed_patch_keys:
        summary += f" Patch keys changed: {', '.join(changed_patch_keys[:6])}."
    if patch_types:
        summary += f" Patch types affected: {', '.join(patch_types[:6])}."
    if changed_sections:
        summary += f" Report sections with status changes: {', '.join(changed_sections[:6])}."
    return summary


def _resolution_counts(decisions: list[dict]) -> dict:
    counts = {}
    for item in decisions or []:
        resolution_type = str(item.get("resolution_type", "") or "unspecified").strip()
        counts[resolution_type] = counts.get(resolution_type, 0) + 1
    return counts


def _patch_counts(result: dict) -> dict:
    counts = {}
    for item in result.get("effective_patches", []) or []:
        rule_type = str(item.get("rule_type", "") or "unspecified").strip()
        counts[rule_type] = counts.get(rule_type, 0) + 1
    return counts


def _patch_index(result: dict) -> dict:
    patches = result.get("effective_patches", []) or []
    index = {}
    for item in patches:
        key = str(item.get("review_key") or item.get("key") or "").strip()
        if not key:
            continue
        index[key] = {
            "key": str(item.get("key", "")).strip(),
            "value": str(item.get("value", "")).strip(),
            "rule_type": str(item.get("rule_type", "")).strip(),
            "resolution_type": str(item.get("resolution_type", "")).strip(),
            "status": str(item.get("status", "")).strip(),
            "scope": str(item.get("scope", "")).strip(),
        }
    return index


def _changed_patch_details(previous_result: dict, current_result: dict) -> tuple[list[str], list[dict]]:
    previous = _patch_index(previous_result)
    current = _patch_index(current_result)
    changed_keys: list[str] = []
    changed_details: list[dict] = []
    for key in sorted(set(previous) | set(current)):
        if previous.get(key) == current.get(key):
            continue
        changed_keys.append(key)
        changed_details.append({
            "review_key": key,
            "previous": previous.get(key, {}),
            "current": current.get(key, {}),
            "rule_type": (current.get(key) or previous.get(key) or {}).get("rule_type", ""),
            "resolution_type": (current.get(key) or previous.get(key) or {}).get("resolution_type", ""),
        })
    return changed_keys, changed_details
