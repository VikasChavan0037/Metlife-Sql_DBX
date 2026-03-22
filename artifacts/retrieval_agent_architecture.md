# Retrieval And Agent Architecture

This document captures the revised architecture direction:

- `exact KB lookup` remains the source of truth
- `semantic retrieval` is added as an evidence layer
- `tool-using agents` use both exact and semantic retrieval
- `deterministic compiler + validation` still own the final output

This is the intended architecture for a generic product release. It does **not** replace the compiler-first design. It adds a retrieval-and-reasoning layer where deterministic logic alone is too rigid.

## Product Goals

### Goal A: Correct Databricks SQL Migration
- deterministic compiler remains the acceptance backbone
- review decisions persist as typed patches
- recompilation regenerates SQL, reports, and test artifacts from governed truth

### Goal B: Databricks-Native Optimization
- optimization is a separate bounded layer after correctness
- agent recommendations can propose idiomatic Databricks rewrites and optimization hints
- optimization never overrides semantic correctness or hidden-gap surfacing
- current implementation status: partial
  - deterministic advisory findings are now emitted separately from correctness
  - optimization findings are now reviewable and persistable as typed metadata patches
  - optimization is still not an auto-applied rewrite workflow

## Optimization Workflow Decision

For the current release path, Databricks optimization remains:
- advisory-first
- separate from correctness scoring
- non-authoritative in the compiler
- not an auto-applied second final SQL artifact

This means:
- deterministic advisory findings can surface join-style, idiom, route-governance, and sort-pressure issues
- review can see those findings without treating them as semantic blockers
- no optimization rewrite is allowed to bypass syntax, schema, synthetic validation, or benchmark gates

Future direction:
- keep expanding the bounded `DatabricksOptimizationAgent`
- keep it retrieval-backed and advisory-first
- only consider fragment-scoped optimization rewrites after broader correctness is stable across the reviewed corpus

## Why This Change

The current system is strong on:
- AST discovery
- exact workbook mapping lookup
- governed rules
- deterministic validation
- review and governance workflow

The current system is weaker on:
- interpreting workbook comments and examples at scale
- recommending resolutions when the KB is incomplete or inconsistent
- reusing prior rationalizations and prior accepted decisions
- generating scenario-specific synthetic test plans from extracted business logic

That gap is a retrieval-and-reasoning problem, not a compiler problem.

## Target Architecture

### 1. Exact Knowledge Layer

This remains the deterministic source of truth.

Contents:
- table mappings
- column mappings
- enum mappings
- history rules
- route rules
- derived-expression rules
- lookup-key rules
- split-column rules
- target-entity registry
- join-path registry
- published governance decisions

Current code anchor:
- [knowledge_base.py](/d:/Vikas%20Chavan/Internal/Products_Gen-AICoE/Gen%20AI/Metlife/SQL%20to%20DataBricks/app/core/knowledge_base.py)

### 2. Semantic Retrieval Layer

This is **not** the source of truth. It is an evidence-retrieval layer for agents.

Indexed sources:
- workbook comments
- workbook examples
- transcript notes / artifacts
- prior accepted review decisions
- prior rationalization entries
- benchmark exemplars
- prior failure/triage summaries

Primary use:
- retrieve similar cases
- retrieve supporting comments
- retrieve prior accepted decisions
- retrieve similar benchmark failures

This layer should support:
- exact filter + semantic ranking
- query by source field, target field, pattern family, SQL fragment, or failure type

Current implementation status:
- Hybrid retrieval is now implemented with lexical prefiltering plus embedding reranking.
- Embeddings are cached in a persisted artifact store to avoid recomputing document vectors on every run.
- Retrieval now uses durable prior-run evidence, not just the current process state.

### 3. Tool-Using Agent Layer

Agents should not reason from raw prompt context alone. They should call tools.

Required tools:
- exact KB lookup
- semantic search
- registry lookup
- benchmark exemplar retrieval
- prior decision retrieval
- prior rationalization retrieval

Recommended agent pattern:
- bounded ReAct-style loops inside each agent
- max 2-3 tool iterations per call
- strict output schema
- no direct authority to publish KB rules

### 4. Deterministic Compiler Layer

The compiler still owns:
- AST parsing
- table/column rewrite
- rule execution
- join synthesis
- syntax/schema checks
- benchmark scoring
- final converted SQL

Agents can recommend and propose. The compiler still decides what is actually applied.

Current code anchor:
- [translation_engine.py](/d:/Vikas%20Chavan/Internal/Products_Gen-AICoE/Gen%20AI/Metlife/SQL%20to%20DataBricks/app/core/translation_engine.py)

### 5. Deterministic Validation Layer

Validation remains deterministic:
- syntax validation
- schema validation
- synthetic execution
- execution diff
- benchmark score

Agents can critique and triage, but they do not replace validation.

## How Agents Should Change

### Pattern Discovery Agent

Current state:
- partly heuristic
- now less table-specific, but still prompt-context based

Target state:
- use `QueryDossier` as truth
- call exact KB lookup
- call semantic search for similar patterns, examples, and prior rationalizations
- return `PatternRecommendation[]`

### Mapping Recommendation Agent

Current state:
- uses deterministic review queue plus model reasoning

Target state:
- for each gap or consistency finding:
  - exact KB lookup
  - retrieve similar prior accepted decisions
  - retrieve similar examples/comments
  - rank candidate actions
- return `MappingRecommendation[]`

### Critic Agent

Current state:
- advisory findings with deterministic + LLM support

Target state:
- retrieve similar benchmark failures and prior critic findings
- highlight suspicious semantic drift patterns
- remain advisory only

### Test Triage Agent

Current state:
- uses execution diff plus context

Target state:
- retrieve similar prior mismatch cases
- map failure classes to known rule families
- recommend the next deterministic fix path

### Fragment Rewrite Agent

Current state:
- advisory only

Target state:
- retrieve similar reviewed fragments and rationalizations
- propose bounded rewrites only for unresolved fragments
- feed rewrites back through deterministic validation

## ReAct Guidance

ReAct is useful here only in bounded agents.

Use ReAct for:
- gather evidence
- retrieve similar examples
- inspect conflicts
- propose recommendation

Do **not** use ReAct for:
- full end-to-end query conversion without deterministic control
- open-ended self-healing loops
- direct KB publication

## Synthetic Testing Revision

The target design is:

1. reverse engineer business patterns and rule pressure from discovery
2. let an agent produce a `scenario specification`
3. let a deterministic fixture builder instantiate aligned DDM/USDH data
4. execute and compare both sides deterministically

This is preferable to free-form LLM data generation.

Agent responsibility:
- identify scenario families
- explain why a scenario is needed
- identify the business rule being tested

Deterministic fixture builder responsibility:
- create rows
- preserve alignment
- enforce type consistency
- make results reproducible

## Implementation Phases

### Phase A: Retrieval Foundation
- build a semantic index over:
  - workbook comments
  - examples
  - transcript-derived notes
  - prior decisions
  - prior rationalizations
  - benchmark exemplars
- expose retrieval helpers to agents

### Phase B: Retrieval-Backed Agents
- update pattern discovery agent to use exact + semantic retrieval
- update mapping recommendation agent to use exact + semantic retrieval
- update critic and triage agents to retrieve similar failures and exemplars

### Phase C: Agentic Scenario Specs
- add a scenario-spec generator agent
- keep fixture generation deterministic
- feed scenario provenance into reports and triage

### Phase D: Release Hardening
- store retrieval traces in run metadata
- link prompt versions to retrieval corpus versions
- benchmark retrieval-backed behavior across the reviewed corpus
- persist durable run traces for retrieval reuse and ops review

## What This Does Not Change

- AST remains mandatory
- exact workbook mapping remains mandatory
- governed rules remain mandatory
- validation remains deterministic
- GraphRAG is still not required for v1

## Current Code Mapping

Already present:
- compiler backbone in [translation_engine.py](/d:/Vikas%20Chavan/Internal/Products_Gen-AICoE/Gen%20AI/Metlife/SQL%20to%20DataBricks/app/core/translation_engine.py)
- KB/regulatory artifacts in [knowledge_base.py](/d:/Vikas%20Chavan/Internal/Products_Gen-AICoE/Gen%20AI/Metlife/SQL%20to%20DataBricks/app/core/knowledge_base.py)
- agent runtime in [agent_runtime.py](/d:/Vikas%20Chavan/Internal/Products_Gen-AICoE/Gen%20AI/Metlife/SQL%20to%20DataBricks/app/core/agent_runtime.py)
- agents in [app/core/agents](/d:/Vikas%20Chavan/Internal/Products_Gen-AICoE/Gen%20AI/Metlife/SQL%20to%20DataBricks/app/core/agents)
- hybrid retrieval in [semantic_retrieval.py](/d:/Vikas%20Chavan/Internal/Products_Gen-AICoE/Gen%20AI/Metlife/SQL%20to%20DataBricks/app/core/semantic_retrieval.py)
- durable run traces in [run_trace_store.py](/d:/Vikas%20Chavan/Internal/Products_Gen-AICoE/Gen%20AI/Metlife/SQL%20to%20DataBricks/app/core/run_trace_store.py)

Partially complete for this architecture:
- semantic retrieval index is now hybrid rather than prompt-only, but still not a full corpus-versioned retrieval service
- retrieval tools are exposed to agents, but bounded ReAct loops are still intentionally thin
- retrieval-aware prompt payloads are implemented across the current agent set
- agent-generated scenario specs are implemented and merged into deterministic plans

Still missing for this architecture:
- corpus/version lineage between prompt versions, retrieval corpus snapshots, and benchmark runs
- richer ops views over persisted retrieval traces
- broader benchmark coverage for retrieval-backed behavior across the production corpus
- durable retrieval traces in run metadata

## Current Implementation Status

Partially implemented:
- lightweight semantic retrieval layer over KB comments, examples, prior decisions, rationalizations, benchmark cases, and selected artifact notes
- retrieval-aware `pattern_discovery`, `mapping_recommendation`, `critic`, `test_triage`, and `fragment_rewrite`
- retrieval-aware `dbx_optimization` advisory agent merged with deterministic Databricks optimization heuristics
- retrieval traces surfaced in run payloads and reports
- retrieval-backed `scenario_spec` agent that augments deterministic scenario plans using allowed scenario codes only
- benchmark retrieval now indexes an explicit case catalog rather than only a raw two-file default list
- optimization remains advisory-only and is intentionally kept outside the correctness benchmark gate

Still pending for the full target architecture:
- stronger semantic retrieval than the current lightweight lexical-semantic implementation
- richer tool-using / bounded ReAct loops inside agents
- generic deterministic fixture generation that is less corpus-shaped
- durable retrieval trace persistence and benchmark-time trace analysis

## Release Intent

The release architecture should be described as:

`Exact KB + Semantic Retrieval + Tool-Using Agents + Deterministic Compiler + Deterministic Validation`

That is the intended generic product architecture.
