# Release 2 Status Checklist

## Purpose
This checklist tracks actual implementation status for the Release 2 UX-first plan. It is stricter than the plan document and should be used to decide what remains before another review pass.

Completion gate:
- `Implemented` means the item also satisfies the acceptance criteria in [release_2_definition_of_done.md](./release_2_definition_of_done.md).
- If browser behavior is still confusing for a reviewer, the item should remain `Partial`.

Status values:
- `Implemented`
- `Partial`
- `Pending`

## Workstream A: Discovery and Run Experience

### A1. Discovery dossier redesign away from JSON-like presentation
- Status: `Partial`
- Implemented:
  - discovery summary cards
  - structured section rendering in the workspace
  - guided empty states
- Still needed:
  - stronger narrative presentation
  - less artifact-like advanced/detail rendering

### A2. Processing activity timeline for discovery, conversion, review rerun, and synthetic validation
- Status: `Partial`
- Implemented:
  - backend run-log payloads
  - UI timeline / stage summary support
- Still needed:
  - better running vs completed behavior
  - lighter post-run presentation so the timeline does not dominate the page

### A3. Backend step logging surfaced to the UI and backend logs
- Status: `Implemented`
- Implemented:
  - structured run-log emission in `app/api.py`
  - UI display of stage messages
  - backend log emission of the same stage messages

### A4. No blank phase states
- Status: `Implemented`
- Implemented:
  - guided next-action cards for empty discovery, conversion, review, and validation states

### A5. CTE lineage visualization
- Status: `Partial`
- Implemented:
  - graph-library-based CTE lineage view in the discovery workspace
  - deterministic final-select inputs in the graph
  - LLM-assisted semantic lineage summary and filter/date propagation notes layered on top of parser truth
- Still needed:
  - validate the semantic layering against more real reviewed SQL
  - tighten reviewer readability if the semantic narration is still too verbose in-browser

## Workstream B: Converted SQL Experience

### B1. Large code-first SQL pane
- Status: `Implemented`

### B2. Download support for converted SQL
- Status: `Implemented`

### B3. Databricks SQL formatting from first render
- Status: `Implemented`

### B4. Keep SQL separate from metadata and reports
- Status: `Implemented`

### B5. Remaining UX polish for SQL pane
- Status: `Partial`
- Implemented:
  - compact score/summary row replacing the older larger compiler summary area
- Still needed:
  - review in browser against the actual uploaded file for spacing and layout polish

## Workstream C: Rationalization and Mapping Trace

### C1. Dedicated "How this was converted" section
- Status: `Implemented`
- Implemented:
  - merged conversion walkthrough covering route decisions, key source-to-target mappings, major compiler changes, and remaining attention points

### C2. Mapping trace summary showing source, target, evidence, and review effect
- Status: `Partial`
- Implemented:
  - mapping trace summary generation
  - UI/report rendering
  - mapping-style table inside the combined conversion walkthrough
  - denser route-decision table inside the conversion walkthrough
- Still needed:
  - clearer reviewer language
  - better field-to-field readability on real files

### C3. Rationalization as Markdown narrative instead of flattened text
- Status: `Partial`
- Implemented:
  - markdown rendering path
  - backend rationalization markdown payload
  - stronger summary-first narrative structure
  - combined conversion walkthrough now carries the primary reviewer-facing explanation
  - score explanation separated from the walkthrough so the explanation can focus more on conversion decisions
- Still needed:
  - stronger LLM-assisted narration quality
  - clearer "what changed and why" structure

### C4. Final report renders Markdown sections
- Status: `Implemented`

## Workstream D: Governed Rule Semantics

### D1. Distinguish missing rule, candidate, pending governance, published rule, and local override
- Status: `Partial`
- Implemented:
  - provenance/state fields on review items
  - review-visible governance actions for current-file items
- Still needed:
  - clearer plain-language wording
  - less compiler-centric phrasing in several rule/join-path cases

### D2. Surface provenance: workbook, deterministic inference, retrieval/LLM recommendation, reviewer decision, published governance
- Status: `Partial`
- Implemented:
  - state/source/confidence/active_scope fields
- Still needed:
  - better default rendering in the review UI

### D3. Move current-file rule publish/reject actions into the main review queue
- Status: `Implemented`

### D4. Keep Admin as a secondary governance console only
- Status: `Implemented`

## Workstream E: Review Queue Simplification

### E1. Plain-language labels for internal action types
- Status: `Implemented`

### E2. Inline helper text for each action
- Status: `Implemented`

### E3. Action preview showing what changes in SQL vs governance metadata
- Status: `Partial`
- Implemented:
  - staged preview / patch context exists
- Still needed:
  - clearer reviewer-facing presentation
  - less internal terminology in the default path

### E4. Decision-card review UX instead of internal artifact lists
- Status: `Partial`
- Implemented:
  - blocker-first review section
  - review queue guide card with grouped counts
  - route confirmation cards
  - route confirmation simplified into: choose target first, then choose file-only vs reusable scope
  - explicit selected-state route chips for local vs reusable scope
  - reusable approval comparison cards showing current-file decision vs reusable outcome
  - some advanced-detail separation
  - current route shown on route-sensitive items
  - review phase now opens on the action-first section instead of leading with SQL/code
- Still needed:
  - stronger approve/reject/defer card flow
  - clearer join-path decision cards
  - more browser validation against real reviewer behavior

### E5. Keep critical context visible: current route, recommended action, change impact, local vs reusable
- Status: `Implemented`
- Implemented:
  - current route shown on relevant items
  - current route board redesigned as an explicit active-route table
  - local/reusable semantics available
  - selected action preview and impact text

### E6. Move internal artifacts into Advanced Details instead of deleting them
- Status: `Implemented`

### E7. Hide or demote non-functional review controls
- Status: `Partial`
- Still needed:
  - further review of join-path and multi-target controls based on real UI testing

## Workstream F: Validation Experience

### F1. Replace raw parse/binder exposure with reviewer-readable summary
- Status: `Partial`
- Implemented:
  - validation summary payload
  - reviewer-readable validation cards
  - developer details pushed behind a secondary disclosure
- Still needed:
  - better normalization of parser/binder style failures
  - less developer-first tone on the first pass

### F2. Show likely root cause, impacted fields/rules, suggested next action
- Status: `Implemented`

### F3. Keep low-level details behind developer section
- Status: `Implemented`

## Workstream G: Databricks Optimization Positioning

### G1. Reframe optimization as tuning rather than correctness warning
- Status: `Partial`
- Implemented:
  - renaming/reframing work
  - optimization separated from correctness logic
  - optimization removed from the default main review path
- Still needed:
  - confirm in browser that the remaining advanced-only placement is unobtrusive enough

### G2. Move optimization later in the flow / reduce visual severity
- Status: `Partial`

### G3. Keep optimization advisory-only
- Status: `Implemented`

### G4. Keep optimization out of required reviewer path
- Status: `Implemented`

## Workstream H: Advanced Details Strategy

### H1. Keep advanced context available without dominating the reviewer path
- Status: `Implemented`

### H2. Keep Statement SQL visible as reviewer-facing context
- Status: `Implemented`

### H3. Keep raw structured payloads behind developer details
- Status: `Implemented`

### H4. Improve organization of advanced sections
- Status: `Partial`

## Cross-Cutting Release 2 Items

### X1. First-pass straight mapping / reducer summary in compiler output
- Status: `Implemented`

### X2. Canonical reducer defaults for review items
- Status: `Implemented`

### X3. Stronger deterministic single-choice reducer coverage
- Status: `Partial`
- Implemented:
  - route defaults
  - unsupported-field and single-candidate confidence support
- Still needed:
  - more canonical defaults across real uploaded files

### X4. Artifact runtime JSON cleanup after smoke runs
- Status: `Implemented`

## Top Remaining Items
These are the highest-value remaining Release 2 items.

1. Validate and improve CTE lineage correctness and semantic layering
2. Better rationalization narrative quality inside the new conversion walkthrough
3. Review queue entry, grouping, and state clarity
4. Clearer missing-rule and join-path wording for reviewers
5. Better first-pass validation messaging
6. Further demotion of Databricks optimization from the primary reviewer path
7. More compact use of space in compiler/review summaries

## Recommended Next Build Order
1. Review queue redesign and join-path wording
2. Rationalization narrative improvement
3. CTE lineage visualization
4. Validation message cleanup
5. Further optimization demotion
