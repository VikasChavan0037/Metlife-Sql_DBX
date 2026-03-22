"""
Prompt registry for bounded migration agents.
"""
from __future__ import annotations

from typing import Dict, List

from .contracts import PromptTemplateVersion


PROMPT_FAMILIES: Dict[str, PromptTemplateVersion] = {
    "history_versioned_claim_logic": PromptTemplateVersion(
        family="history_versioned_claim_logic",
        version="v1",
        intent="Rewrite legacy latest-record or point-in-time claim logic into Databricks SQL using approved history patterns.",
        required_context=["pattern_rules", "history_rules", "key_definitions", "column_mappings"],
        known_failure_modes=["Leaving MAX(KEY_ID) in place", "Using current table for point-in-time query"],
        benchmark_cases=["trend_report", "all_provider_paid_claim"],
    ),
    "provider_lookup_composite_keys": PromptTemplateVersion(
        family="provider_lookup_composite_keys",
        version="v1",
        intent="Resolve provider joins and composite lookup key mappings without inventing unsupported joins.",
        required_context=["column_mappings", "join_rules", "key_definitions", "examples"],
        known_failure_modes=["Dropping key parts", "Joining to provider current table without point-in-time guidance"],
        benchmark_cases=["all_provider_paid_claim"],
    ),
    "aggregation_report_queries": PromptTemplateVersion(
        family="aggregation_report_queries",
        version="v1",
        intent="Preserve aggregation semantics while translating report-oriented SQL into Databricks SQL.",
        required_context=["column_mappings", "enum_mappings", "pattern_rules"],
        known_failure_modes=["Changing grouping cardinality", "Moving filters after aggregation incorrectly"],
        benchmark_cases=["trend_report"],
    ),
    "enum_heavy_filters": PromptTemplateVersion(
        family="enum_heavy_filters",
        version="v1",
        intent="Rewrite coded filters and CASE branches using approved USDH enumeration values only.",
        required_context=["enum_mappings", "column_mappings"],
        known_failure_modes=["Leaving legacy enum values", "Mapping enum values for wrong column"],
        benchmark_cases=["trend_report", "all_provider_paid_claim"],
    ),
    "split_derived_column_mapping": PromptTemplateVersion(
        family="split_derived_column_mapping",
        version="v1",
        intent="Handle columns that split across multiple USDH fields or require explicit derived logic.",
        required_context=["column_mappings", "examples", "pattern_rules"],
        known_failure_modes=["Collapsing two target fields into one", "Ignoring comments that explain derivation"],
        benchmark_cases=["all_provider_paid_claim"],
    ),
}


DEFAULT_PROMPT_FAMILY = "aggregation_report_queries"


def choose_prompt_family(pattern_codes: List[str]) -> PromptTemplateVersion:
    for preferred in (
        "history_max_key_id",
        "history_min_key_id",
        "cur_rec_indicator",
        "provider_composite_key",
        "enum_filter",
        "split_column_mapping",
    ):
        if preferred in pattern_codes:
            if preferred.startswith("history") or preferred == "cur_rec_indicator":
                return PROMPT_FAMILIES["history_versioned_claim_logic"]
            if preferred == "provider_composite_key":
                return PROMPT_FAMILIES["provider_lookup_composite_keys"]
            if preferred == "split_column_mapping":
                return PROMPT_FAMILIES["split_derived_column_mapping"]
            return PROMPT_FAMILIES["enum_heavy_filters"]
    return PROMPT_FAMILIES[DEFAULT_PROMPT_FAMILY]
