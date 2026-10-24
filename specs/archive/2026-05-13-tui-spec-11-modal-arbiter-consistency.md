# TUI Spec 11 — Modal arbiter consistency + single Esc pipeline

**Date:** 2026-05-13
**Status:** IMPLEMENTED
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/2026-05-13-tui-deep-audit.md` (WID-2, WID-3, WID-5, WID-7, WID-10, WID-11, WID-12, WID-15)
**Severity:** HIGH (WID-2, WID-3); MED (WID-5, WID-7); LOW for the rest
**Test file:** `tests/tui/test_modal_arbiter_consistency.py`
**Estimated tests:** 9

---

## Summary

The TUI modal-dismiss pipeline is split across two inconsistent channels — `ModalOverlayMixin` BINDINGS (focus-dependent) and a hardcoded overlay tuple in `services/keys.py:267` — with additional gaps in focus-stealing and `_modal_stack` cleanup. This spec unifies all overlay dismiss paths through a single `dismiss_top_modal()` chokepoint on `HermesApp`, fixes `_dismiss_floating_panels` to properly deregister `KeymapOverlay` from the arbiter, adds `self.focus()` to every overlay `show()` / `show_overlay()` so priority bindings fire, collapses the completion overlay on arbiter push, and hardens `InterruptOverlay` queue-cap eviction to unblock callers.

---

## 1. Problem

The TUI has two parallel modal-dismiss pipelines that get out of sync:

1. **`ModalOverlayMixin` BINDINGS** — overlays declare an Esc binding inside the mixin. Fires only when the overlay has focus.
2. **`services/keys.py:267` hardcoded tuple** — keys service iterates a tuple of overlay refs and calls `dismiss()` on whichever is visible.

The two are inconsistent: some overlays show without `self.focus()` (so #1 is inert), and the keys-service tuple omits some overlays (so #2 misses them).

### Findings

- **WID-2 [HIGH]** — `app.py:2307-2311` `_dismiss_floating_panels` directly does `ko.remove_class("--visible")` for `KeymapOverlay`, skipping `dismiss_overlay()` → `pop_modal` not called → `_modal_stack` retains it → `has_focus_capturing_modal()` permanently True → HermesInput silently can't focus.
- **WID-3 [HIGH]** — `KeymapOverlay.show()` (`widgets/overlays.py:446-456`) never calls `self.focus()`. Its priority Esc/F1/q bindings never fire. Keys-service tuple at `:267` does NOT list `KeymapOverlay`. Overlay is undismissable except by re-triggering F1.
- **WID-5 [MED]** — `CompletionOverlay` not registered with modal arbiter; remains visible underneath modal overlays, steals Up/Down/PageUp/PageDown via HermesInput's `_completion_overlay_visible()` checks.
- **WID-7 [MED]** — `MinSizeBackdrop` covers the screen but bypasses arbiter; keys leak to last-focused widget under the cover.
- **WID-10 [LOW]** — HermesInput Esc handler hardcodes overlay tuple; future modal added via the mixin will still rely on the keys-service tuple.
- **WID-11 [LOW]** — `InterruptOverlay._teardown_current` (`overlays/interrupt.py:469-483`): `pop_modal` is wrapped in `try/except Exception` then focus restoration is in a separate `try/except`. Because both are `except Exception`, any exception from `pop_modal` is caught and swallowed, but if future code runs between the two blocks (e.g. a new statement is added between them), or if the except clause itself raises, focus restoration is skipped. The fix is to restructure as `try/except` + `finally` so focus restoration is unconditionally executed.
- **WID-12 [LOW]** — `ReferenceModal.show_overlay`, `ConfigOverlay.show_overlay`, `KeymapOverlay.show` don't `self.focus()` → priority bindings inert (root cause of the dual pipeline).
- **WID-15 [LOW]** — `InterruptOverlay` queue cap drops payload without calling `on_resolve` → agent awaiter hangs.

## 2. Fix

### Core fix — single arbiter
Add to `HermesApp`:
```python
def dismiss_top_modal(self) -> bool:
    """Dispatch Esc to the top focus-capturing modal. Returns True if dismissed."""
    top = self.top_modal()
    if top is None:
        return False
    try:
        top.dismiss_overlay()
    except Exception:  # il-ex-1-exempt: overlay may be in inconsistent state; log and report failure
        logger.debug("dismiss_top_modal: dismiss_overlay raised for %r", top, exc_info=True)
        return False
    return True
```

`logger` is the module-level logger in `app.py` (not `_log` — see MOD-R1..R5 memory note).

Have `services/keys.py:267` Esc handler call `self.app.dismiss_top_modal()` instead of iterating a hardcoded tuple. Delete the entire `for _cls in (...)` loop (lines 267-275) AND the `HistorySearchOverlay` block (lines 277-284). `HistorySearchOverlay` IS a `ModalOverlayMixin` overlay (`widgets/overlays.py:485`) and DOES call `push_modal` in `open_search()`, so it is already registered in `_modal_stack` and handled by `dismiss_top_modal()`.

After deletion, the Esc handler in `keys.py` starts with:
```python
if key == "escape":
    if self.app.dismiss_top_modal():
        event.prevent_default()
        return
    # ... continue to agent interrupt, browse-mode, etc.
```

### WID-2
`app.py:2307-2311` — replace `ko.remove_class("--visible")` with `ko.dismiss_overlay()` (consistent with `hs.action_dismiss()` directly above).

### WID-3, WID-12
Every overlay's `show_overlay()` / `show()` must call `self.focus()` after `add_class("--visible")`. Widgets with `can_focus = True` but no `self.focus()` call are already focusable but never become focused. Three sites:

- `KeymapOverlay.show` (`widgets/overlays.py:446`) — add `self.focus()` after `self.add_class("--modal", "--visible")` at line 455.
- `ConfigOverlay.show_overlay` (`overlays/config.py:227`) — add `self.focus()` after `self.add_class("--modal", "--visible")`.
- `ReferenceModal.show_overlay` (`overlays/reference.py:95`) — add `self.focus()` after `self.add_class("--visible")`.

`ReferenceModal.show_overlay` is the base for `HelpOverlay`, `UsageOverlay`, `CommandsOverlay`, `WorkspaceOverlay`, and `SessionOverlay`; adding it once to the base covers all subclasses.

After `self.focus()`, the mixin's BINDINGS handle Esc unconditionally; `dismiss_top_modal` in keys-service is a belt-and-braces for cases where focus is stolen away mid-session.

### WID-5
On `push_modal`, the app must collapse any active completion overlay before the new modal becomes visible. `_resolve_assist` is a method on `HermesInput`, not on `HermesApp`. The hook goes inside `HermesApp.push_modal`, after the stack append, using a lazy import:

```python
def push_modal(self, overlay: object) -> None:
    # ... existing stack logic ...
    self._modal_stack.append(overlay)
    # WID-5: collapse completion overlay so it does not show under a modal
    try:
        from hermes_cli.tui.input_widget import HermesInput as _HI
        from hermes_cli.tui.input._assist import AssistKind
        inp = self.query_one(_HI)
        if inp.assist is not AssistKind.NONE:
            inp._resolve_assist(AssistKind.NONE)
    except Exception:  # il-ex-1-exempt: best-effort; HermesInput may not be mounted yet
        logger.debug("push_modal: could not collapse completion overlay", exc_info=True)
```

`query_one(_HI)` raises `NoMatches` if `HermesInput` is not mounted (e.g. during tests); the bare `except Exception` catches it safely with a debug log.

### WID-7
`MinSizeBackdrop` (`min_size_overlay.py`) has `can_focus = False`. It covers the whole screen but does not register with the arbiter, so underlying widgets receive key events through it.

Fix: call `self.app.push_modal(self)` in `MinSizeBackdrop.show()` (or equivalent show method) and `self.app.pop_modal(self)` in its dismiss/hide path. The predecessor is suppressed via `--modal-suppressed` as normal.

`has_focus_capturing_modal()` in `app.py:687-697` does NOT check `can_focus` on widgets — it exempts only `WorkspaceOverlay` instances. `MinSizeBackdrop` is NOT a `WorkspaceOverlay`, so pushing it onto `_modal_stack` would make `has_focus_capturing_modal()` return True and block `HermesInput.can_focus`. This is wrong: the backdrop doesn't steal keyboard focus.

Therefore `has_focus_capturing_modal()` must also be updated to exempt `MinSizeBackdrop`:

```python
def has_focus_capturing_modal(self) -> bool:
    from hermes_cli.tui.overlays.reference import WorkspaceOverlay
    from hermes_cli.tui.min_size_overlay import MinSizeBackdrop
    _NON_FOCUS_CAPTURING = (WorkspaceOverlay, MinSizeBackdrop)
    return any(
        not isinstance(w, _NON_FOCUS_CAPTURING)
        for w in self._modal_stack
    )
```

Behavior table:

| State | Before | After |
|-------|--------|-------|
| MinSizeBackdrop shown | Keys reach underlying widgets | Predecessor suppressed; keys blocked (but HermesInput.can_focus remains True) |
| MinSizeBackdrop dismissed | n/a | pop_modal restores predecessor |

`MinSizeBackdrop` is a permanent widget; use `_push_modal_on_mount = False` and manage push/pop manually in `show()` / `hide()` / `dismiss()` (same pattern as `ConfigOverlay`).

### WID-10
`HermesInput._on_key` (`input/widget.py:573-596`) Esc branch hardcodes a `HistorySearchOverlay` query. After the MOD-R1..R5 session, the keys-service tuple was the primary redundancy; the input widget still has its own overlay lookup.

Fix: after the `error_state` and `rev_mode` checks (lines 576-581), delegate to `self.app.dismiss_top_modal()`. If that returns True, prevent_default and return. Remove the `HistorySearchOverlay` try/except block (lines 582-589): `HistorySearchOverlay` IS a `ModalOverlayMixin` overlay registered in `_modal_stack`, so `dismiss_top_modal()` covers it. Keep the `_completion_overlay_visible()` check immediately after because `CompletionOverlay` is not registered in the arbiter.

Ordering inside the Esc branch after the fix:
1. `error_state` clear — unchanged
2. `rev_mode` exit — unchanged
3. `self.app.dismiss_top_modal()` → return if True (covers HistorySearchOverlay + all ModalOverlayMixin overlays)
4. `_completion_overlay_visible()` → `_resolve_assist(NONE)` — unchanged
5. `self.app.on_key(event)` fallback — unchanged

### WID-11
The current implementation in `overlays/interrupt.py:469-483` uses two separate `try/except` blocks: the first for `pop_modal`, the second for `focus()`. Both use `except Exception`, so exceptions are caught — but the two blocks are structurally independent: any code inserted between them (or a `BaseException` subclass from `pop_modal`) would skip focus restoration. Replace with `try/except` + `finally` so focus restoration is unconditionally executed regardless of what `pop_modal` raises:

```python
restore_target = self._focus_caller
self._focus_caller = None
self.display = False
try:
    self.app.pop_modal(self)  # type: ignore[attr-defined]
except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
    _log.debug("InterruptOverlay._teardown_current: pop_modal failed", exc_info=True)
finally:
    if restore_target is not None:
        try:
            if restore_target.is_mounted:
                restore_target.focus()
        except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
            _log.debug(
                "InterruptOverlay._teardown_current: focus restore to %r failed",
                restore_target,
                exc_info=True,
            )
```

Note: `query_one` raises `NoMatches` on miss (does not return `None`), so a fallback to `HermesInput` via `query_one` must use a try/except, not a None-check. The simpler fix above (try/finally around pop_modal) is sufficient; no HermesInput fallback is needed because `_focus_caller` always holds the correct restore target.

### WID-15
On queue-cap eviction in `InterruptOverlay` (`overlays/interrupt.py:286-289`), the current code drops the payload silently without invoking `on_resolve`. Replace:

```python
# Before (line 286-288):
if len(self._queue) >= _MAX_QUEUE_DEPTH:
    dropped = self._queue.pop(0)
    _log.warning("InterruptOverlay queue cap hit; dropped %s", dropped.kind)
```

With:

```python
if len(self._queue) >= _MAX_QUEUE_DEPTH:
    dropped = self._queue.pop(0)
    if dropped.on_resolve is not None:
        try:
            dropped.on_resolve("__cancel__")  # unblock awaiting caller
        except Exception:  # il-ex-1-exempt: on_resolve is caller-provided; log and continue
            _log.exception("InterruptOverlay: on_resolve raised for dropped payload")
    _log.warning("InterruptOverlay queue cap hit; dropped %s", dropped.kind)
```

`_log` is the module-level logger in `overlays/interrupt.py` (not `self._log`). `_log.exception(...)` automatically captures `exc_info=True`.

## 3. Scope (in)

- `app.py` — add `dismiss_top_modal()`; add completion-collapse hook to `push_modal`; fix `_dismiss_floating_panels` line 2309 (`remove_class` → `dismiss_overlay()`); update `has_focus_capturing_modal` to exempt `MinSizeBackdrop` alongside `WorkspaceOverlay`.
- `services/keys.py:267` — delete the `for _cls in (...)` tuple loop (lines 267-275) AND the `HistorySearchOverlay` block (lines 277-284); replace both with a single `if self.app.dismiss_top_modal():` guard. Both overlay types are `ModalOverlayMixin` subclasses registered in `_modal_stack`.
- `widgets/overlays.py:455` — add `self.focus()` to `KeymapOverlay.show`.
- `overlays/config.py:227` — add `self.focus()` to `ConfigOverlay.show_overlay`.
- `overlays/reference.py:95` — add `self.focus()` to `ReferenceModal.show_overlay`.
- `input/widget.py:573` — replace `HistorySearchOverlay` try/except block with `dismiss_top_modal()` delegate; keep completion-overlay check below it.
- `overlays/interrupt.py:469` — restructure as try/except + finally; fix queue-cap eviction to call `on_resolve("__cancel__")`.
- `min_size_overlay.py` — add `push_modal`/`pop_modal` calls in show/hide path; set `_push_modal_on_mount = False`.
- Tests: `tests/tui/test_modal_arbiter_consistency.py`.

## 4. Tests

- **L1** — `dismiss_top_modal()` with no modal returns False.
- **L2** — `dismiss_top_modal()` with `KeymapOverlay` on top calls its `dismiss_overlay()` and removes it from `_modal_stack`.
- **L3** — F1 → KeymapOverlay visible → Esc dismisses (regression test for WID-3).
- **L4** — `_dismiss_floating_panels` with KeymapOverlay visible pops from `_modal_stack` (regression for WID-2).
- **L5** — Open completion overlay → push `InterruptOverlay` → assert completion overlay was collapsed (`_resolve_assist(AssistKind.NONE)` was called).
- **L6** — `MinSizeBackdrop.show` pushes onto modal stack; `has_focus_capturing_modal()` returns False with only `MinSizeBackdrop` on the stack (non-focus-capturing exemption).
- **L7** — `InterruptOverlay.pop_modal` raising → focus still restored to `restore_target` (try/finally).
- **L8** — Queue cap reached → dropped payload's `on_resolve("__cancel__")` was invoked.
- **L9** — `services/keys.py:267` no longer contains a tuple of overlays (regex check).

## 5. Invariant gate

`TestILMODAL1`:
- `services/keys.py` Esc handler body contains a call to `self.app.dismiss_top_modal()` (AST or regex check); the source does NOT contain the string `"HelpOverlay"` or `"UsageOverlay"` or `"KeymapOverlay"` inside the `on_key` method body (confirms the tuple is gone).
- Every overlay class extending `ModalOverlayMixin` and defining `show()` / `show_overlay()` / `open_search()` must either call `self.focus()` directly OR call `<child_query>.focus()` — i.e., some `.focus()` call must appear in the method body (AST: any `Call` node whose `.func.attr == "focus"`). This covers both `self.focus()` (most overlays) and `self.query_one(...).focus()` (`HistorySearchOverlay`'s `open_search`).

## 6. Risks

`MinSizeBackdrop` and `CompletionOverlay` arbiter participation may surface subtle UX changes (a previously-visible completion list disappearing on modal open). Acceptable per WID-5 intent.

## 7. Acceptance

- 9 tests pass.
- ILMODAL-1 passes.
- Manual smoke: F1, F1+Esc, modal-over-completion all behave per spec.

---

## 8. Implementation order

1. **WID-2** first — fixes `_dismiss_floating_panels`; standalone and has no callers that depend on the new `dismiss_top_modal` API.
2. **`dismiss_top_modal` in `app.py`** — required before keys-service and HermesInput changes.
3. **WID-3 / WID-12** (`self.focus()` additions) — independent of the arbiter API; can run in parallel with step 2 but must be done before WID-10 so the BINDINGS path is live.
4. **WID-5** (`push_modal` completion-collapse hook) — extends `push_modal` added in MOD-R1; must follow step 2 or be done in the same edit.
5. **WID-7** (`MinSizeBackdrop` arbiter registration) — independent; uses `push_modal`/`pop_modal` already present.
6. **WID-10** (HermesInput Esc delegate) — requires `dismiss_top_modal` (step 2) and `self.focus()` on overlays (step 3).
7. **WID-11** (`_teardown_current` try/finally) — independent; isolated to `overlays/interrupt.py`.
8. **WID-15** (queue-cap eviction `on_resolve`) — independent; isolated to `overlays/interrupt.py`.
9. **keys-service tuple deletion** — last; requires `dismiss_top_modal` (step 2) and all overlay focus fixes (step 3) to be in place so no overlay is left unreachable.

---

## 9. Test file layout

```python
# tests/tui/test_modal_arbiter_consistency.py

class TestDismissTopModal:        # 2 tests — L1, L2
class TestKeymapOverlayEsc:       # 1 test  — L3 (WID-3 regression)
class TestDismissFloatingPanels:  # 1 test  — L4 (WID-2 regression)
class TestCompletionCollapse:     # 1 test  — L5 (WID-5)
class TestMinSizeBackdrop:        # 1 test  — L6 (WID-7)
class TestInterruptFocusFinally:  # 1 test  — L7 (WID-11)
class TestQueueCapEviction:       # 1 test  — L8 (WID-15)
class TestKeysTupleGone:          # 1 test  — L9 (WID-10 / keys-service)
# Total: 9 tests
```

All tests use `types.SimpleNamespace` / `unittest.mock.MagicMock` stubs. No full app runs unless a widget requires a mounted DOM (L3, L4, L7 may need a minimal `run_test` mount).
