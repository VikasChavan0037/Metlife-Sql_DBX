"""
End-to-End Accuracy Test Script
Runs the full pipeline: Parse → Discovery → GPT-4o Translate → Validate → Report
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "app"))

from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "app", ".env"))

from core.knowledge_base import KnowledgeBase
from core.sql_parser import parse_sql, check_mapping_coverage
from core.translation_engine import TranslationEngine
from core.validator import validate_syntax, validate_schema, generate_diff_report

# ─── Load Knowledge Base ──────────────────────────────────────────
kb_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Input Docs", "DDM-USDH Mapping - Dental Pricing automation.xlsx")
print("=" * 70)
print("STEP 1: LOADING KNOWLEDGE BASE")
print("=" * 70)
kb = KnowledgeBase()
kb.load_from_excel(kb_path)
stats = kb.get_stats()
print(f"  Table Mappings:  {stats['table_mappings']}")
print(f"  Column Mappings: {stats['column_mappings']}")
print(f"  Enumerations:    {stats['enumerations']}")
print(f"  Patterns:        {stats['patterns']}")
print(f"  Table Keys:      {stats['table_keys']}")
print(f"  Table Joins:     {stats['table_joins']}")

# ─── Load SQL ─────────────────────────────────────────────────────
sql_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Input Docs", "Trend Report SQL Query.txt")
with open(sql_path, "r", encoding="utf-8") as f:
    sql_text = f.read()

print(f"\n{'=' * 70}")
print("STEP 2: DISCOVERY ANALYSIS")
print("=" * 70)
discovery = parse_sql(sql_text)
print(f"  Lines:        {discovery['line_count']}")
print(f"  Tables:       {discovery['tables']}")
print(f"  Columns:      {len(discovery['columns'])} columns")
print(f"  CTEs:         {len(discovery['ctes'])}")
print(f"  CASE Blocks:  {len(discovery['case_blocks'])}")
print(f"  Parameters:   {discovery['parameters']}")
print(f"  DB2 Functions:{[f['function'] for f in discovery['db2_functions']]}")
print(f"  Complexity:   {discovery['complexity']['level']} (score: {discovery['complexity']['score']})")

coverage = check_mapping_coverage(discovery, kb)
discovery["coverage"] = coverage
print(f"\n  MAPPING COVERAGE: {coverage['coverage_pct']}% ({coverage['mapped']}/{coverage['total']})")
print(f"  Unmapped Columns: {coverage['unmapped_columns']}")

# ─── Run Translation ──────────────────────────────────────────────
print(f"\n{'=' * 70}")
print("STEP 3: GPT-4o TRANSLATION (REAL LLM CALL)")
print("=" * 70)
print("  Calling OpenAI GPT-4o... this will take 30-60 seconds...")

engine = TranslationEngine(model="gpt-4o", temperature=0.1)
result = engine.translate(sql_text, kb, discovery=discovery)

print(f"\n  Model Used:        {result['model_used']}")
print(f"  Conversion Status: {'SUCCESS' if not result['converted_sql'].startswith('-- ERROR') else 'FAILED'}")
print(f"  Output Lines:      {len(result['converted_sql'].strip().splitlines())}")
print(f"  Transformation Log Entries: {len(result['transformation_log'])}")

# ─── Accuracy Report ──────────────────────────────────────────────
accuracy = result.get("accuracy_report", {})
print(f"\n  OVERALL ACCURACY: {accuracy.get('overall', 'N/A')}%")
if "categories" in accuracy:
    for cat, vals in accuracy["categories"].items():
        pct = (vals['converted']/vals['total']*100) if vals['total'] > 0 else 100
        print(f"    {cat}: {vals['converted']}/{vals['total']} ({pct:.1f}%)")
print(f"  UNMAPPED Markers in Output: {accuracy.get('unmapped_markers', 0)}")

# ─── Validation ───────────────────────────────────────────────────
print(f"\n{'=' * 70}")
print("STEP 4: VALIDATION")
print("=" * 70)
syntax_result = validate_syntax(result["converted_sql"])
print(f"  Syntax Valid:  {syntax_result['valid']}")
for err in syntax_result.get("errors", []):
    print(f"    ERROR: {err}")
for warn in syntax_result.get("warnings", []):
    print(f"    WARN: {warn}")

schema_result = validate_schema(result["converted_sql"], kb)
print(f"  Schema Valid:  {schema_result['valid']}")
for item in schema_result.get("not_found", []):
    print(f"    MISSING: {item}")

# ─── Diff Report ──────────────────────────────────────────────────
diff = generate_diff_report(sql_text, result["converted_sql"], kb)
print(f"\n  Table Swaps:    {len(diff['table_swaps'])}")
print(f"  Enum Swaps:     {len(diff['enum_swaps'])}")
print(f"  Syntax Changes: {len(diff['syntax_changes'])}")
print(f"  Annotations:    {len(diff['annotations'])}")

# ─── Output the Converted SQL ─────────────────────────────────────
print(f"\n{'=' * 70}")
print("CONVERTED DATABRICKS SQL OUTPUT")
print("=" * 70)
print(result["converted_sql"])

# ─── Save Output ──────────────────────────────────────────────────
output_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "artifacts", "converted_trend_report.sql")
with open(output_path, "w", encoding="utf-8") as f:
    f.write(result["converted_sql"])
print(f"\n  Saved to: {output_path}")
