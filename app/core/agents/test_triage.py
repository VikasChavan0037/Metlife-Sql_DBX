"""Advisory test-triage agent for synthetic execution failures."""
from __future__ import annotations

from typing import Dict, List, Tuple

from ..agent_runtime import AgentRuntime
from ..contracts import TriageRecommendation, to_dict


AGENT_NAME = "test_triage"
PROMPT_VERSION = "v1"


class TestTriageAgent:
    def __init__(self, runtime: AgentRuntime):
        self.runtime = runtime

    def analyze(self, filename: str, discovery: dict, conversion_result: dict, test_payload: dict, retriever=None) -> Tuple[dict, dict, List[dict]]:
        heuristic = self._heuristic_recommendation(conversion_result, test_payload)
        retrieval_hits = []
        if retriever is not None:
            comparison = test_payload.get("comparison", {}) or {}
            retrieval_query = " ".join([
                filename,
                str(comparison.get("first_failing_slice", "")),
                str(comparison.get("likely_root_cause", "")),
                " ".join(str(item.get("category", "")) for item in conversion_result.get("gap_items", [])[:6]),
            ])
            retrieval_hits = retriever.search(
                retrieval_query,
                top_k=6,
                doc_types=["benchmark_case", "decision_impact", "rationalization", "consistency", "review_decision"],
            )
        payload = {
            "query": {
                "filename": filename,
                "tables": discovery.get("tables", [])[:12],
                "detected_patterns": discovery.get("detected_patterns", [])[:8],
                "route_resolutions": conversion_result.get("route_resolutions", [])[:8],
            },
            "validation": {
                "comparison": {
                    "match": test_payload.get("comparison", {}).get("match", False),
                    "checks": test_payload.get("comparison", {}).get("checks", [])[:12],
                    "first_failing_slice": test_payload.get("comparison", {}).get("first_failing_slice", ""),
                    "likely_root_cause": test_payload.get("comparison", {}).get("likely_root_cause", ""),
                },
                "scenario_plan": _summarize_scenario_plan(test_payload.get("scenario_plan", {})),
                "gap_items": _summarize_gap_items(conversion_result.get("gap_items", [])),
                "critic_findings": conversion_result.get("critic_findings", [])[:6],
            },
            "sql": {
                "converted_sql_preview": _sql_preview(conversion_result.get("converted_sql", "")),
            },
            "heuristic_recommendation": heuristic,
            "retrieved_evidence": retrieval_hits,
            "output_contract": {
                "likely_root_cause": "string",
                "suspect_rules": ["string"],
                "suspect_sql_spans": ["string"],
                "recommended_fix_type": "string",
                "confidence": 0.0,
            },
        }
        system_prompt = (
            "You are a bounded synthetic-test triage agent for legacy SQL migration. "
            "Diagnose the most likely root cause of validation mismatches from the provided comparison data, "
            "gaps, critic findings, and route decisions. Do not rewrite SQL. Return one concise JSON object only."
        )
        llm_payload, run = self.runtime.run_json(
            agent_name=AGENT_NAME,
            prompt_version=PROMPT_VERSION,
            system_prompt=system_prompt,
            user_payload=payload,
            input_artifact_refs=[filename],
            response_keys=["likely_root_cause", "suspect_rules", "suspect_sql_spans", "recommended_fix_type", "confidence"],
        )
        if llm_payload and llm_payload.get("likely_root_cause"):
            merged = _merge_triage_recommendation(heuristic, llm_payload)
            if run.get("status") == "success":
                run["status"] = "success_with_heuristic_seed"
            run["output_count"] = 1
            run["notes"] = _append_retrieval_note(run.get("notes", ""), len(retrieval_hits))
            return merged, run, retrieval_hits
        run["status"] = "heuristic_only" if run.get("status") in {"unavailable", "failed", "disabled"} else run.get("status")
        run["output_count"] = 1 if heuristic else 0
        run["notes"] = _append_retrieval_note(run.get("notes", ""), len(retrieval_hits))
        return heuristic, run, retrieval_hits

    def _heuristic_recommendation(self, conversion_result: dict, test_payload: dict) -> dict:
        comparison = test_payload.get("comparison", {})
        route_resolutions = conversion_result.get("route_resolutions", [])
        critic_findings = conversion_result.get("critic_findings", [])
        gaps = conversion_result.get("gap_items", [])
        first_failure = comparison.get("first_failing_slice", "")
        likely_root_cause = comparison.get("likely_root_cause", "")
        suspect_rules: List[str] = []
        suspect_sql_spans: List[str] = []
        recommended_fix_type = "deterministic_rule_review"

        if first_failure == "Row Count":
            recommended_fix_type = "join_path_or_route_rule"
            suspect_rules.extend(
                [f"route:{item.get('source_table')}->{item.get('resolved_target')}" for item in route_resolutions[:4] if item.get("source_table")]
            )
            suspect_sql_spans.extend(
                [gap.get("source_span", "") for gap in gaps if gap.get("category") in {"missing_join_path", "cross_table_binding"}][:4]
            )
        elif str(first_failure).startswith("SUM("):
            recommended_fix_type = "cross_table_binding_or_aggregation_rule"
            suspect_rules.extend(
                [gap.get("category", "") for gap in gaps if gap.get("category") in {"cross_table_column_mapping", "cross_table_binding", "missing_pattern_rule"}][:4]
            )
            suspect_sql_spans.append(first_failure)
        elif first_failure == "NULL Count":
            recommended_fix_type = "null_handling_or_enum_rule"
            suspect_rules.extend(
                [gap.get("category", "") for gap in gaps if gap.get("category") in {"enum_translation", "missing_pattern_rule"}][:4]
            )
            suspect_sql_spans.append("NULL Count")

        if not suspect_rules:
            suspect_rules.extend(
                [finding.get("finding_id", "") for finding in critic_findings[:4] if finding.get("finding_id")]
            )
        if not suspect_sql_spans:
            suspect_sql_spans.extend(
                [gap.get("source_span", "") for gap in gaps[:4] if gap.get("source_span")]
            )

        recommendation = TriageRecommendation(
            likely_root_cause=likely_root_cause or "The converted SQL diverged on synthetic validation and needs targeted review.",
            suspect_rules=[item for item in suspect_rules if item],
            suspect_sql_spans=[item for item in suspect_sql_spans if item],
            recommended_fix_type=recommended_fix_type,
            confidence=0.82 if comparison.get("match") is False else 0.62,
        )
        return to_dict(recommendation)


def _merge_triage_recommendation(heuristic: dict, llm_payload: dict) -> dict:
    candidate = {
        "likely_root_cause": llm_payload.get("likely_root_cause", heuristic.get("likely_root_cause", "")),
        "suspect_rules": llm_payload.get("suspect_rules", heuristic.get("suspect_rules", [])),
        "suspect_sql_spans": llm_payload.get("suspect_sql_spans", heuristic.get("suspect_sql_spans", [])),
        "recommended_fix_type": llm_payload.get("recommended_fix_type", heuristic.get("recommended_fix_type", "")),
        "confidence": float(llm_payload.get("confidence", heuristic.get("confidence", 0.6))),
        "source": "llm",
    }
    if not candidate["likely_root_cause"]:
        return heuristic
    return candidate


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


def _summarize_scenario_plan(scenario_plan: dict) -> dict:
    return {
        "scenario_count": scenario_plan.get("scenario_count", 0),
        "scenarios": [
            {
                "code": item.get("code", ""),
                "reason": item.get("reason", ""),
                "required_tables": item.get("required_tables", [])[:6],
            }
            for item in scenario_plan.get("scenarios", [])[:8]
        ],
    }


def _sql_preview(sql_text: str, max_lines: int = 40, max_chars: int = 4000) -> str:
    lines = (sql_text or "").splitlines()
    if len(lines) > max_lines:
        head = lines[: max_lines // 2]
        tail = lines[-(max_lines // 2):]
        lines = head + ["-- ... truncated ..."] + tail
    preview = "\n".join(lines)
    if len(preview) > max_chars:
        preview = preview[: max_chars - 20] + "\n-- ... truncated ..."
    return preview


def _append_retrieval_note(current: str, hit_count: int) -> str:
    note = f"retrieval_hits={hit_count}"
    return note if not current else f"{current}; {note}"
