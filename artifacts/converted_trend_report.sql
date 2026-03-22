-- Converted Databricks SQL
WITH
TEMP_INPUT (dt_begin, dt_end, srv_begin, srv_end) AS
(SELECT
     '2024-01-01',
     '2026-01-12',
     '2024-01-01',
     '2026-01-12'
),

TEMPLSTCLM (original_entire_claim_number, record_type_code, claim_business_key_id) AS (
SELECT D.original_entire_claim_number, MAX(D.record_type_code), MAX(D.claim_business_key_id)
FROM 
  TEMP_INPUT Z
JOIN
  ANALYTICS_DENTAL_DDZ.T_DENTAL_CLAIM D ON D.last_activity_date BETWEEN Z.dt_begin AND Z.dt_end
WHERE 
    D.process_routine_code NOT IN ('PRETREAT', 'KILLPTREAT')
    AND D.claim_status_code NOT IN ('PTREATEST', 'PTREATDCL')
    AND D.record_type_code IN ('A','B')
GROUP BY D.original_entire_claim_number
),

tempProcedures (
  YEAR_INC,
  MONTH_INC,
  FEDVIP_IND,
  PROC,
  D1999_IND,
  ASO_IND,
  NTWRK_IND,
  VND_ID,
  VENDOR_NAME,
  PRVD_ST_CD,
  PROC_COUNT,
  SUB_CHRG,
  COVERED,  
  BEN_PAID,
  NET_PAID
) AS ( 
SELECT 
  YEAR(t_dnt_prvd_loc_vnd.service_incurred_date),
  MONTH(t_dnt_prvd_loc_vnd.service_incurred_date),
  CASE WHEN t_grp_cust_struct.customer_number = 120731 THEN 'Y' ELSE 'N' END,
  T_DNT_PROC.tlt_proc_key_cd,
  CASE WHEN T_DNT_PROC.tlt_proc_key_cd = 'D1999' THEN 'Y' ELSE 'N' END,
  CASE WHEN t_dental_plan_procedure.aso_ind = '1' THEN 'A'
       WHEN t_dental_plan_procedure.aso_ind = '2' THEN 'I'
       ELSE 'U'
  END,
  CASE WHEN TRIM(t_dnt_prvd_loc_vnd.mec_ind) = '0' THEN 'OON' 
       WHEN (t_dnt_prvd_loc_vnd.vnd_id IN (2,3,4,5,6,7,8,9,10,11,12,13,14,15,25,26,30,32)) THEN 'PLUS'
       ELSE 'PDP'
  END,
  CASE WHEN TRIM(t_dnt_prvd_loc_vnd.mec_ind) = '0' THEN 0 
       WHEN (t_dnt_prvd_loc_vnd.vnd_id IN (2,3,4,5,6,7,8,9,10,11,12,13,14,15,25,26,30,32)) THEN t_dnt_prvd_loc_vnd.vnd_id
       ELSE 1
  END,
  CASE WHEN TRIM(t_dnt_prvd_loc_vnd.mec_ind) = '0' THEN 'O'
       WHEN (t_dnt_prvd_loc_vnd.vnd_id IN (2,3,6,7,8,9,10,11,12,13,14,15)) THEN 'Z'
       WHEN (t_dnt_prvd_loc_vnd.vnd_id = 4) THEN 'C'
       WHEN (t_dnt_prvd_loc_vnd.vnd_id = 5) THEN 'P'
       WHEN (t_dnt_prvd_loc_vnd.vnd_id = 25) THEN 'G'
       WHEN (t_dnt_prvd_loc_vnd.vnd_id = 26) THEN 'A'
       WHEN (t_dnt_prvd_loc_vnd.vnd_id = 30) THEN 'T'
       WHEN (t_dnt_prvd_loc_vnd.vnd_id = 32) THEN 'S'
       ELSE 'I'
  END,
  TRIM(t_dental_service_provider.prvd_st_cd) AS prvd_st_cd,
  SUM(CASE WHEN (t_dnt_prvd_loc_vnd.orth_unit_cnt > 1 AND ANALYTICS_DENTAL_DDZ.T_DENTAL_CLAIM.clm_orth_py_ind NOT IN ('ACTVLTR', 'ACTVNOLTR', 'INACTV', 'FINALZD', 'KILLED')) 
           THEN t_dnt_prvd_loc_vnd.orth_unit_cnt 
           ELSE 1 
      END) AS proc_count,
  SUM(CASE WHEN TRIM(t_dnt_prvd_loc_vnd.mec_ind) = '0' 
           THEN t_dnt_prvd_loc_vnd.chrg_fee_amt 
           WHEN t_dnt_prvd_loc_vnd.prvd_orig_fee_amt > 0 
           THEN t_dnt_prvd_loc_vnd.prvd_orig_fee_amt 
           ELSE t_dnt_prvd_loc_vnd.chrg_fee_amt
      END) AS sub_chrg,
  SUM(t_dnt_prvd_loc_vnd.cvr_exp_amt) AS covered,  
  SUM(t_dnt_prvd_loc_vnd.ben_amt) AS ben_paid,
  SUM(t_dnt_prvd_loc_vnd.clm_net_pd_amt) AS net_paid
FROM 
  TEMP_INPUT Z
JOIN
  TEMPLSTCLM ON ANALYTICS_DENTAL_DDZ.T_DENTAL_CLAIM.claim_business_key_id = TEMPLSTCLM.claim_business_key_id
JOIN
  ANALYTICS_DENTAL_DDZ.T_DENTAL_CLAIM ON ANALYTICS_DENTAL_DDZ.T_DENTAL_CLAIM.claim_business_key_id = t_dnt_prvd_loc_vnd.claim_business_key_id
JOIN
  t_dental_service_provider ON t_dental_service_provider.prvd_key_id = t_dnt_prvd_loc_vnd.prvd_key_id
JOIN
  t_grp_cust_struct ON t_grp_cust_struct.cust_key_id = t_dnt_prvd_loc_vnd.cust_key_id
JOIN
  T_DNT_PROC ON T_DNT_PROC.proc_key_id = t_dnt_prvd_loc_vnd.proc_key_id
JOIN
  t_dental_plan_procedure ON t_dental_plan_procedure.pln_key_id = t_dnt_prvd_loc_vnd.pln_key_id
WHERE  
    t_dnt_prvd_loc_vnd.service_incurred_date BETWEEN Z.srv_begin AND Z.srv_end
    AND t_dnt_prvd_loc_vnd.proc_stts_ind <> 'DEL'
    AND t_dnt_prvd_loc_vnd.chrg_stts_cd IN ('1', '4')
    AND ANALYTICS_DENTAL_DDZ.T_DENTAL_CLAIM.process_routine_code NOT IN ('PRETREAT', 'KILLPTREAT')
    AND ANALYTICS_DENTAL_DDZ.T_DENTAL_CLAIM.claim_status_code NOT IN ('PTREATEST', 'PTREATDCL')
    AND t_dnt_prvd_loc_vnd.cvr_exp_amt > 0
    AND (t_dnt_prvd_loc_vnd.mcr_act_cd = 'AB' OR SUBSTRING(t_dnt_prvd_loc_vnd.mcr_rsn_cd,1,1) <> 'A' OR t_dnt_prvd_loc_vnd.mcr_rsn_cd IS NULL)
    AND ANALYTICS_DENTAL_DDZ.T_DENTAL_CLAIM.record_type_code <> 'C'
    AND (ANALYTICS_DENTAL_DDZ.T_DENTAL_CLAIM.clm_orth_py_ind NOT IN ('ACTVLTR', 'ACTVNOLTR', 'INACTV', 'FINALZD', 'KILLED') OR 
         (ANALYTICS_DENTAL_DDZ.T_DENTAL_CLAIM.clm_orth_py_ind IN ('ACTVLTR', 'ACTVNOLTR', 'INACTV', 'FINALZD', 'KILLED') 
          AND t_dnt_prvd_loc_vnd.service_incurred_date BETWEEN Z.srv_begin AND Z.srv_end
          AND t_dnt_prvd_loc_vnd.clm_net_pd_amt > 0))
GROUP BY
  YEAR(t_dnt_prvd_loc_vnd.service_incurred_date),
  MONTH(t_dnt_prvd_loc_vnd.service_incurred_date),
  CASE WHEN t_grp_cust_struct.customer_number = 120731 THEN 'Y' ELSE 'N' END,
  T_DNT_PROC.tlt_proc_key_cd,
  CASE WHEN T_DNT_PROC.tlt_proc_key_cd = 'D1999' THEN 'Y' ELSE 'N' END,
  CASE WHEN t_dental_plan_procedure.aso_ind = '1' THEN 'A'
       WHEN t_dental_plan_procedure.aso_ind = '2' THEN 'I'
       ELSE 'U'
  END,
  CASE WHEN TRIM(t_dnt_prvd_loc_vnd.mec_ind) = '0' THEN 'OON' 
       WHEN (t_dnt_prvd_loc_vnd.vnd_id IN (2,3,4,5,6,7,8,9,10,11,12,13,14,15,25,26,30,32)) THEN 'PLUS'
       ELSE 'PDP'
  END,
  CASE WHEN TRIM(t_dnt_prvd_loc_vnd.mec_ind) = '0' THEN 0 
       WHEN (t_dnt_prvd_loc_vnd.vnd_id IN (2,3,4,5,6,7,8,9,10,11,12,13,14,15,25,26,30,32)) THEN t_dnt_prvd_loc_vnd.vnd_id
       ELSE 1
  END,
  CASE WHEN TRIM(t_dnt_prvd_loc_vnd.mec_ind) = '0' THEN 'O'
       WHEN (t_dnt_prvd_loc_vnd.vnd_id IN (2,3,6,7,8,9,10,11,12,13,14,15)) THEN 'Z'
       WHEN (t_dnt_prvd_loc_vnd.vnd_id = 4) THEN 'C'
       WHEN (t_dnt_prvd_loc_vnd.vnd_id = 5) THEN 'P'
       WHEN (t_dnt_prvd_loc_vnd.vnd_id = 25) THEN 'G'
       WHEN (t_dnt_prvd_loc_vnd.vnd_id = 26) THEN 'A'
       WHEN (t_dnt_prvd_loc_vnd.vnd_id = 30) THEN 'T'
       WHEN (t_dnt_prvd_loc_vnd.vnd_id = 32) THEN 'S'
       ELSE 'I'
  END,
  TRIM(t_dental_service_provider.prvd_st_cd)
)

SELECT *
FROM tempProcedures
ORDER BY
  YEAR_INC,
  MONTH_INC,
  FEDVIP_IND,
  PROC,
  D1999_IND,
  ASO_IND,
  NTWRK_IND,
  VND_ID,
  VENDOR_NAME,
  PRVD_ST_CD
;