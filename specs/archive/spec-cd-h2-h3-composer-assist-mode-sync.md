# Composer ASSIST/MODE Sync — CD-H2 + CD-H3 + CD-M1

**Status:** IMPLEMENTED
**Date:** 2026-05-03
**Branch base:** `feat/textual-migration`
**Addresses:** CD-H2, CD-H3, CD-M1 (`audit_2026-05-03_composer.md`)
**Test file:** `tests/tui/test_cd_h2_h3_composer_sync.py`
**Estimated tests:** 12

---

## Summary

Three related MODE/ASSIST sync gaps in the composer subsystem:

- **CD-H2** — `app._hide_completion_overlay_if_present` bypasses the
  `_resolve_assist()` single-write-site contract (composer-concept.md CC-12),
  leaving `inp.assist` desynced from the DOM after the overlay is hidden.
- **CD-H3** — `_set_input_locked()` flips `self.disabled` but never recomputes
  `_mode`, so chevron/legend stay on the prior mode for the entire locked
  duration.
- **CD-M1** — `watch_assist` does not recompute `_mode` after any ASSIST
  transition, so MODE lags one event-loop tick on every overlay open/close.

All three touch `hermes_cli/tui/input/widget.py` and/or `app.py`. No new
state. No public API changes (CD-H2 adds one private method on `HermesInput`).
CD-H1 and CD-H4 are out of scope for this spec (separate subsystems:
dispatcher wiring and `_open_skill_picker` return type).

---

## Issues

### CD-H2 — `app._hide_completion_overlay_if_present` bypasses CC-12

**Concept clause:** composer-concept.md §"Contracts that touch other concepts"
CC-12: *`_resolve_assist()` is the single write site; no other method may
assign `self.assist` directly.*

**Sites:**
- `hermes_cli/tui/app.py:2154-2163` (`_hide_completion_overlay_if_present`)
- `hermes_cli/tui/services/watchers.py:384` (`on_clarify_state`)
- `hermes_cli/tui/services/watchers.py:416` (`on_approval_state`)

**Problem:** The helper directly removes `--visible` from `CompletionOverlay`
without calling `inp._resolve_assist(AssistKind.NONE)`. After it runs:
- `inp.assist` remains `OVERLAY`
- `_completion_overlay_visible()` still returns `True`
- escape handling in `widget.py:529-531` tries to dismiss the overlay again
- `_compute_mode()` keeps returning `COMPLETION`, so chevron + legend stay
  stuck on the COMPLETION variant for the rest of the clarify/approval flow

**Fix — add `HermesInput.dismiss_completion_overlay()` and redirect callers:**

```python
# hermes_cli/tui/input/widget.py — new method (after _set_input_locked)
def dismiss_completion_overlay(self) -> None:
    """Dismiss the completion overlay through the single-write-site."""
    if getattr(self, "assist", AssistKind.NONE) is AssistKind.OVERLAY:
        self._resolve_assist(AssistKind.NONE)
```

```python
# hermes_cli/tui/app.py:2154-2163 — replace body
def _hide_completion_overlay_if_present(self) -> None:
    """Hide the completion overlay when a choice overlay activates."""
    try:
        from hermes_cli.tui.input_widget import HermesInput
        self.query_one(HermesInput).dismiss_completion_overlay()
    except NoMatches:
        pass
```

`services/watchers.py` callers are unchanged — they already call
`self.app._hide_completion_overlay_if_present()`.

**Behavior table:**

| Scenario | Before | After |
|---|---|---|
| `_hide_completion_overlay_if_present` while `assist=OVERLAY` | DOM hidden, `assist` stays `OVERLAY`, mode stuck at COMPLETION | `_resolve_assist(NONE)` called, `assist→NONE`, mode recomputed |
| `_hide_completion_overlay_if_present` while `assist=NONE` (already hidden) | no-op | no-op (guard `if assist is OVERLAY`) |
| `_hide_completion_overlay_if_present` while `HermesInput` not in DOM | silently passes | silently passes (`NoMatches`) |

**Tests (`TestCDH2`):**
- `test_dismiss_completion_overlay_calls_resolve_assist` — create a minimal
  `HermesInput` stub with `assist=OVERLAY`; call `dismiss_completion_overlay()`;
  assert `assist is AssistKind.NONE`.
- `test_dismiss_completion_overlay_noop_when_not_overlay` — stub with
  `assist=NONE`; call; assert `_resolve_assist` not called (verify via
  call-count mock).
- `test_hide_completion_overlay_if_present_routes_through_resolver` — patch
  `HermesInput.dismiss_completion_overlay` on a mock; call app helper; assert
  the method was called exactly once.
- `test_hide_completion_overlay_if_present_no_matches` — `query_one` raises
  `NoMatches`; assert no exception raised.

---

### CD-H3 — `_set_input_locked` does not recompute `_mode`

**Concept clause:** composer-concept.md §"MODE axis", `LOCKED` row:
> `_compute_mode()` resolves `LOCKED` solely from `self.disabled` … calling
> `_set_input_locked(True)` without re-running mode resolution leaves
> chevron/legend stale.

**Site:** `hermes_cli/tui/input/widget.py:264-281`

**Problem:** `_set_input_locked()` calls `self.disabled = True` and then
`_refresh_placeholder()`. Textual's `disabled` setter does **not** trigger
`watch__mode`; only `self._mode = self._compute_mode()` does. Result:
chevron stays at `❯` / `$` / etc. during the entire locked period, jumping to
`⊘` only on the next `on_text_area_changed` (which `disabled=True` blocks
anyway). On unlock the reverse applies: chevron stays `⊘` until the user
types. Drift §2 in audit-G was marked CLOSED but only the `--locked` CSS +
`_pre_lock_disabled` stash were added; the mode recompute was never wired.

**Fix — add `self._mode = self._compute_mode()` at the end of both branches:**

```python
def _set_input_locked(self, locked: bool) -> None:
    """Sync visual locked state and preserve the pre-lock disabled state."""
    if not getattr(self, "is_mounted", False):
        return
    if locked and getattr(self, "_locked", False):
        return
    if not locked and not getattr(self, "_locked", False):
        return
    if locked:
        self._pre_lock_disabled = self.disabled
        self.disabled = True
        self._locked = True
        self.add_class("--locked")
    else:
        self.disabled = getattr(self, "_pre_lock_disabled", False)
        self._locked = False
        self.remove_class("--locked")
    self._refresh_placeholder()
    try:
        self._mode = self._compute_mode()
    except AttributeError as exc:
        _log.debug("lock mode sync skipped: %s", exc, exc_info=True)
```

The `try/except AttributeError` guard covers the window between `__init__` and
`on_mount` when `_mode` may not yet exist.

**Behavior table:**

| Action | Before | After |
|---|---|---|
| `_set_input_locked(True)` | `disabled=True`, mode stays prior value | `disabled=True`, `_mode→LOCKED`, chevron→`⊘` immediately |
| `_set_input_locked(False)` | `disabled=False`, mode stays LOCKED until next keystroke | `disabled=False`, `_mode` recomputed to current state immediately |
| Called before `on_mount` | `is_mounted` guard returns early (no change) | same — guard fires before the new lines |

**Tests (`TestCDH3`):**
- `test_set_input_locked_true_sets_mode_locked` — create a minimal
  `HermesInput`-like stub with `is_mounted=True`, `_locked=False`,
  `_compute_mode` returning `InputMode.LOCKED`; call `_set_input_locked(True)`;
  assert `stub._mode is InputMode.LOCKED`.
- `test_set_input_locked_false_recomputes_mode` — same setup with
  `_locked=True` and `_compute_mode` returning `InputMode.NORMAL`; call
  `_set_input_locked(False)`; assert `stub._mode is InputMode.NORMAL`.
- `test_set_input_locked_before_mount_is_noop` — `is_mounted=False`; call
  `_set_input_locked(True)`; assert `_mode` unchanged.

---

### CD-M1 — `watch_assist` does not recompute `_mode`

**Concept clause:** composer-concept.md §"MODE axis", `COMPLETION` row:
> `_compute_mode()` reads `_completion_overlay_visible()` which reads
> `assist == OVERLAY`.

**Site:** `hermes_cli/tui/input/widget.py:811-816`

**Problem:** `watch_assist` runs after `assist` is written. `_compute_mode()`
reads `assist`, so it would return the correct mode if called here. But
`watch_assist` only calls `_sync_picker_*` (for PICKER transitions) and
`_refresh_placeholder()`. For `OVERLAY` transitions, mode is computed at
line 709 inside `on_text_area_changed` — one event-loop tick later. For the
`NONE→OVERLAY` transition initiated by `_resolve_assist`, `_show_completion_overlay`
calls `self._mode = self._compute_mode()` **before** `self.assist = target` is
written (line 349), so `_compute_mode` still sees the old assist value and
returns NORMAL.

**Fix — recompute `_mode` at the end of `watch_assist`:**

```python
def watch_assist(self, old: AssistKind, new: AssistKind) -> None:
    """Sync chevron and legend when ASSIST changes to/from PICKER."""
    if new == AssistKind.PICKER or old == AssistKind.PICKER:
        self._sync_picker_chevron(new == AssistKind.PICKER)
        self._sync_picker_legend(new == AssistKind.PICKER)
    self._refresh_placeholder()
    try:
        self._mode = self._compute_mode()
    except AttributeError as exc:
        _log.debug("assist watch mode sync skipped: %s", exc, exc_info=True)
```

The redundant inline `self._mode = self._compute_mode()` calls inside
`_show_completion_overlay` (`_path_completion.py:64`) and
`_hide_completion_overlay` can be removed once this lands — they become dead
work. However removing them is **not required for correctness** and can be a
follow-up.

**Behavior table:**

| Transition | Before | After |
|---|---|---|
| `NONE → OVERLAY` | MODE = COMPLETION one tick later | MODE = COMPLETION immediately in same tick |
| `OVERLAY → NONE` | MODE = NORMAL one tick later | MODE = NORMAL immediately |
| `NONE → PICKER` | MODE unchanged (PICKER is not in `_compute_mode`) | same (no regression — PICKER still handled via `_sync_picker_*`) |

**Tests (`TestCDM1`):**
- `test_watch_assist_overlay_sets_mode_completion` — stub with
  `_compute_mode` returning `InputMode.COMPLETION` when `assist=OVERLAY`;
  call `watch_assist(NONE, OVERLAY)` directly; assert `stub._mode is
  InputMode.COMPLETION`.
- `test_watch_assist_none_sets_mode_normal` — stub; call
  `watch_assist(OVERLAY, NONE)`; assert `stub._mode is InputMode.NORMAL`.
- `test_watch_assist_picker_does_not_change_mode` — stub with
  `_compute_mode` returning `InputMode.NORMAL`; call
  `watch_assist(NONE, PICKER)`; assert `stub._mode is InputMode.NORMAL`
  (PICKER handled by `_sync_picker_*`, not MODE).
- `test_watch_assist_mode_sync_skips_on_attr_error` — `_compute_mode`
  raises `AttributeError`; assert no exception propagates and `_log.debug`
  called.
- `test_composer_invariant_assist_mode_consistent` — add to
  `test_composer_invariants.py`: after any `_resolve_assist` call, assert
  `inp.assist != AssistKind.OVERLAY or inp._mode == InputMode.COMPLETION`.

---

## Implementation order

1. **CD-H3** (`widget.py:281`) — one-liner addition at end of
   `_set_input_locked`, independent of other two.
2. **CD-M1** (`widget.py:816`) — add `_mode` recompute at end of
   `watch_assist`.
3. **CD-H2** (`widget.py` new method + `app.py:2154` body swap) — depends on
   nothing, but implementing after CD-M1 means the new
   `dismiss_completion_overlay()` path gets the correct mode recompute for
   free via `watch_assist`.

---

## Acceptance criteria

- [ ] `_hide_completion_overlay_if_present` body contains no
  `remove_class.*--visible` calls (verify by reading the method, not a
  file-wide grep — other callers in `app.py` may still use `remove_class`)
- [ ] `HermesInput.dismiss_completion_overlay` exists and calls
  `_resolve_assist(NONE)` only when `assist is OVERLAY`
- [ ] `_set_input_locked` ends with `self._mode = self._compute_mode()`
- [ ] `watch_assist` ends with `self._mode = self._compute_mode()`
- [ ] All 12 new tests pass
- [ ] `pytest tests/tui/test_composer_invariants.py tests/tui/test_cd_h2_h3_composer_sync.py` passes
- [ ] No regressions in `test_composer_assist_consolidation.py`,
  `test_hermes_input.py`, `test_input_chevron.py`
