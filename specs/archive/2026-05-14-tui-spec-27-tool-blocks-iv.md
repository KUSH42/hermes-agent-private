# TUI Spec 27 — Tool blocks IV: view-axis writer reduction, MCP suffix-match completion, lifecycle cleanup

**Date:** 2026-05-14
**Status:** IMPLEMENTED
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/audit-v4-2026-05-14/tool_blocks.md` (TB4-1..18) — themes 4 (Symmetry breaks) and 5 (View-axis multiple writers) of `/home/xush/.hermes/2026-05-14-tui-deep-audit-v4.md`
**Severity:** HIGH (TB4-1..7); MED (TB4-8..15); LOW (TB4-16..18)
**Test file:** `tests/tui/test_tool_blocks_iv.py`
**Estimated tests:** ~40 new stubs in `test_tool_blocks_iv.py` + 2 new invariant classes (ILAXIS-1, ILMCP-1) in `test_invariants.py`

---

## Summary

Three sub-themes survive Spec 21 (TB3-1..20, commit `05365c4d6`):

- **View-axis writer reduction (TB4-5, TB4-7).** AXIS-V2 (`project_axis_bus_sweep_v2.md`)
  declared one writer per axis behind `__setattr__`. Two axes still have multiple
  writers: `view.user_kind_override` is mirrored by a block-local `_kind_override`
  (TB4-5); `view.kind` is stamped from both `_maybe_swap_renderer` and the
  classifier callback (TB4-7). Both manifest as last-writer-wins drift.
- **MCP suffix-match completion (TB4-4, TB4-12).** MNAV-1 added suffix-match to
  `BrowserNavigateRenderer`/`BrowserSnapshotRenderer` but the sweep skipped
  `BrowserConsoleRenderer` (still exact-match). The renderer layer and the
  parser layer (`tool_result_parse._browser_result_v4`) each maintain their own
  canonicalisation path — easy to drift again.
- **Lifecycle / dead-code cleanup (TB4-2, TB4-6, TB4-15).** `BodyPane._unlock_err_body`
  is wired in but never called — TB3-14 is a regression. `complete()` does not
  null `_render_timer` after `_stop_all_managed`, leaving a maintenance bomb.
  `_dismiss_skeleton` stops the pulse timer but does not deregister the entry
  from `_managed_timers`, causing slow growth.

This spec also lands two new AST invariant gates so the v5 audit cannot
re-discover the same axis multi-writer or MCP suffix-match gaps:

- **ILAXIS-1** — `view.kind` and `view.user_kind_override` each have exactly
  one writer site outside `services/tools.py` (the `set_axis` chokepoint).
  `_kind_override` is fully removed from `_block.py` / `_streaming.py`.
- **ILMCP-1** — every `can_render(...)` in `body_renderers/` that gates on
  `payload.tool_name` either uses `strip_mcp_prefix` or carries an
  `# il-mcp-1-exempt: <reason>` tag.

Land this **after** Spec 25 (hygiene III) so the widened ARC2-3 / ILCFT-1
gates already flag any new cross-pkg drift introduced by the producer fixes
in TB4-3, TB4-7, TB4-13.

---

## TB4-1 [HIGH] `j` binding shadowing — copy_json always consumes keypress; scroll-down dead on non-MCP tools

### Problem

`hermes_cli/tui/tool_panel/_core.py:202-203`:

```python
Binding("j",     "copy_json",             "Copy JSON", show=False),  # TB3-4
Binding("j",     "scroll_body_down",      "↓",    show=False),
```

Textual resolves the **first** matching binding only. `action_copy_json`
(`_actions.py:421-434`) returns silently when `_result_summary_v4 is None`
or no `copy_json` action exists in `rs.actions` — Textual still treats the
action as handled. Net: `j` does NOT scroll the body on any non-MCP panel
(search, file, shell, code, web). The TB3-4 fix accidentally killed the
`j/k` scroll pair the binding table still advertises.

### Why it bites

Vim-style scroll keys are documented (`show=False` but active). Users
pressing `j` to scroll a long file/shell output get nothing — no flash,
no diagnostic. `k` (scroll-up) still works, which makes the asymmetry
extra-confusing during a session.

### Fix

Make `action_copy_json` raise `SkipAction` (textual.actions.SkipAction)
when no copy_json payload is available. Textual will then fall through
to the second binding (`scroll_body_down`).

`hermes_cli/tui/tool_panel/_actions.py:421-434` becomes:

```python
def action_copy_json(self) -> None:
    """TB3-4 + TB4-1: copy the raw JSON payload for MCP results.

    Raises SkipAction when no copy_json payload exists so Textual falls
    through to the next `j` binding (scroll_body_down).
    """
    from textual.actions import SkipAction
    rs = self._result_summary_v4  # type: ignore[attr-defined]
    if rs is None:
        raise SkipAction
    payload: str | None = None
    for action in (rs.actions or ()):
        if action.kind == "copy_json" and action.payload:
            payload = action.payload
            break
    if not payload:
        raise SkipAction
    self.app.theming.copy_text_with_hint(payload)  # type: ignore[attr-defined]
    self._flash_header("JSON copied")
```

Do NOT swap the binding order in `_core.py`. The current order (copy_json
first) is what Spec 21 wanted for MCP panels — only the no-payload
fallthrough is broken.

### Tests (4) — in `tests/tui/test_tool_blocks_iv.py::TestTB4_1`

1. `test_action_copy_json_skipaction_when_no_summary` — set
   `panel._result_summary_v4 = None`; `pytest.raises(SkipAction): panel.action_copy_json()`.
2. `test_action_copy_json_skipaction_when_no_copy_json_action` — set
   `_result_summary_v4` with `actions=()`; expect `SkipAction`.
3. `test_action_copy_json_copies_when_payload_present` — mock
   `app.theming.copy_text_with_hint`; assert call with the payload string;
   no `SkipAction`.
4. `test_j_press_scrolls_non_mcp_panel` — pilot.press("j") on a SHELL-category
   panel with a 200-line body; assert
   `panel._body_pane._block._body.query_one(CopyableRichLog).scroll_offset.y > 0`.

---

## TB4-2 [HIGH] `_unlock_err_body` is dead code — err-body lock never releases (REGRESSION of TB3-14)

### Problem

`hermes_cli/tui/tool_panel/_footer.py:248-260` defines `BodyPane._unlock_err_body`.
Grep across `hermes_cli/tui/`:

```bash
$ grep -rn "_unlock_err_body" hermes_cli/tui/
hermes_cli/tui/tool_panel/_footer.py:248:    def _unlock_err_body(self) -> None:
```

Zero non-definition references. `_core.py:522-534` reads `_err_body_locked`
in `_apply_layout` but never transitions it back to False. The lock sticks
for the panel's lifetime once `mount_static` runs (which is the ERROR path
via `pick_err_body_widget`).

### Why it bites

Spec 21 TB3-14 declared this fixed: "BodyPane._unlock_err_body() method
added." The method exists. The caller does not. Users retrying a failed
tool see the err body pinned permanently — the original bug **is live**.

### Fix

Wire `_unlock_err_body` into the view-state axis watcher chain. Add a
panel-level `_on_view_axis_change` that observes `state` transitions: any
non-ERROR state arriving after an ERROR mount-static must unlock the
err-body and re-apply the layout.

In `hermes_cli/tui/tool_panel/_core.py`, after `_lookup_view_state`:

```python
def _attach_axis_watcher(self) -> None:
    """TB4-2: subscribe to view-state axis changes for err-body lock release."""
    vs = self._view_state or self._lookup_view_state()
    if vs is None:
        return
    from hermes_cli.tui.services.tools import add_axis_watcher
    if getattr(self, "_axis_watcher_registered", False):
        return
    add_axis_watcher(vs, self._on_view_axis_change)
    self._axis_watcher_registered = True

def _on_view_axis_change(self, view: "Any", axis: str, old: "Any", new: "Any") -> None:
    if axis != "state":
        return
    from hermes_cli.tui.services.tools import ToolCallState
    # ERROR → any other state must unlock the err-body pane.
    if old == ToolCallState.ERROR and new != ToolCallState.ERROR:
        if self._body_pane is not None and getattr(
            self._body_pane, "_err_body_locked", False
        ):
            self._body_pane._unlock_err_body()
            # Re-apply current density so the streaming/result body remounts.
            try:
                self._body_pane.apply_density(self._last_density_result.tier
                    if self._last_density_result else DensityTier.DEFAULT)
            except Exception:
                _log.exception("TB4-2: re-apply_density after err-body unlock failed")
```

Hook `_attach_axis_watcher` from `_lookup_view_state` (right after the
`live_by_id` lookup returns non-None) so it fires the first time a view
is bound. Deregister in `on_unmount` via `remove_axis_watcher`.

### Why this is the right callsite

`_on_axis_change` (line 230 of `tool_blocks/_header.py`) already exists
for the header, which proves the pattern works. Putting the err-unlock watcher
on the panel — not the block — is correct because `_err_body_locked`
lives on `BodyPane`, owned by the panel, and survives block swaps.

### Tests (5) — `tests/tui/test_tool_blocks_iv.py::TestTB4_2`

1. `test_unlock_err_body_called_on_error_to_started` — build view in ERROR,
   call `mount_static`; flip view state to STARTED via `_set_view_state`;
   assert `body_pane._err_body_locked is False`.
2. `test_apply_density_runs_after_unlock` — same as above; spy on
   `body_pane.apply_density`; assert one call after unlock.
3. `test_axis_watcher_registered_once` — call `_lookup_view_state` twice;
   assert `add_axis_watcher` called exactly once (idempotence).
4. `test_axis_watcher_deregistered_on_unmount` — mount then unmount; assert
   `remove_axis_watcher` called.
5. `test_unlock_skipped_when_lock_not_set` — view never went to ERROR; flip
   to DONE; assert `_unlock_err_body` not called (early-return preserved).

---

## TB4-3 [HIGH] `StreamingToolBlock._do_kind_revert` writes view state but never re-renders body

### Problem

`hermes_cli/tui/tool_blocks/_streaming.py:1146-1159`. `_do_kind_revert`
sets `self._kind_override = None`, calls `set_user_kind_override(view, None, ...)`,
posts `KindOverrideChanged` — and stops. It does **not** call
`panel._maybe_swap_renderer(view.kind, ...)`.

Compare with `_ToolPanelKindMixin.action_kind_revert` (`_actions.py:1013-1019`):

```python
def action_kind_revert(self) -> None:
    view = getattr(self, "_view_state", None)
    if view is None:
        return
    from hermes_cli.tui.services.tools import set_user_kind_override
    set_user_kind_override(view, None, source_widget=self)
    self._maybe_swap_renderer(view.kind, _build_panel_payload(self))
```

The panel mixin **does** call `_maybe_swap_renderer`. The block does not.
TB3-3 routes the `T` binding to the block (block-first bubble order), so
the panel mixin's `action_kind_revert` never fires.

### Why it bites

Post-stream revert path: user has cycled `t` once (renderer = JSON), now
presses `T`. View state correctly clears `user_kind_override=None`, the
HintBar caption disappears — but the body keeps showing JSON because no
swap fires. Pixels lie. The cycle path (`_do_cycle_kind` at line 1057-1077)
already calls `_maybe_swap_renderer`; revert just got missed.

### Fix

After `set_user_kind_override(...)` in `_do_kind_revert`, mirror the cycle
path's post-stream swap. `hermes_cli/tui/tool_blocks/_streaming.py:1146-1159`:

```python
def _do_kind_revert(self) -> None:
    """Clear the kind override and notify via view state.

    TB4-3: post-stream paths must trigger a renderer swap so the body
    re-renders. Mid-stream paths (STARTED/STREAMING) leave the swap to
    the COMPLETING-phase classifier, mirroring _do_cycle_kind.
    """
    # TB4-5 also lands here: drop self._kind_override entirely.
    panel = getattr(self, "parent", None)
    panel = getattr(panel, "parent", None) if panel is not None else None
    view = getattr(panel, "_view_state", None) if panel is not None else None
    if view is not None:
        from hermes_cli.tui.services.tools import set_user_kind_override
        set_user_kind_override(view, None, source_widget=self)

    # Post-stream swap so the body re-renders.
    from hermes_cli.tui.services.tools import ToolCallState
    if (
        view is not None
        and view.state not in (ToolCallState.STARTED, ToolCallState.STREAMING)
        and panel is not None
        and hasattr(panel, "_maybe_swap_renderer")
    ):
        try:
            from hermes_cli.tui.tool_payload import ToolPayload as _TP
            # il-arc-3-exempt: pre-existing cross-subpkg import; scheduled for cleanup
            from hermes_cli.tui.body_renderers import _STREAMING_EMPTY_CLS as _EMPTY
            _tp = _TP(
                tool_name=self._tool_name,
                category=panel._category,
                args=panel._tool_args or {},
                input_display=None,
                output_raw=self.copy_content(),
                line_count=panel._body_line_count(),
            )
            _cls = view.kind if view.kind is not None else _EMPTY
            panel._maybe_swap_renderer(_cls, _tp)
        except Exception:
            logger.exception("_do_kind_revert: _maybe_swap_renderer failed")

    if getattr(self, "is_attached", False):
        self.post_message(KindOverrideChanged(
            override=None,
            cycle_callback=self._do_cycle_kind,
        ))
```

### Tests (3) — `tests/tui/test_tool_blocks_iv.py::TestTB4_3`

1. `test_kind_revert_triggers_swap_post_stream` — view.state=COMPLETING,
   user_kind_override=JSON; spy on `panel._maybe_swap_renderer`; call
   `block._do_kind_revert()`; assert one call.
2. `test_kind_revert_skips_swap_mid_stream` — view.state=STREAMING; call
   `_do_kind_revert`; assert `_maybe_swap_renderer` NOT called.
3. `test_kind_revert_posts_kind_override_changed_always` — both phases
   should post `KindOverrideChanged(override=None)`.

---

## TB4-4 [HIGH] `BrowserConsoleRenderer.can_render` is exact-match — MCP-wrapped browser tools miss

### Problem

`hermes_cli/tui/body_renderers/browser_console.py:15-42`:

```python
_CONSOLE_TOOLS = frozenset({"browser_console"})
...
@classmethod
def can_render(cls, cls_result, payload) -> bool:
    return getattr(payload, "tool_name", "") in _CONSOLE_TOOLS
```

`BrowserSnapshotRenderer` (`browser_snapshot.py:113-119`) and
`BrowserNavigateRenderer` (`browser_navigate.py:52-55`) both use the
MNAV-1 suffix-match idiom. `BrowserConsoleRenderer` is the only browser
renderer not updated.

### Why it bites

`mcp__browser__browser_console`, `mcp__playwright__browser_console` and
similar MCP-routed names fall through to `JsonRenderer` or `FallbackRenderer`,
losing per-level tint (info/warn/error). Inconsistent UX between direct
and MCP-wrapped browser invocations. Exactly the bug class MNAV-1 was
designed to prevent.

### Fix

Replace the can_render body with the canonical strip-then-compare idiom:

```python
from hermes_cli.tui.tool_category import strip_mcp_prefix

@classmethod
def can_render(cls, cls_result: "ClassificationResult", payload: "ToolPayload") -> bool:
    name = strip_mcp_prefix(getattr(payload, "tool_name", "") or "").lower()
    return name in _CONSOLE_TOOLS
```

Use `strip_mcp_prefix` (not the suffix-match idiom in `browser_snapshot.py`)
to align with `browser_navigate.py:_strip_mcp_prefix`. The two idioms produce
identical results for canonical `mcp__<server>__<tool>` shapes; settle on
one to make ILMCP-1 enforceable.

### Tests (4) — `tests/tui/test_tool_blocks_iv.py::TestTB4_4`

1. `test_browser_console_can_render_direct` — `tool_name="browser_console"`
   → True.
2. `test_browser_console_can_render_mcp_wrapped` — three variants:
   `mcp__browser__browser_console`, `mcp__playwright__browser_console`,
   `MCP__Browser__Browser_Console` (case-insensitive) → all True.
3. `test_browser_console_rejects_non_console` — `browser_navigate`,
   `mcp__browser__browser_navigate`, `bash` → all False.
4. `test_browser_console_can_render_empty_tool_name` — empty / None
   `tool_name` → False (no crash).

---

## TB4-5 [HIGH] Block-level `_kind_override` drifts from `view.user_kind_override`

### Problem

`hermes_cli/tui/tool_blocks/_streaming.py:222`:

```python
# LL-4: renderer kind override cycling
self._kind_override: "RendererKind | None" = None
```

`_do_cycle_kind:1023-1029`:

```python
kinds = list(RendererKind)
if self._kind_override is None:
    next_kind = kinds[0]
else:
    idx = kinds.index(self._kind_override)
    next_kind = kinds[(idx + 1) % len(kinds)]
self._kind_override = next_kind
```

Block-local counter. `view.user_kind_override` is the axis truth; the
panel-side mixin (`_actions.py:1006-1011`) reads `view.user_kind_override`
and writes through `set_user_kind_override`. Two sources of truth for the
same axis — exactly what AXIS-V2 was supposed to eliminate.

### Why it bites

Sequence:

1. Streaming → user presses `t` → block records `_kind_override=DIFF`,
   view writes `user_kind_override=DIFF` (consistent).
2. Stream completes. Panel-level revert path runs (e.g. via a result
   summary that clears the override, or via the post-stream `T` revert).
   View clears `user_kind_override=None`; block keeps `_kind_override=DIFF`.
3. User presses `t` again. Block computes `DIFF → CODE`. View was None
   so the canonical "fresh cycle from None" expected `kinds[0]` = DIFF.
   Off-by-one drift; `pick_renderer` receives `user_kind_override=CODE`
   when the user intended DIFF.

### Fix

Drop `self._kind_override` entirely. The axis is `view.user_kind_override`
and only that. `_do_cycle_kind` reads/writes through view; the block holds
no mirror.

`hermes_cli/tui/tool_blocks/_streaming.py:222` — delete:

```python
self._kind_override: "RendererKind | None" = None
```

`_do_cycle_kind:1016-1086` — rewrite the cycle logic to read view truth:

```python
def _do_cycle_kind(self) -> None:
    # TB-H1: wire cycle to view-state so KO-2 override path fires.
    panel = getattr(self, "parent", None)
    panel = getattr(panel, "parent", None) if panel is not None else None
    view = getattr(panel, "_view_state", None) if panel is not None else None

    # TB4-5: read current override from view (single source of truth).
    # When view is absent (unit test stub), default to None and post chip update only.
    kinds = list(RendererKind)
    current_kind = view.user_kind_override if view is not None else None
    # current_kind is a ClassificationResult or RendererKind depending on
    # call path. Coerce to RendererKind for cycle math.
    current_rk = _coerce_to_renderer_kind(current_kind)
    if current_rk is None:
        next_kind = kinds[0]
    else:
        idx = kinds.index(current_rk)
        next_kind = kinds[(idx + 1) % len(kinds)]

    if view is None:
        if getattr(self, "is_attached", False):
            self.post_message(KindOverrideChanged(
                override=next_kind,
                cycle_callback=self._do_cycle_kind,
            ))
        return

    _ensure_renderer_kind_map()
    result_kind = _RENDERER_KIND_TO_RESULT_KIND.get(next_kind)
    from hermes_cli.tui.services.tools import set_user_kind_override
    set_user_kind_override(view, result_kind, source_widget=self)

    from hermes_cli.tui.services.tools import ToolCallState
    if view.state in (ToolCallState.STARTED, ToolCallState.STREAMING):
        if getattr(self, "is_attached", False):
            self.post_message(KindOverrideChanged(
                override=next_kind,
                cycle_callback=self._do_cycle_kind,
            ))
        return

    # Post-stream: trigger renderer swap so body re-renders immediately.
    if panel is not None and hasattr(panel, "_maybe_swap_renderer"):
        # ... existing _maybe_swap_renderer path unchanged ...
```

Add module-level helper `_coerce_to_renderer_kind`:

```python
def _coerce_to_renderer_kind(value: Any) -> "RendererKind | None":
    """Coerce a view.user_kind_override value to a RendererKind, or None.

    user_kind_override is typed as RendererKind | None on the axis bus
    (services/tools.py:_AXIS_FIELDS), but the cycle math must tolerate
    None and any stray ClassificationResult that test stubs may inject.
    """
    if value is None:
        return None
    if isinstance(value, RendererKind):
        return value
    # ClassificationResult fallback: map .kind.value to a RendererKind.
    rk_value = getattr(getattr(value, "kind", None), "value", None)
    if rk_value is not None:
        for rk in RendererKind:
            if rk.value == rk_value:
                return rk
    return None
```

### `_do_kind_revert` parallel cleanup

Same file, lines 1146-1159: `self._kind_override = None` reference must
be removed (the TB4-3 patch above already drops this assignment).

### Tests (5) — `tests/tui/test_tool_blocks_iv.py::TestTB4_5`

1. `test_kind_override_attribute_removed` — `assert not hasattr(StreamingToolBlock, "_kind_override")`
   AND no instance attribute after construction. (Class-level attribute
   shadowing would also be caught.)
2. `test_cycle_kind_reads_view_truth_after_external_clear` —
   `view.user_kind_override=DIFF`, then external `set_user_kind_override(view, None)`,
   then `block._do_cycle_kind()`; assert next view value is `kinds[0]`
   (i.e. DIFF), not `kinds[1]`.
3. `test_cycle_kind_from_none_picks_first` — fresh block, view.user_kind_override=None;
   `_do_cycle_kind`; assert view.user_kind_override = DIFF.
4. `test_cycle_kind_wraps_around_at_end` — set `view.user_kind_override=LOG`
   (last in cycle); `_do_cycle_kind`; assert wraps to DIFF.
5. `test_cycle_kind_no_view_state_posts_chip_only` — `panel.parent.parent=None`;
   `_do_cycle_kind`; assert no `set_user_kind_override` call, but
   `KindOverrideChanged` posted.

---

## TB4-6 [HIGH] `complete()` leaves a stopped `_render_timer` reference live

### Problem

`hermes_cli/tui/tool_blocks/_streaming.py:462-476`. Order in `complete()`:

```python
self._completed = True
...
self._dismiss_skeleton()
self._stop_all_managed()   # line 472 — cancels render_timer
self._header._pulse_stop()
self._header._streaming_phase = False
self._header.set_error(is_error)
self._flush_pending()      # line 476 — synchronous one-shot drain
```

After `_stop_all_managed`, `self._render_timer` still holds a reference
to a stopped Timer. The mixin's bookkeeping marks the entry `stopped=True`
but does not null the attribute. `_flush_pending` (line 731-744) checks
`if not self._flush_slow and not self._completed` — guarded by the just-set
`_completed=True`, so the slow-flush rearm path is correctly skipped.
**One layer of defense.**

### Why it bites

Latent. The slow-flush rearm at `_flush_pending:737` and the duplicate
arm in `append_line:350-353` both rely on `_completed` and `_is_unmounted`
guarding `_replace_timer`. A future change that adds a new code path to
re-call `_flush_pending` after `complete()` (e.g. a late-arriving error
line that needs flushing) will re-arm a timer on a completed block.
Maintenance bomb. Spec 13 (perf/IO) made similar timer-discipline fixes;
this is the next survivor.

### Fix

Null `self._render_timer = None` immediately after `_stop_all_managed`
in `complete()`. After the null, any subsequent `_replace_timer(None, ...)`
is benign (mixin treats `None` old-timer as no-op).

`hermes_cli/tui/tool_blocks/_streaming.py:472`:

```python
# L4: use mixin — marks entries stopped=True so on_unmount skips them
self._stop_all_managed()
# TB4-6: explicit null so any post-complete _replace_timer is a no-op,
# not a resurrection.
self._render_timer = None
self._duration_timer = None  # parallel: dropped by _stop_all_managed but ref-live
```

`_duration_timer` is the parallel case (registered at line 249, also
stopped by `_stop_all_managed`).

### Tests (3) — `tests/tui/test_tool_blocks_iv.py::TestTB4_6`

1. `test_render_timer_nulled_after_complete` — call `block.complete(duration="1s")`;
   assert `block._render_timer is None`.
2. `test_duration_timer_nulled_after_complete` — same; assert
   `block._duration_timer is None`.
3. `test_late_append_after_complete_does_not_resurrect_timer` — call
   `complete`; reset `_completed=False` (simulate test stub); call
   `append_line("late")`; assert `_render_timer is None` still
   (early-return on `_completed` is irrelevant here — we want the timer
   slot empty regardless).

---

## TB4-7 [HIGH] `view.kind` axis has two writers — `_maybe_swap_renderer` + classifier path

### Problem

`hermes_cli/tui/tool_panel/_completion.py:358-364`:

```python
# TB-M1: stamp view.kind so density-driven re-dispatch reads the real
# ClassificationResult, not a synthetic empty one.
if view is not None and hasattr(view, "_watchers"):
    from hermes_cli.tui.services.tools import set_axis as _set_axis
    _set_axis(view, "kind", result)
elif view is not None:
    view.kind = result
```

The completion handler at `_completion.py:217-225` also reaches this code
path:

```python
result = classify_content(payload)
self._maybe_swap_renderer(result, payload)
```

So the same `result` is computed by the classifier AND then re-stamped
by `_maybe_swap_renderer`. AXIS-V2's `__setattr__` guard catches
unprotected writes — but it cannot order two `set_axis` calls within one
tick. Last writer wins. The block-level `_on_axis_change` (in `_header.py`)
fires for the intermediate value before the second write settles —
phantom transition observable to the header pulse / streaming-kind-hint
clear logic.

### Why it bites

The audit theme-5 note is explicit: AXIS-V2 left this axis with two
writers. Latent until two completion paths queue against the same panel
in one tick (concurrent classifier callbacks driven by gen-index pairing).
The header watcher in `_streaming.py:910-947` reacts to intermediate
states. Phantom flash, wrong tint, occasional skeleton dismissal.

### Fix

Move the `view.kind` stamp out of `_maybe_swap_renderer` and consolidate
on the classifier callsite (`_completion.py:225`). The classifier is the
authoritative source; `_maybe_swap_renderer` should consume the
already-stamped axis rather than re-writing it.

`hermes_cli/tui/tool_panel/_completion.py:217-225` (classifier path) —
write axis here:

```python
result = classify_content(payload)
# TB4-7: single writer for view.kind axis. Stamp BEFORE _maybe_swap_renderer
# consumes view.kind. _maybe_swap_renderer must not re-write this axis.
if view is not None and hasattr(view, "_watchers"):
    from hermes_cli.tui.services.tools import set_axis as _set_axis
    _set_axis(view, "kind", result)
elif view is not None:
    view.kind = result  # test-stub fallback for SimpleNamespace views
self._maybe_swap_renderer(result, payload)
```

The `view` reference at this point needs to be looked up; add an early
`view = self._view_state or self._lookup_view_state()` right after
`payload = ToolPayload(...)`.

`_completion.py:358-364` — DELETE the `set_axis(view, "kind", result)`
block from `_maybe_swap_renderer`. Replace with an assertion (debug-only)
that view.kind matches the result the caller passed:

```python
# TB4-7: view.kind axis is now owned by the classifier path; _maybe_swap_renderer
# must not write it. Sanity-check in debug builds.
if __debug__ and view is not None:
    if view.kind is not None and view.kind is not result:
        _log.debug(
            "_maybe_swap_renderer called with result %r but view.kind is %r "
            "(axis writer drift?)", result, view.kind,
        )
```

### Callers to audit

Two callers of `_maybe_swap_renderer` exist outside `_completion.py`:

| File:line | Caller | After fix |
|---|---|---|
| `tool_panel/_actions.py:1011` | `_ToolPanelKindMixin.action_cycle_kind` (passes `view.kind`) | Already passes `view.kind`; no axis write needed |
| `tool_panel/_actions.py:1019` | `_ToolPanelKindMixin.action_kind_revert` (passes `view.kind`) | Same |
| `tool_blocks/_streaming.py:1077` | `_do_cycle_kind` post-stream swap (passes `view.kind` or `_EMPTY`) | Same |
| `tool_blocks/_streaming.py` (new in TB4-3 patch) | `_do_kind_revert` post-stream swap | Same |

All four other callers pass an existing `view.kind` value — they cannot
re-stamp because they are reading it. The classifier path (the only
write site) becomes the sole writer.

### ILAXIS-1 invariant gate

See § Invariant gate ILAXIS-1 below. The gate AST-asserts:

- `_set_axis(..., "kind", ...)` appears exactly once outside
  `services/tools.py`.
- `view.kind = ...` (direct assignment) appears zero times outside
  `services/tools.py` and the `# il-axis-1-exempt: test-stub` callsite
  in `_completion.py`.

### Tests (4) — `tests/tui/test_tool_blocks_iv.py::TestTB4_7`

1. `test_classifier_writes_view_kind_once` — drive
   `_classify_and_maybe_swap_renderer`; spy on `set_axis`; assert
   `set_axis(view, "kind", result)` called exactly once.
2. `test_maybe_swap_renderer_does_not_write_view_kind` — call
   `_maybe_swap_renderer` directly with a fresh view; assert `view.kind`
   was the one the caller already had, not the `result` arg (if they
   differ) — i.e. assert the function read-only on this axis.
3. `test_two_classifier_calls_one_tick_dedup_axis_writes` — issue two
   `classify_content` calls back-to-back; assert exactly two `set_axis`
   calls (one per classifier), and assert no intermediate phantom
   `_on_axis_change` fire from `_maybe_swap_renderer`.
4. `test_view_kind_axis_writer_inventory` — uses the same AST scan that
   ILAXIS-1 will codify; serves as readable per-spec evidence (the gate
   is its own regression resistance).

---

## TB4-8 [MED] `BodyPane.mount_static` removes block but doesn't clean `_slow_renderer_classes_by_block`

### Problem

`hermes_cli/tui/tool_panel/_footer.py:227-246`. After Spec 21 TB3-6,
`mount_static` calls `_old_block.complete(...)`, `_old_block.remove()`,
and nulls `parent._block`. `ToolPanel._core.py:268` maintains a
`_slow_renderer_classes_by_block: dict[str, set[type]]` keyed by
`tool_call_id`. `_core.py:356-357` shows the entry is deleted during
normal completion. But `mount_static` (the ERROR-path forced replacement)
does not prune this dict — leaving a stale `tool_call_id` entry for a
block that no longer exists.

### Why it bites

On re-use of the same `tool_call_id` (retried tool call), the stale
slow-renderer set leaks into the next block's renderer selection at
`_footer.py:338`, causing the wrong renderer class to be excluded.
Subtle UX inconsistency: retried tool shows a renderer it should have
graduated out of.

### Fix

Post a `BlockRemoved` message from `mount_static`. Wire `ToolPanel` to
handle it by pruning `_slow_renderer_classes_by_block`.

In `hermes_cli/tui/tool_blocks/_shared.py` (same module as `ImageMounted`
for consistency), add:

```python
class BlockRemoved(Message):
    """Posted by BodyPane.mount_static when a block is forcibly replaced.

    Carries the tool_call_id (or None) so the owning ToolPanel can prune
    its slow-renderer registry.
    """
    def __init__(self, *, tool_call_id: str | None) -> None:
        super().__init__()
        self.tool_call_id = tool_call_id
```

`hermes_cli/tui/tool_panel/_footer.py:227-246` — after `parent._block = None`:

```python
# TB4-8: notify owning panel to prune stale slow-renderer registry entry.
try:
    from hermes_cli.tui.tool_blocks._shared import BlockRemoved
    tc_id = getattr(_old_block, "_tool_call_id", None)
    self.post_message(BlockRemoved(tool_call_id=tc_id))
except Exception:
    _log.exception("TB4-8: BlockRemoved post failed")
```

In `hermes_cli/tui/tool_panel/_core.py`, add an `on_block_removed` handler
that removes the stale entry from `_slow_renderer_classes_by_block`:

```python
def on_block_removed(self, message: "BlockRemoved") -> None:
    """TB4-8: prune slow-renderer registry for the replaced block."""
    tc_id = message.tool_call_id
    if tc_id is not None:
        self._slow_renderer_classes_by_block.pop(tc_id, None)
```

### Tests (3) — `tests/tui/test_tool_blocks_iv.py::TestTB4_8`

1. `test_mount_static_posts_block_removed` — install message recorder;
   call `body_pane.mount_static(widget)`; assert one `BlockRemoved`
   message with the expected `tool_call_id`.
2. `test_tool_panel_clears_slow_renderer_registry_on_block_removed` —
   prime `panel._slow_renderer_classes_by_block = {"tc1": {SomeRenderer}}`;
   deliver `BlockRemoved(tool_call_id="tc1")`; assert key removed.
3. `test_block_removed_with_no_tool_call_id_is_benign` — deliver
   `BlockRemoved(tool_call_id=None)`; assert no KeyError and registry
   unchanged.

---

## TB4-9 [MED] `_do_cycle_kind` builds `ToolPayload` with stale `copy_content` mid-stream

### Problem

`hermes_cli/tui/tool_blocks/_streaming.py:1067,1106`. `copy_content`
(line 1165-1169) returns `_rendered_plain_text` (set only at body swap,
**empty mid-stream**) OR `"\n".join(self._all_plain)`. Mid-stream the
join path runs against `_all_plain`, which is evicted in chunks of 500
at the 10 000 line cap. The classifier sees only the tail.

### Why it bites

Long shell outputs that hit the eviction cap will misclassify on `t`-cycle.
Visible UX inconsistency: same content cycles to different renderers
depending on history-cap state. This is mainly a documentation /
sentinel issue — `_maybe_swap_renderer` is guarded against running
mid-stream anyway (`view.state in (STARTED, STREAMING)` early-return at
line 1049), so the actual harm is limited to a stale classifier hint.

### Fix

Mid-stream cycles already early-return before the swap (line 1049). The
only impact path is the swap-eligible post-stream case where eviction
already happened during the stream. Mark this clearly:

`_streaming.py:copy_content` — add the truncation marker so downstream
consumers know:

```python
def copy_content(self) -> str:
    """Return the plain-text content of the body.

    TB4-9: when history eviction has fired (_history_capped=True), the
    returned string is the TAIL of the stream, not the full output. Callers
    that need full content (classifier seeding, copy-to-clipboard) should
    check `_history_capped` and emit a "(truncated)" sentinel when set.
    """
    rendered = getattr(self, "_rendered_plain_text", "")
    if rendered:
        return rendered
    body = "\n".join(self._all_plain)
    if getattr(self, "_history_capped", False):
        body = f"… (history capped at {self._MAX_HISTORY_LINES} lines)\n{body}"
    return body
```

The prefix is benign for human copy paste and gives the classifier a
strong hint (it sees "…" so any structured-format heuristic recognises
truncation).

### Tests (2) — `tests/tui/test_tool_blocks_iv.py::TestTB4_9`

1. `test_copy_content_prefixes_when_history_capped` — set `_history_capped=True`,
   `_all_plain=["line1","line2"]`; assert `copy_content().startswith("… (history capped")`.
2. `test_copy_content_no_prefix_when_not_capped` — `_history_capped=False`;
   assert prefix absent.

---

## TB4-10 [MED] `_tick_duration` may write to a detached body after `replace_body_widget`

### Problem

`hermes_cli/tui/tool_blocks/_streaming.py:610-621`:

```python
def _tick_duration(self) -> None:
    if self._completed:
        return
    started = getattr(self, "_stream_started_at", None)
    if started is None:
        return
    elapsed_ms = (time.monotonic() - started) * 1000.0
    self._header._elapsed_ms = elapsed_ms
    ...
    self._update_microcopy()
```

`_update_microcopy` calls `_body.set_microcopy(...)`. After
`replace_body_widget` (line 1171-1177) swaps the body, the `_body`
reference may briefly point at a detached widget if a queued
`_tick_duration` fires after the swap but before `_stop_all_managed`
took effect (race window is small but non-zero on slow event loops).

### Why it bites

Microcopy may flicker to a detached widget that is about to be GC'd. No
crash (set_microcopy is best-effort), but visible artifact.

### Fix

`hermes_cli/tui/tool_blocks/_streaming.py:610` — add the standard
`is_mounted` guard:

```python
def _tick_duration(self) -> None:
    if self._completed:
        return
    if not self.is_mounted:  # TB4-10: don't write to detached widgets
        return
    ...
```

### Tests (1) — `tests/tui/test_tool_blocks_iv.py::TestTB4_10`

1. `test_tick_duration_skips_when_unmounted` — set `is_mounted=False` on
   a partially-initialised block; call `_tick_duration`; assert
   `_update_microcopy` NOT called (spy).

---

## TB4-11 [MED] `ChildPanel.compose` omits `_collapsed_strip`

### Problem

`hermes_cli/tui/tool_panel/_core.py:280-293` (ToolPanel.compose) yields
`_collapsed_strip` (assigned on line 281). `hermes_cli/tui/tool_panel/_child.py:39-50`
(ChildPanel.compose) does NOT yield it, and does not even create one.
But ChildPanel inherits action handlers from `_actions.py` mixins that
reference `self._collapsed_strip`.

### Why it bites

When a ChildPanel is collapsed+focused, the collapsed-action affordance
row is missing. Inherited handlers querying `_collapsed_strip` get
`AttributeError`. Either inconsistent UX or silent log noise.

### Fix

Two options; choose option B for surgical scope:

**Option A — yield the strip in ChildPanel.compose** (mirrors ToolPanel):
adds a row that may be visually redundant in compact mode.

**Option B — create the strip but do not yield it, and gate consumers**
on `_collapsed_strip.is_mounted`. Picks up the affordance only if a
future ChildPanel variant decides to yield.

Recommended: **Option B**. ChildPanel is explicitly the compact variant
(`add_class("--compact")` at `_child.py:35`); rendering the action strip
breaks the visual contract.

`hermes_cli/tui/tool_panel/_child.py:39-50` — initialise an unmounted
strip so attribute access does not crash:

```python
def compose(self) -> ComposeResult:
    # TB4-11: create _collapsed_strip but DO NOT yield — ChildPanel is
    # compact-mode and intentionally hides the action affordance row.
    # Inherited handlers must guard `_collapsed_strip.is_mounted`.
    from hermes_cli.tui.tool_panel._footer import _CollapsedActionStrip
    self._collapsed_strip = _CollapsedActionStrip()
    # NB: NOT yielded.
    ...
```

In `_actions.py`, find every `self._collapsed_strip.<x>` call and add
`if self._collapsed_strip.is_mounted: ...` gating.

Audit grep:

```bash
grep -n "_collapsed_strip" hermes_cli/tui/tool_panel/_actions.py hermes_cli/tui/tool_panel/_core.py
```

Each callsite gets the mount guard.

### Tests (3) — `tests/tui/test_tool_blocks_iv.py::TestTB4_11`

1. `test_child_panel_collapsed_strip_attribute_exists` — mount ChildPanel;
   assert `panel._collapsed_strip is not None`.
2. `test_child_panel_collapsed_strip_not_mounted` — assert
   `panel._collapsed_strip.is_mounted is False`.
3. `test_collapsed_strip_consumers_guarded_by_is_mounted` — call
   `_refresh_collapsed_strip` on ChildPanel; assert no AttributeError
   raised.

---

## TB4-12 [MED] Renderer-layer and parser-layer canonicalisation paths drift

### Problem

`hermes_cli/tui/tool_result_parse.py:797-806` (`web_result_v4`) strips
MCP prefix via `_parse_mcp_name`. `body_renderers/browser_navigate.py:52-55`
and `body_renderers/browser_snapshot.py:113-119` each maintain their
own MCP-name handling. Three independent canonicalisation paths
(`_parse_mcp_name` + `strip_mcp_prefix` + suffix-match) for one piece of
data.

### Why it bites

Maintenance trap. Already evident: TB4-4 (BrowserConsoleRenderer was
missed in the renderer-side sweep).

### Fix

Settle every browser renderer on the same idiom: import `strip_mcp_prefix`
from `tool_category` and use it inside `can_render`. This is what TB4-4
already requires for BrowserConsoleRenderer; finish the sweep here.

| File | Current | After |
|---|---|---|
| `browser_navigate.py:30-32,52-55` | local `_strip_mcp_prefix` wrapping `_canonical_strip_mcp_prefix`; lowercases | Keep (already correct) |
| `browser_snapshot.py:113-119` | `name.endswith(f"__{tok}")` suffix-match | Replace with `strip_mcp_prefix(...).lower() in _SNAPSHOT_SUFFIX_TOKENS` |
| `browser_console.py:42` | exact-match | Replace with `strip_mcp_prefix(...).lower() in _CONSOLE_TOOLS` (TB4-4 patch) |

`hermes_cli/tui/body_renderers/browser_snapshot.py:113-119`:

```python
from hermes_cli.tui.tool_category import strip_mcp_prefix

@classmethod
def can_render(cls, cls_result, payload) -> bool:
    name = strip_mcp_prefix(getattr(payload, "tool_name", "") or "").lower()
    return name in _SNAPSHOT_SUFFIX_TOKENS
```

After this sweep all three browser renderers use the identical pattern,
and ILMCP-1 (below) can enforce it.

### Tests (3) — `tests/tui/test_tool_blocks_iv.py::TestTB4_12`

1. `test_browser_snapshot_can_render_uses_strip_mcp_prefix` — mock
   `strip_mcp_prefix` to return `"sentinel"`; pass
   `tool_name="mcp__x__sentinel"`; assert `can_render` returned True
   because the function consulted strip_mcp_prefix (gate against
   reverting to suffix-match).
2. `test_all_browser_renderers_use_same_canonicalisation` — read
   `can_render` source via `inspect.getsource`; assert
   `"strip_mcp_prefix"` substring present in all three (browser_navigate,
   browser_snapshot, browser_console).
3. `test_parser_and_renderer_canonicalisation_consistent` — for each of
   `["mcp__a__browser_navigate", "mcp__b__browser_snapshot",
   "mcp__c__browser_console"]`, assert `_parse_mcp_name(...).tool_short`
   equals the value the renderer's `can_render` would compute.

---

## TB4-13 [MED] `_render_compact_body` swallows `_block` detach state without restoring it on TRACE tier

### Problem

`hermes_cli/tui/tool_panel/_footer.py:281-304`. `_render_compact_body` does
`self.query("*").remove()` which detaches `self._block`. `_mount_body_with_deadline:325-328`
guards COMPACT → DEFAULT by re-mounting the block. But COMPACT → TRACE
takes the renderer-build path at line 343-352 without remounting `_block`.
Mid-stream density cycle through COMPACT → TRACE → DEFAULT leaves the
block detached during TRACE; `_flush_pending` then calls
`self._body.query_one(CopyableRichLog)` on a detached body, raising
NoMatches.

### Why it bites

`_flush_retry` counter increments; after `_FLUSH_MAX_RETRIES` the block
flips to `_broken=True`. Long-stream mid-cycle scrubbing breaks the body.

### Fix

`_mount_body_with_deadline:321-328` — extend the re-attach branch to ALL
non-COMPACT tiers, not just the implicit DEFAULT:

```python
def _mount_body_with_deadline(self, tier: "object") -> None:
    from hermes_cli.tui.tool_panel.layout_resolver import _clamp_for_tier
    # TB4-13: restore the block if it was detached by _render_compact_body,
    # regardless of which tier we're entering. Mid-stream cycles
    # COMPACT → TRACE → DEFAULT must always re-attach before the renderer
    # tries to query the body.
    if self._block is not None and not getattr(self._block, "is_attached", True):
        self.query("*").remove()
        self.mount(self._block)
        # Streaming blocks own their renderer state; do not mount a separate
        # renderer widget on top.
        if not getattr(self._block, "_completed", True):
            return
    renderer = self._renderer
    ...
```

The `_completed` check preserves the existing behaviour for terminated
blocks: they are still allowed to swap to renderer-driven body. Only the
streaming path re-attaches the block and bails out before the renderer
mount.

### Tests (3) — `tests/tui/test_tool_blocks_iv.py::TestTB4_13`

1. `test_compact_to_trace_reattaches_streaming_block` — mid-stream block;
   apply COMPACT then TRACE; assert `block.is_attached is True` after.
2. `test_compact_to_default_reattaches_streaming_block` — regression
   check that the existing COMPACT → DEFAULT path still works.
3. `test_compact_to_trace_completed_block_uses_renderer` — completed
   block; apply COMPACT then TRACE; assert renderer-built widget is
   mounted (block may stay detached because rendering is renderer-driven).

---

## TB4-14 [MED] `_refresh_visibility` reads `_block._completed` after `_block` has been nulled

### Problem

`hermes_cli/tui/tool_panel/_footer.py:537-552`. After TB3-6
(`mount_static` at line 240-243 nulls `parent._block`), the
`getattr(getattr(self, "parent", None), "_block", None)` lookup returns
None. The chained `getattr(_block, "_completed", True) is False` then
evaluates to `True is False` → False → the streaming-gate early-return
does not fire → footer is shown. This is the desired ERROR-state behaviour
(show footer with err details) but happens to be correct only by accident
of the `getattr` default.

### Why it bites

The FH-3 comment at line 538 says "streaming gate". The gate now passes
for ERROR panels for the wrong reason; tests that asserted "footer
suppressed during streaming" still pass but no longer encode why.
Documentation/clarity smell that bites the next maintainer.

### Fix

Make the streaming gate explicit. Add an `_is_streaming` flag on
FooterPane that is set/cleared by the panel-level axis watcher (the one
added in TB4-2). Replace the implicit `_block._completed` lookup with
the explicit flag.

`hermes_cli/tui/tool_panel/_footer.py:513-521` — add to `__init__`:

```python
self._is_streaming: bool = False
```

`_refresh_visibility:537-552`:

```python
def _refresh_visibility(self) -> None:
    # FH-3 / TB4-14: streaming gate. Set by panel axis watcher
    # (see ToolPanel._on_view_axis_change) on state STARTED/STREAMING entry;
    # cleared on COMPLETING/ERROR/CANCELLED/DONE.
    if self._is_streaming:
        self.styles.display = "none"
        return
    if self._density == DensityTier.TRACE:
        ...
```

In `ToolPanel._on_view_axis_change` (added in TB4-2), extend the handler
to set/clear `_is_streaming`:

```python
def _on_view_axis_change(self, view, axis, old, new) -> None:
    if axis != "state":
        return
    from hermes_cli.tui.services.tools import ToolCallState
    if self._footer_pane is not None:
        self._footer_pane._is_streaming = new in (
            ToolCallState.STARTED, ToolCallState.STREAMING,
        )
    # ... TB4-2 unlock logic ...
```

### Tests (3) — `tests/tui/test_tool_blocks_iv.py::TestTB4_14`

1. `test_footer_hidden_when_is_streaming` — set `footer._is_streaming=True`;
   call `_refresh_visibility`; assert `footer.styles.display == "none"`.
2. `test_footer_visible_after_streaming_completes` — flip from STREAMING
   to COMPLETING via axis watcher; assert `_is_streaming` cleared and
   visibility recomputed.
3. `test_footer_visible_for_error_panel` — flip to ERROR; assert
   `_is_streaming = False` (ERROR is terminal) and footer can be visible.

---

## TB4-15 [MED] `_dismiss_skeleton` does not deregister timer entries from `_managed_timers`

### Problem

`hermes_cli/tui/tool_blocks/_streaming.py:389-391` registers
`_skeleton_pulse_timer` via `self._register_timer(...)`. `_dismiss_skeleton:428-431`
stops the timer and nulls the attribute but does NOT remove the entry
from `_managed_timers`. Across density cycles + skeleton re-arms (TB4-13
path scenarios), `_managed_timers` grows unbounded with stopped entries.

### Why it bites

Slow memory growth on long sessions with many tool blocks. Latent.

### Fix

Add a `_deregister_timer(old)` helper on `ManagedTimerMixin` and call it
from `_dismiss_skeleton`. The helper finds and removes the entry without
a replacement.

In the mixin (`hermes_cli/tui/managed_timer_mixin.py` or wherever it
lives — find via grep):

```bash
grep -rln "class ManagedTimerMixin\|_managed_timers" hermes_cli/tui/
```

Add:

```python
def _deregister_timer(self, timer: "Timer | None") -> None:
    """TB4-15: remove a timer entry from _managed_timers without replacement.

    Use when a timer is stopped early (e.g. one-shot fired, skeleton
    dismissed) and there is no successor. _replace_timer requires a real
    new timer; this helper does not.
    """
    if timer is None:
        return
    try:
        timer.stop()
    except Exception:  # il-ex-1-exempt: timer may already be stopped; deregister is idempotent
        pass
    self._managed_timers = [
        e for e in self._managed_timers if e.get("timer") is not timer
    ]
```

`_streaming.py:_dismiss_skeleton:428-431`:

```python
pulse = getattr(self, "_skeleton_pulse_timer", None)
if pulse is not None:
    # TB4-15: deregister, don't just stop
    self._deregister_timer(pulse)
    self._skeleton_pulse_timer = None
```

Same change for `_skeleton_timer` at line 425-427.

### Tests (2) — `tests/tui/test_tool_blocks_iv.py::TestTB4_15`

1. `test_dismiss_skeleton_removes_pulse_from_managed_timers` — register
   pulse timer; call `_dismiss_skeleton`; assert pulse timer not in
   `_managed_timers`.
2. `test_dismiss_skeleton_removes_skeleton_timer_from_managed_timers` —
   same for the dismiss-arm timer.

---

## TB4-16 [LOW] `RendererKind` cycle is six steps; no microcopy hint explains the expansion

### Problem

`hermes_cli/tui/body_renderers/__init__.py:29-39`. After Spec 21 TB3-13
added JSON/TABLE/LOG, `list(RendererKind)` produces
`DIFF, CODE, PLAIN, JSON, TABLE, LOG`. Six steps. Documentation only.

### Fix

Add docstring on `_do_cycle_kind` describing the full cycle order.
Mention TB3-13 expansion.

`hermes_cli/tui/tool_blocks/_streaming.py:_do_cycle_kind` — prepend:

```python
def _do_cycle_kind(self) -> None:
    """Cycle through RendererKind values: DIFF → CODE → PLAIN → JSON → TABLE → LOG → DIFF.

    TB3-13 expanded the cycle from 3 to 6 kinds. Press `t` repeatedly to
    advance; `Shift+T` reverts to the auto-classified kind. The HintBar
    shows the current override; no extra microcopy is needed because the
    six-step cycle is documented in the binding table.
    """
```

### Tests (1) — `tests/tui/test_tool_blocks_iv.py::TestTB4_16`

1. `test_renderer_kind_cycle_order` — `list(RendererKind)` == expected
   six-tuple in expected order. Regression guard.

---

## TB4-17 [LOW] `BrowserSnapshotRenderer._count_nodes` runs on `None` snapshot

### Problem

`hermes_cli/tui/body_renderers/browser_snapshot.py:190` — for the
success path with `snapshot=None`, the code still calls
`_count_nodes(snapshot or {})` even though `_count_nodes` already handles
None via `if not isinstance(node, dict) or not node`. Pure waste.

### Fix

Short-circuit. `browser_snapshot.py:190`:

```python
node_count = _count_nodes(snapshot) if snapshot else 0
```

### Tests (1) — `tests/tui/test_tool_blocks_iv.py::TestTB4_17`

1. `test_summary_line_none_snapshot_no_count_nodes_call` — mock
   `_count_nodes`; assert NOT called when `snapshot=None`.

---

## TB4-18 [LOW] `StallLevelChanged` not re-exported from `tool_blocks/__init__.py`

### Problem

`hermes_cli/tui/tool_blocks/_streaming.py:169-170` defines
`StreamingToolBlock.StallLevelChanged` (inner Message class). External
consumers must `from .._streaming import StreamingToolBlock` and access
`StreamingToolBlock.StallLevelChanged` — fine in practice, but the
re-export pattern in `__init__.py` is incomplete.

### Fix

Option A — re-export. `hermes_cli/tui/tool_blocks/__init__.py:72-...`
extend `__all__` with `"StallLevelChanged"`:

```python
StallLevelChanged = StreamingToolBlock.StallLevelChanged

__all__ = [
    ...
    "StallLevelChanged",  # TB4-18
]
```

Option B — document the deep-import expectation in a docstring at the
top of `tool_blocks/__init__.py`. Pick Option A if any consumer outside
`tool_blocks/` subscribes; B otherwise. Audit:

```bash
grep -rn "StallLevelChanged" hermes_cli/tui/ tests/
```

If grep shows non-test external subscribers, do Option A; else Option B.

### Tests (1) — `tests/tui/test_tool_blocks_iv.py::TestTB4_18`

1. `test_stall_level_changed_reexport_or_documented` —
   `import hermes_cli.tui.tool_blocks as tb`; either
   `assert hasattr(tb, "StallLevelChanged")` (Option A) OR
   `assert "StallLevelChanged" in tb.__doc__` (Option B).

---

## § Invariant gate ILAXIS-1 (new) — single-writer per view axis

### Intent

`view.kind` and `view.user_kind_override` are managed axes; AXIS-V2
declared one writer per axis. The gate enforces this declaratively by
AST-walking `hermes_cli/tui/` and counting:

1. `set_axis(view, "kind", ...)` — exactly one call site outside
   `services/tools.py`.
2. `set_axis(view, "user_kind_override", ...)` — wrapped only by
   `set_user_kind_override` (in `services/tools.py`); zero external
   call sites.
3. Direct `view.kind = ...` and `view.user_kind_override = ...`
   assignments — zero outside `services/tools.py` and the
   `il-axis-1-exempt: test-stub` callsite in `_completion.py`
   (SimpleNamespace fallback).
4. `_kind_override` attribute on `StreamingToolBlock` (block-local
   mirror, TB4-5) — zero references in `hermes_cli/tui/tool_blocks/`.

### Placement

New `class TestILAXIS1Gate` in `tests/tui/test_invariants.py`. Mirrors
the structure of `TestILANSI1` / `TestILCFT1Gate`.

### Implementation sketch

```python
class TestILAXIS1Gate:
    """ILAXIS-1: view-axis single-writer invariant (TB4-5, TB4-7).

    Each managed axis on ToolCallViewState has exactly one writer site
    outside services/tools.py.
    """

    _OWNER = "hermes_cli/tui/services/tools.py"
    _EXEMPT_TAG = "il-axis-1-exempt"

    def _walk_tui(self) -> "Iterator[tuple[str, ast.AST, list[str]]]":
        root = _PROJECT_ROOT / "hermes_cli" / "tui"
        for py in root.rglob("*.py"):
            rel = py.relative_to(_PROJECT_ROOT).as_posix()
            if rel == self._OWNER:
                continue
            if "/__pycache__/" in rel or rel.endswith("_test.py"):
                continue
            src = py.read_text()
            try:
                tree = ast.parse(src)
            except SyntaxError:
                continue
            yield rel, tree, src.splitlines()

    def _is_exempt(self, src_lines: list[str], lineno: int) -> bool:
        if lineno - 1 >= len(src_lines):
            return False
        return self._EXEMPT_TAG in src_lines[lineno - 1]

    def test_set_axis_kind_has_at_most_one_external_writer(self):
        writers = []
        for rel, tree, lines in self._walk_tui():
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                fname = (
                    func.attr if isinstance(func, ast.Attribute)
                    else func.id if isinstance(func, ast.Name)
                    else None
                )
                if fname not in {"set_axis", "_set_axis"}:
                    continue
                # Expect (view, "kind", value)
                if len(node.args) < 2:
                    continue
                axis_arg = node.args[1]
                if not (isinstance(axis_arg, ast.Constant) and axis_arg.value == "kind"):
                    continue
                if self._is_exempt(lines, node.lineno):
                    continue
                writers.append(f"{rel}:{node.lineno}")
        assert len(writers) == 1, (
            f"ILAXIS-1: expected exactly 1 external writer of view.kind, "
            f"found {len(writers)}: {writers}"
        )

    def test_set_axis_user_kind_override_zero_external_writers(self):
        # set_user_kind_override is the only allowed writer (in services/tools.py
        # which is excluded by _walk_tui). Direct set_axis(...,"user_kind_override",...)
        # outside services/tools.py is a violation.
        # ... same AST walk, axis name "user_kind_override", assert empty ...

    def test_no_direct_assignment_to_view_kind(self):
        for rel, tree, lines in self._walk_tui():
            for node in ast.walk(tree):
                if not isinstance(node, ast.Assign):
                    continue
                for tgt in node.targets:
                    if not isinstance(tgt, ast.Attribute):
                        continue
                    if tgt.attr != "kind":
                        continue
                    # Heuristic: tgt.value is a Name "view" or "vs" or "_vs".
                    val = tgt.value
                    if not (isinstance(val, ast.Name) and val.id in {"view", "vs", "_vs", "_view"}):
                        continue
                    if self._is_exempt(lines, node.lineno):
                        continue
                    raise AssertionError(
                        f"ILAXIS-1: direct view.kind = ... at {rel}:{node.lineno} "
                        f"(use set_axis or add # il-axis-1-exempt tag)"
                    )

    def test_no_kind_override_attribute_in_tool_blocks(self):
        # TB4-5: _kind_override removed from StreamingToolBlock.
        for rel, tree, lines in self._walk_tui():
            if not rel.startswith("hermes_cli/tui/tool_blocks/"):
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.Attribute):
                    continue
                if node.attr != "_kind_override":
                    continue
                if self._is_exempt(lines, node.lineno):
                    continue
                raise AssertionError(
                    f"ILAXIS-1: _kind_override survived removal at {rel}:{node.lineno}; "
                    f"TB4-5 removes the block-local mirror — use view.user_kind_override"
                )
```

### Exemption tag

`# il-axis-1-exempt: <reason>` on the SAME line as the call/assignment.
Exemptions expected:

- `tool_panel/_completion.py:364` — `view.kind = result` test-stub
  fallback for SimpleNamespace views without `_watchers`.
- `services/tools.py` — owner module, excluded by `_OWNER` constant.

---

## § Invariant gate ILMCP-1 (new) — MCP suffix-match completeness in body_renderers/

### Intent

Every `can_render(...)` classmethod in `hermes_cli/tui/body_renderers/`
that gates on `payload.tool_name` must use `strip_mcp_prefix` (or
`parse_mcp_name`) before comparison, OR carry an
`# il-mcp-1-exempt: <reason>` tag.

This is the gate that would have caught TB4-4 (BrowserConsoleRenderer)
during the MNAV-1 sweep.

### Placement

New `class TestILMCP1Gate` in `tests/tui/test_invariants.py`.

### Implementation sketch

```python
class TestILMCP1Gate:
    """ILMCP-1: every can_render() gating on tool_name must canonicalise
    MCP names (TB4-4, TB4-12).
    """

    _TARGET_DIR = "hermes_cli/tui/body_renderers"
    _EXEMPT_TAG = "il-mcp-1-exempt"
    _CANONICAL_FUNCS = frozenset({
        "strip_mcp_prefix", "_strip_mcp_prefix",
        "parse_mcp_name", "_parse_mcp_name",
    })

    def _walk_body_renderers(self):
        root = _PROJECT_ROOT / self._TARGET_DIR
        for py in root.rglob("*.py"):
            if py.name.startswith("_") and py.name not in {"_grammar.py", "_frame.py", "_result_filter.py"}:
                continue  # private helpers, skip
            rel = py.relative_to(_PROJECT_ROOT).as_posix()
            src = py.read_text()
            tree = ast.parse(src)
            yield rel, tree, src.splitlines()

    def _can_render_funcs(self, tree):
        """Yield FunctionDef nodes named 'can_render'."""
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "can_render":
                yield node

    def _gates_on_tool_name(self, func: ast.FunctionDef) -> bool:
        """Return True if the body references payload.tool_name (any form)."""
        for node in ast.walk(func):
            if isinstance(node, ast.Attribute) and node.attr == "tool_name":
                return True
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "tool_name"
            ):
                return True
            # getattr(payload, "tool_name", ...)
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "getattr"
                and len(node.args) >= 2
                and isinstance(node.args[1], ast.Constant)
                and node.args[1].value == "tool_name"
            ):
                return True
        return False

    def _uses_canonical_func(self, func: ast.FunctionDef) -> bool:
        for node in ast.walk(func):
            if isinstance(node, ast.Call):
                fname = (
                    node.func.attr if isinstance(node.func, ast.Attribute)
                    else node.func.id if isinstance(node.func, ast.Name)
                    else None
                )
                if fname in self._CANONICAL_FUNCS:
                    return True
        return False

    def _is_exempt(self, lines: list[str], func: ast.FunctionDef) -> bool:
        # Tag may be on the def line OR on any line in the body.
        start, end = func.lineno - 1, func.end_lineno or func.lineno
        return any(
            self._EXEMPT_TAG in lines[i]
            for i in range(start, min(end, len(lines)))
        )

    def test_every_can_render_canonicalises_mcp_names(self):
        violations = []
        for rel, tree, lines in self._walk_body_renderers():
            for func in self._can_render_funcs(tree):
                if not self._gates_on_tool_name(func):
                    continue
                if self._uses_canonical_func(func):
                    continue
                if self._is_exempt(lines, func):
                    continue
                violations.append(f"{rel}:{func.lineno}")
        assert not violations, (
            f"ILMCP-1: can_render() gates on tool_name without "
            f"strip_mcp_prefix/parse_mcp_name and no # {self._EXEMPT_TAG} tag:\n"
            + "\n".join(violations)
        )
```

### Expected exemptions

`MCPBodyRenderer.can_render` (`streaming.py:718-720`) gates on
`payload.category`, not `payload.tool_name`. The
`_gates_on_tool_name` check excludes it naturally; no tag needed.

`PlainBodyRenderer.can_render` and similar catch-alls always return False
or True without inspecting `tool_name` — also naturally excluded.

If any renderer truly needs exact-match (e.g. a wrapper that handles only
the un-prefixed direct call form), add `# il-mcp-1-exempt: <reason>` on
the `def can_render` line.

---

## § Convergence criteria

Land all of:

1. TB4-1..18 production fixes implemented; the fix-sketches above are the
   contract (no fence-sitting on Option A vs Option B except where
   explicitly listed — pick the recommended option).
2. `tests/tui/test_tool_blocks_iv.py` green: ~40 new test stubs across
   18 finding-classes (see counts in each section).
3. `tests/tui/test_invariants.py::TestILAXIS1Gate` and `TestILMCP1Gate`
   green. Each gate fails on the current `main` (verify by running
   before producer fixes) and passes after producer fixes.
4. `t` / `T` / `Shift+T` manual smoke: pressing `t` repeatedly on a
   completed MCP browser_console panel cycles through all six
   RendererKind values without resync drift; pressing `T` reverts and
   the body actually re-renders to the auto-classified kind.
5. Manual smoke on `mcp__browser__browser_console` and
   `mcp__playwright__browser_console`: pane shows level-tinted console
   output (TB4-4 verification). Retry on a failed shell call releases
   the err-body lock (TB4-2 verification).

The gate suite is the regression-resistance layer for v5. If a v5 audit
finds an axis multi-writer or a missed MCP suffix-match, that means a
gate regressed — not that the audit found a new issue.

---

## § Test plan summary

| Section | Count | Class |
|---|---|---|
| TB4-1 | 4 | TestTB4_1 |
| TB4-2 | 5 | TestTB4_2 |
| TB4-3 | 3 | TestTB4_3 |
| TB4-4 | 4 | TestTB4_4 |
| TB4-5 | 5 | TestTB4_5 |
| TB4-6 | 3 | TestTB4_6 |
| TB4-7 | 4 | TestTB4_7 |
| TB4-8 | 3 | TestTB4_8 |
| TB4-9 | 2 | TestTB4_9 |
| TB4-10 | 1 | TestTB4_10 |
| TB4-11 | 3 | TestTB4_11 |
| TB4-12 | 3 | TestTB4_12 |
| TB4-13 | 3 | TestTB4_13 |
| TB4-14 | 3 | TestTB4_14 |
| TB4-15 | 2 | TestTB4_15 |
| TB4-16 | 1 | TestTB4_16 |
| TB4-17 | 1 | TestTB4_17 |
| TB4-18 | 1 | TestTB4_18 |
| **Subtotal (tool_blocks_iv)** | **51** | |
| ILAXIS-1 | 4 | TestILAXIS1Gate (in test_invariants.py) |
| ILMCP-1 | 1 | TestILMCP1Gate (in test_invariants.py) |
| **Total** | **56** | |

Test file: `tests/tui/test_tool_blocks_iv.py` plus two new classes
appended to `tests/tui/test_invariants.py`.

Estimated runtime: ~3-5s total. Heaviest cases (TB4-1 pilot scroll
assertion, TB4-13 mid-stream tier cycle) require partial Textual
mounts; use `App.run_test` harness with bounded `wait_for_idle`. No
`@work(thread=True)` workers exercised — all timer paths use
`set_timer` with monkeypatched immediate-fire fixtures.

---

## Implementation order

**Phase 1 — gates first** (so producer fixes land against live signal):

1. ILAXIS-1 added (failing on `main` — proves coverage).
2. ILMCP-1 added (failing on `main` because of TB4-4).

**Phase 2 — HIGH fixes** in dependency order:

3. TB4-5 (drop `_kind_override` from block) — touches `_streaming.py`.
4. TB4-3 (`_do_kind_revert` triggers swap) — sits on top of TB4-5.
5. TB4-7 (single writer for `view.kind`) — touches `_completion.py`.
6. TB4-2 (err-body unlock wired to axis watcher) — depends on
   TB4-7's view-state-aware infrastructure being live.
7. TB4-14 (`_is_streaming` flag) — extends TB4-2's watcher.
8. TB4-1 (`SkipAction` for `copy_json`).
9. TB4-4 (`BrowserConsoleRenderer` suffix-match).
10. TB4-6 (null `_render_timer` after `complete`).

**Phase 3 — MED fixes:**

11. TB4-12 (renderer-layer canonicalisation sweep).
12. TB4-13 (`_mount_body_with_deadline` re-attach for TRACE).
13. TB4-8 (`BlockRemoved` message + ToolPanel handler in `_core.py`).
14. TB4-15 (`_deregister_timer` helper, skeleton dismiss).
15. TB4-10 (`_tick_duration` is_mounted guard).
16. TB4-9 (`copy_content` truncation marker).
17. TB4-11 (`ChildPanel` collapsed strip).

**Phase 4 — LOW fixes:**

18. TB4-16 (docstring).
19. TB4-17 (short-circuit).
20. TB4-18 (re-export / docstring).

Rationale: gates Phase 1 first → producer fixes generate the expected
signal. HIGHs in dependency chain order so each lands against a stable
base. Manual smoke at end of Phase 2 and Phase 3 catches integration
drift before LOWs.

---

## Invariant gates (new + widened)

| Gate | State | Change in this spec |
|---|---|---|
| ILAXIS-1 (`test_invariants.py::TestILAXIS1Gate`) | New | Single-writer assertion for `view.kind` / `view.user_kind_override` axes; `_kind_override` attribute removal check |
| ILMCP-1 (`test_invariants.py::TestILMCP1Gate`) | New | Every `can_render()` gating on `tool_name` uses `strip_mcp_prefix` / `parse_mcp_name` or carries `# il-mcp-1-exempt` tag |

These gates are the contract surface for the v5 audit. If a future
audit re-discovers TB4-5 or TB4-7-class drift, that means ILAXIS-1
regressed (someone added a new direct `view.kind =` write or restored
`_kind_override`). If it re-discovers TB4-4-class drift, ILMCP-1
regressed.

---

## Notes / caveats

- **`SkipAction` import.** Textual exposes `SkipAction` from
  `textual.actions` (Textual 8.x). Confirm at impl time; if the import
  path drifts, raise `ActionError` and catch in the action dispatcher
  instead.
- **`_managed_timers` shape.** The fix sketch for TB4-15 assumes the
  mixin stores entries as objects with a `.timer` attribute. If the
  shape is `(timer, name)` tuples, adapt the list-comp accordingly.
  Read the mixin source before implementing.
- **`SubAgentPanel` registry keys.** TB4-8's handler needs the actual
  keying scheme (`tool_call_id` vs `gen_index` vs both). Confirm by
  reading `sub_agent_panel.py:_notify_child_complete` and the
  `_child_panels` initialisation.
- **AST walker performance.** ILAXIS-1 and ILMCP-1 each walk
  `hermes_cli/tui/**/*.py`. Both gates parse every file twice — share a
  module-level `_AST_CACHE` if test suite slowdown becomes measurable.
