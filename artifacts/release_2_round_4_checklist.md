# Release 2 Round 4 Checklist

This checklist captures the latest UI review feedback as concrete implementation items. These are open unless explicitly marked complete later.

Completion gate:
- An item should move to done only after it satisfies the reviewer-facing acceptance criteria in [release_2_definition_of_done.md](./release_2_definition_of_done.md).

## Discovery And Lineage
- [ ] Rework the CTE lineage view so it reflects semantic flow, not only direct parsed CTE references.
- [ ] Validate the lineage view against the reviewed SQL using both deterministic dependency extraction and LLM-assisted explanation.
- [ ] Represent filter-only propagation and date-window influence more clearly where those relationships matter.

## Compiler Output And Scoring
- [ ] Compress the compiler output summary into one compact row without losing key score/status context.
- [ ] Explain first-pass score, review-readiness score, and benchmark score in reviewer language.
- [ ] Clarify how values like `57.2` are computed and what they do and do not mean.

## Conversion Explanation
- [ ] Replace the current "How this was converted" layout with a more useful mapping-style walkthrough.
- [ ] Keep the strong source-to-target mapping table and improve the surrounding explanation instead of adding more generic text.
- [ ] Merge rationalization and conversion explanation more deliberately so the reviewer sees one coherent story.
- [ ] Reduce empty space and repetitive wording in the conversion explanation surface.

## Review Queue Entry And Navigation
- [ ] Make the review queue open directly on the first actionable review section.
- [ ] Add a top-level reviewer guide that explains what this review stage is for before listing item-level decisions.
- [ ] Make the total review-item count understandable by grouping items into actionable sections.

## Current Route Representation
- [ ] Redesign current route presentation so the active route is obvious before the reviewer is asked to confirm or change it.
- [ ] Distinguish clearly between:
  - [ ] current active route
  - [ ] recommended route
  - [ ] selected route for this file
  - [ ] reusable route candidate

## Reusable Decisions
- [ ] Simplify "Reusable Decisions Waiting For Approval" into a clearer accept/reject list.
- [ ] Show, for each reusable candidate:
  - [ ] what is active for the current file now
  - [ ] what reusable recommendation is being proposed
  - [ ] what publish or reject will do
- [ ] Reduce visual clutter in reusable approval cards.

## Review Queue Clarity
- [ ] Make it obvious where the `72` review items are represented in the UI.
- [ ] Group review items into meaningful buckets such as:
  - [ ] blocking decisions
  - [ ] route confirmations
  - [ ] reusable approvals
  - [ ] follow-up / non-blocking items
- [ ] Ensure the reviewer can tell which items are already staged, already resolved, or still require action.

## LLM And Deterministic Balance
- [ ] Use LLM assistance where deterministic lineage or explanation is too weak, especially for semantic CTE flow and reviewer narration.
- [ ] Keep deterministic/source-truth mappings resolved as early as possible so the review surface focuses on real ambiguity.
