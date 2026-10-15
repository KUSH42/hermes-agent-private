# TUI Deep Audit v3 — Skin / Animation / TTE / Banner slice

**Date:** 2026-05-14
**Scope:** animation.py, anim_engines/, anim_orchestrator.py, tte_runner.py, _tte_cache.py, skin_loader.py, theme_manager.py, services/theme.py, _color_utils.py, build_skin_vars.py, sdf_morph.py, sdf_splash.py, braille_canvas.py, drawbraille_renderer.py, drawbraille_overlay.py, character_pacer.py, _banner_data_cache.py, _banner_geo_cache.py
**Baseline:** Spec 12 (skin correctness + drift gates) + Spec 18 (SKN2-1..21) implemented; polish/animation PR landed.
**Pass result:** 13 findings. SKN2-1, SKN2-2, SKN2-3, SKN2-7, SKN2-11, SKN2-16, SKN2-20, SKN2-21 verified intact. Survivors below.

---

## SKN3-1 [HIGH] Interactive skin swap doesn't refresh `DrawbrailleRenderer` cached resolved colours

**Location:** `services/theme.py:69-139` (`_do_refresh_runtime_skin_consumers`) and `drawbraille_renderer.py:43-64` (`DrawbrailleRenderer.resolve_colors`).

**Problem:**
`DrawbrailleRenderer` caches the resolved hex strings (`_resolved_color`, `_resolved_color_b`, `_resolved_multi_colors`, `_resolved_multi_color_rgbs`) at mount time and whenever a reactive `color`/`color_b`/`multi_color` reactive *value* changes (`drawbraille_overlay.py:585-604`). On an interactive `apply_skin`/`apply_named_skin`, the reactive *values* stay the same — they hold strings like `"$drawbraille-fg"`, `"$accent"` that are CSS-var references. Only the underlying CSS variable's hex moves. `_do_refresh_runtime_skin_consumers` calls `_animation._rgb_cached.cache_clear()` and `overlay._orchestrator.reset_sdf_failure()` but does NOT re-invoke `overlay._renderer.resolve_colors(...)`. The renderer keeps painting with the old skin's hex strings until the user manually changes a reactive (e.g. opens AnimConfigPanel).

**Why it bites:**
Companion to SKN2-2. SKN2-2 cleared the *parsing* cache; this leaves the *resolution* cache stale. Drawbraille overlay is the most-visible skinned widget; the bug is observable as "agent activity glyph still glows in old palette after `/skin <name>`".

**Fix sketch:**
In `_do_refresh_runtime_skin_consumers`, after the `reset_sdf_failure()` call, also `overlay._renderer.resolve_colors(overlay.color, overlay.color_b, overlay.multi_color, self.app)`.

**Test sketch:**
Construct a `DrawbrailleOverlay` whose `color = "$accent"`; patch `app.get_css_variables` to return `{"accent": "#ff0000"}`; mount, assert `_renderer._resolved_color == "#ff0000"`. Update css_vars stub to `{"accent": "#00ff00"}`; call `ThemeService._do_refresh_runtime_skin_consumers()`; assert `_renderer._resolved_color == "#00ff00"`.

---

## SKN3-2 [HIGH] `sdf_splash` ignores `baker.failed` after wait — silently shows blank splash

**Location:** `sdf_splash.py:38-72`.

**Problem:**
`SDFBaker(font_size=96)` constructs with default `timeout_s=5.0`. The outer `bake_done.wait(timeout=_bake_timeout)` (default 10s) is therefore strictly looser than the baker's internal deadline. When glyph baking exceeds 5 s, `SDFBaker.bake` catches its own `TimeoutError`, calls `self.failed.set()`, and returns WITHOUT setting `self.ready`. The `_bake` wrapper's `finally` block runs `bake_done.set()`. Main thread sees `bake_done.wait()` succeed, `bake_exc == []` (the inner `bake` swallowed the exception), and proceeds to construct `SDFMorphEngine` and inject the baker. `engine.tick()` checks `baker.ready.is_set()` — False — and returns `None` for every frame. The splash loop renders nothing for the full `total_duration_s` before falling through to clear-screen.

**Why it bites:**
Worst case is 5 seconds of black screen on slow-FS / cold-cache startup with no log explaining why. The 10s outer timeout was meant to catch a stuck baker, but the 5s inner timeout consumes the failure first.

**Fix sketch:**
After `bake_done.wait` succeeds and the `bake_exc` check, also probe `baker.failed.is_set()`. If failed, log and return. Or unify: pass `_bake_timeout` into `SDFBaker(timeout_s=_bake_timeout)` so the two deadlines agree.

**Test sketch:**
Patch `SDFBaker.bake` to set `self.failed` and return without setting `self.ready`. Call `run_sdf_splash(cfg)` with a minimal cfg. Assert the splash exits within ~bake_done.set latency, and that no frame writes hit stdout (capture sys.stdout). Assert a warning is logged.

---

## SKN3-3 [HIGH] `_load_path` resets `_source_mtime_ns` to 0 → next watcher tick triggers spurious reload

**Location:** `theme_manager.py:478-486` (`_swap_source`) + `836-852` (`_load_path`).

**Problem:**
`_load_path` ends with `self._swap_source(path)` (zeros `_source_mtime_ns`) and then sets `_source_mtime = path.stat().st_mtime` (the unused float field). It never writes `_source_mtime_ns` back to the post-load stat. On the next watcher poll (`_is_changed` line 700-702), `stat.st_mtime_ns > 0` is always True, so the watcher does an unnecessary sha256 + load cycle. The redundant reload also re-fires `_apply_hot_reload_payload`, re-clears `_rgb_cached`, and re-invokes `apply()` → `refresh_css()` — a visible second-frame flicker on cold startup.

**Why it bites:**
SKN2-16 fixed the *failure* case but left the *success* case still resetting ns. Same class of bug, different side: instead of suppressing reloads forever, it now causes one extra reload per startup. The hot-reload code path also stores `_source_mtime` (float) inconsistently — `check_for_changes` ignores it, the watcher loop ignores it, only `load_skin`/`_apply_hot_reload_payload`/`_load_path` write it. Dead field.

**Fix sketch:**
At the end of `_load_path` add `self._source_mtime_ns = path.stat().st_mtime_ns`. Optionally drop the `_source_mtime` float field entirely; nothing reads it.

**Test sketch:**
Construct a `ThemeManager`; call `_load_path(skin)` with a valid skin file; assert `_source_mtime_ns == skin.stat().st_mtime_ns`. Call `_is_changed(skin)` immediately after — expect False (no spurious reload).

---

## SKN3-4 [MED] `sdf_splash` hard-codes `SDFBaker(font_size=96)` ignoring `cfg.sdf_font_size`

**Location:** `sdf_splash.py:38`.

**Problem:**
The standalone splash baker uses literal `font_size=96` while the inline `SDFMorphEngine` honours `params.sdf_font_size` (`sdf_morph.py:218`). Users who set `sdf_font_size: 64` in config get the configured size during agent runtime, but the startup splash always renders at 96. Symptom: glyphs jump-cut size when the splash hands off.

**Fix sketch:**
`_font = int(getattr(cfg, "sdf_font_size", 96))`; pass to `SDFBaker(font_size=_font)` and `SDFMorphEngine(..., font_size=_font, ...)`.

**Test sketch:**
Patch `SDFBaker.__init__` to record the `font_size` kwarg; build cfg with `sdf_font_size=64`; call `run_sdf_splash(cfg)`; assert recorded kwarg is 64.

---

## SKN3-5 [MED] `_color_utils._resolve_color` 4-char `#RGB` path is dead, masks the real failure

**Location:** `_color_utils.py:77-85`.

**Problem:**
After SKN2-17 made `_HEX_RE` strict (7 or 9 chars only), the skin validator rejects `#abc` shorthand before any value reaches `_resolve_color`. So the `len(raw) == 4` branch + `_expand_short_hex` is unreachable from a validated skin. However the `if raw and raw.startswith("#") and len(raw) in (4, 7, 9):` guard still lets length-4 through *only when validation was bypassed* (e.g. `apply_skin` with a raw dict, or `_apply_override_dict`). If a length-3 (`"#ab"`) or length-5 reaches us — not a validated value but possible via an override — the elif/else falls to `_rich_to_hex(raw)` which returns the cyan fallback silently. Length-4 succeeds via the shorthand path. The asymmetry is brittle and the dead branch hides intent.

**Fix sketch:**
Either: (a) drop the `len == 4` branch and let unrecognised lengths fail loudly, or (b) keep it but log when the shorthand path is taken to surface unvalidated input. Pick (a) — `_expand_short_hex` is unreachable from validated paths, and a hot-path conditional that's dead is worse than a cleanup.

**Test sketch:**
Patch `app.get_css_variables` to return `{"x": "#ab"}` (length-3, post-strip); call `_resolve_color("$x", app)`; assert returns `_DRAWBRAILLE_FALLBACK` and a log was emitted.

---

## SKN3-6 [MED] `set_ambient_engine` instantiates without `on_mount` — bypasses engine setup

**Location:** `anim_orchestrator.py:428-437`.

**Problem:**
`set_ambient_engine(key)` does `_ENGINES[key]()` and assigns to `_current_engine_instance` but does NOT call `on_mount(self._overlay)` on the new instance. The non-ambient path in `get_engine` (line 118) DOES call `on_mount` for engines that have one. Currently only `SDFMorphEngine` overrides `on_mount` and it is filtered out of ambient (Premium category), so the bug is latent. But the API contract drift means any future engine that needs `on_mount` (e.g. to pre-allocate buffers, start workers) will silently fail when used as the ambient engine.

**Why it bites:**
Mirror image of SKN2-14: SKN2-14 routed the ambient guard through `set_ambient_engine`, increasing centralisation; but `set_ambient_engine` itself drops `on_mount`. The centralisation rescue is incomplete.

**Fix sketch:**
In `set_ambient_engine` after `self._current_engine_instance = _ENGINES[key]()`, add `if hasattr(self._current_engine_instance, "on_mount"): self._current_engine_instance.on_mount(self._overlay)`. Match `get_engine`'s pattern.

**Test sketch:**
Define a stub engine class with `on_mount = MagicMock()` and register temporarily in `_ENGINES`; call `orchestrator.set_ambient_engine("stub")`; assert `on_mount` was called once with the overlay.

---

## SKN3-7 [MED] `ENGINE_META` has `sdf_morph` entry; `ENGINES` does not — pick_carousel_candidate filter is asymmetric

**Location:** `anim_engines/registry.py:43` + `anim_engines/__init__.py:101` + `anim_orchestrator.py:215-236`.

**Problem:**
SKN2-13 filtered `ANIMATION_LABELS` to keys in `ENGINES`, but `ENGINE_META` still has a `sdf_morph` entry (category "Premium"). `pick_carousel_candidate` filters by `_ENGINE_META.get(k, {}).get("category") in allowed` AND `k != "sdf_morph"`. The defensive `k != "sdf_morph"` guard is the only thing keeping a `sdf_morph` candidate from being returned. If a future refactor adds a Premium-allowed phase (today none), the guard becomes load-bearing. Risk: `_ENGINES[next_key]()` would KeyError because `sdf_morph` is not in `ENGINES`.

**Fix sketch:**
Either filter `ENGINE_META` the same way (`{k: v for k, v in ENGINE_META.items() if k in ENGINES}`) — mirror SKN2-13's option A — or drop the `k != "sdf_morph"` defensive guards in favour of a single `k in _ENGINES` check.

**Test sketch:**
Monkeypatch `_PHASE_CATEGORIES["test"] = ["Premium"]` and call `pick_carousel_candidate("test", cfg_with_phase_aware=True)`; assert returned key is in `_ENGINES.keys()` or None.

---

## SKN3-8 [MED] `_resolved_multi_color_rgbs` not cleared when `multi_color` shrinks to empty

**Location:** `drawbraille_renderer.py:57-62, 165-179`.

**Problem:**
`resolve_colors` always rebuilds `_resolved_multi_colors = [_resolve_color(c, app) for c in multi_color]` and `_resolved_multi_color_rgbs` similarly. If a caller toggles `multi_color = []`, both lists become empty — that branch is handled correctly. But `_render_multi_color` is gated on `if self._resolved_multi_colors:` at the caller (`render_frame:141`), so empty list short-circuits. OK so far. However `_multi_color_row_buf` (line 36 — a per-row scratch list reused across frames) is NEVER cleared on `multi_color` toggle. After a long N-stop session followed by toggle-off, the buffer retains a stale large list until the next multi-color session reuses it (and reallocates only if `len != row_len`). Memory pinning is small (≤ row_len strings) but the contract is foggy.

**Fix sketch:**
In `resolve_colors`, when `multi_color` is empty also set `self._multi_color_row_buf = []`. Defensive only.

**Test sketch:**
Set multi_color to 8 entries, render once; assert `_multi_color_row_buf` non-empty. Call `resolve_colors(...., multi_color=[])`; assert `_multi_color_row_buf == []`.

---

## SKN3-9 [MED] `_get_sine_table_cached.cache_clear()` doesn't reset `_warned_sine_periods`

**Location:** `animation.py:111, 133-135, 137`.

**Problem:**
`_warned_sine_periods: set[int]` is a module-level dedup set for the "unusually large period" warning. After a skin swap clears `_get_sine_table_cached`, the same period values feeding fresh `_get_sine_table_cached` calls won't re-warn because `_warned_sine_periods` retains them. Minor: the warning is debugging signal — a deliberate "warn-once per process" is also defensible.

**Why it bites:**
Only an issue if the warning is regression-relevant. Today nothing checks `_warned_sine_periods`. Treat as "documented behavior or clear when caching clears". 

**Fix sketch:**
Either move the warning to a side helper that doesn't use module state, or in `services/theme.py:_do_refresh_runtime_skin_consumers` add `_animation._warned_sine_periods.clear()`. Pick the latter to preserve warn-on-skin-change semantics.

**Test sketch:**
Pre-populate `_warned_sine_periods`; call `_do_refresh_runtime_skin_consumers`; assert the set is empty.

---

## SKN3-10 [MED] `theme_manager._source_mtime` float field is write-only / dead

**Location:** `theme_manager.py:471, 645, 648, 787, 852`.

**Problem:**
`_source_mtime` (float, distinct from `_source_mtime_ns`) is written at 4 sites and read at zero. `_is_changed`/`check_for_changes` consult only `_source_mtime_ns`. The float is leftover from the pre-ns API and is bug-bait: a future maintainer might "fix" `_is_changed` to read the float, regressing to second-precision and missing same-second writes.

**Fix sketch:**
Delete the field and the four assignments. Update docstrings.

**Test sketch:**
Source-grep gate (new test): assert `"_source_mtime"` substring not present in `theme_manager.py` except inside the ns-suffixed `_source_mtime_ns` name (compile a regex `\b_source_mtime\b(?!_ns)`).

---

## SKN3-11 [LOW] `_warn_if_not_hex` no longer accepts 3-char shorthand — but no public docstring update

**Location:** `skin_loader.py:23-41`.

**Problem:**
SKN2-17 unified `_HEX_RE` to `^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$` (7 or 9 chars). The function's docstring still says "expected #RGB / #RRGGBB / #RRGGBBAA" (line 39). Users with `#abc` shorthand in legacy YAML now get warned but the docstring promises support.

**Fix sketch:**
Update line 39 message to drop `#RGB`. Alternatively, document the policy change in the module docstring and the warning string.

**Test sketch:**
Assert `_warn_if_not_hex("k", "#abc")` produces a warning, and that the warning message does NOT contain `#RGB`.

---

## SKN3-12 [LOW] `SDFBaker._cache` not bounded — long-running session with `sdf_text` cycling can grow unbounded

**Location:** `sdf_morph.py:85, 95-98`.

**Problem:**
`self._cache: dict[str, np.ndarray] = {}` is populated by `bake(chars)` for each unique character. `sdf_text` is rebound via `signal()`/`show()` to phase labels like "thinking", "reading", "writing", etc. — small alphabet. But every distinct character ever baked is retained for the lifetime of the engine (which is reused across show/hide cycles via `orchestrator._sdf_engine` until `reset()`). On a session that cycles many texts via `_TOOL_SDF_LABELS` plus user-set `sdf_text`, the cache grows. Each SDF is `res*res*4 bytes` = 128² × 4 = 64 KiB; 50 distinct chars = ~3 MiB. Not catastrophic, but no eviction policy.

**Fix sketch:**
Bound to LRU(maxsize=64) or clear on `set_ambient_engine`/skin swap. Or document the policy.

**Test sketch:**
Bake 70 distinct chars; assert `_cache` size <= 64 (or whatever the chosen cap is).

---

## SKN3-13 [LOW] `_apply_overrides` `_log.debug` swallow has no source attribution

**Location:** `theme_manager.py:526-530`.

**Problem:**
SKN2-18 changed the swallow from silent `pass` to `_log.debug(... exc_info=True)`. Good. But the path that produces the failure (`_apply_overrides(overrides)` where `overrides` came from `read_skin_overrides()`) doesn't surface which file the overrides came from. When the debug log fires, the user has to know to enable debug AND know which config layer's overrides are at fault.

**Fix sketch:**
Bubble the source path into the log message: change `_log.debug("[THEME] skin_overrides apply failed — overrides discarded", exc_info=True)` to include `read_skin_overrides`'s source path if available.

**Test sketch:**
Patch `_apply_overrides` to raise; patch `read_skin_overrides` to return `{}` from `Path("/test/config.yaml")` (record source somehow); assert the log message contains the path.

---

## Coverage note

**Verified intact (no regression):**
- SKN2-1 sine-table clamp before cache key (`animation.py:114-138`) — `_get_sine_table` shim + `_get_sine_table_cached`; `shimmer_text` uses `_clamped_period` for both lookup and modulo. Tests would: call period=3000 then 2048 and assert identity via cache hit.
- SKN2-2 `apply_skin`/`apply_named_skin` cache clear (`services/theme.py:75-77`) — both `_rgb_cached` and `_get_sine_table_cached` cleared at start of `_do_refresh_runtime_skin_consumers`.
- SKN2-3 8-char alpha hex stripped in `_resolve_color` (`_color_utils.py:77-85`).
- SKN2-7 `tool-header-max-gap` deleted (grep confirms absent from `theme_manager.py`, `hermes.tcss`).
- SKN2-11 `$drawbraille-fg` no longer in `hermes.tcss` ($drawbraille-canvas-color remains, correctly).
- SKN2-13 `ANIMATION_LABELS` filtered through `ENGINES`.
- SKN2-16 mtime stored only on success in `check_for_changes` (`theme_manager.py:728-738`).
- SKN2-17 single `_HEX_RE` definition in `skin_loader.py:26` imported by `theme_manager.py:93`.
- SKN2-19 `_scan_tcss_var_usage_typos` added to `_check_drift` (`build_skin_vars.py:658, 741`).
- SKN2-20 `CrossfadeEngine` `_CROSSFADE_EPSILON` short-circuit (`_composite.py:46-50`).
- SKN2-21 `gc_banner_data_cache` *.json TTL expiry pass.

**Survivor classes:**
1. *Skin-swap cache invalidation* — `_rgb_cached` and sine-table caches are cleared, but the consumer with its own resolved-hex cache (DrawbrailleRenderer) is not refreshed (SKN3-1).
2. *Watcher/timer mtime asymmetry* — SKN2-16 fixed the failure path; SKN3-3 surfaces the success path's spurious-reload counterpart.
3. *Standalone splash drift* — sdf_splash diverged from inline sdf_morph (SKN3-2, SKN3-4).
4. *Centralisation gaps* — `set_ambient_engine` skips on_mount (SKN3-6); ENGINE_META not filtered (SKN3-7); _multi_color_row_buf retained (SKN3-8).
5. *Dead-but-bait fields and branches* — `_source_mtime` float (SKN3-10); `_color_utils` 4-char hex branch (SKN3-5); docstring drift (SKN3-11).
6. *Memory hygiene* — `SDFBaker._cache` unbounded (SKN3-12); `_warned_sine_periods` not cleared on skin swap (SKN3-9).

**Out of scope but observed:**
- `_TTE_MODS` module memo is correctly bounded (~40 unique module paths).
- `_noise_grid` lru_cache is invalidated on resize and unmount (PRF-3 holds).
- `_banner_data_cache`/`_banner_geo_cache` mtime fingerprints and TTL gates are well-formed.
- `AnimationClock.tick` lag warning path is sound; PRF2-5 fix correctly uses `pop(.., None)` default.
- `CharacterPacer` SKN2-8 reset on idle/not-due ticks is correct; weakref.proxy path with TypeError fallback is well-handled.

**Total: 3 HIGH · 7 MED · 3 LOW = 13 findings.**
