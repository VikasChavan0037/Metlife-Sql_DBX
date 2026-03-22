"""Advisory critic agent for semantic risk review after deterministic conversion."""
from __future__ import annotations

from typing import Dict, List, Tuple

from ..agent_runtime import AgentRuntime
from ..contracts import CriticFinding, to_dict


AGENT_NAME = "critic"
PROMPT_VERSION = "v1"


class CriticAgent:
    def __init__(self, runtime: AgentRuntime, max_findings: int = 8):
        self.runtime = runtime
        self.max_findings = max_findings

    def analyze(self, original_sql: str, discovery: dict, conversion_result: dict, knowledge_base, retriever=None) -> Tuple[List[dict], dict, List[dict]]:
        heuristic = self._heuristic_findings(discovery, conversion_result)
        retrieval_hits = []
        if retriever is not None:
            retrieval_query = " ".join([
                discovery.get("filename", ""),
                " ".join(item.get("code", "") for item in discovery.get("detected_patterns", [])[:8]),
                " ".join(gap.get("category", "") for gap in conversion_result.get("gap_items", [])[:8]),
                str(conversion_result.get("quality_score", {}).get("total_score", "")),
            ])
            retrieval_hits = retriever.search(
                retrieval_query,
                top_k=6,
                doc_types=["benchmark_case", "rationalization", "decision_impact", "review_decision", "consistency"],
            )
        context = knowledge_base.build_context_bundle(
            query_tables=discovery.get("tables", []),
            pattern_codes=[item.get("code", "") for item in discovery.get("detected_patterns", [])],
            overrides=conversion_result.get("effective_overrides", {}),
        )
        payload = {
            "query": {
                "filename": discovery.get("filename"),
                "original_sql_preview": _sql_preview(original_sql),
                "converted_sql_preview": _sql_preview(conversion_result.get("converted_sql", "")),
                "tables": discovery.get("tables", [])[:12],
                "detected_patterns": discovery.get("detected_patterns", [])[:8],
                "pattern_recommendations": discovery.get("llm_pattern_recommendations", [])[:6],
                "route_resolutions": conversion_result.get("route_resolutions", [])[:8],
                "quality_score": conversion_result.get("quality_score", {}),
            },
            "validation": {
                "syntax_validation": conversion_result.get("syntax_validation", {}),
                "schema_validation": conversion_result.get("schema_validation", {}),
                "gap_items": _summarize_gap_items(conversion_result.get("gap_items", [])),
                "consistency_findings": _summarize_consistency_findings(conversion_result.get("consistency_findings", [])),
                "mapping_recommendations": conversion_result.get("mapping_recommendations", [])[:8],
                "fragment_rewrite_results": conversion_result.get("fragment_rewrite_results", [])[:6],
                "rationalization_entries": _summarize_rationalizations(conversion_result.get("rationalization_entries", [])),
            },
            "context": _summarize_context(context),
            "heuristic_findings": heuristic,
            "retrieved_evidence": retrieval_hits,
            "output_contract": {
                "findings": [
                    {
                        "finding_id": "string",
                        "severity": "low|medium|high",
                        "issue": "string",
                        "evidence": ["string"],
                        "recommended_action": "string",
                        "confidence": 0.0,
                    }
                ]
            },
        }
        system_prompt = (
            "You are a bounded SQL migration critic. Review the converted SQL for semantic risk only. "
            "Do not rewrite code. Do not restate syntax/schema checks unless they imply semantic risk. "
            "Prefer a short list of high-signal findings grounded in the supplied evidence. Return JSON only."
        )
        llm_payload, run = self.runtime.run_json(
            agent_name=AGENT_NAME,
            prompt_version=PROMPT_VERSION,
            system_prompt=system_prompt,
            user_payload=payload,
            input_artifact_refs=[discovery.get("filename", "uploaded.sql")],
        )
        normalized_findings = _normalize_findings_payload(llm_payload)
        if normalized_findings is not None:
            merged = _merge_critic_findings(heuristic, normalized_findings, self.max_findings)
            if run.get("status") == "success":
                run["status"] = "success_with_heuristic_seed"
            run["output_count"] = len(merged)
            run["notes"] = _append_retrieval_note(run.get("notes", ""), len(retrieval_hits))
            return merged, run, retrieval_hits
        run["status"] = "heuristic_only" if run.get("status") in {"unavailable", "failed", "disabled"} else run.get("status")
        run["output_count"] = len(heuristic)
        run["notes"] = _append_retrieval_note(run.get("notes", ""), len(retrieval_hits))
        return heuristic[: self.max_findings], run, retrieval_hits

    def _heuristic_findings(self, discovery: dict, conversion_result: dict) -> List[dict]:
        findings: List[CriticFinding] = []
        blocking_gaps = [gap for gap in conversion_result.get("gap_items", []) if gap.get("blocking")]
        cross_table_gaps = [gap for gap in blocking_gaps if gap.get("category") in {"cross_table_column_mapping", "cross_table_binding"}]
        route_resolutions = conversion_result.get("route_resolutions", [])
        dominant_routes = [item for item in route_resolutions if item.get("route_resolution") == "dominant_usage_route"]
        consistency_findings = conversion_result.get("consistency_findings", [])
        quality = conversion_result.get("quality_score", {}).get("total_score", 0)

        if cross_table_gaps:
            findings.append(CriticFinding(
                finding_id="critic_cross_table_binding",
                severity="high",
                issue="Cross-table bindings remain unresolved after deterministic rewrite.",
                evidence=[gap.get("source_span", "") for gap in cross_table_gaps[:6]],
                recommended_action="Review the mapped target path and promote a governed entity or join-path rule before signoff.",
                confidence=0.92,
            ))

        if dominant_routes:
            findings.append(CriticFinding(
                finding_id="critic_dominant_route",
                severity="medium",
                issue="The compiler selected one or more routes from observed usage rather than a published rule.",
                evidence=[f"{item.get('source_table')}->{item.get('resolved_target')}" for item in dominant_routes[:6]],
                recommended_action="Confirm the route in Review & Rerun and promote it only if it generalizes across the corpus.",
                confidence=0.81,
            ))

        if consistency_findings:
            findings.append(CriticFinding(
                finding_id="critic_consistency_pressure",
                severity="medium",
                issue="Knowledge-base inconsistencies are still implicated by this conversion.",
                evidence=[item.get("category", "") for item in consistency_findings[:6]],
                recommended_action="Resolve the highest-signal consistency findings before treating the conversion as review-ready.",
                confidence=0.76,
            ))

        if blocking_gaps and quality < 90:
            findings.append(CriticFinding(
                finding_id="critic_not_review_ready",
                severity="high",
                issue="The conversion is not review-ready because blocking ambiguities remain.",
                evidence=[f"blocking_gap_count:{len(blocking_gaps)}", f"score:{quality}"],
                recommended_action="Resolve blocking review items before synthetic validation signoff.",
                confidence=0.95,
            ))

        if not findings:
            findings.append(CriticFinding(
                finding_id="critic_low_risk",
                severity="low",
                issue="No major semantic risk was detected beyond the deterministic validations.",
                evidence=[f"score:{quality}"],
                recommended_action="Proceed to synthetic validation and confirm parity.",
                confidence=0.62,
            ))

        return [to_dict(item) for item in findings[: self.max_findings]]


def _merge_critic_findings(heuristic: List[dict], llm_items: List[dict], limit: int) -> List[dict]:
    merged: Dict[str, dict] = {}
    for item in heuristic:
        finding_id = item.get("finding_id")
        if not finding_id:
            continue
        item["source"] = item.get("source", "heuristic")
        merged[finding_id] = dict(item)
    for item in llm_items:
        finding_id = item.get("finding_id") or f"critic_llm_{len(merged) + 1}"
        candidate = {
            "finding_id": finding_id,
            "severity": item.get("severity", "medium"),
            "issue": item.get("issue", ""),
            "evidence": item.get("evidence", []),
            "recommended_action": item.get("recommended_action", ""),
            "confidence": float(item.get("confidence", 0.6)),
            "source": "llm",
        }
        current = merged.get(finding_id)
        if current is None or candidate["confidence"] >= current.get("confidence", 0):
            merged[finding_id] = candidate
    ranked = sorted(
        merged.values(),
        key=lambda item: ({"high": 0, "medium": 1, "low": 2}.get(item.get("severity", "medium"), 1), -float(item.get("confidence", 0))),
    )
    return ranked[:limit]


def _normalize_findings_payload(payload: dict | None) -> List[dict] | None:
    if not isinstance(payload, dict):
        return None
    for key in ("findings", "issues", "recommendations"):
        if isinstance(payload.get(key), list):
            return payload[key]
    return None


def _append_retrieval_note(current: str, hit_count: int) -> str:
    note = f"retrieval_hits={hit_count}"
    return note if not current else f"{current}; {note}"


def _sql_preview(sql_text: str, max_lines: int = 60, max_chars: int = 6000) -> str:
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
    summarized = []
    for item in items[:limit]:
        summarized.append({
            "source_span": item.get("source_span", ""),
            "category": item.get("category", ""),
            "severity": item.get("severity", ""),
            "blocking": item.get("blocking", False),
            "candidate_targets": item.get("candidate_targets", [])[:4],
            "recommended_action": item.get("recommended_action", ""),
        })
    return summarized


def _summarize_consistency_findings(items: List[dict], limit: int = 8) -> List[dict]:
    summarized = []
    for item in items[:limit]:
        summarized.append({
            "finding_id": item.get("finding_id", ""),
            "category": item.get("category", ""),
            "severity": item.get("severity", ""),
            "subject": item.get("subject", ""),
            "conflicting_evidence": item.get("conflicting_evidence", [])[:4],
            "recommended_resolution": item.get("recommended_resolution", ""),
        })
    return summarized


def _summarize_rationalizations(items: List[dict], limit: int = 20) -> List[dict]:
    summarized = []
    for item in items[:limit]:
        summarized.append({
            "source_clause": item.get("source_clause", "")[:200],
            "target_clause": item.get("target_clause", "")[:200],
            "transform_type": item.get("transform_type", ""),
            "evidence_refs": item.get("evidence_refs", [])[:4],
            "deterministic": item.get("deterministic", True),
        })
    return summarized


def _summarize_context(context: dict) -> dict:
    return {
        "tables": context.get("tables", [])[:12],
        "joins": context.get("joins", [])[:8],
        "history_rules": context.get("history_rules", [])[:6],
        "patterns": context.get("patterns", [])[:8],
        "conflicts": context.get("conflicts", [])[:8],
        "target_entity_registry": context.get("target_entity_registry", [])[:6],
        "join_path_registry": context.get("join_path_registry", [])[:6],
        "supplemental_rules": {
            "route_rules": context.get("supplemental_rules", {}).get("route_rules", [])[:6],
            "derived_rules": context.get("supplemental_rules", {}).get("derived_rules", [])[:6],
        },
        "overrides": context.get("overrides", {}),
    }
