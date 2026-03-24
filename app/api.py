"""
FastAPI backend for the compiler-first SQL migration workflow.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sys
import tempfile
from typing import Callable, Optional

from fastapi import BackgroundTasks, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from dotenv import load_dotenv

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(APP_DIR)

load_dotenv(os.path.join(ROOT_DIR, ".env"))
load_dotenv(os.path.join(APP_DIR, ".env"), override=True)

sys.path.insert(0, APP_DIR)

from core.contracts import GapItem, OverridePatch, RationalizationEntry, make_run_id, to_dict, utc_timestamp
from core.agent_runtime import AgentRuntime
from core.agents.critic import CriticAgent
from core.agents.dbx_optimization import DbxOptimizationAgent
from core.agents.cte_lineage import CteLineageAgent
from core.agents.fragment_rewrite import FragmentRewriteAgent
from core.agents.mapping_recommendation import MappingRecommendationAgent
from core.agents.pattern_discovery import PatternDiscoveryAgent
from core.agents.scenario_spec import ScenarioSpecAgent
from core.agents.test_triage import TestTriageAgent
from core.decision_impact import build_decision_impact_summary
from core.knowledge_base import KnowledgeBase
from core.run_trace_store import RunTraceStore
from core.review_deltas import build_sql_delta_summary
from core.review_store import ReviewStore
from core.mock_tester import compare_results, execute_sql_on_mock, generate_mock_data
from core.presentation import (
    build_cte_lineage_summary,
    build_conversion_explanation,
    build_mapping_trace_summary,
    build_primary_review_surface,
    build_query_summary,
    build_rationalization_markdown,
    build_review_queue_summary,
    build_scenario_narrative,
    build_score_explanation,
    build_traceability_report,
    build_validation_gate_summary,
    build_validation_summary,
)
from core.quality import execution_parity_from_checks, score_conversion
from core.semantic_retrieval import build_semantic_retriever
from core.review_workflow import build_consistency_findings, build_dbx_optimization_reviews, build_multi_target_reviews, build_review_queue, build_scenario_plan
from core.report_generator import generate_rationalization_report
from core.sql_parser import build_query_dossier, check_mapping_coverage, serialize_dossier
from core.translation_engine import TranslationEngine
from core.validator import generate_diff_report, validate_schema, validate_syntax

app = FastAPI(title="SQL Migrator API", version="2.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

logger = logging.getLogger("sqlmigrate")
if not logging.getLogger().handlers:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

kb = KnowledgeBase()
kb_stats = {}
uploaded_sqls = {}
discovery_results = {}
conversion_results = {}
test_results = {}
reports = {}
jobs = {}
model_config = {"model": "gpt-4o", "temperature": 0.1}
agent_config = {
    "pattern_discovery": {"enabled": True, "model": "gpt-4o", "temperature": 0.1, "max_recommendations": 6, "max_retries": 2},
    "cte_lineage": {"enabled": True, "model": "gpt-4o", "temperature": 0.1, "max_retries": 2},
    "mapping_recommendation": {"enabled": True, "model": "gpt-4o", "temperature": 0.1, "max_recommendations": 12, "max_retries": 2},
    "critic": {"enabled": True, "model": "gpt-4o", "temperature": 0.1, "max_findings": 8, "max_retries": 2},
    "dbx_optimization": {"enabled": True, "model": "gpt-4o", "temperature": 0.1, "max_findings": 8, "max_retries": 2},
    "scenario_spec": {"enabled": True, "model": "gpt-4o", "temperature": 0.1, "max_scenarios": 8, "max_retries": 2},
    "test_triage": {"enabled": True, "model": "gpt-4o", "temperature": 0.1, "max_retries": 2},
    "fragment_rewrite": {"enabled": False, "model": "gpt-4.1", "temperature": 0.1, "max_fragments": 4, "max_retries": 2, "apply_rewrites": False, "min_confidence": 0.78},
}
straight_mapping_autopilot = {
    "enabled": True,
    "allowed_types": {
        "route_override": 0.9,
        "column_override": 0.8,
        "derived_expression": 0.84,
        "unsupported_field": 0.8,
    },
}
review_resolution_types = [
    {"value": "runtime_override", "label": "Apply to this file", "description": "Use this reviewed answer only for the current file and regenerate the SQL."},
    {"value": "governance_patch", "label": "Submit reusable rule", "description": "Create a governance candidate that can later become a reusable published rule."},
    {"value": "unsupported_field", "label": "Mark unsupported", "description": "Record that there is no valid target yet and compile a safe placeholder such as NULL."},
    {"value": "optimization_advisory", "label": "Keep as tuning note", "description": "Persist a Databricks tuning note without changing the compiled SQL."},
    {"value": "manual_review_note", "label": "Record review note", "description": "Keep reviewer rationale or follow-up notes without changing the compiled SQL."},
    {"value": "reject_recommendation", "label": "Reject recommendation", "description": "Record that the surfaced recommendation was reviewed and should not be applied."},
]


class ModelConfig(BaseModel):
    model: str = "gpt-4o"
    temperature: float = 0.1


class OverridePayload(BaseModel):
    overrides: dict


class ReviewDecisionItem(BaseModel):
    decision_id: Optional[str] = None
    review_key: str
    review_type: str = "gap"
    status: str = "accepted"
    resolution_type: str = ""
    override_key: str = ""
    override_value: str = ""
    recommendation_label: str = ""
    reviewer_notes: str = ""
    promote_to_kb: bool = False
    scope: str = "file"


class ReviewDecisionPayload(BaseModel):
    decisions: list[ReviewDecisionItem]


class GovernanceActionItem(BaseModel):
    decision_id: str
    action: str


class GovernanceActionPayload(BaseModel):
    actions: list[GovernanceActionItem]


class GovernedRuleCandidatePromotionPayload(BaseModel):
    candidate_ids: list[str]


class BenchmarkRequest(BaseModel):
    filenames: Optional[list[str]] = None


class JobRequest(BaseModel):
    filenames: Optional[list[str]] = None


def _default_kb_path() -> str:
    return os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "Input Docs",
        "DDM-USDH Mapping - Dental Pricing automation.xlsx",
    )


def _benchmark_catalog_path() -> str:
    return os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "artifacts",
        "benchmark_cases.json",
    )


def _review_store_path() -> str:
    return os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "artifacts",
        "review_registry.json",
    )


def _governed_rules_path() -> str:
    return os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "artifacts",
        "governed_rules.json",
    )


def _governed_rule_candidates_path() -> str:
    return os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "artifacts",
        "governed_rule_candidates.json",
    )


def _dbx_optimization_registry_path() -> str:
    return os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "artifacts",
        "dbx_optimization_registry.json",
    )


def _run_trace_store_path() -> str:
    return os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "artifacts",
        "run_traces.jsonl",
    )


def _retrieval_embedding_cache_path() -> str:
    return os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "artifacts",
        "retrieval_embedding_cache.json",
    )


def _load_benchmark_catalog() -> dict:
    catalog_path = _benchmark_catalog_path()
    if not os.path.exists(catalog_path):
        return {"cases": [], "default_cases": []}
    with open(catalog_path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _sample_sql_files() -> list[str]:
    sample_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Input Docs")
    if not os.path.exists(sample_dir):
        return []
    return sorted(name for name in os.listdir(sample_dir) if name.endswith((".txt", ".sql")))


def _catalog_benchmark_cases(catalog: Optional[dict] = None) -> list[dict]:
    catalog = catalog or _load_benchmark_catalog()
    raw_cases = catalog.get("cases")
    if not isinstance(raw_cases, list) or not raw_cases:
        raw_cases = catalog.get("default_cases", [])
    cases = []
    for index, raw_case in enumerate(raw_cases or [], start=1):
        if not isinstance(raw_case, dict):
            continue
        filename = str(raw_case.get("filename", "")).strip()
        if not filename:
            continue
        case_id = str(raw_case.get("case_id") or f"case_{index}").strip()
        cases.append({
            "case_id": case_id,
            "filename": filename,
            "family": str(raw_case.get("family", "")).strip(),
            "description": str(raw_case.get("description", "")).strip(),
            "focus_patterns": [str(item).strip() for item in raw_case.get("focus_patterns", []) if str(item).strip()],
            "counts_toward_acceptance": bool(raw_case.get("counts_toward_acceptance", True)),
        })
    return cases


def _default_benchmark_cases() -> list[dict]:
    return [
        {
            "case_id": f"sample_{index + 1}",
            "filename": filename,
            "family": "",
            "description": "",
            "focus_patterns": [],
            "counts_toward_acceptance": True,
        }
        for index, filename in enumerate(_sample_sql_files()[:5])
    ]


def _resolve_benchmark_cases(identifiers: Optional[list[str]], catalog: Optional[dict] = None) -> list[dict]:
    catalog_cases = _catalog_benchmark_cases(catalog)
    if not catalog_cases:
        catalog_cases = _default_benchmark_cases()
    if not identifiers:
        return catalog_cases

    requested_items = [str(item or "").strip() for item in identifiers if str(item or "").strip()]
    requested = {item.upper() for item in requested_items}
    selected = [
        case for case in catalog_cases
        if case["case_id"].upper() in requested or case["filename"].upper() in requested
    ]
    if selected:
        return selected

    ad_hoc_cases = []
    for index, identifier in enumerate(requested_items, start=1):
        ad_hoc_cases.append({
            "case_id": f"adhoc_{index}",
            "filename": identifier,
            "family": "adhoc",
            "description": "Ad hoc benchmark selection",
            "focus_patterns": [],
            "counts_toward_acceptance": True,
        })
    return ad_hoc_cases


def _slug_case_id(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower()).strip("_")
    return slug or "case"


def _benchmark_catalog_summary(catalog: Optional[dict] = None) -> dict:
    cases = _catalog_benchmark_cases(catalog)
    unique_files = sorted({case["filename"] for case in cases if case.get("filename")})
    acceptance_cases = [case for case in cases if case.get("counts_toward_acceptance", True)]
    family_counts = {}
    for case in cases:
        family = case.get("family") or "unclassified"
        family_counts[family] = family_counts.get(family, 0) + 1
    return {
        "case_count": len(cases),
        "unique_file_count": len(unique_files),
        "unique_files": unique_files,
        "acceptance_case_count": len(acceptance_cases),
        "exploratory_case_count": len(cases) - len(acceptance_cases),
        "families": family_counts,
    }


def _write_benchmark_catalog(catalog: dict) -> dict:
    path = _benchmark_catalog_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(catalog, handle, indent=2, sort_keys=False)
    return catalog


def _sync_benchmark_catalog_with_samples() -> dict:
    catalog = _load_benchmark_catalog()
    cases = list(catalog.get("cases") or [])
    if not cases and catalog.get("default_cases"):
        cases = list(catalog.get("default_cases") or [])
    existing_filenames = {str(case.get("filename", "")).strip().upper() for case in cases if str(case.get("filename", "")).strip()}
    added_cases = []
    for filename in _sample_sql_files():
        if filename.upper() in existing_filenames:
            continue
        case = {
            "case_id": f"{_slug_case_id(filename.rsplit('.', 1)[0])}_exploratory",
            "filename": filename,
            "family": "unclassified",
            "description": "Auto-discovered benchmark case awaiting review and family classification.",
            "focus_patterns": [],
            "counts_toward_acceptance": False,
        }
        cases.append(case)
        added_cases.append(case)
    catalog["version"] = catalog.get("version") or "v2"
    catalog["cases"] = cases
    if "default_cases" not in catalog:
        catalog["default_cases"] = []
    _write_benchmark_catalog(catalog)
    return {
        "status": "ok",
        "added_cases": added_cases,
        "summary": _benchmark_catalog_summary(catalog),
        "catalog": catalog,
    }


def _serialize_governed_rule_bundle(patches: Optional[list[OverridePatch]] = None) -> dict:
    rules = [to_dict(patch) for patch in (patches or [])]
    return {
        "version": "v1",
        "generated_at": utc_timestamp(),
        "rule_count": len(rules),
        "rules": rules,
    }


def _serialize_dbx_optimization_registry(notes: Optional[list[dict]] = None) -> dict:
    entries = [dict(item) for item in (notes or [])]
    return {
        "version": "v1",
        "generated_at": utc_timestamp(),
        "note_count": len(entries),
        "notes": entries,
    }


def _patch_identity(patch: OverridePatch) -> str:
    return f"{patch.rule_type}|{patch.key.strip().upper()}"


def _merge_override_patches(*groups: list[OverridePatch]) -> list[OverridePatch]:
    merged: dict[str, OverridePatch] = {}
    for group in groups:
        for patch in group or []:
            if not patch or not patch.key or not patch.value:
                continue
            merged[_patch_identity(patch)] = patch
    return list(merged.values())


def _write_governed_rule_bundle(patches: Optional[list[OverridePatch]] = None, *, merge_existing: bool = True) -> dict:
    existing = _load_governed_rule_patches() if merge_existing else []
    merged = _merge_override_patches(existing, patches or review_store.get_published_compiler_patches())
    bundle = _serialize_governed_rule_bundle(merged)
    path = _governed_rules_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(bundle, handle, indent=2, sort_keys=False)
    return bundle


def _write_dbx_optimization_registry(notes: Optional[list[dict]] = None) -> dict:
    bundle = _serialize_dbx_optimization_registry(notes or review_store.list_published_optimization_notes())
    path = _dbx_optimization_registry_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(bundle, handle, indent=2, sort_keys=False)
    return bundle


def _load_governed_rule_patches() -> list[OverridePatch]:
    path = _governed_rules_path()
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except Exception:
        return []
    rules = payload.get("rules", []) if isinstance(payload, dict) else []
    patches = []
    for item in rules:
        if not isinstance(item, dict):
            continue
        if not item.get("key") or not item.get("value"):
            continue
        patches.append(OverridePatch(
            key=str(item.get("key", "")),
            value=str(item.get("value", "")),
            rule_type=str(item.get("rule_type", "")),
            resolution_type=str(item.get("resolution_type", "runtime_override")),
            scope=str(item.get("scope", "global")),
            source=str(item.get("source", "governed_artifact")),
            filename=str(item.get("filename", "")),
            review_key=str(item.get("review_key", "")),
            status=str(item.get("status", "published")),
        ))
    return patches


def _bootstrapped_rule_candidates() -> list[dict]:
    governed = {
        _patch_identity(patch)
        for patch in _load_governed_rule_patches()
    }
    candidates = []
    for rule in kb.lookup_key_rules.values():
        if getattr(rule, "source_type", "") != "bootstrapped_workbook_comment":
            continue
        candidate_id = f"lookup_key:{rule.ddm_table}.{rule.ddm_column}"
        key = f"LOOKUP:{rule.ddm_table}.{rule.ddm_column}"
        if f"lookup_key|{key.upper()}" in governed:
            continue
        payload = {
            "ddm_table": rule.ddm_table,
            "ddm_column": rule.ddm_column,
            "lookup_table": rule.lookup_table,
            "lookup_key_column": rule.lookup_key_column,
            "lookup_component_columns": list(rule.lookup_component_columns),
            "target_schema": rule.target_schema,
            "target_table": rule.target_table,
            "target_component_columns": list(rule.target_component_columns),
            "rule_name": rule.rule_name,
            "rationale": rule.rationale,
            "confidence": rule.confidence,
        }
        candidates.append({
            "candidate_id": candidate_id,
            "rule_type": "lookup_key",
            "key": key,
            "ddm_table": rule.ddm_table,
            "ddm_column": rule.ddm_column,
            "source_type": rule.source_type,
            "source_sheet": rule.source_sheet,
            "confidence": rule.confidence,
            "rationale": rule.rationale,
            "payload": payload,
        })
    for rule in kb.split_column_rules.values():
        if getattr(rule, "source_type", "") != "bootstrapped_workbook_comment":
            continue
        candidate_id = f"split_column:{rule.ddm_table}.{rule.ddm_column}"
        key = f"SPLIT:{rule.ddm_table}.{rule.ddm_column}"
        if f"split_column|{key.upper()}" in governed:
            continue
        payload = {
            "ddm_table": rule.ddm_table,
            "ddm_column": rule.ddm_column,
            "target_schema": rule.target_schema,
            "target_table": rule.target_table,
            "target_columns": list(rule.target_columns),
            "reconstruction_sql": rule.reconstruction_sql,
            "rule_name": rule.rule_name,
            "rationale": rule.rationale,
            "confidence": rule.confidence,
        }
        candidates.append({
            "candidate_id": candidate_id,
            "rule_type": "split_column",
            "key": key,
            "ddm_table": rule.ddm_table,
            "ddm_column": rule.ddm_column,
            "source_type": rule.source_type,
            "source_sheet": rule.source_sheet,
            "confidence": rule.confidence,
            "rationale": rule.rationale,
            "payload": payload,
        })
    return sorted(candidates, key=lambda item: (item["rule_type"], item["ddm_table"], item["ddm_column"]))


def _serialize_governed_rule_candidates() -> dict:
    candidates = _bootstrapped_rule_candidates()
    return {
        "version": "v1",
        "generated_at": utc_timestamp(),
        "candidate_count": len(candidates),
        "candidates": candidates,
    }


def _write_governed_rule_candidates() -> dict:
    bundle = _serialize_governed_rule_candidates()
    path = _governed_rule_candidates_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(bundle, handle, indent=2, sort_keys=False)
    return bundle


def _candidate_to_patch(candidate: dict) -> Optional[OverridePatch]:
    if not candidate:
        return None
    rule_type = str(candidate.get("rule_type", "")).strip()
    key = str(candidate.get("key", "")).strip()
    payload = candidate.get("payload", {})
    if rule_type not in {"lookup_key", "split_column"} or not key or not isinstance(payload, dict):
        return None
    return OverridePatch(
        key=key,
        value=json.dumps(payload),
        rule_type=rule_type,
        resolution_type="governance_patch",
        scope="global",
        source="bootstrapped_candidate",
        filename="",
        review_key=str(candidate.get("candidate_id", "")),
        status="published",
    )


def _artifact_retrieval_texts() -> list[dict]:
    artifact_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "artifacts")
    artifact_files = [
        "metlife_sql_refactoring_understanding.md",
        "solution_design.md",
        "target_entity_join_registry_spec.md",
        "retrieval_agent_architecture.md",
    ]
    payload = []
    for name in artifact_files:
        path = os.path.join(artifact_dir, name)
        if not os.path.exists(path):
            continue
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                text = handle.read(4000)
            payload.append({
                "doc_id": f"artifact:{name}",
                "doc_type": "artifact_note",
                "title": name,
                "text": text,
                "metadata": {"filename": name},
            })
        except Exception:
            continue
    return payload


def _semantic_retriever():
    prior_runs = run_trace_store.prior_runs_for_retrieval(limit=300) + [
        {
            "filename": filename,
            "stage": "conversion",
            "rationalization_entries": result.get("rationalization_entries", []),
            "decision_impact_summary": result.get("decision_impact_summary", {}),
            "comparison": test_results.get(filename, {}).get("comparison", {}),
        }
        for filename, result in conversion_results.items()
    ]
    return build_semantic_retriever(
        kb,
        review_store=review_store,
        benchmark_catalog=_load_benchmark_catalog(),
        prior_runs=prior_runs,
        artifact_texts=_artifact_retrieval_texts(),
        embedding_cache_path=_retrieval_embedding_cache_path(),
    )


review_store = ReviewStore(_review_store_path())
run_trace_store = RunTraceStore(_run_trace_store_path())


def _sync_kb_supplemental_rules():
    global kb_stats
    _write_governed_rule_bundle(review_store.get_published_compiler_patches(), merge_existing=True)
    _write_dbx_optimization_registry()
    kb.load_supplemental_rules(_load_governed_rule_patches())
    _write_governed_rule_candidates()
    if kb.loaded or kb_stats:
        kb_stats = kb.get_stats()


def _effective_overrides(filename: str) -> dict:
    patches = review_store.get_effective_patches(filename)
    return {
        patch.key: patch.value
        for patch in patches
        if patch.scope == "file" and patch.resolution_type in {"runtime_override", "unsupported_field", "governance_patch"} and patch.key and patch.value
    }


def _active_review_overrides(filename: str) -> dict:
    patches = review_store.get_effective_patches(filename)
    return {
        patch.key: patch.value
        for patch in patches
        if patch.resolution_type in {"runtime_override", "unsupported_field", "governance_patch"} and patch.key and patch.value
    }


def _pattern_agent() -> PatternDiscoveryAgent:
    config = agent_config["pattern_discovery"]
    runtime = AgentRuntime(
        model=config["model"],
        temperature=config["temperature"],
        enabled=config["enabled"],
        max_retries=config.get("max_retries", 2),
    )
    return PatternDiscoveryAgent(runtime)


def _mapping_agent() -> MappingRecommendationAgent:
    config = agent_config["mapping_recommendation"]
    runtime = AgentRuntime(
        model=config["model"],
        temperature=config["temperature"],
        enabled=config["enabled"],
        max_retries=config.get("max_retries", 2),
    )
    return MappingRecommendationAgent(runtime, max_items=config.get("max_recommendations", 12))


def _cte_lineage_agent() -> CteLineageAgent:
    config = agent_config["cte_lineage"]
    runtime = AgentRuntime(
        model=config["model"],
        temperature=config["temperature"],
        enabled=config["enabled"],
        max_retries=config.get("max_retries", 2),
    )
    return CteLineageAgent(runtime)


def _critic_agent() -> CriticAgent:
    config = agent_config["critic"]
    runtime = AgentRuntime(
        model=config["model"],
        temperature=config["temperature"],
        enabled=config["enabled"],
        max_retries=config.get("max_retries", 2),
    )
    return CriticAgent(runtime, max_findings=config.get("max_findings", 8))


def _dbx_optimization_agent() -> DbxOptimizationAgent:
    config = agent_config["dbx_optimization"]
    runtime = AgentRuntime(
        model=config["model"],
        temperature=config["temperature"],
        enabled=config["enabled"],
        max_retries=config.get("max_retries", 2),
    )
    return DbxOptimizationAgent(runtime, max_findings=config.get("max_findings", 8))


def _test_triage_agent() -> TestTriageAgent:
    config = agent_config["test_triage"]
    runtime = AgentRuntime(
        model=config["model"],
        temperature=config["temperature"],
        enabled=config["enabled"],
        max_retries=config.get("max_retries", 2),
    )
    return TestTriageAgent(runtime)


def _scenario_spec_agent() -> ScenarioSpecAgent:
    config = agent_config["scenario_spec"]
    runtime = AgentRuntime(
        model=config["model"],
        temperature=config["temperature"],
        enabled=config["enabled"],
        max_retries=config.get("max_retries", 2),
    )
    return ScenarioSpecAgent(runtime, max_scenarios=config.get("max_scenarios", 8))


def _fragment_agent() -> FragmentRewriteAgent:
    config = agent_config["fragment_rewrite"]
    runtime = AgentRuntime(
        model=config["model"],
        temperature=config["temperature"],
        enabled=config["enabled"],
        max_retries=config.get("max_retries", 2),
    )
    return FragmentRewriteAgent(runtime, max_fragments=config.get("max_fragments", 4))


def _load_default_kb():
    global kb_stats
    default_kb = _default_kb_path()
    if os.path.exists(default_kb):
        kb.load_from_excel(default_kb)
        _sync_kb_supplemental_rules()
        kb_stats = kb.get_stats()


_load_default_kb()
_write_governed_rule_bundle(review_store.get_published_compiler_patches())
_write_dbx_optimization_registry()
_write_governed_rule_candidates()
_sync_benchmark_catalog_with_samples()


@app.get("/api/kb/stats")
def get_kb_stats():
    return {"loaded": bool(kb.loaded or kb_stats), "stats": kb_stats}


@app.get("/api/kb/registry")
def get_kb_registry():
    return {"loaded": bool(kb.loaded or kb_stats), "registry": kb.get_registry_snapshot()}


@app.post("/api/kb/upload")
async def upload_kb(file: UploadFile = File(...)):
    global kb, kb_stats
    with tempfile.NamedTemporaryFile(delete=False, suffix=".xlsx") as tmp:
        tmp.write(await file.read())
        tmp_path = tmp.name
    kb = KnowledgeBase().load_from_excel(tmp_path)
    _sync_kb_supplemental_rules()
    kb_stats = kb.get_stats()
    os.unlink(tmp_path)
    return {"status": "ok", "stats": kb_stats}


@app.post("/api/upload-sql")
async def upload_sql(files: list[UploadFile] = File(...)):
    uploaded = []
    for file in files:
        content = (await file.read()).decode("utf-8", errors="replace")
        uploaded_sqls[file.filename] = content
        uploaded.append({"filename": file.filename, "lines": len(content.strip().splitlines())})
    return {"uploaded": uploaded, "total": len(uploaded_sqls)}


@app.get("/api/files")
def list_files():
    files = []
    for filename, sql_text in uploaded_sqls.items():
        status = "pending"
        if filename in reports:
            status = "reported"
        elif filename in test_results:
            status = "tested"
        elif filename in conversion_results:
            status = "converted"
        elif filename in discovery_results:
            status = "discovered"
        files.append({
            "filename": filename,
            "lines": len(sql_text.strip().splitlines()),
            "status": status,
            "review_queue_count": len(conversion_results.get(filename, {}).get("review_queue", [])) if filename in conversion_results else 0,
        })
    return {"files": files}


@app.post("/api/discover/{filename}")
def run_discovery(filename: str):
    try:
        return _discover_file(filename)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/convert/{filename}")
def run_conversion(filename: str, auto_validate: bool = True):
    try:
        conversion_payload = _convert_file(filename)
        if not auto_validate:
            return conversion_payload
        test_payload = _test_file(filename)
        return {
            "filename": filename,
            "result": conversion_results.get(filename, conversion_payload.get("result")),
            "test": test_payload.get("test"),
            "report": reports.get(filename, test_payload.get("report") or conversion_payload.get("report")),
        }
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/test/{filename}")
def run_test(filename: str):
    try:
        return _test_file(filename)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/report/{filename}")
def get_report(filename: str):
    if filename not in reports:
        raise HTTPException(404, "No report yet - run conversion first")
    return reports[filename]


@app.get("/api/batch/status")
def batch_status():
    files = []
    blocker_counts = {}
    prompt_families = {}
    for filename in uploaded_sqls:
        status = "pending"
        accuracy = None
        test_pass = None
        prompt_family = None
        review_ready = None
        gap_count = 0
        review_queue_count = 0
        blocking_review_count = 0
        if filename in conversion_results:
            status = "converted"
            quality = conversion_results[filename].get("quality_score", {})
            accuracy = quality.get("total_score")
            review_ready = quality.get("review_ready")
            prompt_family = conversion_results[filename].get("prompt_template", {}).get("family")
            prompt_families[prompt_family or "unknown"] = prompt_families.get(prompt_family or "unknown", 0) + 1
            review_queue = conversion_results[filename].get("review_queue", [])
            review_queue_count = len(review_queue)
            blocking_review_count = len([item for item in review_queue if item.get("blocking")])
            for gap in conversion_results[filename].get("gap_items", []):
                gap_count += 1
                if gap.get("blocking"):
                    category = gap.get("category", "unknown")
                    blocker_counts[category] = blocker_counts.get(category, 0) + 1
        if filename in test_results:
            status = "tested"
            test_pass = test_results[filename].get("comparison", {}).get("match")
        if filename in reports:
            status = "reported"
        files.append({
            "filename": filename,
            "status": status,
            "accuracy": accuracy,
            "test_pass": test_pass,
            "prompt_family": prompt_family,
            "review_ready": review_ready,
            "gap_count": gap_count,
            "review_queue_count": review_queue_count,
            "blocking_review_count": blocking_review_count,
        })
    return {
        "total": len(uploaded_sqls),
        "discovered": len(discovery_results),
        "converted": len(conversion_results),
        "tested": len(test_results),
        "files": files,
        "top_blockers": _top_counts(blocker_counts),
        "prompt_families": _top_counts(prompt_families),
    }


@app.get("/api/settings")
def get_settings():
    governed_bundle = _serialize_governed_rule_bundle(_load_governed_rule_patches())
    optimization_registry = _serialize_dbx_optimization_registry(review_store.list_published_optimization_notes())
    return {
        "model": model_config["model"],
        "temperature": model_config["temperature"],
        "api_key_set": bool(os.getenv("OPENAI_API_KEY")),
        "agent_config": agent_config,
        "kb_valid": kb_stats.get("valid", True),
        "kb_warning_count": len(kb_stats.get("warnings", [])),
        "kb_conflict_count": kb_stats.get("mapping_conflicts", 0),
        "kb_registry_counts": {
            "target_entities": kb_stats.get("target_entity_registry", 0),
            "join_paths": kb_stats.get("join_path_registry", 0),
            "lookup_key_rules": kb_stats.get("lookup_key_rules", 0),
            "split_column_rules": kb_stats.get("split_column_rules", 0),
            "unsupported_field_rules": kb_stats.get("unsupported_field_rules", 0),
            "consistency_findings": kb_stats.get("consistency_findings", 0),
        },
        "review_store": review_store.summary(),
        "governed_rules": {
            "path": _governed_rules_path(),
            "rule_count": governed_bundle.get("rule_count", 0),
            "generated_at": governed_bundle.get("generated_at"),
        },
        "dbx_optimization_registry": {
            "path": _dbx_optimization_registry_path(),
            "note_count": optimization_registry.get("note_count", 0),
            "generated_at": optimization_registry.get("generated_at"),
        },
        "review_resolution_types": review_resolution_types,
    }


@app.get("/api/governance")
def get_governance():
    candidate_bundle = _write_governed_rule_candidates()
    return {
        "summary": review_store.summary(),
        "pending_candidates": review_store.list_governance_candidates(),
        "pending_optimization_candidates": review_store.list_optimization_governance_candidates(),
        "published_rules": review_store.list_published_rules(),
        "published_optimization_notes": review_store.list_published_optimization_notes(),
        "governed_rule_bundle": _serialize_governed_rule_bundle(_load_governed_rule_patches()),
        "dbx_optimization_registry": _serialize_dbx_optimization_registry(review_store.list_published_optimization_notes()),
        "governed_rule_candidates": candidate_bundle,
        "registry": kb.get_registry_snapshot(),
    }


@app.post("/api/governance/actions")
def apply_governance_actions(payload: GovernanceActionPayload):
    summary = review_store.apply_governance_actions([item.model_dump() for item in payload.actions])
    _sync_kb_supplemental_rules()
    candidate_bundle = _write_governed_rule_candidates()
    return {
        "status": "ok",
        "updated": summary,
        "summary": review_store.summary(),
        "pending_candidates": review_store.list_governance_candidates(),
        "pending_optimization_candidates": review_store.list_optimization_governance_candidates(),
        "published_rules": review_store.list_published_rules(),
        "published_optimization_notes": review_store.list_published_optimization_notes(),
        "governed_rule_bundle": _serialize_governed_rule_bundle(_load_governed_rule_patches()),
        "dbx_optimization_registry": _serialize_dbx_optimization_registry(review_store.list_published_optimization_notes()),
        "governed_rule_candidates": candidate_bundle,
    }


@app.get("/api/governed-rules")
def get_governed_rules():
    return {
        "path": _governed_rules_path(),
        "bundle": _serialize_governed_rule_bundle(_load_governed_rule_patches()),
    }


@app.post("/api/governed-rules/export")
def export_governed_rules():
    bundle = _write_governed_rule_bundle(review_store.get_published_compiler_patches())
    _sync_kb_supplemental_rules()
    return {
        "status": "ok",
        "path": _governed_rules_path(),
        "bundle": bundle,
    }


@app.get("/api/governed-rules/candidates")
def get_governed_rule_candidates():
    bundle = _write_governed_rule_candidates()
    return {
        "path": _governed_rule_candidates_path(),
        "bundle": bundle,
    }


@app.post("/api/governed-rules/candidates/promote")
def promote_governed_rule_candidates(payload: GovernedRuleCandidatePromotionPayload):
    requested = {str(item or "").strip() for item in payload.candidate_ids if str(item or "").strip()}
    all_candidates = _bootstrapped_rule_candidates()
    selected = [item for item in all_candidates if item.get("candidate_id") in requested]
    patches = [patch for patch in (_candidate_to_patch(item) for item in selected) if patch]
    bundle = _write_governed_rule_bundle(patches, merge_existing=True)
    _sync_kb_supplemental_rules()
    return {
        "status": "ok",
        "promoted_candidate_count": len(selected),
        "promoted_candidate_ids": [item.get("candidate_id") for item in selected],
        "governed_rule_bundle": bundle,
        "remaining_candidates": _write_governed_rule_candidates(),
    }


@app.post("/api/settings/model")
def update_model(config: ModelConfig):
    previous_model = model_config["model"]
    model_config["model"] = config.model
    model_config["temperature"] = config.temperature
    for settings in agent_config.values():
        if settings.get("model") == previous_model:
            settings["model"] = config.model
        settings["temperature"] = config.temperature
    return {"status": "ok", "config": model_config}


@app.post("/api/overrides/{filename}")
def set_overrides(filename: str, payload: OverridePayload):
    decisions = review_store.set_manual_overrides(filename, payload.overrides)
    return {
        "status": "ok",
        "filename": filename,
        "overrides": _active_review_overrides(filename),
        "decisions": decisions,
    }


@app.get("/api/reviews/{filename}")
def get_review_decisions(filename: str):
    return {
        "filename": filename,
        "decisions": review_store.list_decisions(filename),
        "effective_overrides": _active_review_overrides(filename),
        "effective_patches": [to_dict(patch) for patch in review_store.get_effective_patches(filename)],
    }


@app.post("/api/reviews/{filename}")
def set_review_decisions(filename: str, payload: ReviewDecisionPayload):
    decisions = review_store.upsert_decisions(filename, [item.model_dump() for item in payload.decisions])
    _sync_kb_supplemental_rules()
    return {
        "status": "ok",
        "filename": filename,
        "decisions": decisions,
        "effective_overrides": _active_review_overrides(filename),
        "effective_patches": [to_dict(patch) for patch in review_store.get_effective_patches(filename)],
        "summary": review_store.summary(),
    }


@app.get("/api/sample-files")
def list_sample_files():
    sample_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Input Docs")
    if not os.path.exists(sample_dir):
        return {"files": []}
    files = [name for name in os.listdir(sample_dir) if name.endswith((".txt", ".sql"))]
    return {"files": sorted(files)}


@app.post("/api/load-sample/{filename}")
def load_sample(filename: str):
    uploaded_sqls[filename] = _read_sample_file(filename)
    return {"filename": filename, "lines": len(uploaded_sqls[filename].strip().splitlines())}


@app.get("/api/benchmark/cases")
def list_benchmark_cases():
    catalog = _load_benchmark_catalog()
    sample_files = _sample_sql_files()
    catalog_cases = _catalog_benchmark_cases(catalog)
    if not catalog_cases:
        catalog_cases = _default_benchmark_cases()
    acceptance_cases = [case for case in catalog_cases if case.get("counts_toward_acceptance", True)]
    default_cases = [case.get("filename") for case in acceptance_cases] or sample_files[: min(len(sample_files), 5)]
    return {
        "uploaded": sorted(uploaded_sqls.keys()),
        "sample_files": sample_files,
        "default_cases": default_cases,
        "cases": catalog_cases,
        "acceptance_cases": acceptance_cases,
        "summary": _benchmark_catalog_summary(catalog),
        "catalog": catalog,
    }


@app.post("/api/benchmark/sync-samples")
def sync_benchmark_samples():
    return _sync_benchmark_catalog_with_samples()


@app.post("/api/benchmark/run")
def run_benchmark(payload: BenchmarkRequest):
    try:
        return _run_benchmark(payload.filenames)
    except Exception as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/jobs/discovery/{filename}")
def queue_discovery_job(filename: str, background_tasks: BackgroundTasks):
    return _queue_job(background_tasks, "discovery", _discover_file, filename=filename, meta={"filename": filename})


@app.post("/api/jobs/conversion/{filename}")
def queue_conversion_job(filename: str, background_tasks: BackgroundTasks):
    return _queue_job(background_tasks, "conversion", _convert_file, filename=filename, meta={"filename": filename})


@app.post("/api/jobs/test/{filename}")
def queue_test_job(filename: str, background_tasks: BackgroundTasks):
    return _queue_job(background_tasks, "test", _test_file, filename=filename, meta={"filename": filename})


@app.post("/api/jobs/benchmark")
def queue_benchmark_job(payload: JobRequest, background_tasks: BackgroundTasks):
    meta = {"filenames": payload.filenames or []}
    return _queue_job(background_tasks, "benchmark", _run_benchmark, filenames=payload.filenames, meta=meta)


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404, f"Job {job_id} not found")
    return job


@app.get("/api/jobs")
def list_jobs():
    return {"jobs": sorted(jobs.values(), key=lambda item: item["created_at"], reverse=True)[:50]}


@app.get("/api/runs/recent")
def list_recent_runs():
    return {"runs": run_trace_store.list_recent(limit=100)}


def _summarize_retrieval_traces(retrieval_traces: dict | None) -> dict:
    traces = retrieval_traces or {}
    summary = {}
    for agent_name, hits in traces.items():
        hits = hits or []
        summary[agent_name] = {
            "hit_count": len(hits),
            "top_doc_ids": [item.get("doc_id", "") for item in hits[:5]],
            "modes": sorted({str((item.get("metadata") or {}).get("retrieval_mode", "lexical")) for item in hits[:5] if item}),
        }
    return summary


def _record_stage_trace(stage: str, filename: str, payload: dict):
    run_trace_store.append(stage, {
        "filename": filename,
        "quality_score": payload.get("quality_score", {}),
        "comparison": payload.get("comparison", {}),
        "decision_impact_summary": payload.get("decision_impact_summary", {}),
        "review_delta_summary": payload.get("review_delta_summary", {}),
        "dbx_optimization_findings": payload.get("dbx_optimization_findings", [])[:12],
        "retrieval_traces": _summarize_retrieval_traces(payload.get("retrieval_traces", {})),
        "agent_runs": payload.get("agent_runs", []),
        "scenario_plan": {
            "scenario_count": payload.get("scenario_plan", {}).get("scenario_count", 0),
            "codes": [item.get("code", "") for item in payload.get("scenario_plan", {}).get("scenarios", [])[:10]],
        },
        "gap_items": payload.get("gap_items", [])[:20],
        "rationalization_entries": payload.get("rationalization_entries", [])[:40],
        "review_queue_count": len(payload.get("review_queue", []) or []),
        "review_ready": payload.get("quality_score", {}).get("review_ready"),
        "benchmark_score": payload.get("quality_score", {}).get("total_score"),
    })


def _run_log_entry(stage: str, status: str, message: str, detail_level: str = "info") -> dict:
    return {
        "stage": stage,
        "status": status,
        "message": message,
        "timestamp": utc_timestamp(),
        "detail_level": detail_level,
    }


def _append_run_log(run_log: list[dict], stage: str, status: str, message: str, detail_level: str = "info") -> None:
    entry = _run_log_entry(stage, status, message, detail_level)
    run_log.append(entry)
    log_fn = logger.warning if status == "warn" else logger.error if status == "error" else logger.info
    log_fn("%s [%s] %s", stage, status, message)


def _discover_file(filename: str):
    run_log = []
    _append_run_log(run_log, "discovery", "running", f"Starting discovery for {filename}.")
    sql_text = _require_uploaded_sql(filename)
    _append_run_log(run_log, "discovery", "running", "Parsing SQL into the canonical query dossier.")
    dossier = build_query_dossier(sql_text, filename=filename)
    dossier.coverage = check_mapping_coverage(dossier, kb)
    serialized = serialize_dossier(dossier)
    serialized["coverage"] = dossier.coverage
    effective_overrides = _active_review_overrides(filename)
    _append_run_log(run_log, "discovery", "running", "Resolving review state, multi-target routes, and consistency findings.")
    serialized["active_overrides"] = effective_overrides
    serialized["review_decisions"] = review_store.list_decisions(filename)
    serialized["multi_target_reviews"] = build_multi_target_reviews(serialized, kb, effective_overrides)
    serialized["consistency_findings"] = build_consistency_findings(serialized, kb, [], serialized["multi_target_reviews"])
    retriever = _semantic_retriever()
    _append_run_log(run_log, "discovery", "running", "Running pattern discovery against deterministic and retrieved evidence.")
    pattern_recommendations, pattern_run, retrieval_hits = _pattern_agent().analyze(serialized, kb, retriever=retriever)
    serialized["llm_pattern_recommendations"] = pattern_recommendations
    serialized["retrieval_traces"] = {"pattern_discovery": retrieval_hits}
    serialized["agent_runs"] = [pattern_run]
    _append_run_log(run_log, "discovery", "running", "Interpreting semantic CTE flow on top of deterministic lineage.")
    semantic_lineage, cte_lineage_run, cte_lineage_hits = _cte_lineage_agent().analyze(serialized, retriever=retriever)
    serialized["semantic_cte_lineage"] = semantic_lineage
    serialized["retrieval_traces"]["cte_lineage"] = cte_lineage_hits
    serialized["agent_runs"].append(cte_lineage_run)
    serialized["scenario_plan"] = build_scenario_plan(serialized, [], [], serialized["multi_target_reviews"])
    serialized["query_summary"] = build_query_summary(serialized, serialized["multi_target_reviews"], serialized["consistency_findings"])
    serialized["cte_lineage_summary"] = build_cte_lineage_summary(serialized)
    serialized["scenario_plan"]["narrative"] = build_scenario_narrative(serialized["scenario_plan"], serialized, {})
    serialized["run_log"] = run_log
    _append_run_log(run_log, "discovery", "completed", "Discovery dossier is ready for review and conversion.")
    discovery_results[filename] = serialized
    _record_stage_trace("discovery", filename, serialized)
    return {"filename": filename, "discovery": serialized}


def _merge_mapping_recommendations_into_review_queue(review_queue: list[dict], mapping_recommendations: list[dict]):
    grouped = {}
    for item in mapping_recommendations or []:
        grouped.setdefault(item.get("review_key", ""), []).append(item)

    for item in review_queue or []:
        review_key = item.get("review_key", "")
        if review_key not in grouped:
            continue
        recommendations = list(item.get("recommendations", []))
        default_override_key = next((rec.get("override_key") for rec in recommendations if rec.get("override_key")), item.get("override_key", ""))
        existing_signatures = {(rec.get("label"), rec.get("override_value")) for rec in recommendations}
        for rec in grouped[review_key]:
            label = f"{rec.get('candidate_label', 'AI suggestion')} (AI)"
            override_value = rec.get("candidate_value", "")
            override_key = default_override_key if rec.get("recommendation_type") in {"route_override", "column_override", "derived_expression", "unsupported_field"} else ""
            signature = (label, override_value)
            if signature in existing_signatures:
                continue
            recommendations.append({
                "label": label,
                "action_type": rec.get("recommendation_type", "manual_review"),
                "override_key": override_key,
                "override_value": override_value if override_key else "",
                "rationale": f"{rec.get('why', '')} Confidence: {round(float(rec.get('confidence', 0)), 2)}. Source: {rec.get('source', 'agent')}.",
                "confidence": rec.get("confidence", 0),
                "source": rec.get("source", "agent"),
                "governance_candidate": rec.get("governance_candidate", False),
            })
            existing_signatures.add(signature)
        item["recommendations"] = recommendations


def _override_key_for_recommendation(review_item: dict, recommendation_type: str) -> str:
    for recommendation in review_item.get("recommendations", []) or []:
        action_type = str(recommendation.get("action_type", "")).strip()
        override_key = str(recommendation.get("override_key", "")).strip()
        if not override_key:
            continue
        if action_type == recommendation_type:
            return override_key
    for recommendation in review_item.get("recommendations", []) or []:
        override_key = str(recommendation.get("override_key", "")).strip()
        if override_key:
            return override_key
    return str(review_item.get("override_key", "")).strip()


def _filter_mapping_recommendations_for_review_queue(review_queue: list[dict], mapping_recommendations: list[dict]) -> list[dict]:
    review_keys = {str(item.get("review_key", "")).strip() for item in review_queue or []}
    return [
        dict(item)
        for item in mapping_recommendations or []
        if str(item.get("review_key", "")).strip() in review_keys
    ]


def _derive_straight_mapping_autopilot(
    review_queue: list[dict],
    mapping_recommendations: list[dict],
    active_overrides: dict,
    route_resolutions: list[dict],
) -> dict:
    if not straight_mapping_autopilot.get("enabled"):
        return {"overrides": {}, "applied": []}

    thresholds = straight_mapping_autopilot.get("allowed_types", {})
    review_by_key = {
        str(item.get("review_key", "")).strip(): item
        for item in review_queue or []
        if str(item.get("review_key", "")).strip()
    }
    routed_targets = {
        str(item.get("source_table", "")).split(".")[-1].upper(): str(item.get("resolved_target", "")).strip()
        for item in route_resolutions or []
        if str(item.get("source_table", "")).strip() and str(item.get("resolved_target", "")).strip()
    }
    grouped: dict[str, list[dict]] = {}
    for item in mapping_recommendations or []:
        review_key = str(item.get("review_key", "")).strip()
        if review_key:
            grouped.setdefault(review_key, []).append(item)

    overrides: dict[str, str] = {}
    applied: list[dict] = []

    def _can_auto_apply_route(override_key: str, override_value: str, review_item: dict) -> bool:
        source_table = override_key.split(":")[-1].split(".")[-1].upper()
        current_route = routed_targets.get(source_table)
        review_active_target = str(review_item.get("active_target", "")).strip()
        if current_route and current_route.upper() != override_value.upper():
            return False
        if review_active_target and review_active_target.upper() != override_value.upper():
            return False
        return True

    for review_key, review_item in review_by_key.items():
        default_resolution_type = str(review_item.get("default_resolution_type", "")).strip()
        default_override_key = str(review_item.get("default_override_key", "")).strip()
        default_override_value = str(review_item.get("default_override_value", "")).strip()
        canonical_type = default_resolution_type
        if default_resolution_type == "runtime_override":
            canonical_type = "route_override" if str(review_item.get("review_type", "")).strip().lower() == "multi_target_route" else "column_override"
        if (
            review_item.get("default_auto_applicable")
            and canonical_type in thresholds
            and default_override_key
            and default_override_value
            and default_override_key not in active_overrides
            and default_override_key not in overrides
            and (canonical_type != "unsupported_field" or default_override_value.upper() == "NULL")
            and (canonical_type != "route_override" or _can_auto_apply_route(default_override_key, default_override_value, review_item))
        ):
            chosen = {
                "review_key": review_key,
                "review_type": review_item.get("review_type", ""),
                "recommendation_type": canonical_type,
                "override_key": default_override_key,
                "override_value": default_override_value,
                "confidence": float(review_item.get("default_confidence", review_item.get("confidence", 0.88)) or 0.0),
                "candidate_label": review_item.get("title", ""),
                "why": review_item.get("summary", ""),
                "source": review_item.get("source", "deterministic_compiler"),
            }
            overrides[chosen["override_key"]] = chosen["override_value"]
            applied.append({
                "review_key": review_key,
                "review_type": chosen["review_type"],
                "recommendation_type": chosen["recommendation_type"],
                "override_key": chosen["override_key"],
                "override_value": chosen["override_value"],
                "label": chosen["candidate_label"] or chosen["override_value"],
                "confidence": chosen["confidence"],
                "source": chosen["source"],
                "why": chosen["why"],
            })
            continue

    for review_key, items in grouped.items():
        review_item = review_by_key.get(review_key)
        if not review_item:
            continue
        if any(item.get("review_key") == review_key for item in applied):
            continue
        eligible = []
        for item in items:
            recommendation_type = str(item.get("recommendation_type", "")).strip()
            if recommendation_type not in thresholds:
                continue
            if not item.get("file_only_ok", False):
                continue
            confidence = float(item.get("confidence", 0.0) or 0.0)
            if confidence < float(thresholds.get(recommendation_type, 1.0)):
                continue
            override_key = _override_key_for_recommendation(review_item, recommendation_type)
            override_value = str(item.get("candidate_value", "")).strip()
            if not override_key or not override_value:
                continue
            if override_key in active_overrides or override_key in overrides:
                continue
            if recommendation_type == "unsupported_field" and override_value.upper() != "NULL":
                continue
            if recommendation_type == "route_override" and not _can_auto_apply_route(override_key, override_value, review_item):
                continue
            eligible.append({
                "review_key": review_key,
                "recommendation_type": recommendation_type,
                "override_key": override_key,
                "override_value": override_value,
                "confidence": confidence,
                "candidate_label": item.get("candidate_label", ""),
                "why": item.get("why", ""),
                "source": item.get("source", "agent"),
                "review_type": review_item.get("review_type", ""),
            })
        if not eligible:
            continue
        unique_choices = {(item["override_key"], item["override_value"]) for item in eligible}
        if len(unique_choices) != 1:
            continue
        chosen = max(
            eligible,
            key=lambda item: (item["confidence"], 1 if item["recommendation_type"] == "unsupported_field" else 0),
        )
        overrides[chosen["override_key"]] = chosen["override_value"]
        applied.append({
            "review_key": review_key,
            "review_type": chosen["review_type"],
            "recommendation_type": chosen["recommendation_type"],
            "override_key": chosen["override_key"],
            "override_value": chosen["override_value"],
            "label": chosen["candidate_label"] or chosen["override_value"],
            "confidence": chosen["confidence"],
            "source": chosen["source"],
            "why": chosen["why"],
        })

    return {"overrides": overrides, "applied": applied}


def _score_result_from_conversion(discovery: dict, result: dict, syntax_validation: dict, schema_validation: dict):
    quality_score = score_conversion(
        syntax_valid=syntax_validation["valid"],
        schema_valid=schema_validation["valid"],
        coverage_pct=discovery.get("coverage", {}).get("coverage_pct", 0.0),
        detected_pattern_count=len(discovery.get("detected_patterns", [])),
        unresolved_blocking_patterns=len([gap for gap in result.get("gap_items", []) if gap.get("blocking")]),
        gaps=[_to_gap(gap) for gap in result.get("gap_items", [])],
        rationalization_entries=[_to_rationalization(entry) for entry in result.get("rationalization_entries", [])],
        expected_rationalizations=max(discovery.get("coverage", {}).get("mapped", 0) + len(discovery.get("detected_patterns", [])), 1),
        execution_parity=0.0,
    )
    return {
        "schema_table_column": quality_score.schema_table_column,
        "business_rules": quality_score.business_rules,
        "synthetic_execution": quality_score.synthetic_execution,
        "gap_recall": quality_score.gap_recall,
        "rationalization": quality_score.rationalization,
        "total_score": quality_score.total_score,
        "review_ready": quality_score.review_ready,
    }


def _preview_fragment_rewrite_application(
    filename: str,
    sql_text: str,
    discovery: dict,
    conversion_result: dict,
    engine: TranslationEngine,
    file_overrides: dict,
):
    config = agent_config["fragment_rewrite"]
    if not config.get("enabled"):
        return None
    candidates = {}
    min_confidence = float(config.get("min_confidence", 0.78))
    for item in conversion_result.get("fragment_rewrite_results", []) or []:
        if item.get("verdict") != "rewrite_candidate":
            continue
        override_key = str(item.get("override_key", "")).strip()
        override_value = str(item.get("rewritten_sql", "")).strip()
        if not override_key or not override_value:
            continue
        confidence = float(item.get("confidence", 0.0) or 0.0)
        if confidence < min_confidence:
            continue
        current = candidates.get(override_key)
        if current is None or confidence > current["confidence"]:
            candidates[override_key] = {
                "value": override_value,
                "confidence": confidence,
                "review_key": item.get("review_key", ""),
            }
    if not candidates:
        return None

    proposed_overrides = {key: value["value"] for key, value in candidates.items()}
    rerun_result = engine.translate(
        sql_text,
        kb,
        overrides={**file_overrides, **proposed_overrides},
        discovery=discovery,
    )
    syntax_validation = validate_syntax(rerun_result["converted_sql"])
    schema_validation = validate_schema(rerun_result["converted_sql"], kb)
    applicable = syntax_validation["valid"] and schema_validation["valid"]
    return {
        "filename": filename,
        "proposed_overrides": proposed_overrides,
        "applicable": applicable,
        "syntax_validation": syntax_validation,
        "schema_validation": schema_validation,
        "result": rerun_result,
    }


def _merge_scenario_plan_with_agent(deterministic_plan: dict, scenario_specs: list[dict]) -> dict:
    merged = {
        "scenario_count": deterministic_plan.get("scenario_count", 0),
        "scenarios": [dict(item) for item in deterministic_plan.get("scenarios", [])],
        "source_evidence": dict(deterministic_plan.get("source_evidence", {})),
        "agent_augmented": bool(scenario_specs),
        "scenario_spec_recommendations": scenario_specs,
    }
    by_code = {item.get("code", ""): item for item in merged["scenarios"] if item.get("code")}
    for spec in scenario_specs or []:
        code = spec.get("code", "")
        if not code or code not in by_code:
            continue
        scenario = by_code[code]
        scenario["agent_reason"] = spec.get("reason", "")
        scenario["agent_confidence"] = spec.get("confidence", 0.0)
        scenario["reason"] = spec.get("reason", "") or scenario.get("evidence", "")
        if spec.get("required_tables"):
            scenario["required_tables"] = list(dict.fromkeys(list(scenario.get("required_tables", [])) + list(spec.get("required_tables", []))))
        if spec.get("assertions"):
            scenario["assertions"] = list(dict.fromkeys(list(scenario.get("assertions", [])) + list(spec.get("assertions", []))))
    merged["scenario_count"] = len(merged["scenarios"])
    return merged


def _convert_file(filename: str):
    sql_text = _require_uploaded_sql(filename)
    discovery = discovery_results.get(filename)
    if not discovery:
        discovery = _discover_file(filename)["discovery"]
    run_log = list(discovery.get("run_log", []))
    _append_run_log(run_log, "conversion", "running", f"Starting compiler conversion for {filename}.")
    previous_result = conversion_results.get(filename)
    previous_report = reports.get(filename)

    engine = TranslationEngine(model=model_config["model"], temperature=model_config["temperature"])
    active_overrides = _active_review_overrides(filename)
    file_overrides = _effective_overrides(filename)
    retriever = _semantic_retriever()
    _append_run_log(run_log, "conversion", "running", "Applying deterministic compiler rules and effective review patches.")
    result = engine.translate(sql_text, kb, overrides=file_overrides, discovery=discovery)
    initial_effective_overrides = dict(active_overrides)
    result["persisted_review_overrides"] = dict(active_overrides)
    result["effective_overrides"] = dict(initial_effective_overrides)
    result["review_decisions"] = review_store.list_decisions(filename)
    result["effective_patches"] = [to_dict(patch) for patch in review_store.get_effective_patches(filename)]
    result["multi_target_reviews"] = build_multi_target_reviews(discovery, kb, initial_effective_overrides, result.get("route_resolutions"))
    result["consistency_findings"] = build_consistency_findings(discovery, kb, result.get("gap_items", []), result["multi_target_reviews"])
    result["review_queue"] = build_review_queue(discovery, result.get("gap_items", []), result["multi_target_reviews"], result["consistency_findings"])
    baseline_syntax_validation = validate_syntax(result["converted_sql"])
    baseline_schema_validation = validate_schema(result["converted_sql"], kb)
    baseline_quality_score = _score_result_from_conversion(discovery, result, baseline_syntax_validation, baseline_schema_validation)
    baseline_gap_count = len(result.get("gap_items", []) or [])
    baseline_review_queue_count = len(result.get("review_queue", []) or [])

    _append_run_log(run_log, "conversion", "running", "Reviewing high-confidence mapping recommendations for safe first-pass application.")
    initial_mapping_recommendations, mapping_run, mapping_retrieval = _mapping_agent().analyze(discovery, result, kb, retriever=retriever)
    autopilot = _derive_straight_mapping_autopilot(
        result["review_queue"],
        initial_mapping_recommendations,
        initial_effective_overrides,
        result.get("route_resolutions", []),
    )
    auto_applied_overrides = autopilot["overrides"]
    auto_applied_recommendations = autopilot["applied"]
    effective_run_overrides = {**initial_effective_overrides, **auto_applied_overrides}
    if auto_applied_overrides:
        _append_run_log(
            run_log,
            "conversion",
            "running",
            f"Applied {len(auto_applied_overrides)} straightforward mapping decision(s) before final scoring.",
        )
        result = engine.translate(sql_text, kb, overrides={**file_overrides, **auto_applied_overrides}, discovery=discovery)

    result["persisted_review_overrides"] = dict(active_overrides)
    result["effective_overrides"] = dict(effective_run_overrides)
    result["effective_conversion_overrides"] = dict(effective_run_overrides)
    result["auto_applied_overrides"] = dict(auto_applied_overrides)
    result["auto_applied_recommendations"] = list(auto_applied_recommendations)
    result["review_decisions"] = review_store.list_decisions(filename)
    result["effective_patches"] = [to_dict(patch) for patch in review_store.get_effective_patches(filename)]
    result["multi_target_reviews"] = build_multi_target_reviews(discovery, kb, effective_run_overrides, result.get("route_resolutions"))
    result["consistency_findings"] = build_consistency_findings(discovery, kb, result.get("gap_items", []), result["multi_target_reviews"])
    result["review_queue"] = build_review_queue(discovery, result.get("gap_items", []), result["multi_target_reviews"], result["consistency_findings"])
    result["mapping_recommendations"] = _filter_mapping_recommendations_for_review_queue(result["review_queue"], initial_mapping_recommendations)
    _merge_mapping_recommendations_into_review_queue(result["review_queue"], result["mapping_recommendations"])

    _append_run_log(run_log, "conversion", "running", "Building scenario plan and bounded fragment rewrite suggestions.")
    deterministic_scenario_plan = build_scenario_plan(discovery, result.get("rationalization_entries", []), result.get("gap_items", []), result["multi_target_reviews"])
    scenario_specs, scenario_run, scenario_retrieval = _scenario_spec_agent().analyze(
        discovery,
        result,
        deterministic_scenario_plan,
        kb,
        retriever=retriever,
    )
    result["scenario_plan"] = _merge_scenario_plan_with_agent(deterministic_scenario_plan, scenario_specs)
    result["scenario_plan"]["narrative"] = build_scenario_narrative(result["scenario_plan"], discovery, result)

    fragment_rewrite_results, fragment_run, fragment_retrieval = _fragment_agent().analyze(sql_text, discovery, result, kb, retriever=retriever)
    result["fragment_rewrite_results"] = fragment_rewrite_results
    result["fragment_rewrite_preview"] = _preview_fragment_rewrite_application(
        filename=filename,
        sql_text=sql_text,
        discovery=discovery,
        conversion_result=result,
        engine=engine,
        file_overrides={**file_overrides, **auto_applied_overrides},
    )
    if (
        agent_config["fragment_rewrite"].get("apply_rewrites")
        and result["fragment_rewrite_preview"]
        and result["fragment_rewrite_preview"].get("applicable")
    ):
        preview = result["fragment_rewrite_preview"]
        result = preview["result"]
        result["fragment_rewrite_results"] = fragment_rewrite_results
        result["fragment_rewrite_preview"] = preview
        result["fragment_rewrite_applied"] = True
    else:
        result["fragment_rewrite_applied"] = False
        result["fragment_rewrite_results"] = fragment_rewrite_results

    result["persisted_review_overrides"] = dict(active_overrides)
    result["effective_overrides"] = dict(effective_run_overrides)
    result["effective_conversion_overrides"] = dict(effective_run_overrides)
    result["auto_applied_overrides"] = dict(auto_applied_overrides)
    result["auto_applied_recommendations"] = list(auto_applied_recommendations)
    result["review_decisions"] = review_store.list_decisions(filename)
    result["effective_patches"] = [to_dict(patch) for patch in review_store.get_effective_patches(filename)]
    result["multi_target_reviews"] = build_multi_target_reviews(discovery, kb, effective_run_overrides, result.get("route_resolutions"))
    result["consistency_findings"] = build_consistency_findings(discovery, kb, result.get("gap_items", []), result["multi_target_reviews"])
    result["review_queue"] = build_review_queue(discovery, result.get("gap_items", []), result["multi_target_reviews"], result["consistency_findings"])
    result["mapping_recommendations"] = _filter_mapping_recommendations_for_review_queue(result["review_queue"], initial_mapping_recommendations)
    _merge_mapping_recommendations_into_review_queue(result["review_queue"], result["mapping_recommendations"])

    syntax_validation = validate_syntax(result["converted_sql"])
    schema_validation = validate_schema(result["converted_sql"], kb)
    _append_run_log(run_log, "conversion", "running", "Validating converted Databricks SQL and scoring review readiness.")
    result["quality_score"] = _score_result_from_conversion(discovery, result, syntax_validation, schema_validation)
    result["run_metadata"]["benchmark_score"] = result["quality_score"]["total_score"]
    result["run_metadata"]["final_gap_count"] = len(result.get("gap_items", []))
    result["persisted_review_overrides"] = dict(active_overrides)
    result["effective_overrides"] = dict(effective_run_overrides)
    result["effective_conversion_overrides"] = dict(effective_run_overrides)
    result["auto_applied_overrides"] = dict(auto_applied_overrides)
    result["auto_applied_recommendations"] = list(auto_applied_recommendations)
    result["review_decisions"] = review_store.list_decisions(filename)
    result["effective_patches"] = [to_dict(patch) for patch in review_store.get_effective_patches(filename)]
    result["multi_target_reviews"] = build_multi_target_reviews(discovery, kb, effective_run_overrides, result.get("route_resolutions"))
    result["consistency_findings"] = build_consistency_findings(discovery, kb, result.get("gap_items", []), result["multi_target_reviews"])
    result["review_queue"] = build_review_queue(discovery, result.get("gap_items", []), result["multi_target_reviews"], result["consistency_findings"])
    result["mapping_recommendations"] = _filter_mapping_recommendations_for_review_queue(result["review_queue"], initial_mapping_recommendations)
    _merge_mapping_recommendations_into_review_queue(result["review_queue"], result["mapping_recommendations"])
    deterministic_scenario_plan = build_scenario_plan(discovery, result.get("rationalization_entries", []), result.get("gap_items", []), result["multi_target_reviews"])
    result["scenario_plan"] = _merge_scenario_plan_with_agent(deterministic_scenario_plan, scenario_specs)
    result["scenario_plan"]["narrative"] = build_scenario_narrative(result["scenario_plan"], discovery, result)
    critic_findings, critic_run, critic_retrieval = _critic_agent().analyze(sql_text, discovery, result, kb, retriever=retriever)
    result["critic_findings"] = critic_findings
    _append_run_log(run_log, "conversion", "running", "Running critic and Databricks tuning analysis.")
    result["decision_impact_summary"] = build_decision_impact_summary(
        filename=filename,
        conversion_result=result,
        review_decisions=result.get("review_decisions", []),
    )
    result["first_pass_metrics"] = {
        "auto_applied_count": len(auto_applied_recommendations),
        "auto_applied_keys": [item.get("override_key", "") for item in auto_applied_recommendations],
        "baseline_score": float(baseline_quality_score.get("total_score", 0.0) or 0.0),
        "final_score": float(result["quality_score"].get("total_score", 0.0) or 0.0),
        "first_pass_score_delta": round(float(result["quality_score"].get("total_score", 0.0) or 0.0) - float(baseline_quality_score.get("total_score", 0.0) or 0.0), 2),
        "baseline_gap_count": baseline_gap_count,
        "final_gap_count": len(result.get("gap_items", []) or []),
        "first_pass_gap_delta": baseline_gap_count - len(result.get("gap_items", []) or []),
        "baseline_review_queue_count": baseline_review_queue_count,
        "final_review_queue_count": len(result.get("review_queue", []) or []),
        "remaining_manual_review_count": len(result.get("review_queue", []) or []),
    }
    _refresh_reviewer_surfaces(filename, discovery, result)

    diff_report = generate_diff_report(
        sql_text,
        result["converted_sql"],
        kb,
        rationalization_entries=result.get("rationalization_entries", []),
        gap_items=result.get("gap_items", []),
    )
    result["syntax_validation"] = syntax_validation
    result["schema_validation"] = schema_validation
    result["diff_report"] = diff_report
    dbx_optimization_findings, dbx_optimization_run, dbx_optimization_retrieval = _dbx_optimization_agent().analyze(
        result["converted_sql"],
        discovery,
        result,
        kb,
        retriever=retriever,
    )
    result["dbx_optimization_findings"] = dbx_optimization_findings
    result["review_queue"].extend(build_dbx_optimization_reviews(dbx_optimization_findings))
    result["review_queue"].sort(key=lambda item: (0 if item.get("blocking") else 1, {"high": 0, "medium": 1, "low": 2}.get(str(item.get("severity", "medium")).lower(), 1), item.get("review_type", ""), item.get("review_key", "")))
    result["retrieval_traces"] = {
        "mapping_recommendation": mapping_retrieval,
        "fragment_rewrite": fragment_retrieval,
        "scenario_spec": scenario_retrieval,
        "critic": critic_retrieval,
        "dbx_optimization": dbx_optimization_retrieval,
    }
    result["agent_runs"] = list(discovery.get("agent_runs", [])) + [mapping_run, fragment_run, scenario_run, critic_run, dbx_optimization_run]
    result["review_delta_summary"] = build_sql_delta_summary(previous_result, result, previous_report, None)
    result["mapping_trace_summary"] = build_mapping_trace_summary(
        result.get("rationalization_entries", []),
        result.get("review_decisions", []),
    )
    result["conversion_explanation"] = build_conversion_explanation(
        filename,
        discovery,
        result,
        result["mapping_trace_summary"],
    )
    result["rationalization_markdown"] = build_rationalization_markdown(
        filename,
        discovery,
        result,
        result["mapping_trace_summary"],
    )
    result["query_summary"] = build_query_summary(discovery, result.get("multi_target_reviews", []), result.get("consistency_findings", []))
    result["cte_lineage_summary"] = build_cte_lineage_summary(discovery)
    result["score_explanation"] = build_score_explanation(
        result.get("quality_score"),
        result.get("first_pass_metrics"),
        result.get("query_summary", {}).get("coverage_pct", 0.0),
        len(result.get("review_queue", []) or []),
        len(result.get("gap_items", []) or []),
    )
    result["review_queue_summary"] = build_review_queue_summary(
        result.get("review_queue"),
        result.get("multi_target_reviews"),
        result.get("review_decisions"),
    )
    result["run_log"] = run_log

    _append_run_log(run_log, "conversion", "completed", "Compiler output, validation-aware conflicts, and traceability are ready.")
    report = generate_rationalization_report(
        filename=filename,
        original_sql=sql_text,
        converted_sql=result["converted_sql"],
        discovery=discovery,
        accuracy_report=result["accuracy_report"],
        syntax_validation=syntax_validation,
        schema_validation=schema_validation,
        diff_report=diff_report,
        transformation_log=result.get("rationalization_entries", []),
        kb_stats=kb_stats,
        model_used=result["model_used"],
        run_metadata=result.get("run_metadata"),
        gap_items=result.get("gap_items"),
        quality_score=result.get("quality_score"),
        review_queue=result.get("review_queue"),
        consistency_findings=result.get("consistency_findings"),
        agent_runs=result.get("agent_runs"),
        pattern_recommendations=discovery.get("llm_pattern_recommendations"),
        mapping_recommendations=result.get("mapping_recommendations"),
        fragment_rewrite_results=result.get("fragment_rewrite_results"),
        critic_findings=result.get("critic_findings"),
        retrieval_traces={**(discovery.get("retrieval_traces") or {}), **(result.get("retrieval_traces") or {})},
        scenario_plan=result.get("scenario_plan"),
        decision_impact_summary=result.get("decision_impact_summary"),
        review_delta_summary=result.get("review_delta_summary"),
        effective_patches=result.get("effective_patches"),
        dbx_optimization_findings=result.get("dbx_optimization_findings"),
        route_resolutions=result.get("route_resolutions"),
        run_log=result.get("run_log"),
        auto_applied_recommendations=result.get("auto_applied_recommendations"),
        first_pass_metrics=result.get("first_pass_metrics"),
    )
    result["review_delta_summary"] = build_sql_delta_summary(previous_result, result, previous_report, report)
    result["conversion_explanation"] = build_conversion_explanation(
        filename,
        discovery,
        result,
        result["mapping_trace_summary"],
    )
    result["score_explanation"] = build_score_explanation(
        result.get("quality_score"),
        result.get("first_pass_metrics"),
        result.get("query_summary", {}).get("coverage_pct", 0.0),
        len(result.get("review_queue", []) or []),
        len(result.get("gap_items", []) or []),
    )
    result["review_queue_summary"] = build_review_queue_summary(
        result.get("review_queue"),
        result.get("multi_target_reviews"),
        result.get("review_decisions"),
    )
    result["rationalization_markdown"] = build_rationalization_markdown(
        filename,
        discovery,
        result,
        result["mapping_trace_summary"],
    )
    report = generate_rationalization_report(
        filename=filename,
        original_sql=sql_text,
        converted_sql=result["converted_sql"],
        discovery=discovery,
        accuracy_report=result["accuracy_report"],
        syntax_validation=syntax_validation,
        schema_validation=schema_validation,
        diff_report=diff_report,
        transformation_log=result.get("rationalization_entries", []),
        kb_stats=kb_stats,
        model_used=result["model_used"],
        run_metadata=result.get("run_metadata"),
        gap_items=result.get("gap_items"),
        quality_score=result.get("quality_score"),
        review_queue=result.get("review_queue"),
        consistency_findings=result.get("consistency_findings"),
        agent_runs=result.get("agent_runs"),
        pattern_recommendations=discovery.get("llm_pattern_recommendations"),
        mapping_recommendations=result.get("mapping_recommendations"),
        fragment_rewrite_results=result.get("fragment_rewrite_results"),
        critic_findings=result.get("critic_findings"),
        retrieval_traces={**(discovery.get("retrieval_traces") or {}), **(result.get("retrieval_traces") or {})},
        scenario_plan=result.get("scenario_plan"),
        decision_impact_summary=result.get("decision_impact_summary"),
        review_delta_summary=result.get("review_delta_summary"),
        effective_patches=result.get("effective_patches"),
        dbx_optimization_findings=result.get("dbx_optimization_findings"),
        route_resolutions=result.get("route_resolutions"),
        run_log=result.get("run_log"),
        auto_applied_recommendations=result.get("auto_applied_recommendations"),
        first_pass_metrics=result.get("first_pass_metrics"),
    )
    reports[filename] = report
    conversion_results[filename] = result
    _record_stage_trace("conversion", filename, result)
    return {"filename": filename, "result": result, "report": report}


def _test_file(filename: str):
    if filename not in conversion_results:
        _convert_file(filename)

    discovery = discovery_results[filename]
    conversion = conversion_results[filename]
    sql_text = uploaded_sqls[filename]
    run_log = list(conversion.get("run_log", []))
    _append_run_log(run_log, "validation", "running", f"Starting synthetic validation for {filename}.")

    _append_run_log(run_log, "validation", "running", "Generating scenario-driven synthetic fixtures.")
    mock_data = generate_mock_data(
        discovery,
        kb,
        conversion.get("scenario_plan"),
        conversion.get("rationalization_entries"),
        conversion.get("route_resolutions"),
        conversion.get("converted_sql"),
    )
    legacy_result = execute_sql_on_mock(sql_text, mock_data["ddm_tables"], dialect="ddm")
    merged_tables = dict(mock_data["ddm_tables"])
    merged_tables.update(mock_data["usdh_tables"])
    _append_run_log(run_log, "validation", "running", "Executing legacy and converted SQL on synthetic fixtures.")
    converted_result = execute_sql_on_mock(conversion["converted_sql"], merged_tables, dialect="usdh")
    comparison = compare_results(legacy_result, converted_result)

    test_payload = {
        "legacy_result": _serialize_execution_result(legacy_result),
        "converted_result": _serialize_execution_result(converted_result),
        "comparison": comparison,
        "scenario_plan": conversion.get("scenario_plan", {}),
    }
    retriever = _semantic_retriever()
    triage_recommendation, triage_run, triage_retrieval = _test_triage_agent().analyze(filename, discovery, conversion, test_payload, retriever=retriever)
    _append_run_log(run_log, "validation", "running", "Summarizing validation results and triage guidance.")
    test_payload["triage_recommendation"] = triage_recommendation
    test_payload["retrieval_traces"] = {"test_triage": triage_retrieval}
    test_payload["agent_runs"] = list(conversion.get("agent_runs", [])) + [triage_run]
    test_payload["decision_impact_summary"] = build_decision_impact_summary(
        filename=filename,
        conversion_result=conversion,
        review_decisions=conversion.get("review_decisions", []),
        test_result=test_payload,
    )
    test_results[filename] = test_payload

    parity = execution_parity_from_checks(comparison.get("checks", []))
    quality_score = score_conversion(
        syntax_valid=conversion.get("syntax_validation", {}).get("valid", False),
        schema_valid=conversion.get("schema_validation", {}).get("valid", False),
        coverage_pct=discovery.get("coverage", {}).get("coverage_pct", 0.0),
        detected_pattern_count=len(discovery.get("detected_patterns", [])),
        unresolved_blocking_patterns=len([gap for gap in conversion.get("gap_items", []) if gap.get("blocking")]),
        gaps=[_to_gap(gap) for gap in conversion.get("gap_items", [])],
        rationalization_entries=[_to_rationalization(entry) for entry in conversion.get("rationalization_entries", [])],
        expected_rationalizations=max(discovery.get("coverage", {}).get("mapped", 0) + len(discovery.get("detected_patterns", [])), 1),
        execution_parity=parity,
    )
    conversion["quality_score"] = {
        "schema_table_column": quality_score.schema_table_column,
        "business_rules": quality_score.business_rules,
        "synthetic_execution": quality_score.synthetic_execution,
        "gap_recall": quality_score.gap_recall,
        "rationalization": quality_score.rationalization,
        "total_score": quality_score.total_score,
        "review_ready": quality_score.review_ready,
    }
    conversion["accuracy_report"]["overall"] = quality_score.total_score
    conversion["run_metadata"]["benchmark_score"] = quality_score.total_score
    conversion["run_metadata"]["final_gap_count"] = len(conversion.get("gap_items", []))
    conversion["decision_impact_summary"] = build_decision_impact_summary(
        filename=filename,
        conversion_result=conversion,
        review_decisions=conversion.get("review_decisions", []),
        test_result=test_payload,
    )
    test_payload["decision_impact_summary"] = conversion["decision_impact_summary"]
    test_payload["validation_summary"] = build_validation_summary(test_payload, conversion)
    test_payload["conversion_explanation"] = build_conversion_explanation(
        filename,
        discovery_results.get(filename),
        conversion,
        conversion.get("mapping_trace_summary", []),
        test_result=test_payload,
    )
    test_payload["score_explanation"] = conversion.get("score_explanation") or build_score_explanation(
        conversion.get("quality_score"),
        conversion.get("first_pass_metrics"),
        conversion.get("query_summary", {}).get("coverage_pct", 0.0),
        len(conversion.get("review_queue", []) or []),
        len(conversion.get("gap_items", []) or []),
    )
    test_payload["review_queue_summary"] = conversion.get("review_queue_summary") or build_review_queue_summary(
        conversion.get("review_queue"),
        conversion.get("multi_target_reviews"),
        conversion.get("review_decisions"),
    )
    test_payload["cte_lineage_summary"] = conversion.get("cte_lineage_summary") or build_cte_lineage_summary(discovery_results.get(filename))
    test_payload["scenario_plan"]["narrative"] = build_scenario_narrative(test_payload.get("scenario_plan"), discovery_results.get(filename), conversion)
    test_payload["run_log"] = run_log
    _refresh_reviewer_surfaces(filename, discovery, conversion, test_payload)

    _append_run_log(run_log, "validation", "completed", "Synthetic validation summary is ready.")
    reports[filename] = generate_rationalization_report(
        filename=filename,
        original_sql=sql_text,
        converted_sql=conversion["converted_sql"],
        discovery=discovery,
        accuracy_report=conversion["accuracy_report"],
        syntax_validation=conversion.get("syntax_validation", {}),
        schema_validation=conversion.get("schema_validation", {}),
        diff_report=conversion.get("diff_report", {}),
        transformation_log=conversion.get("rationalization_entries", []),
        kb_stats=kb_stats,
        model_used=conversion["model_used"],
        run_metadata=conversion.get("run_metadata"),
        gap_items=conversion.get("gap_items"),
        quality_score=conversion.get("quality_score"),
        review_queue=conversion.get("review_queue"),
        consistency_findings=conversion.get("consistency_findings"),
        agent_runs=test_payload.get("agent_runs"),
        pattern_recommendations=discovery.get("llm_pattern_recommendations"),
        mapping_recommendations=conversion.get("mapping_recommendations"),
        fragment_rewrite_results=conversion.get("fragment_rewrite_results"),
        critic_findings=conversion.get("critic_findings"),
        retrieval_traces={
            **(discovery.get("retrieval_traces") or {}),
            **(conversion.get("retrieval_traces") or {}),
            **(test_payload.get("retrieval_traces") or {}),
        },
        scenario_plan=conversion.get("scenario_plan"),
        triage_recommendation=test_payload.get("triage_recommendation"),
        decision_impact_summary=conversion.get("decision_impact_summary"),
        review_delta_summary=conversion.get("review_delta_summary"),
        effective_patches=conversion.get("effective_patches"),
        dbx_optimization_findings=conversion.get("dbx_optimization_findings"),
        route_resolutions=conversion.get("route_resolutions"),
        test_result=test_payload,
        run_log=run_log,
        auto_applied_recommendations=conversion.get("auto_applied_recommendations"),
        first_pass_metrics=conversion.get("first_pass_metrics"),
    )
    _record_stage_trace("test", filename, {
        **conversion,
        "comparison": comparison,
        "retrieval_traces": {
            **(discovery.get("retrieval_traces") or {}),
            **(conversion.get("retrieval_traces") or {}),
            **(test_payload.get("retrieval_traces") or {}),
        },
        "agent_runs": test_payload.get("agent_runs", []),
        "scenario_plan": conversion.get("scenario_plan", {}),
        "decision_impact_summary": conversion.get("decision_impact_summary", {}),
    })
    return {"filename": filename, "test": test_payload, "report": reports[filename]}


def _run_benchmark(filenames: Optional[list[str]] = None):
    catalog = _load_benchmark_catalog()
    selected_cases = _resolve_benchmark_cases(filenames, catalog)
    if not selected_cases:
        raise ValueError("No benchmark files available")

    case_files = list(dict.fromkeys(case.get("filename") for case in selected_cases if case.get("filename")))
    file_results = {}
    for filename in case_files:
        if filename not in uploaded_sqls:
            uploaded_sqls[filename] = _read_sample_file(filename)
        _discover_file(filename)
        conversion_payload = _convert_file(filename)
        test_payload = _test_file(filename)
        result = conversion_payload["result"]
        comparison = test_payload["test"]["comparison"]
        discovery = discovery_results[filename]
        file_results[filename] = {
            "filename": filename,
            "score": result.get("quality_score", {}).get("total_score", 0.0),
            "review_ready": result.get("quality_score", {}).get("review_ready", False),
            "syntax_valid": result.get("syntax_validation", {}).get("valid", False),
            "schema_valid": result.get("schema_validation", {}).get("valid", False),
            "execution_match": comparison.get("match", False),
            "gap_count": len(result.get("gap_items", [])),
            "blocking_gap_count": len([gap for gap in result.get("gap_items", []) if gap.get("blocking")]),
            "prompt_family": result.get("prompt_template", {}).get("family"),
            "detected_patterns": [item.get("code") for item in discovery.get("detected_patterns", []) if item.get("code")],
        }

    results = []
    for case in selected_cases:
        filename = case.get("filename", "")
        file_result = dict(file_results.get(filename) or {})
        if not file_result:
            continue
        focus_patterns = [str(item).strip() for item in case.get("focus_patterns", []) if str(item).strip()]
        detected_patterns = set(file_result.get("detected_patterns", []))
        results.append({
            **file_result,
            "case_id": case.get("case_id", filename),
            "family": case.get("family", ""),
            "description": case.get("description", ""),
            "focus_patterns": focus_patterns,
            "focus_detected_patterns": sorted([pattern for pattern in focus_patterns if pattern in detected_patterns]),
            "counts_toward_acceptance": bool(case.get("counts_toward_acceptance", True)),
        })

    total = len(results)
    review_ready = sum(1 for item in results if item["review_ready"])
    execution_match = sum(1 for item in results if item["execution_match"])
    avg_score = round(sum(item["score"] for item in results) / total, 1) if total else 0.0
    pass_rate = round((review_ready / total) * 100, 1) if total else 0.0

    acceptance_results = [item for item in results if item.get("counts_toward_acceptance", True)]
    acceptance_total = len(acceptance_results)
    acceptance_review_ready = sum(1 for item in acceptance_results if item["review_ready"])
    acceptance_execution_match = sum(1 for item in acceptance_results if item["execution_match"])
    acceptance_avg_score = round(sum(item["score"] for item in acceptance_results) / acceptance_total, 1) if acceptance_total else 0.0
    acceptance_pass_rate = round((acceptance_review_ready / acceptance_total) * 100, 1) if acceptance_total else 0.0
    corpus_gate = acceptance_total > 0 and (acceptance_review_ready / acceptance_total) >= 0.9
    payload = {
        "generated_at": utc_timestamp(),
        "total_cases": total,
        "average_score": avg_score,
        "review_ready_cases": review_ready,
        "execution_match_cases": execution_match,
        "pass_rate": pass_rate,
        "unique_files": len(case_files),
        "acceptance_total_cases": acceptance_total,
        "acceptance_average_score": acceptance_avg_score,
        "acceptance_review_ready_cases": acceptance_review_ready,
        "acceptance_execution_match_cases": acceptance_execution_match,
        "acceptance_pass_rate": acceptance_pass_rate,
        "accepted": corpus_gate,
        "results": results,
    }
    run_trace_store.append("benchmark", payload)
    return payload


def _queue_job(background_tasks: BackgroundTasks, job_type: str, runner: Callable, **kwargs):
    job_id = make_run_id("job")
    meta = kwargs.pop("meta", {})
    jobs[job_id] = {
        "job_id": job_id,
        "job_type": job_type,
        "status": "queued",
        "created_at": utc_timestamp(),
        "started_at": None,
        "finished_at": None,
        "result": None,
        "error": None,
        "meta": meta,
    }
    background_tasks.add_task(_run_job, job_id, runner, kwargs)
    return {"job_id": job_id, "status": "queued", "meta": meta}


def _run_job(job_id: str, runner: Callable, kwargs: dict):
    job = jobs[job_id]
    job["status"] = "running"
    job["started_at"] = utc_timestamp()
    try:
        job["result"] = runner(**kwargs)
        job["status"] = "completed"
    except Exception as exc:  # pragma: no cover - runtime guard
        job["error"] = str(exc)
        job["status"] = "failed"
    finally:
        job["finished_at"] = utc_timestamp()


def _require_uploaded_sql(filename: str) -> str:
    if filename not in uploaded_sqls:
        sample_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Input Docs")
        file_path = os.path.join(sample_dir, filename)
        if os.path.exists(file_path):
            uploaded_sqls[filename] = _read_sample_file(filename)
        else:
            raise FileNotFoundError(f"File {filename} not found")
    return uploaded_sqls[filename]


def _read_sample_file(filename: str) -> str:
    sample_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Input Docs")
    file_path = os.path.join(sample_dir, filename)
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Sample file {filename} not found")
    with open(file_path, "r", encoding="utf-8", errors="replace") as handle:
        return handle.read()


def _top_counts(values: dict, limit: int = 5):
    ranked = sorted(values.items(), key=lambda item: (-item[1], item[0]))
    return [{"name": name, "count": count} for name, count in ranked[:limit]]


def _serialize_execution_result(result: dict) -> dict:
    return {
        "success": result["success"],
        "row_count": result["row_count"],
        "columns": result["columns"],
        "error": result["error"],
        "data": result["result_df"].head(20).to_dict(orient="records") if result["success"] else [],
        "sql": result.get("sql", ""),
    }


def _to_gap(payload: dict):
    return GapItem(
        source_span=payload.get("source_span", ""),
        category=payload.get("category", ""),
        severity=payload.get("severity", "medium"),
        blocking=bool(payload.get("blocking")),
        missing_evidence=payload.get("missing_evidence", ""),
        candidate_targets=payload.get("candidate_targets", []),
        recommended_action=payload.get("recommended_action", ""),
        confidence=float(payload.get("confidence", 0.0)),
    )


def _auto_applied_source_bucket(source: str) -> str:
    normalized = str(source or "").strip().lower()
    if any(token in normalized for token in {"published", "govern", "review_override", "reviewed"}):
        return "governed"
    if any(token in normalized for token in {"agent", "llm"}):
        return "llm"
    return "deterministic"


def _refresh_reviewer_surfaces(filename: str, discovery: dict, conversion: dict, test_payload: Optional[dict] = None):
    surface = build_primary_review_surface(
        conversion.get("review_queue"),
        conversion.get("review_decisions"),
        test_result=test_payload,
        conversion_result=conversion,
    )
    validation_gate_summary = build_validation_gate_summary(test_payload, conversion)
    validation_gate_summary["linked_conflict_count"] = len(surface.get("primary_conflicts", []))
    validation_gate_summary["linked_conflicts_preview"] = [
        {
            "review_key": item.get("review_key", ""),
            "title": item.get("title", ""),
            "why_now": item.get("why_now", ""),
        }
        for item in surface.get("primary_conflicts", [])[:5]
    ]
    traceability_report = build_traceability_report(
        filename,
        discovery,
        {
            **conversion,
            "follow_up_items": surface.get("follow_up_items", []),
        },
        conversion.get("mapping_trace_summary", []),
        test_result=test_payload,
    )

    conversion["first_pass_validation"] = test_payload or {}
    conversion["validation_gate_summary"] = validation_gate_summary
    conversion["primary_conflicts"] = surface.get("primary_conflicts", [])
    conversion["follow_up_items"] = surface.get("follow_up_items", [])
    conversion["reusable_candidates"] = surface.get("reusable_candidates", [])
    conversion["tuning_notes"] = surface.get("tuning_notes", [])
    conversion["traceability_report"] = traceability_report

    first_pass_metrics = conversion.get("first_pass_metrics") or {}
    if first_pass_metrics:
        first_pass_metrics["manual_conflict_count"] = len(conversion["primary_conflicts"])
        first_pass_metrics["validation_linked_conflict_count"] = len([item for item in conversion["primary_conflicts"] if item.get("failure_linked_checks")])
        source_counts = {}
        for item in conversion.get("auto_applied_recommendations", []) or []:
            bucket = _auto_applied_source_bucket(item.get("source", ""))
            source_counts[bucket] = source_counts.get(bucket, 0) + 1
        first_pass_metrics["auto_applied_sources"] = source_counts
        conversion["first_pass_metrics"] = first_pass_metrics

    if test_payload is not None:
        test_payload["validation_gate_summary"] = validation_gate_summary
        test_payload["primary_conflicts"] = conversion["primary_conflicts"]
        test_payload["follow_up_items"] = conversion["follow_up_items"]
        test_payload["reusable_candidates"] = conversion["reusable_candidates"]
        test_payload["tuning_notes"] = conversion["tuning_notes"]
        test_payload["traceability_report"] = traceability_report


def _to_rationalization(payload: dict):
    return RationalizationEntry(
        source_clause=payload.get("source_clause", ""),
        target_clause=payload.get("target_clause", ""),
        transform_type=payload.get("transform_type", ""),
        evidence_refs=payload.get("evidence_refs", []),
        deterministic=bool(payload.get("deterministic", True)),
        confidence=float(payload.get("confidence", 1.0)),
        reviewer_disposition=payload.get("reviewer_disposition", "pending"),
    )

