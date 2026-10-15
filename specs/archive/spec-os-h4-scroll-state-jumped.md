# OutputPanel Scroll State — OS-H4: JUMPED → PINNED bypass fix

**Status:** IMPLEMENTED
**Date:** 2026-05-03
**Branch base:** `feat/textual-migration`
**Addresses:** OS-H4
**Test file:** `tests/tui/test_os_h4_scroll_state_jumped.py`
**Estimated tests:** 4

---

## Summary

`OutputPanel._user_scrolled_up` is a property backed by `scroll_state`
(W-11 tri-state: `PINNED`, `ANCHORED`, `JUMPED`). The setter has a
correctness gap: writing `False` unconditionally writes
`scroll_state = PINNED`, even when the current state is `JUMPED`. This
collapses `JUMPED → PINNED` through a direct bool write, bypassing the
contract that says `JUMPED → PINNED` may only happen via `watch_scroll_y`
reaching the live edge.

Two callers write `_user_scrolled_up = False` and are therefore affected:

- **`watch_scroll_y`** (`output_panel.py:140`) — correct usage; this is the
  legitimate `JUMPED → PINNED` path, but it must go through the guard in the
  setter, not around it. The fix must not block this caller.
- **`app.py:1460`** — `echo_user_message` writes `False` after mounting a user
  message panel to re-engage auto-scroll. If the user had navigated away to a
  browse jump (`JUMPED`) and immediately submitted a new message, this write
  would snap `scroll_state` to `PINNED` before the panel has scrolled back to
  the live edge, clearing the jump-hint badge prematurely.

The fix is two coupled lines in the same file:

1. A guard in the setter that makes `JUMPED → PINNED` via `False` a no-op.
2. A direct `scroll_state = PINNED` write in `watch_scroll_y` so the
   legitimate live-edge transition continues to work after the setter guard
   silences the indirect path.

---

## Issues

### OS-H4 — `_user_scrolled_up` setter collapses `JUMPED → PINNED` directly

**Site:** `hermes_cli/tui/widgets/output_panel.py:89–92`

**Problem:**

```python
@_user_scrolled_up.setter
def _user_scrolled_up(self, v: bool) -> None:
    """W-11: writing True → ANCHORED; writing False → PINNED."""
    self.scroll_state = ScrollState.ANCHORED if v else ScrollState.PINNED
```

When `scroll_state == JUMPED` and a caller writes `_user_scrolled_up = False`,
the setter writes `scroll_state = PINNED`. The W-11 contract requires that
`JUMPED → PINNED` happen only when `watch_scroll_y` confirms the viewport is
at the live edge (`new_y >= max_scroll_y - 1`). A direct bool write cannot
confirm this condition, so the write must be a no-op.

Affected call sites that write `False`:

| Site | Condition | Before | After |
|---|---|---|---|
| `watch_scroll_y:140` | `new_y >= max_scroll_y - 1` (live edge confirmed) | `JUMPED → PINNED` — coincidentally correct because geometry guard fires first | After fix: setter would return early for `JUMPED`; replaced with direct `scroll_state = PINNED` write — still correct |
| `app.py:1460` (`echo_user_message`) | User submitted a message; may be in any scroll state | `JUMPED → PINNED` (clobbers jump hint before live edge) | `JUMPED` preserved; pin-on-scroll-to-bottom proceeds normally |

**Note on `watch_scroll_y`:** after the setter guard lands, the existing
`self._user_scrolled_up = False` at line 140 would become a no-op for the
`JUMPED` state — silencing the one legitimate `JUMPED → PINNED` path. The
fix therefore also updates `watch_scroll_y` to write `scroll_state` directly,
making the live-edge intent explicit and keeping the setter contract clean.

**Fix — setter guard + direct write in `watch_scroll_y`:**

Setter (`output_panel.py:89–92`):

```python
@_user_scrolled_up.setter
def _user_scrolled_up(self, v: bool) -> None:
    """W-11: writing True → ANCHORED; writing False → PINNED.

    JUMPED → PINNED is not allowed via a bool write; that transition
    must only happen via watch_scroll_y confirming the live edge.
    """
    if not v and self.scroll_state == ScrollState.JUMPED:
        return  # JUMPED→PINNED only via watch_scroll_y reaching live edge
    self.scroll_state = ScrollState.ANCHORED if v else ScrollState.PINNED
```

`watch_scroll_y` (`output_panel.py:138–141`): replace the indirect write with
a direct `scroll_state` assignment so it is not silenced by the new setter guard:

```python
if self.max_scroll_y > 0 and new_y >= self.max_scroll_y - 1:
    was_scrolled = self._user_scrolled_up
    self.scroll_state = ScrollState.PINNED  # live edge confirmed; direct write
    if was_scrolled:
```

**Behavior table:**

| Caller | State before | `v` | Before fix | After fix |
|---|---|---|---|---|
| `watch_scroll_y` (live edge) | `PINNED` | `False` | `PINNED` | `PINNED` (direct write, unchanged) |
| `watch_scroll_y` (live edge) | `ANCHORED` | `False` | `PINNED` | `PINNED` (direct write, unchanged) |
| `watch_scroll_y` (live edge) | `JUMPED` | N/A | `PINNED` (via old setter) | `PINNED` (via direct `scroll_state` write) |
| `echo_user_message` | `JUMPED` | `False` | `PINNED` — jump hint cleared early | `JUMPED` preserved — no-op |
| `echo_user_message` | `ANCHORED` | `False` | `PINNED` | `PINNED` (unchanged) |
| `echo_user_message` | `PINNED` | `False` | `PINNED` | `PINNED` (unchanged) |
| `on_mouse_scroll_up` | any | `True` | `ANCHORED` | `ANCHORED` (guard only applies to `v=False`) |
| `action_pause_scroll` toggle | `JUMPED` | `True` | `ANCHORED` | `ANCHORED` (`v=True` takes the ANCHORED branch; guard not triggered) |

**Tests (`TestOSH4`):**

- `test_setter_false_preserves_jumped` — construct a minimal `OutputPanel`
  stub with `scroll_state = ScrollState.JUMPED`; call
  `panel._user_scrolled_up = False`; assert `panel.scroll_state == ScrollState.JUMPED`.

- `test_setter_false_pins_when_anchored` — set `scroll_state = ANCHORED`;
  write `_user_scrolled_up = False`; assert `scroll_state == PINNED`.

- `test_setter_false_pins_when_already_pinned` — set `scroll_state = PINNED`;
  write `_user_scrolled_up = False`; assert `scroll_state == PINNED`.

- `test_setter_true_sets_anchored_regardless_of_state` — for each state in
  `(PINNED, ANCHORED, JUMPED)`: write `_user_scrolled_up = True`; assert
  `scroll_state == ANCHORED`. (Parametrize or loop; counts as one test.)

---

## Implementation order

1. **Setter guard** (`output_panel.py:89–92`) — add the `if not v and … JUMPED: return` guard. This is the core fix; do it first.
2. **`watch_scroll_y` direct write** (`output_panel.py:139–140`) — replace `self._user_scrolled_up = False` with `self.scroll_state = ScrollState.PINNED` so the live-edge path continues to work correctly after the setter guard lands.

Both changes are in the same file. They must land together in the same commit — applying the setter guard without the `watch_scroll_y` update would break the live-edge `JUMPED → PINNED` transition.

---

## Acceptance criteria

- [ ] `_user_scrolled_up` setter returns early (no `scroll_state` write) when
  `v is False` and `scroll_state == ScrollState.JUMPED`
- [ ] `watch_scroll_y` writes `self.scroll_state = ScrollState.PINNED` directly
  at the live-edge condition; the old `self._user_scrolled_up = False` line is
  removed
- [ ] All 4 new tests pass; tests are pure Python (no Textual `App` runtime)
- [ ] `pytest tests/tui/test_os_h4_scroll_state_jumped.py` passes
- [ ] No regressions: `pytest tests/tui/test_invariants.py` passes
