"""
Human-in-the-loop review workflow helpers.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from typing import Dict, List, Optional

from .contracts import to_dict


def build_multi_target_reviews(discovery: dict, knowledge_base, active_overrides: Optional[dict] = None, route_resolutions: Optional[List[dict]] = None) -> List[dict]:
    active_overrides = active_overrides or {}
    route_resolution_map = {
        (str(item.get("source_table", "")).upper(), str(item.get("scope_name", "")).upper()): item
        for item in (route_resolutions or [])
        if item.get("source_table")
    }
    columns_by_table = defaultdict(lambda: defaultdict(list))
    for ref in discovery.get("column_refs", []):
        resolved = ref.get("resolved_table")
        if not resolved:
            continue
        mapping = knowledge_base.lookup_column_mapping(resolved, ref.get("column", ""))
        if not mapping or not mapping.usdh_table or mapping.usdh_column.lower().startswith("not available"):
            continue
        source_table = resolved.upper()
        target_name = f"{mapping.usdh_schema}.{mapping.usdh_table}"
        columns_by_table[source_table][target_name].append(ref.get("column", ""))

    reviews = []
    for source_table, targets in columns_by_table.items():
        if len(targets) < 2:
            continue
        source_short = source_table.split(".")[-1]
        base_mapping = knowledge_base.lookup_table_mapping(source_table)
        route_rule = knowledge_base.lookup_route_rule(source_table)
        override_key = f"route:{source_short}"
        resolution = route_resolution_map.get((source_table.upper(), item_scope.upper())) if (item_scope := next((ref.get("scope_name", "") for ref in discovery.get("column_refs", []) if (ref.get("resolved_table") or "").upper() == source_table.upper()), "")) else None
        active_target = active_overrides.get(override_key) or active_overrides.get(f"route:{source_table}")
        if not active_target and route_rule:
            active_target = f"{route_rule.target_schema}.{route_rule.target_table}"
        if not active_target and resolution:
            active_target = resolution.get("resolved_target")
        candidate_targets = []
        for target_name, columns in sorted(targets.items(), key=lambda item: (-len(item[1]), item[0])):
            candidate_targets.append({
                "target": target_name,
                "mapped_column_count": len(columns),
                "columns": sorted(dict.fromkeys(columns)),
            })
        recommendations = []
        for item in candidate_targets:
            recommendations.append({
                "label": f"Route to {item['target']}",
                "action_type": "route_override",
                "override_key": override_key,
                "override_value": item["target"],
                "rationale": f"{item['mapped_column_count']} mapped columns in this query land on {item['target']}",
            })
        reviews.append({
            "review_key": f"route:{source_table}",
            "review_type": "multi_target_route",
            "source_table": source_table,
            "base_target": f"{base_mapping.usdh_schema}.{base_mapping.usdh_table}" if base_mapping else None,
            "active_target": active_target,
            "blocking": not bool(active_target),
            "summary": (
                f"{source_short} maps to multiple USDH targets in this query and needs reviewer confirmation."
                if not active_target else
                f"{source_short} maps to multiple USDH targets; current route is resolved to {active_target}."
            ),
            "resolution_source": getattr(route_rule, "source_type", "review") if route_rule else (resolution.get("route_resolution") if resolution else ("review_override" if active_target else None)),
            "candidate_targets": candidate_targets,
            "override_key": override_key,
            "recommendations": recommendations,
        })
    return reviews


def build_consistency_findings(discovery: dict, knowledge_base, gap_items: Optional[List[dict]] = None, multi_target_reviews: Optional[List[dict]] = None) -> List[dict]:
    query_tables = discovery.get("tables", [])
    gap_tables = _gap_related_tables(gap_items or [])
    findings = []
    if gap_tables:
        findings = [
            dict(item)
            for item in knowledge_base.get_registry_snapshot().get("consistency_findings", [])
            if item.get("category") != "multi_target_route"
            and _finding_matches_query(item, query_tables)
            and _finding_matches_gap_tables(item, gap_tables)
        ]
        for item in findings:
            actions = list(item.get("candidate_actions", []))
            actions.extend(_governance_candidate_actions_for_registry_finding(item, knowledge_base))
            item["candidate_actions"] = _dedupe_actions(actions)
    findings_by_id = {item.get("finding_id"): item for item in findings}

    for review in multi_target_reviews or []:
        finding_id = f"query_route:{review.get('source_table', 'unknown')}"
        candidate_actions = _dedupe_actions(list(review.get("recommendations", [])) + _governance_candidate_actions_for_multi_target(review, knowledge_base))
        findings_by_id[finding_id] = {
            "finding_id": finding_id,
            "category": "query_multi_target_route",
            "severity": "high" if review.get("blocking") else "medium",
            "subject": review.get("source_table", ""),
            "conflicting_evidence": [candidate.get("target") for candidate in review.get("candidate_targets", []) if candidate.get("target")],
            "impact": "The current query references mappings that land on multiple USDH targets.",
            "recommended_resolution": "Confirm the intended target route in Review & Rerun and promote the rule only if it generalizes.",
            "candidate_actions": candidate_actions,
            "status": "pending" if review.get("blocking") else "resolved",
            "confidence": 0.9,
            "query_scoped": True,
        }

    for gap in gap_items or []:
        if gap.get("category") != "cross_table_column_mapping":
            continue
        finding_id = f"cross_table:{gap.get('source_span', 'unknown')}"
        candidate_actions = _dedupe_actions(build_gap_recommendations(gap) + _governance_candidate_actions_for_gap(gap, knowledge_base))
        findings_by_id[finding_id] = {
            "finding_id": finding_id,
            "category": "cross_table_binding",
            "severity": gap.get("severity", "high"),
            "subject": gap.get("source_span", ""),
            "conflicting_evidence": gap.get("candidate_targets", []),
            "impact": "The mapped USDH column lives on a different target table than the active route, and deterministic rebinding is incomplete.",
            "recommended_resolution": "Approve a route rule, derived rule, or join-path rule before treating the conversion as review-ready.",
            "candidate_actions": candidate_actions,
            "status": "pending",
            "confidence": gap.get("confidence", 0.85),
            "query_scoped": True,
        }

    findings = list(findings_by_id.values())
    findings.sort(key=lambda item: (0 if item.get("severity") == "high" else 1, item.get("category", ""), item.get("subject", "")))
    return findings


def build_review_queue(discovery: dict, gap_items: List[dict], multi_target_reviews: List[dict], consistency_findings: Optional[List[dict]] = None) -> List[dict]:
    queue = []
    for index, gap in enumerate(gap_items or [], start=1):
        queue.append({
            "review_key": f"gap:{index}:{gap.get('source_span', 'unknown')}",
            "review_type": "gap",
            "severity": gap.get("severity", "medium"),
            "blocking": bool(gap.get("blocking", False)),
            "title": _review_title_for_gap(gap),
            "summary": gap.get("missing_evidence", ""),
            "source_span": gap.get("source_span", ""),
            "category": gap.get("category", "unknown"),
            "recommendations": build_gap_recommendations(gap),
            "candidate_targets": gap.get("candidate_targets", []),
        })
    queue.extend(multi_target_reviews)
    for item in consistency_findings or []:
        queue.append({
            "review_key": f"consistency:{item.get('finding_id', 'unknown')}",
            "review_type": "consistency_finding",
            "severity": item.get("severity", "medium"),
            "blocking": item.get("severity", "medium") == "high",
            "title": f"{str(item.get('category', 'consistency')).replace('_', ' ').title()}: {item.get('subject', '')}",
            "summary": item.get("impact", ""),
            "source_span": item.get("subject", ""),
            "category": item.get("category", "consistency"),
            "recommendations": item.get("candidate_actions", []),
            "candidate_targets": item.get("conflicting_evidence", []),
        })
    queue.sort(key=lambda item: (0 if item.get("blocking") else 1, _severity_rank(item.get("severity", "medium")), item.get("review_type", ""), item.get("review_key", "")))
    return queue


def build_dbx_optimization_reviews(dbx_optimization_findings: Optional[List[dict]] = None) -> List[dict]:
    reviews = []
    for finding in dbx_optimization_findings or []:
        finding_id = str(finding.get("finding_id", "")).strip()
        if not finding_id:
            continue
        override_key = f"optimization:{finding_id}"
        override_value = json.dumps({
            "finding_id": finding_id,
            "category": finding.get("category", ""),
            "source": finding.get("source", "unknown"),
            "issue": finding.get("issue", ""),
            "recommendation": finding.get("recommendation", ""),
            "severity": finding.get("severity", "low"),
            "confidence": finding.get("confidence", 0.0),
        }, sort_keys=True)
        reviews.append({
            "review_key": f"dbx_opt:{finding_id}",
            "review_type": "dbx_optimization",
            "severity": finding.get("severity", "low"),
            "blocking": False,
            "title": f"Databricks optimization: {str(finding.get('category', 'optimization')).replace('_', ' ').title()}",
            "summary": finding.get("issue", ""),
            "source_span": finding_id,
            "category": "dbx_optimization",
            "recommendations": [
                {
                    "label": "Record advisory",
                    "action_type": "optimization_advisory",
                    "override_key": override_key,
                    "override_value": override_value,
                    "rationale": "Persist this Databricks optimization advisory as a reviewed optimization patch without changing compiled SQL.",
                },
                {
                    "label": "Submit optimization candidate",
                    "action_type": "optimization_governance_candidate",
                    "override_key": override_key,
                    "override_value": override_value,
                    "rationale": "Persist this Databricks optimization advisory and submit it for governance review as a reusable optimization note.",
                },
            ],
            "candidate_targets": finding.get("evidence", []),
        })
    return reviews


def build_gap_recommendations(gap: dict) -> List[dict]:
    category = gap.get("category", "")
    source_span = gap.get("source_span", "")
    candidates = [candidate for candidate in gap.get("candidate_targets", []) if candidate and not str(candidate).lower().startswith("not available")]
    unsupported_candidates = [candidate for candidate in gap.get("candidate_targets", []) if candidate and str(candidate).lower().startswith("not available")]
    override_key = _override_key_from_source_span(source_span)
    recommendations = []

    if category in {"cross_table_column_mapping", "split_or_missing_column_mapping"} and override_key and candidates:
        for candidate in candidates:
            recommendations.append({
                "label": f"Use {candidate}",
                "action_type": "column_override",
                "override_key": override_key,
                "override_value": candidate,
                "rationale": f"Reviewer can route {override_key} to {candidate} and rerun conversion.",
            })
        recommendations.append({
            "label": "Escalate mapping",
            "action_type": "mapping_follow_up",
            "rationale": "Candidate targets are ambiguous or split. Review workbook comments and confirm the intended USDH expression.",
        })
    elif category in {"cross_table_column_mapping", "split_or_missing_column_mapping"} and override_key and unsupported_candidates:
        recommendations.append({
            "label": "Mark unsupported",
            "action_type": "unsupported_field",
            "override_key": override_key,
            "override_value": "NULL",
            "rationale": "Workbook evidence indicates the target field is unavailable. Persist an explicit unsupported outcome and compile a NULL placeholder until a governed expression exists.",
        })
        recommendations.append({
            "label": "Escalate mapping",
            "action_type": "mapping_follow_up",
            "rationale": "Keep this as a governance/mapping follow-up if a real target expression should exist.",
        })
    elif category == "missing_pattern_rule":
        recommendations.append({
            "label": "Add workbook pattern rule",
            "action_type": "kb_update",
            "rationale": "Pattern-driven rewrite is blocked until the rule exists in the knowledge base.",
        })
        recommendations.append({
            "label": "Keep as review-required",
            "action_type": "manual_review",
            "rationale": "Do not silently rewrite until the pattern rule is confirmed by a reviewer.",
        })
    elif category == "unmapped_column":
        recommendations.append({
            "label": "Extend mapping workbook",
            "action_type": "kb_update",
            "rationale": "No exact column mapping exists yet for this source field.",
        })
    else:
        recommendations.append({
            "label": "Manual review required",
            "action_type": "manual_review",
            "rationale": gap.get("recommended_action", "Review the surfaced ambiguity and decide the next conversion action."),
        })
    return recommendations


def _governance_candidate_actions_for_multi_target(review: dict, knowledge_base) -> List[dict]:
    source_table = str(review.get("source_table", "")).split(".")[-1].upper()
    active_target = str(review.get("active_target") or review.get("base_target") or "").split(".")[-1].upper()
    candidate_targets = [str(item.get("target", "")).split(".")[-1].upper() for item in review.get("candidate_targets", []) if item.get("target")]
    actions = []
    entity_entry = _find_target_entity_candidate(knowledge_base, source_table, active_target, candidate_targets)
    if entity_entry:
        actions.append(_entity_candidate_action(entity_entry))
    return actions


def _governance_candidate_actions_for_gap(gap: dict, knowledge_base) -> List[dict]:
    source_parts = [part for part in str(gap.get("source_span", "")).split(".") if part]
    source_table = source_parts[-2].upper() if len(source_parts) >= 2 else ""
    candidate_targets = [str(item).split(".")[-2].upper() if "." in str(item) else str(item).upper() for item in gap.get("candidate_targets", [])]
    actions = []
    entity_entry = _find_target_entity_candidate(knowledge_base, source_table, "", candidate_targets)
    if entity_entry:
        actions.append(_entity_candidate_action(entity_entry))
    if len(candidate_targets) >= 2:
        join_path = knowledge_base.lookup_join_path(candidate_targets[0], candidate_targets[1])
        if join_path:
            actions.append(_join_path_candidate_action(join_path))
    return actions


def _governance_candidate_actions_for_registry_finding(finding: dict, knowledge_base) -> List[dict]:
    category = str(finding.get("category", "")).lower()
    evidence = [str(item).split(".")[-1].upper() for item in finding.get("conflicting_evidence", []) if item]
    subject = str(finding.get("subject", "")).upper()
    actions = []
    if category in {"missing_join_path", "cross_table_binding"} and len(evidence) >= 2:
        join_path = knowledge_base.lookup_join_path(evidence[0], evidence[1])
        if join_path:
            actions.append(_join_path_candidate_action(join_path))
    if category in {"multi_target_route", "query_multi_target_route"}:
        source_table = subject.split(":")[0].split(".")[-1].upper()
        entity_entry = _find_target_entity_candidate(knowledge_base, source_table, "", evidence)
        if entity_entry:
            actions.append(_entity_candidate_action(entity_entry))
    return actions


def _find_target_entity_candidate(knowledge_base, source_table: str, active_target: str, candidate_targets: List[str]):
    targets = {str(item or "").upper() for item in candidate_targets if item}
    if active_target:
        targets.add(active_target.upper())
    for entry in knowledge_base.target_entity_registry.values():
        if source_table and entry.source_ddm_table.upper() != source_table:
            continue
        entry_targets = {entry.canonical_usdh_table.upper()}
        entry_targets.update(table.upper() for table in entry.equivalent_usdh_tables if table)
        entry_targets.update(table.upper() for table in entry.related_usdh_tables if table)
        if targets & entry_targets and len(entry_targets) > 1:
            return entry
    return None


def _entity_candidate_action(entry) -> dict:
    return {
        "label": "Submit target entity candidate",
        "action_type": "entity_governance_candidate",
        "override_key": f"entity:{entry.source_ddm_table}:{entry.canonical_usdh_table}",
        "override_value": json.dumps(to_dict(entry), sort_keys=True),
        "rationale": "Submit the bootstrapped target-entity registry entry for governance review. It will not affect compilation until published.",
    }


def _join_path_candidate_action(join_path) -> dict:
    return {
        "label": "Submit join path candidate",
        "action_type": "join_path_governance_candidate",
        "override_key": f"join_path:{join_path.from_entity_id}->{join_path.to_entity_id}",
        "override_value": json.dumps(to_dict(join_path), sort_keys=True),
        "rationale": "Submit the join-path candidate for governance review. The compiler will consume it only after publish.",
    }


def _dedupe_actions(actions: List[dict]) -> List[dict]:
    seen = set()
    deduped = []
    for item in actions:
        signature = (
            item.get("label", ""),
            item.get("override_key", ""),
            item.get("override_value", ""),
        )
        if signature in seen:
            continue
        seen.add(signature)
        deduped.append(item)
    return deduped


def build_scenario_plan(discovery: dict, transformation_log: List[dict], gap_items: List[dict], multi_target_reviews: List[dict]) -> dict:
    patterns = discovery.get("detected_patterns", [])
    tables = discovery.get("tables", [])
    rationalization_types = {item.get("transform_type") for item in (transformation_log or [])}
    scenarios = []

    scenarios.append({
        "code": "baseline_projection",
        "label": "Baseline structural parity",
        "seed_strategy": "Generate aligned rows for all discovered physical tables and mapped target tables.",
        "required_tables": tables,
        "assertions": ["execution_success", "row_count", "column_count"],
        "evidence": "Always required for migrated SQL validation.",
    })

    pattern_codes = {pattern.get("code") for pattern in patterns}
    if {"history_max_key_id", "history_min_key_id"} & pattern_codes or "history_row_number_rewrite" in rationalization_types:
        scenarios.append({
            "code": "history_version_selection",
            "label": "History version routing",
            "seed_strategy": "Create duplicate business keys with competing historical versions and current/history indicators.",
            "required_tables": [table for table in tables if "CLM" in table.upper()],
            "assertions": ["latest_or_earliest_row_selected", "history_filter_respected"],
            "evidence": "Discovery detected a claim history pattern or the compiler emitted a history rewrite.",
        })
    if "cur_rec_indicator" in pattern_codes:
        scenarios.append({
            "code": "current_vs_history_rows",
            "label": "Current table elision",
            "seed_strategy": "Seed both current and non-current rows and validate current-table filtering behavior.",
            "required_tables": [table for table in tables if "CLM" in table.upper() or "PRVD" in table.upper()],
            "assertions": ["cur_rec_current_rows_only"],
            "evidence": "Discovery found CUR_REC_IND predicates.",
        })
    if "enum_filter" in pattern_codes:
        scenarios.append({
            "code": "enum_translation",
            "label": "Enum translation coverage",
            "seed_strategy": "Seed coded values that must translate to USDH enumerations before evaluation.",
            "required_tables": tables,
            "assertions": ["enum_predicates_preserved", "case_logic_preserved"],
            "evidence": "Discovery found enum-heavy filters or CASE logic.",
        })
    if "split_column_mapping" in pattern_codes or any(gap.get("category") == "split_or_missing_column_mapping" for gap in gap_items or []):
        scenarios.append({
            "code": "split_target_reconstruction",
            "label": "Split target reconstruction",
            "seed_strategy": "Seed source values that decompose into multiple target columns and validate reconstructed joins/filters.",
            "required_tables": tables,
            "assertions": ["split_key_components_materialized"],
            "evidence": "Discovery or conversion surfaced split-column mappings.",
        })
    if any(item.get("review_type") == "multi_target_route" for item in multi_target_reviews):
        scenarios.append({
            "code": "multi_target_route",
            "label": "Multi-target routing review",
            "seed_strategy": "Materialize all candidate target tables referenced by mapped columns and compare routed outputs.",
            "required_tables": [item.get("source_table") for item in multi_target_reviews],
            "assertions": ["routed_target_available", "cross_table_references_resolve"],
            "evidence": "One source table maps to multiple USDH targets in the reviewed query.",
        })
    if "composite_key_join_rewrite" in rationalization_types or "provider_composite_key" in pattern_codes:
        scenarios.append({
            "code": "composite_key_join",
            "label": "Composite-key join fidelity",
            "seed_strategy": "Seed structured natural-key components on both sides of the join and verify the join reconstructs correctly.",
            "required_tables": tables,
            "assertions": ["composite_join_match", "no_surrogate_key_dependency"],
            "evidence": "Conversion emitted a composite-key join rewrite or discovery found a provider composite-key pattern.",
        })
    if any(gap.get("category") == "cross_table_column_mapping" for gap in gap_items or []) or "join_rule_rewrite" in rationalization_types:
        scenarios.append({
            "code": "join_rule_path",
            "label": "Join-rule execution path",
            "seed_strategy": "Seed rows that require workbook join rules to resolve cross-table mapped columns.",
            "required_tables": tables,
            "assertions": ["join_rule_columns_resolve", "aggregates_stable"],
            "evidence": "Conversion relied on cross-table column access or join-rule rewrites.",
        })

    return {
        "scenario_count": len(scenarios),
        "scenarios": scenarios,
        "source_evidence": {
            "patterns": [pattern.get("code") for pattern in patterns],
            "rationalization_types": sorted(item for item in rationalization_types if item),
            "blocking_gap_categories": sorted({gap.get("category") for gap in gap_items or [] if gap.get("blocking")}),
        },
    }


def _finding_matches_query(finding: dict, query_tables: List[str]) -> bool:
    query_names = {table.split(".")[-1].upper() for table in query_tables or []}
    subject = str(finding.get("subject", "")).upper()
    evidence = " ".join(str(item) for item in finding.get("conflicting_evidence", [])).upper()
    return any(name in subject or name in evidence for name in query_names)


def _gap_related_tables(gap_items: List[dict]) -> set[str]:
    tables = set()
    for gap in gap_items:
        source_span = str(gap.get("source_span", "")).upper()
        candidates = [str(item).upper() for item in gap.get("candidate_targets", [])]
        for token in [source_span, *candidates]:
            parts = [part for part in token.replace("(", " ").replace(")", " ").replace(",", " ").split(".") if part]
            if len(parts) >= 2:
                tables.add(parts[-2])
            if parts:
                tables.add(parts[-1])
    return tables


def _finding_matches_gap_tables(finding: dict, gap_tables: set[str]) -> bool:
    if not gap_tables:
        return False
    subject = str(finding.get("subject", "")).upper()
    evidence = " ".join(str(item) for item in finding.get("conflicting_evidence", [])).upper()
    return any(table_name in subject or table_name in evidence for table_name in gap_tables)


def _override_key_from_source_span(source_span: str) -> Optional[str]:
    if not source_span:
        return None
    parts = [part for part in str(source_span).split(".") if part]
    if len(parts) >= 2:
        return f"{parts[-2].upper()}.{parts[-1].upper()}"
    return None


def _severity_rank(severity: str) -> int:
    return {"high": 0, "medium": 1, "low": 2}.get((severity or "medium").lower(), 1)


def _review_title_for_gap(gap: dict) -> str:
    category = gap.get("category", "gap").replace("_", " ").title()
    source_span = gap.get("source_span", "")
    return f"{category}: {source_span}" if source_span else category
