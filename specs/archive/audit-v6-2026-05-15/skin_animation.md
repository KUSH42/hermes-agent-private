# v6 Skin / animation / TTE audit — survivors after Spec 34 (SKN5-1..16 + ILSKIN-APPLY-1 + ILMOTION-SUB-1)

**Date:** 2026-05-15
**Branch:** `feat/textual-migration`
**Baseline:** v5 Spec 34 closed SKN5-1..16, added two invariant gates.
**Counts:** HIGH=4, MED=6, LOW=4 — **14 findings**.

## v5 gate verdict

**ILSKIN-APPLY-1 — PARTIAL.** The AST gate is wired (`test_theme_manager_apply_methods`) and walks `_apply_*` methods in `theme_manager.py`. Two cracks remain:
1. The gate exempts `_apply_overrides` and `_apply_hot_reload_payload` from walking consumers, on the premise that callers (`load()`, `load_with_fallback`, `check_for_changes`) reach `apply()` → walk. But `ThemeManager.load()` (L549-620, the path used by `apply_skin(Path)`) returns `True` at L599 WITHOUT calling `apply()` — so on the most common code path the gate's transitive guarantee does not hold (see SKN6-1).
2. The gate only scans `theme_manager.py` — not `services/theme.py`. `_apply_override_dict` is the *third entry point* SKN5-2 was specifically created to cover, but the gate ignores it.

**ILMOTION-SUB-1 — INCOMPLETE.** The AST gate only matches classes with `_pulse_step`, and only scans `animation.py` + `drawbraille_overlay.py`. The spec (§SKN5-1 fix) defined the gate as `(a) _pulse_step OR (b) calls set_interval/clock.subscribe with callback referencing _animate/_pulse/_step`. Clause (b) is absent. Three motion-loop widgets escape (SKN6-3): `CompletionList._advance_shimmer`, `ImageBar._shimmer_*`, `AnimatedEmojiWidget._advance_frame`. `CharacterPacer` runs 60Hz timers but is correctly exempt (no widget surface).

---

## Findings

### SKN6-1 [HIGH] `ThemeManager.load()` returns success without calling `apply()` or `refresh_skin_consumers` — Path-based `apply_skin` skips CSS refresh + consumer walk on the synchronous path

**Location:** `hermes_cli/tui/theme_manager.py:599` + `services/theme.py:123-130` (`apply_skin`).

`load()` does `_load_path → validate → _apply_overrides → return True` (L571-599) with no `self.apply()` and no `refresh_skin_consumers`. `apply_skin(Path)` (services/theme.py:129) calls `load([path])` then schedules `_refresh_runtime_skin_consumers` via `call_after_refresh`. Between `load()` returning and the deferred callback firing, the new `_css_vars` is in place but Textual hasn't been told (`refresh_css` only runs from `apply()`), and the consumer registry still holds stale resolved-hex caches. ILSKIN-APPLY-1's exemption for `_apply_overrides` rests on "caller reaches `apply()`" — that assumption is false for `load()`.

**Fix sketch:** Either call `self.apply()` at the end of `load()` (mirrors `load_skin()` L751 and `check_for_changes` L844), or remove the exemption for `_apply_overrides` from the ILSKIN-APPLY-1 gate so the gate flags `_apply_overrides` directly.

### SKN6-2 [HIGH] Triple consumer walk on `apply_skin(dict)` / `apply_named_skin` — masks SKN5-16 dedup intent

**Location:** `hermes_cli/tui/services/theme.py:130, 136, 161` + `theme_manager.py:751, 767-768`.

`apply_named_skin` calls `tm.load_skin(name)` which internally calls `apply()` (L751) → walks consumers (apply does refresh_skin_consumers per SKN5-2). Then services/theme.py L136 calls `_refresh_runtime_skin_consumers` → L149 walks the same registry → L161 calls `tm.apply()` again → second walk. Net: **two registry walks + two `refresh_css` per `apply_named_skin`**. `apply_skin(dict)` is similar via `load_dict` → no `apply()` (good), then deferred path walks once + calls `apply()` → adds a second walk. SKN5-16 was supposed to converge on "exactly once" — `test_apply_hot_reload_payload_walks_consumers_once` only tests the hot-reload path; the user-driven `apply_named_skin` and `apply_skin` paths still double-walk.

**Fix sketch:** Either remove the explicit `app._theme_manager.apply()` at services/theme.py:161 (consumers already walked at L149-156) or remove `refresh_skin_consumers` call from `apply()` and rely on services layer; pick one chokepoint. Add a test that counts walks across the full `apply_named_skin` path.

### SKN6-3 [HIGH] ILMOTION-SUB-1 misses three motion-loop widgets — they keep animating after `/anim motion on`

**Location:** `completion_list.py:226-251`, `widgets/image_bar.py:60-91`, `emoji_registry.py:317-405`.

Each of these starts a periodic timer (`set_interval` or `clock.subscribe`) that calls a step method (`_advance_shimmer`, inline `_step`, `_advance_frame`) and has no `on_reduced_motion_changed` handler. They check `motion.should_animate` at start but never on the message bus. Exactly the SKN5-1 class of bug for non-pulse loops. The gate's `_get_motion_loop_classes` (test_skin_animation_v.py:870-880) only inspects `_pulse_step`; the spec's clause (b) (callbacks referencing `_animate`/`_pulse`/`_step`) was never implemented.

**Fix sketch:** Extend `_get_motion_loop_classes` to scan call expressions for `set_interval(` / `clock.subscribe(` whose callback argument is an `ast.Attribute` whose `.attr` ends with `_step`, `_advance`, `_animate`, or `_tick`. Then iterate **every** module under `hermes_cli/tui/` (or at least `widgets/` + `completion_list.py` + `emoji_registry.py` + `drawbraille_overlay.py` + `animation.py`). Add handlers to the three widgets.

### SKN6-4 [HIGH] `set_reduced_motion` does not update `app._reduced_motion` — `tool_blocks/_streaming.py:715` reads stale flag forever

**Location:** `hermes_cli/tui/services/motion.py:80-99` vs `tool_blocks/_streaming.py:712-715`.

`MotionService.set_reduced_motion` mutates `self._reduced_motion`, toggles CSS class, posts `ReducedMotionChanged`. It does NOT update `self.app._reduced_motion`, which is initialized in `HermesApp.__init__` from the env var (`app.py:552`) and only ever written by the L1001/L1008 startup code. `_streaming.py:715` has a fallback `getattr(app, "_reduced_motion", False)` — that fallback fires whenever `app.motion` is None (test stubs, very early startup, post-unmount) — and reads a frozen-at-startup value. Same shape SKN5-7 fixed for the `/anim motion` command, but the streaming microcopy gate is still reading the wrong bool.

**Fix sketch:** In `set_reduced_motion`, also do `self.app._reduced_motion = enabled` (or have `MotionService` own the attribute outright). Replace the `_streaming.py:715` fallback with `False` (safer default when MotionService is unavailable: assume animations OK rather than freezing them based on a startup snapshot the user can never change).

### SKN6-5 [MED] `check_for_changes` walks consumers twice — explicit `refresh_skin_consumers` after `apply()`

**Location:** `hermes_cli/tui/theme_manager.py:844-846`.

```python
self.apply()                                  # SKN5-2 added refresh_skin_consumers here
from hermes_cli.tui.services.theme import refresh_skin_consumers
refresh_skin_consumers()                      # SKN4-1: walks again
```
The comment "SKN4-1: walk all registered consumers" is now redundant — `apply()` already does it (SKN5-2, L767). SKN5-16 explicitly deduped the *hot_reload_payload* path (L904 comment) but missed this twin path. Each filesystem mtime tick now triggers two cache invalidations.

**Fix sketch:** Delete L845-846 — `apply()` already covers it. Match the comment pattern at L904.

### SKN6-6 [MED] SDFMorphEngine `on_mount` immediately eager-bakes — SKN5-10 lazy claim only holds between `__init__` and `on_mount`

**Location:** `hermes_cli/tui/sdf_morph.py:277-287` + `anim_orchestrator.py:82-95`.

SKN5-10 moved baker allocation out of `__init__` into `_ensure_baker`. But `on_mount` (L283) immediately calls `_ensure_baker()` then spawns the bake worker. And `AnimOrchestrator._make_engine` always calls `on_mount` after `cls()` (L90-92). So the only callers that *don't* eager-bake are tests using `SDFMorphEngine.__new__` — exactly the case the new tests verify (`test_baker_is_none_before_on_mount`). Real-world carousel/ambient paths still allocate the baker thread + cache. The original SKN5-10 problem (misconfigured `ambient_engine=sdf_morph` spawning a baker without going through `get_sdf_engine`) is **not fixed**.

**Fix sketch:** Move `_ensure_baker()` from `on_mount` to `next_frame` / `tick`. Spawn the bake worker on first frame request. Or filter `sdf_morph` from `set_ambient_engine` as v5's alternate fix suggested.

### SKN6-7 [MED] `_apply_override_dict` schema check (SKN5-9) doesn't actually hex-validate — bad hex in `overrides["vars"]` still poisons `_css_vars`

**Location:** `hermes_cli/tui/services/theme.py:319-330`.

SKN5-9 added `isinstance(overrides, dict)` and section-level `isinstance(section_val, dict)` checks, then commits to the lower-level `tm._apply_overrides(overrides)`. There is no hex validation. The SKN5-15 fix added hex-validation only to `validate_skin_payload`, which `_apply_override_dict` never calls. A live-preview slider that pushes `{"vars": {"accent": "garbage"}}` lands `"garbage"` in `_css_vars`, propagates through `css_variables`, reaches `_resolve_color` → `_rich_to_hex(garbage)` → `_DRAWBRAILLE_FALLBACK`, and that fallback is now **lru-cached** (SKN4-14) keyed by the literal "garbage" string. Cache stays poisoned until a skin reload.

**Fix sketch:** Call `validate_skin_payload(overrides, source="<override-dict>", warn_missing=False)` inside `_apply_override_dict` before delegating to `tm._apply_overrides`. The spec called for "lightweight schema check" but skipping hex validation defeats the SKN5-15 promise.

### SKN6-8 [MED] cli.py TTE callsites don't pass `skin_name` — SKN5-5 fix is a no-op in production

**Location:** `cli.py:5492-5494` and `cli.py:5553-5558`.

`tte_cache_key` now accepts `skin_name=""` (SKN5-5, _tte_cache.py:66). Both real callers in cli.py omit the kwarg, so `skin_name` defaults to empty and every skin still shares the same cache bucket. `get_active_skin_name()` is already imported at `cli.py:900`. The unit test passes (it constructs the key directly with `skin_name="..."`), but the production path is unchanged — the cross-skin collision bug v5 documented still ships.

**Fix sketch:** Pass `skin_name=get_active_skin_name() or ""` to both callsites in cli.py. Add a static gate (grep / AST) that asserts every `tte_cache_key(` call has a `skin_name=` kwarg.

### SKN6-9 [MED] `_LiveEngineMeta.values()` / `items()` still return live inner dicts — SKN5-11 copy semantics only added to `__getitem__` and `get`

**Location:** `hermes_cli/tui/anim_engines/registry.py:105-109`.

```python
def values(self): return [get_engine_meta(k) for k in self.__iter__()]
def items(self):  return [(k, get_engine_meta(k)) for k in self.__iter__()]
```
`get_engine_meta(k)` returns `_RAW_ENGINE_META.get(k)` — the shared mutable inner dict (L60-61). `__getitem__` and `get` were patched to wrap with `dict(meta)`; `values`/`items` were missed. Caller doing `for k, v in ENGINE_META.items(): v["mutated"] = True` poisons the registry. Test `test_items_consistent` only checks key presence/type, not copy semantics — the missing test mirrors `test_get_returns_copy` for items.

**Fix sketch:** `values` returns `[dict(get_engine_meta(k)) for k in ...]`; `items` returns `[(k, dict(get_engine_meta(k))) for k in ...]`. Add `test_items_returns_copies` mirroring `test_get_returns_copy`.

### SKN6-10 [MED] `_resolve_color` single-level CSS-var resolution — `$var → $other-var` falls into `_rich_to_hex` cache and pollutes it

**Location:** `hermes_cli/tui/color_utils.py:94-128`.

If `css_vars["accent"] = "$primary"`, then `_resolve_color("$accent", app)` reads `raw = "$primary"`, fails the `startswith("#")` check, falls through to `_rich_to_hex("$primary")` which fails Rich's color parse → returns `_DRAWBRAILLE_FALLBACK` (cyan). The lru_cache on `_rich_to_hex` (SKN4-14) now memoizes `("$primary" → "#00d7ff")` for the rest of the session, even after the skin is reloaded — until the consumer walk fires `_clear_rich_to_hex_cached`. But the consumer walk only runs on full skin reload, not on a `set_var` style mid-session tweak. The reference doc `reference_single_level_css_var.md` flagged this; no production change has landed.

**Fix sketch:** Make `_resolve_color` recurse once on `$var-ref` results (with a depth limit of 4 to prevent cycles), or have `theme_manager.css_variables` pre-resolve all `$`-refs to hex before publishing. Document the cap.

### SKN6-11 [LOW] `_apply_override_dict` success path double-walks consumers (apply() walks + then `_refresh_runtime_skin_consumers`)

**Location:** `hermes_cli/tui/services/theme.py:331-335`.

```python
tm._apply_overrides(overrides)
tm.apply()                         # SKN5-2: walks consumers
self._refresh_runtime_skin_consumers()  # also walks consumers (deferred)
```
Same SKN6-2 shape but on the override-dict path. Each live-preview keystroke triggers two registry walks (one immediate inside `apply()`, one deferred via `call_after_refresh`). Each walk re-iterates ~5 consumers and re-runs DOM CSS application.

**Fix sketch:** Remove `tm.apply()` (the deferred `_refresh_runtime_skin_consumers` calls `tm.apply()` at L161 anyway) OR remove the deferred walk and rely on `apply()`. Currently you get both.

### SKN6-12 [LOW] `load_dict` mutates state without calling `apply()` or `refresh_skin_consumers` — `apply_skin(dict)` path relies on the service layer to do it

**Location:** `hermes_cli/tui/theme_manager.py:688-712`.

`load_dict` is exempt from ILSKIN-APPLY-1 only because its name doesn't start with `_apply_`. It does mutate `_css_vars` (L706) and `_component_vars` (L711). The gate doesn't catch it; the service layer (`apply_skin`, services/theme.py:130) calls `_refresh_runtime_skin_consumers` afterwards. If a future caller invokes `tm.load_dict(...)` directly (e.g. a CLI tool, a test fixture, a plugin), no consumer walk happens and the live preview goes stale. ILSKIN-APPLY-1 was supposed to be a fence against exactly this footgun.

**Fix sketch:** Extend the gate to flag any method in `theme_manager.py` that writes `_css_vars` / `_component_vars` (not just `_apply_*`-named), with an explicit allowlist for the rollback paths in `load()`. Or have `load_dict` call `self.apply()` at the end, like `load_skin` does.

### SKN6-13 [LOW] `_LiveEngineMeta.values()` / `items()` skip engines not in `ENGINES` — iteration semantics diverge from `__contains__` for engines registered via `_RAW_ENGINE_META` directly

**Location:** `hermes_cli/tui/anim_engines/registry.py:81-86, 102-109`.

`__contains__` returns True iff `get_engine_meta(k)` is not None (L82), which checks `k in ENGINES` indirectly via `get_engine_meta`. But `__iter__` filters by `k in ENGINES` while `keys/values/items` are built from `__iter__`. If a future test pre-populates `_RAW_ENGINE_META["foo"]` without adding "foo" to `ENGINES`, `"foo" in ENGINE_META` returns False (because `get_engine_meta` returns None for missing ENGINES entries), and iteration skips it too — consistent. But `__len__` uses `sum(1 for k in _RAW_ENGINE_META if k in ENGINES)` while a future plugin that mutates ENGINES post-import without touching `_RAW_ENGINE_META` would yield zero from `__len__` despite ENGINES being non-empty. Hidden coupling.

**Fix sketch:** Document the invariant `ENGINES.keys() ⊆ _RAW_ENGINE_META.keys()` and assert it in `_register_engine` (anim_engines/__init__.py). Or have `__iter__` source from `ENGINES` directly.

### SKN6-14 [LOW] `app._reduced_motion` set in `__init__` from env var but never propagated to MotionService — `MotionService` starts with `_reduced_motion=False` regardless of env

**Location:** `hermes_cli/tui/app.py:552` vs `services/motion.py:43`.

`HermesApp.__init__` does `self._reduced_motion = is_truthy_env("HERMES_REDUCED_MOTION")` (L552). `MotionService.__init__` (services/motion.py:43) hardcodes `self._reduced_motion = False`. The env-var read at app L552 is the source of truth, but only L1001-1002 calls `self._svc_motion.set_reduced_motion(True)` if either env or config says so. If `_svc_motion` is constructed AFTER L552 but BEFORE L1001, there's a window where `MotionService._reduced_motion=False` but the env wanted True. `motion.should_animate` queries during that window admit animations the user wanted suppressed.

**Fix sketch:** Have `MotionService.__init__` read the env var directly (or accept an initial value as a constructor arg), so the canonical source-of-truth converges at construction time, not via a post-mount `set_reduced_motion` call.

---

## v5 gate verdict (totals)

- **ILSKIN-APPLY-1** — gate exists, but blind to `services/theme.py` and to `load()`'s missing `apply()`. SKN6-1, SKN6-12 are the cracks.
- **ILMOTION-SUB-1** — gate exists, but clause (b) of the spec was never coded; three real motion-loop classes escape (SKN6-3).

**Totals:** HIGH=4 (SKN6-1..4), MED=6 (SKN6-5..10), LOW=4 (SKN6-11..14). 14 findings overall.

## Survivor classes

1. **`apply()` is not on every successful skin-load path** — `load()` returns without it (SKN6-1); `load_dict` likewise (SKN6-12). ILSKIN-APPLY-1's exemption masked these.
2. **Multi-walk redundancy** — `apply_named_skin`, `_apply_override_dict`, and `check_for_changes` all walk the consumer registry twice per event (SKN6-2, SKN6-5, SKN6-11). SKN5-16 only patched one path.
3. **Motion subscription gate is incomplete** — clause (b) missing; three widgets unprotected (SKN6-3); `app._reduced_motion` never re-synced (SKN6-4, SKN6-14).
4. **Skin-name and validation gaps** — cli.py callsites don't pass `skin_name=` (SKN6-8); `_apply_override_dict` skips `validate_skin_payload` (SKN6-7); `_LiveEngineMeta.values()/items()` skip copy semantics (SKN6-9).
5. **CSS var resolution still single-level** — `$var → $other-var` chains fall into `_rich_to_hex` and poison the lru cache (SKN6-10).
6. **SDF lazy claim is paper-thin** — `on_mount` still eager-bakes through `_make_engine` (SKN6-6).
