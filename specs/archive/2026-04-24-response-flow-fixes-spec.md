# response_flow.py — Audit Fixes (Index)

**Status:** SPLIT
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** all issues from `2026-04-24-response-flow-audit.md`
**Replaced by:** three child specs below

---

## Why split

This index used to be one ~900-line spec covering 14 implementation steps
across three independent dependency seams. Reviewers skim the back half of
long specs; large reviews miss issues that small reviews catch. Splitting
into three sibling specs lets each go through its own DRAFT → review-loop →
APPROVED → IMPLEMENTED cycle independently.

The original single-spec content has been preserved in this file's git
history (commit prior to 2026-04-24 split). The child specs below contain
the full, current-truth versions.

---

## Children

### Spec A — State machine (`2026-04-24-response-flow-fixes-a-spec.md`)

`ResponseFlowEngine` correctness fixes in `hermes_cli/tui/response_flow.py`.
Touches `process_line`, `_dispatch_non_normal_state`, `flush()`. **16 tests.**

- A-1 re-classify the closing line after IN_INDENTED_CODE / IN_SOURCE_LIKE fall-through (HIGH)
- A-2 `flush()` resets `_state` even when `_math_lines` is empty (HIGH)
- A-3 replace `assert self._active_block is not None` with explicit recovery (HIGH)
- A-4 unknown-state fallback logs and falls through to prose (LOW)
- A-5 `flush()` pending_source_line uses the same path as mid-turn prose (MEDIUM)
- A-6 `_pending_source_line` drained inside footnote / citation match branches (MEDIUM)

**Land first.** No dependencies on B or C.

### Spec B — Reasoning / proxy parity (`2026-04-24-response-flow-fixes-b-spec.md`)

`ReasoningFlowEngine` ↔ `ResponseFlowEngine` parity through
`_DimRichLogProxy`, plus `ThemeService` walk for hot-reload. Touches
`hermes_cli/tui/response_flow.py` and `hermes_cli/tui/services/theme.py`.
**12 tests.**

- B-1 `ReasoningFlowEngine` pulls real skin vars from app (MEDIUM)
- B-2 walk reasoning engines in `ThemeService.apply_skin` (MEDIUM)
- B-3 `_DimRichLogProxy.write` documented as plain-list bypass (MEDIUM)
- B-5 docstring + setext test pinning the post-`super()` flush behaviour (LOW)
- D-2 docstring tags marking `_extract_emoji_refs` / `_mount_emoji` test-only (LOW)
- D-5 `_DimRichLogProxy.write_inline` override wraps `TextSpan` in dim italic (MEDIUM)
- D-6 `_emit_rule` uses `write_with_source`; reasoning override simplifies (LOW)

**Land second.** Depends on Spec A (avoids merge conflicts in `flush()` and
dispatcher).

### Spec C — Classifier routing (`2026-04-24-response-flow-fixes-c-spec.md`)

Route every dispatcher / handler regex call through `self._clf` so
`_LineClassifier` becomes the single source of truth. Touches
`hermes_cli/tui/response_flow.py` only. **5 tests.**

- C-1 + C-2 dispatcher consults classifier for every regex match (MEDIUM)

**Land third.** Touches every dispatcher call site that A and B edit;
land last to avoid rebase churn.

---

## Out of scope (deferred from original spec)

- **D-1** (split `_dispatch_normal_state` into per-detection helpers) —
  pure refactor; no behaviour change. Land separately if desired.
- **A-7** (feed/flush partial double-render flicker) — cosmetic; document only.
- **B-4** (comment about inherited `_math_dpi` / `_math_max_rows`) — folded
  into Spec B's B-1 commit naturally if desired; trivial.
- **B-6** (proxy `__getattr__` comment) — folded into Spec B's B-3 docstring.
- **C-3** (`is_footnote_continuation` argument) — resolved by Spec C.
- **D-3** (cosmetic local-var renames in `_handle_citation_line`) — skip.
- **D-4** (recursion-guard comment on flush) — skip; no real reentry path.
- Removal of `_extract_emoji_refs` / `_mount_emoji` and dead-code purge of
  `_LineClassifier` if option (b) is preferred over option (a) for C-1 — not
  this spec series.

---

## Workflow

For each child spec, in order A → B → C:

1. Fresh-context reviewer pass on the spec (Opus first 1–2 passes, Sonnet
   thereafter). Fix HIGH before MEDIUM before LOW. Loop until 0 issues / 10/10.
2. Update child spec header DRAFT → APPROVED.
3. Implement on a sub-branch off `feat/textual-migration`. Targeted tests
   only (`pytest tests/tui/test_response_flow_audit_<x>.py -x` + the existing
   `test_response_flow*.py` regression set).
4. Merge. Update child spec header APPROVED → IMPLEMENTED.
5. Update memory project entry.

This index file is informational only; no review loop runs against it.
