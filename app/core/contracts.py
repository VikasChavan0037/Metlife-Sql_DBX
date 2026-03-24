"""
Typed contracts for the migration workflow.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import uuid4


def utc_timestamp() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"


def make_run_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex[:12]}"


def to_dict(value: Any) -> Any:
    if is_dataclass(value):
        return {k: to_dict(v) for k, v in asdict(value).items()}
    if isinstance(value, dict):
        return {k: to_dict(v) for k, v in value.items()}
    if isinstance(value, list):
        return [to_dict(v) for v in value]
    return value


@dataclass
class TableMapping:
    ddm_schema: str
    ddm_table: str
    usdh_schema: str
    usdh_table: str
    comments: str = ""
    source_sheet: str = ""


@dataclass
class ColumnMapping:
    ddm_schema: str
    ddm_table: str
    ddm_column: str
    usdh_schema: str
    usdh_table: str
    usdh_column: str
    comments: str = ""
    reviewed: bool = False
    one_to_one: Optional[bool] = None
    source_sheet: str = ""


@dataclass
class EnumMapping:
    ddm_table: str
    ddm_column: str
    ddm_value: str
    usdh_table: str
    usdh_column: str
    usdh_value: str
    source_sheet: str = ""


@dataclass
class JoinRule:
    table1: str
    table2: str
    join_condition: str
    cardinality: str = ""
    row_increment_note: str = ""
    comments: str = ""
    source_sheet: str = ""


@dataclass
class HistoryRule:
    ddm_table: str
    current_table: str
    history_table: str
    trigger_expression: str
    guidance: str
    source_sheet: str = ""


@dataclass
class PatternRule:
    name: str
    description: str
    rule: str
    category: str = ""
    source_sheet: str = ""


@dataclass
class ExampleCase:
    name: str
    payload: Dict[str, Any]
    source_sheet: str = ""


@dataclass
class RouteRule:
    ddm_table: str
    target_schema: str
    target_table: str
    rule_name: str = ""
    rationale: str = ""
    source_type: str = "workbook"
    source_sheet: str = ""


@dataclass
class DerivedExpressionRule:
    ddm_table: str
    ddm_column: str
    expression_sql: str
    target_schema: str = ""
    target_table: str = ""
    rule_name: str = ""
    rationale: str = ""
    source_type: str = "workbook"
    source_sheet: str = ""


@dataclass
class LookupKeyRule:
    ddm_table: str
    ddm_column: str
    lookup_table: str
    lookup_key_column: str
    lookup_component_columns: List[str] = field(default_factory=list)
    target_schema: str = ""
    target_table: str = ""
    target_component_columns: List[str] = field(default_factory=list)
    rule_name: str = ""
    rationale: str = ""
    source_type: str = "workbook"
    source_sheet: str = ""
    confidence: float = 0.0


@dataclass
class SplitColumnRule:
    ddm_table: str
    ddm_column: str
    target_schema: str = ""
    target_table: str = ""
    target_columns: List[str] = field(default_factory=list)
    reconstruction_sql: str = ""
    rule_name: str = ""
    rationale: str = ""
    source_type: str = "workbook"
    source_sheet: str = ""
    confidence: float = 0.0


@dataclass
class UnsupportedFieldRule:
    ddm_table: str
    ddm_column: str
    compile_expression: str = "NULL"
    rule_name: str = ""
    rationale: str = ""
    source_type: str = "workbook"
    source_sheet: str = ""
    confidence: float = 0.0


@dataclass
class KeyDefinition:
    level: str
    schema: str
    table: str
    composite_key: str
    natural_keys: List[str] = field(default_factory=list)
    comments: str = ""
    additional_comments: str = ""
    source_sheet: str = ""


@dataclass
class QueryTableRef:
    full_name: str
    schema: str
    table: str
    alias: Optional[str]
    scope_name: str
    is_physical: bool
    is_cte_reference: bool = False


@dataclass
class QueryColumnRef:
    table_alias: str
    column: str
    resolved_table: Optional[str]
    scope_name: str
    expression_sql: str
    is_unqualified: bool = False


@dataclass
class QueryJoin:
    join_type: str
    table: str
    alias: Optional[str]
    condition_sql: str
    scope_name: str


@dataclass
class CaseBlock:
    alias: str
    when_count: int
    preview: str
    expression_sql: str


@dataclass
class CTEInfo:
    name: str
    dependencies: List[str] = field(default_factory=list)
    line_count: int = 0
    sql: str = ""


@dataclass
class DetectedPattern:
    code: str
    label: str
    severity: str
    evidence: str
    requires_llm: bool = False


@dataclass
class QueryDossier:
    filename: Optional[str]
    dialect_pack: str
    source_sql: str
    normalized_sql: str
    statement_sql: str
    physical_tables: List[QueryTableRef] = field(default_factory=list)
    ctes: List[CTEInfo] = field(default_factory=list)
    final_select_dependencies: List[str] = field(default_factory=list)
    columns: List[QueryColumnRef] = field(default_factory=list)
    joins: List[QueryJoin] = field(default_factory=list)
    predicates: List[str] = field(default_factory=list)
    case_blocks: List[CaseBlock] = field(default_factory=list)
    parameters: List[str] = field(default_factory=list)
    source_functions: List[Dict[str, Any]] = field(default_factory=list)
    detected_patterns: List[DetectedPattern] = field(default_factory=list)
    complexity: Dict[str, Any] = field(default_factory=dict)
    line_count: int = 0
    coverage: Dict[str, Any] = field(default_factory=dict)


@dataclass
class GapItem:
    source_span: str
    category: str
    severity: str
    blocking: bool
    missing_evidence: str
    candidate_targets: List[str] = field(default_factory=list)
    recommended_action: str = ""
    confidence: float = 0.0


@dataclass
class RationalizationEntry:
    source_clause: str
    target_clause: str
    transform_type: str
    evidence_refs: List[str] = field(default_factory=list)
    deterministic: bool = True
    confidence: float = 1.0
    reviewer_disposition: str = "pending"


@dataclass
class ConsistencyFinding:
    finding_id: str
    category: str
    severity: str
    subject: str
    conflicting_evidence: List[str] = field(default_factory=list)
    impact: str = ""
    recommended_resolution: str = ""
    candidate_actions: List[Dict[str, Any]] = field(default_factory=list)
    status: str = "pending"
    confidence: float = 0.0
    query_scoped: bool = False


@dataclass
class TargetEntityRegistryEntry:
    entity_id: str
    source_ddm_table: str
    canonical_usdh_table: str
    equivalent_usdh_tables: List[str] = field(default_factory=list)
    related_usdh_tables: List[str] = field(default_factory=list)
    current_table: str = ""
    history_table: str = ""
    business_keys: List[str] = field(default_factory=list)
    supporting_evidence: List[str] = field(default_factory=list)
    status: str = "candidate"
    confidence: float = 0.0


@dataclass
class JoinPathRegistryEntry:
    path_id: str
    from_entity_id: str
    to_entity_id: str
    bridge_entities: List[str] = field(default_factory=list)
    join_condition_sql: str = ""
    cardinality: str = ""
    route_condition: str = ""
    required_columns: List[str] = field(default_factory=list)
    supporting_evidence: List[str] = field(default_factory=list)
    status: str = "candidate"
    confidence: float = 0.0


@dataclass
class PatternRecommendation:
    pattern_code: str
    label: str
    evidence_spans: List[str] = field(default_factory=list)
    why: str = ""
    confidence: float = 0.0
    severity: str = "medium"
    recommended_rule_family: str = ""
    review_required: bool = True
    source: str = "heuristic"


@dataclass
class MappingRecommendation:
    review_key: str
    recommendation_type: str
    candidate_value: str
    candidate_label: str
    why: str = ""
    evidence_refs: List[str] = field(default_factory=list)
    confidence: float = 0.0
    file_only_ok: bool = True
    governance_candidate: bool = False
    source: str = "heuristic"


@dataclass
class CriticFinding:
    finding_id: str
    severity: str
    issue: str
    evidence: List[str] = field(default_factory=list)
    recommended_action: str = ""
    confidence: float = 0.0
    source: str = "heuristic"


@dataclass
class TriageRecommendation:
    likely_root_cause: str
    suspect_rules: List[str] = field(default_factory=list)
    suspect_sql_spans: List[str] = field(default_factory=list)
    recommended_fix_type: str = ""
    confidence: float = 0.0
    source: str = "heuristic"


@dataclass
class ScenarioSpecification:
    code: str
    label: str
    reason: str = ""
    required_tables: List[str] = field(default_factory=list)
    assertions: List[str] = field(default_factory=list)
    confidence: float = 0.0
    source: str = "heuristic"


@dataclass
class FragmentRewriteResult:
    fragment_id: str
    source_sql: str
    rewritten_sql: str
    review_key: str = ""
    review_type: str = ""
    override_key: str = ""
    assumptions: List[str] = field(default_factory=list)
    evidence_refs: List[str] = field(default_factory=list)
    new_gap_items: List[Dict[str, Any]] = field(default_factory=list)
    confidence: float = 0.0
    verdict: str = "gap_missing"
    source: str = "heuristic"


@dataclass
class SqlDeltaSummary:
    previous_score: float = 0.0
    current_score: float = 0.0
    previous_gap_count: int = 0
    current_gap_count: int = 0
    previous_review_ready: bool = False
    current_review_ready: bool = False
    previous_report_score: float = 0.0
    current_report_score: float = 0.0
    sql_changed: bool = False
    changed_line_count: int = 0
    added_line_count: int = 0
    removed_line_count: int = 0
    changed_sections: List[str] = field(default_factory=list)
    previous_resolution_counts: Dict[str, int] = field(default_factory=dict)
    current_resolution_counts: Dict[str, int] = field(default_factory=dict)
    previous_patch_counts: Dict[str, int] = field(default_factory=dict)
    current_patch_counts: Dict[str, int] = field(default_factory=dict)
    changed_patch_keys: List[str] = field(default_factory=list)
    changed_patch_details: List[Dict[str, Any]] = field(default_factory=list)
    summary: str = ""


@dataclass
class DbxOptimizationFinding:
    finding_id: str
    category: str
    severity: str
    issue: str
    evidence: List[str] = field(default_factory=list)
    recommendation: str = ""
    confidence: float = 0.0
    advisory_only: bool = True
    source: str = "heuristic"


@dataclass
class DecisionImpactSummary:
    current_score: float = 0.0
    review_ready: bool = False
    execution_match: Optional[bool] = None
    applied_decision_count: int = 0
    applied_transform_count: int = 0
    helped_by_review: bool = False
    can_reach_target_without_new_governed_rules: bool = True
    remaining_blocker_count: int = 0
    remaining_blockers: List[Dict[str, Any]] = field(default_factory=list)
    missing_governed_rules: List[Dict[str, Any]] = field(default_factory=list)
    accuracy_ceiling_reason: str = ""
    summary: str = ""
    recommended_next_actions: List[str] = field(default_factory=list)


@dataclass
class RetrievalHit:
    doc_id: str
    doc_type: str
    title: str
    score: float
    snippet: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class AgentRun:
    agent_name: str
    prompt_version: str
    model: str
    enabled: bool
    status: str
    started_at: str
    finished_at: str
    duration_ms: int = 0
    attempt_count: int = 0
    token_usage: Dict[str, int] = field(default_factory=dict)
    cost_estimate: Optional[float] = None
    input_artifact_refs: List[str] = field(default_factory=list)
    output_count: int = 0
    notes: str = ""


@dataclass
class PromptTemplateVersion:
    family: str
    version: str
    intent: str
    required_context: List[str] = field(default_factory=list)
    known_failure_modes: List[str] = field(default_factory=list)
    benchmark_cases: List[str] = field(default_factory=list)


@dataclass
class OverridePatch:
    key: str
    value: str
    rule_type: str
    resolution_type: str = "runtime_override"
    scope: str = "file"
    source: str = "review_decision"
    filename: str = ""
    review_key: str = ""
    status: str = "accepted"


@dataclass
class ReviewDecision:
    decision_id: str
    filename: str
    review_key: str
    review_type: str
    status: str
    resolution_type: str = "runtime_override"
    override_key: str = ""
    override_value: str = ""
    recommendation_label: str = ""
    reviewer_notes: str = ""
    scope: str = "file"
    created_at: str = ""
    updated_at: str = ""


@dataclass
class ExecutionCheck:
    name: str
    legacy: str
    converted: str
    passed: bool


@dataclass
class ExecutionDiff:
    match: bool
    checks: List[ExecutionCheck] = field(default_factory=list)
    first_failing_slice: str = ""
    likely_root_cause: str = ""


@dataclass
class BenchmarkScore:
    schema_table_column: float = 0.0
    business_rules: float = 0.0
    synthetic_execution: float = 0.0
    gap_recall: float = 0.0
    rationalization: float = 0.0
    total_score: float = 0.0
    review_ready: bool = False


@dataclass
class ConversionRun:
    run_id: str
    filename: str
    kb_version: str
    prompt_family: str
    prompt_version: str
    model: str
    model_version: str
    started_at: str
    finished_at: str
    duration_ms: int
    token_usage: Dict[str, int] = field(default_factory=dict)
    cost_estimate: Optional[float] = None
    failure_category: Optional[str] = None
    final_gap_count: int = 0
    benchmark_score: float = 0.0
