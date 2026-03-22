"""
Mapping recommendation agent for review-time candidate ranking.
"""
from __future__ import annotations

from typing import Dict, List, Tuple

from ..agent_runtime import AgentRuntime
from ..contracts import MappingRecommendation, to_dict


AGENT_NAME = "mapping_recommendation"
PROMPT_VERSION = "v1"


class MappingRecommendationAgent:
    def __init__(self, runtime: AgentRuntime, max_items: int = 12):
        self.runtime = runtime
        self.max_items = max_items

    def analyze(self, discovery: dict, conversion_result: dict, knowledge_base, retriever=None) -> Tuple[List[dict], dict, List[dict]]:
        review_items = list(conversion_result.get("review_queue", []))[: self.max_items]
        retrieval_context = []
        if retriever is not None:
            for item in review_items:
                query = " ".join([
                    str(item.get("review_key", "")),
                    str(item.get("title", "")),
                    str(item.get("summary", "")),
                    " ".join(str(candidate) for candidate in item.get("candidate_targets", [])[:4]),
                ])
                retrieval_context.append({
                    "review_key": item.get("review_key", ""),
                    "hits": retriever.search(
                        query,
                        top_k=4,
                        doc_types=["mapping_comment", "review_decision", "consistency", "lookup_rule", "split_rule", "unsupported_rule", "rationalization", "benchmark_case"],
                    ),
                })
        heuristic = self._heuristic_recommendations(review_items, conversion_result, knowledge_base, retrieval_context)
        payload = {
            "query": {
                "filename": discovery.get("filename"),
                "tables": discovery.get("tables", []),
                "detected_patterns": discovery.get("detected_patterns", []),
                "route_resolutions": conversion_result.get("route_resolutions", []),
            },
            "review_items": [
                {
                    "review_key": item.get("review_key"),
                    "review_type": item.get("review_type"),
                    "title": item.get("title"),
                    "summary": item.get("summary"),
                    "severity": item.get("severity"),
                    "candidate_targets": item.get("candidate_targets", []),
                    "recommendations": item.get("recommendations", []),
                }
                for item in review_items
            ],
            "context": knowledge_base.build_context_bundle(
                query_tables=discovery.get("tables", []),
                pattern_codes=[item.get("code", "") for item in discovery.get("detected_patterns", [])],
                overrides=conversion_result.get("effective_overrides", {}),
            ),
            "heuristic_recommendations": heuristic,
            "retrieved_evidence": retrieval_context,
            "output_contract": {
                "recommendations": [
                    {
                        "review_key": "string",
                        "recommendation_type": "string",
                        "candidate_value": "string",
                        "candidate_label": "string",
                        "why": "string",
                        "evidence_refs": ["string"],
                        "confidence": 0.0,
                        "file_only_ok": True,
                        "governance_candidate": False,
                    }
                ]
            },
        }
        system_prompt = (
            "You are a bounded mapping recommendation agent for legacy SQL migration. "
            "You must rank likely reviewer actions for surfaced gaps and inconsistencies. "
            "Do not invent candidate values that are not grounded in the provided context. "
            "Prefer governance promotion only when the recommendation looks reusable across queries. "
            "Return JSON only."
        )
        llm_payload, run = self.runtime.run_json(
            agent_name=AGENT_NAME,
            prompt_version=PROMPT_VERSION,
            system_prompt=system_prompt,
            user_payload=payload,
            input_artifact_refs=[discovery.get("filename", "uploaded.sql")],
            response_keys=["recommendations"],
        )
        if llm_payload and isinstance(llm_payload.get("recommendations"), list):
            merged = _merge_mapping_recommendations(heuristic, llm_payload["recommendations"])
            if run.get("status") == "success":
                run["status"] = "success_with_heuristic_seed"
            run["output_count"] = len(merged)
            run["notes"] = _append_retrieval_note(run.get("notes", ""), retrieval_context)
            return merged, run, retrieval_context
        run["status"] = "heuristic_only" if run.get("status") in {"unavailable", "failed", "disabled"} else run.get("status")
        run["output_count"] = len(heuristic)
        run["notes"] = _append_retrieval_note(run.get("notes", ""), retrieval_context)
        return heuristic, run, retrieval_context

    def _heuristic_recommendations(self, review_items: List[dict], conversion_result: dict, knowledge_base, retrieval_context: List[dict]) -> List[dict]:
        route_resolutions = {
            str(item.get("source_table", "")).split(".")[-1].upper(): item
            for item in conversion_result.get("route_resolutions", [])
        }
        retrieval_by_key = {item.get("review_key", ""): item.get("hits", []) for item in retrieval_context}
        recommendations: List[MappingRecommendation] = []
        for item in review_items:
            review_key = item.get("review_key", "")
            review_type = item.get("review_type", "")
            hits = retrieval_by_key.get(review_key, [])
            decision_hit = next((hit for hit in hits if hit.get("doc_type") == "review_decision" and hit.get("metadata", {}).get("override_value")), None)
            if review_type == "multi_target_route":
                active_target = item.get("active_target")
                if active_target:
                    recommendations.append(MappingRecommendation(
                        review_key=review_key,
                        recommendation_type="route_override",
                        candidate_value=active_target,
                        candidate_label=f"Use current route {active_target.split('.')[-1]}",
                        why=f"The compiler already resolved this route via {item.get('resolution_source') or 'observed usage'}, and that route should be reviewed before changing it.",
                        evidence_refs=[f"route_resolution:{item.get('resolution_source') or 'observed'}"],
                        confidence=0.9,
                        file_only_ok=True,
                        governance_candidate=item.get("resolution_source") in {"dominant_usage_route", "workbook_route_rule", "promoted_rule"},
                    ))
                elif decision_hit:
                    metadata = decision_hit.get("metadata", {})
                    recommendations.append(MappingRecommendation(
                        review_key=review_key,
                        recommendation_type="route_override",
                        candidate_value=metadata.get("override_value", ""),
                        candidate_label=f"Reuse reviewed route {str(metadata.get('override_value', '')).split('.')[-1]}",
                        why="A similar published review decision was retrieved from prior governance history.",
                        evidence_refs=[decision_hit.get("doc_id", "")],
                        confidence=0.78,
                        file_only_ok=True,
                        governance_candidate=True,
                        source="retrieval",
                    ))
                continue

            if review_type in {"gap", "consistency_finding"}:
                category = item.get("category", "")
                candidates = [candidate for candidate in item.get("candidate_targets", []) if candidate]
                unavailable_candidates = [candidate for candidate in candidates if str(candidate).lower().startswith("not available")]
                usable_candidates = [candidate for candidate in candidates if not str(candidate).lower().startswith("not available")]
                if category in {"cross_table_column_mapping", "cross_table_binding"} and usable_candidates:
                    recommendations.append(MappingRecommendation(
                        review_key=review_key,
                        recommendation_type="derived_expression",
                        candidate_value=usable_candidates[0],
                        candidate_label=f"Bind to {str(usable_candidates[0]).split('.')[-1]}",
                        why="A direct cross-table candidate exists, but it should remain reviewed until a governed entity or join-path rule is published.",
                        evidence_refs=[f"candidate_target:{usable_candidates[0]}"],
                        confidence=0.74,
                        file_only_ok=True,
                        governance_candidate=True,
                    ))
                elif category == "missing_join_path":
                    recommendations.append(MappingRecommendation(
                        review_key=review_key,
                        recommendation_type="kb_update",
                        candidate_value="",
                        candidate_label="Promote join path candidate",
                        why="The workbook-backed registry does not yet contain a governed join path for this binding.",
                        evidence_refs=["consistency_finding:missing_join_path"],
                        confidence=0.82,
                        file_only_ok=False,
                        governance_candidate=True,
                    ))
                elif category == "missing_pattern_rule":
                    recommendations.append(MappingRecommendation(
                        review_key=review_key,
                        recommendation_type="kb_update",
                        candidate_value="",
                        candidate_label="Add governed pattern rule",
                        why="The compiler cannot rewrite this safely without a published pattern rule.",
                        evidence_refs=["gap:missing_pattern_rule"],
                        confidence=0.88,
                        file_only_ok=False,
                        governance_candidate=True,
                    ))
                elif unavailable_candidates and item.get("source_span"):
                    recommendations.append(MappingRecommendation(
                        review_key=review_key,
                        recommendation_type="unsupported_field",
                        candidate_value="NULL",
                        candidate_label="Mark unsupported",
                        why="Workbook evidence marks this field as unavailable, so the safest reviewed output is an explicit NULL placeholder until a governed expression exists.",
                        evidence_refs=[f"candidate_target:{unavailable_candidates[0]}"],
                        confidence=0.8,
                        file_only_ok=True,
                        governance_candidate=False,
                    ))
                elif usable_candidates:
                    recommendations.append(MappingRecommendation(
                        review_key=review_key,
                        recommendation_type="column_override",
                        candidate_value=str(usable_candidates[0]),
                        candidate_label=f"Try {str(usable_candidates[0]).split('.')[-1]}",
                        why="This is the strongest currently surfaced candidate from the workbook-backed mapping set.",
                        evidence_refs=[f"candidate_target:{usable_candidates[0]}"],
                        confidence=0.66,
                        file_only_ok=True,
                        governance_candidate=False,
                    ))
                elif decision_hit:
                    metadata = decision_hit.get("metadata", {})
                    recommendations.append(MappingRecommendation(
                        review_key=review_key,
                        recommendation_type="column_override",
                        candidate_value=str(metadata.get("override_value", "")),
                        candidate_label=f"Reuse reviewed mapping {str(metadata.get('override_value', '')).split('.')[-1]}",
                        why="A similar prior reviewed decision was retrieved and can be evaluated before inventing a new override.",
                        evidence_refs=[decision_hit.get("doc_id", "")],
                        confidence=0.73,
                        file_only_ok=True,
                        governance_candidate=metadata.get("scope") == "global",
                        source="retrieval",
                    ))

            if not any(rec.review_key == review_key for rec in recommendations):
                route_key = review_key.split(":")[-1].split(".")[-1].upper() if review_key else ""
                route_resolution = route_resolutions.get(route_key)
                if route_resolution:
                    recommendations.append(MappingRecommendation(
                        review_key=review_key,
                        recommendation_type="route_override",
                        candidate_value=route_resolution.get("resolved_target", ""),
                        candidate_label="Use compiler-selected target",
                        why="The compiler selected a target based on observed mapped-column usage in this query.",
                        evidence_refs=[f"route_resolution:{route_resolution.get('route_resolution', 'observed')}"],
                        confidence=0.7,
                        file_only_ok=True,
                        governance_candidate=route_resolution.get("route_resolution") == "dominant_usage_route",
                    ))
        return [to_dict(item) for item in recommendations]


def _merge_mapping_recommendations(heuristic: List[dict], llm_items: List[dict]) -> List[dict]:
    merged: Dict[Tuple[str, str, str], dict] = {}
    for item in heuristic:
        key = (item.get("review_key", ""), item.get("recommendation_type", ""), item.get("candidate_value", ""))
        item["source"] = item.get("source", "heuristic")
        merged[key] = dict(item)
    for item in llm_items:
        review_key = item.get("review_key", "")
        candidate_value = item.get("candidate_value", "")
        recommendation_type = item.get("recommendation_type", "manual_review")
        key = (review_key, recommendation_type, candidate_value)
        candidate = {
            "review_key": review_key,
            "recommendation_type": recommendation_type,
            "candidate_value": candidate_value,
            "candidate_label": item.get("candidate_label", candidate_value or recommendation_type.replace("_", " ").title()),
            "why": item.get("why", ""),
            "evidence_refs": item.get("evidence_refs", []),
            "confidence": float(item.get("confidence", 0.6)),
            "file_only_ok": bool(item.get("file_only_ok", True)),
            "governance_candidate": bool(item.get("governance_candidate", False)),
            "source": "llm",
        }
        current = merged.get(key)
        if current is None or candidate["confidence"] >= current.get("confidence", 0):
            merged[key] = candidate
    return sorted(merged.values(), key=lambda item: (item.get("review_key", ""), -float(item.get("confidence", 0)), item.get("candidate_label", "")))


def _append_retrieval_note(current: str, retrieval_context: List[dict]) -> str:
    hit_count = sum(len(item.get("hits", [])) for item in retrieval_context)
    note = f"retrieval_hits={hit_count}"
    return note if not current else f"{current}; {note}"
