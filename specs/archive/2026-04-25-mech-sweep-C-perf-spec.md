# TUI Mechanical Sweep C — Performance Micro-Fixes

**Status:** IMPLEMENTED 2026-04-25
**Implemented:** 0744d6c56
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** Audit §4 (`docs/audit_tui_full_2026-04-25.md`)
**Test file:** `tests/tui/test_mech_sweep_perf.py`
**Estimated tests:** 7
**Cross-spec:** PERF-1 line 398 hex literal `#888888` overlaps **CSS-2 in spec D**
(mech-sweep D / CSS). Order-of-merge handling spelled out below.

---

## Summary

Four small performance fixes left over from the P1–P7 audit:

- Cache `Style()` instances in `completion_list.py` (currently rebuilt per
  candidate per render at 60fps).
- Null `_stale_timer` after `.stop()` in `tools_overlay.on_unmount` to match
  the `_refresh_timer` pattern.
- Defensive no-op guard in `WatchersService.on_compact` — kept as a
  zero-risk one-liner with an explanatory comment; see PERF-3 caveat.
- Null + unmount guard around the streaming-block flush-slow timer
  reassignment (covers **both** call sites: `append_line` line 254 and
  `_flush_pending` line 461 — same pattern, same risk).

No event-loop blockers were found in the audit; these are micro-optimisations.

---

## PERF-1 — Cache Style objects in `completion_list.py`

### Problem

`hermes_cli/tui/completion_list.py:355,381,398` build `Style(...)` instances
inside `_styled_candidate()` / empty-state render, called once per visible row
per render at up to 60 fps:

```python
# line 355
strip = strip.apply_style(Style(bgcolor=empty_bg))
# line 381
base_style = Style() if selected else Style(dim=True)
# line 398
t.append(f"  →  {c.insert_text}", style=Style(dim=True, color="#888888"))
```

Note: line 376 `self._selected_style` is **already cached** (set in
`__init__` and refreshed by `_refresh_fuzzy_color()` at line 137). PERF-1
extends the same pattern to the three remaining sites above.

### Fix

The widget already has a skin-refresh helper `_refresh_fuzzy_color()` (line
128) called from `__init__` indirectly via `on_mount`/`refresh_theme()`
(line 143). Reuse it — do **not** invent a new `refresh_theme` hook (one
already exists).

In `__init__` add three new cached fields next to `_selected_style`
(line 113):

```python
def __init__(self) -> None:
    super().__init__()
    ...
    self._selected_style: Style = Style(bgcolor="#3A5A8C")  # existing
    # PERF-1 caches:
    self._style_text_normal: Style = Style(dim=True)
    self._style_text_selected: Style = Style()
    self._style_path_suffix: Style = Style(dim=True, color="#888888")  # see spec D / CSS-2
    self._style_empty: Style = Style(bgcolor="#2A2000")
```

Extend `_refresh_fuzzy_color()` to refresh `_style_empty` from the
`completion-empty-bg` CSS variable (which it already reads into
`_completion_empty_bg`). Add **one** line inside the existing try block
(do not modify the existing `except Exception: pass`; logging promotion
is a separate concern, not in scope for this spec):

```python
def _refresh_fuzzy_color(self) -> None:
    try:
        css = self.app.get_css_variables()
        ...
        empty_bg = css.get("completion-empty-bg", "#2A2000")
        self._completion_empty_bg: str = empty_bg
        self._style_empty = Style(bgcolor=empty_bg)  # <-- new
    except Exception:
        pass  # unchanged
```

Replace the three call sites:

| Line | Before | After |
|------|--------|-------|
| 355  | `strip.apply_style(Style(bgcolor=empty_bg))` | `strip.apply_style(self._style_empty)` |
| 381  | `Style() if selected else Style(dim=True)` | `self._style_text_selected if selected else self._style_text_normal` |
| 398  | `Style(dim=True, color="#888888")` | `self._style_path_suffix` |

`_style_text_normal`/`_style_text_selected` are skin-independent
(no color, just `dim`) — they never need invalidation. Only
`_style_empty` and `_style_path_suffix` (the latter only after spec D lands)
need refresh on theme reload.

### Cross-spec coordination with spec D

Spec D / CSS-2 replaces the `#888888` literal at line 398 with a CSS-var
lookup. Two merge orders are valid; pick the matching block.

**Spec C (this) merges first.** Implement exactly as the table above —
`_style_path_suffix` is initialized to the literal `#888888` in `__init__`
and never refreshed. Add this comment at the field declaration:

```python
# TODO(spec-D/CSS-2): swap literal for css.get("path-suffix-color", "#888888")
self._style_path_suffix: Style = Style(dim=True, color="#888888")
```

When spec D lands, its implementer:
1. Removes the literal from `__init__` (initialize to `Style(dim=True)`).
2. Adds inside `_refresh_fuzzy_color()`:
   ```python
   path_color = css.get("path-suffix-color", "#888888")
   self._style_path_suffix = Style(dim=True, color=path_color)
   ```
3. Removes the TODO comment.

**Spec D merges first.** Replace this spec's `__init__` line for
`_style_path_suffix` with `Style(dim=True)` (no color), and add the
`_refresh_fuzzy_color()` block from step 2 above as part of this spec's
implementation. Drop the `#888888` literal from this spec entirely.

### Tests (3)

All three tests instantiate the widget directly without a running app.
No pilot.

**Important pattern (per project memory `feedback_textual_property_mock.md`):
Textual `Widget.app` is a read-only property** that raises `NoActiveAppError`
when no app is running. Tests that need to stub `self.app` must use
`PropertyMock`, not direct attribute assignment:

```python
from unittest.mock import PropertyMock, patch, MagicMock

mock_app = MagicMock()
mock_app.get_css_variables.return_value = {"completion-empty-bg": "#FF0000"}
with patch.object(type(widget), "app", new_callable=PropertyMock, return_value=mock_app):
    widget._refresh_fuzzy_color()
```

Test 1 does NOT touch `self.app` (only `_styled_candidate`, which uses
local references and `self._fuzzy_match_style`/`self._style_*`), so no
PropertyMock is needed there.

- `test_styles_cached_across_renders` — instantiate widget; build a
  non-`PathCandidate` (or `PathCandidate` with `insert_text == display`)
  with empty `match_spans` so only the post-loop append at line 390 fires
  and line 398 (path suffix) is skipped; capture
  `id(widget._style_text_normal)` and `id(widget._style_text_selected)`;
  call `widget._styled_candidate(c, selected=True)` then
  `widget._styled_candidate(c, selected=False)` 50× each; assert the
  cached ids are unchanged after all calls. **Then** in the same test,
  build a `PathCandidate` with `display="x"`, `insert_text="x.py"`,
  `match_spans=()` (empty tuple — matches the dataclass annotation in
  `path_search.py:39`); call `_styled_candidate(c, selected=False)`; the
  last entry in `Text._spans` is the `"  →  x.py"` suffix span; assert
  `span.style is widget._style_path_suffix`. Identity holds because
  `Text.append(text, style=style_obj)` stores the Style object as-is in
  `_spans` (verified locally on Rich 14.3.3 / 15.0). Without this leg, a
  regression that re-inlines `Style(dim=True, color="#888888")` at line
  398 would not be caught.
- `test_style_empty_invalidated_on_skin_refresh` — capture
  `id(widget._style_empty)`; stub `widget.app` via `PropertyMock` (see
  pattern above) so `get_css_variables()` returns
  `{"completion-empty-bg": "#FF0000", "fuzzy-match-color": "#FFD866",
  "cursor-selection-bg": "#3A5A8C"}`; call
  `widget._refresh_fuzzy_color()`; assert `id(widget._style_empty)`
  changed AND `widget._style_empty.bgcolor == Color.parse("#FF0000")`
  (import `from rich.color import Color`; Rich's `Color` supports
  equality on parsed instances — verified locally on Rich 14.3.3 and
  documented stable in 15.0).
- `test_styled_candidate_returns_cached_base_style` — instantiate widget;
  build a `Candidate` with `display="abc"` and `match_spans=((1, 2),)`
  (so post-loop append at line 390 fires for the trailing `"c"`); call
  `_styled_candidate(c, selected=False)`; iterate `Text._spans` (Rich's
  documented `Span(start, end, style)` namedtuple list); locate the span
  covering offset 2; assert its `.style is widget._style_text_normal`
  (object identity). Avoids monkey-patching `Style.__init__` (which
  breaks Rich internals — Rich constructs Styles inside `Text.render`).

---

## PERF-2 — Null `_stale_timer` after stop in `ToolsScreen.on_unmount`

(Class is `ToolsScreen` — `Screen` subclass — defined at
`hermes_cli/tui/tools_overlay.py:240`. The file name is legacy.)

### Problem

`hermes_cli/tui/tools_overlay.py:371-376` (`ToolsScreen.on_unmount`):

```python
def on_unmount(self) -> None:
    if self._stale_timer is not None:
        self._stale_timer.stop()
    if self._refresh_timer is not None:
        self._refresh_timer.stop()
        self._refresh_timer = None  # ← only this one nulls
```

Asymmetry — `_refresh_timer` is nulled, `_stale_timer` is not. If the widget
remounts (rare but possible for screen overlays), the stale handle persists.

### Fix

```python
def on_unmount(self) -> None:
    if self._stale_timer is not None:
        self._stale_timer.stop()
        self._stale_timer = None
    if self._refresh_timer is not None:
        self._refresh_timer.stop()
        self._refresh_timer = None
```

### Tests (1)

- `test_stale_timer_nulled_on_unmount` — instantiate
  `ToolsScreen(snapshot=[])` *without* mounting (no `set_interval` call
  possible without a running app loop); manually assign
  `screen._stale_timer = MagicMock()` and
  `screen._refresh_timer = MagicMock()`; call `screen.on_unmount()`;
  assert `screen._stale_timer is None` AND
  `screen._refresh_timer is None` AND both mocks' `.stop()` were called
  exactly once.

---

## PERF-3 — Defensive no-op guard in `WatchersService.on_compact`

### Caveat (read first — corrected from earlier draft)

`hermes_cli/tui/app.py:340` declares `compact: reactive[bool] = reactive(False)`
with **default** `always_update=False`. Per Textual reactive semantics,
`self.compact = current_value` is **deduplicated by the framework** — the
watcher does **not** fire on identity assignment. So the audit's "fires on
every reactive change" wording (audit §4 P3, line 105) is technically wrong
for the steady state.

**HIGH-1 fix (fresh-eye review 2026-04-25):** the previous draft proposed
`if self.app.compact == value: return` at the top of `on_compact`. **That
guard is wrong.** Textual sets the reactive descriptor's stored value
**before** calling the watcher, so by the time `watch_compact(value)` runs,
`self.compact == value` is *always* True. The proposed guard would
short-circuit the body **every single call**, breaking `add_class`,
`remove_class`, and the `ToolPanel` `--compact` sync entirely.

**Decision: keep PERF-3 with the corrected mechanism below.** It still
protects against direct service calls and a future `always_update=True`
flip; it just must compare against a *cached previous-seen value*, not
against the live reactive (which has already been updated).

### Problem

`hermes_cli/tui/services/watchers.py:99` `on_compact(value: bool)` runs a
`query(ToolPanel)` loop and a `sync_compact_visibility()` call. Cheap when
DOM is small, but quadratic-ish under churn. Signature is single-arg
(verified at watchers.py:99 and app.py:2491).

### Fix

Add a private cache field on `WatchersService.__init__` (default `None`
to force the first real call through):

```python
class WatchersService:
    def __init__(self, app: "HermesApp") -> None:
        self.app = app
        ...
        self._last_compact_value: bool | None = None  # PERF-3 cache
```

Then at the top of `on_compact`:

```python
def on_compact(self, value: bool) -> None:
    # PERF-3: dedupe against last-seen value. The reactive descriptor on
    # HermesApp is already updated to `value` by the time this runs, so
    # we cannot compare against `self.app.compact` here — see the
    # caveat above for the failure mode.
    if self._last_compact_value == value:
        return
    self._last_compact_value = value
    # existing body
```

> Signature verified single-arg `(self, value: bool)`. Textual passes the
> new value only; the `(old, new)` watcher form requires explicit
> `def watch_x(self, old, new)` declaration on the host class.
>
> Note: `_last_compact_value` defaulting to `None` (not `False`) is
> deliberate — it guarantees the very first `on_compact(False)` after
> service construction still runs the body, ensuring `density-compact`
> class state and `ToolPanel --compact` start in a consistent baseline.

### Tests (2)

- `test_on_compact_noop_when_value_unchanged` — instantiate
  `WatchersService` with a `MagicMock` app; manually set
  `service._last_compact_value = True` (simulating a prior call);
  call `service.on_compact(True)`; assert `mock_app.query.assert_not_called()`
  AND `mock_app.query_one.assert_not_called()` AND
  `mock_app.add_class.assert_not_called()` AND
  `mock_app.remove_class.assert_not_called()`. (Asserting *all four*
  DOM entry points are untouched proves the guard short-circuited
  before any body branch.)
- `test_on_compact_first_call_runs_body` — instantiate `WatchersService`
  with a `MagicMock` app; assert `service._last_compact_value is None`;
  call `service.on_compact(False)` (the reactive default); assert
  `service._last_compact_value is False` AND
  `mock_app.remove_class.called` (proves the body ran on the first
  call after construction even though `value` matches the reactive
  default).

---

## PERF-4 — Null + unmount guard around streaming-block timer reassignment

### Problem

`hermes_cli/tui/tool_blocks/_streaming.py` does the same stop+reassign
pattern at **two** sites:

```python
# line 254 (inside append_line, slow-mode trigger from external pipeline)
self._render_timer.stop()
self._render_timer = self.set_interval(1 / 60, self._flush_pending)

# line 460–461 (inside _flush_pending, slow-mode self-trigger)
self._render_timer.stop()
self._render_timer = self.set_interval(1 / 10, self._flush_pending)
```

If either is called concurrently with `on_unmount` (which also stops the
timer at line 266), the already-stopped handle's `.stop()` call is a noop
in Textual but the reassignment can resurrect a timer on an unmounted
widget. The existing `on_unmount` (lines 264–276) wraps each `.stop()` in
`try/except Exception: pass` — that swallow is out-of-scope here, but the
fragility is the symptom this fix addresses.

### Fix

Add **two** fields in `__init__` (alongside `_completed: bool = False` at
line 131):

```python
self._is_unmounted: bool = False
self._render_timer: Timer | None = None  # was set only in on_mount; pre-init for guard safety
```

Note: `_render_timer` is currently set **only** in `on_mount` (line 165) —
no `__init__` declaration exists today. The new field declaration creates
the attribute for the first time in `__init__`; `on_mount` line 165 still
performs the runtime assignment unchanged (it just overwrites the `None`
sentinel).

The `_render_timer = None` pre-init avoids `AttributeError` if the
guarded code path ever runs before `on_mount` (currently it shouldn't,
but the guard `if self._render_timer is not None` would otherwise crash
instead of short-circuit). Type is `textual.timer.Timer` — import as
`from textual.timer import Timer` (under `TYPE_CHECKING` is fine since
`set_interval` returns one at runtime).

In `on_unmount`, set the flag **first** (before any `.stop()` calls):

```python
def on_unmount(self) -> None:
    self._is_unmounted = True
    try:
        self._render_timer.stop()
    except Exception:
        pass  # existing — out of scope for PERF-4
    ...
```

Replace **both** call sites with the same guard:

```python
# at line 254 (append_line) AND line 460-461 (_flush_pending)
if self._render_timer is not None:
    self._render_timer.stop()
    self._render_timer = None
if not self._is_unmounted:
    self._render_timer = self.set_interval(1 / 60, self._flush_pending)  # or 1/10
```

(Line 619 is also a `.stop()` call but does **not** reassign — it stays
out of scope.)

### Tests (1)

- `test_flush_slow_does_not_resurrect_timer_after_unmount` — instantiate
  `StreamingToolBlock` directly (no pilot). Steps in this exact order:
  1. Manually assign `block._render_timer = MagicMock()`,
     `block._spinner_timer = MagicMock()`, `block._duration_timer = MagicMock()`.
     Capture `original_timer = block._render_timer` for later assertion.
  2. Set `block._pending = []` (verified at `_streaming.py:466` —
     `_flush_pending` short-circuits at `if not self._pending: return`
     after running the slow-trigger block).
  3. Patch `block.set_interval = MagicMock()` (BEFORE step 4 — so any
     accidental reassignment is captured).
  4. Call `block.on_unmount()`; assert `block._is_unmounted is True`.
  5. Set `block._flush_slow = False`, `block._completed = False`,
     `block._last_line_time = time.monotonic() - 10.0` (drives the
     line 458 `now - _last_line_time > 2.0` branch into the slow-trigger
     block we want to exercise).
  6. Call `block._flush_pending()`.
  7. Assert all of:
     - `block._render_timer is None` (new guard nulled it)
     - `block.set_interval.assert_not_called()` (unmount flag suppressed reassign)
     - `original_timer.stop.assert_called_once()` (proves the slow-trigger
       block was actually entered and the new `if self._render_timer is not None`
       guard fired — without this, an unrelated upstream `return` could
       silently satisfy the first two assertions).

---

## Implementation order

1. **PERF-2** + **PERF-4** first — pure null-safety, zero risk. PERF-4
   covers both line 254 and line 461 in one change.
2. **PERF-3** — single-line guard with the value-comparison caveat.
   Decision is locked: keep the guard with the explanatory comment.
3. **PERF-1** — Style cache. See the **Cross-spec coordination with spec D**
   subsection in PERF-1 above for the two merge-order branches; pick the
   matching one based on which spec landed first.

---

## Test file layout

```python
# tests/tui/test_mech_sweep_perf.py

class TestPerf1StyleCache: ...        # 3 tests
class TestPerf2StaleTimerNulled: ...  # 1 test
class TestPerf3CompactGuard: ...      # 2 tests
class TestPerf4FlushSlowGuard: ...    # 1 test
# Total: 7 tests
```

All tests use targeted instantiation + `MagicMock` for `self.app` and
timers. No `pilot.pause()`, no full `App.run_test()`. Pattern: bypass
`on_mount` by manually injecting timer attributes after `__init__`.
