WITH TEMP_INPUT(DT_BEGIN, DT_END, SRV_BEGIN, SRV_END) AS (
  SELECT
    ${date_begin},
    ${date_end},
    ${service_begin},
    ${service_end}
), TEMPLSTCLM(CLM_KEY_FCN, REC_TYP_CD, CLM_INFO_KEY_ID) AS (
  SELECT
    CLM_KEY_FCN,
    REC_TYP_CD,
    CLM_INFO_KEY_ID
  FROM (
    SELECT
      D.original_entire_claim_number AS CLM_KEY_FCN,
      D.record_type_code AS REC_TYP_CD,
      D.claim_business_key_id AS CLM_INFO_KEY_ID,
      ROW_NUMBER() OVER (PARTITION BY D.original_entire_claim_number ORDER BY D.claim_business_key_id DESC) AS __migration_rownum
    FROM TEMP_INPUT AS Z, ANALYTICS_DENTAL_DDZ.T_DENTAL_CLAIM AS D
    WHERE
      D.last_activity_date BETWEEN Z.DT_BEGIN AND Z.DT_END
      AND D.process_routine_code <> 'PRETREAT'
      AND NOT D.claim_status_code IN ('PTREATEST', 'PTREATDCL')
      AND D.record_type_code IN ('A', 'B')
  ) AS __migration_ranked
  WHERE
    __migration_rownum = 1
), GETPRVDR1D(PRVD_KEY_LST_NM, PRVD_KEY_FRST_NM_INIT, PRVD_KEY_ST_CD, PRVD_KEY_TEL_NUM, PRVD_KEY_UNQ_NUM, PRVD_KEY_ID) AS (
  SELECT
    P.key_partial_last_name,
    P.key_initial_of_given_1_name,
    P.key_billing_address_region_code,
    P.key_rendering_address_phone_number,
    P.key_concatenated_id_sequence_number,
    MAX(P.provider_key_id)
  FROM ANALYTICS_DENTAL_DDZ.T_DENTAL_SERVICE_PROVIDER AS P
  WHERE
    P.Vendor_ID <> 16
  GROUP BY
    P.key_partial_last_name,
    P.key_initial_of_given_1_name,
    P.key_billing_address_region_code,
    P.key_rendering_address_phone_number,
    P.key_concatenated_id_sequence_number
  ORDER BY
    P.key_partial_last_name,
    P.key_initial_of_given_1_name,
    P.key_billing_address_region_code,
    P.key_rendering_address_phone_number,
    P.key_concatenated_id_sequence_number
), GETPRVDR1(PROVIDER_KEY_LAST_NAME, PROVIDER_KEY_FIRST_INITIAL, PROVIDER_STATE, PROVIDER_PHONE_NUMBER, PROVIDER_UNIQUE_NUMBER, PRVD_KEY_ID, PROVIDER_LAST_NAME, PROVIDER_FIRST_NAME, GROUP_NAME, ADDRESS, CITY, STATE, MAILING_ZIP, PROVIDER_RNC_ZIP, ZIP3, PPO_EFF_DT, PPO_NUM, PPO_INDICATOR, PHONE, PROVIDER_TIN, PROVIDER_SPECIALTY_1, PROVIDER_SPECIALTY_PERCENT_1, SPECIALTY_1_EFFECTIVE_DATE, PROVIDER_SPECIALTY_2, PROVIDER_SPECIALTY_PERCENT_2, SPECIALTY_2_EFFECTIVE_DATE, PROVIDER_MEC_SCHEDULE, PROVIDER_TRUE_SPECIALTY_1, TRUE_SPECIALTY_1_ENTER_DATE, PROVIDER_TRUE_SPECIALTY_2, TRUE_SPECIALTY_2_ENTER_DATE, PROVIDER_ARRANGEMENT_NUMBER, PROVIDER_NPI_NUMBER, PPO_CANC_DT, PRVD_ACT_STRT_1_DT, PRVD_ACT_STRT_2_DT, PRVD_ACT_STOP_1_DT, PRVD_ACT_STOP_2_DT, CUR_REC_IND, UPDT_DT, CYCLE_DT, SPECIAL_MEC, SPECIAL_BUMP, VENDOR, STANDARD_SCHEDULE) AS (
  SELECT
    P.key_partial_last_name,
    P.key_initial_of_given_1_name,
    P.key_billing_address_region_code,
    P.key_rendering_address_phone_number,
    P.key_concatenated_id_sequence_number,
    P.provider_key_id,
    P.provider_last_name,
    P.provider_given_1_name,
    CASE
      WHEN LTRIM(RTRIM(COALESCE(P.rendering_address_1_line, ''))) = ''
      THEN ''
      ELSE LTRIM(RTRIM(P.rendering_service_location_name))
    END,
    CASE
      WHEN LTRIM(RTRIM(COALESCE(P.rendering_address_1_line, ''))) = ''
      THEN LTRIM(RTRIM(P.rendering_service_location_name))
      ELSE LTRIM(RTRIM(P.rendering_address_1_line))
    END,
    P.rendering_address_city_name,
    P.rendering_address_region_code,
    P.rendering_address_postal_code,
    P.rendering_address_rnc_postal_code,
    SUBSTRING(P.rendering_address_rnc_postal_code, 1, 3),
    P.vendor_begin_date,
    P.Vendor_ID,
    P.vendor_ppo_indicator,
    SUBSTRING(LTRIM(RTRIM(CHR(P.PRVD_TEL_AREA_CD_1))), 1, 3) || SUBSTRING(LTRIM(RTRIM(CHR(P.key_rendering_address_phone_number))), 1, 7),
    P.PRVD_TIN_ID,
    P.PRVD_SPCL_1,
    P.PRVD_SPCL_1_PCT,
    P.PRVD_SPCL_1_PCT_DT,
    P.PRVD_SPCL_2,
    P.PRVD_SPCL_2_PCT,
    P.PRVD_SPCL_2_PCT_DT,
    P.vendor_fee_schedule_id,
    P.provider_location_stop_date,
    P.specialty_1_code,
    P.speciality_1_effective_date,
    P.PRVD_SPCL_2_DT,
    NULL,
    P.PRVD_NPI,
    P.ppo_cancel_date,
    P.arrangement_number,
    P.healthcare_organization_stop_date,
    P.healthcare_organization_start_date,
    P.provider_location_start_date,
    P.CUR_REC_IND,
    P.UPDT_DT,
    P.specialty_2_code,
    CASE
      WHEN (
        NULL <> 0
        AND (
          P.ppo_cancel_date = '0001-01-01' OR P.ppo_cancel_date = '9999-12-31'
        )
        AND P.vendor_fee_schedule_id <> 9999
      )
      THEN 'Y'
      ELSE 'N'
    END AS SPECIAL_MEC,
    CASE
      WHEN (
        P.PRVD_SPCL_1_PCT <> 0
        AND (
          P.ppo_cancel_date = '0001-01-01' OR P.ppo_cancel_date = '9999-12-31'
        )
      )
      THEN 'Y'
      ELSE 'N'
    END AS SPECIAL_BUMP,
    CASE
      WHEN (
        P.Vendor_ID > 1
        AND P.Vendor_ID < 16
        AND (
          P.ppo_cancel_date = '0001-01-01' OR P.ppo_cancel_date = '9999-12-31'
        )
      )
      THEN 'Y'
      ELSE 'N'
    END AS VENDOR,
    CASE
      WHEN (
        P.Vendor_ID IN (1, 16)
        AND P.PRVD_SPCL_1_PCT = 0
        AND NULL = 0
        AND (
          P.ppo_cancel_date = '0001-01-01' OR P.ppo_cancel_date = '9999-12-31'
        )
        AND P.vendor_fee_schedule_id <> 9999
        AND P.vendor_fee_schedule_id <> 0000
      )
      THEN 'Y'
      ELSE 'N'
    END AS STANDARD_SCHEDULE
  FROM ANALYTICS_DENTAL_DDZ.T_DENTAL_SERVICE_PROVIDER AS P, GETPRVDR1D AS T
  WHERE
    P.provider_key_id = T.PRVD_KEY_ID
    AND P.healthcare_organization_start_date = '0001-01-01'
    AND P.provider_location_start_date = '0001-01-01'
  GROUP BY
    P.key_partial_last_name,
    P.key_initial_of_given_1_name,
    P.key_billing_address_region_code,
    P.key_rendering_address_phone_number,
    P.key_concatenated_id_sequence_number,
    P.provider_key_id,
    P.provider_last_name,
    P.provider_given_1_name,
    CASE
      WHEN LTRIM(RTRIM(COALESCE(P.rendering_address_1_line, ''))) = ''
      THEN ''
      ELSE LTRIM(RTRIM(P.rendering_service_location_name))
    END,
    CASE
      WHEN LTRIM(RTRIM(COALESCE(P.rendering_address_1_line, ''))) = ''
      THEN LTRIM(RTRIM(P.rendering_service_location_name))
      ELSE LTRIM(RTRIM(P.rendering_address_1_line))
    END,
    P.rendering_address_city_name,
    P.rendering_address_region_code,
    P.rendering_address_postal_code,
    P.rendering_address_rnc_postal_code,
    SUBSTRING(P.rendering_address_rnc_postal_code, 1, 3),
    P.vendor_begin_date,
    P.Vendor_ID,
    P.vendor_ppo_indicator,
    SUBSTRING(LTRIM(RTRIM(CHR(P.PRVD_TEL_AREA_CD_1))), 1, 3) || SUBSTRING(LTRIM(RTRIM(CHR(P.key_rendering_address_phone_number))), 1, 7),
    P.PRVD_TIN_ID,
    P.PRVD_SPCL_1,
    P.PRVD_SPCL_1_PCT,
    P.PRVD_SPCL_1_PCT_DT,
    P.PRVD_SPCL_2,
    P.PRVD_SPCL_2_PCT,
    P.PRVD_SPCL_2_PCT_DT,
    P.vendor_fee_schedule_id,
    P.provider_location_stop_date,
    P.specialty_1_code,
    P.speciality_1_effective_date,
    P.PRVD_SPCL_2_DT,
    NULL,
    P.PRVD_NPI,
    P.ppo_cancel_date,
    P.arrangement_number,
    P.healthcare_organization_stop_date,
    P.healthcare_organization_start_date,
    P.provider_location_start_date,
    P.CUR_REC_IND,
    P.UPDT_DT,
    P.specialty_2_code,
    CASE
      WHEN (
        NULL <> 0
        AND (
          P.ppo_cancel_date = '0001-01-01' OR P.ppo_cancel_date = '9999-12-31'
        )
        AND P.vendor_fee_schedule_id <> 9999
      )
      THEN 'Y'
      ELSE 'N'
    END,
    CASE
      WHEN (
        P.PRVD_SPCL_1_PCT <> 0
        AND (
          P.ppo_cancel_date = '0001-01-01' OR P.ppo_cancel_date = '9999-12-31'
        )
      )
      THEN 'Y'
      ELSE 'N'
    END,
    CASE
      WHEN (
        P.Vendor_ID > 1
        AND P.Vendor_ID < 16
        AND (
          P.ppo_cancel_date = '0001-01-01' OR P.ppo_cancel_date = '9999-12-31'
        )
      )
      THEN 'Y'
      ELSE 'N'
    END,
    CASE
      WHEN (
        P.Vendor_ID IN (1, 16)
        AND P.PRVD_SPCL_1_PCT = 0
        AND NULL = 0
        AND (
          P.ppo_cancel_date = '0001-01-01' OR P.ppo_cancel_date = '9999-12-31'
        )
        AND P.vendor_fee_schedule_id <> 9999
        AND P.vendor_fee_schedule_id <> 0000
      )
      THEN 'Y'
      ELSE 'N'
    END
  ORDER BY
    P.key_partial_last_name,
    P.key_initial_of_given_1_name,
    P.key_billing_address_region_code,
    P.key_rendering_address_phone_number,
    P.key_concatenated_id_sequence_number,
    P.provider_key_id,
    P.provider_last_name,
    P.provider_given_1_name,
    CASE
      WHEN LTRIM(RTRIM(COALESCE(P.rendering_address_1_line, ''))) = ''
      THEN ''
      ELSE LTRIM(RTRIM(P.rendering_service_location_name))
    END,
    CASE
      WHEN LTRIM(RTRIM(COALESCE(P.rendering_address_1_line, ''))) = ''
      THEN LTRIM(RTRIM(P.rendering_service_location_name))
      ELSE LTRIM(RTRIM(P.rendering_address_1_line))
    END,
    P.rendering_address_city_name,
    P.rendering_address_region_code,
    P.rendering_address_postal_code,
    P.rendering_address_rnc_postal_code,
    SUBSTRING(P.rendering_address_rnc_postal_code, 1, 3),
    P.vendor_begin_date,
    P.Vendor_ID,
    P.vendor_ppo_indicator,
    SUBSTRING(LTRIM(RTRIM(CHR(P.PRVD_TEL_AREA_CD_1))), 1, 3) || SUBSTRING(LTRIM(RTRIM(CHR(P.key_rendering_address_phone_number))), 1, 7),
    P.PRVD_TIN_ID,
    P.PRVD_SPCL_1,
    P.PRVD_SPCL_1_PCT,
    P.PRVD_SPCL_1_PCT_DT,
    P.PRVD_SPCL_2,
    P.PRVD_SPCL_2_PCT,
    P.PRVD_SPCL_2_PCT_DT,
    P.vendor_fee_schedule_id,
    P.provider_location_stop_date,
    P.specialty_1_code,
    P.speciality_1_effective_date,
    P.PRVD_SPCL_2_DT,
    CASE WHEN TRUE THEN NULL END,
    P.PRVD_NPI,
    P.ppo_cancel_date,
    P.arrangement_number,
    P.healthcare_organization_stop_date,
    P.healthcare_organization_start_date,
    P.provider_location_start_date,
    P.CUR_REC_IND,
    P.UPDT_DT,
    P.specialty_2_code,
    CASE
      WHEN (
        CASE WHEN TRUE THEN NULL END <> 0
        AND (
          P.ppo_cancel_date = '0001-01-01' OR P.ppo_cancel_date = '9999-12-31'
        )
        AND P.vendor_fee_schedule_id <> 9999
      )
      THEN 'Y'
      ELSE 'N'
    END,
    CASE
      WHEN (
        P.PRVD_SPCL_1_PCT <> 0
        AND (
          P.ppo_cancel_date = '0001-01-01' OR P.ppo_cancel_date = '9999-12-31'
        )
      )
      THEN 'Y'
      ELSE 'N'
    END,
    CASE
      WHEN (
        P.Vendor_ID > 1
        AND P.Vendor_ID < 16
        AND (
          P.ppo_cancel_date = '0001-01-01' OR P.ppo_cancel_date = '9999-12-31'
        )
      )
      THEN 'Y'
      ELSE 'N'
    END,
    CASE
      WHEN (
        P.Vendor_ID IN (1, 16)
        AND P.PRVD_SPCL_1_PCT = 0
        AND CASE WHEN TRUE THEN NULL END = 0
        AND (
          P.ppo_cancel_date = '0001-01-01' OR P.ppo_cancel_date = '9999-12-31'
        )
        AND P.vendor_fee_schedule_id <> 9999
        AND P.vendor_fee_schedule_id <> 0000
      )
      THEN 'Y'
      ELSE 'N'
    END
), GETPRVDR2A(PROVIDER_KEY_LAST_NAME, PROVIDER_KEY_FIRST_INITIAL, PROVIDER_STATE, PROVIDER_PHONE_NUMBER, PROVIDER_UNIQUE_NUMBER, CLM_INFO_KEY_ID, CLM_KEY_DT, MIN_SRV_INCUR_DT, MAX_SRV_INCUR_DT, MEC_IND, IN_PROC_COUNT, IN_CHARGE_AMT, IN_CVR_EXP_AMT, IN_NET_PAID, OUT_PROC_COUNT, OUT_CHARGE_AMT, OUT_CVR_EXP_AMT, OUT_NET_PAID) AS (
  SELECT
    P.key_partial_last_name,
    P.key_initial_of_given_1_name,
    P.key_billing_address_region_code,
    P.key_rendering_address_phone_number,
    P.key_concatenated_id_sequence_number,
    D.claim_business_key_id,
    D.last_activity_date,
    MIN(F.SRV_DT),
    MAX(F.SRV_DT),
    MAX(F.CHRG_MEC_CD) AS MEC_IND,
    SUM(
      CASE
        WHEN (
          F.CHRG_MEC_CD <> 'ORIGCHRGLESSMEC'
          AND SUBSTRING(A.agy_avg_chrg_amt, 1, 2) <> '08'
          AND ORTH_UNIT_CNT > 1
        )
        THEN ORTH_UNIT_CNT
        WHEN (
          F.CHRG_MEC_CD <> 'ORIGCHRGLESSMEC'
        )
        THEN 1
        ELSE 0
      END
    ) AS IN_PROC_COUNT,
    SUM(
      CASE
        WHEN (
          F.CHRG_MEC_CD <> 'ORIGCHRGLESSMEC' AND PRVD_ORIG_FEE_AMT <> 0
        )
        THEN PRVD_ORIG_FEE_AMT
        WHEN (
          F.CHRG_MEC_CD <> 'ORIGCHRGLESSMEC'
        )
        THEN CHRG_FEE_AMT
        ELSE 0
      END
    ) AS IN_CHARGE_AMT,
    SUM(
      CASE
        WHEN (
          F.CHRG_MEC_CD <> 'ORIGCHRGLESSMEC'
        )
        THEN (
          F.CHRG_CVR_EXP_AMT
        )
        ELSE 0
      END
    ) AS IN_CVR_EXP_AMT,
    SUM(
      CASE
        WHEN (
          F.CHRG_MEC_CD <> 'ORIGCHRGLESSMEC'
        )
        THEN (
          T_DNT_CLM.PD_BEN_AMT - T_DNT_CLM.RTRN_BEN_AMT
        )
        ELSE 0
      END
    ) AS IN_NET_PAID,
    SUM(
      CASE
        WHEN (
          F.CHRG_MEC_CD = 'ORIGCHRGLESSMEC'
          AND SUBSTRING(A.agy_avg_chrg_amt, 1, 2) <> '08'
          AND ORTH_UNIT_CNT > 1
        )
        THEN ORTH_UNIT_CNT
        WHEN (
          F.CHRG_MEC_CD = 'ORIGCHRGLESSMEC'
        )
        THEN 1
        ELSE 0
      END
    ) AS OUT_PROC_COUNT,
    SUM(CASE WHEN (
      F.CHRG_MEC_CD = 'ORIGCHRGLESSMEC'
    ) THEN CHRG_FEE_AMT ELSE 0 END) AS OUT_CHARGE_AMT,
    SUM(
      CASE
        WHEN (
          F.CHRG_MEC_CD = 'ORIGCHRGLESSMEC'
        )
        THEN (
          F.CHRG_CVR_EXP_AMT
        )
        ELSE 0
      END
    ) AS OUT_CVR_EXP_AMT,
    SUM(
      CASE
        WHEN (
          F.CHRG_MEC_CD = 'ORIGCHRGLESSMEC'
        )
        THEN (
          T_DNT_CLM.PD_BEN_AMT - T_DNT_CLM.RTRN_BEN_AMT
        )
        ELSE 0
      END
    ) AS OUT_NET_PAID
  FROM TEMP_INPUT AS Z, TEMPLSTCLM AS T, ANALYTICS_DENTAL_DDZ.T_DENTAL_CLAIM AS D, ANALYTICS_DENTAL_DDZ.T_DENTAL_SERVICE_PROVIDER AS P, ANALYTICS_Dental_DDZ.T_DNT_PROC AS A, ANALYTICS_DENTAL_DDZ.T_DNT_CLM_CHRG AS F
  LEFT JOIN ANALYTICS_DENTAL_DDZ.T_DNT_CLM AS T_DNT_CLM
    ON F.CLM_BUS_KEY_ID = T_DNT_CLM.CLM_BUS_KEY_ID AND F.CLM_BR_ID = T_DNT_CLM.CLM_BR_ID
  WHERE
    D.last_activity_date BETWEEN Z.DT_BEGIN AND Z.DT_END
    AND F.SRV_DT BETWEEN Z.SRV_BEGIN AND Z.SRV_END
    AND NOT D.process_routine_code IN ('PRETREAT', 'KILLPTREAT')
    AND NOT D.claim_status_code IN ('PTREATEST', 'PTREATDCL')
    AND NOT D.orthodontic_pay_code IN ('ACTVLTR', 'ACTVNOLTR', 'INACTV', 'FINALZD', 'KILLED')
    AND T.REC_TYP_CD = 'B'
    AND F.CHRG_STTS_CD IN ('1', '4')
    AND (
      F.INTGRL_PROC_1_CD = 'AB'
      OR SUBSTRING(F.INTGRL_PROC_RSN_1_CD || F.INTGRL_PROC_RSN_2_CD, 1, 1) <> 'A'
      OR F.INTGRL_PROC_RSN_1_CD || F.INTGRL_PROC_RSN_2_CD IS NULL
    )
    AND F.CHRG_CVR_EXP_AMT > 0
    AND F.NEW_CHRG_CD <> 'DEL'
    AND T.CLM_KEY_FCN = D.original_entire_claim_number
    AND T.CLM_INFO_KEY_ID = D.claim_business_key_id
    AND D.claim_business_key_id = T_DNT_CLM.clm_bus_key_id
    AND (
      (
        (
          P.KEY_RENDERING_ADDRESS_PHONE_NUMBER = F.PRVD_TEL_NUM
          AND P.KEY_BILLING_ADDRESS_REGION_CODE = F.PRVD_PHYS_RGN_CD
        )
        AND P.KEY_PARTIAL_LAST_NAME = F.PRVD_PRTL_LST_NM
      )
      AND P.KEY_INITIAL_OF_GIVEN_1_NAME = F.PRVD_INIT_OF_GV_1_NM
    )
    AND P.KEY_CONCATENATED_ID_SEQUENCE_NUMBER = F.PRVD_CONCAT_ID_SEQ_NUM
    AND F.proc_cd = A.proc_cd
  GROUP BY
    P.key_partial_last_name,
    P.key_initial_of_given_1_name,
    P.key_billing_address_region_code,
    P.key_rendering_address_phone_number,
    P.key_concatenated_id_sequence_number,
    D.claim_business_key_id,
    D.last_activity_date
  ORDER BY
    P.key_partial_last_name,
    P.key_initial_of_given_1_name,
    P.key_billing_address_region_code,
    P.key_rendering_address_phone_number,
    P.key_concatenated_id_sequence_number,
    D.claim_business_key_id,
    D.last_activity_date
), GETPRVDR2B(PROVIDER_KEY_LAST_NAME, PROVIDER_KEY_FIRST_INITIAL, PROVIDER_STATE, PROVIDER_PHONE_NUMBER, PROVIDER_UNIQUE_NUMBER, MIN_CLM_INFO_KEY_ID, MAX_CLM_INFO_KEY_ID, MIN_CLM_KEY_DT, MAX_CLM_KEY_DT, IN_MIN_SRV_INCUR_DT, IN_MAX_SRV_INCUR_DT, OUT_MIN_SRV_INCUR_DT, OUT_MAX_SRV_INCUR_DT) AS (
  SELECT
    PROVIDER_KEY_LAST_NAME,
    PROVIDER_KEY_FIRST_INITIAL,
    PROVIDER_STATE,
    PROVIDER_PHONE_NUMBER,
    PROVIDER_UNIQUE_NUMBER,
    MIN(CLM_INFO_KEY_ID),
    MAX(CLM_INFO_KEY_ID),
    MIN(CLM_KEY_DT),
    MAX(CLM_KEY_DT),
    MIN(
      CASE
        WHEN (
          MEC_IND <> '0' OR MEC_IND IS NULL
        )
        THEN MIN_SRV_INCUR_DT
        ELSE Z.SRV_END
      END
    ),
    MAX(
      CASE
        WHEN (
          MEC_IND <> '0' OR MEC_IND IS NULL
        )
        THEN MAX_SRV_INCUR_DT
        ELSE Z.SRV_BEGIN
      END
    ),
    MIN(CASE WHEN (
      MEC_IND = '0'
    ) THEN MIN_SRV_INCUR_DT ELSE Z.SRV_END END),
    MAX(CASE WHEN (
      MEC_IND = '0'
    ) THEN MAX_SRV_INCUR_DT ELSE Z.SRV_BEGIN END)
  FROM GETPRVDR2A, TEMP_INPUT AS Z
  GROUP BY
    PROVIDER_KEY_LAST_NAME,
    PROVIDER_KEY_FIRST_INITIAL,
    PROVIDER_STATE,
    PROVIDER_PHONE_NUMBER,
    PROVIDER_UNIQUE_NUMBER
  ORDER BY
    PROVIDER_KEY_LAST_NAME,
    PROVIDER_KEY_FIRST_INITIAL,
    PROVIDER_STATE,
    PROVIDER_PHONE_NUMBER,
    PROVIDER_UNIQUE_NUMBER
), GETPRVDR2(PROVIDER_KEY_LAST_NAME, PROVIDER_KEY_FIRST_INITIAL, PROVIDER_STATE, PROVIDER_PHONE_NUMBER, PROVIDER_UNIQUE_NUMBER, MIN_CLAIM_DATE, MAX_CLAIM_DATE, IN_MIN_SRV_INCUR_DT, IN_MAX_SRV_INCUR_DT, OUT_MIN_SRV_INCUR_DT, OUT_MAX_SRV_INCUR_DT, MIN_MEC_IND, MAX_MEC_IND, IN_PROC_COUNT, IN_CHARGE_AMT, IN_CVR_EXP_AMT, IN_NET_PAID, OUT_PROC_COUNT, OUT_CHARGE_AMT, OUT_CVR_EXP_AMT, OUT_NET_PAID) AS (
  SELECT
    GETPRVDR2A.PROVIDER_KEY_LAST_NAME,
    GETPRVDR2A.PROVIDER_KEY_FIRST_INITIAL,
    GETPRVDR2A.PROVIDER_STATE,
    GETPRVDR2A.PROVIDER_PHONE_NUMBER,
    GETPRVDR2A.PROVIDER_UNIQUE_NUMBER,
    GETPRVDR2B.MIN_CLM_KEY_DT,
    GETPRVDR2B.MAX_CLM_KEY_DT,
    GETPRVDR2B.IN_MIN_SRV_INCUR_DT,
    GETPRVDR2B.IN_MAX_SRV_INCUR_DT,
    GETPRVDR2B.OUT_MIN_SRV_INCUR_DT,
    GETPRVDR2B.OUT_MAX_SRV_INCUR_DT,
    MIN(
      CASE
        WHEN GETPRVDR2A.CLM_INFO_KEY_ID = GETPRVDR2B.MIN_CLM_INFO_KEY_ID
        THEN GETPRVDR2A.MEC_IND
        ELSE 'X'
      END
    ),
    MIN(
      CASE
        WHEN GETPRVDR2A.CLM_INFO_KEY_ID = GETPRVDR2B.MAX_CLM_INFO_KEY_ID
        THEN GETPRVDR2A.MEC_IND
        ELSE 'X'
      END
    ),
    SUM(IN_PROC_COUNT),
    SUM(IN_CHARGE_AMT),
    SUM(IN_CVR_EXP_AMT),
    SUM(IN_NET_PAID),
    SUM(OUT_PROC_COUNT),
    SUM(OUT_CHARGE_AMT),
    SUM(OUT_CVR_EXP_AMT),
    SUM(OUT_NET_PAID)
  FROM GETPRVDR2A, GETPRVDR2B
  WHERE
    GETPRVDR2A.PROVIDER_KEY_LAST_NAME = GETPRVDR2B.PROVIDER_KEY_LAST_NAME
    AND GETPRVDR2A.PROVIDER_KEY_FIRST_INITIAL = GETPRVDR2B.PROVIDER_KEY_FIRST_INITIAL
    AND GETPRVDR2A.PROVIDER_STATE = GETPRVDR2B.PROVIDER_STATE
    AND GETPRVDR2A.PROVIDER_PHONE_NUMBER = GETPRVDR2B.PROVIDER_PHONE_NUMBER
    AND GETPRVDR2A.PROVIDER_UNIQUE_NUMBER = GETPRVDR2B.PROVIDER_UNIQUE_NUMBER
  GROUP BY
    GETPRVDR2A.PROVIDER_KEY_LAST_NAME,
    GETPRVDR2A.PROVIDER_KEY_FIRST_INITIAL,
    GETPRVDR2A.PROVIDER_STATE,
    GETPRVDR2A.PROVIDER_PHONE_NUMBER,
    GETPRVDR2A.PROVIDER_UNIQUE_NUMBER,
    GETPRVDR2B.MIN_CLM_KEY_DT,
    GETPRVDR2B.MAX_CLM_KEY_DT,
    GETPRVDR2B.IN_MIN_SRV_INCUR_DT,
    GETPRVDR2B.IN_MAX_SRV_INCUR_DT,
    GETPRVDR2B.OUT_MIN_SRV_INCUR_DT,
    GETPRVDR2B.OUT_MAX_SRV_INCUR_DT
  ORDER BY
    GETPRVDR2A.PROVIDER_KEY_LAST_NAME,
    GETPRVDR2A.PROVIDER_KEY_FIRST_INITIAL,
    GETPRVDR2A.PROVIDER_STATE,
    GETPRVDR2A.PROVIDER_PHONE_NUMBER,
    GETPRVDR2A.PROVIDER_UNIQUE_NUMBER,
    GETPRVDR2B.MIN_CLM_KEY_DT,
    GETPRVDR2B.MAX_CLM_KEY_DT,
    GETPRVDR2B.IN_MIN_SRV_INCUR_DT,
    GETPRVDR2B.IN_MAX_SRV_INCUR_DT,
    GETPRVDR2B.OUT_MIN_SRV_INCUR_DT,
    GETPRVDR2B.OUT_MAX_SRV_INCUR_DT
)
SELECT
  COALESCE(LTRIM(RTRIM(CHR(GETPRVDR1.PROVIDER_KEY_LAST_NAME))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(GETPRVDR1.PROVIDER_KEY_FIRST_INITIAL))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(GETPRVDR1.PROVIDER_STATE))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(GETPRVDR1.PROVIDER_PHONE_NUMBER))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(GETPRVDR1.PROVIDER_UNIQUE_NUMBER))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(PRVD_KEY_ID))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(PROVIDER_LAST_NAME))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(PROVIDER_FIRST_NAME))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(GROUP_NAME))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(ADDRESS))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(CITY))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(STATE))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(MAILING_ZIP))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(PROVIDER_RNC_ZIP))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(ZIP3))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(PPO_EFF_DT))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(PPO_NUM))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(PPO_INDICATOR))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(PHONE))), ' ') || '|' || SUBSTRING(COALESCE(LTRIM(RTRIM(CHR(PROVIDER_TIN))), ' '), 2, 10) || '|' || COALESCE(LTRIM(RTRIM(CHR(PROVIDER_SPECIALTY_1))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(PROVIDER_SPECIALTY_PERCENT_1))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(SPECIALTY_1_EFFECTIVE_DATE))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(PROVIDER_SPECIALTY_2))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(PROVIDER_SPECIALTY_PERCENT_2))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(SPECIALTY_2_EFFECTIVE_DATE))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(PROVIDER_MEC_SCHEDULE))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(PROVIDER_TRUE_SPECIALTY_1))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(TRUE_SPECIALTY_1_ENTER_DATE))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(PROVIDER_TRUE_SPECIALTY_2))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(TRUE_SPECIALTY_2_ENTER_DATE))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(PROVIDER_ARRANGEMENT_NUMBER))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(PROVIDER_NPI_NUMBER))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(PPO_CANC_DT))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(PRVD_ACT_STRT_1_DT))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(PRVD_ACT_STRT_2_DT))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(PRVD_ACT_STOP_1_DT))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(PRVD_ACT_STOP_2_DT))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(CUR_REC_IND))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(UPDT_DT))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(CYCLE_DT))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(SPECIAL_MEC))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(SPECIAL_BUMP))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(VENDOR))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(STANDARD_SCHEDULE))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(MIN_CLAIM_DATE))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(MAX_CLAIM_DATE))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(IN_MIN_SRV_INCUR_DT))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(IN_MAX_SRV_INCUR_DT))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(OUT_MIN_SRV_INCUR_DT))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(OUT_MAX_SRV_INCUR_DT))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(MIN_MEC_IND))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(MAX_MEC_IND))), ' ') || '|' || COALESCE(LTRIM(RTRIM(CHR(IN_PROC_COUNT))), '0') || '|' || COALESCE(LTRIM(RTRIM(CHR(IN_CHARGE_AMT))), '0.0') || '|' || COALESCE(LTRIM(RTRIM(CHR(IN_CVR_EXP_AMT))), '0.0') || '|' || COALESCE(LTRIM(RTRIM(CHR(IN_NET_PAID))), '0.0') || '|' || COALESCE(LTRIM(RTRIM(CHR(OUT_PROC_COUNT))), '0') || '|' || COALESCE(LTRIM(RTRIM(CHR(OUT_CHARGE_AMT))), '0.0') || '|' || COALESCE(LTRIM(RTRIM(CHR(OUT_CVR_EXP_AMT))), '0.0') || '|' || COALESCE(LTRIM(RTRIM(CHR(OUT_NET_PAID))), '0.0') AS SQLSTRING
FROM GETPRVDR1
LEFT OUTER JOIN GETPRVDR2
  ON GETPRVDR1.PROVIDER_KEY_LAST_NAME = GETPRVDR2.PROVIDER_KEY_LAST_NAME
  AND GETPRVDR1.PROVIDER_KEY_FIRST_INITIAL = GETPRVDR2.PROVIDER_KEY_FIRST_INITIAL
  AND GETPRVDR1.PROVIDER_STATE = GETPRVDR2.PROVIDER_STATE
  AND GETPRVDR1.PROVIDER_PHONE_NUMBER = GETPRVDR2.PROVIDER_PHONE_NUMBER
  AND GETPRVDR1.PROVIDER_UNIQUE_NUMBER = GETPRVDR2.PROVIDER_UNIQUE_NUMBER
WHERE
  (
    UPDT_DT = '2013-12-13' AND NOT MIN_MEC_IND IS NULL
  )
  OR UPDT_DT <> '2013-12-13'
ORDER BY
  GETPRVDR1.PROVIDER_KEY_LAST_NAME,
  GETPRVDR1.PROVIDER_KEY_FIRST_INITIAL,
  GETPRVDR1.PROVIDER_STATE,
  GETPRVDR1.PROVIDER_PHONE_NUMBER,
  GETPRVDR1.PROVIDER_UNIQUE_NUMBER
