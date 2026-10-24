# TUI UX Audit — Pass 9 (Deep Audit 2026-04-21)

## Overview

Deep audit of the full TUI from a UI/UX lens. Found 22 issues across 6 themes.
Three implementation phases, ~60 tests.

**Branch:** `feat/tui-ux-audit-pass9`

---

## Issues Found

### Theme A — Feedback Gaps (Silent Failures)

**A1 — CodeBlockFooter copy has no flash feedback**  
ToolHeader shows ✓ after copy (500ms). CodeBlockFooter copy button is silent.  
User doesn't know if copy worked.  
Fix: Same pattern as ToolHeader — swap glyph to ✓, restore after 500ms.

**A2 — Rerun ('r' key) provides no feedback**  
`ToolRerunRequested` message is posted, but user sees no visual cue.  
Fix: After posting, call `self._header_bar.flash_rerun()` on the ToolHeaderBar.
Add `flash_rerun()` to ToolHeaderBar: sets `_status_glyph` to `⟳` for 600ms via
`_status_glyph.set_state("streaming")` + `set_timer(0.6, _restore)`.

**A3 — OmissionBar [+]/[-] buttons not keyboard-accessible**  
Mouse-only. When StreamingToolBlock overflows, no keyboard path to expand/collapse.
OmissionBar actual methods: `_do_expand_one()` / `_do_collapse_one()`.  
Fix: Add to `ToolPanel.BINDINGS`:
```python
Binding("j", "omission_expand", "More lines", show=False),
Binding("k", "omission_collapse", "Fewer lines", show=False),
```
`action_omission_expand()` / `action_omission_collapse()` on ToolPanel:
- Query `OmissionBar` via `self._body_pane.query(OmissionBar).first()` (or `try/except NoMatches`)
- Call `bar._do_expand_one()` / `bar._do_collapse_one()`

**A4 — Unrecognized slash command is silent**  
User types `/foobar` and submits. No hint. `_handle_tui_command()` in app.py handles
known TUI slash commands; unknown ones fall through to agent. Fix: In
`_handle_tui_command()` (or at the top of `on_hermes_input_submitted()`), after
`_handle_tui_command()` returns False for a `/`-prefixed input, check against
known commands before routing to agent:

```python
_KNOWN_SLASH_COMMANDS = frozenset([
    "/loop", "/schedule", "/anim", "/yolo", "/verbose",
    "/model", "/reasoning", "/skin", "/fast", "/easteregg",
    "/help", "/queue", "/btw", "/clear",
])
```

In `on_hermes_input_submitted()`, after the `_handle_tui_command()` early-return check,
add:
```python
if isinstance(text, str) and text.startswith("/"):
    cmd = text.split()[0].lower()
    if cmd not in _KNOWN_SLASH_COMMANDS:
        self._flash_hint(f"Unknown command: {cmd}  (F1 for help)", 3.0)
        return
```
`_flash_hint()` exists at app.py:2044. This intercepts before agent routing.

### Theme B — Navigation & Discovery

**B1 — Browse mode entry is undiscoverable**  
No hint appears before browse_mode is active. Fix: Append to tip list in
`StatusBar._get_idle_tips()` (widgets.py:2417). Currently 5 tips; add 3 more.

**B2 — Detail level (L0–L3) not visible when panel focused**  
StatusBar shows `BROWSE ▸3/10` but no current level. Fix: Add
`browse_detail_level: reactive[int] = reactive(0)` to HermesApp. In
`_apply_browse_focus()` (called from `watch_browse_index`), after focusing the panel,
read `panel.detail_level` and set `self.browse_detail_level = panel.detail_level`.
In `StatusBar.render()` (browse badge section), append ` · L{level}` to badge.

Also watch ToolPanel.detail_level changes while browsing: connect
`watch_detail_level` on ToolPanel to post a message or set app reactive.
Simplest: in ToolPanel `watch_detail_level(self, val)`, if this panel is the
current browse focus (`self.app.browse_mode and self.app.browse_index == my_idx`),
set `self.app.browse_detail_level = val`. But finding `my_idx` requires querying
dom — too expensive. Better approach: ToolPanel posts `LevelChanged(level)` message;
HermesApp handles it and updates `browse_detail_level` if `browse_mode`.

**B3 — Right-click ContextMenu absent from F1 help; ToolPanel bindings absent**  
The F1 help widget is `KeymapOverlay` (not HelpOverlay). Need to find the actual
class and its content-building method to add:
- "Tool Panel (when focused)" section with all ToolPanel bindings
- "Mouse & Right-click" section

**B4 — CompletionOverlay empty state doesn't explain why**  
Fix: Add `empty_reason: reactive[str] = reactive("")` to `VirtualCompletionList`
(completion_list.py). In `render_line()` for empty state (when `len(items) == 0`),
map reason to display text:
```python
_REASON_TEXT = {
    "": "No results",
    "path_not_found": "Path not found",
    "no_slash_match": "No matching command",
    "too_short": "Keep typing…",
}
msg = _REASON_TEXT.get(self.empty_reason, "No results")
```
Reset `empty_reason = ""` in `watch_items` when new items arrive.

Callers set the reason before clearing items:
- `PathSearchProvider`: set `"path_not_found"` when walk yields nothing
- `HermesInput._update_slash_completions`: set `"no_slash_match"` if filtered empty
- Short-query guard: set `"too_short"` if query < 2 chars before path search fires

### Theme C — Countdown & Timer Polish

**C1 — Overlay countdown color transition is discrete**  
`_tick_countdown` fires 1x/second; color jumps at 5s boundary.
`_countdown_total` already exists as class var (line 2853, default 30).
Fix: Store `_countdown_start_time: float = 0.0` in `CountdownMixin`.
Initialize in `_start_countdown()`:
```python
self._countdown_start_time = time.monotonic()
```
In `_build_countdown_strip(remaining, total, width)` (line 2896),
compute color via full-range lerp:
```python
import time as _time
elapsed = _time.monotonic() - self._countdown_start_time
t = min(1.0, elapsed / max(1, total))  # 0.0 at start → 1.0 at expiry
primary = "#5f87d7"   # $primary default
error = "#ef5350"     # $error default
color = lerp_color(primary, error, t)
```
This replaces the discrete 5s-threshold logic.

**C2 — Countdown color is only urgency signal (color-blind)**  
Fix: In `_build_countdown_strip()`, prefix the bar text:
```python
_accessible = os.environ.get("HERMES_NO_UNICODE") or os.environ.get("HERMES_ACCESSIBLE")
if not _accessible:
    if remaining <= 1:
        prefix = "⚠⚠ "
    elif remaining <= 3:
        prefix = "⚠ "
    else:
        prefix = ""
else:
    prefix = ""
```
`os` is already imported in widgets.py.

### Theme D — Animation & Motion

**D1 — Shimmer ignores `reduced-motion` setting**  
`HermesApp` gains `reduced-motion` class when `HERMES_REDUCED_MOTION=1`.
Character shimmer (HintBar, VirtualCompletionList) still runs.
Fix: In shimmer render methods, add early return:
- `HintBar._render_shimmer()` (or `render()` shimmer branch): check
  `self.app.has_class("reduced-motion")` → return plain text strip.
- `VirtualCompletionList._render_shimmer_row()` (line 173): same guard.

**D2 — AnimationClock divisor not validated**  
`subscribe(0, cb)` → ZeroDivisionError on `tick % 0`. Negative divisor silently broken.
Fix in `AnimationClock.subscribe()` (animation.py:150):
```python
def subscribe(self, divisor: int, callback: Callable[[], None]) -> _ClockSubscription:
    original = divisor
    divisor = max(1, int(divisor))
    if original != divisor:
        import logging
        logging.getLogger(__name__).warning(
            "AnimationClock: divisor %r clamped to %d", original, divisor
        )
    sub_id = self._next_id
    self._next_id += 1
    self._subscribers[sub_id] = (divisor, callback)
    return _ClockSubscription(self, sub_id)
```

**D3 — PulseMixin MRO is silently broken**  
`class Foo(Widget, PulseMixin)` doesn't animate. No error. MRO comment in docstring
only (line 193).
Fix: Add `__init_subclass__` classmethod to PulseMixin (animation.py:190):
```python
@classmethod
def __init_subclass__(cls, **kw: object) -> None:
    super().__init_subclass__(**kw)
    mro_names = [c.__name__ for c in cls.__mro__]
    pm_pos = mro_names.index("PulseMixin") if "PulseMixin" in mro_names else -1
    widget_pos = next((i for i, n in enumerate(mro_names) if n == "Widget"), -1)
    if 0 <= widget_pos < pm_pos:
        import warnings
        warnings.warn(
            f"{cls.__name__}: PulseMixin must appear before Widget in class bases. "
            f"Use: class {cls.__name__}(PulseMixin, Widget, ...)",
            stacklevel=2,
        )
```

### Theme E — Layout & Visual Consistency

**E1 — CompletionOverlay 40/60 split wasteful when preview empty**  
When `highlighted_candidate is None`, preview panel is blank but still 60% wide.
Fix: In `HermesApp.watch_highlighted_candidate()` (app.py:1339), after updating
PreviewPanel, also update CompletionOverlay class:
```python
try:
    from hermes_cli.tui.completion_overlay import CompletionOverlay as _CO
    comp = self.query_one(_CO)
    if val is None:
        comp.add_class("--no-preview")
    else:
        comp.remove_class("--no-preview")
except NoMatches:
    pass
```
CSS in `hermes.tcss`:
```css
CompletionOverlay.--no-preview PreviewPanel {
    display: none;
}
CompletionOverlay.--no-preview VirtualCompletionList {
    width: 1fr;
}
```

**E2 — ToolPanel hover/focus ring inconsistency**  
Focused panel: `$accent 10%`. ToolHeader hover: `$accent 8%`.
Unfocused ToolPanel body hover: nothing.
Fix in `hermes.tcss`:
```css
ToolPanel:hover {
    background: $accent 5%;
}
```
This creates 3-tier: hover (5%) → header hover (8%) → focused (10%).

**E3 — Density-compact drops padding to 0**  
StatusBar, HintBar, ImageBar lose horizontal breathing room.
Fix in `hermes.tcss`: change all `.density-compact StatusBar`,
`.density-compact HintBar`, `.density-compact ImageBar` padding from `0` to `0 1`.
Keep MessagePanel margin and ReasoningPanel margin at 0.

**E4 — DiffAffordance hidden on narrow terminal with no fallback**  
`DiffAffordance { display: none }` at <60 cols. No indication diff exists.
Fix: FooterPane already has `_diff_affordance: DiffAffordance | None = None` (line 256).
Add `_diff_kind: str = ""` instance var (set when `update_summary` detects diff kind).
Override `on_resize()` (already exists at line 287): when `self.size.width < 60`
and `_diff_kind != ""`, update `_content` to append a `±` glyph in `$warning` color.
When width ≥ 60, restore normal `_content` (without the glyph suffix).

### Theme F — Help & Discoverability

**F1+F2 — KeymapOverlay missing ToolPanel bindings + mouse shortcuts**  
F1 opens `KeymapOverlay`. Content built in `_update_content()` method via
`_CONTENT_WIDE` and `_CONTENT_NARROW` class-level strings (lines 3491–3539).
Need to add:
1. "Tool Panel (when focused)" section with d/D/0-3/enter/space/y/Y/r/j/k
2. "Mouse & Right-click" section with context menu, path click, drag-file

**F3 — StatusBar hints don't include browse/animation tips**  
StatusBar._get_idle_tips() (widgets.py:2417) returns 5 tips. Add 3 more to the list
before `self._idle_tips_cache = tips`:
```python
tips.extend([
    f"[bold {k}]Alt+↑↓[/] [dim]browse panels[/dim]{sep}[bold {k}]0–3[/] [dim]detail level[/dim]",
    f"[bold {k}]F8[/] [dim]FPS debug HUD[/dim]{sep}[bold {k}]^B[/] [dim]anim config[/dim]",
    f"[bold {k}]/anim[/] [dim]loading animations[/dim]{sep}[bold {k}]/skin[/] [dim]change theme[/dim]",
])
```
Note: `_idle_tips_cache` is reset to None on theme change (if applicable); tips rebuild.

---

## Implementation Plan

### Phase 1 — Feedback Gaps (A1–A4, F3) — ~22 tests

#### A1: CodeBlockFooter copy flash

File: `hermes_cli/tui/widgets.py` → `CodeBlockFooter`

Copy button has `id="code-copy-action"` (Static). Access via `self.query_one("#code-copy-action", Static)`.
Add `_orig_copy_label: str` instance var.
On copy click:
1. `_orig_copy_label = btn.label` (or store in `__init__`)
2. Update label to `ICON_COPY_OK` (✓ glyph from constants)
3. Add CSS class `--flash-copy`
4. `self.set_timer(0.5, self._restore_copy_btn)`

`_restore_copy_btn()`: restore label, remove class.

CSS in `hermes.tcss`:
```css
CodeBlockFooter .--flash-copy {
    color: $success;
}
```

Tests (5):
- Copy click changes glyph to ✓
- Glyph restores after 500ms
- Multiple rapid clicks reset timer
- `--flash-copy` class added then removed
- `color: $success` applied during flash

#### A2: Rerun flash feedback

File: `hermes_cli/tui/tool_header_bar.py` → `ToolHeaderBar`

Add method:
```python
def flash_rerun(self) -> None:
    """Flash ⟳ on StatusGlyph for 600ms to confirm rerun queued."""
    if self._status_glyph is None:
        return
    self._status_glyph.set_state("streaming")  # Shows ⟳ and pulses
    self.set_timer(0.6, self._restore_after_rerun)

def _restore_after_rerun(self) -> None:
    if self._status_glyph is None:
        return
    # Restore to 'ok' or whatever the last finished state was
    self._status_glyph.set_state(self._last_state or "ok")
```

Add `_last_state: str = "pending"` instance var to ToolHeaderBar, updated in `set_state()`.

File: `hermes_cli/tui/tool_panel.py` → `ToolPanel.action_rerun()`

After `self.post_message(ToolRerunRequested(...))`:
```python
if self._header_bar is not None:
    self._header_bar.flash_rerun()
```

Tests (4):
- Pressing 'r' calls flash_rerun on _header_bar
- StatusGlyph shows streaming state for 600ms
- Restores to last known state after 600ms
- No-op when _header_bar is None

#### A3: OmissionBar keyboard bindings

File: `hermes_cli/tui/tool_panel.py` → `ToolPanel`

Add to `BINDINGS`:
```python
Binding("j", "omission_expand", "Expand output", show=False),
Binding("k", "omission_collapse", "Collapse output", show=False),
```

Add methods:
```python
def action_omission_expand(self) -> None:
    try:
        from hermes_cli.tui.tool_blocks import OmissionBar
        bar = self._body_pane.query_one(OmissionBar)
        bar._do_expand_one()
    except Exception:
        pass

def action_omission_collapse(self) -> None:
    try:
        from hermes_cli.tui.tool_blocks import OmissionBar
        bar = self._body_pane.query_one(OmissionBar)
        bar._do_collapse_one()
    except Exception:
        pass
```

Note: `_body_pane` is the `BodyPane` instance stored on ToolPanel. OmissionBar is
mounted inside `StreamingToolBlock` which is inside `BodyPane`. Use broad `query()`
not `query_one()` to traverse nested containers if needed.

Tests (4):
- 'j' calls OmissionBar._do_expand_one when bar present
- 'k' calls OmissionBar._do_collapse_one when bar present
- No exception when OmissionBar absent (no overflow)
- Works at L2 and L3 detail levels

#### A4: Unrecognized slash command hint

File: `hermes_cli/tui/app.py`

Add module-level constant near top of file (after imports):
```python
_KNOWN_SLASH_COMMANDS: frozenset[str] = frozenset([
    "/loop", "/schedule", "/anim", "/yolo", "/verbose",
    "/model", "/reasoning", "/skin", "/fast", "/easteregg",
    "/help", "/queue", "/btw", "/clear",
])
```

In `on_hermes_input_submitted()`, after the `_handle_tui_command()` return check,
before agent routing:
```python
if isinstance(text, str) and text.startswith("/"):
    cmd = text.split()[0].lower()
    if cmd not in _KNOWN_SLASH_COMMANDS:
        self._flash_hint(f"Unknown command: {cmd}  (F1 for help)", 3.0)
        return
```

Tests (7):
- `/foobar` → hint flashed, submit suppressed
- `/loop` → no hint, passes through
- `/FOOBAR` (uppercase) → caught (case-insensitive)
- Input starting with `/` but empty after → treated as unknown
- Flash duration is 3.0s (verify `_flash_hint_expires` set correctly)
- Agent not called for unknown command
- `/queue` not flagged as unknown (it's in the list)

#### F3: StatusBar idle hints expansion

File: `hermes_cli/tui/widgets.py` → `StatusBar._get_idle_tips()`

Append 3 tips before `self._idle_tips_cache = tips`:
```python
tips.extend([
    f"[bold {k}]Alt+↑↓[/] [dim]browse panels[/dim]{sep}[bold {k}]0–3[/] [dim]detail level[/dim]",
    f"[bold {k}]F8[/] [dim]FPS HUD[/dim]{sep}[bold {k}]^B[/] [dim]anim config[/dim]",
    f"[bold {k}]/anim[/] [dim]animations[/dim]{sep}[bold {k}]/skin[/] [dim]themes[/dim]",
])
```

Tests (3):
- 8 tips total (was 5)
- Browse hint present in list
- F8 hint present in list

---

### Phase 2 — Navigation & Discovery (B1–B4, C1–C2) — ~22 tests

#### B1: Browse mode hint (covered by F3 above — Alt+↑↓ tip)
No additional code beyond F3 tip insertion.

#### B2: Detail level badge in browse status

File: `hermes_cli/tui/app.py` → HermesApp

Add reactive:
```python
browse_detail_level: reactive[int] = reactive(0)
```

File: `hermes_cli/tui/tool_panel.py` → `ToolPanel`

Add message class:
```python
class DetailLevelChanged(Message):
    def __init__(self, level: int) -> None:
        super().__init__()
        self.level = level
```

In `watch_detail_level(self, val: int)`:
```python
self.post_message(self.DetailLevelChanged(val))
```

File: `hermes_cli/tui/app.py` → HermesApp

Handle the message (only update if in browse mode and this panel is focused):
```python
def on_tool_panel_detail_level_changed(self, msg: ToolPanel.DetailLevelChanged) -> None:
    if self.browse_mode and msg.sender is self.focused:
        self.browse_detail_level = msg.level
```

Also update in `_apply_browse_focus()` after focusing panel:
```python
if panel is not None and hasattr(panel, "detail_level"):
    self.browse_detail_level = panel.detail_level
```

File: `hermes_cli/tui/widgets.py` → `StatusBar.render()`

In browse badge section, read `self.app.browse_detail_level`:
```python
level = getattr(self.app, "browse_detail_level", 0)
badge = f"BROWSE ▸{self.app.browse_index + 1}/{self.app._browse_total} · L{level}"
```

Tests (4):
- Badge shows `· L0` when panel at L0
- Badge shows `· L3` at L3
- Badge updates when 'd' pressed to cycle level
- Badge absent when browse_mode is False

#### B3 + F1 + F2: KeymapOverlay additions

KeymapOverlay has `_CONTENT_WIDE` and `_CONTENT_NARROW` string constants (lines 3491–3539)
and `_update_content()` method. Append two new sections to both string constants:

Section 1 — "Tool Panel (when focused)":
```
d / D        cycle detail level forward / back
0 – 3        jump to detail level directly
enter        toggle L1 / L2
space        collapse / restore
y / Y        copy output / copy input
r            rerun tool
j / k        expand / collapse output (if overflowed)
```

Section 2 — "Mouse & Right-click":
```
Right-click tool      context menu (copy · expand · rerun)
Click path or URL     open in editor / browser
Drag file to input    attach as @token
```

Tests (4):
- KeymapOverlay content includes "Tool Panel" section
- Content includes 'r' key description
- Content includes "Mouse" section
- Content includes "Right-click tool" entry

#### B4: CompletionOverlay empty state reasons

File: `hermes_cli/tui/completion_list.py` → `VirtualCompletionList`

Add reactive (after line 84):
```python
empty_reason: reactive[str] = reactive("")
```

Add class-level dict:
```python
_REASON_TEXT: ClassVar[dict[str, str]] = {
    "": "No results",
    "path_not_found": "Path not found",
    "no_slash_match": "No matching command",
    "too_short": "Keep typing…",
}
```

In `render_line()`, empty state branch:
```python
msg = self._REASON_TEXT.get(self.empty_reason, "No results")
```

In `watch_items()`, add:
```python
if new:
    self.empty_reason = ""  # Clear reason when results arrive
```

Callers (identify exact files — PathSearchProvider, HermesInput):
- Set `vcl.empty_reason = "path_not_found"` before clearing items
- Set `vcl.empty_reason = "no_slash_match"` before clearing items
- Set `vcl.empty_reason = "too_short"` before clearing items

Access VirtualCompletionList from callers via the CompletionOverlay:
```python
vcl = self.app.query_one(VirtualCompletionList)
vcl.empty_reason = "path_not_found"
vcl.items = ()
```

Tests (6):
- Default shows "No results"
- `"path_not_found"` shows "Path not found"
- `"no_slash_match"` shows "No matching command"
- `"too_short"` shows "Keep typing…"
- Reason resets to `""` when items arrive
- Unknown reason falls back to "No results"

#### C1: Smooth countdown lerp

File: `hermes_cli/tui/widgets.py` → `CountdownMixin`

Add instance var:
```python
_countdown_start_time: float = 0.0
```

In `_start_countdown()` (line 2855), after timer start:
```python
self._countdown_start_time = time.monotonic()
```
(`time` is already imported in widgets.py as `_time`; use `_time.monotonic()`)

In `_build_countdown_strip(remaining, total, width)` (line 2896), replace discrete
color logic with:
```python
elapsed = _time.monotonic() - self._countdown_start_time
t = min(1.0, elapsed / max(1, total))
primary_hex = "#5f87d7"  # $primary default fallback
error_hex = "#ef5350"    # $error default fallback
# Try to read from app CSS vars
try:
    vars_ = self.app.get_css_variables()
    primary_hex = vars_.get("primary", primary_hex)
    error_hex = vars_.get("error", error_hex)
except Exception:
    pass
color = lerp_color(primary_hex, error_hex, t)
```

Tests (4):
- At t=0 (start), color closest to primary
- At t≈0.5, color is mid lerp
- At t=1.0 (expired), color is error
- No discrete jump at 5s boundary

#### C2: Urgency glyph prefix

File: `hermes_cli/tui/widgets.py` → `CountdownMixin._build_countdown_strip()`

After computing the bar string, prepend prefix:
```python
_no_unicode = os.environ.get("HERMES_NO_UNICODE") or os.environ.get("HERMES_ACCESSIBLE")
if _no_unicode:
    prefix = ""
elif remaining <= 1:
    prefix = "⚠⚠ "
elif remaining <= 3:
    prefix = "⚠ "
else:
    prefix = ""
```
Apply prefix to the Text/string before returning from `_build_countdown_strip`.
`os` is already imported in widgets.py.

Tests (4):
- `remaining > 3` → no prefix
- `remaining == 3` → "⚠ " prefix shown
- `remaining == 1` → "⚠⚠ " prefix shown
- `HERMES_NO_UNICODE=1` → no prefix at any remaining

---

### Phase 3 — Animation, Layout, Polish (D1–D3, E1–E4) — ~16 tests

#### D1: Shimmer respects reduced-motion

File: `hermes_cli/tui/widgets.py` → `HintBar.render()` or `_shimmer_start()`

In `_shimmer_start()`: add guard at top:
```python
if getattr(self, "app", None) and self.app.has_class("reduced-motion"):
    return  # Don't start shimmer timer
```

File: `hermes_cli/tui/completion_list.py` → `VirtualCompletionList._render_shimmer_row()`

Add guard:
```python
if getattr(self, "app", None) and self.app.has_class("reduced-motion"):
    # Fall through to plain text rendering (call non-shimmer path)
    return self._plain_strip(y)  # or just render without shimmer chars
```

Tests (3):
- HintBar shimmer doesn't start when `reduced-motion` class on app
- VirtualCompletionList shimmer row returns plain text under `reduced-motion`
- Normal shimmer works when class absent

#### D2: AnimationClock divisor clamping

File: `hermes_cli/tui/animation.py` → `AnimationClock.subscribe()` (line 150)

```python
def subscribe(self, divisor: int, callback: Callable[[], None]) -> _ClockSubscription:
    original = divisor
    divisor = max(1, int(divisor))
    if original != divisor:
        import logging
        logging.getLogger(__name__).warning(
            "AnimationClock: divisor %r clamped to %d", original, divisor
        )
    sub_id = self._next_id
    self._next_id += 1
    self._subscribers[sub_id] = (divisor, callback)
    return _ClockSubscription(self, sub_id)
```

Tests (4):
- `subscribe(0, cb)` → clamped to 1, warning logged
- `subscribe(-5, cb)` → clamped to 1
- `subscribe(1, cb)` → no warning, fires correctly
- `subscribe(100, cb)` → no warning, fires every 100 ticks

#### D3: PulseMixin MRO warning

File: `hermes_cli/tui/animation.py` → `PulseMixin` class (line 190)

Add classmethod after class line (before `_pulse_t = 0.0`):
```python
@classmethod
def __init_subclass__(cls, **kw: object) -> None:
    super().__init_subclass__(**kw)
    mro_names = [c.__name__ for c in cls.__mro__]
    pm_pos = mro_names.index("PulseMixin") if "PulseMixin" in mro_names else -1
    widget_pos = next((i for i, n in enumerate(mro_names) if n == "Widget"), -1)
    if 0 <= widget_pos < pm_pos:
        import warnings
        warnings.warn(
            f"{cls.__name__}: PulseMixin must appear before Widget in class bases. "
            f"Use: class {cls.__name__}(PulseMixin, Widget, ...)",
            stacklevel=2,
        )
```

Tests (3):
- Correct MRO (`PulseMixin, Widget`) → no warning
- Reversed MRO (`Widget, PulseMixin`) → warning emitted with class name
- Warning message includes "PulseMixin must appear before Widget"

#### E1: CompletionOverlay dynamic preview hide

File: `hermes_cli/tui/app.py` → `watch_highlighted_candidate()` (line 1339)

After existing PreviewPanel update code, add:
```python
try:
    from hermes_cli.tui.completion_overlay import CompletionOverlay as _CO
    comp = self.query_one(_CO)
    if c is None:
        comp.add_class("--no-preview")
    else:
        comp.remove_class("--no-preview")
except NoMatches:
    pass
```

File: `hermes.tcss` — add rules:
```css
CompletionOverlay.--no-preview PreviewPanel {
    display: none;
}
CompletionOverlay.--no-preview VirtualCompletionList {
    width: 1fr;
}
```

Tests (3):
- `highlighted_candidate = None` → `--no-preview` added, PreviewPanel hidden
- `highlighted_candidate = <item>` → `--no-preview` removed, PreviewPanel visible
- VirtualCompletionList takes full width under `--no-preview`

#### E2: ToolPanel unfocused hover tint

File: `hermes.tcss`

Add rule (in ToolPanel section):
```css
ToolPanel:hover {
    background: $accent 5%;
}
```

Tests (2):
- `ToolPanel:hover` rule exists in CSS
- Rule value is `$accent 5%` (distinct from focus 10% and header hover 8%)

#### E3: Density-compact padding fix

File: `hermes.tcss`

Find `.density-compact StatusBar { padding: 0; }` → change to `padding: 0 1;`
Find `.density-compact HintBar { padding: 0; }` → change to `padding: 0 1;`
Find `.density-compact ImageBar { padding: 0; }` → change to `padding: 0 1;`

Tests (2):
- StatusBar compact padding is `0 1` not `0`
- HintBar compact padding is `0 1` not `0`

#### E4: DiffAffordance narrow terminal fallback

File: `hermes_cli/tui/tool_panel.py` → `FooterPane`

Add instance var in `__init__()`: `self._diff_kind: str = ""`

In `update_summary(summary)` (line 264), store kind:
```python
self._diff_kind = summary.kind if hasattr(summary, "kind") else ""
```

In `on_resize()` (line 287):
```python
def on_resize(self, event: object) -> None:
    narrow = self.size.width < 60
    if self._diff_affordance is not None:
        self._diff_affordance.display = not narrow
    # Show fallback glyph in narrow mode if diff detected
    if narrow and self._diff_kind in ("diff", "patch"):
        # Append ± to content (or update a dedicated narrow-diff Label)
        pass  # implementation: update _content or mount a Label("±")
```

Simplest approach: mount a `Label("±", id="narrow-diff-glyph")` in `compose()`.
Toggle its display based on `narrow and self._diff_kind in ("diff", "patch")`.

CSS:
```css
FooterPane #narrow-diff-glyph {
    color: $warning;
    display: none;
}
```

Tests (2):
- `diff_kind="diff"`, width<60 → `±` label visible
- `diff_kind=""`, width<60 → `±` label hidden

---

## Test Count Summary

| Phase | Issues | Tests |
|-------|--------|-------|
| Phase 1 (A1–A4, F3) | 5 | 22 |
| Phase 2 (B1–B4, C1–C2) | 6 | 22 |
| Phase 3 (D1–D3, E1–E4) | 7 | 16 |
| **Total** | **17** | **~60** |

---

## Files Modified

- `hermes_cli/tui/app.py` — slash validation, browse_detail_level, E1 watch patch
- `hermes_cli/tui/widgets.py` — CountdownMixin, StatusBar tips, HintBar shimmer guard
- `hermes_cli/tui/tool_panel.py` — action_rerun flash, j/k bindings, DetailLevelChanged msg, FooterPane _diff_kind
- `hermes_cli/tui/tool_header_bar.py` — ToolHeaderBar.flash_rerun(), _last_state
- `hermes_cli/tui/animation.py` — AnimationClock clamping, PulseMixin MRO warning
- `hermes_cli/tui/completion_list.py` — empty_reason reactive
- `hermes.tcss` — --no-preview, ToolPanel:hover, compact padding, narrow-diff-glyph
- `tests/tui/test_ux_audit_pass9.py` — new test file (~60 tests)

---

## Non-Issues (Explicitly Deferred)

- **Detail level persistence across sessions** — requires session file changes
- **Tool grouping label disambiguation** — complex classifier change
- **Completion preview expand** — separate pane spec in progress
- **Screen reader / aria support** — Textual framework limitation
- **High-contrast theme** — skin system; separate skin spec

---

## Acceptance Criteria

- All ~60 tests pass
- No regressions in existing TUI test suite
- `tui-development` skill updated with new patterns
