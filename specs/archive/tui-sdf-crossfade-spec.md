# SDF Crossfade — braille-engine warmup while SDF bakes

**Status:** Draft 1 — 2026-04-19  
**Scope:** `hermes_cli/tui/drawille_overlay.py` only.  
**Tests targeted:** ~8 new tests.

---

## 0. Problem

`SDFMorphEngine.next_frame()` returns `""` until `baker.ready` is set. Baking
takes ~0.5–2 s on first mount. During that window the overlay is visible but
blank — a dead rectangle in the corner.

The removed `sdf_splash.py` tried to fix this by pre-baking before Textual
started (wrong layer, wrong tradeoff). The right fix: show another engine while
baking runs, then crossfade to SDF once ready.

---

## 1. New config fields

Added to `DrawilleOverlayCfg` (§4 of the v2 spec):

```python
sdf_warmup_engine: str = "neural_pulse"   # braille engine shown while baking
sdf_crossfade_speed: float = 0.03         # progress/tick; 0.03 ≈ 33 ticks ≈ 2.2 s at 15fps
```

`sdf_warmup_engine` must be a key in `_ENGINES` (not `"sdf_morph"`). If the
value is invalid or `""`, fall back to `"dna"`.

`_overlay_config()` parses both with defaults shown above.

---

## 2. New DrawilleOverlay state

```python
_sdf_warmup_instance: AnimEngine | None = None   # running while baker bakes
_sdf_crossfade: CrossfadeEngine | None = None    # active during transition
_sdf_baker_was_ready: bool = False               # edge-detect: False→True triggers crossfade
```

These are plain attrs (not reactive — no watcher needed).

---

## 3. `_get_engine()` change

Current `_get_engine()` special-cases `"sdf_morph"` by delegating to
`_get_sdf_engine()`. Extend that path:

```python
def _get_engine(self) -> AnimEngine:
    key = self.animation
    if key != "sdf_morph":
        # ... existing class-ref path unchanged ...
        return self._current_engine_instance

    # ── sdf_morph path ──────────────────────────────────────────────────────
    sdf = self._get_sdf_engine(self._anim_params)   # lazy-creates + starts worker

    now_ready = sdf._baker.ready.is_set()

    # Edge: baker just became ready → install crossfade
    if now_ready and not self._sdf_baker_was_ready:
        self._sdf_baker_was_ready = True
        warmup = self._sdf_warmup_instance
        if warmup is not None:
            cfg = _overlay_config()
            self._sdf_crossfade = CrossfadeEngine(
                engine_a=warmup,
                engine_b=sdf,
                speed=cfg.sdf_crossfade_speed,
            )
            self._sdf_warmup_instance = None   # warmup handed off to crossfade
        # If warmup is None (bake finished before first tick), go straight to SDF

    # Crossfade in progress
    if self._sdf_crossfade is not None:
        if self._sdf_crossfade.progress >= 1.0:
            self._sdf_crossfade = None   # crossfade done; fall through to SDF
        else:
            return self._sdf_crossfade

    # Baker not ready yet → return warmup engine
    if not now_ready:
        if self._sdf_warmup_instance is None:
            cfg = _overlay_config()
            wkey = cfg.sdf_warmup_engine if cfg.sdf_warmup_engine in _ENGINES else "dna"
            self._sdf_warmup_instance = _ENGINES[wkey]()
        return self._sdf_warmup_instance

    # Baker ready, crossfade done → pure SDF
    return sdf
```

---

## 4. Cleanup on `hide()` and animation key change

`hide()` must reset warmup state so the next `show()` starts fresh:

```python
def hide(self, cfg: DrawilleOverlayCfg) -> None:
    # ... existing code ...
    self._sdf_warmup_instance = None
    self._sdf_crossfade = None
    self._sdf_baker_was_ready = False
```

`_get_engine()`'s existing cache-invalidation path (`_current_engine_key != key`)
already clears `_current_engine_instance`. Also reset warmup state there when
switching away from `sdf_morph`:

```python
if self._current_engine_key != key and self._current_engine_key == "sdf_morph":
    self._sdf_warmup_instance = None
    self._sdf_crossfade = None
    self._sdf_baker_was_ready = False
```

---

## 5. `_overlay_config()` additions

```python
sdf_warmup_engine=str(d.get("sdf_warmup_engine", "neural_pulse")),
sdf_crossfade_speed=float(d.get("sdf_crossfade_speed", 0.03)),
```

---

## 6. No AnimConfigPanel changes needed

`sdf_warmup_engine` and `sdf_crossfade_speed` are advanced config — not
surfaced in the panel. Users who want to tune them edit the YAML config
directly. Add to `_fields_to_dict()` / `_current_panel_cfg()` round-trip so
they survive a Save.

---

## 7. No HermesApp changes

Everything is self-contained in `DrawilleOverlay._get_engine()`. The warmup
engine runs on the same `_tick()` clock. No additional threading.

---

## 8. Test plan (~8 tests in `tests/tui/test_drawille_v2.py`)

**`TestSDFCrossfadeWarmup` (8 tests)**

```
test_get_engine_returns_warmup_before_baker_ready
    overlay.animation = "sdf_morph"; baker.ready NOT set
    → _get_engine() returns instance of warmup engine class, not SDFMorphEngine

test_get_engine_installs_crossfade_on_ready
    baker.ready set between two calls
    → second call returns CrossfadeEngine

test_get_engine_crossfade_progresses
    call _get_engine() N times while crossfade in progress
    → CrossfadeEngine.progress increases each call

test_get_engine_returns_sdf_after_crossfade_complete
    advance crossfade to progress >= 1.0
    → _get_engine() returns SDFMorphEngine directly

test_get_engine_warmup_invalid_key_falls_back_to_dna
    sdf_warmup_engine = "not_a_real_engine"
    → warmup instance is DnaHelixEngine

test_hide_resets_warmup_state
    trigger warmup, call hide(), then animation = "sdf_morph" again
    → _sdf_warmup_instance is None, _sdf_baker_was_ready is False

test_warmup_engine_returns_nonempty_frame
    warmup engine (neural_pulse) next_frame() returns non-empty str
    → not blank during bake window

test_bake_already_done_before_first_tick_skips_warmup
    baker.ready already set before any _get_engine() call
    → _get_engine() returns SDFMorphEngine directly (no warmup, no crossfade)
```

---

## 9. Implementation order

| Step | Work |
|---|---|
| 1 | Add `sdf_warmup_engine` + `sdf_crossfade_speed` to `DrawilleOverlayCfg` + `_overlay_config()` |
| 2 | Add `_sdf_warmup_instance`, `_sdf_crossfade`, `_sdf_baker_was_ready` attrs to `DrawilleOverlay` |
| 3 | Rewrite `_get_engine()` sdf_morph branch per §3 |
| 4 | Update `hide()` + key-change path per §4 |
| 5 | Extend `_fields_to_dict()` / `_current_panel_cfg()` round-trip |
| 6 | 8 new tests |

Single session, ~100 lines of change.

---

## 10. Constraints

- No new threads. Warmup runs on existing `_tick()` clock.
- `_get_sdf_engine()` remains unchanged — still lazily creates `SDFMorphEngine`
  and calls `on_mount` (starts the bake worker).
- `CrossfadeEngine` is already implemented (v2 spec Phase D). No new classes needed.
- If PIL is broken (bake raises), `sdf._baker.ready` never gets set. The warmup
  engine runs forever. This is acceptable degradation — the overlay stays alive
  showing the warmup animation rather than being blank.
