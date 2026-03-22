# Discovery, Testing & Iterative Review Workflow

This document expands on the [Solution Design](file:///C:/Users/Vikas.Sunil/.gemini/antigravity/brain/d7014036-cb5f-4d22-90e5-b7b6e38d212c/solution_design.md) with three critical workflow dimensions: a **Discovery Analysis** phase that runs *before* conversion, a **Testing Strategy** to validate correctness, and an **Iterative Developer Review Loop** that shows accuracy, tracks gaps, and allows re-runs.

---

## 1. Discovery Analysis (Pre-Conversion)

> **Goal:** Before translating a single line of SQL, analyze the input query and produce a structured **Discovery Report** that catalogs every element the tool must handle. This gives visibility into complexity *upfront* and becomes the checklist for post-conversion validation.

### What the Discovery Phase Extracts

For each input SQL file, the tool produces:

| Category | What is Extracted | Example from `AllPrvdrWithPaidClaimIndV3SQL.txt` |
| :--- | :--- | :--- |
| **Tables Referenced** | All DDM tables used | `F0518DBA.TDCLM_INFO`, `F0518DBA.TDPRVD_INFO`, `F0518DBA.TDPROC_FACT`, `F0518DBA.TDPROC_ADA` |
| **Columns Referenced** | All columns, grouped by table | `CLM_INFO_KEY_ID`, `CLM_KEY_FCN`, `PRVD_ORIG_FEE_AMT`, `ORTH_UNIT_CNT`, etc. |
| **Mapping Coverage** | Which columns have a known USDH mapping vs. unmapped | ✅ `CLM_INFO_KEY_ID` → `claim_business_key_id` / ❌ `PRVD_ORIG_FEE_AMT` → *not found* |
| **Enumerations Used** | Hardcoded filter values that need translation | `CLM_HOW_PRCSD_CD NOT IN ('4', '6')` → needs enum lookup |
| **Business Logic Blocks** | `CASE WHEN` blocks, `MAX/MIN` key patterns | `MAX(CLM_INFO_KEY_ID)` pattern detected → needs key rewrite |
| **Join Graph** | All joins between tables (implicit & explicit) | `TDCLM_INFO ↔ TDPROC_FACT` via `CLM_INFO_KEY_ID` |
| **CTEs & Dependencies** | CTE dependency tree | `TEMPLSTCLM` → used by `GETPRVDR2A` → used by `GETPRVDR2B` → used by `GETPRVDR2` |
| **Parameters** | Bind variables | `:DATE_BEGIN`, `:DATE_END`, `:SERVICE_BEGIN`, `:SERVICE_END` |
| **DB2-Specific Syntax** | Functions needing dialect conversion | `CHAR()`, `LTRIM(RTRIM())`, `SYSIBM.SYSDUMMY1`, `SUBSTR()` |
| **Complexity Score** | Lines, CTEs, joins, CASE blocks | 680 lines, 6 CTEs, 5 table joins, 8 CASE blocks → **High** |

### Discovery Report Output (Sample)

```
╔══════════════════════════════════════════════════════════════╗
║  DISCOVERY REPORT: AllPrvdrWithPaidClaimIndV3SQL.txt        ║
╠══════════════════════════════════════════════════════════════╣
║  Complexity Score : HIGH (680 lines, 6 CTEs, 5 joins)       ║
║  Tables           : 4 DDM tables referenced                 ║
║  Columns          : 47 unique columns                       ║
║  Mapping Coverage : 38/47 (80.8%) columns mapped            ║
║  Unmapped Columns : 9 columns need manual mapping           ║
║  Enumerations     : 12 hardcoded values need translation    ║
║  Key Patterns     : 2 MAX(KEY_ID) patterns detected         ║
║  DB2 Syntax Items : 14 functions need dialect conversion    ║
║  Parameters       : 4 bind variables                        ║
╠══════════════════════════════════════════════════════════════╣
║  UNMAPPED COLUMNS (require stakeholder input):              ║
║  • TDPRVD_INFO.PRVD_ORIG_FEE_AMT                           ║
║  • TDPRVD_INFO.PRVD_ALT_LOC_LN                             ║
║  • TDPRVD_INFO.PRVD_MSC_LN                                 ║
║  • ...                                                       ║
╚══════════════════════════════════════════════════════════════╝
```

> [!IMPORTANT]
> The Discovery Report is produced **before any conversion attempt**. It allows the team to decide: "Do we have enough context to convert this, or do we need more mappings first?"

---

## 2. Testing Strategy (Post-Conversion Validation)

Testing happens across **4 layers**, from simple to complex:

```mermaid
graph TD
    subgraph L1["Layer 1: Syntax"]
        A["Parse output SQL<br>with sqlglot<br>(Databricks dialect)"]
    end
    subgraph L2["Layer 2: Schema Completeness"]
        B["Verify every USDH table<br>& column exists in registry"]
        C["Verify every enumeration<br>was substituted"]
    end
    subgraph L3["Layer 3: Logic Equivalence"]
        D["Compare CTE structure<br>& join graph"]
        E["Verify key patterns<br>were rewritten correctly"]
        F["Verify CASE WHEN blocks<br>preserve intent"]
    end
    subgraph L4["Layer 4: Data Output"]
        G["Run BOTH queries on<br>sample data"]
        H["Compare row counts<br>& column values"]
    end
    A --> B
    B --> C
    C --> D
    D --> E
    E --> F
    F --> G
    G --> H

    style L1 fill:#2d6a4f,color:#fff
    style L2 fill:#40916c,color:#fff
    style L3 fill:#52b788,color:#000
    style L4 fill:#95d5b2,color:#000
```

### Layer 1: Syntax Validation (Automated)
- Parse the generated Databricks SQL using `sqlglot` with `dialect='databricks'`.
- **Pass/Fail**: Does it parse without errors?
- Catches: missing commas, unbalanced parentheses, invalid function names.

### Layer 2: Schema Completeness (Automated)
- Extract all table and column references from the output SQL.
- Cross-reference against the USDH schema registry (built from the Excel `Table Keys` + `DDM-USDH` sheets).
- **Report:**
    - ✅ `T_DENTAL_CLAIM.claim_business_key_id` — exists in registry
    - ❌ `T_DENTAL_CLAIM.some_hallucinated_column` — **NOT FOUND** in registry
    - ⚠️ `T_DENTAL_CLAIM.supercede_date` — exists but flagged as "complex mapping" in comments
- Verify every hardcoded value in WHERE/CASE clauses was translated through the Enumerations lookup.

### Layer 3: Logic Equivalence (Semi-Automated + LLM-Assisted)
- **CTE Structure Comparison:** Does the converted SQL have the same number and dependency order of CTEs?
- **Join Graph Comparison:** Are the same tables joined, and are the join conditions semantically equivalent?
- **Key Pattern Verification:** For every `MAX(CLM_INFO_KEY_ID)` found in the original, verify the output uses the correct `ORDER BY claim_update_timestamp DESC ... LIMIT 1` or `ROW_NUMBER()` pattern.
- **CASE WHEN Intent Preservation:** Use the LLM to compare each legacy CASE block with its converted version and confirm they express the same business logic (just with different column names/enum values).

### Layer 4: Data Output Comparison (Manual / With Sample Data)
- If sample data is available (or a Databricks environment is accessible):
    1. Run the **legacy SQL** against legacy DDM data → Capture output.
    2. Run the **converted SQL** against USDH data → Capture output.
    3. Compare: row counts, column names, value distributions, aggregated totals.
- This is the **gold standard** test but requires environment access.

---

## 3. Accuracy Dashboard & Iterative Review Loop

> **Goal:** Give the developer a clear picture of "what's done, what's missing, what needs my attention" — then let them fix it and re-run.

### 3a. Conversion Accuracy Report

After each conversion run, the tool generates a **per-query accuracy report**:

```
┌─────────────────────────────────────────────────────────────┐
│  CONVERSION REPORT: AllPrvdrWithPaidClaimIndV3SQL.txt       │
├────────────────────┬──────────┬──────────┬──────────────────┤
│  Category          │ Total    │ Converted│ Status           │
├────────────────────┼──────────┼──────────┼──────────────────┤
│  Tables            │    4     │    4     │ ✅ 100%          │
│  Columns           │   47     │   38     │ ⚠️  80.8%       │
│  Enumerations      │   12     │   12     │ ✅ 100%          │
│  Key Patterns      │    2     │    2     │ ✅ 100%          │
│  CASE Blocks       │    8     │    7     │ ⚠️  87.5%       │
│  Joins             │    5     │    5     │ ✅ 100%          │
│  DB2 Syntax Items  │   14     │   14     │ ✅ 100%          │
│  Parameters        │    4     │    4     │ ✅ 100%          │
├────────────────────┼──────────┼──────────┼──────────────────┤
│  OVERALL           │          │          │ ⚠️  92.7%       │
└────────────────────┴──────────┴──────────┴──────────────────┘

ITEMS NEEDING DEVELOPER ATTENTION:
──────────────────────────────────
1. [UNMAPPED] TDPRVD_INFO.PRVD_ORIG_FEE_AMT
   → No USDH mapping found. Used in CASE WHEN for IN_CHARGE_AMT calc.
   → Action: Provide correct USDH column name.

2. [UNMAPPED] TDPRVD_INFO.PRVD_ALT_LOC_LN
   → No USDH mapping found. Used in GROUP_NAME derivation.
   → Action: Provide correct USDH column name.

3. [REVIEW] CASE block at CTE GETPRVDR1, line 166-189
   → SPECIAL_MEC, SPECIAL_BUMP, VENDOR, STANDARD_SCHEDULE flags.
   → Converted as-is with USDH columns. Verify business logic.
   → Action: Confirm if these flags exist as pre-computed columns in USDH.
```

### 3b. Developer Review & Fix Workflow

```mermaid
graph LR
    A["Tool runs<br>Discovery + Conversion"] --> B["Accuracy Report<br>generated"]
    B --> C{"Developer<br>reviews report"}
    C -- "Provides missing<br>mappings/fixes" --> D["Developer updates<br>mapping overrides file"]
    D --> E["Tool re-runs conversion<br>with updated context"]
    E --> B
    C -- "Approves<br>all items" --> F["Mark query as<br>✅ CONVERTED"]
    F --> G["Move to<br>Testing (Layer 3-4)"]
```

**How the developer interacts:**

1. **Receives the Accuracy Report** (table above) — immediately sees what's at 100% and what needs attention.
2. **Reviews flagged items** — each item has:
    - The exact original SQL line/block
    - The converted SQL line/block (or `[NOT CONVERTED]` placeholder)
    - A suggested action (provide mapping, confirm logic, etc.)
3. **Provides fixes** via a simple **overrides file** (CSV or YAML):
    ```yaml
    column_overrides:
      - ddm: "TDPRVD_INFO.PRVD_ORIG_FEE_AMT"
        usdh: "T_DENTAL_SERVICE_PROVIDER.original_fee_amount"
      - ddm: "TDPRVD_INFO.PRVD_ALT_LOC_LN"
        usdh: "T_DENTAL_SERVICE_PROVIDER.alternate_location_line"
    
    logic_confirmations:
      - block: "SPECIAL_MEC flag (GETPRVDR1:L166)"
        decision: "keep_as_is"  # or "replace_with_column: special_mec_indicator"
    ```
4. **Re-runs the tool** — the tool picks up the overrides, re-converts, and produces an updated accuracy report.
5. **Repeats** until the report shows ✅ 100% on all categories.
6. **Signs off** — the query advances to Layer 3-4 testing.

### 3c. Batch Dashboard (Across All 82 Pricing SQLs)

For tracking progress across the full set of queries:

```
┌──────────────────────────────────────────────────────────────────┐
│  BATCH DASHBOARD: Dental Pricing SQL Migration (82 queries)     │
├─────────────────┬───────────┬───────────┬────────────┬──────────┤
│  Status         │ Count     │ % of Total│ Avg Acc.   │ Blockers │
├─────────────────┼───────────┼───────────┼────────────┼──────────┤
│  ✅ Converted   │   52      │   63.4%   │   96.2%    │    0     │
│  ⚠️ In Review  │   18      │   22.0%   │   84.5%    │   12     │
│  🔴 Blocked     │    7      │    8.5%   │   62.0%    │   23     │
│  ⏳ Pending     │    5      │    6.1%   │    —       │    —     │
├─────────────────┼───────────┼───────────┼────────────┼──────────┤
│  TOTAL          │   82      │  100%     │   89.3%    │   35     │
└─────────────────┴───────────┴───────────┴────────────┴──────────┘

TOP BLOCKERS (across all queries):
1. Missing mapping: TDPRVD_INFO.PRVD_ORIG_FEE_AMT     (affects 14 queries)
2. Missing mapping: TDCLMNT_INFO.CLMNT_BRTH_DT         (affects 8 queries)
3. Unconfirmed logic: VERSION fallback for non-claim tables (affects 6 queries)
```

> [!TIP]
> The "TOP BLOCKERS" view is critical — it shows which **single mapping fix** would unblock the most queries at once, helping the developer prioritize.

---

## 4. End-to-End User/Developer Journey

```mermaid
graph TD
    subgraph PHASE1["Phase 1: Discovery"]
        A["Upload SQL file(s)"] --> B["Run Discovery Analysis"]
        B --> C["Review Discovery Report:<br>tables, columns, mapping gaps"]
        C --> D{"Enough context<br>to proceed?"}
        D -- No --> E["Request additional<br>mappings from stakeholder"]
        E --> B
        D -- Yes --> F["Proceed to Conversion"]
    end

    subgraph PHASE2["Phase 2: Conversion"]
        F --> G["Run Multi-Pass<br>Conversion"]
        G --> H["Review Accuracy Report"]
        H --> I{"All items<br>resolved?"}
        I -- No --> J["Provide overrides<br>& fixes"]
        J --> G
        I -- Yes --> K["Mark as Converted"]
    end

    subgraph PHASE3["Phase 3: Testing"]
        K --> L["Layer 1-2:<br>Syntax + Schema<br>(Automated)"]
        L --> M["Layer 3:<br>Logic Equivalence<br>(LLM-Assisted)"]
        M --> N["Layer 4:<br>Data Comparison<br>(If env available)"]
        N --> O{"Tests pass?"}
        O -- No --> P["Debug & fix<br>specific failures"]
        P --> G
        O -- Yes --> Q["✅ Sign Off"]
    end

    subgraph PHASE4["Phase 4: Batch Tracking"]
        Q --> R["Update Batch<br>Dashboard"]
        R --> S["Pick next<br>SQL from queue"]
        S --> A
    end

    style PHASE1 fill:#1a1a2e,color:#fff
    style PHASE2 fill:#16213e,color:#fff
    style PHASE3 fill:#0f3460,color:#fff
    style PHASE4 fill:#533483,color:#fff
```

### Summary of Touchpoints

| Who | What They Do | When |
| :--- | :--- | :--- |
| **Tool (Automated)** | Runs discovery, conversion, syntax/schema validation | On every run |
| **Developer** | Reviews accuracy report, provides overrides for unmapped items, confirms business logic | After each conversion run |
| **SME / Stakeholder** | Provides missing mappings or confirms business rules when developer escalates | When blockers are identified |
| **QA / Tester** | Runs Layer 4 data comparison tests if environment access is available | After developer sign-off |
| **Project Lead** | Monitors batch dashboard for overall progress and top blockers | Ongoing |

---

## 5. Mock Data Testing Sandbox

> **Goal:** Verify that the converted SQL actually *runs* and produces correct results by executing both the legacy and converted queries against synthetic data — **without needing access to the real MetLife databases**.

### 5a. How It Works — The Dual-Path Approach

```mermaid
graph TD
    subgraph SETUP["Step 1: Generate Mock Data"]
        A["Discovery Report<br>(tables, columns, types)"] --> B["Auto-Generate<br>DDM Mock Tables<br>(Legacy Schema)"]
        A --> C["Auto-Generate<br>USDH Mock Tables<br>(Cloud Schema)"]
        B --> D["Seed with<br>Synthetic Rows<br>(edge cases included)"]
        C --> E["Seed with same<br>Synthetic Rows<br>(transformed format)"]
    end

    subgraph RUN["Step 2: Execute Both Queries"]
        D --> F["Run LEGACY SQL<br>on DDM Mock Tables<br>(DB2 dialect via sqlglot)"]
        E --> G["Run CONVERTED SQL<br>on USDH Mock Tables<br>(PySpark / Databricks)"]
    end

    subgraph COMPARE["Step 3: Compare Outputs"]
        F --> H["Legacy Output<br>DataFrame"]
        G --> I["Converted Output<br>DataFrame"]
        H --> J["Row-by-Row<br>Comparison Engine"]
        I --> J
        J --> K{"Match?"}
        K -- Yes --> L["✅ Test PASSED"]
        K -- No --> M["❌ Diff Report:<br>mismatched rows/columns"]
    end

    style SETUP fill:#1a1a2e,color:#fff
    style RUN fill:#16213e,color:#fff
    style COMPARE fill:#0f3460,color:#fff
```

### 5b. Step 1 — Synthetic Data Generation

The tool **automatically generates** mock data based on the Discovery Report. No manual data creation needed.

**How mock data is created:**

1. **Extract schema from Discovery:** The discovery phase already identifies every table, column, and data type used in the SQL.
2. **Create DDM-side tables (legacy format):** Tables matching the legacy schema (`F0518DBA.TDCLM_INFO`, etc.) with correct column names and types.
3. **Create USDH-side tables (cloud format):** Corresponding tables (`T_DENTAL_CLAIM`, etc.) with the mapped column names.
4. **Seed with aligned synthetic rows:** The *same logical data* is inserted into both sides, but formatted according to each schema's conventions.

**Example — Generating mock data for `TDCLM_INFO` ↔ `T_DENTAL_CLAIM`:**

```python
# DDM Side (Legacy) — using DB2-style values
ddm_claim_info = [
    {"CLM_INFO_KEY_ID": 12345, "CLM_KEY_FCN": "11223344",
     "CLM_HOW_PRCSD_CD": "1",  # legacy enum
     "CLM_STTS_CD": "1",        # legacy enum
     "CLM_KEY_DT": "2025-01-15", "CUR_REC_IND": "Y",
     "REC_TYP_CD": "A"},
    {"CLM_INFO_KEY_ID": 12346, "CLM_KEY_FCN": "11223344",
     "CLM_HOW_PRCSD_CD": "4",  # PRETREAT — should be filtered out
     "CLM_STTS_CD": "J",        # should be filtered out
     "CLM_KEY_DT": "2025-02-01", "CUR_REC_IND": "N",
     "REC_TYP_CD": "B"},
    # ... more rows with edge cases
]

# USDH Side (Cloud) — same data, USDH format
usdh_dental_claim = [
    {"claim_business_key_id": "11223344_22222222297_20250115",
     "original_entire_claim_number": "11223344",
     "process_routine_code": "ADJUD",       # enumerated
     "claim_status_code": "PYMTMADE",       # enumerated
     "last_activity_date": "2025-01-15"},
    {"claim_business_key_id": "11223344_22222222296_20250201",
     "original_entire_claim_number": "11223344",
     "process_routine_code": "PRETREAT",    # enumerated
     "claim_status_code": "JUNK",           # filtered in legacy
     "last_activity_date": "2025-02-01"},
    # ... matching rows
]
```

**Edge cases automatically included:**
| Edge Case | Why It Matters |
| :--- | :--- |
| `NULL` values in key columns | Tests null handling in JOINs and WHERE |
| Multiple versions of same claim (`CLM_KEY_FCN`) | Tests `MAX(KEY_ID)` → `ORDER BY ... LIMIT 1` rewrite |
| Enum values that should be filtered (`'4'`, `'6'`, `'J'`, `'D'`) | Tests enumeration substitution in WHERE clauses |
| Boundary dates | Tests `BETWEEN` date range filters |
| `CUR_REC_IND = 'Y'` vs `'N'` records | Tests current vs. history table routing |
| Composite key concatenation edge cases | Tests key assembly logic |
| Zero/negative amounts | Tests CASE WHEN amount logic blocks |

### 5c. Step 2 — Local Sandbox Execution

Both queries run locally — **no cloud access needed**.

| Query | Execution Engine | How |
| :--- | :--- | :--- |
| **Legacy SQL** | `sqlglot` transpile to DuckDB/SQLite + execute | Transpile DB2 → DuckDB dialect, run against DDM mock tables |
| **Converted SQL** | PySpark (local mode) or DuckDB | Run the Databricks SQL against USDH mock tables using local PySpark or DuckDB |

**Local PySpark sandbox setup:**
```python
from pyspark.sql import SparkSession

spark = SparkSession.builder \
    .master("local[*]") \
    .appName("SQL_Migration_Test") \
    .getOrCreate()

# Load USDH mock data as Spark DataFrames → register as temp views
spark.createDataFrame(usdh_dental_claim).createOrReplaceTempView("T_DENTAL_CLAIM")
spark.createDataFrame(usdh_service_provider).createOrReplaceTempView("T_DENTAL_SERVICE_PROVIDER")
# ... register all required tables

# Execute the converted SQL
result = spark.sql(converted_databricks_sql)
result.show()
```

### 5d. Step 3 — Automated Comparison

After both queries execute, the comparison engine checks:

```
┌──────────────────────────────────────────────────────────────────┐
│  MOCK TEST RESULTS: Trend Report SQL Query                       │
├──────────────────────┬──────────────────────┬────────────────────┤
│  Check               │ Legacy Output        │ Converted Output   │
├──────────────────────┼──────────────────────┼────────────────────┤
│  Execution           │ ✅ Ran successfully  │ ✅ Ran successfully│
│  Row Count           │ 24 rows              │ 24 rows ✅         │
│  Column Count        │ 10 columns           │ 10 columns ✅      │
│  Column Names Match  │ (aliased)            │ ✅ All match       │
│  SUM(BEN_PAID)       │ 45,230.00            │ 45,230.00 ✅       │
│  SUM(NET_PAID)       │ 38,100.50            │ 38,100.50 ✅       │
│  SUM(PROC_COUNT)     │ 156                  │ 156 ✅             │
│  Filtered Rows       │ 3 excluded           │ 3 excluded ✅      │
│  NULL Handling       │ 0 unexpected NULLs   │ 0 unexpected ✅    │
├──────────────────────┼──────────────────────┼────────────────────┤
│  VERDICT             │                      │ ✅ ALL PASS        │
└──────────────────────┴──────────────────────┴────────────────────┘
```

**What the comparison specifically validates:**

1. **Execution Success:** Does the converted SQL run without errors? (Catches syntax issues the parser missed)
2. **Row Count Match:** Same number of rows returned? (Catches broken WHERE filters or JOIN issues)
3. **Column Match:** Same output columns with expected aliases? (Catches missing or renamed columns)
4. **Aggregate Match:** Key numeric aggregates (SUM, COUNT, AVG) match between legacy and converted output?
5. **Filter Behavior:** Are the same rows excluded by WHERE clauses? (Catches enum substitution errors)
6. **NULL Behavior:** Are NULLs handled the same way on both sides?
7. **Sort Order:** If the SQL has ORDER BY, do both outputs share the same row ordering?

### 5e. When a Test Fails — Developer Regression Loop

```mermaid
graph LR
    A["Mock Test<br>FAILS ❌"] --> B["Diff Report shows<br>exact mismatch"]
    B --> C["Developer inspects:<br>• Which CTE/block?<br>• Which column?<br>• Which rows?"]
    C --> D["Developer fixes:<br>• Override mapping<br>• Correct enum<br>• Fix logic"]
    D --> E["Re-run conversion<br>+ mock test"]
    E --> F{"Pass?"}
    F -- No --> B
    F -- Yes --> G["✅ Regression<br>PASSED"]
```

**A failed test produces a pinpointed diff:**
```
❌ MISMATCH FOUND in column: NTWRK_IND (row 7)
   Legacy output:  "PLUS"
   Converted output: "PDP"
   
   Root cause: MEC_IND enum value '0' was not translated.
   In legacy:  LTRIM(RTRIM(F0518DBA.TDPROC_FACT.MEC_IND)) = '0' → 'OON'
   In converted: mec_indicator = '0' → should be mec_indicator = 'OUT_OF_NETWORK'
   
   Fix: Add to enumerations override:
     TDPROC_FACT.MEC_IND: '0' → 'OUT_OF_NETWORK'
```

> [!TIP]
> Every mock test failure generates a **specific, actionable fix suggestion**. The developer doesn't have to guess — the diff tells them exactly which column, which row, and which mapping/enum caused the mismatch.

### 5f. Mock Test Coverage Matrix

For each SQL query, the mock test suite covers these scenarios:

| Test Scenario | What It Validates | Auto-Generated? |
| :--- | :--- | :--- |
| **Happy Path** | Normal rows, all filters pass | ✅ Yes |
| **Filtered Rows** | Rows that should be excluded by WHERE | ✅ Yes |
| **NULL columns** | NULL in join keys, filter columns, aggregated columns | ✅ Yes |
| **Multi-Version Claims** | `MAX(KEY_ID)` or `ROW_NUMBER` key pattern | ✅ Yes |
| **Enum Boundary** | Every enum value from the Enumerations sheet | ✅ Yes |
| **Date Boundaries** | Dates exactly on BETWEEN edges | ✅ Yes |
| **Zero/Negative Amounts** | Edge case for CASE WHEN amount logic | ✅ Yes |
| **Empty Result** | Parameters set so no rows match | ✅ Yes |
| **Large CTE Chain** | All CTEs execute without errors | ✅ Yes |
| **Custom edge case** | Developer adds specific scenario | Manual |

> [!IMPORTANT]
> The mock tests are **automatically regenerated** every time the conversion is re-run with new overrides. This means the developer's fix-and-re-run cycle is fully automated — they provide the override, the tool re-converts, re-generates mock data, and re-runs all tests in one step.

