# Implementation Checklist

This checklist tracks the remaining work to close the gap between the current prototype and the compiler-first, agent-assisted migration platform.

## Product Goals

### Goal A. Correct Databricks SQL Migration
- Preserve business semantics.
- Surface gaps and conflicts honestly.
- Persist review decisions and regenerate SQL deterministically.

### Goal B. Databricks-Native SQL Optimization
- Produce idiomatic Databricks SQL where semantics are already grounded.
- Add optimization recommendations and bounded rewrites only after correctness is established.
- Keep optimization as a separate goal from correctness so performance suggestions never hide semantic gaps.

## Status Key

- `done`: implemented and verified in code
- `partial`: implemented in part, but still incomplete or still heuristic
- `pending`: not implemented yet

## Checklist

### 1. KB is the full source of truth for lookup/split rules
- Status: `partial`
- Current state:
  - Explicit workbook sheet support now exists for lookup rules and split rules.
  - An explicit `UnsupportedFieldRule` family now exists and is loaded from workbook truth or published governance patches.
  - Published governance rules are now exported into `artifacts/governed_rules.json`, giving the KB an explicit governed-rule artifact snapshot instead of relying only on live review-store state.
  - Bootstrapped lookup/split workbook-comment rules are now exported into `artifacts/governed_rule_candidates.json` with stable candidate IDs and a promotion path into governed rules.
  - Published governance patches can now load supplemental lookup and split rules.
  - Bootstrapped lookup/split rules still exist as a fallback when the workbook does not yet provide explicit sheets.
- Exit criteria:
  - Explicit `LookupKeyRule` and `SplitColumnRule` artifacts are loaded from workbook sheets when present.
  - Explicit `UnsupportedFieldRule` artifacts are loaded from workbook truth or governance where the target is intentionally unavailable.
  - Published governance rules can supplement workbook rules.
  - Translator and synthetic tester consume KB rules rather than ad hoc comment parsing.

### 2. Finish compiler consumption of governed entity/join rules
- Status: `partial`
- Current state:
  - The compiler consumes published entity and join-path rules in some cases.
  - Join-path registry entries with explicit `join_condition_sql` now participate in join synthesis.
  - Trend-level claim/charge drift is now closed in synthetic validation.
  - Provider composite-key lookup rewrites are now being credited through the generic lookup-key rule family rather than staying as false blocking pattern gaps.
  - Broader governed-rule coverage is still needed for the remaining AllPrvdr blocking gap.
- Exit criteria:
  - Published target-entity and join-path rules bind cross-table columns deterministically.
  - Join-path registry entries can synthesize joins without falling back to unsafe inference.

### 3. Eliminate remaining semantic drift
- Status: `partial`
- Current state:
  - Structural conversion is working for the benchmark corpus.
  - `Trend Report SQL Query.txt` now reaches synthetic execution parity with row-signature checks enabled.
  - `AllPrvdrWithPaidClaimIndV3SQL.txt` now executes cleanly with a workbook-backed unsupported-field rule for `PRVD_ARNG_NUM`, so the remaining behavior is a governed unsupported outcome rather than a blocking ambiguity.
  - Latest verified benchmark case catalog: overall average `96.6` across `8` cases over `2` source files; acceptance cases `2/2` review-ready.
- Exit criteria:
  - Synthetic execution parity reaches true for the reviewed benchmark cases.
  - Decision impact explicitly explains when score remains capped by missing governed rules.

### 4. Fully integrate `FragmentRewriteAgent`
- Status: `partial`
- Current state:
  - Fragment rewrite results are generated and shown.
  - Fragment rewrites can now be converted into temporary validated override previews.
  - Auto-application remains feature-flagged and is still conservative by design.
- Exit criteria:
  - Feature-flagged fragment rewrites can be turned into temporary validated overrides.
  - Re-applied rewrites rerun through deterministic validation before acceptance.

### 5. Harden agent runtime
- Status: `partial`
- Current state:
  - Runtime now supports prompt loading from `artifacts/agent_prompts`, response-key validation, retries, attempt counts, and basic cost estimation.
  - Durable trace persistence now exists through `run_traces.jsonl`.
  - Operational controls like retention, corpus-version linking, and richer cost analytics are still thinner than the target model.
- Exit criteria:
  - Runtime loads prompts deterministically.
  - Runtime supports retries and response validation.
  - Runtime computes basic per-run cost estimates.

### 6. De-hardcode agent heuristics
- Status: `partial`
- Current state:
  - Pattern discovery no longer branches on `TDPROC_FACT` / `TDPRVD_INFO`.
  - Heuristics now use multi-target reviews, lookup-key rules, coverage, and consistency findings.
  - Some downstream benchmark/synthetic heuristics are still corpus-shaped and need more refactoring.
- Exit criteria:
  - Agent heuristics rely on dossier signals, KB rules, and registry evidence rather than table-name branches.

### 7. Add semantic retrieval layer for evidence, not truth
- Status: `partial`
- Current state:
  - A hybrid retrieval layer now indexes:
    - workbook comments
    - examples
    - consistency findings
    - lookup/split rules
    - published review decisions
    - benchmark cases
    - prior rationalizations and decision-impact summaries from prior runs
    - selected artifact notes
  - Retrieval uses lexical prefiltering plus embedding reranking with a persisted embedding cache.
  - Retrieval traces are now returned in discovery, conversion, test payloads, reports, and durable run traces.
- Exit criteria:
  - Build a semantic retrieval layer over:
    - workbook comments
    - examples
    - transcript-derived notes
    - prior accepted review decisions
    - prior rationalizations
    - benchmark exemplars
  - Retrieval results are available as agent tools, not just prompt text.

### 8. Make agents tool-using, not prompt-only
- Status: `partial`
- Current state:
  - Pattern discovery, mapping recommendation, critic, test triage, and fragment rewrite now call the retrieval layer before model invocation.
  - Retrieval hits are included in agent payloads and traces.
  - Agents are still bounded and schema-constrained; they do not yet run richer multi-step ReAct loops.
- Exit criteria:
  - Pattern, mapping, critic, triage, and fragment agents can call:
    - exact KB lookup
    - semantic search
    - registry lookup
    - benchmark exemplar retrieval
    - prior decision / rationalization retrieval
  - Tool use is bounded and schema-constrained.

### 9. Generate scenario specs with agents, keep fixture generation deterministic
- Status: `partial`
- Current state:
  - A retrieval-backed `scenario_spec` agent now augments the deterministic scenario plan using supported scenario codes only.
  - Fixture generation remains deterministic and consumes the merged scenario plan.
  - Synthetic row generation is now family-driven, target-column aware, and preserves required target columns from the source when exact target demand exists.
  - Some families are still domain-shaped and need more refactoring before this is a generic release artifact.
- Exit criteria:
  - Add an agent that produces `scenario specifications` from:
    - query dossier
    - rule pressure
    - rationalization entries
    - gaps and consistency findings
  - Keep row generation deterministic and reproducible.

### 10. Durable retrieval/run trace persistence for release-grade ops
- Status: `partial`
- Current state:
  - Discovery, conversion, test, and benchmark runs are now appended to `artifacts/run_traces.jsonl`.
  - Persisted traces include retrieval summaries, agent runs, quality scores, decision impact, scenarios, rationalizations, and gap summaries.
  - The retrieval layer now reuses persisted prior runs as evidence for future agent calls.
- Exit criteria:
  - Run traces remain durable across process restarts.
  - Retrieval can consume prior run evidence without relying on in-memory state.
  - Operational retention, filtering, and audit views are available for production use.

### 11. Formalize generic review resolution types and typed patches
- Status: `partial`
- Current state:
  - Review decisions are now persisted with a typed `resolution_type`.
  - Runtime recompilation now consumes effective review patches uniformly through the review store instead of ad hoc file-only override handling.
  - Non-override review outcomes such as `unsupported_field`, `manual_review_note`, and rejected recommendations now compile into metadata patches rather than disappearing from the effective patch layer.
  - `unsupported_field` decisions that carry an explicit expression such as `NULL` now flow through the same compiler override path and update the generated SQL.
  - Published `unsupported_field` outcomes now load back into the KB as an explicit governed rule family instead of staying only as loose review metadata.
  - SQL/report delta summaries are generated on recompilation to show what accepted review changed.
- Exit criteria:
  - Review outcomes are expressed as generic resolution types such as runtime override, governance patch, manual review note, unsupported field, or rejected recommendation.
  - Review persistence produces typed patches that can be replayed deterministically.
  - Compiler reruns consume those patches uniformly across files and rule families.

### 13. Expand the benchmark corpus honestly
- Status: `partial`
- Current state:
  - Benchmarking now runs against an explicit case catalog in `artifacts/benchmark_cases.json` rather than only a raw two-file list.
  - The catalog currently defines `8` reviewed benchmark cases over the existing `2` SQL source files.
  - Acceptance gating is tied only to the `2` full-query release cases, so repeated files do not inflate release readiness.
  - Sample-file sync now exists, so newly added SQL files can be registered into the catalog automatically as exploratory benchmark cases until they are reviewed.
- Exit criteria:
  - Benchmark catalog covers the major pricing pattern families with reviewed cases.
  - Acceptance gating remains separate from exploratory case coverage.
  - Broader unique-source coverage is added before claiming release-wide generalization.

### 12. Separate Databricks correctness from Databricks optimization
- Status: `partial`
- Current state:
  - The system now targets Databricks SQL syntax and validates it deterministically.
  - Databricks optimization findings now exist as an advisory-only output in conversion reports and review/test UI.
  - A bounded retrieval-backed `dbx_optimization` agent is now implemented and merged with deterministic heuristics during conversion.
  - Optimization findings now carry provenance, retrieval traces, and agent telemetry, but they still do not rewrite or gate the final SQL.
  - Databricks optimization findings now surface as non-blocking review items and can be persisted as typed `dbx_optimization` patches without changing compiled SQL.
  - Published optimization notes are now written to a separate `dbx_optimization_registry.json` artifact and exposed separately in Admin instead of being mixed into compiler-governed rules.
  - Admin now supports category/severity/source filtering for optimization governance items, and the workspace shows a file-scoped optimization advisory summary based on accepted patches and review decisions.
  - There is not yet a second auto-applied "final optimized Databricks query"; the generated SQL remains correctness-first, and optimization is reported separately.
  - Effective patch layer and review delta reporting now stay separate from Databricks optimization findings, so correctness-impacting review changes are not mixed with performance advice.
  - The current architecture decision is to keep optimization advisory-first; the live optimization agent remains bounded, reviewable, and non-authoritative.
- Exit criteria:
  - Correctness and optimization are treated as separate product goals.
  - Optimization recommendations are bounded, reviewable, and never override correctness gates.
  - Reports make clear whether a run is correct, optimized, both, or neither.

## Validation Targets

- Benchmark average should improve from the current baseline without hiding gaps.
- `Trend Report SQL Query.txt` should either reach execution parity or surface a precise governed-rule blocker.
- No new file-specific translator logic should be introduced to close these items.

## Last Verified State

- Backend `py_compile`: pass
- Frontend production build: pass
- Benchmark summary:
  - Case-catalog average score: `96.6`
  - Total benchmark cases: `8`
  - Acceptance cases: `2`
  - Acceptance review-ready cases: `2/2`
  - Acceptance execution matches: `2/2`
  - `Trend Report SQL Query.txt`: `99.1`
  - `AllPrvdrWithPaidClaimIndV3SQL.txt`: `94.1`
- Review workflow:
  - typed review resolution types are surfaced in the UI
  - recompilation emits review delta summaries
  - non-override review outcomes now compile into metadata patches
  - effective patch layer is exposed in conversion/test output and reports
  - explicit unsupported-field outcomes can now be governed through a dedicated KB rule family
  - published governance output is snapshotted into `artifacts/governed_rules.json`
  - bootstrapped lookup/split rules are now visible as explicit governed-rule candidates in `artifacts/governed_rule_candidates.json`
- Databricks goal split:
  - conversion emits advisory Databricks optimization findings separately from correctness gates
  - a bounded `dbx_optimization` agent now runs live during conversion and returns advisory findings with retrieval traces
  - optimization remains advisory-first and does not auto-rewrite the final SQL
- Benchmark growth:
  - benchmark catalog can now auto-register newly added sample SQL files as exploratory cases
  - acceptance remains tied to reviewed release cases only
- Retrieval-backed smoke test:
  - `pattern_discovery`: retrieval hits present
  - `mapping_recommendation`: retrieval hits present
  - `critic`: retrieval hits present
  - `test_triage`: retrieval hits present
  - `scenario_spec`: retrieval hits present
  - hybrid retrieval modes persisted in run traces
- Review recompilation:
  - typed review resolution types are persisted
  - recompilation emits review delta summaries for SQL/report changes

## Related Architecture Notes

- [retrieval_agent_architecture.md](/d:/Vikas%20Chavan/Internal/Products_Gen-AICoE/Gen%20AI/Metlife/SQL%20to%20DataBricks/artifacts/retrieval_agent_architecture.md)
