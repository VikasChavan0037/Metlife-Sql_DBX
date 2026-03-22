"""Bounded fragment rewrite agent for unresolved SQL fragments."""
from __future__ import annotations

from typing import List, Tuple

import sqlglot

from ..agent_runtime import AgentRuntime
from ..contracts import FragmentRewriteResult, to_dict


AGENT_NAME = "fragment_rewrite"
PROMPT_VERSION = "v1"
SUPPORTED_GAP_CATEGORIES = {
    "reviewed_unbound_override",
    "cross_table_column_mapping",
    "cross_table_binding",
    "missing_pattern_rule",
    "split_or_missing_column_mapping",
}


class FragmentRewriteAgent:
    def __init__(self, runtime: AgentRuntime, max_fragments: int = 4):
        self.runtime = runtime
        self.max_fragments = max_fragments

    def analyze(self, original_sql: str, discovery: dict, conversion_result: dict, knowledge_base, retriever=None) -> Tuple[List[dict], dict, List[dict]]:
        candidates = self._candidate_fragments(conversion_result)
        heuristic = self._heuristic_results(candidates)
        retrieval_context = []
        if retriever is not None:
            for candidate in candidates:
                query = " ".join([
                    candidate.get("source_sql", ""),
                    candidate.get("category", ""),
                    " ".join(candidate.get("candidate_targets", [])[:3]),
                ])
                retrieval_context.append({
                    "fragment_id": candidate.get("fragment_id", ""),
                    "hits": retriever.search(
                        query,
                        top_k=4,
                        doc_types=["mapping_comment", "rationalization", "review_decision", "lookup_rule", "split_rule", "benchmark_case"],
                    ),
                })
        payload = {
            "query": {
                "filename": discovery.get("filename"),
                "original_sql_preview": _sql_preview(original_sql),
                "converted_sql_preview": _sql_preview(conversion_result.get("converted_sql", "")),
                "route_resolutions": conversion_result.get("route_resolutions", [])[:8],
                "detected_patterns": discovery.get("detected_patterns", [])[:8],
            },
            "candidates": candidates,
            "context": knowledge_base.build_context_bundle(
                query_tables=discovery.get("tables", []),
                pattern_codes=[item.get("code", "") for item in discovery.get("detected_patterns", [])],
                overrides=conversion_result.get("effective_overrides", {}),
            ),
            "output_contract": {
                "items": [
                    {
                        "fragment_id": "string",
                        "source_sql": "string",
                        "rewritten_sql": "string",
                        "review_key": "string",
                        "review_type": "string",
                        "override_key": "string",
                        "assumptions": ["string"],
                        "evidence_refs": ["string"],
                        "new_gap_items": [{"source_span": "string"}],
                        "confidence": 0.0,
                        "verdict": "rewrite_candidate|gap_missing|unsafe_guess",
                    }
                ]
            },
            "heuristic_results": heuristic,
            "retrieved_evidence": retrieval_context,
        }
        system_prompt = (
            "You are a bounded SQL fragment rewrite agent for DB2-to-Databricks migration. "
            "Work only on the supplied fragment candidates. Do not rewrite the full query. "
            "If the evidence is insufficient, return verdict gap_missing or unsafe_guess instead of fabricating SQL. "
            "Return JSON only."
        )
        llm_payload, run = self.runtime.run_json(
            agent_name=AGENT_NAME,
            prompt_version=PROMPT_VERSION,
            system_prompt=system_prompt,
            user_payload=payload,
            input_artifact_refs=[discovery.get("filename", "uploaded.sql")],
            response_keys=["items"],
        )
        if llm_payload and isinstance(llm_payload.get("items"), list):
            validated = _validate_fragment_results(llm_payload["items"], heuristic)
            if run.get("status") == "success":
                run["status"] = "success_with_heuristic_seed"
            run["output_count"] = len(validated)
            run["notes"] = _append_retrieval_note(run.get("notes", ""), retrieval_context)
            return validated, run, retrieval_context
        run["status"] = "heuristic_only" if run.get("status") in {"unavailable", "failed", "disabled"} else run.get("status")
        run["output_count"] = len(heuristic)
        run["notes"] = _append_retrieval_note(run.get("notes", ""), retrieval_context)
        return heuristic, run, retrieval_context

    def _candidate_fragments(self, conversion_result: dict) -> List[dict]:
        candidates = []
        review_lookup = {}
        for item in conversion_result.get("review_queue", []) or []:
            review_lookup[(item.get("source_span", ""), item.get("category", ""))] = item

        for index, gap in enumerate(conversion_result.get("gap_items", []) or []):
            if gap.get("category") not in SUPPORTED_GAP_CATEGORIES:
                continue
            review_item = review_lookup.get((gap.get("source_span", ""), gap.get("category", "")), {})
            candidates.append({
                "fragment_id": review_item.get("review_key", f"fragment_{index + 1}"),
                "source_sql": gap.get("source_span", ""),
                "category": gap.get("category", ""),
                "missing_evidence": gap.get("missing_evidence", ""),
                "candidate_targets": gap.get("candidate_targets", [])[:4],
                "recommended_action": gap.get("recommended_action", ""),
                "review_key": review_item.get("review_key", ""),
                "review_type": review_item.get("review_type", ""),
                "override_key": review_item.get("override_key", ""),
            })
            if len(candidates) >= self.max_fragments:
                break
        return candidates

    def _heuristic_results(self, candidates: List[dict]) -> List[dict]:
        results: List[FragmentRewriteResult] = []
        for candidate in candidates:
            fallback_sql = candidate.get("candidate_targets", [""])[0] if candidate.get("candidate_targets") else ""
            results.append(FragmentRewriteResult(
                fragment_id=candidate.get("fragment_id", ""),
                source_sql=candidate.get("source_sql", ""),
                rewritten_sql=fallback_sql,
                review_key=candidate.get("review_key", ""),
                review_type=candidate.get("review_type", ""),
                override_key=candidate.get("override_key", ""),
                assumptions=["Heuristic fragment suggestion only; governed evidence is still incomplete."],
                evidence_refs=[f"gap_category:{candidate.get('category', '')}"],
                new_gap_items=[],
                confidence=0.42 if fallback_sql else 0.28,
                verdict="gap_missing" if not fallback_sql else "rewrite_candidate",
            ))
        return [to_dict(item) for item in results]


def _validate_fragment_results(items: List[dict], heuristic: List[dict]) -> List[dict]:
    heuristic_by_id = {item.get("fragment_id", ""): item for item in heuristic}
    validated = []
    for raw in items:
        fragment_id = raw.get("fragment_id", "")
        base = heuristic_by_id.get(fragment_id, {})
        candidate = {
            "fragment_id": fragment_id or base.get("fragment_id", ""),
            "source_sql": raw.get("source_sql", base.get("source_sql", "")),
            "rewritten_sql": raw.get("rewritten_sql", base.get("rewritten_sql", "")),
            "review_key": raw.get("review_key", base.get("review_key", "")),
            "review_type": raw.get("review_type", base.get("review_type", "")),
            "override_key": raw.get("override_key", base.get("override_key", "")),
            "assumptions": raw.get("assumptions", []),
            "evidence_refs": raw.get("evidence_refs", []),
            "new_gap_items": raw.get("new_gap_items", []),
            "confidence": float(raw.get("confidence", base.get("confidence", 0.4))),
            "verdict": raw.get("verdict", base.get("verdict", "gap_missing")),
            "source": "llm",
        }
        if candidate["verdict"] == "rewrite_candidate" and not _parseable_expression(candidate["rewritten_sql"]):
            candidate["verdict"] = "unsafe_guess"
            candidate["confidence"] = min(candidate["confidence"], 0.35)
            candidate["new_gap_items"] = list(candidate["new_gap_items"]) + [{
                "source_span": candidate["source_sql"],
                "category": "fragment_rewrite_invalid",
                "severity": "high",
                "blocking": True,
                "missing_evidence": "The fragment rewrite suggestion did not parse as a valid SQL expression.",
                "recommended_action": "Review the suggested fragment manually or keep the deterministic gap open.",
                "confidence": 0.95,
            }]
        validated.append(candidate)
    ranked = sorted(validated, key=lambda item: (-float(item.get("confidence", 0.0)), item.get("fragment_id", "")))
    return ranked


def _parseable_expression(sql_text: str) -> bool:
    if not sql_text:
        return False
    statement = sqlglot.parse_one(f"SELECT {sql_text}", read="databricks", error_level="ignore")
    return statement is not None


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


def _append_retrieval_note(current: str, retrieval_context: List[dict]) -> str:
    hit_count = sum(len(item.get("hits", [])) for item in retrieval_context)
    note = f"retrieval_hits={hit_count}"
    return note if not current else f"{current}; {note}"
