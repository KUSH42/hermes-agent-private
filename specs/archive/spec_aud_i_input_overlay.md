# Input + Overlay — Correctness Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** M-IC-2, M-IC-3, M-IC-4, M-IC-5, M-IC-8, M-IC-10, M-AS-3
**Test file:** `tests/tui/test_aud_i_input_overlay.py`
**Estimated tests:** 22

---

## Summary

Seven medium-priority issues in the input widget and overlay layer. M-IC-2 cancels an in-flight middle-click paste without stopping its subprocess. M-IC-3 leaves `_focus_caller` populated after overlay dismiss, preventing GC of the calling widget. M-IC-4 leaves `_overlay_commands_only` set when the completion overlay finds no candidates. M-IC-5 `_dym_timer` callbacks fire for stale generations after a rebind. M-IC-8 has no test verifying the stale-token `--modal` class is cleaned up. M-IC-10 swallows all exceptions in `_rev_apply_match` instead of the narrow expected type. M-AS-3 spinner cache doesn't detect widget identity change at the same DOM id.

---

## M-IC-2 — `_on_paste` clears paste lock without stopping in-flight middle-click

### Problem

`hermes_cli/tui/input/widget.py:867-869` — the Ctrl+V paste handler `_on_paste` unconditionally resets `_paste_in_flight = False` before reading the paste content. If a middle-click subprocess is still running (its `_handle_paste_result` hasn't fired), clearing the lock here orphans that subprocess result: when it eventually fires, `_handle_paste_result` will execute but the input widget has already committed a different paste.

### Fix

Track which source set the lock so `_handle_paste_result` (the middle-click subprocess callback) can detect cancellation and no-op. Add a per-instance `_paste_source: str | None` field initialised in `__init__` next to `_paste_in_flight` (line 195) with values `None`, `"middleclick"`, or `"clipboard"`:

```python
# widget.py __init__ (next to existing _paste_in_flight init at line 195)
self._paste_source: str | None = None
```

Update the middle-click path (around line 305) to tag the lock:

```python
if self._paste_in_flight:
    return
self._paste_in_flight = True
self._paste_source = "middleclick"
safe_run(...)
```

Update `_handle_paste_result` (line 315) to detect cancellation:

```python
def _handle_paste_result(self, out: str) -> None:
    was_cancelled = self._paste_source != "middleclick"  # Ctrl+V or terminal-paste flipped source
    self._paste_in_flight = False
    self._paste_source = None
    if was_cancelled:
        _log.debug("middle-click paste result discarded: cancelled by overriding paste")
        return
    if not self.is_mounted or self.disabled:
        return
    self.insert_text(out)
```

Update `_on_paste` (line 867) to declare its own source and override middle-click cleanly:

```python
async def _on_paste(self, event: events.Paste) -> None:
    # Terminal paste overrides any in-flight middle-click; flip source so the
    # middle-click subprocess callback (when it eventually fires) becomes a no-op.
    self._paste_source = "clipboard"
    self._paste_in_flight = False  # DA-F C4: explicit cancellation of middle-click
    # ... existing body unchanged ...
```

The Ctrl+V/terminal-paste path does not need to re-arm `_paste_in_flight` because `_on_paste` is synchronous from the event loop's perspective — the existing code does not lock during the paste body, only during the middle-click subprocess.

### Tests (3)

- `test_on_paste_clears_middleclick_lock` — `_paste_in_flight=True`, `_paste_source="middleclick"`, Ctrl+V; asserts lock cleared and new paste committed
- `test_middleclick_result_discarded_after_ctrl_v` — simulate Ctrl+V overriding an in-flight middle-click; assert middle-click `_handle_paste_result` call is a no-op
- `test_on_paste_with_no_lock_proceeds_normally` — `_paste_in_flight=False`; Ctrl+V succeeds without assertion error

---

## M-IC-3 — `_focus_caller` not cleared after overlay dismiss

### Problem

`hermes_cli/tui/overlays/_modal_mixin.py:142-167` — the shared `_restore_focus_to()` helper on `ModalOverlayMixin` reads `self._focus_caller` and returns it (or a HermesInput fallback), but never assigns `self._focus_caller = None`. Callers (`SessionOverlay`, `ConfigOverlay`, `ReferenceModal`, plus the base `dismiss_overlay()` flow at `_modal_mixin.py:120`) therefore leave a stale reference after dismiss. `InterruptOverlay` does clear correctly via `interrupt.py:528-529` (it captures `restore_target = self._focus_caller; self._focus_caller = None` before re-entering the focus chain), and the rest of the overlay tree should match that pattern.

A stale `_focus_caller` ref prevents GC of the calling widget. On remount cycles it can deliver focus to the wrong widget.

### Fix

Add a `finally:` clause inside `_restore_focus_to()` in `_modal_mixin.py` so the field is unconditionally cleared after the helper has returned its target. Because the helper returns the widget rather than calling `focus()` itself, the clear happens at the end of the method just before `return`:

```python
def _restore_focus_to(self) -> Widget | None:
    caller = self._focus_caller
    try:
        if caller is not None:
            try:
                if caller.is_mounted:
                    return caller
            except Exception:  # il-ex-1-exempt: swallow
                _log.debug(
                    "_restore_focus_to: is_mounted check on caller %r failed; treating as unmounted",
                    caller, exc_info=True,
                )
        try:
            from hermes_cli.tui.input.widget import HermesInput
            return self.app.query_one(HermesInput)
        except Exception:  # il-ex-1-exempt: swallow
            return None
    finally:
        self._focus_caller = None
```

No per-overlay edits are required for `SessionOverlay` / `ConfigOverlay` / `ReferenceModal` — they call the centralised helper. `InterruptOverlay` already clears the field manually before invoking the helper, so the new clear in `finally` is a no-op for it.

### Tests (4)

- `test_session_overlay_clears_focus_caller_on_dismiss` — open and dismiss SessionOverlay; assert `_focus_caller is None`
- `test_config_overlay_clears_focus_caller_on_dismiss` — same for ConfigOverlay
- `test_reference_modal_clears_focus_caller_on_dismiss` — same for ReferenceModal
- `test_focus_caller_cleared_even_if_focus_raises` — `focus()` raises; assert `_focus_caller is None` via finally

---

## M-IC-4 — `_overlay_commands_only` not reset on subcommand early-return paths

### Problem

`hermes_cli/tui/input/_history.py:521-523, 537-539` — `_show_subcommand_completions` is invoked from `_autocomplete.py:62` only after the SLASH_COMMAND branch (which calls `_set_overlay_mode(slash_only=True)` at `_autocomplete.py:134` and sets `_overlay_commands_only=True`). On the success path, line 542 explicitly calls `_set_overlay_mode(slash_only=False)`, resetting the flag. But the two early-return paths at lines 521-523 (no subcommands registered for `key`) and 537-539 (filtered candidates empty) call `_apply_assist(self, AssistKind.NONE)` only.

The teardown side of `_apply_assist(NONE)` (in `widget.py:494-495`) invokes `_hide_completion_overlay()` only when the *current* assist is `OVERLAY`. During typing of `/foo bar`, the prior `_show_slash_completions` call leaves the widget in `assist=OVERLAY` with `_overlay_commands_only=True`. The first early-return through `_show_subcommand_completions` does flip via `_hide_completion_overlay` (which resets `_overlay_commands_only=False` at `_path_completion.py:96`). However, if the assist had already settled back to `NONE` between calls (e.g. via debounced trigger transitions), the teardown branch is skipped and `_overlay_commands_only` survives as `True`. Subsequent keypresses then see `_overlay_commands_only=True` and route Up/Down to dismiss rather than navigate.

### Fix

Add an explicit reset in each early-return branch of `_show_subcommand_completions` before calling `_apply_assist(NONE)`. Use the canonical mutator `self._set_overlay_mode(slash_only=False)` to keep the CSS `--slash-only` class in sync:

```python
if not options:
    self._set_overlay_mode(slash_only=False)  # type: ignore[attr-defined]
    _apply_assist(self, AssistKind.NONE)
    return
# ... fragment filter ...
if not candidates:
    self._set_overlay_mode(slash_only=False)  # type: ignore[attr-defined]
    _apply_assist(self, AssistKind.NONE)
    return
```

Apply to both early-return paths (no `options` at line 521; no `candidates` at line 537). Do not modify the success path at line 542 — it already calls `_set_overlay_mode(slash_only=False)` for the same reason.

### Tests (3)

- `test_commands_only_reset_on_empty_candidates` — trigger `_show_subcommand_completions` with no candidates; assert `_overlay_commands_only is False`
- `test_commands_only_reset_on_no_match` — trigger with candidates that don't match; assert reset
- `test_commands_only_true_during_active_completion` — trigger with valid candidates; assert `_overlay_commands_only is True` while overlay is open

---

## M-IC-5 — `_dym_timer` callback fires for stale generation

### Problem

`hermes_cli/tui/input/_autocomplete.py:119-127` — `_maybe_show_dym_hint` is scheduled via `set_timer` and reads `self._dym_candidates` at callback time. When the user types quickly, a new timer is set before the old one fires. The old callback fires and overwrites the current hint with stale results. The existing cancel-before-rebind is present but the callback itself doesn't check if it's still the current generation.

### Fix

Introduce a generation counter. Capture the generation at schedule time; skip if stale at callback time:

```python
self._dym_generation = getattr(self, "_dym_generation", 0) + 1
_gen = self._dym_generation

def _show_hint() -> None:
    if self._dym_generation != _gen:
        return  # stale generation
    # ... existing show logic

if self._dym_timer:
    self._dym_timer.stop()
self._dym_timer = self.set_timer(DYM_DELAY, _show_hint)
```

### Tests (3)

- `test_stale_timer_callback_discarded` — call `_update_autocomplete` to schedule a DYM timer (capture `_gen = self._dym_generation`), then call `_update_autocomplete` again with a different fragment (increments `_dym_generation`), then directly invoke `_maybe_show_dym_hint`; assert `app._flash_hint` was called at most once and that the *latest* fragment's hint string was used
- `test_current_generation_callback_fires` — schedule a DYM timer for fragment `"frgmnt"`; without further updates, invoke `_maybe_show_dym_hint`; assert `app._flash_hint` was called with the matching `"Did you mean:"`/`"Unknown command:"` payload
- `test_rapid_typing_shows_last_hint_only` — schedule three DYM timers via three successive `_update_autocomplete` calls with fragments `"a"`, `"ab"`, `"abc"`; invoke the captured callbacks for all three (in order); assert `app._flash_hint` is called exactly once and with the `"abc"`-derived hint

---

## M-IC-8 — No test for stale `--modal` CSS cleanup in `heal_stale_modal_entries`

### Problem

`hermes_cli/tui/services/context_menu.py:474-518` — `heal_stale_modal_entries` iterates over the registered overlay classes (`HelpOverlay, UsageOverlay, CommandsOverlay, WorkspaceOverlay, SessionOverlay, ConfigOverlay, ToolPanelHelpOverlay, ContextMenu`) and pops any widget that has `--modal` but lacks `--visible` — i.e. a stale modal-stack entry whose CSS class survived an asymmetric dismiss (e.g. `remove_class("--visible")` without `dismiss_overlay()`). A grep of `tests/tui/` for `heal_stale_modal_entries` returns zero callers, so the regression surface is uncovered: a future refactor could silently break the heal path and leave `--modal` lingering, blocking HermesInput focus after agent stop.

### Fix

No production code change to the heal logic. Add a tiny docstring line in `heal_stale_modal_entries` pointing at the regression tests below, and add the two tests:

```python
def heal_stale_modal_entries(self) -> None:
    """Pop non-visible overlays that are stuck in the modal stack.

    Regression tests: test_aud_i_input_overlay.TestModalClassCleanup.
    ...
    """
```

### Tests (2)

- `test_heal_stale_modal_entries_clears_stale_modal_class` — construct an app with a `SessionOverlay` instance that has `--modal` set but not `--visible` (simulating an asymmetric dismiss); call `services.context_menu.heal_stale_modal_entries()`; assert the widget no longer has `--modal` (either via `dismiss_overlay()` or the `remove_class` fallback at line 508)
- `test_heal_stale_modal_entries_skips_visible_overlay` — construct an overlay with both `--modal` and `--visible`; call `heal_stale_modal_entries()`; assert the `--modal` class is preserved (heal must not affect actively-visible overlays)

---

## M-IC-10 — `_rev_apply_match` swallows all exceptions on `_resolve_assist` call

### Problem

`hermes_cli/tui/input/_history.py:334-340` — the outer `except Exception:` at line 336 wraps `self._resolve_assist(AssistKind.GHOST, suffix)` and falls back to a raw `self.suggestion = suffix` assignment. The justification comment says "widget not mounted during tests", but `except Exception` also masks `AttributeError` from renamed attributes, `TypeError` from signature drift on `_resolve_assist`, and any future bug in the assist resolver. The same pattern repeats at line 339 around `self.suggestion = suffix`.

The expected failure modes for `_resolve_assist` when the widget is detached are:
- `AttributeError` — `_resolve_assist` mixin not yet bound (early pre-mount)
- `RuntimeError` — `NoActiveAppError` (subclass of `RuntimeError`) raised by `self.app` access during teardown (cf. `tool_blocks/_header.py:276`)

### Fix

Narrow the line 336 handler to the expected types and keep the inner fallback. `NoActiveAppError` lives at the private `textual._context.NoActiveAppError` symbol; catch it via its public base `RuntimeError` to avoid a private-import (see precedent at `drawbraille_overlay.py:705` and `tool_blocks/_header.py:276`):

```python
try:
    self._resolve_assist(AssistKind.GHOST, suffix)  # type: ignore[attr-defined]
except (AttributeError, RuntimeError):  # il-ex-1-exempt: pre-mount or NoActiveAppError teardown — fallback to direct suggestion assignment
    _log.debug("_rev_apply_match: _resolve_assist unavailable; using direct suggestion fallback", exc_info=True)
    try:
        self.suggestion = suffix  # type: ignore[attr-defined]
    except (AttributeError, RuntimeError):  # il-ex-1-exempt: pre-mount fallback — suggestion descriptor not yet bound, intentional_fire_and_forget
        pass
```

The inner fallback is similarly narrowed. Do not modify the line 325 `except Exception` around feedback flash — that block is out of scope (AUD-A territory).

### Tests (3)

- `test_attribute_error_falls_back_to_direct_suggestion` — stub `_resolve_assist` to raise `AttributeError`; assert `suggestion` is assigned via fallback
- `test_runtime_error_falls_back_to_direct_suggestion` — stub `_resolve_assist` to raise `RuntimeError` (NoActiveAppError surrogate); assert fallback path runs
- `test_type_error_not_swallowed` — stub `_resolve_assist` to raise `TypeError` (signature drift); assert it propagates

---

## M-AS-3 — Spinner cache accepts stale widget at same DOM id

### Problem

`hermes_cli/tui/services/spinner.py:63-71` — the cache stored on `app._cached_input_area` (and the parallel `app._cached_spinner_overlay`) is validated only via `is_mounted`. If the input bar is rebuilt and a new widget is mounted at `#input-area`, the old widget can remain `is_mounted == True` for a brief window (Textual unmount is asynchronous and orderings vary under teardown). The cached reference still points to the old widget; subsequent reads — `self.input_bar_width(inp)`, `inp.placeholder = ""`, downstream `focus()` paths — hit the wrong widget. Symptom: stale spinner geometry and placeholder text on the *previous* input widget after a layout rebuild.

### Fix

After the `is_mounted` check on `app._cached_input_area`, perform an identity comparison against a fresh `query_one("#input-area")` result and refresh the cache on mismatch. Use the same `#input-area` selector the existing fallback uses (line 66), not the class `HermesInput`, to avoid changing the lookup contract:

```python
try:
    inp = app._cached_input_area
    if inp is None or not inp.is_mounted:
        inp = app.query_one("#input-area")
        app._cached_input_area = inp
    else:
        try:
            live = app.query_one("#input-area")
            if live is not inp:
                app._cached_input_area = inp = live  # stale ref to replaced widget
        except NoMatches:
            app._cached_input_area = None
            return
    # ... existing _cached_spinner_overlay block unchanged ...
```

The `else` branch adds one `query_one` per tick when the cache is hot. That is cheap (single CSS id lookup) and only runs while the spinner is visible. Do not apply the identity check to `_cached_spinner_overlay` in this spec — that is a separate cache with the same shape but out-of-scope.

### Tests (4)

- `test_cache_updated_when_widget_replaced` — assign `app._cached_input_area = widget_A` (a `Mock` with `is_mounted=True`); stub `app.query_one("#input-area")` to return `widget_B`; call `tick_spinner` (or the extracted identity-check helper); assert `app._cached_input_area is widget_B`
- `test_cache_valid_when_widget_unchanged` — assign `app._cached_input_area = widget_A`; stub `app.query_one("#input-area")` to return the same `widget_A`; call tick; assert `app._cached_input_area is widget_A` and `query_one` was called exactly once for `#input-area`
- `test_cache_cleared_when_widget_unmounted` — assign `widget_A` with `is_mounted=False`; stub `query_one` to return `widget_B`; assert cache becomes `widget_B`
- `test_cache_cleared_when_no_matches_during_identity_check` — assign mounted `widget_A`; stub `query_one("#input-area")` to raise `NoMatches`; assert `app._cached_input_area is None` and tick returns without raising

---

## Implementation order

1. **M-IC-10** — pure exception narrowing; zero risk
2. **M-IC-3** — `_focus_caller` clear; add `finally` to existing helper
3. **M-IC-4** — reset `_overlay_commands_only` in two early-return paths
4. **M-AS-3** — spinner identity check; self-contained service change
5. **M-IC-8** — test-only change; can land any time
6. **M-IC-2** — paste source tracking; touches `_on_paste` and `_handle_paste_result`
7. **M-IC-5** — generation counter; touches `_autocomplete.py` timer path

---

## Test file layout

```python
# tests/tui/test_aud_i_input_overlay.py

class TestPasteSourceTracking:     # 3 tests  (M-IC-2)
class TestFocusCallerCleared:      # 4 tests  (M-IC-3)
class TestCommandsOnlyReset:       # 3 tests  (M-IC-4)
class TestDymGenerationGuard:      # 3 tests  (M-IC-5)
class TestModalClassCleanup:       # 2 tests  (M-IC-8)
class TestRevApplyMatchNarrow:     # 3 tests  (M-IC-10)
class TestSpinnerCacheIdentity:    # 4 tests  (M-AS-3)
# Total: 22 tests
```

All tests use direct unit instantiation or `types.SimpleNamespace` stubs. DOM-requiring tests use `run_test` with a minimal app; overlay tests mock `query_one`.
