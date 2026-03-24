"""
Bounded agent for semantic CTE lineage narration on top of deterministic edges.
"""
from __future__ import annotations

from typing import Dict, List, Tuple

from ..agent_runtime import AgentRuntime


AGENT_NAME = "cte_lineage"
PROMPT_VERSION = "v1"


class CteLineageAgent:
    def __init__(self, runtime: AgentRuntime):
        self.runtime = runtime

    def analyze(self, discovery: dict, retriever=None) -> Tuple[dict, dict, List[dict]]:
        retrieval_hits: List[dict] = []
        if retriever is not None:
            retrieval_query = " ".join([
                discovery.get("filename", ""),
                " ".join(item.get("name", "") for item in discovery.get("ctes", [])[:10]),
                " ".join(discovery.get("tables", [])[:6]),
                " ".join(discovery.get("final_select_dependencies", [])[:6]),
            ])
            retrieval_hits = retriever.search(
                retrieval_query,
                top_k=5,
                doc_types=["benchmark_case", "rationalization", "example", "mapping_comment", "consistency"],
            )

        payload = {
            "query": {
                "filename": discovery.get("filename"),
                "tables": discovery.get("tables", [])[:10],
                "final_select_dependencies": discovery.get("final_select_dependencies", [])[:10],
                "ctes": [
                    {
                        "name": item.get("name", ""),
                        "dependencies": item.get("dependencies", []),
                        "line_count": item.get("line_count", 0),
                        "sql_preview": str(item.get("sql", "")).strip()[:500],
                    }
                    for item in discovery.get("ctes", [])[:20]
                ],
            },
            "retrieved_evidence": retrieval_hits,
            "output_contract": {
                "summary": "string",
                "layers": [
                    {
                        "title": "string",
                        "body": "string",
                        "ctes": ["string"],
                        "kind": "anchor|lookup|enrichment|aggregation|terminal|final_assembly|filter_propagation",
                        "confidence": 0.0,
                    }
                ],
                "filter_notes": ["string"],
            },
        }
        system_prompt = (
            "You are a bounded SQL lineage narrator. "
            "The deterministic parser output is the source of truth for dependency edges. "
            "Your job is only to add semantic stage meaning, final assembly explanation, and filter/date propagation notes "
            "without inventing new dependency edges. Return JSON only."
        )
        llm_payload, run = self.runtime.run_json(
            agent_name=AGENT_NAME,
            prompt_version=PROMPT_VERSION,
            system_prompt=system_prompt,
            user_payload=payload,
            input_artifact_refs=[discovery.get("filename", "uploaded.sql")],
            response_keys=["summary", "layers"],
        )
        if llm_payload and isinstance(llm_payload.get("layers"), list):
            run["notes"] = _append_retrieval_note(run.get("notes", ""), len(retrieval_hits))
            return llm_payload, run, retrieval_hits
        run["status"] = "heuristic_only" if run.get("status") in {"unavailable", "failed", "disabled"} else run.get("status")
        run["notes"] = _append_retrieval_note(run.get("notes", ""), len(retrieval_hits))
        return {}, run, retrieval_hits


def _append_retrieval_note(current: str, hit_count: int) -> str:
    note = f"retrieval_hits={hit_count}"
    return note if not current else f"{current}; {note}"
