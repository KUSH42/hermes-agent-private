# Drawille Overlay v2 — Visual Fluff Spec

**Date:** 2026-04-21  
**Status:** Draft 4  
**Scope:** Signal enrichment, phase-aware carousel, burst/ceremony mechanics,
ambient idle, positioning system, and named presets.  
**Key files:** `hermes_cli/tui/drawille_overlay.py`, `hermes_cli/tui/app.py`,
`hermes_cli/config.py`  
**Estimated tests:** ~38

---

## Background

The drawille overlay already has a solid foundation: 20 engines, smooth heat
interpolation, crossfade carousel, SDF contextual text, and a 4-event signal
vocabulary. The gaps are:

1. Signal coverage is incomplete (reasoning phase, errors, waiting-for-user).
2. Carousel is phase-blind — same rotation during thinking as during tool use.
3. Multi-tool intensity doesn't accumulate.
4. Completion fade is abrupt — no ceremony.
5. Between turns the overlay vanishes entirely — no ambient presence.
6. Position options are limited (5 fixed anchors, no edge-relative sizing, no
   "sidebar" rail).
7. No named presets — every user must hand-tune 10+ config values.

---

## Phase A — Signal enrichment  (4 signals → 7)

Signal vocabulary after this phase:
`"thinking"`, `"token"`, `"tool"`, `"complete"`, `"reasoning"`, `"error"`, `"waiting"`

Update `DrawilleOverlay.signal()` docstring to list all 7 signals.

### Convention: `_DO` alias in app.py snippets

All `self.query_one(_DO)` calls below use `_DO` as a local import alias that
already exists in app.py methods. `_DO` is **not** module-level — each method
that needs it imports it inline (e.g. `from hermes_cli.tui.drawille_overlay import DrawilleOverlay as _DO`). Any new method or code block that uses `_DO` must include this local import if it is not already present.

### A1. `"reasoning"` signal

**Trigger:** `app.open_reasoning()` emits `"reasoning"`; `app.close_reasoning()`
emits `"thinking"` **only if `self.agent_running` is True** — reasoning can
close after the turn ends, which must not re-raise heat.

```python
# app.py §open_reasoning  (after existing logic; _DO already imported locally)
try:
    self.query_one(_DO).signal("reasoning")
except NoMatches:
    pass

# app.py §close_reasoning  (after existing logic; _DO already imported locally)
if self.agent_running:
    try:
        self.query_one(_DO).signal("thinking")
    except NoMatches:
        pass
```

**Heat:** `_heat_target = 0.65` — between thinking (0.5) and tool (1.0).

**`on_signal` additions:**

| Engine | Behaviour on `"reasoning"` |
|---|---|
| NeuralPulseEngine | Add `elif signal == "reasoning": self._extra_fires = 1` to existing `on_signal` |
| FlockSwarmEngine | Add `elif signal == "reasoning":` branch: move attractor to `(w//2, h//4)` |
| StrangeAttractorEngine | Add `elif signal == "reasoning":` branch: boost `_dt` by 30% for 30 ticks |

### A2. `"error"` signal

**Trigger:** Two tool-close methods exist; both need the branch. In both cases,
add a local `_DO` import at the top of the method if not already present.

```python
# app.py §close_streaming_tool_block  (~line 3117-3122)
# Existing code already has `from hermes_cli.tui.drawille_overlay import DrawilleOverlay`
# (not the _DO alias) at that location. Replace the unconditional call:
#   ov.signal("thinking")
# with:
try:
    self.query_one(DrawilleOverlay).signal("error" if is_error else "thinking")
except NoMatches:
    pass

# app.py §close_streaming_tool_block_with_diff
# Currently no drawille signal. Add at the equivalent location; add local import first
# if DrawilleOverlay is not already imported in that method's scope:
from hermes_cli.tui.drawille_overlay import DrawilleOverlay
try:
    self.query_one(DrawilleOverlay).signal("error" if is_error else "thinking")
except NoMatches:
    pass
```

**Heat:** momentary `_heat_target = 1.0`, auto-revert to `_heat_target = 0.5`
after `cfg.error_hold_frames` ticks. Implemented inside `DrawilleOverlay._tick()`.

`_tick()` logic (new):
```python
if self._error_hold_frames > 0:
    self._error_hold_frames -= 1
    if self._error_hold_frames == 0:
        self._heat_target = 0.5
```

`signal("error")` sets `self._heat_target = 1.0`,
`self._error_hold_frames = cfg.error_hold_frames`, and resets `_waiting = False`.
Any signal other than `"error"` resets `_error_hold_frames = 0`.

**`on_signal` additions:**

| Engine | Behaviour on `"error"` |
|---|---|
| NeuralPulseEngine | Set all node charges to 0 (discharge → silence) |
| ConwayLifeEngine | Re-seed with R-pentomino pattern |
| FlockSwarmEngine | Scatter mode; `_speed_modifier *= 2` for 10 ticks |

### A3. `"waiting"` signal

**Trigger:** Wire off `watch_approval_state` in `app.py`, not
`watch_agent_running`. `watch_agent_running(False)` only fires after the entire
approval interaction is complete — by then, any `_pending_approval` flag would
already be reset. `watch_approval_state` fires immediately when
`self.approval_state` is set (i.e. when the approval overlay appears) and
fires again with `None` when it is dismissed.

```python
# app.py §watch_approval_state  (add inside existing method, before _set_hint_phase)
try:
    from hermes_cli.tui.drawille_overlay import DrawilleOverlay
    self.query_one(DrawilleOverlay).signal("waiting" if value is not None else "thinking")
except Exception:
    pass
```

- `value is not None` → approval overlay appeared → `signal("waiting")`
- `value is None` → approval resolved/dismissed → `signal("thinking")` if
  `self.agent_running`, otherwise the existing `signal("complete")` from
  `watch_agent_running` will fire shortly and clean up heat.

No `_pending_approval` class attribute or `watch_agent_running` changes needed
for the `"waiting"` signal — the trigger is solely `watch_approval_state`.
`watch_agent_running` continues to send `signal("complete")` unconditionally.

**Heat:** `_heat_target = 0.2` — dim, slow pulse. Overlay stays visible.

`DrawilleOverlay` gains `_waiting: bool = False`:
- Set `_waiting = True` in `signal("waiting")`.
- Clear `_waiting = False` in `signal("thinking")` AND `signal("complete")` —
  both paths must clear it (approval confirmed → thinking; turn cancelled →
  complete) to prevent the overlay getting stuck visible.
- While `_waiting is True`, the fade-out path in `_tick()` is skipped.

### A implementation notes

- `DrawilleOverlayCfg` gains `error_hold_frames: int = 8`.
- `DrawilleOverlay` gains `_error_hold_frames: int = 0` and `_waiting: bool = False`.
- `_overlay_config()` (the factory function) must be updated to read all new
  config keys from the config dict. See §Config delta for the full list. Every
  new field added to `DrawilleOverlayCfg` requires a corresponding
  `d.get("key", default)` line in `_overlay_config()`.

---

## Phase B — Phase-aware carousel

### B1. Phase→category mapping

`_current_phase: str = "thinking"` on `DrawilleOverlay`.

Only these signals update `_current_phase` (token is excluded — arrives too
frequently, would thrash phase crossfades):

```python
_PHASE_UPDATE_SIGNALS = frozenset({"thinking", "reasoning", "tool", "complete", "error", "waiting"})
```

```python
_PHASE_CATEGORIES: dict[str, list[str]] = {
    "thinking":  ["Organic"],
    "reasoning": ["Organic", "Mathematical"],
    "tool":      ["Mathematical"],
    "waiting":   ["Organic"],
    "error":     ["Classic"],
    "complete":  [],    # don't switch engine during fade-out
}
```

### B2. `_get_carousel_engine` changes

On each carousel interval tick, build a filtered candidate list:

```python
if cfg.phase_aware_carousel:
    allowed = _PHASE_CATEGORIES.get(self._current_phase, [])
    if allowed:
        candidates = [k for k in self._carousel_engines
                      if _ENGINE_META.get(k, {}).get("category") in allowed]
    else:
        candidates = []   # "complete" phase — freeze
else:
    candidates = self._carousel_engines

if not candidates:
    candidates = self._carousel_engines   # fallback — never freeze unexpectedly
```

**`_carousel_idx` clamp:** The existing crossfade-commit path in `_get_carousel_engine`
reads `self._carousel_engines[self._carousel_idx]` directly. After phase
filtering reduces the pool size, `_carousel_idx` can be out of range. Add a
clamp before that read:
```python
if self._carousel_engines:
    self._carousel_idx %= len(self._carousel_engines)   # already exists in live code
```
For the new candidates list, use `next_idx % len(candidates)` when selecting
a next engine from the filtered pool, then map back to the global list index
or store the engine key directly rather than a list index.

### B3. Phase transition crossfade

`DrawilleOverlay` gains `_carousel_key: str = ""` — a **new attribute**, separate
from the existing `_current_engine_key: str` which tracks the non-carousel
(direct) engine selection. Do NOT rename or remove `_current_engine_key` — it
is still used by the SDF engine path (e.g. `show()` sets it from `cfg.animation`).
`_carousel_key` is set whenever a new carousel engine is selected (in
`_get_carousel_engine` and in `show()` when carousel is active).

When `_current_phase` changes and carousel is active, trigger an immediate
phase crossfade using `_phase_crossfade_speed` (distinct from `cfg.crossfade_speed`
used by the interval timer):

```python
# inside signal() after updating _current_phase
if cfg.carousel and self._carousel_engines:
    next_key = self._pick_carousel_candidate(self._current_phase)
    if next_key and next_key != self._carousel_key:
        # engine-A: current instance, or fall back to dna if _carousel_key is
        # empty (first carousel transition — no previous engine instance yet)
        eng_a = (self._current_engine_instance
                 or (_ENGINES.get(self._carousel_key) or _ENGINES["dna"])())
        eng_b = _ENGINES[next_key]()
        self._carousel_crossfade = CrossfadeEngine(eng_a, eng_b,
                                                    speed=cfg.phase_crossfade_speed)
        self._carousel_key = next_key
        self._carousel_last_switch = time.monotonic()   # use time.monotonic() — file uses `import time`
```

`_pick_carousel_candidate(phase) -> str | None` is a new helper returning a
random engine key from the filtered candidate list excluding the current key,
or None if list is empty or all candidates equal the current.

The existing `cfg.crossfade_speed` is untouched — used only by the interval
timer path.

### Config keys added

```yaml
display:
  drawille_overlay:
    phase_aware_carousel: true
    phase_crossfade_speed: 0.08
```

---

## Phase C — Multi-tool burst + completion ceremony

### C1. Multi-tool burst accumulator

`_burst_counter: int = 0` and `_burst_decay_ticks: int = 0` on `DrawilleOverlay`.

- `signal("tool")`: `_burst_counter = min(_burst_counter + 1, 5)`;
  reset `_burst_decay_ticks = 0`.
- `signal("thinking")` (tool complete): does NOT reset `_burst_counter`.
  `_burst_decay_ticks` counts up in `_tick()`; when it reaches 30, decrement
  `_burst_counter` by 1 and reset `_burst_decay_ticks = 0`.
- When phase is `"tool"`, effective heat target:
  `self._heat_target = min(1.0 + self._burst_counter * 0.1, 1.5)`

**Heat clamp (authoritative):** At the start of the `_tick()` frame render
(after heat interpolation but before passing to engine):
```python
params.heat = max(0.0, min(1.5, self._heat))
```
This single line is the only clamp. Engines do not need internal clamping.

### C2. Completion ceremony

On `signal("complete")`:
1. Direct heat assignment (bypasses interpolation so burst is immediately visible):
   ```python
   self._heat = min(self._heat + 0.2, 1.2)
   self._completion_burst_frames = cfg.completion_burst_frames
   ```
   Do NOT set `_heat_target = 1.2` — this would be consumed by interpolation
   after the burst ends and cause a brief upward heat glitch.
2. Dispatch `"complete"` immediately to the active engine's `on_signal`.

**`_tick()` implementation pattern:** Gate the heat interpolation step on
`_completion_burst_frames == 0` rather than using an early return — this keeps
the full render path (engine call, canvas compositing, SDF/carousel/trail,
background dim, strip conversion, refresh) unified for both burst and
non-burst frames. Only the heat interpolation and post-fade logic differ.

```python
# _tick() structure — illustrative
if self._completion_burst_frames > 0:
    self._completion_burst_frames -= 1
    if self._completion_burst_frames == 0:
        # burst just ended — set target and trigger fade/ambient
        self._heat_target = 0.0
        if cfg.ambient_enabled:
            self._transition_to_ambient()
        elif cfg.fade_out_frames > 0:
            self._fade_state = "out"
            self._fade_step = cfg.fade_out_frames
        else:
            self._do_hide()
    # do NOT interpolate heat during burst; fall through to normal render below

else:
    # normal heat interpolation
    self._heat += (self._heat_target - self._heat) * 0.15

# authoritative heat clamp (applies to both burst and non-burst frames)
params.heat = max(0.0, min(1.5, self._heat))

# ... existing render path continues unchanged ...
```

**Config key:** `completion_burst_frames: int = 4` (0 = disable).

---

## Phase D — Ambient idle state

### D1. Tri-state visibility

`DrawilleOverlay` gains `_visibility_state: str = "hidden"`.

State machine:

| From | Signal | To | Action |
|---|---|---|---|
| `"hidden"` | `"thinking"` | `"active"` | call `show()` normally |
| `"ambient"` | `"thinking"` | `"active"` | light transition (no `show()`) — see below |
| `"active"` | `"complete"` after ceremony | `"ambient"` if `cfg.ambient_enabled` else → `"hidden"` |
| any | `"waiting"` | stays visible | `_waiting = True`, suppress fade |

**Ambient→active light transition** (called from `signal("thinking")` when
`_visibility_state == "ambient"`):
```python
def _transition_to_active(self) -> None:
    cfg = self._cfg
    if cfg is None:
        return
    self._visibility_state = "active"
    self._heat_target = 0.5
    # engine-A is the ambient engine instance set on ambient entry (D2).
    # _get_carousel_engine() skips interval advancing during ambient (see D2),
    # so _current_engine_instance is guaranteed to be the ambient engine here.
    next_key = self._pick_carousel_candidate("thinking")
    if next_key:
        eng_a = self._current_engine_instance or (_ENGINES.get(self._carousel_key) or _ENGINES["dna"])()
        eng_b = _ENGINES[next_key]()
        self._carousel_crossfade = CrossfadeEngine(eng_a, eng_b,
                                                    speed=cfg.phase_crossfade_speed)
        self._carousel_key = next_key
```

### D2. Ambient rendering

**Entry** (called at end of burst countdown when `cfg.ambient_enabled`):
```python
def _transition_to_ambient(self) -> None:
    cfg = self._cfg
    if cfg is None:
        return
    self._visibility_state = "ambient"
    self._heat_target = 0.0   # will be overridden per-frame in _tick()
    # snap to ambient engine — set _current_engine_instance so _transition_to_active
    # can use it as engine-A for the crossfade back
    ambient_key = cfg.ambient_engine
    if ambient_key in _ENGINES:
        self._current_engine_instance = _ENGINES[ambient_key]()
        self._carousel_key = ambient_key
    # no crossfade — snap immediately to ambient engine
```

In `_tick()` when `_visibility_state == "ambient"`:
- Override `params.heat = cfg.ambient_heat` (skip normal heat interpolation).
- Apply color dim: `color = _resolve_color(cfg.color, self.app, dim=cfg.ambient_alpha)`.
  Color-channel dimming — no Textual widget opacity.
- **`_get_carousel_engine()` must check `self._visibility_state != "ambient"`
  before advancing the carousel index.** Add this guard at the top of
  `_get_carousel_engine`: `if self._visibility_state == "ambient": return self._current_engine_instance`.
  This ensures `_current_engine_instance` remains the ambient engine instance
  until `_transition_to_active()` fires, guaranteeing the crossfade engine-A
  is correct.
- Do NOT skip normal rendering — engine still renders at `ambient_heat`.

### D3. Config keys

```yaml
display:
  drawille_overlay:
    ambient_enabled: false
    ambient_heat: 0.12
    ambient_alpha: 0.35          # color-channel multiplier (0.0=black, 1.0=full)
    ambient_engine: "perlin_flow"
```

---

## Phase E — Positioning system

### E1. Current state

Five fixed anchors: `top-right`, `top-left`, `bottom-right`, `bottom-left`,
`center`. Margin hardcoded to 2 cells in `_apply_layout`.

### E2. Proposed position vocabulary

#### Named anchors (keep current 5, add 4)

| Key | Description |
|---|---|
| `top-right` | Top-right corner, margin from edges |
| `top-left` | Top-left corner |
| `bottom-right` | Bottom-right, above status bar |
| `bottom-left` | Bottom-left, above status bar |
| `center` | Dead centre |
| `top-center` | Centred horizontally, top margin |
| `bottom-center` | Centred horizontally, above status bar |
| `mid-right` | Vertically centred, right edge |
| `mid-left` | Vertically centred, left edge |

The hardcoded `- 2` margin becomes `cfg.position_margin` (default 2).

#### Rail mode

`position = "rail-right"` or `"rail-left"`:
- **Not a Textual dock.** `styles.dock` toggled post-mount on a floating
  overlay layer widget does not reliably reflow siblings. Rail mode uses
  `styles.offset` with a wide width.
- Width = `cfg.rail_width` (default 12 cells).
- Height = `th - top_safe - bottom_safe`.
- `vertical = True` forced.
- Offsets: `rail-right` → `(tw - cfg.rail_width, top_safe)`;
  `rail-left` → `(0, top_safe)`.
- When `cfg.rail_output_margin = True`, the overlay calls
  `self.app.query_one(OutputPanel).styles.padding_right = cfg.rail_width`
  (or `padding_left` for rail-left) directly from `_apply_layout()`.
  Both `_apply_layout` and this padding call run on the event loop thread —
  no `call_from_thread` needed.
  `OutputPanel` must be imported **inline** inside `_apply_layout` to avoid
  circular imports (drawille_overlay → widgets → circular): 
  `from hermes_cli.tui.widgets import OutputPanel` — this matches the inline
  import pattern already used in drawille_overlay.py (e.g. `from hermes_cli.tui.widgets import HintBar`).

#### E3. `cfg.position_margin`

Replaces the hardcoded `- 2`. Default 2. Set 0 for flush-to-edge.

#### E4. Safe area clamping

```python
top_safe    = 1 if self._has_nameplate() else 0
bottom_safe = 2
ox = max(margin, min(ox, tw - w - margin))
oy = max(top_safe, min(oy, th - h - bottom_safe))
self.styles.offset = (ox, oy)
```

`_has_nameplate(self)` method on `DrawilleOverlay`:
```python
def _has_nameplate(self) -> bool:
    try:
        return len(self.app.query("AssistantNameplate")) > 0
    except Exception:
        return False
```

### E implementation notes

`DrawilleOverlayCfg` gains three new fields (add to dataclass definition):
```python
position_margin: int = 2
rail_width: int = 12
rail_output_margin: bool = False
```

`_overlay_config()` must read them:
```python
position_margin=int(d.get("position_margin", 2)),
rail_width=int(d.get("rail_width", 12)),
rail_output_margin=bool(d.get("rail_output_margin", False)),
```

---

## Phase F — Named presets

### F1. Built-in presets

`_PRESETS: dict[str, dict]` must be defined at **module level** in
`drawille_overlay.py`, immediately after `_ENGINE_META`. It must contain
keys: `"minimal"`, `"balanced"`, `"immersive"`, `"hacker"`, `"zen"`, `"sdf"`.
`_PRESETS` is exported and imported by `app.py` in the `/anim preset` handler.

Presets are merge-not-replace. Apply via:
```python
import dataclasses
current_cfg = _overlay_config()          # no args — reads live config from disk
merged = {**dataclasses.asdict(current_cfg), **preset_dict}
app._persist_anim_config(merged)
```

#### `minimal`
```yaml
animation: perlin_flow
carousel: false
phase_aware_carousel: false
size: small
color: "$primary"
ambient_enabled: false
completion_burst_frames: 0
fade_out_frames: 4
fps: 12
dim_background: false
```

#### `balanced`
> Moderate presence, phase-aware signals, no carousel rotation.
```yaml
animation: neural_pulse
carousel: false
phase_aware_carousel: false
size: small
color: auto
completion_burst_frames: 4
fade_out_frames: 8
fps: 20
ambient_enabled: false
```

#### `immersive`
```yaml
position: rail-right
rail_width: 14
rail_output_margin: true
size: medium
color: auto
carousel: true
carousel_interval_s: 6.0
phase_aware_carousel: true
dim_background: true
ambient_enabled: true
ambient_alpha: 0.25
completion_burst_frames: 6
fade_out_frames: 12
fps: 24
```

#### `hacker`
```yaml
color: "#00ff41"
animation: dna
carousel: true
carousel_interval_s: 4.0
phase_aware_carousel: false
size: small
position: top-right
dim_background: false
fps: 24
```

#### `zen`
> Note: `aurora_ribbon` is in the `"Mathematical"` category in `_ENGINE_META`.
> With `phase_aware_carousel: true`, it will be excluded from the thinking-phase
> carousel (`_PHASE_CATEGORIES["thinking"] = ["Organic"]`) and only appear during
> `tool`/`reasoning` phases. As ambient engine it is always used regardless of
> category. This is the intended behaviour for the zen preset.
```yaml
animation: aurora_ribbon
carousel: true
carousel_interval_s: 12.0
phase_aware_carousel: true
phase_crossfade_speed: 0.03
color: "$primary"
size: medium
position: mid-right
ambient_enabled: true
ambient_heat: 0.08
ambient_alpha: 0.2
ambient_engine: aurora_ribbon
completion_burst_frames: 2
fade_out_frames: 16
fps: 15
```

#### `sdf`
```yaml
animation: sdf_morph
carousel: false
phase_aware_carousel: false
size: medium
position: top-center
color: auto
completion_burst_frames: 4
fade_out_frames: 10
fps: 20
sdf_hold_ms: 700
sdf_morph_ms: 350
```

#### `off`
Special case — not stored in `_PRESETS`. `/anim preset off` sets
`config["display"]["drawille_overlay"]["enabled"] = False` and calls
`_persist_anim_config`.

### F2. `/anim preset` subcommand

`_handle_tui_command` gains:
```
/anim preset <name>   — apply preset + persist
/anim preset          — flash preset names to hint bar
```

Update `CommandDef("anim", ...)` in `hermes_cli/commands.py` (line ~108) to
add a `subcommands=` tuple so tab completion works:
```python
CommandDef("anim", "Open the animation overlay config panel", "Configuration",
           cli_only=True, tui_only=True,
           subcommands=("on", "off", "toggle", "config", "list", "preset",
                        "minimal", "balanced", "immersive", "hacker", "zen", "sdf")),
```
The `_slash_subcommands["anim"]` dict in `HermesInput` is populated from
`SUBCOMMANDS` in `commands.py` — no manual dict edit needed in app.py.

### F3. Preset application (full pseudocode)

```python
# app.py §_handle_tui_command  (inside /anim preset branch)
from hermes_cli.tui.drawille_overlay import DrawilleOverlay, _overlay_config, _PRESETS
import dataclasses

if name == "off":
    self._persist_anim_config({"enabled": False})
    return

preset_dict = _PRESETS.get(name)
if preset_dict is None:
    self._flash_hint(f"Unknown preset — try: {', '.join(_PRESETS)}")
    return

current_cfg = _overlay_config()                          # no args — reads from disk
merged = {**dataclasses.asdict(current_cfg), **preset_dict}
self._persist_anim_config(merged)

# Reload overlay. _do_hide() + show(new_cfg) causes ~1 frame blank — acceptable
# for a user-initiated preset change; no smoother path without deeper refactor.
try:
    ov = self.query_one(DrawilleOverlay)
    ov._do_hide()
    ov.show(_overlay_config())    # re-read after persist — _overlay_config() is not cached; double-read is safe
except NoMatches:
    pass
```

`self._flash_hint(text)` — confirmed method name at `app.py:3689`.

**Persist note:** `dataclasses.asdict(current_cfg)` includes all ~40 dataclass
fields. This means every field gets written to the user's YAML on preset apply.
For a user-initiated action this is acceptable. A future refactor could diff
against defaults before persisting, but that is out of scope here.

---

## Implementation plan

| Phase | Description | Effort | Tests |
|---|---|---|---|
| A | Signal enrichment (reasoning/error/waiting) | S | 8 |
| B | Phase-aware carousel | M | 8 |
| C | Multi-tool burst + completion ceremony | S | 6 |
| D | Ambient idle state | M | 6 |
| E | Positioning (margin, 4 anchors, rail, safe area) | M | 5 |
| F | Presets + `/anim preset` | S | 5 |

Total: ~38 tests. All phases independent.

---

## Config delta — all new keys

All new `DrawilleOverlayCfg` fields must also be added to `_overlay_config()`
with `d.get("key", default)` reads, or YAML changes will be silently ignored.

```yaml
display:
  drawille_overlay:
    # Phase A
    error_hold_frames: 8

    # Phase B
    phase_aware_carousel: true
    phase_crossfade_speed: 0.08

    # Phase C
    completion_burst_frames: 4

    # Phase D
    ambient_enabled: false
    ambient_heat: 0.12
    ambient_alpha: 0.35
    ambient_engine: "perlin_flow"

    # Phase E
    position_margin: 2
    rail_width: 12
    rail_output_margin: true
```

---

## Key design decisions

**Single heat clamp in `_tick()`:** `params.heat = max(0.0, min(1.5, self._heat))`
placed in `_tick()` before engine call. Engines do not clamp internally.

**`"token"` does not update `_current_phase`:** Too frequent; would thrash
carousel phase filter.

**`_waiting` cleared on both `"thinking"` and `"complete"`:** Prevents the
overlay getting permanently stuck visible if a pending-approval turn is
cancelled rather than confirmed.

**`_carousel_key` is explicit:** A new `_carousel_key: str` attribute tracks
the current carousel engine key explicitly rather than computing it from
`_carousel_engines[_carousel_idx]`. Set on every carousel engine selection.

**Rail mode is offset-based:** `styles.dock` toggled post-mount is unreliable
in Textual. Rail uses `styles.offset` + optional `OutputPanel.styles.padding`.

**Ambient uses color-channel dimming:** No Textual widget opacity. `dim=`
parameter of `_resolve_color` multiplies RGB channels.

**Preset reload is a brief flash:** `_do_hide()` + `show()` is one frame of
blank. Acceptable for a user-initiated action; no smoother path available
without a deeper refactor.

**`_overlay_config()` takes no args:** The live function reads from disk
with no parameters. Do not pass `self._cfg` to it.

**`dataclasses.asdict` for merge base:** Standard library, no custom
serialisation needed.
