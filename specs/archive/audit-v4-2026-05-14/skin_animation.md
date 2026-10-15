# v4 Skin/animation audit — survivors after Spec 22

**Date:** 2026-05-14
**Scope:** services/theme.py, theme_manager.py, animation.py, color_utils.py, drawbraille_renderer.py, drawbraille_overlay.py, anim_orchestrator.py, anim_engines/registry.py, anim_engines/__init__.py, sdf_morph.py, sdf_splash.py, character_pacer.py, tte_runner.py, widgets/tte_widget.py, _banner_data_cache.py, _banner_geo_cache.py.
**Baseline:** Spec 22 (SKN3-1..13) implemented (commit d27a70f77) on top of Spec 18.

**Counts:** HIGH=3, MED=7, LOW=4 (= 14 findings)

---

## Findings

### SKN4-1 [HIGH] Hot-reload paths bypass the new skin-consumer registry — DrawbrailleOverlay colours and sine cache stay stale

**Location:** `theme_manager.py:740-743` (`check_for_changes`) and `theme_manager.py:796-798` (`_apply_hot_reload_payload`).

**Problem:**
Spec 22 routed `apply_skin`/`apply_named_skin` through `_do_refresh_runtime_skin_consumers`, which walks `_skin_consumers` (clears `_rgb_cached`, `_get_sine_table_cached`, `_warned_sine_periods`, refreshes every `DrawbrailleOverlay._renderer`). The two hot-reload paths still call only `_animation._rgb_cached.cache_clear()  # PRF-15` and skip everything else. Result on every on-disk skin save:

  1. `_get_sine_table_cached` retains the previous palette's pre-multiplied tuples (irrelevant for sine tables, but `_warned_sine_periods` stays populated so per-skin large-period warnings never re-fire);
  2. `DrawbrailleRenderer._resolved_color*` keep the prior skin's hex — exactly the SKN3-1 bug the registry was added to fix, but only the interactive `/skin` path was wired up.

**Why it bites:**
This is the same class of failure that triggered Spec 22's SKN3-1 fix, now resurfacing on the more common edit-on-disk path. The user sees "/skin foo" repaint correctly but a live edit of `~/.hermes/skins/foo/DESIGN.md` leaves the drawbraille overlay glowing in the old palette until something else flips a reactive.

**Fix sketch:**
Factor the consumer walk out of `_do_refresh_runtime_skin_consumers` into a public `theme.refresh_all_skin_consumers()` helper, or just inline the loop:

```python
from hermes_cli.tui.services.theme import _skin_consumers
for cb in list(_skin_consumers):
    try: cb()
    except Exception: _log.warning("hot-reload consumer failed", exc_info=True)
```
Call it at the end of `check_for_changes` (event-loop thread) and `_apply_hot_reload_payload` (event-loop thread).

**Test sketch:**
Mount a `DrawbrailleOverlay` whose `color="$accent"`, patch `app.get_css_variables` to return `{"accent": "#ff0000"}`, then mutate the dict to `{"accent": "#00ff00"}` and invoke `tm._apply_hot_reload_payload(path, new_css_vars, {})`. Assert `overlay._renderer._resolved_color == "#00ff00"`.

---

### SKN4-2 [HIGH] `_apply_override_dict` calls `tm.apply()` without walking skin consumers

**Location:** `services/theme.py:247-253`.

**Problem:**
The live-override entry point (used by AnimConfigPanel previews and any `app._theme.apply_override_dict(...)` caller) does:

```python
tm._apply_overrides(overrides)
tm.apply()
```

This mutates `_css_vars` / `_component_vars`, refreshes Textual CSS, and returns. The skin-consumer registry walk is NOT invoked, so `_rgb_cached`, `_get_sine_table_cached`, the drawbraille resolved-hex cache, and the `_warned_sine_periods` set all retain prior values. Live preview shows new colours in Textual-styled widgets and stale colours in the drawbraille overlay.

**Why it bites:**
Spec 22 fixed `apply_skin` and `apply_named_skin` but missed this third entry point. The override-dict path is the one used by interactive sliders / tweak panels, so the regression is visible to the same users who exercise live skin authoring.

**Fix sketch:**
Reuse the same scheduling pattern: in `_apply_override_dict` add `self._refresh_runtime_skin_consumers()` after `tm.apply()`. Don't run the walk synchronously — keep the SVC-13 `call_after_refresh` contract.

**Test sketch:**
Construct `ThemeService` with a stub app; pre-populate `_rgb_cached` via `_rgb_cached("#ffffff")`; call `service._apply_override_dict({"vars": {"accent": "#000000"}})`; flush `call_after_refresh`; assert `_rgb_cached.cache_info().currsize == 0`.

---

### SKN4-3 [HIGH] `sdf_splash` leaves cursor hidden on early-failure paths

**Location:** `sdf_splash.py:87-105`.

**Problem:**
After Spec 22 added the `baker.failed.is_set()` and `not baker.ready.is_set()` early-return checks, those returns happen at lines 67 / 71 — BEFORE the cursor-hide ANSI at lines 87-88. Good. But the `\x1b[?25l\x1b[2J\x1b[H` write at line 87 happens BEFORE the `try:` block at line 92. If `SDFMorphEngine(...)` at line 74 raises (e.g. PIL/ImageFont OSError under a stripped-down container), or if `_baker = baker` triggers a side effect via a future SDF refactor, the cursor stays hidden for the rest of the session. There is no `finally`-guarded show-cursor write covering construction.

**Why it bites:**
The startup splash runs before Textual claims the terminal. A hidden cursor leaking into the TUI is invisible until the user types — extremely confusing UX, and the prior splash-hardening passes didn't cover this construction window.

**Fix sketch:**
Move the hide-cursor write INSIDE the `try:` block, immediately before the loop:

```python
try:
    engine = SDFMorphEngine(...)
    engine._baker = baker
    sys.stdout.write("\x1b[?25l\x1b[2J\x1b[H")
    sys.stdout.flush()
    deadline = ...
    ...
finally:
    sys.stdout.write("\x1b[?25h\x1b[2J\x1b[H")
    sys.stdout.flush()
```

**Test sketch:**
Patch `SDFMorphEngine.__init__` to raise `OSError`; capture `sys.stdout` writes; call `run_sdf_splash(cfg)`; assert the captured writes contain `\x1b[?25h` (show cursor) and do not contain a hide without a matching show.

---

### SKN4-4 [MED] Carousel engine instantiations skip `on_mount` — SKN3-6 fixed only the ambient path

**Location:** `anim_orchestrator.py:286, 333, 335, 400-401, 419-422`.

**Problem:**
Spec 22's SKN3-6 added `on_mount` to `set_ambient_engine`. The carousel paths (`get_carousel_engine` L286, `advance_carousel` L333/335, `on_phase_signal` L400-401, `transition_to_active` L419-422) still instantiate engines via `_ENGINES[key]()` without calling `on_mount`. Currently only `SDFMorphEngine` defines `on_mount`, and it is excluded from carousels (filtered in `pick_carousel_candidate`), so the bug is latent for shipped engines. But it is identical in shape to SKN3-6 — a centralisation gap the audit noted as "mirror image" — and the fix only covered one of six sites.

**Why it bites:**
Adding any future engine with `on_mount` (e.g. buffer pre-allocation, worker spawn) will silently fail when picked by the carousel. Same failure mode SKN3-6 wanted to prevent.

**Fix sketch:**
Centralise engine instantiation behind `self._make_engine(key)` that does `inst = _ENGINES[key](); if hasattr(inst, "on_mount"): inst.on_mount(self._overlay); return inst`, and route every `_ENGINES[...]()` callsite (including `set_ambient_engine`) through it.

**Test sketch:**
Register a stub engine `class S: on_mount = MagicMock()` in `_ENGINES`/`_ENGINE_META` for one test; trigger `orchestrator.advance_carousel(now, cfg)` so the stub is picked; assert `S.on_mount.called`.

---

### SKN4-5 [MED] `tte_runner.run_effect` hardcodes `tc.frame_rate = 0`, ignoring `params["_frame_rate"]`

**Location:** `tte_runner.py:418-423` vs `tte_runner.py:194-199`.

**Problem:**
`iter_frames` (TUI inline path) honours `params.get("_frame_rate", 0)` and sets `tc.frame_rate = max(0, _tc_fr)`. `run_effect` (synchronous / post-fade path) ignores the param entirely and sets `tc.frame_rate = 0`. Same `params` dict, two different behaviours depending on which entry point is used. The comment on line 423 ("disable TTE's internal sleep; producer in cli.py paces via deadline loop") explains the choice, but doing it silently means the configured `_frame_rate` knob in cli.py / skin config has no effect on the post-fade splash.

**Why it bites:**
Effects like `matrix` emit 100k+ near-identical ticks at `frame_rate=0`. With external deadline pacing this is OK for `iter_frames`, but `run_effect` uses `effect.terminal_output()` and its own loop without a deadline — so a configured `_frame_rate=8` is silently ignored and the user sees the wrong cadence.

**Fix sketch:**
Either honour `params["_frame_rate"]` symmetrically (preferred), or extract the consumer-pacing contract to a single helper so the two paths share frame-rate handling.

**Test sketch:**
Patch `effect.terminal_config` to a sentinel; call `run_effect("matrix", "x", params={"_frame_rate": 8})`; assert `tc.frame_rate == 8`, NOT 0.

---

### SKN4-6 [MED] `unregister_skin_consumer` swallows ValueError but `register` deduplicates by identity — bound-method registration is fragile across re-mounts

**Location:** `services/theme.py:31-47` + `drawbraille_overlay.py:548-585`.

**Problem:**
`DrawbrailleOverlay.on_mount` registers `self._refresh_resolved_colors_for_skin_swap` (a bound method built fresh each access). The dedup guard `cb not in _skin_consumers` works because bound-method equality compares `__self__` and `__func__`. But the registry holds a strong reference: as long as the registry retains the bound method, it pins the entire `DrawbrailleOverlay` widget (and through it the orchestrator, renderer, anim params, etc.) against GC. Unregister is `_skin_consumers.remove(cb)` and only runs from `on_unmount`. If `on_unmount` is skipped (e.g. test teardown that bypasses Textual lifecycle, or `app.exit()` that nukes the screen without unmount events), the registry retains a stale bound method forever, the widget never gets GC'd, and subsequent skin swaps re-resolve colours on the zombie widget (whose `_renderer` is detached from the app's CSS vars dict).

**Why it bites:**
Memory pin is small per-overlay, but every test that mounts a fresh `DrawbrailleOverlay` without a clean teardown adds another stale entry. Over a long REPL/test session the registry grows; skin swaps walk a list whose 2nd-Nth entries are no-ops on detached widgets.

**Fix sketch:**
Store entries via `weakref.WeakMethod`; in the walk, deref each and skip dead ones. Or move registration to a global per-class hook keyed on `app.query(DrawbrailleOverlay)` at refresh time (no registry; live DOM walk).

**Test sketch:**
Mount `DrawbrailleOverlay`, take a `weakref.ref` to it, drop the binding without calling `on_unmount`, force `gc.collect()`, assert the weakref is dead. With current code it is not.

---

### SKN4-7 [MED] Banner-geo cache key includes only `component_vars` — palette-only hot-reloads don't invalidate

**Location:** `_banner_geo_cache.py:30-66`.

**Problem:**
SKR-1 added `_hash_component_vars(component_vars)` to the geo key so same-name DESIGN.md edits invalidate cached geometry. But `component_vars` is only one of the two skin state dicts; the regular `_css_vars` (accent palette, banner_title, banner_accent, banner_dim, etc.) is NOT in the key. A skin edit that changes ONLY palette vars (typical: tweaking accent hues) doesn't bust the cache. Today this is mostly safe because geometry doesn't depend on palette — but the SKR-1 fix's intent was "any colour token change", and the implementation only covers half of the colour-token surface.

**Why it bites:**
Future banner work that introduces colour-conditional glyph widths (e.g. ASCII art tier selection based on a skin flag, accessibility high-contrast widening) will silently render the wrong glyph from cache. Same regression class as the pre-SKR-1 bug.

**Fix sketch:**
Hash a single dict `{**self._css_vars, **self._component_vars}` (or a stable digest from `theme_manager.css_variables`) instead of just component_vars. Bump `_GEO_CACHE_FORMAT_VER` to 6.

**Test sketch:**
Call `geo_cache_key(..., component_vars={"a": "#1"})` twice with identical args; assert equal. Repeat with different `_css_vars` plumbed through; assert NOT equal.

---

### SKN4-8 [MED] `_clear_rgb_cached` / `_clear_sine_table_cached` wrappers are module-level — patch.object on the lru_cache no longer fires through the registry

**Location:** `animation.py:143-159` + `services/theme.py:97-108`.

**Problem:**
The comment at L155-156 says "late-binding so patch.object on cache_clear is respected by tests". The wrappers do `_rgb_cached.cache_clear()` — a method bound to the actual `functools._lru_cache_wrapper`. `_rgb_cached` itself is the lru-cached function, which IS the wrapper object. When a test does `patch.object(animation, "_rgb_cached", MagicMock())`, the patched name is now a MagicMock, so `_clear_rgb_cached` calls `MagicMock().cache_clear()` — recorded but no actual cache to clear. This means the *real* cache is leaked across tests if a test patches `_rgb_cached`. The dual indirection was meant to fix a *different* test pattern (patching `cache_clear` itself) but introduced the new failure mode.

**Why it bites:**
Test isolation: a test that patches `_rgb_cached` to assert call counts leaves the production cache untouched. Subsequent tests in the same process inherit cached entries keyed against the previous test's (potentially stubbed) skin. Subtle flakes.

**Fix sketch:**
Either register `_rgb_cached.cache_clear` directly (let tests patch the registry list, not the function) and remove the wrappers, or document the wrapper's test-only purpose and add a CI assertion that no test patches `_rgb_cached` (only its `cache_clear` method).

**Test sketch:**
`patch.object(animation, "_rgb_cached", MagicMock())`; call `service._do_refresh_runtime_skin_consumers()`; assert real `_rgb_cached.cache_clear` was invoked — today it is not.

---

### SKN4-9 [MED] `SDFBaker._cache` FIFO eviction is not thread-safe — `bake()` mutates inside a try/except that swallows IndexError silently

**Location:** `sdf_morph.py:92-108`.

**Problem:**
SKN3-12 added FIFO eviction with `next(iter(self._cache))` + `dict.pop`. This runs inside `bake()` which is documented "Call from worker thread only". The orchestrator's `get_sdf_engine` also reads `baker.failed`/`baker.ready` from the event-loop thread, and `_render_frame` calls `self._baker.get(s.char_a)` (= `self._cache[ch]`) on the event-loop thread. If a worker bake is in progress and an eviction happens just as `_render_frame` is dereferencing the soon-to-be-evicted character, the consumer gets a `KeyError`. The outer `try: ... except Exception:` catches `Exception` in `bake` (line 106) but `_render_frame` has no such guard — the engine returns a half-rendered frame or raises into `next_frame`.

**Why it bites:**
Latent until the cache is actually filled to 96 entries (current `_TOOL_SDF_LABELS` is small, so usually fine). But `bake()` may be invoked again as text changes; the cache mutation now coexists with reader threads in a way the original `self._cache[ch] = ...` did not.

**Fix sketch:**
Either guard with `threading.Lock`, or accept the eviction-only-fires-when-cache-large invariant by capping at 192 and noting "tests must drive >192 distinct glyphs to exercise eviction". Cleaner: build a new dict and atomically swap (`self._cache = new_cache`) — single-pointer swap is atomic in CPython.

**Test sketch:**
Bake 100 distinct chars under a `threading.Event`-gated worker; from the main thread call `baker.get(ch)` for arbitrary chars in a loop; assert no KeyError races (use `pytest-stress` or 1000 trials).

---

### SKN4-10 [MED] `_register_animation_skin_consumers` is invoked from `_do_refresh_runtime_skin_consumers` — second registration is dedup'd but `_register` import is on the hot path

**Location:** `services/theme.py:102-108`.

**Problem:**
The defensive "re-register on every refresh" pattern (added because `__init__` might be bypassed in tests) does `from hermes_cli.tui import animation as _animation; _animation._register_animation_skin_consumers()` every time `_do_refresh_runtime_skin_consumers` runs. The function then does three `register_skin_consumer(...)` calls, each of which does an `if cb not in _skin_consumers` linear scan. With a populated registry (one per drawbraille overlay × 3 module-level callbacks), the scan cost is small but the import + redundant call is paid on every skin swap. The dedup guard works, but the architecture confuses "register" (idempotent setup) with "refresh" (signal). The same comment "Producers can't register at import time" suggests a real chicken-and-egg, but the chosen workaround creates a hidden invariant: the very first skin refresh in a test that bypassed `__init__` may run with consumers NOT YET registered if `_register_animation_skin_consumers` is patched out.

**Why it bites:**
Today this is OK; tomorrow a future patch swaps the order in `_do_refresh_runtime_skin_consumers` and the redundant re-register call is removed because "it's also in `__init__`" — silently regressing tests that bypass `__init__`.

**Fix sketch:**
Lift registration into `animation.__init__` module-level using a try/except guard that no-ops if `services.theme` isn't importable yet (circular-safe), or move the registry to `animation` and have `services/theme` consume it.

**Test sketch:**
Construct `ThemeService` with `__init__` bypassed (subclass + skip super); register a probe consumer; call `_do_refresh_runtime_skin_consumers`; assert probe ran. Today this works only because of the redundant re-register call.

---

### SKN4-11 [LOW] `_filter_engine_meta` runs at module-import time — adding `ENGINES` after import won't update `ENGINE_META`

**Location:** `anim_engines/registry.py:51-56` + `anim_engines/__init__.py:101-133`.

**Problem:**
`ENGINE_META = _filter_engine_meta()` evaluates eagerly at the `from .registry import ENGINE_META, PHASE_CATEGORIES` line in `__init__.py`. Later mutation of `ENGINES` (e.g. test fixtures or plugin engines registered post-import) does NOT propagate to `ENGINE_META`. `_RAW_ENGINE_META` is the only way to "rediscover" entries, but no caller uses it that way.

**Why it bites:**
Today ENGINES is frozen at import. But the orchestrator carousel filter (`pick_carousel_candidate`) reads `_ENGINE_META.get(k, {}).get("category")` — a plugin engine added to `ENGINES` after import gets no category and is silently filtered out.

**Fix sketch:**
Make `ENGINE_META` a `MappingProxy(_RAW_ENGINE_META)` and use `if k in ENGINES` at the consumer site, OR document the freeze and add an `ANIMENG-1` invariant gate that asserts `set(ENGINES) <= set(ENGINE_META)` after package import.

**Test sketch:**
Append a stub engine to `ENGINES` post-import; assert it survives `_RAW_ENGINE_META.get(...)` filtering (currently it does not appear in `_ENGINE_META`).

---

### SKN4-12 [LOW] `theme_manager._source_mtime` float field reintroduced via writes in `_apply_hot_reload_payload` is fully removed — but `_load_path`'s SKN3-3 fix re-derives the digest by re-reading the file

**Location:** `theme_manager.py:856-867`.

**Problem:**
The SKN3-3 fix is correct but does a redundant disk read: `_load_path` has already called `load_skin_full(path)` which reads the file; the SKN3-3 epilogue then does `path.read_bytes()` again to compute the digest. Two reads per load. Minor cost (sub-millisecond on warm cache), but contradicts the PRF passes' "load file bytes once" intent. Also: the inner `try/except OSError` resets `_source_mtime_ns` to 0 on stat race, which feeds back into SKN3-3's original bug (spurious next-tick reload).

**Fix sketch:**
Plumb the file bytes through `load_skin_full` (return a `(payload, raw_bytes)` tuple or accept a pre-read bytes arg), or accept the redundancy and add a comment justifying it.

**Test sketch:**
Patch `Path.read_bytes` to count calls; call `tm._load_path(path)`; assert call count is 1, not 2. Today it is 2.

---

### SKN4-13 [LOW] `CharacterPacer._warned_no_app` lives on the instance — pacer per-thread reset is impossible

**Location:** `character_pacer.py:50, 59-61, 103-107`.

**Problem:**
`_warned_no_app` is a per-instance bool flag for warn-once. When the same `CharacterPacer` is reused across long sessions (e.g. one per `StreamingCodeBlock`, persistent), it never re-warns. If a future change rebinds `self._app` from None to a real app, the next None-rebind (e.g. on app teardown) won't warn again because the flag is sticky. Symmetric to SKN3-9 (`_warned_sine_periods`): warn-once vs. warn-per-state-transition.

**Fix sketch:**
Either document that "warn-once per pacer instance is intentional", or reset `_warned_no_app = False` when `self._app` becomes non-None (the symmetric event).

**Test sketch:**
Construct pacer with `app=None`, call `feed("x")`, assert warning logged; construct fresh pacer with real app, then set `self._app = None`, call `feed("y")`; assert a NEW warning fires.

---

### SKN4-14 [LOW] `_resolve_color` `else` branch (rich.color path) caches nothing — repeated lookup of malformed values pays the Rich parser cost per frame

**Location:** `color_utils.py:91-96` + `color_utils.py:101-102`.

**Problem:**
When `app.get_css_variables()` returns a non-hex value (e.g. `"red"`, `"rgb(...)"`), `_resolve_color` falls into the `_rich_to_hex(raw)` branch, which imports rich.color and parses. No caching layer here — every drawbraille frame that touches a malformed CSS var will reparse via Rich. With Drawbraille's 15fps loop and 1-2 colour resolutions per frame, a single malformed skin var causes ~30 Rich parse calls/sec. SKN3-5 added the debug log; it did not add a cache.

**Why it bites:**
Pathological skins (rare) or test stubs that return non-hex via `get_css_variables` slow the overlay; the debug log goes to /dev/null at default verbosity, masking the cost.

**Fix sketch:**
Wrap `_rich_to_hex` in `functools.lru_cache(maxsize=64)` (raw → hex is pure for valid Rich inputs). Register the clear in `_register_animation_skin_consumers` so skin swaps still invalidate.

**Test sketch:**
Call `_resolve_color("$x", app)` twice with `app.get_css_variables()` returning `{"x": "red"}`; assert `_rich_to_hex` was called only once (mock + counter).

---

## Coverage note — verified intact (no regression)

- SKN3-1 (DrawbrailleOverlay registers `_refresh_resolved_colors_for_skin_swap` in on_mount; unregistered in on_unmount) — present at `drawbraille_overlay.py:548, 555, 584-585`. Interactive `/skin` path correct; SKN4-1 covers the hot-reload regression.
- SKN3-2 (`sdf_splash` probes `baker.failed.is_set()` and `not baker.ready.is_set()` after `bake_done.wait`) — `sdf_splash.py:62-72`.
- SKN3-3 (`_load_path` rewrites `_source_mtime_ns` after `_swap_source` zeros it) — `theme_manager.py:859-867`. See SKN4-12 for follow-up.
- SKN3-4 (`sdf_splash` reads `cfg.sdf_font_size`) — `sdf_splash.py:38, 79`.
- SKN3-5 (4-char hex branch removed from `_resolve_color`) — `color_utils.py:84`.
- SKN3-6 (`set_ambient_engine` calls `on_mount`) — `anim_orchestrator.py:440-444`. Incomplete (see SKN4-4).
- SKN3-7 (`ENGINE_META` filtered to `k in ENGINES`) — `anim_engines/registry.py:51-56`. See SKN4-11.
- SKN3-8 (`_resolved_multi_color_rgbs` cleared when `multi_color` empty) — `drawbraille_renderer.py:63-66`.
- SKN3-9 (`_warned_sine_periods.clear` registered as skin consumer) — `animation.py:159`. Interactive path only; hot-reload still leaks (SKN4-1).
- SKN3-10 (`_source_mtime` float field deleted) — `theme_manager.py:471` no longer declared; grep confirms absent except in commit message.
- SKN3-11 (`_warn_if_not_hex` message updated) — `skin_loader.py:39`.
- SKN3-12 (`SDFBaker._cache` capped at 96 via FIFO) — `sdf_morph.py:80, 99-103`. See SKN4-9 for thread-safety follow-up.
- SKN3-13 (`_apply_overrides` swallow logs override keys) — `theme_manager.py:526-531, 583-589`.

## Survivor classes

1. **Cache invalidation surface still incomplete** — SKN4-1 (hot-reload path), SKN4-2 (override-dict path). Spec 22 fixed one entry point; two more remain.
2. **Engine lifecycle centralisation** — SKN4-4 mirrors SKN3-6 across 5 carousel sites; SKN3-6 was a 1-of-6 patch.
3. **Cursor leak on early failure** — SKN4-3.
4. **Cross-thread cache mutations** — SKN4-9 (SDFBaker FIFO).
5. **Test-isolation regressions from wrapper indirection** — SKN4-8.
6. **Memory-pinning weakref gaps** — SKN4-6.
7. **Drift / dead-but-bait** — SKN4-7 (geo cache key partial), SKN4-11 (eager filter), SKN4-12 (double read), SKN4-13 (sticky warn flag), SKN4-14 (uncached rich parse).
