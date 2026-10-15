# Drawille Loading Overlay — Implementation Spec

**Status:** Draft  
**Target branch:** feat/textual-migration  
**Estimated effort:** ~4–5h implementation + ~2h tests

---

## 1. Overview

When the agent is running, display a braille-canvas animation as a z-layered overlay on top of the output panel. Config-gated (off by default). Fully keyboard-controllable via `/anim` slash command that opens an inline config panel.

### Goals

- Visual "agent is thinking" signal distinct from the spinner
- Config-gated: zero performance cost when disabled
- Plugs into existing `AnimationClock` via `app._anim_clock` (no extra timers)
- Color respects the skin engine (`$accent`, `$primary`, or explicit hex/named)
- `/anim` opens an interactive config panel (no modal takeover)

### Non-goals

- Multi-color per strand (deferred; `Text.assemble()` approach noted in §2.2)
- Sound / haptics
- 30 fps mode (deferred; requires own `set_interval` — add-on, not default)

---

## 2. Architecture

### 2.1 New files

```
hermes_cli/tui/
  drawille_overlay.py      # DrawilleOverlay widget + AnimParams dataclass + engines
  anim_config_panel.py     # AnimConfigPanel overlay (opened by /anim)
```

### 2.2 `DrawilleOverlay` widget

Extends `Static` (not bare `Widget`) so `self.update(renderable)` is available.

```python
class DrawilleOverlay(Static):
    """Braille-canvas animation overlay, shown during agent activity."""

    COMPONENT_CLASSES = {
        "drawille-overlay--canvas",   # braille Text renderable
        "drawille-overlay--border",   # decorative border (when show_border=True)
    }

    DEFAULT_CSS = """
    DrawilleOverlay {
        layer: overlay;
        display: none;
        background: transparent;
        width: 50;
        height: 14;
        offset: 15 5;
    }
    DrawilleOverlay.-visible {
        display: block;
    }
    DrawilleOverlay.-show-border {
        border: round $accent;
    }
    """

    # Reactives (all hot-reloadable at runtime)
    animation:   reactive[str]  = reactive("dna")
    color:       reactive[str]  = reactive("$accent")
    fps:         reactive[int]  = reactive(15)
    position:    reactive[str]  = reactive("center")
    size:        reactive[str]  = reactive("medium")
    gradient:    reactive[bool] = reactive(False)
    color_b:     reactive[str]  = reactive("$primary")  # gradient endpoint
    dim_bg:      reactive[bool] = reactive(True)

    _anim_handle: _ClockSubscription | None = None
    _anim_params: AnimParams | None = None
    _resolved_color: str = "#00d7ff"    # hex string; computed in watch_color
    _resolved_color_b: str = "#8800ff"  # hex string; computed in watch_color_b
    _fade_step: int = 0                 # 0 = fully visible
    _auto_hide_handle: Timer | None = None
```

`_resolved_color` and `_resolved_color_b` are stored as hex strings (e.g. `"#00d7ff"`) because `lerp_color(hex1, hex2, t) -> str` (in `animation.py`) takes and returns hex strings. Rich `Style(color=hex_str)` accepts hex strings directly.

**Rendering (tick path):**

```python
def _tick(self) -> None:
    if not self.has_class("-visible"):
        return
    params = self._anim_params
    if params is None:
        return
    with perf.measure("drawille_frame"):          # instrumented here
        frame_str = _ENGINES[self.animation].next_frame(params)
    params.t += params.dt

    if self.gradient:
        rows = frame_str.split("\n")
        n = max(len(rows), 1)
        pieces: list[tuple[str, Style]] = []
        for i, row in enumerate(rows):
            hex_c = lerp_color(self._resolved_color, self._resolved_color_b, i / n)
            pieces.append((row + "\n", Style(color=hex_c)))
        self.update(Text.assemble(*pieces))
    else:
        style = Style(color=self._resolved_color)
        if self._fade_step > 0:
            # Fade-in: lerp from black → target color over fade_in_frames steps
            cfg = _overlay_config()
            alpha = 1.0 - self._fade_step / max(cfg.fade_in_frames, 1)
            hex_c = lerp_color("#000000", self._resolved_color, alpha)
            style = Style(color=hex_c)
            self._fade_step -= 1
        self.update(Text(frame_str, style=style))
```

**`canvas.frame()` row extraction for gradient:** `frame_str.split("\n")` works because `drawille.Canvas.frame()` separates character rows with `\n`.

**Fade-in mechanism:** uses `lerp_color` (already in `animation.py`) from black → target color over `fade_in_frames` ticks. No Rich alpha; pure color interpolation.

**`AnimParams` lifecycle:**

```python
def on_mount(self) -> None:
    w, h = self.size.width, self.size.height
    self._anim_params = AnimParams(width=w * 2, height=h * 4, dt=1 / 15)

def on_resize(self, event: Resize) -> None:
    if self._anim_params is not None:
        self._anim_params.width = event.size.width * 2
        self._anim_params.height = event.size.height * 4
```

**Show / hide (called by `watch_agent_running` in `app.py`):**

```python
def show(self, cfg: DrawilleOverlayCfg) -> None:
    if not cfg.enabled:
        return
    self._apply_size_position(cfg)
    self._fade_step = cfg.fade_in_frames
    self.add_class("-visible")
    self._start_anim()
    if cfg.auto_hide_delay > 0:
        self._auto_hide_handle = self.set_timer(
            cfg.auto_hide_delay, self._auto_hide
        )

def hide(self, cfg: DrawilleOverlayCfg) -> None:
    if self._auto_hide_handle is not None:
        self._auto_hide_handle.stop()
        self._auto_hide_handle = None
    self.remove_class("-visible")
    self._stop_anim()

def _auto_hide(self) -> None:
    self._auto_hide_handle = None
    self.hide(_overlay_config())
```

**If agent restarts during fade-out / fade-in:** `show()` is idempotent — it resets `_fade_step` and re-adds `-visible`; `_start_anim()` guards against double-subscribe with `if self._anim_handle is not None: return`.

**AnimationClock subscription** — follows the canonical pattern from `gotchas.md`:

```python
def _start_anim(self) -> None:
    if self._anim_handle is not None:
        return
    clock: AnimationClock | None = getattr(
        getattr(self, "app", None), "_anim_clock", None
    )
    if clock is not None:
        self._anim_handle = clock.subscribe(1, self._tick)   # divisor=1 → 15 Hz
    else:
        self._anim_handle = self.set_interval(1 / 15, self._tick)

def _stop_anim(self) -> None:
    if self._anim_handle is not None:
        self._anim_handle.stop()
        self._anim_handle = None

def on_unmount(self) -> None:
    self._stop_anim()
    if self._auto_hide_handle is not None:
        self._auto_hide_handle.stop()
```

**Dynamic offset** — overlay `offset` is set in Python (not TCSS percentages) so it responds to terminal size:

```python
def _apply_size_position(self, cfg: DrawilleOverlayCfg) -> None:
    sizes = {
        "small":  (30, 8),
        "medium": (50, 14),
        "large":  (70, 20),
    }
    if cfg.size == "fill":
        self.styles.width = "1fr"
        self.styles.height = "1fr"
        self.styles.offset = (0, 0)
        return
    w, h = sizes.get(cfg.size, (50, 14))
    self.styles.width = w
    self.styles.height = h
    tw, th = self.app.size.width, self.app.size.height
    positions = {
        "center":       ((tw - w) // 2,  (th - h) // 2),
        "top-right":    (tw - w - 2,     2),
        "bottom-right": (tw - w - 2,     th - h - 2),
        "bottom-left":  (2,              th - h - 2),
        "top-left":     (2,              2),
    }
    ox, oy = positions.get(cfg.position, positions["center"])
    self.styles.offset = (max(0, ox), max(0, oy))
```

**Color resolution (`watch_color` / `watch_color_b`):**

Returns hex strings to match `lerp_color`'s signature. `app._theme_manager` is the private attribute (set in `HermesApp.__init__`).

```python
def watch_color(self, value: str) -> None:
    self._resolved_color = _resolve_color(value, self.app)

def watch_color_b(self, value: str) -> None:
    self._resolved_color_b = _resolve_color(value, self.app)

def _resolve_color(value: str, app: HermesApp) -> str:
    """Resolve a TCSS var ref, named color, or hex → hex string."""
    if value.startswith("$"):
        var_name = value[1:]
        tm = getattr(app, "_theme_manager", None)
        css_vars = tm.get_css_variables() if tm is not None else {}
        return css_vars.get(var_name, "#00d7ff")   # fallback: bright cyan
    try:
        # Validate via Rich Color.parse; return canonical hex
        from rich.color import Color as RichColor
        return RichColor.parse(value).get_truecolor().hex
    except Exception:
        return "#00d7ff"
```

### 2.3 Animation engine interface

```python
@dataclass
class AnimParams:
    width: int           # drawille canvas width (terminal_cols × 2)
    height: int          # drawille canvas height (terminal_rows × 4)
    t: float = 0.0       # time accumulator; advances by dt each tick
    dt: float = 1 / 15   # seconds per tick (matches AnimationClock 15 Hz)

class AnimEngine(Protocol):
    def next_frame(self, params: AnimParams) -> str: ...
```

One class per animation (stateless except through `params.t`):

| Key | Class | Description |
|---|---|---|
| `dna` | `DnaHelixEngine` | DNA double helix + rungs (default) |
| `rotating` | `RotatingHelixEngine` | 3D orthographic spin |
| `classic` | `ClassicHelixEngine` | Three sine waves, horizontal scroll |
| `morph` | `MorphHelixEngine` | Breathing amplitude |
| `vortex` | `VortexEngine` | Zooming spiral |
| `wave` | `WaveInterferenceEngine` | Sine-beat Moiré pattern |
| `thick` | `ThickHelixEngine` | Pulsing strand thickness |
| `kaleidoscope` | `KaleidoscopeEngine` | Radial triple-spiral |

All engines must complete one frame in < 5ms on an 80×24 terminal.

---

## 3. Config schema

Location: `~/.hermes/config.yaml` under `display.drawille_overlay` (nested inside the existing `display` section, following the same pattern as `display.startup_text_effect`).

```yaml
display:
  drawille_overlay:
    enabled: false           # master switch (default off)
    animation: dna           # animation key (see table in §2.3)
    trigger: agent_running   # agent_running | command_running | always

    fps: 15                  # 1–15; max is AnimationClock rate (15 Hz)
                             # 30 fps support is deferred (requires own timer)

    # Position & size
    position: center         # center | top-right | bottom-right | bottom-left | top-left | fill
    size: medium             # small (30×8) | medium (50×14) | large (70×20) | fill

    # Color
    color: "$accent"         # TCSS var ($accent/$primary) | hex (#ff6600) | named (cyan)
    gradient: false          # lerp color → color_secondary top-to-bottom
    color_secondary: "$primary"  # gradient endpoint; only used when gradient: true

    # Visual style
    dim_background: true     # apply "dim" opacity to widgets behind overlay (CSS)
    show_border: false       # decorative border via -show-border CSS class
    border_style: round      # round | heavy | double | ascii
    border_color: "$accent"

    # Behavior
    auto_hide_delay: 0       # seconds idle before auto-hide (0 = never)
    fade_in_frames: 3        # ticks to fade in (0 = instant); uses lerp_color black→color
    fade_out_frames: 0       # fade-out is instant; reserved for future CSS transition
```

Add to `DEFAULT_CONFIG["display"]` dict in `config.py`:

```python
"drawille_overlay": {
    "enabled": False,
    "animation": "dna",
    "trigger": "agent_running",
    "fps": 15,
    "position": "center",
    "size": "medium",
    "color": "$accent",
    "gradient": False,
    "color_secondary": "$primary",
    "dim_background": True,
    "show_border": False,
    "border_style": "round",
    "border_color": "$accent",
    "auto_hide_delay": 0,
    "fade_in_frames": 3,
    "fade_out_frames": 0,
},
```

### 3.1 Color resolution chain (priority, highest → lowest)

1. Runtime override set via `AnimConfigPanel` (changes `DrawilleOverlay.color` reactive)
2. Value written to `config.yaml` by `[Save to config]`
3. `DEFAULT_CONFIG` fallback (`"$accent"`)

Changes in `AnimConfigPanel` apply immediately to the reactive and are visible live. They are **not** persisted to disk until the user presses `[Save to config]`.

### 3.2 Dependency

Add `drawille` to `pyproject.toml` / `requirements.txt`. It is pure Python, no C extensions.

---

## 4. `/anim` slash command

### 4.1 Dispatch

`/anim` is intercepted in `HermesApp._handle_tui_slash_command()` (the same method handling `/undo`, `/retry`, `/compact` at line ~2133 in `app.py`). Add:

```python
if stripped == "/anim":
    self._open_anim_config()
    return True
```

`_open_anim_config()` queries `AnimConfigPanel` and calls `panel.open()` if it exists, or logs a warning if the panel was not mounted.

`/anim` is also registered via `refresh_slash_commands()` so it appears in autocomplete.

**Keyboard shortcut:** `ctrl+a` (bound in `HermesApp.BINDINGS` with `priority=True`). `ctrl+shift+c` is already taken (interrupt). `ctrl+shift+a` has no known conflict but is harder to type; `ctrl+a` is standard "jump to start" in many terminals — check `HermesInput.BINDINGS` before finalising; fall back to `ctrl+shift+a` if `ctrl+a` collides.

### 4.2 `AnimConfigPanel` widget

Opens as an overlay (`layer: overlay`) anchored just above the input bar. Dismissed on `Escape` or next message send. Does **not** disable input (unlike choice/undo overlays that consume all keys).

```
┌─ Animation Config ────────────────────────────────────────────────┐
│  Animation  [← DNA Double Helix →]  fps [15]  Size [medium     ] │
│  Color      [█ $accent           ]  Gradient  [off]              │
│  Position   [center              ]  Dim BG    [on ]              │
│  Trigger    [agent_running       ]  Border    [off]              │
│                                                                   │
│  [Preview ▶]  [Save to config]  [Reset defaults]    [Esc] close  │
└───────────────────────────────────────────────────────────────────┘
```

**Focus model:**  
Initial focus: Animation field.  
Tab order: Animation → fps → size → position → color → gradient → color_secondary → trigger → border → `[Preview]` → `[Save]` → `[Reset]` → wraps back to Animation.  
`Shift+Tab` reverses. `Escape` dismisses without reverting runtime changes.

**Field controls:**
- Cycle fields (animation, size, position, trigger, border_style): `←`/`→` wraps
- Numeric fields (fps): `↑`/`↓` step ±1, clamped 1–15
- Toggle fields (gradient, dim_bg, show_border): `Space` or `Enter`
- Color field: `Enter` opens inline `Input` widget for text entry; validated on blur/Enter via `_resolve_color()`; invalid input reverts to previous value with brief `_flash_hint()`

**Reactive sync:** every field change immediately updates the corresponding `DrawilleOverlay` reactive. Changes are live but ephemeral until `[Save]`.

**`[Preview ▶]`:**  
Forces overlay visible for 3 seconds regardless of `trigger`. Implementation:
```python
self._overlay.show(cfg)
self._preview_timer = self.set_timer(3.0, self._end_preview)

def _end_preview(self) -> None:
    self._preview_timer = None
    if not self.app.agent_running:   # cancel if agent started mid-preview
        self._overlay.hide(cfg)
```
If `agent_running` becomes `True` mid-preview, the agent-running `watch_agent_running` takes over and `_end_preview` no-ops the redundant hide.

**`[Save to config]`:** loads the raw user config, calls the module-level `_set_nested(cfg, "display.drawille_overlay", current_values)`, then calls `save_config(cfg)`. Example:

```python
from hermes_cli.config import read_raw_config, save_config, _set_nested
cfg = read_raw_config()   # reads ~/.hermes/config.yaml without merging defaults
_set_nested(cfg, "display.drawille_overlay", current_values_dict)
save_config(cfg)
```

`_set_nested` is a module-level private function in `config.py` (line ~1312). There is no `ConfigManager` class.

**`[Reset defaults]`:** reverts panel fields and overlay reactives to `DEFAULT_CONFIG["display"]["drawille_overlay"]` values; does not write to disk.

---

## 5. TCSS integration

Add to `hermes.tcss`. All size/position rules apply CSS classes (toggled by `_apply_size_position()`); actual pixel offsets are set in Python because Textual CSS does not support percentage-based `offset` values.

```css
/* ── Drawille Overlay ──────────────────────────────────── */
DrawilleOverlay {
    layer: overlay;
    display: none;
    width: 50;
    height: 14;
    offset: 15 5;
    background: transparent;
    min-width: 20;
    min-height: 4;
    padding: 0;
}

DrawilleOverlay.-visible {
    display: block;
}

DrawilleOverlay.-show-border {
    border: round $accent;
}

DrawilleOverlay.-dim-bg {
    /* applied to OutputPanel sibling when overlay is visible */
    opacity: 0.6;
}

/* Config panel */
AnimConfigPanel {
    layer: overlay;
    dock: bottom;
    height: auto;
    max-height: 10;
    min-width: 60;
    border: round $surface-darken-2;
    background: $surface;
    padding: 0 1;
    display: none;
}

AnimConfigPanel.-open {
    display: block;
}
```

**Layer:** `DrawilleOverlay` uses the existing `overlay` layer declared in `app.py` (line ~163: `"Layer declaration — required before any widget uses layer: overlay"`). No new layer needed.

**`-dim-bg` application:** in `watch_agent_running()`, when showing the overlay and `cfg.dim_background=True`, add `-dim-bg` to the `OutputPanel` and remove it on hide. Opacity CSS on `OutputPanel` is supported by Textual.

**`$drawille-canvas-color` skin var:** add to `COMPONENT_VAR_DEFAULTS` in `theme_manager.py` and declare in `hermes.tcss`:

```css
/* declaration required at parse time */
DrawilleOverlay > .drawille-overlay--canvas {
    color: $drawille-canvas-color;
}
```

```python
# theme_manager.py COMPONENT_VAR_DEFAULTS
"drawille-canvas-color": "#00d7ff",  # bright cyan default
```

---

## 6. Integration points

| Component | Change |
|---|---|
| `app.py` | Mount `DrawilleOverlay` + `AnimConfigPanel` in `compose()`; wire `watch_agent_running`; add `/anim` to `_handle_tui_slash_command()`; register in `_populate_slash_commands()` |
| `hermes.tcss` | Add overlay + panel CSS (§5) |
| `config.py` | Add `display.drawille_overlay` defaults (§3) |
| `animation.py` | Confirm `lerp_color` is importable (already exists) |
| `theme_manager.py` | Add `drawille-canvas-color` to `COMPONENT_VAR_DEFAULTS` |
| `pyproject.toml` / `requirements.txt` | Add `drawille` dependency |
| `input_widget.py` | No change — `/anim` dispatched via existing slash intercept path |

### 6.1 `compose()` mount order

`overlay-layer` (`Vertical(id="overlay-layer")`) contains only the modal choice/secret/undo widgets (ClarifyWidget, ApprovalWidget, SudoWidget, SecretWidget, UndoConfirmOverlay). All other overlays — CompletionOverlay, HistorySearchOverlay, KeymapOverlay, FPSCounter, ContextMenu — are yielded as **top-level siblings** of the app, relying on `layer: overlay` in their CSS for z-ordering. DOM order within the overlay layer controls paint order (last = topmost).

Follow the same top-level pattern for the new widgets:

```python
# After KeymapOverlay, before FPSCounter
yield DrawilleOverlay(id="drawille-overlay")
yield AnimConfigPanel(id="anim-config-panel")
# existing — must stay in this order:
yield FPSCounter(id="fps-counter")
yield _CM(id="context-menu")   # ContextMenu must be last (topmost)
```

`ContextMenu` must remain last. `DrawilleOverlay` before `FPSCounter` keeps the FPS HUD above the animation overlay when both are visible.

---

## 7. Performance contract

| Metric | Budget | Measurement point |
|---|---|---|
| Frame compute | < 5ms | `perf.measure("drawille_frame")` in `_tick()` around `engine.next_frame()` |
| Repaint area | Overlay widget only | `textual console` — watch for unexpected `Refresh` on static widgets |
| Clock overhead | 0 extra timers | Reuse `app._anim_clock`, divisor=1 |
| Memory per frame | < 10KB | `sys.getsizeof(canvas._data)` in engine `next_frame()` |
| Disabled overhead | ~0 | Guard at top of `_tick()`: `if not self.has_class("-visible"): return` |
| EventLoop p99 | < 100ms | `EventLoopLatencyProbe` during stress test |

**Stress test scenario:** Stream 500 lines to `CopyableRichLog` at 10ms intervals while `DrawilleOverlay` runs DNA animation at 15 Hz. Resize terminal 3× during the stream. Measure `EventLoopLatencyProbe` p99 — must stay < 100ms.

---

## 8. Test plan (~30 tests)

### Unit — `test_drawille_overlay.py`

**Engine / frame compute:**
1. `test_frame_compute_dna` — single DNA frame < 5ms
2. `test_frame_compute_all_engines` — all 8 engines return non-empty string
3. `test_params_t_advances` — `params.t` increments by `dt` each `_tick()`
4. `test_params_resize_updates_dimensions` — `on_resize` updates `_anim_params.width/height`

**Color resolution:**
5. `test_color_resolution_hex` — `#ff6600` resolves without error
6. `test_color_resolution_tcss_var` — `$accent` resolved via ThemeManager fallback
7. `test_color_resolution_named` — `cyan` maps to valid Rich Color
8. `test_color_resolution_invalid_reverts` — bad value falls back to `#00d7ff`
9. `test_watch_color_updates_resolved` — changing `.color` reactive calls `watch_color`

**Show / hide lifecycle:**
10. `test_visible_on_agent_running` — overlay gets `-visible` when `agent_running=True` + enabled
11. `test_hidden_when_disabled` — overlay stays hidden when config `enabled=False`
12. `test_clock_sub_created_on_show` — `_anim_handle` is not None after `show()`
13. `test_clock_sub_stopped_on_hide` — `_anim_handle` is None after `hide()`
14. `test_show_idempotent_double_subscribe` — calling `show()` twice does not double-subscribe
15. `test_agent_stops_during_fade_in` — `hide()` during fade-in stops animation cleanly (no assertion error)
16. `test_agent_restart_during_fade_out` — `show()` after immediate `hide()` resets `_fade_step` correctly

**Auto-hide:**
17. `test_auto_hide_delay_zero_no_timer` — no timer created when `auto_hide_delay=0`
18. `test_auto_hide_delay_fires` — timer calls `hide()` after delay seconds

**Size / position:**
19. `test_size_class_sets_styles` — `size="large"` sets `styles.width=70`, `styles.height=20`
20. `test_position_center_offset` — center offset ≈ `(tw-w)//2, (th-h)//2`
21. `test_terminal_resize_recomputes_offset` — `on_resize` triggers `_apply_size_position` (if trigger is active)

**Gradient:**
22. `test_gradient_lerp_n_distinct_colors` — gradient mode produces N distinct styles for N rows
23. `test_gradient_assembles_text` — output is `Text` with assemble, not plain string

**Fade-in:**
24. `test_fade_in_frames_zero_instant` — `fade_in_frames=0` renders at full color on first tick

### Unit — `test_anim_config_panel.py`

25. `test_cycle_animation_right` — `→` advances animation key in `_ENGINES` order
26. `test_cycle_animation_wraps` — `→` on last wraps to first
27. `test_fps_up_clamps_at_15` — `↑` on fps=15 stays at 15
28. `test_preview_forces_visible_3s` — `[Preview]` calls `show()` and schedules 3s timer
29. `test_preview_cancels_if_agent_running` — `_end_preview` no-ops when `agent_running=True`
30. `test_save_calls_config_set` — `[Save]` calls `config.set_nested("display.drawille_overlay", ...)`

---

## 9. Open questions / future

- **30 fps mode:** requires own `set_interval(1/30)` on the overlay widget — one extra timer, acceptable as opt-in `fps > 15` branch
- **Multi-color strands:** render each strand into a separate canvas region and use `Text.assemble()` with per-strand styles — deferred
- **Skin file key:** `drawille-canvas-color` already in schema (§5); skin authors can override
- **Easter egg:** `kaleidoscope` animation accessible via `/easteregg` alias (existing alias)
- **`ctrl+a` vs `ctrl+shift+a`:** resolve conflict check against `HermesInput.BINDINGS` at implementation time
