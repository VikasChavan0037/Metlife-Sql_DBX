"""
Dialect-pack helpers for DB2/DDM source SQL.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List


@dataclass(frozen=True)
class DialectPack:
    name: str
    source_name: str
    target_name: str
    parser_dialect: str = ""
    prompt_families: List[str] = field(default_factory=list)

    def normalize_for_parse(self, sql_text: str) -> str:
        sql = sql_text.replace("\r\n", "\n")
        sql = re.sub(r"WITH\s+UR\s*;?\s*$", "", sql, flags=re.IGNORECASE | re.MULTILINE)
        sql = re.sub(r"\bCURRENT\s+DATE\b", "CURRENT_DATE", sql, flags=re.IGNORECASE)
        sql = re.sub(r"\bCURRENT\s+TIMESTAMP\b", "CURRENT_TIMESTAMP", sql, flags=re.IGNORECASE)
        sql = re.sub(r":([A-Za-z_][A-Za-z0-9_]*)", r"PARAM_\1", sql)
        return sql

    def normalize_for_translation(self, sql_text: str) -> str:
        sql = sql_text
        sql = re.sub(r"WITH\s+UR\s*;?\s*$", "", sql, flags=re.IGNORECASE | re.MULTILINE)
        sql = re.sub(r"FETCH\s+FIRST\s+(\d+)\s+ROWS?\s+ONLY", r"LIMIT \1", sql, flags=re.IGNORECASE)
        return sql

    def extract_parameters(self, sql_text: str) -> List[str]:
        return sorted(set(re.findall(r":([A-Za-z_][A-Za-z0-9_]*)", sql_text)))

    def detect_source_functions(self, sql_text: str) -> List[Dict[str, int]]:
        patterns = {
            "CHAR()": r"\bCHAR\s*\(",
            "LTRIM(RTRIM())": r"\bLTRIM\s*\(\s*RTRIM\s*\(",
            "SUBSTR()": r"\bSUBSTR\s*\(",
            "SYSIBM.SYSDUMMY1": r"SYSIBM\.SYSDUMMY1",
            "FETCH FIRST": r"FETCH\s+FIRST\s+\d+\s+ROW",
            "CURRENT DATE": r"\bCURRENT\s+DATE\b",
            "CURRENT TIMESTAMP": r"\bCURRENT\s+TIMESTAMP\b",
            "CONCAT ||": r"\|\|",
            "COALESCE()": r"\bCOALESCE\s*\(",
        }
        found = []
        for label, pattern in patterns.items():
            count = len(re.findall(pattern, sql_text, flags=re.IGNORECASE))
            if count:
                found.append({"function": label, "count": count})
        return found


DB2_DDM_PACK = DialectPack(
    name="db2_ddm",
    source_name="DB2 / DDM",
    target_name="Databricks SQL",
    parser_dialect="",
    prompt_families=[
        "history_versioned_claim_logic",
        "provider_lookup_composite_keys",
        "aggregation_report_queries",
        "enum_heavy_filters",
        "split_derived_column_mapping",
    ],
)


_DIALECT_PACKS = {DB2_DDM_PACK.name: DB2_DDM_PACK}


def get_dialect_pack(name: str = "db2_ddm") -> DialectPack:
    return _DIALECT_PACKS.get(name, DB2_DDM_PACK)
