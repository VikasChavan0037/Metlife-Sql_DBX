"""
Hybrid semantic retrieval over workbook comments, examples, governance artifacts,
benchmark cases, and prior conversion rationalizations.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional

try:
    from openai import OpenAI
except Exception:  # pragma: no cover - dependency is present in runtime, but keep fallback
    OpenAI = None

from .contracts import RetrievalHit, to_dict


_DEFAULT_EMBEDDING_MODEL = "text-embedding-3-small"
_DEFAULT_EMBEDDING_CACHE = Path(__file__).resolve().parents[2] / "artifacts" / "retrieval_embedding_cache.json"


@dataclass
class RetrievalDocument:
    doc_id: str
    doc_type: str
    title: str
    text: str
    metadata: Dict[str, object] = field(default_factory=dict)
    tokens: Counter = field(default_factory=Counter)
    normalized_text: str = ""


class EmbeddingCache:
    def __init__(self, path: Optional[str] = None):
        self.path = Path(path or _DEFAULT_EMBEDDING_CACHE)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._payload = self._load()
        self._dirty = False

    def get(self, model: str, text: str) -> Optional[List[float]]:
        key = self._key(model, text)
        payload = self._payload.get(key)
        if not payload:
            return None
        return payload.get("vector")

    def set(self, model: str, text: str, vector: List[float]) -> None:
        key = self._key(model, text)
        self._payload[key] = {"model": model, "vector": vector}
        self._dirty = True

    def flush(self) -> None:
        if not self._dirty:
            return
        self.path.write_text(json.dumps(self._payload), encoding="utf-8")
        self._dirty = False

    def _load(self) -> Dict[str, Dict[str, object]]:
        if not self.path.exists():
            return {}
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    @staticmethod
    def _key(model: str, text: str) -> str:
        digest = hashlib.sha256(f"{model}::{text}".encode("utf-8", errors="replace")).hexdigest()
        return digest


class SemanticRetriever:
    def __init__(
        self,
        documents: List[RetrievalDocument],
        *,
        embedding_model: str = _DEFAULT_EMBEDDING_MODEL,
        embedding_cache_path: Optional[str] = None,
        dense_enabled: Optional[bool] = None,
        dense_prefilter: int = 16,
        lexical_weight: float = 0.55,
        dense_weight: float = 0.45,
    ):
        self.documents = documents
        self.doc_freq = Counter()
        self.total_docs = max(len(documents), 1)
        for document in self.documents:
            document.normalized_text = " ".join(_normalize_tokens(document.text))
            document.tokens = Counter(_normalize_tokens(document.text))
            for token in set(document.tokens):
                self.doc_freq[token] += 1

        self.embedding_model = embedding_model
        self.embedding_cache = EmbeddingCache(embedding_cache_path)
        api_key = os.getenv("OPENAI_API_KEY")
        enable_dense = bool(api_key and OpenAI is not None) if dense_enabled is None else bool(dense_enabled and api_key and OpenAI is not None)
        self.client = OpenAI(api_key=api_key) if enable_dense and OpenAI is not None else None
        self.dense_enabled = bool(self.client)
        self.dense_prefilter = max(4, int(dense_prefilter))
        self.lexical_weight = float(lexical_weight)
        self.dense_weight = float(dense_weight)
        self.stats = {
            "document_count": len(self.documents),
            "dense_enabled": self.dense_enabled,
            "embedding_model": self.embedding_model if self.dense_enabled else None,
        }

    def search(
        self,
        query: str,
        *,
        top_k: int = 5,
        doc_types: Optional[Iterable[str]] = None,
    ) -> List[dict]:
        query_tokens = Counter(_normalize_tokens(query))
        if not query_tokens:
            return []

        allowed_types = {item for item in (doc_types or []) if item} if doc_types else None
        lexical_candidates: List[tuple[RetrievalDocument, float]] = []
        for document in self.documents:
            if allowed_types and document.doc_type not in allowed_types:
                continue
            score = _score_document(query_tokens, document, self.doc_freq, self.total_docs)
            if score <= 0:
                continue
            lexical_candidates.append((document, score))

        if not lexical_candidates:
            return []

        lexical_candidates.sort(key=lambda item: (-float(item[1]), item[0].doc_type, item[0].doc_id))
        dense_scores: Dict[str, float] = {}
        if self.dense_enabled:
            dense_scores = self._dense_rerank(query, [item[0] for item in lexical_candidates[: self.dense_prefilter]])

        max_lexical = max((score for _, score in lexical_candidates), default=1.0) or 1.0
        hits: List[RetrievalHit] = []
        for document, lexical_score in lexical_candidates:
            normalized_lexical = lexical_score / max_lexical
            dense_score = dense_scores.get(document.doc_id)
            if dense_score is None:
                final_score = normalized_lexical
                retrieval_mode = "lexical"
            else:
                final_score = (self.lexical_weight * normalized_lexical) + (self.dense_weight * max(dense_score, 0.0))
                retrieval_mode = "hybrid"
            metadata = dict(document.metadata)
            metadata["retrieval_mode"] = retrieval_mode
            metadata["lexical_score"] = round(normalized_lexical, 4)
            if dense_score is not None:
                metadata["dense_score"] = round(dense_score, 4)
            hits.append(RetrievalHit(
                doc_id=document.doc_id,
                doc_type=document.doc_type,
                title=document.title,
                score=round(final_score, 4),
                snippet=_snippet(document.text, query_tokens),
                metadata=metadata,
            ))

        hits.sort(key=lambda item: (-float(item.score), item.doc_type, item.doc_id))
        return [to_dict(item) for item in hits[:top_k]]

    def _dense_rerank(self, query: str, documents: List[RetrievalDocument]) -> Dict[str, float]:
        if not documents or not self.client:
            return {}
        query_vector = self._embedding_for_text(query)
        if not query_vector:
            return {}

        dense_scores: Dict[str, float] = {}
        for document in documents:
            vector = self._embedding_for_text(document.text)
            if not vector:
                continue
            dense_scores[document.doc_id] = _cosine_similarity(query_vector, vector)
        return dense_scores

    def _embedding_for_text(self, text: str) -> Optional[List[float]]:
        cached = self.embedding_cache.get(self.embedding_model, text)
        if cached:
            return cached
        if not self.client:
            return None
        try:
            response = self.client.embeddings.create(model=self.embedding_model, input=[text])
            vector = list(response.data[0].embedding)
            self.embedding_cache.set(self.embedding_model, text, vector)
            self.embedding_cache.flush()
            return vector
        except Exception:
            return None


def build_semantic_retriever(
    knowledge_base,
    *,
    review_store=None,
    benchmark_catalog: Optional[dict] = None,
    prior_runs: Optional[Iterable[dict]] = None,
    artifact_texts: Optional[Iterable[dict]] = None,
    embedding_cache_path: Optional[str] = None,
    dense_enabled: Optional[bool] = None,
) -> SemanticRetriever:
    documents: List[RetrievalDocument] = []

    for mapping in knowledge_base.column_mappings.values():
        comments = str(mapping.comments or "").strip()
        if not comments:
            continue
        documents.append(RetrievalDocument(
            doc_id=f"column_mapping:{mapping.ddm_table}.{mapping.ddm_column}",
            doc_type="mapping_comment",
            title=f"{mapping.ddm_table}.{mapping.ddm_column} -> {mapping.usdh_table}.{mapping.usdh_column}",
            text=f"{mapping.ddm_table} {mapping.ddm_column} {mapping.usdh_table} {mapping.usdh_column} {comments}",
            metadata={"ddm_table": mapping.ddm_table, "ddm_column": mapping.ddm_column, "usdh_table": mapping.usdh_table},
        ))

    for example in knowledge_base.examples:
        payload_text = json.dumps(example.payload, sort_keys=True)
        documents.append(RetrievalDocument(
            doc_id=f"example:{example.name}",
            doc_type="example",
            title=example.name,
            text=f"{example.name} {payload_text}",
            metadata={"source_sheet": example.source_sheet},
        ))

    for finding in knowledge_base.consistency_findings:
        documents.append(RetrievalDocument(
            doc_id=f"consistency:{finding.finding_id}",
            doc_type="consistency",
            title=finding.subject,
            text=" ".join([
                finding.category,
                finding.subject,
                finding.impact,
                finding.recommended_resolution,
                " ".join(finding.conflicting_evidence),
            ]),
            metadata={"category": finding.category, "severity": finding.severity},
        ))

    for rule in knowledge_base.lookup_key_rules.values():
        documents.append(RetrievalDocument(
            doc_id=f"lookup_rule:{rule.ddm_table}.{rule.ddm_column}",
            doc_type="lookup_rule",
            title=f"{rule.ddm_table}.{rule.ddm_column}",
            text=" ".join([
                rule.ddm_table,
                rule.ddm_column,
                rule.lookup_table,
                rule.lookup_key_column,
                " ".join(rule.lookup_component_columns),
                " ".join(rule.target_component_columns),
                rule.rationale,
            ]),
            metadata={"target_table": rule.target_table, "lookup_table": rule.lookup_table},
        ))

    for rule in knowledge_base.split_column_rules.values():
        documents.append(RetrievalDocument(
            doc_id=f"split_rule:{rule.ddm_table}.{rule.ddm_column}",
            doc_type="split_rule",
            title=f"{rule.ddm_table}.{rule.ddm_column}",
            text=" ".join([
                rule.ddm_table,
                rule.ddm_column,
                " ".join(rule.target_columns),
                rule.reconstruction_sql,
                rule.rationale,
            ]),
            metadata={"target_table": rule.target_table},
        ))

    for rule in knowledge_base.unsupported_field_rules.values():
        documents.append(RetrievalDocument(
            doc_id=f"unsupported_rule:{rule.ddm_table}.{rule.ddm_column}",
            doc_type="unsupported_rule",
            title=f"{rule.ddm_table}.{rule.ddm_column}",
            text=" ".join([
                rule.ddm_table,
                rule.ddm_column,
                rule.compile_expression,
                rule.rule_name,
                rule.rationale,
                rule.source_type,
            ]),
            metadata={"compile_expression": rule.compile_expression},
        ))

    if review_store is not None:
        for decision in review_store.list_published_rules():
            documents.append(RetrievalDocument(
                doc_id=f"review:{decision.get('decision_id', '')}",
                doc_type="review_decision",
                title=decision.get("review_key", ""),
                text=" ".join([
                    decision.get("review_key", ""),
                    decision.get("review_type", ""),
                    decision.get("override_key", ""),
                    decision.get("override_value", ""),
                    decision.get("recommendation_label", ""),
                    decision.get("reviewer_notes", ""),
                ]),
                metadata={
                    "status": decision.get("status", ""),
                    "scope": decision.get("scope", ""),
                    "review_key": decision.get("review_key", ""),
                    "review_type": decision.get("review_type", ""),
                    "override_key": decision.get("override_key", ""),
                    "override_value": decision.get("override_value", ""),
                },
            ))

    for case in _iter_benchmark_catalog_cases(benchmark_catalog):
        documents.append(RetrievalDocument(
            doc_id=f"benchmark:{case.get('case_id', case.get('filename', ''))}",
            doc_type="benchmark_case",
            title=case.get("case_id", case.get("filename", "")),
            text=" ".join([
                case.get("case_id", ""),
                case.get("filename", ""),
                case.get("family", ""),
                case.get("description", ""),
                " ".join(case.get("focus_patterns", []) or []),
            ]),
            metadata={
                "family": case.get("family", ""),
                "filename": case.get("filename", ""),
                "counts_toward_acceptance": bool(case.get("counts_toward_acceptance", True)),
            },
        ))

    for run in prior_runs or []:
        filename = str(run.get("filename", "")).strip()
        stage = str(run.get("stage", "")).strip()
        for index, entry in enumerate(run.get("rationalization_entries", []) or []):
            documents.append(RetrievalDocument(
                doc_id=f"rationalization:{stage}:{filename}:{index+1}",
                doc_type="rationalization",
                title=f"{filename}:{entry.get('transform_type', '')}",
                text=" ".join([
                    filename,
                    stage,
                    entry.get("transform_type", ""),
                    entry.get("source_clause", ""),
                    entry.get("target_clause", ""),
                    " ".join(entry.get("evidence_refs", [])),
                ]),
                metadata={"filename": filename, "stage": stage, "transform_type": entry.get("transform_type", "")},
            ))
        impact = run.get("decision_impact_summary") or {}
        if impact:
            documents.append(RetrievalDocument(
                doc_id=f"decision_impact:{stage}:{filename}",
                doc_type="decision_impact",
                title=filename,
                text=" ".join([
                    filename,
                    stage,
                    impact.get("summary", ""),
                    impact.get("accuracy_ceiling_reason", ""),
                    " ".join(impact.get("recommended_next_actions", [])),
                ]),
                metadata={"filename": filename, "stage": stage, "review_ready": impact.get("review_ready", False)},
            ))
        comparison = run.get("comparison") or {}
        if comparison:
            documents.append(RetrievalDocument(
                doc_id=f"comparison:{stage}:{filename}",
                doc_type="failure_summary",
                title=filename,
                text=" ".join([
                    filename,
                    stage,
                    comparison.get("first_failing_slice", ""),
                    comparison.get("likely_root_cause", ""),
                    " ".join(check.get("name", "") for check in comparison.get("checks", [])[:8]),
                ]),
                metadata={"filename": filename, "stage": stage, "match": comparison.get("match", False)},
            ))

    for artifact in artifact_texts or []:
        text = str(artifact.get("text", "")).strip()
        if not text:
            continue
        documents.append(RetrievalDocument(
            doc_id=str(artifact.get("doc_id", "")),
            doc_type=str(artifact.get("doc_type", "artifact_note")),
            title=str(artifact.get("title", "")),
            text=text,
            metadata=dict(artifact.get("metadata", {})),
        ))

    return SemanticRetriever(
        documents,
        embedding_cache_path=embedding_cache_path,
        dense_enabled=dense_enabled,
    )


def _iter_benchmark_catalog_cases(benchmark_catalog: Optional[dict]) -> List[dict]:
    catalog = benchmark_catalog or {}
    cases = catalog.get("cases")
    if isinstance(cases, list) and cases:
        return [case for case in cases if isinstance(case, dict) and case.get("filename")]
    return [case for case in catalog.get("default_cases", []) if isinstance(case, dict) and case.get("filename")]


def _normalize_tokens(text: str) -> List[str]:
    normalized = str(text or "").upper()
    normalized = normalized.replace("CLAIM", "CLM")
    normalized = normalized.replace("CUSTOMER", "CUST")
    normalized = normalized.replace("GROUP", "GRP")
    normalized = normalized.replace("PROVIDER", "PRVD")
    normalized = normalized.replace("PLAN", "PLN")
    normalized = normalized.replace("NUMBER", "NUM")
    normalized = normalized.replace("IDENTIFIER", "ID")
    normalized = normalized.replace("HISTORY", "HIST")
    tokens = [token for token in re.split(r"[^A-Z0-9_]+", normalized) if token]
    return [token for token in tokens if token not in {"THE", "AND", "FOR", "WITH", "THIS", "THAT", "FROM", "RULE"}]


def _score_document(query_tokens: Counter, document: RetrievalDocument, doc_freq: Counter, total_docs: int) -> float:
    if not document.tokens:
        return 0.0
    score = 0.0
    for token, q_weight in query_tokens.items():
        doc_weight = document.tokens.get(token, 0)
        if doc_weight <= 0:
            continue
        idf = math.log((1 + total_docs) / (1 + doc_freq.get(token, 0))) + 1.0
        score += float(q_weight) * float(doc_weight) * idf
    if not score:
        return 0.0
    length_norm = math.sqrt(sum(count * count for count in document.tokens.values())) or 1.0
    return score / length_norm


def _cosine_similarity(left: List[float], right: List[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    numerator = sum(float(a) * float(b) for a, b in zip(left, right))
    left_norm = math.sqrt(sum(float(item) * float(item) for item in left)) or 1.0
    right_norm = math.sqrt(sum(float(item) * float(item) for item in right)) or 1.0
    return numerator / (left_norm * right_norm)


def _snippet(text: str, query_tokens: Counter, max_len: int = 220) -> str:
    raw = " ".join(str(text or "").split())
    if len(raw) <= max_len:
        return raw
    upper = raw.upper()
    positions = [upper.find(token) for token in query_tokens if upper.find(token) >= 0]
    if not positions:
        return raw[: max_len - 3] + "..."
    start = max(min(positions) - 50, 0)
    snippet = raw[start:start + max_len]
    if start > 0:
        snippet = "..." + snippet
    if start + max_len < len(raw):
        snippet += "..."
    return snippet
