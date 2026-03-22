"""
Deterministic-first translation engine with bounded LLM assistance.
"""
from __future__ import annotations

import json
import os
import re
import time
from collections import Counter, defaultdict
from typing import Dict, List, Optional, Tuple

import sqlglot
from openai import OpenAI
from sqlglot import exp

from .contracts import (
    ColumnMapping,
    ConversionRun,
    GapItem,
    RationalizationEntry,
    TableMapping,
    make_run_id,
    to_dict,
    utc_timestamp,
)
from .dialects import get_dialect_pack
from .prompt_registry import choose_prompt_family
from .quality import score_conversion
from .sql_parser import build_query_dossier, check_mapping_coverage


class TranslationEngine:
    def __init__(self, model: Optional[str] = None, temperature: float = 0.1, dialect_pack_name: str = "db2_ddm"):
        api_key = os.getenv("OPENAI_API_KEY")
        self.client = OpenAI(api_key=api_key) if api_key else None
        self.model = model or os.getenv("OPENAI_MODEL", "gpt-4o")
        self.temperature = temperature
        self.dialect_pack = get_dialect_pack(dialect_pack_name)

    def translate(self, sql_text: str, knowledge_base, overrides: Optional[dict] = None, discovery: Optional[dict] = None):
        started_at = utc_timestamp()
        started_clock = time.perf_counter()
        dossier = build_query_dossier(sql_text, dialect_pack_name=self.dialect_pack.name)
        dossier.coverage = check_mapping_coverage(dossier, knowledge_base)
        prompt_template = choose_prompt_family([pattern.code for pattern in dossier.detected_patterns])
        run = ConversionRun(
            run_id=make_run_id("conv"),
            filename=dossier.filename or "uploaded.sql",
            kb_version=knowledge_base.version,
            prompt_family=prompt_template.family,
            prompt_version=prompt_template.version,
            model=self.model,
            model_version=self.model,
            started_at=started_at,
            finished_at=started_at,
            duration_ms=0,
        )

        expression = sqlglot.parse_one(dossier.normalized_sql, read=self.dialect_pack.parser_dialect, error_level="ignore")
        if expression is None:
            run.failure_category = "parse_error"
            run.finished_at = utc_timestamp()
            return {
                "converted_sql": "-- ERROR: failed to parse source SQL",
                "gap_items": [to_dict(GapItem(
                    source_span="entire query",
                    category="parser",
                    severity="high",
                    blocking=True,
                    missing_evidence="Unable to parse SQL into AST",
                    recommended_action="Review unsupported DB2 syntax and extend normalization rules.",
                    confidence=1.0,
                ))],
                "rationalization_entries": [],
                "transformation_log": [],
                "accuracy_report": {"overall": 0, "categories": {}},
                "run_metadata": to_dict(run),
                "model_used": self.model,
            }

        alias_map = self._build_alias_map(dossier)
        route_plan = self._plan_routes(dossier, knowledge_base, overrides or {})
        rationalizations: List[RationalizationEntry] = []
        gaps: List[GapItem] = []

        self._rewrite_literal_selects(expression, rationalizations)
        self._rewrite_history_version_ctes(expression, knowledge_base, rationalizations)
        self._rewrite_tables(expression, knowledge_base, route_plan, rationalizations)
        self._synthesize_registry_joins(expression, dossier, knowledge_base, route_plan, overrides or {}, rationalizations)
        self._synthesize_source_join_bridges(expression, dossier, knowledge_base, alias_map, route_plan, overrides or {}, rationalizations)
        self._rewrite_columns(expression, knowledge_base, alias_map, route_plan, overrides or {}, rationalizations, gaps)
        self._rewrite_known_join_predicates(expression, knowledge_base, route_plan, rationalizations)
        self._rewrite_enums(expression, knowledge_base, alias_map, route_plan, rationalizations)
        self._rewrite_cur_rec(expression, alias_map, knowledge_base, rationalizations, gaps)

        converted_sql = expression.sql(pretty=True, dialect="databricks")
        converted_sql = self._post_process_sql(converted_sql)

        pattern_gaps = self._pattern_gaps(dossier, knowledge_base, rationalizations)
        gaps.extend(pattern_gaps)
        gaps.extend(self._coverage_gaps(dossier))
        gaps = self._suppress_resolved_lookup_key_gaps(gaps, rationalizations)
        gaps = self._dedupe_gaps(gaps)

        llm_payload = None
        if self.client and any(pattern.requires_llm for pattern in dossier.detected_patterns):
            llm_payload = self._llm_rewrite(converted_sql, dossier, knowledge_base, prompt_template, overrides or {}, gaps)
            if llm_payload and llm_payload.get("converted_sql"):
                converted_sql = llm_payload["converted_sql"]
                for note in llm_payload.get("rationalization_notes", []):
                    rationalizations.append(RationalizationEntry(
                        source_clause=note.get("source_clause", "llm-review"),
                        target_clause=note.get("target_clause", "llm-review"),
                        transform_type=note.get("transform_type", "llm_assisted_rewrite"),
                        evidence_refs=note.get("evidence_refs", [prompt_template.family]),
                        deterministic=False,
                        confidence=float(note.get("confidence", 0.7)),
                        reviewer_disposition="pending",
                    ))
                for gap in llm_payload.get("gap_items", []):
                    gaps.append(GapItem(
                        source_span=gap.get("source_span", "llm-review"),
                        category=gap.get("category", "llm"),
                        severity=gap.get("severity", "medium"),
                        blocking=bool(gap.get("blocking", False)),
                        missing_evidence=gap.get("missing_evidence", ""),
                        candidate_targets=gap.get("candidate_targets", []),
                        recommended_action=gap.get("recommended_action", "Review LLM-flagged ambiguity."),
                        confidence=float(gap.get("confidence", 0.6)),
                    ))
                if llm_payload.get("usage"):
                    run.token_usage = llm_payload["usage"]

        gaps = self._dedupe_gaps(gaps)
        quality = score_conversion(
            syntax_valid=True,
            schema_valid=True,
            coverage_pct=dossier.coverage.get("coverage_pct", 0.0),
            detected_pattern_count=len(dossier.detected_patterns),
            unresolved_blocking_patterns=len([gap for gap in gaps if gap.blocking]),
            gaps=gaps,
            rationalization_entries=rationalizations,
            expected_rationalizations=max(
                dossier.coverage.get("mapped", 0) + len(dossier.detected_patterns),
                len(rationalizations),
                1,
            ),
            execution_parity=0.0,
        )

        ended_at = utc_timestamp()
        run.finished_at = ended_at
        run.duration_ms = int((time.perf_counter() - started_clock) * 1000)
        run.final_gap_count = len(gaps)
        run.benchmark_score = quality.total_score
        if any(gap.blocking for gap in gaps):
            run.failure_category = "blocking_gap"

        accuracy = self._build_accuracy_report(dossier, knowledge_base, rationalizations, gaps, quality)
        return {
            "converted_sql": converted_sql,
            "gap_items": [to_dict(item) for item in gaps],
            "rationalization_entries": [to_dict(item) for item in rationalizations],
            "transformation_log": [to_dict(item) for item in rationalizations],
            "route_resolutions": _serialize_route_resolutions(route_plan),
            "accuracy_report": accuracy,
            "quality_score": to_dict(quality),
            "prompt_template": to_dict(prompt_template),
            "run_metadata": to_dict(run),
            "model_used": self.model,
            "raw_response": llm_payload.get("raw_response") if llm_payload else None,
        }

    def _build_alias_map(self, dossier) -> Dict[str, str]:
        alias_map = {}
        for table in dossier.physical_tables:
            if not table.is_physical:
                continue
            alias_map[table.table.upper()] = table.full_name
            alias_map[table.full_name.upper()] = table.full_name
            if table.alias:
                alias_map[table.alias.upper()] = table.full_name
        return alias_map

    def _plan_routes(self, dossier, knowledge_base, overrides: dict) -> dict:
        by_source_key = {}
        by_lookup = {}
        by_scope_table = defaultdict(list)
        by_full_name = defaultdict(list)
        scope_target_aliases = defaultdict(dict)
        target_usage = defaultdict(Counter)
        target_entries = defaultdict(list)
        route_overrides = _normalize_route_overrides(overrides)

        for ref in dossier.physical_tables:
            if not ref.is_physical:
                continue
            source_key = _source_key(ref.scope_name, ref.alias, ref.full_name)
            base_mapping = knowledge_base.lookup_table_mapping(ref.full_name)
            entry = {
                "source_key": source_key,
                "scope_name": ref.scope_name,
                "source_full_name": ref.full_name,
                "source_alias": ref.alias or ref.table,
                "source_table_name": ref.table,
                "base_mapping": base_mapping,
                "primary": base_mapping,
                "preferred_target_ref": None,
                "required_targets": set(),
                "referenced_columns": set(),
            }
            by_source_key[source_key] = entry
            by_scope_table[(ref.scope_name.upper(), ref.full_name.upper())].append(entry)
            by_full_name[ref.full_name.upper()].append(entry)
            if ref.alias:
                by_lookup[f"ALIAS|{ref.alias.upper()}"] = entry

        for full_name, entries in by_full_name.items():
            if len(entries) == 1:
                by_lookup[f"FULL|{full_name}"] = entries[0]

        for column in dossier.columns:
            if not column.resolved_table:
                continue
            entry = None
            if column.table_alias:
                entry = by_lookup.get(f"ALIAS|{column.table_alias.upper()}")
            if entry is None:
                candidates = by_scope_table.get((column.scope_name.upper(), column.resolved_table.upper()), [])
                if len(candidates) == 1:
                    entry = candidates[0]
            if entry is None:
                continue
            entry["referenced_columns"].add(column.column.upper())
            mapping = knowledge_base.lookup_column_mapping(column.resolved_table, column.column)
            if not mapping or not mapping.usdh_table or _is_not_available(mapping.usdh_table):
                continue
            target_key = (mapping.usdh_schema or "ANALYTICS_DENTAL_DDZ", mapping.usdh_table)
            target_usage[entry["source_key"]][target_key] += 1
            entry["required_targets"].add(target_key)

        for entry in by_source_key.values():
            override_target = route_overrides.get(entry["source_full_name"].upper()) or route_overrides.get(entry["source_full_name"].split(".")[-1].upper())
            route_rule = knowledge_base.lookup_route_rule(entry["source_full_name"])
            route_hint = None
            if not override_target and not route_rule and knowledge_base is not None:
                route_hint = knowledge_base.suggest_lookup_route(entry["source_full_name"], sorted(entry.get("referenced_columns", [])))
            explicit_target = override_target or (f"{route_rule.target_schema}.{route_rule.target_table}" if route_rule else None)
            if override_target:
                entry["route_resolution"] = "review_override"
            elif route_rule:
                entry["route_resolution"] = "workbook_route_rule" if getattr(route_rule, "source_type", "workbook") == "workbook" else "promoted_rule"
            else:
                entry["route_resolution"] = "observed_or_base"
            entry["primary"] = self._choose_primary_route(entry, target_usage.get(entry["source_key"], Counter()), explicit_target, knowledge_base, route_hint)
            if route_hint and entry.get("primary") is not None and entry["primary"].usdh_table.upper() == route_hint["target_table"].upper() and entry.get("route_resolution") == "observed_or_base":
                entry["route_resolution"] = "lookup_key_route"
            if (
                entry.get("route_resolution") == "observed_or_base"
                and entry.get("base_mapping") is not None
                and entry.get("primary") is not None
                and entry["primary"].usdh_table.upper() != entry["base_mapping"].usdh_table.upper()
            ):
                entry["route_resolution"] = "dominant_usage_route"
            primary = entry.get("primary")
            if primary:
                scope_name = entry["scope_name"].upper()
                target_ref = _preferred_target_reference(entry, primary)
                entry["preferred_target_ref"] = target_ref
                existing = scope_target_aliases[scope_name].get(primary.usdh_table.upper())
                if existing in {None, target_ref}:
                    scope_target_aliases[scope_name][primary.usdh_table.upper()] = target_ref
                else:
                    scope_target_aliases[scope_name][primary.usdh_table.upper()] = None
                target_entries[primary.usdh_table.upper()].append(entry)

        for target_table, entries in target_entries.items():
            unique_sources = {entry["source_full_name"] for entry in entries}
            if len(unique_sources) == 1:
                by_lookup[f"TARGET|{target_table}"] = entries[0]

        return {
            "by_source_key": by_source_key,
            "by_lookup": by_lookup,
            "scope_target_aliases": scope_target_aliases,
        }

    def _choose_primary_route(self, entry: dict, usage_counter: Counter, override_target: Optional[str] = None, knowledge_base=None, route_hint: Optional[dict] = None):
        if override_target:
            override_mapping = _build_override_target_mapping(entry, override_target)
            if override_mapping is not None:
                return override_mapping
        base_mapping = entry.get("base_mapping")
        hint_mapping = None
        if route_hint and route_hint.get("target_table"):
            hint_mapping = _build_table_mapping(entry, route_hint.get("target_schema") or "ANALYTICS_DENTAL_DDZ", route_hint["target_table"], "lookup_key_route")
        if usage_counter:
            ranked = sorted(usage_counter.items(), key=lambda item: (-item[1], item[0][1].upper()))
            dominant_schema, dominant_table = ranked[0][0]
            dominant_count = ranked[0][1]
            if base_mapping is not None:
                base_key = (base_mapping.usdh_schema or "ANALYTICS_DENTAL_DDZ", base_mapping.usdh_table)
                base_count = usage_counter.get(base_key, 0)
                if (dominant_table.upper() != base_mapping.usdh_table.upper() and dominant_count > base_count):
                    direct_join = None
                    if knowledge_base is not None:
                        direct_join = knowledge_base.get_join_rule(base_mapping.usdh_table, dominant_table) or knowledge_base.lookup_join_path(base_mapping.usdh_table, dominant_table)
                    if dominant_count >= (base_count * 2 if base_count else 3) or direct_join is None:
                        return _build_table_mapping(entry, dominant_schema, dominant_table, "dominant_target_route")
        if hint_mapping is not None:
            if base_mapping is None:
                return hint_mapping
            base_key = (base_mapping.usdh_schema or "ANALYTICS_DENTAL_DDZ", base_mapping.usdh_table)
            base_count = usage_counter.get(base_key, 0)
            if hint_mapping.usdh_table.upper() == base_mapping.usdh_table.upper():
                return hint_mapping
            if route_hint.get("score", 0) >= max(6, base_count + 3):
                return hint_mapping
        if len(usage_counter) == 1:
            schema_name, table_name = next(iter(usage_counter.keys()))
            return _build_table_mapping(entry, schema_name, table_name, "observed_single_target_route")
        if base_mapping is not None:
            return base_mapping
        if usage_counter:
            ranked = sorted(usage_counter.items(), key=lambda item: (-item[1], item[0][1].upper()))
            schema_name, table_name = ranked[0][0]
            return _build_table_mapping(entry, schema_name, table_name, "dominant_target_route")
        return None

    def _synthesize_registry_joins(self, expression, dossier, knowledge_base, route_plan: dict, overrides: dict, rationalizations: List[RationalizationEntry]):
        scope_selects = _index_scope_selects(expression)
        join_requests = {}
        for column in dossier.columns:
            if not column.resolved_table:
                continue
            entry = _lookup_route_entry(route_plan, column.resolved_table, column.table_alias)
            if not entry:
                continue
            primary_mapping = entry.get("primary")
            if not primary_mapping or not primary_mapping.usdh_table:
                continue
            target_ref = _resolve_target_ref_for_column(column.resolved_table, column.column, primary_mapping, knowledge_base, overrides)
            if not target_ref or not target_ref.get("table") or not target_ref.get("column"):
                continue
            target_table = target_ref["table"]
            target_schema = target_ref.get("schema") or (primary_mapping.usdh_schema or "ANALYTICS_DENTAL_DDZ")
            if target_table.upper() == primary_mapping.usdh_table.upper():
                continue
            source_table_name = column.resolved_table.split(".")[-1]
            equivalent_targets = {item.upper() for item in knowledge_base.equivalent_target_tables(target_table, exclude_ddm_table=source_table_name)}
            if primary_mapping.usdh_table.upper() in equivalent_targets:
                continue
            if _target_alias_for_mapping(route_plan, entry, target_table):
                continue
            join_strategy = _join_strategy_for_targets(knowledge_base, primary_mapping.usdh_table, target_table)
            if not join_strategy:
                continue
            request_key = (
                entry["scope_name"].upper(),
                entry["source_key"],
                target_schema.upper(),
                target_table.upper(),
            )
            join_requests[request_key] = {
                "entry": entry,
                "target_ref": target_ref,
                "join_strategy": join_strategy,
            }

        for (scope_name, _, schema_name, target_table), payload in join_requests.items():
            select_node = scope_selects.get(scope_name)
            if select_node is None:
                continue
            entry = payload["entry"]
            source_alias = entry.get("preferred_target_ref") or entry.get("source_alias") or entry["primary"].usdh_table
            join_alias = _allocate_join_alias(select_node, target_table)
            join_strategy = payload["join_strategy"]
            join_expr = None
            if join_strategy["mode"] == "join_rule":
                join_expr = _render_join_rule_expression(join_strategy["join_rule"], entry["primary"].usdh_table, target_table, source_alias, join_alias)
            elif join_strategy["mode"] == "join_path_sql":
                join_expr = _render_join_path_expression(join_strategy["join_path"], entry["primary"].usdh_table, target_table, source_alias, join_alias)
            elif join_strategy["mode"] == "shared_key":
                join_expr = _render_shared_key_join_expression(join_strategy["predicates"], source_alias, join_alias)
            if join_expr is None:
                continue
            join_node = _build_left_join_node(schema_name, target_table, join_alias, join_expr)
            joins = list(select_node.args.get("joins") or [])
            if any(_table_identifier(join.this).split(".")[-1].upper() == target_table for join in joins if isinstance(join.this, exp.Table)):
                continue
            joins.append(join_node)
            select_node.set("joins", joins)
            route_plan["scope_target_aliases"][scope_name][target_table] = join_alias
            transform_type = {
                "join_rule": "join_path_synthesis",
                "join_path_sql": "join_path_registry_synthesis",
                "shared_key": "shared_key_join_synthesis",
            }.get(join_strategy["mode"], "join_path_synthesis")
            rationalizations.append(RationalizationEntry(
                source_clause=f"{entry['primary'].usdh_table} -> {target_table}",
                target_clause=f"LEFT JOIN {schema_name}.{target_table} AS {join_alias} ON {join_expr.sql()}",
                transform_type=transform_type,
                evidence_refs=join_strategy["evidence_refs"],
                deterministic=True,
                confidence=join_strategy["confidence"],
            ))

    def _synthesize_source_join_bridges(self, expression, dossier, knowledge_base, alias_map: Dict[str, str], route_plan: dict, overrides: dict, rationalizations: List[RationalizationEntry]):
        scope_selects = _index_scope_selects(expression)
        join_requests = {}
        for predicate in expression.find_all(exp.EQ):
            if not _is_join_like_equality(predicate):
                continue
            if not isinstance(predicate.this, exp.Column) or not isinstance(predicate.expression, exp.Column):
                continue
            left_request = self._bridge_join_request(predicate.this, alias_map, knowledge_base, route_plan, overrides)
            right_request = self._bridge_join_request(predicate.expression, alias_map, knowledge_base, route_plan, overrides)
            if not left_request or not right_request:
                continue
            if left_request["scope_name"].upper() != right_request["scope_name"].upper():
                continue
            if left_request["target_table"].upper() == right_request["target_table"].upper():
                continue
            if not (_looks_like_join_key(left_request["target_column"]) and _looks_like_join_key(right_request["target_column"])):
                continue

            left_alias = _binding_alias_for_target(route_plan, left_request["entry"], left_request["target_table"])
            right_alias = _binding_alias_for_target(route_plan, right_request["entry"], right_request["target_table"])

            if bool(left_alias) == bool(right_alias):
                continue
            anchor = left_request if left_alias else right_request
            bridge = right_request if left_alias else left_request
            anchor_alias = left_alias or right_alias
            if not anchor_alias:
                continue
            scope_name = anchor["scope_name"].upper()
            if route_plan["scope_target_aliases"].get(scope_name, {}).get(bridge["target_table"].upper()):
                continue
            request_key = (
                scope_name,
                bridge["target_schema"].upper(),
                bridge["target_table"].upper(),
                anchor["target_table"].upper(),
                bridge["target_column"].upper(),
                anchor["target_column"].upper(),
            )
            join_requests[request_key] = {
                "scope_name": scope_name,
                "anchor_alias": anchor_alias,
                "anchor_table": anchor["target_table"],
                "anchor_column": anchor["target_column"],
                "bridge_schema": bridge["target_schema"],
                "bridge_table": bridge["target_table"],
                "bridge_column": bridge["target_column"],
                "evidence_refs": [
                    f"source_join:{predicate.sql()}",
                    *anchor["evidence_refs"],
                    *bridge["evidence_refs"],
                ],
            }

        for (_, schema_name, target_table, _, bridge_column, anchor_column), payload in join_requests.items():
            select_node = scope_selects.get(payload["scope_name"])
            if select_node is None:
                continue
            joins = list(select_node.args.get("joins") or [])
            if any(_table_identifier(join.this).split(".")[-1].upper() == target_table for join in joins if isinstance(join.this, exp.Table)):
                continue
            join_alias = _allocate_join_alias(select_node, target_table)
            join_expr = exp.EQ(
                this=exp.column(payload["anchor_column"], table=payload["anchor_alias"]),
                expression=exp.column(payload["bridge_column"], table=join_alias),
            )
            join_node = _build_left_join_node(schema_name, target_table, join_alias, join_expr)
            joins.append(join_node)
            select_node.set("joins", joins)
            route_plan["scope_target_aliases"][payload["scope_name"]][target_table] = join_alias
            rationalizations.append(RationalizationEntry(
                source_clause=f"source join bridge for {target_table}",
                target_clause=f"LEFT JOIN {schema_name}.{target_table} AS {join_alias} ON {payload['anchor_alias']}.{payload['anchor_column']} = {join_alias}.{payload['bridge_column']}",
                transform_type="source_join_bridge_synthesis",
                evidence_refs=payload["evidence_refs"][:8],
                deterministic=True,
                confidence=0.87,
            ))

    def _rewrite_literal_selects(self, expression, rationalizations: List[RationalizationEntry]):
        for select in expression.find_all(exp.Select):
            from_expr = select.args.get("from")
            if not from_expr or not isinstance(from_expr.this, exp.Table):
                continue
            if _table_identifier(from_expr.this).upper() != "SYSIBM.SYSDUMMY1":
                continue
            select.set("from", None)
            if select.args.get("group") is not None:
                select.set("group", None)
            rationalizations.append(RationalizationEntry(
                source_clause="FROM SYSIBM.SYSDUMMY1",
                target_clause="projection-only select without dummy table",
                transform_type="db2_dummy_table_removal",
                evidence_refs=["dialect_rule:SYSIBM.SYSDUMMY1"],
                deterministic=True,
                confidence=1.0,
            ))

    def _rewrite_history_version_ctes(self, expression, knowledge_base, rationalizations: List[RationalizationEntry]):
        for cte in expression.find_all(exp.CTE):
            select = cte.this if isinstance(cte.this, exp.Select) else None
            if not select or not select.args.get("group"):
                continue
            group_expressions = select.args["group"].expressions or []
            if len(group_expressions) != 1:
                continue

            alias_columns = []
            alias_expr = cte.args.get("alias")
            if alias_expr and alias_expr.args.get("columns"):
                alias_columns = [column.name for column in alias_expr.args.get("columns") or []]

            rewritten_columns = []
            key_order_expr = None
            key_direction = None
            pattern_hint = None
            for index, expr_node in enumerate(select.expressions or []):
                alias_name = alias_columns[index] if index < len(alias_columns) else (expr_node.alias_or_name or f"COL_{index + 1}")
                raw_expr = expr_node.this if isinstance(expr_node, exp.Alias) else expr_node
                if isinstance(raw_expr, exp.Max):
                    base_expr = raw_expr.this.copy()
                    if raw_expr.this.sql().upper().endswith("CLM_INFO_KEY_ID"):
                        key_order_expr = raw_expr.this.copy()
                        key_direction = "DESC"
                        pattern_hint = "MAX(CLM_INFO_KEY_ID)"
                elif isinstance(raw_expr, exp.Min):
                    base_expr = raw_expr.this.copy()
                    if raw_expr.this.sql().upper().endswith("CLM_INFO_KEY_ID"):
                        key_order_expr = raw_expr.this.copy()
                        key_direction = "ASC"
                        pattern_hint = "MIN(CLM_INFO_KEY_ID)"
                else:
                    base_expr = raw_expr.copy()
                rewritten_columns.append((alias_name, base_expr))

            if key_order_expr is None or key_direction is None or not pattern_hint:
                continue
            pattern_rule = knowledge_base.lookup_pattern_rule(pattern_hint)
            if not pattern_rule:
                continue

            partition_expr = group_expressions[0].copy()
            inner_projection_sql = [f"{expr_node.sql()} AS {alias_name}" for alias_name, expr_node in rewritten_columns]
            inner_projection_sql.append(
                f"ROW_NUMBER() OVER (PARTITION BY {partition_expr.sql()} ORDER BY {key_order_expr.sql()} {key_direction}) AS __migration_rownum"
            )
            from_sql = select.args.get("from").sql() if select.args.get("from") else ""
            join_sql = " ".join(join.sql() for join in (select.args.get("joins") or []))
            where_sql = select.args.get("where").sql() if select.args.get("where") else ""
            inner_sql = "SELECT " + ", ".join(inner_projection_sql)
            if from_sql:
                inner_sql += " " + from_sql
            if join_sql:
                inner_sql += " " + join_sql
            if where_sql:
                inner_sql += " " + where_sql

            outer_sql = "SELECT " + ", ".join(alias_name for alias_name, _ in rewritten_columns)
            outer_sql += f" FROM ({inner_sql}) AS __migration_ranked WHERE __migration_rownum = 1"

            rewritten = sqlglot.parse_one(outer_sql, error_level="ignore")
            if rewritten is None:
                continue
            cte.set("this", rewritten)
            rationalizations.append(RationalizationEntry(
                source_clause=select.sql(pretty=True),
                target_clause="ROW_NUMBER point-in-time latest/earliest row selection",
                transform_type="history_row_number_rewrite",
                evidence_refs=[f"pattern_rule:{pattern_rule.name}", f"pattern_category:{pattern_rule.category}", "history_rule:point_in_time"],
                deterministic=True,
                confidence=0.9,
            ))

    def _rewrite_tables(self, expression, knowledge_base, route_plan: dict, rationalizations: List[RationalizationEntry]):
        def _transform(node):
            if not isinstance(node, exp.Table):
                return node
            full_name = _table_identifier(node)
            alias_expr = node.args.get("alias")
            alias_name = node.alias if alias_expr is not None else None
            entry = _lookup_route_entry(route_plan, full_name, alias_name)
            mapping = entry.get("primary") if entry else knowledge_base.lookup_table_mapping(full_name)
            if not mapping:
                return node
            target = exp.to_table(f"{mapping.usdh_schema}.{mapping.usdh_table}")
            if alias_expr is not None:
                target.set("alias", alias_expr.copy())
            else:
                target.set("alias", exp.TableAlias(this=exp.to_identifier(mapping.usdh_table)))
            transform_type = "table_mapping"
            evidence_refs = [f"table_mapping:{mapping.ddm_table}"] if getattr(mapping, "ddm_table", "") else ["route_override"]
            if entry and entry.get("base_mapping") and mapping.usdh_table.upper() != entry["base_mapping"].usdh_table.upper():
                resolution = entry.get("route_resolution")
                transform_type = "route_override_table_mapping" if resolution == "review_override" else "promoted_route_rule_table_mapping" if resolution == "promoted_rule" else "workbook_route_rule_table_mapping" if resolution == "workbook_route_rule" else "lookup_key_route_table_mapping" if resolution == "lookup_key_route" else "route_adjusted_table_mapping"
                evidence_refs = [f"route_resolution:{resolution}"]
            rationalizations.append(RationalizationEntry(
                source_clause=full_name,
                target_clause=f"{mapping.usdh_schema}.{mapping.usdh_table}",
                transform_type=transform_type,
                evidence_refs=evidence_refs,
                deterministic=True,
                confidence=1.0,
            ))
            return target

        expression.transform(_transform, copy=False)

    def _rewrite_columns(self, expression, knowledge_base, alias_map: Dict[str, str], route_plan: dict, overrides: dict, rationalizations, gaps):
        def _transform(node):
            if not isinstance(node, exp.Column):
                return node
            source_table, qualifier_style = _resolve_source_table(node, alias_map)
            if not source_table:
                return node

            entry = _lookup_route_entry(route_plan, source_table, node.table)
            primary_mapping = entry.get("primary") if entry else knowledge_base.lookup_table_mapping(source_table)
            override_key = f"{source_table.split('.')[-1].upper()}.{node.name.upper()}"
            alias_override_key = f"{str(node.table or '').upper()}.{node.name.upper()}" if node.table else ""
            override_value = overrides.get(override_key) or (alias_override_key and overrides.get(alias_override_key)) or overrides.get(node.name.upper())
            override_transform = "developer_override"
            override_evidence = [f"override:{alias_override_key or override_key}"]
            unsupported_rule = None if override_value else knowledge_base.lookup_unsupported_rule(source_table, node.name)
            if unsupported_rule and unsupported_rule.compile_expression:
                override_value = unsupported_rule.compile_expression
                if _is_ordering_context(node) and str(override_value).strip().upper() == "NULL":
                    override_value = "CASE WHEN TRUE THEN NULL END"
                    override_transform = "unsupported_field_sort_placeholder"
                    override_evidence = [
                        f"unsupported_field_rule:{unsupported_rule.rule_name or override_key}",
                        "order_by_non_literal_placeholder",
                    ]
                else:
                    if getattr(unsupported_rule, "source_type", "workbook") == "workbook":
                        override_transform = "workbook_unsupported_field_rule"
                        override_evidence = [f"unsupported_field_rule:{unsupported_rule.rule_name or override_key}"]
                    else:
                        override_transform = "promoted_unsupported_field_rule"
                        override_evidence = [f"promoted_rule:{unsupported_rule.rule_name or override_key}"]
            derived_rule = None if override_value else knowledge_base.lookup_derived_rule(source_table, node.name)
            if derived_rule and derived_rule.expression_sql:
                override_value = derived_rule.expression_sql
                if getattr(derived_rule, "source_type", "workbook") == "workbook":
                    override_transform = "workbook_derived_rule"
                    override_evidence = [f"derived_rule:{derived_rule.rule_name or override_key}"]
                else:
                    override_transform = "promoted_rule_override"
                    override_evidence = [f"promoted_rule:{derived_rule.rule_name or override_key}"]
            mapping = knowledge_base.lookup_column_mapping(source_table, node.name)
            mapping = self._specialize_column_mapping(source_table, node.name, mapping, primary_mapping)
            if override_value:
                target_ref = _parse_target_column_ref(override_value, primary_mapping)
                if target_ref and entry and not _can_bind_target_ref(route_plan, entry, target_ref["table"], primary_mapping):
                    gaps.append(GapItem(
                        source_span=node.sql(),
                        category="reviewed_unbound_override",
                        severity="high",
                        blocking=True,
                        missing_evidence=(
                            f"Reviewed override {override_value} points to {target_ref['table']}.{target_ref['column']} "
                            "but the compiler cannot bind that target into the current query with the active route and published join/entity rules."
                        ),
                        candidate_targets=[override_value],
                        recommended_action="Publish a join-path or entity rule, or keep the source column on the routed target until binding is governed.",
                        confidence=0.92,
                    ))
                    fallback_mapping = primary_mapping if primary_mapping else mapping
                    return _column_with_qualifier(node, node.name, qualifier_style, fallback_mapping)
                override_expression = _render_override_value(node, override_value, qualifier_style, primary_mapping, route_plan=route_plan, entry=entry, knowledge_base=knowledge_base)
                rationalizations.append(RationalizationEntry(
                    source_clause=node.sql(),
                    target_clause=str(override_value),
                    transform_type=override_transform,
                    evidence_refs=override_evidence,
                    deterministic=True,
                    confidence=1.0,
                    reviewer_disposition="accepted",
                ))
                return override_expression

            if not mapping:
                if primary_mapping:
                    return _column_with_qualifier(node, node.name, qualifier_style, primary_mapping)
                return node

            if _is_split_or_unavailable(mapping):
                split_expression = _build_split_reconstruction_expression(
                    node,
                    mapping,
                    qualifier_style,
                    primary_mapping,
                    route_plan,
                    entry,
                    knowledge_base,
                )
                if split_expression is not None:
                    rationalizations.append(RationalizationEntry(
                        source_clause=node.sql(),
                        target_clause=split_expression.sql(),
                        transform_type="split_column_reconstruction",
                        evidence_refs=[f"column_mapping:{mapping.ddm_table}.{mapping.ddm_column}"],
                        deterministic=True,
                        confidence=0.9,
                    ))
                    return split_expression
                gaps.append(GapItem(
                    source_span=node.sql(),
                    category="split_or_missing_column_mapping",
                    severity="high",
                    blocking=True,
                    missing_evidence=mapping.comments or f"{mapping.ddm_table}.{mapping.ddm_column} maps to multiple or unavailable targets.",
                    candidate_targets=[part.strip() for part in mapping.usdh_column.splitlines() if part.strip()],
                    recommended_action="Review mapping comments and supply an override for the exact USDH expression.",
                    confidence=0.95,
                ))
                if primary_mapping:
                    return _column_with_qualifier(node, node.name, qualifier_style, primary_mapping)
                return node

            cross_table_mapping = bool(
                primary_mapping
                and primary_mapping.usdh_table
                and primary_mapping.usdh_table.upper() != mapping.usdh_table.upper()
            )
            if cross_table_mapping:
                equivalent_targets = knowledge_base.equivalent_target_tables(mapping.usdh_table, exclude_ddm_table=source_table.split(".")[-1])
                if primary_mapping.usdh_table.upper() in {item.upper() for item in equivalent_targets}:
                    primary_alias = entry.get("preferred_target_ref") if entry else None
                    if primary_alias:
                        rationalizations.append(RationalizationEntry(
                            source_clause=node.sql(),
                            target_clause=f"{primary_alias}.{mapping.usdh_column}",
                            transform_type="target_entity_equivalence_binding",
                            evidence_refs=[f"target_entity:{mapping.usdh_table}", f"column_mapping:{mapping.ddm_table}.{mapping.ddm_column}"],
                            deterministic=True,
                            confidence=0.92,
                        ))
                        return exp.column(mapping.usdh_column, table=primary_alias)
                target_alias = _target_alias_for_mapping(route_plan, entry, mapping.usdh_table)
                if target_alias:
                    join_path = knowledge_base.lookup_join_path(primary_mapping.usdh_table, mapping.usdh_table) if primary_mapping else None
                    rationalizations.append(RationalizationEntry(
                        source_clause=node.sql(),
                        target_clause=f"{target_alias}.{mapping.usdh_column}",
                        transform_type="join_path_registry_binding" if join_path else "cross_table_alias_rewrite",
                        evidence_refs=([f"join_path:{join_path.path_id}"] if join_path else []) + [f"column_mapping:{mapping.ddm_table}.{mapping.ddm_column}"],
                        deterministic=True,
                        confidence=0.92 if join_path else 0.9,
                    ))
                    return exp.column(mapping.usdh_column, table=target_alias)
                join_path = knowledge_base.lookup_join_path(primary_mapping.usdh_table, mapping.usdh_table) if primary_mapping else None
                gaps.append(GapItem(
                    source_span=node.sql(),
                    category="cross_table_column_mapping",
                    severity="high",
                    blocking=True,
                    missing_evidence=(
                        f"{mapping.ddm_table}.{mapping.ddm_column} maps to {mapping.usdh_table}.{mapping.usdh_column} "
                        f"but the source table is currently routed to {primary_mapping.usdh_table}."
                    ),
                    candidate_targets=[f"{mapping.usdh_table}.{mapping.usdh_column}"],
                    recommended_action=(
                        f"Review whether this query needs an additional USDH join via {join_path.path_id}."
                        if join_path else
                        "Review whether this query needs an additional USDH join, a target-entity rule, or a table-routing override."
                    ),
                    confidence=0.9,
                ))

            rationalizations.append(RationalizationEntry(
                source_clause=node.sql(),
                target_clause=mapping.usdh_column,
                transform_type="column_mapping",
                evidence_refs=[f"column_mapping:{mapping.ddm_table}.{mapping.ddm_column}"],
                deterministic=True,
                confidence=0.95,
            ))
            effective_mapping = primary_mapping if cross_table_mapping and primary_mapping else mapping
            return _column_with_qualifier(node, mapping.usdh_column, qualifier_style, effective_mapping)

        expression.transform(_transform, copy=False)

    def _specialize_column_mapping(self, source_table: str, column_name: str, mapping: Optional[ColumnMapping], primary_mapping: Optional[TableMapping]) -> Optional[ColumnMapping]:
        return mapping

    def _bridge_join_request(self, node: exp.Column, alias_map: Dict[str, str], knowledge_base, route_plan: dict, overrides: dict) -> Optional[dict]:
        source_table, _ = _resolve_source_table(node, alias_map)
        if not source_table:
            return None
        entry = _lookup_route_entry(route_plan, source_table, node.table)
        if not entry:
            return None
        primary_mapping = entry.get("primary")
        target_ref = _resolve_target_ref_for_column(source_table, node.name, primary_mapping, knowledge_base, overrides)
        if not target_ref or not target_ref.get("table") or not target_ref.get("column"):
            return None
        return {
            "scope_name": entry["scope_name"],
            "entry": entry,
            "target_schema": target_ref["schema"] or (primary_mapping.usdh_schema if primary_mapping else "ANALYTICS_DENTAL_DDZ"),
            "target_table": target_ref["table"],
            "target_column": target_ref["column"],
            "evidence_refs": target_ref["evidence_refs"],
        }

    def _suppress_resolved_lookup_key_gaps(self, gaps: List[GapItem], rationalizations: List[RationalizationEntry]) -> List[GapItem]:
        resolved_refs = set()
        for item in rationalizations:
            if item.transform_type not in {
                "lookup_key_join_rewrite",
                "composite_key_join_rewrite",
                "split_key_join_rule_rewrite",
            }:
                continue
            for evidence_ref in item.evidence_refs:
                if evidence_ref.startswith("column_mapping:"):
                    resolved_refs.add(evidence_ref.split(":", 1)[1].upper())
        filtered = []
        for gap in gaps:
            if gap.category in {"split_or_missing_column_mapping", "cross_table_column_mapping"} and any(_gap_source_matches_ref(gap.source_span, ref) for ref in resolved_refs):
                continue
            filtered.append(gap)
        return filtered

    def _rewrite_known_join_predicates(self, expression, knowledge_base, route_plan: dict, rationalizations: List[RationalizationEntry]):
        def _transform(node):
            if not isinstance(node, exp.EQ):
                return node
            if not isinstance(node.this, exp.Column) or not isinstance(node.expression, exp.Column):
                return node

            left_entry = _lookup_route_entry(route_plan, None, node.this.table)
            right_entry = _lookup_route_entry(route_plan, None, node.expression.table)
            left_mapping = _resolve_current_column_mapping(knowledge_base, left_entry["source_full_name"], node.this.name) if left_entry else None
            right_mapping = _resolve_current_column_mapping(knowledge_base, right_entry["source_full_name"], node.expression.name) if right_entry else None

            lookup_join = _build_lookup_key_join(
                knowledge_base,
                node.this.table,
                left_entry,
                left_mapping,
                node.expression.table,
                right_entry,
                right_mapping,
                route_plan,
            )
            if lookup_join is not None:
                rationalizations.append(RationalizationEntry(
                    source_clause=node.sql(),
                    target_clause="lookup-backed natural-key join",
                    transform_type="lookup_key_join_rewrite",
                    evidence_refs=lookup_join[1],
                    deterministic=True,
                    confidence=lookup_join[2],
                ))
                return lookup_join[0]

            composite_join = _build_composite_key_join(
                knowledge_base,
                node.this.table,
                left_entry,
                left_mapping,
                node.expression.table,
                right_entry,
                right_mapping,
            )
            if composite_join is not None:
                rationalizations.append(RationalizationEntry(
                    source_clause=node.sql(),
                    target_clause="composite natural-key join",
                    transform_type="composite_key_join_rewrite",
                    evidence_refs=composite_join[1],
                    deterministic=True,
                    confidence=0.92,
                ))
                return composite_join[0]

            if left_entry and right_entry:
                left_primary = left_entry.get("primary")
                right_primary = right_entry.get("primary")
                left_split = bool(left_mapping and _is_split_or_unavailable(left_mapping))
                right_split = bool(right_mapping and _is_split_or_unavailable(right_mapping))
                if left_primary and right_primary and (left_split or right_split):
                    join_rule = knowledge_base.get_join_rule(left_primary.usdh_table, right_primary.usdh_table)
                    join_expr = _render_join_rule_expression(
                        join_rule,
                        left_primary.usdh_table,
                        right_primary.usdh_table,
                        node.this.table,
                        node.expression.table,
                    )
                    if join_expr is not None and join_expr.sql() != node.sql():
                        rationalizations.append(RationalizationEntry(
                            source_clause=node.sql(),
                            target_clause=join_expr.sql(),
                            transform_type="split_key_join_rule_rewrite",
                            evidence_refs=[f"join_rule:{join_rule.table1}-{join_rule.table2}"],
                            deterministic=True,
                            confidence=0.93,
                        ))
                        return join_expr

            if left_entry and right_entry and left_mapping and right_mapping and left_mapping.ddm_column == right_mapping.ddm_column:
                left_primary = left_entry.get("primary")
                right_primary = right_entry.get("primary")
                if left_primary and right_primary:
                    join_rule = knowledge_base.get_join_rule(left_primary.usdh_table, right_primary.usdh_table)
                    join_expr = _render_join_rule_expression(
                        join_rule,
                        left_primary.usdh_table,
                        right_primary.usdh_table,
                        node.this.table,
                        node.expression.table,
                    )
                    if join_expr is not None and join_expr.sql() != node.sql():
                        rationalizations.append(RationalizationEntry(
                            source_clause=node.sql(),
                            target_clause=join_expr.sql(),
                            transform_type="join_rule_rewrite",
                            evidence_refs=[f"join_rule:{join_rule.table1}-{join_rule.table2}"],
                            deterministic=True,
                            confidence=0.95,
                        ))
                        return join_expr

            return node

        expression.transform(_transform, copy=False)

    def _rewrite_enums(self, expression, knowledge_base, alias_map: Dict[str, str], route_plan: dict, rationalizations: List[RationalizationEntry]):
        def _transform(node):
            if isinstance(node, exp.In):
                enum_column = _extract_enum_column(node.this)
                if not enum_column:
                    return node
                source_table, _ = _resolve_source_table(enum_column, alias_map)
                if not source_table:
                    return node
                route_entry = _lookup_route_entry(route_plan, source_table, enum_column.table)
                enum_source_table = route_entry["source_full_name"] if route_entry else source_table
                new_expressions = []
                changed = False
                for item in node.expressions:
                    if isinstance(item, exp.Literal):
                        translated = _resolve_enum_literal(knowledge_base, enum_source_table, enum_column.name, item.this)
                        if translated and translated != item.this:
                            new_expressions.append(exp.Literal.string(translated))
                            rationalizations.append(RationalizationEntry(
                                source_clause=item.sql(),
                                target_clause=f"'{translated}'",
                                transform_type="enum_mapping",
                                evidence_refs=[f"enum_mapping:{enum_column.name}"],
                                deterministic=True,
                                confidence=0.95,
                            ))
                            changed = True
                            continue
                    new_expressions.append(item)
                if changed:
                    node.set("expressions", new_expressions)
                return node
            if isinstance(node, (exp.EQ, exp.NEQ)):
                enum_column = None
                literal_node = None
                literal_side = "right"
                if isinstance(node.expression, exp.Literal):
                    enum_column = _extract_enum_column(node.this)
                    literal_node = node.expression
                elif isinstance(node.this, exp.Literal):
                    enum_column = _extract_enum_column(node.expression)
                    literal_node = node.this
                    literal_side = "left"
                if not enum_column or literal_node is None:
                    return node
                source_table, _ = _resolve_source_table(enum_column, alias_map)
                if not source_table:
                    return node
                route_entry = _lookup_route_entry(route_plan, source_table, enum_column.table)
                enum_source_table = route_entry["source_full_name"] if route_entry else source_table
                translated = _resolve_enum_literal(knowledge_base, enum_source_table, enum_column.name, literal_node.this)
                if translated and translated != literal_node.this:
                    rationalizations.append(RationalizationEntry(
                        source_clause=literal_node.sql(),
                        target_clause=f"'{translated}'",
                        transform_type="enum_mapping",
                        evidence_refs=[f"enum_mapping:{enum_column.name}"],
                        deterministic=True,
                        confidence=0.95,
                    ))
                    if literal_side == "right":
                        node.set("expression", exp.Literal.string(translated))
                    else:
                        node.set("this", exp.Literal.string(translated))
                return node
            return node

        expression.transform(_transform, copy=False)

    def _rewrite_cur_rec(self, expression, alias_map, knowledge_base, rationalizations, gaps):
        cur_rec_rule = knowledge_base.lookup_pattern_rule("CUR_REC_IND = 'Y'")

        def _transform(node):
            if not isinstance(node, (exp.EQ, exp.NEQ)):
                return node
            if not isinstance(node.this, exp.Column) or node.this.name.upper() != "CUR_REC_IND":
                return node
            if not isinstance(node.expression, exp.Literal):
                return node
            literal = node.expression.this.strip("'").upper()
            if isinstance(node, exp.EQ) and literal == "Y":
                if not cur_rec_rule:
                    gaps.append(GapItem(
                        source_span=node.sql(),
                        category="missing_pattern_rule",
                        severity="high",
                        blocking=True,
                        missing_evidence="Workbook does not declare a CUR_REC_IND current-table routing rule.",
                        candidate_targets=[],
                        recommended_action="Add or correct the CUR_REC_IND pattern rule in the knowledge base.",
                        confidence=0.95,
                    ))
                    return node
                rationalizations.append(RationalizationEntry(
                    source_clause=node.sql(),
                    target_clause="TRUE",
                    transform_type="cur_rec_current_table_elision",
                    evidence_refs=[f"pattern_rule:{cur_rec_rule.name}", "history_rule:CUR_REC_IND"],
                    deterministic=True,
                    confidence=0.9,
                ))
                return exp.true()
            gaps.append(GapItem(
                source_span=node.sql(),
                category="history_routing",
                severity="high",
                blocking=True,
                missing_evidence="Non-current CUR_REC_IND predicate requires explicit history-table routing.",
                candidate_targets=[],
                recommended_action="Review history routing and provide a point-in-time rewrite if needed.",
                confidence=0.95,
            ))
            return node

        expression.transform(_transform, copy=False)

    def _post_process_sql(self, sql_text: str) -> str:
        sql = self.dialect_pack.normalize_for_translation(sql_text)
        sql = re.sub(r"\bPARAM_([A-Za-z0-9_]+)\b", lambda m: "${" + m.group(1).lower() + "}", sql)
        sql = re.sub(r"\n{3,}", "\n\n", sql)
        return sql.strip() + "\n"

    def _pattern_gaps(self, dossier, knowledge_base, rationalizations: List[RationalizationEntry]) -> List[GapItem]:
        gaps = []
        history_rewritten = any(entry.transform_type == "history_row_number_rewrite" for entry in rationalizations)
        composite_rewritten = any(entry.transform_type == "composite_key_join_rewrite" for entry in rationalizations)
        provider_composite_rewritten = any(
            entry.transform_type in {"lookup_key_join_rewrite", "composite_key_join_rewrite", "split_key_join_rule_rewrite"}
            for entry in rationalizations
        )
        cur_rec_rewritten = any(entry.transform_type == "cur_rec_current_table_elision" for entry in rationalizations)
        for pattern in dossier.detected_patterns:
            if pattern.code == "history_max_key_id":
                if history_rewritten:
                    continue
                rule = knowledge_base.lookup_pattern_rule("MAX(CLM_INFO_KEY_ID)")
                category = pattern.code if rule else "missing_pattern_rule"
                message = "Deterministic rewrite requires either richer rules or LLM-assisted fragment rewrite." if rule else "Workbook does not declare a MAX(CLM_INFO_KEY_ID) pattern rule."
                action = "Review the generated SQL fragment and accept or override the proposed rewrite." if rule else "Add or correct the MAX(CLM_INFO_KEY_ID) pattern rule in the knowledge base."
                gaps.append(GapItem(source_span=pattern.evidence, category=category, severity=pattern.severity, blocking=True, missing_evidence=message, recommended_action=action, confidence=0.9))
                continue
            if pattern.code == "history_min_key_id":
                if history_rewritten:
                    continue
                rule = knowledge_base.lookup_pattern_rule("MIN(CLM_INFO_KEY_ID)")
                category = pattern.code if rule else "missing_pattern_rule"
                message = "Deterministic rewrite requires either richer rules or LLM-assisted fragment rewrite." if rule else "Workbook does not declare a MIN(CLM_INFO_KEY_ID) pattern rule."
                action = "Review the generated SQL fragment and accept or override the proposed rewrite." if rule else "Add or correct the MIN(CLM_INFO_KEY_ID) pattern rule in the knowledge base."
                gaps.append(GapItem(source_span=pattern.evidence, category=category, severity=pattern.severity, blocking=True, missing_evidence=message, recommended_action=action, confidence=0.9))
                continue
            if pattern.code == "cur_rec_indicator" and not cur_rec_rewritten and not knowledge_base.lookup_pattern_rule("CUR_REC_IND = 'Y'"):
                gaps.append(GapItem(
                    source_span=pattern.evidence,
                    category="missing_pattern_rule",
                    severity=pattern.severity,
                    blocking=True,
                    missing_evidence="Workbook does not declare a CUR_REC_IND current-table routing rule.",
                    recommended_action="Add or correct the CUR_REC_IND pattern rule in the knowledge base.",
                    confidence=0.9,
                ))
                continue
            if pattern.code == "provider_composite_key" and (provider_composite_rewritten or composite_rewritten):
                continue
            if pattern.code == "provider_composite_key":
                gaps.append(GapItem(
                    source_span=pattern.evidence,
                    category=pattern.code,
                    severity=pattern.severity,
                    blocking=True,
                    missing_evidence="Deterministic rewrite requires either richer rules or LLM-assisted fragment rewrite.",
                    recommended_action="Review the generated SQL fragment and accept or override the proposed rewrite.",
                    confidence=0.9,
                ))
        return gaps

    def _coverage_gaps(self, dossier) -> List[GapItem]:
        gaps = []
        for unmapped in dossier.coverage.get("unmapped_columns", []):
            gaps.append(GapItem(
                source_span=unmapped,
                category="unmapped_column",
                severity="medium",
                blocking=False,
                missing_evidence="No exact USDH column mapping found in the current workbook.",
                recommended_action="Add an override or extend the workbook mapping for this column.",
                confidence=0.75,
            ))
        return gaps

    def _dedupe_gaps(self, gaps: List[GapItem]) -> List[GapItem]:
        deduped = []
        seen = set()
        for gap in gaps:
            key = (gap.source_span, gap.category, gap.severity, gap.blocking)
            if key in seen:
                continue
            seen.add(key)
            deduped.append(gap)
        return deduped

    def _llm_rewrite(self, converted_sql: str, dossier, knowledge_base, prompt_template, overrides: dict, gaps: List[GapItem]) -> Optional[dict]:
        context = knowledge_base.build_context_bundle(
            query_tables=sorted({table.full_name for table in dossier.physical_tables if table.is_physical}),
            pattern_codes=[pattern.code for pattern in dossier.detected_patterns],
            overrides=overrides,
        )
        system_prompt = (
            "You are a bounded SQL rewrite agent. You only resolve explicitly flagged DB2-to-Databricks migration "
            "ambiguities using supplied evidence. If evidence is insufficient, keep the SQL stable and emit gap items."
        )
        user_prompt = {
            "prompt_family": to_dict(prompt_template),
            "query_patterns": [to_dict(pattern) for pattern in dossier.detected_patterns],
            "current_sql": converted_sql,
            "context": context,
            "existing_gaps": [to_dict(gap) for gap in gaps],
            "output_contract": {
                "converted_sql": "string",
                "gap_items": "array",
                "rationalization_notes": "array",
                "verdict": "approve|needs_rewrite|gap_missing|unsafe_guess",
            },
        }
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                temperature=self.temperature,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": json.dumps(user_prompt)},
                ],
                response_format={"type": "json_object"},
            )
            content = response.choices[0].message.content or "{}"
            payload = json.loads(content)
            payload["usage"] = {
                "prompt_tokens": getattr(response.usage, "prompt_tokens", 0) or 0,
                "completion_tokens": getattr(response.usage, "completion_tokens", 0) or 0,
                "total_tokens": getattr(response.usage, "total_tokens", 0) or 0,
            }
            payload["raw_response"] = content
            return payload
        except Exception:
            return None

    def _build_accuracy_report(self, dossier, knowledge_base, rationalizations, gaps, quality):
        table_total = len({table.full_name for table in dossier.physical_tables if table.is_physical})
        table_converted = sum(1 for table in {table.full_name for table in dossier.physical_tables if table.is_physical} if knowledge_base.lookup_table_mapping(table))
        business_column_total = dossier.coverage.get("total", 0)
        business_column_converted = dossier.coverage.get("mapped", 0)
        enum_total = len([pattern for pattern in dossier.detected_patterns if pattern.code == "enum_filter"])
        enum_converted = len([entry for entry in rationalizations if entry.transform_type == "enum_mapping"])
        pattern_total = len(dossier.detected_patterns)
        pattern_converted = max(pattern_total - len([gap for gap in gaps if gap.blocking]), 0)
        categories = {
            "Tables": {"total": table_total, "converted": table_converted},
            "Columns": {"total": business_column_total, "converted": business_column_converted},
            "Enumerations": {"total": enum_total, "converted": enum_converted if enum_total else 0},
            "Patterns": {"total": pattern_total, "converted": pattern_converted},
            "Rationalization": {"total": max(len(rationalizations), 1), "converted": len(rationalizations)},
        }
        return {
            "overall": quality.total_score,
            "review_ready": quality.review_ready,
            "categories": categories,
            "weights": {
                "schema_table_column": 30,
                "business_rules": 25,
                "synthetic_execution": 20,
                "gap_recall": 15,
                "rationalization": 10,
            },
        }


def _table_identifier(table_expr: exp.Table) -> str:
    return f"{table_expr.db}.{table_expr.name}" if table_expr.db else table_expr.name


def _source_key(scope_name: str, alias: Optional[str], full_name: str) -> str:
    return f"{scope_name.upper()}|{(alias or full_name).upper()}|{full_name.upper()}"


def _build_table_mapping(entry: dict, schema_name: str, table_name: str, reason: str) -> TableMapping:
    base_mapping = entry.get("base_mapping")
    full_name = entry["source_full_name"]
    parts = full_name.split(".")
    ddm_schema = base_mapping.ddm_schema if base_mapping else (parts[0] if len(parts) > 1 else "F0518DBA")
    ddm_table = base_mapping.ddm_table if base_mapping else parts[-1]
    return TableMapping(
        ddm_schema=ddm_schema,
        ddm_table=ddm_table,
        usdh_schema=schema_name,
        usdh_table=table_name,
        comments=reason,
        source_sheet=getattr(base_mapping, "source_sheet", ""),
    )


def _preferred_target_reference(entry: dict, mapping: TableMapping) -> str:
    alias_name = (entry.get("source_alias") or "").strip()
    source_table_name = (entry.get("source_table_name") or "").strip().upper()
    if alias_name and alias_name.upper() != source_table_name:
        return alias_name
    return mapping.usdh_table


def _normalize_route_overrides(overrides: dict) -> Dict[str, str]:
    route_overrides = {}
    for key, value in (overrides or {}).items():
        if not isinstance(key, str) or not isinstance(value, str):
            continue
        normalized_key = key.strip()
        if not normalized_key.lower().startswith("route:"):
            continue
        source_ref = normalized_key.split(":", 1)[1].strip().upper()
        if source_ref:
            route_overrides[source_ref] = value.strip()
    return route_overrides


def _build_override_target_mapping(entry: dict, override_target: str) -> Optional[TableMapping]:
    parts = [part for part in str(override_target).split(".") if part]
    if len(parts) < 2:
        return None
    schema_name = parts[-2] if len(parts) == 2 else parts[-3]
    table_name = parts[-1] if len(parts) == 2 else parts[-2]
    if len(parts) >= 3:
        schema_name = parts[-3]
        table_name = parts[-2] if len(parts) == 3 else parts[-2]
    if len(parts) == 2:
        schema_name, table_name = parts
    return _build_table_mapping(entry, schema_name, table_name, "review_route_override")


def _parse_target_column_ref(raw_value: str, primary_mapping: Optional[TableMapping] = None) -> Optional[dict]:
    parsed = sqlglot.parse_one(str(raw_value).strip(), error_level="ignore")
    if isinstance(parsed, exp.Column):
        if parsed.table:
            return {
                "schema": getattr(parsed, "db", None),
                "table": parsed.table,
                "column": parsed.name,
            }
        if primary_mapping:
            return {
                "schema": primary_mapping.usdh_schema,
                "table": primary_mapping.usdh_table,
                "column": parsed.name,
            }
    parts = [part for part in str(raw_value).strip().split(".") if part]
    if len(parts) == 1 and primary_mapping:
        return {"schema": primary_mapping.usdh_schema, "table": primary_mapping.usdh_table, "column": parts[0]}
    if len(parts) == 2:
        return {"schema": None, "table": parts[0], "column": parts[1]}
    if len(parts) >= 3:
        return {"schema": parts[-3], "table": parts[-2], "column": parts[-1]}
    return None


def _resolve_target_ref_for_column(source_table: str, column_name: str, primary_mapping: Optional[TableMapping], knowledge_base, overrides: dict) -> Optional[dict]:
    override_key = f"{source_table.split('.')[-1].upper()}.{column_name.upper()}"
    override_value = overrides.get(override_key) or overrides.get(column_name.upper())
    if override_value:
        target_ref = _parse_target_column_ref(override_value, primary_mapping)
        if target_ref:
            target_ref["evidence_refs"] = [f"override:{override_key}"]
            return target_ref
    unsupported_rule = knowledge_base.lookup_unsupported_rule(source_table, column_name)
    if unsupported_rule and unsupported_rule.compile_expression:
        return None
    derived_rule = knowledge_base.lookup_derived_rule(source_table, column_name)
    if derived_rule and derived_rule.expression_sql:
        target_ref = _parse_target_column_ref(derived_rule.expression_sql, primary_mapping)
        if target_ref:
            target_ref["evidence_refs"] = [f"derived_rule:{derived_rule.rule_name or override_key}"]
            return target_ref
    mapping = knowledge_base.lookup_column_mapping(source_table, column_name)
    if not mapping or _is_split_or_unavailable(mapping):
        return None
    return {
        "schema": mapping.usdh_schema or (primary_mapping.usdh_schema if primary_mapping else "ANALYTICS_DENTAL_DDZ"),
        "table": mapping.usdh_table,
        "column": mapping.usdh_column,
        "evidence_refs": [f"column_mapping:{mapping.ddm_table}.{mapping.ddm_column}"],
    }


def _render_override_value(node: exp.Column, override_value: str, qualifier_style: str, mapping=None, route_plan=None, entry=None, knowledge_base=None):
    override_value = str(override_value).strip()
    if not override_value:
        return _column_with_qualifier(node, node.name, qualifier_style, mapping)
    parsed = sqlglot.parse_one(override_value, error_level="ignore")
    if parsed is not None and not isinstance(parsed, exp.Column):
        return parsed
    target_ref = _parse_target_column_ref(override_value, mapping)
    if target_ref:
        target_table = target_ref["table"]
        target_column = target_ref["column"]
        target_db = target_ref.get("schema")
        if not target_table:
            return _column_with_qualifier(node, target_column, qualifier_style, mapping)
        candidate_tables = [target_table]
        if knowledge_base is not None:
            source_ddm_table = entry.get("source_full_name", "").split(".")[-1] if entry else ""
            for equivalent in knowledge_base.equivalent_target_tables(target_table, exclude_ddm_table=source_ddm_table):
                if equivalent not in candidate_tables:
                    candidate_tables.append(equivalent)
        if route_plan and entry:
            for candidate in candidate_tables:
                alias = _binding_alias_for_target(route_plan, entry, candidate)
                if alias:
                    return exp.column(target_column, table=alias)
        if mapping is not None and any(mapping.usdh_table.upper() == candidate.upper() for candidate in candidate_tables):
            return _column_with_qualifier(node, target_column, qualifier_style, mapping)
        if target_db:
            return exp.column(target_column, table=target_table, db=target_db)
        return exp.column(target_column, table=target_table)
    parts = [part for part in override_value.split(".") if part]
    if len(parts) == 1:
        return _column_with_qualifier(node, parts[0], qualifier_style, mapping)
    if len(parts) == 2:
        return exp.column(parts[1], table=parts[0])
    return exp.column(parts[-1], table=parts[-2], db=parts[-3])


def _lookup_route_entry(route_plan: dict, source_table: Optional[str], alias_name: Optional[str]):
    if alias_name:
        match = route_plan["by_lookup"].get(f"ALIAS|{alias_name.upper()}")
        if match:
            return match
        match = route_plan["by_lookup"].get(f"TARGET|{alias_name.upper()}")
        if match:
            return match
    if source_table:
        match = route_plan["by_lookup"].get(f"FULL|{source_table.upper()}")
        if match:
            return match
    return None


def _target_alias_for_mapping(route_plan: dict, entry: Optional[dict], target_table: str) -> Optional[str]:
    if not entry:
        return None
    primary = entry.get("primary")
    if primary and primary.usdh_table.upper() == target_table.upper():
        return entry.get("preferred_target_ref") or entry.get("source_alias")
    return route_plan["scope_target_aliases"].get(entry["scope_name"].upper(), {}).get(target_table.upper())


def _binding_alias_for_target(route_plan: dict, entry: Optional[dict], target_table: str) -> Optional[str]:
    return _target_alias_for_mapping(route_plan, entry, target_table) or _unique_target_alias(route_plan, target_table)


def _can_bind_target_ref(route_plan: dict, entry: Optional[dict], target_table: str, primary_mapping: Optional[TableMapping]) -> bool:
    if not target_table:
        return True
    if primary_mapping and primary_mapping.usdh_table.upper() == target_table.upper():
        return True
    return bool(_binding_alias_for_target(route_plan, entry, target_table))


def _unique_target_alias(route_plan: dict, target_table: str) -> Optional[str]:
    aliases = set()
    for scope_aliases in route_plan.get("scope_target_aliases", {}).values():
        alias = scope_aliases.get(target_table.upper())
        if alias:
            aliases.add(alias)
    if len(aliases) == 1:
        return next(iter(aliases))
    return None


def _is_join_like_equality(node: exp.EQ) -> bool:
    parent = node.parent
    while parent is not None:
        if isinstance(parent, (exp.Case, exp.When, exp.If, exp.Func)):
            return False
        if isinstance(parent, (exp.Where, exp.Join)):
            return True
        parent = parent.parent
    return False


def _looks_like_join_key(column_name: str) -> bool:
    normalized = str(column_name or "").upper()
    return any(token in normalized for token in ["KEY", "ID", "NUM", "SEQ"])


def _index_scope_selects(expression) -> Dict[str, exp.Select]:
    scope_selects: Dict[str, exp.Select] = {}
    root_select = expression if isinstance(expression, exp.Select) else next(expression.find_all(exp.Select), None)
    if isinstance(root_select, exp.Select):
        scope_selects["ROOT"] = root_select
    for cte in expression.find_all(exp.CTE):
        alias_name = getattr(cte, "alias_or_name", None) or (cte.alias if hasattr(cte, "alias") else None)
        select_node = cte.this if isinstance(cte.this, exp.Select) else next(cte.find_all(exp.Select), None)
        if alias_name and isinstance(select_node, exp.Select):
            scope_selects[str(alias_name).upper()] = select_node
    return scope_selects


def _allocate_join_alias(select_node: exp.Select, target_table: str) -> str:
    used_aliases = set()
    from_expr = select_node.args.get("from")
    if isinstance(from_expr, exp.From) and isinstance(from_expr.this, exp.Table):
        used_aliases.add((from_expr.this.alias_or_name or from_expr.this.name).upper())
    for join in select_node.args.get("joins") or []:
        if isinstance(join.this, exp.Table):
            used_aliases.add((join.this.alias_or_name or join.this.name).upper())
    base_alias = target_table.upper()
    if base_alias not in used_aliases:
        return base_alias
    index = 2
    while f"{base_alias}_{index}" in used_aliases:
        index += 1
    return f"{base_alias}_{index}"


def _build_left_join_node(schema_name: str, target_table: str, join_alias: str, join_expression: exp.Expression) -> exp.Join:
    join_select = sqlglot.parse_one(
        f"SELECT 1 FROM SRC LEFT JOIN {schema_name}.{target_table} AS {join_alias} ON {join_expression.sql()}",
        error_level="ignore",
    )
    return join_select.args["joins"][0]


def _resolve_source_table(column: exp.Column, alias_map: Dict[str, str]) -> Tuple[Optional[str], str]:
    if getattr(column, "db", None) and column.table:
        return f"{column.db}.{column.table}", "fully_qualified"
    if column.table:
        lookup = alias_map.get(column.table.upper())
        if lookup:
            qualifier_style = "alias" if column.table.upper() != lookup.split(".")[-1].upper() else "table"
            return lookup, qualifier_style
        return None, "alias"
    return None, "unqualified"


def _column_with_qualifier(node: exp.Column, new_column: str, qualifier_style: str, mapping=None):
    if qualifier_style == "fully_qualified" and mapping is not None:
        return exp.column(new_column, table=mapping.usdh_table, db=mapping.usdh_schema)
    if qualifier_style == "alias" and node.table:
        return exp.column(new_column, table=node.table)
    if qualifier_style == "table" and mapping is not None:
        return exp.column(new_column, table=mapping.usdh_table, db=mapping.usdh_schema)
    return exp.column(new_column)


def _override_mapping(mapping: ColumnMapping, usdh_table: Optional[str] = None, usdh_column: Optional[str] = None) -> ColumnMapping:
    return ColumnMapping(
        ddm_schema=mapping.ddm_schema,
        ddm_table=mapping.ddm_table,
        ddm_column=mapping.ddm_column,
        usdh_schema=mapping.usdh_schema,
        usdh_table=usdh_table or mapping.usdh_table,
        usdh_column=usdh_column or mapping.usdh_column,
        comments=mapping.comments,
        reviewed=mapping.reviewed,
        one_to_one=mapping.one_to_one,
        source_sheet=mapping.source_sheet,
    )


def _is_not_available(value: str) -> bool:
    return (value or "").strip().lower().startswith("not available")


def _is_split_or_unavailable(mapping: ColumnMapping) -> bool:
    return "\n" in (mapping.usdh_column or "") or _is_not_available(mapping.usdh_column)


def _gap_source_matches_ref(source_span: str, ref: str) -> bool:
    normalized_source = str(source_span or "").strip().upper()
    normalized_ref = str(ref or "").strip().upper()
    if not normalized_source or not normalized_ref:
        return False
    if normalized_source == normalized_ref or normalized_source.endswith(normalized_ref):
        return True
    source_parts = [part for part in normalized_source.split(".") if part]
    ref_parts = [part for part in normalized_ref.split(".") if part]
    if source_parts and ref_parts and source_parts[-1] == ref_parts[-1]:
        return True
    return False


def _is_ordering_context(node: exp.Expression) -> bool:
    parent = getattr(node, "parent", None)
    while parent is not None:
        if isinstance(parent, exp.Ordered):
            return True
        parent = getattr(parent, "parent", None)
    return False


def _extract_enum_column(expression) -> Optional[exp.Column]:
    if isinstance(expression, exp.Column):
        return expression
    columns = list(expression.find_all(exp.Column)) if isinstance(expression, exp.Expression) else []
    return columns[0] if len(columns) == 1 else None


def _resolve_enum_literal(knowledge_base, source_table: str, current_column_name: str, literal_value: str) -> Optional[str]:
    translated = knowledge_base.get_enumeration(current_column_name, literal_value, source_table)
    if translated:
        return translated
    table_name = source_table.split(".")[-1].upper()
    target_name = current_column_name.upper()
    for (table_key, _), mapping in knowledge_base.column_mappings.items():
        if not table_key.endswith(f".{table_name}"):
            continue
        if "\n" in (mapping.usdh_column or ""):
            continue
        if mapping.usdh_column.upper() != target_name:
            continue
        translated = knowledge_base.get_enumeration(mapping.ddm_column, literal_value, source_table)
        if translated:
            return translated
    return None


def _resolve_current_column_mapping(knowledge_base, source_table: str, current_column_name: str) -> Optional[ColumnMapping]:
    mapping = knowledge_base.lookup_column_mapping(source_table, current_column_name)
    if mapping:
        return mapping
    table_name = source_table.split(".")[-1].upper()
    current_name = current_column_name.upper()
    for (table_key, _), candidate in knowledge_base.column_mappings.items():
        if not table_key.endswith(f".{table_name}"):
            continue
        if "\n" in (candidate.usdh_column or ""):
            continue
        if candidate.usdh_column.upper() == current_name:
            return candidate
    return None


def _build_split_reconstruction_expression(
    node: exp.Column,
    mapping: ColumnMapping,
    qualifier_style: str,
    primary_mapping: Optional[TableMapping],
    route_plan: dict,
    entry: Optional[dict],
    knowledge_base,
):
    split_rule = knowledge_base.lookup_split_rule(mapping.ddm_table, mapping.ddm_column) if knowledge_base is not None else None
    if split_rule:
        targets = [target.strip().upper() for target in split_rule.target_columns if target and not target.lower().startswith("not available")]
    else:
        targets = [target.strip().upper() for target in (mapping.usdh_column or "").splitlines() if target.strip() and not target.lower().startswith("not available")]
    if len(targets) < 2:
        return None
    if split_rule is None:
        comments = (mapping.comments or "").lower()
        if "character goes to" not in comments and "distributed into" not in comments:
            return None
    if split_rule and split_rule.reconstruction_sql:
        reconstructed = _render_reconstruction_sql(split_rule.reconstruction_sql, targets, node, qualifier_style, primary_mapping, route_plan, entry, mapping)
        if reconstructed is not None:
            return reconstructed
    if len(targets) < 2:
        return None
    rendered_parts = []
    effective_mapping = primary_mapping if primary_mapping and primary_mapping.usdh_table.upper() == (mapping.usdh_table or "").upper() else mapping
    for target in targets[:2]:
        rendered = _column_with_qualifier(node, target, qualifier_style, effective_mapping)
        if route_plan and entry:
            alias = _target_alias_for_mapping(route_plan, entry, mapping.usdh_table)
            if alias:
                rendered = exp.column(target, table=alias)
        rendered_parts.append(
            exp.Coalesce(this=rendered, expressions=[exp.Literal.string("")])
        )
    if len(rendered_parts) != 2:
        return None
    return exp.DPipe(this=rendered_parts[0], expression=rendered_parts[1])


def _render_reconstruction_sql(
    reconstruction_sql: str,
    targets: List[str],
    node: exp.Column,
    qualifier_style: str,
    primary_mapping: Optional[TableMapping],
    route_plan: dict,
    entry: Optional[dict],
    mapping: ColumnMapping,
):
    sql_text = str(reconstruction_sql or "").strip()
    if not sql_text:
        return None
    alias = _target_alias_for_mapping(route_plan, entry, mapping.usdh_table) if route_plan and entry else None
    for target in targets:
        qualified = f"{alias}.{target}" if alias else target
        sql_text = re.sub(rf"\b{re.escape(target)}\b", qualified, sql_text, flags=re.IGNORECASE)
    parsed = sqlglot.parse_one(f"SELECT {sql_text}", read="databricks", error_level="ignore")
    if parsed is None:
        return None
    select_expr = parsed.expressions[0] if getattr(parsed, "expressions", None) else None
    if isinstance(select_expr, exp.Alias):
        return select_expr.this
    if isinstance(select_expr, exp.Expression):
        return select_expr
    if len(targets) >= 2:
        rendered_parts = []
        effective_mapping = primary_mapping if primary_mapping and primary_mapping.usdh_table.upper() == (mapping.usdh_table or "").upper() else mapping
        for target in targets[:2]:
            rendered = _column_with_qualifier(node, target, qualifier_style, effective_mapping)
            if alias:
                rendered = exp.column(target, table=alias)
            rendered_parts.append(exp.Coalesce(this=rendered, expressions=[exp.Literal.string("")]))
        return exp.DPipe(this=rendered_parts[0], expression=rendered_parts[1])
    return None


def _serialize_route_resolutions(route_plan: dict) -> List[dict]:
    resolutions = []
    for entry in route_plan.get("by_source_key", {}).values():
        primary = entry.get("primary")
        if not primary:
            continue
        resolutions.append({
            "source_table": entry.get("source_full_name"),
            "scope_name": entry.get("scope_name"),
            "resolved_target": f"{primary.usdh_schema}.{primary.usdh_table}",
            "route_resolution": entry.get("route_resolution"),
            "required_targets": [
                f"{schema}.{table}"
                for schema, table in sorted(entry.get("required_targets", set()))
            ],
        })
    return sorted(resolutions, key=lambda item: (item.get("source_table", ""), item.get("scope_name", "")))


def _build_composite_key_join(knowledge_base, left_alias: str, left_entry: Optional[dict], left_mapping: Optional[ColumnMapping], right_alias: str, right_entry: Optional[dict], right_mapping: Optional[ColumnMapping]):
    candidates = [
        (left_alias, left_entry, left_mapping, right_alias, right_entry, right_mapping),
        (right_alias, right_entry, right_mapping, left_alias, left_entry, left_mapping),
    ]
    for structured_alias, structured_entry, structured_mapping, split_alias, split_entry, split_mapping in candidates:
        if not structured_alias or not split_alias or not structured_entry or not split_mapping:
            continue
        if not _is_split_or_unavailable(split_mapping):
            continue
        primary = structured_entry.get("primary")
        if not primary:
            continue
        key_definition = knowledge_base.table_keys.get(primary.usdh_table.upper())
        if not key_definition or len(key_definition.natural_keys) < 2:
            continue
        split_targets = [target.strip() for target in split_mapping.usdh_column.splitlines() if target.strip() and not target.lower().startswith("not available")]
        if len(split_targets) != len(key_definition.natural_keys):
            continue
        predicates = [
            exp.EQ(this=exp.column(natural_key, table=structured_alias), expression=exp.column(split_target, table=split_alias))
            for natural_key, split_target in zip(key_definition.natural_keys, split_targets)
        ]
        evidence_refs = [f"table_key:{primary.usdh_table}", f"column_mapping:{split_mapping.ddm_table}.{split_mapping.ddm_column}"]
        return _combine_with_and(predicates), evidence_refs
    return None


def _build_lookup_key_join(knowledge_base, left_alias: str, left_entry: Optional[dict], left_mapping: Optional[ColumnMapping], right_alias: str, right_entry: Optional[dict], right_mapping: Optional[ColumnMapping], route_plan: dict):
    candidates = [
        (left_alias, left_entry, left_mapping, right_alias, right_entry, right_mapping),
        (right_alias, right_entry, right_mapping, left_alias, left_entry, left_mapping),
    ]
    for split_alias, split_entry, split_mapping, lookup_alias, lookup_entry, _ in candidates:
        if not split_alias or not split_entry or not split_mapping or not lookup_entry:
            continue
        if not _is_split_or_unavailable(split_mapping):
            continue
        rule = knowledge_base.lookup_lookup_key_rule(split_entry["source_full_name"], split_mapping.ddm_column)
        if not rule or lookup_entry["source_table_name"].upper() != rule.lookup_table.upper():
            continue

        split_target_table = (rule.target_table or split_mapping.usdh_table or "").upper()
        if not split_target_table:
            continue
        split_binding_alias = _binding_alias_for_target(route_plan, split_entry, split_target_table)
        if not split_binding_alias:
            continue

        binding = knowledge_base.resolve_lookup_key_binding(
            lookup_entry["source_full_name"],
            rule,
            sorted(lookup_entry.get("referenced_columns", [])),
        )
        if not binding:
            continue

        lookup_target_table = binding["target_table"].upper()
        lookup_binding_alias = _binding_alias_for_target(route_plan, lookup_entry, lookup_target_table)
        if not lookup_binding_alias:
            continue

        lookup_target_columns = [str(column).upper() for column in binding.get("lookup_target_columns", []) if str(column).strip()]
        split_target_columns = [str(column).upper() for column in binding.get("split_target_columns", []) if str(column).strip()]
        if not lookup_target_columns or len(lookup_target_columns) != len(split_target_columns):
            continue

        predicates = [
            exp.EQ(
                this=exp.column(lookup_column, table=lookup_binding_alias),
                expression=exp.column(split_column, table=split_binding_alias),
            )
            for lookup_column, split_column in zip(lookup_target_columns, split_target_columns)
        ]
        evidence_refs = list(dict.fromkeys([
            f"lookup_key_rule:{rule.rule_name or f'{rule.ddm_table}.{rule.ddm_column}'}",
            f"column_mapping:{split_mapping.ddm_table}.{split_mapping.ddm_column}",
            f"column_mapping:{lookup_entry['source_table_name'].upper()}.{rule.lookup_key_column}",
            *binding.get("evidence_refs", []),
        ]))
        return _combine_with_and(predicates), evidence_refs, float(binding.get("confidence", rule.confidence or 0.86))
    return None


def _render_join_rule_expression(join_rule, left_table: str, right_table: str, left_alias: str, right_alias: str):
    if not join_rule or not left_alias or not right_alias:
        return None
    table1 = join_rule.table1.split(".")[-1].lower()
    table2 = join_rule.table2.split(".")[-1].lower()
    left_name = left_table.split(".")[-1].lower()
    right_name = right_table.split(".")[-1].lower()
    join_sql = join_rule.join_condition.replace("\r", " ").replace("\n", " ")
    if table1 == left_name and table2 == right_name:
        rendered = re.sub(r"\bT1\.", f"{left_alias}.", join_sql)
        rendered = re.sub(r"\bT2\.", f"{right_alias}.", rendered)
    elif table1 == right_name and table2 == left_name:
        rendered = re.sub(r"\bT1\.", f"{right_alias}.", join_sql)
        rendered = re.sub(r"\bT2\.", f"{left_alias}.", rendered)
    else:
        return None
    return sqlglot.parse_one(rendered, error_level="ignore")


def _render_join_path_expression(join_path, left_table: str, right_table: str, left_alias: str, right_alias: str):
    if not join_path or not left_alias or not right_alias:
        return None
    join_sql = str(join_path.join_condition_sql or "").replace("\r", " ").replace("\n", " ").strip()
    if not join_sql:
        return None
    rendered = join_sql
    replacements = {
        "T1.": f"{left_alias}.",
        "T2.": f"{right_alias}.",
        f"{left_table.split('.')[-1].upper()}.": f"{left_alias}.",
        f"{right_table.split('.')[-1].upper()}.": f"{right_alias}.",
    }
    for source, target in replacements.items():
        rendered = re.sub(rf"\b{re.escape(source)}", target, rendered, flags=re.IGNORECASE)
    parsed = sqlglot.parse_one(rendered, error_level="ignore")
    if parsed is not None:
        return parsed
    return None


def _render_shared_key_join_expression(predicates: List[Tuple[str, str]], left_alias: str, right_alias: str):
    if not predicates or not left_alias or not right_alias:
        return None
    clauses = [
        exp.EQ(
            this=exp.column(left_column, table=left_alias),
            expression=exp.column(right_column, table=right_alias),
        )
        for left_column, right_column in predicates
        if left_column and right_column
    ]
    if not clauses:
        return None
    return _combine_with_and(clauses)


def _join_strategy_for_targets(knowledge_base, left_table: str, right_table: str) -> Optional[dict]:
    join_rule = knowledge_base.get_join_rule(left_table, right_table)
    join_path = knowledge_base.lookup_join_path(left_table, right_table)
    if join_rule and join_path:
        return {
            "mode": "join_rule",
            "join_rule": join_rule,
            "join_path": join_path,
            "evidence_refs": [f"join_path:{join_path.path_id}", f"join_rule:{join_rule.table1}-{join_rule.table2}"],
            "confidence": 0.93,
        }
    if join_path and join_path.join_condition_sql:
        return {
            "mode": "join_path_sql",
            "join_path": join_path,
            "evidence_refs": [f"join_path:{join_path.path_id}"],
            "confidence": max(float(join_path.confidence or 0.0), 0.84),
        }
    inferred = knowledge_base.infer_shared_key_join(left_table, right_table)
    if inferred:
        return {
            "mode": "shared_key",
            "predicates": inferred["predicates"],
            "evidence_refs": inferred["evidence_refs"],
            "confidence": float(inferred.get("confidence", 0.8)),
        }
    return None


def _provider_fact_join(provider_alias: str, fact_alias: str):
    predicates = [
        exp.EQ(this=exp.column("key_rendering_address_phone_number", table=provider_alias), expression=exp.column("PRVD_TEL_NUM", table=fact_alias)),
        exp.EQ(this=exp.column("key_billing_address_region_code", table=provider_alias), expression=exp.column("PRVD_PHYS_RGN_CD", table=fact_alias)),
        exp.EQ(this=exp.column("key_partial_last_name", table=provider_alias), expression=exp.column("PRVD_PRTL_LST_NM", table=fact_alias)),
        exp.EQ(this=exp.column("key_initial_of_given_1_name", table=provider_alias), expression=exp.column("PRVD_INIT_OF_GV_1_NM", table=fact_alias)),
        exp.EQ(this=exp.column("key_concatenated_id_sequence_number", table=provider_alias), expression=exp.column("PRVD_CONCAT_ID_SEQ_NUM", table=fact_alias)),
    ]
    return _combine_with_and(predicates)


def _combine_with_and(predicates: List[exp.Expression]):
    current = predicates[0]
    for predicate in predicates[1:]:
        current = exp.and_(current, predicate)
    return current
