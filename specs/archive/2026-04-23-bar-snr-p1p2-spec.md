# Bar SNR — P1/P2 Polish Spec

**Audit source:** `2026-04-23-status-bar-snr-audit.md`  
**Violations addressed:** V6, V7, V8, V9, V10, V11  
**Depends on:** `2026-04-23-bar-snr-p0-spec.md` (S0-A through S0-E must be done first)  
**Status:** IMPLEMENTED

---

## Summary

Six targeted changes that complete the bar SNR cleanup after the P0 pass:

| ID | Fix | Violation |
|---|---|---|
| S1-A | YOLO badge → fixed left-edge color stripe | V6 |
| S1-B | Breadcrumb sticky-only (visible only when block out of viewport) | V7 |
| S1-C | Model name dim after 2s stability; brief flash on change | V8 |
| S1-D | Session label hidden when session count == 1 | V9 |
| S1-E | Cross-bar flash coordination: suppress right-side tips when hint-bar is flashing | V10 |
| S1-F | Responsive collapse indicator: show `…` when fields are dropped | V11 |

All changes are in `hermes_cli/tui/widgets/status_bar.py`, `hermes_cli/tui/app.py`,
and `hermes_cli/tui/hermes.tcss`.

---

## S1-A — YOLO badge → fixed left-edge color stripe

**Violation:** V6  
**File:** `hermes_cli/tui/widgets/status_bar.py`

### Problem

`⚡YOLO` is inline with `model_name` as bold yellow text. A dangerous global mode
shares visual weight with a static config string. The badge has no fixed position —
it can be anywhere in the center of the bar depending on model name length. Users
scanning only the right side (state token) or only the left side (bar) may miss it.

### Fix

Replace inline `⚡YOLO` with a **fixed left-anchored badge** present only when
active. When YOLO is off, no space is reserved — the badge is absent entirely.

#### Remove inline YOLO from render (all width branches)

In the full-width block (≥60 cols), locate and remove:

```python
# Before:
t.append(model, style="dim")
if yolo_mode:
    t.append(" ⚡YOLO", style="bold yellow")

# After:
t.append(model, style="dim")
# (yolo_mode handled in left-edge zone below)
```

Same removal for the narrow and minimal branches.

#### Add left-edge YOLO zone (beginning of render, before all branches)

At the top of `StatusBar.render`, before the `if width < 40` branch. Use the
existing `_vars` dict (already computed at render start) — do NOT re-fetch:

```python
# S1-A: fixed-position mode badge
yolo_mode = getattr(app, "yolo_mode", False)

if yolo_mode:
    _yolo_bg = _vars.get("status-warn-color", "#FFA726")
    t.append(" YOLO ", style=f"bold black on {_yolo_bg}")
    t.append(" ")
```

When YOLO is off, nothing is appended — no reserved space, no dim placeholder.
This places YOLO at the absolute left of the bar, position 0, with an inverse-color
background rather than bold text. Dimmed YOLO is still visual clutter; gone is cleaner.

#### CSS: no additional rules needed

`on {_yolo_bg}` is inline Rich style, not a CSS class. The background block is
sufficient without a TCSS rule.

---

## S1-B — Breadcrumb sticky-only

**Violation:** V7  
**File:** `hermes_cli/tui/widgets/status_bar.py`, `hermes_cli/tui/app.py`

### Problem

`status_active_file` shows the path being edited as a persistent breadcrumb for the
entire duration of any file-touching tool. But the ToolPanel tool block already
shows this path at full fidelity. The breadcrumb is only non-redundant when the
tool block has scrolled off the top of the viewport.

### Fix

Add a new app reactive `status_active_file_offscreen: bool`. `OutputPanel` (the
main scrollable container) sets it `True` when the user has scrolled and a file
is active; `StatusBar` renders the breadcrumb only when `True`.

`ToolPanel` (`hermes_cli/tui/tool_panel.py`) is a single-tool detail panel; it
does NOT scroll. The scrollable that holds all tool blocks is `OutputPanel`
(`hermes_cli/tui/widgets/__init__.py`, `class OutputPanel(ScrollableContainer)`),
which already has `watch_scroll_y` at line 260. That is the correct hook site.

#### New reactive in `app.py`

```python
status_active_file_offscreen: reactive[bool] = reactive(False)
```

#### OutputPanel.watch_scroll_y — extend the existing method

In `hermes_cli/tui/widgets/__init__.py`, add one line at the end of the existing
`watch_scroll_y` body (do NOT add a `super()` call — `ScrollableContainer` does
not define `watch_scroll_y` and calling super would raise `AttributeError`):

```python
def watch_scroll_y(self, old_y: float, new_y: float) -> None:
    # ... existing body unchanged ...
    self._update_active_file_offscreen()  # S1-B: add this line at the end

def _update_active_file_offscreen(self) -> None:
    try:
        app = self.app
    except Exception:
        return
    active_file = getattr(app, "status_active_file", "")
    if not active_file:
        app.status_active_file_offscreen = False
        return
    # Conservative: if user has scrolled at all and a file is active, show breadcrumb
    app.status_active_file_offscreen = self.scroll_y > 0
```

This is conservative: if the user has scrolled at all and a file is active, treat
the breadcrumb as necessary. An exact per-block coordinate check can be added later.

Also clear `status_active_file_offscreen` at each `status_active_file = ""` site
in `app.py` (lines 1521, 1787, 1791, 1795):

```python
# Add alongside each status_active_file = "" assignment:
self.status_active_file_offscreen = False
```

#### StatusBar.render: gate breadcrumb on offscreen flag (lines 524–534)

```python
# Before:
active_file = str(getattr(app, "status_active_file", ""))
if active_file and width >= 60:
    file_glyph = _nf_or_text("", "editing", app=app)
    t.append(f"  {file_glyph} ", style="dim")
    ...

# After:
active_file = str(getattr(app, "status_active_file", ""))
offscreen = getattr(app, "status_active_file_offscreen", False)
if active_file and offscreen and width >= 60:
    file_glyph = _nf_or_text("", "editing", app=app)
    t.append(f"  {file_glyph} ", style="dim")
    max_path = max(10, width // 4)
    display_path = (
        active_file if len(active_file) <= max_path
        else "…" + active_file[-(max_path - 1):]
    )
    t.append(display_path, style="dim")
```

Register the new reactive in `StatusBar.on_mount`:

```python
for attr in (
    ...,
    "status_active_file_offscreen",
):
    self.watch(app, attr, self._on_status_change)
```

---

## S1-C — Model name dim post-stability; flash on change

**Violation:** V8  
**File:** `hermes_cli/tui/widgets/status_bar.py`, `hermes_cli/tui/app.py`

### Problem

Model name is rendered at the same `"dim"` weight as ctx_label and session — visually
equal to dynamic content. But model name is near-constant within a session. The user
shouldn't need to notice it unless it just changed.

### Fix

Add `_model_changed_at: float` timestamp to StatusBar. When the model changes,
render it at full brightness for 2s, then revert to dim. 

#### StatusBar: track model change time

`import time` must be at **module top** — NOT inside `render()` or `_on_model_change`.
`render()` fires every frame; an inline import there adds a dict lookup overhead on
every paint. Add to the existing module-level imports in `status_bar.py`:

```python
import time as _time  # module top — not inside render() or callbacks
```

In `on_mount`, initialize the timestamp and register the watcher (no handle
storage — `watch()` returns None):

```python
def on_mount(self) -> None:
    ...
    self._model_changed_at: float = 0.0
    self.watch(app, "status_model", self._on_model_change)

def _on_model_change(self, _model: str = "") -> None:
    self._model_changed_at = _time.monotonic()
    self.refresh()
    self.set_timer(2.1, self.refresh)  # re-dim after 2s
```

#### StatusBar.render — conditional model style

```python
# In render(), computed ONCE before all width branches:
_model_age = _time.monotonic() - getattr(self, "_model_changed_at", 0.0)
_model_style = "bold" if _model_age < 2.0 else "dim"
```

Then in **each** width branch (≥60, 40–60, <40) replace the existing
`t.append(model, style="dim")` with `t.append(model, style=_model_style)`.
All three branches have their own `t.append(model, ...)` call — each must be
updated individually.

The bold flash is 2s; after that the model name returns to `"dim"`. No
animation, no shimmer — just a style swap.

---

## S1-D — Session label hidden when session count == 1

**Violation:** V9  
**File:** `hermes_cli/tui/widgets/status_bar.py`, `hermes_cli/tui/app.py`

### Problem

`session_label` is always rendered, even in the overwhelmingly common single-session
case where it provides zero discrimination value.

### Fix

Add `session_count: reactive[int] = reactive(1)` to `HermesApp` (if not already
present). Increment/decrement when sessions are created/destroyed.

#### `app.py`

```python
session_count: reactive[int] = reactive(1)
```

#### `services/sessions.py` — update session_count in `poll_session_index`

`poll_session_index` (line 109) is the single central place where `_session_records_cache`
is updated when the session list changes. Add `session_count` sync there:

```python
def poll_session_index(self) -> None:
    ...
    if records != self.app._session_records_cache or active_id != self.app._session_active_id:
        self.app._session_records_cache = records
        self.app._session_active_id = active_id
        self.app.session_count = len(records)  # ← add this line
        self.refresh_session_bar()
        self.app._sync_compact_visibility()
```

Also set `session_count` in `init_sessions` (line 41) after the initial records
load, so it's correct from startup:

```python
# At the end of init_sessions, after _session_records_cache is set:
self.app.session_count = len(self.app._session_records_cache)
```

#### `StatusBar.render` — gate session label

```python
session_label = str(getattr(app, "session_label", "") or "")
session_count = getattr(app, "session_count", 1)

# Only render session label when multiple sessions exist
if session_count <= 1:
    session_label = ""
```

Apply this suppression before the existing abbreviation logic (lines 453–459).

Also add `session_count` to `StatusBar.on_mount`'s watcher loop so StatusBar
re-renders when the count changes:

```python
self.watch(app, "session_count", self._on_status_change)
```

No other changes needed — the rest of the render logic already handles `session_label == ""` gracefully.

---

## S1-E — Cross-bar flash coordination

**Violation:** V10  
**File:** `hermes_cli/tui/widgets/status_bar.py`

### Problem

HintBar and StatusBar render independently. When a flash is active on HintBar,
the StatusBar's right-side idle affordance (`F1 help · /commands` from S0-B) can
still be visible — two competing transient text elements in the same 2-line band.
Neither knows about the other's state.

### Fix

In `StatusBar.render`, check `FeedbackService` for an active hint-bar flash.
If one is active, suppress the right-side idle state text (replacing it with a
dim dash or nothing).

```python
# Near the top of render(), after getting app:
_feedback = getattr(app, "feedback", None)
_hintbar_flashing = (
    _feedback is not None
    and _feedback.peek("hint-bar") is not None
)
```

In the idle state block (after the `elif _status_err:` branch):

```python
else:
    if _hintbar_flashing:
        # HintBar is already showing a message; suppress competing text
        state_t = Text("  ", style="dim")  # minimal spacer only
    else:
        k = self._get_key_color()  # S0-B added this to StatusBar
        state_t = Text.from_markup(
            f" [bold {k}]F1[/] [dim]help[/dim]  ·  [bold {k}]/[/][dim]commands[/dim]"
        )
```

This requires `app.feedback` to be the `FeedbackService` instance — already true
after R4 services refactor. No changes to `FeedbackService` itself.

**Limitation:** `peek()` is called passively inside `render()` — it does not
trigger a re-render. Suppression takes effect on StatusBar's next scheduled
render (driven by any other reactive change or poll). There is no watcher on
FeedbackService flash state. This is acceptable: the window where both texts
are visible simultaneously is at most one render cycle, and flashes are
infrequent.

---

## S1-F — Responsive collapse indicator

**Violation:** V11  
**File:** `hermes_cli/tui/widgets/status_bar.py`

### Problem

When width < 40 (minimal branch), session label and the compaction bar are silently
omitted. Users at very narrow terminals have no affordance indicating the bar has
suppressed state. (Note: the **narrow** branch, width 40–60, still shows model name
leading — it is not meaningfully "collapsed". The indicator is for the **minimal**
branch where more content is genuinely absent.)

### Fix

When width < 40 and at least one field was suppressed, append a dim `…` indicator
before the state token, only if space permits.

Introduce a boolean `_fields_dropped` flag inside `render`, initialized to `False`:

```python
_fields_dropped = False
```

Set it **only in the minimal branch** (width < 40):

```python
if width < 40 or (compact and width < 70):
    # ... existing minimal render ...
    _fields_dropped = True  # compaction bar + session hidden at this size
```

Do NOT set `_fields_dropped` in the narrow (40–60) branch — model, YOLO, and session
are still shown there; the `…` would be misleading.

Before the final padding+state_t assembly, inject the indicator:

```python
# Full block final assembly — adjust order:
if _fields_dropped:
    spare = width - t.cell_len - state_t.cell_len
    if spare >= 3:
        t.append(" …", style="dim")
pad = max(0, width - t.cell_len - state_t.cell_len)
t.append(" " * pad)
t.append_text(state_t)
```

`Text.cell_len` is a property on Rich's `Text` class — no call needed.

---

## Tests

Target file: `tests/tui/test_bar_snr_p1p2.py`

| ID | Test |
|---|---|
| T01 | YOLO active: render starts with ` YOLO ` block at cell 0 |
| T02 | YOLO active: `⚡YOLO` substring absent from render output |
| T03 | YOLO inactive: no `YOLO` in render output, no reserved left space |
| T04 | YOLO background style: contains `on #` (background color applied) |
| T05 | Breadcrumb hidden when `status_active_file_offscreen=False` |
| T06 | Breadcrumb shown when `status_active_file_offscreen=True` |
| T07 | Breadcrumb hidden when `status_active_file=""` even if offscreen flag True |
| T08 | `_update_active_file_offscreen` sets `False` when `scroll_y == 0` |
| T09 | `_update_active_file_offscreen` sets `True` when `scroll_y > 0` and file active |
| T10 | Model style `bold` within 2s of `_model_changed_at` |
| T11 | Model style `dim` after 2s of `_model_changed_at` |
| T12 | `_on_model_change` updates `_model_changed_at` |
| T13 | Session label absent when `session_count == 1` |
| T14 | Session label present when `session_count == 2` |
| T15 | Session label absent when `session_count == 1` regardless of `session_label` value |
| T16 | `_hintbar_flashing=True` → state_t is minimal spacer, not affordance text |
| T17 | `_hintbar_flashing=False` → state_t contains `F1` affordance |
| T18 | `feedback.peek("hint-bar")` returning None → not flashing |
| T19 | `feedback.peek("hint-bar")` returning a FlashState → flashing |
| T20 | Narrow render (width=55): `…` absent — narrow branch does NOT drop fields |
| T21 | Minimal render (width=35) with spare ≥ 3: `…` present in output |
| T22 | Minimal render (width=35): minimal branch triggers collapse indicator |
| T23 | Full-width render (width=80): `…` absent |
| T24 | Minimal render with no spare (state_t fills remaining width): `…` absent |
