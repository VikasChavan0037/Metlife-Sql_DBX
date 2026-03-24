# Release 2 Definition Of Done

This document defines when a Release 2 UX item can move from `Partial` to `Implemented`.

Rule:
- No item should be marked complete only because code was added.
- Each item must satisfy reviewer-facing acceptance criteria in the browser.
- If browser behavior is still confusing, the item remains `Partial`.

## Global Definition Of Done

A Release 2 pass is only complete when all of the following are true:

1. A reviewer can upload one SQL file, run discovery, run conversion, open review, and understand the next action in under two minutes without external explanation.
2. No primary screen depends on internal engineering terms without plain-language framing.
3. No primary control appears clickable without a visible state change or visible result.
4. Reviewer-facing explanations prioritize business meaning, current state, requested action, and expected impact before low-level engine detail.
5. Advanced details remain available, but the main flow does not require opening them to understand what to do.

## Item-Level Definition Of Done

### 1. CTE Lineage
An item is done only when:
- The graph matches deterministic parsed dependencies for the reviewed SQL with no missing or invented edges.
- Any semantic overlays such as propagated filters or date windows are clearly marked as inferred, not deterministic.
- A reviewer can identify:
  - which CTEs feed the final select
  - which CTEs are independent lookup branches
  - which CTEs are aggregation or rollup stages
- Deterministic and LLM interpretations are compared during implementation, and disagreements are surfaced rather than silently merged.

### 2. Compiler Summary And Score Explanation
An item is done only when:
- The summary fits into one compact row in the main conversion view.
- The UI explains what the score means and what it does not mean.
- The UI distinguishes at least:
  - first-pass score
  - review-readiness
  - benchmark or corpus score when shown
- A reviewer can explain a value such as `57.2` without opening developer details.

### 3. Conversion Explanation
An item is done only when:
- The explanation shows the main source-to-target mappings in a readable mapping-style structure.
- The explanation groups:
  - route changes
  - key field mappings
  - major compiler rewrites
  - remaining attention points
- The surface uses space efficiently and avoids large empty cards with low information density.
- A reviewer can answer:
  - what mapped where
  - what changed structurally
  - what still needs attention

### 4. Review Queue Entry And Navigation
An item is done only when:
- Opening review lands the user on the first actionable section.
- The page starts with one short guide explaining what this stage is for.
- The reviewer does not need to scroll up or hunt for the first required action.

### 5. Current Route Representation
An item is done only when, for route-sensitive issues, the UI clearly shows:
- current active route
- recommended route
- selected route for this file
- reusable route candidate, if relevant

And:
- Selection state is visually obvious before and after click.
- The reviewer can tell whether the decision is local-only or reusable.

### 6. Reusable Decisions
An item is done only when each reusable candidate clearly shows:
- what is active for the current file now
- what reusable recommendation is being proposed
- what publish does
- what reject or keep-local does

And:
- The reviewer does not need to infer meaning from internal labels.
- The visual layout is compact enough to scan multiple decisions quickly.

### 7. Review Queue Coverage And Grouping
An item is done only when:
- The UI explains where the full review count comes from.
- Review items are grouped into meaningful buckets such as:
  - blocking decisions
  - route confirmations
  - reusable approvals
  - follow-up or non-blocking items
- The reviewer can tell which items are:
  - staged
  - already resolved
  - still requiring action

### 8. LLM And Deterministic Boundary
An item is done only when:
- Deterministic/source-truth mappings stay primary for governed rules and direct mappings.
- LLM output is used only where semantic explanation or ambiguity resolution is genuinely needed.
- Any LLM-derived explanation, recommendation, or overlay is visibly identified as inferred or recommended rather than deterministic truth.

### 9. Databricks Optimization
An item is done only when:
- Optimization does not appear in the default correctness review path.
- Optimization does not visually imply the conversion is wrong.
- Optimization remains advisory-only unless a separate optimization acceptance flow is defined later.

### 10. Validation Messaging
An item is done only when:
- The first validation view is reviewer-readable.
- Raw parser, binder, or engine errors are not the primary message.
- A reviewer can understand:
  - verdict
  - likely cause
  - impacted areas
  - next action
without opening developer details.

## How To Use This Document

- `release_2_round_4_checklist.md` tracks the concrete work items.
- `release_2_status_checklist.md` tracks whether an area is `Implemented`, `Partial`, or `Pending`.
- This document defines the gate for moving an item to `Implemented`.

If a change improves the UI but still fails the reviewer-facing acceptance criteria above, it remains `Partial`.
