"""
Reviewer-facing presentation helpers for discovery, conversion, and validation.
"""
from __future__ import annotations

from collections import Counter, defaultdict, deque
from typing import Any, Dict, Iterable, List


def build_query_summary(discovery: dict, multi_target_reviews: list[dict] | None = None, consistency_findings: list[dict] | None = None) -> dict:
    discovery = discovery or {}
    multi_target_reviews = multi_target_reviews or []
    consistency_findings = consistency_findings or []
    tables = discovery.get("tables", []) or []
    ctes = discovery.get("ctes", []) or []
    joins = discovery.get("joins", []) or []
    patterns = discovery.get("detected_patterns", []) or []
    coverage = discovery.get("coverage", {}) or {}
    line_count = discovery.get("line_count", 0) or 0
    statement_sql = str(discovery.get("statement_sql", "") or "")

    pattern_codes = [item.get("code", "") for item in patterns if item.get("code")]
    risk_items = _known_risks(patterns, coverage, multi_target_reviews, consistency_findings)
    return {
        "headline": _headline(line_count, tables, ctes, statement_sql),
        "query_type": _query_type(statement_sql, pattern_codes),
        "query_grain": _query_grain(pattern_codes, multi_target_reviews, statement_sql),
        "main_dependencies": tables[:8],
        "cte_count": len(ctes),
        "join_count": len(joins),
        "pattern_count": len(patterns),
        "coverage_pct": coverage.get("coverage_pct", 0.0),
        "known_risks": risk_items[:6],
    }


def build_cte_lineage_summary(discovery: dict | None) -> dict:
    discovery = discovery or {}
    ctes = discovery.get("ctes", []) or []
    if not ctes:
        return {}
    final_select_dependencies = [
        str(item).strip()
        for item in (discovery.get("final_select_dependencies", []) or [])
        if str(item).strip()
    ]
    semantic = discovery.get("semantic_cte_lineage", {}) or {}

    nodes: dict[str, dict] = {}
    for item in ctes:
        name = str(item.get("name", "") or "").strip()
        if not name:
            continue
        nodes[name] = {
            "name": name,
            "dependencies": [str(dep).strip() for dep in (item.get("dependencies", []) or []) if str(dep).strip()],
            "line_count": int(item.get("line_count", 0) or 0),
        }
    if not nodes:
        return {}

    downstream: dict[str, list[str]] = defaultdict(list)
    indegree: dict[str, int] = {name: 0 for name in nodes}
    for name, item in nodes.items():
        for dep in item["dependencies"]:
            if dep in nodes:
                downstream[dep].append(name)
                indegree[name] += 1

    queue = deque([name for name, count in indegree.items() if count == 0])
    levels: dict[str, int] = {name: 0 for name in queue}
    topo: list[str] = []
    while queue:
        current = queue.popleft()
        topo.append(current)
        current_level = levels.get(current, 0)
        for target in downstream.get(current, []):
            levels[target] = max(levels.get(target, 0), current_level + 1)
            indegree[target] -= 1
            if indegree[target] == 0:
                queue.append(target)

    # Preserve coverage even if the graph is imperfect or cyclic.
    for name in nodes:
        levels.setdefault(name, 0)

    grouped: dict[int, list[dict]] = defaultdict(list)
    for name, item in nodes.items():
        grouped[levels[name]].append(item)

    layers = []
    for level in sorted(grouped):
        entries = sorted(grouped[level], key=lambda item: item["name"])
        labels = [entry["name"] for entry in entries]
        downstream_count = sum(len(downstream.get(entry["name"], [])) for entry in entries)
        if level == 0:
            title = "Anchor and root CTEs"
            body = "These CTEs do not depend on earlier CTEs. They typically anchor filters, date windows, or base lookups."
        elif any(not downstream.get(entry["name"]) for entry in entries):
            title = "Terminal or near-terminal branches"
            body = "These CTEs sit close to the final select and often represent final rollups, lookup outputs, or last-mile joins."
        else:
            title = f"Layer {level} transformation stage"
            body = "These CTEs depend on earlier stages and feed downstream transformation or rollup steps."
        layers.append(
            {
                "level": level,
                "title": title,
                "body": body,
                "ctes": labels,
                "downstream_count": downstream_count,
            }
        )

    sink_nodes = sorted([name for name in nodes if not downstream.get(name)])
    root_nodes = sorted([name for name, item in nodes.items() if not item["dependencies"]])
    max_level = max(levels.values()) if levels else 0
    final_inputs = final_select_dependencies or sink_nodes
    summary = (
        f"The parsed CTE structure forms {max_level + 1} layer{'s' if max_level != 0 else ''}, "
        f"from {len(root_nodes)} root CTE{'s' if len(root_nodes) != 1 else ''} "
        f"to {len(final_inputs)} branch{'es' if len(final_inputs) != 1 else ''} that feed the final select."
    )

    return {
        "headline": "CTE lineage overview",
        "summary": summary,
        "semantic_summary": str(semantic.get("summary", "") or "").strip(),
        "roots": root_nodes,
        "terminals": sink_nodes,
        "final_select_dependencies": final_inputs,
        "layers": layers,
        "semantic_layers": [
            {
                "title": str(item.get("title", "")).strip(),
                "body": str(item.get("body", "")).strip(),
                "ctes": [str(value).strip() for value in (item.get("ctes", []) or []) if str(value).strip()],
                "kind": str(item.get("kind", "")).strip(),
                "confidence": float(item.get("confidence", 0.0) or 0.0),
            }
            for item in (semantic.get("layers", []) or [])
            if str(item.get("title", "")).strip() or str(item.get("body", "")).strip()
        ],
        "filter_notes": [str(item).strip() for item in (semantic.get("filter_notes", []) or []) if str(item).strip()],
        "limitations": [
            "This graph shows parsed structural dependencies first.",
            "Final-select inputs are deterministic when the parser can resolve them from the root query scope.",
            "Semantic flow such as propagated date filters or business-stage meaning may still need reviewer or LLM interpretation.",
        ],
    }


def build_score_explanation(
    quality_score: dict | None,
    first_pass_metrics: dict | None,
    coverage_pct: float | int | None,
    review_queue_count: int,
    gap_count: int,
) -> dict:
    quality_score = quality_score or {}
    first_pass_metrics = first_pass_metrics or {}
    total = round(float(quality_score.get("total_score", 0.0) or 0.0), 1)
    review_ready = bool(quality_score.get("review_ready"))
    baseline = round(float(first_pass_metrics.get("baseline_score", total) or 0.0), 1)
    first_pass_delta = round(float(first_pass_metrics.get("first_pass_score_delta", 0.0) or 0.0), 1)
    coverage = round(float(coverage_pct or 0.0), 1)
    remaining_manual_review = int(first_pass_metrics.get("remaining_manual_review_count", review_queue_count) or review_queue_count)
    auto_applied_count = int(first_pass_metrics.get("auto_applied_count", 0) or 0)

    return {
        "headline": "Score explanation",
        "summary": (
            f"{total} is this file's review-readiness score. It combines mapping coverage, validation state, "
            f"governed-rule confidence, and unresolved review items. It is not a percent-converted metric."
        ),
        "chips": [
            {"label": "Review-readiness", "value": total},
            {"label": "Review ready", "value": "Yes" if review_ready else "No"},
            {"label": "Mapping coverage", "value": f"{coverage}%"},
            {"label": "Manual review left", "value": remaining_manual_review},
            {"label": "Gap items", "value": gap_count},
            {"label": "First-pass", "value": f"{auto_applied_count} applied"},
        ],
        "explanations": [
            f"Baseline score before first-pass auto-apply: {baseline}. First-pass auto-apply changed it by {first_pass_delta}.",
            f"{remaining_manual_review} review item(s) still need human confirmation on this file.",
            "Benchmark score is separate. It only exists when this file is compared against reviewed benchmark cases, so do not read this number as corpus accuracy.",
        ],
    }


def build_review_queue_summary(
    review_queue: list[dict] | None,
    multi_target_reviews: list[dict] | None = None,
    review_decisions: list[dict] | None = None,
) -> dict:
    review_queue = review_queue or []
    multi_target_reviews = multi_target_reviews or []
    review_decisions = review_decisions or []
    blocking = [item for item in review_queue if item.get("blocking")]
    non_blocking = [item for item in review_queue if not item.get("blocking")]
    route_items = [item for item in review_queue if item.get("review_type") == "multi_target_route"] or list(multi_target_reviews)
    reusable_candidates = [item for item in review_decisions if str(item.get("status", "")).strip() == "pending_governance"]
    staged = [item for item in review_decisions if str(item.get("status", "")).strip() in {"accepted", "reviewed"}]
    visible_now = len(blocking) + len(route_items) + len(reusable_candidates)
    return {
        "headline": "Review queue overview",
        "summary": (
            f"There are {len(review_queue)} review item(s): {len(blocking)} blocking, "
            f"{len(route_items)} route confirmation{'s' if len(route_items) != 1 else ''}, "
            f"{len(reusable_candidates)} reusable approval{'s' if len(reusable_candidates) != 1 else ''}, "
            f"and {len(non_blocking)} non-blocking follow-up item{'s' if len(non_blocking) != 1 else ''}. "
            f"The main review view starts with {visible_now} actionable item{'s' if visible_now != 1 else ''}; follow-up items stay secondary."
        ),
        "total_count": len(review_queue),
        "visible_now_count": visible_now,
        "follow_up_count": len(non_blocking),
        "sections_below": [
            {"label": "Current routes", "count": 1, "description": "Shows the routes the compiler is actively using before you make changes."},
            {"label": "Reusable approvals", "count": len(reusable_candidates), "description": "Lets you publish or keep-local answers that are already active for this file."},
            {"label": "Route confirmations", "count": len(route_items), "description": "Lets you choose among competing target routes for this file."},
            {"label": "Blocking review decisions", "count": len(blocking), "description": "These are the direct reviewer actions that still hold back trusted output."},
            {"label": "Follow-up items", "count": len(non_blocking), "description": "These remain available under the non-blocking section after the primary review work."},
        ],
        "buckets": [
            {"key": "blocking", "label": "Blocking decisions", "count": len(blocking), "description": "These items still hold back review readiness or trusted output."},
            {"key": "routes", "label": "Route confirmations", "count": len(route_items), "description": "These confirm which target route should be used for this file."},
            {"key": "reusable", "label": "Reusable approvals", "count": len(reusable_candidates), "description": "These decide whether a current-file answer should become reusable knowledge."},
            {"key": "follow_up", "label": "Follow-up items", "count": len(non_blocking), "description": "These are non-blocking items that still need review context or future governance."},
            {"key": "staged", "label": "Already staged", "count": len(staged), "description": "These reviewer decisions are already staged or accepted for the current file."},
        ],
    }


def build_mapping_trace_summary(
    rationalization_entries: list[dict] | None,
    review_decisions: list[dict] | None = None,
    limit: int = 20,
) -> list[dict]:
    review_keys = {
        str(item.get("review_key", "")).strip()
        for item in (review_decisions or [])
        if str(item.get("status", "")).strip() in {"accepted", "reviewed", "promoted_to_kb", "published"}
    }
    trace = []
    for index, entry in enumerate(rationalization_entries or [], start=1):
        source_clause = str(entry.get("source_clause", "")).strip()
        target_clause = str(entry.get("target_clause", "")).strip()
        transform_type = str(entry.get("transform_type", "")).strip()
        if not source_clause and not target_clause:
            continue
        trace.append({
            "id": f"trace_{index}",
            "source": source_clause or "n/a",
            "target": target_clause or "n/a",
            "rule": transform_type.replace("_", " ").strip().title() or "Rewrite",
            "evidence": [str(item) for item in entry.get("evidence_refs", [])[:5] if str(item).strip()],
            "deterministic": bool(entry.get("deterministic", True)),
            "confidence": float(entry.get("confidence", 0.0) or 0.0),
            "review_affected": any(ref in review_keys for ref in entry.get("evidence_refs", []) if isinstance(ref, str)),
        })
    return trace[:limit]


def build_conversion_explanation(
    filename: str,
    discovery: dict | None,
    conversion_result: dict | None,
    mapping_trace_summary: list[dict] | None,
    test_result: dict | None = None,
) -> dict:
    discovery = discovery or {}
    conversion_result = conversion_result or {}
    mapping_trace_summary = mapping_trace_summary or []
    route_resolutions = conversion_result.get("route_resolutions", []) or []
    quality = conversion_result.get("quality_score", {}) or {}
    decision_impact = conversion_result.get("decision_impact_summary", {}) or {}
    auto_applied = conversion_result.get("auto_applied_recommendations", []) or []
    first_pass = conversion_result.get("first_pass_metrics", {}) or {}
    gaps = conversion_result.get("gap_items", []) or []
    blocking_gaps = [item for item in gaps if item.get("blocking")]

    route_groups: dict[tuple[str, str], dict] = {}
    for item in route_resolutions:
        source_table = item.get("source_table", "")
        target_table = item.get("resolved_target", "")
        if not source_table and not target_table:
            continue
        key = (source_table, target_table)
        existing = route_groups.get(key)
        required_targets = [str(value) for value in item.get("required_targets", [])[:4] if str(value).strip()]
        if existing:
            existing["count"] += 1
            if required_targets:
                existing["also_referenced"] = sorted(set(existing["also_referenced"] + required_targets))
        else:
            route_groups[key] = {
                "source_table": source_table,
                "target_table": target_table,
                "why": item.get("route_resolution", "") or "Compiler route resolution",
                "scope": "Current file",
                "state": "Active route",
                "count": 1,
                "also_referenced": required_targets,
            }
    route_items = list(route_groups.values())[:8]

    trace_rows = []
    for item in mapping_trace_summary[:12]:
        evidence = ", ".join(item.get("evidence", [])[:2]) or "Workbook or compiler evidence"
        trace_rows.append({
            "source": item.get("source", "n/a"),
            "target": item.get("target", "n/a"),
            "rule": item.get("rule", "Rewrite"),
            "why": evidence,
            "review_affected": bool(item.get("review_affected")),
            "confidence": round(float(item.get("confidence", 0.0) or 0.0) * 100),
        })

    grouped_changes = Counter(item.get("rule", "Rewrite") for item in mapping_trace_summary if item.get("rule"))
    compiler_changes = [
        {"label": label, "count": count}
        for label, count in grouped_changes.most_common(6)
    ]

    attention_points = []
    for item in decision_impact.get("missing_governed_rules", [])[:6]:
        attention_points.append({
            "title": item.get("source_span", "Governed rule"),
            "body": item.get("reason", "") or f"{item.get('rule_family', 'Rule')} is still missing.",
            "severity": "high",
        })
    if not attention_points:
        for item in blocking_gaps[:6]:
            attention_points.append({
                "title": item.get("source_span", "Blocking gap"),
                "body": item.get("missing_evidence", "") or item.get("recommended_action", "") or "This still needs review.",
                "severity": item.get("severity", "medium"),
            })

    summary = (
        f"The compiler generated Databricks SQL for {filename}. "
        f"It currently has {len(route_items)} visible table route decision{'s' if len(route_items) != 1 else ''}, "
        f"{len(trace_rows)} key source-to-target rewrite{'s' if len(trace_rows) != 1 else ''}, and "
        f"{len(attention_points)} remaining attention point{'s' if len(attention_points) != 1 else ''}."
    )

    if auto_applied:
        summary += f" The first pass auto-applied {len(auto_applied)} safe file-scoped decision(s)."
    elif first_pass:
        summary += " The first pass did not find any additional safe file-scoped decision to apply automatically."

    validation_note = ""
    if test_result:
        comparison = test_result.get("comparison", {}) or {}
        validation_note = "Synthetic validation currently passes." if comparison.get("match") else "Synthetic validation still reports a mismatch."

    return {
        "headline": "Conversion walkthrough",
        "summary": summary,
        "validation_note": validation_note,
        "route_items": route_items,
        "trace_rows": trace_rows,
        "compiler_changes": compiler_changes,
        "attention_points": attention_points,
        "auto_applied_count": len(auto_applied),
        "score_explanation": build_score_explanation(
            quality,
            first_pass,
            discovery.get("query_summary", {}).get("coverage_pct") or discovery.get("coverage", {}).get("coverage_pct", 0.0),
            len(conversion_result.get("review_queue", []) or []),
            len(gaps),
        ),
    }


def build_scenario_narrative(
    scenario_plan: dict | None,
    discovery: dict | None = None,
    conversion_result: dict | None = None,
) -> str:
    scenario_plan = scenario_plan or {}
    discovery = discovery or {}
    conversion_result = conversion_result or {}
    scenarios = scenario_plan.get("scenarios", []) or []
    query_summary = conversion_result.get("query_summary") or discovery.get("query_summary") or {}
    if not scenarios:
        return "No scenario plan has been generated yet."

    scenario_count = scenario_plan.get("scenario_count", len(scenarios))
    primary_tables = ", ".join((query_summary.get("main_dependencies") or [])[:4]) or "the main source tables"
    lines = [
        f"This run uses {scenario_count} synthetic scenario{'s' if scenario_count != 1 else ''} to validate how the converted Databricks SQL behaves against {primary_tables}.",
    ]

    high_risk = [item.get("label") or item.get("code") for item in scenarios if "history" in str(item.get("code", "")).lower() or "lookup" in str(item.get("code", "")).lower()]
    if high_risk:
        lines.append(f"The scenario plan focuses especially on {', '.join(high_risk[:3])}, because those patterns are more likely to change row selection or join behavior.")

    evidence = scenario_plan.get("source_evidence", {}) or {}
    if evidence.get("patterns"):
        lines.append(f"Scenario selection was informed by detected patterns such as {', '.join(evidence.get('patterns', [])[:4])}.")

    lines.append("")
    lines.append("Planned checks:")
    for item in scenarios[:6]:
        label = item.get("label") or item.get("code") or "Scenario"
        reason = item.get("reason") or item.get("agent_reason") or item.get("evidence") or "Validate a representative slice of compiler behavior."
        assertions = ", ".join(item.get("assertions", [])[:4])
        suffix = f" Checks: {assertions}." if assertions else ""
        lines.append(f"- {label}: {reason}{suffix}")
    return "\n".join(lines).strip()


def build_rationalization_markdown(
    filename: str,
    discovery: dict,
    conversion_result: dict,
    mapping_trace_summary: list[dict],
    test_result: dict | None = None,
) -> str:
    discovery = discovery or {}
    conversion_result = conversion_result or {}
    quality = conversion_result.get("quality_score", {}) or {}
    decision_impact = conversion_result.get("decision_impact_summary", {}) or {}
    gaps = conversion_result.get("gap_items", []) or []
    blocking = [item for item in gaps if item.get("blocking")]
    summary = discovery.get("query_summary", {}) or {}
    dbx_findings = conversion_result.get("dbx_optimization_findings", []) or []
    auto_applied = conversion_result.get("auto_applied_recommendations", []) or []
    first_pass_metrics = conversion_result.get("first_pass_metrics", {}) or {}
    triage = (test_result or {}).get("triage_recommendation", {}) or {}

    review_ready = "Yes" if quality.get("review_ready") else "No"
    lines = [
        f"# Migration Rationalization: {filename}",
        "",
        "## Migration Summary",
        (
            f"This query was interpreted as a {summary.get('query_type', 'migration')} at "
            f"{summary.get('query_grain', 'unknown')} grain. Current mapping coverage is "
            f"{summary.get('coverage_pct', 0)}%, the benchmark score is "
            f"{round(float(quality.get('total_score', 0.0) or 0.0), 1)}, and review-ready status is {review_ready}."
        ),
    ]

    if first_pass_metrics.get("auto_applied_count"):
        lines.append(
            f"On the first pass, the compiler safely applied {first_pass_metrics.get('auto_applied_count', 0)} straightforward file-scoped decision(s) before final scoring."
        )
    else:
        lines.append("On the first pass, the compiler did not find any safe straight-through decision that met the auto-apply threshold.")

    lines.extend(["", "## What Changed In The SQL"])

    if mapping_trace_summary:
        for item in mapping_trace_summary[:8]:
            evidence_text = ", ".join(item.get("evidence", [])[:3]) or "Workbook or compiler evidence"
            lines.extend([
                f"### {item.get('rule', 'Rewrite')}",
                f"The source expression `{item.get('source', 'n/a')}` was rewritten to `{item.get('target', 'n/a')}`.",
                f"- Evidence used: {evidence_text}",
                f"- Confidence: {round(float(item.get('confidence', 0.0) or 0.0) * 100)}%",
                f"- Review affected: {'Yes' if item.get('review_affected') else 'No'}",
            ])
    else:
        lines.append("No non-trivial rewrite entries were captured for this run.")

    lines.extend(["", "## Straightforward First-Pass Decisions"])
    if auto_applied:
        lines.append("The compiler and agent layer auto-applied these high-confidence file-scoped decisions before final scoring:")
        for item in auto_applied[:8]:
            lines.append(
                f"  - `{item.get('override_key', 'override')}` -> `{item.get('override_value', '')}` "
                f"via {item.get('recommendation_type', 'mapping')} [{round(float(item.get('confidence', 0.0) or 0.0) * 100)}%]"
            )
            if item.get("why"):
                lines.append(f"    - {item['why']}")
    else:
        lines.append("No high-confidence first-pass decisions were auto-applied in this run.")
    if first_pass_metrics:
        lines.append(
            f"- First-pass score delta: {first_pass_metrics.get('first_pass_score_delta', 0)} | "
            f"Gap delta: {first_pass_metrics.get('first_pass_gap_delta', 0)} | "
            f"Remaining manual review: {first_pass_metrics.get('remaining_manual_review_count', 0)}"
        )

    lines.extend(["", "## Review and Governance"])
    if decision_impact.get("summary"):
        lines.append(f"- {decision_impact['summary']}")
    if decision_impact.get("missing_governed_rules"):
        lines.append("Remaining governed-rule needs:")
        for item in decision_impact.get("missing_governed_rules", [])[:6]:
            state = item.get("state", "unresolved")
            source = item.get("source", "deterministic_compiler")
            span = item.get("source_span", "n/a")
            lines.append(f"  - `{span}` -> {item.get('rule_family', 'governed_rule')} [{state}, {source}]")
            if item.get("reason"):
                lines.append(f"    - {item['reason']}")
    elif blocking:
        lines.append("No governed-rule blocker was identified, but blocking issues still remain.")
    else:
        lines.append("No governed-rule blocker remains in the current run.")

    lines.extend(["", "## Databricks Tuning Opportunities"])
    if dbx_findings:
        for item in dbx_findings[:5]:
            lines.append(f"- {item.get('issue', 'Optimization opportunity')} ({item.get('category', 'general')})")
            if item.get("recommendation"):
                lines.append(f"  - {item['recommendation']}")
    else:
        lines.append("No Databricks tuning opportunities were surfaced for this run.")

    lines.extend(["", "## Validation"])
    if test_result:
        comparison = test_result.get("comparison", {}) or {}
        lines.append(f"Synthetic verdict: {'PASS' if comparison.get('match') else 'FAIL'}")
        if comparison.get("first_failing_slice"):
            lines.append(f"- First failing slice: {comparison['first_failing_slice']}")
        if triage.get("likely_root_cause"):
            lines.append(f"- Likely root cause: {triage['likely_root_cause']}")
    else:
        lines.append("Synthetic validation has not been run yet.")

    return "\n".join(lines).strip() + "\n"


def build_validation_summary(test_result: dict | None, conversion_result: dict | None = None) -> dict:
    test_result = test_result or {}
    conversion_result = conversion_result or {}
    comparison = test_result.get("comparison", {}) or {}
    triage = test_result.get("triage_recommendation", {}) or {}
    checks = comparison.get("checks", []) or []
    failed_checks = [item for item in checks if not item.get("pass")]
    blocking_gaps = [gap for gap in (conversion_result.get("gap_items", []) or []) if gap.get("blocking")]
    return {
        "verdict": "PASS" if comparison.get("match") else "FAIL",
        "headline": "Synthetic validation passed." if comparison.get("match") else "Synthetic validation found one or more mismatches.",
        "failed_check_count": len(failed_checks),
        "failed_checks": [
            {
                "name": item.get("name", ""),
                "legacy": item.get("legacy", ""),
                "converted": item.get("converted", ""),
            }
            for item in failed_checks[:6]
        ],
        "likely_root_cause": triage.get("likely_root_cause") or comparison.get("likely_root_cause") or "",
        "impacted_rules": list(triage.get("suspect_rules", [])[:6]),
        "impacted_sql_spans": list(triage.get("suspect_sql_spans", [])[:6]),
        "suggested_next_action": _next_validation_action(blocking_gaps, triage, failed_checks),
        "business_summary": _business_validation_summary(comparison, triage, failed_checks),
        "developer_details": {
            "first_failing_slice": comparison.get("first_failing_slice", ""),
            "recommended_fix_type": triage.get("recommended_fix_type", ""),
        },
    }


def build_validation_gate_summary(
    test_result: dict | None,
    conversion_result: dict | None = None,
) -> dict:
    summary = build_validation_summary(test_result, conversion_result)
    quality = (conversion_result or {}).get("quality_score", {}) or {}
    failed_checks = summary.get("failed_checks", []) or []
    return {
        **summary,
        "headline": "Validation gate",
        "summary": (
            "Synthetic validation passed. No additional reviewer input is required for correctness on this file."
            if summary.get("verdict") == "PASS"
            else "Synthetic validation found a mismatch. Review only the conflicts linked to the failing checks before trusting the output."
        ),
        "score_breakdown": {
            "review_readiness": round(float(quality.get("total_score", 0.0) or 0.0), 1),
            "synthetic_execution": round(float(quality.get("synthetic_execution", 0.0) or 0.0), 1),
            "blocking_gap_count": len([item for item in ((conversion_result or {}).get("gap_items", []) or []) if item.get("blocking")]),
            "failed_check_count": len(failed_checks),
        },
        "linked_conflict_count": 0,
        "linked_conflicts_preview": [],
    }


def build_primary_review_surface(
    review_queue: list[dict] | None,
    review_decisions: list[dict] | None = None,
    test_result: dict | None = None,
    conversion_result: dict | None = None,
) -> dict:
    review_queue = [dict(item) for item in (review_queue or [])]
    review_decisions = review_decisions or []
    comparison = (test_result or {}).get("comparison", {}) or {}
    triage = (test_result or {}).get("triage_recommendation", {}) or {}
    failed_checks = [str(item.get("name", "")).strip() for item in (comparison.get("checks", []) or []) if not item.get("pass") and str(item.get("name", "")).strip()]
    suspect_terms = [
        *[str(item).strip() for item in (triage.get("suspect_rules", []) or []) if str(item).strip()],
        *[str(item).strip() for item in (triage.get("suspect_sql_spans", []) or []) if str(item).strip()],
    ]

    primary_conflicts: list[dict] = []
    follow_up_items: list[dict] = []
    tuning_notes: list[dict] = []

    for item in review_queue:
        failure_linked_checks = _failure_linked_checks(item, failed_checks, suspect_terms)
        visibility_bucket = "follow_up"
        if str(item.get("review_type", "")).strip().lower() == "dbx_optimization":
            visibility_bucket = "hidden"
        elif item.get("blocking"):
            visibility_bucket = "primary"
        elif failure_linked_checks:
            visibility_bucket = "primary"
        elif str(item.get("review_type", "")).strip().lower() == "multi_target_route" and str(item.get("state", "")).strip().lower() in {"pending_review", "candidate_rule_required"}:
            visibility_bucket = "primary"

        enriched = {
            **item,
            "requires_user_input": visibility_bucket == "primary",
            "visibility_bucket": visibility_bucket,
            "failure_linked_checks": failure_linked_checks,
            "why_now": _why_now(item, failure_linked_checks),
            "recommended_action_label": _recommended_action_label(item),
        }

        if visibility_bucket == "primary":
            primary_conflicts.append(enriched)
        elif visibility_bucket == "follow_up":
            follow_up_items.append(enriched)
        else:
            tuning_notes.append(enriched)

    if failed_checks and not primary_conflicts:
        fallback_candidates = [
            item for item in follow_up_items
            if str(item.get("review_type", "")).strip().lower() != "dbx_optimization"
        ][:5]
        for item in fallback_candidates:
            item["visibility_bucket"] = "primary"
            item["requires_user_input"] = True
            item["why_now"] = item.get("why_now") or "This is the nearest surfaced review item to the failed validation result."
        primary_conflicts.extend(fallback_candidates)
        follow_up_items = [item for item in follow_up_items if item not in fallback_candidates]

    reusable_candidates = [
        {
            "decision_id": item.get("decision_id"),
            "review_key": item.get("review_key", ""),
            "review_type": item.get("review_type", ""),
            "status": item.get("status", ""),
            "scope": item.get("scope", ""),
            "resolution_type": item.get("resolution_type", ""),
            "recommendation_label": item.get("recommendation_label", ""),
            "reviewer_notes": item.get("reviewer_notes", ""),
            "override_key": item.get("override_key", ""),
            "override_value": item.get("override_value", ""),
            "requires_user_input": True,
            "visibility_bucket": "reuse",
            "failure_linked_checks": [],
            "why_now": "This decision is already active for the current file. Decide whether it should also become reusable knowledge.",
            "recommended_action_label": "Publish reusable rule",
        }
        for item in review_decisions
        if str(item.get("status", "")).strip() == "pending_governance"
        and str(item.get("review_type", "")).strip() != "dbx_optimization"
    ]

    return {
        "primary_conflicts": primary_conflicts,
        "follow_up_items": follow_up_items,
        "reusable_candidates": reusable_candidates,
        "tuning_notes": tuning_notes,
    }


def build_traceability_report(
    filename: str,
    discovery: dict | None,
    conversion_result: dict | None,
    mapping_trace_summary: list[dict] | None,
    test_result: dict | None = None,
) -> dict:
    discovery = discovery or {}
    conversion_result = conversion_result or {}
    mapping_trace_summary = mapping_trace_summary or []
    route_resolutions = conversion_result.get("route_resolutions", []) or []
    auto_applied = conversion_result.get("auto_applied_recommendations", []) or []

    route_items = []
    seen_routes = set()
    for item in route_resolutions:
        key = (item.get("source_table", ""), item.get("resolved_target", ""))
        if key in seen_routes:
            continue
        seen_routes.add(key)
        route_items.append({
            "source_table": item.get("source_table", ""),
            "target_table": item.get("resolved_target", ""),
            "why": item.get("route_resolution", "") or "Compiler route resolution",
        })

    key_joins = []
    main_mappings = []
    for item in mapping_trace_summary:
        rule = str(item.get("rule", "")).strip()
        row = {
            "source": item.get("source", "n/a"),
            "target": item.get("target", "n/a"),
            "rule": rule or "Rewrite",
            "why": ", ".join(item.get("evidence", [])[:2]) or "Workbook or compiler evidence",
            "review_affected": bool(item.get("review_affected")),
        }
        if any(token in rule for token in ["Join", "Lookup", "History", "Split"]):
            key_joins.append(row)
        else:
            main_mappings.append(row)

    follow_up_count = len(conversion_result.get("follow_up_items", []) or [])
    verdict = "PASS" if (test_result or {}).get("comparison", {}).get("match") else ("FAIL" if test_result else "n/a")
    summary = (
        f"{filename} was converted into Databricks SQL with {len(main_mappings[:8])} visible mapping rewrite(s), "
        f"{len(route_items[:6])} active route decision(s), and {len(key_joins[:6])} key join or lookup rewrite(s). "
        f"Validation is currently {verdict}."
    )

    return {
        "headline": "Traceability report",
        "summary": summary,
        "main_mappings": main_mappings[:8],
        "route_items": route_items[:6],
        "key_joins": key_joins[:6],
        "auto_applied_decisions": auto_applied[:8],
        "follow_up_count": follow_up_count,
        "cte_lineage": build_cte_lineage_summary(discovery),
    }


def _failure_linked_checks(review_item: dict, failed_checks: list[str], suspect_terms: list[str]) -> list[str]:
    if not failed_checks:
        return []
    haystack = _review_item_haystack(review_item)
    linked = []
    lowered_haystack = haystack.lower()
    for check in failed_checks:
        if str(review_item.get("blocking")).lower() == "true" and check == "Execution Success":
            linked.append(check)
            continue
        for term in suspect_terms:
            clean = str(term).strip().lower()
            if clean and len(clean) >= 4 and clean in lowered_haystack:
                linked.append(check)
                break
    return sorted(dict.fromkeys(linked))


def _review_item_haystack(review_item: dict) -> str:
    values = [
        review_item.get("review_key", ""),
        review_item.get("review_type", ""),
        review_item.get("title", ""),
        review_item.get("summary", ""),
        review_item.get("source_span", ""),
        review_item.get("source_table", ""),
        review_item.get("category", ""),
        review_item.get("override_key", ""),
        review_item.get("override_value", ""),
        review_item.get("reviewer_recommendation", ""),
        review_item.get("reviewer_what", ""),
    ]
    if review_item.get("candidate_targets"):
        values.extend([str(item) for item in review_item.get("candidate_targets", [])[:8]])
    return " ".join(str(item) for item in values if str(item).strip())


def _why_now(review_item: dict, failure_linked_checks: list[str]) -> str:
    if failure_linked_checks:
        return f"This item is linked to failed validation check(s): {', '.join(failure_linked_checks)}."
    if review_item.get("blocking"):
        return "This item currently blocks trusted output or review readiness."
    if str(review_item.get("review_type", "")).strip().lower() == "multi_target_route":
        return "This route matters only if the current validation outcome or trust posture requires route confirmation."
    return "This is follow-up review context, not an immediate correctness blocker."


def _recommended_action_label(review_item: dict) -> str:
    recommendations = review_item.get("recommendations", []) or []
    if recommendations:
        label = str(recommendations[0].get("label", "")).strip()
        if label:
            return label
    if review_item.get("blocking"):
        return "Resolve conflict"
    if str(review_item.get("review_type", "")).strip().lower() == "multi_target_route":
        return "Confirm route"
    return "Review later"


def _headline(line_count: int, tables: list[str], ctes: list[dict], statement_sql: str) -> str:
    if "GROUP BY" in statement_sql.upper():
        return f"Aggregate query across {len(tables)} physical table(s) and {len(ctes)} CTE(s)."
    if "UNION" in statement_sql.upper():
        return f"Set-based query across {len(tables)} physical table(s) and {len(ctes)} CTE(s)."
    return f"Relational query across {len(tables)} physical table(s) and {len(ctes)} CTE(s), spanning {line_count} lines."


def _query_type(statement_sql: str, pattern_codes: Iterable[str]) -> str:
    sql = statement_sql.upper()
    codes = set(pattern_codes)
    if "GROUP BY" in sql or any(code in codes for code in {"history_max_key_id", "history_min_key_id"}):
        return "Aggregate reporting query"
    if "provider_composite_key" in codes:
        return "Provider lookup query"
    if "CASE" in sql:
        return "Rule-heavy transformation query"
    return "Relational selection query"


def _query_grain(pattern_codes: Iterable[str], multi_target_reviews: list[dict], statement_sql: str) -> str:
    codes = set(pattern_codes)
    if any("CHRG" in str(item.get("source_table", "")).upper() for item in multi_target_reviews):
        return "Mixed or route-dependent grain"
    if "provider_composite_key" in codes:
        return "Provider grain"
    if "GROUP BY" in statement_sql.upper():
        return "Grouped reporting grain"
    return "Record-level grain"


def _known_risks(
    patterns: list[dict],
    coverage: dict,
    multi_target_reviews: list[dict],
    consistency_findings: list[dict],
) -> list[str]:
    risks = []
    if (coverage or {}).get("unmapped_count", 0):
        risks.append(f"{coverage.get('unmapped_count', 0)} unmapped column(s) still need review.")
    if multi_target_reviews:
        risks.append(f"{len(multi_target_reviews)} multi-target route decision(s) are present.")
    if consistency_findings:
        risks.append(f"{len(consistency_findings)} consistency finding(s) may affect trust in the conversion.")
    severe_patterns = [item.get("label", "") for item in patterns if str(item.get("severity", "")).lower() == "high"]
    for label in severe_patterns[:3]:
        risks.append(f"High-severity pattern detected: {label}.")
    return risks


def _next_validation_action(blocking_gaps: list[dict], triage: dict, failed_checks: list[dict]) -> str:
    if blocking_gaps:
        return "Resolve the remaining blocking review items or governed rules before trusting the validation outcome."
    if triage.get("recommended_fix_type"):
        return f"Review the suggested {triage['recommended_fix_type']} fix path and rerun validation."
    if failed_checks:
        return "Inspect the failing checks, confirm mapping/routing behavior, and rerun validation."
    return "No immediate action required."


def _business_validation_summary(comparison: dict, triage: dict, failed_checks: list[dict]) -> str:
    if comparison.get("match"):
        return "The converted SQL matched the synthetic legacy result on the current test scenarios."
    if triage.get("likely_root_cause"):
        return triage["likely_root_cause"]
    if failed_checks:
        first = failed_checks[0]
        return f"The first mismatch appears in {first.get('name', 'a validation check')}, so the converted SQL is still behaving differently from the legacy query."
    return "The validation run did not match, but the root cause could not be summarized yet."
