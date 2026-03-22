"""Scenario-specification agent for synthetic validation planning."""
from __future__ import annotations

from typing import Dict, List, Tuple

from ..agent_runtime import AgentRuntime
from ..contracts import ScenarioSpecification, to_dict


AGENT_NAME = "scenario_spec"
PROMPT_VERSION = "v1"


class ScenarioSpecAgent:
    def __init__(self, runtime: AgentRuntime, max_scenarios: int = 8):
        self.runtime = runtime
        self.max_scenarios = max_scenarios

    def analyze(self, discovery: dict, conversion_result: dict, deterministic_plan: dict, knowledge_base, retriever=None) -> Tuple[List[dict], dict, List[dict]]:
        heuristic = self._heuristic_specs(deterministic_plan)
        retrieval_hits = []
        if retriever is not None:
            retrieval_query = " ".join([
                discovery.get("filename", ""),
                " ".join(item.get("code", "") for item in discovery.get("detected_patterns", [])[:8]),
                " ".join(gap.get("category", "") for gap in conversion_result.get("gap_items", [])[:8]),
                " ".join(item.get("transform_type", "") for item in conversion_result.get("rationalization_entries", [])[:8]),
            ])
            retrieval_hits = retriever.search(
                retrieval_query,
                top_k=6,
                doc_types=["benchmark_case", "rationalization", "decision_impact", "consistency", "mapping_comment"],
            )
        payload = {
            "query": {
                "filename": discovery.get("filename"),
                "tables": discovery.get("tables", [])[:12],
                "detected_patterns": discovery.get("detected_patterns", [])[:10],
                "route_resolutions": conversion_result.get("route_resolutions", [])[:8],
            },
            "conversion": {
                "gap_items": conversion_result.get("gap_items", [])[:10],
                "consistency_findings": conversion_result.get("consistency_findings", [])[:10],
                "rationalization_entries": conversion_result.get("rationalization_entries", [])[:16],
            },
            "context": knowledge_base.build_context_bundle(
                query_tables=discovery.get("tables", []),
                pattern_codes=[item.get("code", "") for item in discovery.get("detected_patterns", [])],
                overrides=conversion_result.get("effective_overrides", {}),
            ),
            "deterministic_plan": deterministic_plan,
            "retrieved_evidence": retrieval_hits,
            "allowed_codes": [item.get("code", "") for item in deterministic_plan.get("scenarios", [])],
            "output_contract": {
                "scenarios": [
                    {
                        "code": "string",
                        "label": "string",
                        "reason": "string",
                        "required_tables": ["string"],
                        "assertions": ["string"],
                        "confidence": 0.0,
                    }
                ]
            },
        }
        system_prompt = (
            "You are a bounded scenario-specification agent for synthetic SQL validation. "
            "Recommend only from the allowed scenario codes supplied by the deterministic planner. "
            "Do not invent new codes. Strengthen scenario rationale, priority, and required tables. "
            "Return JSON only."
        )
        llm_payload, run = self.runtime.run_json(
            agent_name=AGENT_NAME,
            prompt_version=PROMPT_VERSION,
            system_prompt=system_prompt,
            user_payload=payload,
            input_artifact_refs=[discovery.get("filename", "uploaded.sql")],
            response_keys=["scenarios"],
        )
        normalized = _normalize_scenario_payload(llm_payload, payload["allowed_codes"])
        if normalized is not None:
            merged = _merge_scenarios(heuristic, normalized, self.max_scenarios)
            if run.get("status") == "success":
                run["status"] = "success_with_heuristic_seed"
            run["output_count"] = len(merged)
            run["notes"] = _append_retrieval_note(run.get("notes", ""), len(retrieval_hits))
            return merged, run, retrieval_hits
        run["status"] = "heuristic_only" if run.get("status") in {"unavailable", "failed", "disabled"} else run.get("status")
        run["output_count"] = len(heuristic)
        run["notes"] = _append_retrieval_note(run.get("notes", ""), len(retrieval_hits))
        return heuristic, run, retrieval_hits

    def _heuristic_specs(self, deterministic_plan: dict) -> List[dict]:
        specs = []
        for item in deterministic_plan.get("scenarios", [])[: self.max_scenarios]:
            specs.append(to_dict(ScenarioSpecification(
                code=item.get("code", ""),
                label=item.get("label", item.get("code", "").replace("_", " ").title()),
                reason=item.get("evidence", item.get("reason", "")),
                required_tables=item.get("required_tables", []),
                assertions=item.get("assertions", []),
                confidence=0.72,
                source="heuristic",
            )))
        return specs


def _normalize_scenario_payload(payload: dict | None, allowed_codes: List[str]) -> List[dict] | None:
    if not isinstance(payload, dict) or not isinstance(payload.get("scenarios"), list):
        return None
    allowed = {str(code).strip() for code in allowed_codes if str(code).strip()}
    normalized = []
    for item in payload["scenarios"]:
        code = str(item.get("code", "")).strip()
        if not code or code not in allowed:
            continue
        normalized.append({
            "code": code,
            "label": item.get("label", code.replace("_", " ").title()),
            "reason": item.get("reason", ""),
            "required_tables": item.get("required_tables", []),
            "assertions": item.get("assertions", []),
            "confidence": float(item.get("confidence", 0.65)),
            "source": "llm",
        })
    return normalized


def _merge_scenarios(heuristic: List[dict], llm_items: List[dict], limit: int) -> List[dict]:
    merged: Dict[str, dict] = {}
    for item in heuristic:
        code = item.get("code", "")
        if code:
            merged[code] = dict(item)
    for item in llm_items:
        code = item.get("code", "")
        if not code:
            continue
        current = merged.get(code)
        if current is None or float(item.get("confidence", 0.0)) >= float(current.get("confidence", 0.0)):
            merged[code] = dict(item)
    return sorted(merged.values(), key=lambda item: (-float(item.get("confidence", 0.0)), item.get("code", "")))[:limit]


def _append_retrieval_note(current: str, hit_count: int) -> str:
    note = f"retrieval_hits={hit_count}"
    return note if not current else f"{current}; {note}"
