# Backend Conversion Assessment

Generated from backend discovery, conversion, and synthetic validation runs for the current SQL corpus snapshot.

## Trend Report SQL Query.txt

Converted SQL: `artifacts/backend_conversion_outputs/Trend_Report_SQL_Query__converted.sql`

### Summary
- Coverage: `97.0` (`32/33` mapped)
- Score: `99.1`
- Review ready: `True`
- Synthetic validation match: `True`
- Review queue: `16` total, `0` blocking
- Gaps: `1` total, `0` blocking
- First-pass auto-applied: `1`

### Query Shape
- Type: `Aggregate reporting query`
- Grain: `Grouped reporting grain`
- Physical tables: `6`
- CTEs: `3`
- Joins: `16`

### Detected Logic Patterns
- Latest claim version pattern
- Split-column mapping
- Enum-heavy filter logic

### Route Resolutions
- `F0518DBA.TDCLM_INFO` in scope `TEMPLSTCLM` -> `ANALYTICS_DENTAL_DDZ.T_DENTAL_CLAIM` via `observed_or_base`
- `F0518DBA.TDCLM_INFO` in scope `tempProcedures` -> `ANALYTICS_DENTAL_DDZ.T_DENTAL_CLAIM` via `observed_or_base`
- `F0518DBA.TDCUST_INFO` in scope `tempProcedures` -> `ANALYTICS_CUSTOMER_DDZ.T_GRP_CUST_STRUCT` via `lookup_key_route`
- `F0518DBA.TDPLN` in scope `tempProcedures` -> `ANALYTICS_DENTAL_DDZ.T_DNT_GRP_PLN` via `lookup_key_route`
- `F0518DBA.TDPROC_ADA` in scope `tempProcedures` -> `ANALYTICS_Dental_DDZ.T_DNT_PROC` via `dominant_usage_route`
- `F0518DBA.TDPROC_FACT` in scope `tempProcedures` -> `ANALYTICS_DENTAL_DDZ.T_DNT_CLM_CHRG` via `review_override`
- `F0518DBA.TDPRVD_INFO` in scope `tempProcedures` -> `ANALYTICS_DENTAL_DDZ.T_DENTAL_SERVICE_PROVIDER` via `lookup_key_route`

### Mapped Columns By Source Table
- `TDCLM_INFO` (`7`): `TDCLM_INFO.CLM_KEY_FCN` -> `T_DENTAL_CLAIM.original_entire_claim_number`; `TDCLM_INFO.REC_TYP_CD` -> `T_DENTAL_CLAIM.record_type_code`; `TDCLM_INFO.CLM_INFO_KEY_ID` -> `T_DENTAL_CLAIM.claim_business_key_id`; `TDCLM_INFO.CLM_KEY_DT` -> `T_DENTAL_CLAIM.last_activity_date`; `TDCLM_INFO.CLM_HOW_PRCSD_CD` -> `T_DENTAL_CLAIM.process_routine_code`; `TDCLM_INFO.CLM_STTS_CD` -> `T_DENTAL_CLAIM.claim_status_code`; `TDCLM_INFO.CLM_ORTH_PY_IND` -> `T_DENTAL_CLAIM.orthodontic_pay_code`
- `TDCUST_INFO` (`1`): `TDCUST_INFO.CUST_KEY_ID` -> `T_DNT_PTNT_ALT_ADR.ALT_ADR_CNTRY_CD`
- `TDPLN` (`2`): `TDPLN.ASO_IND` -> `T_DNT_GRP_PLN.ASA_IND`; `TDPLN.PLN_KEY_ID` -> `T_DNT_GRP_PLN.DNT_GRP_PLN_BUS_KEY_ID`
- `TDPROC_ADA` (`2`): `TDPROC_ADA.TLT_PROC_KEY_CD` -> `T_DNT_PROC.proc_sbctgy_dscr`; `TDPROC_ADA.PROC_KEY_ID` -> `T_DNT_PROC.PROC_NM`
- `TDPROC_FACT` (`18`): `TDPROC_FACT.SRV_INCUR_DT` -> `T_DNT_CLM_CHRG.SRV_DT`; `TDPROC_FACT.MEC_IND` -> `T_DNT_CLM_CHRG.CHRG_MEC_CD`; `TDPROC_FACT.VND_ID` -> `T_DNT_CLM_CHRG.VND_ID`; `TDPROC_FACT.ORTH_UNIT_CNT` -> `T_DNT_CLM_CHRG.EQUIP_CNT`; `TDPROC_FACT.CHRG_FEE_AMT` -> `T_DNT_CLM_CHRG.CHRG_SBMT_FEE_AMT`; `TDPROC_FACT.PRVD_ORIG_FEE_AMT` -> `T_DNT_CLM_CHRG.CHRG_N_NGT_FEE_AMT`; `TDPROC_FACT.CVR_EXP_AMT` -> `T_DNT_CLM_CHRG.CHRG_CVR_EXP_AMT`; `TDPROC_FACT.BEN_AMT` -> `T_DNT_CLM_CHRG.CHRG_GRO_BEN_AMT`; `TDPROC_FACT.CLM_NET_PD_AMT` -> `T_DNT_CLM.PD_BEN_AMT`; `TDPROC_FACT.PROC_STTS_IND` -> `T_DNT_CLM_CHRG.NEW_CHRG_CD`; `TDPROC_FACT.CHRG_STTS_CD` -> `T_DNT_CLM_CHRG.CHRG_STTS_CD`; `TDPROC_FACT.MCR_ACT_CD` -> `T_DNT_CLM_CHRG.INTGRL_PROC_1_CD`; `TDPROC_FACT.MCR_RSN_CD` -> `T_DNT_CLM_CHRG.INTGRL_PROC_RSN_1_CD | INTGRL_PROC_RSN_2_CD`; `TDPROC_FACT.CLM_INFO_KEY_ID` -> `T_DNT_CLM.clm_bus_key_id`; `TDPROC_FACT.PRVD_KEY_ID` -> `T_DNT_CLM_CHRG.PRVD_TEL_NUM | PRVD_PHYS_RGN_CD | PRVD_PRTL_LST_NM | PRVD_INIT_OF_GV_1_NM | PRVD_CONCAT_ID_SEQ_NUM`; `TDPROC_FACT.CUST_KEY_ID` -> `T_DNT_CLM.RPT_NUM | SBDIV_ID | CLM_BR_ID`; `TDPROC_FACT.PROC_KEY_ID` -> `T_DNT_CLM_CHRG.PROC_CD`; `TDPROC_FACT.PLN_KEY_ID` -> `T_DNT_CLM_CHRG.RPT_NUM | CHRG_PLN_KEY_NUM`
- `TDPRVD_INFO` (`2`): `TDPRVD_INFO.PRVD_ST_CD` -> `t_dental_service_provider.rendering_address_region_code`; `TDPRVD_INFO.PRVD_KEY_ID` -> `t_dental_service_provider.provider_key_id`

### Key Join / Rewrite Evidence
- `History Row Number Rewrite`: `SELECT
  D.CLM_KEY_FCN,
  MAX(D.REC_TYP_CD),
  MAX(D.CLM_INFO_KEY_ID)
FROM TEMP_INPUT AS Z, F0518DBA.TDCLM_INFO AS D
WHERE
  D.CLM_KEY_DT BETWEEN Z.DT_BEGIN AND Z.DT_END
  AND NOT D.CLM_HOW_PRCSD_CD IN ('4', '6')
  AND NOT D.CLM_STTS_CD IN ('J', 'D')
  AND D.REC_TYP_CD IN ('A', 'B')
GROUP BY
  D.CLM_KEY_FCN` -> `ROW_NUMBER point-in-time latest/earliest row selection`
- `Lookup Key Route Table Mapping`: `F0518DBA.TDCUST_INFO` -> `ANALYTICS_CUSTOMER_DDZ.T_GRP_CUST_STRUCT`
- `Route Adjusted Table Mapping`: `F0518DBA.TDPROC_ADA` -> `ANALYTICS_Dental_DDZ.T_DNT_PROC`
- `Route Override Table Mapping`: `F0518DBA.TDPROC_FACT` -> `ANALYTICS_DENTAL_DDZ.T_DNT_CLM_CHRG`
- `Shared Key Join Synthesis`: `T_DNT_CLM_CHRG -> T_DNT_CLM` -> `LEFT JOIN ANALYTICS_DENTAL_DDZ.T_DNT_CLM AS T_DNT_CLM ON T_DNT_CLM_CHRG.CLM_BUS_KEY_ID = T_DNT_CLM.CLM_BUS_KEY_ID AND T_DNT_CLM_CHRG.CLM_BR_ID = T_DNT_CLM.CLM_BR_ID`

### Pending Items
- source=`None` category=`unmapped_column` blocking=`False` reason=`None` candidates=`[]`

### Validation
- All synthetic checks passed
- Triage fix type: `deterministic_rule_review`
- Triage likely root cause: `The converted SQL diverged on synthetic validation and needs targeted review.`

## AllPrvdrWithPaidClaimIndV3SQL.txt

Converted SQL: `artifacts/backend_conversion_outputs/AllPrvdrWithPaidClaimIndV3SQL__converted.sql`

### Summary
- Coverage: `80.3` (`49/61` mapped)
- Score: `94.1`
- Review ready: `True`
- Synthetic validation match: `True`
- Review queue: `20` total, `0` blocking
- Gaps: `12` total, `0` blocking
- First-pass auto-applied: `1`

### Query Shape
- Type: `Aggregate reporting query`
- Grain: `Provider grain`
- Physical tables: `4`
- CTEs: `7`
- Joins: `19`

### Detected Logic Patterns
- Current vs history routing
- Latest claim version pattern
- Earliest claim version pattern
- Split-column mapping
- Provider composite key lookup
- Enum-heavy filter logic

### Route Resolutions
- `F0518DBA.TDCLM_INFO` in scope `GETPRVDR2A` -> `ANALYTICS_DENTAL_DDZ.T_DENTAL_CLAIM` via `observed_or_base`
- `F0518DBA.TDCLM_INFO` in scope `TEMPLSTCLM` -> `ANALYTICS_DENTAL_DDZ.T_DENTAL_CLAIM` via `observed_or_base`
- `F0518DBA.TDPROC_ADA` in scope `GETPRVDR2A` -> `ANALYTICS_Dental_DDZ.T_DNT_PROC` via `dominant_usage_route`
- `F0518DBA.TDPROC_FACT` in scope `GETPRVDR2A` -> `ANALYTICS_DENTAL_DDZ.T_DNT_CLM_CHRG` via `review_override`
- `F0518DBA.TDPRVD_INFO` in scope `GETPRVDR1` -> `ANALYTICS_DENTAL_DDZ.T_DENTAL_SERVICE_PROVIDER` via `lookup_key_route`
- `F0518DBA.TDPRVD_INFO` in scope `GETPRVDR1D` -> `ANALYTICS_DENTAL_DDZ.T_DENTAL_SERVICE_PROVIDER` via `lookup_key_route`
- `F0518DBA.TDPRVD_INFO` in scope `GETPRVDR2A` -> `ANALYTICS_DENTAL_DDZ.T_DENTAL_SERVICE_PROVIDER` via `lookup_key_route`

### Mapped Columns By Source Table
- `TDCLM_INFO` (`7`): `TDCLM_INFO.CLM_KEY_FCN` -> `T_DENTAL_CLAIM.original_entire_claim_number`; `TDCLM_INFO.REC_TYP_CD` -> `T_DENTAL_CLAIM.record_type_code`; `TDCLM_INFO.CLM_INFO_KEY_ID` -> `T_DENTAL_CLAIM.claim_business_key_id`; `TDCLM_INFO.CLM_KEY_DT` -> `T_DENTAL_CLAIM.last_activity_date`; `TDCLM_INFO.CLM_HOW_PRCSD_CD` -> `T_DENTAL_CLAIM.process_routine_code`; `TDCLM_INFO.CLM_STTS_CD` -> `T_DENTAL_CLAIM.claim_status_code`; `TDCLM_INFO.CLM_ORTH_PY_IND` -> `T_DENTAL_CLAIM.orthodontic_pay_code`
- `TDPROC_ADA` (`2`): `TDPROC_ADA.PROC_KEY_CD` -> `T_DNT_PROC.agy_avg_chrg_amt`; `TDPROC_ADA.PROC_KEY_ID` -> `T_DNT_PROC.PROC_NM`
- `TDPROC_FACT` (`12`): `TDPROC_FACT.SRV_INCUR_DT` -> `T_DNT_CLM_CHRG.SRV_DT`; `TDPROC_FACT.MEC_IND` -> `T_DNT_CLM_CHRG.CHRG_MEC_CD`; `TDPROC_FACT.CVR_EXP_AMT` -> `T_DNT_CLM_CHRG.CHRG_CVR_EXP_AMT`; `TDPROC_FACT.CLM_NET_PD_AMT` -> `T_DNT_CLM.PD_BEN_AMT`; `TDPROC_FACT.CLM_RTRN_AMT` -> `T_DNT_CLM.RTRN_BEN_AMT`; `TDPROC_FACT.CHRG_STTS_CD` -> `T_DNT_CLM_CHRG.CHRG_STTS_CD`; `TDPROC_FACT.MCR_ACT_CD` -> `T_DNT_CLM_CHRG.INTGRL_PROC_1_CD`; `TDPROC_FACT.MCR_RSN_CD` -> `T_DNT_CLM_CHRG.INTGRL_PROC_RSN_1_CD | INTGRL_PROC_RSN_2_CD`; `TDPROC_FACT.PROC_STTS_IND` -> `T_DNT_CLM_CHRG.NEW_CHRG_CD`; `TDPROC_FACT.CLM_INFO_KEY_ID` -> `T_DNT_CLM.clm_bus_key_id`; `TDPROC_FACT.PRVD_KEY_ID` -> `T_DNT_CLM_CHRG.PRVD_TEL_NUM | PRVD_PHYS_RGN_CD | PRVD_PRTL_LST_NM | PRVD_INIT_OF_GV_1_NM | PRVD_CONCAT_ID_SEQ_NUM`; `TDPROC_FACT.PROC_KEY_ID` -> `T_DNT_CLM_CHRG.PROC_CD`
- `TDPRVD_INFO` (`28`): `TDPRVD_INFO.PRVD_KEY_LST_NM` -> `t_dental_service_provider.key_partial_last_name`; `TDPRVD_INFO.PRVD_KEY_FRST_NM_INIT` -> `t_dental_service_provider.key_initial_of_given_1_name`; `TDPRVD_INFO.PRVD_KEY_ST_CD` -> `t_dental_service_provider.key_billing_address_region_code`; `TDPRVD_INFO.PRVD_KEY_TEL_NUM` -> `t_dental_service_provider.key_rendering_address_phone_number`; `TDPRVD_INFO.PRVD_KEY_UNQ_NUM` -> `t_dental_service_provider.key_concatenated_id_sequence_number`; `TDPRVD_INFO.PRVD_KEY_ID` -> `t_dental_service_provider.provider_key_id`; `TDPRVD_INFO.PRVD_KEY_PPO_NUM` -> `t_dental_service_provider.Vendor_ID`; `TDPRVD_INFO.PRVD_LST_NM` -> `t_dental_service_provider.provider_last_name`; `TDPRVD_INFO.PRVD_FRST_NM` -> `t_dental_service_provider.provider_given_1_name`; `TDPRVD_INFO.PRVD_ALT_LOC_LN` -> `t_dental_service_provider.rendering_address_1_line`; `TDPRVD_INFO.PRVD_MSC_LN` -> `t_dental_service_provider.rendering_service_location_name`; `TDPRVD_INFO.PRVD_CITY_NM` -> `t_dental_service_provider.rendering_address_city_name`; `TDPRVD_INFO.PRVD_ST_CD` -> `t_dental_service_provider.rendering_address_region_code`; `TDPRVD_INFO.PRVD_ZIP_DLV_OFC_CD` -> `t_dental_service_provider.rendering_address_postal_code`; `TDPRVD_INFO.PRVD_RNC_ZIP_CD` -> `t_dental_service_provider.rendering_address_rnc_postal_code`; `TDPRVD_INFO.PPO_KEY_EFF_DT` -> `t_dental_service_provider.vendor_begin_date`; `TDPRVD_INFO.PPO_IND` -> `t_dental_service_provider.vendor_ppo_indicator`; `TDPRVD_INFO.PRVD_MEC_SCHD_NUM` -> `t_dental_service_provider.vendor_fee_schedule_id`; `TDPRVD_INFO.PRVD_SPCL_1_NUM` -> `t_dental_service_provider.provider_location_stop_date`; `TDPRVD_INFO.PRVD_SPCL_1_DT` -> `t_dental_service_provider.specialty_1_code`; `TDPRVD_INFO.PRVD_SPCL_2_NUM` -> `t_dental_service_provider.speciality_1_effective_date`; `TDPRVD_INFO.PRVD_ARNG_NUM` -> `Not available.Not available`; `TDPRVD_INFO.PPO_CANC_DT` -> `t_dental_service_provider.ppo_cancel_date`; `TDPRVD_INFO.PRVD_ACT_STRT_1_DT` -> `t_dental_service_provider.arrangement_number`; `TDPRVD_INFO.PRVD_ACT_STRT_2_DT` -> `t_dental_service_provider.healthcare_organization_stop_date`; `TDPRVD_INFO.PRVD_ACT_STOP_1_DT` -> `t_dental_service_provider.healthcare_organization_start_date`; `TDPRVD_INFO.PRVD_ACT_STOP_2_DT` -> `t_dental_service_provider.provider_location_start_date`; `TDPRVD_INFO.CYCLE_DT` -> `t_dental_service_provider.specialty_2_code`

### Key Join / Rewrite Evidence
- `History Row Number Rewrite`: `SELECT
  D.CLM_KEY_FCN,
  MAX(D.REC_TYP_CD),
  MAX(D.CLM_INFO_KEY_ID)
FROM TEMP_INPUT AS Z, F0518DBA.TDCLM_INFO AS D
WHERE
  D.CLM_KEY_DT BETWEEN Z.DT_BEGIN AND Z.DT_END
  AND D.CLM_HOW_PRCSD_CD <> '4'
  AND NOT D.CLM_STTS_CD IN ('J', 'D')
  AND D.REC_TYP_CD IN ('A', 'B')
GROUP BY
  D.CLM_KEY_FCN` -> `ROW_NUMBER point-in-time latest/earliest row selection`
- `Route Adjusted Table Mapping`: `F0518DBA.TDPROC_ADA` -> `ANALYTICS_Dental_DDZ.T_DNT_PROC`
- `Route Override Table Mapping`: `F0518DBA.TDPROC_FACT` -> `ANALYTICS_DENTAL_DDZ.T_DNT_CLM_CHRG`
- `Shared Key Join Synthesis`: `T_DNT_CLM_CHRG -> T_DNT_CLM` -> `LEFT JOIN ANALYTICS_DENTAL_DDZ.T_DNT_CLM AS T_DNT_CLM ON F.CLM_BUS_KEY_ID = T_DNT_CLM.CLM_BUS_KEY_ID AND F.CLM_BR_ID = T_DNT_CLM.CLM_BR_ID`

### Pending Items
- source=`None` category=`unmapped_column` blocking=`False` reason=`None` candidates=`[]`
- source=`None` category=`unmapped_column` blocking=`False` reason=`None` candidates=`[]`
- source=`None` category=`unmapped_column` blocking=`False` reason=`None` candidates=`[]`
- source=`None` category=`unmapped_column` blocking=`False` reason=`None` candidates=`[]`
- source=`None` category=`unmapped_column` blocking=`False` reason=`None` candidates=`[]`
- source=`None` category=`unmapped_column` blocking=`False` reason=`None` candidates=`[]`
- source=`None` category=`unmapped_column` blocking=`False` reason=`None` candidates=`[]`
- source=`None` category=`unmapped_column` blocking=`False` reason=`None` candidates=`[]`
- source=`None` category=`unmapped_column` blocking=`False` reason=`None` candidates=`[]`
- source=`None` category=`unmapped_column` blocking=`False` reason=`None` candidates=`[]`
- source=`None` category=`unmapped_column` blocking=`False` reason=`None` candidates=`[]`
- source=`None` category=`unmapped_column` blocking=`False` reason=`None` candidates=`[]`

### Validation
- All synthetic checks passed
- Triage fix type: `deterministic_rule_review`
- Triage likely root cause: `The converted SQL diverged on synthetic validation and needs targeted review.`

## DDM_PlanUtilization_MemberActivity_Report.sql

Converted SQL: `artifacts/backend_conversion_outputs/DDM_PlanUtilization_MemberActivity_Report__converted.sql`

### Summary
- Coverage: `86.5` (`77/89` mapped)
- Score: `51.0`
- Review ready: `False`
- Synthetic validation match: `False`
- Review queue: `72` total, `11` blocking
- Gaps: `23` total, `11` blocking
- First-pass auto-applied: `8`

### Query Shape
- Type: `Aggregate reporting query`
- Grain: `Grouped reporting grain`
- Physical tables: `8`
- CTEs: `9`
- Joins: `30`

### Detected Logic Patterns
- Current vs history routing
- Latest claim version pattern
- Split-column mapping
- Enum-heavy filter logic

### Route Resolutions
- `F0518DBA.TDCLMNT_INFO` in scope `GETCLMNT1` -> `analytics_uis_cdz.T_GRP_MBR` via `review_override`
- `F0518DBA.TDCLMNT_INFO` in scope `GETCLMNT1D` -> `analytics_uis_cdz.T_GRP_MBR` via `review_override`
- `F0518DBA.TDCLMNT_INFO` in scope `GETCLMNT2A` -> `analytics_uis_cdz.T_GRP_MBR` via `review_override`
- `F0518DBA.TDCLMNT_INFO` in scope `GETPROCDETAIL` -> `analytics_uis_cdz.T_GRP_MBR` via `review_override`
- `F0518DBA.TDCLM_INFO` in scope `GETCLMNT2A` -> `ANALYTICS_DENTAL_DDZ.T_DENTAL_CLAIM` via `observed_or_base`
- `F0518DBA.TDCLM_INFO` in scope `GETPROCDETAIL` -> `ANALYTICS_DENTAL_DDZ.T_DENTAL_CLAIM` via `observed_or_base`
- `F0518DBA.TDCLM_INFO` in scope `TEMPLSTCLM` -> `ANALYTICS_DENTAL_DDZ.T_DENTAL_CLAIM` via `observed_or_base`
- `F0518DBA.TDCUST_INFO` in scope `GETPLNATTR` -> `ANALYTICS_CUSTOMER_DDZ.T_GRP_CUST_STRUCT` via `lookup_key_route`
- `F0518DBA.TDPLN` in scope `GETPLNATTR` -> `ANALYTICS_DENTAL_DDZ.T_DNT_GRP_PLN` via `lookup_key_route`
- `F0518DBA.TDPLN_CNTRC` in scope `GETPLNATTR` -> `ANALYTICS_DENTAL_DDZ.T_DNT_GRP_PLN` via `dominant_usage_route`
- `F0518DBA.TDPROC_ADA` in scope `GETPROCDETAIL` -> `ANALYTICS_Dental_DDZ.T_DNT_PROC` via `dominant_usage_route`
- `F0518DBA.TDPROC_FACT` in scope `GETCLMNT2A` -> `ANALYTICS_DENTAL_DDZ.T_DNT_CLM` via `review_override`
- `F0518DBA.TDPROC_FACT` in scope `GETPROCDETAIL` -> `ANALYTICS_DENTAL_DDZ.T_DNT_CLM` via `review_override`
- `F0518DBA.TDPROC_PRVSN` in scope `GETPROCPRVSN` -> `ANALYTICS_DENTAL_DDZ.T_DNT_PLN_PROC_PROVSN` via `observed_or_base`

### Mapped Columns By Source Table
- `TDCLMNT_INFO` (`11`): `TDCLMNT_INFO.CUST_DNT_KEY_NUM` -> `T_GRP_MBR.mbr_multpurp_3_txt`; `TDCLMNT_INFO.EMPE_KEY_NUM` -> `t_dental_claim_party.ucs_customer_number | subscriber_id | claim_patient_relationship_code | patient_relation_sequence_number`; `TDCLMNT_INFO.EMPE_PTNT_KEY_REL_CD` -> `t_dental_claim_party.ucs_customer_number`; `TDCLMNT_INFO.EMPE_PTNT_KEY_REL_SEQ` -> `t_dental_claim_party.subscriber_id`; `TDCLMNT_INFO.CLMNT_KEY_ID` -> `T_GRP_MBR.mbr_multpurp_1_txt`; `TDCLMNT_INFO.PTNT_LST_NM` -> `t_dental_claim_party.patient_postal_code`; `TDCLMNT_INFO.PTNT_FRST_NM` -> `t_dental_claim_party.surviving_spouse_given_1_name`; `TDCLMNT_INFO.PTNT_SEX_CD` -> `t_dental_claim_party.patient_given_1_name`; `TDCLMNT_INFO.EMPE_LST_NM` -> `t_dental_claim_party.patient_special_category_code`; `TDCLMNT_INFO.EMPE_FRST_NM` -> `t_dental_claim_party.etl_timestamp/ etl_date`; `TDCLMNT_INFO.UPDT_DT` -> `t_dental_claim_party.patient_relation_sequence_number`
- `TDCLM_INFO` (`8`): `TDCLM_INFO.CLM_KEY_FCN` -> `T_DENTAL_CLAIM.original_entire_claim_number`; `TDCLM_INFO.REC_TYP_CD` -> `T_DENTAL_CLAIM.record_type_code`; `TDCLM_INFO.CLM_INFO_KEY_ID` -> `T_DENTAL_CLAIM.claim_business_key_id`; `TDCLM_INFO.CLM_KEY_DT` -> `T_DENTAL_CLAIM.last_activity_date`; `TDCLM_INFO.CLM_HOW_PRCSD_CD` -> `T_DENTAL_CLAIM.process_routine_code`; `TDCLM_INFO.CLM_STTS_CD` -> `T_DENTAL_CLAIM.claim_status_code`; `TDCLM_INFO.CLM_ORTH_IND` -> `T_DENTAL_CLAIM.orthodontic_indicator`; `TDCLM_INFO.CLM_ORTH_PY_IND` -> `T_DENTAL_CLAIM.orthodontic_pay_code`
- `TDCUST_INFO` (`1`): `TDCUST_INFO.CUST_KEY_ID` -> `T_DNT_PTNT_ALT_ADR.ALT_ADR_CNTRY_CD`
- `TDPLN` (`11`): `TDPLN.PLN_KEY_ID` -> `T_DNT_GRP_PLN.DNT_GRP_PLN_BUS_KEY_ID`; `TDPLN.PLN_GRP_KEY_NUM` -> `T_DNT_GRP_PLN.RPT_NUM`; `TDPLN.PLN_KEY_NUM` -> `T_DNT_GRP_PLN.PLN_KEY_NUM`; `TDPLN.ASO_IND` -> `T_DNT_GRP_PLN.ASA_IND`; `TDPLN.SITUS_CD` -> `T_DNT_GRP_PLN.SITUS_RGN_CD`; `TDPLN.SCHD_TYP_CD` -> `T_DNT_GRP_PLN.ben_schd_typ_cd`; `TDPLN.PLN_CVR_CD` -> `T_DNT_GRP_PLN.high_lvl_pln_typ_cd`; `TDPLN.RNC_PCT_USG_CD` -> `T_DNT_GRP_PLN.rnc_cd`; `TDPLN.PLN_TYP_CD` -> `T_DNT_GRP_PLN.PLN_TYP_CD`; `TDPLN.PRVD_NETWRK_ID` -> `T_DNT_GRP_PLN.VND_NETWRK_ID`; `TDPLN.CLM_OFC_NUM` -> `T_DNT_GRP_PLN.CLM_OFC_ID`
- `TDPLN_CNTRC` (`4`): `TDPLN_CNTRC.PLN_EFF_DT` -> `T_DNT_GRP_PLN.BGN_DT`; `TDPLN_CNTRC.PLN_CANC_DT` -> `T_DNT_GRP_PLN.END_DT`; `TDPLN_CNTRC.CUST_NM` -> `T_DNT_GRP_PLN.CUST_DBA_NM`; `TDPLN_CNTRC.PLN_GRP_KEY_NUM` -> `T_DNT_GRP_PLN.RPT_NUM`
- `TDPROC_ADA` (`2`): `TDPROC_ADA.TLT_PROC_KEY_CD` -> `T_DNT_PROC.proc_sbctgy_dscr`; `TDPROC_ADA.PROC_KEY_ID` -> `T_DNT_PROC.PROC_NM`
- `TDPROC_FACT` (`25`): `TDPROC_FACT.ORTH_UNIT_CNT` -> `T_DNT_CLM_CHRG.EQUIP_CNT`; `TDPROC_FACT.MEC_IND` -> `T_DNT_CLM_CHRG.CHRG_MEC_CD`; `TDPROC_FACT.CHRG_FEE_AMT` -> `T_DNT_CLM_CHRG.CHRG_SBMT_FEE_AMT`; `TDPROC_FACT.PRVD_ORIG_FEE_AMT` -> `T_DNT_CLM_CHRG.CHRG_N_NGT_FEE_AMT`; `TDPROC_FACT.CVR_EXP_AMT` -> `T_DNT_CLM_CHRG.CHRG_CVR_EXP_AMT`; `TDPROC_FACT.DED_AMT` -> `T_DNT_CLM_CHRG.CHRG_APL_DED_AMT`; `TDPROC_FACT.BEN_AMT` -> `T_DNT_CLM_CHRG.CHRG_GRO_BEN_AMT`; `TDPROC_FACT.CLM_NET_PD_AMT` -> `T_DNT_CLM.PD_BEN_AMT`; `TDPROC_FACT.NON_DUPE_AMT` -> `T_DNT_CLM_CHRG.CHRG_COB_SAV_AMT`; `TDPROC_FACT.MAX_XCD_NOT_CVR_AMT` -> `T_DNT_CLM_CHRG.CHRG_XCD_MAX_NOT_CVR_AMT`; `TDPROC_FACT.RC_PRO_AMT` -> `T_DNT_CLM_CHRG.CHRG_CTBCK_FEE_AMT`; `TDPROC_FACT.VND_SAV_AMT` -> `T_DNT_CLM_CHRG.VND_SAV_AMT`; `TDPROC_FACT.NETWRK_ACCS_FEE_AMT` -> `T_DNT_CLM_CHRG.NETWRK_ACCS_FEE_AMT`; `TDPROC_FACT.OOP_EXP_AMT` -> `T_DNT_CLM_CHRG.OOP_AMT`; `TDPROC_FACT.SRV_INCUR_DT` -> `T_DNT_CLM_CHRG.SRV_DT`; `TDPROC_FACT.CHRG_STTS_CD` -> `T_DNT_CLM_CHRG.CHRG_STTS_CD`; `TDPROC_FACT.PROC_STTS_IND` -> `T_DNT_CLM_CHRG.NEW_CHRG_CD`; `TDPROC_FACT.MCR_ACT_CD` -> `T_DNT_CLM_CHRG.INTGRL_PROC_1_CD`; `TDPROC_FACT.MCR_RSN_CD` -> `T_DNT_CLM_CHRG.INTGRL_PROC_RSN_1_CD | INTGRL_PROC_RSN_2_CD`; `TDPROC_FACT.CLM_INFO_KEY_ID` -> `T_DNT_CLM.clm_bus_key_id`; `TDPROC_FACT.CLMNT_KEY_ID` -> `T_DNT_CLM.UCS_CUST_NUM | SBSCR_ID | CLM_PTNT_REL_CD | PTNT_REL_SEQ_NUM`; `TDPROC_FACT.VND_ID` -> `T_DNT_CLM_CHRG.VND_ID`; `TDPROC_FACT.TOOTH_NUM` -> `T_DNT_CLM_CHRG.TTH_ID`; `TDPROC_FACT.SRFC_ARCH_CD` -> `T_DNT_CLM_CHRG.ARCH_CD`; `TDPROC_FACT.PROC_KEY_ID` -> `T_DNT_CLM_CHRG.PROC_CD`
- `TDPROC_PRVSN` (`15`): `TDPROC_PRVSN.PLN_GRP_KEY_NUM` -> `T_DNT_PLN_PROC_PROVSN.RPT_NUM`; `TDPROC_PRVSN.PLN_KEY_NUM` -> `T_DNT_PLN_PROC_PROVSN.PLN_KEY_NUM`; `TDPROC_PRVSN.PROC_KEY_CD` -> `T_DNT_PLN_PROC_PROVSN.PROC_CD`; `TDPROC_PRVSN.PY_TYP_CD` -> `T_DNT_PLN_PROC_PROVSN.PY_CD`; `TDPROC_PRVSN.DED_TYP_CD` -> `T_DNT_PLN_PROC_PROVSN.DED_TYP_CD`; `TDPROC_PRVSN.MAX_TYP_CD` -> `T_DNT_PLN_PROC_PROVSN.MAX_TYP_CD`; `TDPROC_PRVSN.RC_PCT` -> `T_DNT_PLN_PROC_PROVSN.RNC_PCT`; `TDPROC_PRVSN.PPO_PCT` -> `T_DNT_PLN_PROC_PROVSN.ppo_pct`; `TDPROC_PRVSN.PPO_DED_CD` -> `T_DNT_PLN_PROC_PROVSN.PPO_DED_TYP_CD`; `TDPROC_PRVSN.NL_CD` -> `T_DNT_PLN_PROC_PROVSN.freq_lmt_cnt`; `TDPROC_PRVSN.LI_PR_NUM` -> `T_DNT_PLN_PROC_PROVSN.freq_lmt_prd_cnt`; `TDPROC_PRVSN.MIN_AGE` -> `T_DNT_PLN_PROC_PROVSN.min_age_in_yr`; `TDPROC_PRVSN.MAX_AGE` -> `T_DNT_PLN_PROC_PROVSN.max_age_in_yr`; `TDPROC_PRVSN.HOSP_IND` -> `T_DNT_PLN_PROC_PROVSN.HOSP_PY_CD`; `TDPROC_PRVSN.CONJ_IND` -> `T_DNT_PLN_PROC_PROVSN.IN_CNJNCTN_IND`

### Key Join / Rewrite Evidence
- `History Row Number Rewrite`: `SELECT
  D.CLM_KEY_FCN,
  MAX(D.REC_TYP_CD),
  MAX(D.CLM_INFO_KEY_ID)
FROM TEMP_INPUT AS Z, F0518DBA.TDCLM_INFO AS D
WHERE
  D.CLM_KEY_DT BETWEEN Z.DT_BEGIN AND Z.DT_END
  AND NOT D.CLM_HOW_PRCSD_CD IN ('4', '6')
  AND NOT D.CLM_STTS_CD IN ('J', 'D')
  AND D.REC_TYP_CD IN ('A', 'B')
GROUP BY
  D.CLM_KEY_FCN` -> `ROW_NUMBER point-in-time latest/earliest row selection`
- `Route Adjusted Table Mapping`: `F0518DBA.TDPLN_CNTRC` -> `ANALYTICS_DENTAL_DDZ.T_DNT_GRP_PLN`
- `Lookup Key Route Table Mapping`: `F0518DBA.TDCUST_INFO` -> `ANALYTICS_CUSTOMER_DDZ.T_GRP_CUST_STRUCT`
- `Route Adjusted Table Mapping`: `F0518DBA.TDPROC_ADA` -> `ANALYTICS_Dental_DDZ.T_DNT_PROC`
- `Shared Key Join Synthesis`: `T_DNT_CLM -> T_DNT_CLM_CHRG` -> `LEFT JOIN ANALYTICS_DENTAL_DDZ.T_DNT_CLM_CHRG AS T_DNT_CLM_CHRG ON F.CLM_BUS_KEY_ID = T_DNT_CLM_CHRG.CLM_BUS_KEY_ID AND F.CLM_BR_ID = T_DNT_CLM_CHRG.CLM_BR_ID`

### Pending Items
- source=`None` category=`split_or_missing_column_mapping` blocking=`True` reason=`None` candidates=`['ucs_customer_number', 'subscriber_id', 'claim_patient_relationship_code', 'patient_relation_sequence_number']`
- source=`None` category=`reviewed_unbound_override` blocking=`True` reason=`None` candidates=`['t_dental_claim_party.ucs_customer_number']`
- source=`None` category=`reviewed_unbound_override` blocking=`True` reason=`None` candidates=`['t_dental_claim_party.subscriber_id']`
- source=`None` category=`reviewed_unbound_override` blocking=`True` reason=`None` candidates=`['t_dental_claim_party.patient_postal_code']`
- source=`None` category=`reviewed_unbound_override` blocking=`True` reason=`None` candidates=`['t_dental_claim_party.surviving_spouse_given_1_name']`
- source=`None` category=`reviewed_unbound_override` blocking=`True` reason=`None` candidates=`['t_dental_claim_party.patient_given_1_name']`
- source=`None` category=`reviewed_unbound_override` blocking=`True` reason=`None` candidates=`['t_dental_claim_party.patient_special_category_code']`
- source=`None` category=`reviewed_unbound_override` blocking=`True` reason=`None` candidates=`['t_dental_claim_party.etl_timestamp/ etl_date']`
- source=`None` category=`reviewed_unbound_override` blocking=`True` reason=`None` candidates=`['t_dental_claim_party.patient_relation_sequence_number']`
- source=`None` category=`split_or_missing_column_mapping` blocking=`True` reason=`None` candidates=`['UCS_CUST_NUM', 'SBSCR_ID', 'CLM_PTNT_REL_CD', 'PTNT_REL_SEQ_NUM']`
- source=`None` category=`reviewed_unbound_override` blocking=`True` reason=`None` candidates=`['T_DNT_PTNT_ALT_ADR.ALT_ADR_CNTRY_CD']`
- source=`None` category=`unmapped_column` blocking=`False` reason=`None` candidates=`[]`
- source=`None` category=`unmapped_column` blocking=`False` reason=`None` candidates=`[]`
- source=`None` category=`unmapped_column` blocking=`False` reason=`None` candidates=`[]`
- source=`None` category=`unmapped_column` blocking=`False` reason=`None` candidates=`[]`
- source=`None` category=`unmapped_column` blocking=`False` reason=`None` candidates=`[]`
- source=`None` category=`unmapped_column` blocking=`False` reason=`None` candidates=`[]`
- source=`None` category=`unmapped_column` blocking=`False` reason=`None` candidates=`[]`
- source=`None` category=`unmapped_column` blocking=`False` reason=`None` candidates=`[]`
- source=`None` category=`unmapped_column` blocking=`False` reason=`None` candidates=`[]`
- source=`None` category=`unmapped_column` blocking=`False` reason=`None` candidates=`[]`
- source=`None` category=`unmapped_column` blocking=`False` reason=`None` candidates=`[]`
- source=`None` category=`unmapped_column` blocking=`False` reason=`None` candidates=`[]`

### Validation
- Failed `Execution Success`: legacy=`PASS` converted=`Binder Error: Values list "D" does not have a column named "CLMNT_KEY_ID"

LINE 66:     C.mbr_multpurp_1_txt = D.CLMNT_KEY_ID
                                    ^`
- Triage fix type: `deterministic_rule_review`
- Triage likely root cause: `One or both SQL statements failed on synthetic fixtures.`

