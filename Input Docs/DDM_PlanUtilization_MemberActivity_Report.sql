WITH
TEMP_INPUT (DT_BEGIN, DT_END, SRV_BEGIN, SRV_END) AS
(SELECT
     '2024-01-01',
     '2026-01-12',
     '2024-01-01',
     '2026-01-12'
 FROM SYSIBM.SYSDUMMY1
 GROUP BY
     '2024-01-01',
     '2026-01-12',
     '2024-01-01',
     '2026-01-12'
),

-- Get latest claim version per claim key
TEMPLSTCLM (CLM_KEY_FCN, REC_TYP_CD, CLM_INFO_KEY_ID) AS (
SELECT
    D.CLM_KEY_FCN,
    MAX(D.REC_TYP_CD),
    MAX(D.CLM_INFO_KEY_ID)
FROM
    TEMP_INPUT Z,
    F0518DBA.TDCLM_INFO D
WHERE
        D.CLM_KEY_DT       BETWEEN Z.DT_BEGIN AND Z.DT_END
    AND D.CLM_HOW_PRCSD_CD NOT IN ('4', '6')
    AND D.CLM_STTS_CD      NOT IN ('J', 'D')
    AND D.REC_TYP_CD       IN ('A', 'B')
GROUP BY D.CLM_KEY_FCN
),

-- Deduplicate claimant (member) to latest active record per natural key
GETCLMNT1D (
    CLMNT_CUST_KEY_NUM,
    CLMNT_EMPE_KEY_NUM,
    CLMNT_PTNT_KEY_REL_CD,
    CLMNT_PTNT_KEY_REL_SEQ,
    CLMNT_KEY_ID
) AS (
SELECT
    C.CUST_DNT_KEY_NUM,
    C.EMPE_KEY_NUM,
    C.EMPE_PTNT_KEY_REL_CD,
    C.EMPE_PTNT_KEY_REL_SEQ,
    MAX(C.CLMNT_KEY_ID)
FROM
    F0518DBA.TDCLMNT_INFO C
WHERE
    C.CUR_REC_IND = 'Y'
GROUP BY
    C.CUST_DNT_KEY_NUM,
    C.EMPE_KEY_NUM,
    C.EMPE_PTNT_KEY_REL_CD,
    C.EMPE_PTNT_KEY_REL_SEQ
),

-- Full claimant attributes joined to deduped key
GETCLMNT1 (
    CLMNT_CUST_KEY_NUM,
    CLMNT_EMPE_KEY_NUM,
    CLMNT_PTNT_KEY_REL_CD,
    CLMNT_PTNT_KEY_REL_SEQ,
    CLMNT_KEY_ID,
    SUBSCR_ID,
    PTNT_LAST_NM,
    PTNT_FIRST_NM,
    PTNT_BIRTH_DT,
    PTNT_SEX_CD,
    PTNT_REL_CD,
    EMPE_LAST_NM,
    EMPE_FIRST_NM,
    CUST_NUM,
    CLM_BRANCH_ID,
    SUBDIV_ID,
    CLMNT_EFF_DT,
    CLMNT_CANC_DT,
    CUR_REC_IND,
    UPDT_DT
) AS (
SELECT
    C.CUST_DNT_KEY_NUM,
    C.EMPE_KEY_NUM,
    C.EMPE_PTNT_KEY_REL_CD,
    C.EMPE_PTNT_KEY_REL_SEQ,
    C.CLMNT_KEY_ID,
    C.SUBSCR_ID,
    C.PTNT_LST_NM,
    C.PTNT_FRST_NM,
    C.PTNT_BIRTH_DT,
    C.PTNT_SEX_CD,
    C.PTNT_REL_CD,
    C.EMPE_LST_NM,
    C.EMPE_FRST_NM,
    C.CUST_NUM,
    C.CLM_BRANCH_ID,
    C.SUBDIV_ID,
    C.CLMNT_EFF_DT,
    C.CLMNT_CANC_DT,
    C.CUR_REC_IND,
    C.UPDT_DT
FROM
    F0518DBA.TDCLMNT_INFO C,
    GETCLMNT1D D
WHERE
    C.CLMNT_KEY_ID = D.CLMNT_KEY_ID
),

-- Claim-level financial rollup per claimant
GETCLMNT2A (
    CLMNT_CUST_KEY_NUM,
    CLMNT_EMPE_KEY_NUM,
    CLMNT_PTNT_KEY_REL_CD,
    CLMNT_PTNT_KEY_REL_SEQ,
    CLM_INFO_KEY_ID,
    CLM_KEY_DT,
    CLM_ORTH_IND,
    CLM_ORTH_PY_IND,
    PROC_COUNT,
    CHRG_AMT,
    CVR_EXP_AMT,
    DED_AMT,
    BEN_AMT,
    NET_PAID_AMT,
    COB_SAV_AMT,
    MAX_XCD_AMT,
    RC_PRO_AMT,
    VND_SAV_AMT,
    NETWRK_FEE_AMT,
    OOP_AMT
) AS (
SELECT
    C.CUST_DNT_KEY_NUM,
    C.EMPE_KEY_NUM,
    C.EMPE_PTNT_KEY_REL_CD,
    C.EMPE_PTNT_KEY_REL_SEQ,
    D.CLM_INFO_KEY_ID,
    D.CLM_KEY_DT,
    D.CLM_ORTH_IND,
    D.CLM_ORTH_PY_IND,
    SUM(CASE WHEN (F.ORTH_UNIT_CNT > 1
                  AND D.CLM_ORTH_PY_IND NOT IN ('1','2','3','4','5'))
             THEN F.ORTH_UNIT_CNT
             ELSE 1
        END)                                        AS PROC_COUNT,
    SUM(CASE WHEN LTRIM(RTRIM(F.MEC_IND)) = '0'
             THEN F.CHRG_FEE_AMT
             WHEN F.PRVD_ORIG_FEE_AMT > 0
             THEN F.PRVD_ORIG_FEE_AMT
             ELSE F.CHRG_FEE_AMT
        END)                                        AS CHRG_AMT,
    SUM(F.CVR_EXP_AMT)                             AS CVR_EXP_AMT,
    SUM(F.DED_AMT)                                  AS DED_AMT,
    SUM(F.BEN_AMT)                                  AS BEN_AMT,
    SUM(F.CLM_NET_PD_AMT)                           AS NET_PAID_AMT,
    SUM(F.NON_DUPE_AMT)                             AS COB_SAV_AMT,
    SUM(F.MAX_XCD_NOT_CVR_AMT)                      AS MAX_XCD_AMT,
    SUM(F.RC_PRO_AMT)                               AS RC_PRO_AMT,
    SUM(F.VND_SAV_AMT)                              AS VND_SAV_AMT,
    SUM(F.NETWRK_ACCS_FEE_AMT)                      AS NETWRK_FEE_AMT,
    SUM(F.OOP_EXP_AMT)                              AS OOP_AMT
FROM
    TEMP_INPUT              Z,
    TEMPLSTCLM              T,
    F0518DBA.TDCLM_INFO     D,
    F0518DBA.TDCLMNT_INFO   C,
    F0518DBA.TDPROC_FACT    F
WHERE
        D.CLM_KEY_DT       BETWEEN Z.DT_BEGIN AND Z.DT_END
    AND F.SRV_INCUR_DT     BETWEEN Z.SRV_BEGIN AND Z.SRV_END
    AND D.CLM_HOW_PRCSD_CD NOT IN ('4', '6')
    AND D.CLM_STTS_CD      NOT IN ('J', 'D')
    AND D.REC_TYP_CD       <> 'C'
    AND T.REC_TYP_CD        = 'B'
    AND F.CHRG_STTS_CD     IN ('1', '4')
    AND F.PROC_STTS_IND    <> 'D'
    AND F.CVR_EXP_AMT       > 0
    AND (F.MCR_ACT_CD = 'AB' OR SUBSTR(F.MCR_RSN_CD,1,1) <> 'A' OR F.MCR_RSN_CD IS NULL)
    AND (D.CLM_ORTH_PY_IND NOT IN ('1','2','3','4','5')
         OR (D.CLM_ORTH_PY_IND IN ('1','2','3','4','5')
             AND F.SRV_INCUR_DT BETWEEN Z.SRV_BEGIN AND Z.SRV_END
             AND F.CLM_NET_PD_AMT > 0))
    AND T.CLM_KEY_FCN       = D.CLM_KEY_FCN
    AND T.CLM_INFO_KEY_ID   = D.CLM_INFO_KEY_ID
    AND D.CLM_INFO_KEY_ID   = F.CLM_INFO_KEY_ID
    AND C.CLMNT_KEY_ID      = F.CLMNT_KEY_ID
GROUP BY
    C.CUST_DNT_KEY_NUM,
    C.EMPE_KEY_NUM,
    C.EMPE_PTNT_KEY_REL_CD,
    C.EMPE_PTNT_KEY_REL_SEQ,
    D.CLM_INFO_KEY_ID,
    D.CLM_KEY_DT,
    D.CLM_ORTH_IND,
    D.CLM_ORTH_PY_IND
),

-- Rollup to claimant-level summary across all claims
GETCLMNT2B (
    CLMNT_CUST_KEY_NUM,
    CLMNT_EMPE_KEY_NUM,
    CLMNT_PTNT_KEY_REL_CD,
    CLMNT_PTNT_KEY_REL_SEQ,
    CLM_COUNT,
    ORTH_CLM_COUNT,
    MIN_CLM_KEY_DT,
    MAX_CLM_KEY_DT,
    MIN_SRV_DT,
    MAX_SRV_DT,
    TOT_PROC_COUNT,
    TOT_CHRG_AMT,
    TOT_CVR_EXP_AMT,
    TOT_DED_AMT,
    TOT_BEN_AMT,
    TOT_NET_PAID_AMT,
    TOT_COB_SAV_AMT,
    TOT_MAX_XCD_AMT,
    TOT_RC_PRO_AMT,
    TOT_VND_SAV_AMT,
    TOT_NETWRK_FEE_AMT,
    TOT_OOP_AMT
) AS (
SELECT
    CLMNT_CUST_KEY_NUM,
    CLMNT_EMPE_KEY_NUM,
    CLMNT_PTNT_KEY_REL_CD,
    CLMNT_PTNT_KEY_REL_SEQ,
    COUNT(DISTINCT CLM_INFO_KEY_ID)                                AS CLM_COUNT,
    COUNT(DISTINCT CASE WHEN CLM_ORTH_IND = 'Y'
                        THEN CLM_INFO_KEY_ID END)                  AS ORTH_CLM_COUNT,
    MIN(CLM_KEY_DT)                                                AS MIN_CLM_KEY_DT,
    MAX(CLM_KEY_DT)                                                AS MAX_CLM_KEY_DT,
    MIN(CASE WHEN CLM_ORTH_PY_IND NOT IN ('1','2','3','4','5')
             THEN CLM_KEY_DT
             ELSE '9999-12-31' END)                                AS MIN_SRV_DT,
    MAX(CASE WHEN CLM_ORTH_PY_IND NOT IN ('1','2','3','4','5')
             THEN CLM_KEY_DT
             ELSE '0001-01-01' END)                                AS MAX_SRV_DT,
    SUM(PROC_COUNT)                                                AS TOT_PROC_COUNT,
    SUM(CHRG_AMT)                                                  AS TOT_CHRG_AMT,
    SUM(CVR_EXP_AMT)                                               AS TOT_CVR_EXP_AMT,
    SUM(DED_AMT)                                                   AS TOT_DED_AMT,
    SUM(BEN_AMT)                                                   AS TOT_BEN_AMT,
    SUM(NET_PAID_AMT)                                              AS TOT_NET_PAID_AMT,
    SUM(COB_SAV_AMT)                                               AS TOT_COB_SAV_AMT,
    SUM(MAX_XCD_AMT)                                               AS TOT_MAX_XCD_AMT,
    SUM(RC_PRO_AMT)                                                AS TOT_RC_PRO_AMT,
    SUM(VND_SAV_AMT)                                               AS TOT_VND_SAV_AMT,
    SUM(NETWRK_FEE_AMT)                                            AS TOT_NETWRK_FEE_AMT,
    SUM(OOP_AMT)                                                   AS TOT_OOP_AMT
FROM GETCLMNT2A
GROUP BY
    CLMNT_CUST_KEY_NUM,
    CLMNT_EMPE_KEY_NUM,
    CLMNT_PTNT_KEY_REL_CD,
    CLMNT_PTNT_KEY_REL_SEQ
),

-- Plan contract attributes per claimant's customer
GETPLNATTR (
    CUST_KEY_ID,
    PLN_KEY_ID,
    PLN_GRP_KEY_NUM,
    PLN_KEY_NUM,
    ASO_IND,
    SITUS_CD,
    SCHD_TYP_CD,
    PLN_CVR_CD,
    RNC_PCT_USG_CD,
    PLN_TYP_CD,
    PRVD_NETWRK_ID,
    PLN_EFF_DT,
    PLN_CANC_DT,
    CUST_NUM,
    CUST_NM,
    CLM_OFC_NUM
) AS (
SELECT
    CU.CUST_KEY_ID,
    PL.PLN_KEY_ID,
    PL.PLN_GRP_KEY_NUM,
    PL.PLN_KEY_NUM,
    CASE WHEN PL.ASO_IND = '1' THEN 'A'
         WHEN PL.ASO_IND = '2' THEN 'I'
         ELSE 'U'
    END,
    PL.SITUS_CD,
    PL.SCHD_TYP_CD,
    PL.PLN_CVR_CD,
    PL.RNC_PCT_USG_CD,
    PL.PLN_TYP_CD,
    PL.PRVD_NETWRK_ID,
    PC.PLN_EFF_DT,
    PC.PLN_CANC_DT,
    CU.CUST_NUM,
    PC.CUST_NM,
    PL.CLM_OFC_NUM
FROM
    F0518DBA.TDPLN         PL,
    F0518DBA.TDPLN_CNTRC   PC,
    F0518DBA.TDCUST_INFO   CU
WHERE
        PL.PLN_GRP_KEY_NUM  = PC.PLN_GRP_KEY_NUM
    AND PL.PLN_KEY_NUM      = PC.PLN_KEY_NUM
    AND PC.PLN_GRP_KEY_NUM  = CU.CUST_KEY_ID
    AND PC.PLN_CANC_DT      > '2024-01-01'
),

-- Procedure provision limits per plan for utilisation comparison
GETPROCPRVSN (
    PLN_GRP_KEY_NUM,
    PLN_KEY_NUM,
    PROC_KEY_CD,
    PY_TYP_CD,
    DED_TYP_CD,
    MAX_TYP_CD,
    RC_PCT,
    PPO_PCT,
    PPO_DED_CD,
    NL_CD,
    LI_PR_NUM,
    MIN_AGE,
    MAX_AGE,
    HOSP_IND,
    CONJ_IND
) AS (
SELECT
    PP.PLN_GRP_KEY_NUM,
    PP.PLN_KEY_NUM,
    PP.PROC_KEY_CD,
    PP.PY_TYP_CD,
    PP.DED_TYP_CD,
    PP.MAX_TYP_CD,
    PP.RC_PCT,
    PP.PPO_PCT,
    PP.PPO_DED_CD,
    PP.NL_CD,
    PP.LI_PR_NUM,
    PP.MIN_AGE,
    PP.MAX_AGE,
    PP.HOSP_IND,
    PP.CONJ_IND
FROM
    F0518DBA.TDPROC_PRVSN PP
WHERE
    PP.CUR_REC_IND = 'Y'
),

-- Procedure-level detail per claimant for category breakdown
GETPROCDETAIL (
    CLMNT_CUST_KEY_NUM,
    CLMNT_EMPE_KEY_NUM,
    CLMNT_PTNT_KEY_REL_CD,
    CLMNT_PTNT_KEY_REL_SEQ,
    PROC_CD,
    PROC_CTGY,
    SRV_YEAR,
    SRV_MONTH,
    MEC_IND,
    NTWRK_IND,
    VND_ID,
    TOOTH_NUM,
    SRFC_ARCH_CD,
    PROC_COUNT,
    CHRG_AMT,
    CVR_EXP_AMT,
    DED_AMT,
    BEN_AMT,
    NET_PAID_AMT
) AS (
SELECT
    C.CUST_DNT_KEY_NUM,
    C.EMPE_KEY_NUM,
    C.EMPE_PTNT_KEY_REL_CD,
    C.EMPE_PTNT_KEY_REL_SEQ,
    A.TLT_PROC_KEY_CD,
    SUBSTR(A.TLT_PROC_KEY_CD, 1, 2),
    YEAR(F.SRV_INCUR_DT),
    MONTH(F.SRV_INCUR_DT),
    LTRIM(RTRIM(F.MEC_IND)),
    CASE WHEN LTRIM(RTRIM(F.MEC_IND)) = '0' THEN 'OON'
         WHEN F.VND_ID IN (2,3,4,5,6,7,8,9,10,11,12,13,14,15,25,26,30,32) THEN 'PLUS'
         ELSE 'PDP'
    END,
    CASE WHEN LTRIM(RTRIM(F.MEC_IND)) = '0' THEN 0
         WHEN F.VND_ID IN (2,3,4,5,6,7,8,9,10,11,12,13,14,15,25,26,30,32) THEN F.VND_ID
         ELSE 1
    END,
    F.TOOTH_NUM,
    F.SRFC_ARCH_CD,
    SUM(CASE WHEN (F.ORTH_UNIT_CNT > 1
                  AND D.CLM_ORTH_PY_IND NOT IN ('1','2','3','4','5'))
             THEN F.ORTH_UNIT_CNT
             ELSE 1
        END),
    SUM(CASE WHEN LTRIM(RTRIM(F.MEC_IND)) = '0' THEN F.CHRG_FEE_AMT
             WHEN F.PRVD_ORIG_FEE_AMT > 0 THEN F.PRVD_ORIG_FEE_AMT
             ELSE F.CHRG_FEE_AMT
        END),
    SUM(F.CVR_EXP_AMT),
    SUM(F.DED_AMT),
    SUM(F.BEN_AMT),
    SUM(F.CLM_NET_PD_AMT)
FROM
    TEMP_INPUT              Z,
    TEMPLSTCLM              T,
    F0518DBA.TDCLM_INFO     D,
    F0518DBA.TDCLMNT_INFO   C,
    F0518DBA.TDPROC_ADA     A,
    F0518DBA.TDPROC_FACT    F
WHERE
        D.CLM_KEY_DT       BETWEEN Z.DT_BEGIN AND Z.DT_END
    AND F.SRV_INCUR_DT     BETWEEN Z.SRV_BEGIN AND Z.SRV_END
    AND D.CLM_HOW_PRCSD_CD NOT IN ('4', '6')
    AND D.CLM_STTS_CD      NOT IN ('J', 'D')
    AND D.REC_TYP_CD       <> 'C'
    AND T.REC_TYP_CD        = 'B'
    AND F.CHRG_STTS_CD     IN ('1', '4')
    AND F.PROC_STTS_IND    <> 'D'
    AND F.CVR_EXP_AMT       > 0
    AND (F.MCR_ACT_CD = 'AB' OR SUBSTR(F.MCR_RSN_CD,1,1) <> 'A' OR F.MCR_RSN_CD IS NULL)
    AND (D.CLM_ORTH_PY_IND NOT IN ('1','2','3','4','5')
         OR (D.CLM_ORTH_PY_IND IN ('1','2','3','4','5')
             AND F.SRV_INCUR_DT BETWEEN Z.SRV_BEGIN AND Z.SRV_END
             AND F.CLM_NET_PD_AMT > 0))
    AND T.CLM_KEY_FCN       = D.CLM_KEY_FCN
    AND T.CLM_INFO_KEY_ID   = D.CLM_INFO_KEY_ID
    AND D.CLM_INFO_KEY_ID   = F.CLM_INFO_KEY_ID
    AND C.CLMNT_KEY_ID      = F.CLMNT_KEY_ID
    AND A.PROC_KEY_ID       = F.PROC_KEY_ID
GROUP BY
    C.CUST_DNT_KEY_NUM,
    C.EMPE_KEY_NUM,
    C.EMPE_PTNT_KEY_REL_CD,
    C.EMPE_PTNT_KEY_REL_SEQ,
    A.TLT_PROC_KEY_CD,
    SUBSTR(A.TLT_PROC_KEY_CD, 1, 2),
    YEAR(F.SRV_INCUR_DT),
    MONTH(F.SRV_INCUR_DT),
    LTRIM(RTRIM(F.MEC_IND)),
    CASE WHEN LTRIM(RTRIM(F.MEC_IND)) = '0' THEN 'OON'
         WHEN F.VND_ID IN (2,3,4,5,6,7,8,9,10,11,12,13,14,15,25,26,30,32) THEN 'PLUS'
         ELSE 'PDP'
    END,
    CASE WHEN LTRIM(RTRIM(F.MEC_IND)) = '0' THEN 0
         WHEN F.VND_ID IN (2,3,4,5,6,7,8,9,10,11,12,13,14,15,25,26,30,32) THEN F.VND_ID
         ELSE 1
    END,
    F.TOOTH_NUM,
    F.SRFC_ARCH_CD
)


SELECT
    COALESCE(LTRIM(RTRIM(CHAR(M.CUST_NUM))),             ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(M.CUST_NM))),              ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(M.PLN_GRP_KEY_NUM))),      ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(M.PLN_KEY_NUM))),          ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(M.ASO_IND))),              ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(M.SITUS_CD))),             ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(M.SCHD_TYP_CD))),          ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(M.PLN_CVR_CD))),           ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(M.RNC_PCT_USG_CD))),       ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(M.PLN_TYP_CD))),           ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(M.PRVD_NETWRK_ID))),       ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(M.PLN_EFF_DT))),           ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(M.PLN_CANC_DT))),          ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(CL.SUBSCR_ID))),           ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(CL.PTNT_LAST_NM))),        ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(CL.PTNT_FIRST_NM))),       ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(CL.PTNT_BIRTH_DT))),       ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(CL.PTNT_SEX_CD))),         ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(CL.PTNT_REL_CD))),         ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(CL.EMPE_LAST_NM))),        ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(CL.EMPE_FIRST_NM))),       ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(CL.CLMNT_EFF_DT))),        ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(CL.CLMNT_CANC_DT))),       ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(CS.CLM_COUNT))),           '0') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(CS.ORTH_CLM_COUNT))),      '0') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(CS.MIN_CLM_KEY_DT))),      ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(CS.MAX_CLM_KEY_DT))),      ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(CS.MIN_SRV_DT))),          ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(CS.MAX_SRV_DT))),          ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(CS.TOT_PROC_COUNT))),      '0') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(CS.TOT_CHRG_AMT))),      '0.0') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(CS.TOT_CVR_EXP_AMT))),  '0.0') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(CS.TOT_DED_AMT))),       '0.0') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(CS.TOT_BEN_AMT))),       '0.0') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(CS.TOT_NET_PAID_AMT))), '0.0') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(CS.TOT_COB_SAV_AMT))),  '0.0') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(CS.TOT_MAX_XCD_AMT))),  '0.0') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(CS.TOT_RC_PRO_AMT))),   '0.0') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(CS.TOT_VND_SAV_AMT))),  '0.0') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(CS.TOT_NETWRK_FEE_AMT))),'0.0') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(CS.TOT_OOP_AMT))),       '0.0') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(PD.PROC_CD))),             ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(PD.PROC_CTGY))),           ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(PD.SRV_YEAR))),            ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(PD.SRV_MONTH))),           ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(PD.MEC_IND))),             ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(PD.NTWRK_IND))),           ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(PD.VND_ID))),              ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(PD.TOOTH_NUM))),           ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(PD.SRFC_ARCH_CD))),        ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(PD.PROC_COUNT))),          '0') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(PD.CHRG_AMT))),          '0.0') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(PD.CVR_EXP_AMT))),       '0.0') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(PD.DED_AMT))),            '0.0') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(PD.BEN_AMT))),            '0.0') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(PD.NET_PAID_AMT))),       '0.0') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(PP.PY_TYP_CD))),           ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(PP.DED_TYP_CD))),          ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(PP.MAX_TYP_CD))),          ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(PP.RC_PCT))),              ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(PP.PPO_PCT))),             ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(PP.NL_CD))),               ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(PP.LI_PR_NUM))),           ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(PP.MIN_AGE))),             ' ') || '|' ||
    COALESCE(LTRIM(RTRIM(CHAR(PP.MAX_AGE))),             ' ')  AS SQLSTRING

FROM
    GETCLMNT1   CL
    INNER JOIN GETCLMNT2B  CS
        ON  CL.CLMNT_CUST_KEY_NUM        = CS.CLMNT_CUST_KEY_NUM
        AND CL.CLMNT_EMPE_KEY_NUM        = CS.CLMNT_EMPE_KEY_NUM
        AND CL.CLMNT_PTNT_KEY_REL_CD     = CS.CLMNT_PTNT_KEY_REL_CD
        AND CL.CLMNT_PTNT_KEY_REL_SEQ    = CS.CLMNT_PTNT_KEY_REL_SEQ
    INNER JOIN GETPROCDETAIL  PD
        ON  CL.CLMNT_CUST_KEY_NUM        = PD.CLMNT_CUST_KEY_NUM
        AND CL.CLMNT_EMPE_KEY_NUM        = PD.CLMNT_EMPE_KEY_NUM
        AND CL.CLMNT_PTNT_KEY_REL_CD     = PD.CLMNT_PTNT_KEY_REL_CD
        AND CL.CLMNT_PTNT_KEY_REL_SEQ    = PD.CLMNT_PTNT_KEY_REL_SEQ
    LEFT OUTER JOIN GETPLNATTR  M
        ON  CL.CUST_NUM                  = M.CUST_NUM
        AND CL.CLM_BRANCH_ID             = M.CLM_OFC_NUM
    LEFT OUTER JOIN GETPROCPRVSN  PP
        ON  M.PLN_GRP_KEY_NUM            = PP.PLN_GRP_KEY_NUM
        AND M.PLN_KEY_NUM                = PP.PLN_KEY_NUM
        AND PD.PROC_CD                   = PP.PROC_KEY_CD

WHERE
    CS.CLM_COUNT > 0

ORDER BY
    M.CUST_NUM,
    M.PLN_GRP_KEY_NUM,
    M.PLN_KEY_NUM,
    CL.SUBSCR_ID,
    CL.CLMNT_PTNT_KEY_REL_CD,
    CL.CLMNT_PTNT_KEY_REL_SEQ,
    PD.SRV_YEAR,
    PD.SRV_MONTH,
    PD.PROC_CD,
    PD.NTWRK_IND
;
