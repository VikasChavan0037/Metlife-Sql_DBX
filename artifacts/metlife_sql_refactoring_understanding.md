# SQL to Databricks Refactoring Use Case - Understanding

Based on the meeting transcript (`Prashanth_Archana_Krishnan Factspan connect| SQL Re-Factoring use case - 2026_03_13.docx`), below is the summarized understanding of the problem space and the proposed questions to drive the next steps.

## Problem Statement & Context
- **Objective:** MetLife is modernizing its Dental product data architecture, moving from a legacy data mart (30-year-old, 400 tables) to a new Cloud/Databricks architecture (fewer than 70 denormalized "L2" and aggregated "L3" tables).
- **Migration Scope:** 
  - ~1,400 legacy SQL queries.
  - 300 to 500 IBM Cognos reports (many of which are highly complex, external-facing reports embedded in applications like Metlink or CRT, some up to 40 pages long).
  - ~82 standalone SQL queries owned by the Dental Pricing team.
- **Timeline:** The 3-year modernization project targets completion by November/December of this year. The remaining legacy report/SQL migrations need to be completed within the next 5-6 months. The 82 Pricing queries are targeted for the end of May.

## Key Challenges
- **Time-Consuming Manual Process:** Currently, manual migration takes about 1 day per query. The team has only managed to migrate 50-55 high-priority, complex Cognos reports manually.
- **Complex Data Model Changes:** The migration is not a `1:1` mapping. The legacy models use simple sequences for primary keys, while the cloud uses composite keys.
- **Business Logic & Enumerations:** The cloud environment has implemented enterprise data standardizations (e.g., legacy claim status `1` is now `Paid`). The previous AI attempts (using Claude) only achieved 60-80% completion because they lacked this rich business context, enumerations, and complex versioning rules (e.g., getting the latest record based on multiple date/ID fallback conditions).
- **Report-Level Customizations:** A query might pull base data correctly, but Cognos reports add further layers of rules, filters, and custom transformations that also need validation.

## Proposed Factspan Scope (To Be Confirmed)
- Potential options include Factspan taking on the entire 1,400 SQL migrations, automating specific parts using GenAI, or taking on both SQL and Cognos report modernization. 
- A key requirement from the business is not just having Factspan do the migration, but potentially providing a tool that enables business teams (like Dental Pricing) to perform their own conversions.

## Proof of Concept (PoC) Next Steps
- Archana is to provide 2 sample SQL queries along with the target mapping, enumerations, and identified logic patterns.
- Factspan will run these through their GenAI platform (which uses multiple models like GPT/Gemini + RAG for context injection) to demonstrate higher accuracy than the previous Claude baseline.
- The output will be benchmarked against Karthik’s manually converted versions.

---

## Input Document Validation

We received three files in the `Input Docs` folder, which act as the seed for the PoC. Here is the mapping against the discussed requirements:

| Requirement from Meeting | Provided File | Validation Status |
| :--- | :--- | :--- |
| **2 Sample SQL Queries** | 1. `AllPrvdrWithPaidClaimIndV3SQL.txt`<br>2. `Trend Report SQL Query.txt` | **Satisfied**. The scripts are comprehensive legacy DB2 SQL queries using complex aggregations, CTEs, and specific string manipulations. |
| **Data Model Mappings (DDM to USDH)** | `DDM-USDH Mapping - Dental Pricing automation.xlsx` | **Partially Satisfied**. The document contains mappings for keys, joins, and some specific columns. However, it references external "L2/L3 Mapping Documents" in a portal for the full schema details. |
| **Enumerations** | `DDM-USDH Mapping` (Sheet: *Enumerations*) | **Satisfied**. It provides translation context (e.g., `CLM_HOW_PRCSD_CD` '1' maps to `ADJUD`). |
| **Patterns / Business Context** | `DDM-USDH Mapping` (Sheets: *Patterns*, *Examples*, *Table Keys*) | **Satisfied**. It specifies exactly how to handle point-in-time vs. current records using the `T_DENTAL_CLAIM_HIST` tables and composite keys. |

---

## Clarification Questions for Stakeholders

Based on the validation of the inputs and the meeting transcript, below are the specific clarification questions to align on before fully executing the GenAI PoC:

1. **Historical vs. Current Handling**: Do all tables in the USDH model have corresponding history (`HST`) tables? If so, could you clarify the expected transformation logic for handling historical vs non-historical tables? Additionally, is this logic standardized across all tables, or does it vary by table?
2. **Semantic Differences**: Are there any semantic differences between DDM and USDH fields that are not explicitly captured in the current mapping document? For example, a field like "AMOUNT" in DDM may include taxes, whereas in USDH it may represent a pre-tax value; or a "STATUS" field may reflect operational status in DDM but business lifecycle status in USDH.
3. **Field-Level Exactness**: Can you confirm that field-level semantics (meaning, units, and granularity) are identical between DDM and USDH for all mapped columns? For example, differences could include currency units (e.g., dollars vs cents), date formats (date vs timestamp), or granularity (claim-level in DDM vs line-level in USDH).
4. **Derived Rules**: Are there any derived or computed fields in USDH that require combining or transforming multiple DDM source fields beyond what is specified in the mapping? Additionally, should we consider L3/L4-level mappings or linked references (if any) as part of these derivations?
5. **Additional References**: Are there any external documents, links, or reference materials (like the L2/L3 mappings mentioned in the spreadsheet) that we should specifically review for this process?
6. **Key Concatenation Impact**: Is the composite primary key in USDH constructed by concatenating the underlying natural primary key columns? If so, could you clarify any expected impact on business logic, joins, or transformation rules that should be accounted for in the SQL conversion?
7. **Completeness of Enums**: Is the *Enumerations* sheet the single source of truth, and how should unmapped/new codes be treated by the engine during transformation?
8. **Missing Data Handling**: How should we handle explicitly null, missing, or unexpected values during the transformation process?)?
