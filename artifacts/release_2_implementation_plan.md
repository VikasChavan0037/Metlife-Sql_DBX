# Release 2 Implementation Plan

Tracking status:
- Detailed implementation status is maintained in `artifacts/release_2_status_checklist.md`.
- This plan remains the design document; the checklist is the execution-tracking document.

## Goal
Turn the current MVP into a reviewer-usable Release 2 branch by improving:
- workflow clarity
- actionability
- traceability
- reporting readability
- governed-rule semantics

This plan intentionally prioritizes UX and explanation quality over adding new compiler heuristics.

## Guiding Principles
1. Compiler and governed KB remain the source of truth.
2. The UI should expose decisions in product language, not internal engine terminology.
3. If a feature is not trustworthy end-to-end, it should be hidden, disabled, or downgraded to advisory.
4. Diagnostics must be summarized for reviewers first, with low-level detail only as a secondary layer.
5. Important decisions should happen in the main review workflow, not be hidden behind Admin.
6. Internal trace artifacts should remain available, but only as advanced context rather than the primary reviewer surface.

## Workstreams

### Workstream A: Discovery and Run Experience
Objective:
- Make the discovery and conversion stages readable and observable.

Scope:
- Redesign discovery dossier away from generic JSON-like cards.
- Add a processing activity timeline for:
  - discovery
  - conversion
  - review rerun
  - synthetic validation
- Add backend step logging surfaced to the UI as a user-readable run log.
- Replace the current pseudo-graph CTE rendering with an actual graph-library-based lineage view.

Implementation direction:
- Introduce a step log model with:
  - timestamp
  - stage
  - message
  - severity
- Emit logs from backend orchestration in `api.py`.
- Render a timeline panel in the workspace.

Acceptance criteria:
- The user can see which step is currently running.
- The user can see a readable sequence of completed steps after the run.

### Workstream B: Converted SQL Experience
Objective:
- Make converted SQL a first-class artifact.

Scope:
- Replace the current constrained pane with a larger code-first SQL surface.
- Add download support for converted SQL.
- Preserve Databricks SQL formatting from first render.
- Compress compiler metadata into a compact single-row summary instead of stacked summary cards.

Implementation direction:
- Use a large code pane layout in the compiler output and review stages.
- Add `Download .sql` action for converted output.
- Keep SQL separate from metadata and reports.

Acceptance criteria:
- Converted SQL is readable without fighting nested scroll areas.
- User can download the SQL directly from the UI.

### Workstream C: Rationalization and Mapping Trace
Objective:
- Make conversion traceability understandable.

Scope:
- Replace flattened rationalization display with a Markdown narrative report.
- Add explicit “what mapped to what” sections.
- Show:
  - source field/clause
  - target field/clause
  - rule or evidence used
  - any review decision involved

Implementation direction:
- Generate a Markdown rationalization report section from deterministic entries plus LLM narration.
- Keep structured data in backend artifacts; render narrative in UI.
- Prefer mapping-table or left-to-right comparison UX over verbose stacked text when explaining field-to-field conversion.

Acceptance criteria:
- A reviewer can explain why a field or clause changed without reading raw internal payloads.

### Workstream D: Governed Rule Semantics
Objective:
- Make missing-rule messaging precise and trustworthy.

Scope:
- Distinguish in the UI:
  - missing governed rule
  - candidate rule
  - pending governance
  - published rule
  - local override
- Reword “Missing Governed Rules” so the user understands whether the item is inferred, validated, or published.

Implementation direction:
- Add explicit status taxonomy to the rule-related review payload.
- Surface provenance:
  - workbook
  - deterministic inference
  - retrieval/LLM recommendation
  - reviewer decision
  - published governance
- Move reviewer actions for rule candidates into the main review queue when they are relevant to the current file.
- Keep Admin Settings as a secondary governance console for:
  - published registry visibility
  - backlog management
  - audit and global review
  not as the only place where important publish/reject decisions are discoverable.

Acceptance criteria:
- A reviewer can tell whether a rule is only a candidate or actual active truth.
- A reviewer can approve, reject, or promote relevant rule candidates from the review queue without needing to discover Admin Settings first.

### Workstream E: Review Queue Simplification
Objective:
- Make review actions understandable and trustworthy.

Scope:
- Rename internal values in the UI:
  - `governance_patch`
  - `runtime_override`
  - `optimization_advisory`
  - `manual_review_note`
  - `reject_recommendation`
- Add plain-language helper text for each action.
- Remove or disable controls that do not materially work.
- Reassess join-path reviewer actions; if not production-ready, hide behind simpler action options.
- Turn the main review surface into decision cards instead of internal artifact lists.
- Use visibly stateful selection controls for route and mapping decisions.
- Keep critical context visible on each card:
  - current route
  - recommended action
  - what changes if approved
  - whether the result is local-only or reusable
- Move internal artifacts such as:
  - effective patch layer
  - staged action preview
  - persisted review decisions
  - raw consistency lists
  - agent telemetry
  into an `Advanced Details` layer instead of removing them entirely.

Implementation direction:
- Keep internal resolution codes in backend.
- Map them to plain-language labels and short descriptions in UI.
- Add an action preview summary before apply.
- Add explicit route context for route- and join-path-related items.
- Replace generic missing-rule phrasing with reviewer language:
  - what the issue means
  - why it matters
  - what decision is needed
  - what the system recommends
- Rework reusable publish/reject UX into a clearer comparison layout when the user is deciding whether to keep something local or publish it globally.

Acceptance criteria:
- A reviewer can understand each action without knowing internal architecture terms.
- Non-working or confusing controls are no longer exposed as primary actions.
- The reviewer can always see the current route for a route-sensitive issue.
- Advanced trace artifacts remain accessible for deeper inspection.

### Workstream F: Validation Experience
Objective:
- Make testing outputs product-readable.

Scope:
- Replace raw parse/binder-style error exposure with:
  - summarized failure reason
  - likely root cause
  - affected fields/rules
  - suggested next action
- Keep low-level details behind an expandable developer section if needed.

Implementation direction:
- Normalize synthetic test errors before rendering.
- Use critic/triage outputs plus deterministic checks to produce reviewer-facing summaries.

Acceptance criteria:
- The first validation view is readable by a reviewer, not only by a developer.

### Workstream G: Databricks Optimization Positioning
Objective:
- Keep optimization useful without implying incorrect conversion.

Scope:
- Reposition optimization as “Databricks tuning opportunities” rather than “optimization advisory” that appears to criticize correctness.
- Move it later in the flow and reduce visual severity.

Implementation direction:
- Keep it advisory-only.
- Demote it from primary error-style emphasis.
- Consider collapsed default state or separate tab/section.
- Do not make optimization a required reviewer step in the main release-2 flow.
- Keep optimization review/publish actions out of the primary reviewer path until the correctness workflow is stable and clear.
- Prefer handling deterministic tuning opportunities automatically in the first pass where safe, and keep the remaining tuning content out of the main reviewer path by default.

Acceptance criteria:
- Users do not interpret optimization findings as conversion failures by default.
- A reviewer can complete the main correctness workflow without interacting with optimization content.

### Workstream H: Advanced Details Strategy
Objective:
- Preserve important system traceability without overwhelming the default reviewer path.

Scope:
- Keep the following available as secondary reviewer/developer context:
  - effective patch layer
  - staged action preview
  - persisted review decisions
  - current route and route resolution source
  - consistency evidence
  - agent telemetry
- Ensure `Statement SQL` remains visible as a code block because it is reviewer-relevant input, not only developer detail.
- Keep raw structured payloads and low-level diagnostic dumps behind collapsible developer sections.

Implementation direction:
- Default view:
  - reviewer summary
  - decision cards
  - current route
  - recommended actions
- Advanced details:
  - internal artifacts and engine trace
- Developer details:
  - raw payloads
  - low-level diagnostic output

Acceptance criteria:
- Reviewer-facing context is concise and actionable.
- Power users can still inspect internal artifacts when needed.
- Statement SQL remains directly inspectable.

## Recommended Delivery Sequence

### Phase 1: Workflow and Empty-State Repair
- Discovery dossier redesign
- Run timeline/logs
- Converted SQL pane and download

### Phase 2: Traceability and Rationalization
- Mapping trace view
- Markdown rationalization report
- Conversion delta readability improvements
- stronger mapping-style conversion walkthrough

### Phase 3: Review Queue Hardening
- Rename actions
- Add helper text and action previews
- Clarify governed rule states
- Hide or demote broken/non-functional review controls
- Move important rule publish/reject decisions into the review flow
- Push internal artifacts into advanced details instead of the default surface
- add visibly stateful route and mapping selection UX

### Phase 4: Validation and Optimization Positioning
- Summarized validation failures
- Better scenario-test messaging
- Reposition optimization as tuning guidance
- move DBX tuning out of the default reviewer path

## Explicit Decisions To Make During Implementation
1. Should join-path review actions remain user-facing, or be downgraded to recommended candidates only?
2. Should missing-rule items be renamed to `Rule Candidate Required` when they are inferred rather than published?
3. Optimization should not live in the primary reviewer flow for Release 2; keep it secondary or collapsed.
4. Low-level detail should remain available, but the default surface should show reviewer summaries and current route context instead of internal artifacts.
5. Publish/reject actions for current-file-relevant rule candidates should be available from review, not only Admin.

## Release 2 Success Criteria
1. No blank or dead-end workflow states.
2. No reviewer-facing raw JSON-style payloads in the main migration flow.
3. Converted SQL is usable as a code artifact.
4. Rationalization is readable as a narrative.
5. Missing-rule items are explained with provenance and state.
6. Review actions are understandable and visibly effective.
7. Validation results are summarized at product level first.
8. Reviewer-critical decisions do not require navigation to Admin Settings.
9. Internal trace artifacts are still available in advanced details.

## Out Of Scope For This Plan
- New production-release operational controls
- Major compiler architecture changes
- Additional benchmark corpus work beyond what is needed to validate UX changes
- Automatic optimization rewrite application
