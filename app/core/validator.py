"""
Validation and diff helpers.
"""
from __future__ import annotations

import re
from typing import Iterable, Optional

import sqlglot
from sqlglot import exp


def validate_syntax(sql_text: str) -> dict:
    errors = []
    warnings = []
    try:
        parsed = sqlglot.parse(sql_text, read="databricks", error_level="ignore")
        if not parsed or all(statement is None for statement in parsed):
            errors.append("SQL could not be parsed by the Databricks dialect parser.")
        if "SYSIBM" in sql_text.upper():
            warnings.append("SYSIBM reference remains in the converted SQL.")
        if re.search(r"\bFETCH\s+FIRST\b", sql_text, flags=re.IGNORECASE):
            warnings.append("FETCH FIRST remains in the converted SQL; Databricks expects LIMIT.")
        if re.search(r"\bPARAM_[A-Z0-9_]+\b", sql_text):
            warnings.append("Unresolved normalized parameter placeholders remain in the converted SQL.")
    except sqlglot.errors.ParseError as exc:
        errors.append(f"Syntax error: {exc}")
    except Exception as exc:
        errors.append(f"Validation error: {exc}")
    return {"valid": not errors, "errors": errors, "warnings": warnings}


def validate_schema(sql_text: str, knowledge_base) -> dict:
    found = []
    not_found = []
    warnings = []
    try:
        statement = sqlglot.parse_one(sql_text, read="databricks", error_level="ignore")
    except Exception as exc:
        return {"valid": False, "found": [], "not_found": [f"Parser error: {exc}"], "warnings": []}

    if statement is None:
        return {"valid": False, "found": [], "not_found": ["Could not parse converted SQL for schema validation."], "warnings": []}

    cte_names = {cte.alias_or_name.upper() for cte in statement.find_all(exp.CTE)}
    known_tables = knowledge_base.known_usdh_tables()
    table_refs = set()
    for table in statement.find_all(exp.Table):
        name = table.name.upper()
        if name in cte_names:
            continue
        table_refs.add(name)

    for table_name in sorted(table_refs):
        if table_name in known_tables or table_name.endswith("_HIST"):
            found.append(f"Table: {table_name}")
        else:
            warnings.append(f"Table {table_name} was not found in the known USDH registry.")

    if re.search(r"\bF0518DBA\b", sql_text, flags=re.IGNORECASE):
        not_found.append("Legacy DDM schema reference remains in converted SQL.")

    return {"valid": len(not_found) == 0, "found": found, "not_found": not_found, "warnings": warnings}


def generate_diff_report(original_sql: str, converted_sql: str, knowledge_base, rationalization_entries: Optional[Iterable[dict]] = None, gap_items: Optional[Iterable[dict]] = None) -> dict:
    report = {
        "table_swaps": [],
        "column_swaps": [],
        "enum_swaps": [],
        "syntax_changes": [],
        "annotations": [],
        "gaps": list(gap_items or []),
    }

    if rationalization_entries:
        for entry in rationalization_entries:
            transform_type = entry.get("transform_type")
            payload = {
                "original": entry.get("source_clause", ""),
                "converted": entry.get("target_clause", ""),
                "evidence": entry.get("evidence_refs", []),
            }
            if transform_type == "table_mapping":
                report["table_swaps"].append(payload)
            elif transform_type in {"column_mapping", "developer_override"}:
                report["column_swaps"].append(payload)
            elif transform_type == "enum_mapping":
                report["enum_swaps"].append(payload)
            else:
                report["annotations"].append({"type": transform_type, "text": payload["converted"]})
        return report

    orig_tables = set(re.findall(r"(?:FROM|JOIN)\s+([A-Za-z0-9_.]+)", original_sql, re.IGNORECASE))
    for table in orig_tables:
        mapped = knowledge_base.get_table_mapping(table)
        if mapped:
            report["table_swaps"].append({"original": table, "converted": mapped})

    if "SYSIBM.SYSDUMMY1" in original_sql.upper() and "SYSIBM.SYSDUMMY1" not in converted_sql.upper():
        report["syntax_changes"].append({"original": "SYSIBM.SYSDUMMY1", "converted": "(removed)", "description": "DB2 dummy table removed"})
    if "SUBSTR(" in original_sql.upper() and "SUBSTRING(" in converted_sql.upper():
        report["syntax_changes"].append({"original": "SUBSTR(", "converted": "SUBSTRING(", "description": "Substring function modernized"})
    return report
