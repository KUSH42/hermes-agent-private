# Spec TDB-E: Lifecycle & Resource Leaks
**Status:** IMPLEMENTED  
**Refs:** tui_audit_report.md §H-ST-8, H-AN-1, H-AN-3, H-AN-5, H-TB-3, H-TB-7, H-WO-8

---

## Problem

Seven resource-leak patterns across animation, tool blocks, streaming, and widgets:

1. **H-AN-1** — `TTEWidget` has no `on_unmount`; the `@work(thread=True)` TTE worker is never cancelled. Worker loop already guards via `self.is_mounted` and clears `_done_event` in `finally`, so risk is a one-frame window rather than indefinite deadlock, but the missing lifecycle method still leaks worker state when the widget is removed mid-play.

2. **H-AN-3** — `AnimationClock.tick` evicts subscribers after 5 consecutive failures. Infrastructure for an `on_evict` callback already exists on `_ClockSubscription` (`handle._on_evict`), but `AnimationClock.subscribe()` does not expose it as a kwarg, and no current call site assigns one post-construction. Result: animation freezes silently after 5 failures.

3. **H-AN-5** — `SDFBaker.bake` swallows all exceptions and logs at `logger.warning("...", exc_info=True)` (sdf_morph.py:112). Severity is wrong (this is an unexpected exception, not a recoverable warning) and the split between "I caught it" and "baker.failed probe" hides full impact from operators.

4. **H-TB-3** — When a tool block transitions to `ToolCallState.REMOVED`, `_arm_settled_timer()` is called identically to `DONE/ERROR/CANCELLED`. If the block unmounts before the 600ms timer fires, `_on_settled_timer` accesses `_omission_bar_top_mounted` and queries `CopyableRichLog` on a detached widget.

5. **H-TB-7** — `tool_blocks/_streaming.py:on_unmount` stops `_remove_adopted_timer` without nulling it. `_remove_adopted` itself nulls the field when it fires (line 1041), so this is only a stale reference, not a crash vector, but the asymmetry violates the "null after stop" convention used elsewhere in the file.

6. **H-ST-8** — TGP (Kitty graphics protocol) image-delete sequences in `inline_prose.py:303` write to `sys.stdout` (Textual-captured) instead of `sys.__stdout__`. Delete sequences are swallowed; allocated Kitty image IDs leak until app exit.

7. **H-WO-8** — `widgets/output_panel.py::evict_old_turns` calls `child.remove()` on a `MessagePanel` without calling teardown on its `_response_engine`. Active engines hold strong references to live DOM widgets (the active `StreamingCodeBlock`, the `_tracked_prose_log` identity, the `_mount_media_callback`). Eviction creates a leak.

---

## Success Criteria

- `TTEWidget.on_unmount` cancels the TTE worker and sets `_done_event`; callers waiting on `_done_event` are unblocked on widget removal.
- `AnimationClock.subscribe()` accepts `on_evict: Callable[[], None] | None = None` and assigns it to `handle._on_evict`. All current subscription sites are reviewed and updated.
- `SDFBaker.bake` uses `logger.exception("SDF bake failed")` on failure (logger name is `logger`, not `_log`).
- `StreamingToolBlock._arm_settled_timer` skips REMOVED (no settled animation for archived blocks) and guards with `is_mounted` to prevent timer arming on a detached widget; `_on_settled_timer` guards with `is_mounted` at entry.
- `_remove_adopted_timer` is nulled after `.stop()` in `on_unmount`.
- TGP delete sequences write to `sys.__stdout__` (matching the render path at `inline_prose.py:249`).
- `ResponseFlowEngine.teardown()` exists and releases strong references (`_active_block`, `_tracked_prose_log`, `_mount_media_callback`, `_prose_callback`, `_emoji_registry`, `_emitted_media_urls`). `evict_old_turns` calls it before `child.remove()`. `MessagePanel.on_unmount` calls it too as a defensive fallback.
- Targeted test suites green.

---

## Issues Catalogue

### E-1 (MED) — TTEWidget missing on_unmount
**File:** `hermes_cli/tui/widgets/tte_widget.py`  
**Problem:** `_run_animation` is `@work(thread=True, exclusive=True)`. `stop()` exists but is never called from a lifecycle method. Worker loop guards via `self.is_mounted` and `finally` clears `_done_event`, so deadlock window is bounded. Still: missing `on_unmount` leaks worker state and the `_done_event` clear may not fire if TTE library blocks across a teardown frame.  
**Fix:**
```python
def on_unmount(self) -> None:
    self.stop()  # sets _stop_flag; idempotent
    if hasattr(self, "_done_event"):
        self._done_event.set()  # unblock any caller awaiting completion
    super().on_unmount()
```
Verify `stop()` is idempotent (does not raise if called twice). If not, add a guard.  
**Test:** `test_tte_widget_unmount_unblocks_done_event` — mount TTEWidget, start animation, unmount; assert `_done_event.is_set()` within 500ms. Why: a caller awaiting `_done_event` would hang indefinitely after widget removal.

### E-2 (MED) — AnimationClock.subscribe lacks on_evict kwarg
**File:** `hermes_cli/tui/animation.py:334` (`def subscribe`) and `:298, :304` (`_ClockSubscription.__slots__` / init).  
**Problem:** Eviction path (lines 401-405) already calls `handle._on_evict()` if set, but `subscribe()` signature has no way to pass it. Callers would have to assign post-hoc (`handle._on_evict = cb`), which no current site does.  
**Fix:** Extend signature:
```python
def subscribe(
    self,
    divisor: int,
    callback: Callable[[], None],
    *,
    on_evict: "Callable[[], None] | None" = None,
) -> _ClockSubscription:
    ...  # existing body
    handle._on_evict = on_evict
    return handle
```
**Subscription sites to review (no behavioural change required unless callsite wants notification):**

| File:line | Caller | Action |
|---|---|---|
| `animation.py:499` | `PulseMixin._pulse_timer` | leave as-is (no on_evict needed; pulse freeze is benign visual nit) |
| `drawbraille_overlay.py:949` | `DrawbrailleOverlay._anim_handle` | leave as-is (overlay is decorative) |
| `completion_list.py:238` | `_shimmer_timer` | leave as-is |
| `widgets/status_bar.py:485` | `_shimmer_timer` | leave as-is |
| `widgets/status_bar.py:777` | `_streaming_anim_timer` | **pass `on_evict=self._on_streaming_anim_evicted`**; on evict, log warning + clear the visible streaming indicator so users don't think a stream is alive. |
| `widgets/renderers.py:672` | blink-timer `_blink_timer` | leave as-is |

The intent is: the *infrastructure* must work end-to-end, but only one callsite (`status_bar` streaming indicator) is user-visible enough to warrant an actual notification handler. Other sites get the kwarg-default `None`.  
**Test:** `test_anim_clock_eviction_notifies_subscriber` — subscribe with `on_evict=cb` and a callback that raises 5 times; assert `cb` was called once. Why: validates the wiring from subscribe→eviction→callback.

### E-3 (LOW) — SDFBaker.bake log severity is `warning` for unexpected exception
**File:** `hermes_cli/tui/sdf_morph.py:112`  
**Problem:** `logger.warning("_SDFBaker.bake: glyph baking failed; splash will fall back", exc_info=True)`. Traceback IS captured (exc_info=True), but severity should be `exception` because this is an unexpected failure, not a recoverable warning. The original spec wording ("no traceback") was inaccurate; the real fix is severity-only.  
**Fix:** Change `logger.warning(...)` to `logger.exception("_SDFBaker.bake: glyph baking failed; splash will fall back")` — `logger.exception` automatically attaches the active traceback. (Logger name in this file is `logger`, not `_log`.)  
**Test:** No new test; log severity change only. Verify with `pytest tests/tui/test_drawille_v2.py` (no regression).

### E-4 (HIGH) — REMOVED state arms settled timer; no is_mounted guard
**Files:** `hermes_cli/tui/tool_blocks/_streaming.py:1018-1022` (REMOVED branch), `:1053-1057` (`_arm_settled_timer`), `:1070-1076` (`_on_settled_timer`).  
**Problem:** `set_block_state(ToolCallState.REMOVED)` calls `self._arm_settled_timer()` (no args). Method signature is `def _arm_settled_timer(self) -> None:` with a hardcoded `set_timer(0.6, self._on_settled_timer)`. Neither it nor `_on_settled_timer` checks `is_mounted`. If the block unmounts in the 600ms window, `_on_settled_timer` queries detached DOM.  
**Fix:** Two changes to existing methods. Do NOT add a `delay` parameter — keep the existing signature.

```python
# set_block_state — REMOVED branch (replace existing 4 lines)
elif new_state == ToolCallState.REMOVED:
    # DA-C + TDB-E E-4: REMOVED is terminal AND the block is about to be archived;
    # skip the settled timer entirely. _was_generated cleared so adoption flash does not fire.
    self._was_generated = False
    return

# _arm_settled_timer — add is_mounted guard at entry
def _arm_settled_timer(self) -> None:
    if not self.is_mounted:
        return  # TDB-E E-4: do not arm timer on detached widget
    self._settled = False
    self._cancel_settled_timer()
    self._settled_timer = self.set_timer(0.6, self._on_settled_timer)  # il-timer-exempt: ...

# _on_settled_timer — add is_mounted guard at entry
def _on_settled_timer(self) -> None:
    if not self.is_mounted:
        return  # TDB-E E-4: widget may have been removed during 600ms delay
    self._settled = True
    self._settled_timer = None
    if getattr(self, "_omission_bar_top_mounted", False) or getattr(self, "_omission_bar_bottom_mounted", False):
        self._refresh_omission_bars()
```

**Test:** `test_removed_block_no_settled_timer_crash` — set block to REMOVED then unmount; assert `_settled_timer is None` (REMOVED skips arming) and `_on_settled_timer()` is safe to call on unmounted widget (returns without raising). Why: REMOVED blocks are archived; a 600ms timer firing on detached DOM crashes the app.

### E-5 (LOW) — _remove_adopted_timer not nulled after stop
**File:** `hermes_cli/tui/tool_blocks/_streaming.py` `on_unmount`/`_remove_adopted` region.  
**Problem:** `on_unmount` stops `_remove_adopted_timer` without nulling. `_remove_adopted` nulls it when it fires (line 1041), so this is a stale-reference leak, not a crash vector, but it diverges from the convention used by `_cancel_settled_timer`.  
**Fix:**
```python
if self._remove_adopted_timer is not None:
    self._remove_adopted_timer.stop()
    self._remove_adopted_timer = None
```
**Test:** Covered by `test_tool_blocks.py` regression run; no new test required.

### E-6 (HIGH) — TGP delete sequences write to wrong stdout
**File:** `hermes_cli/tui/inline_prose.py:298-306` (`_drop_entry`)  
**Problem:** Current code writes the inline escape literal `f"\x1b_Ga=d,d=I,i={entry.image_id},q=2\x1b\\"` to `sys.stdout`, which Textual captures. The render path at line 249 already uses the `sys.__stdout__` fallback pattern. Delete sequences are swallowed; Kitty image IDs leak until app exit.  
**Fix:** Apply the same pattern. Keep the inline escape literal (no `renderer.delete_sequence` exists in this module).
```python
def _drop_entry(self, key: tuple) -> None:
    entry = self._entries.pop(key, None)
    if entry and entry.image_id:
        out = sys.__stdout__ if sys.__stdout__ is not None else sys.stdout
        try:
            # il-osc-exempt: detached — InlineImageCache has no app reference; best-effort eviction write
            out.write(f"\x1b_Ga=d,d=I,i={entry.image_id},q=2\x1b\\")
            out.flush()
        except Exception:
            logger.debug("InlineImageCache: kitty delete-image write failed", exc_info=True)
```
**Test:** `test_tgp_delete_uses_dunder_stdout` — patch `sys.__stdout__` and `sys.stdout` as distinct mock objects; call `_drop_entry`; assert `sys.__stdout__.write` was called and `sys.stdout.write` was NOT. Why: Textual captures `sys.stdout`; only `sys.__stdout__` reaches the terminal so the delete escape actually evicts the image ID.

### E-7 (HIGH) — evict_old_turns skips response_engine teardown; engine has no teardown method
**Files:**
- `hermes_cli/tui/response_flow.py:784` (`class ResponseFlowEngine`) — must add `teardown()`.
- `hermes_cli/tui/widgets/output_panel.py:459-471` (`evict_old_turns`).
- `hermes_cli/tui/widgets/message_panel.py:373-374` (existing `on_mount`; we add `on_unmount`).

**Problem:** `evict_old_turns` calls `child.remove()` on `MessagePanel`. Each `MessagePanel` holds `_response_engine` (set in `on_mount` at line 380). The engine holds strong refs to: `_active_block` (StreamingCodeBlock), `_tracked_prose_log` (CopyableRichLog identity), `_mount_media_callback`, `_prose_callback`, `_emoji_registry`, `_emitted_media_urls`, plus the buffered `_log_texts`/`_log_plains` lists. Removing the panel without dropping these references leaks every widget the engine touched.

**Fix — Part A: add `teardown()` to ResponseFlowEngine** (insert near other lifecycle methods):
```python
def teardown(self) -> None:
    """Release strong references to DOM widgets and callbacks.

    Idempotent. Sets _detached=True so any late-arriving process_line/flush call
    becomes a no-op.
    """
    self._detached = True
    self._active_block = None
    self._tracked_prose_log = None
    self._mount_media_callback = None
    self._prose_callback = None
    self._emoji_registry = None
    self._pending_heading = None
    self._emitted_media_urls.clear()
    self._log_texts.clear()
    self._log_plains.clear()
    self._cite_entries.clear()
    self._cite_order.clear()
    self._footnote_defs.clear()
```

Existing methods that consume engine state (`process_line`, `flush`, `feed`) must short-circuit when `self._detached` is True. Inspect each and add a guard at entry:
```python
if self._detached:
    return
```
**Verified at HEAD (`response_flow.py`):** `feed` (line 1450), `process_line` (line 1872), and `flush` (line 2152) already guard with `if self._detached: return`. No new guard work required for these three methods. Implementer must still grep for any *other* engine-state-consuming methods added since this spec was written and add the guard if missing.

**Fix — Part B: evict_old_turns** (`widgets/output_panel.py:459-471`):
```python
def evict_old_turns(self) -> None:
    """Remove MessagePanel+UserMessagePanel pairs beyond ``_EVICTION_THRESHOLD``."""
    from .message_panel import MessagePanel, UserMessagePanel
    turn_children: list[Widget] = []
    for child in self.children:
        if isinstance(child, (MessagePanel, UserMessagePanel)):
            turn_children.append(child)
    max_keep = self._MAX_TURNS * 2
    if len(turn_children) <= max_keep:
        return
    to_remove = turn_children[: len(turn_children) - max_keep]
    for child in to_remove:
        engine = getattr(child, "_response_engine", None)
        if engine is not None:
            try:
                engine.teardown()
            except Exception:
                _log.debug("evict_old_turns: engine teardown failed for %r", child, exc_info=True)
        try:
            child.remove()
        except Exception:
            _log.debug("evict_old_turns: remove failed for %r", child, exc_info=True)
```

The `_log.debug("evict_old_turns: remove failed", exc_info=True)` line **subsumes spec TDB-I issue I-2**. After E-7 lands, I-2 is implemented and must be marked DONE.

**Fix — Part C: MessagePanel.on_unmount** (`widgets/message_panel.py`, add after existing `on_mount`):

The existing comment on line 373 reads `# il-super-chain-1-exempt: pre-existing leaf widget; parent has no on_mount/on_unmount to chain`. This exemption justified the *missing* `super().on_mount()` call on the *on_mount* method only. Adding `on_unmount` is a new method that DOES call `super().on_unmount()`, so it needs no exemption tag of its own.

**Important:** The IL-super-chain gate matches the literal substring `il-super-chain-1-exempt:` (see `tests/tui/test_invariants.py:4873`). Do NOT rename the token (e.g. to `il-super-chain-1-exempt-on-mount-only:`) — the substring match would fail and the gate would silently flag on_mount. Keep the exact token; narrow the reason text instead.

Update the exemption reason text (keep token verbatim), then add the new method:
```python
# il-super-chain-1-exempt: pre-existing leaf widget; parent has no on_mount to chain (on_unmount below calls super)
def on_mount(self) -> None:
    ...  # existing body unchanged

def on_unmount(self) -> None:
    engine = getattr(self, "_response_engine", None)
    if engine is not None:
        try:
            engine.teardown()
        except Exception:
            logger.debug("MessagePanel.on_unmount: engine teardown failed", exc_info=True)
    super().on_unmount()
```

(Verify logger name in `message_panel.py` — use the existing module logger.)

**Test:** `test_evict_calls_engine_teardown` — mount MessagePanel with a mock `_response_engine`, trigger `evict_old_turns()` past threshold, assert `engine.teardown.assert_called_once()`. Why: an evicted MessagePanel that retains a live engine leaks every widget the engine still references; this test prevents silent regression. Plus `test_response_flow_engine_teardown_idempotent` — call `engine.teardown()` twice; assert no exception, all refs are None/empty.

---

## Cross-spec note: overlap with TDB-I I-2

E-7's `evict_old_turns` fix contains the exact `_log.debug("evict_old_turns: remove failed", exc_info=True)` change that spec TDB-I I-2 proposes. After E-7 ships, I-2 is implemented. Implementation order in this combined worktree: E-7 first, then I-2 is verified-complete (no-op). Update spec TDB-I to mark I-2 STALE / DONE-BY-E-7.

---

## Implementation Order

1. E-6 (TGP stdout — one-line critical fix)
2. E-5 (null timer after stop — one-line fix)
3. E-3 (SDFBaker log severity — one-line fix)
4. E-4 (REMOVED skip + is_mounted guards — three small edits)
5. E-1 (TTEWidget on_unmount)
6. E-7 Part A (`ResponseFlowEngine.teardown` + `_detached` guards)
7. E-7 Part B (evict_old_turns) — closes I-2
8. E-7 Part C (MessagePanel.on_unmount + exemption rescope)
9. E-2 (AnimClock.subscribe kwarg + status_bar streaming evict handler)

---

## Tests Required

| Test | File | Key assertion (WHY) |
|---|---|---|
| `test_tte_widget_unmount_unblocks_done_event` | `tests/tui/test_anim_engines_new.py` | `_done_event.is_set()` within 500ms after unmount — caller awaiting it must not deadlock |
| `test_anim_clock_eviction_notifies_subscriber` | `tests/tui/test_animation.py` | `on_evict` callback invoked once after 5 callback failures — silent animation freeze is a user-visible regression we must surface |
| `test_removed_block_no_settled_timer_crash` | `tests/tui/test_tool_blocks.py` | REMOVED state does NOT arm settled timer; `_on_settled_timer` on unmounted block returns without exception — settled timer firing on archived DOM is a crash vector |
| `test_tgp_delete_uses_dunder_stdout` | `tests/tui/test_inline_media.py` | `sys.__stdout__.write` called, `sys.stdout.write` not — Textual captures stdout so only `__stdout__` reaches the terminal to actually evict the image ID |
| `test_evict_calls_engine_teardown` | `tests/tui/test_tool_body_renderer_regression.py` | `engine.teardown()` called once before `child.remove()` — eviction without teardown leaks every widget the engine references |
| `test_response_flow_engine_teardown_idempotent` | `tests/tui/test_tool_body_renderer_regression.py` | teardown is idempotent; `_detached=True` makes subsequent `process_line/flush` no-op — late-arriving callbacks after eviction must not raise |
