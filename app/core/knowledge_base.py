"""
Knowledge base loader for the DDM -> USDH workbook.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from collections import Counter, defaultdict
from typing import Dict, List, Optional, Tuple

import pandas as pd

from .contracts import (
    ColumnMapping,
    ConsistencyFinding,
    DerivedExpressionRule,
    EnumMapping,
    ExampleCase,
    HistoryRule,
    JoinRule,
    JoinPathRegistryEntry,
    KeyDefinition,
    LookupKeyRule,
    OverridePatch,
    PatternRule,
    RouteRule,
    SplitColumnRule,
    TableMapping,
    TargetEntityRegistryEntry,
    UnsupportedFieldRule,
    to_dict,
)


class KnowledgeBase:
    def __init__(self):
        self.table_mappings: Dict[str, TableMapping] = {}
        self.column_mappings: Dict[tuple, ColumnMapping] = {}
        self.enumerations: Dict[tuple, EnumMapping] = {}
        self.patterns: List[PatternRule] = []
        self.history_rules: Dict[str, HistoryRule] = {}
        self.table_keys: Dict[str, KeyDefinition] = {}
        self.table_joins: List[JoinRule] = []
        self.examples: List[ExampleCase] = []
        self.raw_sheets: Dict[str, pd.DataFrame] = {}
        self.source_path: Optional[str] = None
        self.version: str = ""
        self.loaded = False
        self.mapping_conflicts: Dict[Tuple[str, str], List[ColumnMapping]] = {}
        self.load_warnings: List[str] = []
        self.load_errors: List[str] = []
        self.workbook_route_rules: Dict[str, RouteRule] = {}
        self.workbook_derived_rules: Dict[str, DerivedExpressionRule] = {}
        self.workbook_lookup_rules: Dict[str, LookupKeyRule] = {}
        self.workbook_split_rules: Dict[str, SplitColumnRule] = {}
        self.workbook_unsupported_rules: Dict[str, UnsupportedFieldRule] = {}
        self.supplemental_route_rules: Dict[str, RouteRule] = {}
        self.supplemental_column_rules: Dict[str, DerivedExpressionRule] = {}
        self.supplemental_lookup_rules: Dict[str, LookupKeyRule] = {}
        self.supplemental_split_rules: Dict[str, SplitColumnRule] = {}
        self.supplemental_unsupported_rules: Dict[str, UnsupportedFieldRule] = {}
        self.supplemental_target_entities: Dict[str, TargetEntityRegistryEntry] = {}
        self.supplemental_join_paths: Dict[str, JoinPathRegistryEntry] = {}
        self.target_entity_registry: Dict[str, TargetEntityRegistryEntry] = {}
        self.target_entity_index: Dict[str, str] = {}
        self.join_path_registry: Dict[str, JoinPathRegistryEntry] = {}
        self.lookup_key_rules: Dict[str, LookupKeyRule] = {}
        self.split_column_rules: Dict[str, SplitColumnRule] = {}
        self.unsupported_field_rules: Dict[str, UnsupportedFieldRule] = {}
        self.consistency_findings: List[ConsistencyFinding] = []

    def load_from_excel(self, path: str, strict: bool = False):
        if not os.path.exists(path):
            raise FileNotFoundError(f"Knowledge base file not found: {path}")

        self.__init__()
        self.source_path = path
        self.version = self._hash_file(path)

        xl = pd.ExcelFile(path, engine="openpyxl")
        sheet_names = xl.sheet_names
        self.raw_sheets = {name: xl.parse(name) for name in sheet_names}

        ddm_sheet = self._choose_mapping_sheet(sheet_names)
        if not ddm_sheet:
            raise ValueError("Could not identify the DDM/USDH mapping sheet in the workbook")

        for name in sheet_names:
            df = self.raw_sheets[name]
            if df.empty:
                continue

            lowered = name.strip().lower()
            if name == ddm_sheet:
                self._parse_mapping_sheet(df, name)
            elif "enum" in lowered:
                self._parse_enum_sheet(df, name)
            elif "pattern" in lowered:
                self._parse_pattern_sheet(df, name)
            elif lowered == "examples":
                self._parse_examples_sheet(df, name)
            elif "table keys" in lowered:
                self._parse_table_keys_sheet(df, name)
            elif "lookup" in lowered and "rule" in lowered:
                self._parse_lookup_rule_sheet(df, name)
            elif "split" in lowered and "rule" in lowered:
                self._parse_split_rule_sheet(df, name)
            elif "unsupported" in lowered and "rule" in lowered:
                self._parse_unsupported_rule_sheet(df, name)
            elif "route" in lowered and "rule" in lowered:
                self._parse_route_rule_sheet(df, name)
            elif ("derived" in lowered or "expression" in lowered) and "rule" in lowered:
                self._parse_derived_rule_sheet(df, name)
            elif "join" in lowered:
                self._parse_join_sheet(df, name)

        for key, candidates in self.mapping_conflicts.items():
            ddm_table, ddm_column = key
            targets = ", ".join(sorted({f"{item.usdh_table}.{item.usdh_column}" for item in candidates}))
            self.load_warnings.append(
                f"Conflicting mapping candidates for {ddm_table}.{ddm_column}: {targets}"
            )

        self._derive_lookup_key_rules()
        self._derive_split_column_rules()
        self._derive_unsupported_field_rules()
        self._refresh_registry_artifacts()
        self.loaded = not self.load_errors
        if strict and (self.load_errors or self.mapping_conflicts):
            issues = self.load_errors + self.load_warnings
            raise ValueError("Knowledge base validation failed: " + " | ".join(issues[:10]))
        return self

    def _hash_file(self, path: str) -> str:
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 64), b""):
                digest.update(chunk)
        return digest.hexdigest()[:16]

    def _choose_mapping_sheet(self, sheet_names: List[str]) -> Optional[str]:
        candidates = [
            name for name in sheet_names
            if "ddm" in name.lower() and "usdh" in name.lower()
        ]
        if not candidates:
            return None
        candidates.sort(key=lambda name: (1 if "orig" in name.lower() else 0, len(name)))
        return candidates[0]

    def _clean(self, value) -> str:
        if pd.isna(value):
            return ""
        return str(value).replace("\xa0", " ").strip()

    def _normalized_columns(self, df: pd.DataFrame) -> Dict[str, str]:
        return {str(col).strip().lower().replace("\n", " "): col for col in df.columns}

    def _find_column(self, df: pd.DataFrame, candidates: List[str]) -> Optional[str]:
        normalized_candidates = [candidate.strip().lower() for candidate in candidates]
        cols = self._normalized_columns(df)
        for candidate in normalized_candidates:
            for normalized, original in cols.items():
                if normalized == candidate:
                    return original
        for candidate in normalized_candidates:
            for normalized, original in cols.items():
                if candidate in normalized:
                    return original
        return None

    def _is_placeholder(self, value: str) -> bool:
        lowered = (value or "").strip().lower()
        return lowered in {"", "na", "n/a", "please see comments", "please see comment"}

    def _record_conflict(self, existing: ColumnMapping, candidate: ColumnMapping):
        key = (existing.ddm_table.upper(), existing.ddm_column.upper())
        current = self.mapping_conflicts.setdefault(key, [existing])
        signature = {(item.usdh_schema.upper(), item.usdh_table.upper(), item.usdh_column.upper()) for item in current}
        candidate_sig = (candidate.usdh_schema.upper(), candidate.usdh_table.upper(), candidate.usdh_column.upper())
        if candidate_sig not in signature:
            current.append(candidate)

    def _parse_mapping_sheet(self, df: pd.DataFrame, sheet_name: str):
        ddm_schema_col = self._find_column(df, ["ddm schema"])
        ddm_table_col = self._find_column(df, ["ddm table name", "ddm table"])
        ddm_column_col = self._find_column(df, ["ddm column name", "ddm column"])
        usdh_schema_col = self._find_column(df, ["usdh schema"])
        usdh_table_col = self._find_column(df, ["usdh table"])
        usdh_column_col = self._find_column(df, ["usdh column"])
        comments_col = self._find_column(df, ["comments", "comment"])
        reviewed_col = self._find_column(df, ["reviewed"])
        one_to_one_col = self._find_column(df, ["1 to 1", "one to one"])

        required = [ddm_table_col, ddm_column_col, usdh_table_col, usdh_column_col]
        if not all(required):
            raise ValueError("Mapping sheet is missing required DDM/USDH columns")

        for _, row in df.iterrows():
            ddm_schema = self._clean(row.get(ddm_schema_col, "")) or "F0518DBA"
            ddm_table = self._clean(row.get(ddm_table_col, "")).upper()
            ddm_column = self._clean(row.get(ddm_column_col, "")).upper()
            usdh_schema = self._clean(row.get(usdh_schema_col, "")) or "ANALYTICS_DENTAL_DDZ"
            usdh_table = self._clean(row.get(usdh_table_col, ""))
            usdh_column = self._clean(row.get(usdh_column_col, ""))
            comments = self._clean(row.get(comments_col, ""))
            reviewed = self._clean(row.get(reviewed_col, "")).lower() == "yes" if reviewed_col else False
            one_to_one = None
            if one_to_one_col:
                raw_one_to_one = self._clean(row.get(one_to_one_col, "")).lower()
                if raw_one_to_one in {"yes", "y", "true"}:
                    one_to_one = True
                elif raw_one_to_one in {"no", "n", "false"}:
                    one_to_one = False

            if not ddm_table:
                continue

            table_key = self._table_key(ddm_schema, ddm_table)
            if not self._is_placeholder(usdh_table) and table_key not in self.table_mappings:
                self.table_mappings[table_key] = TableMapping(
                    ddm_schema=ddm_schema,
                    ddm_table=ddm_table,
                    usdh_schema=usdh_schema,
                    usdh_table=usdh_table,
                    comments=comments,
                    source_sheet=sheet_name,
                )

            if ddm_column == "CUR_REC_IND":
                mapped_current = self.table_mappings.get(table_key)
                current_table = None
                history_table = None
                if mapped_current:
                    current_table = f"{mapped_current.usdh_schema}.{mapped_current.usdh_table}"
                    hist_name = mapped_current.usdh_table if mapped_current.usdh_table.upper().endswith("_HIST") else f"{mapped_current.usdh_table}_HIST"
                    history_table = f"{mapped_current.usdh_schema}.{hist_name}"
                else:
                    fallback_table = usdh_table if not self._is_placeholder(usdh_table) else ddm_table
                    fallback_schema = usdh_schema if not self._is_placeholder(usdh_schema) else "ANALYTICS_DENTAL_DDZ"
                    current_table = f"{fallback_schema}.{fallback_table}"
                    history_table = f"{fallback_schema}.{fallback_table}_HIST"
                self.history_rules[table_key] = HistoryRule(
                    ddm_table=ddm_table,
                    current_table=current_table,
                    history_table=history_table,
                    trigger_expression="CUR_REC_IND = 'Y'",
                    guidance=comments or "Use current table for current rows and *_HIST for point-in-time rows.",
                    source_sheet=sheet_name,
                )

            if not ddm_column or self._is_placeholder(usdh_column):
                continue

            mapping = ColumnMapping(
                ddm_schema=ddm_schema,
                ddm_table=ddm_table,
                ddm_column=ddm_column,
                usdh_schema=usdh_schema,
                usdh_table=usdh_table,
                usdh_column=usdh_column,
                comments=comments,
                reviewed=reviewed,
                one_to_one=one_to_one,
                source_sheet=sheet_name,
            )

            column_key = (table_key, ddm_column)
            if column_key in self.column_mappings:
                existing = self.column_mappings[column_key]
                same_target = (
                    existing.usdh_schema.upper() == mapping.usdh_schema.upper()
                    and existing.usdh_table.upper() == mapping.usdh_table.upper()
                    and existing.usdh_column.upper() == mapping.usdh_column.upper()
                )
                if same_target:
                    continue
                self._record_conflict(existing, mapping)
                continue

            self.column_mappings[column_key] = mapping

    def _parse_enum_sheet(self, df: pd.DataFrame, sheet_name: str):
        ddm_table_col = self._find_column(df, ["ddm table"])
        ddm_column_col = self._find_column(df, ["ddm column"])
        usdh_table_col = self._find_column(df, ["usdh table"])
        usdh_column_col = self._find_column(df, ["usdh column"])
        ddm_value_col = self._find_column(df, ["ddm values", "ddm value"])
        usdh_value_col = self._find_column(df, ["usdh values", "usdh value"])
        required = [ddm_column_col, ddm_value_col, usdh_value_col]
        if not all(required):
            return

        for _, row in df.iterrows():
            ddm_table = self._clean(row.get(ddm_table_col, "")).upper()
            ddm_column = self._clean(row.get(ddm_column_col, "")).upper()
            ddm_value = self._clean(row.get(ddm_value_col, ""))
            usdh_table = self._clean(row.get(usdh_table_col, ""))
            usdh_column = self._clean(row.get(usdh_column_col, ""))
            usdh_value = self._clean(row.get(usdh_value_col, ""))
            if not ddm_column or not ddm_value or self._is_placeholder(usdh_value):
                continue
            key = (ddm_table, ddm_column, ddm_value)
            self.enumerations[key] = EnumMapping(
                ddm_table=ddm_table,
                ddm_column=ddm_column,
                ddm_value=ddm_value,
                usdh_table=usdh_table,
                usdh_column=usdh_column,
                usdh_value=usdh_value,
                source_sheet=sheet_name,
            )

    def _parse_pattern_sheet(self, df: pd.DataFrame, sheet_name: str):
        for _, row in df.iterrows():
            values = [self._clean(value) for value in row.tolist() if self._clean(value)]
            if not values:
                continue
            name = values[0]
            description = values[1] if len(values) > 1 else ""
            rule = values[2] if len(values) > 2 else description
            lowered = name.lower()
            category = "history"
            if "max(" in lowered or "min(" in lowered:
                category = "history_versioned_claim_logic"
            elif "cur_rec_ind" in lowered:
                category = "history"
            self.patterns.append(PatternRule(name=name, description=description, rule=rule, category=category, source_sheet=sheet_name))

    def _parse_examples_sheet(self, df: pd.DataFrame, sheet_name: str):
        for idx, row in df.head(15).iterrows():
            payload = {
                str(column).strip(): self._clean(value)
                for column, value in row.items()
                if self._clean(value)
            }
            if payload:
                self.examples.append(ExampleCase(name=f"example_{idx + 1}", payload=payload, source_sheet=sheet_name))

    def _parse_table_keys_sheet(self, df: pd.DataFrame, sheet_name: str):
        level_col = self._find_column(df, ["table level"])
        schema_col = self._find_column(df, ["schema"])
        table_col = self._find_column(df, ["table"])
        composite_col = self._find_column(df, ["composite primary key column", "composite key"])
        natural_col = self._find_column(df, ["underline natural primary key columns", "natural primary key"])
        comments_col = self._find_column(df, ["comments"])
        additional_comments_col = self._find_column(df, ["additional comments"])
        if not table_col or not composite_col:
            self.load_errors.append("Table Keys sheet is missing required columns")
            return

        for _, row in df.iterrows():
            table = self._clean(row.get(table_col, ""))
            if not table or table.lower() in {"table", "table level", "l2", "l3"}:
                continue
            composite_key = self._clean(row.get(composite_col, ""))
            if not composite_key:
                self.load_warnings.append(f"Missing composite key definition for {table} in {sheet_name}")
            definition = KeyDefinition(
                level=self._clean(row.get(level_col, "")),
                schema=self._clean(row.get(schema_col, "")),
                table=table,
                composite_key=composite_key,
                natural_keys=[part.strip() for part in self._clean(row.get(natural_col, "")).replace("\n", ",").split(",") if part.strip()],
                comments=self._clean(row.get(comments_col, "")),
                additional_comments=self._clean(row.get(additional_comments_col, "")),
                source_sheet=sheet_name,
            )
            self.table_keys[table.upper()] = definition

    def _parse_join_sheet(self, df: pd.DataFrame, sheet_name: str):
        table1_col = self._find_column(df, ["table1"])
        table2_col = self._find_column(df, ["table2"])
        join_condition_col = self._find_column(df, ["join condition"])
        cardinality_col = self._find_column(df, ["join cardinality", "cardinality"])
        row_inc_col = self._find_column(df, ["row increment"])
        comments_col = self._find_column(df, ["comments"])
        if not table1_col or not table2_col or not join_condition_col:
            return

        for _, row in df.iterrows():
            table1 = self._clean(row.get(table1_col, ""))
            table2 = self._clean(row.get(table2_col, ""))
            join_condition = self._clean(row.get(join_condition_col, ""))
            if not table1 or not table2 or not join_condition:
                continue
            self.table_joins.append(JoinRule(
                table1=table1,
                table2=table2,
                join_condition=join_condition,
                cardinality=self._clean(row.get(cardinality_col, "")),
                row_increment_note=self._clean(row.get(row_inc_col, "")),
                comments=self._clean(row.get(comments_col, "")),
                source_sheet=sheet_name,
            ))

    def _parse_route_rule_sheet(self, df: pd.DataFrame, sheet_name: str):
        source_col = self._find_column(df, ["ddm table", "source table", "legacy table"])
        target_schema_col = self._find_column(df, ["usdh schema", "target schema"])
        target_table_col = self._find_column(df, ["usdh table", "target table"])
        name_col = self._find_column(df, ["rule name", "name"])
        rationale_col = self._find_column(df, ["rationale", "comments", "description"])
        if not source_col or not target_table_col:
            return
        for _, row in df.iterrows():
            source_table = self._clean(row.get(source_col, "")).upper()
            target_table = self._clean(row.get(target_table_col, ""))
            if not source_table or not target_table:
                continue
            target_schema = self._clean(row.get(target_schema_col, "")) or "ANALYTICS_DENTAL_DDZ"
            rule = RouteRule(
                ddm_table=source_table,
                target_schema=target_schema,
                target_table=target_table,
                rule_name=self._clean(row.get(name_col, "")) or f"route:{source_table}",
                rationale=self._clean(row.get(rationale_col, "")),
                source_type="workbook",
                source_sheet=sheet_name,
            )
            self.workbook_route_rules[source_table] = rule

    def _parse_derived_rule_sheet(self, df: pd.DataFrame, sheet_name: str):
        table_col = self._find_column(df, ["ddm table", "source table", "legacy table"])
        column_col = self._find_column(df, ["ddm column", "source column", "legacy column"])
        expr_col = self._find_column(df, ["expression", "target expression", "usdh expression", "rule"])
        target_schema_col = self._find_column(df, ["usdh schema", "target schema"])
        target_table_col = self._find_column(df, ["usdh table", "target table"])
        name_col = self._find_column(df, ["rule name", "name"])
        rationale_col = self._find_column(df, ["rationale", "comments", "description"])
        if not table_col or not column_col or not expr_col:
            return
        for _, row in df.iterrows():
            ddm_table = self._clean(row.get(table_col, "")).upper()
            ddm_column = self._clean(row.get(column_col, "")).upper()
            expression_sql = self._clean(row.get(expr_col, ""))
            if not ddm_table or not ddm_column or not expression_sql:
                continue
            rule = DerivedExpressionRule(
                ddm_table=ddm_table,
                ddm_column=ddm_column,
                expression_sql=expression_sql,
                target_schema=self._clean(row.get(target_schema_col, "")),
                target_table=self._clean(row.get(target_table_col, "")),
                rule_name=self._clean(row.get(name_col, "")) or f"derived:{ddm_table}.{ddm_column}",
                rationale=self._clean(row.get(rationale_col, "")),
                source_type="workbook",
                source_sheet=sheet_name,
            )
            self.workbook_derived_rules[f"{ddm_table}.{ddm_column}"] = rule

    def _parse_lookup_rule_sheet(self, df: pd.DataFrame, sheet_name: str):
        table_col = self._find_column(df, ["ddm table", "source table", "legacy table"])
        column_col = self._find_column(df, ["ddm column", "source column", "legacy column"])
        lookup_table_col = self._find_column(df, ["lookup table", "lookup source table"])
        lookup_key_col = self._find_column(df, ["lookup key column", "lookup key"])
        lookup_components_col = self._find_column(df, ["lookup component columns", "lookup columns", "component columns"])
        target_schema_col = self._find_column(df, ["usdh schema", "target schema"])
        target_table_col = self._find_column(df, ["usdh table", "target table"])
        target_columns_col = self._find_column(df, ["target component columns", "target columns"])
        name_col = self._find_column(df, ["rule name", "name"])
        rationale_col = self._find_column(df, ["rationale", "comments", "description"])
        confidence_col = self._find_column(df, ["confidence"])
        if not table_col or not column_col or not lookup_table_col:
            return
        for _, row in df.iterrows():
            ddm_table = self._clean(row.get(table_col, "")).upper()
            ddm_column = self._clean(row.get(column_col, "")).upper()
            lookup_table = self._clean(row.get(lookup_table_col, "")).upper()
            if not ddm_table or not ddm_column or not lookup_table:
                continue
            lookup_components = _split_csv_tokens(self._clean(row.get(lookup_components_col, "")))
            target_columns = _split_csv_tokens(self._clean(row.get(target_columns_col, "")))
            raw_confidence = self._clean(row.get(confidence_col, "")) if confidence_col else ""
            try:
                confidence = float(raw_confidence) if raw_confidence else 0.95
            except Exception:
                confidence = 0.95
            rule = LookupKeyRule(
                ddm_table=ddm_table,
                ddm_column=ddm_column,
                lookup_table=lookup_table,
                lookup_key_column=self._clean(row.get(lookup_key_col, "")) or ddm_column,
                lookup_component_columns=lookup_components,
                target_schema=(self._clean(row.get(target_schema_col, "")) or "ANALYTICS_DENTAL_DDZ").upper(),
                target_table=self._clean(row.get(target_table_col, "")).upper(),
                target_component_columns=target_columns,
                rule_name=self._clean(row.get(name_col, "")) or f"lookup_key:{ddm_table}.{ddm_column}",
                rationale=self._clean(row.get(rationale_col, "")),
                source_type="workbook",
                source_sheet=sheet_name,
                confidence=confidence,
            )
            self.workbook_lookup_rules[f"{ddm_table}.{ddm_column}"] = rule

    def _parse_split_rule_sheet(self, df: pd.DataFrame, sheet_name: str):
        table_col = self._find_column(df, ["ddm table", "source table", "legacy table"])
        column_col = self._find_column(df, ["ddm column", "source column", "legacy column"])
        target_schema_col = self._find_column(df, ["usdh schema", "target schema"])
        target_table_col = self._find_column(df, ["usdh table", "target table"])
        target_columns_col = self._find_column(df, ["target columns", "usdh columns", "split target columns"])
        reconstruction_col = self._find_column(df, ["reconstruction sql", "expression", "rule"])
        name_col = self._find_column(df, ["rule name", "name"])
        rationale_col = self._find_column(df, ["rationale", "comments", "description"])
        confidence_col = self._find_column(df, ["confidence"])
        if not table_col or not column_col or not target_columns_col:
            return
        for _, row in df.iterrows():
            ddm_table = self._clean(row.get(table_col, "")).upper()
            ddm_column = self._clean(row.get(column_col, "")).upper()
            target_columns = _split_csv_tokens(self._clean(row.get(target_columns_col, "")))
            if not ddm_table or not ddm_column or len(target_columns) < 2:
                continue
            raw_confidence = self._clean(row.get(confidence_col, "")) if confidence_col else ""
            try:
                confidence = float(raw_confidence) if raw_confidence else 0.95
            except Exception:
                confidence = 0.95
            rule = SplitColumnRule(
                ddm_table=ddm_table,
                ddm_column=ddm_column,
                target_schema=(self._clean(row.get(target_schema_col, "")) or "ANALYTICS_DENTAL_DDZ").upper(),
                target_table=self._clean(row.get(target_table_col, "")).upper(),
                target_columns=target_columns,
                reconstruction_sql=self._clean(row.get(reconstruction_col, "")),
                rule_name=self._clean(row.get(name_col, "")) or f"split:{ddm_table}.{ddm_column}",
                rationale=self._clean(row.get(rationale_col, "")),
                source_type="workbook",
                source_sheet=sheet_name,
                confidence=confidence,
            )
            self.workbook_split_rules[f"{ddm_table}.{ddm_column}"] = rule

    def _parse_unsupported_rule_sheet(self, df: pd.DataFrame, sheet_name: str):
        table_col = self._find_column(df, ["ddm table", "source table", "legacy table"])
        column_col = self._find_column(df, ["ddm column", "source column", "legacy column"])
        expr_col = self._find_column(df, ["compile expression", "expression", "target expression", "sql"])
        name_col = self._find_column(df, ["rule name", "name"])
        rationale_col = self._find_column(df, ["rationale", "comments", "description"])
        confidence_col = self._find_column(df, ["confidence"])
        if not table_col or not column_col:
            return
        for _, row in df.iterrows():
            ddm_table = self._clean(row.get(table_col, "")).upper()
            ddm_column = self._clean(row.get(column_col, "")).upper()
            if not ddm_table or not ddm_column:
                continue
            raw_confidence = self._clean(row.get(confidence_col, "")) if confidence_col else ""
            try:
                confidence = float(raw_confidence) if raw_confidence else 0.95
            except Exception:
                confidence = 0.95
            rule = UnsupportedFieldRule(
                ddm_table=ddm_table,
                ddm_column=ddm_column,
                compile_expression=self._clean(row.get(expr_col, "")) or "NULL",
                rule_name=self._clean(row.get(name_col, "")) or f"unsupported:{ddm_table}.{ddm_column}",
                rationale=self._clean(row.get(rationale_col, "")) or "Workbook declares this source field unsupported in USDH.",
                source_type="workbook",
                source_sheet=sheet_name,
                confidence=confidence,
            )
            self.workbook_unsupported_rules[f"{ddm_table}.{ddm_column}"] = rule

    def _table_key(self, schema: str, table: str) -> str:
        return f"{schema.upper()}.{table.upper()}"

    def _extract_target_schema(self, expression_sql: str) -> str:
        matches = re.findall(r"([A-Z][A-Z0-9_]*)\.([A-Z][A-Z0-9_]*)\.([A-Z][A-Z0-9_]*)", str(expression_sql or "").upper())
        if matches:
            return matches[0][0]
        return ""

    def _extract_target_table(self, expression_sql: str) -> str:
        triple_matches = re.findall(r"([A-Z][A-Z0-9_]*)\.([A-Z][A-Z0-9_]*)\.([A-Z][A-Z0-9_]*)", str(expression_sql or "").upper())
        if triple_matches:
            return triple_matches[0][1]
        double_matches = re.findall(r"([A-Z][A-Z0-9_]*)\.([A-Z][A-Z0-9_]*)", str(expression_sql or "").upper())
        for left, right in double_matches:
            if left in {"COALESCE", "SUM", "MIN", "MAX", "AVG", "COUNT", "CASE", "WHEN", "ELSE", "END"}:
                continue
            return left
        return ""

    def _refresh_registry_artifacts(self):
        self.target_entity_registry = self._build_target_entity_registry()
        self.target_entity_registry.update(self.supplemental_target_entities)
        self.target_entity_index = {}
        for entity_id, entry in self.target_entity_registry.items():
            for table_name in [entry.canonical_usdh_table, entry.current_table, entry.history_table, *entry.equivalent_usdh_tables, *entry.related_usdh_tables]:
                normalized = (table_name or "").strip().upper()
                if normalized:
                    self.target_entity_index[normalized] = entity_id
        self.join_path_registry = self._build_join_path_registry()
        self.join_path_registry.update(self.supplemental_join_paths)
        self.consistency_findings = self._build_consistency_findings()

    def _all_ddm_tables(self) -> List[str]:
        tables = {mapping.ddm_table.upper() for mapping in self.table_mappings.values() if mapping.ddm_table}
        tables.update({mapping.ddm_table.upper() for mapping in self.column_mappings.values() if mapping.ddm_table})
        tables.update({rule.ddm_table.upper() for rule in self.workbook_route_rules.values() if rule.ddm_table})
        tables.update({rule.ddm_table.upper() for rule in self.supplemental_route_rules.values() if rule.ddm_table})
        tables.update({rule.ddm_table.upper() for rule in self.workbook_derived_rules.values() if rule.ddm_table})
        tables.update({rule.ddm_table.upper() for rule in self.supplemental_column_rules.values() if rule.ddm_table})
        tables.update({rule.ddm_table.upper() for rule in self.lookup_key_rules.values() if rule.ddm_table})
        tables.update({rule.ddm_table.upper() for rule in self.split_column_rules.values() if rule.ddm_table})
        tables.update({rule.ddm_table.upper() for rule in self.unsupported_field_rules.values() if rule.ddm_table})
        return sorted(tables)

    def _collect_target_tables_for_ddm(self, ddm_table: str) -> Dict[str, List[str]]:
        normalized_ddm = (ddm_table or "").strip().upper()
        evidence: Dict[str, List[str]] = defaultdict(list)
        for mapping in self.table_mappings.values():
            if mapping.ddm_table.upper() == normalized_ddm and mapping.usdh_table:
                target_name = mapping.usdh_table.upper()
                evidence[target_name].append(f"table_mapping:{mapping.ddm_table}->{mapping.usdh_table}")
        for mapping in self.column_mappings.values():
            if mapping.ddm_table.upper() != normalized_ddm:
                continue
            target_tables = [part.strip().upper() for part in str(mapping.usdh_table or "").splitlines() if part.strip()]
            for target_name in target_tables:
                if target_name.startswith("NOT AVAILABLE"):
                    continue
                evidence[target_name].append(f"column_mapping:{mapping.ddm_table}.{mapping.ddm_column}->{mapping.usdh_table}.{mapping.usdh_column}")
        for rule in list(self.workbook_route_rules.values()) + list(self.supplemental_route_rules.values()):
            if rule.ddm_table.upper() == normalized_ddm and rule.target_table:
                evidence[rule.target_table.upper()].append(f"route_rule:{rule.rule_name or normalized_ddm}")
        for rule in list(self.workbook_derived_rules.values()) + list(self.supplemental_column_rules.values()):
            if rule.ddm_table.upper() != normalized_ddm:
                continue
            target_table = (rule.target_table or self._extract_target_table(rule.expression_sql)).upper()
            if not target_table:
                continue
            evidence[target_table].append(f"derived_rule:{rule.rule_name or f'{normalized_ddm}.{rule.ddm_column}'}")
        for rule in self.lookup_key_rules.values():
            if rule.ddm_table.upper() != normalized_ddm or not rule.target_table:
                continue
            evidence[rule.target_table.upper()].append(f"lookup_key_rule:{rule.rule_name or f'{normalized_ddm}.{rule.ddm_column}'}")
        for rule in self.split_column_rules.values():
            if rule.ddm_table.upper() != normalized_ddm or not rule.target_table:
                continue
            evidence[rule.target_table.upper()].append(f"split_rule:{rule.rule_name or f'{normalized_ddm}.{rule.ddm_column}'}")
        return {table_name: refs for table_name, refs in evidence.items()}

    def _derive_lookup_key_rules(self):
        self.lookup_key_rules = dict(self.workbook_lookup_rules)
        for mapping in self.column_mappings.values():
            rule_key = f"{mapping.ddm_table.upper()}.{mapping.ddm_column.upper()}"
            if rule_key in self.lookup_key_rules:
                continue
            if not _is_split_or_unavailable(mapping):
                continue
            lookup_table = _extract_lookup_table_name(mapping.comments)
            if not lookup_table:
                continue
            component_columns = _extract_lookup_component_columns(mapping.comments)
            resolved_components = self._resolve_lookup_component_columns(lookup_table, component_columns)
            if not resolved_components:
                continue
            target_components = [part.strip().upper() for part in (mapping.usdh_column or "").splitlines() if part.strip() and not _is_not_available(part)]
            if len(target_components) < 2:
                continue
            rule = LookupKeyRule(
                ddm_table=mapping.ddm_table.upper(),
                ddm_column=mapping.ddm_column.upper(),
                lookup_table=lookup_table,
                lookup_key_column=mapping.ddm_column.upper(),
                lookup_component_columns=resolved_components,
                target_schema=(mapping.usdh_schema or "ANALYTICS_DENTAL_DDZ").upper(),
                target_table=(mapping.usdh_table or "").upper(),
                target_component_columns=target_components,
                rule_name=f"lookup_key:{mapping.ddm_table.upper()}.{mapping.ddm_column.upper()}",
                rationale=mapping.comments or "Workbook comment references a DDM lookup-backed generated key.",
                source_type="bootstrapped_workbook_comment",
                source_sheet=mapping.source_sheet,
                confidence=0.9 if len(resolved_components) == len(component_columns) else 0.78,
            )
            self.lookup_key_rules[rule_key] = rule
        self.lookup_key_rules.update(self.supplemental_lookup_rules)

    def _derive_split_column_rules(self):
        self.split_column_rules = dict(self.workbook_split_rules)
        for mapping in self.column_mappings.values():
            rule_key = f"{mapping.ddm_table.upper()}.{mapping.ddm_column.upper()}"
            if rule_key in self.split_column_rules:
                continue
            if not _is_split_or_unavailable(mapping):
                continue
            target_columns = [
                part.strip().upper()
                for part in (mapping.usdh_column or "").splitlines()
                if part.strip() and not _is_not_available(part)
            ]
            if len(target_columns) < 2:
                continue
            comments = (mapping.comments or "").lower()
            if "character goes to" not in comments and "distributed into" not in comments:
                continue
            self.split_column_rules[rule_key] = SplitColumnRule(
                ddm_table=mapping.ddm_table.upper(),
                ddm_column=mapping.ddm_column.upper(),
                target_schema=(mapping.usdh_schema or "ANALYTICS_DENTAL_DDZ").upper(),
                target_table=(mapping.usdh_table or "").upper(),
                target_columns=target_columns,
                reconstruction_sql=" || ".join(target_columns[:2]),
                rule_name=f"split:{mapping.ddm_table.upper()}.{mapping.ddm_column.upper()}",
                rationale=mapping.comments or "Workbook mapping indicates this source value is split across multiple USDH columns.",
                source_type="bootstrapped_workbook_comment",
                source_sheet=mapping.source_sheet,
                confidence=0.82,
            )
        self.split_column_rules.update(self.supplemental_split_rules)

    def _derive_unsupported_field_rules(self):
        self.unsupported_field_rules = dict(self.workbook_unsupported_rules)
        for mapping in self.column_mappings.values():
            rule_key = f"{mapping.ddm_table.upper()}.{mapping.ddm_column.upper()}"
            if rule_key in self.unsupported_field_rules:
                continue
            if not (_is_not_available(mapping.usdh_column) or _is_not_available(mapping.usdh_table)):
                continue
            rationale = (
                mapping.comments
                or mapping.usdh_column
                or mapping.usdh_table
                or "Workbook mapping indicates the target field is not available in USDH."
            )
            self.unsupported_field_rules[rule_key] = UnsupportedFieldRule(
                ddm_table=mapping.ddm_table.upper(),
                ddm_column=mapping.ddm_column.upper(),
                compile_expression="NULL",
                rule_name=f"unsupported:{mapping.ddm_table.upper()}.{mapping.ddm_column.upper()}",
                rationale=rationale,
                source_type="workbook",
                source_sheet=mapping.source_sheet,
                confidence=0.98,
            )
        self.unsupported_field_rules.update(self.supplemental_unsupported_rules)

    def _resolve_lookup_component_columns(self, lookup_table: str, component_tokens: List[str]) -> List[str]:
        lookup_name = (lookup_table or "").strip().upper()
        if not lookup_name:
            return []
        available = sorted({
            ddm_column.upper()
            for (table_key, ddm_column), _ in self.column_mappings.items()
            if table_key.endswith(f".{lookup_name}")
        })
        if not available:
            return []
        resolved = []
        for token in component_tokens:
            normalized_token = (token or "").strip().upper()
            if not normalized_token:
                continue
            if normalized_token in available:
                resolved.append(normalized_token)
                continue
            match = _best_lookup_component_match(normalized_token, available)
            if match:
                resolved.append(match)
        return list(dict.fromkeys(resolved))

    def _key_definition_for_table(self, table_ref: str) -> Optional[KeyDefinition]:
        normalized = (table_ref or "").strip().upper()
        if not normalized:
            return None
        direct = self.table_keys.get(normalized)
        if direct:
            return direct
        short_name = normalized.split(".")[-1]
        return self.table_keys.get(short_name)

    def _build_target_entity_registry(self) -> Dict[str, TargetEntityRegistryEntry]:
        registry: Dict[str, TargetEntityRegistryEntry] = {}
        for ddm_table in self._all_ddm_tables():
            target_map = self._collect_target_tables_for_ddm(ddm_table)
            base_mapping = self.lookup_table_mapping(ddm_table)
            route_rule = self.lookup_route_rule(ddm_table)
            canonical = ""
            if route_rule and route_rule.target_table:
                canonical = route_rule.target_table.upper()
            elif base_mapping and base_mapping.usdh_table:
                canonical = base_mapping.usdh_table.upper()
            elif target_map:
                canonical = sorted(target_map.keys())[0]
            if not canonical:
                continue

            history_rule = self.lookup_history_rule(ddm_table)
            current_table = ""
            history_table = ""
            if history_rule:
                current_table = history_rule.current_table.split(".")[-1].upper()
                history_table = history_rule.history_table.split(".")[-1].upper()

            equivalent = []
            for candidate in [canonical, current_table, history_table]:
                if candidate and candidate not in equivalent:
                    equivalent.append(candidate)
            related = [table_name for table_name in sorted(target_map.keys()) if table_name not in equivalent]

            key_def = self._key_definition_for_table(current_table or canonical)
            business_keys = list(key_def.natural_keys) if key_def and key_def.natural_keys else ([key_def.composite_key] if key_def and key_def.composite_key else [])
            supporting_evidence = []
            for table_name in equivalent + related:
                supporting_evidence.extend(target_map.get(table_name, []))
            if history_rule:
                supporting_evidence.append(f"history_rule:{history_rule.trigger_expression}")

            confidence = 0.9 if len(target_map) == 1 else 0.75 if history_table else 0.6
            entry = TargetEntityRegistryEntry(
                entity_id=f"entity:{ddm_table}:{canonical}",
                source_ddm_table=ddm_table,
                canonical_usdh_table=canonical,
                equivalent_usdh_tables=[table for table in equivalent if table != canonical],
                related_usdh_tables=related,
                current_table=current_table,
                history_table=history_table,
                business_keys=business_keys,
                supporting_evidence=sorted(dict.fromkeys(supporting_evidence))[:20],
                status="candidate" if related or not history_table else "draft",
                confidence=confidence,
            )
            registry[entry.entity_id] = entry

        known_targets = set()
        for entry in registry.values():
            known_targets.add(entry.canonical_usdh_table.upper())
            known_targets.update(table.upper() for table in entry.equivalent_usdh_tables if table)
            known_targets.update(table.upper() for table in entry.related_usdh_tables if table)
            if entry.current_table:
                known_targets.add(entry.current_table.upper())
            if entry.history_table:
                known_targets.add(entry.history_table.upper())

        for join_rule in self.table_joins:
            for table_name in [join_rule.table1, join_rule.table2]:
                normalized = table_name.split(".")[-1].upper()
                if normalized in known_targets:
                    continue
                entity_id = f"entity:USDH:{normalized}"
                if entity_id not in registry:
                    key_def = self._key_definition_for_table(normalized)
                    business_keys = list(key_def.natural_keys) if key_def and key_def.natural_keys else ([key_def.composite_key] if key_def and key_def.composite_key else [])
                    registry[entity_id] = TargetEntityRegistryEntry(
                        entity_id=entity_id,
                        source_ddm_table="",
                        canonical_usdh_table=normalized,
                        business_keys=business_keys,
                        supporting_evidence=[f"join_rule:{join_rule.table1}-{join_rule.table2}"],
                        status="candidate",
                        confidence=0.5,
                    )
        return registry

    def _entity_id_for_table(self, table_ref: str) -> str:
        normalized = (table_ref or "").strip().split(".")[-1].upper()
        if normalized in self.target_entity_index:
            return self.target_entity_index[normalized]
        entity_id = f"entity:USDH:{normalized}"
        if entity_id not in self.target_entity_registry and normalized:
            key_def = self._key_definition_for_table(normalized)
            business_keys = list(key_def.natural_keys) if key_def and key_def.natural_keys else ([key_def.composite_key] if key_def and key_def.composite_key else [])
            self.target_entity_registry[entity_id] = TargetEntityRegistryEntry(
                entity_id=entity_id,
                source_ddm_table="",
                canonical_usdh_table=normalized,
                business_keys=business_keys,
                supporting_evidence=[],
                status="candidate",
                confidence=0.4,
            )
            self.target_entity_index[normalized] = entity_id
        return entity_id

    def _build_join_path_registry(self) -> Dict[str, JoinPathRegistryEntry]:
        registry: Dict[str, JoinPathRegistryEntry] = {}
        for join_rule in self.table_joins:
            left_table = join_rule.table1.split(".")[-1].upper()
            right_table = join_rule.table2.split(".")[-1].upper()
            from_entity = self._entity_id_for_table(left_table)
            to_entity = self._entity_id_for_table(right_table)
            path_id = f"path:{from_entity}->{to_entity}"
            registry[path_id] = JoinPathRegistryEntry(
                path_id=path_id,
                from_entity_id=from_entity,
                to_entity_id=to_entity,
                join_condition_sql=join_rule.join_condition,
                cardinality=join_rule.cardinality,
                required_columns=sorted(set(re.findall(r"[A-Z][A-Z0-9_]*", join_rule.join_condition.upper())))[:12],
                supporting_evidence=[f"join_rule:{join_rule.table1}-{join_rule.table2}", join_rule.comments] if join_rule.comments else [f"join_rule:{join_rule.table1}-{join_rule.table2}"],
                status="candidate",
                confidence=0.75 if join_rule.cardinality else 0.65,
            )
        return registry

    def _build_consistency_findings(self) -> List[ConsistencyFinding]:
        findings: List[ConsistencyFinding] = []
        for (ddm_table, ddm_column), candidates in sorted(self.mapping_conflicts.items()):
            findings.append(ConsistencyFinding(
                finding_id=f"mapping_conflict:{ddm_table}.{ddm_column}",
                category="mapping_conflict",
                severity="high",
                subject=f"{ddm_table}.{ddm_column}",
                conflicting_evidence=[f"{item.usdh_table}.{item.usdh_column}" for item in candidates],
                impact="Deterministic column binding is ambiguous.",
                recommended_resolution="Review the conflicting workbook rows and publish a single approved mapping or derived rule.",
                candidate_actions=[
                    {"label": "Review mapping rows", "action_type": "kb_governance"},
                    {"label": "Promote derived rule", "action_type": "promote_rule"},
                ],
                status="pending",
                confidence=0.95,
            ))

        for entry in list(self.target_entity_registry.values()):
            related = [table_name for table_name in entry.related_usdh_tables if table_name]
            if len(related) == 0:
                continue
            findings.append(ConsistencyFinding(
                finding_id=f"multi_target:{entry.source_ddm_table}:{entry.canonical_usdh_table}",
                category="multi_target_route",
                severity="high",
                subject=entry.source_ddm_table,
                conflicting_evidence=[entry.canonical_usdh_table, *related],
                impact="One source table routes to multiple USDH targets. Query conversion can misbind cross-table columns without explicit reviewer confirmation.",
                recommended_resolution="Review the target route for each query and promote stable route rules or join-path rules into governance.",
                candidate_actions=[
                    {"label": "Review route in query workflow", "action_type": "query_review"},
                    {"label": "Promote target entity rule", "action_type": "kb_governance"},
                ],
                status="pending",
                confidence=0.85,
            ))
            for related_table in related:
                if not self.lookup_join_path(entry.canonical_usdh_table, related_table):
                    findings.append(ConsistencyFinding(
                        finding_id=f"missing_join_path:{entry.source_ddm_table}:{entry.canonical_usdh_table}:{related_table}",
                        category="missing_join_path",
                        severity="medium",
                        subject=f"{entry.source_ddm_table}:{entry.canonical_usdh_table}->{related_table}",
                        conflicting_evidence=[entry.canonical_usdh_table, related_table],
                        impact="Cross-table derived expressions cannot be rebound deterministically without a governed join path.",
                        recommended_resolution="Bootstrap and review an explicit join-path entry between the canonical and related USDH targets.",
                        candidate_actions=[
                            {"label": "Review join path", "action_type": "kb_governance"},
                            {"label": "Keep as file-level review", "action_type": "manual_review"},
                        ],
                        status="pending",
                        confidence=0.7,
                    ))
        return findings

    def _table_lookup_keys(self, table_ref: str) -> List[str]:
        table_ref = (table_ref or "").strip()
        if not table_ref:
            return []
        normalized = table_ref.upper()
        parts = normalized.split(".")
        keys = [normalized]
        if len(parts) == 1:
            keys.append(f"F0518DBA.{parts[0]}")
        else:
            keys.append(parts[-1])
        return list(dict.fromkeys(keys))

    def lookup_table_mapping(self, table_ref: str) -> Optional[TableMapping]:
        for key in self._table_lookup_keys(table_ref):
            if key in self.table_mappings:
                return self.table_mappings[key]
            if "." not in key:
                fq = f"F0518DBA.{key}"
                if fq in self.table_mappings:
                    return self.table_mappings[fq]
        return None

    def get_table_mapping(self, table_ref: str) -> Optional[str]:
        mapping = self.lookup_table_mapping(table_ref)
        if not mapping:
            return None
        return f"{mapping.usdh_schema}.{mapping.usdh_table}" if mapping.usdh_schema else mapping.usdh_table

    def _build_conflict_mapping(self, candidates: List[ColumnMapping]) -> ColumnMapping:
        primary = candidates[0]
        candidate_targets = [f"{item.usdh_table}.{item.usdh_column}" for item in candidates]
        comments = " | ".join(filter(None, [item.comments for item in candidates]))
        if not comments:
            comments = "Multiple candidate USDH targets exist in the workbook."
        return ColumnMapping(
            ddm_schema=primary.ddm_schema,
            ddm_table=primary.ddm_table,
            ddm_column=primary.ddm_column,
            usdh_schema=primary.usdh_schema,
            usdh_table=primary.usdh_table,
            usdh_column="\n".join(candidate_targets),
            comments=comments,
            reviewed=False,
            one_to_one=False,
            source_sheet=primary.source_sheet,
        )

    def lookup_column_mapping(self, table_ref: str, column: str) -> Optional[ColumnMapping]:
        column = (column or "").strip().upper()
        lookup_keys = []
        for key in self._table_lookup_keys(table_ref):
            table_key = key if "." in key else f"F0518DBA.{key}"
            lookup_keys.append(table_key)
            candidate = self.column_mappings.get((table_key, column))
            if candidate:
                table_name = table_key.split(".")[-1]
                conflict = self.mapping_conflicts.get((table_name, column))
                if conflict:
                    return self._build_conflict_mapping(conflict)
                return candidate
        for table_key in lookup_keys:
            table_name = table_key.split(".")[-1]
            conflict = self.mapping_conflicts.get((table_name, column))
            if conflict:
                return self._build_conflict_mapping(conflict)
        return None

    def get_column_mapping(self, table_ref: str, column: str) -> Optional[dict]:
        mapping = self.lookup_column_mapping(table_ref, column)
        if not mapping:
            return None
        return {
            "usdh_table": mapping.usdh_table,
            "usdh_column": mapping.usdh_column,
            "comments": mapping.comments,
            "usdh_schema": mapping.usdh_schema,
        }

    def get_enumeration(self, column: str, value: str, table_ref: str = "") -> Optional[str]:
        column = (column or "").strip().upper()
        value = "" if value is None else str(value)
        table_keys = [""] + [key.split(".")[-1] for key in self._table_lookup_keys(table_ref)]
        for table_key in table_keys:
            enum = self.enumerations.get((table_key, column, value))
            if enum:
                return enum.usdh_value
        for (_, ddm_column, ddm_value), enum in self.enumerations.items():
            if ddm_column == column and ddm_value == value:
                return enum.usdh_value
        return None

    def get_enumerations_for_column(self, column: str, table_ref: str = "") -> Dict[str, str]:
        column = (column or "").strip().upper()
        result = {}
        lookup_tables = {key.split(".")[-1] for key in self._table_lookup_keys(table_ref)}
        for (ddm_table, ddm_column, ddm_value), enum in self.enumerations.items():
            if ddm_column != column:
                continue
            if table_ref and ddm_table and ddm_table not in lookup_tables:
                continue
            result[ddm_value] = enum.usdh_value
        return result

    def lookup_history_rule(self, table_ref: str) -> Optional[HistoryRule]:
        for key in self._table_lookup_keys(table_ref):
            fq = key if "." in key else f"F0518DBA.{key}"
            if fq in self.history_rules:
                return self.history_rules[fq]
        return None

    def get_join_rule(self, table1: str, table2: str) -> Optional[JoinRule]:
        t1 = table1.split(".")[-1].lower()
        t2 = table2.split(".")[-1].lower()
        for join in self.table_joins:
            j1 = join.table1.split(".")[-1].lower()
            j2 = join.table2.split(".")[-1].lower()
            if {t1, t2} == {j1, j2}:
                return join
        return None

    def lookup_pattern_rule(self, pattern_hint: str) -> Optional[PatternRule]:
        normalized = (pattern_hint or "").strip().lower()
        if not normalized:
            return None
        for pattern in self.patterns:
            name = pattern.name.strip().lower()
            category = pattern.category.strip().lower()
            if normalized == name or normalized == category:
                return pattern
        for pattern in self.patterns:
            name = pattern.name.strip().lower()
            category = pattern.category.strip().lower()
            if normalized in name or name in normalized or normalized in category:
                return pattern
        return None

    def get_patterns_by_category(self, category: str) -> List[PatternRule]:
        normalized = (category or "").strip().lower()
        return [pattern for pattern in self.patterns if pattern.category.strip().lower() == normalized]


    def load_supplemental_rules(self, patches: Optional[List[OverridePatch]] = None):
        self.supplemental_route_rules = {}
        self.supplemental_column_rules = {}
        self.supplemental_lookup_rules = {}
        self.supplemental_split_rules = {}
        self.supplemental_unsupported_rules = {}
        self.supplemental_target_entities = {}
        self.supplemental_join_paths = {}
        for patch in patches or []:
            if not patch or not patch.key or not patch.value:
                continue
            normalized_key = patch.key.strip().upper()
            if patch.rule_type == "route":
                source_ref = normalized_key.split(":", 1)[1].strip() if normalized_key.startswith("ROUTE:") else normalized_key
                target_parts = [part for part in str(patch.value).split(".") if part]
                if len(target_parts) < 2:
                    continue
                target_schema, target_table = target_parts[-2], target_parts[-1]
                self.supplemental_route_rules[source_ref] = RouteRule(
                    ddm_table=source_ref.split(".")[-1],
                    target_schema=target_schema,
                    target_table=target_table,
                    rule_name=f"promoted:{source_ref}",
                    rationale=f"Promoted review decision from {patch.review_key}",
                    source_type=patch.source or "review_decision",
                    source_sheet="review_registry",
                )
            elif patch.rule_type in {"column", "derived_expression"}:
                parts = [part for part in normalized_key.split(".") if part]
                if len(parts) < 2:
                    continue
                ddm_table, ddm_column = parts[-2], parts[-1]
                self.supplemental_column_rules[f"{ddm_table}.{ddm_column}"] = DerivedExpressionRule(
                    ddm_table=ddm_table,
                    ddm_column=ddm_column,
                    expression_sql=str(patch.value).strip(),
                    target_schema=self._extract_target_schema(str(patch.value).strip()),
                    target_table=self._extract_target_table(str(patch.value).strip()),
                    rule_name=f"promoted:{ddm_table}.{ddm_column}",
                    rationale=f"Promoted review decision from {patch.review_key}",
                    source_type=patch.source or "review_decision",
                    source_sheet="review_registry",
                )
            elif patch.rule_type == "lookup_key":
                payload = self._parse_structured_patch(patch.value)
                if not payload:
                    continue
                ddm_table = str(payload.get("ddm_table") or "").upper()
                ddm_column = str(payload.get("ddm_column") or "").upper()
                if not ddm_table or not ddm_column:
                    continue
                rule = LookupKeyRule(
                    ddm_table=ddm_table,
                    ddm_column=ddm_column,
                    lookup_table=str(payload.get("lookup_table") or "").upper(),
                    lookup_key_column=str(payload.get("lookup_key_column") or ddm_column).upper(),
                    lookup_component_columns=[str(item).upper() for item in payload.get("lookup_component_columns", []) if item],
                    target_schema=str(payload.get("target_schema") or "ANALYTICS_DENTAL_DDZ").upper(),
                    target_table=str(payload.get("target_table") or "").upper(),
                    target_component_columns=[str(item).upper() for item in payload.get("target_component_columns", []) if item],
                    rule_name=str(payload.get("rule_name") or f"lookup_key:{ddm_table}.{ddm_column}"),
                    rationale=str(payload.get("rationale") or f"Promoted review decision from {patch.review_key}"),
                    source_type=patch.source or "review_decision",
                    source_sheet="review_registry",
                    confidence=float(payload.get("confidence", 0.95)),
                )
                self.supplemental_lookup_rules[f"{ddm_table}.{ddm_column}"] = rule
            elif patch.rule_type == "split_column":
                payload = self._parse_structured_patch(patch.value)
                if not payload:
                    continue
                ddm_table = str(payload.get("ddm_table") or "").upper()
                ddm_column = str(payload.get("ddm_column") or "").upper()
                if not ddm_table or not ddm_column:
                    continue
                rule = SplitColumnRule(
                    ddm_table=ddm_table,
                    ddm_column=ddm_column,
                    target_schema=str(payload.get("target_schema") or "ANALYTICS_DENTAL_DDZ").upper(),
                    target_table=str(payload.get("target_table") or "").upper(),
                    target_columns=[str(item).upper() for item in payload.get("target_columns", []) if item],
                    reconstruction_sql=str(payload.get("reconstruction_sql") or ""),
                    rule_name=str(payload.get("rule_name") or f"split:{ddm_table}.{ddm_column}"),
                    rationale=str(payload.get("rationale") or f"Promoted review decision from {patch.review_key}"),
                    source_type=patch.source or "review_decision",
                    source_sheet="review_registry",
                    confidence=float(payload.get("confidence", 0.95)),
                )
                self.supplemental_split_rules[f"{ddm_table}.{ddm_column}"] = rule
            elif patch.rule_type == "unsupported_field":
                parts = [part for part in normalized_key.replace("UNSUPPORTED:", "").split(".") if part]
                if len(parts) < 2:
                    continue
                ddm_table, ddm_column = parts[-2], parts[-1]
                rule = UnsupportedFieldRule(
                    ddm_table=ddm_table,
                    ddm_column=ddm_column,
                    compile_expression=str(patch.value).strip() or "NULL",
                    rule_name=f"promoted:{ddm_table}.{ddm_column}",
                    rationale=f"Promoted unsupported-field decision from {patch.review_key}",
                    source_type=patch.source or "review_decision",
                    source_sheet="review_registry",
                    confidence=0.95,
                )
                self.supplemental_unsupported_rules[f"{ddm_table}.{ddm_column}"] = rule
            elif patch.rule_type == "entity_equivalence":
                payload = self._parse_structured_patch(patch.value)
                if not payload:
                    continue
                entity = TargetEntityRegistryEntry(
                    entity_id=payload.get("entity_id") or normalized_key.replace("ENTITY:", "entity:"),
                    source_ddm_table=(payload.get("source_ddm_table") or "").upper(),
                    canonical_usdh_table=(payload.get("canonical_usdh_table") or "").upper(),
                    equivalent_usdh_tables=[str(item).upper() for item in payload.get("equivalent_usdh_tables", []) if item],
                    related_usdh_tables=[str(item).upper() for item in payload.get("related_usdh_tables", []) if item],
                    current_table=(payload.get("current_table") or "").upper(),
                    history_table=(payload.get("history_table") or "").upper(),
                    business_keys=[str(item).upper() for item in payload.get("business_keys", []) if item],
                    supporting_evidence=[str(item) for item in payload.get("supporting_evidence", []) if item],
                    status="published",
                    confidence=float(payload.get("confidence", 0.95)),
                )
                self.supplemental_target_entities[entity.entity_id] = entity
            elif patch.rule_type == "join_path":
                payload = self._parse_structured_patch(patch.value)
                if not payload:
                    continue
                path = JoinPathRegistryEntry(
                    path_id=payload.get("path_id") or normalized_key.replace("JOIN_PATH:", "path:"),
                    from_entity_id=payload.get("from_entity_id", ""),
                    to_entity_id=payload.get("to_entity_id", ""),
                    bridge_entities=[str(item) for item in payload.get("bridge_entities", []) if item],
                    join_condition_sql=payload.get("join_condition_sql", ""),
                    cardinality=payload.get("cardinality", ""),
                    route_condition=payload.get("route_condition", ""),
                    required_columns=[str(item).upper() for item in payload.get("required_columns", []) if item],
                    supporting_evidence=[str(item) for item in payload.get("supporting_evidence", []) if item],
                    status="published",
                    confidence=float(payload.get("confidence", 0.95)),
                )
                if path.path_id and path.from_entity_id and path.to_entity_id:
                    self.supplemental_join_paths[path.path_id] = path
        self._derive_lookup_key_rules()
        self._derive_split_column_rules()
        self._derive_unsupported_field_rules()
        self._refresh_registry_artifacts()
        return self

    def _parse_structured_patch(self, raw_value: str) -> dict:
        try:
            payload = json.loads(str(raw_value))
            return payload if isinstance(payload, dict) else {}
        except Exception:
            return {}

    def lookup_route_rule(self, table_ref: str) -> Optional[RouteRule]:
        for key in self._table_lookup_keys(table_ref):
            normalized = key.upper()
            if normalized in self.supplemental_route_rules:
                return self.supplemental_route_rules[normalized]
            short_name = normalized.split(".")[-1]
            if short_name in self.supplemental_route_rules:
                return self.supplemental_route_rules[short_name]
            if normalized in self.workbook_route_rules:
                return self.workbook_route_rules[normalized]
            if short_name in self.workbook_route_rules:
                return self.workbook_route_rules[short_name]
        return None

    def lookup_derived_rule(self, table_ref: str, column: str) -> Optional[DerivedExpressionRule]:
        column_name = (column or "").strip().upper()
        for key in self._table_lookup_keys(table_ref):
            short_name = key.split(".")[-1].upper()
            patch = self.supplemental_column_rules.get(f"{short_name}.{column_name}")
            if patch:
                return patch
            workbook_rule = self.workbook_derived_rules.get(f"{short_name}.{column_name}")
            if workbook_rule:
                return workbook_rule
        return None

    def lookup_supplemental_column_rule(self, table_ref: str, column: str) -> Optional[DerivedExpressionRule]:
        return self.lookup_derived_rule(table_ref, column)

    def lookup_unsupported_rule(self, table_ref: str, column: str) -> Optional[UnsupportedFieldRule]:
        column_name = (column or "").strip().upper()
        for key in self._table_lookup_keys(table_ref):
            short_name = key.split(".")[-1].upper()
            rule = self.unsupported_field_rules.get(f"{short_name}.{column_name}")
            if rule:
                return rule
        return None

    def lookup_lookup_key_rule(self, table_ref: str, column: str) -> Optional[LookupKeyRule]:
        column_name = (column or "").strip().upper()
        for key in self._table_lookup_keys(table_ref):
            short_name = key.split(".")[-1].upper()
            rule = self.lookup_key_rules.get(f"{short_name}.{column_name}")
            if rule:
                return rule
        return None

    def lookup_split_rule(self, table_ref: str, column: str) -> Optional[SplitColumnRule]:
        column_name = (column or "").strip().upper()
        for key in self._table_lookup_keys(table_ref):
            short_name = key.split(".")[-1].upper()
            rule = self.split_column_rules.get(f"{short_name}.{column_name}")
            if rule:
                return rule
        return None

    def lookup_rules_for_lookup_table(self, table_ref: str) -> List[LookupKeyRule]:
        normalized = (table_ref or "").strip().split(".")[-1].upper()
        if not normalized:
            return []
        return [rule for rule in self.lookup_key_rules.values() if rule.lookup_table.upper() == normalized]

    def suggest_lookup_route(self, table_ref: str, referenced_columns: List[str]) -> Optional[dict]:
        source_table = (table_ref or "").strip().split(".")[-1].upper()
        if not source_table:
            return None
        candidate_rules = self.lookup_rules_for_lookup_table(source_table)
        if not candidate_rules:
            return None

        target_columns_by_table: Dict[str, set] = defaultdict(set)
        schemas_by_table: Dict[str, str] = {}
        direct_columns_by_table: Dict[str, set] = defaultdict(set)
        for (table_key, ddm_column), mapping in self.column_mappings.items():
            if not table_key.endswith(f".{source_table}") or _is_not_available(mapping.usdh_table):
                continue
            target_table = (mapping.usdh_table or "").strip().upper()
            if not target_table:
                continue
            schemas_by_table[target_table] = mapping.usdh_schema or schemas_by_table.get(target_table, "")
            direct_columns_by_table[target_table].add(ddm_column.upper())
            for target_column in [part.strip().upper() for part in (mapping.usdh_column or "").splitlines() if part.strip() and not _is_not_available(part)]:
                target_columns_by_table[target_table].add(target_column)

        best = None
        normalized_refs = {str(column).strip().upper() for column in referenced_columns if str(column).strip()}
        for target_table, target_columns in target_columns_by_table.items():
            score = 0
            evidence_refs: List[str] = []
            for column_name in normalized_refs:
                mapping = self.lookup_column_mapping(source_table, column_name)
                if mapping and (mapping.usdh_table or "").strip().upper() == target_table:
                    score += 4
                    evidence_refs.append(f"column_mapping:{source_table}.{column_name}")
                elif column_name in target_columns:
                    score += 2
                    evidence_refs.append(f"same_name_target:{target_table}.{column_name}")

            matched_rules = 0
            for rule in candidate_rules:
                if all(component.upper() in target_columns for component in rule.target_component_columns):
                    matched_rules += 1
                    score += 6
                    evidence_refs.append(f"lookup_key_rule:{rule.rule_name or f'{rule.ddm_table}.{rule.ddm_column}'}")
                else:
                    resolved = self.resolve_lookup_key_binding(source_table, rule, referenced_columns)
                    if resolved and resolved["target_table"].upper() == target_table:
                        matched_rules += 1
                        score += 6
                        evidence_refs.extend(resolved["evidence_refs"])

            if matched_rules == 0:
                continue

            if best is None or score > best["score"]:
                best = {
                    "target_table": target_table,
                    "target_schema": (schemas_by_table.get(target_table) or "ANALYTICS_DENTAL_DDZ").upper(),
                    "score": score,
                    "evidence_refs": list(dict.fromkeys(evidence_refs)),
                    "matched_rules": matched_rules,
                }

        if not best:
            return None
        return best

    def resolve_lookup_key_binding(self, lookup_table: str, rule: LookupKeyRule, referenced_columns: Optional[List[str]] = None) -> Optional[dict]:
        lookup_name = (lookup_table or "").strip().split(".")[-1].upper()
        if not lookup_name or lookup_name != rule.lookup_table.upper():
            return None

        direct_refs = []
        direct_table = None
        for component in rule.lookup_component_columns:
            mapping = self.lookup_column_mapping(lookup_name, component)
            if not mapping or _is_split_or_unavailable(mapping):
                direct_refs = []
                direct_table = None
                break
            target_table = (mapping.usdh_table or "").strip().upper()
            if direct_table and target_table != direct_table:
                direct_refs = []
                direct_table = None
                break
            direct_table = target_table
            direct_refs.append({
                "column": (mapping.usdh_column or "").strip().upper(),
                "table": target_table,
                "schema": mapping.usdh_schema or "ANALYTICS_DENTAL_DDZ",
                "evidence_ref": f"column_mapping:{mapping.ddm_table}.{mapping.ddm_column}",
            })

        if direct_refs and direct_table:
            return {
                "target_table": direct_table,
                "target_schema": (direct_refs[0]["schema"] or "ANALYTICS_DENTAL_DDZ").upper(),
                "lookup_target_columns": [item["column"] for item in direct_refs],
                "split_target_columns": rule.target_component_columns,
                "evidence_refs": [item["evidence_ref"] for item in direct_refs] + [f"lookup_key_rule:{rule.rule_name or f'{rule.ddm_table}.{rule.ddm_column}'}"],
                "confidence": min(0.96, max(rule.confidence, 0.9)),
                "mode": "direct_component_mapping",
            }

        target_columns_by_table: Dict[str, set] = defaultdict(set)
        schemas_by_table: Dict[str, str] = {}
        for (table_key, _), mapping in self.column_mappings.items():
            if not table_key.endswith(f".{lookup_name}") or _is_not_available(mapping.usdh_table):
                continue
            target_table = (mapping.usdh_table or "").strip().upper()
            if not target_table:
                continue
            schemas_by_table[target_table] = mapping.usdh_schema or schemas_by_table.get(target_table, "")
            for target_column in [part.strip().upper() for part in (mapping.usdh_column or "").splitlines() if part.strip() and not _is_not_available(part)]:
                target_columns_by_table[target_table].add(target_column)

        normalized_refs = {str(column).strip().upper() for column in (referenced_columns or []) if str(column).strip()}
        best = None
        for target_table, target_columns in target_columns_by_table.items():
            if not all(component.upper() in target_columns for component in rule.target_component_columns):
                continue
            score = 6
            evidence_refs = [f"lookup_key_rule:{rule.rule_name or f'{rule.ddm_table}.{rule.ddm_column}'}"]
            for column_name in normalized_refs:
                mapping = self.lookup_column_mapping(lookup_name, column_name)
                if mapping and (mapping.usdh_table or "").strip().upper() == target_table:
                    score += 3
                    evidence_refs.append(f"column_mapping:{lookup_name}.{column_name}")
                elif column_name in target_columns:
                    score += 1
                    evidence_refs.append(f"same_name_target:{target_table}.{column_name}")
            if best is None or score > best["score"]:
                best = {
                    "target_table": target_table,
                    "target_schema": (schemas_by_table.get(target_table) or "ANALYTICS_DENTAL_DDZ").upper(),
                    "lookup_target_columns": list(rule.target_component_columns),
                    "split_target_columns": list(rule.target_component_columns),
                    "evidence_refs": list(dict.fromkeys(evidence_refs)),
                    "confidence": max(rule.confidence, 0.78),
                    "mode": "target_component_coverage",
                    "score": score,
                }
        if not best:
            return None
        best.pop("score", None)
        return best

    def lookup_target_entity(self, target_table: str) -> Optional[TargetEntityRegistryEntry]:
        normalized = (target_table or "").strip().split(".")[-1].upper()
        entity_id = self.target_entity_index.get(normalized)
        if not entity_id:
            return None
        return self.target_entity_registry.get(entity_id)

    def lookup_join_path(self, from_table: str, to_table: str) -> Optional[JoinPathRegistryEntry]:
        from_entity = self._entity_id_for_table(from_table)
        to_entity = self._entity_id_for_table(to_table)
        direct = self.join_path_registry.get(f"path:{from_entity}->{to_entity}")
        if direct:
            return direct
        return self.join_path_registry.get(f"path:{to_entity}->{from_entity}")

    def candidate_join_columns(self, table_ref: str) -> List[str]:
        normalized = (table_ref or "").strip().split(".")[-1].upper()
        if not normalized:
            return []
        scored: Counter[str] = Counter()

        key_def = self._key_definition_for_table(normalized)
        if key_def:
            if key_def.composite_key:
                scored[key_def.composite_key.upper()] += 6
            for natural_key in key_def.natural_keys:
                if natural_key:
                    scored[natural_key.upper()] += 5

        for join_rule in self.table_joins:
            left_table = join_rule.table1.split(".")[-1].upper()
            right_table = join_rule.table2.split(".")[-1].upper()
            if left_table == normalized:
                for column in self._columns_from_join_condition(join_rule.join_condition, "T1"):
                    scored[column] += 4
            if right_table == normalized:
                for column in self._columns_from_join_condition(join_rule.join_condition, "T2"):
                    scored[column] += 4

        for mapping in self.column_mappings.values():
            if (mapping.usdh_table or "").strip().upper() != normalized:
                continue
            if "\n" in (mapping.usdh_column or ""):
                continue
            column_name = (mapping.usdh_column or "").strip().upper()
            if column_name and _looks_like_join_key_name(column_name):
                scored[column_name] += 3

        return [column for column, _ in sorted(scored.items(), key=lambda item: (-item[1], item[0]))]

    def infer_shared_key_join(self, from_table: str, to_table: str) -> Optional[dict]:
        left_columns = self.candidate_join_columns(from_table)
        right_columns = self.candidate_join_columns(to_table)
        if not left_columns or not right_columns:
            return None

        right_set = {column.upper() for column in right_columns}
        exact_matches = [column for column in left_columns if column.upper() in right_set]
        if exact_matches:
            strongest = self._rank_join_columns(exact_matches)[:2]
            return {
                "predicates": [(column, column) for column in strongest],
                "evidence_refs": [f"shared_key:{column}" for column in strongest] + [f"inferred_join:{from_table}->{to_table}"],
                "confidence": 0.88 if len(strongest) == 1 else 0.91,
            }

        right_by_signature = defaultdict(list)
        for column in right_columns:
            right_by_signature[_column_signature(column)].append(column)

        alias_matches = []
        for column in left_columns:
            matches = right_by_signature.get(_column_signature(column), [])
            if matches:
                alias_matches.append((column, matches[0]))
        if alias_matches:
            strongest = self._rank_join_pairs(alias_matches)[:2]
            return {
                "predicates": strongest,
                "evidence_refs": [f"shared_key_signature:{left}->{right}" for left, right in strongest] + [f"inferred_join:{from_table}->{to_table}"],
                "confidence": 0.78 if len(strongest) == 1 else 0.82,
            }
        return None

    def _columns_from_join_condition(self, condition_sql: str, alias_token: str) -> List[str]:
        pattern = re.compile(rf"\b{re.escape(alias_token)}\.([A-Z][A-Z0-9_]*)", re.IGNORECASE)
        return [match.upper() for match in pattern.findall((condition_sql or "").upper())]

    def _rank_join_columns(self, columns: List[str]) -> List[str]:
        return sorted(columns, key=lambda column: (-_join_key_strength(column), column.upper()))

    def _rank_join_pairs(self, pairs: List[Tuple[str, str]]) -> List[Tuple[str, str]]:
        return sorted(
            pairs,
            key=lambda item: (
                -max(_join_key_strength(item[0]), _join_key_strength(item[1])),
                item[0].upper(),
                item[1].upper(),
            ),
        )

    def query_consistency_findings(self, query_tables: List[str]) -> List[ConsistencyFinding]:
        if not query_tables:
            return []
        query_names = {table.split(".")[-1].upper() for table in query_tables}
        target_names = set()
        for table in query_names:
            mapping = self.lookup_table_mapping(table)
            if mapping and mapping.usdh_table:
                target_names.add(mapping.usdh_table.upper())
            route_rule = self.lookup_route_rule(table)
            if route_rule and route_rule.target_table:
                target_names.add(route_rule.target_table.upper())
        findings = []
        for finding in self.consistency_findings:
            subject_upper = finding.subject.upper()
            evidence_upper = " ".join(finding.conflicting_evidence).upper()
            if any(name in subject_upper or name in evidence_upper for name in query_names | target_names):
                finding.query_scoped = True
                findings.append(finding)
        return findings

    def equivalent_target_tables(self, target_table: str, exclude_ddm_table: str = "") -> List[str]:
        normalized = (target_table or "").strip().upper()
        excluded = (exclude_ddm_table or "").strip().upper()
        if not normalized:
            return []
        entity = self.lookup_target_entity(normalized)
        if entity and (not excluded or entity.source_ddm_table.upper() != excluded):
            equivalents = {normalized, entity.canonical_usdh_table.upper()}
            equivalents.update(table.upper() for table in entity.equivalent_usdh_tables if table)
            if entity.current_table:
                equivalents.add(entity.current_table.upper())
            if entity.history_table:
                equivalents.add(entity.history_table.upper())
            return sorted(equivalents)
        return [normalized]

    def build_context_bundle(self, query_tables: List[str], pattern_codes: List[str], overrides: Optional[dict] = None) -> dict:
        tables = []
        columns = []
        joins = []
        history_rules = []
        conflicts = []
        entity_registry = []
        join_paths = []
        lookup_key_rules = []
        split_column_rules = []
        unsupported_field_rules = []
        consistency = []
        for table in query_tables:
            mapping = self.lookup_table_mapping(table)
            if mapping:
                tables.append(to_dict(mapping))
            history_rule = self.lookup_history_rule(table)
            if history_rule:
                history_rules.append(to_dict(history_rule))
            table_name = table.split(".")[-1].upper()
            for (table_key, _), column_mapping in self.column_mappings.items():
                if table_key.endswith(f".{table_name}"):
                    columns.append(to_dict(column_mapping))
            for (conflict_table, conflict_column), candidates in self.mapping_conflicts.items():
                if conflict_table == table_name:
                    conflicts.append({
                        "ddm_table": conflict_table,
                        "ddm_column": conflict_column,
                        "candidate_targets": [f"{item.usdh_table}.{item.usdh_column}" for item in candidates],
                    })
            entity = self.lookup_target_entity(mapping.usdh_table if mapping else table_name)
            if entity:
                entity_registry.append(to_dict(entity))
            for rule in self.lookup_rules_for_lookup_table(table_name):
                lookup_key_rules.append(to_dict(rule))
            for rule in self.lookup_key_rules.values():
                if rule.ddm_table.upper() == table_name:
                    lookup_key_rules.append(to_dict(rule))
            for rule in self.split_column_rules.values():
                if rule.ddm_table.upper() == table_name:
                    split_column_rules.append(to_dict(rule))
            for rule in self.unsupported_field_rules.values():
                if rule.ddm_table.upper() == table_name:
                    unsupported_field_rules.append(to_dict(rule))
        for index, table1 in enumerate(query_tables):
            for table2 in query_tables[index + 1:]:
                join_rule = self.get_join_rule(table1, table2)
                if join_rule:
                    joins.append(to_dict(join_rule))
                left_mapping = self.lookup_table_mapping(table1)
                right_mapping = self.lookup_table_mapping(table2)
                if left_mapping and right_mapping:
                    join_path = self.lookup_join_path(left_mapping.usdh_table, right_mapping.usdh_table)
                    if join_path:
                        join_paths.append(to_dict(join_path))
        patterns = [to_dict(pattern) for pattern in self.patterns if any(code in pattern.name.lower() or code in pattern.category.lower() for code in pattern_codes)]
        supplemental_rules = {
            "route_rules": [],
            "derived_rules": [],
            "unsupported_field_rules": [],
        }
        query_table_names = {table.split(".")[-1].upper() for table in query_tables}
        for key, rule in {**self.workbook_route_rules, **self.supplemental_route_rules}.items():
            if key.split(".")[-1].upper() in query_table_names:
                supplemental_rules["route_rules"].append(to_dict(rule))
        for key, rule in {**self.workbook_derived_rules, **self.supplemental_column_rules}.items():
            if key.split(".")[0].upper() in query_table_names:
                supplemental_rules["derived_rules"].append(to_dict(rule))
        for key, rule in {**self.workbook_unsupported_rules, **self.supplemental_unsupported_rules}.items():
            if key.split(".")[0].upper() in query_table_names:
                supplemental_rules["unsupported_field_rules"].append(to_dict(rule))
        consistency = [to_dict(item) for item in self.query_consistency_findings(query_tables)]
        return {
            "tables": tables,
            "columns": columns[:120],
            "joins": joins,
            "history_rules": history_rules,
            "patterns": patterns[:20],
            "examples": [to_dict(example) for example in self.examples[:6]],
            "conflicts": conflicts,
            "target_entity_registry": entity_registry[:20],
            "join_path_registry": join_paths[:20],
            "lookup_key_rules": lookup_key_rules[:20],
            "split_column_rules": split_column_rules[:20],
            "unsupported_field_rules": unsupported_field_rules[:20],
            "consistency_findings": consistency[:20],
            "overrides": overrides or {},
            "supplemental_rules": supplemental_rules,
        }

    def get_stats(self) -> dict:
        unique_columns = {mapping.ddm_column for mapping in self.column_mappings.values()}
        return {
            "version": self.version,
            "table_mappings": len(self.table_mappings),
            "column_mappings": len(self.column_mappings),
            "unique_columns": len(unique_columns),
            "enumerations": len(self.enumerations),
            "patterns": len(self.patterns),
            "history_rules": len(self.history_rules),
            "table_keys": len(self.table_keys),
            "table_joins": len(self.table_joins),
            "examples": len(self.examples),
            "mapping_conflicts": len(self.mapping_conflicts),
            "workbook_route_rules": len(self.workbook_route_rules),
            "workbook_derived_rules": len(self.workbook_derived_rules),
            "workbook_lookup_rules": len(self.workbook_lookup_rules),
            "workbook_split_rules": len(self.workbook_split_rules),
            "workbook_unsupported_rules": len(self.workbook_unsupported_rules),
            "supplemental_route_rules": len(self.supplemental_route_rules),
            "supplemental_column_rules": len(self.supplemental_column_rules),
            "supplemental_lookup_rules": len(self.supplemental_lookup_rules),
            "supplemental_split_rules": len(self.supplemental_split_rules),
            "supplemental_unsupported_rules": len(self.supplemental_unsupported_rules),
            "supplemental_target_entities": len(self.supplemental_target_entities),
            "supplemental_join_paths": len(self.supplemental_join_paths),
            "target_entity_registry": len(self.target_entity_registry),
            "join_path_registry": len(self.join_path_registry),
            "lookup_key_rules": len(self.lookup_key_rules),
            "split_column_rules": len(self.split_column_rules),
            "unsupported_field_rules": len(self.unsupported_field_rules),
            "consistency_findings": len(self.consistency_findings),
            "warnings": list(self.load_warnings),
            "errors": list(self.load_errors),
            "valid": not self.load_errors,
            "sheets": list(self.raw_sheets.keys()),
            "source": self.source_path,
        }

    def get_registry_snapshot(self) -> dict:
        return {
            "target_entities": [to_dict(entry) for entry in self.target_entity_registry.values()],
            "join_paths": [to_dict(entry) for entry in self.join_path_registry.values()],
            "lookup_key_rules": [to_dict(entry) for entry in self.lookup_key_rules.values()],
            "split_column_rules": [to_dict(entry) for entry in self.split_column_rules.values()],
            "unsupported_field_rules": [to_dict(entry) for entry in self.unsupported_field_rules.values()],
            "consistency_findings": [to_dict(entry) for entry in self.consistency_findings],
        }

    def known_usdh_tables(self) -> set:
        tables = {mapping.usdh_table.upper() for mapping in self.table_mappings.values() if mapping.usdh_table}
        tables.update({mapping.usdh_table.upper() for mapping in self.column_mappings.values() if mapping.usdh_table})
        tables.update({rule.target_table.upper() for rule in self.workbook_route_rules.values() if rule.target_table})
        tables.update({rule.target_table.upper() for rule in self.supplemental_route_rules.values() if rule.target_table})
        tables.update({rule.target_table.upper() for rule in self.workbook_derived_rules.values() if rule.target_table})
        tables.update({rule.target_table.upper() for rule in self.supplemental_column_rules.values() if rule.target_table})
        tables.update({rule.target_table.upper() for rule in self.lookup_key_rules.values() if rule.target_table})
        tables.update({rule.target_table.upper() for rule in self.split_column_rules.values() if rule.target_table})
        for entry in self.supplemental_target_entities.values():
            tables.add(entry.canonical_usdh_table.upper())
            tables.update(table.upper() for table in entry.equivalent_usdh_tables if table)
        return tables


def _looks_like_join_key_name(column_name: str) -> bool:
    normalized = (column_name or "").strip().upper()
    return any(token in normalized for token in ["KEY", "BUS", "HASH", "ID", "NUM", "SEQ"])


def _is_not_available(value: str) -> bool:
    return (value or "").strip().lower().startswith("not available")


def _is_split_or_unavailable(mapping: ColumnMapping) -> bool:
    return "\n" in (mapping.usdh_column or "") or _is_not_available(mapping.usdh_column)


def _column_signature(column_name: str) -> Tuple[str, ...]:
    normalized = (column_name or "").strip().upper()
    if not normalized:
        return tuple()
    signature = normalized
    signature = signature.replace("CLAIM", "CLM")
    signature = signature.replace("BUSINESS", "BUS")
    signature = signature.replace("NUMBER", "NUM")
    signature = signature.replace("IDENTIFIER", "ID")
    signature = signature.replace("CUSTOMER", "CUST")
    signature = signature.replace("SUBDIVISION", "SBDIV")
    signature = signature.replace("REPORT", "RPT")
    tokens = [token for token in re.split(r"[^A-Z0-9]+|_", signature) if token]
    return tuple(tokens)


def _semantic_tokens(value: str) -> set:
    normalized = (value or "").strip().upper()
    if not normalized:
        return set()
    normalized = normalized.replace("GROUP", "GRP")
    normalized = normalized.replace("BRANCH", "BR")
    normalized = normalized.replace("FIRST", "FRST")
    normalized = normalized.replace("LAST", "LST")
    normalized = normalized.replace("STATE", "ST")
    normalized = normalized.replace("SUBDIV", "SBDIV")
    normalized = normalized.replace("SUB_DIV", "SBDIV")
    normalized = normalized.replace("SUBDIVISION", "SBDIV")
    normalized = normalized.replace("PHONE", "TEL")
    normalized = normalized.replace("INITIAL", "INIT")
    normalized = normalized.replace("UNIQUE", "UNQ")
    tokens = [token for token in re.split(r"[^A-Z0-9]+|_", normalized) if token and token not in {"VAR", "TO", "CHAR", "RTRIM", "LTRIM", "TRIM", "KEY", "NUM", "ID"}]
    return set(tokens)


def _best_lookup_component_match(token: str, available: List[str]) -> Optional[str]:
    token_terms = _semantic_tokens(token)
    if not token_terms:
        return None
    best = None
    best_score = None
    for candidate in available:
        candidate_terms = _semantic_tokens(candidate)
        overlap = len(token_terms & candidate_terms)
        if overlap <= 0:
            continue
        key_bonus = 1 if any(marker in candidate.upper() for marker in ["KEY", "NUM", "ID"]) else 0
        extra_terms = len(candidate_terms - token_terms)
        score = (overlap, key_bonus, -extra_terms, -len(candidate_terms))
        if best_score is None or score > best_score:
            best = candidate
            best_score = score
    return best


def _split_csv_tokens(raw_value: str) -> List[str]:
    text = str(raw_value or "").replace("\n", ",")
    return [part.strip().upper() for part in text.split(",") if part.strip()]


def _extract_lookup_table_name(comments: str) -> str:
    text = (comments or "").upper()
    if not text:
        return ""
    patterns = [
        r"FETCHED\s+FROM\s+([A-Z][A-Z0-9_]+)\s+TABLE",
        r"LKP\.LKP_([A-Z][A-Z0-9_]+)_KEY",
        r"LKP_([A-Z][A-Z0-9_]+)_KEY",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(1).upper()
    return ""


def _extract_lookup_component_columns(comments: str) -> List[str]:
    text = (comments or "").upper()
    if not text:
        return []
    candidates: List[str] = []
    lookup_marker = re.search(r"LKP(?:\.LKP)?_[A-Z0-9_]+_KEY\s*\(", text)
    if lookup_marker:
        snippet = text[lookup_marker.start(): lookup_marker.start() + 320]
        snippet = snippet.splitlines()[0]
        candidates.extend(re.findall(r"[A-Z][A-Z0-9_]*", snippet))
    if not candidates:
        lookup_call = re.search(r"LKP(?:\.LKP)?_[A-Z0-9_]+_KEY\s*\((.*?)\)", text, re.DOTALL)
        if lookup_call:
            candidates.extend(re.findall(r"[A-Z][A-Z0-9_]*", lookup_call.group(1)))
    if not candidates:
        condition_match = re.search(r"LOOKUP\s+CONDITION\s+IS\s+ON\s+([A-Z0-9_,\s]+)", text)
        if condition_match:
            candidates.extend(re.findall(r"[A-Z][A-Z0-9_]*", condition_match.group(1)))
    allowed = []
    ignored = {
        "LOOKUP", "CONDITION", "IS", "ON", "FETCHED", "FROM", "TABLE", "IN", "DDM", "LKP",
        "RTRIM", "LTRIM", "TRIM", "TO_CHAR", "CHAR", "AND", "OR", "NOT", "NULL",
    }
    for candidate in candidates:
        if candidate in ignored or candidate.startswith("LKP_"):
            continue
        allowed.append(candidate)
    return list(dict.fromkeys(allowed))


def _join_key_strength(column_name: str) -> int:
    normalized = (column_name or "").strip().upper()
    strength = 0
    if "BUS" in normalized and "KEY" in normalized:
        strength += 6
    if "HASH" in normalized and "KEY" in normalized:
        strength += 5
    if normalized.endswith("_KEY_ID") or normalized.endswith("_BUS_KEY_ID"):
        strength += 4
    if "KEY" in normalized:
        strength += 2
    if "ID" in normalized:
        strength += 1
    return strength
