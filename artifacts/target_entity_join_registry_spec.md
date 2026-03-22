# Target Entity Equivalence and Join Path Registry

## Implementation Intent

This note freezes the next compiler/governance work so implementation stays aligned to the agreed direction.

We are implementing the following:

1. Add an explicit `target-entity equivalence` / `join-path registry` in the knowledge base.
2. Use that registry in [`translation_engine.py`](/d:/Vikas%20Chavan/Internal/Products_Gen-AICoE/Gen%20AI/Metlife/SQL%20to%20DataBricks/app/core/translation_engine.py) to bind cross-table derived rules to the correct existing target table or synthesize the required join path.
3. Rerun the benchmark and start converting current blocking gaps into deterministic rewrites.

## Why This Exists

The workbook contains real mapping knowledge, but not a fully explicit entity-equivalence or join-path model.

Today we have cases where:

- one DDM table maps to multiple USDH targets
- one logical business concept appears under multiple USDH table names
- a derived rule points to a target table family that does not bind cleanly in the converted query
- cross-table values need a deterministic join path instead of ad hoc inference

This registry is intended to make those decisions explicit, reviewable, and reusable.

## Workbook Inputs Used To Bootstrap The Registry

The registry will be bootstrapped from existing workbook sheets, then reviewed and governed.

### Primary inputs

- `DDM - USDH`
  - `DDM table`
  - `DDM column`
  - `USDH table`
  - `USDH column`
  - `Comments`
  - `1 to 1`
  - `Reviewed`
- `Table Keys`
  - `Table`
  - `Composite primary key column`
  - `Natural primary key columns`
  - `Comments`
- `Table Joins`
  - `Table1`
  - `Table2`
  - `Join condition`
  - `Cardinality`
  - `Comments`
- `Patterns`
  - `MAX(CLM_INFO_KEY_ID)`
  - `MIN(CLM_INFO_KEY_ID)`
  - `CUR_REC_IND = 'Y'`

### Secondary/supporting inputs

- `Examples`
- `Pricing Consolidated DDM fields`
- `Enumerations`

These secondary inputs are supporting evidence only. They do not become the primary source of truth for structural entity/join decisions.

## How The Registry Will Be Created

### Step 1. Bootstrap candidates from the workbook

For each DDM table:

- collect all mapped USDH tables from `DDM - USDH`
- group likely target families using:
  - table mappings
  - column mappings
  - key definitions
  - history/current patterns
- build candidate join paths using `Table Joins` and `Table Keys`

### Step 2. Create explicit review artifacts

Low-confidence or conflicting candidates become reviewable findings instead of silent runtime inference.

The system should surface:

- `ConsistencyFinding`
- `TargetEntityRegistryEntry` candidates
- `JoinPathRegistryEntry` candidates

### Step 3. Review and govern

There are two review points in the UI:

- `Review & Rerun`
  - query-scoped review for the current SQL file
  - used to unblock an active conversion
- `KB Governance`
  - global review for reusable/published rules
  - used to approve entity equivalence and join-path registry entries

### Step 4. Publish into active KB version

Only governed rules should become active corpus-wide by default.

## Where Reviews Appear In The UI

### Review & Rerun

This step appears after `Convert` and before `Synthetic Test`.

It must surface:

- missing pattern rules
- multi-target routing conflicts
- cross-table derived-rule ambiguities
- query-scoped consistency findings

Actions:

- accept for this file only
- reject
- edit
- promote as reusable rule
- rerun conversion

### KB Governance

This is the global review surface for reusable knowledge.

It must surface:

- pending promoted decisions
- target-entity equivalence candidates
- join-path candidates
- workbook consistency/conflict findings

Actions:

- approve to draft
- approve and publish
- edit
- reject
- retire

## New Governed Artifacts

### ConsistencyFinding

Used when the evidence base itself is inconsistent or structurally ambiguous.

Suggested fields:

- `finding_id`
- `category`
- `severity`
- `subject`
- `conflicting_evidence`
- `impact`
- `recommended_resolution`
- `candidate_actions`
- `status`
- `confidence`

### TargetEntityRegistryEntry

Suggested fields:

- `entity_id`
- `ddm_table`
- `canonical_usdh_table`
- `equivalent_usdh_tables`
- `current_table`
- `history_table`
- `business_keys`
- `evidence_refs`
- `status`
- `confidence`

### JoinPathRegistryEntry

Suggested fields:

- `path_id`
- `from_entity_id`
- `to_entity_id`
- `bridge_entities`
- `join_condition_sql`
- `cardinality`
- `route_condition`
- `evidence_refs`
- `status`
- `confidence`

## Compiler Usage

The compiler must use these registries in a deterministic order.

### Precedence

1. file-scoped reviewed override
2. published governance rule
3. draft promoted rule if draft mode is enabled
4. workbook mapping / pattern / join / key
5. recommendation ranking only
6. explicit gap or consistency finding

Blocking ambiguity must not be resolved by silent inference.

### Binding cross-table derived rules

When a reviewed or promoted derived rule points to another target table:

- first bind to an already present equivalent target entity in the query
- if not present, use the join-path registry to synthesize the required deterministic join path
- if still unresolved, surface:
  - `GapItem`
  - and a `ConsistencyFinding` if the KB evidence itself conflicts

## Rationalization Requirements

We need rationalization for:

- conversion rewrites
- surfaced gaps
- inconsistencies across mappings/rules/target families

For inconsistencies, the UI and reports must show:

- conflict type
- conflicting evidence
- impact on conversion
- recommended resolution
- decision status
- reusable rule created, if any

## Synthetic Testing Usage

Synthetic fixture generation must use:

- detected patterns
- active route rules
- active derived rules
- target-entity registry
- join-path registry
- rationalization entries
- consistency findings

Scenario plans should explain:

- why the scenario exists
- what rule or inconsistency triggered it
- what behavior it validates

## Benchmark Commitment

After the registry is added and wired into the compiler:

1. rerun the benchmark
2. identify blocking gaps that can now be converted into deterministic rewrites
3. implement those rewrites
4. rerun the benchmark again

The objective is to move current blocking gaps out of heuristic or review-only behavior and into governed deterministic compiler logic.

## Immediate Next Work

1. Add explicit registry models for:
   - `ConsistencyFinding`
   - `TargetEntityRegistryEntry`
   - `JoinPathRegistryEntry`
2. Add bootstrap logic from the workbook.
3. Add query-scoped surfacing in `Review & Rerun`.
4. Add global governance surfacing in `KB Governance`.
5. Use the registry in `translation_engine.py`.
6. Use the registry in synthetic fixture generation.
7. Rerun the benchmark and convert current blocking gaps into deterministic rewrites where evidence is now sufficient.
