"""
Report generation for discovery, conversion, and testing runs.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from .presentation import (
    build_conversion_explanation,
    build_cte_lineage_summary,
    build_mapping_trace_summary,
    build_rationalization_markdown,
    build_review_queue_summary,
    build_score_explanation,
)


def generate_rationalization_report(
    filename,
    original_sql,
    converted_sql,
    discovery,
    accuracy_report,
    syntax_validation,
    schema_validation,
    diff_report,
    transformation_log,
    kb_stats,
    model_used,
    run_metadata=None,
    gap_items=None,
    quality_score=None,
    review_queue=None,
    consistency_findings=None,
    agent_runs=None,
    pattern_recommendations=None,
    mapping_recommendations=None,
    fragment_rewrite_results=None,
    critic_findings=None,
    retrieval_traces=None,
    scenario_plan=None,
    triage_recommendation=None,
    decision_impact_summary=None,
    review_delta_summary=None,
    effective_patches=None,
    dbx_optimization_findings=None,
    route_resolutions=None,
    test_result: Optional[dict] = None,
    run_log=None,
    auto_applied_recommendations=None,
    first_pass_metrics=None,
):
    gap_items = gap_items or []
    quality_score = quality_score or {}
    review_queue = review_queue or []
    consistency_findings = consistency_findings or []
    agent_runs = agent_runs or []
    pattern_recommendations = pattern_recommendations or []
    mapping_recommendations = mapping_recommendations or []
    fragment_rewrite_results = fragment_rewrite_results or []
    critic_findings = critic_findings or []
    retrieval_traces = retrieval_traces or {}
    scenario_plan = scenario_plan or {}
    triage_recommendation = triage_recommendation or {}
    decision_impact_summary = decision_impact_summary or {}
    review_delta_summary = review_delta_summary or {}
    effective_patches = effective_patches or []
    dbx_optimization_findings = dbx_optimization_findings or []
    route_resolutions = route_resolutions or []
    run_log = run_log or []
    auto_applied_recommendations = auto_applied_recommendations or []
    first_pass_metrics = first_pass_metrics or {}
    mapping_trace_summary = build_mapping_trace_summary(transformation_log, [])
    conversion_explanation = build_conversion_explanation(
        filename,
        discovery,
        {
            "quality_score": quality_score,
            "decision_impact_summary": decision_impact_summary,
            "gap_items": gap_items,
            "dbx_optimization_findings": dbx_optimization_findings,
            "auto_applied_recommendations": auto_applied_recommendations,
            "first_pass_metrics": first_pass_metrics,
            "route_resolutions": route_resolutions,
        },
        mapping_trace_summary,
        test_result=test_result,
    )
    rationalization_markdown = build_rationalization_markdown(
        filename,
        discovery,
        {
            "quality_score": quality_score,
            "decision_impact_summary": decision_impact_summary,
            "gap_items": gap_items,
            "dbx_optimization_findings": dbx_optimization_findings,
            "auto_applied_recommendations": auto_applied_recommendations,
            "first_pass_metrics": first_pass_metrics,
        },
        mapping_trace_summary,
        test_result=test_result,
    )
    report = {
        "metadata": {
            "filename": filename,
            "generated_at": datetime.utcnow().isoformat() + "Z",
            "model_used": model_used,
            "original_lines": len(original_sql.strip().splitlines()),
            "converted_lines": len(converted_sql.strip().splitlines()),
            "run_metadata": run_metadata or {},
        },
        "sections": [],
        "mapping_trace_summary": mapping_trace_summary,
        "conversion_explanation": conversion_explanation,
        "score_explanation": build_score_explanation(
            quality_score,
            first_pass_metrics,
            (discovery or {}).get("query_summary", {}).get("coverage_pct", (discovery or {}).get("coverage", {}).get("coverage_pct", 0.0)),
            len(review_queue),
            len(gap_items),
        ),
        "review_queue_summary": build_review_queue_summary(review_queue, (discovery or {}).get("multi_target_reviews", []), []),
        "cte_lineage_summary": build_cte_lineage_summary(discovery),
        "rationalization_markdown": rationalization_markdown,
        "run_log": run_log,
        "auto_applied_recommendations": auto_applied_recommendations,
        "first_pass_metrics": first_pass_metrics,
    }

    report["sections"].append({
        "id": 1,
        "title": "Knowledge Base Reference",
        "description": "Workbook version and parsed mapping statistics used during the run.",
        "status": "pass" if kb_stats.get("column_mappings", 0) else "warn",
        "data": kb_stats,
    })

    report["sections"].append({
        "id": 2,
        "title": "Discovery Dossier",
        "description": "Compiler discovery output over the source SQL.",
        "status": "pass",
        "data": {
            "tables": discovery.get("tables", []),
            "ctes": discovery.get("ctes", []),
            "detected_patterns": discovery.get("detected_patterns", []),
            "parameters": discovery.get("parameters", []),
            "db2_functions": discovery.get("db2_functions", []),
            "complexity": discovery.get("complexity", {}),
        },
    })

    coverage = discovery.get("coverage", {})
    report["sections"].append({
        "id": 3,
        "title": "Mapping Coverage",
        "description": "Exact mapping coverage across physical business columns.",
        "status": "pass" if coverage.get("coverage_pct", 0) >= 80 else "warn" if coverage.get("coverage_pct", 0) >= 50 else "fail",
        "data": coverage,
    })

    report["sections"].append({
        "id": 4,
        "title": "Pattern Recommendations",
        "description": "Additional agent-assisted semantic patterns recommended on top of deterministic discovery.",
        "status": "warn" if pattern_recommendations else "pass",
        "data": pattern_recommendations,
    })

    report["sections"].append({
        "id": 5,
        "title": "Run Timeline",
        "description": "Stage-by-stage orchestration log for this run.",
        "status": "pass" if run_log else "pending",
        "data": run_log,
    })

    report["sections"].append({
        "id": 6,
        "title": "First-Pass Straight Mappings",
        "description": "High-confidence file-scoped decisions auto-applied before the final conversion output was scored.",
        "status": "pass" if auto_applied_recommendations else "pending",
        "data": auto_applied_recommendations,
    })

    report["sections"].append({
        "id": 7,
        "title": "First-Pass Lift",
        "description": "How much the first-pass reducer improved score and reduced manual review before human confirmation.",
        "status": "pass" if first_pass_metrics else "pending",
        "data": first_pass_metrics,
    })

    report["sections"].append({
        "id": 8,
        "title": "Conversion Walkthrough",
        "description": "Merged explanation of route choices, main mappings, and remaining reviewer attention points.",
        "status": "pass" if conversion_explanation else "warn",
        "data": conversion_explanation,
    })

    report["sections"].append({
        "id": 9,
        "title": "Mapping Trace Summary",
        "description": "Readable summary of the main source-to-target rewrites.",
        "status": "pass" if mapping_trace_summary else "warn",
        "data": mapping_trace_summary,
    })

    report["sections"].append({
        "id": 10,
        "title": "Rationalization Narrative",
        "description": "Markdown narrative explaining the conversion and remaining blockers.",
        "status": "pass" if rationalization_markdown else "warn",
        "data": rationalization_markdown,
    })

    report["sections"].append({
        "id": 11,
        "title": "Rationalization Entries",
        "description": "Every deterministic or model-assisted rewrite captured for review.",
        "status": "pass" if transformation_log else "warn",
        "data": transformation_log,
    })

    report["sections"].append({
        "id": 12,
        "title": "Gap Register",
        "description": "Surfaced ambiguities and missing evidence that still need human review.",
        "status": "warn" if gap_items else "pass",
        "data": gap_items,
    })

    report["sections"].append({
        "id": 13,
        "title": "Review Queue",
        "description": "Reviewer-facing actions, recommendations, and route decisions before rerun.",
        "status": "warn" if review_queue else "pass",
        "data": review_queue,
    })

    report["sections"].append({
        "id": 14,
        "title": "Consistency Findings",
        "description": "Inconsistencies across mappings, routes, and join-path evidence that affect trust in the conversion.",
        "status": "warn" if consistency_findings else "pass",
        "data": consistency_findings,
    })

    report["sections"].append({
        "id": 15,
        "title": "Mapping Recommendations",
        "description": "Agent-assisted reviewer suggestions for gaps, routes, and governance candidates.",
        "status": "warn" if mapping_recommendations else "pass",
        "data": mapping_recommendations,
    })

    report["sections"].append({
        "id": 16,
        "title": "Fragment Rewrite Suggestions",
        "description": "Bounded AI rewrite proposals for unresolved local fragments. These are advisory until reviewed.",
        "status": "warn" if fragment_rewrite_results else "pass",
        "data": fragment_rewrite_results,
    })

    report["sections"].append({
        "id": 17,
        "title": "Critic Findings",
        "description": "Advisory semantic risk findings produced after deterministic conversion.",
        "status": "warn" if critic_findings else "pass",
        "data": critic_findings,
    })

    report["sections"].append({
        "id": 18,
        "title": "Agent Telemetry",
        "description": "Bounded agent runs, prompt versions, and token usage for this workflow.",
        "status": "pass" if agent_runs else "pending",
        "data": agent_runs,
    })

    report["sections"].append({
        "id": 19,
        "title": "Retrieval Traces",
        "description": "Evidence retrieved for agent reasoning from exact and semantic retrieval layers.",
        "status": "pass" if retrieval_traces else "pending",
        "data": retrieval_traces,
    })

    report["sections"].append({
        "id": 20,
        "title": "Synthetic Scenario Plan",
        "description": "Discovery-driven fixture scenarios for validation coverage.",
        "status": "pass" if scenario_plan else "pending",
        "data": scenario_plan,
    })

    report["sections"].append({
        "id": 21,
        "title": "Validation",
        "description": "Syntax, schema, and diff summary for the converted SQL.",
        "status": "pass" if syntax_validation.get("valid") and schema_validation.get("valid") else "warn",
        "data": {
            "syntax": syntax_validation,
            "schema": schema_validation,
            "diff": diff_report,
        },
    })

    if test_result:
        report["sections"].append({
            "id": 22,
            "title": "Synthetic Execution",
            "description": "Legacy vs converted execution on deterministic fixtures.",
            "status": "pass" if test_result.get("comparison", {}).get("match") else "fail",
            "data": test_result,
        })
    else:
        report["sections"].append({
            "id": 22,
            "title": "Synthetic Execution",
            "description": "Not run yet.",
            "status": "pending",
            "data": {},
        })

    report["sections"].append({
        "id": 20,
        "title": "Test Triage Recommendation",
        "description": "Agent-assisted root-cause diagnosis for synthetic validation outcomes.",
        "status": "warn" if triage_recommendation else "pending",
        "data": triage_recommendation,
    })

    report["sections"].append({
        "id": 21,
        "title": "Decision Impact Summary",
        "description": "Explains what reviewer decisions changed, what still blocks quality, and whether governed rules are still missing.",
        "status": "warn" if decision_impact_summary and not decision_impact_summary.get("review_ready") else "pass",
        "data": decision_impact_summary,
    })

    report["sections"].append({
        "id": 22,
        "title": "Effective Patch Layer",
        "description": "Typed review patches currently affecting recompilation, including metadata-only outcomes.",
        "status": "pass" if effective_patches else "pending",
        "data": effective_patches,
    })

    report["sections"].append({
        "id": 23,
        "title": "Review Delta Summary",
        "description": "How the effective patch layer changed the compiled SQL, report, and quality score between runs.",
        "status": "pass" if review_delta_summary else "pending",
        "data": review_delta_summary,
    })

    report["sections"].append({
        "id": 24,
        "title": "Databricks Tuning Opportunities",
        "description": "Advisory-only Databricks SQL tuning ideas surfaced after conversion. These do not affect correctness gates or rewrite the SQL automatically.",
        "status": "warn" if dbx_optimization_findings else "pass",
        "data": dbx_optimization_findings,
    })

    report["sections"].append({
        "id": 25,
        "title": "Quality Score",
        "description": "Weighted benchmark-oriented score for review readiness.",
        "status": "pass" if quality_score.get("review_ready") else "warn",
        "data": {
            "accuracy_report": accuracy_report,
            "quality_score": quality_score,
        },
    })

    scored_sections = [section for section in report["sections"] if section["status"] in {"pass", "warn", "fail"}]
    passed = sum(1 for section in scored_sections if section["status"] == "pass")
    total = len(scored_sections)
    score_pct = round((passed / total) * 100) if total else 0
    report["sections"].append({
        "id": 26,
        "title": "Final Scorecard",
        "description": "Summary of validation and review readiness.",
        "status": "pass" if quality_score.get("review_ready") else "warn",
        "data": {
            "passed_sections": passed,
            "total_sections": total,
            "report_score": score_pct,
            "benchmark_score": quality_score.get("total_score", 0),
            "review_ready": quality_score.get("review_ready", False),
            "decision_impact_summary": decision_impact_summary,
        },
    })
    report["score"] = quality_score.get("total_score", score_pct)
    return report
