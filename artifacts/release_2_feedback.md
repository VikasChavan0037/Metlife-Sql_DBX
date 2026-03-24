# Release 2 Feedback Intake

## Context
This document captures the first round of UI and workflow feedback against the current MVP baseline on branch `release-2-feedback`.

Baseline reference:
- Git tag: `v0.1.0-mvp-baseline`
- Git branch for next iteration: `release-2-feedback`

## Raw Feedback
1. The discovery dossier can be better formatted to avoid the JSON-to-table conversion feeling.
2. The processing steps need logs showing what is happening while compiler output is generating. These logs are not visible in the UI or backend logs.
3. Converted SQL pane should be a proper code pane with more space, less constrained scrolling, download support, and it should clearly present DBX SQL formatting from the first render.
4. Need a clear way to see how output was converted, what mapped to what, and where the rationalization report comes from.
5. Missing governed rules are unclear. The UI needs to explain whether they are dynamically created, validated, reviewed, or agent-generated for the current SQL.
6. Example missing governed rule:
   `target_entity_or_join_path_rule | C.CUST_DNT_KEY_NUM`
   `TDCLMNT_INFO.CUST_DNT_KEY_NUM maps to T_GRP_MBR.mbr_multpurp_3_txt but the source table is currently routed to t_dental_claim_party.`
7. Example missing governed rule:
   `target_entity_or_join_path_rule | C.CLMNT_KEY_ID`
   `TDCLMNT_INFO.CLMNT_KEY_ID maps to T_GRP_MBR.mbr_multpurp_1_txt but the source table is currently routed to t_dental_claim_party.`
8. Example missing governed rule:
   `target_entity_or_join_path_rule | CU.CUST_KEY_ID`
   `TDCUST_INFO.CUST_KEY_ID maps to T_DNT_PTNT_ALT_ADR.ALT_ADR_CNTRY_CD but the source table is currently routed to T_GRP_CUST_STRUCT.`
9. Databricks optimization advisory currently reads as though the conversion is wrong. That framing should be reconsidered.
10. Review queue is not understandable. The dropdown values such as `governance_patch` are not self-explanatory. `escalate mapping` is unclear. Some controls do not appear to work.
11. Join-path review actions do not appear to work. Need to decide whether these should remain user-facing or be resolved probabilistically first and only escalated when confidence is low.
12. Scenario testing shows parsing errors too early. These should be compiled away earlier or summarized better; raw developer-style errors are not acceptable in the first converted pass.
13. Rationalization report is not readable. It should be a narrated Markdown report, ideally LLM-assisted, rather than flattened text-box output.

## Round 2 Feedback And Clarifications
14. Important publish/reject style decisions should not live only in Admin Settings. If they matter to the current file, they should appear in the main review queue.
15. The current reviewer surface hides too much important context when internal artifacts are removed entirely. Some of those artifacts are still useful as secondary context.
16. `Effective patch layer`, `staged action preview`, and related artifacts should be treated as advanced informational context, not deleted.
17. The current route remains important reviewer context and must stay visible for route-sensitive issues.
18. `Statement SQL` should remain visible as a readable code block. If any discovery details are collapsed, raw structured payloads should be the thing that moves behind developer details.
19. Ignore the idea of implementing a rule that only output-breaking conflicts should ever be surfaced. That feedback item is not adopted as a product rule.

## Round 3 Feedback And Clarifications
20. The current CTE dependency view is still not a real graph. Chips and stacked cards are not enough to understand lineage.
21. Compiler output summary is using too much vertical space and should collapse into a compact single-row summary.
22. "How this was converted" is still too textual and key-heavy. It needs a stronger mapping-style representation, not just explanation blocks.
23. Rationalization should be merged with mapping trace in a cleaner conversion-explanation view. Table mappings, route overrides, and major compiler changes should be grouped more deliberately.
24. Databricks tuning should not sit in the default reviewer path. It should either be handled in the first pass automatically where deterministic or be hidden from the main review experience.
25. Review queue still expands into too many sections and does not make the required reviewer action obvious.
26. "Reusable Decisions Waiting For Approval" still does not clearly show left-to-right what exists now, what is recommended, and what the reviewer is publishing.
27. Route confirmation still lacks obvious selected/accepted state. Button clicks do not feel stateful enough. Checkbox/chip-style selection would be clearer.
28. Blocking review decisions are still cluttered and repetitive. The user should first be educated once at the top, then shown the exact decisions needed.
29. Additional non-blocking join-related items need clearer justification. The user needs to understand whether they matter for accuracy and what happens if they are ignored.
30. "How this was converted" and rationalization can be merged into one stronger explanation area rather than two parallel weak ones.
31. The system still feels too cluttered. Non-deterministic ambiguity should be driven more by LLM-assisted recommendation and directed review, while deterministic/source-truth mappings should be resolved earlier and shown with less friction.

## Round 4 Feedback And Clarifications
32. The current CTE graph is likely not correct enough. The structural graph differs from the richer lineage understanding produced by the LLM, especially around layered flow, filter propagation, and terminal CTE relationships.
33. "How this was converted" still does not justify the space it uses. The existing explanation is too text-heavy and not informative enough for a reviewer.
34. First-pass accuracy and benchmark/coverage numbers are unclear. The UI needs to explain how a score like `57.2` or `57% converted` is derived.
35. Opening the review queue should land the user directly on the actionable review surface, not require scrolling back up to find the first required action.
36. Current route decisions still need a better representation. The user needs a clearer sense of what route is active now versus what is being asked for review.
37. Reusable decisions waiting for approval are still cluttered. The reviewer needs a simpler accept/reject list that clearly states the recommendation and the current mapped state.
38. The current review queue count is not well represented. The UI shows many review items, but the actionable queue does not make it obvious where those gaps are and how they are grouped.
39. The merged explanation/rationalization direction is still valid, but it needs a much stronger mapping-style walkthrough and less generic narrative filler.

## Interpreted Problem Areas

### 1. Discovery and Conversion Presentation
- The current dossier and conversion display are technically dense but not product-readable.
- The user sees low-level structures rather than a guided migration narrative.

### 2. Workflow Transparency
- Long-running operations are opaque.
- The system does not explain clearly which stage is active, what inputs were consumed, and what the engine is doing.

### 3. Traceability and Rationalization
- The current product exposes artifacts, but not in a form a reviewer can understand quickly.
- Mapping lineage, rewrite rationale, and output deltas need a stronger narrative presentation.
- The current split between mapping trace and rationalization is still too weak. These likely need to merge into one stronger conversion explanation surface.

### 4. Rule and Governance Semantics
- The distinction between:
  - surfaced gap
  - missing governed rule
  - rule candidate
  - published governed rule
  - local review override
  is not clear in the UI.

### 5. Review Workflow Usability
- Review controls expose internal engineering terminology.
- Some actions are not materially changing the result or are not visibly connected to output changes.
- Important governance actions are too far away in Admin Settings instead of appearing where the reviewer is already working.
- The main review flow currently loses useful context when internal artifacts are removed rather than repositioned.
- The review flow still does not make acceptance state or recommended action obvious enough for route and join-path decisions.

### 6. Validation Experience
- Testing currently exposes parser/runtime style diagnostics too directly.
- The user needs product-level failure summaries and likely causes, not raw developer errors.

### 7. Databricks Optimization Framing
- Optimization is advisory, but the current presentation risks implying the compiler produced bad SQL.
- This needs a clearer position in the flow.

### 8. Visual Representation And Space Economy
- Important reviewer surfaces still spend too much space on verbose cards.
- The UI needs more compact summary rows, actual graph/lineage views, and stronger left-to-right comparison layouts where a reviewer is choosing between alternatives.

## Product Implications
- Release 2 should focus on usability, traceability, and governance clarity rather than adding more raw engine capability first.
- The main issue is not the existence of artifacts. It is how those artifacts are explained and actioned in the UI.
- Admin Settings should not be the first place a reviewer discovers important publish/reject actions for the current file.
- Internal trace artifacts should be repositioned into advanced details instead of being removed entirely.
- Route context is core reviewer context and should be treated as first-class information on relevant review items.

## Required Outcome For Release 2
1. A reviewer should understand what happened at each step without reading internal JSON-like structures.
2. A reviewer should understand whether a rule is:
   - missing
   - candidate
   - pending governance
   - published
   - local-only
3. A reviewer should understand what a review action will do before clicking it.
4. A reviewer should be able to inspect and download the converted Databricks SQL in a usable code-focused pane.
5. Validation should surface readable product diagnostics, not raw parse/binder errors.
6. Rationalization should become a readable Markdown narrative.
7. Important current-file rule decisions can be actioned from the review queue.
8. Advanced details preserve engine traceability without dominating the primary reviewer UI.
9. Reviewer choice surfaces must feel stateful, especially for route confirmations and reusable publish/reject decisions.
10. Mapping explanation should feel like a conversion walkthrough, not separate traces and summaries.

## Notes For Implementation
- Do not respond to this feedback by adding more raw JSON flattening.
- Prefer guided summaries, code panes, timelines, markdown reports, and clearly named actions.
- If a control is not materially wired end-to-end, hide or disable it until it is trustworthy.
- Do not remove all internal review artifacts; move them behind advanced details when they are still useful for power users or debugging.
- Keep `Statement SQL` visible as reviewer-facing context.
- Do not adopt a blanket rule that only output-breaking conflicts should be surfaced. That idea is explicitly deferred.
- A fake graph is worse than a clear list. If we call something a graph, it should use an actual graph-style interaction or visual layout.
- Route selection and approval controls should visibly show selected state after click. Stateless buttons are not sufficient for this workflow.
