# Business Requirements Document — Dental Pricing Automation & Provider Claims Reporting

## 1. Executive Summary

This document defines the business requirements for:
- Provider Paid Claims Report generation from the DDM (Dental Data Mart) source.
- Dental claim and procedure trend reporting.
- Migration and alignment of dental pricing, claim, provider, and plan data from DDM schema `F0518DBA` into USDH schema `ANALYTICS_DENTAL_DDZ` for analytic and reporting use cases.

Requirements are derived exclusively from:
- `AllPrvdrWithPaidClaimIndV3SQL.sql` (provider paid claims report).
- `Trend Report SQL Query.sql` (trend analytics over procedures and payments).
- `ddm_usdh_dental_pricing_kb_FILTERED_COMBINED.yaml` (DDM→USDH mappings, enumerations, and query patterns for dental pricing).

The scope includes provider-level aggregation of paid dental claims, classification of network and pricing arrangements (MEC, SPECIAL_MEC, SPECIAL_BUMP, VENDOR, STANDARD_SCHEDULE), and preservation of business semantics during migration to USDH.

## 2. Business Process Flow

### 2.1 End‑to‑End Flow (Claim Submission → Provider Lookup → MEC Classification → Pricing → Payment)

```mermaid
flowchart TD
  A["Claim submitted in source admin system"] --> B["Claim ingested into DDM.F0518DBA tables (TDCLM_INFO, TDPROC_FACT, TDPROC_ADA, TDPRVD_INFO, TDPLN, TDCUST_INFO)"]
  B --> C["DDM claim versioning established (REC_TYP_CD, CLM_INFO_KEY_ID, CLM_KEY_FCN)"]
  C --> D["Filter to eligible claims based on date range and status"]
  D --> E["Join claim to procedures, provider, customer, and plan records"]
  E --> F["Determine MEC / network status for each procedure (MEC_IND)"]
  F --> G["Apply pricing schedule and vendor rules (SPECIAL_MEC, SPECIAL_BUMP, VENDOR, STANDARD_SCHEDULE)"]
  G --> H["Calculate financial amounts per procedure (charges, covered expense, benefits, net paid)"]
  H --> I["Aggregate at provider level for Paid Claims Provider report"]
  H --> J["Aggregate by time, product, network, and region for Trend report"]
  I --> K["Generate pipe‑delimited provider paid claims extract"]
  J --> L["Generate trend analytics dataset"]
  B --> M["DDM→USDH mapping to ANALYTICS_DENTAL_DDZ tables (T_DENTAL_CLAIM, T_DNT_CLM, T_DNT_CLM_CHRG, t_dental_service_provider, T_DNT_GRP_PLN, etc.)"]
  M --> N["Persist mapped data in USDH for downstream pricing and reporting"]
  N --> O["Consumer access to reports and analytics in USDH"]
```

## 3. Business Objectives

1. Provide a provider‑centric paid claims extract that:
   - Aggregates in‑network vs out‑of‑network services (MEC‑based) per provider.
   - Summarizes volumes and financials for paid procedures in a configurable date range.
   - Classifies each provider into one or more pricing schedule categories (SPECIAL_MEC, SPECIAL_BUMP, VENDOR, STANDARD_SCHEDULE).

2. Provide a trend dataset that:
   - Tracks procedure volumes, charges, covered expense, benefit paid, and net paid over time (by year and month of service).
   - Segments results by FEDVIP indicator, plan funding type (ASO), network type (OON/PLUS/PDP), vendor, and provider state.

3. Enable accurate migration of DDM pricing‑relevant data elements into USDH so that:
   - Key claim, procedure, provider, plan, and customer attributes retain their business meaning.
   - USDH can be used to reproduce or extend the logic in the legacy SQL queries.

4. Maintain clear business rules for:
   - Claim inclusion/exclusion.
   - MEC (network) determination.
   - Provider and pricing schedule classification.
   - Claim version selection and use of current vs historical records.

## 4. Scope

### 4.1 In‑Scope

- DDM→USDH migration and mapping for dental pricing and provider/claim analytics, using:
  - Claims: `F0518DBA.TDCLM_INFO` → `ANALYTICS_DENTAL_DDZ.T_DENTAL_CLAIM` and related history tables.
  - Procedures: `F0518DBA.TDPROC_FACT`, `F0518DBA.TDPROC_ADA` → `T_DNT_CLM`, `T_DNT_CLM_CHRG` and related.
  - Providers: `F0518DBA.TDPRVD_INFO` → `t_dental_service_provider`.
  - Plans: `F0518DBA.TDPLN` → `T_DNT_GRP_PLN`, `T_DNT_PLN_PROVSN`, `t_dental_plan_procedure`.
  - Customers: `F0518DBA.TDCUST_INFO` → `T_DNT_CLM`, `t_grp_cust_struct`, etc.
- Provider Paid Claims report logic in `AllPrvdrWithPaidClaimIndV3SQL.sql`.
- Trend report logic in `Trend Report SQL Query.sql`.
- Pricing schedule classification flags: SPECIAL_MEC, SPECIAL_BUMP, VENDOR, STANDARD_SCHEDULE.
- MEC (network) in/out classification using `MEC_IND` and vendor ID logic.
- Pipe‑delimited output record generation for the provider paid claims report.

### 4.2 Out‑of‑Scope

- User interfaces, job scheduling/orchestration tooling, and runtime monitoring.
- Non‑dental lines of business, and non‑DDM source systems.
- Non‑pricing‑related data elements in the YAML knowledge base (marked `used_in_pricing: false`) except where needed to understand joins or keys.
- Changes to upstream claim adjudication logic; this BRD only documents reporting and migration behavior.
- Detailed design of USDH internal ETL implementation; only required business behavior and mappings are specified.

## 5. Stakeholders

- Dental Product & Pricing Team – defines provider pricing schedules and needs analytics.
- Network Management / Provider Relations – manages MEC arrangements, PPO status, vendor contracts, and provider participation.
- Dental Claims Operations – owns claim processing lifecycle and operational reporting.
- Data & Analytics / BI – implements reports in USDH and validates parity with legacy DDM SQL.
- Compliance & Audit – relies on accurate historical views and claim‑version logic.

## 6. Source & Target Systems

### 6.1 DDM Source Schema (F0518DBA)

Key tables used by the analyzed SQL and YAML mappings:

- `TDCLM_INFO` (claims header & versioning)
  - Columns such as `CLM_INFO_KEY_ID`, `CLM_KEY_FCN`, `CLM_KEY_CUR_FCN`, `CLM_KEY_DT`, `CLM_STTS_CD`, `CLM_HOW_PRCSD_CD`, `REC_TYP_CD`, `CLM_ORTH_PY_IND`, `CLM_HIST_DT`, `CUR_REC_IND`, etc.
- `TDPROC_FACT` (claim procedure facts & financials)
  - Columns such as `CLM_INFO_KEY_ID`, `PROC_KEY_ID`, `PRVD_KEY_ID`, `CUST_KEY_ID`, `PLN_KEY_ID`, `SRV_INCUR_DT`, `MEC_IND`, `CHRG_FEE_AMT`, `PRVD_ORIG_FEE_AMT`, `CVR_EXP_AMT`, `BEN_AMT`, `CLM_NET_PD_AMT`, `CLM_RTRN_AMT`, `ORTH_UNIT_CNT`, `CHRG_STTS_CD`, `PROC_STTS_IND`, `MCR_ACT_CD`, `MCR_RSN_CD`, `VND_ID`, etc.
- `TDPROC_ADA` (ADA procedure reference)
  - Used for `PROC_KEY_ID`, `TLT_PROC_KEY_CD`, `PROC_KEY_CD` in SQL; ADA codes, including orthodontic prefixes like `08`.
- `TDPRVD_INFO` (provider & MEC / vendor attributes)
  - `PRVD_KEY_ID`, `PRVD_KEY_LST_NM`, `PRVD_KEY_FRST_NM_INIT`, `PRVD_KEY_ST_CD`, `PRVD_KEY_TEL_NUM`, `PRVD_KEY_UNQ_NUM`, `PRVD_LST_NM`, `PRVD_FRST_NM`, `PRVD_CITY_NM`, `PRVD_ST_CD`, `PRVD_ZIP_DLV_OFC_CD`, `PRVD_RNC_ZIP_CD`, `PPO_KEY_EFF_DT`, `PRVD_KEY_PPO_NUM`, `PPO_IND`, `PRVD_TIN_ID`, `PRVD_SPCL_1`, `PRVD_SPCL_1_PCT`, `PRVD_SPCL_2`, `PRVD_MEC_SCHD_NUM`, `PRVD_ARNG_NUM`, `PRVD_NPI`, `PPO_CANC_DT`, `PRVD_ACT_STRT_1_DT`, `PRVD_ACT_STRT_2_DT`, `PRVD_ACT_STOP_1_DT`, `PRVD_ACT_STOP_2_DT`, `CUR_REC_IND`, `UPDT_DT`, `CYCLE_DT`.
- `TDPLN` (plan/provision and pricing rules) – used heavily in YAML, including `ASO_IND`, `SITUS_CD`, `SCHD_TYP_CD`, PPO incentive codes, etc.
- `TDCUST_INFO` (customer/group information) – used in trend SQL via joins and in YAML mappings.

### 6.2 USDH Target Schema (ANALYTICS_DENTAL_DDZ)

Key analytic tables per YAML `table_mappings`:

- `T_DENTAL_CLAIM`
  - Receives claim header fields such as `claim_business_key_id`, `original_entire_claim_number`, `entire_claim_number`, `entered_date`, `last_activity_date`, `supercede_date`, `claim_update_timestamp`, `claim_status_code`, `process_routine_code`, `orthodontic_pay_code`, `orthodontic_indicator`, etc.
- `T_DENTAL_CLAIM_HIST`
  - Historical version of `T_DENTAL_CLAIM` used for point‑in‑time queries.
- `T_DNT_CLM` (claim‑level financial rollups in USDH)
  - Holds fields for DDM `TDPROC_FACT` claim‑level metrics: `clm_bus_key_id`, `PD_BEN_AMT`, `RTRN_BEN_AMT`, `COB_SAV_AMT`, `OVRPY_RDC_AMT`, etc.
- `T_DNT_CLM_CHRG` (procedure‑level charges)
  - Holds charge‑level attributes: `PROC_CD`, `PROC_SEQ_NUM`, `CHRG_SBMT_FEE_AMT`, `CHRG_CVR_EXP_AMT`, `CHRG_GRO_BEN_AMT`, `CHRG_MEC_CD`, `INTGRL_PROC_1_CD`, `INTGRL_PROC_RSN_1_CD`, `INTGRL_PROC_RSN_2_CD`, `SRV_DT`, `NEW_CHRG_CD`, `EQUIP_CNT`, etc.
- `t_dental_service_provider`
  - Provider entity including `provider_key_id`, key fields for name, addresses, `Vendor_ID`, `vendor_fee_schedule_id`, `vendor_ppo_indicator`, `ppo_cancel_date`, NPI, specialty codes and names, etc.
- `T_DNT_GRP_PLN`, `T_DNT_PLN_PROVSN`, `t_dental_plan_procedure`
  - Plan and benefit schedule representation, including plan type codes, benefit schedule type, PPO options, coinsurance, copay schedules, fee schedule IDs, orthodontic limits, etc.
- `t_grp_cust`, `t_grp_cust_struct`, `t_dental_group_customer`, `V_GRP_CUST_SITUS` and related
  - Group customer and situs attributes used in pricing and trend segmentation.

### 6.3 Table Join Relationships (from YAML `table_joins` & column mappings)

From the mappings and SQL, the core business join relationships include:

- Claims ↔ Procedures
  - `TDCLM_INFO.CLM_INFO_KEY_ID` = `TDPROC_FACT.CLM_INFO_KEY_ID` → in USDH, `T_DENTAL_CLAIM.claim_business_key_id` = `T_DNT_CLM.clm_bus_key_id` and drives `T_DNT_CLM_CHRG` via `clm_bus_key_id`.
- Procedures ↔ Provider
  - `TDPROC_FACT.PRVD_KEY_ID` = `TDPRVD_INFO.PRVD_KEY_ID` → in USDH, charge row links to `t_dental_service_provider.provider_key_id`.
- Procedures ↔ ADA Procedure
  - `TDPROC_FACT.PROC_KEY_ID` = `TDPROC_ADA.PROC_KEY_ID` → in USDH, maps to `T_DNT_CLM_CHRG.PROC_CD` and ADA‑based attributes.
- Procedures ↔ Plan
  - `TDPROC_FACT.PLN_KEY_ID` = `TDPLN.PLN_KEY_ID` → in USDH, plan business keys in `T_DNT_GRP_PLN` / `T_DNT_PLN_PROVSN` via `DNT_GRP_PLN_BUS_KEY_ID`, `PLN_KEY_NUM` etc.
- Procedures ↔ Customer/Group
  - `TDPROC_FACT.CUST_KEY_ID` = `TDCUST_INFO.CUST_KEY_ID` → in USDH, `T_DNT_CLM` and `t_grp_cust_struct` via `UCS_CUST_NUM`, `rpt_num`, etc.
- Provider network/vendor lookup
  - DDM vendor information (`PRVD_KEY_PPO_NUM`, `PRVD_MEC_SCHD_NUM`, `VND_ID`) feeds USDH vendor and fee schedule tables (`t_dnt_vnd_netwrk`, `t_dnt_prvd_loc_vnd`) via keys like `vnd_netwrk_bus_key_id`, `prvd_loc_vnd_bus_key_id`.

(If a formal `table_joins` YAML section exists beyond these patterns, it is structurally consistent with these relationships; no additional explicit join YAML was visible in the provided slice.)

## 7. Functional Requirements (FR‑001…)

Each requirement is traced to evidence in SQL or YAML. Line numbers refer to the extracted files as read in this analysis.

### 7.1 Date‑Range Filtering

**FR‑001 – Claim date range filter (Provider Paid Claims report)**  
The system shall restrict eligible claims for the provider paid claims report to those where `TDCLM_INFO.CLM_KEY_DT` falls between input parameters `DATE_BEGIN` and `DATE_END`.  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql`, TEMP_INPUT and TEMPLSTCLM definitions (lines ~1–21, 24–35, 134–147).

**FR‑002 – Service date range filter (Provider Paid Claims report)**  
The system shall restrict eligible procedures for the provider paid claims report to those where `TDPROC_FACT.SRV_INCUR_DT` falls between input parameters `SERVICE_BEGIN` and `SERVICE_END`.  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql`, `GETPRVDR2A` WHERE clause (lines ~147–161).

**FR‑003 – Claim and service date filters (Trend report)**  
The system shall support trend reporting over a configurable claim/service date window, restricting `TDPROC_FACT.SRV_INCUR_DT` between `SRV_BEGIN` and `SRV_END`, and `TDCLM_INFO.CLM_KEY_DT` between `DT_BEGIN` and `DT_END`.  
_Source:_ `Trend Report SQL Query.sql`, TEMP_INPUT and TEMPLSTCLM, WHERE clause on `SRV_INCUR_DT` (lines ~1–35, 63–79).

### 7.2 Claim Status and Type Exclusions

**FR‑004 – Exclude non‑processed and cancelled claims (Provider Paid Claims report)**  
The system shall exclude claims from the provider paid claims report where:
- `CLM_HOW_PRCSD_CD = '4'` in the claim version pre‑filter.
- `CLM_HOW_PRCSD_CD IN ('4','6')` in the detailed aggregation step.
- `CLM_STTS_CD IN ('J','D')` (e.g., denied/cancelled statuses).  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql`, TEMPLSTCLM WHERE, GETPRVDR2A WHERE (lines ~24–35, 147–157).

**FR‑005 – Exclude certain orthodontic payment indicators from Provider Paid Claims report**  
The system shall exclude claims with `CLM_ORTH_PY_IND IN ('1','2','3','4','5')` from the provider paid claims report.  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql`, GETPRVDR2A WHERE (lines ~157–161).

**FR‑006 – Exclude deleted or non‑covered procedures**  
For both provider paid claims and trend reporting, the system shall only include procedures where:
- `PROC_STTS_IND <> 'D'` (not deleted), and
- `CHRG_STTS_CD IN ('1','4')` (charge status indicates paid/valid), and
- `CVR_EXP_AMT > 0` (positive covered expense).  
_Source:_ Provider report: `AllPrvdrWithPaidClaimIndV3SQL.sql` GETPRVDR2A WHERE (lines ~161–169); Trend: `Trend Report SQL Query.sql` WHERE (lines ~79–91).

### 7.3 Claim Version and Record Selection

**FR‑007 – Use latest claim record per claim number**  
The system shall group claims by `CLM_KEY_FCN` and select the maximum `REC_TYP_CD` and maximum `CLM_INFO_KEY_ID` per claim to represent the latest version of each claim in reporting and migration contexts that require current status.  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql` and `Trend Report SQL Query.sql`, TEMPLSTCLM CTE (lines ~24–35; Trend lines ~24–35).  
_Additional mapping guidance:_ YAML `query_patterns` → `pattern: MAX(CLM_INFO_KEY_ID)` (lines ~15–21) specifying use of `T_DENTAL_CLAIM_HIST` ordering when historical context is required.

**FR‑008 – Use base records (REC_TYP_CD = 'B') in detailed provider aggregation**  
The system shall restrict detailed claim/procedure aggregation for the provider paid claims report to claim records where `REC_TYP_CD = 'B'` in the latest version set.  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql`, GETPRVDR2A WHERE (`T.REC_TYP_CD = 'B'`, lines ~157–161); YAML: `TDCLM_INFO.REC_TYP_CD` mapping comments about base record correction (lines ~360–372 approx).

### 7.4 Provider Deduplication and Selection

**FR‑009 – Deduplicate providers on stable key attributes**  
The system shall deduplicate provider records for reporting purposes by grouping on `PRVD_KEY_LST_NM`, `PRVD_KEY_FRST_NM_INIT`, `PRVD_KEY_ST_CD`, `PRVD_KEY_TEL_NUM`, and `PRVD_KEY_UNQ_NUM`, selecting the maximum `PRVD_KEY_ID` per group.  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql`, `GETPRVDR1D` CTE (lines ~37–66).

**FR‑010 – Exclude providers with specific PPO key number (16) from the initial key list**  
The system shall exclude providers where `PRVD_KEY_PPO_NUM = 16` when constructing the deduplicated provider key list used for subsequent joins.  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql`, `GETPRVDR1D` WHERE (`P.PRVD_KEY_PPO_NUM <> 16`, lines ~57–60).

**FR‑011 – Restrict to active provider records**  
The system shall only include provider records where both `PRVD_ACT_STOP_1_DT = '0001-01-01'` and `PRVD_ACT_STOP_2_DT = '0001-01-01'`, i.e., providers have no termination dates in either activity period.  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql`, `GETPRVDR1` WHERE (lines ~120–129).

### 7.5 MEC / In‑Network vs Out‑of‑Network Split

**FR‑012 – Compute in‑network and out‑of‑network procedure counts (Provider Paid Claims report)**  
The system shall compute, at provider and claim level, the following aggregated metrics based on `MEC_IND` and orthodontic units:
- `IN_PROC_COUNT`: count of in‑network procedures where `MEC_IND <> '0'`, counting `ORTH_UNIT_CNT` instead of 1 when `SUBSTR(PROC_KEY_CD,1,2) <> '08'` and `ORTH_UNIT_CNT > 1`.
- `OUT_PROC_COUNT`: count of out‑of‑network procedures where `MEC_IND = '0'`, similarly counting `ORTH_UNIT_CNT` in specific orthodontic cases.  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql`, `GETPRVDR2A` SELECT SUM(...) expressions (lines ~167–189).

**FR‑013 – Compute in‑network and out‑of‑network financial amounts (Provider Paid Claims report)**  
The system shall compute, at provider and claim level:
- `IN_CHARGE_AMT`: for in‑network (`MEC_IND <> '0'`), sum `PRVD_ORIG_FEE_AMT` when non‑zero, otherwise `CHRG_FEE_AMT`.
- `IN_CVR_EXP_AMT`: sum `CVR_EXP_AMT` where `MEC_IND <> '0'`.
- `IN_NET_PAID`: sum `CLM_NET_PD_AMT - CLM_RTRN_AMT` where `MEC_IND <> '0'`.
- `OUT_CHARGE_AMT`, `OUT_CVR_EXP_AMT`, `OUT_NET_PAID`: analogous sums where `MEC_IND = '0'`.  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql`, `GETPRVDR2A` SELECT (lines ~189–210).

**FR‑014 – Determine overall MEC presence per provider**  
The system shall compute, for each provider, minimum and maximum MEC indicators across their first and last claims within the period, using:
- `MIN_MEC_IND`: MEC indicator on the earliest claim (`MIN_CLM_INFO_KEY_ID`).
- `MAX_MEC_IND`: MEC indicator on the latest claim (`MAX_CLM_INFO_KEY_ID`).  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql`, `GETPRVDR2` CTE (lines ~232–255).

**FR‑015 – MEC/network categorisation for trend report**  
The system shall categorise each procedure in the trend report into:
- `NTWRK_IND` values:
  - `'OON'` when trimmed `MEC_IND = '0'` (out‑of‑network).
  - `'PLUS'` when `MEC_IND <> '0'` and `VND_ID` in a configured vendor list `(2,3,4,5,6,7,8,9,10,11,12,13,14,15,25,26,30,32)`.
  - `'PDP'` otherwise (standard in‑network PPO).  
- `VND_ID` recode used in trends (0, or actual vendor ID, or 1 per rules).  
- `VENDOR_NAME` codes `'O','Z','C','P','G','A','T','S','I'` based on `VND_ID`.  
_Source:_ `Trend Report SQL Query.sql`, `tempProcedures` CTE CASE expressions for NTWRK_IND, VND_ID, VENDOR_NAME (lines ~39–70).

### 7.6 Pricing Schedule & Provider Classification

**FR‑016 – SPECIAL_MEC classification**  
The system shall derive a `SPECIAL_MEC` flag per provider with value `'Y'` when all of the following hold for the provider record:
- `PRVD_ARNG_NUM <> 0` (has a non‑zero arrangement number), and
- `PPO_CANC_DT` is open ended (`'0001-01-01'` or `'9999-12-31'`), and
- `PRVD_MEC_SCHD_NUM <> 9999` (has a valid MEC schedule number).  
Otherwise, `SPECIAL_MEC` = `'N'`.  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql`, `GETPRVDR1` SELECT CASE expression (lines ~90–106).

**FR‑017 – SPECIAL_BUMP classification**  
The system shall derive a `SPECIAL_BUMP` flag per provider with value `'Y'` when:
- `PRVD_SPCL_1_PCT <> 0`, and
- `PPO_CANC_DT` is open ended (`'0001-01-01'` or `'9999-12-31'`).  
Otherwise, `SPECIAL_BUMP` = `'N'`.  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql`, `GETPRVDR1` CASE expression (lines ~106–115).

**FR‑018 – VENDOR classification**  
The system shall derive a `VENDOR` flag per provider with value `'Y'` when:
- `PRVD_KEY_PPO_NUM > 1` and `< 16`, and
- `PPO_CANC_DT` is open ended (`'0001-01-01'` or `'9999-12-31'`).  
Otherwise, `VENDOR` = `'N'`.  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql`, `GETPRVDR1` CASE expression (lines ~115–123).

**FR‑019 – STANDARD_SCHEDULE classification**  
The system shall derive a `STANDARD_SCHEDULE` flag per provider with value `'Y'` when all of the following are true:
- `PRVD_KEY_PPO_NUM IN (1,16)`.
- `PRVD_SPCL_1_PCT = 0`.
- `PRVD_ARNG_NUM = 0`.
- `PPO_CANC_DT` is open ended (`'0001-01-01'` or `'9999-12-31'`).
- `PRVD_MEC_SCHD_NUM` is not `9999` and not `0000`.  
Otherwise, `STANDARD_SCHEDULE` = `'N'`.  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql`, `GETPRVDR1` CASE expression (lines ~123–135).

### 7.7 Pipe‑Delimited Output Format (Provider Paid Claims Report)

**FR‑020 – Generate a single pipe‑delimited string per provider**  
The system shall output exactly one pipe‑delimited text record per provider in the provider paid claims report, concatenating fields from `GETPRVDR1` and `GETPRVDR2` in a fixed order.  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql`, final SELECT building `SQLSTRING` (lines ~257–340).

**FR‑021 – Include provider identity and address fields in the output**  
The provider output record shall include, at minimum, these fields in order:
1. PROVIDER_KEY_LAST_NAME
2. PROVIDER_KEY_FIRST_INITIAL
3. PROVIDER_STATE
4. PROVIDER_PHONE_NUMBER
5. PROVIDER_UNIQUE_NUMBER
6. PRVD_KEY_ID
7. PROVIDER_LAST_NAME
8. PROVIDER_FIRST_NAME
9. GROUP_NAME
10. ADDRESS
11. CITY
12. STATE
13. MAILING_ZIP
14. PROVIDER_RNC_ZIP
15. ZIP3
16. PPO_EFF_DT
17. PPO_NUM
18. PPO_INDICATOR
19. PHONE
20. PROVIDER_TIN (trimmed to positions 2–10)  
... followed by specialty, MEC schedule, NPI, activity dates, update metadata, schedule flags, claim date bounds, MEC indicators, and financial aggregation fields as seen in the SQL concatenation.  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql`, final SELECT concatenation list (lines ~257–333).

**FR‑022 – Defaulting of null values in output**  
The system shall replace null values for textual and date fields with a single space, and null numeric aggregations with zero or `0.0` as appropriate, as indicated by the use of `COALESCE(...,' ')`, `COALESCE(...,'0')`, and `COALESCE(...,'0.0')` in the SQL.  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql`, final SELECT (lines ~257–340).

### 7.8 Trend Reporting Requirements

**FR‑023 – Temporal aggregation by year and month of service**  
The system shall aggregate procedure‑level data at the granularity of:
- Service year (`YEAR(SRV_INCUR_DT)`) and
- Service month (`MONTH(SRV_INCUR_DT)`).  
_Source:_ `Trend Report SQL Query.sql`, `tempProcedures` SELECT (lines ~37–46) and GROUP BY (lines ~111–132).

**FR‑024 – FEDVIP differentiation**  
The trend dataset shall distinguish FEDVIP vs non‑FEDVIP business using `FEDVIP_IND` derived as `'Y'` when `TDCUST_INFO.CUST_NUM = 120731`, else `'N'`.  
_Source:_ `Trend Report SQL Query.sql`, CASE on `CUST_NUM` (lines ~41–46).

**FR‑025 – ASO funding type classification**  
The trend dataset shall classify plan funding as:
- `'A'` when `TDPLN.ASO_IND = '1'` (Administrative Services Only),
- `'I'` when `TDPLN.ASO_IND = '2'` (Insured),
- `'U'` for all other plan values (Unknown/other).  
_Source:_ `Trend Report SQL Query.sql`, CASE on `ASO_IND` (lines ~47–53).

**FR‑026 – Procedure‑level financial measures for trends**  
The trend dataset shall include, per grouping, the following measures:
- `PROC_COUNT` – as defined in FR‑028.
- `SUB_CHRG` – submission charge amount.
- `COVERED` – total covered expense amount.
- `BEN_PAID` – total benefit paid amount.
- `NET_PAID` – total net paid amount.  
_Source:_ `Trend Report SQL Query.sql`, `tempProcedures` SELECT and aggregate expressions (lines ~54–71, 93–108).

**FR‑027 – Geographic segmentation by provider state**  
The trend dataset shall record provider state as trimmed `PRVD_ST_CD` from `TDPRVD_INFO`.  
_Source:_ `Trend Report SQL Query.sql`, `TRIM(F0518DBA.TDPRVD_INFO.PRVD_ST_CD)` (line ~68).

**FR‑028 – Orthodontic unit counting in trends**  
In computing `PROC_COUNT` for trend reporting, the system shall count `ORTH_UNIT_CNT` instead of 1 when `ORTH_UNIT_CNT > 1` and `CLM_ORTH_PY_IND` indicates the claim is not one of the orthodontic payment types `'1'..'5'`; otherwise, count 1.  
_Source:_ `Trend Report SQL Query.sql`, `PROC_COUNT` CASE expression and `CLM_ORTH_PY_IND` conditions in WHERE (lines ~71–83, 95–103).

### 7.9 DDM→USDH Mapping and Data Usage

**FR‑029 – Preserve claim identifier semantics in USDH**  
The system shall map DDM `TDCLM_INFO` claim identifiers to USDH as follows:
- `CLM_INFO_KEY_ID` → `T_DENTAL_CLAIM.claim_business_key_id` (one‑to‑one, used in pricing).
- `CLM_KEY_FCN` → `T_DENTAL_CLAIM.original_entire_claim_number`.
- `CLM_KEY_CUR_FCN` → `T_DENTAL_CLAIM.entire_claim_number`.  
_Source:_ YAML `table_mappings.TDCLM_INFO.columns` (lines ~32–60).

**FR‑030 – Preserve claim status and processing indicators in USDH**  
The system shall ensure the following DDM claim attributes are populated in USDH with equivalent semantics:
- `CLM_STTS_CD` → `claim_status_code`.
- `CLM_HOW_PRCSD_CD` → `process_routine_code`.
- `REC_TYP_CD` → `record_type_code` with base record corrections as described in YAML comments.
- `CLM_ORTH_PY_IND` → `orthodontic_pay_code`.
- `CLM_ORTH_IND` → `orthodontic_indicator`.  
_Source:_ YAML `TDCLM_INFO` mappings (numerous lines around 110–220).

**FR‑031 – Preserve MEC and reason codes at charge level in USDH**  
The system shall map DDM procedure‑level network and Medicare review fields to USDH charge records as:
- `TDPROC_FACT.MEC_IND` → `T_DNT_CLM_CHRG.CHRG_MEC_CD`.
- `TDPROC_FACT.MCR_ACT_CD` → `T_DNT_CLM_CHRG.INTGRL_PROC_1_CD`.
- `TDPROC_FACT.MCR_RSN_CD` (single DDM column) split into:
  - `INTGRL_PROC_RSN_1_CD` (first character),
  - `INTGRL_PROC_RSN_2_CD` (second character).  
_Source:_ YAML `query_patterns` (pattern: F0518DBA.TDPROC_FACT.MCR_RSN_CD) and `table_mappings.TDPROC_FACT` (lines ~15–50, 230–260).

**FR‑032 – Preserve provider keys and MEC schedule attributes**  
The system shall map DDM provider attributes into USDH `t_dental_service_provider`, including at least:
- `PRVD_KEY_ID` → `provider_key_id`.
- Key search dimensions: `PRVD_KEY_TEL_NUM`, `PRVD_KEY_ST_CD`, `PRVD_KEY_LST_NM`, `PRVD_KEY_FRST_NM_INIT`, `PRVD_KEY_UNQ_NUM`.
- Vendor fields: `PRVD_KEY_PPO_NUM` → `Vendor_ID`, `PRVD_MEC_SCHD_NUM` → `vendor_fee_schedule_id`, `PPO_IND` → `vendor_ppo_indicator`, `PPO_CANC_DT` → `ppo_cancel_date`.
- Address and NPI fields such as `PRVD_MSC_LN`, `PRVD_ALT_LOC_LN`, `PRVD_CITY_NM`, `PRVD_ST_CD`, `PRVD_ZIP_DLV_OFC_CD`, `PRVD_RNC_ZIP_CD`, `PRVD_NPI`.  
_Source:_ YAML `table_mappings.TDPRVD_INFO` (numerous entries starting around line ~520 onwards).

**FR‑033 – Preserve pricing‑relevant plan attributes**  
The system shall map plan attributes used in pricing and network classification from DDM `TDPLN` into USDH `T_DNT_GRP_PLN` and related tables, including:
- `PLN_KEY_ID` → `DNT_GRP_PLN_BUS_KEY_ID` (plan business key).
- `PLN_GRP_KEY_NUM`, `PLN_KEY_NUM` → plan identifiers.
- `SITUS_CD` → `SITUS_RGN_CD`.
- `SCHD_TYP_CD` → `ben_schd_typ_cd`.
- `ASO_IND` → `ASA_IND`.
- PPO incentive and maximum codes relevant to network PPO product classification.  
_Source:_ YAML `table_mappings.TDPLN` (numerous lines around 260–600).

**FR‑034 – Preserve claim‑level and charge‑level financial measures in USDH**  
The system shall map DDM financial amounts from `TDPROC_FACT` to their corresponding USDH claim (`T_DNT_CLM`) and charge (`T_DNT_CLM_CHRG`) fields, including but not limited to:
- `CHRG_FEE_AMT` → `CHRG_SBMT_FEE_AMT`.
- `CVR_EXP_AMT` → `CHRG_CVR_EXP_AMT`.
- `BEN_AMT` → `CHRG_GRO_BEN_AMT`.
- `MAX_XCD_NOT_CVR_AMT` → `CHRG_XCD_MAX_NOT_CVR_AMT`.
- `DED_AMT` → `CHRG_APL_DED_AMT`.
- `CLM_NET_PD_AMT` → `PD_BEN_AMT`.
- `CLM_RTRN_AMT` → `RTRN_BEN_AMT`.
- `CLM_COB_SAV_AMT` → `COB_SAV_AMT`.  
_Source:_ YAML `table_mappings.TDPROC_FACT` (various entries between lines ~150–230).

## 8. Business Rules (BR‑001…)

Business rules are directly derived from CASE logic or explicit filters in the SQL and explicit rules in the YAML.

**BR‑001 – SPECIAL_MEC provider rule**  
If `PRVD_ARNG_NUM <> 0` and `PPO_CANC_DT` is either `'0001-01-01'` or `'9999-12-31'` and `PRVD_MEC_SCHD_NUM <> 9999`, then `SPECIAL_MEC = 'Y'`; else `SPECIAL_MEC = 'N'`.  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql`, `GETPRVDR1` CASE (lines ~90–106).

**BR‑002 – SPECIAL_BUMP provider rule**  
If `PRVD_SPCL_1_PCT <> 0` and `PPO_CANC_DT` is `'0001-01-01'` or `'9999-12-31'`, then `SPECIAL_BUMP = 'Y'`; else `SPECIAL_BUMP = 'N'`.  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql`, `GETPRVDR1` CASE (lines ~106–115).

**BR‑003 – VENDOR provider rule**  
If `PRVD_KEY_PPO_NUM > 1` and `< 16` and `PPO_CANC_DT` is `'0001-01-01'` or `'9999-12-31'`, then `VENDOR = 'Y'`; else `VENDOR = 'N'`.  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql`, `GETPRVDR1` CASE (lines ~115–123).

**BR‑004 – STANDARD_SCHEDULE provider rule**  
If all of the following hold:
- `PRVD_KEY_PPO_NUM IN (1,16)`.
- `PRVD_SPCL_1_PCT = 0`.
- `PRVD_ARNG_NUM = 0`.
- `PPO_CANC_DT` in (`'0001-01-01'`, `'9999-12-31'`).
- `PRVD_MEC_SCHD_NUM` not equal to 9999 or 0000.
Then `STANDARD_SCHEDULE = 'Y'`; else `STANDARD_SCHEDULE = 'N'`.  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql`, `GETPRVDR1` CASE (lines ~123–135).

**BR‑005 – Active provider filter**  
Only provider records with `PRVD_ACT_STOP_1_DT = '0001-01-01'` and `PRVD_ACT_STOP_2_DT = '0001-01-01'` are considered active for reporting; records with other stop dates are excluded.  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql`, `GETPRVDR1` WHERE (lines ~120–129).

**BR‑006 – Claim exclusion rules**  
Claims are excluded from reporting when any of the following is true:
- `CLM_HOW_PRCSD_CD IN ('4','6')`.
- `CLM_STTS_CD IN ('J','D')`.
- For provider paid claims: `CLM_ORTH_PY_IND IN ('1','2','3','4','5')` (orthodontic payment claims).  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql` WHERE clauses in TEMPLSTCLM and GETPRVDR2A (lines ~24–35, ~147–161); `Trend Report SQL Query.sql` WHERE (lines ~79–91).

**BR‑007 – In‑network vs out‑of‑network split (MEC indicator)**  
- A procedure is treated as in‑network if `MEC_IND <> '0'` (non‑zero MEC indicator).
- A procedure is treated as out‑of‑network if `MEC_IND = '0'`.  
This rule governs the computation of in/out procedure counts and financials and the trend `NTWRK_IND` logic.  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql`, `GETPRVDR2A` CASE expressions (lines ~167–210); `Trend Report SQL Query.sql`, NTWRK_IND CASE (lines ~54–63).

**BR‑008 – PPO cancellation date logic**  
PPO cancellation date is treated as “open” when equal to `'0001-01-01'` or `'9999-12-31'`. For purposes of provider pricing classification (SPECIAL_MEC, SPECIAL_BUMP, VENDOR, STANDARD_SCHEDULE), open cancellation means the PPO arrangement is considered active.  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql`, CASE expressions for all provider flags (lines ~90–135).

**BR‑009 – Claim record version selection (MAX CLM_INFO_KEY_ID)**  
When a query references `MAX(CLM_INFO_KEY_ID)` per `CLM_KEY_FCN` (e.g., in TEMPLSTCLM), this selects the latest version of the claim. For migration and pricing queries requiring latest state, the business rule is to use the latest claim record; for historical point‑in‑time queries, use `T_DENTAL_CLAIM_HIST` with ordering defined in YAML query patterns.  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql` and `Trend Report SQL Query.sql`, TEMPLSTCLM aggregation; YAML `query_patterns` for `MAX(CLM_INFO_KEY_ID)` and `CUR_REC_IND = 'Y'` (lines ~9–21).

**BR‑010 – Historical claim retrieval rule (point‑in‑time)**  
When a point‑in‑time historical claim record is needed (e.g., for “Need point in time historical data” or `MIN(CLM_INFO_KEY_ID)` pattern), the system shall:
- Use `T_DENTAL_CLAIM_HIST` instead of `T_DENTAL_CLAIM`.
- For earliest version, order by `claim_update_timestamp DESC`, `claim_number ASC`, `claim_sequence_number DESC` per YAML guidance for `MIN(CLM_INFO_KEY_ID)`.
- For latest version, use ordering described under `MAX(CLM_INFO_KEY_ID)`.  
_Source:_ YAML `query_patterns` (lines ~9–21).

**BR‑011 – Medicare reason code splitting**  
The DDM field `TDPROC_FACT.MCR_RSN_CD` must be split into two distinct business fields in USDH:
- First character → `INTGRL_PROC_RSN_1_CD`.
- Second character → `INTGRL_PROC_RSN_2_CD`.  
_Source:_ YAML `query_patterns` entry for `F0518DBA.TDPROC_FACT.MCR_RSN_CD` and associated mapping (lines ~21–30; TDPROC_FACT mapping entry for `MCR_RSN_CD`).

**BR‑012 – FEDVIP indicator derivation**  
A claim/procedure is flagged as FEDVIP business when `CUST_NUM = 120731`, resulting in `FEDVIP_IND = 'Y'`; all other customers result in `FEDVIP_IND = 'N'`.  
_Source:_ `Trend Report SQL Query.sql`, CASE on `CUST_NUM` (lines ~41–46).

**BR‑013 – ASO indicator classification**  
Plan funding type for trends is derived from `TDPLN.ASO_IND`:
- `'1'` → `'A'` (ASO).
- `'2'` → `'I'` (Insured).
- Other values → `'U'` (Unknown/other).  
_Source:_ `Trend Report SQL Query.sql`, ASO_IND CASE (lines ~47–53).

**BR‑014 – Network type coding for trends**  
Network type (`NTWRK_IND`) in trends is:
- `'OON'` when `MEC_IND = '0'`.
- `'PLUS'` when `MEC_IND <> '0'` and `VND_ID` in list `(2,3,4,5,6,7,8,9,10,11,12,13,14,15,25,26,30,32)`.
- `'PDP'` otherwise.  
_Source:_ `Trend Report SQL Query.sql`, CASE on MEC_IND and VND_ID (lines ~54–63).

**BR‑015 – Orthodontic counting adjustment**  
Whenever `ORTH_UNIT_CNT > 1` and specific conditions on procedure code and orthodontic payment indicator are met (e.g., excluding procedures where ADA code prefix is `'08'` and/or `CLM_ORTH_PY_IND` is in `'1'..'5'`), the system counts the procedure using `ORTH_UNIT_CNT` instead of 1 for volume metrics.  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql`, `IN_PROC_COUNT` and `OUT_PROC_COUNT` formulas (lines ~167–177); `Trend Report SQL Query.sql`, `PROC_COUNT` (lines ~71–79).

**BR‑016 – Current vs historical provider records**  
For provider‑centric reporting that does not require history, only provider records equivalent to `CUR_REC_IND = 'Y'` in DDM are represented in USDH `t_dental_service_provider`. Historical variants shall be retrieved from `t_dental_service_provider_HIST` when point‑in‑time analysis is required.  
_Source:_ YAML `table_mappings.TDPRVD_INFO.CUR_REC_IND` comments (lines ~820–840) and `query_patterns` for CUR_REC_IND.

(Additional rules may exist in later parts of the YAML; only rules directly visible in the provided slice are documented here.)

## 9. Data Requirements

### 9.1 Input Parameters

The reporting processes shall accept the following parameters (modeled on TEMP_INPUT CTEs):

- `DATE_BEGIN` (`DT_BEGIN`): lower bound for `CLM_KEY_DT`.
- `DATE_END` (`DT_END`): upper bound for `CLM_KEY_DT`.
- `SERVICE_BEGIN` (`SRV_BEGIN`): lower bound for `SRV_INCUR_DT`.
- `SERVICE_END` (`SRV_END`): upper bound for `SRV_INCUR_DT`.

_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql` and `Trend Report SQL Query.sql`, TEMP_INPUT definitions (lines ~1–15).

### 9.2 Key DDM→USDH Field Mappings (Pricing‑Relevant)

Below is a non‑exhaustive selection focused on pricing and reporting logic used in the analyzed SQL:

- **Claims (TDCLM_INFO → T_DENTAL_CLAIM):**
  - `CLM_INFO_KEY_ID` → `claim_business_key_id` (used_in_pricing: true).
  - `CLM_KEY_FCN` → `original_entire_claim_number`.
  - `CLM_KEY_CUR_FCN` → `entire_claim_number`.
  - `CLM_ENT_DT` → `entered_date`.
  - `CLM_KEY_DT` → `last_activity_date`.
  - `CLM_CANC_DT` → `supercede_date`.
  - `UPDT_DT` → `claim_update_timestamp`.
  - `CLM_STTS_CD` → `claim_status_code`.
  - `CLM_HOW_PRCSD_CD` → `process_routine_code`.
  - `CLM_PY_ASGN_IND` → `benefit_assignment_indicator`.
  - `CLM_ORTH_PY_IND` → `orthodontic_pay_code`.
  - `CLM_OVRPY_ALLW_NA_AMT` → `overpayment_allowable_amount`.
  - `REC_TYP_CD` → `record_type_code`.
  - `CLM_HIST_DT` → `claim_update_timestamp` (used in pricing).
  - `CYCLE_DT` → `ETL_timestamp` (used in pricing).

- **Procedures (TDPROC_FACT → T_DNT_CLM / T_DNT_CLM_CHRG):**
  - `CLM_INFO_KEY_ID` → `clm_bus_key_id`.
  - `PROC_KEY_ID` → `PROC_CD`.
  - `PROC_SEQ_NUM` → `PROC_SEQ_NUM`.
  - `PRVD_KEY_ID` → provider dimension fields in `T_DNT_CLM_CHRG`.
  - `CUST_KEY_ID` → `RPT_NUM`, `SBDIV_ID`, `CLM_BR_ID` in `T_DNT_CLM`.
  - `PLN_KEY_ID` → `CHRG_PLN_KEY_NUM` / plan business keys.
  - `CLM_PY_RDC_AMT` → `OVRPY_RDC_AMT`.
  - `CLM_COB_SAV_AMT` → `COB_SAV_AMT`.
  - `CLM_RTRN_AMT` → `RTRN_BEN_AMT`.
  - `CLM_NET_PD_AMT` → `PD_BEN_AMT`.
  - `CO_INS_PCT` → `CHRG_COINS_PCT`.
  - `CHRG_FEE_AMT` → `CHRG_SBMT_FEE_AMT`.
  - `NON_DUPE_AMT` → `CHRG_COB_SAV_AMT`.
  - `CVR_EXP_AMT` → `CHRG_CVR_EXP_AMT`.
  - `DED_AMT` → `CHRG_APL_DED_AMT`.
  - `MAX_XCD_NOT_CVR_AMT` → `CHRG_XCD_MAX_NOT_CVR_AMT`.
  - `BEN_AMT` → `CHRG_GRO_BEN_AMT`.
  - `PRVD_ORIG_FEE_AMT` → `CHRG_N_NGT_FEE_AMT`.
  - `CHRG_STTS_CD` → `CHRG_STTS_CD`.
  - `SRV_INCUR_DT` → `SRV_DT`.
  - `MEC_IND` → `CHRG_MEC_CD`.
  - `MCR_RSN_CD` → `INTGRL_PROC_RSN_1_CD` / `INTGRL_PROC_RSN_2_CD`.
  - `MCR_ACT_CD` → `INTGRL_PROC_1_CD`.
  - `PLN_MAX_TYP_CD` → `CHRG_MAX_TYP_CD`.
  - `TOOTH_NUM` → `TTH_ID`.
  - `ORTH_UNIT_CNT` → `EQUIP_CNT`.
  - `PERIO_QDRNT_ALFNUM` → `QUAD_CD`.
  - `PROC_STTS_IND` → `NEW_CHRG_CD`.

- **Providers (TDPRVD_INFO → t_dental_service_provider):**
  - `PRVD_KEY_ID` → `provider_key_id`.
  - `PRVD_KEY_TEL_NUM` → `key_rendering_address_phone_number`.
  - `PRVD_KEY_ST_CD` → `key_billing_address_region_code`.
  - `PRVD_KEY_LST_NM` → `key_partial_last_name` (sensitive).
  - `PRVD_KEY_FRST_NM_INIT` → `key_initial_of_given_1_name` (sensitive).
  - `PRVD_KEY_UNQ_NUM` → `key_concatenated_id_sequence_number`.
  - `PPO_KEY_EFF_DT` → `vendor_begin_date`.
  - `PRVD_KEY_PPO_NUM` → `Vendor_ID`.
  - `PPO_IND` → `vendor_ppo_indicator`.
  - `PPO_CANC_DT` → `ppo_cancel_date`.
  - `PRVD_MEC_SCHD_NUM` → `vendor_fee_schedule_id`.
  - Address and NPI mappings as described in section 6.2.

- **Plans and Customers** – numerous mappings relevant to SITUS, ASO, plan types, coinsurance, copays, PPO incentives, and vendor networks are defined in `TDPLN` and `TDCUST_INFO` mappings.

### 9.3 Output Fields – Provider Paid Claims Report

Based on the final pipe‑delimited SELECT, the output record contains at least:

1. Provider key attributes (name, state, phone, unique number, PRVD_KEY_ID).
2. Provider descriptive and location fields (last/first name, group name, address, city, state, ZIPs, RNC ZIP, ZIP3).
3. PPO and vendor attributes (PPO effective date, PPO number, PPO indicator, provider TIN, arrangement number, NPI, PPO cancel date).
4. Provider specialty fields (specialty codes, percentages, effective dates, true specialties and dates).
5. MEC schedule and other provider pricing attributes (MEC schedule, SPECIAL_MEC, SPECIAL_BUMP, VENDOR, STANDARD_SCHEDULE).
6. Provider activity dates and status (PRVD_ACT_STRT_1_DT/2_DT, PRVD_ACT_STOP_1_DT/2_DT, CUR_REC_IND, UPDT_DT, CYCLE_DT).
7. Claim‑level date bounds across in‑network and out‑of‑network services (MIN_CLAIM_DATE, MAX_CLAIM_DATE, IN/OUT_MIN/MAX_SRV_INCUR_DT).
8. MEC indicator bounds (MIN_MEC_IND, MAX_MEC_IND).
9. Aggregated volumes and financials (IN_PROC_COUNT, IN_CHARGE_AMT, IN_CVR_EXP_AMT, IN_NET_PAID, OUT_PROC_COUNT, OUT_CHARGE_AMT, OUT_CVR_EXP_AMT, OUT_NET_PAID).

All fields are concatenated in a fixed order separated by pipe (`|`) characters.  
_Source:_ `AllPrvdrWithPaidClaimIndV3SQL.sql`, final SELECT (lines ~257–340).

### 9.4 Data Type and Sensitivity Notes

From YAML `table_mappings`:

- Several fields are marked `sensitive: true`, including provider names, addresses, and some identifiers. These require protection in downstream reporting (e.g., masking, restricted access) depending on use case.
- Fields marked `used_in_pricing: true` are considered critical to pricing analytics and must be accurately migrated and preserved in USDH.
- Some fields have notes indicating default values (e.g., dates defaulted to `0001-01-01`, `19000101`, or `99991231`) which must be interpreted appropriately in business logic (e.g., open‑ended or unknown dates).

## 10. User Workflows

### 10.1 Workflow 1 – Running the Provider Paid Claims Report

```mermaid
sequenceDiagram
  participant U as "User / Analyst"
  participant R as "Reporting Job (DDM/ETL)"
  participant D as "DDM F0518DBA"
  participant O as "Output File Store"

  U->>R: "Submit report request with DATE_BEGIN, DATE_END, SERVICE_BEGIN, SERVICE_END"
  R->>D: "Query TDCLM_INFO to build TEMPLSTCLM (latest claim versions)"
  R->>D: "Filter claims by CLM_KEY_DT, CLM_HOW_PRCSD_CD, CLM_STTS_CD, REC_TYP_CD"
  R->>D: "Join TDPROC_FACT, TDPROC_ADA to claims (apply MEC_IND and financial filters)"
  R->>D: "Join TDPRVD_INFO and TDPLN as needed for provider attributes"
  R->>R: "Compute MEC-based in/out aggregates and provider flags (SPECIAL_MEC, etc.)"
  R->>O: "Write one pipe-delimited record per provider with all 60+ columns"
  O-->>U: "Provide report file for download/consumption"
```

### 10.2 Workflow 2 – DDM→USDH Data Migration for Dental Pricing

```mermaid
flowchart LR
  A["Extract data from DDM tables (TDCLM_INFO, TDPROC_FACT, TDPROC_ADA, TDPRVD_INFO, TDPLN, TDCUST_INFO)"] --> B["Apply YAML table_mappings to map columns to USDH targets"]
  B --> C["Apply YAML query_patterns for claim versioning and historical logic (MAX/MIN CLM_INFO_KEY_ID, CUR_REC_IND)"]
  C --> D["Transform fields (e.g., split MCR_RSN_CD, derive MEC_CD, map financial amounts)"]
  D --> E["Populate USDH tables (T_DENTAL_CLAIM, T_DNT_CLM, T_DNT_CLM_CHRG, t_dental_service_provider, T_DNT_GRP_PLN, etc.)"]
  E --> F["Validate pricing-related fields against DDM (used_in_pricing = true)"]
  F --> G["Expose migrated data for analytics and reporting jobs (Provider Paid Claims, Trend Report)"]
```

### 10.3 Workflow 3 – Claim Lifecycle: Submission to Payment/Cancellation

```mermaid
flowchart TD
  A["Claim submitted in admin system"] --> B["Loaded into DDM TDCLM_INFO with initial REC_TYP_CD and status"]
  B --> C["Procedures loaded into TDPROC_FACT and linked via CLM_INFO_KEY_ID"]
  C --> D["Provider, plan, and customer keys populated (PRVD_KEY_ID, PLN_KEY_ID, CUST_KEY_ID)"]
  D --> E["Claim adjudication updates status and financial fields (CLM_STTS_CD, CLM_NET_PD_AMT, CVR_EXP_AMT, CLM_RTRN_AMT)"]
  E --> F["Claim versions maintained via CLM_INFO_KEY_ID and REC_TYP_CD; cancellations drive CLM_CANC_DT and CLM_KEY_CUR_FCN changes"]
  F --> G["Latest version selected in reporting using MAX(CLM_INFO_KEY_ID) per CLM_KEY_FCN"]
  G --> H["Paid claims included in Provider Paid Claims and Trend reports (status and filters applied)"]
  H --> I["Claim and charge data migrated to USDH claim and charge tables"]
  I --> J["Ongoing analytics and audits performed on USDH data"]
```

## 11. Assumptions & Constraints

- Assumes the DDM source tables are populated and consistent with the YAML mapping document (same code sets and semantics).
- Assumes dates coded as `0001-01-01`, `19000101`, or `99991231` are to be interpreted as open‑ended or default according to context (as seen in SQL and YAML comments).
- Assumes `MEC_IND` semantics are consistent across DDM and USDH (non‑zero = in‑network, zero = out‑of‑network).
- Assumes ADA procedure codes, including orthodontic codes starting with `08` and `D1999`, are stable and centrally maintained.
- Constraints:
  - Only fields documented in the YAML `table_mappings` and used in the SQL are guaranteed for pricing analytics.
  - Some mappings are one‑to‑many or derived in USDH; data parity may not be exact (e.g., sequence‑generated keys, descriptions sourced from lookup tables or ENUMs).

## 12. Open Issues & Questions

- The `brd_output` directory creation via `mkdir -p` failed in the captured command log but the directory appears to exist; operational scripts must ensure directory existence using Windows‑appropriate commands.
- Full YAML content beyond the provided ~5000 lines was not visible in this analysis; additional `enumerations`, `table_keys`, and `table_joins` sections may contain further business rules and relationships that are not captured here.
- Some YAML mappings note uncertainty or “need to analyze” comments (e.g., certain plan descriptions, education degree descriptions, provider legal entity dates). These require business confirmation before USDH implementation is finalized.
- Several fields are marked `Not available` or `unmapped` on the USDH side (e.g., `PRVD_ARNG_NUM` as `Not available`, some SIC codes, specific description fields). Clarification is needed on whether these fields are required for pricing or only informational.
- Claim life‑cycle rules around `CLM_CANC_DT`, `CLM_PREV_CANC_FCN`, and related staging logic are described in YAML comments but not fully expressed in the provided SQL; if these are critical to pricing analytics, additional business rules should be documented.

_No source files were missing or empty; all three specified files were present and contained substantial content as of this analysis._

## 13. Glossary

- **DDM** – Dental Data Mart (`F0518DBA` schema in DB2), legacy analytic store for dental claims.
- **USDH** – Unified Subscriber Data Hub (`ANALYTICS_DENTAL_DDZ` schema), target analytical platform.
- **MEC** – Managed Evaluation of Care / network indicator used to distinguish in‑network (`MEC_IND <> '0'`) vs out‑of‑network (`MEC_IND = '0'`) services.
- **PPO** – Preferred Provider Organization; in this BRD, `PRVD_KEY_PPO_NUM` and `PPO_IND` indicate provider participation and vendor arrangements.
- **NPI** – National Provider Identifier; represented via provider NPI fields in DDM and USDH.
- **TIN** – Tax Identification Number; provider TIN is output in the provider paid claims report (trimmed).
- **ADA procedure code** – Standard dental procedure code set (e.g., `D1999`, codes beginning with `08` for some orthodontic services) stored in `TDPROC_ADA` and mapped to `PROC_CD`.
- **SPECIAL_MEC** – Provider flag indicating a special MEC schedule based on arrangement number, open PPO cancellation, and valid MEC schedule number (BR‑001).
- **SPECIAL_BUMP** – Provider flag indicating a special reimbursement “bump” based on non‑zero specialty percent and open PPO cancellation (BR‑002).
- **VENDOR (flag)** – Provider flag indicating certain vendor‑based PPO relationships when `PRVD_KEY_PPO_NUM` is in a specific non‑standard range and PPO is active (BR‑003).
- **STANDARD_SCHEDULE** – Provider flag indicating a standard PPO schedule without special arrangements and with a valid MEC schedule (BR‑004).
- **CLM_KEY_FCN** – DDM claim key field representing the entire claim number; mapped to `original_entire_claim_number` in USDH.
- **CLM_INFO_KEY_ID** – DDM claim version identifier; MAX/MIN values define latest/earliest claim versions.
- **REC_TYP_CD** – Record type code in `TDCLM_INFO`; `'B'` indicates base records used for main reporting.
- **MCR_ACT_CD / MCR_RSN_CD** – DDM Medicare review/action and reason codes at the procedure level.
- **T_DENTAL_CLAIM** – USDH claim‑level table mirroring DDM `TDCLM_INFO` with additional history handling.
- **T_DNT_CLM** – USDH claim‑level financial and summary metrics table sourced primarily from `TDPROC_FACT`.
- **T_DNT_CLM_CHRG** – USDH charge‑level table carrying procedure and financial detail.
- **t_dental_service_provider** – USDH provider table mapping DDM `TDPRVD_INFO` to a normalized provider domain model.

## 14. Traceability Matrix

| Requirement ID | Source File | Source Location | Evidence Summary |
| --- | --- | --- | --- |
| FR‑001 | AllPrvdrWithPaidClaimIndV3SQL.sql | Lines ~1–21, 134–147 | TEMP_INPUT and TEMPLSTCLM filter claims by `CLM_KEY_DT` between `DT_BEGIN` and `DT_END`. |
| FR‑002 | AllPrvdrWithPaidClaimIndV3SQL.sql | Lines ~147–161 | GETPRVDR2A WHERE clause filters `SRV_INCUR_DT` between `SRV_BEGIN` and `SRV_END`. |
| FR‑003 | Trend Report SQL Query.sql | Lines ~1–35, 63–79 | TEMP_INPUT and WHERE clause restrict trend data by service and claim dates. |
| FR‑004 | AllPrvdrWithPaidClaimIndV3SQL.sql | Lines ~24–35, 147–157 | Filters exclude `CLM_HOW_PRCSD_CD` in (`4`,`6`) and `CLM_STTS_CD` in (`J`,`D`). |
| FR‑005 | AllPrvdrWithPaidClaimIndV3SQL.sql | Line ~157 | GETPRVDR2A WHERE excludes `CLM_ORTH_PY_IND` in (`1`–`5`). |
| FR‑006 | AllPrvdrWithPaidClaimIndV3SQL.sql; Trend Report SQL Query.sql | Provider: lines ~161–169; Trend: lines ~79–91 | Both queries require `PROC_STTS_IND <> 'D'`, `CHRG_STTS_CD IN ('1','4')`, and positive `CVR_EXP_AMT`. |
| FR‑007 | AllPrvdrWithPaidClaimIndV3SQL.sql; Trend Report SQL Query.sql; YAML | TEMPLSTCLM CTE (lines ~24–35); YAML `query_patterns` for MAX(CLM_INFO_KEY_ID) | Latest claim version per claim key is selected via `MAX(CLM_INFO_KEY_ID)`; YAML defines corresponding USDH historical usage. |
| FR‑008 | AllPrvdrWithPaidClaimIndV3SQL.sql; YAML | Lines ~157–161; YAML TDCLM_INFO mapping for REC_TYP_CD | Detailed aggregation constrained to `REC_TYP_CD = 'B'`; YAML explains base record correction. |
| FR‑009 | AllPrvdrWithPaidClaimIndV3SQL.sql | Lines ~37–66 | GETPRVDR1D groups by provider key attributes and selects MAX(PRVD_KEY_ID). |
| FR‑010 | AllPrvdrWithPaidClaimIndV3SQL.sql | Lines ~57–60 | GETPRVDR1D WHERE excludes `PRVD_KEY_PPO_NUM = 16`. |
| FR‑011 | AllPrvdrWithPaidClaimIndV3SQL.sql | Lines ~120–129 | GETPRVDR1 WHERE requires stop dates equal to `0001-01-01`. |
| FR‑012 | AllPrvdrWithPaidClaimIndV3SQL.sql | Lines ~167–189 | GETPRVDR2A sums IN_PROC_COUNT and OUT_PROC_COUNT based on MEC_IND and orthodontic logic. |
| FR‑013 | AllPrvdrWithPaidClaimIndV3SQL.sql | Lines ~189–210 | GETPRVDR2A sums in/out financials conditioned on MEC_IND. |
| FR‑014 | AllPrvdrWithPaidClaimIndV3SQL.sql | Lines ~232–255 | GETPRVDR2 calculates MIN_MEC_IND and MAX_MEC_IND based on min/max claim records. |
| FR‑015 | Trend Report SQL Query.sql | Lines ~39–70 | NTWRK_IND and vendor‑related fields derived from MEC_IND and VND_ID. |
| FR‑016 | AllPrvdrWithPaidClaimIndV3SQL.sql | Lines ~90–135 | CASE expressions derive SPECIAL_MEC, SPECIAL_BUMP, VENDOR, STANDARD_SCHEDULE. |
| FR‑020–FR‑022 | AllPrvdrWithPaidClaimIndV3SQL.sql | Lines ~257–340 | Final SELECT concatenates >60 fields into pipe‑delimited `SQLSTRING` with COALESCE defaults. |
| FR‑023–FR‑028 | Trend Report SQL Query.sql | Lines ~37–71, 93–132 | tempProcedures defines temporal grouping, FEDVIP, ASO_IND, NTWRK_IND, PROC_COUNT, and financial measures. |
| FR‑029–FR‑034 | ddm_usdh_dental_pricing_kb_FILTERED_COMBINED.yaml | Various mapping entries under TDCLM_INFO, TDPROC_FACT, TDPRVD_INFO, TDPLN | YAML `table_mappings` define claim, procedure, provider, plan, and financial field mappings and pricing usage flags. |
| BR‑001–BR‑004 | AllPrvdrWithPaidClaimIndV3SQL.sql | Lines ~90–135 | CASE expressions define SPECIAL_MEC, SPECIAL_BUMP, VENDOR, STANDARD_SCHEDULE flags. |
| BR‑005–BR‑007 | AllPrvdrWithPaidClaimIndV3SQL.sql; Trend Report SQL Query.sql | Provider and trend WHERE clauses | Active provider filter, claim exclusions, and MEC‑based in/out split. |
| BR‑008–BR‑011 | AllPrvdrWithPaidClaimIndV3SQL.sql; YAML | Provider CASE logic and MCR_RSN_CD patterns | PPO cancellation and MCR reason splitting rules. |
| BR‑012–BR‑015 | Trend Report SQL Query.sql | Lines ~41–71 | FEDVIP, ASO, network type, and orthodontic counting rules. |
| BR‑016 | ddm_usdh_dental_pricing_kb_FILTERED_COMBINED.yaml | TDPRVD_INFO.CUR_REC_IND mapping and query_patterns | Distinguishes current vs historical provider records in USDH. |
