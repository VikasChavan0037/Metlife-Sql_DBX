"""
Deterministic synthetic testing engine.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Dict, List, Optional

import duckdb
import pandas as pd

from .contracts import ExecutionCheck
from .sql_parser import build_query_dossier


def generate_mock_data(
    discovery: dict,
    knowledge_base,
    scenario_plan: dict | None = None,
    transformation_log: List[dict] | None = None,
    route_resolutions: List[dict] | None = None,
    converted_sql: str | None = None,
):
    tables = discovery.get("tables") or [ref["full_name"] for ref in discovery.get("physical_tables", [])]
    column_refs = discovery.get("column_refs", [])
    columns_by_table = defaultdict(set)
    route_targets = _route_targets_by_source(route_resolutions)
    route_target_refs = _route_target_refs_by_source(route_resolutions)
    target_columns_by_table = _target_columns_from_sql(converted_sql)
    for ref in column_refs:
        resolved = ref.get("resolved_table")
        if resolved:
            columns_by_table[resolved.split(".")[-1].upper()].add(ref["column"].upper())

    ddm_tables = {}
    usdh_tables = {}
    scenario_targets = _scenario_required_tables(scenario_plan)
    for table_ref in tables:
        table_name = table_ref.split(".")[-1].upper()
        used_columns = columns_by_table.get(table_name, set())
        rows = _seed_table_rows(table_name, used_columns, knowledge_base, scenario_plan, transformation_log)
        rows = _fill_missing_columns(rows, used_columns, knowledge_base, table_name)
        rows = _apply_scenario_plan(rows, table_name, scenario_plan, transformation_log, knowledge_base, used_columns)
        ddm_df = _coerce_temporal_columns(pd.DataFrame(rows))
        ddm_tables[table_ref] = ddm_df

        target_tables = _collect_target_tables(table_ref, table_name, columns_by_table.get(table_name, set()), knowledge_base, scenario_targets)
        for route_target in route_target_refs.get(table_name, []):
            if route_target not in target_tables:
                target_tables.append(route_target)
        active_targets = route_targets.get(table_name, set())
        for target_table in target_tables:
            target_name = target_table.split(".")[-1].upper()
            usdh_payload = _map_ddm_to_usdh(
                ddm_df,
                knowledge_base,
                table_name,
                target_table,
                preserve_source_columns=target_name in active_targets or (not active_targets and target_table == target_tables[0]),
                required_target_columns=target_columns_by_table.get(target_name, set()),
            )
            for target_name, target_df in usdh_payload.items():
                if target_df.empty and len(target_df.columns) == 0:
                    continue
                if target_name in usdh_tables:
                    usdh_tables[target_name] = _coerce_temporal_columns(pd.concat([usdh_tables[target_name], target_df], ignore_index=True))
                else:
                    usdh_tables[target_name] = target_df
    return {"ddm_tables": ddm_tables, "usdh_tables": usdh_tables}


def _coerce_temporal_columns(df: pd.DataFrame) -> pd.DataFrame:
    frame = df.copy()
    for column in frame.columns:
        column_upper = str(column).upper()
        parsed = pd.to_datetime(frame[column], errors="coerce", format="mixed")
        if parsed.isna().all():
            continue
        if column_upper.endswith("_TS") or column_upper.endswith("TIMESTAMP"):
            frame[column] = parsed
        elif column_upper.endswith("_DT") or "DATE" in column_upper:
            frame[column] = parsed.dt.date
    return frame


def _seed_table_rows(
    table_name: str,
    used_columns: set[str],
    knowledge_base,
    scenario_plan: dict | None = None,
    transformation_log: List[dict] | None = None,
) -> List[dict]:
    family = _infer_table_family(table_name, used_columns)
    if family == "claim_header":
        return _claim_header_rows()
    if family == "claim_charge":
        return _claim_charge_rows()
    if family == "provider":
        return _provider_rows()
    if family == "customer":
        return _customer_rows()
    if family == "procedure":
        return _procedure_rows()
    if family == "plan":
        return _plan_rows()
    return _generic_rows(used_columns)


def _claim_header_rows() -> List[dict]:
    return [
        {"CLM_KEY_FCN": 2001, "REC_TYP_CD": "A", "CLM_INFO_KEY_ID": 9001, "CLM_KEY_DT": "2024-01-15", "CLM_HOW_PRCSD_CD": "1", "CLM_STTS_CD": "1", "CLM_ORTH_PY_IND": "0", "CUR_REC_IND": "Y", "UPDT_DT": "2024-01-15T10:00:00", "CYCLE_DT": "2024-01-16"},
        {"CLM_KEY_FCN": 2001, "REC_TYP_CD": "B", "CLM_INFO_KEY_ID": 9000, "CLM_KEY_DT": "2023-12-15", "CLM_HOW_PRCSD_CD": "1", "CLM_STTS_CD": "1", "CLM_ORTH_PY_IND": "0", "CUR_REC_IND": "N", "UPDT_DT": "2023-12-15T10:00:00", "CYCLE_DT": "2023-12-16"},
        {"CLM_KEY_FCN": 2002, "REC_TYP_CD": "A", "CLM_INFO_KEY_ID": 9002, "CLM_KEY_DT": "2024-02-15", "CLM_HOW_PRCSD_CD": "3", "CLM_STTS_CD": "1", "CLM_ORTH_PY_IND": "2", "CUR_REC_IND": "Y", "UPDT_DT": "2024-02-15T10:00:00", "CYCLE_DT": "2024-02-16"},
        {"CLM_KEY_FCN": 2003, "REC_TYP_CD": "A", "CLM_INFO_KEY_ID": 9003, "CLM_KEY_DT": "2024-03-20", "CLM_HOW_PRCSD_CD": "1", "CLM_STTS_CD": "J", "CLM_ORTH_PY_IND": "0", "CUR_REC_IND": "Y", "UPDT_DT": "2024-03-20T10:00:00", "CYCLE_DT": "2024-03-21"},
    ]


def _claim_charge_rows() -> List[dict]:
    return [
        {"CLM_INFO_KEY_ID": 9001, "SRV_INCUR_DT": "2024-01-15", "PROC_STTS_IND": "A", "CHRG_STTS_CD": "1", "CVR_EXP_AMT": 120.0, "BEN_AMT": 90.0, "CLM_NET_PD_AMT": 80.0, "CHRG_FEE_AMT": 140.0, "PRVD_ORIG_FEE_AMT": 135.0, "ORTH_UNIT_CNT": 1, "MEC_IND": "0", "VND_ID": 3, "MCR_ACT_CD": "AB", "MCR_RSN_CD": "B1", "PRVD_KEY_ID": 3001, "PRVD_TEL_NUM": "5551111", "PRVD_PHYS_RGN_CD": "CA", "PRVD_PRTL_LST_NM": "SMITH", "PRVD_INIT_OF_GV_1_NM": "A", "PRVD_CONCAT_ID_SEQ_NUM": "001", "CUST_KEY_ID": 4001, "RPT_NUM": 101, "SBDIV_ID": 11, "CLM_BR_ID": 1, "PROC_KEY_ID": 5001, "PROC_CD": 5001, "PLN_KEY_ID": 6001, "CHRG_PLN_KEY_NUM": 7001, "PLN_CD": "PLAN_A", "UCS_CUST_NUM": 120731, "CLM_RTRN_AMT": 0.0},
        {"CLM_INFO_KEY_ID": 9002, "SRV_INCUR_DT": "2024-02-15", "PROC_STTS_IND": "A", "CHRG_STTS_CD": "4", "CVR_EXP_AMT": 250.0, "BEN_AMT": 150.0, "CLM_NET_PD_AMT": 140.0, "CHRG_FEE_AMT": 280.0, "PRVD_ORIG_FEE_AMT": 0.0, "ORTH_UNIT_CNT": 2, "MEC_IND": "1", "VND_ID": 0, "MCR_ACT_CD": "AB", "MCR_RSN_CD": None, "PRVD_KEY_ID": 3002, "PRVD_TEL_NUM": "5552222", "PRVD_PHYS_RGN_CD": "TX", "PRVD_PRTL_LST_NM": "JONES", "PRVD_INIT_OF_GV_1_NM": "B", "PRVD_CONCAT_ID_SEQ_NUM": "002", "CUST_KEY_ID": 4002, "RPT_NUM": 202, "SBDIV_ID": 22, "CLM_BR_ID": 2, "PROC_KEY_ID": 5002, "PROC_CD": 5002, "PLN_KEY_ID": 6002, "CHRG_PLN_KEY_NUM": 7002, "PLN_CD": "PLAN_B", "UCS_CUST_NUM": 100100, "CLM_RTRN_AMT": 5.0},
        {"CLM_INFO_KEY_ID": 9003, "SRV_INCUR_DT": "2024-03-20", "PROC_STTS_IND": "D", "CHRG_STTS_CD": "1", "CVR_EXP_AMT": 0.0, "BEN_AMT": 0.0, "CLM_NET_PD_AMT": 0.0, "CHRG_FEE_AMT": 100.0, "PRVD_ORIG_FEE_AMT": 80.0, "ORTH_UNIT_CNT": 1, "MEC_IND": "2", "VND_ID": 5, "MCR_ACT_CD": "NC", "MCR_RSN_CD": "A1", "PRVD_KEY_ID": 3001, "PRVD_TEL_NUM": "5551111", "PRVD_PHYS_RGN_CD": "CA", "PRVD_PRTL_LST_NM": "SMITH", "PRVD_INIT_OF_GV_1_NM": "A", "PRVD_CONCAT_ID_SEQ_NUM": "001", "CUST_KEY_ID": 4001, "RPT_NUM": 101, "SBDIV_ID": 11, "CLM_BR_ID": 1, "PROC_KEY_ID": 5003, "PROC_CD": 5003, "PLN_KEY_ID": 6001, "CHRG_PLN_KEY_NUM": 7001, "PLN_CD": "PLAN_A", "UCS_CUST_NUM": 120731, "CLM_RTRN_AMT": 0.0},
    ]


def _provider_rows() -> List[dict]:
    return [
        {"PRVD_KEY_ID": 3001, "PRVD_KEY_LST_NM": "SMITH", "PRVD_KEY_FRST_NM_INIT": "A", "PRVD_KEY_ST_CD": "CA", "PRVD_KEY_TEL_NUM": "5551111", "PRVD_KEY_UNQ_NUM": "001", "PRVD_KEY_PPO_NUM": 3, "PRVD_LST_NM": "Smith", "PRVD_FRST_NM": "Alice", "PRVD_ST_CD": "CA", "PRVD_CITY_NM": "Los Angeles", "PRVD_ALT_LOC_LN": "123 Main", "PRVD_MSC_LN": "Suite 100", "PRVD_RNC_ZIP_CD": "90001", "PRVD_ZIP_DLV_OFC_CD": "90001", "PRVD_MEC_SCHD_NUM": 200, "PPO_IND": "Y", "PPO_CANC_DT": "9999-12-31", "PPO_KEY_EFF_DT": "2020-01-01", "PRVD_TIN_ID": "TIN001", "PRVD_NPI": "NPI001", "PRVD_ARNG_NUM": 55, "PRVD_SPCL_1": "ORTHO", "PRVD_SPCL_1_PCT": 25, "PRVD_SPCL_1_PCT_DT": "2020-01-01", "PRVD_SPCL_2": "PEDO", "PRVD_SPCL_2_PCT": 10, "PRVD_SPCL_2_PCT_DT": "2020-06-01", "PRVD_SPCL_2_DT": "2020-06-01", "PRVD_TEL_AREA_CD_1": "310", "CUR_REC_IND": "Y", "UPDT_DT": "2024-01-15T10:00:00", "CYCLE_DT": "2024-01-16"},
        {"PRVD_KEY_ID": 3002, "PRVD_KEY_LST_NM": "JONES", "PRVD_KEY_FRST_NM_INIT": "B", "PRVD_KEY_ST_CD": "TX", "PRVD_KEY_TEL_NUM": "5552222", "PRVD_KEY_UNQ_NUM": "002", "PRVD_KEY_PPO_NUM": 0, "PRVD_LST_NM": "Jones", "PRVD_FRST_NM": "Bob", "PRVD_ST_CD": "TX", "PRVD_CITY_NM": "Austin", "PRVD_ALT_LOC_LN": "456 Pine", "PRVD_MSC_LN": "Bldg 2", "PRVD_RNC_ZIP_CD": "73301", "PRVD_ZIP_DLV_OFC_CD": "73301", "PRVD_MEC_SCHD_NUM": 100, "PPO_IND": "N", "PPO_CANC_DT": "9999-12-31", "PPO_KEY_EFF_DT": "2020-01-01", "PRVD_TIN_ID": "TIN002", "PRVD_NPI": "NPI002", "PRVD_ARNG_NUM": 0, "PRVD_SPCL_1": "GEN", "PRVD_SPCL_1_PCT": 0, "PRVD_SPCL_1_PCT_DT": "2020-01-01", "PRVD_SPCL_2": "SURG", "PRVD_SPCL_2_PCT": 0, "PRVD_SPCL_2_PCT_DT": "2020-06-01", "PRVD_SPCL_2_DT": "2020-06-01", "PRVD_TEL_AREA_CD_1": "512", "CUR_REC_IND": "Y", "UPDT_DT": "2024-02-15T10:00:00", "CYCLE_DT": "2024-02-16"},
    ]


def _customer_rows() -> List[dict]:
    return [
        {"CUST_KEY_ID": 4001, "CUST_NUM": 120731, "CUST_GRP_KEY_NUM": 101, "CUST_SUB_DIV_KEY_NUM": 11, "CUST_BR_KEY_NUM": 1, "UPDT_DT": "2024-01-15T10:00:00", "CYCLE_DT": "2024-01-16"},
        {"CUST_KEY_ID": 4002, "CUST_NUM": 100100, "CUST_GRP_KEY_NUM": 202, "CUST_SUB_DIV_KEY_NUM": 22, "CUST_BR_KEY_NUM": 2, "UPDT_DT": "2024-02-15T10:00:00", "CYCLE_DT": "2024-02-16"},
    ]


def _procedure_rows() -> List[dict]:
    return [
        {"PROC_KEY_ID": 5001, "PROC_CD": 5001, "TLT_PROC_KEY_CD": "D0120", "PROC_KEY_CD": "P1"},
        {"PROC_KEY_ID": 5002, "PROC_CD": 5002, "TLT_PROC_KEY_CD": "D1999", "PROC_KEY_CD": "P2"},
        {"PROC_KEY_ID": 5003, "PROC_CD": 5003, "TLT_PROC_KEY_CD": "D2740", "PROC_KEY_CD": "P3"},
    ]


def _plan_rows() -> List[dict]:
    return [
        {"PLN_KEY_ID": 6001, "ASO_IND": "1", "PLN_GRP_KEY_NUM": 101, "PLN_KEY_NUM": 7001},
        {"PLN_KEY_ID": 6002, "ASO_IND": "2", "PLN_GRP_KEY_NUM": 202, "PLN_KEY_NUM": 7002},
    ]


def _generic_rows(used_columns: set[str]) -> List[dict]:
    keys = sorted(used_columns)[:8]
    rows = []
    for index in range(1, 4):
        row = {"ROW_ID": index}
        for column in keys:
            if column.endswith("_ID") or column.endswith("_NUM") or "KEY" in column:
                row[column] = index * 100
            elif column.endswith("_DT") or "DATE" in column:
                row[column] = f"2024-01-{index:02d}"
            else:
                row[column] = f"VAL_{index}"
        rows.append(row)
    return rows


def _infer_table_family(table_name: str, used_columns: set[str]) -> str:
    columns = {column.upper() for column in used_columns}
    if {"CLM_KEY_FCN", "REC_TYP_CD", "CLM_INFO_KEY_ID"} <= columns or {"CLM_KEY_FCN", "REC_TYP_CD"} <= columns:
        return "claim_header"
    if {"SRV_INCUR_DT", "PROC_STTS_IND", "CHRG_STTS_CD"} <= columns or {"CLM_NET_PD_AMT", "CVR_EXP_AMT", "BEN_AMT"} <= columns:
        return "claim_charge"
    if {"PRVD_KEY_ID", "PRVD_ST_CD"} <= columns or {"PRVD_KEY_TEL_NUM", "PRVD_KEY_ST_CD"} <= columns:
        return "provider"
    if {"CUST_KEY_ID", "CUST_NUM"} <= columns or {"CUST_GRP_KEY_NUM", "CUST_SUB_DIV_KEY_NUM", "CUST_BR_KEY_NUM"} <= columns:
        return "customer"
    if {"PROC_KEY_ID", "TLT_PROC_KEY_CD"} <= columns or {"PROC_KEY_ID", "PROC_CD"} <= columns:
        return "procedure"
    if {"PLN_KEY_ID", "ASO_IND"} <= columns or {"PLN_GRP_KEY_NUM", "PLN_KEY_NUM"} <= columns:
        return "plan"

    normalized_name = table_name.upper()
    if "CLM" in normalized_name and "INFO" in normalized_name:
        return "claim_header"
    if "PROC" in normalized_name and "FACT" in normalized_name:
        return "claim_charge"
    if "PRVD" in normalized_name or "PROVIDER" in normalized_name:
        return "provider"
    if "CUST" in normalized_name or "CUSTOMER" in normalized_name:
        return "customer"
    if "PROC" in normalized_name:
        return "procedure"
    if "PLN" in normalized_name or "PLAN" in normalized_name:
        return "plan"
    return "generic"


def _fill_missing_columns(rows: List[dict], used_columns: set, knowledge_base, table_name: str) -> List[dict]:
    if not used_columns:
        return rows
    filled = []
    for index, row in enumerate(rows, start=1):
        new_row = dict(row)
        for column in used_columns:
            if column in new_row:
                continue
            if column.endswith("_DT") or "DATE" in column:
                new_row[column] = f"2024-01-{index:02d}"
            elif column.endswith("_AMT") or "AMT" in column:
                new_row[column] = float(index * 10)
            elif column.endswith("_CNT") or "COUNT" in column:
                new_row[column] = index
            elif column.endswith("_IND"):
                enums = knowledge_base.get_enumerations_for_column(column, table_name)
                new_row[column] = next(iter(enums.keys()), "Y") if enums else "Y"
            elif column.endswith("_ID") or column.endswith("_NUM") or "KEY" in column:
                new_row[column] = index * 100
            else:
                new_row[column] = f"VAL_{index}"
        filled.append(new_row)
    return filled


def _history_selector_mode(scenario_plan: dict | None, transform_types: set[str]) -> str:
    evidence = scenario_plan.get("source_evidence", {}) if scenario_plan else {}
    pattern_codes = set(evidence.get("patterns", []))
    if "history_min_key_id" in pattern_codes:
        return "min_selector"
    if "history_max_key_id" in pattern_codes or "history_row_number_rewrite" in transform_types:
        return "max_selector"
    return "max_selector"


def _target_columns_from_sql(converted_sql: str | None) -> Dict[str, set[str]]:
    if not converted_sql:
        return {}
    try:
        dossier = build_query_dossier(converted_sql, filename="converted.sql")
    except Exception:
        return {}
    columns_by_table: Dict[str, set[str]] = defaultdict(set)
    for column in dossier.columns:
        resolved = str(column.resolved_table or "").strip()
        if not resolved:
            continue
        columns_by_table[resolved.split(".")[-1].upper()].add(column.column.upper())
    return columns_by_table


def _scenario_required_tables(scenario_plan: dict | None) -> set[str]:
    targets = set()
    for scenario in (scenario_plan or {}).get("scenarios", []):
        for table in scenario.get("required_tables", []):
            table_name = str(table or "").strip()
            if not table_name or "." not in table_name:
                continue
            if any(token in table_name.upper() for token in ["T_DNT", "T_DENTAL", "ANALYTICS_"]):
                targets.add(table_name)
    return targets


def _route_targets_by_source(route_resolutions: List[dict] | None) -> Dict[str, set[str]]:
    targets = defaultdict(set)
    for item in route_resolutions or []:
        source_table = str(item.get("source_table", "")).split(".")[-1].upper()
        resolved_target = str(item.get("resolved_target", "")).split(".")[-1].upper()
        if source_table and resolved_target:
            targets[source_table].add(resolved_target)
    return targets


def _route_target_refs_by_source(route_resolutions: List[dict] | None) -> Dict[str, list[str]]:
    targets = defaultdict(list)
    for item in route_resolutions or []:
        source_table = str(item.get("source_table", "")).split(".")[-1].upper()
        resolved_target = str(item.get("resolved_target", "")).strip()
        if source_table and resolved_target and resolved_target not in targets[source_table]:
            targets[source_table].append(resolved_target)
    return targets


def _apply_scenario_plan(
    rows: List[dict],
    table_name: str,
    scenario_plan: dict | None,
    transformation_log: List[dict] | None,
    knowledge_base,
    used_columns: Optional[set[str]] = None,
) -> List[dict]:
    scenario_codes = {scenario.get("code") for scenario in (scenario_plan or {}).get("scenarios", [])}
    transform_types = {item.get("transform_type") for item in (transformation_log or [])}
    updated = [dict(row) for row in rows]

    family = _infer_table_family(table_name, used_columns or set(updated[0].keys() if updated else []))
    if family == "claim_header" and {"history_version_selection", "current_vs_history_rows"} & scenario_codes and updated:
        selector_mode = _history_selector_mode(scenario_plan, transform_types)
        historic = dict(updated[0])
        historic["CUR_REC_IND"] = "N"
        current_id = int(updated[0].get("CLM_INFO_KEY_ID", 9001) or 9001)
        if selector_mode == "min_selector":
            historic["CLM_INFO_KEY_ID"] = current_id + 100
        else:
            historic["CLM_INFO_KEY_ID"] = max(current_id - 1, 1)
        historic["REC_TYP_CD"] = "A"
        updated.append(historic)
    if family == "claim_charge" and {"composite_key_join", "split_target_reconstruction", "multi_target_route", "join_rule_path"} & scenario_codes:
        for row in updated:
            row.setdefault("PRVD_TEL_NUM", "5551111" if int(row.get("PRVD_KEY_ID", 0) or 0) == 3001 else "5552222")
            row.setdefault("PRVD_PHYS_RGN_CD", "CA" if int(row.get("PRVD_KEY_ID", 0) or 0) == 3001 else "TX")
            row.setdefault("PRVD_PRTL_LST_NM", "SMITH" if int(row.get("PRVD_KEY_ID", 0) or 0) == 3001 else "JONES")
            row.setdefault("PRVD_INIT_OF_GV_1_NM", "A" if int(row.get("PRVD_KEY_ID", 0) or 0) == 3001 else "B")
            row.setdefault("PRVD_CONCAT_ID_SEQ_NUM", "001" if int(row.get("PRVD_KEY_ID", 0) or 0) == 3001 else "002")
            row.setdefault("RPT_NUM", 101 if int(row.get("CUST_KEY_ID", 0) or 0) == 4001 else 202)
            row.setdefault("SBDIV_ID", 11 if int(row.get("CUST_KEY_ID", 0) or 0) == 4001 else 22)
            row.setdefault("CLM_BR_ID", 1 if int(row.get("CUST_KEY_ID", 0) or 0) == 4001 else 2)
            row.setdefault("CHRG_PLN_KEY_NUM", 7001 if int(row.get("PLN_KEY_ID", 0) or 0) == 6001 else 7002)
    if family == "claim_charge" and "enum_translation" in scenario_codes:
        enum_column = "MEC_IND" if any("MEC_IND" in row for row in updated) else ""
        if enum_column:
            enums = knowledge_base.get_enumerations_for_column(enum_column, table_name)
            if enums:
                enum_values = list(enums.keys())
                for index, row in enumerate(updated):
                    row[enum_column] = enum_values[index % len(enum_values)]
    if family == "provider" and ("composite_key_join" in scenario_codes or "composite_key_join_rewrite" in transform_types):
        for row in updated:
            row.setdefault("PRVD_KEY_TEL_NUM", "5551111" if int(row.get("PRVD_KEY_ID", 0) or 0) == 3001 else "5552222")
            row.setdefault("PRVD_KEY_ST_CD", "CA" if int(row.get("PRVD_KEY_ID", 0) or 0) == 3001 else "TX")
            row.setdefault("PRVD_KEY_LST_NM", "SMITH" if int(row.get("PRVD_KEY_ID", 0) or 0) == 3001 else "JONES")
            row.setdefault("PRVD_KEY_FRST_NM_INIT", "A" if int(row.get("PRVD_KEY_ID", 0) or 0) == 3001 else "B")
            row.setdefault("PRVD_KEY_UNQ_NUM", "001" if int(row.get("PRVD_KEY_ID", 0) or 0) == 3001 else "002")
    return updated


def _collect_target_tables(table_ref: str, table_name: str, used_columns: set, knowledge_base, scenario_targets: set[str] | None = None) -> List[str]:
    targets = []
    base_target = knowledge_base.get_table_mapping(table_ref) or knowledge_base.get_table_mapping(table_name)
    if base_target:
        targets.append(base_target)
    route_rule = knowledge_base.lookup_route_rule(table_ref) or knowledge_base.lookup_route_rule(table_name)
    if route_rule:
        targets.append(f"{route_rule.target_schema}.{route_rule.target_table}")
    for target in sorted(scenario_targets or set()):
        targets.append(target)
    for column in sorted(used_columns):
        derived_rule = knowledge_base.lookup_derived_rule(table_name, column)
        if derived_rule and derived_rule.target_table:
            targets.append(f"{derived_rule.target_schema or 'ANALYTICS_DENTAL_DDZ'}.{derived_rule.target_table}")
        mapping = knowledge_base.lookup_column_mapping(table_name, column)
        if not mapping or not mapping.usdh_table or mapping.usdh_table.lower().startswith("not available"):
            continue
        schema_name = mapping.usdh_schema or "ANALYTICS_DENTAL_DDZ"
        targets.append(f"{schema_name}.{mapping.usdh_table}")
    return list(dict.fromkeys(targets))


def _map_ddm_to_usdh(
    ddm_df: pd.DataFrame,
    knowledge_base,
    ddm_table: str,
    usdh_table_name: str,
    preserve_source_columns: bool = False,
    required_target_columns: Optional[set[str]] = None,
) -> Dict[str, pd.DataFrame]:
    current_rows = []
    hist_rows = []
    history_rule = knowledge_base.lookup_history_rule(ddm_table)
    base_target = knowledge_base.get_table_mapping(ddm_table)
    current_target_table = usdh_table_name.split('.')[-1].upper()
    for _, row in ddm_df.iterrows():
        mapped_row = {}
        for column, value in row.items():
            if preserve_source_columns:
                mapped_row[column.lower()] = value
            derived_rule = knowledge_base.lookup_derived_rule(ddm_table, column)
            if derived_rule:
                derived_parts = [part for part in str(derived_rule.expression_sql).split('.') if part]
                target_table = derived_rule.target_table or (derived_parts[-2] if len(derived_parts) >= 2 else '')
                target_column = derived_parts[-1] if derived_parts else ''
                if target_column and (not target_table or target_table.upper() == current_target_table):
                    mapped_row[target_column] = value
            mapping = knowledge_base.lookup_column_mapping(ddm_table, column)
            if not mapping:
                continue
            if "\n" in mapping.usdh_column or mapping.usdh_column.lower().startswith("not available"):
                split_rule = knowledge_base.lookup_split_rule(ddm_table, column)
                lookup_rule = knowledge_base.lookup_lookup_key_rule(ddm_table, column)
                targets = [
                    target.strip().upper()
                    for target in mapping.usdh_column.splitlines()
                    if target.strip() and not target.lower().startswith("not available")
                ]
                if split_rule and isinstance(value, str):
                    for idx, target in enumerate(split_rule.target_columns or targets):
                        mapped_row[target] = value[idx] if idx < len(value) else None
                elif lookup_rule:
                    binding = knowledge_base.resolve_lookup_key_binding(ddm_table, lookup_rule)
                    source_components = list(lookup_rule.lookup_component_columns)
                    target_components = list(binding.get("split_target_columns", [])) if binding else list(lookup_rule.target_component_columns)
                    for source_component, target in zip(source_components, target_components):
                        mapped_row[target] = row.get(source_component, row.get(target, value))
                elif targets:
                    mapped_row[targets[0]] = value
                continue
            mapped_value = knowledge_base.get_enumeration(column, value, ddm_table) or value
            mapped_row[mapping.usdh_column] = mapped_value
            if ddm_table.upper() == "TDPROC_ADA" and column.upper() == "PROC_KEY_ID":
                mapped_row["PROC_CD"] = value
            if ddm_table.upper() == "TDPROC_FACT" and column.upper() == "CLM_INFO_KEY_ID":
                mapped_row["clm_bus_key_id"] = value
                mapped_row["CLM_BUS_KEY_ID"] = value
        for lookup_rule in knowledge_base.lookup_rules_for_lookup_table(ddm_table):
            binding = knowledge_base.resolve_lookup_key_binding(ddm_table, lookup_rule)
            if not binding or binding["target_table"].upper() != current_target_table:
                continue
            for source_component, target_column in zip(lookup_rule.lookup_component_columns, binding.get("lookup_target_columns", [])):
                if source_component in row and target_column not in mapped_row:
                    mapped_row[target_column] = row[source_component]
        _ensure_required_target_columns(mapped_row, row, required_target_columns or set())
        for column_name in list(mapped_row):
            if column_name.lower() == column_name and column_name.upper() in mapped_row and column_name.upper() != column_name:
                mapped_row.pop(column_name, None)
        hist_rows.append(mapped_row)
        if str(row.get("CUR_REC_IND", "Y")).upper() == "Y":
            current_rows.append(mapped_row)

    current_df = _coerce_temporal_columns(pd.DataFrame(current_rows or hist_rows))
    current_df = _collapse_secondary_target_rows(current_df, knowledge_base, base_target, current_target_table, preserve_source_columns)
    payload = {usdh_table_name: current_df}
    if history_rule:
        hist_target_table = history_rule.history_table.split(".")[-1].upper()
        hist_df = _coerce_temporal_columns(pd.DataFrame(hist_rows))
        payload[history_rule.history_table] = _collapse_secondary_target_rows(hist_df, knowledge_base, base_target, hist_target_table, False)
    return payload


def _collapse_secondary_target_rows(df: pd.DataFrame, knowledge_base, base_target: str | None, current_target_table: str, preserve_source_columns: bool) -> pd.DataFrame:
    if df.empty or not base_target or preserve_source_columns:
        return df
    base_table = base_target.split(".")[-1].upper()
    if current_target_table == base_table:
        return df
    candidate_keys = [column for column in knowledge_base.candidate_join_columns(current_target_table) if column in df.columns]
    if not candidate_keys:
        return df
    key_columns = candidate_keys[:2]
    if df.duplicated(subset=key_columns).any():
        return df.drop_duplicates(subset=key_columns, keep="first").reset_index(drop=True)
    return df


def _ensure_required_target_columns(mapped_row: dict, source_row, required_target_columns: set[str]):
    if not required_target_columns:
        return
    existing_map = {str(column).upper(): column for column in mapped_row}
    for required in required_target_columns:
        normalized = str(required or "").upper()
        if not normalized:
            continue
        source_match = next((column for column in source_row.index if str(column).upper() == normalized), None)
        if source_match is not None:
            target_key = existing_map.get(normalized, normalized.lower())
            mapped_row[target_key] = source_row[source_match]
            existing_map[normalized] = target_key


def execute_sql_on_mock(sql_text: str, mock_tables: Dict[str, pd.DataFrame], dialect: str = "ddm") -> dict:
    try:
        con = duckdb.connect(":memory:")
        replacements = {}
        short_name_counts = defaultdict(int)
        for table_name in mock_tables:
            short_name_counts[table_name.split(".")[-1].upper()] += 1
        for table_name, df in mock_tables.items():
            sanitized_full = _sanitize_table_name(table_name)
            short_name = table_name.split(".")[-1]
            sanitized_short = _sanitize_table_name(short_name)
            preferred = sanitized_short if short_name_counts[short_name.upper()] == 1 else sanitized_full
            replacements[table_name] = preferred
            replacements[short_name] = preferred
            con.register(preferred, df)
            if preferred != sanitized_full:
                con.register(sanitized_full, df)
        clean_sql = _clean_sql_for_duckdb(sql_text, replacements, dialect)
        result = con.execute(clean_sql).fetchdf()
        con.close()
        return {
            "success": True,
            "result_df": result,
            "row_count": len(result),
            "columns": list(result.columns),
            "error": None,
            "sql": clean_sql,
        }
    except Exception as exc:
        return {
            "success": False,
            "result_df": pd.DataFrame(),
            "row_count": 0,
            "columns": [],
            "error": str(exc),
            "sql": sql_text,
        }


def _sanitize_table_name(table_name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", table_name)


def _clean_sql_for_duckdb(sql_text: str, replacements: Dict[str, str], dialect: str) -> str:
    sql = sql_text
    ordered_replacements = sorted(replacements.items(), key=lambda item: len(item[0]), reverse=True)
    for original, sanitized in ordered_replacements:
        sql = re.sub(rf"\b{re.escape(original)}\b", sanitized, sql, flags=re.IGNORECASE)
    sql = re.sub(r"\$\{[^}]+\}", "DATE '2024-01-01'", sql)
    sql = re.sub(r":([A-Za-z_][A-Za-z0-9_]*)", "DATE '2024-01-01'", sql)
    sql = re.sub(r"\bPARAM_([A-Za-z0-9_]+)\b", "DATE '2024-01-01'", sql)
    sql = re.sub(r"(?i)(?<!DATE )'(\d{4}-\d{2}-\d{2})'", r"DATE '\1'", sql)
    sql = re.sub(r"WITH\s+UR\s*;?\s*$", "", sql, flags=re.IGNORECASE | re.MULTILINE)
    sql = re.sub(r"FETCH\s+FIRST\s+(\d+)\s+ROWS?\s+ONLY", r"LIMIT \1", sql, flags=re.IGNORECASE)
    sql = re.sub(r"\b(?:CHAR|CHR)\s*\(\s*([^()]+?)\s*\)", r"CAST(\1 AS VARCHAR)", sql, flags=re.IGNORECASE)
    sql = re.sub(r"\bSUBSTR\s*\(", "SUBSTRING(", sql, flags=re.IGNORECASE)
    sql = sql.replace("SYSIBM.SYSDUMMY1", "(SELECT 1 AS dummy)")
    return sql


def compare_results(legacy_result: dict, converted_result: dict) -> dict:
    checks: List[dict] = []
    both_success = legacy_result["success"] and converted_result["success"]
    checks.append({
        "name": "Execution Success",
        "legacy": "PASS" if legacy_result["success"] else legacy_result.get("error", "failed"),
        "converted": "PASS" if converted_result["success"] else converted_result.get("error", "failed"),
        "pass": both_success,
    })
    if not both_success:
        return {"match": False, "checks": checks, "first_failing_slice": "execution", "likely_root_cause": "One or both SQL statements failed on synthetic fixtures."}

    legacy_df = legacy_result["result_df"]
    converted_df = converted_result["result_df"]

    row_match = len(legacy_df) == len(converted_df)
    checks.append({"name": "Row Count", "legacy": str(len(legacy_df)), "converted": str(len(converted_df)), "pass": row_match})

    legacy_cols = list(legacy_df.columns)
    converted_cols = list(converted_df.columns)
    col_match = len(legacy_cols) == len(converted_cols)
    checks.append({"name": "Column Count", "legacy": str(len(legacy_cols)), "converted": str(len(converted_cols)), "pass": col_match})

    row_signature_match = _row_signature_match(legacy_df, converted_df)
    checks.append({
        "name": "Row Signature Parity",
        "legacy": "PASS" if row_signature_match else "mismatch",
        "converted": "PASS" if row_signature_match else "mismatch",
        "pass": row_signature_match,
    })

    numeric_match = True
    shared_numeric = []
    for column in legacy_df.select_dtypes(include=["number"]).columns:
        match = next((candidate for candidate in converted_df.columns if candidate.lower() == column.lower()), None)
        if match and match in converted_df.select_dtypes(include=["number"]).columns:
            legacy_sum = round(float(legacy_df[column].fillna(0).sum()), 4)
            converted_sum = round(float(converted_df[match].fillna(0).sum()), 4)
            passed = abs(legacy_sum - converted_sum) < 0.0001
            shared_numeric.append((column, legacy_sum, converted_sum, passed))
            numeric_match = numeric_match and passed
    if shared_numeric:
        for column, legacy_sum, converted_sum, passed in shared_numeric:
            checks.append({"name": f"SUM({column})", "legacy": f"{legacy_sum:.4f}", "converted": f"{converted_sum:.4f}", "pass": passed})
    else:
        checks.append({"name": "Numeric Aggregate Parity", "legacy": "N/A", "converted": "N/A", "pass": True})

    null_match = int(legacy_df.isna().sum().sum()) == int(converted_df.isna().sum().sum())
    checks.append({
        "name": "NULL Count",
        "legacy": str(int(legacy_df.isna().sum().sum())),
        "converted": str(int(converted_df.isna().sum().sum())),
        "pass": null_match,
    })

    first_failure = next((item["name"] for item in checks if not item["pass"]), "")
    root_cause = ""
    if first_failure == "Row Count":
        root_cause = "Join cardinality or filter semantics diverged on the synthetic fixtures."
    elif first_failure == "Row Signature Parity":
        root_cause = "Dimension or grouped-row semantics diverged even though structural execution still succeeded."
    elif first_failure.startswith("SUM("):
        root_cause = "Aggregation or value-mapping semantics diverged on the synthetic fixtures."
    elif first_failure == "NULL Count":
        root_cause = "Null-handling behavior changed between the legacy and converted SQL."

    return {
        "match": all(item["pass"] for item in checks),
        "checks": checks,
        "first_failing_slice": first_failure,
        "likely_root_cause": root_cause,
    }


def _row_signature_match(legacy_df: pd.DataFrame, converted_df: pd.DataFrame) -> bool:
    legacy_map = {str(column).lower(): column for column in legacy_df.columns}
    converted_map = {str(column).lower(): column for column in converted_df.columns}
    shared_keys = sorted(set(legacy_map) & set(converted_map))
    if not shared_keys:
        return True
    legacy_signatures = Counter(_row_signature(legacy_df, [legacy_map[key] for key in shared_keys]))
    converted_signatures = Counter(_row_signature(converted_df, [converted_map[key] for key in shared_keys]))
    return legacy_signatures == converted_signatures


def _row_signature(df: pd.DataFrame, columns: List[str]) -> List[tuple]:
    signatures = []
    for _, row in df[columns].iterrows():
        signatures.append(tuple(_normalize_cell(row[column]) for column in columns))
    return signatures


def _normalize_cell(value):
    if pd.isna(value):
        return None
    if hasattr(value, "isoformat"):
        try:
            return value.isoformat()
        except Exception:
            return str(value)
    if isinstance(value, float):
        return round(value, 6)
    return str(value)







