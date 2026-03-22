# Release Next Steps

This document states the current release position and the next steps required for a generic product release.

## Current Position

- Correctness path:
  - compiler-first migration is working
  - governed review loop is working
  - unsupported-field outcomes can now be persisted and compiled deterministically
  - current acceptance benchmark cases pass
- Optimization path:
  - Databricks optimization is advisory-only
  - a bounded retrieval-backed optimization agent now runs during conversion
  - published optimization notes are tracked in a separate optimization registry, not in the compiler-governed rule bundle
  - there is no auto-applied second "final optimized Databricks query" yet
  - optimization does not affect correctness gates

## Release Interpretation

The product is now a strong release candidate for the current reviewed benchmark case catalog, but not yet a generic release over the broader SQL portfolio.

The main remaining gap is not the review workflow. The main remaining gap is breadth:

- broader reviewed benchmark coverage across more unique SQL files
- more explicit governed KB artifacts instead of bootstrapped fallbacks
- stronger production ops around traces, retention, and auditability

## Next Steps

### 1. Expand unique benchmark coverage
- Add more reviewed SQL files beyond the current two source queries.
- Keep the current case-catalog model:
  - release cases
  - exploratory cases
- Do not let repeated files inflate acceptance.
- The current implementation now supports auto-registering newly added sample SQL files as exploratory cases until they are reviewed.

Exit target:
- benchmark covers the main pricing pattern families with more unique SQL sources
- acceptance still uses reviewed release cases only

### 2. Move more rule families into explicit governed KB artifacts
- Reduce dependence on workbook-comment bootstrapping for:
  - lookup rules
  - split rules
  - unsupported-field rules
  - derived rules
- Published governance decisions are now snapshotted into `artifacts/governed_rules.json`; the next step is to increase the proportion of rules that come from explicit workbook sheets or governed artifacts rather than bootstrapped inference.
- Bootstrapped lookup/split rules are now exported as explicit governance candidates in `artifacts/governed_rule_candidates.json`, and selected candidates can be promoted into the governed-rule bundle.

Exit target:
- workbook sheets + published governance are the only rule truth
- comment parsing is candidate generation only

### 3. Harden release-grade ops
- Persist and expose:
  - run history
  - agent traces
  - retrieval traces
  - KB version lineage
  - prompt version lineage
- Add retention and filtering views for admins.

Exit target:
- release runs are auditable and reproducible across restarts

### 4. Add enterprise controls
- authentication
- authorization / RBAC
- secret handling
- environment isolation
- redacted diagnostics for sensitive environments

Exit target:
- the system can be used outside a dev-only environment

### 5. Keep Databricks optimization separate until broader correctness is stable
- Keep the existing deterministic + agent-backed optimization advisory.
- Do not auto-apply optimization rewrites into final SQL yet.
- After correctness is stable across the broader corpus, consider fragment-scoped optimization proposals or a reviewable optimization patch workflow.

Suggested future agent scope:
- review converted SQL plus dossier, critic findings, and later table stats / explain output
- emit optimization findings and optional patch proposals
- remain advisory and reviewable

Exit target:
- optimization advice becomes richer without weakening correctness gates

## Recommended Implementation Order

1. Expand benchmark coverage with more unique SQL files.
2. Convert more bootstrapped rule behavior into explicit governed KB artifacts.
3. Harden ops, lineage, and auditability.
4. Add enterprise controls.
5. Only then consider fragment-scoped optimization proposals or a reviewable optimization patch workflow.
