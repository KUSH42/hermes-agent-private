# DrawbrailleOverlay Split Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-23  
**Branch base:** `feat/textual-migration`

---

## Problem

`drawbraille_overlay.py` is 2264 lines. `DrawbrailleOverlay` alone is 1484 lines doing four unrelated jobs:

| Job | Lines (approx) | Methods |
|-----|----------------|---------|
| Engine orchestration | ~400 | `_get_engine`, `_get_sdf_engine`, `_pick_carousel_candidate`, `_transition_to_active`, `_transition_to_ambient`, `_get_carousel_engine`, `_start_anim`, `_stop_anim` |
| Rendering | ~190 | `_tick`, `_render_multi_color` |
| Drag/position | ~150 | `on_mouse_down`, `on_mouse_move`, `on_mouse_up`, `_set_offset`, `_apply_layout` |
| Config/signal | ~160 | `show`, `hide`, `_do_hide`, `_auto_hide`, `signal`, watchers, `contextual_text` |
| `AnimConfigPanel` (separate class) | 414 | — |
| `AnimGalleryOverlay` + `_GalleryPreview` | 190 | — |

---

## Target file structure

```
hermes_cli/tui/
├── _color_utils.py             NEW  ~60 lines   — _resolve_color, _hex_to_rgb, _expand_short_hex, _rich_to_hex
├── anim_orchestrator.py        NEW  ~280 lines  — engine lifecycle, carousel, SDF warmup
├── drawbraille_renderer.py     NEW  ~150 lines  — frame→Text conversion, multi-color, fade
├── drawbraille_overlay.py      SHRINK 2264→~680 — thin Widget shell + re-export shim
└── widgets/
    └── anim_config_panel.py    NEW  ~630 lines  — AnimConfigPanel, AnimGalleryOverlay, _GalleryPreview
```

---

## Phase 0 — `_color_utils.py`

**Purpose:** Break the circular import that would form between `drawbraille_overlay.py` and `drawbraille_renderer.py` if color helpers stayed in the overlay. Extract to a thin, dependency-free module.

**Move from `drawbraille_overlay.py`:**
- `_hex_to_rgb(h: str) → tuple[int, int, int]`
- `_resolve_color(value: str, app: object, dim: float = 1.0) → str`
- `_expand_short_hex(h: str) → str`
- `_rich_to_hex(value: str) → str`

**`_color_utils.py` imports:** only `rich.color.Color` (inside `_rich_to_hex` try/except). No Textual dep.

**`drawbraille_overlay.py` after Phase 0:**
```python
from hermes_cli.tui._color_utils import _resolve_color, _hex_to_rgb, _expand_short_hex, _rich_to_hex
```
Re-export `_resolve_color` so existing call sites (`anim_config_panel.py`, external) continue to work:
```python
# re-export for backward compat
from hermes_cli.tui._color_utils import _resolve_color  # noqa: F401
```

**Re-export table update:** `_resolve_color` source becomes `re-exported from _color_utils`.

**No re-export needed for `_hex_to_rgb`, `_expand_short_hex`, `_rich_to_hex`** — these three helpers have no external callers outside `drawbraille_overlay.py` and the new renderer/config panel files. They move to `_color_utils.py` and are imported directly by each consumer; no backward-compat re-export in `drawbraille_overlay.py` is required for them.

---

## Phase 1 — `widgets/anim_config_panel.py`

**Move from `drawbraille_overlay.py`:**
- `_PanelField` dataclass
- `AnimConfigPanel(Widget)` (all methods)
- `_GalleryPreview(Widget)`
- `AnimGalleryOverlay(Widget)`
- `_current_panel_cfg(fields) → DrawbrailleOverlayCfg` (module-level helper)
- `_fields_to_dict(fields) → dict` (module-level helper)
- `_panel_updates(fields) → dict` (called by `_current_panel_cfg` and `_fields_to_dict`)
- `_PANEL_CONFIG_KEYS: dict[str, str]` (field-name → cfg-key mapping, used by `_panel_updates`)
- `ANIMATION_KEYS: list[str]` (used by `AnimConfigPanel._build_fields`)

**Delete (do not migrate):** `_legacy_current_panel_cfg` and `_legacy_fields_to_dict` — zero external callers, dead code.

**Imports needed in the new file:**

```python
# Runtime imports (not TYPE_CHECKING — needed for query_one() and isinstance())
from hermes_cli.tui.drawbraille_overlay import (
    DrawbrailleOverlay,          # runtime: AnimGalleryOverlay.action_select uses query_one(DrawbrailleOverlay)
    DrawbrailleOverlayCfg,
    _overlay_config,
    _cfg_from_mapping,           # AnimConfigPanel._do_reset() calls this directly
    _ENGINES,
    _ENGINE_META,
    _PHASE_CATEGORIES,
    _PRESETS,
)
from hermes_cli.tui.anim_engines import AnimParams       # _GalleryPreview._preview_tick needs AnimParams
```

Note: `_cfg_from_mapping` stays in `drawbraille_overlay.py` (it uses `DrawbrailleOverlayCfg`). It must be imported at runtime (not TYPE_CHECKING) because `AnimConfigPanel._do_reset()` calls it as a function.

**`AnimConfigPanel._get_overlay()` return type annotation** already uses `"DrawbrailleOverlay | None"` (string literal) — but the import is at runtime (not TYPE_CHECKING) because `AnimGalleryOverlay.action_select` calls `app.query_one(DrawbrailleOverlay)` which requires the class at call time.

**Re-export from `drawbraille_overlay.py` (Phase 1 additions):**
```python
from hermes_cli.tui.widgets.anim_config_panel import (
    AnimConfigPanel, AnimGalleryOverlay, _GalleryPreview,
    ANIMATION_KEYS,
)
```

**Placement constraint (load-bearing):** This re-export block must appear at the **bottom** of `drawbraille_overlay.py`, after `DrawbrailleOverlay`, `DrawbrailleOverlayCfg`, and all module-level constants are fully defined. `anim_config_panel.py` imports from `drawbraille_overlay` at load time; when Python processes this circular pair, it triggers the partially-initialized `drawbraille_overlay` module. If the re-export appears at the top of the file, the names `DrawbrailleOverlay` / `DrawbrailleOverlayCfg` will not yet exist in the module namespace and `ImportError` will be raised. Bottom placement ensures all names are present before the circular trigger fires.

All external importers of `AnimConfigPanel`, `AnimGalleryOverlay`, `ANIMATION_KEYS` from `drawbraille_overlay` continue to work unchanged.

---

## Phase 2 — `anim_orchestrator.py`

**Purpose:** Owns engine instance cache, carousel state, SDF warmup state. Plain class — no Textual dep, no Widget.

**Runtime overlay attribute reads:** `AnimOrchestrator` holds a ref to the overlay and reads these at runtime (not TYPE_CHECKING only): `overlay._current_phase`, `overlay.animation`, `overlay.gradient`. These are read-only accesses; the orchestrator never calls `overlay.update()` or any Textual widget method.

```python
class AnimOrchestrator:
    """Engine lifecycle — selection, caching, carousel, SDF warmup.

    Owned by DrawbrailleOverlay at self._orchestrator.
    Reads overlay._current_phase / .animation / .gradient at runtime.
    Never calls overlay.update() or any Textual widget method.
    """

    def __init__(self, overlay: "DrawbrailleOverlay") -> None: ...

    # Engine selection
    def get_engine(
        self,
        params: AnimParams,
        cfg: DrawbrailleOverlayCfg | None,
        resolved_color: str,
        resolved_color_b: str | None,
    ) -> AnimEngine:
        """Return cached engine for current cfg.animation.
        
        resolved_color / resolved_color_b are passed here (not taken from renderer)
        so get_sdf_engine can forward them to SDFMorphEngine at construction time.
        """
        ...

    def get_sdf_engine(
        self,
        params: AnimParams,
        cfg: DrawbrailleOverlayCfg,
        resolved_color: str,
        resolved_color_b: str | None,
    ) -> AnimEngine:
        """Return warmup or real SDF engine. Passes resolved colors to SDFMorphEngine."""
        ...

    # Carousel
    def pick_carousel_candidate(self, phase: str, cfg: DrawbrailleOverlayCfg) -> str | None: ...
    def get_carousel_engine(self, cfg: DrawbrailleOverlayCfg) -> AnimEngine:
        """Return current carousel engine, advancing timer first.
        
        Calls self.advance_carousel(time.monotonic(), cfg) internally to check the
        interval timer before deciding which engine to return. If advance_carousel
        returns True (switch occurred), wraps the new engine in a CrossfadeEngine.
        """
        ...
    def advance_carousel(self, now: float, cfg: DrawbrailleOverlayCfg) -> bool:
        """Tick carousel timer; returns True if engine switched this tick.
        
        `now` is `time.monotonic()` (wall time), NOT `AnimParams.t` (animation time).
        Callers pass `time.monotonic()` directly; interval tracking is wall-clock based.
        """
        ...

    # Carousel init — called unconditionally from DrawbrailleOverlay.show()
    def init_carousel(self, cfg: DrawbrailleOverlayCfg) -> None:
        """Seed or clear carousel state from cfg.
        
        If cfg.carousel=True: build engine list from _PHASE_CATEGORIES, reset idx/last_switch.
        If cfg.carousel=False: clear _carousel_engines=[], _carousel_crossfade=None.
        Always called from show() — handles both branches internally.
        """
        ...

    # Phase-aware signal from DrawbrailleOverlay.signal()
    def on_phase_signal(self, phase: str, cfg: DrawbrailleOverlayCfg) -> None:
        """Handle phase change signal — may instantiate CrossfadeEngine for phase transition.
        
        No-op when phase == 'token' (token events update overlay._current_phase but
        must not trigger carousel engine crossfade).
        When crossfade is installed, resets _carousel_last_switch = time.monotonic().
        """
        ...

    # Active transition — called from DrawbrailleOverlay._transition_to_active()
    def transition_to_active(self, cfg: DrawbrailleOverlayCfg) -> None:
        """Set up carousel crossfade for ambient→active transition.
        
        Calls pick_carousel_candidate("thinking"), constructs CrossfadeEngine from
        current engine → next candidate, sets _carousel_key = next_key.
        No-op if no carousel candidate available.
        """
        ...

    # Ambient engine setter — called from DrawbrailleOverlay._transition_to_ambient()
    def set_ambient_engine(self, key: str) -> None:
        """Instantiate ambient engine: set _current_engine_instance = _ENGINES[key](),
        set _current_engine_key = key, set _carousel_key = key.
        
        Mirrors source _transition_to_ambient() which does:
          self._current_engine_instance = _ENGINES[ambient_key]()
        The engine is instantiated here (not cleared to None) so that
        _get_carousel_engine's ambient guard finds a live instance on next _tick.
        """
        ...

    # External trail (stateless engine wrapping)
    def apply_external_trail(
        self, frame_str: str, params: AnimParams, cfg: DrawbrailleOverlayCfg | None
    ) -> str:
        """Wrap frame through TrailCanvas when cfg.trail_decay > 0 and engine has no _trail.""" ...

    # Cleanup
    def reset(self) -> None:
        """Clear engine cache, carousel state, SDF warmup state, external trail.
        
        Cleared fields: _current_engine_instance, _current_engine_key, _sdf_engine,
        _sdf_warmup_instance, _sdf_crossfade, _sdf_baker_was_ready, _external_trail,
        _carousel_engines, _carousel_idx, _carousel_last_switch, _carousel_crossfade,
        _carousel_key. (_carousel_idx/_carousel_last_switch are also unconditionally
        overwritten by init_carousel() before any re-use, but reset() clears them too
        for defensive correctness.)
        
        Does NOT clear _sdf_permanently_failed — that flag is only cleared by
        DrawbrailleOverlay._do_hide() via explicit assignment, not by reset().
        Called from _do_hide() after _stop_anim().
        
        Note: clearing _carousel_engines here is a spec-introduced behavior change —
        the source _do_hide() does not clear _carousel_engines (show() always rebuilds
        it unconditionally via init_carousel). The clear is defensive; O-13 documents it.
        """
        ...
```

**State owned by `AnimOrchestrator`:**
- `_current_engine_instance`, `_current_engine_key`
- `_sdf_engine`, `_sdf_warmup_instance`, `_sdf_crossfade`
- `_sdf_baker_was_ready`, `_sdf_permanently_failed`
- `_carousel_engines`, `_carousel_idx`, `_carousel_last_switch`, `_carousel_crossfade`
- `_carousel_key`
- `_external_trail`

**Dead fields deleted (not migrated):** `_carousel_elapsed` and `_carousel_engine_idx` are unused class-level attrs on `DrawbrailleOverlay` (shadowed by `_carousel_idx` and never read). Delete them in Phase 2 cleanup; do not add them to `AnimOrchestrator`.

**`DrawbrailleOverlay` retains** all heat/burst/phase/signal state (`_heat`, `_heat_target`, `_current_phase`, `_burst_counter`, `_error_hold_frames`, `_waiting`, `_completion_burst_frames`, `_visibility_state`) — these are driven by `signal()` and `_tick`, which stay on the overlay.

**No Textual import** in `anim_orchestrator.py`. Imports:
- `anim_engines` — `AnimEngine`, `AnimParams`, `_ENGINES`, `CrossfadeEngine`, etc.
- `animation` — `lerp_color_rgb`, `TrailCanvas`
- `_color_utils` — `_resolve_color` if needed
- `drawbraille_overlay` (runtime, constants only): `_PHASE_CATEGORIES`, `_ENGINE_META` — these module-level dicts are needed at call time inside `pick_carousel_candidate`, `init_carousel`, `get_carousel_engine`, `transition_to_active`. They cannot be accessed via `self._overlay` duck-typing (they are module globals, not overlay attrs). This runtime import is safe: `DrawbrailleOverlay.on_mount` instantiates `AnimOrchestrator` lazily (not at module load time), so `drawbraille_overlay` is fully initialized before `anim_orchestrator` ever executes these methods.
- `drawbraille_overlay` (TYPE_CHECKING only): `DrawbrailleOverlay`, `DrawbrailleOverlayCfg` — needed only for type annotations; guarded by `if TYPE_CHECKING:` to avoid circular import at parse time.

**`from __future__ import annotations` required** in both `anim_orchestrator.py` and `drawbraille_renderer.py`. Both files take `DrawbrailleOverlayCfg` in public method signatures — without PEP 563 lazy evaluation, Python would evaluate these at class-definition time, creating a circular import (`drawbraille_overlay` → `anim_orchestrator` → `drawbraille_overlay`). Solution: add `from __future__ import annotations` at the top of each new file and import `DrawbrailleOverlayCfg` under `TYPE_CHECKING` only:
```python
from __future__ import annotations
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlayCfg, DrawbrailleOverlay
```

**`get_engine` → `get_sdf_engine` color forwarding:** `get_engine` receives `resolved_color`/`resolved_color_b` and when `cfg.animation == "sdf_morph"` forwards them directly to `get_sdf_engine`. This avoids a second parameter-passing indirection at the call site.

```python
def get_engine(self, params, cfg, resolved_color, resolved_color_b):
    key = cfg.animation if cfg else self._overlay.animation
    if key == "sdf_morph":
        return self.get_sdf_engine(params, cfg, resolved_color, resolved_color_b)
    ...
```

**Phase 2 + Phase 3 ordering:** `get_sdf_engine` takes `resolved_color`/`resolved_color_b` as parameters from the start of Phase 2. During Phase 2 (before Phase 3 exists), the overlay call site is:

```python
# Phase 2 temporary call site in _tick (overlay still owns _resolved_color)
engine = self._orchestrator.get_engine(
    params, cfg,
    resolved_color=self._resolved_color,
    resolved_color_b=self._resolved_color_b if self.gradient else None,
)
```

After Phase 3, this becomes `self._renderer._resolved_color`. Phase 2 is standalone — does not require Phase 3 to compile.

---

## Phase 3 — `drawbraille_renderer.py`

**Purpose:** Frame string → Rich `Text` conversion. Owns color resolution, multi-color gradient, fade alpha.

**Color helper imports:** `_resolve_color`, `_hex_to_rgb`, `_expand_short_hex`, `_rich_to_hex` live in `_color_utils.py` (Phase 0). Both `drawbraille_overlay.py` and `drawbraille_renderer.py` import from `_color_utils`. This breaks what would otherwise be a circular import (overlay imports renderer; renderer imports overlay).

```python
# drawbraille_renderer.py
from hermes_cli.tui._color_utils import _resolve_color, _hex_to_rgb
```

```python
class DrawbrailleRenderer:
    """Braille frame → Rich Text with color, gradient, fade.

    Owned by DrawbrailleOverlay at self._renderer.
    Stateless w.r.t. heat/carousel — receives resolved colors + fade params.
    """

    def __init__(self) -> None:
        self._resolved_color: str = "#00d7ff"
        self._resolved_color_b: str = "#8800ff"
        self._resolved_multi_colors: list[str] = []
        self._resolved_multi_color_rgbs: list | None = None
        self._multi_color_row_buf: list[str] = []
        self._fade_step: int = 0
        self._fade_state: str = "stable"   # "in" | "out" | "stable"
        self._fade_alpha: float = 1.0

    def resolve_colors(
        self,
        color: str,
        color_b: str,
        multi_color: list[str],
        app: object,
    ) -> None:
        """Refresh _resolved_color* from reactive values + CSS vars.
        
        Called from DrawbrailleOverlay.on_mount() and all watch_color*() watchers.
        Populates _resolved_color, _resolved_color_b, _resolved_multi_colors,
        AND _resolved_multi_color_rgbs (pre-parsed RGB tuples for _render_multi_color).
        """
        ...

    def render_frame(
        self,
        frame_str: str,
        t: float,
        cfg: DrawbrailleOverlayCfg | None,
        visibility_state: str,
        gradient: bool,
        hue_shift_speed: float,
        app: object,
    ) -> "Text | None":
        """Convert frame_str to Rich Text, applying fade and gradient.

        - gradient=True uses _resolved_color/_resolved_color_b lerp per row.
        - _resolved_multi_colors non-empty calls _render_multi_color.
        - Fade-out: decrements _fade_step; returns None when step reaches 0
          (signals DrawbrailleOverlay._tick to call _do_hide).
        - Fade-in: advances alpha and transitions to "stable" when complete.
        - Phase A3: fade-out is cancelled by the caller (_tick) before render_frame
          is invoked when _waiting=True. render_frame itself does not cancel the fade;
          the caller calls cancel_fade_out() first to avoid the None-return hide signal.
        """
        ...

    def start_fade_out(self, cfg: DrawbrailleOverlayCfg) -> None:
        """Begin fade-out sequence. Sets _fade_state='out', _fade_step=cfg.fade_out_frames.""" ...

    def start_fade_in(self, cfg: DrawbrailleOverlayCfg) -> None:
        """Begin fade-in sequence. Sets _fade_state='in', _fade_step=cfg.fade_in_frames, _fade_alpha=1.0.
        
        _fade_alpha always reset to 1.0. This is called for BOTH the normal show() path
        (source line 775, which did reset alpha) AND the fade-interrupt path (source lines
        755-758, which did NOT reset alpha). Resetting alpha on interrupt is a deliberate
        spec-introduced improvement: the fade-in always begins from full opacity rather than
        continuing from a mid-fade-out value (e.g. 0.4), which avoids a visible flicker.
        """
        ...

    def cancel_fade_out(self) -> None:
        """Abort fade-out and reset to stable state.
        
        Sets _fade_state='stable' AND _fade_alpha=1.0.
        Called from: _do_hide() (always) and _tick() (Phase A3 when _waiting=True).
        """
        ...

    def _render_multi_color(self, frame_str: str, t: float, hue_shift_speed: float) -> "Text": ...
```

**Ambient dimming implementation:** The source resolves the dim color as `_resolve_color(cfg.color, self.app, dim=cfg.ambient_alpha)` — the raw CSS var string with a dim factor. After the split, the renderer holds `_resolved_color` (pre-resolved hex, no dim). For ambient dimming, `render_frame` must apply the dim factor from `cfg.ambient_alpha` directly to `_resolved_color` using `_hex_to_rgb` + scalar multiply when `visibility_state == "ambient"`. The overlay should NOT re-resolve via `_resolve_color` on every frame. R-18 verifies this dim application.

**State moved from `DrawbrailleOverlay`:**
- `_resolved_color`, `_resolved_color_b`, `_resolved_multi_colors`, `_resolved_multi_color_rgbs`
- `_multi_color_row_buf`
- `_fade_step`, `_fade_state`, `_fade_alpha`

**`DrawbrailleOverlay` retains:** `gradient`, `multi_color`, `hue_shift_speed` reactives (Textual reactive system must own them). Watchers call `self._renderer.resolve_colors(self.color, self.color_b, self.multi_color, self.app)`.

**No Textual import** in `drawbraille_renderer.py`. Imports: `rich.style`, `rich.text`, `animation` (lerp_color, lerp_color_rgb, _parse_rgb), `_color_utils` (for `_resolve_color`, `_hex_to_rgb` — NOT from `drawbraille_overlay`, which would create a circular import). `DrawbrailleOverlayCfg` is imported under `TYPE_CHECKING` only (see `from __future__ import annotations` note in Phase 2).

---

## Phase 4 — Shrink `drawbraille_overlay.py`

After Phases 1–3, `DrawbrailleOverlay` retains:

```
Reactives (unchanged — Textual must own them):
    animation, color, fps, position, size_name, gradient, color_b,
    dim_bg, show_border, vertical, multi_color, hue_shift_speed,
    trail_decay, adaptive, particle_count, symmetry, blend_mode,
    layer_b, attractor_type, life_seed, depth_cues

Heat/burst/phase state (driven by signal()):
    _heat, _heat_target, _burst_counter, _burst_decay_ticks,
    _completion_burst_frames, _current_phase, _error_hold_frames,
    _waiting, _token_count_last

Visibility:
    _visibility_state: str  # "hidden" | "active" | "ambient"
    _cfg: DrawbrailleOverlayCfg | None
    _anim_params: AnimParams | None
    _anim_handle: _ClockSubscription | Timer | None
    _auto_hide_handle: Timer | None

Drag:
    _dragging, _drag_base_ox, _drag_base_oy, _drag_start_sx, _drag_start_sy

Owned objects:
    _orchestrator: AnimOrchestrator   # owns all carousel/SDF/engine state
    _renderer: DrawbrailleRenderer    # owns all color/fade state

Lifecycle: on_mount, on_unmount, on_resize
Watchers: watch_color, watch_color_b, watch_multi_color, watch_position, ... (unchanged, delegate to _renderer.resolve_colors)
Public API: show(cfg), hide(cfg), signal(event, value)
Internal: _do_hide, _auto_hide, _tick, _update_heat_and_burst
Thin delegators: _transition_to_active, _transition_to_ambient, _start_anim, _stop_anim
Helpers: _has_nameplate, contextual_text (property)
Drag: _set_offset, _apply_layout, on_mouse_down, on_mouse_move, on_mouse_up

State moved to orchestrator: _current_engine_instance, _current_engine_key, _sdf_engine,
    _sdf_warmup_instance, _sdf_crossfade, _sdf_baker_was_ready, _sdf_permanently_failed,
    _carousel_engines, _carousel_idx, _carousel_last_switch, _carousel_crossfade, _carousel_key,
    _external_trail

State moved to renderer: _resolved_color, _resolved_color_b, _resolved_multi_colors,
    _resolved_multi_color_rgbs, _multi_color_row_buf, _fade_step, _fade_state, _fade_alpha

Cfg-only fields (not reactives, stay in DrawbrailleOverlayCfg unchanged):
    noise_scale, ease_in, ease_out, fade_in_frames, fade_out_frames, ambient_alpha, ambient_heat, etc.
```

**`_do_hide` contract (explicit — matches actual code, no fabricated additions):**
```python
def _do_hide(self) -> None:
    self.remove_class("-visible")
    self._stop_anim()
    # Reset renderer fade state (renderer owns _fade_state/_fade_alpha)
    self._renderer.cancel_fade_out()          # sets _fade_state="stable" AND _fade_alpha=1.0
    # Clear orchestrator engine/carousel/SDF cache
    self._orchestrator.reset()
    # _sdf_permanently_failed cleared explicitly here (NOT in reset())
    self._orchestrator._sdf_permanently_failed = False
    # Reset visibility state
    self._visibility_state = "hidden"
    # (heat/burst attrs are NOT reset here — matches actual _do_hide; they reset on next show())
```

Note: `cancel_fade_out()` must reset BOTH `_fade_state = "stable"` AND `_fade_alpha = 1.0` (see Phase 3 spec). `_sdf_permanently_failed` is cleared via direct attr write on orchestrator in `_do_hide` (`self._orchestrator._sdf_permanently_failed = False`) rather than delegating to `reset()` because the semantics are distinct: `reset()` clears per-cycle engine state and may be called between show/hide cycles, while `_sdf_permanently_failed` should only clear on a full hide so the overlay can retry SDF on the next `show()` call. Keeping it out of `reset()` prevents an accidental retry during `_stop_anim` mid-session.

**`show()` must call `init_carousel(cfg)` unconditionally, and delegate fade/sdf state:**
```python
def show(self, cfg: DrawbrailleOverlayCfg) -> None:
    ...
    # Fade-interrupt path (source line 755): if already fading out, flip to fade-in
    if self._renderer._fade_state == "out":
        self._renderer.start_fade_in(cfg)
        return
    # Normal show path (source line 773): start fade-in, reset alpha
    self._renderer.start_fade_in(cfg)  # sets _fade_state="in", _fade_step, _fade_alpha=1.0
    # SDF engine reset: if not sdf_morph, clear cached sdf_engine (source line 796)
    if cfg.animation != "sdf_morph":
        self._orchestrator._sdf_engine = None
    # Carousel init (unconditional)
    self._orchestrator.init_carousel(cfg)
    ...
```

Note: `start_fade_in(cfg)` must reset `_fade_alpha = 1.0` (source line 775 does this explicitly) — see Phase 3 spec. The SDF engine reset (`_sdf_engine = None`) is via direct attr write on orchestrator (same pattern as `_sdf_permanently_failed` in `_do_hide`) — no dedicated method needed.

**`hide()` must delegate fade-out to renderer:**
```python
def hide(self, cfg: DrawbrailleOverlayCfg | None = None) -> None:
    ...
    # Start fade-out (source line 835): replaces direct _fade_state/_fade_step write
    self._renderer.start_fade_out(self._cfg or cfg)
    ...
```

**`signal()` must call `on_phase_signal()` on orchestrator (for carousel mutations only):**
```python
def signal(self, event: str, value: float = 1.0) -> None:
    ...
    if event in _PHASE_UPDATE_SIGNALS and cfg is not None:
        # Guard: when event="thinking" and we're in ambient state, _transition_to_active()
        # (called below) will install the carousel CrossfadeEngine via transition_to_active().
        # Calling on_phase_signal() first would install a CrossfadeEngine that transition_to_active()
        # immediately overwrites. Skip on_phase_signal here; let transition_to_active() own it.
        if not (event == "thinking" and self._visibility_state == "ambient"):
            self._orchestrator.on_phase_signal(self._current_phase, cfg)
        # on_phase_signal is a no-op for event="token"
    
    # Forward signal to current engine if it supports it (source line 924)
    # After Phase 2: _current_engine_instance lives on orchestrator, accessed directly
    engine = self._orchestrator._current_engine_instance
    if engine is not None and hasattr(engine, "on_signal"):
        engine.on_signal(event, value)
    ...
```

**`_transition_to_active` delegates carousel setup to orchestrator:**
```python
def _transition_to_active(self) -> None:
    cfg = self._cfg
    if cfg is None:
        return
    self._visibility_state = "active"
    self._heat_target = 0.5
    self._orchestrator.transition_to_active(cfg)  # sets up carousel crossfade
```

**`_transition_to_ambient` delegates engine assignment to orchestrator:**
```python
def _transition_to_ambient(self) -> None:
    cfg = self._cfg
    if cfg is None:
        return
    self._visibility_state = "ambient"
    self._heat_target = 0.0
    if cfg.ambient_engine in _ENGINES:
        self._orchestrator.set_ambient_engine(cfg.ambient_engine)
    # NOTE: does NOT call add_class("-visible") — overlay is already visible
```

**`_tick` refactor — corrected pseudo-code:**
```python
def _tick(self) -> None:
    if not self.has_class("-visible") and self._renderer._fade_state != "out":
        return
    params = self._anim_params
    if params is None:
        return
    cfg = self._cfg

    # Phase A3: cancel fade-out while waiting (intentional reorder from source)
    # Source performs this cancel after frame generation; spec moves it here to avoid
    # generating a frame that will be discarded anyway. Behavioral difference: this
    # tick generates no frame on the cancel call, source generates one. Acceptable.
    if self._waiting and self._renderer._fade_state == "out":
        self._renderer.cancel_fade_out()

    # 1. Update heat/burst state (stays on overlay — signal-driven)
    # Returns True if _do_hide() was called internally (e.g. completion burst ended);
    # _tick must return immediately to avoid updating after teardown.
    if self._update_heat_and_burst(cfg):
        return

    # 2. Set params.heat
    if self._visibility_state != "ambient":
        params.heat = max(0.0, min(1.5, self._heat))
    else:
        params.heat = cfg.ambient_heat if cfg else 0.12

    # 3. Get engine + frame (orchestrator)
    engine = self._orchestrator.get_engine(
        params, cfg,
        resolved_color=self._renderer._resolved_color,
        resolved_color_b=self._renderer._resolved_color_b if self.gradient else None,
    )
    with measure("drawbraille_frame"):
        frame_str = engine.next_frame(params)
    params.t += params.dt
    frame_str = self._orchestrator.apply_external_trail(frame_str, params, cfg)

    # 4. Render frame → Rich Text (renderer)
    # render_frame decrements fade steps; returns None when fade-out hits zero
    text = self._renderer.render_frame(
        frame_str, params.t, cfg,
        visibility_state=self._visibility_state,
        gradient=self.gradient,
        hue_shift_speed=self.hue_shift_speed,
        app=self.app,
    )
    if text is None:
        self._do_hide()
        return
    self.update(text)
```

Note: `_update_heat_and_burst(cfg)` is extracted from the inline heat/burst/completion-burst block in `_tick` — it mutates `_heat`, `_heat_target`, `_burst_counter`, `_completion_burst_frames` and may call `_transition_to_ambient()` or `_do_hide()` directly for the completion-burst-ended case.

**Return value semantics:** Returns `True` ONLY when `_do_hide()` was called (overlay is now hidden; `_tick` must return immediately). Returns `False` for all other paths — including calling `_transition_to_ambient()` (tick continues normally) and starting a fade-out sequence (tick continues so the fade renders). Do not return `True` on `_transition_to_ambient()`.

---

## Re-export contract (`drawbraille_overlay.py` after split)

All of these names must remain importable from `drawbraille_overlay`:

| Name | Source after split |
|------|--------------------|
| `DrawbrailleOverlay` | defined here |
| `DrawbrailleOverlayCfg` | defined here |
| `_overlay_config` | defined here |
| `_resolve_color` | re-exported from `_color_utils` (Phase 0 moves it there) |
| `AnimConfigPanel` | re-exported from `widgets/anim_config_panel` |
| `AnimGalleryOverlay` | re-exported from `widgets/anim_config_panel` |
| `ANIMATION_KEYS` | re-exported from `widgets/anim_config_panel` |
| `_ENGINES` | re-exported from `anim_engines` (unchanged) |
| `ANIMATION_LABELS` | re-exported from `anim_engines` (currently accessible, must stay) |
| `_PRESETS` | defined here (module-level constant, stays) |
| `_POS_GRID` | defined here (module-level constant, stays) |
| `_POS_TO_RC` | defined here (module-level constant, stays) |
| `_ENGINE_META` | defined here (module-level constant, stays) |
| `_PHASE_CATEGORIES` | defined here (module-level constant, stays) |
| `_TOOL_SDF_LABELS` | defined here (module-level constant, stays) |
| `_nearest_anchor` | defined here (used in drag → stays) |

**Module-level constants stay in `drawbraille_overlay.py`** — no Textual dep, all imported by external callers from this exact path.

---

## File size targets

| File | Before | After (Phase 4) | After (Phase 5) |
|------|--------|-----------------|-----------------|
| `drawbraille_overlay.py` | 2264 | ~680 | ~670 |
| `_color_utils.py` | — | ~60 | ~60 |
| `anim_orchestrator.py` | — | ~300 | ~310 |
| `drawbraille_renderer.py` | — | ~150 | ~150 |
| `widgets/anim_config_panel.py` | — | ~630 | ~615 |

Phase 5 net change: ~−30 lines (4 dead fields removed from cfg + panel; ~15 lines added for `_ambient_allowed` and crossfade guard).

---

## Tests

**Total: ~71 tests across 4 new files** (O-26 + R-21 + S-10 + C-14).

### `tests/tui/test_anim_orchestrator.py` (~26 tests)

All pure unit — no Textual app. `AnimOrchestrator` constructed with `MagicMock()` overlay (not `Widget.__new__`).

| ID | Test |
|----|------|
| O-01 | `get_engine` returns `DnaHelixEngine` for `animation="dna"` |
| O-02 | Same engine key → same cached instance (identity check) |
| O-03 | Different key → new instance, old dropped |
| O-04 | `get_engine` with `animation="sdf_morph"` delegates to `get_sdf_engine` |
| O-05 | `pick_carousel_candidate("thinking", ...)` returns Organic category engine |
| O-06 | `pick_carousel_candidate("tool", ...)` returns Mathematical category engine |
| O-07 | `pick_carousel_candidate("complete", ...)` returns an engine from the full `_carousel_engines` list (fallback: no phase-specific engines → full list used) |
| O-08 | `advance_carousel` returns False before interval elapses |
| O-09 | `advance_carousel` returns True after interval elapses, engine switches |
| O-10 | `apply_external_trail` returns frame_str unchanged when `trail_decay == 0` |
| O-11 | `apply_external_trail` applies TrailCanvas when `trail_decay > 0` and engine has no `_trail` |
| O-12 | `apply_external_trail` skips trail when engine already has `_trail` attr |
| O-13 | `reset()` clears `_current_engine_instance`, `_current_engine_key`, carousel state |
| O-14 | `reset()` does NOT clear `_sdf_permanently_failed` (that's `_do_hide`'s job) |
| O-15 | SDF warmup: `get_sdf_engine` returns warmup engine before baker is ready |
| O-16 | SDF permanently failed → falls back to warmup engine every call |
| O-17 | Phase-aware carousel disabled (`phase_aware_carousel=False`) → round-robin via idx |
| O-18 | Carousel crossfade: `_carousel_crossfade` instantiated on engine switch |
| O-19 | `get_carousel_engine` returns CrossfadeEngine while crossfading |
| O-20 | `get_carousel_engine` returns plain engine after crossfade blend completes |
| O-21 | Engine with `on_mount` hook → hook called once on first `get_engine` |
| O-22 | `pick_carousel_candidate` excludes `"sdf_morph"` from rotation |
| O-23 | Phase `"error"` → only Classic engines offered |
| O-24 | `pick_carousel_candidate` with empty candidate list → returns None |
| O-25 | `on_phase_signal("tool", cfg)` triggers CrossfadeEngine for phase transition |
| O-26 | `set_ambient_engine("perlin_flow")` sets `_current_engine_instance` to a new `PerlinFlowEngine` instance (not None) |

### `tests/tui/test_drawbraille_renderer.py` (~21 tests)

All pure unit — no Textual app.

| ID | Test |
|----|------|
| R-01 | `render_frame` solid color → `Text` with correct style color |
| R-02 | `render_frame` gradient=True → row styles lerp between `_resolved_color` and `_resolved_color_b` |
| R-03 | `render_frame` with `_resolved_multi_colors` non-empty → calls `_render_multi_color` |
| R-04 | `render_frame` returns None when fade-out step decrements to 0 |
| R-05 | `start_fade_out` sets `_fade_state="out"`, `_fade_step=cfg.fade_out_frames` |
| R-06 | `start_fade_in` sets `_fade_state="in"`, `_fade_step=cfg.fade_in_frames`, `_fade_alpha=1.0` |
| R-07 | `cancel_fade_out` sets `_fade_state="stable"` AND `_fade_alpha=1.0` |
| R-08 | Fade-out: color dims proportionally with step fraction |
| R-09 | Fade-in: color lerps from black to `_resolved_color` with alpha |
| R-10 | Fade-in: `_fade_state` → `"stable"` when `_fade_step` reaches 0 |
| R-11 | `resolve_colors("$accent", ...)` resolves via CSS vars (mock app) |
| R-12 | `resolve_colors("#ff0000", ...)` passes hex through unchanged |
| R-13 | `resolve_colors("auto", ...)` maps to `$accent` resolution |
| R-14 | `_render_multi_color` single-stop → uniform color on all chars |
| R-15 | `_render_multi_color` two-stop → gradient varies across columns |
| R-16 | `_render_multi_color` `hue_shift_speed > 0` → style at `t=10` differs from `t=0` |
| R-17 | `_render_multi_color` `hue_shift_speed = 0.0` → style at `t=100` equals `t=0` (static) |
| R-18 | Ambient visibility_state → applies `dim=cfg.ambient_alpha` to resolved color |
| R-19 | `_multi_color_row_buf` reused on second call (no new list allocation on same-length row) |
| R-20 | Empty frame_str → returns empty `Text` (no crash) |
| R-21 | `resolve_colors` exception (bad CSS var) → color unchanged, no exception raised |

### `tests/tui/test_anim_config_panel_split.py` (~10 tests)

Import verification + smoke tests.

| ID | Test |
|----|------|
| S-01 | `from hermes_cli.tui.drawbraille_overlay import AnimConfigPanel` works |
| S-02 | `from hermes_cli.tui.drawbraille_overlay import AnimGalleryOverlay` works |
| S-03 | `from hermes_cli.tui.drawbraille_overlay import ANIMATION_KEYS` works, is non-empty list |
| S-04 | `from hermes_cli.tui.drawbraille_overlay import ANIMATION_LABELS` works, is non-empty dict |
| S-05 | `from hermes_cli.tui.widgets.anim_config_panel import AnimConfigPanel` works |
| S-06 | `AnimConfigPanel` from both paths is the same class object |
| S-07 | `DrawbrailleOverlay` still has `_orchestrator` attr after `on_mount` |
| S-08 | `DrawbrailleOverlay` still has `_renderer` attr after `on_mount` |
| S-09 | Module-level constants (`_PRESETS`, `_POS_GRID`, `_ENGINE_META`, `ANIMATION_LABELS`) still in `drawbraille_overlay` namespace |
| S-10 | `from hermes_cli.tui.drawbraille_overlay import _GalleryPreview` works (guards against regression in existing `test_anim_overlay.py:792`) |

---

## Implementation order

0. **Phase 0** — Create `_color_utils.py` with the four color helpers. Update `drawbraille_overlay.py` to import + re-export them. Confirm no import errors.
1. **Phase 1** — Move `AnimConfigPanel` + gallery widgets to `widgets/anim_config_panel.py`. Add re-exports to `drawbraille_overlay.py`. Verify S-01–S-09 pass.
2. **Phase 2** — Extract `AnimOrchestrator` with full interface: `get_engine`, `get_sdf_engine`, `init_carousel`, `on_phase_signal`, `transition_to_active`, `set_ambient_engine`, `apply_external_trail`, `reset`. Wire `self._orchestrator` in `DrawbrailleOverlay.on_mount`. Temporarily pass `resolved_color` from overlay's own attrs. Update `show()`, `signal()`, `_transition_to_active`, `_transition_to_ambient`, `_do_hide`, `_start_anim`, `_stop_anim` to delegate. Delete dead fields `_carousel_elapsed` and `_carousel_engine_idx`. **Update existing tests** (`test_anim_overlay.py`, `test_drawbraille_overlay.py`, `test_drawbraille_v2.py`) to route field access through `ov._orchestrator.*` for any state that moved (e.g. `ov._current_engine_instance` → `ov._orchestrator._current_engine_instance`). Failure to update these will cause `AttributeError`, not assertion failure. Verify O-01–O-26 pass.
3. **Phase 3** — Extract `DrawbrailleRenderer`. Wire `self._renderer` in `DrawbrailleOverlay.on_mount`. Migrate color/fade state. Update watchers to call `self._renderer.resolve_colors(...)`. Update Phase 2 `get_engine` call site to use `self._renderer._resolved_color`. **Update existing tests** to route `_fade_state`, `_fade_alpha`, `_resolved_color`, etc. through `ov._renderer.*`. Verify R-01–R-21 pass.
4. **Phase 4** — Wire the full refactored `_tick` (orchestrator + renderer calls). Delete all moved code from `DrawbrailleOverlay`. Verify all tests pass.
5. **Phase 5** — Dead field removal + two behavioral fixes (see Phase 5 section). Verify C-01–C-14 pass.

Do NOT combine phases into one commit — each phase must leave a working, passing state.

---

## Key gotchas

- **`_color_utils.py` breaks the import cycle** — overlay imports renderer; renderer imports color utils; color utils has no app-level deps. Do NOT import color helpers from `drawbraille_overlay` in the renderer.
- **Re-export shim required**: all `from hermes_cli.tui.drawbraille_overlay import X` in services/ and app.py are lazy (inside function bodies) — work as long as `X` is importable at call time. `_resolve_color` must be re-exported from `drawbraille_overlay` even though it now lives in `_color_utils`.
- **`AnimOrchestrator` has no Textual dep** — reads `overlay._current_phase`, `overlay.animation`, `overlay.gradient` at runtime (duck-typed). No `from textual import ...` in `anim_orchestrator.py`.
- **`render_frame` takes `gradient: bool` and `hue_shift_speed: float`** — Textual reactives on the overlay, not renderer state. Pass them every call.
- **`get_engine` takes `resolved_color`/`resolved_color_b` and forwards to `get_sdf_engine` internally** — call site (overlay's `_tick`) passes `self._renderer._resolved_color`. In Phase 2 (before renderer exists), pass `self._resolved_color` directly.
- **`_sdf_permanently_failed` is a direct attr write in `_do_hide`** — `self._orchestrator._sdf_permanently_failed = False`. `reset()` does NOT touch it; O-14 verifies this. Rationale: `reset()` is called from `_stop_anim` between cycles; clearing the flag there would allow an accidental SDF retry during mid-session stop. Only a full hide (user-driven) should clear it so the next `show()` gets a fresh attempt.
- **`signal("thinking")` + ambient state: skip `on_phase_signal`** — when `event="thinking"` fires while `_visibility_state == "ambient"`, `_transition_to_active()` will install the carousel CrossfadeEngine via `transition_to_active()`. Calling `on_phase_signal()` first installs a CrossfadeEngine that `transition_to_active()` immediately overwrites. Guard in `signal()`: skip `on_phase_signal` when `event == "thinking" and _visibility_state == "ambient"`.
- **`_update_heat_and_burst` returns bool sentinel** — `True` means `_do_hide` was called; `_tick` must `return` immediately after. See `_tick` pseudo-code for the `if self._update_heat_and_burst(cfg): return` guard.
- **`cancel_fade_out()` resets BOTH `_fade_state` and `_fade_alpha`** — both must be reset for `_do_hide` to leave the renderer in clean state.
- **`init_carousel(cfg)` called unconditionally from `show()`** — handles `carousel=True` (build list) and `carousel=False` (clear list) branches internally.
- **`on_phase_signal` is a no-op for `event="token"`** — the token event updates `_current_phase` on the overlay but must not trigger a carousel engine switch.
- **`_transition_to_active` does NOT call `add_class("-visible")`** — the overlay is already visible when transitioning ambient→active.
- **`_transition_to_ambient` does NOT call `add_class("-visible")`** — same as above. The overlay was already visible in active state.
- **`_update_heat_and_burst` returns a bool** — `True` means `_do_hide` or early-return was triggered; `_tick` must `return` immediately.
- **Phase 2 + Phase 3 independently compilable** — `get_engine` accepts `resolved_color` from day 1 of Phase 2.
- **`ANIMATION_KEYS` must be defined before `AnimConfigPanel` class body** in `widgets/anim_config_panel.py`.
- **`thinking.py` imports `_ENGINES` from `drawbraille_overlay`** — already a re-export. Must stay.

---

## Phase 5 — Dead field removal + behavioral fixes

**Prerequisites:** Phase 1 (legacy functions deleted), Phase 2 (AnimOrchestrator), Phase 4 (_update_heat_and_burst extracted) must all be merged before Phase 5 tests run. Phase 5 changes are additive on top of the completed split.

**Context:** Audit of the feature set against terminal braille constraints identified three issues:
1. Four config fields are dead (stored, shown in panel, never read to change behavior)
2. Ambient mode blocks content when used with non-rail overlay positions
3. Rapid agent phase cycling (tool→thinking→tool in 2s) restarts carousel crossfades before they complete, producing visual noise

### 5A — Remove dead config fields

**Delete from `DrawbrailleOverlayCfg`:**
- `adaptive: bool = False` — shown in AnimConfigPanel toggle, never read by any engine or tick loop
- `adaptive_metric: str = "token_rate"` — never read anywhere
- `ease_in: str = "sine"` — not in `AnimParams`, no engine reads it
- `ease_out: str = "sine"` — same

**Delete from `DrawbrailleOverlay` class body:** `adaptive: reactive[bool] = reactive(False)` at line 564. No `watch_adaptive` exists (confirmed by grep), so no cascading watcher effects. No `self.adaptive = cfg.adaptive` assignment exists in `show()`, so the reactive is safe to remove without touching the sync block.

**Delete from `_cfg_from_mapping`:** corresponding 4 lines.

**Delete from `AnimConfigPanel._build_fields()`:** the `_PanelField("adaptive", ...)` entry (source line 1726).

**Delete from `_PANEL_CONFIG_KEYS`:** `"adaptive"` entry (source lines 1979 and 2294).

**Delete from `_panel_updates()` bool-coerce set:** `"adaptive"` from the set at line 2310–2311 inside `_panel_updates()`. Note: `_panel_updates()` and `_do_apply` are separate functions but both contain this set — **two separate deletion points** at lines ~2311 and ~1979 respectively. Deleting only one leaves a dead string in the set (harmless but sloppy).

**Delete from `_legacy_current_panel_cfg` and `_legacy_fields_to_dict`:** these functions are deleted entirely in Phase 1 (per Phase 1 spec: "_legacy_* noted for deletion"). If Phase 1 is already merged, no further action needed here. If not, also delete `adaptive=bool(fmap.get("adaptive", False))` from both functions at lines 2379 and 2424.

**No AnimParams changes needed** — these four fields were never in `AnimParams`.

**Confirmed NOT dead (keep):** `blend_mode`, `layer_b` (CompositeEngine), `symmetry` (mandala_bloom, rope_braid, wave_function, aurora_ribbon), `depth_cues` (rotating, thick, torus_3d, double_helix_lit), `noise_scale` (perlin_flow, fluid_field), `attractor_type` (strange_attractor), `life_seed` (conway_life), `particle_count` (flock_swarm).

### 5B — Ambient guard for non-rail positions

**Problem:** `ambient_enabled=True` at a non-rail position (center, top-right, etc.) keeps the overlay visible indefinitely between interactions, permanently covering output. Terminal braille characters are opaque — `ambient_alpha` only dims the foreground color, it does not make characters transparent.

**`_RAIL_POSITIONS`:** Module-level private constant — NOT re-exported, underscore-prefixed, no external callers:
```python
_RAIL_POSITIONS: frozenset[str] = frozenset({"rail-right", "rail-left"})
```
Matches the exact two strings used in the source rail branch (line 1476) and AnimConfigPanel position field choices.

**Add `_ambient_allowed() -> bool` to `DrawbrailleOverlay`:**
```python
def _ambient_allowed(self) -> bool:
    """Ambient idle only makes sense at rail positions — non-rail positions cover output."""
    cfg = self._cfg
    return cfg is not None and cfg.ambient_enabled and self.position in _RAIL_POSITIONS
```

`self.position` is the Textual reactive (set by `show()` from `cfg.position`). Using the reactive rather than `self._cfg.position` is correct — if the user drags the overlay from a rail position, `self.position` becomes `"custom"` and ambient is correctly suppressed.

**Wire into `_update_heat_and_burst` (Phase 4 extraction):** replace the existing three-way branch:
```python
# Before:
if cfg is not None and cfg.ambient_enabled:
    self._transition_to_ambient()
elif cfg is not None and cfg.fade_out_frames > 0:
    ...

# After:
if self._ambient_allowed():
    self._transition_to_ambient()
elif cfg is not None and cfg.fade_out_frames > 0:
    ...
```

`cfg is None` path: `_ambient_allowed()` returns `False` when `cfg is None` (explicit `cfg is not None` check inside). The `elif` branch retains its own `cfg is not None` guard. Safe.

**No config schema change** — `ambient_enabled` stays in the config. Users at rail positions get ambient; users at other positions get a fade/hide on completion. No deprecation needed.

### 5C — Rapid phase crossfade guard

**Problem:** `signal()` installs a new `CrossfadeEngine` on every phase change, overwriting any in-progress crossfade. With agent phase cycling faster than the crossfade completion time (`0.5 / phase_crossfade_speed` ticks ≈ 6 frames at default `phase_crossfade_speed=0.08`), consecutive phase changes produce a sequence of aborted crossfades that never complete. Visually: continuous noise, no stable engine.

**`CrossfadeEngine.progress` range:** `float` in `[0.0, 1.0]`. Starts at `0.0` on construction; advances by `speed` per `next_frame()` call; clamped at `1.0`. The guard runs between frames (from the event loop), so `progress` reflects the last-rendered frame's state.

**Pre-split fix location — `signal()` in `drawbraille_overlay.py`:**

Wrap the crossfade-install block (lines 910–918) in an `else` branch so that skipping the install does NOT exit `signal()` (preserving the `engine.on_signal()` forwarding at lines 924–930):

```python
# In signal() — Phase B carousel block (lines 908–918):
if cfg is not None and cfg.carousel and self._carousel_engines and event != "token":
    next_key = self._pick_carousel_candidate(event)
    if next_key and next_key != self._carousel_key:
        if (self._carousel_crossfade is not None
                and self._carousel_crossfade.progress < 0.5):
            # Crossfade in early flight — skip new install; commit carousel_idx now
            # so the completing crossfade lands on next_key instead of stale idx.
            if next_key in self._carousel_engines:
                self._carousel_idx = self._carousel_engines.index(next_key)
            self._carousel_key = next_key
            # fall through — do NOT return; engine.on_signal() must still fire
        else:
            eng_a = (self._current_engine_instance
                     or (_ENGINES.get(self._carousel_key) or _ENGINES["dna"])())
            eng_b = _ENGINES[next_key]()
            self._carousel_crossfade = CrossfadeEngine(
                eng_a, eng_b, speed=cfg.phase_crossfade_speed
            )
            self._carousel_key = next_key
            self._carousel_last_switch = time.monotonic()
```

**Why both `_carousel_idx` AND `_carousel_key` are updated on skip:** when `_get_carousel_engine` completes a crossfade (progress ≥ 1.0 at lines 1031–1034), it commits via `_current_engine_key = self._carousel_engines[self._carousel_idx]` and then overwrites `_carousel_key = _current_engine_key`. If only `_carousel_key` is updated on skip, the completing crossfade overwrites it with whatever `_carousel_idx` resolves to (the old engine). Updating both ensures convergence to `next_key` after the in-flight crossfade completes.

**Post-split — `AnimOrchestrator.on_phase_signal`:** same `else`-branch structure, same `_carousel_idx` + `_carousel_key` dual update. `on_phase_signal` is a standalone method so the fallthrough is natural (no `return` needed — just the `if/else`).

**Threshold rationale:** `< 0.5` = less than half the blend is done. At `phase_crossfade_speed=0.08`, this is the first 6 of ~12.5 frames (~0.4s at 15fps). Subsequent phase changes within 0.4s are absorbed without restarting; phase changes after the halfway point start a new crossfade from the current blend state.

---

### Phase 5 tests: `tests/tui/test_drawbraille_cleanup.py` (~14 tests)

**Test pattern for C-06/C-07/C-08/C-09/C-10:** construct `DrawbrailleOverlay` with `__new__`, set `ov._cfg = DrawbrailleOverlayCfg(ambient_enabled=True, ...)`, set `ov.position = "center"` (reactive descriptor works without mount as long as instance is constructed). For C-09/C-10, also patch `ov._do_hide` and `ov._transition_to_ambient` with `MagicMock()` before invoking `ov._update_heat_and_burst(cfg)` with `ov._completion_burst_frames = 1`.

**Test dependencies:** C-06–C-10 require Phase 4 (`_update_heat_and_burst` extracted). C-11–C-12 require Phase 2 (`AnimOrchestrator` with `on_phase_signal`). C-01–C-05 and C-13–C-14 have no split-phase dependencies.

| ID | Test |
|----|------|
| C-01 | `DrawbrailleOverlayCfg` has no `adaptive` field |
| C-02 | `DrawbrailleOverlayCfg` has no `adaptive_metric` field |
| C-03 | `DrawbrailleOverlayCfg` has no `ease_in` field |
| C-04 | `DrawbrailleOverlayCfg` has no `ease_out` field |
| C-05 | `_cfg_from_mapping({})` succeeds without `adaptive`/`ease_in`/`ease_out` keys |
| C-06 | `_ambient_allowed()` returns False when position="center" and ambient_enabled=True |
| C-07 | `_ambient_allowed()` returns True when position="rail-right" and ambient_enabled=True |
| C-08 | `_ambient_allowed()` returns False when ambient_enabled=False regardless of position |
| C-09 | Completion burst at position="center" → `_do_hide()` called (not `_transition_to_ambient`) |
| C-10 | Completion burst at position="rail-right" → `_transition_to_ambient()` called |
| C-11 | `on_phase_signal` with crossfade progress < 0.5 → skips CrossfadeEngine install, updates `_carousel_key` and `_carousel_idx` to next_key |
| C-12 | `on_phase_signal` with crossfade progress ≥ 0.5 → installs new CrossfadeEngine normally |
| C-13 | `_ambient_allowed()` returns False when `_cfg is None` |
| C-14 | `_panel_updates(fields)` bool-coerce set does not contain `"adaptive"` (call with a mock field named "adaptive" — key absent from `_PANEL_CONFIG_KEYS` → no entry in result dict) |
