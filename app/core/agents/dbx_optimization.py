"""Advisory Databricks optimization agent for post-conversion review."""
from __future__ import annotations

from typing import Dict, List, Tuple

from ..agent_runtime import AgentRuntime
from ..contracts import DbxOptimizationFinding, to_dict
from ..dbx_optimizer import analyze_databricks_optimization


AGENT_NAME = "dbx_optimization"
PROMPT_VERSION = "v1"


class DbxOptimizationAgent:
    def __init__(self, runtime: AgentRuntime, max_findings: int = 8):
        self.runtime = runtime
        self.max_findings = max_findings

    def analyze(
        self,
        converted_sql: str,
        discovery: dict,
        conversion_result: dict,
        knowledge_base,
        retriever=None,
    ) -> Tuple[List[dict], dict, List[dict]]:
        heuristic = analyze_databricks_optimization(converted_sql, discovery, conversion_result)
        retrieval_hits = []
        if retriever is not None:
            retrieval_query = " ".join([
                discovery.get("filename", ""),
                " ".join(item.get("code", "") for item in discovery.get("detected_patterns", [])[:8]),
                " ".join(item.get("category", "") for item in heuristic[:8]),
                " ".join(item.get("issue", "") for item in heuristic[:4]),
                " ".join(item.get("source_table", "") for item in conversion_result.get("route_resolutions", [])[:6]),
            ])
            retrieval_hits = retriever.search(
                retrieval_query,
                top_k=6,
                doc_types=[
                    "benchmark_case",
                    "rationalization",
                    "decision_impact",
                    "review_decision",
                    "artifact_note",
                    "consistency",
                    "failure_summary",
                ],
            )
        context = knowledge_base.build_context_bundle(
            query_tables=discovery.get("tables", []),
            pattern_codes=[item.get("code", "") for item in discovery.get("detected_patterns", [])],
            overrides=conversion_result.get("effective_overrides", {}),
        )
        payload = {
            "query": {
                "filename": discovery.get("filename"),
                "converted_sql_preview": _sql_preview(converted_sql),
                "table_count": len(discovery.get("tables", []) or []),
                "cte_count": len(discovery.get("ctes", []) or []),
                "join_count": len(discovery.get("joins", []) or []),
                "detected_patterns": discovery.get("detected_patterns", [])[:10],
            },
            "compiler_context": {
                "quality_score": conversion_result.get("quality_score", {}),
                "syntax_validation": conversion_result.get("syntax_validation", {}),
                "schema_validation": conversion_result.get("schema_validation", {}),
                "route_resolutions": conversion_result.get("route_resolutions", [])[:8],
                "gap_items": _summarize_gap_items(conversion_result.get("gap_items", [])),
                "critic_findings": conversion_result.get("critic_findings", [])[:6],
                "fragment_rewrite_results": conversion_result.get("fragment_rewrite_results", [])[:6],
            },
            "context": _summarize_context(context),
            "deterministic_findings": heuristic,
            "retrieved_evidence": retrieval_hits,
            "output_contract": {
                "findings": [
                    {
                        "finding_id": "string",
                        "category": "projection_pruning|join_style|predicate_shape|cte_shape|result_sort|expression_shape|governed_route|set_operation|other",
                        "severity": "low|medium|high",
                        "issue": "string",
                        "evidence": ["string"],
                        "recommendation": "string",
                        "confidence": 0.0,
                    }
                ]
            },
        }
        system_prompt = (
            "You are a bounded Databricks SQL optimization advisor. "
            "Review the already converted Databricks SQL for idiomatic and plan-review issues only. "
            "Do not change semantics, do not propose risky join hints without evidence, and do not block correctness. "
            "Optimization advice must remain advisory and grounded in the supplied SQL, compiler context, and retrieved evidence. "
            "Return JSON only."
        )
        llm_payload, run = self.runtime.run_json(
            agent_name=AGENT_NAME,
            prompt_version=PROMPT_VERSION,
            system_prompt=system_prompt,
            user_payload=payload,
            input_artifact_refs=[discovery.get("filename", "uploaded.sql")],
            response_keys=["findings"],
        )
        normalized_findings = _normalize_findings_payload(llm_payload)
        if normalized_findings is not None:
            merged = _merge_findings(heuristic, normalized_findings, self.max_findings)
            if run.get("status") == "success":
                run["status"] = "success_with_heuristic_seed"
            run["output_count"] = len(merged)
            run["notes"] = _append_retrieval_note(run.get("notes", ""), len(retrieval_hits))
            return merged, run, retrieval_hits
        run["status"] = "heuristic_only" if run.get("status") in {"unavailable", "failed", "disabled"} else run.get("status")
        run["output_count"] = len(heuristic[: self.max_findings])
        run["notes"] = _append_retrieval_note(run.get("notes", ""), len(retrieval_hits))
        return heuristic[: self.max_findings], run, retrieval_hits


def _normalize_findings_payload(payload: dict | None) -> List[dict] | None:
    if not isinstance(payload, dict):
        return None
    if isinstance(payload.get("findings"), list):
        return payload["findings"]
    if isinstance(payload.get("recommendations"), list):
        return payload["recommendations"]
    return None


def _merge_findings(heuristic: List[dict], llm_items: List[dict], limit: int) -> List[dict]:
    merged: Dict[str, dict] = {}
    for item in heuristic:
        finding_id = item.get("finding_id")
        if not finding_id:
            continue
        merged[finding_id] = {
            **item,
            "source": item.get("source", "heuristic"),
            "advisory_only": True,
        }
    for item in llm_items:
        finding_id = str(item.get("finding_id") or f"dbx_opt_llm_{len(merged) + 1}").strip()
        if not finding_id:
            continue
        candidate = to_dict(DbxOptimizationFinding(
            finding_id=finding_id,
            category=str(item.get("category", "other")),
            severity=str(item.get("severity", "medium")),
            issue=str(item.get("issue", "")),
            evidence=[str(value) for value in (item.get("evidence", []) or []) if str(value).strip()],
            recommendation=str(item.get("recommendation", "")),
            confidence=float(item.get("confidence", 0.6)),
            advisory_only=True,
            source="llm",
        ))
        current = merged.get(finding_id)
        if current is None or candidate["confidence"] >= current.get("confidence", 0):
            merged[finding_id] = candidate
    ranked = sorted(
        merged.values(),
        key=lambda item: (
            {"high": 0, "medium": 1, "low": 2}.get(str(item.get("severity", "medium")).lower(), 1),
            -float(item.get("confidence", 0.0)),
        ),
    )
    return ranked[:limit]


def _append_retrieval_note(current: str, hit_count: int) -> str:
    note = f"retrieval_hits={hit_count}"
    return note if not current else f"{current}; {note}"


def _sql_preview(sql_text: str, max_lines: int = 50, max_chars: int = 5000) -> str:
    lines = (sql_text or "").splitlines()
    if len(lines) > max_lines:
        head = lines[: max_lines // 2]
        tail = lines[-(max_lines // 2):]
        lines = head + ["-- ... truncated ..."] + tail
    preview = "\n".join(lines)
    if len(preview) > max_chars:
        preview = preview[: max_chars - 20] + "\n-- ... truncated ..."
    return preview


def _summarize_gap_items(items: List[dict], limit: int = 8) -> List[dict]:
    return [
        {
            "source_span": item.get("source_span", ""),
            "category": item.get("category", ""),
            "severity": item.get("severity", ""),
            "blocking": item.get("blocking", False),
            "recommended_action": item.get("recommended_action", ""),
        }
        for item in items[:limit]
    ]


def _summarize_context(context: dict) -> dict:
    return {
        "tables": context.get("tables", [])[:12],
        "joins": context.get("joins", [])[:8],
        "patterns": context.get("patterns", [])[:8],
        "conflicts": context.get("conflicts", [])[:8],
        "target_entity_registry": context.get("target_entity_registry", [])[:6],
        "join_path_registry": context.get("join_path_registry", [])[:6],
        "supplemental_rules": {
            "route_rules": context.get("supplemental_rules", {}).get("route_rules", [])[:6],
            "derived_rules": context.get("supplemental_rules", {}).get("derived_rules", [])[:6],
            "lookup_key_rules": context.get("supplemental_rules", {}).get("lookup_key_rules", [])[:6],
            "split_column_rules": context.get("supplemental_rules", {}).get("split_column_rules", [])[:6],
            "unsupported_field_rules": context.get("supplemental_rules", {}).get("unsupported_field_rules", [])[:6],
        },
    }
