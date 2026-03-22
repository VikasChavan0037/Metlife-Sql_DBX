"""
Advisory-only Databricks SQL optimization findings.
"""
from __future__ import annotations

import re
from typing import List

from .contracts import DbxOptimizationFinding, to_dict


def analyze_databricks_optimization(converted_sql: str, discovery: dict, conversion_result: dict) -> List[dict]:
    findings: List[DbxOptimizationFinding] = []
    sql_upper = str(converted_sql or "").upper()
    normalized_sql = " ".join(str(converted_sql or "").split())

    if re.search(r"\bFROM\b[^;]*?,\s*[A-Z0-9_.]+\s+AS\s+[A-Z0-9_]+", sql_upper, flags=re.DOTALL):
        findings.append(DbxOptimizationFinding(
            finding_id="dbx_from_comma_joins",
            category="join_style",
            severity="medium",
            issue="The converted SQL still uses comma-style FROM joins in at least one scope.",
            evidence=["comma_style_from_clause"],
            recommendation="Prefer explicit JOIN clauses for Databricks readability and plan review. Keep this advisory unless semantics are revalidated.",
            confidence=0.88,
        ))

    if re.search(r"\bSELECT\s+\*", sql_upper):
        findings.append(DbxOptimizationFinding(
            finding_id="dbx_select_star",
            category="projection_pruning",
            severity="medium",
            issue="The converted SQL still uses SELECT * in at least one scope.",
            evidence=["SELECT *"],
            recommendation="Prefer explicit projections in Databricks so column pruning stays visible and downstream schema drift is easier to review.",
            confidence=0.85,
        ))

    if "LTRIM(RTRIM(" in sql_upper:
        findings.append(DbxOptimizationFinding(
            finding_id="dbx_trim_normalization",
            category="function_idiom",
            severity="low",
            issue="The converted SQL still uses nested LTRIM/RTRIM patterns.",
            evidence=["LTRIM(RTRIM(...))"],
            recommendation="Consider replacing nested LTRIM/RTRIM with TRIM where semantics are identical.",
            confidence=0.84,
        ))

    if re.search(r"\b(UPPER|LOWER|TRIM|LTRIM|RTRIM)\s*\([^)]+\)\s*(=|<>|!=|IN\b|LIKE\b)", sql_upper):
        findings.append(DbxOptimizationFinding(
            finding_id="dbx_function_wrapped_predicates",
            category="predicate_shape",
            severity="medium",
            issue="The converted SQL applies normalization functions directly inside predicates.",
            evidence=["function_wrapped_predicate"],
            recommendation="Review whether predicate-side normalization can be simplified or precomputed after semantics are locked. Function-wrapped predicates can make Databricks plan review and pruning harder.",
            confidence=0.78,
        ))

    if re.search(r"\bUNION\b(?!\s+ALL\b)", sql_upper):
        findings.append(DbxOptimizationFinding(
            finding_id="dbx_union_dedup",
            category="set_operation",
            severity="low",
            issue="The converted SQL uses UNION deduplication.",
            evidence=["UNION"],
            recommendation="Keep UNION only when deduplication is required. Otherwise consider UNION ALL after correctness review because deduplication can add Databricks shuffle cost.",
            confidence=0.72,
        ))

    if re.search(r"\bSELECT\s+DISTINCT\b", sql_upper) and re.search(r"\bGROUP\s+BY\b", sql_upper):
        findings.append(DbxOptimizationFinding(
            finding_id="dbx_distinct_groupby",
            category="aggregation_shape",
            severity="low",
            issue="The query uses DISTINCT and GROUP BY together.",
            evidence=["SELECT DISTINCT", "GROUP BY"],
            recommendation="Review whether both DISTINCT and GROUP BY are needed. In Databricks this can be a sign of redundant deduplication after migration.",
            confidence=0.69,
        ))

    cte_count = len(discovery.get("ctes", []) or [])
    if cte_count >= 4:
        findings.append(DbxOptimizationFinding(
            finding_id="dbx_cte_pressure",
            category="cte_shape",
            severity="low",
            issue="The query has a high CTE count, which can make Databricks plan review harder.",
            evidence=[f"cte_count:{cte_count}"],
            recommendation="Review whether repeated CTE layers can be simplified after correctness is locked. Do not collapse them without revalidation.",
            confidence=0.7,
        ))

    if normalized_sql.count("CASE ") >= 4:
        findings.append(DbxOptimizationFinding(
            finding_id="dbx_case_pressure",
            category="expression_shape",
            severity="low",
            issue="The converted SQL contains many CASE expressions.",
            evidence=[f"case_count:{normalized_sql.count('CASE ')}"],
            recommendation="Keep the current logic for correctness. After validation, review whether repeated CASE logic can be normalized into shared expressions or dimensions for Databricks readability.",
            confidence=0.64,
        ))

    route_resolutions = conversion_result.get("route_resolutions", []) or []
    dominant_routes = [item for item in route_resolutions if item.get("route_resolution") in {"dominant_usage_route", "lookup_key_route"}]
    if dominant_routes:
        findings.append(DbxOptimizationFinding(
            finding_id="dbx_route_governance",
            category="governed_route",
            severity="medium",
            issue="The conversion still depends on inferred routes for some source tables.",
            evidence=[f"{item.get('source_table')}->{item.get('resolved_target')}" for item in dominant_routes[:6]],
            recommendation="Publish these routes as governed rules before treating later Databricks optimization as stable.",
            confidence=0.82,
        ))

    if re.search(r"\bORDER\s+BY\b", sql_upper) and "LIMIT" not in sql_upper and "FETCH FIRST" not in sql_upper:
        findings.append(DbxOptimizationFinding(
            finding_id="dbx_global_order",
            category="result_sort",
            severity="low",
            issue="The query ends with a global ORDER BY without a limiting clause.",
            evidence=["ORDER BY without LIMIT"],
            recommendation="Keep this if result ordering is required. Otherwise consider dropping final sort for large Databricks workloads.",
            confidence=0.67,
        ))

    return [to_dict(item) for item in findings]
