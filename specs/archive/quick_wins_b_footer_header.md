# Quick Wins B — Footer & Header Behavior

**Status:** IMPLEMENTED — commit c9d64f58a on worktree-worktree-quick-wins-b, merged into feat/textual-migration
**Date:** 2026-04-27
**Branch base:** `feat/textual-migration`
**Addresses:** convergence-plan Step 4, batch B. Audit findings H3, M4, M5, M6, M9, M11, L2, L4. (M2 dropped — conflicts with merged ER-2 contract; L3 dropped — premise false. Both moved to "Out of scope".)
**Test file:** `tests/tui/test_quick_wins_b_footer_header.py`
**Estimated tests:** 19 (3+2+3+1+2+3+2+3 — see `Test file layout`)

---

## Summary

Eight targeted fixes around footer + header behavior during streaming and after settled. Concentrated in `tool_panel/_actions.py`, `tool_panel/_footer.py`, `tool_blocks/_header.py::_render_v4`, `tool_blocks/_streaming.py::_flush_pending` and `_refresh_omission_bars`, and `body_renderers/base.py::decision_or_default` + `tool_panel/layout_resolver.py::resolve_full`. None touch the axis bus or services layer; all are surface behavior fixes against the *existing* concept v3.6 contract.

The unifying theme is **"footer/header truth-tracking"**: today the chrome doesn't always reflect the block's current state — recovery hints duplicated, footer pane visible during stream when actions are empty, OmissionBar `cap_msg` persists past settled, skeleton dismisses on first chunk arrival before the replacement content has been written to the live tail. These are local fixes; rollback is per-issue.

All file/line citations below were grep-verified against the working tree on `feat/textual-migration` HEAD on 2026-04-27. The audit doc is `docs/audit_tool_call_system_2026-04-27_round4.md`.

---

## FH-1 (H3) — Recovery hint dedup completion

### Problem

`tool_panel/_actions.py:779-855::_collect_hints`. Returns `(primary, contextual)` where each is `list[tuple[str, str]]` — `(key, label)` pairs. Existing partial dedup at line 834:

```python
if self._is_error() and "retry" not in visible_action_kinds and ("r", "retry") not in primary:
    contextual.insert(0, ("r", "retry"))
```

Three gaps:

1. **Only `"retry"` is deduped** against `primary`. No equivalent guard for `("y", "copy")` (line 808) — if a future error path adds `("y", "copy")` to contextual the dup ships.
2. **Order-fragile.** `visible_action_kinds` is a set of action `kind` strings; `primary` is a list of `(key, label)` tuples. A chip in both is gated under two different namings; mismatch is possible.
3. **No final-pass guarantee.** Concept "Block-level key contract" (`docs/concept.md` lines 615-628) says a key may serve at most one role on a block — there is no enforcement of single-emission across `primary` + `contextual`.

### Fix

Add a final dedup pass at the end of `_collect_hints` keyed on `(key, label)` tuple. Run *after* both lists are fully built but before the return:

```python
# Final-pass dedup keyed on (key, label). Primary always wins (insertion
# order preserved). Operates on contextual only — primary is single-emission
# by construction.
seen_in_primary = set(primary)  # tuples are hashable
contextual = [t for t in contextual if t not in seen_in_primary]
return primary, contextual
```

The existing line-834 retry-specific guard remains as a fast-path (it skips the `insert(0, ...)` cost when the element is already in primary); this final pass is the safety net for any future contextual addition.

### Behavior table

| Primary contains | Contextual contains | After dedup |
|------------------|---------------------|-------------|
| `("r", "retry")` | `("r", "retry")` | contextual loses retry |
| `("y", "copy")` | `("y", "copy")` | contextual loses copy |
| `("r", "retry")` | `("R", "revert")` | both kept (different key) |
| `("Enter", "follow")` | `("f", "tail")` | both kept (different key) |

### Tests (3)

- `test_recovery_hint_no_duplicate_on_err` — ERR phase fixture; primary contains `("r", "retry")`, contextual constructed to also append it (mock `visible_action_kinds = set()`); after `_collect_hints` returns, the joined chip list has `("r", "retry")` exactly once.
- `test_dedup_preserves_primary_order` — primary `[("Enter","toggle"),("r","retry"),("y","copy")]` and contextual that would re-emit two of the three; assert primary unchanged and contextual carries only the non-overlapping entries.
- `test_dedup_treats_distinct_keys_as_distinct` — primary has `("r", "retry")`; contextual emits `("R", "revert")` (different key, different label); both survive.

---

## FH-2 (M4) — Skeleton dismiss moves to first successful flush

### Problem

`tool_blocks/_streaming.py:259-261`:

```python
# SK-1: first chunk dismisses the skeleton (covers <100ms and ≥100ms paths).
if self._skeleton_widget is not None or self._skeleton_timer is not None:
    self._dismiss_skeleton()
```

Runs at the **top** of `append_line` (line 253-305). `append_line` does *not* write to the live tail — it appends to `self._pending` (line 281) for asynchronous flush. The actual write to `CopyableRichLog` happens later in `_flush_pending` (line 592-636), which runs on a `set_interval(1/60, ...)` timer registered at `on_mount` (line 180).

Net: the skeleton is removed from the DOM the instant the first chunk *arrives*, but the new content row is written **on the next 1/60 s flush tick**. There is a one-tick gap (≤16.7 ms) where the block has no content row visible — observable as a flicker / brief blank gap in the body.

Concept "Perception budgets" (`docs/concept.md` body line 470-485) documents `paint_first_chunk ≤ 120 ms` as the relevant budget; the skeleton-to-content swap should be paint-coalesced, i.e., dismissal happens after the replacement content has been written to the log.

### Fix

Move the dismissal from `append_line` to `_flush_pending`, gated on the first non-empty flush. Concretely:

1. Remove the existing dismissal block at `_streaming.py:259-261`.
2. In `_flush_pending`, immediately after the per-row write loop completes (the loop that drains `batch` into `log` runs at `_streaming.py:643-647`; insertion point is between line 647 and the omission-bar guard at line 649 — the `_refresh_omission_bars()` call itself is at line 650), add:

```python
# After the batch has been written to log (post-loop, pre-omission-refresh):
if self._skeleton_widget is not None or self._skeleton_timer is not None:
    self._dismiss_skeleton()
```

`_refresh_omission_bars` reads `self._visible_count` and `len(self._all_plain)` — it does not inspect the widget tree, so the post-dismiss order is safe.

This sequences: chunks → buffered in `_pending` → flush tick → write to log → remove skeleton. Both the new content row and the skeleton removal are issued in the same tick; Textual's compositor renders them in the same paint cycle (`Compositor.update_widgets` is called once per `_check_idle` pass).

We considered keeping the dismiss inside `append_line` and reordering. Rejected: `append_line` does not actually mutate the visible DOM — `_pending` is an instance list. There is no synchronous tail write to "reorder against."

We considered `set_timer(0, ...)` deferral. Rejected: `delay=0` enqueues a `call_later(0)` callback, which runs on a future event-loop iteration but has no documented relationship to paint ordering. The `_flush_pending`-bound dismissal is the one ordering Textual gives us for free, since both write and remove originate in the same callback.

### Tests (2)

- `test_skeleton_not_dismissed_in_append_line` — patch `_dismiss_skeleton`; call `append_line("x")`; assert `_dismiss_skeleton` was NOT called.
- `test_skeleton_dismissed_after_first_flush_write` — set up a `StreamingToolBlock` stub with a mounted `_skeleton_widget`, populate `_pending`, stub `_cached_body_log` so the flush write succeeds; call `_flush_pending`; assert (a) `_pending` was drained to log, (b) `_dismiss_skeleton` was called, (c) `mock.call_args_list` ordering verifies write-then-dismiss.

---

## FH-3 (M5) — Footer pane hidden during streaming

### Problem

`tool_panel/_footer.py:408-419::_refresh_visibility`:

```python
def _refresh_visibility(self) -> None:
    from hermes_cli.tui.tool_panel.density import DensityTier
    if self._density == DensityTier.TRACE:
        ...
        self.styles.display = "block" if self._has_footer_content() else "none"
        return
    if self._density == DensityTier.COMPACT:
        self.styles.display = "none"
        return
    self.styles.display = "block" if self._has_footer_content() else "none"
```

The live footer-visibility writers in production are: `_core.py:410` (after every `_apply_layout`, `display = decision.footer_visible`), `_footer.py:_refresh_visibility` (called from `set_density` line 406 and from `_completion.py:459`), and `_completion.py:421-422` (at completion time, sets display from `_has_footer_content()`). None gate on streaming phase.

Independently, `_render_footer` (line 461) zeros `actions_to_render` when the parent block reads as streaming. The streaming detection that file already uses is at line 461-463:

```python
_block = getattr(getattr(self, "parent", None), "_block", None)
_is_streaming = _block is not None and getattr(_block, "_completed", True) is False
```

(`_completed: bool = False` is the streaming-tracking field on `StreamingToolBlock` — see `_streaming.py:148`.)

Net: across all three writers, the footer pane's `display` value reflects density / content state but never streaming state. At DEFAULT and TRACE during streaming the pane stays mounted (`display = "block"`) but with an empty `_action_row` (because `_render_footer` zeros actions during streaming). Result: a blank footer row eats vertical space during streaming and signals "actions exist" when none are bound.

(COMPACT is already correct — force-hidden via `_footer.py:416-417`. The bug only manifests at DEFAULT and TRACE.)

Concept "Multi-block rhythm" (`docs/concept.md` lines 84-92) specifies: during STREAMING a block earns only its header row; affordance footer chrome belongs to settled blocks.

### Fix

Drive the streaming gate through the **resolver** so the load-bearing write at `_core.py:410` carries the right value. Four coordinated edits:

**1. Add `is_streaming: bool = False` to `LayoutInputs`** (`tool_panel/layout_resolver.py`, alongside `has_footer_content` at line 168).

**2. In `resolve_full` (`layout_resolver.py:242-255`), force-hide the footer when streaming:**

```python
def resolve_full(self, inputs: LayoutInputs) -> LayoutDecision:
    tier, reason = self._compute_tier(inputs)
    if inputs.is_streaming:
        footer_visible = False
    else:
        # FH-5 owns this branch (drop COMPACT exclusion; has_footer_content alone).
        footer_visible = (
            not inputs.user_collapsed
            and inputs.has_footer_content
        )
    return LayoutDecision(...)
```

FH-3 owns the `if inputs.is_streaming: footer_visible = False` branch; FH-5 owns the else branch. Both edits land in the same `resolve_full` rewrite but each FH covers one logical change.

**3. Add a parallel guard in `_footer.py::_refresh_visibility`.** `_refresh_visibility` is invoked from `set_density` (line 406) — which can fire mid-stream if a sibling-driven tier change runs. Without this guard, `set_density` would overwrite the resolver's just-written `display = "none"` back to `"block"` based on density+content alone. The post-completion call from `_completion.py:459` is unaffected (`_completed=True` at that point):

```python
def _refresh_visibility(self) -> None:
    from hermes_cli.tui.tool_panel.density import DensityTier
    # Streaming gate (parallel to resolver): mirror traversal at line 461-463.
    _block = getattr(getattr(self, "parent", None), "_block", None)
    if _block is not None and getattr(_block, "_completed", True) is False:
        self.styles.display = "none"
        return
    if self._density == DensityTier.TRACE:
        ...   # unchanged
```

**4. Wire `is_streaming` into all 5 `DensityInputs(...)` constructions** (`_completion.py:359`, `_actions.py:148`, `_actions.py:196`, `_actions.py:245`, `_actions.py:283`):

```python
inputs = DensityInputs(
    ...,
    is_streaming=(phase in (ToolCallState.STARTED, ToolCallState.STREAMING)),
)
```

`COMPLETING` is **not** included: per concept §perception-budgets the KIND classifier runs at COMPLETING, after which `set_result_summary` materializes footer content. Including COMPLETING here would hide the footer during the broker's transition window even after `_completed = True`, producing a flicker on the DONE→settled transition. The block-side guard (`_block._completed is False`) and the resolver-side guard must agree on which states count as streaming; the answer is the live-streaming pair only.

**Both panel call sites covered.** `FooterPane` is instantiated in two places (verified by grep):
- `tool_panel/_core.py:261` — `ToolPanel`. `self.parent` is `ToolPanel`; `_block` is set in `ToolPanel.__init__` at `_core.py:216`.
- `tool_panel/_child.py:40` — `ChildPanel`. `_block` is inherited from `ToolPanel.__init__` (no direct set in `_child.py`).

The traversal works regardless of caller because both panel classes share the `_block` attribute via inheritance.

**`parent` is None during compose.** Textual sets `parent` after mount. `_refresh_visibility` is invoked from `update_summary_v4 → _refresh_visibility` and `_render_footer` paths; both run after mount per existing tests. The `getattr(getattr(self, "parent", None), ...)` chain returns None safely if called pre-mount.

**Multi-block rhythm interaction.** Concept lines 84-92 state each block's bottom margin is owned by the block frame, not the footer pane. Hiding the footer during streaming therefore does *not* collapse inter-block spacing. Verify by manual smoke at three concurrent streaming blocks at DEFAULT tier: spacing between blocks unchanged.

### Tests (3)

- `test_resolver_footer_hidden_during_streaming` — `LayoutInputs(is_streaming=True, has_footer_content=True, user_collapsed=False, ...)`; `ToolBlockLayoutResolver().resolve_full(inputs).footer_visible == False`.
- `test_footer_refresh_visibility_streaming_gate` — `FooterPane` with `_density=DEFAULT`, `parent` stub holding `_block` with `_completed=False`; `_refresh_visibility()` sets `styles.display = "none"`.
- `test_footer_resolver_visible_on_done_with_content` — `LayoutInputs(is_streaming=False, has_footer_content=True, user_collapsed=False, ...)`; `decision.footer_visible == True`.

---

## FH-4 (M6) — `StreamingCodeRenderer.truncation_bias` documents intent

### Problem

`body_renderers/streaming.py:168` declares `truncation_bias = "head"` on `StreamingCodeRenderer`. Phase-C `body_renderers/code.py:44` also declares `"head"`.

`_apply_clamp` is defined at `body_renderers/base.py:112` and invoked only from `body_renderers/base.py:170` inside `BodyRenderer.build_widget`. Phase-C renderers reach this path; the streaming renderer does not (it produces lines via `render_stream_line`, not `build_widget`). Net: today the bias declaration on `StreamingCodeRenderer` is dead code — neither used nor wrong, just present. This is a regression-prevention fix: a future audit that introduces clamping during streaming would silently inherit `"head"` and drop the live edge.

### Fix

Change `StreamingCodeRenderer.truncation_bias` to `"tail"`. Add a comment:

```python
# Streaming live tail is the recognition signal during STREAMING; bias differs
# from Phase-C CodeRenderer ("head"). Latent today (_apply_clamp at base.py:170
# is not reached during streaming), but defensive against future clamp paths.
truncation_bias = "tail"
```

Defensive, not bug-fixing. The corresponding test is a regression guard, not a behavior verifier.

### Tests (1)

- `test_streaming_code_renderer_tail_bias` — `StreamingCodeRenderer.truncation_bias == "tail"`.

---

## FH-5 (M9) — Footer at COMPACT honors `has_footer_content`

### Problem

Two parallel write sites both exclude COMPACT footers regardless of content:

1. `body_renderers/base.py:74::decision_or_default` — `footer_visible=(density != _DT.COMPACT)`.
2. `tool_panel/layout_resolver.py:244-248::ToolBlockLayoutResolver.resolve_full`:

   ```python
   footer_visible = (
       tier != DensityTier.COMPACT
       and not inputs.user_collapsed
       and inputs.has_footer_content
   )
   ```

In production, `_apply_layout` (`tool_panel/_core.py`) flows through `resolver.resolve_full` whose decision is consumed at `_core.py:410` (`self._footer_pane.display = decision.footer_visible`). The `decision_or_default` synthesis in `body_renderers/base.py` is the renderer-side fallback for when a renderer is exercised without a panel context (tests, `pick_renderer` direct calls).

Both sites force COMPACT to hide the footer even when the renderer has a meaningful footer chip (low-confidence caption, summary line). Concept "Per-tier behavior contract" (`docs/concept.md` lines 353-427) — at COMPACT the footer is "summary-only / collapsed-by-default"; that is *not* the same as "always hidden" when content exists.

### Fix

Drop the COMPACT exclusion in the resolver; `has_footer_content` becomes the sole content-side gate, paired with the user-collapse check:

```python
# layout_resolver.py:244-248 — final form
footer_visible = (
    not inputs.user_collapsed
    and inputs.has_footer_content
)
```

User-collapse still hides regardless of content (preserves the user's explicit intent). At COMPACT with no content, `has_footer_content=False` → footer hidden, identical to today's behavior. At COMPACT with content, the new resolver returns True (the targeted behavior change).

```python
# body_renderers/base.py:61-78 — extend signature
def decision_or_default(
    self,
    *,
    phase: "ToolCallState",
    density: "DensityTier",
    width: int,
    has_footer_content: bool = False,
) -> "LayoutDecision":
    ...
    return LayoutDecision(
        ...,
        footer_visible=has_footer_content,  # mirrors resolver semantics
    )
```

**Consumer chain (production path).** No renderer currently calls `decision_or_default` — it is the synthesis fallback when `self._decision is None`. The real production path is: ToolPanel → resolver → `LayoutDecision.footer_visible` → `_core.py:410` → `_footer_pane.display`. Therefore the load-bearing edits are (a) the resolver gating logic AND (b) wiring `has_footer_content` into all `DensityInputs(...)` construction sites — without (b), the field defaults to `False` and the resolver never sees content state.

**Wiring `has_footer_content` into all 5 `DensityInputs(...)` sites.** The 5 constructions (`_completion.py:338`, `_actions.py:148`, `_actions.py:196`, `_actions.py:245`, `_actions.py:283`) each receive a panel `self`. Add:

```python
inputs = DensityInputs(
    ...,
    has_footer_content=self._has_footer_content(),  # type: ignore[attr-defined]
)
```

`_has_footer_content` is a method on `_ToolPanelCompletionMixin` (`_completion.py:25`) and `FooterPane` (`_footer.py:421`). The panel-level method delegates to the footer pane's; both return `bool(rs.chips or rs.actions or rs.artifacts or exit_code != 0)` (verified at `_footer.py:425-428`). Calling from any of the 5 sites is safe because all 5 are inside panel-mixin methods where `self._has_footer_content` resolves.

The `decision_or_default` signature extension (in `body_renderers/base.py`) is for symmetry and future use (renderer-direct tests). The kwarg defaults to False so non-test callers are unaffected.

### Tests (2)

- `test_compact_footer_visible_when_has_content` — `LayoutInputs(density=COMPACT, has_footer_content=True, user_collapsed=False, ...)` through `ToolBlockLayoutResolver().resolve_full(...)` → `decision.footer_visible == True`.
- `test_compact_footer_hidden_when_empty` — same but `has_footer_content=False` → `footer_visible == False` (existing default preserved).

---

## FH-6 (M11) — `accepts(COMPACT)` returns True for diff/table/search

### Problem

`body_renderers/diff.py:342-346::DiffRenderer.accepts()`, `body_renderers/table.py:87-91::TableRenderer.accepts()`, `body_renderers/search.py:431-435::SearchRenderer.accepts()` each return `False` when `density == COMPACT`. No technical blocker — each renderer has a one-line summary surface. The `False` forces the resolver to step *up* to DEFAULT, wasting real estate.

### Fix

Each `accepts()` returns `True` at COMPACT. Each renderer's existing `summary_line` or equivalent provides the COMPACT body content:

- `DiffRenderer`: file + add/del summary derived from `_count_changed_files` (`diff.py`) and stat sums.
- `TableRenderer`: `f"{n_rows} rows × {n_cols} cols"` from `_row_count` / `_col_count`.
- `SearchRenderer`: hit count + top hit derivation.

If a future renderer subclass without a useful one-line summary inherits this, it overrides `accepts()` to keep `False`; the default behavior change applies to the three named here.

### Tests (3)

- `test_diff_accepts_compact` — `DiffRenderer.accepts(phase=DONE, density=COMPACT)` returns True.
- `test_table_accepts_compact` — same for `TableRenderer`.
- `test_search_accepts_compact` — same for `SearchRenderer`.

---

## FH-7 (L2) — Header label width arithmetic uses fresh tail

### Problem

`tool_blocks/_header.py:503-504`:

```python
tail_w = tail.cell_len
available = max(MIN_LABEL_CELLS, term_w - FIXED_PREFIX_W - tail_w - 2) if term_w > 0 else 50
```

`tail_w` is computed once after the tail-segment join loop (lines 495-502). There is no mid-render append today between line 504 and label truncation — the only late tail mutation is the ER cell branch at lines 483-490, which fully *replaces* `tail_segments` rather than appending after `tail_w` is set. The existing label code at `_header.py:505-515` already uses a local `label_text` (not `self._label`) for truncation, so the "don't mutate instance state" half of this fix is already correct.

**This is regression-prevention only — no current bug.** It will manifest if any future edit adds a post-`tail_w` tail segment. The fix below is one cell-width re-read; cheap insurance against drift.

### Fix

Read `tail_w` again immediately before label-truncation. The existing `self._label` is already read-only in this path; the change is a single re-read of `tail.cell_len`:

```python
# Replace lines 503-504. Insert immediately before line 505 (the label-construction
# code). The variable name `available` is reused so the existing label-truncation
# code at lines 505-515 reads the fresh value without further changes.
final_tail_w = tail.cell_len  # re-read in case a future tail mutation lands post-loop
available = max(MIN_LABEL_CELLS, term_w - FIXED_PREFIX_W - final_tail_w - 2) if term_w > 0 else 50
```

Cost: one extra `cell_len` read per render. Cheap.

### Tests (2)

- `test_label_truncated_after_tail_grows_post_build` — synthetic stub of `_render_v4` test path: build `tail_segments`, mutate `tail` post-loop to grow it, then run the label-truncation step; assert label rendered against the grown `tail`'s cell-width.
- `test_label_no_truncation_when_tail_stable` — tail width unchanged across the inner re-read; assert `self._label` is not modified between calls.

---

## FH-8 (L4) — OmissionBar bottom hides post-settled even with cap_msg

### Problem

`tool_blocks/_streaming.py:717-764::_refresh_omission_bars`. Lines 723-738 build `cap_msg` from `_history_capped` / `total > visible_cap` / `_truncated_line_count > 0`. Line 754 uses it:

```python
show_bottom = (visible_end < total) or bool(cap_msg)
```

If `cap_msg` is non-empty (history-cap warning), `show_bottom` stays True indefinitely. After the parent block enters `settled` state (600 ms post-DONE per concept §settled-state at `docs/concept.md` lines 195-197), this transient warning still occupies a row on stable scrollback. Concept line 195 specifies settled blocks "suppress all motion-channel signal *except* focus changes and ERR transitions" — the cap warning is a motion-channel signal that should drop.

### Fix

Two coordinated edits in `_streaming.py`:

**1. Gate `cap_msg` on `_settled` inside `_refresh_omission_bars`.** After the existing cap_msg construction (lines 723-738), add:

```python
# FS-3 settled-state suppression (concept "PHASE owns liveness" line 192):
# transient cap warnings drop after the 600 ms quiesce window.
if self._settled:
    cap_msg = None
```

This makes the post-settled state observable in BOTH the `show_bottom` boolean (line 754) AND the cap_label visibility set inside `OmissionBar.set_counts` (`_shared.py:684-690`) — the OmissionBar receives `cap_msg=None` and clears its `--visible` class accordingly.

**2. Re-fire `_refresh_omission_bars` from the settled timer.** `_on_settled_timer` (FS-3, `_streaming.py:_on_settled_timer`, added in commit `64086b808`) currently only sets `_settled = True` and clears the timer handle. Without a re-fire, the cap label persists until the *next* reflow. Extend:

```python
def _on_settled_timer(self) -> None:
    self._settled = True
    self._settled_timer = None
    # FH-8: re-evaluate omission bars now that _settled flipped, so any
    # in-flight cap warning is suppressed at the 600 ms boundary.
    if (
        self._omission_bar_top_mounted
        or self._omission_bar_bottom_mounted
    ):
        self._refresh_omission_bars()
```

`_refresh_omission_bars` is idempotent (it only updates display + `set_counts`), so re-firing is safe even when no other state has changed.

### Tests (3)

- `test_cap_msg_cleared_on_settled` — `StreamingToolBlock` stub with `_history_capped=True`, `_settled=True`, mock omission bars; call `_refresh_omission_bars`; assert `set_counts` called on bottom bar with `cap_msg=None`.
- `test_cap_msg_present_when_unsettled` — same but `_settled=False`; assert `set_counts` called with `cap_msg` non-None.
- `test_settled_timer_refreshes_omission_bars` — patch `_refresh_omission_bars`; arm the timer (via `_arm_settled_timer`) and synchronously fire `_on_settled_timer`; assert `_refresh_omission_bars` was called and `_settled is True`.

---

## Implementation order

1. **FH-1, FH-7** — `_actions.py` hint dedup + `_header.py` width re-read; both isolated, low-risk.
2. **FH-5, FH-6** — `accepts()` + resolver `footer_visible` gating change resolver-renderer interaction; land together so COMPACT behavior shifts coherently.
3. **FH-3** — footer streaming gate; verify multi-block rhythm by manual smoke.
4. **FH-2** — skeleton dismiss to first-flush; isolated.
5. **FH-4** — bias change; meta-test only.
6. **FH-8** — settled-cap gate + timer re-fire; depends on FS-3 (already merged in commit `64086b808`).

---

## Test file layout

```python
# tests/tui/test_quick_wins_b_footer_header.py

class TestFH1RecoveryHintDedup: ...        # 3
class TestFH2SkeletonDismissOrder: ...     # 2
class TestFH3FooterStreamingGate: ...      # 3
class TestFH4StreamingCodeBias: ...        # 1
class TestFH5CompactFooterContent: ...     # 2
class TestFH6AcceptsCompact: ...           # 3
class TestFH7LabelWidthFresh: ...          # 2
class TestFH8OmissionBarSettled: ...       # 3
# Total: 19 tests
```

3+2+3+1+2+3+2+3 = **19**.

Tests use `_FakeInput` / `SimpleNamespace` / minimal `App(App)` fixtures. None require widget mount via `pilot` — all are unit-level. Target run-time: <2 seconds total.

---

## Out of scope

- **ERR header `_remediation_hint`** (earlier draft FH-2). DROPPED. The `_remediation_hint` attribute exists on `ToolHeader.__init__` (line 133) but has no production writer; `tests/tui/test_error_recoverability.py::test_er2_07_no_remediation_hint_written_to_header` actively asserts the ER-2 contract removed remediation from the header. Re-introducing it would conflict with that decision. Recovery hints surface in the footer recovery action chips (concept "Error recovery contract" lines 865-876).
- **Artifact overflow button cache** (earlier draft FH-9). DROPPED. `tool_panel/_footer.py:506-509` already removes all `--artifact-overflow` buttons at the start of every `_rebuild_artifact_buttons` call. No orphan accumulation; bug premise was false.
- **New axes / new chips** beyond what the existing concept defines.
- **Recovery hint expansion** (new categories, new actions). QW-C handles taxonomy growth (L12).
- **Stall reduced-motion fallback** (`◌`). QW-C.
- **`summary_line` signature extension.** QW-A (VP-10).
- **`_TIER_CLASS` default key fix.** QW-A (VP-4).

---

## Acceptance

This spec is IMPLEMENTED when:

1. `tests/tui/test_quick_wins_b_footer_header.py` exists with 19 tests passing.
2. IL gates + AB sweep + QW-A tests remain green (run `pytest tests/tui/test_invariants.py tests/tui/test_axis_bus_sweep.py` plus QW-A files when QW-A merges).
3. Audit findings in `docs/audit_tool_call_system_2026-04-27_round4.md` — H3, M4, M5, M6, M9, M11, L2, L4 — closed; the test classes above are the regression tests. M2 and L3 entries marked "dropped in QW-B per scope review" with a one-line rationale in the audit.
4. Spec header → `Status: IMPLEMENTED` with merge commit reference.
5. Memory entry under "Quick Wins B — Footer & Header" with file pointer + commit + per-FH test count.
6. tui-development skill changelog: footer-streaming-gate, skeleton dismiss-after-first-flush, label width re-read, OmissionBar settled gating + timer re-fire, resolver `footer_visible` gating change, `decision_or_default` `has_footer_content` kwarg.
