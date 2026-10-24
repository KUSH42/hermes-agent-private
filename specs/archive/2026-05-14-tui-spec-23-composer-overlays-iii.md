# TUI Spec 23 — Composer / overlays III: paste + modal stack races

**Date:** 2026-05-14
**Status:** IMPLEMENTED (2026-05-14)
**Priority:** P1
**Depends on:** Spec 17 (modal arbiter II — WID2-1, WID2-8, WID2-9, WID2-18), Spec 04 (app.py shrink — COMP-4/5/13)
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/2026-05-14-tui-deep-audit-v3.md` (CMO3-1..20)
**Severity:** HIGH (CMO3-1..4); MED (CMO3-5..14); LOW (CMO3-15..20)
**Test file:** `tests/tui/test_composer_overlays_iii.py`
**Estimated tests:** 26

---

## Summary

Spec 17 hardened the modal arbiter but left holes:

1. `_open_skill_picker` (`app.py:739-769`) consults raw `top_modal()` instead of
   `has_focus_capturing_modal()`, so `MinSizeBackdrop` (correctly classified as
   non-focus-capturing in Spec 17 WID2-1) silently blocks the picker.
2. `ContextMenu.show()` carries a `_show_token` (WID2-8) but `dismiss_overlay()`
   does NOT bump it, so a mid-flight `show()` coroutine can re-mount a menu the
   user already dismissed.
3. Middle-click paste (`input/widget.py:220-245`) fires `safe_run` with no
   cancellation token; rapid double-clicks can interleave callbacks.
4. Stale path-completion batch arrivals overwrite the user's `highlighted`
   selection in `VirtualCompletionList.watch_items`.

Four of the findings (CMO3-2, CMO3-3, CMO3-10, CMO3-19) share one structural
pattern: a late callback fires against state that has moved on. We propose a
single shared primitive — `_OverlayTokenGuard` — and reference it from the
per-finding sections.

Most other fixes are localized.

---

## Goals

1. `_open_skill_picker` ignores non-focus-capturing stack entries (`MinSizeBackdrop`,
   `WorkspaceOverlay`) and only blocks on true focus-capturing modals.
2. `VirtualCompletionList.watch_items` preserves the user's highlighted selection
   across ranked batch arrivals; only resets to 0 on empty→non-empty transitions.
3. Middle-click paste is idempotent under rapid double-click via monotonic token guard.
4. `ContextMenu.dismiss_overlay()` invalidates any in-flight `show()` coroutine before
   tearing down, eliminating phantom menus with `--visible` but no `--modal`.
5. `FilesDropped` path clears stale `GHOST` assist state before wiping input text.
6. `WatchersService.pop_drop_undo_state()` atomically snapshots and clears the drop
   undo slot under a lock.
7. `dismiss_top_modal` exception branch best-effort refocuses `HermesInput`.
8. Alt+Up / Alt+Down turn-jump is gated on `has_focus_capturing_modal()`.
9. `_history_idx = -1` is reset before slow disk I/O in `_save_to_history`.
10. `ConfigOverlay._confirm_model` and `_inject_reasoning_command` restore the live
    draft text after submitting the injected command.
11. `_path_overlay_pending` is cleared when a slash/skill overlay supersedes a
    pending path overlay.
12. `_hide_completion_overlay` cancels the auto-close timer to prevent deferred
    bubbles firing under a modal.

## Non-Goals

- Migrating existing `_path_search_token` and `_show_token` counters to
  `_OverlayTokenGuard` — no behaviour change needed; flagged as future hygiene.
- Widening the ILASSIST-1 AST gate — the rename (CMO3-15) makes intent clear without
  grammar changes.
- Subprocess cancellation for middle-click paste — `timeout=1` caps cost; token guard
  ensures only the latest callback writes.
- Changing the `InterruptOverlay` no-payload branch behaviour — CMO3-8 is diagnostic
  only.

## Files Changed

| File | Changes |
|------|---------|
| `hermes_cli/tui/input/_token_guard.py` | **NEW** — `_OverlayTokenGuard` shared primitive |
| `hermes_cli/tui/app.py` | CMO3-1 block-guard loop; CMO3-7 refocus; CMO3-12 guards |
| `hermes_cli/tui/context_menu.py` | CMO3-4/19 bump `_show_token` in `dismiss_overlay`; `--modal` re-check |
| `hermes_cli/tui/input/widget.py` | CMO3-3 paste guard; CMO3-5 drop clear; CMO3-10 OVERLAY branch; CMO3-12 actions |
| `hermes_cli/tui/input/_path_completion.py` | CMO3-10 `_path_search_token` bump (defence in depth) |
| `hermes_cli/tui/input/_history.py` | CMO3-11 `_history_idx = -1` move; CMO3-15 rename; CMO3-17 resolve_assist |
| `hermes_cli/tui/completion_list.py` | CMO3-2 `watch_items` preservation; CMO3-13 timer cancel |
| `hermes_cli/tui/services/watchers.py` | CMO3-6 `pop_drop_undo_state` + `_drop_undo_lock` |
| `hermes_cli/tui/overlays/config.py` | CMO3-14 `_draft_before_inject` stash; CMO3-18 debug log |
| `hermes_cli/tui/overlays/interrupt.py` | CMO3-8 diagnostic log; CMO3-20 two-pass accelerator |
| `hermes_cli/tui/overlays/skill_picker.py` | CMO3-16 delete `dismiss()` override; update call sites |
| `tests/tui/test_composer_overlays_iii.py` | **NEW** — 26 tests |

---

## Shared primitives

### `_OverlayTokenGuard` — monotonic invalidation for late callbacks

Three sites (paste, path-batch arrival, ContextMenu show coroutine) all have
the same shape:

1. Schedule async work, stamping a token at schedule time.
2. Bump the token when the relevant state changes (user re-triggers, overlay
   dismissed, etc.).
3. When the async callback fires, compare captured token to current token; bail
   if mismatch.

Spec 23 introduces ONE helper (`hermes_cli/tui/input/_token_guard.py`):

```python
# il-mod-1: shared monotonic token primitive for stale-callback gating
class _OverlayTokenGuard:
    """Monotonic counter that callers can stamp at schedule time and verify on callback.

    Pattern:
        my = guard.stamp()              # schedule time
        ... await/timer ...
        if not guard.is_current(my):    # callback time
            return
    """
    __slots__ = ("_value",)

    def __init__(self) -> None:
        self._value: int = 0

    def stamp(self) -> int:
        self._value += 1
        return self._value

    def is_current(self, captured: int) -> bool:
        return self._value == captured

    def invalidate(self) -> None:
        """Bump without returning; use when an external event invalidates pending work."""
        self._value += 1
```

This module is referenced by CMO3-2, CMO3-3, CMO3-10, CMO3-19. It deliberately
duplicates the monotonic-counter logic already present as `_path_search_token`
(`_path_completion.py:222`) and `_show_token` (`context_menu.py:222`); those
instances are NOT migrated in Spec 23 (no behavioural change needed) but new
code (paste, completion-list reset) uses the helper. Migrating the existing
counters is out of scope; flagged as future hygiene.

### ILASSIST-1 reference (no widening in Spec 23)

CMO3-17 raises the question of widening the ILASSIST-1 AST gate to flag direct
`_apply_assist` calls. We do NOT widen the gate in Spec 23 — `_apply_assist` is
a thin shim that delegates to `_resolve_assist` whenever it is present. We do
rename it to flag its test-shim status (see CMO3-15) but leave the gate
unchanged. CMO3-17 is closed as no-op with a documentation update.

---

## CMO3-1 [HIGH] `_open_skill_picker` blocks under `MinSizeBackdrop`

### Problem

`app.py:739-769`. The block-guard at lines 755-760 reads:

```python
top = self.top_modal()
if top is not None and not isinstance(top, SkillPickerOverlay):
    return False
```

This treats every entry in `_modal_stack` as picker-blocking. Spec 17 WID2-1
made `MinSizeBackdrop` participate in the stack but explicitly classified it
non-focus-capturing (`app.py:722-735`, the `_NON_FOCUS_CAPTURING` whitelist).

Result while the terminal is briefly too small (or while the backdrop's
`AwaitRemove` is in flight): `$` returns False from `_open_skill_picker`. The
caller is `_resolve_assist(AssistKind.PICKER)` (`widget.py:384-401`) which
falls into the rollback branch, writing `self.assist = AssistKind.NONE`
directly and calling `update_suggestion()`. The composer drops back to NONE
even though the picker was never shown.

A second hazard: `MinSizeBackdrop` removal is async (`AwaitRemove` from
`bd.remove()` in `_evaluate_min_size_overlay`); the `on_unmount` mixin handler
pops the stack on actual unmount. Between the size-OK detection and unmount
completion, the backdrop is still on the stack, so any `$` keystroke in that
window is dropped.

### Fix

In `_open_skill_picker`, replace the block-guard with a check against the
focus-capturing slice of the stack:

```python
# CMO3-1: ignore non-focus-capturing entries (MinSizeBackdrop, WorkspaceOverlay)
# when deciding whether the picker is blocked.
from hermes_cli.tui.overlays.reference import WorkspaceOverlay
from hermes_cli.tui.min_size_overlay import MinSizeBackdrop
_NON_BLOCKING = (WorkspaceOverlay, MinSizeBackdrop)
for entry in reversed(self._modal_stack):
    if isinstance(entry, _NON_BLOCKING):
        continue
    if isinstance(entry, SkillPickerOverlay):
        # idempotent reuse path falls through to the query below
        break
    logger.debug("_open_skill_picker: blocked — focus-capturing modal at top: %r", entry)
    return False
```

Note: do NOT collapse this to `if self.has_focus_capturing_modal(): return False`.
`has_focus_capturing_modal()` returns True when ANY focus-capturing entry is on
the stack, including an existing `SkillPickerOverlay`. The current code's
idempotent reuse path (lines 761-764, `set_filter` on existing picker) MUST
still work; we only want to block when the top focus-capturing entry is a
different overlay type.

### Tests (2)

- `test_open_skill_picker_ignores_minsize_backdrop` — push a `MinSizeBackdrop`
  on the stack; call `_open_skill_picker(seed_filter="x")`; assert returns True
  and a `SkillPickerOverlay` is mounted.
- `test_open_skill_picker_blocked_by_interrupt_over_backdrop` — stack:
  `[MinSizeBackdrop, InterruptOverlay]`; call `_open_skill_picker`; assert
  returns False; no picker mounted.

---

## CMO3-2 [HIGH] Stale path-batch arrival resets `highlighted` selection

### Problem

`completion_list.py:337-354` (`watch_items`):

```python
def watch_items(self, old, new) -> None:
    ...
    self.highlighted = 0 if new else -1
```

`watch_items` runs on every `clist.items = …` assignment from `_push_to_list`
(`input/_path_completion.py:285`). The dedup guard at `_push_to_list:282`
(`if new_items == clist.items and new_query == clist.current_query: return`)
short-circuits when nothing changed. Reranking ANY candidate to a new
position bypasses dedup. With ranked walker batches arriving over hundreds of
ms, every batch sets `clist.items` and slams `highlighted` back to 0 — wiping
the user's Down-arrow selection.

### Fix

In `watch_items`, preserve highlighted across batches when (a) `old` had items
AND (b) the previously-highlighted candidate is still present in `new` (by
`display` or `insert_text` identity). Only reset to 0 on transition empty→
non-empty.

```python
def watch_items(self, old: tuple[Candidate, ...], new: tuple[Candidate, ...]) -> None:
    ...
    # CMO3-2: preserve user selection across stale batch arrivals.
    if old and new and 0 <= self.highlighted < len(old):
        prev = old[self.highlighted]
        # match on display+insert_text; both fields are caller-provided strings
        for i, c in enumerate(new):
            if c.display == prev.display and getattr(c, "insert_text", "") == getattr(prev, "insert_text", ""):
                self.highlighted = i
                break
        else:
            self.highlighted = 0 if new else -1
    else:
        self.highlighted = 0 if new else -1
    self.refresh()
    ...
```

Edge cases:
- `old` empty → `new` non-empty: highlighted = 0 (initial selection).
- Previously-highlighted item dropped from new ranking: highlighted = 0
  (best-effort; user lost context regardless).
- `highlighted == -1` (no prior selection) on `old` non-empty: behaviour
  unchanged (`for…else` reaches the else branch and sets 0).

Order matters: width/virtual_size computation already occurs above the
highlighted-reset block in the current code; do not move them.

### Tests (3)

- `test_watch_items_preserves_highlight_across_batches` — load list with 5
  items, set `highlighted=2`, then write a NEW list with same 5 items in
  different order; assert highlighted now points to same Candidate.
- `test_watch_items_resets_on_empty_to_nonempty` — `old=()`, `new=(c1, c2)`;
  assert highlighted = 0.
- `test_watch_items_resets_when_prev_dropped` — `old=(a,b,c)`, highlighted=2;
  `new=(a,b)`; assert highlighted=0.

---

## CMO3-3 [HIGH] Middle-click paste race on rapid double-click

### Problem

`input/widget.py:220-245`. `on_click` fires `safe_run(self, cmd, on_success=…)`
with no cancellation token. Two rapid middle-clicks fire two subprocesses; the
second may complete before the first if the primary-selection tool happens to
be slow on the first call. The mounted-or-disabled guard at line 243 is
necessary but not sufficient — both callbacks individually pass the guard once
the composer re-enables.

### Fix

Use the shared `_OverlayTokenGuard` primitive (introduced above) for paste
cancellation:

1. Initialise `self._paste_guard = _OverlayTokenGuard()` in
   `HermesInput.__init__` (`widget.py`, near other token state around L168).
2. In `on_click` capture the token at schedule time:
   ```python
   my_token = self._paste_guard.stamp()
   safe_run(
       self,
       cmd,
       timeout=1,
       on_success=lambda out, err, rc: self._handle_paste_result(out, my_token),
   )
   ```
3. In `_handle_paste_result(out, captured_token)`:
   ```python
   def _handle_paste_result(self, out: str, captured_token: int) -> None:
       if not self.is_mounted or self.disabled:
           return
       if not self._paste_guard.is_current(captured_token):
           return  # CMO3-3: stale paste from prior middle-click
       self.insert_text(out)
   ```

Cancellation of the subprocess itself is NOT required — the bounded `timeout=1`
already caps the cost. Token-guard ensures only the latest callback writes.

Existing callers in tests that invoke `_handle_paste_result(out)` directly must
be updated to pass `captured_token=0` or a freshly-stamped token. The new
signature is `(out: str, captured_token: int)` with no default — fail-loud
(Rule 12). Greppable; the call site is only in `on_click` plus its tests.

### Tests (2)

- `test_paste_token_guard_drops_stale` — fire two `on_click` events; capture
  the two scheduled `on_success` callbacks; invoke callback #1 with text "a"
  THEN callback #2 with text "b"; assert composer text contains only "b".
- `test_paste_token_guard_passes_when_solo` — fire one click; invoke its
  callback; assert text is inserted.

---

## CMO3-4 [HIGH] `ContextMenu.on_blur` → `dismiss` re-entry vs mid-show coroutine

### Problem

`context_menu.py:208-294, 307-342`. `show()` increments `_show_token` and
captures `my_token` at L222-223. It pushes the modal stack and adds `--modal`
synchronously (good). Then there are TWO `await` points: child removal (L260)
and mount (L281). After each, the coroutine checks
`if self._show_token != my_token: return` (L264, L284).

If `on_blur` fires during one of the awaits (user clicks elsewhere mid-show),
`dismiss()` → `dismiss_overlay()` removes `--visible` and `--modal`, pops the
stack. But `_show_token` is NOT bumped by `dismiss_overlay()`. So when the
coroutine resumes:

- Token check passes (token unchanged).
- L267-294 runs: `styles.offset`, `add_class("--visible")`, `self.focus()`.

Result: a phantom menu with `--visible` but no `--modal` and not on the stack.
Esc routes to whatever the actual top-of-stack is, leaving the phantom menu
orphaned.

This is the higher-severity counterpart to CMO3-19; both findings have the
same root cause (token never bumped on dismiss) but CMO3-4 documents the
observable UX failure mode and CMO3-19 documents the missing single-line fix.

### Fix

Bump `_show_token` from `dismiss_overlay()` BEFORE any state mutation:

```python
def dismiss_overlay(self) -> None:
    if not self.has_class("--visible"):
        return
    # CMO3-4 / CMO3-19: invalidate any in-flight show() coroutine before tearing down.
    self._show_token += 1
    target = self._restore_focus_to()
    ...
```

This makes the two token-checks in `show()` (L264, L284) catch the mismatch
and bail without re-adding `--visible`.

Defensive secondary guard (belt-and-suspenders): after the second
`if self._show_token != my_token: return` at L284, also check that the modal
classes are still owned by this coroutine:

```python
# CMO3-4: if a concurrent dismiss removed --modal while we were awaiting,
# do not re-introduce --visible — the user already dismissed.
if "--modal" not in self.classes:
    return
```

Both fixes are needed: the token bump is the proper invalidation; the class
guard catches any future paths that dismiss without bumping the token.

### Tests (2)

- `test_show_aborts_when_dismissed_mid_await` — monkey-patch
  `_ContextItem.__init__` or `self.mount` to insert an `await asyncio.sleep(0)`
  that yields; in the meantime call `menu.dismiss_overlay()`; await the show
  coroutine; assert `--visible` not in classes, `_modal_stack` does not
  contain the menu, no exception raised.
- `test_dismiss_bumps_show_token` — capture `_show_token` before
  `dismiss_overlay()`; assert post-call value is `prev + 1`.

---

## CMO3-5 [MED] `FilesDropped` path bypasses ghost teardown

### Problem

`input/widget.py:732-733`. The drop branch posts `FilesDropped` then calls
`self.load_text("")`. Because `_handling_file_drop` is True at L721, the
subsequent `on_text_area_changed` (fired by `load_text`) returns early at
L735 (the `finally` resets `_handling_file_drop=False`). Net effect:
`update_suggestion()` is NOT invoked, so a stale `assist == GHOST` reactive
(with non-empty `suggestion`) survives the drop.

Similarly the explicit drop path at L534 (`load_text("")` followed by
`FilesDropped`) skips `_resolve_assist`.

### Fix

Both drop sites should route through `_resolve_assist(AssistKind.NONE)` before
`load_text("")`. Add a helper:

```python
# CMO3-5: clear ghost / overlay state before a drop wipes input text.
def _clear_assist_for_drop(self) -> None:
    resolver = getattr(self, "_resolve_assist", None)
    if callable(resolver):
        resolver(AssistKind.NONE)
```

Call it at both drop sites:

- `widget.py:534`: `self._clear_assist_for_drop(); self.load_text(""); self.post_message(...)`
- `widget.py:732-733`: `self._clear_assist_for_drop(); self.post_message(...); self.load_text("")`

(Order matters: clear assist first so the user-visible ghost is gone before
the file-drop visual feedback lands.)

### Tests (2)

- `test_files_dropped_clears_ghost_suggestion` — set
  `self.assist = AssistKind.GHOST`, `self.suggestion = "stale"`; trigger drop;
  assert `self.assist is AssistKind.NONE` and `self.suggestion == ""`.
- `test_explicit_enter_drop_clears_ghost` — set ghost state; type a file path;
  press Enter; assert ghost cleared.

---

## CMO3-6 [MED] `action_undo` torn read of `_last_drop_undo_state`

### Problem

`input/widget.py:1018-1037`. The current code reads
`state = ws._last_drop_undo_state` (line 1026) then `if state is not None:`
checks (1027) and `prior_text, prior_attached = state` (1028). If
`WatchersService` resets `_last_drop_undo_state` to `None` between L1026 and
L1028 from a worker thread, the local `state` is still the tuple (line 1026
snapshotted by name) — but wait, this is actually safe because `state` is a
LOCAL binding. The actual race: a worker rewrites `_last_drop_undo_state`
between two READS — but our code reads exactly once. So strictly speaking
the snapshot is already correct.

The real residual hazard: `ws._last_drop_undo_state = None` at L1029 races
with a concurrent worker write. If the worker writes a NEW tuple between our
snapshot read and the `= None` reset, we just discarded the worker's update.
This is consistent with the existing semantics (last-writer-wins on the slot),
but unlucky users could lose a more-recent drop undo state.

### Fix

Snapshot-and-clear atomically in WatchersService:

```python
# In WatchersService:
def pop_drop_undo_state(self) -> tuple[str, list] | None:
    """Atomic snapshot+clear; called by action_undo. CMO3-6."""
    with self._drop_undo_lock:  # add an asyncio.Lock or threading.Lock as instance state
        state = self._last_drop_undo_state
        self._last_drop_undo_state = None
        return state
```

Then `action_undo` becomes:

```python
def action_undo(self) -> None:
    from hermes_cli.tui.services.watchers import WatchersService
    try:
        ws = self.app.query_one(WatchersService)
    except Exception:  # il-ex-1-exempt: WatchersService not mounted
        super().action_undo()
        return
    state = ws.pop_drop_undo_state()  # CMO3-6: atomic snapshot+clear
    if state is None:
        super().action_undo()
        return
    prior_text, prior_attached = state
    self.load_text(prior_text)
    ...
```

`_drop_undo_lock` is initialized in `WatchersService.__init__` as
`threading.Lock()`. Also declare `self._last_drop_undo_state: tuple[str, list] | None = None`
in `__init__` — the attribute is currently written dynamically by the drop worker;
declaring it makes the type explicit and avoids `AttributeError` if `pop_drop_undo_state`
is called before any drop occurs. `_last_drop_undo_state` is written from a worker thread
(per the audit) so a non-asyncio lock is correct.

### Tests (1)

- `test_pop_drop_undo_state_atomic` — set
  `ws._last_drop_undo_state = ("text", [])`; call
  `ws.pop_drop_undo_state()`; assert returns the tuple AND
  `ws._last_drop_undo_state is None`.

---

## CMO3-7 [MED] `dismiss_top_modal` exception fallback leaves no focus

### Problem

`app.py:706-720`. WID2-18 added an exception fallback that calls
`pop_modal(top)` when `dismiss_overlay()` raises. The fallback does not
restore focus. After the partial dismiss, `HermesInput.can_focus is True` but
nothing is actively focused; keys go to App-level handlers.

### Fix

In the exception branch, attempt to refocus `HermesInput`:

```python
def dismiss_top_modal(self) -> bool:
    top = self.top_modal()
    if top is None:
        return False
    try:
        top.dismiss_overlay()
    except Exception:  # il-ex-1-exempt: overlay in inconsistent state; fallback below
        logger.warning(
            "dismiss_top_modal: dismiss_overlay raised for %r — forcing pop_modal",
            top, exc_info=True,
        )
        try:
            self.pop_modal(top)
        except Exception:  # il-ex-1-exempt: pop also failed; stack may be inconsistent
            logger.warning(
                "dismiss_top_modal: pop_modal fallback also failed for %r", top,
                exc_info=True,
            )
        # CMO3-7: best-effort focus restoration after a botched dismiss.
        try:
            from hermes_cli.tui.input.widget import HermesInput
            self.query_one(HermesInput).focus()
        except Exception:  # il-ex-1-exempt: HermesInput unmounted; user must click composer
            logger.debug("dismiss_top_modal: HermesInput refocus failed", exc_info=True)
        return False
    return True
```

### Tests (1)

- `test_dismiss_top_modal_refocuses_on_exception` — mock an overlay's
  `dismiss_overlay` to raise `RuntimeError`; press Esc via
  `app.dismiss_top_modal()`; assert `HermesInput` is focused after.

---

## CMO3-8 [MED] `InterruptOverlay.dismiss_overlay` no-payload diagnostic

### Problem

`overlays/interrupt.py:324-342`. The "no current payload" branch calls
`remove_class("--modal")` and `pop_modal(self)` unconditionally. Both are
no-ops when the overlay was never activated (`_push_modal_on_mount=False` and
push only happens in `_activate`). The path papering over a real bug — an
unexpected dismiss-route — is masked.

### Fix

Add a debug log when the no-payload branch fires AND the overlay is not on the
stack. Behaviour unchanged:

```python
def dismiss_overlay(self) -> None:
    if getattr(self, "_current_payload", None) is not None:
        self.dismiss_current("__cancel__")
        return
    # CMO3-8: surface unexpected dismiss routes for diagnosis.
    try:
        on_stack = self in self.app._modal_stack
    except Exception:  # il-ex-1-exempt: app not mounted in tests
        on_stack = False
    if not on_stack:
        _log.debug(
            "InterruptOverlay.dismiss_overlay: no payload and not on stack — "
            "unexpected route"
        )
    try:
        self.remove_class("--modal")
    except Exception:
        ...
    try:
        self.app.pop_modal(self)
    except Exception:
        ...
```

### Tests (1)

- `test_interrupt_dismiss_overlay_logs_when_unexpected` — call
  `dismiss_overlay()` on a fresh overlay (no payload, not on stack); assert
  debug log emitted; assert no exception.

---

## CMO3-9 [MED] `_AutoDismissBubble.ev.stop()` defensive guard

### Problem

`input/widget.py:897-902`. `ev.stop()` is called after `_resolve_assist(NONE)`.
The `# type: ignore[attr-defined]` reveals the author worked around a typing
gap. Production Textual `Message.stop` exists, but a Textual major upgrade
could rename or move it; the silent `AttributeError` would lose the bubble.

### Fix

Wrap defensively:

```python
def on_completion_overlay__auto_dismiss_bubble(self, ev: "object") -> None:
    self._resolve_assist(AssistKind.NONE)
    try:
        ev.stop()  # type: ignore[attr-defined]
    except AttributeError:  # il-ex-1-exempt: CMO3-9; future Textual refactor may rename
        _log.debug("auto-dismiss bubble has no stop(); message propagates")
```

### Tests (1)

- `test_auto_dismiss_bubble_handler_handles_missing_stop` — pass a stub
  message without a `stop` method; assert handler returns without raising;
  assert `assist == AssistKind.NONE`.

---

## CMO3-10 [MED] `_path_overlay_pending` survives path→slash context switch

### Problem

`input/_path_completion.py:217-233, 237-270, 82-93`.

`_show_path_completions` sets `_path_overlay_pending = True` and schedules a
debounce timer. When the user pivots from path to slash:

- `_show_slash_completions` (in `_autocomplete.py`) calls
  `_resolve_assist(AssistKind.OVERLAY)` directly.
- `_resolve_assist(OVERLAY)` from current OVERLAY (the path overlay was
  pending, but assist wasn't yet OVERLAY since promotion was deferred) goes
  through the NONE→OVERLAY path: it doesn't tear down PATH state explicitly.
- `_hide_completion_overlay` is NOT called in this transition.
- `_path_overlay_pending` stays True.
- A late path batch arrives at `on_path_search_provider_batch:264`; the
  pending flag is True; it calls `self._resolve_assist(AssistKind.OVERLAY)`
  AGAIN — idempotent for the reactive but it re-triggers the
  `_show_completion_overlay` mount path.

Note the `if message.query != self._current_batch_key: return` guard at L250
catches batches with a stale batch_key — but `_current_batch_key` is updated
when a NEW path search starts, NOT when the context pivots to slash. If the
batch_key was last set by the path search that is still in flight, it matches
and the guard passes.

### Fix

Use the `_OverlayTokenGuard` primitive (defined above) or, simpler, clear
`_path_overlay_pending` whenever the trigger context leaves the path family.
Cleanest: do it in `_show_slash_completions` and `_show_skill_completions`
heads (one line each).

Preferred: invalidate at the `_resolve_assist(OVERLAY)` chokepoint by adding
ONE line inside the OVERLAY branch:

```python
# input/widget.py _resolve_assist, OVERLAY branch (L369-376):
elif target is AssistKind.OVERLAY:
    self.suggestion = ""
    try:
        self.app.status_ghost_suggestion = False
    except Exception:
        ...
    # CMO3-10: a slash/skill overlay supersedes any pending path promotion.
    if getattr(self, "_path_overlay_pending", False):
        self._path_overlay_pending = False  # type: ignore[attr-defined]
        # also bump the path search token so stale batches drop at the batch_key guard
        if hasattr(self, "_path_search_token"):
            self._path_search_token += 1
    self._show_completion_overlay()
```

The token bump tightens the batch-key guard at `_path_completion.py:250` so
that stale batches are dropped earlier in the pipeline (defence in depth).

Why not put it in `_hide_completion_overlay`? That helper is already called
from the OVERLAY→NONE tear-down (`widget.py:349`), and `_hide_completion_overlay`
already resets `_path_overlay_pending=False` (`_path_completion.py:93`). The
gap is the OVERLAY-via-different-source replacement path which doesn't hit
`_hide_completion_overlay`.

### Tests (2)

- `test_path_overlay_pending_cleared_on_slash_overlay` — set
  `_path_overlay_pending=True`; call `_resolve_assist(AssistKind.OVERLAY)`;
  assert `_path_overlay_pending is False`.
- `test_stale_path_batch_no_resolve_after_slash_pivot` — set
  `_path_overlay_pending=True`; pivot via
  `_resolve_assist(AssistKind.OVERLAY)`; fire a path batch whose query matches
  `_current_batch_key`; assert `_resolve_assist` not called from the batch
  handler (mock-patch and assert call_count is unchanged after the pivot).

---

## CMO3-11 [MED] `action_submit` resets `_history_idx` after disk I/O

### Problem

`input/widget.py:763-786`. The flow is:

1. L770: `self._save_to_history(text)` — appends to in-memory `_history`,
   THEN writes file (`os.replace` is synchronous; 10–100ms on slow disks per
   the audit).
2. L781: `self._history_idx = -1`.

Between L770 and L781, a held Up arrow can fire `action_history_prev` which
reads the stale `_history_idx`. The new entry is in `_history` (good) but
the index isn't `-1` yet.

### Fix

Move the in-memory `_history_idx = -1` write into `_save_to_history`
immediately after the `_history.append(text)` call, BEFORE the file write
begins. Concretely (`input/_history.py:107`):

```python
self._history.append(text)
self._history_idx = -1  # CMO3-11: reset index before slow disk I/O
payload = _serialize_history_entries(self._history)
...
```

Then remove the redundant `self._history_idx = -1` at `widget.py:781`. Comment
the remaining `_history_idx = -1` at the rollback site (L132-134 inside the
OSError branch) — that one should also remain `-1` because the in-memory
append was rolled back. The rollback already does `self._history.insert(...)`
which restores prior state; if pre-call `_history_idx` was `-1` (user wasn't
browsing), `-1` is correct. If pre-call was not `-1`, the user was browsing
when they hit Enter, which currently makes `action_submit` save the browsed
entry text — the post-rollback `-1` is still the right answer because the
in-memory state has been restored to its pre-call shape (text not appended).

Caveat: tests that monkeypatch `_save_to_history` to a no-op and rely on the
old reset-at-widget.py:781 location will break. Audit existing tests; update.

### Tests (2)

- `test_history_idx_reset_before_disk_write` — patch `os.replace` to
  `time.sleep(0.05)`; call `action_submit`; in a worker thread call
  `action_history_prev` after 10ms; assert it loads the newly-appended entry
  (i.e. `_history_idx` was already `-1` when the prev fired).
- `test_history_idx_after_failed_disk_write` — patch `os.replace` to raise
  `OSError`; submit; assert `_history_idx == -1` AND `text` not in
  `_history` (rollback restored prior state).

---

## CMO3-12 [MED] Alt+Up/Alt+Down: gate on modal-active

### Problem

`input/widget.py:1010-1016`. `action_jump_turn_prev_from_composer` and
`action_jump_turn_next_from_composer` call
`self.app.action_jump_turn_prev/next()` unconditionally. With a focus-capturing
modal on the stack, the turn-jump still fires under the modal.

### Fix

Guard both actions at the head:

```python
def action_jump_turn_prev_from_composer(self) -> None:
    if self.app.has_focus_capturing_modal():
        return  # CMO3-12: modal owns the keyboard
    self.app.action_jump_turn_prev()

def action_jump_turn_next_from_composer(self) -> None:
    if self.app.has_focus_capturing_modal():
        return  # CMO3-12
    self.app.action_jump_turn_next()
```

Note: `has_focus_capturing_modal()` correctly exempts `MinSizeBackdrop` and
`WorkspaceOverlay`, so turn-jump continues to work when only those are on the
stack — consistent with CMO3-1.

### Tests (1)

- `test_alt_up_blocked_by_modal` — push a `ContextMenu` (or fake
  focus-capturing modal); call `action_jump_turn_prev_from_composer`; assert
  `app.action_jump_turn_prev` was NOT invoked.

---

## CMO3-13 [MED] `_hide_completion_overlay` doesn't cancel auto-close timer

### Problem

`completion_list.py:288-308`, `app.py:672-680`,
`input/_path_completion.py:82-93`. `_hide_completion_overlay` resets state
flags but does NOT cancel `VirtualCompletionList._auto_close_timer`. If a
modal is pushed while the timer is pending, the timer eventually fires and
posts `AutoDismiss`. The bubble handler (`widget.py:897-902`) re-runs
`_resolve_assist(NONE)` — idempotent today, but any future handler attached to
the bubble might react unexpectedly while a modal is up.

### Fix

In `_hide_completion_overlay`, defensively cancel the auto-close timer:

```python
def _hide_completion_overlay(self) -> None:
    ...
    self._set_searching(False)
    self._overlay_commands_only = False
    self._path_overlay_pending = False
    # CMO3-13: cancel any pending auto-close timer so a deferred bubble doesn't
    # fire under a modal.
    try:
        from hermes_cli.tui.completion_list import VirtualCompletionList
        clist = self.screen.query_one(VirtualCompletionList)  # type: ignore[attr-defined]
        clist._cancel_auto_close()
    except Exception:  # il-ex-1-exempt: list absent or app unmounted; timer benign
        pass
```

### Tests (1)

- `test_hide_completion_overlay_cancels_auto_close_timer` — schedule the timer
  via `_maybe_schedule_auto_close`; assert `_auto_close_timer is not None`;
  call `_hide_completion_overlay`; assert `_auto_close_timer is None`.

---

## CMO3-14 [MED] `_confirm_model` / `_inject_reasoning_command` clobber draft stash

### Problem

`overlays/config.py:821-847, 919-936`. Both routines:

1. Call `inp.save_draft_stash()` (which is a no-op when `_history_idx != -1`
   because `save_draft_stash` only stashes when at the live draft).
2. Set `inp.value = "/model …"` (or `/reasoning …`).
3. Call `inp.action_submit()`.

Step 2 writes through `load_text(...)`, firing `on_text_area_changed`. The
audit's claim is precise: at `widget.py:712-715` the "user edited mid-browse"
branch sets `_history_idx = -1` when `text != _history[idx]`. Then at L718-720
the draft-stash guard runs:

```python
if draft_stash is not None and self._history_idx == -1:
    if self.text != draft_stash:
        self._draft_stash = None
```

So the picker's "save the draft" assumption fails on two counts:

- If the user opened the picker while NOT browsing history
  (`_history_idx == -1`), `save_draft_stash()` already stored the live text;
  then `inp.value = "/model …"` flips `_history_idx` to -1 (already there)
  and wipes `_draft_stash` because `text != draft_stash`.
- If the user opened the picker WHILE browsing history,
  `save_draft_stash()` is a no-op (only stashes at -1); the value write
  flips `_history_idx` to -1 and the stash field stays None.

Either way, the draft is lost.

### Fix

Two options. Spec 23 picks Option B (externalize the stash) for symmetry with
the rest of the overlay state. Option A is documented for comparison.

**Option A (rejected):** Set `inp._history_loading = True` around the
`inp.value = …` write. Side effects: `on_text_area_changed` would skip the
mid-browse guard but ALSO skip ghost re-resolution, leaving stale ghost state
through the picker confirm. Functional but fragile — relies on a flag
documented as "currently loading from history".

**Option B (accepted):** Have `ConfigOverlay` store the draft externally and
restore it after `action_submit`:

```python
# overlays/config.py, near other instance state
self._draft_before_inject: str | None = None

def _stash_draft_before_inject(self, inp) -> None:
    self._draft_before_inject = inp.text if inp._history_idx == -1 else None

def _confirm_model(self, value: str) -> None:
    ...
    try:
        from hermes_cli.tui.input.widget import HermesInput
        inp = self.app.query_one(HermesInput)
        self._stash_draft_before_inject(inp)
        inp.value = f"/model {cmd_args}"
        inp.action_submit()
        # CMO3-14: action_submit clears the input. Restore the draft as the
        # post-submit live text.
        if self._draft_before_inject:
            inp.load_text(self._draft_before_inject)
        self._draft_before_inject = None
    except Exception:
        _log.warning(...)
    ...
```

Same shape for `_inject_reasoning_command`.

Remove the unused `inp.save_draft_stash()` calls at L835 and L929 — they were
dead code given the mid-browse-edit reset.

**Known tradeoff (flash):** `inp.action_submit()` clears the input widget; the
`inp.load_text(self._draft_before_inject)` call immediately after restores it.
Textual renders between coroutine steps, so users on slow terminals may see a
single-frame flash of an empty composer. This is acceptable: the sequence
completes within the same event-loop tick on the main thread (both calls are
synchronous from the overlay perspective), so Textual batches them into one
layout pass in practice. If the flash proves observable in testing, move the
`load_text` call into a `call_after_refresh` callback — but do not do so by
default (premature complexity).

### Tests (2)

- `test_confirm_model_preserves_draft` — set `inp.text = "live draft"`,
  `_history_idx = -1`; call `_confirm_model("gpt-x")`; await; assert
  `inp.text == "live draft"`.
- `test_inject_reasoning_command_preserves_draft` — same pattern with
  `_inject_reasoning_command("high")`.

---

## CMO3-15 [LOW] Rename `_apply_assist` → `_apply_assist_for_tests`

### Problem

`input/_history.py:43-52`. `_apply_assist` is a compat shim that delegates to
`_resolve_assist` when present and falls back to direct `widget.suggestion`
writes when not. The shim is documented as "Compat shim for unit fakes" — the
production code path always has `_resolve_assist` available.

### Fix

Rename `_apply_assist` → `_apply_assist_for_tests`. Update all call sites
in `_history.py` (there are ~13 calls throughout the file: L196, L338, L352,
L358, L368, L377, L383, L386, L391, L395, L400, L403, and the definition at
L43) and any other internal callers. The rename is mechanical; no behaviour
change.

This also makes the docstring's intent explicit: the function is the test
shim, not a parallel write site.

CMO3-17's concern is closed by this rename: the ILASSIST-1 AST sweep already
flags direct `self.assist =` writes outside `_resolve_assist`. Direct calls
to `_apply_assist_for_tests` are now visibly test-only; production code
discovered to call it should be moved to `self._resolve_assist` directly.

### Tests

N/A — rename. Verify by ripgrep: zero references to `_apply_assist` (without
the `_for_tests` suffix) after the change.

---

## CMO3-16 [LOW] `SkillPickerOverlay.dismiss` redundant override

### Problem

`overlays/skill_picker.py:317-322, 329, 348`. `SkillPickerOverlay.dismiss()`
is defined as `self.remove()`. `ModalOverlayMixin.dismiss_overlay()` also
calls `self.remove()` for ephemeral overlays. `_dispatch_selected` and
`_insert_selected_fragment` call `self.dismiss()` directly;
`action_dismiss_picker` calls `self.dismiss_overlay()` (per
MOD-R-* refactor). Both converge at `on_unmount` (mixin) which pops the
stack.

### Fix

Delete the local `dismiss(self)` method. Update the two call sites
(`_dispatch_selected:329` and `_insert_selected_fragment:348`) to call
`self.dismiss_overlay()` instead.

Note: the comment at L329 currently reads `# calls dismiss_overlay() per existing
delegation`, which is incorrect — `dismiss()` calls `remove()`, not
`dismiss_overlay()`. That misleading comment disappears with the deleted method
and updated call sites.

After the change: every ephemeral overlay uses `dismiss_overlay()` as the
single public teardown verb. Permanent overlays (ConfigOverlay, ContextMenu,
InterruptOverlay) override `dismiss_overlay()` to skip `remove()`.

### Tests

N/A — refactor. The existing skill-picker dismiss tests should continue to
pass unchanged.

---

## CMO3-17 [LOW] `_apply_assist` in `_HistoryMixin._show_subcommand_completions`

### Problem

`input/_history.py:330-358`. Calls `_apply_assist(self, AssistKind.OVERLAY)`
and `_apply_assist(self, AssistKind.NONE)`. The ILASSIST-1 AST gate audits
direct `self.assist =` writes; `_apply_assist` calls bypass it.

### Fix

CMO3-15 renames the shim to `_apply_assist_for_tests`. CMO3-17 then updates
the three call sites in `_show_subcommand_completions` to call
`self._resolve_assist` directly when present, with a hasattr fallback for the
test-shim path:

```python
def _show_subcommand_completions(self, command: str, fragment: str) -> None:
    ...
    if not options:
        # CMO3-17: prefer _resolve_assist; fall back to test shim for unit fakes.
        resolver = getattr(self, "_resolve_assist", None)
        if callable(resolver):
            resolver(AssistKind.NONE)
        else:
            _apply_assist_for_tests(self, AssistKind.NONE)
        return
    ...
```

This is identical in behaviour to the current `_apply_assist` shim but makes
the production code path visible to the ILASSIST-1 reader. The AST gate is
NOT widened — the rename plus the explicit `_resolve_assist` preference makes
the intent clear without grammar changes.

### Tests (1)

- `test_show_subcommand_completions_uses_resolve_assist` — patch
  `self._resolve_assist`; call `_show_subcommand_completions("model", "")`
  with empty `_slash_subcommands`; assert resolver called with
  `AssistKind.NONE`.

---

## CMO3-18 [LOW] `ConfigOverlay._focus_active_tab` swallows `NoMatches`

### Problem

`overlays/config.py:229-233`. `call_after_refresh(self._focus_active_tab)`;
`_focus_active_tab` queries `OptionList` widgets by id and swallows
`NoMatches`. In races (e.g. tab not yet composed; app already exiting) focus
silently fails to land.

### Fix

Log at debug level on `NoMatches`:

```python
def _focus_active_tab(self) -> None:
    try:
        widget = self.query_one(...)
    except NoMatches:  # il-ex-1-exempt: tab not yet composed
        _log.debug("ConfigOverlay._focus_active_tab: no OptionList for active tab; focus skipped")
        return
    widget.focus()
```

### Tests

N/A — diagnostic improvement only.

---

## CMO3-19 [LOW] `ContextMenu._show_token` not bumped on dismiss

### Problem

Same root cause as CMO3-4 — `context_menu.py:222, 307-334`. WID2-8 added
`_show_token` and bumps it in `show()` only.

### Fix

Implemented by the CMO3-4 fix — bump `_show_token` in `dismiss_overlay()`
BEFORE state mutation. CMO3-19 closes with the CMO3-4 fix.

### Tests

Covered by the CMO3-4 test `test_dismiss_bumps_show_token`.

---

## CMO3-20 [LOW] `InterruptOverlay.on_key` ambiguous accelerator

### Problem

`overlays/interrupt.py:773-782`. For UNDO/CLARIFY/APPROVAL kinds the
single-char accelerator matches `event.key == choice.id` OR
`event.key == choice.id[:1]`. With choice ids `["yes", "yolo"]`, key `"y"`
matches `"yes"` first (loop iteration order).

### Fix

Two-pass match: prefer exact id match; only fall back to first-char match
when no exact match exists AND first-char collisions are absent:

```python
# CMO3-20: deterministic accelerator — exact id wins; first-char only when unambiguous.
if payload.kind in (InterruptKind.UNDO, InterruptKind.CLARIFY, InterruptKind.APPROVAL) \
        and len(event.key) == 1 and event.key.isalpha():
    # Pass 1: exact id match
    for choice in payload.choices:
        if event.key == choice.id:
            self.dismiss_current(choice.id)
            event.prevent_default()
            return
    # Pass 2: first-char match only when no other choice shares the same first char
    candidates = [c for c in payload.choices if c.id[:1] == event.key]
    if len(candidates) == 1:
        self.dismiss_current(candidates[0].id)
        event.prevent_default()
        return
    # Multiple candidates share the first letter → require explicit selection;
    # do not dismiss. (Log at debug for diagnostics.)
    if len(candidates) > 1:
        _log.debug(
            "InterruptOverlay: ambiguous accelerator %r matches %d choices; key dropped",
            event.key, len(candidates),
        )
```

### Tests (2)

- `test_interrupt_accelerator_ambiguous_first_char_drops` — payload with
  choices `["yes", "yolo"]`; fire `key="y"`; assert NO `dismiss_current` call.
- `test_interrupt_accelerator_unambiguous_first_char_matches` — choices
  `["yes", "no"]`; fire `key="y"`; assert dismissed with `"yes"`.

---

## Implementation order

**Phase 1 (HIGH, structural primitives first):**

1. CMO3 shared primitive: `_OverlayTokenGuard` in
   `hermes_cli/tui/input/_token_guard.py`. Pure module, no callers yet.
2. CMO3-1: `_open_skill_picker` block-guard exempts non-focus-capturing.
3. CMO3-4 + CMO3-19: `ContextMenu.dismiss_overlay()` bumps `_show_token`;
   add `--modal` re-check after second await.
4. CMO3-3: paste guard via `_OverlayTokenGuard`.
5. CMO3-2: `watch_items` preserves highlighted across batches.

**Phase 2 (MED, behavior-changing fixes):**

6. CMO3-10: clear `_path_overlay_pending` in `_resolve_assist(OVERLAY)`.
7. CMO3-13: cancel auto-close timer in `_hide_completion_overlay`.
8. CMO3-11: move `_history_idx = -1` into `_save_to_history`.
9. CMO3-14: externalize draft stash in `ConfigOverlay`.
10. CMO3-5: clear ghost on `FilesDropped`.
11. CMO3-7: refocus `HermesInput` in `dismiss_top_modal` exception branch.
12. CMO3-12: gate Alt+Up/Alt+Down on modal-active.
13. CMO3-6: atomic `pop_drop_undo_state` with lock in `WatchersService`.

**Phase 3 (MED diagnostic + LOW):**

14. CMO3-8: log unexpected `InterruptOverlay.dismiss_overlay` route.
15. CMO3-9: defensive `try/except AttributeError` around `ev.stop()`.
16. CMO3-20: two-pass `InterruptOverlay` accelerator.
17. CMO3-18: debug-log `NoMatches` in `_focus_active_tab`.
18. CMO3-15: rename `_apply_assist` → `_apply_assist_for_tests`.
19. CMO3-17: use `_resolve_assist` in `_show_subcommand_completions`.
20. CMO3-16: delete `SkillPickerOverlay.dismiss` override.

**Test budget:** ~26 tests total.

- CMO3-1: 2; CMO3-2: 3; CMO3-3: 2; CMO3-4 + CMO3-19: 2; CMO3-5: 2; CMO3-6: 1;
  CMO3-7: 1; CMO3-8: 1; CMO3-9: 1; CMO3-10: 2; CMO3-11: 2; CMO3-12: 1;
  CMO3-13: 1; CMO3-14: 2; CMO3-17: 1; CMO3-20: 2.
- CMO3-15, CMO3-16, CMO3-18: N/A (rename / refactor / diagnostic).

Total: 26.
