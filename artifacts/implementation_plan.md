# Implementation Plan — SQL-to-Databricks Migration App

## Goal
Build a full 6-screen (+landing) Streamlit application branded with Factspan colors, powered by OpenAI GPT-4o, that takes legacy DB2 SQL queries + Excel mapping documents and produces validated Databricks SQL with discovery analysis, accuracy reporting, and mock data testing.

## Technology Decisions

| Decision | Choice | Rationale |
| :--- | :--- | :--- |
| **LLM** | GPT-4o (`gpt-4o`) | Best code-understanding model for complex SQL; 128K context window fits full schema context |
| **SQL Parsing** | `sqlglot` | Native DB2 ↔ Databricks transpilation; AST-based analysis |
| **Mock Test Execution** | `duckdb` (in-process) | Zero-setup local SQL engine; no PySpark needed for PoC |
| **UI Framework** | Streamlit (multipage) | Fast PoC iteration; rich widgets (code editor, dataframes, metrics) |
| **Excel Parsing** | `openpyxl` | Read `.xlsx` mapping/enum/pattern sheets |
| **Vector Store** | Not needed for v1 | Exact-match lookups from parsed Excel are sufficient for 2 sample queries |

## Project Structure

```
d:\...\SQL to DataBricks\app\
├── .streamlit/
│   └── config.toml              # Theme config (Factspan colors)
├── .env                         # OPENAI_API_KEY
├── requirements.txt
├── Home.py                      # Landing page
├── pages/
│   ├── 1_📤_Upload_&_Configure.py
│   ├── 2_🔍_Discovery.py
│   ├── 3_🔄_Conversion.py
│   ├── 4_🧪_Testing.py
│   ├── 5_📊_Batch_Dashboard.py
│   └── 6_⚙️_Admin.py
├── core/
│   ├── __init__.py
│   ├── knowledge_base.py        # Excel → structured lookups
│   ├── sql_parser.py            # SQL decomposition & metadata extraction
│   ├── translation_engine.py    # Multi-pass LLM translation
│   ├── validator.py             # Syntax + schema validation
│   └── mock_tester.py           # Synthetic data + DuckDB execution + comparison
└── utils/
    ├── __init__.py
    ├── branding.py              # Factspan CSS + component helpers
    └── state.py                 # Session state management
```

---

## Proposed Changes

### Foundation

#### [NEW] `app/.streamlit/config.toml`
Streamlit theme config with Factspan colors (Maroon primary, Orange accent, Cream background).

#### [NEW] `app/.env`
Store `OPENAI_API_KEY` environment variable.

#### [NEW] `app/requirements.txt`
Dependencies: `streamlit`, `openai`, `sqlglot`, `duckdb`, `openpyxl`, `pandas`, `python-dotenv`.

---

### Core Engine

#### [NEW] `app/utils/branding.py`
- Factspan color constants (`MAROON`, `ORANGE`, `CREAM`, etc.)
- CSS injection function for Streamlit (`inject_branding()`)
- Branded component helpers: `branded_header()`, `branded_metric_card()`, `branded_status_badge()`

#### [NEW] `app/utils/state.py`
- Session state initialization and management
- State keys for knowledge base, uploaded files, discovery results, conversion results, test results

#### [NEW] `app/core/knowledge_base.py`
- `KnowledgeBase` class
- `load_from_excel(path)` → parse all sheets (DDM-USDH, Enumerations, Patterns, Table Keys, Table Joins)
- `get_table_mapping(ddm_table)` → USDH table
- `get_column_mapping(ddm_table, ddm_column)` → USDH column + comments
- `get_enumeration(ddm_column, ddm_value)` → USDH value
- `get_pattern(pattern_name)` → transformation rule
- `get_join_info(table1, table2)` → join condition
- `get_context_for_tables(table_list)` → assembled context block for LLM prompt

#### [NEW] `app/core/sql_parser.py`
- `parse_sql(sql_text)` → parsed metadata dict
- `extract_tables(sql_text)` → list of table references
- `extract_columns(sql_text)` → list of columns grouped by table
- `extract_ctes(sql_text)` → list of CTEs with dependencies
- `extract_case_blocks(sql_text)` → CASE WHEN blocks
- `extract_parameters(sql_text)` → bind variables like `:DATE_BEGIN`
- `compute_complexity(metadata)` → HIGH/MEDIUM/LOW score
- `check_mapping_coverage(metadata, knowledge_base)` → coverage report

#### [NEW] `app/core/translation_engine.py`
- `TranslationEngine` class with OpenAI GPT-4o
- `translate(sql_text, knowledge_base, overrides=None)` → translated SQL + report
- Internal passes: `_pass_syntax()`, `_pass_schema()`, `_pass_semantic()`, `_pass_reassembly()`
- `generate_accuracy_report(original_metadata, translated_sql, knowledge_base)` → accuracy breakdown

#### [NEW] `app/core/validator.py`
- `validate_syntax(sql_text)` → parse with sqlglot databricks dialect
- `validate_schema(sql_text, knowledge_base)` → check tables/columns exist
- `generate_diff_report(original_sql, translated_sql, knowledge_base)` → transformation log

#### [NEW] `app/core/mock_tester.py`
- `generate_mock_data(discovery_metadata, knowledge_base)` → DDM + USDH DataFrames
- `execute_legacy_sql(sql_text, mock_data)` → run via DuckDB
- `execute_converted_sql(sql_text, mock_data)` → run via DuckDB (Databricks-compatible subset)
- `compare_results(legacy_result, converted_result)` → comparison report

---

### UI Pages

#### [NEW] `app/Home.py`
Landing page with Factspan branding, project title, quick stats, navigation cards to each screen.

#### [NEW] `app/pages/1_📤_Upload_&_Configure.py`
- File upload zones (SQL files, Excel mapping)
- **Pre-loaded Knowledge Base panel** showing the default Excel is already loaded with stats (tables mapped, enums loaded, patterns loaded)
- Option to upload additional/replacement mapping files
- Config: target dialect, parameter style
- "Run Discovery" button

#### [NEW] `app/pages/2_🔍_Discovery.py`
- Complexity card, mapping coverage gauge
- Table/column list with mapped ✅ / unmapped ❌ status
- Enumeration coverage
- CTE dependency tree
- "Proceed to Conversion" / "Request More Mappings" buttons

#### [NEW] `app/pages/3_🔄_Conversion.py`
- Side-by-side code display (original DB2 vs converted Databricks)
- Transformation log panel
- Accuracy meter (per-category breakdown)
- Flagged items with inline override forms
- "Re-Run Conversion" button

#### [NEW] `app/pages/4_🧪_Testing.py`
- Layer 1-4 test pipeline visualization
- Mock test results table
- Diff viewer for failures
- "Run Tests" / "Re-Run" buttons

#### [NEW] `app/pages/5_📊_Batch_Dashboard.py`
- Progress chart (Converted / In Review / Blocked / Pending)
- Query table with status, accuracy %, actions
- Top blockers panel
- Export button

#### [NEW] `app/pages/6_⚙️_Admin.py`
- Knowledge base viewer/editor
- Override manager
- Model config (model selection, temperature)
- API key management

---

## Verification Plan

### Automated Verification
1. **App launches without errors:**
   ```
   cd "d:\Vikas Chavan\Internal\Products_Gen-AICoE\Gen AI\Metlife\SQL to DataBricks\app"
   streamlit run Home.py
   ```
   Verify the app starts and the landing page renders with Factspan branding.

2. **Knowledge base loads correctly:**
   On the Upload & Configure page, verify the pre-loaded Excel shows correct stats (table count, enum count, pattern count).

3. **Discovery runs on sample SQL:**
   Upload `Trend Report SQL Query.txt`, click "Run Discovery", verify the report shows tables, columns, CTEs, and mapping coverage.

4. **Conversion produces output:**
   Run conversion on the discovered SQL, verify side-by-side view shows original and converted SQL with transformation log.

5. **Mock tests execute:**
   On the Testing page, run mock tests and verify the comparison table shows execution results.

### Manual Verification (Browser)
- Navigate through all 7 pages and verify Factspan branding (Maroon headers, Orange accents, Cream backgrounds)
- Upload a SQL file and walk through the full Discovery → Conversion → Testing flow
- Verify the Batch Dashboard tracks the uploaded queries
