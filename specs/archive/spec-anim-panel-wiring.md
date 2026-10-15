# Animation Panel — Carousel Order + Wire Dim BG / Layer B / Blend

**Status:** IMPLEMENTED
**Date:** 2026-05-19
**Branch base:** `feat/textual-migration`
**Addresses:** user-reported AnimConfigPanel dead fields + carousel revert-to-A
**Test file:** `tests/tui/test_anim_panel_wiring.py`
**Estimated tests:** ~30

---

## Summary

The drawbraille animation subsystem has three dead config fields (`Dim BG`,
`Layer B`, `Blend`) — declared on `DrawbrailleOverlayCfg`, surfaced in
`AnimConfigPanel`, but never consumed by the renderer or orchestrator. It
also has a carousel ordering bug: the auto-switch picks the next engine
at random from the allowed pool, so users see the engine occasionally
"snap back" to a recently shown one (probability `1/(n-1)` per switch).

This spec:

1. Replaces random carousel selection with a **deterministic cyclic walk**
   over `_carousel_engines`, filtered by the active phase category. The
   user-visible behaviour becomes `A → B → C → ... → last → A → B → ...`.
2. **Wires `Dim BG`** to a full-screen scrim widget that mounts behind the
   overlay layer and dims the rest of the terminal while the overlay is
   visible.
3. **Wires `Layer B` + `Blend`** by wrapping the active engine in a
   `CompositeEngine([engine_main, engine_b], blend_mode=cfg.blend_mode)`
   inside `AnimOrchestrator.get_engine` / `get_carousel_engine` when
   `cfg.layer_b` is a non-empty key in `_ENGINES`.

All three changes live in the animation subsystem; tests cap at ~28 so
they fit a single spec.

---

## CAR-1 — Carousel cyclic order

### Problem

`hermes_cli/tui/anim_orchestrator.py:241–260` and `:314–363` pick the next
carousel engine with `random.choice(candidates)`. This means after switching
A → B, the next switch can land back on A (anywhere from `1/(n-1)` to `1/2`
probability depending on phase-category pool size), which reads as a
"snap-back" bug to the user.

```python
# anim_orchestrator.py:347-348 (advance_carousel)
others = [k for k in candidates if k != self._carousel_key] or candidates
next_key = random.choice(others)
```

```python
# anim_orchestrator.py:251-260 (pick_carousel_candidate)
candidates = [
    k for k in self._carousel_engines
    if _ENGINE_META.get(k, {}).get("category") in allowed
    and k != self._carousel_key
]
...
return random.choice(candidates) if candidates else None
```

### Fix

Add a single private helper that walks `_carousel_engines` forward from
the current `_carousel_idx`, returning the first key that passes a
caller-supplied predicate. Use it in both `advance_carousel` and
`pick_carousel_candidate`. Drop `import random` from the module.

```python
def _next_cyclic_key(self, allowed: set[str] | None) -> str | None:
    """Walk _carousel_engines forward from _carousel_idx, returning the next
    key that is in `allowed` (or any key if `allowed is None`) and is not
    equal to `_carousel_key`. Returns None if no candidate exists.

    Walks at most len(_carousel_engines) steps; idempotent on no-match.

    LOW-7 edge case: if `_carousel_key` is stale (no longer in
    `_carousel_engines` after an init_carousel rebuild), the walk still
    succeeds without crash — but the next-position counter is approximate
    because the stale `_carousel_idx` may not match `_carousel_key`'s
    actual position. `init_carousel` always runs before the first tick
    in normal lifecycles, so this should not occur in practice.
    """
    if not self._carousel_engines:
        return None
    n = len(self._carousel_engines)
    start = self._carousel_idx
    for offset in range(1, n + 1):
        idx = (start + offset) % n
        key = self._carousel_engines[idx]
        if key == self._carousel_key:
            continue
        if allowed is None or _ENGINE_META.get(key, {}).get("category") in allowed:
            return key
    return None
```

`advance_carousel`:

```python
# replace the existing block at lines 328-352 in-place with the snippet
# below. Net change: the `candidates` computation, the `others` filter,
# the `random.choice` pick, and the trailing `_carousel_key` /
# `_carousel_idx` updates all disappear; the snippet re-adds the
# index-tracking contract via `_carousel_idx = self._carousel_engines.index(next_key)`
# at the bottom, preserving the existing post-condition.
current_phase = getattr(self._overlay, "_current_phase", "thinking")

if cfg.phase_aware_carousel and current_phase in _PHASE_CATEGORIES:
    allowed = _PHASE_CATEGORIES[current_phase]
    if not allowed:
        return False  # complete: don't switch
    allowed_set: set[str] | None = set(allowed)
else:
    # phase_aware_carousel disabled, OR phase name not in PHASE_CATEGORIES.
    # In both cases we fall back to "any engine eligible" — this preserves
    # the existing unknown-phase fallback at lines 339-340 of the current
    # advance_carousel.
    allowed_set = None

next_key = self._next_cyclic_key(allowed_set)
if next_key is None:
    return False
self._carousel_key = next_key
self._carousel_idx = self._carousel_engines.index(next_key)
```

`pick_carousel_candidate` — keep lines 244–245 (the empty-list guard
`if not self._carousel_engines: return None`), then replace lines
246–260 (everything from `if cfg.phase_aware_carousel:` through the
final `return random.choice(candidates) if candidates else None`) with:

```python
if cfg.phase_aware_carousel and phase in _PHASE_CATEGORIES:
    allowed = _PHASE_CATEGORIES[phase]
    if not allowed:
        return None
    return self._next_cyclic_key(set(allowed))
return self._next_cyclic_key(None)
```

### Behaviour table

| State                                | _carousel_engines | _carousel_idx | _carousel_key | Next pick (phase=any) |
|--------------------------------------|------------------|---------------|---------------|-----------------------|
| Just initialised                     | [A, B, C, D]     | 0             | A             | B                     |
| After A→B switch                     | [A, B, C, D]     | 1             | B             | C                     |
| After last in list                   | [A, B, C, D]     | 3             | D             | A (wraps)             |
| Phase-aware, allowed = {"Mathematical"}, engines C+D are Mathematical, A+B are Organic | [A, B, C, D] | 1 | B | C |
| Phase-aware, allowed = {} (complete) | [A, B, C, D]     | 1             | B             | None (no switch)      |
| Pool size 1                          | [A]              | 0             | A             | None                  |
| Pool size 1, **unknown phase** (not in `_PHASE_CATEGORIES`) | [A] | 0 | A | None — intentional behaviour change from old code which would have `random.choice([A])` "switching" A→A (visible no-op + `_carousel_last_switch` reset) |
| Pool size N, **unknown phase**       | [A,B,C,D]        | 0             | A             | B — old code applied `or candidates` fallback that allowed self-pick when filtered list was empty; new code's `_next_cyclic_key(None)` always excludes `_carousel_key`. Behaviour strictly better. |

### Tests (CAR-1) — 10

- `test_cyclic_walk_returns_next_in_order` — engines [A,B,C,D], idx=0, key=A → returns B
- `test_cyclic_walk_wraps_to_start` — engines [A,B,C,D], idx=3, key=D → returns A
- `test_cyclic_walk_skips_current_key` — when current_key is at idx+1, helper skips it
- `test_cyclic_walk_filters_by_allowed_category` — only B matches category → returns B regardless of position
- `test_cyclic_walk_returns_none_when_no_match` — allowed empty / no engine matches → None
- `test_cyclic_walk_returns_none_for_singleton_pool` — only one engine, current_key set → None
- `test_advance_carousel_uses_cyclic_order` — drive 4 advances on a 4-engine pool, assert sequence A→B→C→D→A
- `test_advance_carousel_phase_aware_walks_within_category` — pool has 2 Organic + 2 Math; phase=thinking (Organic only) → cycles only Organic keys
- `test_pick_carousel_candidate_uses_cyclic_order` — same as advance but via pick_carousel_candidate API
- `test_carousel_no_random_import` — module-level test (NOT inside the
  class). Uses AST source parse rather than `sys.modules` introspection
  so module caching cannot mask a re-added import:

  ```python
  def test_carousel_no_random_import():
      import ast, inspect
      import hermes_cli.tui.anim_orchestrator as m
      tree = ast.parse(inspect.getsource(m))
      names: list[str] = []
      for node in ast.walk(tree):
          if isinstance(node, ast.Import):
              names.extend(a.name for a in node.names)
          elif isinstance(node, ast.ImportFrom) and node.module:
              names.append(node.module)
      assert "random" not in names, (
          "anim_orchestrator must not import random — carousel is now cyclic"
      )
  ```

---

## DBG-1 — Wire `dim_bg` to a screen scrim

### Problem

`hermes_cli/tui/drawbraille_overlay.py:459` declares `dim_bg: reactive[bool]`
and `:737` copies it from `cfg.dim_background`, but no watcher consumes it
and no CSS / widget responds. Default is `True` in `_overlay_config`, so
the panel showed an "on" toggle that did nothing.

### Fix

Add a sibling `DrawbrailleScrim` widget that:

- Is composed once at app start (sibling of `DrawbrailleOverlay`, at a
  lower z-layer).
- Has CSS `layer: dim; width: 100%; height: 100%; background: black 0%;
  display: none;`.
- Has class `--dim` that switches background to `black 40%`.
- Has class `-visible` that toggles `display: block`.

`DrawbrailleOverlay`:

- `watch_dim_bg(value: bool)` — call helper `_apply_scrim()`.
- `_apply_scrim()` — sets `--dim` on the scrim iff `self.dim_bg and self.has_class("-visible")`. Sets `-visible` on the scrim iff `self.has_class("-visible")`.
- `show()` / `_do_hide()` — call `_apply_scrim()` after toggling the
  overlay's own `-visible` class. (i.e. the scrim follows the overlay's
  visibility and the dim_bg flag, not just the flag.)
- Lookup uses `self.app.query_one(DrawbrailleScrim)` wrapped in
  `try/except NoMatches: pass  # il-ex-1-exempt: scrim optional in tests`.

App composition: scrim mounted from `app.py`'s compose tree, behind
`DrawbrailleOverlay`. Single instance per app.

```python
# drawbraille_overlay.py
# M-DBG-3 (corrected pass-2): Place DrawbrailleScrim BEFORE DrawbrailleOverlay
# for readability — `_apply_scrim()` calls `query_one(DrawbrailleScrim)` so
# the class should be visible to grep/readers immediately above its only
# caller. Python resolves names in method bodies via `globals()` at CALL
# time (not at class-definition time), so ordering is NOT technically
# required for correctness — only for clarity.

class DrawbrailleScrim(Static):
    """Full-screen dim layer behind DrawbrailleOverlay; visibility follows the
    overlay, opacity follows cfg.dim_background."""

    DEFAULT_CSS = """
    DrawbrailleScrim {
        layer: dim;
        width: 100%;
        height: 100%;
        background: black 0%;
        display: none;
    }
    DrawbrailleScrim.-visible { display: block; }
    DrawbrailleScrim.--dim    { background: black 40%; }
    """
```

L-3 note: `--dim` uses Textual's modifier-class double-hyphen convention.
The CSS selector `DrawbrailleScrim.--dim` and the Python call
`set_class(..., "--dim")` must match exactly. Do not "correct" to `-dim`
(single hyphen) — that would silently disable the dim background.

```python
# DrawbrailleOverlay
def watch_dim_bg(self, _value: bool) -> None:
    # H-DBG-2 guard: show() assigns self.dim_bg from cfg before adding
    # the `-visible` class, which would fire this watcher and call
    # _apply_scrim() with visible=False, clobbering the scrim state right
    # before show() is supposed to enable it. Skip the watcher when the
    # overlay is not currently marked visible — show()/_do_hide() always
    # call _apply_scrim() explicitly after toggling the class.
    if not self.has_class("-visible"):
        return
    self._apply_scrim()

def _apply_scrim(self) -> None:
    try:
        scrim = self.app.query_one(DrawbrailleScrim)
    except NoMatches:
        return  # il-ex-1-exempt: scrim optional in tests
    visible = self.has_class("-visible")
    scrim.set_class(visible, "-visible")
    scrim.set_class(visible and self.dim_bg, "--dim")
```

Call sites — **explicit** `_apply_scrim()` calls are required:

- in `show()`: immediately AFTER `self.add_class("-visible")` (line 773)
  and BEFORE `self._start_anim()` (line 774). The scrim toggle must
  happen before the first animation tick so the dim layer is in place
  when the first frame paints.
- in `_do_hide()`: immediately AFTER `self.remove_class("-visible")`
  (line 804) and BEFORE `self._stop_anim()` (line 805). Same reason in
  reverse — the scrim must clear before the overlay disappears.

L-DBG-4 known limitation: `show()` has an early return at lines 729–731
(`if self._renderer._fade_state == "out": start_fade_in(cfg); return`)
when called during a fade-out. That path does NOT reach the `dim_bg` reactive
assignment or the `_apply_scrim()` call, so if `dim_background` changes
between the fade-out trigger and the interrupting `show()` the scrim
will keep the previous dim state until the next clean show/hide cycle.
This pre-existing path is uncommon (user has to flip `Dim BG` mid-fade)
and is **out of scope** for this spec; documenting only.

The watcher handles **only** live config-panel flips while the overlay is
already visible; the early-out at the top makes the watcher a no-op during
`show()`'s initial reactive assignment. Border watcher unchanged.

App.py composition: add `yield DrawbrailleScrim(id="drawbraille-scrim")`
immediately **before** `yield _DO(id="drawbraille-overlay")` at
`hermes_cli/tui/app.py:933` (inside the existing import block that already
loads `DrawbrailleOverlay`, `AnimConfigPanel`, `AnimGalleryOverlay`). Add
`DrawbrailleScrim` to that import.

**Z-order** — only the TCSS rule controls layers at runtime:

1. `hermes_cli/tui/hermes.tcss:199` — change
   `layers: base overlay interrupt tooltip;` →
   `layers: base dim overlay interrupt tooltip;`.

`app.py:293` declares `LAYERS = ("default", "overlay")` on `HermesApp`,
but Textual 8.x does not read an `App.LAYERS` class attribute — verified
by `grep LAYERS` over `textual/app.py` and `textual/screen.py` (no
matches). The hermes `LAYERS` tuple is unused dead code. Optionally
update it to `("default", "dim", "overlay")` for documentation
consistency in the same commit, but it has **no runtime effect**; the
TCSS rule is load-bearing alone.

### Behaviour table

| dim_bg | overlay visible | scrim --dim class | scrim -visible class | terminal appearance |
|--------|-----------------|-------------------|----------------------|---------------------|
| off    | off             | no                | no                   | normal              |
| off    | on              | no                | yes (transparent)    | normal              |
| on     | off             | no                | no                   | normal              |
| on     | on              | yes               | yes                  | dimmed behind overlay |

### Tests (DBG-1) — 6

- `test_scrim_class_present_on_app_compose` — use a **minimal stub app** (not HermesApp) to avoid timeout/flakiness risk flagged in repo CLAUDE.md. Example:
  ```python
  class _StubApp(App):
      def compose(self): yield DrawbrailleScrim(); yield DrawbrailleOverlay()
  async def test_scrim_class_present_on_app_compose():
      async with _StubApp().run_test() as pilot:
          assert len(pilot.app.query(DrawbrailleScrim)) == 1
  ```
- `test_scrim_hidden_when_overlay_hidden` — overlay `-visible` off → scrim has neither `-visible` nor `--dim`
- `test_scrim_visible_no_dim_when_dim_bg_off` — overlay visible, dim_bg=False → scrim `-visible` but not `--dim`
- `test_scrim_visible_and_dim_when_dim_bg_on` — overlay visible, dim_bg=True → scrim has both classes
- `test_watch_dim_bg_toggles_scrim_class` — flip `overlay.dim_bg` while visible → `--dim` toggles
- `test_scrim_layer_below_overlay` — assert via `app.screen.styles.layers` (NOT `app.styles.layers` — `App` has no `.styles` attribute; the `layers:` CSS rule is on `Screen`). Tuple must contain `"dim"` strictly before `"overlay"`.

---

## LAY-1 — Wire `layer_b` + `blend_mode` via `CompositeEngine`

### Problem

`hermes_cli/tui/drawbraille_overlay.py:61` imports `CompositeEngine` from
`anim_engines`, but the symbol is never instantiated. `cfg.layer_b` and
`cfg.blend_mode` are forwarded to `_anim_params` (consumed by individual
engines for their own internal blending, e.g. carousel `CrossfadeEngine`),
but no two-engine composite is ever built. Selecting `Layer B [dna]` +
`Blend [xor]` has no visible effect on the main animation.

### Fix

In `AnimOrchestrator`, add `_layer_b_instance` and `_layer_b_key` state.
After the existing engine selection (carousel or single-engine path) in
`get_engine`, wrap the resolved engine in a `CompositeEngine` iff
`cfg.layer_b` is non-empty and present in `_ENGINES` (and is not
`sdf_morph` — same exclusion as carousel).

**M-LAY-2 — `__init__` additions** (required to avoid `AttributeError`
on the first `_maybe_layer` call):

```python
# AnimOrchestrator.__init__, alongside the existing _carousel_* state
self._layer_b_instance: object | None = None
self._layer_b_key: str = ""
```

**H-IMPORT — add `CompositeEngine` to the orchestrator's import block**.
`anim_orchestrator.py:14–23` currently imports only `CrossfadeEngine`
from `hermes_cli.tui.anim_engines`. `_maybe_layer` instantiates
`CompositeEngine`, so add it to the import or implementation will fail
with `NameError`:

```python
# anim_orchestrator.py: amend the existing import block
from hermes_cli.tui.anim_engines import (
    AnimEngine,
    AnimParams,
    CompositeEngine,   # NEW: required by LAY-1 _maybe_layer
    CrossfadeEngine,
    ENGINES as _ENGINES,
    ENGINE_META as _ENGINE_META,
    PHASE_CATEGORIES as _PHASE_CATEGORIES,
    TrailCanvas,
)
```

(Also drop `CompositeEngine` from `drawbraille_overlay.py:61`'s import if
nothing else in that file uses it — but only after LAY-1's tests confirm
the orchestrator is the sole call site. This optional cleanup is
LOW-priority and may be deferred to a follow-up.)

`get_engine` change (H-GET-1: refactor is explicit, not "unchanged"):

```python
def get_engine(self, params, cfg, resolved_color, resolved_color_b):
    # Carousel path moved here from _get_engine_base. We need the
    # _maybe_layer wrap to apply to BOTH carousel and single-engine
    # paths; if the carousel branch stayed inside _get_engine_base it
    # would return directly and skip the wrap.
    if cfg and cfg.carousel and len(self._carousel_engines) >= 2:
        base = self.get_carousel_engine(cfg)
        return self._maybe_layer(base, cfg)
    base = self._get_engine_base(params, cfg, resolved_color, resolved_color_b)
    return self._maybe_layer(base, cfg)

def _get_engine_base(self, params, cfg, resolved_color, resolved_color_b):
    # Existing body of get_engine WITH lines 119-120 REMOVED (the carousel
    # early-return has been hoisted into get_engine above). Everything
    # from line 122 (`key = cfg.animation if cfg else self._overlay.animation`)
    # onward is kept verbatim.
    ...

def _maybe_layer(self, base, cfg) -> AnimEngine:
    if cfg is None:
        return base
    layer_b = cfg.layer_b
    # Order of guards: (1) absent / unknown, (2) sdf_morph exclusion on
    # LAYER itself (sdf is too expensive to use as a secondary layer),
    # (3) self-layer skip, (4) cache + wrap.
    if not layer_b or layer_b not in _ENGINES or layer_b == "sdf_morph":
        return base
    # Self-layer skip — accounts for both single-engine and active carousel.
    active_key = (self._carousel_key
                  if (cfg.carousel and self._carousel_engines)
                  else cfg.animation)
    if layer_b == active_key:
        return base
    # Reuse a cached engine_b across frames so its internal state advances.
    if self._layer_b_key != layer_b or self._layer_b_instance is None:
        self._layer_b_instance = self._make_engine(layer_b)  # SKN4-4: on_mount handled
        self._layer_b_key = layer_b
    # cfg.blend_mode is guaranteed non-empty by DrawbrailleOverlayCfg
    # (defaults to "overlay" in the dataclass and in _cfg_from_mapping).
    # No `or "overlay"` guard needed.
    return CompositeEngine(
        [base, self._layer_b_instance],
        blend_mode=cfg.blend_mode,
    )
```

Reset hooks:

- `AnimOrchestrator.reset()` — also clear `_layer_b_instance = None`,
  `_layer_b_key = ""`.

Per-frame allocation: `CompositeEngine` is cheap (it just calls
`next_frame` on each layer and runs `_layer_frames`), so allocating a
fresh wrapper per call is acceptable. The two layers themselves are
cached. Alternative — cache the wrapper too, keyed by `(base_key, layer_b, blend_mode)`
— is deferred unless profiling flags it.

Layer-B engine must NOT be the same key as the *active* base. The check
must cover both single-engine mode and carousel mode:

```python
active_key = (self._carousel_key
              if (cfg.carousel and self._carousel_engines)
              else cfg.animation)
if layer_b == active_key:
    return base  # self-layer — skip wrap
```

Without the carousel branch, a user with `layer_b="dna"` plus `carousel=on`
would see `CompositeEngine([dna_via_carousel, dna_layer_b])` whenever the
carousel rotated onto `dna` — two ticks of the same engine on identical
`params`, doubling its visible motion. The check above silently drops the
wrap for that one rotation.

Carousel interaction: `get_carousel_engine` already returns a
`CrossfadeEngine` during crossfade. Wrapping that inside CompositeEngine
is well-defined (the crossfade just produces one frame per tick), but
double-allocation per frame is fine. Path: `get_engine` calls
`_maybe_layer(get_carousel_engine(cfg), cfg)`. Add the wrap at the single
return site in `get_engine`, after the carousel branch returns.

**SDF base + layer_b**: when `cfg.animation == "sdf_morph"` and
`cfg.layer_b` is a valid non-sdf engine, `_maybe_layer` **does wrap** —
the resulting `CompositeEngine([sdf_engine, layer_b])` lets users layer
e.g. `dna` particles over the SDF text. The exclusion is only on
*Layer B itself* being `sdf_morph` (we never composite two SDFs; SDF
baking is expensive and per-text-key). The SDF base instance is cached
by `get_sdf_engine` independent of `_maybe_layer`, so re-wrapping per
frame does NOT trigger re-baking. Pinned by
`test_layer_b_over_sdf_base_wraps`.

```python
# get_engine head
if cfg and cfg.carousel and len(self._carousel_engines) >= 2:
    base = self.get_carousel_engine(cfg)
    return self._maybe_layer(base, cfg)
```

### Behaviour table

| cfg.layer_b      | cfg.animation | cfg.blend_mode | Returned engine               |
|------------------|---------------|----------------|-------------------------------|
| `""`             | wave_function | xor            | wave_function instance        |
| `"dna"`          | wave_function | xor            | CompositeEngine([wave, dna], xor) |
| `"dna"`          | dna           | xor            | dna instance (self-layer skipped — single-engine) |
| `"dna"`          | wave_function (carousel on, currently on `dna`) | xor | dna instance (self-layer skipped — carousel) |
| `"dna"`          | wave_function (carousel on, currently on `boids`) | xor | CompositeEngine([boids, dna], xor) |
| `"boids"`        | wave_function (carousel on, crossfade `boids`→`dna` in flight, `_carousel_key`=`dna`) | xor | CompositeEngine([CrossfadeEngine(boids,dna), boids_layer_b], xor) — accepted artefact: `boids` contributes both as crossfade-A AND as layer-B during the ~1s crossfade; resolves naturally once crossfade commits and `_carousel_key` already equals `dna` ≠ `boids` (next frame the skip activates if user later sets layer_b=`dna`). Self-skip uses `_carousel_key` which points at the INCOMING engine, so layer_b=outgoing creates double-contribution for the crossfade duration only. |
| `"nonexistent"`  | wave_function | xor            | wave_function instance (key not in _ENGINES) |
| `"sdf_morph"`    | wave_function | overlay        | wave_function instance (sdf excluded) |
| `""`             | sdf_morph     | overlay        | sdf_engine (no layer) |
| `"dna"`          | sdf_morph     | overlay        | CompositeEngine([sdf_engine, dna], overlay) (LAY-3: permitted) |

### Tests (LAY-1) — 10

- `test_layer_b_empty_returns_base_engine` — cfg.layer_b="" → no wrap
- `test_layer_b_set_returns_composite` — cfg.layer_b="dna" → returned engine is CompositeEngine with [base, dna_instance]
- `test_layer_b_blend_mode_forwarded` — CompositeEngine.blend_mode matches cfg.blend_mode
- `test_layer_b_same_as_animation_skipped` — cfg.animation == cfg.layer_b, carousel off → no wrap
- `test_layer_b_same_as_carousel_key_skipped` — cfg.carousel=on, _carousel_key="dna", cfg.layer_b="dna" → no wrap (H-LAY-1)
- `test_layer_b_differs_from_carousel_key_wraps` — cfg.carousel=on, _carousel_key="boids", cfg.layer_b="dna" → CompositeEngine
- `test_layer_b_unknown_key_skipped` — cfg.layer_b="nonexistent" → no wrap
- `test_layer_b_sdf_morph_skipped` — cfg.layer_b="sdf_morph" → no wrap (matches _NON_CAROUSEL exclusion)
- `test_layer_b_over_sdf_base_wraps` — cfg.animation="sdf_morph", cfg.layer_b="dna" → CompositeEngine wraps SDF (M-LAY-3)
- `test_layer_b_instance_cached_across_calls` — call get_engine twice with same layer_b → same instance for B
- `test_layer_b_reset_clears_cache` — orchestrator.reset() → _layer_b_instance is None and _layer_b_key is ""

(Test count updated: total spec tests 28 → 30.)

---

## CAR-2 (regression guard) — Carousel last_switch reset on init

### Problem

Minor: `init_carousel` sets `_carousel_last_switch = time.monotonic()`. Correct.
Add a regression test pinning this so a future refactor doesn't drop it
(would cause an immediate switch on first tick).

### Tests (CAR-2) — 1

- `test_init_carousel_seeds_last_switch_to_now` — call init_carousel; assert `abs(orch._carousel_last_switch - time.monotonic()) < 0.5`

---

## Cross-cutting — Panel value cap

`widgets/anim_config_panel.py:349` was raised from 18 → 24 in commit `e1d6fd704`
to fit longest badge+key (`[XXX] strange_attractor`). LAY-1's `Layer B`
field is rendered via the generic cycle path (`str(f.value)[:16]`); longest
non-sdf key is `strange_attractor` (17 chars) → already truncates by 1.
Bump Layer B's cap to 20 to fit any engine key (keeps panel width).

Change `_format_field_value` in `widgets/anim_config_panel.py:343–358`.
The new `elif f.name == "layer_b"` branch MUST go INSIDE the
`if f.kind == "cycle":` block, immediately after the `animation` branch,
because `layer_b` is also a cycle field — if placed outside the cycle
guard or after the `int`/`float`/`toggle` arms it would never fire.

```python
def _format_field_value(self, f: _PanelField) -> str:
    if f.kind == "cycle":
        if f.name == "animation":
            key = str(f.value)
            cat = _ENGINE_META.get(key, {}).get("category", "")
            badge = f"[{cat[:3].upper()}] " if cat else ""
            return (badge + key)[:24]
        if f.name == "layer_b":                     # NEW: LAY-1 cross-cutting
            return str(f.value)[:20]
        return str(f.value)[:16]
    elif f.kind == "int":
        return str(f.value)
    elif f.kind == "float":
        return f"{float(f.value):.2f}"
    elif f.kind == "toggle":
        return "on" if f.value else "off"
    else:  # color
        return str(f.value)[:12]
```

### Tests (cross-cutting) — 3

- `test_layer_b_field_cap_fits_longest_key` — set value to "strange_attractor"; format returns full string (17 chars), not truncated
- `test_animation_field_cap_unchanged` — focused animation row still caps at 24 (regression of `e1d6fd704`)
- `test_other_cycle_fields_cap_unchanged` — non-animation, non-layer_b cycle fields still cap at 16

---

## Implementation order

1. **CAR-1** first — pure refactor of `anim_orchestrator.py`, no other-file deps. Lowest risk.
2. **CAR-2** — single test, pins existing behaviour. Trivial.
3. **DBG-1** — adds new widget + CSS layer + app compose change. Self-contained.
4. **LAY-1** — last because it depends on existing `CompositeEngine` (already
   imported); also requires `reset()` change which is touched by tests for
   the other issues, so ordering avoids merge churn.
5. **Cross-cutting panel-cap** — one-line in `_format_field_value`, mergeable
   anywhere; group with LAY-1.

---

## Test file layout

```python
# tests/tui/test_anim_panel_wiring.py

def test_carousel_no_random_import(): ...   # 1 module-level test (L-2: moved out of class)

class TestCAR1CarouselCycle:        # 9 tests (test_carousel_no_random_import moved out)
class TestCAR2InitLastSwitch:       # 1 test
class TestDBG1Scrim:                # 6 tests
class TestLAY1Composite:            # 10 tests (LAY-1 extended for H-LAY-1 + M-LAY-3)
class TestPanelValueCaps:           # 3 tests
# Total: 30 tests
```

Use targeted mocks: `types.SimpleNamespace` for cfg, stub `AnimEngine`
classes for `_carousel_engines` pool, `_FakeApp` exposing `query_one`
for scrim tests. No full app run except `test_scrim_class_present_on_app_compose`
which uses `pilot` to mount the real app.

---

## Out of scope

- Touching `CrossfadeEngine` semantics (working as designed).
- Phase-category routing table changes (`PHASE_CATEGORIES`) — still random
  within category after CAR-1; user did not request reordering categories.
- Removing `random` import from anywhere except `anim_orchestrator.py`
  (other files may legitimately use it).
- Adding "shuffle" toggle to carousel (deterministic-only per user ask:
  "A → B → C → ... → A").
- New blend modes (`overlay`, `additive`, `xor`, `dissolve` are existing
  set in `_layer_frames`; not extended here).

---

## Open questions

None — flagged inline if any surface during review.
