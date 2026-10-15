# v5 Skin / animation / TTE audit — survivors after Specs 22, 28, ANM2, SKN2

**Date:** 2026-05-15
**Branch:** `feat/textual-migration` @ `28028b57b`
**Scope:** `skin_loader.py`, `theme_manager.py`, `build_skin_vars.py`, `anim_engines/`, `anim_orchestrator.py`, `animation.py`, `tte_runner.py`, `_tte_cache.py`, `sdf_morph.py`, `sdf_splash.py`, `drawbraille_*`, `braille_canvas.py`, `character_pacer.py`, `color_utils.py`, `_banner_data_cache.py`, `_banner_geo_cache.py`, `hermes.tcss`, skins.
**Baseline:** Spec 28 (SKN4-1..14, commit `bff862e4c`) + SPEC-ANM2 (`392635a8f`) + SKN2 registry (`99cf573b2`).

**Counts:** HIGH=3, MED=8, LOW=5 — **16 findings**.

---

## Findings

### SKN5-1 [HIGH] DrawbrailleOverlay never reacts to mid-session reduced-motion toggle — animation keeps running

**Location:** `hermes_cli/tui/drawbraille_overlay.py:909-931` (no `on_reduced_motion_changed` handler) and `hermes_cli/tui/services/motion.py:80-99`.

**Problem:**
`MotionService.set_reduced_motion()` posts a `ReducedMotionChanged` message and is the single chokepoint reached by `/anim motion on`. The current subscribers are `widgets/renderers.py:559` and `widgets/nameplate.py:241`. **DrawbrailleOverlay subscribes to nothing.** Its `_start_anim` checks `should_animate(_Ch.DRAWBRAILLE, _Ti.AMBIENT)` once at start (L912-916), but once subscribed to `AnimationClock`, it ticks until `_stop_anim` is invoked from `hide()` / `on_unmount()` / `_do_hide()`. The user toggling `/anim motion on` while the agent is mid-thinking sees the spinner go quiet, the nameplate decrypt animation stop — and the drawbraille overlay continue to burn cycles at 15 fps. PulseMixin (`animation.py:483-505`) has the same shape: gates on start, never on the bus.

**Why it bites:**
SKN2-13's "single chokepoint" promise is half-realised: the chokepoint exists and the policy flag flips, but the highest-cost ambient consumer doesn't listen to the message it sets. Users with photosensitive-trigger workflows toggle `/anim motion on` expecting **all** animation to stop; the SDF / dna / matrix-rain frame loop ignores the toggle.

**Fix sketch:**
Add `on_reduced_motion_changed(self, message: ReducedMotionChanged)` to `DrawbrailleOverlay` that calls `self._stop_anim()` when `message.enabled` and re-evaluates `_start_anim()` when False. Repeat for PulseMixin via `__init_subclass__` mixin hook, or add a `_motion_listeners` registry in MotionService that pings registered widgets in `set_reduced_motion`.

**Test sketch:**
Mount an overlay, call `app.motion.set_reduced_motion(True)`, pump message loop, assert `overlay._anim_handle is None`. Re-toggle False, assert handle re-acquired.

---

### SKN5-2 [HIGH] `_apply_overrides` emergency-fallback path bypasses skin-consumer registry — stale drawbraille hex across config reload

**Location:** `hermes_cli/tui/theme_manager.py:619-637` (emergency fallback in `load_with_fallback`).

**Problem:**
SKN4-2 wired `_refresh_runtime_skin_consumers` into `services/theme.py:_apply_override_dict`, and SKN4-1 wired it into `check_for_changes` / `_apply_hot_reload_payload`. **Emergency fallback in `theme_manager.load_with_fallback` still calls `self._apply_overrides(overrides)` (L625) without any consumer walk and without `apply()`** — and when the configured/bundled skin both fail, this is the final pre-app skin state. Any pre-existing `_rgb_cached` entry from a prior config-reload session survives. The path is rare (corrupt skin + missing bundled default) but the same code is also reached when `_apply_overrides` raises during the normal `load()` epilogue (theme_manager L564) — the `except SkinValidationError: raise` at L562-563 means SkinValidationError fully unwinds, but a generic Exception falls into the L567 swallow which silently leaves `_component_vars` partially mutated and **no consumer refresh**.

**Why it bites:**
Same regression class SKN4-2 was supposed to fix. The third entry point (`_apply_overrides` invoked from a non-service-layer caller) still leaks. Once `_apply_overrides` mutates `_component_vars` mid-failure, the next drawbraille frame reads CSS via `app.get_css_variables()` (which reflects new component_vars) but `_resolved_color*` and `_rgb_cached` retain prior hexes.

**Fix sketch:**
Move the consumer walk to a `ThemeManager._notify_consumers()` helper invoked from every code path that mutates `_css_vars`/`_component_vars`. Better: take services/theme's `refresh_skin_consumers` import to `theme_manager.apply()` so anyone calling `apply()` gets the walk for free.

**Test sketch:**
Pre-populate `_animation._rgb_cached("#abcdef")`. Force `read_skin_overrides()` to raise after `_apply_overrides` partial mutation. Then call `load_with_fallback(...)`. Assert `_rgb_cached.cache_info().currsize == 0`.

---

### SKN5-3 [HIGH] `_LiveEngineMeta.__len__` not overridden — `len(ENGINE_META)` always returns 0; `bool(ENGINE_META)` is False

**Location:** `hermes_cli/tui/anim_engines/registry.py:66-87`.

**Problem:**
SKN4-11 made `ENGINE_META` a live view by subclassing `dict` and overriding `__getitem__`, `get`, `__contains__`, `__iter__`. The wrapper's underlying `dict` is never populated; it stays empty. `__len__` is **not** overridden, so `len(ENGINE_META)` returns `len(super())` → 0, and `bool(ENGINE_META)` → False. Today's callsites only use `.get(k, {}).get("category")` and `k in ENGINE_META`, but two future hazards exist:

1. `len(_ENGINE_META) > 0` guards in tests or plugin loaders return False and skip work.
2. `if _ENGINE_META:` becomes a stealth disable switch — code that worked when the static dict was non-empty silently no-ops after the SKN4-11 refactor.

The `__iter__` override yields `_RAW_ENGINE_META` keys filtered by `ENGINES` membership; `list(ENGINE_META)` works, but `dict(ENGINE_META)` calls `__iter__` then `__getitem__` per key — fine — yet still leaves the wrapper's `__len__` at 0 in the result's namespace if anyone re-wraps.

**Why it bites:**
SKN4-11 was specifically added to make plugin engines visible; a plugin loader that does `if len(ENGINE_META) >= N` to defer init until engines are registered will deadlock.

**Fix sketch:**
Add `def __len__(self) -> int: from hermes_cli.tui.anim_engines import ENGINES; return sum(1 for k in _RAW_ENGINE_META if k in ENGINES)`. Or implement via `__iter__` + `sum(1 for _ in self)`.

**Test sketch:**
`from hermes_cli.tui.anim_engines import ENGINE_META; assert len(ENGINE_META) > 25` — fails today (returns 0).

---

### SKN5-4 [MED] `services/theme.py:_apply_override_dict` swallows downstream errors silently — caller can't tell apply succeeded

**Location:** `hermes_cli/tui/services/theme.py:301-308`.

**Problem:**
```python
def _apply_override_dict(self, overrides):
    tm = getattr(self.app, "_theme_manager", None)
    if tm is None:
        return
    tm._apply_overrides(overrides)
    tm.apply()
    self._refresh_runtime_skin_consumers()
```
`tm._apply_overrides` can raise on bad dict shape (the inner `dict.update` will raise `TypeError` on a non-mapping); `tm.apply()` swallows internally (L707 `except Exception`). Neither failure is observable to the caller — the live preview / AnimConfigPanel slider thinks the override applied, but `_refresh_runtime_skin_consumers` runs over a possibly-mutated `_component_vars`. If `_apply_overrides` raised mid-way (after `_css_vars.update` succeeded but before `_component_vars_lock` block), the state is now partly new-skin / partly old.

**Why it bites:**
SKN4-2 wired the consumer refresh for the override-dict path, but `_apply_overrides` lacks a try/rollback. The "live preview" channel becomes a footgun for malformed override dicts (e.g. from a config-file typo round-tripped through `AnimConfigPanel`).

**Fix sketch:**
Snapshot `_css_vars` and `_component_vars` before `_apply_overrides`; on exception, restore both and log warn. Or validate overrides via `validate_skin_payload` BEFORE mutating.

**Test sketch:**
Pass `_apply_override_dict({"vars": "not-a-dict"})`; assert `_css_vars` unchanged AND `refresh_skin_consumers` was not called (today it IS called, after a corrupt partial mutation).

---

### SKN5-5 [MED] TTE disk cache key omits skin name — different skins with same banner_title/accent/dim hexes collide

**Location:** `hermes_cli/tui/_tte_cache.py:59-91` + `cli.py:5488-5494`.

**Problem:**
`tte_cache_key` hashes `(format_ver, effect_name, plain_hero, render_width, skin_colors, params, tte_ver)`. `skin_colors` is the 3-tuple `(banner_title, banner_accent, banner_dim)`. **Skin name is not in the key.** Two bundled skins that happen to share defaults (e.g. several skins fall back to `("#FFD700","#FFBF00","#CD7F32")` when their DESIGN.md omits banner.*) produce the same cache key. Switching between such skins serves cached frames from the wrong skin. The cli.py fallback at L5491 (`_skin_colors = ("#FFD700","#FFBF00","#CD7F32")`) explicitly funnels degraded-skin frames into the default bucket, making the collision routine.

**Why it bites:**
The "wrong frames" are visually identical when colors really are equal, but the moment a future TTE knob is added that depends on a non-color skin attribute (font, glyph set, an arg passed via `params` in cli.py), it becomes invisible drift.

**Fix sketch:**
Add `skin_name: str` as a key component; pass the active skin name from cli.py at L5492.

**Test sketch:**
`tte_cache_key("matrix", "H", 80, ("#FFD700","#FFBF00","#CD7F32"), {})` keyed without and with `skin_name="foo"` vs `"bar"` should differ.

---

### SKN5-6 [MED] `theme_manager._component_vars` write paths bypass `_component_vars_lock` — SKN2-11 lock is symbolic

**Location:** `hermes_cli/tui/theme_manager.py:508-510, 661, 695, 836, 908` vs `883-885`.

**Problem:**
SKN2-11 added `_component_vars_lock` and uses it only in `_apply_overrides` (L884). Every other write to `self._component_vars` — `load_dict` L661, `load_skin` L695, `_apply_hot_reload_payload` L836, `_load_path` L908, `__init__` L508, `load_with_fallback` L608/L618 — runs lock-free. Reads in the `css_variables` property (L858: `{**self._css_vars, **self._component_vars}`) and `load()` (L556) are also unlocked. The watcher thread reads `_source_path`/`_source_mtime_ns` in `_watch_loop` and writes them in `_is_changed` (L752-753); the event-loop thread also writes those fields in `_swap_source` (L527-528) and in `check_for_changes` epilogue (L780). **GIL gives word-atomic reads but no visibility/ordering guarantee across these fields.**

**Why it bites:**
The "lock protects watcher concurrency" comment is false advertising. If a future refactor moves any `_component_vars` write off the event-loop thread (or if a worker reads `css_variables` directly during a swap — `tte_cache_key` already calls `skin.get_color` from arbitrary threads), torn reads of the dict become possible. The current contract — "all mutations on event loop, watcher only writes `_source_*` fields" — is unenforced; an explicit assertion or thread-name guard at write sites would make the invariant inspectable.

**Fix sketch:**
Either remove the lock entirely and document "event-loop-only" with an `assert threading.current_thread() is _main_thread()` at every write site, or hold the lock at all five writes and around the `css_variables` read. Mixed locking is worse than either pure policy.

**Test sketch:**
Source-AST gate: scan every `self._component_vars =` and `self._component_vars.update` site; assert that either a `_component_vars_lock` context is open OR a thread-name assert precedes the write.

---

### SKN5-7 [MED] `/anim motion` toggle reads `app.has_class("reduced-motion")` instead of `motion._reduced_motion` — two-source-of-truth

**Location:** `hermes_cli/tui/services/commands.py:441-453`.

**Problem:**
```python
current = app.has_class("reduced-motion")
enable = (not current) if target == "toggle" else (target == "on")
motion = getattr(app, "motion", None)
if motion is not None:
    motion.set_reduced_motion(enable)
else:
    if enable: app.add_class("reduced-motion")
    else:      app.remove_class("reduced-motion")
```
Canonical state lives in `motion._reduced_motion`; the CSS class is a side-effect maintained by `MotionService.set_reduced_motion`. SKN2-13 explicitly forbade direct `app.add_class/remove_class("reduced-motion")` calls — but the fallback branch (L449-452) **does exactly that** when motion service is unavailable, leaving `motion._reduced_motion` and the class out of sync if motion is later constructed. Toggle decision at L441 reads the class instead of the canonical bool, so any code path that flips the class without going through `set_reduced_motion` (the fallback, future bugs, test stubs) corrupts the toggle direction.

**Why it bites:**
`/anim status` (L408-419) reads `motion._reduced_motion`, so status and toggle disagree after the fallback fires. Compounded by SKN5-1 — drawbraille never honours the toggle anyway.

**Fix sketch:**
`current = motion._reduced_motion if motion is not None else app.has_class("reduced-motion")`. Delete the L449-452 fallback or replace with a `_log.warning("motion service missing; reduced-motion state will not persist")`.

**Test sketch:**
Construct fixture with `app.motion = None`; invoke `/anim motion on`; then re-attach a real motion service; invoke `/anim motion toggle`. Assert second toggle correctly observes the prior on-state.

---

### SKN5-8 [MED] `pulse_phase_offset` not in skin-consumer registry — when a future palette change re-tables sine via period, _warned_sine_periods stays empty for offset-cached entries

**Location:** `hermes_cli/tui/animation.py:82-93, 108-138`.

**Problem:**
`_warned_sine_periods.clear` is registered via SKN3-9 (L160) so a skin reload re-fires large-period warnings. `_get_sine_table_cached.cache_clear` is also registered (L159). But `pulse_phase_offset` (L82) and `pulse_phase` (L72) compute sin() directly without going through `_get_sine_table` — they have no cache to invalidate but they DON'T re-warn either, and they are called from PulseMixin / NamePlate at 15 Hz. If a future hot-reload changes the resolved period (e.g. via skin-configured shimmer length), the consumer registry doesn't fire any callback whose state is keyed against `period` for these direct callsites.

More concretely: `_warned_sine_periods` is shared between `_get_sine_table_cached` and… nothing else. So clearing it has no effect on the direct-sin paths. If those paths grow a similar warn-once mechanism in future (e.g. for ultra-small period), the registry won't cover it.

**Why it bites:**
Today this is latent. The bait is the comment at `animation.py:160`: "SKN3-9" implies all sine-period state is invalidated. It is not; only the lru_cache + warn-set tuple. Documentation/code disagreement makes the next maintainer believe period-keyed caches are universally cleared.

**Fix sketch:**
Either remove `_warned_sine_periods` (it's tied to a single cache and has no consumer beyond the cache) and reset the set inside `_get_sine_table_cached`'s docstring, or expand to a real "period-state" registry. Document explicitly that pulse_phase / pulse_phase_offset are cache-free.

**Test sketch:**
Read animation.py source, assert no orphan `_warned_*` module-level state outside the lru_cache.

---

### SKN5-9 [MED] `_apply_override_dict` validation runs AFTER mutation — invalid dict leaves _css_vars partly updated

**Location:** `hermes_cli/tui/theme_manager.py:875-885` (`_apply_overrides`).

**Problem:**
`_apply_overrides` does `self._css_vars.update(overrides.get("vars", {}))` first, **then** updates component_vars under lock. There's no upfront validation of `overrides` against `COMPONENT_VAR_DEFAULTS` or hex format. The validator (`validate_skin_payload`, L189) is called from `load()` BEFORE `_apply_overrides`, but the validation merges component_vars from `self._component_vars` (post-skin-load state) with the overrides — so it can pass against a known-good base. Then `_apply_overrides` proceeds and writes invalid keys/values directly into `_css_vars` (e.g. if `overrides["vars"]` contains non-hex strings, they get into the CSS variable dict and propagate to widgets).

**Why it bites:**
`load()` calls `validate_skin_payload({"component_vars": {**self._component_vars, **(overrides.get("component_vars") or {})}, "vars": overrides.get("vars", {})}, ..., warn_missing=False)`. The `vars` block validation only checks `isinstance(vars_block, dict)` (L237-239); it doesn't hex-validate the values. So bad hex in `vars:` survives validation, lands in `_css_vars`, and reaches drawbraille's `_resolve_color` → `_rich_to_hex` fallback path (now cached, so SKN4-14 caches the bad value).

**Fix sketch:**
Hex-validate `vars_block` values in `validate_skin_payload` (mirror the component_vars hex check). Or hex-validate in `_apply_overrides` before the update.

**Test sketch:**
`overrides = {"vars": {"accent": "not-a-hex"}}`; today this passes validation, mutates `_css_vars["accent"]`, and shows up in `css_variables`. Should raise `SkinValidationError`.

---

### SKN5-10 [MED] `SDFMorphEngine.__init__` constructs `SDFBaker` (allocates thread Event + arrays) — carousel-skipped sdf_morph still pays the cost when `set_ambient_engine("sdf_morph")` is called

**Location:** `hermes_cli/tui/anim_orchestrator.py:439-449` + `hermes_cli/tui/sdf_morph.py:234-262`.

**Problem:**
`AnimOrchestrator._make_engine("sdf_morph")` instantiates `SDFMorphEngine` with no resolved colors (defaults `color="#00ff66"`, `color_b=None`). `set_ambient_engine` (L439) routes through `_make_engine` which then calls `on_mount` — which spawns a bake worker thread. **The carousel pool excludes `sdf_morph` in `init_carousel` (L362-365, "Premium" category)**, so the only way to reach this is an explicit `set_ambient_engine("sdf_morph")` call. But there are no callsite guards against this — `cfg.ambient_engine` is user-controllable; the only check (`if cfg.ambient_engine in _ENGINES`, drawbraille_overlay L893) passes for `sdf_morph` because it IS in ENGINES.

So a user setting `display.drawbraille_overlay.ambient_engine: sdf_morph` causes a baker worker spin-up with default colors **without going through `get_sdf_engine`** (which forwards `resolved_color`/`bake_timeout`/`gradient`). The baker spawns, baker.failed never gets checked because nothing reads `self._sdf_engine` (it was set as `_current_engine_instance`, not `_sdf_engine`), and the ambient-state branch in `get_carousel_engine` (L260-268) returns the stale instance forever.

**Why it bites:**
A misconfigured ambient_engine bypasses all SDF failure handling. The bake worker may TimeoutError → `baker.failed.set()`, but no consumer ever probes failed for this code path. If `_get_sdf_engine` is later called for the *real* sdf_morph animation, a fresh `_sdf_engine` is constructed; the orphaned ambient one continues holding cached glyphs in `SDFBaker._cache`.

**Fix sketch:**
Validate `cfg.ambient_engine != "sdf_morph"` in `_cfg_from_mapping` or filter sdf_morph from `set_ambient_engine`. Mirrors the `init_carousel` "Premium" exclusion.

**Test sketch:**
Construct cfg with `ambient_engine="sdf_morph"`; call `_transition_to_ambient()`; assert no `SDFBaker` worker thread was started OR an early-return warning was logged.

---

### SKN5-11 [LOW] `_LiveEngineMeta.get(key, {}) ` returns the live `_RAW_ENGINE_META` inner dict — caller mutation poisons the registry

**Location:** `hermes_cli/tui/anim_engines/registry.py:75-77`.

**Problem:**
```python
def get(self, key, default=None):
    meta = get_engine_meta(key)
    return meta if meta is not None else default
```
`get_engine_meta` returns `_RAW_ENGINE_META.get(key)` — i.e. the **shared mutable inner dict** `{"category": "Classic", "desc": "..."}`. Any caller doing `meta = ENGINE_META.get("dna", {}); meta["category"] = "Custom"` (intended to make a local copy) mutates the registry. `widgets/anim_config_panel.py:735` does `meta = _ENGINE_META.get(key, {})` and then reads from it — safe today, but the contract is fragile.

**Fix sketch:**
Return `dict(meta)` (a shallow copy) or freeze the inner dicts via `types.MappingProxyType`.

**Test sketch:**
`m = ENGINE_META.get("dna", {}); m["category"] = "X"; assert ENGINE_META.get("dna")["category"] == "Classic"` — fails today.

---

### SKN5-12 [LOW] `tte_cache_key` includes `params` but `_post_fade_frames` (consumer-side) is mixed in — different post-fade values produce different cache keys for identical frames

**Location:** `hermes_cli/tui/_tte_cache.py:59-91` + `hermes_cli/tui/tte_runner.py:308` (skips `_post_fade_frames`).

**Problem:**
`_apply_effect_params` (tte_runner L308) treats `_frame_rate` and `_post_fade_frames` as consumer-only params — they don't affect TTE frame output. But `tte_cache_key` hashes the entire `params` dict (L65, `params_str = json.dumps(params, sort_keys=True, ...)`). So adjusting `_post_fade_frames` in cli.py params (post-startup-fade tail; doesn't change frames) invalidates the cache and forces a re-render. `_frame_rate=0` vs `_frame_rate=30` likewise — but at least `_frame_rate` materially changes TTE output via `tc.frame_rate`. `_post_fade_frames` does not.

**Fix sketch:**
Strip consumer-only keys before hashing: `_hashable = {k: v for k, v in params.items() if not k.startswith("_") or k == "_frame_rate"}`. Document the convention.

**Test sketch:**
Hash `params={"_post_fade_frames": 5}` and `params={"_post_fade_frames": 10}`; today they differ; should be equal.

---

### SKN5-13 [LOW] `theme_manager.load()` partial state on validator failure inside skin_overrides merge

**Location:** `hermes_cli/tui/theme_manager.py:546-580`.

**Problem:**
```python
try:
    self._load_path(p)   # mutates self._css_vars, self._component_vars
    ...
    try:
        validate_skin_payload(...skin_overrides merge..., warn_missing=False)
    except SkinValidationError:
        raise
    self._apply_overrides(overrides)
    ...
except (SkinError, SkinValidationError, OSError) as exc:
    log.warning(f"SKIN_LOAD_FAILED: {p}: {exc}")
```
If `_load_path(p)` succeeds (state now reflects the new skin) but the **subsequent overrides validation** raises `SkinValidationError`, control unwinds to L575 which logs and falls through to the next path in the fallback chain. **Internal state still reflects the partially-loaded skin** (css_vars + component_vars from skin file, but no overrides applied). The next iteration of `for p in paths` then calls `_load_path` on the next path, which overwrites these — so eventually consistent. But if `paths == [p]` (single configured skin), the function returns False at L581 while leaving the app in a half-state: the skin file loaded, but overrides validation failed, and `_refresh_runtime_skin_consumers` was never invoked because we never got to `apply()`. The app then proceeds with the skin file's colours but stale resolved-hex caches.

**Fix sketch:**
On override validation failure, restore the pre-`_load_path` state snapshot before falling through. Or invoke `_refresh_runtime_skin_consumers` in the SkinValidationError branch.

**Test sketch:**
Mock overrides to be a value that fails `validate_skin_payload`; call `load([Path('valid.yaml')])`; assert `_css_vars` matches the prior state, not the partially-loaded one.

---

### SKN5-14 [LOW] `_refresh_branding` spinner-style swap doesn't reset `app._spinner_idx` — index can jump after frame-set length change

**Location:** `hermes_cli/tui/services/theme.py:293-299` + `hermes_cli/tui/services/spinner.py:163-170`.

**Problem:**
`_refresh_branding` swaps `app._spinner_frames = SPINNER_FRAMES.get(style or "dots", ...)`. The frame sets have different lengths: `dots`=10, `bounce`=4, `pulse`=4. `next_spinner_frame` does `app._spinner_idx = (app._spinner_idx + 1) % len(frames)`. If `_spinner_idx` was 8 (mid-`dots` cycle) and skin changes to `pulse` (len 4), the next frame becomes index `(8+1) % 4 = 1` — visually a jump. With `dots`→`bounce` you get the same effect. Minor cosmetic regression, but the symmetric SKN3-9 / SKN4-13 patches reset such cross-skin state.

**Fix sketch:**
Add `app._spinner_idx = 0` next to `app._spinner_frames = frames` at theme.py L297.

**Test sketch:**
Spinner widget tick a few times; swap skin spinner style; assert next frame index is 0/1 not jumped.

---

### SKN5-15 [LOW] `validate_skin_payload` does NOT hex-validate the `vars` block — non-hex CSS var values pass through to drawbraille's _rich_to_hex fallback

**Location:** `hermes_cli/tui/theme_manager.py:234-239`.

**Problem:**
`vars_block` is only checked for `isinstance(..., dict)`. Values are not hex-validated. The component_vars block is hex-validated at L211 (`_GLYPH_HEX_RE`), but `vars:` is the historical user-facing escape hatch for raw Textual CSS, and Textual accepts named-CSS values there. **Drawbraille code does not** — `_resolve_color` in color_utils.py routes non-hex values into `_rich_to_hex` (L122), which is now lru-cached (SKN4-14). A malformed value gets cached as `_DRAWBRAILLE_FALLBACK` and persists across skin reloads (until SKN4-cleared via the registry walk). Combined with SKN5-9, the validator passes garbage in.

**Fix sketch:**
At validate_skin_payload L237 onward, iterate vars_block items and validate hex format with the same regex used for component_vars; emit warning (not error) so legitimate non-color CSS vars like `padding: 1` aren't blocked. Better: split `vars:` into `color_vars:` (hex-validated) and `raw_vars:` (passthrough).

**Test sketch:**
`validate_skin_payload({"vars": {"accent": "not-hex"}})` — should warn/raise; today silently passes.

---

### SKN5-16 [LOW] `_apply_hot_reload_payload` and `check_for_changes` log identical "hot-reload triggered" — duplicate when both paths race

**Location:** `hermes_cli/tui/theme_manager.py:781` (check_for_changes) vs `837` (_apply_hot_reload_payload).

**Problem:**
`check_for_changes()` is event-loop-thread; `_apply_hot_reload_payload` is the watcher-thread → call_from_thread continuation. Both log `"[THEME] hot-reload triggered: {path}"` and both call `apply()` and `refresh_skin_consumers()`. They are mutually exclusive in normal operation (only one watcher mechanism is active per ThemeManager instance), but if a future change accidentally enables BOTH `check_for_changes` (called from a set_interval) and `start_hot_reload(watcher thread)`, two consumer walks fire per mtime change. The duplicate log is the canary.

Also: `_apply_hot_reload_payload` writes `_css_vars = css_vars` (line 835) — overwriting any in-flight skin_overrides merge that `check_for_changes` might have applied on the prior tick. State divergence.

**Fix sketch:**
Pick one mechanism per ThemeManager and document that the other path is incompatible. Or guard `_apply_hot_reload_payload` with a "watcher thread is sole owner of reloads" flag.

**Test sketch:**
Enable both `start_hot_reload()` and call `check_for_changes()` in a tight loop; assert exactly one "hot-reload triggered" log per mtime delta.

---

## Coverage note — verified intact (no regression)

- SKN4-1 (refresh_skin_consumers from check_for_changes + _apply_hot_reload_payload) — `theme_manager.py:783-784, 839-840`. SKN5-2 is a follow-up: emergency fallback path still bare.
- SKN4-2 (override-dict path schedules `_refresh_runtime_skin_consumers`) — `services/theme.py:308`. SKN5-4/9 are follow-ups: error handling and validation.
- SKN4-3 (hide-cursor write inside try/finally) — `sdf_splash.py:88-104`. Verified correct.
- SKN4-4 (`_make_engine` factory) — `anim_orchestrator.py:82-95`, all 6 callsites routed (L132, L299, L345, L347, L412, L413, L433, L447).
- SKN4-5 (`run_effect` honours `_frame_rate`) — `tte_runner.py:406-434`. Plus ANM2-3 floor-to-30 added.
- SKN4-6 (WeakMethod for bound methods) — `services/theme.py:38-72`. Builtin clear methods stored strongly per inspect.ismethod branch.
- SKN4-7 (geo cache hash combines css_vars + component_vars) — `_banner_geo_cache.py:35-52`.
- SKN4-8 (`_clear_rgb_cached`/`_clear_sine_table_cached` wrappers documented) — `animation.py:143-150`.
- SKN4-9 (SDFBaker atomic dict swap) — `sdf_morph.py:92-119`.
- SKN4-10 (register at animation module load) — `services/theme.py:114-117` (in __init__).
- SKN4-11 (`_LiveEngineMeta`) — see SKN5-3 and SKN5-11 follow-ups.
- SKN4-12 (single read_bytes per `_load_path`) — `theme_manager.py:894-916`.
- SKN4-13 (CharacterPacer `_set_app` resets `_warned_no_app` on edge) — `character_pacer.py:93-108, 130-132`.
- SKN4-14 (`_rich_to_hex` lru_cached, cleared via registry) — `color_utils.py:73-91`.
- ANM2-1..10 verified in respective sites.

## Survivor classes

1. **Consumer-registry coverage still has dark corners** — SKN5-2 (emergency fallback), SKN5-4 (silent failures inside override-dict). Specs 22/28 closed three entry points; two cracks remain.
2. **Mid-session reactivity** — SKN5-1 (drawbraille / PulseMixin don't observe ReducedMotionChanged); SKN5-7 (toggle reads class not service).
3. **`_LiveEngineMeta` is a partial dict subclass** — SKN5-3 (`__len__`/`__bool__`), SKN5-11 (mutable inner dicts).
4. **Validation under-covers `vars:` block** — SKN5-9, SKN5-15.
5. **State divergence on partial failure** — SKN5-6 (lock policy), SKN5-13 (load() abort mid-overrides).
6. **Cache-key misses** — SKN5-5 (skin name), SKN5-12 (consumer-only params).
7. **Carousel/ambient lifecycle** — SKN5-10 (sdf_morph via ambient_engine bypasses get_sdf_engine).
8. **Cosmetic glitches** — SKN5-14 (spinner idx not reset), SKN5-16 (dup log path).
