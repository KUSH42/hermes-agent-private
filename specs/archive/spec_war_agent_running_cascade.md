# TUI — watch_agent_running Cascade Reduction Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-02
**Branch base:** `feat/textual-migration`
**Addresses:** Perf audit issue #4 — watch_agent_running fires ~25 DOM queries + duplicate overlay signals + deferred-eligible work on the critical path
**Test file:** `tests/tui/test_war_cascade.py`
**Estimated tests:** 12

---

## Summary

`watch_agent_running` is the hot path that runs twice per agent turn (on start and on stop). The current implementation makes **~25 DOM queries** synchronously on the event loop, fires `DrawbrailleOverlay.signal("complete")` **twice** on the False path (duplicate query + call), queries `OutputPanel` **twice in the True branch** within one execution path (lines 1490 and 1592), runs `_sync_workspace_polling_state()` **twice** on the True path (once directly at line 1499, once re-triggered through `_lc_dismiss_info_overlays` on the `on_turn_start` hook), and puts work that is not timing-critical (`evict_old_turns`, `rebuild_browse_anchors`, `HistorySearchOverlay.TurnCompleted`) synchronously on the turn boundary instead of deferring it past the layout pass.

None of these cause visible bugs; they add 1–3 ms of unnecessary synchronous work at turn start/stop and inflate the Textual reactive queue. Each issue below is independent and can be reviewed/reverted individually.

---

## WAR-1 — Duplicate DrawbrailleOverlay.signal("complete") on False path

### Problem

`watch_agent_running(False)` fires `DrawbrailleOverlay.signal("complete")` twice. The first call is at lines 1504–1508 with the import alias `_DO`; the second at lines 1526–1531 with the unaliased name `DrawbrailleOverlay`. Both perform `query_one(DrawbrailleOverlay)` and call `.signal("complete")`.

```python
# hermes_cli/tui/app.py:1503-1531
else:
    # Signal complete when agent stops
    try:
        from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay as _DO
        self.query_one(_DO).signal("complete")          # ← first
    except Exception:
        pass
    ...
    # v2 heat injection: signal turn complete
    try:
        from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay
        ov = self.query_one(DrawbrailleOverlay)
        ov.signal("complete")                           # ← duplicate
    except Exception:
        pass
```

The second block is labelled "v2 heat injection" and was added when heat signals were introduced; the first block predates it and was never removed. Both call the same method on the same widget.

### Fix

Remove the first block (lines 1503–1508). Keep the second block as the canonical signal site because it stores the result in `ov` (making it usable if further `ov.*` calls are needed in future) and its comment is accurate ("v2 heat injection").

```python
# DELETE lines 1503-1508:
#   try:
#       from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay as _DO
#       self.query_one(_DO).signal("complete")
#   except Exception:
#       pass
```

### Tests

- `test_war1_signal_complete_fires_once` — mock `DrawbrailleOverlay.signal`; transition `agent_running` False; assert `signal.call_count == 1` with arg `"complete"`.

---

## WAR-2 — Duplicate query_one(OutputPanel) in the True branch

### Problem

`watch_agent_running` calls `self.query_one(OutputPanel)` in the True branch twice within the same execution path:

| Line | Path | Purpose |
|------|------|---------|
| 1490 | `value=True` branch | `output.reset_turn_capture()` + `output.query_one(_TW).activate()` |
| 1592 | `value=True` branch (after undo guard) | `output.new_message(...)` |

The False branch also has one query at line 1518, but in its own branch — that is fine and not a problem. The issue is the True branch: `query_one` walks the full widget tree on each call. Line 1592 queries independently even though line 1490 already obtained the same widget in the same turn.

### Fix

In the `value=True` branch, hoist `output` before the two separate try-blocks and reuse the reference. Introduce a single local `_output: OutputPanel | None = None` and populate it with the first successful `query_one`; pass it to the second block.

```python
# hermes_cli/tui/app.py — value=True branch, replace current structure:

if value:
    _output: "OutputPanel | None" = None
    try:
        _output = self.query_one(OutputPanel)
        _output.reset_turn_capture()
        try:
            from hermes_cli.tui.widgets.message_panel import ThinkingWidget as _TW
            _output.query_one(_TW).activate()
        except (NoMatches, Exception):
            pass  # ThinkingWidget not yet mounted — activation deferred to on_mount
    except NoMatches:
        pass
    ...
    # Later in the same value=True block (new_message section):
    if _output is not None:
        # (no second query_one — reuse _output from above)
        prev_msg = _output.current_message
        ...
        new_msg = _output.new_message(user_text=self._last_user_input)
        ...
    # else: OutputPanel not mounted — new_message() is skipped
```

The `value=False` branch already queries once and is fine.

**Accepted behavior change:** Under the fix, if `query_one(OutputPanel)` at line 1490 raises `NoMatches`, `_output` stays `None` and the `new_message()` block at line 1592 is also skipped. The current code queries independently at 1592 — so today, `new_message()` can be called even if the line-1490 query failed. In practice this edge case is impossible (`OutputPanel` is either mounted or not within a single event-loop turn), but the change is documented here as an intentional accepted risk.

### Tests

- `test_war2_output_panel_queried_once_on_start` — mock `query_one`; transition `agent_running` True; assert `query_one` called with `OutputPanel` exactly once.
- `test_war2_output_panel_queried_once_on_stop` — same for False; assert also exactly one query.
- `test_war2_new_message_called_when_output_available` — mock `query_one(OutputPanel)` to succeed; mock `reset_turn_capture` to raise `NoMatches` on the inner call; assert `new_message()` is still called (inner failure does not suppress the outer block).

---

## WAR-3 — evict_old_turns and non-critical turn-end work on the synchronous path

### Problem

On `agent_running=False`, three operations run synchronously that are not timing-critical and can safely execute after the current layout pass:

1. **`output.evict_old_turns()`** (line 1522) — evicts oldest turn children from the output panel. Does DOM mutations. Purely cosmetic at the turn boundary; nothing in the same call stack reads the result.
2. **`self._svc_browse.rebuild_browse_anchors()`** (line 1534) — walks all tool blocks to build a navigation list. Only runs when `self.browse_mode` is True (uncommon path). CPU-proportional to output panel size.
3. **`hs.post_message(HistorySearchOverlay.TurnCompleted())`** (line 1539) — refreshes the history search index. Only runs when the overlay is visible. Could run on next tick without user-visible delay.

All three happen before `hooks.fire("on_turn_end_any")`, before `call_after_refresh(widget.focus)`, and before the final `set_hint_phase`. Moving them to `call_after_refresh` pushes them after the layout pass that repaints the turn boundary.

### Fix

Wrap each of the three operations in a `call_after_refresh` lambda:

```python
# 1. evict_old_turns — defer past layout pass
# hermes_cli/tui/app.py:1518-1523
try:
    output = self.query_one(OutputPanel)
    output.flush_live()
    self.call_after_refresh(output.evict_old_turns)   # ← was: output.evict_old_turns()
except NoMatches:
    pass

# 2. rebuild_browse_anchors — defer; only when browse_mode
# hermes_cli/tui/app.py:1533-1534
if self.browse_mode:
    self.call_after_refresh(self._svc_browse.rebuild_browse_anchors)

# 3. HistorySearchOverlay.TurnCompleted — defer; only when overlay visible
# hermes_cli/tui/app.py:1536-1540
try:
    hs = self.query_one(HistorySearchOverlay)
    if hs.has_class("--visible"):
        def _send_turn_completed(widget: HistorySearchOverlay = hs) -> None:
            try:
                widget.post_message(HistorySearchOverlay.TurnCompleted())
            except Exception:  # widget unmounted between now and refresh
                pass
        self.call_after_refresh(_send_turn_completed)
except NoMatches:
    pass
```

`call_after_refresh` is idempotent with respect to ordering — it runs after the compositor flushes the current dirty set, which is the right time for cosmetic DOM work.

### Behavior table

| Operation | Old timing | New timing | User-visible delay? |
|-----------|-----------|-----------|---------------------|
| `evict_old_turns` | sync, before hooks | after layout pass | No — eviction is invisible |
| `rebuild_browse_anchors` | sync | after layout pass | No — browse nav updates 1 frame later |
| `TurnCompleted` message | sync | after layout pass | No — history overlay already repainted by that point |

### Tests

- `test_war3_evict_deferred` — assert `evict_old_turns` not called synchronously in `watch_agent_running`; assert `call_after_refresh` was called with `output.evict_old_turns`.
- `test_war3_browse_anchors_deferred` — set `browse_mode=True`; assert `rebuild_browse_anchors` is deferred.
- `test_war3_turn_completed_deferred` — mock overlay with `has_class("--visible") = True`; assert `call_after_refresh` called (not `post_message` directly).

---

## WAR-4 — _sync_workspace_polling_state called twice on True path

### Problem

`watch_agent_running(True)` calls `_sync_workspace_polling_state()` twice:

1. **Directly** at line 1499: `self._sync_workspace_polling_state()`
2. **Via hook** at line 1501: `self.hooks.fire("on_turn_start")` → `_lc_dismiss_info_overlays` (registered on `on_turn_start` at app.py:1675) → `self._dismiss_all_info_overlays()` → `self._svc_context.dismiss_all_info_overlays()` → `app._sync_workspace_polling_state()` (context_menu.py:412)

```
watch_agent_running(True)
  → _sync_workspace_polling_state()          ← call 1 (line 1499)
  → hooks.fire("on_turn_start")              ← line 1501
    → _lc_dismiss_info_overlays()
      → dismiss_all_info_overlays()
        → app._sync_workspace_polling_state()  ← call 2 (context_menu.py:412)
```

`_sync_workspace_polling_state` checks whether to start/stop a `set_interval` timer. The two calls run sequentially on the same event-loop tick with no intervening state change, so the second call always no-ops — but it still evaluates `_workspace_polling_desired()` and does the `if self._git_poll_h is None` branch check.

Note: the `value=False` branch also calls `_sync_workspace_polling_state()` directly at line 1510. That call is **not** a duplicate — `on_turn_end_any` does not invoke `_lc_dismiss_info_overlays`, so the hook chain does not call it again on False.

### Fix

Remove the direct call at line 1499 from the `value=True` branch. The call inside `dismiss_all_info_overlays` fires moments later via the hook and covers the same state update. Removing line 1499 also preserves the correct ordering: overlay visibility changes from `dismiss_all_info_overlays` may affect `_workspace_polling_desired()`; syncing after the dismiss (via hook) is more accurate than syncing before it (at line 1499).

```python
# hermes_cli/tui/app.py:1499 — DELETE this line in the value=True branch:
self._sync_workspace_polling_state()
```

### Tests

- `test_war4_sync_workspace_once_on_start` — mock `_sync_workspace_polling_state`; do **not** mock `hooks.fire` or `_lc_dismiss_info_overlays` (let the hook chain run so `dismiss_all_info_overlays` fires and calls `_sync_workspace_polling_state`); transition `agent_running` True; assert `_sync_workspace_polling_state.call_count == 1`.
- `test_war4_sync_workspace_once_on_stop` — mock `_sync_workspace_polling_state`; transition `agent_running` False; assert called exactly once (direct call at line 1510 preserved; `on_turn_end_any` hook chain does not call it).

---

## WAR-5 — DrawbrailleOverlay queried twice in value=True branch

### Problem

The `value=True` branch queries `DrawbrailleOverlay` twice:

1. `drawbraille_show_hide(value)` (called unconditionally at line 1478) internally calls `self.app.query_one(_DO)`.
2. `self.query_one(_DO).signal("thinking")` at line 1483 — a second query.

The `drawbraille_show_hide` call already has access to the overlay widget; the subsequent `signal("thinking")` call queries it again independently.

### Fix

Pass the signal through `drawbraille_show_hide` or call `signal` from within it. The simplest approach: add an optional `signal_on_show: str | None = None` parameter to `drawbraille_show_hide`, and call `overlay.signal(signal_on_show)` after each `overlay.show(cfg)` site when the parameter is set.

`drawbraille_show_hide` has two show paths that must both carry the signal:
1. The normal path: `if running and cfg.trigger in ("agent_running", "always")` (line 353).
2. The force-on path: `if app._anim_force == "on"` (line 346) — this path calls `overlay.show(cfg)` and returns early. Without an explicit signal call here, `signal_on_show` is silently dropped when force-on is active.

```python
# hermes_cli/tui/services/spinner.py
def drawbraille_show_hide(self, running: bool, signal_on_show: str | None = None) -> None:
    app = self.app
    try:
        from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay as _DO, _overlay_config
        from hermes_cli.tui.widgets import OutputPanel
        overlay = app.query_one(_DO)
        cfg = _overlay_config()
        if app._anim_force == "on":
            cfg.enabled = True
            overlay.show(cfg)
            if signal_on_show:                      # ← force-on path must also signal
                overlay.signal(signal_on_show)
            return
        if app._anim_force == "off":
            overlay.hide(cfg)
            return
        if running and cfg.trigger in ("agent_running", "always"):
            overlay.show(cfg)
            if signal_on_show:
                overlay.signal(signal_on_show)      # ← normal path
            ...
```

```python
# hermes_cli/tui/app.py:1478-1485 — replace:
self._svc_spinner.drawbraille_show_hide(value)
if value:
    try:
        from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlay as _DO
        self.query_one(_DO).signal("thinking")
    except Exception:
        pass

# with:
self._svc_spinner.drawbraille_show_hide(value, signal_on_show="thinking" if value else None)
# (no separate query_one block needed)
```

### Behavior table

| Condition | Old | New |
|-----------|-----|-----|
| `running=True`, overlay visible, normal trigger | show + signal("thinking") via 2 queries | show + signal("thinking") via 1 query |
| `running=True`, overlay visible, `_anim_force=="on"` | show (force path) + signal("thinking") via 2 queries | show + signal("thinking") via 1 query (force path carries signal) |
| `running=True`, overlay absent | show skipped, signal raises (caught) | show skipped, signal skipped (overlay query raises) |
| `running=False` | hide | hide (`signal_on_show=None`, no signal) |

### Tests

- `test_war5_thinking_signal_via_show_hide` — assert `DrawbrailleOverlay.signal` called with `"thinking"` when `drawbraille_show_hide(True, signal_on_show="thinking")`; assert `query_one` called once (not twice).
- `test_war5_no_signal_on_hide` — assert no signal when `drawbraille_show_hide(False, signal_on_show=None)`.
- `test_war5_force_on_path_carries_signal` — set `app._anim_force = "on"`; call `drawbraille_show_hide(True, signal_on_show="thinking")`; assert `signal` called with `"thinking"` despite force-on early return.

---

## Files Changed

**Modified:**
- `hermes_cli/tui/app.py` — WAR-1 (delete first signal block), WAR-2 (hoist `_output`), WAR-3 (defer three operations), WAR-4 (delete line 1499)
- `hermes_cli/tui/services/spinner.py` — WAR-5 (add `signal_on_show` parameter to `drawbraille_show_hide`, inject signal at both show sites)

---

## Implementation order

Dependencies exist:

1. **WAR-1** — standalone, no deps. Do first (simplest).
2. **WAR-4** — standalone; changes only which line is deleted. Do second.
3. **WAR-5** — changes `drawbraille_show_hide` signature; changes `watch_agent_running` call site. Do third.
4. **WAR-2** — refactors `watch_agent_running` True branch; must be done after WAR-5 since WAR-5 removes a block from the True branch. Do fourth.
5. **WAR-3** — defers three calls in the False branch; no deps on other WAR issues. Can be done in parallel with WAR-2 or after.

---

## What this spec does NOT address

- The `status_phase → watch_status_phase → _update_ui_phase → ui_phase` reactive chain. This is 2 synchronous watcher calls and 2 CSS class mutations — cost is low and Textual coalesces layout passes. Not worth restructuring.
- `hooks.fire("on_turn_end_any")` dispatching to 8+ callbacks. Each callback is lightweight (field clear, flag reset). The `_lc_clear_spinner_label` → `watch_spinner_label` → `status_active_file=""` chain adds one extra reactive write but no DOM queries. Not worth restructuring.
- Caching `query_one` results across turns. The existing `_cached_input_area`/`_cached_spinner_overlay` pattern could be extended to `_cached_output_panel`, but WAR-2 (local variable reuse) achieves the same benefit within a single call without introducing stale-reference risk.
