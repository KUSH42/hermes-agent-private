# Drawille Overlay — Premium Spinner & /anim Redesign

**Status:** Draft 5 — 2026-04-20  
**Branch:** feat/anim-overlay-premium  
**Files:** `hermes_cli/tui/drawille_overlay.py`, `hermes_cli/tui/app.py`,  
`hermes_cli/tui/hermes.tcss`, `hermes_cli/config.py`, `cli.py`,  
`tests/tui/test_drawille_overlay.py`, `tests/tui/test_drawille_v2.py`,  
`tests/tui/test_anim_overlay.py` (new)

---

## Vision

The drawille overlay is the best-looking thing in the TUI but nobody sees it.
Right now it is opt-in, hidden behind config, and the `/anim` command just opens
a config panel. The SDF morph engine — the flagship feature — is buried behind a
warmup path that can silently fail.

This spec makes the overlay:
1. **The primary visual spinner** for agent activity — shown by default, no config needed
2. **A premium decorative layer** — good defaults, skin-synced color, smooth lifecycle
3. **Properly integrated with SDF** — contextual text, crash recovery, seamless warmup
4. **All engines healthy** — carousel works, signals are consistent, no stuck states

Five phases. 57 tests. No breaking config changes (all new keys have defaults).

---

## Phase A — Spinner Promotion & Default Config

### A1 — Default config

Change `DEFAULT_CONFIG["display"]["drawille_overlay"]` in `config.py`
(NOT `DEFAULT_CONFIG["anim"]` — the key is `display.drawille_overlay`).
Only the keys that change are listed:

```python
# In DEFAULT_CONFIG["display"]["drawille_overlay"]:
"enabled":            True,         # was False — opt-out, not opt-in
"position":           "top-right",  # was "center" — unobtrusive corner
"size":               "small",      # was "medium"
"color":              "auto",       # was "$accent" — NEW sentinel (see A2)
"fade_out_frames":    8,            # was 0 — smooth hide (field already exists)
"animation":          "neural_pulse",  # was "dna"
"fps":                20,           # was 15
"dim_background":     False,        # was True
"sdf_text":           "",           # was "HERMES" — empty = contextual (see C1)
"sdf_morph_ms":       400,          # was 700 — snappier morph
"sdf_crossfade_speed": 0.045,       # was 0.03
```

**New fields to add** (not in DEFAULT_CONFIG or DrawilleOverlayCfg yet):
- `"sdf_bake_timeout_s": 5.0` — add to three places:
  1. `DrawilleOverlayCfg`: `sdf_bake_timeout_s: float = 5.0`
  2. `DEFAULT_CONFIG["display"]["drawille_overlay"]`: `"sdf_bake_timeout_s": 5.0`
  3. `_overlay_config()`: add `sdf_bake_timeout_s=float(d.get("sdf_bake_timeout_s", 5.0))`
     alongside the existing fields. Wired in C2.

Fields NOT changing: trigger, gradient, color_secondary, show_border, border_style,
border_color, auto_hide_delay, fade_in_frames, multi_color, hue_shift_speed, sdf_hold_ms,
sdf_render_mode, sdf_outline_width, sdf_dissolve_spread, sdf_font_size, blend_mode, layer_b,
crossfade_speed, trail_decay, adaptive, adaptive_metric, particle_count, symmetry,
noise_scale, depth_cues, attractor_type, life_seed, ease_in, ease_out, carousel,
carousel_interval_s, sdf_warmup_engine, vertical.

### A2 — Color "auto" resolution

The live module-level `_resolve_color(value: str, app: object) -> str` function stays as-is
except for two additions — keep the signature compatible:

```python
def _resolve_color(value: str, app: object, dim: float = 1.0) -> str:
    if value == "auto":
        value = "$accent"   # reuse existing CSS-var resolution path
    # ... existing $-prefix and hex parsing logic unchanged ...
    # After resolving to (r, g, b) tuple — apply dim before final return:
    if dim < 1.0:
        r, g, b = _hex_to_rgb(resolved_hex)
        r, g, b = int(r * dim), int(g * dim), int(b * dim)
        return f"#{r:02x}{g:02x}{b:02x}"
    return resolved_hex
```

Adding `dim` to module function (not converting to instance method) avoids updating
all call sites. The existing `_hex_to_rgb` or equivalent helper is already present;
if not, add `def _hex_to_rgb(h: str) -> tuple[int,int,int]:` alongside `_expand_short_hex`.

All existing call sites `_resolve_color(x, self.app)` continue working unchanged.
Phase A3 fade-out passes dim via: `_resolve_color(color_str, self.app, dim=self._fade_alpha)`.

`DrawilleOverlayCfg.color` docstring updated to note `"auto"` as valid (resolves to `$accent`).

### A3 — Smooth fade-out

**Current problem:** `hide()` snaps out immediately; `fade_out_frames` in cfg is
parsed but never used.

`DrawilleOverlay` gains:
```python
_fade_state: str = "stable"   # "in" | "out" | "stable"  (plain str, not reactive)
_fade_step: int = 0            # counts frames remaining in current fade
```

Behaviour:
- `show(cfg)` — set `_fade_state = "in"`, `_fade_step = cfg.fade_in_frames`; make `display = True`
- `hide(cfg)` — if `not self.display`: return early (already hidden). Else set
  `_fade_state = "out"`, `_fade_step = cfg.fade_out_frames if cfg.fade_out_frames > 0 else 0`.
  If `fade_out_frames == 0`, hide immediately (`display = False`, stop anim).
- `_tick()` fade-out branch: decrement `_fade_step`; compute
  `_fade_alpha = self._fade_step / max(self._cfg.fade_out_frames, 1)` (float [0..1]).
  Pass `_fade_alpha` as dim to color resolution:
  `color = _resolve_color(self._cfg.color, self.app, dim=_fade_alpha)`.
  `_resolve_color` multiplies each RGB channel by `dim` before returning hex.
  At `_fade_step == 0`: set `display = False`, `_fade_state = "stable"`, stop anim.
- If `show()` is called during a fade-out (`_fade_state == "out"`): cancel fade-out,
  set `_fade_state = "in"`, `_fade_step = cfg.fade_in_frames`.

### A4 — Heat model tightening

Current heat injection is scattered across app.py with magic numbers. Centralize into
`DrawilleOverlay.signal(event: str, value: float = 1.0)` (public method).

Signal vocabulary (also used by D1):

| Event        | `_heat_target` effect                            | Meaning                     |
|--------------|--------------------------------------------------|-----------------------------|
| `"thinking"` | `= 0.5`                                          | Agent initializing, no tool |
| `"token"`    | `= min(1.0, _heat_target + 0.25)`               | Streaming token received    |
| `"tool"`     | `= 1.0`                                          | Tool call fired             |
| `"complete"` | `= 0.0`                                          | Turn finished               |

(No `"idle"` signal — use `"complete"` for wind-down semantics in all call sites.)

After updating `_heat_target`, `signal()` also calls
`engine.on_signal(event, value)` if `hasattr(engine, "on_signal")`.

Replacements in `app.py`/`cli.py`:

| Old call site                                    | New call                           |
|--------------------------------------------------|------------------------------------|
| `_heat_target = 0.0` + `on_signal("complete")`  | `overlay.signal("complete")`       |
| inline `_heat_target = min(...)` in stream delta | `overlay.signal("token")`          |
| `_on_tool_start` (**new hook** added in C1)      | `overlay.signal("tool")`           |
| `_on_tool_complete` heat reset / delayed decay   | `overlay.signal("thinking")`       |
| (nothing in `watch_agent_running(True)`)         | `overlay.signal("thinking")`       |
| `watch_agent_running(False)`                     | `overlay.signal("complete")`       |

Note: "tool" signal fires at tool **start** (new `_on_tool_start` hook), not completion.
`_on_tool_complete` demotes heat back to "thinking" level (agent still processing result).

**Tests (Phase A): 10**
- `test_color_auto_resolves_accent` — show() with color="auto" → hex from ThemeManager
- `test_color_auto_fallback_on_error` — ThemeManager raises → "#00d7ff" fallback
- `test_fade_out_hides_after_frames` — hide() → display=False after fade_out_frames ticks
- `test_fade_out_skipped_when_zero_frames` — fade_out_frames=0 → immediate hide
- `test_fade_out_interrupts_on_show` — show() during fade-out → _fade_state="in"
- `test_hide_noop_when_already_hidden` — hide() when display=False → no state change
- `test_signal_thinking_sets_heat` — signal("thinking") → _heat_target == 0.5
- `test_signal_token_ramps_heat` — three signal("token") calls → _heat_target > 0.5
- `test_signal_tool_spikes_heat` — signal("tool") → _heat_target == 1.0
- `test_signal_complete_zeros_heat` — signal("complete") → _heat_target == 0.0

---

## Phase B — /anim Command Redesign

### B1 — New command vocabulary

`_handle_tui_command` in `app.py`. Current: only `/anim` handled (opens AnimConfigPanel).
Replace with:

| Input                    | Behaviour                                                                         |
|--------------------------|-----------------------------------------------------------------------------------|
| `/anim`                  | Open `AnimGalleryOverlay`                                                         |
| `/anim config`           | Open `AnimConfigPanel` (existing, unchanged)                                      |
| `/anim on`               | `_anim_force = "on"` → show overlay now; stays visible regardless of trigger     |
| `/anim off`              | `_anim_force = "off"` → hide overlay now; stays hidden regardless of trigger     |
| `/anim toggle`           | Cycle: `None → "on" → "off" → None`                                              |
| `/anim <engine_name>`    | Fuzzy-match engine, switch, force-show for 4s then revert to trigger state        |
| `/anim sdf`              | Switch to sdf_morph, force-show for 10s then revert                              |
| `/anim sdf <text>`       | Switch to sdf_morph with custom sdf_text (multi-word OK), force-show 10s, revert |
| `/anim list`             | Print all engine names to output panel (non-overlay text fallback)               |

**`_anim_force: Literal["on", "off"] | None = None`** on `HermesApp`. When set,
overrides `_drawille_show_hide` logic: `"on"` → always show; `"off"` → always hide.
`_anim_force = None` restores normal trigger-based behaviour.

"Force-show for N seconds" is implemented via `set_interval` one-shot:
after N seconds, clear the engine override and call `_drawille_show_hide(self._agent_running)`.
Only the engine is reverted; `_anim_force` is unchanged (user may have set it separately).

**Fuzzy match** for `<engine_name>`: lowercase, strip non-alpha, check if input is a
substring of any key in `_ENGINES`. First match wins. Example: `"aurora"` matches
`"aurora_ribbon"`. `"sdf"` is checked as a special case BEFORE fuzzy match (routes to
sdf_morph path). If zero matches: append error to status bar hint, return early.

**`/anim sdf <text>` parsing:** split args on whitespace; if `args[0] == "sdf"` then
`sdf_text = " ".join(args[1:])` (empty string if no further args). Multi-word text works.

### B2 — AnimGalleryOverlay

New class in `drawille_overlay.py`. Layout: two-column info overlay (~18 rows).

```
┌─ Animation Gallery ──────────────────────────────────────────────────┐
│  [Classic]                     │  ▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓  NeuralPulse│
│  > neural_pulse         [Org]  │  ⣿⣿⣿⣷⣿⣾⣿⡿⣿⣿⣿⣿⣿⣿⣿⣿⣿  Organic     │
│    dna_helix            [Cls]  │  ⣿⣷⣾⣿⣷⣿⡿⣿⣾⣿⣿⣿⣿⣿⣿⣿⣿  ─────────  │
│    aurora_ribbon        [Mth]  │  Directed graph with    │
│    sdf_morph ✦          [Pre]  │  charge cascades        │
│  ─────────────────────────────  │                         │
│  ↑↓ navigate · Enter select · P preview · Esc close      │
└──────────────────────────────────────────────────────────────────────┘
```

Left column (40%): scrollable engine list. Engines are sorted by category then name.
Format per row: `[selected marker] [key]  [category badge]`.
Category badges: `[Cls]` Classic, `[Org]` Organic, `[Mth]` Mathematical,
`[Pre]` Premium, `[Sys]` System (Composite/Crossfade — shown but not selectable,
greyed out with `--disabled` class).

Right column (60%): `_GalleryPreview` widget (live engine render) + name + category +
1-line description.

**`_GalleryPreview(Widget)`** — maintains ONE engine instance per selected key:
```python
class _GalleryPreview(Widget):
    def __init__(self): ...
    def set_engine(self, key: str) -> None:
        self._engine_key = key
        if key == "sdf_morph":
            # SDFMorphEngine requires baking — use neural_pulse as preview stand-in
            self._engine = _ENGINES["neural_pulse"]()
        else:
            self._engine = _ENGINES[key]()     # new instance on selection change
        if hasattr(self._engine, "on_mount"):
            self._engine.on_mount()            # run bake/init if present
    def _preview_tick(self) -> None:           # called by set_interval(0.5)
        if self._engine is None:
            return
        params = AnimParams(heat=0.5)          # default params
        frame = self._engine.render(20, 6, params)
        self.query_one(Static).update(frame)
    def on_mount(self) -> None:
        self._engine = None
        self.set_interval(0.5, self._preview_tick)
```
Does NOT mount a nested `DrawilleOverlay`. Engine instance is reused across ticks.
`set_interval` timer lives for the lifetime of `_GalleryPreview`; cleaned up on unmount
automatically (Textual cancels widget timers on unmount).

**`p` key preview:** saves `_preview_restore_key = current_app_animation_key` before
switching; after 5s timer fires, restores to `_preview_restore_key` if it hasn't changed.

**`_ENGINE_META`** dict at module level. Keys **must match** `_ENGINES` exactly. Current
`_ENGINES` uses short keys — verify at implementation time:

```python
_ENGINE_META: dict[str, dict] = {
    # Classic (short keys — match _ENGINES dict)
    "dna":            {"category": "Classic",      "desc": "DNA double helix with phosphate rungs"},
    "rotating":       {"category": "Classic",      "desc": "3D helix projection, continuously rotating"},
    "classic":        {"category": "Classic",      "desc": "Three sine waves scrolling horizontally"},
    "morph":          {"category": "Classic",      "desc": "Helix with breathing amplitude modulation"},
    "vortex":         {"category": "Classic",      "desc": "Zooming inward spiral vortex"},
    "wave":           {"category": "Classic",      "desc": "Two-source sine interference pattern"},
    "thick":          {"category": "Classic",      "desc": "Pulsing thick helix strand"},
    "kaleidoscope":   {"category": "Classic",      "desc": "Radial triple spiral, kaleidoscope symmetry"},
    # Organic
    "neural_pulse":   {"category": "Organic",      "desc": "Directed graph with charge cascades"},
    "flock_swarm":    {"category": "Organic",      "desc": "Reynolds boids with wandering attractor"},
    "conway_life":    {"category": "Organic",      "desc": "Conway's Game of Life in braille space"},
    "strange_attractor": {"category": "Organic",   "desc": "Lorenz/Rössler attractor with RK4 integration"},
    "hyperspace":     {"category": "Organic",      "desc": "Star field perspective projection"},
    "perlin_flow":    {"category": "Organic",      "desc": "Particles following curl-noise velocity field"},
    # Mathematical
    "fluid_field":    {"category": "Mathematical", "desc": "Particles in curl-noise velocity field"},
    "lissajous_weave":{"category": "Mathematical", "desc": "Multiple Lissajous curves with drifting ratios"},
    "aurora_ribbon":  {"category": "Mathematical", "desc": "Horizontal ribbons with multi-octave sine"},
    "mandala_bloom":  {"category": "Mathematical", "desc": "N-fold radial rhodonea rose symmetry"},
    "rope_braid":     {"category": "Mathematical", "desc": "Three strands braiding in 3D with depth sort"},
    "wave_function":  {"category": "Mathematical", "desc": "Quantum wave packets with interference"},
    # Premium (handled via _get_sdf_engine, not in _ENGINES)
    "sdf_morph":      {"category": "Premium",      "desc": "Typographic SDF letter morphing ✦"},
}
```
Note: `CompositeEngine` and `CrossfadeEngine` are NOT in `_ENGINES` (they're internal transition
helpers). Do NOT add System entries to `_ENGINE_META` — the gallery only iterates `_ENGINES` keys
plus `"sdf_morph"`.

**Keyboard in gallery:**
- `↑`/`↓` — navigate list (wraps)
- `Enter` or `Space` — select highlighted engine, update app animation key, close gallery
- `p` — force-show main overlay with highlighted engine for 5s (doesn't close gallery)
- `s` — close gallery, open AnimConfigPanel
- `Esc` — close without applying

**Wiring:** `AnimGalleryOverlay` is mounted in `HermesApp.compose()` after all existing
overlays (same DOM position as `WorkspaceOverlay`). Added to `_dismiss_all_info_overlays()`.
Added to escape Priority -2 block in `on_key`.

**Tests (Phase B): 14**
- `test_anim_on_force_shows_overlay` — /anim on → _anim_force="on"
- `test_anim_off_force_hides_overlay` — /anim off → _anim_force="off"
- `test_anim_toggle_cycles_force_state` — None→"on"→"off"→None cycle
- `test_anim_engine_name_switches` — /anim aurora → animation key = "aurora_ribbon"
- `test_anim_fuzzy_match_substring` — /anim neural → matches neural_pulse
- `test_anim_unknown_name_status_hint` — /anim zzz → no crash, status bar hint set
- `test_anim_sdf_no_text` — /anim sdf → sdf_morph engine selected
- `test_anim_sdf_with_text` — /anim sdf hello → sdf_text="hello"
- `test_anim_config_opens_panel` — /anim config → AnimConfigPanel.open() called
- `test_gallery_overlay_mounts` — AnimGalleryOverlay present in compose()
- `test_gallery_engine_list_complete` — all _ENGINES keys + sdf_morph in gallery list
- `test_gallery_select_applies_engine` — Enter on row → app animation key updated
- `test_engine_meta_covers_all_engines` — every key in _ENGINES + "sdf_morph" has an _ENGINE_META entry
- `test_gallery_escape_no_change` — Esc → animation key unchanged

---

## Phase C — SDF Proper Integration

### C1 — Contextual SDF text

When `sdf_text == ""` (default), the SDF engine derives display text from the active
tool. `app.py` tracks `_active_tool_name: str = ""`.

**Where it's set:** `cli.py` already intercepts tool calls via `CliAgent`. Add
`_on_tool_start(tool_name: str)` callback (mirroring the existing `_on_tool_complete`
pattern). If no pre-existing start hook exists in cli.py, add one at the dispatch point.
`_on_tool_start` sets `app._active_tool_name = tool_name` via `call_from_thread` if
on a worker, or directly if on the event loop.
`_on_tool_complete` clears `app._active_tool_name = ""` (alongside its existing logic).

**Tool label map** (module-level in `drawille_overlay.py`). Keys are the tool name
strings as received by `_on_tool_start` (verify exact strings against live cli.py —
these are likely the Anthropic API tool function names, not class names):
```python
_TOOL_SDF_LABELS: dict[str, str] = {
    "Read":          "reading",    # verify: may be "read_file" or "Read"
    "Write":         "writing",
    "Edit":          "editing",
    "Bash":          "running",
    "Glob":          "scanning",
    "Grep":          "scanning",
    "WebSearch":     "searching",
    "WebFetch":      "fetching",
    "Agent":         "delegating",
    "":              "thinking",
}
```
Falls back to `"thinking"` for any unrecognised name via `dict.get(tool, "thinking")`.
**During implementation: check what string `_on_tool_start` actually receives and
align these keys accordingly.** If tool names are snake_case (`"read_file"` etc.)
update the map keys to match.

**`contextual_text` property** on `DrawilleOverlay`:
```python
@property
def contextual_text(self) -> str:
    if self._cfg and self._cfg.sdf_text:
        return self._cfg.sdf_text
    try:
        tool = self.app._active_tool_name
    except AttributeError:
        return "thinking"
    return _TOOL_SDF_LABELS.get(tool, "thinking")
```

**`SDFMorphEngine`** already holds a back-ref to `DrawilleOverlay` (used for heat
access). Extend `render()` to use `contextual_text` when `self._text == ""`:
```python
display_text = self._overlay.contextual_text if not self._text else self._text
```

### C2 — Baker crash recovery

**Current bug:** if baker thread raises, `baker.ready.is_set()` never becomes True →
warmup runs forever.

**Fix — `SDFBaker` changes:**
1. Add `self.failed = threading.Event()` alongside `self.ready`
2. Add `self._start_time: float = 0.0`; set `self._start_time = time.monotonic()` at
   the top of the baker run method (inside the thread)
3. Wrap entire baker run body in `try/except Exception: self.failed.set()`
4. Add configurable timeout: baker thread checks
   `time.monotonic() - self._start_time > timeout_s` at natural yield points (between
   glyph renders); sets `self.failed.set()` and returns early if exceeded.
   `timeout_s` is `cfg.sdf_bake_timeout_s` (new field from A1; default 5.0). The
   `SDFBaker` receives this value at construction time from `_get_sdf_engine()` —
   pass `timeout_s=self._cfg.sdf_bake_timeout_s` when constructing baker.

**Fix — `_get_sdf_engine()` changes:**
```python
# Check failed BEFORE ready (fail-fast)
if self._sdf_baker and self._sdf_baker.failed.is_set():
    if not self._sdf_permanently_failed:
        _LOG.warning("SDF baker failed — falling back to warmup engine")
        self._sdf_permanently_failed = True
    self._sdf_baker = None
    self._sdf_warmup_instance = None
    self._sdf_baker_was_ready = False
    fallback = (self._cfg.sdf_warmup_engine if self._cfg else None) or "neural_pulse"
    return _ENGINES[fallback]()
```

`_sdf_permanently_failed: bool = False` is a plain class attr on `DrawilleOverlay`,
reset only in `hide()`. Prevents re-creating baker on every tick after failure.

### C3 — SDF label in status bar

Add `_anim_hint: reactive[str] = reactive("")` to `HermesApp` (separate from
`_browse_hint` — do NOT reuse that reactive).

`StatusBar` watches reactives via `WATCHERS` or `watch_` methods; add `_anim_hint`
using the same pattern as `_browse_hint` is currently wired:
- `StatusBar` stores a reference to `app` already (look at how `_browse_hint` is read)
- In `StatusBar.render()`, read `self.app._anim_hint` alongside existing hint reads
- When non-empty, append dimmed: `⟨sdf: thinking⟩` after position indicator

`_update_anim_hint()` method on `HermesApp`:
- Called from `watch_agent_running`, `_on_tool_start`, `_on_tool_complete`
- Sets `_anim_hint = f"sdf: {overlay.contextual_text}"` when overlay is visible AND
  `cfg.animation == "sdf_morph"`, else `_anim_hint = ""`

**Tests (Phase C): 10**
- `test_contextual_text_no_tool` — _active_tool_name="" → "thinking"
- `test_contextual_text_read_tool` — _active_tool_name="Read" → "reading"
- `test_contextual_text_override_cfg` — sdf_text="custom" → "custom" regardless of tool
- `test_contextual_text_unknown_tool` — unknown tool name → "thinking"
- `test_baker_failed_triggers_fallback` — baker.failed.is_set() → fallback engine returned
- `test_baker_failed_sets_permanently_failed` — after fail, _sdf_permanently_failed=True
- `test_baker_permanently_failed_no_retry` — repeated _get_sdf_engine() calls don't re-create baker
- `test_baker_timeout_marks_failed` — baker running > 5s → failed.set() called
- `test_sdf_hint_shown_when_active` — sdf_morph + visible → _anim_hint non-empty
- `test_active_tool_cleared_on_complete` — _on_tool_complete → _active_tool_name == ""

---

## Phase D — Engine Fixes & Carousel

### D1 — Signal vocabulary standardization

**Common vocabulary** (four events, engines implement any subset):

| Signal       | Meaning                     |
|--------------|-----------------------------|
| `"thinking"` | Agent started, no tool yet  |
| `"token"`    | Streaming token received    |
| `"tool"`     | Tool call fired             |
| `"complete"` | Turn finished               |

**Base class:** there is currently no `_BaseEngine`. Add one:
```python
class _BaseEngine:
    """Mixin for all animation engines. Provides no-op on_signal."""
    def on_signal(self, signal: str, value: float = 1.0) -> None:
        pass
```
All engine classes add `_BaseEngine` as a mixin (or first base). Existing `on_signal`
overrides in specific engines remain unchanged. New engines inherit the no-op.

**Engine-specific updates** (only the six that have signal logic):
- `NeuralPulseEngine`: existing `"thinking"` stays; add `"tool"` (boost charge in random
  5 nodes immediately); add `"complete"` (halve charge decay rate for 20 ticks)
- `FlockSwarmEngine`: add `"thinking"` (set attractor to center, reduce speed 30%);
  add `"tool"` (set attractor to random corner, boost speed 50%); `"complete"` already present
- `ConwayLifeEngine`: the live `on_signal` handler currently checks `signal == "idle"`;
  rename that check to `"complete"`. Also verify the tool-response branch — rename its
  signal string to `"tool"` if it differs. Retain the handler logic unchanged.
- `PerlinFlowEngine`: add `"tool"` (multiply `_noise_scale` by 2.0, restore after 60 ticks);
  add `"complete"` (smoothly restore `_noise_scale` to default)
- `HyperspaceEngine`: add `"tool"` (triple Z-speed for 30 ticks); add `"complete"` (restore)
- `StrangeAttractorEngine`: add `"complete"` (halve `_dt` for 40 ticks, creating slow settle)

No changes to `render()` signatures.

### D2 — Carousel implementation

`DrawilleOverlayCfg.carousel: bool` and `carousel_interval_s: float` exist but are
never acted on. Implement:

**New attrs on `DrawilleOverlay`** (plain class attrs, not reactive):
```python
_carousel_engines: list[str] = []        # safe: show() always reassigns before use
_carousel_idx: int = 0
_carousel_last_switch: float = 0.0       # time.monotonic() at last engine switch
_carousel_crossfade: CrossfadeEngine | None = None
```

**`show(cfg)`**: if `cfg.carousel`, build `_carousel_engines` = [keys from `_ENGINES`
excluding any whose `_ENGINE_META` category is `"Premium"` or `"System"`]. Since
`CompositeEngine` and `CrossfadeEngine` are NOT in `_ENGINES` (they're internal helpers),
this exclusion is effectively `[k for k in _ENGINES if _ENGINE_META.get(k,{}).get("category")
not in {"Premium","System"}]`. If `len < 2` disable carousel silently.
Set `_carousel_last_switch = time.monotonic()`.

**`_get_engine()`**: carousel path checked first (before normal key-change logic):
```python
if self._cfg and self._cfg.carousel and len(self._carousel_engines) >= 2:
    return self._get_carousel_engine()
```

**`_get_carousel_engine()`**:
1. If `_carousel_crossfade` active and `_carousel_crossfade.progress < 1.0`:
   return `_carousel_crossfade`
2. If `_carousel_crossfade` done (`progress >= 1.0`):
   update `_current_engine_key` to `_carousel_engines[_carousel_idx]`
   clear `_carousel_crossfade`
3. Check if time since last switch > `_cfg.carousel_interval_s` (using `time.monotonic()`):
   - Advance `_carousel_idx = (_carousel_idx + 1) % len(_carousel_engines)`
   - Build `CrossfadeEngine(_ENGINES[current_key](), _ENGINES[next_key](), speed=0.04)`
   - Store in `_carousel_crossfade`
   - Update `_carousel_last_switch`
4. Return `_current_engine_instance` (normal path)

`carousel_interval_s` default in cfg: `12.0`. `CrossfadeEngine` is constructed with
fresh engine instances (not the cached `_current_engine_instance`) to avoid state
conflicts during transition.

### D3 — External trail accumulator for stateless engines

Classic engines (DnaHelix, Vortex etc.) produce fresh string frames each tick — they
have no internal `_trail: TrailCanvas`. Setting `trail_decay > 0` does nothing for them.

Fix: `DrawilleOverlay` maintains `_external_trail: TrailCanvas | None = None`.

**Activation:** in `_tick()`, after obtaining the engine frame string, if:
- `self._cfg.trail_decay > 0`
- AND `not hasattr(current_engine, "_trail")` (engine doesn't manage its own trail)

Then:
1. If `_external_trail is None` or canvas size changed: create via
   `_make_trail_canvas(self._cfg.trail_decay)` sized to current `(w*2, h*4)` braille pixels
2. Map frame string → trail: iterate over the drawille canvas pixel grid; for each
   braille character in frame that is NOT a space, call `_external_trail.set(px, py, 1.0)`
   for all sub-pixels set in that braille cell. Use `drawille.Canvas` pixel enumeration:
   each character at `(col, row)` encodes up to 8 pixels at `(col*2 + dx, row*4 + dy)`
   for `dx` in 0..1, `dy` in 0..3.
3. Call `_external_trail.decay_all()`
4. Replace frame with `_external_trail.frame()` for color rendering

`_external_trail` is reset to `None` in `hide()` and when engine key changes.
`_make_trail_canvas()` is already exported from module.

### D4 — Crossfade dissolve flicker fix

`_layer_frames(a, b, mode, heat)` dissolve mode currently picks per-pixel randomly →
heavy flicker at mid-blend values.

Fix:
```python
# OLD:
use_b = random.random() < heat
# NEW:
t = time.monotonic()
use_b = (abs((x * 2654435761 ^ y * 2246822519 ^ int(t * 4)) & 0xFFFF) / 65535.0) < heat
```
`x`, `y` are the character grid indices (from enumerate on frame lines/chars).
`int(t * 4)` changes 4 times per second → slow, deterministic dither that crawls
spatially rather than flickering per frame. `0xFFFF` mask avoids negative hash issues.

### D5 — Per-engine rendering fixes

**ConwayLifeEngine:** If `len(self._alive) == 0` at tick start AND `self._ticks % 60 == 0`:
re-seed with R-pentomino at canvas center. (`ConwayLifeEngine` already has `self._ticks: int`
incremented each render — verify field name in live code before assuming.)
```python
cx, cy = w // 2, h // 2
self._alive = {
    (cx - 1, cy),      # .XX
    (cx,     cy - 1),  # XX.
    (cx,     cy),      # .X.
    (cx,     cy + 1),
    (cx + 1, cy + 1),
}
```
(Classic R-pentomino, well-known chaotic seed.) Guard avoids re-seeding every frame
during a transient low-population phase.

**WaveFunctionEngine:** Wave packets have `_vx`, `_vy` velocity components. When a
packet reaches canvas boundary, reflect instead of wrap:
```python
if px < 0:      px = 0;  p["vx"] = abs(p["vx"])
if px >= w*2:   px = w*2 - 1;  p["vx"] = -abs(p["vx"])
if py < 0:      py = 0;  p["vy"] = abs(p["vy"])
if py >= h*4:   py = h*4 - 1;  p["vy"] = -abs(p["vy"])
```
(Braille pixel coords: `w*2` wide, `h*4` tall.)

**HyperspaceEngine:** New star Z value was `random.random()` → uniform [0,1].
Change to `random.uniform(0.7, 1.0)` so new stars spawn at distance, creating
natural depth accumulation. Stars still die and respawn when `z <= 0`.

**AuroraRibbonEngine:** `self._bands` is currently a fixed constant. Change to compute
dynamically on first `render()` call or when `w` changes:
```python
if not hasattr(self, "_bands_width") or self._bands_width != w:
    self._bands = max(6, w // 20)
    self._bands_width = w
```
This avoids the visual seam at wide terminals.

**Tests (Phase D): 16**
- `test_base_engine_on_signal_noop` — _BaseEngine().on_signal("tool") → no exception
- `test_neural_pulse_tool_signal` — on_signal("tool") → charges in some nodes increase
- `test_flock_swarm_thinking_signal` — on_signal("thinking") → attractor moves to center
- `test_conway_complete_signal` — on_signal("complete") doesn't raise (renamed from idle)
- `test_conway_reseed_on_dead` — _alive=set(), tick%60==0 → alive cells non-empty after render
- `test_carousel_advances_after_interval` — _carousel_last_switch set far in past → engine advances
- `test_carousel_crossfade_during_transition` — mid-transition → CrossfadeEngine returned
- `test_carousel_excludes_sdf_and_compositing` — sdf_morph/composite/crossfade not in _carousel_engines
- `test_carousel_disabled_below_two_engines` — only 1 valid engine → carousel silently off
- `test_external_trail_activates_for_dna_helix` — dna_helix + trail_decay=0.9 → _external_trail not None
- `test_external_trail_reset_on_engine_change` — change engine key → _external_trail is None
- `test_dissolve_deterministic_same_coords` — _layer_frames at same (x,y,t) → same use_b value
- `test_wave_function_reflects_at_left_edge` — packet at px<0 → vx sign flipped positive
- `test_hyperspace_new_star_z_far` — newly spawned star z >= 0.7
- `test_aurora_bands_scale_wide` — render with w=200 → _bands >= 10
- `test_perlin_flow_tool_signal` — on_signal("tool") → _noise_scale increases

---

## Phase E — AnimConfigPanel Cleanup

### E1 — Engine descriptions

Below the `animation` cycle field, render a `Static` with `--field-hint` CSS class
showing the 1-line desc from `_ENGINE_META[current_key]["desc"]`. Update on every
field cycle via `_on_animation_change()` method called from `action_inc_value` /
`action_dec_value` when the focused field is `animation`.

### E2 — Category prefix in engine label

The cycle display for the `animation` field shows:
```
[Org] neural_pulse
```
Prefix is computed from `_ENGINE_META[key]["category"][:3].upper()` in brackets.
Implemented in `_format_field_value()` when `field.name == "animation"`.

### E3 — Live mini-preview in panel header

Replace static "Animation Config" label in panel header with a `Horizontal` containing:
- `Static("Animation Config", classes="--panel-title")`
- `_GalleryPreview` widget (reused from B2) sized 20×6

`_GalleryPreview` instance tracks current engine; updated when `animation` field
cycles. Timer lives until panel closes; stopped in `on_unmount()` (auto-cleanup via
Textual Widget lifecycle — no explicit stop needed if timer is created via `set_interval`
on the `_GalleryPreview` widget itself).

### E4 — Carousel fields wired

After D2 implements carousel, the `carousel` (toggle) and `carousel_interval_s`
(float) fields in `_build_fields()` now call through to `DrawilleOverlay` config
correctly. Verify `_push_to_overlay()` routes them. Before D2 is merged: mark these
fields with `"(stub)"` suffix in label so users see they're pending. Remove suffix post-D2.

### E5 — Save persists to config YAML

`AnimConfigPanel._save_config()` currently only calls `_push_to_overlay()` (live update)
but never writes to disk. Fix:

```python
def _save_config(self) -> None:
    self._push_to_overlay()
    try:
        self.app._persist_anim_config(self._fields_to_dict())
    except Exception:
        pass  # silent — live update still happened
```

`HermesApp._persist_anim_config(cfg_dict: dict) -> None`:
- **Before implementing:** grep `app.py` for `_config_path`. If it does not exist,
  check `cli.py` for how the config path is passed to `HermesApp` (look for
  `hermes_config_path`, `config_path`, or the YAML load call). Add
  `self._config_path: Path | None = config_path` in `HermesApp.__init__()` and
  wire it from `cli.py` at construction time.
- Reads active config file path from `self._config_path`
- Loads YAML, replaces `config["display"]["drawille_overlay"]` section, writes back
- Guard: if `_config_path` is None or file doesn't exist, log warning and return

**Tests (Phase E): 7**
- `test_panel_shows_engine_description` — animation field description line rendered
- `test_panel_description_updates_on_cycle` — cycle animation field → description text changes
- `test_panel_preview_widget_present` — _GalleryPreview in panel compose tree
- `test_panel_category_prefix_in_label` — animation field label includes "[Org]" prefix
- `test_save_calls_persist_config` — S key → _persist_anim_config called with dict (mock)
- `test_carousel_field_stub_label` — carousel field label contains "(stub)" before D2 wired
- `test_panel_all_animations_have_meta` — every key in _ENGINES has _ENGINE_META entry

---

## Non-goals

- Engine audio reactivity
- Per-engine color palettes (`multi_color` already covers this)
- Mouse interaction with the overlay canvas
- Animated GIF export
- Screen-reader accessible descriptions of animation frames
- Changing `render()` signatures (Phase D fixes work within existing API)
- Adding constructor parameters to engines (`_ENGINES[key]()` must remain no-arg)

---

## File change map

| File | Changes |
|------|---------|
| `hermes_cli/tui/drawille_overlay.py` | `_BaseEngine` mixin; `_ENGINE_META`; `AnimGalleryOverlay`; `_GalleryPreview`; `DrawilleOverlay`: fade-out, `signal()`, color auto, `_external_trail`, carousel; Phase D engine fixes; Phase E panel updates |
| `hermes_cli/tui/app.py` | Replace scattered heat with `overlay.signal()`; `/anim` command routing; `_anim_force`; `_active_tool_name`; `_anim_hint` reactive; `_update_anim_hint()`; `_persist_anim_config()` |
| `hermes_cli/config.py` | A1 DEFAULT_CONFIG changes |
| `cli.py` | `_on_tool_start` callback; wire `_active_tool_name` set/clear |
| `tests/tui/test_anim_overlay.py` | NEW — all 57 tests |
| `tests/tui/test_drawille_overlay.py` | Update existing tests broken by fade-out, signal() changes |
| `tests/tui/test_drawille_v2.py` | Update existing carousel/trail/crossfade tests |
| `skills/tui-development/SKILL.md` | Add to Recent changes |

---

## Key invariants

- `DrawilleOverlay.signal()` is the **only** way heat is mutated from `app.py`.
  Remove all direct `_heat_target` assignments outside the class.
- `_resolve_color(value, app, dim=1.0)` keeps module-level scope; `dim` param is added.
  Fade-out passes `dim=self._fade_alpha`; all other call sites use default `dim=1.0`.
  `"auto"` maps to `"$accent"` inside the function — no new resolution path needed.
- `_GalleryPreview` reuses **one engine instance** per selected key.
  Never create a new engine instance per tick.
- `_external_trail` is owned by `DrawilleOverlay`. Engines must never reference it.
- In `_get_sdf_engine()`: check `baker.failed` **before** `baker.ready`. Fail-fast.
- `_sdf_permanently_failed` prevents baker re-creation after failure. Reset only in `hide()`.
- Carousel `CrossfadeEngine` lives in `_carousel_crossfade`, NOT `_current_engine_instance`.
- `AnimGalleryOverlay` is in `_dismiss_all_info_overlays()` and escape Priority -2 block.
- `_anim_hint` is a **separate** reactive from `_browse_hint`. Do not merge them.
- Engine constructors remain zero-argument. `_ENGINES[key]()` must work for all keys.
- Phase D engine fixes must not change `render(self, w, h, params)` signatures.

---

## Test count

| Phase | Tests |
|-------|-------|
| A     | 10    |
| B     | 14    |
| C     | 10    |
| D     | 16    |
| E     | 7     |
| **Total** | **57** |

All new tests in `tests/tui/test_anim_overlay.py`.
Updates to `test_drawille_overlay.py` and `test_drawille_v2.py` are fixes to existing
tests, not additions to the count.
