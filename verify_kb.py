import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "app"))

from core.knowledge_base import KnowledgeBase

kb = KnowledgeBase().load_from_excel(os.path.join(os.path.dirname(os.path.abspath(__file__)), "Input Docs", "DDM-USDH Mapping - Dental Pricing automation.xlsx"))
stats = kb.get_stats()

print("=== KB STATS ===")
for key, value in stats.items():
    print(f"  {key}: {value}")

print("\n=== SAMPLE TABLE MAPPINGS ===")
for index, mapping in enumerate(list(kb.table_mappings.values())[:10], start=1):
    print(f"  {index}. {mapping.ddm_schema}.{mapping.ddm_table} -> {mapping.usdh_schema}.{mapping.usdh_table}")

print("\n=== SAMPLE COLUMN MAPPINGS ===")
for index, mapping in enumerate(list(kb.column_mappings.values())[:10], start=1):
    print(f"  {index}. {mapping.ddm_table}.{mapping.ddm_column} -> {mapping.usdh_table}.{mapping.usdh_column}")
