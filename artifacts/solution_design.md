# SQL-to-Databricks Migration Solution Design

## 1. Executive Summary

This document outlines a GenAI-powered solution to migrate ~1,400 legacy DB2 SQL queries and ~82 Dental Pricing SQLs from MetLife's legacy Dental Data Mart (DDM) to the new cloud-based USDH (Unified Shared Data Hub) on Databricks. The solution uses a multi-stage pipeline that combines LLM-based code translation with a rich RAG (Retrieval-Augmented Generation) context layer built from the provided mapping documents, enumerations, patterns, and business rules.

---

## 2. Solution Architecture

```mermaid
graph LR
    subgraph INPUT["1. Input Layer"]
        A["Legacy DB2 SQL<br>(Text Files)"]
        B["DDM-USDH Mapping<br>(Excel)"]
        C["Enumerations<br>(Excel Sheet)"]
        D["Patterns & Keys<br>(Excel Sheets)"]
        E["Table Joins<br>(Excel Sheet)"]
    end

    subgraph PREP["2. Pre-Processing"]
        F["SQL Parser &<br>Decomposer"]
        G["Knowledge Base<br>Builder"]
    end

    subgraph RAG["3. Context Engine (RAG)"]
        H["Vector Store<br>(Embeddings)"]
        I["Context<br>Retriever"]
    end

    subgraph TRANSLATE["4. Translation Engine"]
        J["Multi-Pass<br>LLM Translator"]
        K["Enumeration<br>Substitutor"]
        L["Key & Join<br>Rewriter"]
    end

    subgraph VALIDATE["5. Validation Layer"]
        M["Syntax<br>Validator"]
        N["Schema<br>Validator"]
        O["Diff Report<br>Generator"]
    end

    subgraph OUTPUT["6. Output & Review"]
        P["Converted<br>Databricks SQL"]
        Q["Confidence<br>Score & Report"]
        R["Human Review<br>Interface"]
    end

    A --> F
    B --> G
    C --> G
    D --> G
    E --> G
    F --> I
    G --> H
    H --> I
    I --> J
    J --> K
    K --> L
    L --> M
    M --> N
    N --> O
    O --> P
    O --> Q
    P --> R
    Q --> R
```

---

## 3. Pipeline Stages — Detailed Design

### Stage 1: Input Layer

This stage ingests all raw artifacts.

| Input | Format | Purpose |
| :--- | :--- | :--- |
| Legacy SQL files | `.txt` | The raw DB2 SQL to be translated |
| DDM-USDH Mapping | `.xlsx` (Sheet: *DDM - USDH*) | Column-level source-to-target mapping |
| Enumerations | `.xlsx` (Sheet: *Enumerations*) | Code-to-label value translations (e.g., `1` → `ADJUD`) |
| Patterns | `.xlsx` (Sheet: *Patterns*) | Rules for `MAX(KEY_ID)`, `CUR_REC_IND`, etc. |
| Table Keys | `.xlsx` (Sheet: *Table Keys*) | Composite key definitions and L2/L3 table metadata |
| Table Joins | `.xlsx` (Sheet: *Table Joins*) | Join conditions and cardinality between USDH tables |

---

### Stage 2: Pre-Processing

#### 2a. SQL Parser & Decomposer

The incoming legacy SQL is parsed and broken into logical units to make LLM translation tractable and accurate.

**Steps:**
1.  **Tokenize & Parse** the SQL into an AST (Abstract Syntax Tree) using a SQL parser (e.g., `sqlglot`, `sqlparse`).
2.  **Extract Metadata:**
    - All referenced **tables** (e.g., `F0518DBA.TDCLM_INFO`, `F0518DBA.TDPROC_FACT`)
    - All referenced **columns** (e.g., `CLM_INFO_KEY_ID`, `PRVD_ORIG_FEE_AMT`)
    - All **CTE definitions** and their dependencies
    - All **filter conditions** and **CASE WHEN** logic blocks
    - All **JOIN conditions** and types
    - All **parameter bindings** (e.g., `:DATE_BEGIN`)
3.  **Decompose** the SQL into independent CTE blocks. Each CTE becomes a translation unit so that the LLM can process smaller, focused chunks rather than a single 680-line query.

#### 2b. Knowledge Base Builder

All Excel sheets are ingested, parsed, and structured into a searchable knowledge base.

**Steps:**
1.  **Parse Mappings:** Read the `DDM - USDH` sheet and create a structured lookup: `{DDM_Schema.DDM_Table.DDM_Column} → {USDH_Schema.USDH_Table.USDH_Column, Comments}`.
2.  **Parse Enumerations:** Build a lookup: `{DDM_Table.DDM_Column.DDM_Value} → {USDH_Value}`.
3.  **Parse Patterns:** Store the transformation rules as structured instructions (e.g., `MAX(CLM_INFO_KEY_ID)` → `ORDER BY claim_update_timestamp DESC, claim_number DESC ... LIMIT 1`).
4.  **Parse Table Keys:** Build a registry of composite keys and their constituent natural key columns per table.
5.  **Parse Table Joins:** Build a join graph: `{Table1, Table2} → {Join Condition, Cardinality, Comments}`.
6.  **Embed all entries** into a vector store (e.g., ChromaDB, FAISS) for semantic retrieval.

---

### Stage 3: Context Engine (RAG)

For each CTE/SQL block being translated, this stage retrieves the relevant context from the knowledge base.

**How it works:**
1.  The **SQL Parser** output (tables, columns, filters used in a specific CTE) is used to form a query.
2.  The **Context Retriever** performs both:
    -   **Exact-match lookup:** For known table/column mappings and enum values.
    -   **Semantic search:** Against the vector store to find relevant patterns, comments, and business context notes (e.g., the detailed `CLM_CANC_DT` transformation logic from the Comments column).
3.  The retrieved context is assembled into a **structured prompt context block** that is injected into the LLM prompt alongside the SQL chunk.

**Example Context Block (for a CTE referencing `TDCLM_INFO.CLM_INFO_KEY_ID`):**
```
## Column Mapping
- F0518DBA.TDCLM_INFO.CLM_INFO_KEY_ID → ANALYTICS_DENTAL_DDZ.T_DENTAL_CLAIM.claim_business_key_id
  Note: To pull the latest version of a claim, use specific ordering logic.

## Primary Key
- T_DENTAL_CLAIM: Composite key = original_entire_claim_number + entire_claim_number + claim_update_timestamp

## Pattern
- MAX(CLM_INFO_KEY_ID): Pull the latest record from T_DENTAL_CLAIM_HIST, order by claim_update_timestamp desc, claim_number desc, claim_sequence_number asc
- CUR_REC_IND = 'Y': Directly use the non-hist table (T_DENTAL_CLAIM).

## Enumerations
- CLM_HOW_PRCSD_CD: '1'→'ADJUD', '3'→'CNVRSN', '4'→'PRETREAT', '5'→'KILLCLM', '6'→'KILLPTREAT'
- CLM_STTS_CD: '1'→'PYMTMADE', 'J'→..., 'D'→...

## Table Join
- T_DENTAL_CLAIM → T_DNT_CLM_CHRG: Join on claim_business_key_id = clm_bus_key_id (1-to-Many)
```

---

### Stage 4: Translation Engine

This is the core LLM-powered stage. It uses a **multi-pass approach** to maximize accuracy.

#### Pass 1: Structural Translation (DB2 → Databricks SQL Syntax)

- Convert DB2-specific syntax to Databricks SQL/Spark SQL:
    - `SYSIBM.SYSDUMMY1` → removed or replaced with `SELECT` literal
    - `CHAR(x)` → `CAST(x AS STRING)`
    - `LTRIM(RTRIM(...))` → `TRIM(...)`
    - `SUBSTR(x, start, len)` → `SUBSTRING(x, start, len)`
    - `||` string concatenation → `CONCAT(...)` or `||` (both supported in Databricks)
    - Date functions: `YEAR(...)`, `MONTH(...)` syntax validation
    - Parameter bindings (`:DATE_BEGIN`) → Databricks widgets or variables

#### Pass 2: Schema Translation (DDM → USDH)

- Replace all DDM table references with USDH equivalents using the mapping lookup.
- Replace all DDM column references with USDH column names.
- Apply inline comments where the mapping has special notes (e.g., `CUR_REC_IND` handling).

#### Pass 3: Semantic Translation (Business Logic)

This is the most critical pass, addressing the gaps that caused the previous Claude-based attempt to fail at 60-80%:

- **Key Logic Rewrite:** Replace `MAX(CLM_INFO_KEY_ID)` patterns with the correct `ORDER BY claim_update_timestamp DESC ... LIMIT 1` or `ROW_NUMBER()` window function approach as defined in the *Patterns* sheet.
- **Enumeration Substitution:** Replace hardcoded legacy values in `WHERE` and `CASE WHEN` clauses with their USDH equivalents (e.g., `CLM_HOW_PRCSD_CD <> '4'` → `process_routine_code <> 'PRETREAT'`).
- **Join Rewrite:** Replace legacy implicit join syntax (`FROM A, B WHERE A.x = B.y`) with explicit `JOIN ... ON` syntax using the join conditions from the *Table Joins* sheet.
- **History Table Routing:** When the SQL needs historical/point-in-time data, route to `_HIST` tables; when it needs current data, route to the base table.

#### Pass 4: Reassembly & Validation Prompt

- Reassemble all translated CTE blocks into a single, coherent Databricks SQL query.
- Run a final LLM pass to check for internal consistency (e.g., aliases match, column references across CTEs are valid).

---

### Stage 5: Validation Layer

#### 5a. Syntax Validator
- Parse the generated Databricks SQL using `sqlglot` with the `databricks` dialect to catch syntax errors before human review.

#### 5b. Schema Validator
- Cross-reference every table and column in the output against the known USDH schema registry (from `Table Keys` and `DDM-USDH` sheets) to flag any unmapped or hallucinated references.

#### 5c. Diff Report Generator
- Produce a structured **diff report** comparing:
    - Legacy tables/columns used → USDH tables/columns produced
    - Enumerations substituted
    - Pattern transformations applied
    - Any columns/logic flagged as **unresolvable** (no mapping found)

---

### Stage 6: Output & Review

| Output | Description |
| :--- | :--- |
| **Converted SQL** | The final Databricks SQL, formatted and commented |
| **Confidence Score** | Per-query confidence (e.g., 95% if all columns mapped, 70% if some were inferred) |
| **Translation Report** | Detailed log of every transformation applied, with line-level traceability |
| **Flagged Items** | List of items requiring human review (unmapped columns, complex business logic, ambiguous patterns) |

The human reviewer sees the original SQL side-by-side with the translated SQL, enriched with the translation report for every decision the tool made.

---

## 4. Technology Stack

| Component | Recommended Technology | Rationale |
| :--- | :--- | :--- |
| **SQL Parsing** | `sqlglot` | Supports DB2 and Databricks dialects natively; can transpile between them |
| **LLM** | Gemini 2.5 Pro / GPT-4o | Large context window (1M+ tokens) needed for full schema context |
| **RAG / Vector Store** | ChromaDB or Vertex AI Search | Lightweight, embeddable; or managed if on GCP |
| **Orchestration** | LangGraph / LangChain | Multi-step agent orchestration with tool use |
| **Validation** | `sqlglot` + custom schema checker | Programmatic syntax + schema validation |
| **UI (Self-Serve)** | Streamlit or Gradio | For business user self-service (Dental Pricing team) |
| **Infra** | Vertex AI / GCP Cloud Run | Aligns with MetLife's cloud environment |

---

## 5. Handling the Key Challenges

| Challenge from Meeting | How This Solution Addresses It |
| :--- | :--- |
| **Not 1:1 mapping** | RAG context injects full column mapping + comments for every referenced column |
| **Composite keys replace sequential IDs** | Pattern rules explicitly rewrite `MAX(KEY_ID)` logic to `ORDER BY ... LIMIT 1` |
| **Enumeration/standardization changes** | Dedicated Enumeration Substitutor pass replaces all hardcoded legacy values |
| **Undocumented business logic** | LLM analyzes the SQL intent and cross-references with patterns; flags uncertain items |
| **Previous AI got 60-80%** | Multi-pass approach with structured RAG context vs. single-shot prompting |
| **680-line nested CTEs** | SQL Decomposer breaks queries into manageable CTE-level translation units |
| **Business self-service need** | Streamlit/Gradio UI allows Dental Pricing team to upload SQL and get translations |

---

## 6. Workflow for PoC Execution

```mermaid
graph TD
    A["Receive 2 Sample SQLs +<br>Mapping Excel"] --> B["Build Knowledge Base<br>from Excel sheets"]
    B --> C["Parse & Decompose<br>SQL #1"]
    C --> D["Retrieve Context<br>for each CTE"]
    D --> E["Multi-Pass LLM<br>Translation"]
    E --> F["Validation &<br>Diff Report"]
    F --> G{"All columns<br>mapped?"}
    G -- Yes --> H["Generate Final<br>Databricks SQL"]
    G -- No --> I["Flag for<br>Human Review"]
    I --> H
    H --> J["Benchmark against<br>Karthik's manual version"]
    J --> K["Iterate & Refine<br>Prompts/Context"]
    K --> C
```

**PoC Timeline:**
1. **Week 1:** Build knowledge base from Excel, implement SQL parser, create RAG pipeline
2. **Week 2:** Implement multi-pass translation for SQL #1 (`Trend Report`), validate output
3. **Week 3:** Apply to SQL #2 (`AllPrvdrWithPaidClaimInd`, 680 lines), benchmark both against manual versions
4. **Week 4:** Refine, document accuracy metrics, prepare demo

---

## 7. Expected Accuracy Improvement

| Approach | Expected Accuracy | Why |
| :--- | :--- | :--- |
| Previous (Claude, single-shot) | 60-80% | No structured context, no enumerations, no pattern rules |
| **This Solution (Multi-pass + RAG)** | **85-95%** | Full mapping context, enumeration substitution, pattern-based key rewriting, decomposed translation |

The remaining 5-15% will be items requiring human judgment (ambiguous business logic, undocumented edge cases). The solution explicitly **flags these** rather than guessing.

---

## 8. Scaling Beyond PoC

Once validated on 2 queries, the solution scales to all 82 Pricing SQLs and eventually the 1,400 remaining queries by:
1. **Enriching the Knowledge Base** with additional L2/L3 mappings and any new enumerations as they are provided.
2. **Fine-tuning prompts** based on patterns learned from the first batch.
3. **Building the Self-Serve UI** so the Dental Pricing team and other business users can upload their own SQLs.
4. **Extending to Cognos** by adding a Cognos XML parser to extract the underlying SQL + report-level rules for translation.

---

## 9. Databricks SQL Best Practices (Built Into Conversion)

The translation engine doesn't just do a syntactic DB2 → Databricks port — it **proactively applies Databricks-native best practices** during conversion to ensure the output SQL is idiomatic, performant, and production-ready.

### 9a. Query & Syntax Best Practices

| # | Best Practice | What the Tool Does | Example |
| :--- | :--- | :--- | :--- |
| 1 | **Use `ROW_NUMBER()` window functions over self-joins** | Legacy DB2 uses `MAX(KEY_ID)` with correlated subqueries. The tool rewrites these as `ROW_NUMBER() OVER (PARTITION BY ... ORDER BY ... DESC)` | `MAX(CLM_INFO_KEY_ID)` → `ROW_NUMBER() OVER (PARTITION BY claim_number ORDER BY claim_update_timestamp DESC) = 1` |
| 2 | **Explicit `JOIN ... ON` syntax** | Replaces DB2-era implicit/comma joins with ANSI-standard explicit JOINs for readability and optimizer hints | `FROM A, B WHERE A.x = B.y` → `FROM A JOIN B ON A.x = B.y` |
| 3 | **Prefer built-in functions over UDFs** | Uses Databricks native functions (e.g., `TRIM()`, `COALESCE()`, `DATE_ADD()`) instead of custom logic | `LTRIM(RTRIM(x))` → `TRIM(x)` |
| 4 | **Use `COALESCE` / `NULLIF` instead of nested CASE for NULLs** | Simplifies verbose DB2 NULL-handling CASE blocks into concise Databricks functions | `CASE WHEN X IS NULL THEN 0 ELSE X END` → `COALESCE(X, 0)` |
| 5 | **Parameterize with `dbutils.widgets`** | Replaces DB2 bind variables (`:DATE_BEGIN`) with Databricks widget-based parameterization | `:DATE_BEGIN` → `dbutils.widgets.get("date_begin")` or `${date_begin}` |
| 6 | **Leverage `DATE_FORMAT`, `TO_DATE`, `TO_TIMESTAMP`** | Converts DB2 date handling (`CHAR(YEAR(x))`) to Databricks-native date functions | `CHAR(YEAR(CLM_KEY_DT))` → `DATE_FORMAT(claim_date, 'yyyy')` |
| 7 | **Use `STRING` type instead of `CHAR(n)` / `VARCHAR(n)`** | Databricks uses `STRING` type uniformly — no fixed-width character types | `CAST(x AS CHAR(10))` → `CAST(x AS STRING)` |
| 8 | **Replace `FETCH FIRST n ROWS ONLY` with `LIMIT n`** | DB2 row-limiting syntax is not supported in Databricks | `FETCH FIRST 1 ROW ONLY` → `LIMIT 1` |
| 9 | **CTE readability & reuse** | Keeps CTE structure but adds inline comments explaining each CTE's purpose | Auto-generated `-- CTE: Get latest claim version per claim_number` |
| 10 | **Avoid `SELECT *`** | Ensures all output columns are explicitly listed, improving maintainability and reducing I/O | `SELECT *` → `SELECT col1, col2, col3 -- explicit columns` |

### 9b. Delta Lake & Performance Best Practices

These are recommendations the tool includes as **comments/annotations** in the converted SQL, guiding the developer/DBA on optimal table setup:

| # | Recommendation | Why | Annotation Added |
| :--- | :--- | :--- | :--- |
| 1 | **Use Delta format** (default in Databricks) | ACID transactions, time travel, schema enforcement | `-- NOTE: Ensure target tables use Delta format` |
| 2 | **Z-ORDER on frequently filtered columns** | Collocates data on disk, enabling data skipping → faster WHERE clauses | `-- PERF: Consider ZORDER BY (claim_date, claim_number) on T_DENTAL_CLAIM` |
| 3 | **Avoid over-partitioning** | Partitions under 1GB cause small-file problems | `-- PERF: Partition by claim_year only if table > 1TB` |
| 4 | **Leverage Photon engine** | Databricks' vectorized C++ engine speeds up SQL 2-8x | `-- PERF: Enable Photon on the SQL warehouse for optimal performance` |
| 5 | **Adaptive Query Execution (AQE)** | Automatically optimizes joins, coalesces partitions at runtime | `-- PERF: AQE is enabled by default — no manual tuning needed` |
| 6 | **Use `OPTIMIZE` + `VACUUM`** | Compacts small files and cleans up old versions | `-- MAINT: Run OPTIMIZE weekly; VACUUM RETAIN 168 HOURS` |
| 7 | **Prefer `QUALIFY` clause** | Databricks supports `QUALIFY` for filtering window function results inline — cleaner than nested subqueries | `ROW_NUMBER() ... QUALIFY rn = 1` instead of wrapping in a subquery |
| 8 | **Liquid Clustering** (Databricks 2024+) | Modern replacement for partitioning + Z-ordering — auto-optimizes data layout | `-- PERF: Consider CLUSTER BY on high-cardinality filter columns` |
| 9 | **Use `MERGE INTO` for upserts** | If the migrated logic does insert/update, use Delta's native MERGE | `-- NOTE: Consolidate INSERT + UPDATE into MERGE INTO for atomicity` |
| 10 | **Query result caching** | Databricks SQL warehouses auto-cache deterministic queries on unchanged Delta data | `-- PERF: Avoid NOW()/CURRENT_TIMESTAMP in filters to enable result caching` |

> [!IMPORTANT]
> The tool distinguishes between **rules it enforces** (Section 9a — directly applied to the output SQL) and **recommendations it annotates** (Section 9b — added as SQL comments for the developer/DBA to act on based on their environment).

---

## 10. UI-Driven Application Design

Yes — this is a **UI-driven application**, not just a backend script. The self-serve requirement from the meeting (Archana wanting a tool for the Dental Pricing team) means we need a clean, intuitive interface. Here is the design:

### 10a. Application Architecture

```mermaid
graph LR
    subgraph FRONTEND["Frontend (Streamlit / React)"]
        A["Upload & Config<br>Screen"]
        B["Discovery<br>Dashboard"]
        C["Conversion<br>Workspace"]
        D["Testing<br>Console"]
        E["Batch<br>Dashboard"]
        F["Admin /<br>Settings"]
    end

    subgraph BACKEND["Backend (FastAPI / Cloud Run)"]
        G["Orchestration<br>API"]
        H["Translation<br>Engine"]
        I["Validation<br>Engine"]
        J["Mock Test<br>Runner"]
    end

    subgraph INFRA["Infrastructure (GCP)"]
        K["Vertex AI<br>(LLM)"]
        L["Vector Store<br>(RAG)"]
        M["Cloud Storage<br>(Files)"]
        N["Firestore<br>(State & Reports)"]
    end

    A --> G
    B --> G
    C --> G
    D --> G
    E --> G
    G --> H
    G --> I
    G --> J
    H --> K
    H --> L
    I --> L
    J --> M
    G --> N

    style FRONTEND fill:#1a1a2e,color:#fff
    style BACKEND fill:#16213e,color:#fff
    style INFRA fill:#0f3460,color:#fff
```

### 10b. Screen-by-Screen Design

#### Screen 1: Upload & Configure

| Element | Description |
| :--- | :--- |
| **SQL Upload** | Drag-and-drop zone for `.txt` / `.sql` files (single or batch) |
| **Mapping Upload** | Upload Excel mapping file (or select from previously uploaded) |
| **Config Panel** | Select target dialect (Databricks SQL / PySpark), parameter style (widgets / variables), output format |
| **Action Button** | "Run Discovery" → triggers analysis before conversion |

#### Screen 2: Discovery Dashboard

| Element | Description |
| :--- | :--- |
| **Complexity Card** | Shows HIGH/MEDIUM/LOW with line count, CTEs, joins |
| **Mapping Coverage Gauge** | Visual gauge: 80.8% columns mapped |
| **Table/Column List** | Expandable table showing every reference, mapped ✅ or unmapped ❌ |
| **Enum Coverage** | List of hardcoded values found + their translation status |
| **Decision Bar** | "Proceed to Conversion" or "Request More Mappings" |

#### Screen 3: Conversion Workspace

| Element | Description |
| :--- | :--- |
| **Side-by-Side Editor** | Left: Original DB2 SQL (read-only, syntax highlighted) / Right: Converted Databricks SQL (editable) |
| **Transformation Log** | Scrollable panel showing every rule applied (schema swap, enum substitution, key rewrite) with line links |
| **Accuracy Meter** | Per-category accuracy breakdown (Tables, Columns, Enums, Logic) |
| **Flagged Items Panel** | Actionable list of items needing attention, with "Provide Override" inline forms |
| **Re-Run Button** | After providing overrides, re-runs conversion and refreshes the view |

#### Screen 4: Testing Console

| Element | Description |
| :--- | :--- |
| **Test Status** | Layer 1-4 test results in a pipeline view (green/red/yellow per layer) |
| **Mock Test Results** | Table showing: row count, column values, aggregate comparisons |
| **Diff Viewer** | When tests fail — shows exact row/column mismatch with root cause and suggested fix |
| **Re-Run Tests Button** | Re-executes mock tests after developer fixes |

#### Screen 5: Batch Dashboard

| Element | Description |
| :--- | :--- |
| **Progress Chart** | Visual breakdown: Converted / In Review / Blocked / Pending |
| **Query Table** | Sortable list of all uploaded queries with status, accuracy %, and assigned reviewer |
| **Top Blockers Panel** | Shows the highest-impact missing mappings/rules across all queries |
| **Export Button** | Download all converted SQLs + reports as a ZIP |

#### Screen 6: Admin / Settings

| Element | Description |
| :--- | :--- |
| **Knowledge Base Manager** | View/edit the parsed mappings, enumerations, patterns, and join rules |
| **Override Manager** | View all developer-provided overrides across queries |
| **Model Config** | Select LLM model (Gemini / GPT), temperature, context window size |
| **User Management** | Roles: Admin, Developer, Business User (view-only) |

### 10c. User Roles & Permissions

| Role | Can Upload | Can Convert | Can Override | Can Run Tests | Can Sign Off | Can Admin |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Business User** | ✅ | ✅ | ❌ | View only | ❌ | ❌ |
| **Developer** | ✅ | ✅ | ✅ | ✅ | ✅ | ❌ |
| **Admin** | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |

### 10d. Technology Stack for UI

| Component | Technology | Rationale |
| :--- | :--- | :--- |
| **Frontend** | **Streamlit** (PoC) → **React** (production) | Streamlit for fast PoC iteration; React for enterprise polish |
| **Backend API** | **FastAPI** (Python) | Async, high-performance, native Pydantic validation |
| **State Management** | **Firestore** or **PostgreSQL** | Stores query status, reports, overrides, user sessions |
| **File Storage** | **GCS (Cloud Storage)** | Uploaded SQLs, Excel files, generated reports |
| **Auth** | **Firebase Auth** or **Google IAP** | SSO integration for MetLife users |
| **Deployment** | **Cloud Run** (API) + **Cloud Run** (UI) | Serverless, auto-scaling, cost-efficient |

