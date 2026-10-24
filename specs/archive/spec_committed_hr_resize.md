# streaming-md — Committed-HR Resize Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-19
**Branch base:** `feat/textual-migration`
**Addresses:** Follow-up to MDR-1/2/3 (`spec_md_block_resize.md` § Out of scope). Already-committed horizontal rules in the response prose log do not re-derive on terminal resize, so a HR committed at narrow width stays narrow after the user resizes wider (and vice-versa). MDR narrowed the visible window to the in-progress line + a single just-committed HR, but historic HRs in the same response remain at write-time width until the next session clear.
**Test file:** `tests/tui/test_committed_hr_resize.py`
**Estimated tests:** 12

---

## Summary

`ResponseFlowEngine._emit_rule` commits a HR as a `Text("─" * w, style="dim")`
sized via `_make_rule(self._prose_log)` at write time. On resize,
`InlineProseLog.on_resize` deliberately does not call `super().on_resize`
(FM-5, `widgets/prose.py:357-366`), so reflow never re-derives the rule.

This spec adds an explicit `_hr_logical_indices: set[int]` populated at the
standalone-HR commit site, and a resize hook on `InlineProseLog`
(full method span `prose.py:357-394`) that asks the owning engine to
re-emit each tracked HR at the new prose-log width. Combined heading+rule
entries (the `_pending_heading is not None` branch at
`response_flow.py:2623-2639`) are explicitly excluded; their Text bundles
heading and rule into one Strip, and rule-portion-only rewrite of a combined
Text is out of scope.

The fix does not lift FM-5: it does not call `super().on_resize` and does
not invoke `_do_reflow`. It uses the existing `_apply_write_to_log` clear+replay
path (`response_flow.py:1276-1282`) — already the no-inline rewrite primitive
— factored into a private `_replay_log_no_inline` helper to keep I-1
single-chokepoint discipline. Lines that mix inline images
(`_inline_lines` non-empty) skip the rewrite to avoid `_rewrite_text_at`'s
known append-not-rewrite behaviour (`feedback_rewrite_text_at_appends.md`).

---

## H-CHR-1 — Committed standalone HRs do not re-derive on resize

### Problem

`ResponseFlowEngine._emit_rule` (`response_flow.py:2603-2642`):

```python
def _emit_rule(self) -> None:
    self._sync_prose_log()
    if self._pending_heading is not None:
        ...
    rule = _make_rule(self._prose_log)        # width captured here
    if self._pending_heading is not None:
        combined = rt.copy()
        combined.append("\n")
        combined.append_text(rule)
        self._commit_to_log(combined, plain + "\n---")
        ...
    else:
        self._dup_trace("hr", "---")
        self._commit_to_log(rule, "---")       # standalone HR commit
```

`_make_rule` calls `_resolve_log_width(log_widget)` and returns
`Text("─" * w, style="dim")`. After the commit, `_log_texts[i]` is that
fixed-width Text. `InlineProseLog.on_resize` at `prose.py:357-394` recomputes
inline-paint plans for image lines and rebuilds `_visual_row_offsets`, but
does **not** touch plain-text Strips — they keep their write-time dash count.

User-visible symptom: a HR committed in a 100-wide terminal stays 100 dashes
wide after resize to 192. The rule is short of the right edge (visible gap),
or wraps onto a second row when the resize narrows.

### Fix

**1. Track committed HR indices on the engine.**

In `ResponseFlowEngine._init_fields` (`response_flow.py:798-...`,
adjacent to `self._log_texts: list["Text"] = []` /
`self._log_plains: list[str] = []` at lines 851-852). `_init_fields` is
called from `__init__` (line 906) and from
`ReasoningFlowEngine.__init__` (line 2726). Add adjacent:

```python
self._hr_logical_indices: set[int] = set()
```

In `_emit_rule`, **only in the standalone branch** (the `else` at
`response_flow.py:2640-2642`), capture the index immediately after the commit:

```python
else:
    self._dup_trace("hr", "---")
    self._commit_to_log(rule, "---")
    # CHR-1: track this entry for resize-time width re-derivation.
    # Standalone HRs only; combined heading+rule is out of scope (the
    # entry's Text bundles heading text and rule into one Strip).
    if self._log_plains and self._log_plains[-1] == "---":
        self._hr_logical_indices.add(len(self._log_plains) - 1)
```

The `_log_plains[-1] == "---"` guard handles the edge case where
`_commit_to_log` (via `commit_paragraph` → dedup ring) drops the write —
`_log_plains` does not advance, so no index is added.

**2. Drop stale indices on log reset.**

There are exactly **two** sites that clear `_log_texts` / `_log_plains` in
`hermes_cli/tui/response_flow.py`:

- `response_flow.py:899-900` (within the engine's session/turn reset
  helper). Add immediately after `self._log_plains.clear()`:
  ```python
  self._hr_logical_indices.clear()
  ```
- `response_flow.py:1127-1128` (`_reset_log_state` — R-B1 parallel-tracking
  reset, called from `_sync_prose_log` when the prose log identity changes).
  Add immediately after `self._log_plains.clear()`:
  ```python
  self._hr_logical_indices.clear()
  ```

There are no other in-tree paths that mutate `_log_texts` / `_log_plains`
back to empty (verified by `grep -n "_log_texts\.clear\|_log_plains\.clear\|_log_texts = \[\]\|_log_plains = \[\]" hermes_cli/tui/response_flow.py`). The grep does not cover
`del self._log_texts[:]` / slice-rebinds (`self._log_texts[:] = []`); no
such site exists in HEAD today (verified manually). If a future refactor
introduces a slice-clear it must also clear `_hr_logical_indices` — flag
as a follow-up if seen.

**2b. Drop stale indices when `_apply_write_to_log` rewrites a tracked entry
to a non-HR plain.**

`_apply_write_to_log` (`response_flow.py:1215-1297`) overwrites
`_log_texts[logical_index]` / `_log_plains[logical_index]` for late-arriving
NEP/emoji updates. If `logical_index` collides with a tracked HR index (rare
but possible if a late callback's `committed_idx` lands on a HR row), the
entry is no longer `"---"`. Inside `_apply_write_to_log`, immediately after
the assignment at line 1245 (`self._log_plains[logical_index] = new_plain`),
add:

```python
if new_plain != "---":
    self._hr_logical_indices.discard(logical_index)
```

This is a one-line safety; cheap and idempotent.

**3. Factor a no-inline replay helper and add the resize handler.**

I-1 (streaming-concept.md) mandates a single write chokepoint. The existing
no-inline clear+replay pattern lives inline inside `_apply_write_to_log`
(`response_flow.py:1276-1282` and `:1293-1295`). Factor it out into a
private helper and call it from both the existing site and the new resize
handler:

```python
def _replay_log_no_inline(self) -> None:
    """Clear+replay every committed entry through write_with_source.

    PRECONDITION: caller has verified _prose_log._inline_lines is empty.
    Used by _apply_write_to_log (tail and full-rewrite branches) and by
    reflow_hrs_for_width. Centralises the chokepoint for I-1 audit.
    """
    self._prose_log.clear()
    for t, p in zip(self._log_texts, self._log_plains):
        self._prose_log.write_with_source(t, p)
```

Update `_apply_write_to_log` (`response_flow.py:1276-1282` and `:1293-1295`)
to call `self._replay_log_no_inline()` in place of the two inlined clear+for-
loop blocks. No behaviour change; one chokepoint.

New method on `ResponseFlowEngine`:

```python
def reflow_hrs_for_width(self, new_width: int) -> None:
    """Re-derive every tracked HR at *new_width* and replay the log.

    No-op when there are no tracked HRs, when new_width <= 0, or when the
    prose log has any inline-image line (`_inline_lines` non-empty) — see
    feedback_rewrite_text_at_appends.md for why inline-image lines cannot
    use the clear+replay path.

    FM-5 respected: does NOT call _do_reflow; uses the same clear + replay
    pattern that _apply_write_to_log already uses for the no-inline case
    (now routed through _replay_log_no_inline — I-1 single chokepoint).
    """
    if not self._hr_logical_indices or new_width <= 0:
        return
    # _inline_lines is a dict. None or empty {} → falsy → fall through to
    # the rewrite. A non-empty dict → truthy → early-return (we cannot
    # safely clear+replay when inline-image lines exist; see
    # feedback_rewrite_text_at_appends.md).
    if getattr(self._prose_log, "_inline_lines", None):
        return  # non-empty inline-image map: cannot safely replay
    # H-4 fix: filter stale indices. _apply_write_to_log may have rewritten
    # a tracked index to a non-HR plain (covered by step 2b discard, but
    # belt-and-braces); array shrinkage between resize ticks also possible.
    live_indices = {
        i for i in self._hr_logical_indices
        if i < len(self._log_plains) and self._log_plains[i] == "---"
    }
    # Sync the tracking set to reality.
    self._hr_logical_indices = live_indices
    if not live_indices:
        return
    # Re-derive the rule via the same chokepoint that `_emit_rule` uses, so
    # the `app.size.width - 6` cap at `_make_rule` lines 408-411 is honoured.
    # Bypassing the cap (calling `_make_rule_cached(new_width)` directly)
    # would produce a rule 6 cells wider than a freshly-written rule at the
    # same terminal width, drifting from write-path identity.
    rule = _make_rule(self._prose_log)
    target_w = getattr(rule, "cell_len", None)
    if target_w is None:
        target_w = len(getattr(rule, "plain", str(rule)))
    # Width-change short-circuit: compare against the dash count of the first
    # live HR. Cached Text identities AND the app.size cap are both honoured
    # by comparing post-cap widths.
    sample_idx = next(iter(live_indices))
    sample_text = self._log_texts[sample_idx]
    current_w = getattr(sample_text, "cell_len", None)
    if current_w is None:
        current_w = len(getattr(sample_text, "plain", str(sample_text)))
    if current_w == target_w:
        return
    for idx in live_indices:
        self._log_texts[idx] = rule
        # _log_plains[idx] stays "---" (no change)
    self._replay_log_no_inline()
    self._assert_log_invariant("reflow_hrs_for_width")
```

Implementation notes:

- `Text.cell_len` is the property exposed by Rich `Text` (verified at
  `Text.cell_len` in `rich/text.py`). The `getattr(..., None)` fallback
  handles `SimpleNamespace` test stubs that expose only `.plain`.
- `_make_rule` (not `_make_rule_cached`) is the chokepoint — same call
  shape `_emit_rule` uses at `response_flow.py:2622`. Calling
  `_make_rule(self._prose_log)` re-runs `_resolve_log_width` and the
  `app.size.width - 6` cap, so the resize-time HR width matches what a
  fresh write at the same terminal width would produce. `_make_rule`
  delegates to `_make_rule_cached` internally (`@lru_cache(maxsize=4)`,
  defined at `response_flow.py:385`); cache eviction on rapid drag-resize
  is a recomputation, not correctness loss.

**4. Set engine backref on `InlineProseLog`.**

`_response_engine` is set on **`MessagePanel`**
(`widgets/message_panel.py:325, 385`), NOT on `InlineProseLog`. The log has
no backref today. This spec must add one.

**Subclass scope.** `ReasoningFlowEngine` (`response_flow.py:2715-2795`)
overrides `_sync_prose_log` to a no-op (line 2773-2775) and stores its
prose log via `_DimRichLogProxy` over `panel._reasoning_log` (line 2728-
2730). Reasoning-panel HRs are **out of scope for this spec** — see Out
of scope section. The backref-wiring code in step 4 lives only on
`ResponseFlowEngine._sync_prose_log` (called only on the
non-`ReasoningFlowEngine` path) and `teardown` (step 4b, both subclasses).

In `ResponseFlowEngine._sync_prose_log` (`response_flow.py:1419-1442`),
extend the `_is_new_log` branch at lines 1438-1442. The current code:

```python
_is_new_log = new_log is not self._tracked_prose_log
self._tracked_prose_log = new_log
self._prose_log = new_log
if _is_new_log and hasattr(new_log, "set_streaming"):
    new_log.set_streaming(True)
```

becomes:

```python
_is_new_log = new_log is not self._tracked_prose_log
# CHR-1: clear backref on the previous log (if any) before pointing it elsewhere.
if _is_new_log and self._tracked_prose_log is not None:
    if getattr(self._tracked_prose_log, "_response_engine", None) is self:
        self._tracked_prose_log._response_engine = None
self._tracked_prose_log = new_log
self._prose_log = new_log
if _is_new_log:
    # CHR-1: arm backref so InlineProseLog.on_resize can call back into the engine.
    new_log._response_engine = self
    if hasattr(new_log, "set_streaming"):
        new_log.set_streaming(True)
```

(`InlineProseLog` is a plain Python object; bare attribute assignment is
fine. No Reactive registration needed. **Name disjoint:** `MessagePanel`
also has a `_response_engine` attribute (`widgets/message_panel.py:325`),
but every existing consumer reads it from `MessagePanel` instances
(`services/io.py:145,186`, `services/theme.py:271`,
`widgets/output_panel.py:482,525,542`, `widgets/renderers.py:636`,
`app.py:1779`). No call site reads `_response_engine` from a prose-log
instance. The two uses share a name but never cross-wire.)

**4b. Clear backref on engine teardown.**

`ResponseFlowEngine.teardown` (`response_flow.py:881-903`) sets
`self._tracked_prose_log = None` at line 893 but does not clear the log's
`_response_engine`. Without this, the log holds a strong ref to a dead
engine until the next `_sync_prose_log` (which can't even find the prior
log because `_tracked_prose_log` is None — the clear branch in step 4
won't fire). Fix: add immediately before line 893
(`self._tracked_prose_log = None`):

```python
# CHR-1: drop log → engine backref before forgetting the log identity.
prev_log = self._tracked_prose_log
if prev_log is not None and getattr(prev_log, "_response_engine", None) is self:
    prev_log._response_engine = None
```

**5. Wire resize on `InlineProseLog`.**

In `InlineProseLog.on_resize` (`prose.py:357-394`), at the end of the
`width_changed` branch and before the final `self.refresh()`.

**Order note (pass 2 H-2):** the resize hook runs **after** the existing
inline paint-plan rebuild + `_rebuild_visual_row_offsets` +
`virtual_size` sync at `prose.py:381-393`. When `_inline_lines` is empty
(the only branch where reflow actually runs), the line-381 loop is a
no-op, but `_rebuild_visual_row_offsets()` and the `virtual_size` write
still execute and are then redone by `_prose_log.clear()` →
`write_with_source` replay inside `reflow_hrs_for_width`. Accepted
redundancy — one prefix-sum rebuild per resize tick — in exchange for
keeping the existing resize block untouched. Do not move the hook
earlier; the existing block is needed for the inline-image (non-empty
`_inline_lines`) branch which the hook itself skips.

```python
if width_changed:
    # CHR-1: notify owning engine to re-derive committed HRs at the new width.
    engine = getattr(self, "_response_engine", None)
    if engine is not None:
        engine.reflow_hrs_for_width(new_width)
```

No try/except: if the engine's `reflow_hrs_for_width` raises, that is a
real bug and should crash loudly (per CLAUDE.md "fail loud" rule). The
`hasattr` guard from pass 1 is dropped — `reflow_hrs_for_width` is now a
hard contract on `ResponseFlowEngine`. Tests must pin this.

If `_response_engine` is unset (orphan log: no engine has attached yet, or
the log lives outside the MessagePanel chain), the hook is a no-op via the
`is not None` guard.

### Behavior table

| Resize | `_hr_logical_indices` | `_inline_lines` | Action |
|--------|-----------------------|-----------------|--------|
| width unchanged | any | any | no-op (early-return in `on_resize` `width_changed` guard) |
| width changed, no HRs | empty | any | no-op (empty-set early return) |
| width changed, HRs present | non-empty | empty | clear + replay; HR Strips at new width |
| width changed, HRs present | non-empty | non-empty | no-op (skip to avoid `_rewrite_text_at` append behaviour) |
| width <= 0 | any | any | no-op (defensive guard) |
| mid-stream resize | non-empty | empty | rewrites tracked HRs + clear+replay (same primitive `_apply_write_to_log` already runs during streaming; `set_streaming(True)` not consulted) |

### Tests (12)

All in `tests/tui/test_committed_hr_resize.py`. No full app runs; use
`SimpleNamespace`-backed `_prose_log` / Text stubs where the production
code permits (mirror existing `tests/tui/test_md_block_resize.py` patterns).
`_FakeProseLog` exposes `scrollable_content_region`, `_inline_lines = {}`,
`clear()` (which resets an internal `writes` recorder list), and
`write_with_source(text, plain)` (which appends to `writes`). The
`clear()` recorder is a separate counter; assertions against
`write_with_source` count `writes` list length only.

1. `test_emit_rule_tracks_index_standalone` — fake engine, emit one
   standalone HR; assert `_hr_logical_indices == {0}` and
   `_log_plains == ["---"]`. Verify the capture lives in the `else` arm
   of `_emit_rule` (not the combined-heading branch) by asserting that
   `_pending_heading is None` at capture time.

2. `test_emit_rule_skips_index_when_dedup_drops_commit` — pre-populate
   `_dup_body_ring` with `_ring_norm("---")` so the commit is dropped;
   assert `_hr_logical_indices == set()` (the post-commit guard `if
   self._log_plains and self._log_plains[-1] == "---"` excludes it).

3. `test_emit_rule_combined_heading_rule_not_tracked` — set
   `_pending_heading = (heading_text, "Heading")`; emit; assert
   `_hr_logical_indices == set()` AND `_log_plains[-1] == "Heading\n---"`.
   Structural position of the capture (in the `else` arm) is enforced
   by AST gate (see step 6 below), not by runtime monkeypatch — the
   guard `_log_plains[-1] == "---"` is an inline expression and not
   patchable.

**Step 6 — AST invariant gate.** Add `test_emit_rule_capture_in_else_arm`
to `tests/tui/test_invariants.py`: parse `response_flow.py`, locate
`ResponseFlowEngine._emit_rule`, and find the `If` node whose test is
`self._pending_heading is not None` **AND** whose `orelse` list is
non-empty. (Two such If nodes exist in the function — at lines 2615
and 2623; only the second one has the `else` arm carrying the
standalone-HR commit + capture.) Assert that the **only** site in the
function body adding to `_hr_logical_indices` lives inside the `orelse`
of that node. This pins the structural position so a refactor that
moves the capture outside the else-arm fails the gate.

4. `test_reflow_hrs_replaces_text_at_tracked_indices` — engine with three
   committed entries (text, HR, text); call `reflow_hrs_for_width(186)`;
   assert `_log_texts[1].plain == "─" * 186` and `_FakeProseLog.writes`
   has length 3 (one per entry) — separate from `clear()` recorder.

5. `test_reflow_hrs_noop_when_width_unchanged` — emit HR at width 100,
   then call `reflow_hrs_for_width(100)`; assert `prose_log.clear` was
   NOT called (cache-hit short-circuit).

6. `test_reflow_hrs_noop_with_inline_image_lines` — engine with one
   tracked HR; populate `_prose_log._inline_lines = {2: [...]}`; call
   `reflow_hrs_for_width(186)`; assert `_log_texts[hr_idx]` is unchanged
   and `prose_log.clear` was NOT called.

7. `test_reflow_hrs_noop_when_no_hrs_tracked` — empty
   `_hr_logical_indices`; call `reflow_hrs_for_width(186)`; assert
   `prose_log.clear` NOT called.

8. `test_reflow_hrs_noop_on_zero_width` — single tracked HR; call
   `reflow_hrs_for_width(0)`; assert `_log_texts` unchanged.

9. `test_on_resize_invokes_engine_hook` — `InlineProseLog` instance with
   `_response_engine` stub assigned; trigger `on_resize` with
   `width_changed=True`; assert `engine.reflow_hrs_for_width` was called
   with the new `scrollable_content_region.width`. When
   `_response_engine is None`: assert no exception raised and no call.

10. `test_sync_prose_log_sets_engine_backref` — call `_sync_prose_log`
    with a fresh `_FakeProseLog` (panel's `current_prose_log()` returns
    it); assert `prose_log._response_engine is engine` after sync. Then
    swap the panel's `current_prose_log()` to return a second
    `_FakeProseLog` (the first stays in `engine._tracked_prose_log` and
    its `_response_engine` is already `engine` from the previous sync),
    call again; assert old log's `_response_engine is None` (the
    `is self` clearing branch fired) and new log's
    `_response_engine is engine`. Pre-condition: first log MUST have
    `_response_engine = engine` set by the prior sync, otherwise the
    clearing branch is trivially skipped and the assertion is vacuous.

11. `test_apply_write_to_log_discards_hr_index_on_non_hr_rewrite` —
    engine with one tracked HR at index 1; call
    `_apply_write_to_log(1, Text("not a rule"))`; assert
    `_hr_logical_indices == set()` (step 2b discard fired). Pins the
    `_apply_write_to_log` ↔ `_hr_logical_indices` interaction so a future
    refactor cannot silently break it.

12. `test_reflow_hrs_two_hrs_two_resizes` — emit HR1 at width 120,
    `reflow_hrs_for_width(120)` (no-op), emit HR2 at the same engine,
    `reflow_hrs_for_width(80)`; assert both `_log_texts[hr1_idx]` and
    `_log_texts[hr2_idx]` are `"─" * 80`. Pins the multi-HR / multi-
    resize lifecycle.

---

## Out of scope

- **Combined heading+rule entries.** `_pending_heading is not None` branch
  bundles heading text + `─` rule into one Text. Rewriting only the rule
  portion requires Text-span surgery. Excluded. The visible impact is
  small: the combined branch fires only when a heading immediately
  precedes a HR with no other content between, which is a minority of
  HR commits in practice.

- **Inline-image-bearing logs.** When `_inline_lines` is non-empty,
  `_apply_write_to_log`'s no-inline clear+replay path is unsafe — it would
  call `write_with_source` and lose the inline-image binding. The single-
  entry alternative (`_rewrite_text_at`) is known to append rather than
  rewrite (`feedback_rewrite_text_at_appends.md`). True in-place mutation
  of a Strip in a CopyableRichLog descendant is a separate primitive and
  beyond this spec.

- **FM-5 reactivation.** `InlineProseLog._do_reflow` exists but is
  unreachable from resize. Wiring it up is a larger spec that must respect
  I-2 (replay vs fresh-emit). Not in scope; the per-HR rewrite covers the
  user-visible regression without touching the failure-mode catalogue.

- **`LiveLineWidget` in-progress HR.** The live (uncommitted) HR is
  already width-correct after MDR-1: `LiveLineWidget.render` threads
  `scrollable_content_region.width` into `apply_block_line`. No further
  work needed for the in-progress line.

- **Footnote divider** at `response_flow.py:2342-2345` commits
  `Text("─" * 40, style="dim")` with plain `"─" * 40` — a 40-character
  dash string, not `"---"`. The step 1 capture guard `_log_plains[-1] ==
  "---"` does not match, so the divider is excluded from
  `_hr_logical_indices` correctly. The 40-wide divider has the same
  write-time-width bug as standalone HRs and visibly drifts on resize.
  Fix is a separate spec; would need its own tracked set (e.g.
  `_footnote_divider_indices`) or a generic "rule entry" tagging scheme.

- **Reasoning-panel HRs.** `ReasoningFlowEngine` (`response_flow.py:2715`)
  overrides `_sync_prose_log` to a no-op (line 2773-2775). Its
  `_prose_log` is a `_DimRichLogProxy` over `panel._reasoning_log`, and
  step 4's backref-wiring code never runs for reasoning. Reasoning HRs
  remain at write-time width on resize. Acceptable: reasoning content
  rarely contains `---` (no observed user-facing report). If reasoning
  HRs become a visible problem, address in a follow-up that wires the
  backref through the proxy.

---

## Implementation order

Steps land in the order their labels appear in § H-CHR-1. Dependency
graph:

- **Step 1** (`_hr_logical_indices` field + `_emit_rule` capture). No
  prerequisites; must precede every step that reads the field.
- **Step 2** (clear sites at lines 899-900 + 1127-1128). Requires step 1.
- **Step 2b** (`_apply_write_to_log` discard). Requires step 1.
- **Step 3** (factor `_replay_log_no_inline`, add `reflow_hrs_for_width`).
  Independent of steps 1/2/2b; can land first or after. Self-contained
  and unit-testable.
- **Step 4** (engine backref in `_sync_prose_log`). Independent of
  steps 1-3 in isolation, but required by step 5.
- **Step 4b** (`teardown` backref clear). Pairs with step 4.
- **Step 5** (`InlineProseLog.on_resize` hook). Requires steps 3 + 4
  (engine method + backref both present).
- **Step 6** (AST invariant gate in `test_invariants.py`). Requires
  step 1; may land in the same PR. Locks the structural-position
  contract for the capture site.

Recommended single-PR sequence: 1 → 2 → 2b → 3 → 4 → 4b → 5 → 6.

---

## Test file layout

```python
# tests/tui/test_committed_hr_resize.py

class TestHrIndexTracking:        # tests 1-3 (emit_rule capture)
class TestReflowHrsForWidth:      # tests 4-8 + 12 (engine method)
class TestOnResizeWiring:         # tests 9-10 (backref + on_resize)
class TestApplyWriteToLogDiscard: # test 11 (step 2b interaction)
# Total: 12 tests
```

Stub patterns:

- `_FakeProseLog`: subclass with `scrollable_content_region` (named tuple
  exposing `.width`), `_inline_lines = {}`, `app` (`SimpleNamespace` with
  `.size.width`), `writes: list = []`, `clear_count: int = 0`. Methods:
  `clear()` increments `clear_count` and clears `writes`;
  `write_with_source(t, p)` appends `(t, p)` to `writes`.

- `_FakePanel`: a real class (NOT `SimpleNamespace`) defining
  `current_prose_log` as a method on the class — required because
  `_sync_prose_log` uses `getattr(type(self._panel), "current_prose_log",
  None)` (`response_flow.py:1427`) which looks at the type, not the
  instance. Test 10's swap is implemented by reassigning the instance
  attribute `panel._next_log` and having the class method return
  `self._next_log`.

All tests use these stubs and a minimal `ResponseFlowEngine` constructed
via the same pattern as `test_md_block_resize.py`. No mounted DOM.
