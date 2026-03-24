"""
SQL parser and discovery dossier builder.
"""
from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional

import sqlglot
from sqlglot import exp
from sqlglot.optimizer.scope import traverse_scope

from .contracts import (
    CTEInfo,
    CaseBlock,
    DetectedPattern,
    QueryColumnRef,
    QueryDossier,
    QueryJoin,
    QueryTableRef,
    to_dict,
)
from .dialects import get_dialect_pack


def _scope_name(scope) -> str:
    parent = getattr(scope.expression, "parent", None)
    if isinstance(parent, exp.CTE):
        return parent.alias_or_name or "cte"
    return "ROOT"


def _table_sql(table_expr: exp.Table) -> str:
    db = table_expr.db
    return f"{db}.{table_expr.name}" if db else table_expr.name


def _preview(sql: str, max_len: int = 180) -> str:
    compact = re.sub(r"\s+", " ", sql).strip()
    if len(compact) <= max_len:
        return compact
    return compact[: max_len - 3] + "..."


def _candidate_reference_names(alias: str, left: object, source: object) -> List[str]:
    candidates: List[str] = []

    def _append(value: object) -> None:
        text = str(value or "").strip()
        if text and text not in candidates:
            candidates.append(text)

    _append(alias)
    if isinstance(left, exp.Table):
        _append(left.name)
        _append(_table_sql(left))
        _append(left.alias_or_name)
    elif hasattr(left, "alias_or_name"):
        _append(getattr(left, "alias_or_name", ""))

    source_expression = getattr(source, "expression", None)
    if isinstance(source_expression, exp.Table):
        _append(source_expression.name)
        _append(_table_sql(source_expression))
        _append(source_expression.alias_or_name)
    elif hasattr(source_expression, "alias_or_name"):
        _append(getattr(source_expression, "alias_or_name", ""))

    parent = getattr(source_expression, "parent", None)
    if isinstance(parent, exp.CTE):
        _append(parent.alias_or_name)

    return candidates


def _resolve_non_physical_source(alias: str, left: object, source: object, cte_names: Iterable[str]) -> tuple[str, bool]:
    known_ctes = {str(name).upper() for name in cte_names}
    candidates = _candidate_reference_names(alias, left, source)
    for candidate in candidates:
        if candidate.upper() in known_ctes:
            return candidate, True
    return (candidates[0] if candidates else alias), False


def build_query_dossier(sql_text: str, filename: Optional[str] = None, dialect_pack_name: str = "db2_ddm") -> QueryDossier:
    pack = get_dialect_pack(dialect_pack_name)
    normalized_sql = pack.normalize_for_parse(sql_text)
    statement = sqlglot.parse_one(normalized_sql, read=pack.parser_dialect, error_level="ignore")
    if statement is None:
        raise ValueError("Unable to parse SQL into an AST")

    ctes: Dict[str, CTEInfo] = {}
    for cte in statement.find_all(exp.CTE):
        name = cte.alias_or_name
        ctes[name.upper()] = CTEInfo(
            name=name,
            line_count=len(cte.this.sql().splitlines()),
            sql=cte.this.sql(pretty=True),
        )

    table_refs: Dict[tuple, QueryTableRef] = {}
    column_refs: List[QueryColumnRef] = []
    joins: List[QueryJoin] = []

    for scope in traverse_scope(statement):
        scope_name = _scope_name(scope)
        selected_sources = getattr(scope, "selected_sources", {})
        physical_aliases = []

        for alias, (left, source) in selected_sources.items():
            is_physical = isinstance(source, exp.Table)
            if is_physical:
                full_name = _table_sql(source)
                if full_name.upper() == "SYSIBM.SYSDUMMY1":
                    continue
                physical_aliases.append(alias)
                key = (scope_name, alias, full_name)
                table_refs[key] = QueryTableRef(
                    full_name=full_name,
                    schema=(source.db or ""),
                    table=source.name,
                    alias=alias,
                    scope_name=scope_name,
                    is_physical=True,
                    is_cte_reference=False,
                )
            else:
                source_name, is_cte_reference = _resolve_non_physical_source(alias, left, source, ctes.keys())
                key = (scope_name, alias, source_name)
                table_refs[key] = QueryTableRef(
                    full_name=source_name,
                    schema="",
                    table=source_name,
                    alias=alias,
                    scope_name=scope_name,
                    is_physical=False,
                    is_cte_reference=True,
                )

        for column in scope.columns:
            resolved_table = None
            if column.table and column.table in selected_sources:
                source = selected_sources[column.table][1]
                if isinstance(source, exp.Table):
                    resolved_table = _table_sql(source)
            elif len(physical_aliases) == 1:
                source = selected_sources[physical_aliases[0]][1]
                if isinstance(source, exp.Table):
                    resolved_table = _table_sql(source)

            column_refs.append(QueryColumnRef(
                table_alias=column.table,
                column=column.name.upper(),
                resolved_table=resolved_table,
                scope_name=scope_name,
                expression_sql=column.sql(),
                is_unqualified=not bool(column.table),
            ))

        for join in scope.expression.find_all(exp.Join):
            table_expr = join.this if isinstance(join.this, exp.Table) else None
            if not table_expr:
                continue
            joins.append(QueryJoin(
                join_type=(join.side or "INNER").upper(),
                table=_table_sql(table_expr),
                alias=table_expr.alias_or_name,
                condition_sql=join.args.get("on").sql() if join.args.get("on") else "",
                scope_name=scope_name,
            ))

    for cte in ctes.values():
        deps = []
        for table_ref in table_refs.values():
            if table_ref.scope_name == cte.name and table_ref.is_cte_reference:
                deps.append(table_ref.table)
        cte.dependencies = sorted(set(dep for dep in deps if dep.upper() != cte.name.upper()))

    final_select_dependencies = sorted(
        {
            table_ref.table
            for table_ref in table_refs.values()
            if table_ref.scope_name == "ROOT" and table_ref.is_cte_reference and table_ref.table.upper() in ctes
        }
    )

    predicates = []
    for predicate in list(statement.find_all(exp.Where)) + list(statement.find_all(exp.Having)):
        predicates.append(predicate.this.sql())

    case_blocks = []
    for index, case in enumerate(statement.find_all(exp.Case), start=1):
        when_count = len(case.args.get("ifs") or [])
        alias = case.parent.alias if isinstance(case.parent, exp.Alias) else f"CASE_BLOCK_{index}"
        case_blocks.append(CaseBlock(
            alias=alias,
            when_count=when_count,
            preview=_preview(case.sql()),
            expression_sql=case.sql(),
        ))

    dossier = QueryDossier(
        filename=filename,
        dialect_pack=pack.name,
        source_sql=sql_text,
        normalized_sql=normalized_sql,
        statement_sql=statement.sql(pretty=True),
        physical_tables=list(table_refs.values()),
        ctes=list(ctes.values()),
        final_select_dependencies=final_select_dependencies,
        columns=column_refs,
        joins=joins,
        predicates=predicates,
        case_blocks=case_blocks,
        parameters=pack.extract_parameters(sql_text),
        source_functions=pack.detect_source_functions(sql_text),
        detected_patterns=_detect_patterns(sql_text),
        line_count=len(sql_text.strip().splitlines()),
    )
    dossier.complexity = compute_complexity(dossier)
    return dossier


def _detect_patterns(sql_text: str) -> List[DetectedPattern]:
    patterns = []
    if re.search(r"\bCUR_REC_IND\b", sql_text, flags=re.IGNORECASE):
        patterns.append(DetectedPattern(
            code="cur_rec_indicator",
            label="Current vs history routing",
            severity="high",
            evidence="CUR_REC_IND present in source SQL",
            requires_llm=False,
        ))
    if re.search(r"MAX\s*\([^)]*CLM_INFO_KEY_ID", sql_text, flags=re.IGNORECASE):
        patterns.append(DetectedPattern(
            code="history_max_key_id",
            label="Latest claim version pattern",
            severity="high",
            evidence="MAX(CLM_INFO_KEY_ID) detected",
            requires_llm=True,
        ))
    if re.search(r"MIN\s*\([^)]*CLM_INFO_KEY_ID", sql_text, flags=re.IGNORECASE):
        patterns.append(DetectedPattern(
            code="history_min_key_id",
            label="Earliest claim version pattern",
            severity="high",
            evidence="MIN(CLM_INFO_KEY_ID) detected",
            requires_llm=True,
        ))
    if re.search(r"\bMCR_RSN_CD\b", sql_text, flags=re.IGNORECASE):
        patterns.append(DetectedPattern(
            code="split_column_mapping",
            label="Split-column mapping",
            severity="high",
            evidence="MCR_RSN_CD appears in source SQL",
            requires_llm=False,
        ))
    if re.search(r"\bPRVD_KEY_ID\b", sql_text, flags=re.IGNORECASE) and re.search(r"\bPRVD_KEY_(TEL_NUM|ST_CD|LST_NM|FRST_NM_INIT|UNQ_NUM)\b", sql_text, flags=re.IGNORECASE):
        patterns.append(DetectedPattern(
            code="provider_composite_key",
            label="Provider composite key lookup",
            severity="high",
            evidence="Provider key component columns appear in source SQL",
            requires_llm=True,
        ))
    if re.search(r"\bCLM_HOW_PRCSD_CD\b|\bCLM_STTS_CD\b|\bCLM_ORTH_PY_IND\b", sql_text, flags=re.IGNORECASE):
        patterns.append(DetectedPattern(
            code="enum_filter",
            label="Enum-heavy filter logic",
            severity="medium",
            evidence="Known coded enum columns appear in filters or CASE blocks",
            requires_llm=False,
        ))
    return patterns


def compute_complexity(dossier: QueryDossier) -> dict:
    score = 0.0
    score += min(dossier.line_count / 50, 5)
    score += len(dossier.ctes) * 0.7
    score += len(dossier.case_blocks) * 0.4
    score += len(dossier.joins) * 0.4
    score += len(dossier.detected_patterns) * 0.8
    score += len(dossier.parameters) * 0.2
    score += len(dossier.source_functions) * 0.2
    level = "LOW"
    color = "#2d6a4f"
    if score > 6:
        level = "HIGH"
        color = "#e63946"
    elif score > 3:
        level = "MEDIUM"
        color = "#e9c46a"
    return {"level": level, "score": round(score, 1), "color": color}


def _public_table_list(dossier: QueryDossier) -> List[str]:
    tables = [table.full_name for table in dossier.physical_tables if table.is_physical]
    return sorted(dict.fromkeys(tables))


def _public_column_list(dossier: QueryDossier) -> List[str]:
    columns = [column.column for column in dossier.columns if column.resolved_table]
    return sorted(dict.fromkeys(columns))


def serialize_dossier(dossier: QueryDossier) -> dict:
    return {
        "filename": dossier.filename,
        "dialect_pack": dossier.dialect_pack,
        "tables": _public_table_list(dossier),
        "physical_tables": [to_dict(item) for item in dossier.physical_tables if item.is_physical],
        "ctes": [to_dict(item) for item in dossier.ctes],
        "final_select_dependencies": dossier.final_select_dependencies,
        "columns": _public_column_list(dossier),
        "column_refs": [to_dict(item) for item in dossier.columns],
        "joins": [to_dict(item) for item in dossier.joins],
        "predicates": dossier.predicates,
        "case_blocks": [to_dict(item) for item in dossier.case_blocks],
        "parameters": dossier.parameters,
        "db2_functions": dossier.source_functions,
        "detected_patterns": [to_dict(item) for item in dossier.detected_patterns],
        "complexity": dossier.complexity,
        "line_count": dossier.line_count,
        "coverage": dossier.coverage,
        "statement_sql": dossier.statement_sql,
    }


def parse_sql(sql_text: str, filename: Optional[str] = None, dialect_pack_name: str = "db2_ddm") -> dict:
    dossier = build_query_dossier(sql_text, filename=filename, dialect_pack_name=dialect_pack_name)
    return serialize_dossier(dossier)


def _iter_business_columns(dossier: QueryDossier) -> Iterable[QueryColumnRef]:
    for column in dossier.columns:
        if not column.resolved_table:
            continue
        if column.resolved_table.upper().startswith("SYSIBM"):
            continue
        yield column


def check_mapping_coverage(dossier_or_dict, knowledge_base) -> dict:
    if isinstance(dossier_or_dict, QueryDossier):
        dossier = dossier_or_dict
    else:
        dossier = build_query_dossier(dossier_or_dict.get("statement_sql") or dossier_or_dict.get("source_sql") or dossier_or_dict.get("normalized_sql") or "")
        dossier.coverage = dossier_or_dict.get("coverage", {})

    mapped = []
    unmapped = []
    seen = set()

    for column in _iter_business_columns(dossier):
        key = (column.resolved_table, column.column)
        if key in seen:
            continue
        seen.add(key)
        mapping = knowledge_base.lookup_column_mapping(column.resolved_table, column.column)
        if mapping:
            mapped.append({
                "ddm": f"{mapping.ddm_table}.{mapping.ddm_column}",
                "usdh": f"{mapping.usdh_table}.{mapping.usdh_column}",
                "comments": mapping.comments,
            })
        else:
            unmapped.append(f"{column.resolved_table.split('.')[-1]}.{column.column}")

    total = len(mapped) + len(unmapped)
    coverage_pct = round((len(mapped) / total * 100) if total else 0.0, 1)
    return {
        "total": total,
        "mapped": len(mapped),
        "unmapped_count": len(unmapped),
        "unmapped_columns": sorted(unmapped),
        "mapped_columns": mapped,
        "coverage_pct": coverage_pct,
    }

