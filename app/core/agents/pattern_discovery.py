"""
Pattern discovery agent built on top of the deterministic query dossier.
"""
from __future__ import annotations

from typing import List, Tuple

from ..agent_runtime import AgentRuntime
from ..contracts import PatternRecommendation, to_dict


AGENT_NAME = "pattern_discovery"
PROMPT_VERSION = "v1"


class PatternDiscoveryAgent:
    def __init__(self, runtime: AgentRuntime):
        self.runtime = runtime

    def analyze(self, discovery: dict, knowledge_base, retriever=None) -> Tuple[List[dict], dict, List[dict]]:
        heuristic = self._heuristic_recommendations(discovery, knowledge_base)
        retrieval_hits = []
        if retriever is not None:
            retrieval_query = " ".join([
                discovery.get("filename", ""),
                " ".join(discovery.get("tables", [])[:8]),
                " ".join(item.get("code", "") for item in discovery.get("detected_patterns", [])[:8]),
                " ".join(str(item.get("source_table", "")) for item in discovery.get("multi_target_reviews", [])[:4]),
            ])
            retrieval_hits = retriever.search(
                retrieval_query,
                top_k=6,
                doc_types=["mapping_comment", "example", "consistency", "lookup_rule", "split_rule", "unsupported_rule", "benchmark_case", "rationalization"],
            )
        payload = {
            "query": {
                "filename": discovery.get("filename"),
                "tables": discovery.get("tables", []),
                "joins": discovery.get("joins", []),
                "case_blocks": discovery.get("case_blocks", []),
                "detected_patterns": discovery.get("detected_patterns", []),
                "coverage": discovery.get("coverage", {}),
                "multi_target_reviews": discovery.get("multi_target_reviews", []),
            },
            "context": knowledge_base.build_context_bundle(
                query_tables=discovery.get("tables", []),
                pattern_codes=[item.get("code", "") for item in discovery.get("detected_patterns", [])],
                overrides=discovery.get("active_overrides", {}),
            ),
            "heuristic_recommendations": heuristic,
            "retrieved_evidence": retrieval_hits,
            "output_contract": {
                "recommendations": [
                    {
                        "pattern_code": "string",
                        "label": "string",
                        "evidence_spans": ["string"],
                        "why": "string",
                        "confidence": 0.0,
                        "severity": "low|medium|high",
                        "recommended_rule_family": "string",
                        "review_required": True,
                    }
                ]
            },
        }
        system_prompt = (
            "You are a bounded pattern-discovery agent for legacy SQL migration. "
            "Use the deterministic query dossier as truth and only recommend additional semantic patterns "
            "that help mapping or review. Do not restate obvious low-value patterns. "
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
            merged = _merge_pattern_recommendations(heuristic, llm_payload["recommendations"])
            if run.get("status") == "success":
                run["status"] = "success_with_heuristic_seed"
            run["output_count"] = len(merged)
            run["notes"] = _append_retrieval_note(run.get("notes", ""), len(retrieval_hits))
            return merged, run, retrieval_hits
        run["status"] = "heuristic_only" if run.get("status") in {"unavailable", "failed", "disabled"} else run.get("status")
        run["output_count"] = len(heuristic)
        run["notes"] = _append_retrieval_note(run.get("notes", ""), len(retrieval_hits))
        return heuristic, run, retrieval_hits

    def _heuristic_recommendations(self, discovery: dict, knowledge_base) -> List[dict]:
        recommendations: List[PatternRecommendation] = []
        tables = {str(table).split(".")[-1].upper() for table in discovery.get("tables", [])}
        existing = {item.get("code", "") for item in discovery.get("detected_patterns", [])}
        multi_target_reviews = discovery.get("multi_target_reviews", [])
        lookup_key_rules = []
        for table in sorted(tables):
            lookup_key_rules.extend(knowledge_base.lookup_rules_for_lookup_table(table))
            for column_rule in knowledge_base.lookup_key_rules.values():
                if column_rule.ddm_table.upper() == table:
                    lookup_key_rules.append(column_rule)

        if multi_target_reviews and "claim_charge_dual_grain" not in existing:
            evidence_spans = [str(item.get("source_table", "")) for item in multi_target_reviews if item.get("source_table")]
            recommendations.append(PatternRecommendation(
                pattern_code="claim_charge_dual_grain",
                label="Claim and charge dual-grain routing",
                evidence_spans=evidence_spans[:6],
                why="One or more source tables in this query route to multiple USDH targets, which usually indicates mixed grain semantics or a missing governed join path.",
                confidence=0.84,
                severity="high",
                recommended_rule_family="target_route_and_join_path_governance",
                review_required=True,
            ))

        if lookup_key_rules and "provider_composite_key" not in existing:
            recommendations.append(PatternRecommendation(
                pattern_code="composite_lookup_key_candidate",
                label="Composite lookup-key binding",
                evidence_spans=[f"{rule.ddm_table}.{rule.ddm_column}" for rule in lookup_key_rules[:6]],
                why="The query touches source columns or lookup tables that participate in generated-key or composite lookup rules.",
                confidence=0.8,
                severity="high",
                recommended_rule_family="provider_lookup_composite_keys",
                review_required=True,
            ))

        if discovery.get("case_blocks") and len(discovery.get("case_blocks", [])) >= 4 and "enum_filter" not in existing:
            recommendations.append(PatternRecommendation(
                pattern_code="enum_case_logic_candidate",
                label="Enum-driven CASE logic",
                evidence_spans=[item.get("alias", "") for item in discovery.get("case_blocks", [])[:4]],
                why="The query contains multiple CASE branches that are likely tied to coded value translation.",
                confidence=0.68,
                severity="medium",
                recommended_rule_family="enum_heavy_filters",
                review_required=False,
            ))

        if any(item.get("category") == "missing_join_path" for item in discovery.get("consistency_findings", [])):
            recommendations.append(PatternRecommendation(
                pattern_code="governed_join_path_gap",
                label="Governed join-path gap",
                evidence_spans=[item.get("subject", "") for item in discovery.get("consistency_findings", []) if item.get("category") == "missing_join_path"][:6],
                why="The KB already indicates a cross-target relationship, but the governed join-path registry is incomplete for this query.",
                confidence=0.78,
                severity="high",
                recommended_rule_family="target_route_and_join_path_governance",
                review_required=True,
            ))

        if discovery.get("coverage", {}).get("coverage_pct", 100) < 75:
            recommendations.append(PatternRecommendation(
                pattern_code="mapping_conflict_hotspot",
                label="Mapping conflict hotspot",
                evidence_spans=discovery.get("coverage", {}).get("unmapped_columns", [])[:6],
                why="Low coverage on business columns usually indicates split mappings, conflicts, or unresolved cross-table dependencies.",
                confidence=0.72,
                severity="medium",
                recommended_rule_family="split_derived_column_mapping",
                review_required=True,
            ))

        return [to_dict(item) for item in recommendations]


def _merge_pattern_recommendations(heuristic: List[dict], llm_items: List[dict]) -> List[dict]:
    merged = {}
    for item in heuristic:
        if not item.get("pattern_code"):
            continue
        item["source"] = item.get("source", "heuristic")
        merged[item["pattern_code"]] = dict(item)
    for item in llm_items:
        code = item.get("pattern_code")
        if not code:
            continue
        candidate = {
            "pattern_code": code,
            "label": item.get("label", code.replace("_", " ").title()),
            "evidence_spans": item.get("evidence_spans", []),
            "why": item.get("why", ""),
            "confidence": float(item.get("confidence", 0.6)),
            "severity": item.get("severity", "medium"),
            "recommended_rule_family": item.get("recommended_rule_family", ""),
            "review_required": bool(item.get("review_required", True)),
            "source": "llm",
        }
        current = merged.get(code)
        if current is None or candidate["confidence"] >= current.get("confidence", 0):
            merged[code] = candidate
    return sorted(merged.values(), key=lambda item: (-float(item.get("confidence", 0)), item.get("pattern_code", "")))


def _append_retrieval_note(current: str, hit_count: int) -> str:
    note = f"retrieval_hits={hit_count}"
    return note if not current else f"{current}; {note}"
