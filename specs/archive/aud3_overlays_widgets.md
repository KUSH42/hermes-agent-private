# AUD3 — Overlays + Widgets + Animation Audit (2026-05-18)

**Scope:** `hermes_cli/tui/overlays/`, `hermes_cli/tui/widgets/`, animation/SDF/braille runners, TTE, kitty graphics, banner/TTE caches, tooltip, preview, media player, sub_agent panels.

**HEAD:** `01e6b7360` on `feat/textual-migration`.

**Filtered against prior closures:** AUD-J (M-STA-*), DA-G (thinking class-attrs), AUD-H (services lifecycle), AUD2-OV (interrupt/skill_picker/tools), AUD2-AN (carousel/SDF/CompositeEngine warned).

Issue count: 4 HIGH / 9 MEDIUM / 7 LOW = **20 issues**.

---

## HIGH

### H-OW-1 — `KittyRenderer.render` mutates `_active_ids` outside the lock
- **Location:** `hermes_cli/tui/kitty_graphics.py:498-516`
- **Problem:** `_alloc_id()` takes `self._id_lock` for ID allocation. `render()` then does `self._active_ids.add(image_id)` (line 504) and `delete_sequence()` does `self._active_ids.discard(image_id)` (line 516) — **both unlocked**. Two concurrent renders (worker thread `InlineImage._prepare_tgp_async` + main thread `_prepare_tgp` sync path) can race the set mutation. Result: ID collision (same ID handed out twice → kitty overwrites first image) or skipped discard (orphan IDs accumulating).
- **Fix sketch:** Move `self._active_ids.add(image_id)` inside the `with self._id_lock:` in `_alloc_id` (allocate-and-claim atomically) and wrap `_active_ids.discard(image_id)` with the lock in `delete_sequence`.
- **Test:** spawn 8 threads each calling `KittyRenderer().render(img)` 50× concurrently, assert `len(set(returned_ids)) == 8*50` (no duplicates).

### H-OW-2 — `InlineImage._prepare_tgp_async` reads widget `size`/`max_rows` from worker thread
- **Location:** `hermes_cli/tui/widgets/inline_media.py:282-307` (`_prepare_tgp_async` → `_encode_tgp_placeholder` line 302).
- **Problem:** `@work(thread=True)` runs `_encode_tgp_placeholder(img)` which reads `self.size.width` and `self.max_rows` from a worker thread. `Widget.size` reads compositor state on the Textual event loop; touching it from a worker is the same class of bug DA-A fixed in 5 sites. May return stale `Size(0,0)` or race with on_resize.
- **Fix sketch:** capture `(max_cols, max_rows)` on the event loop before dispatching the worker (pass as args to `_prepare_tgp_async`), or read via `safe_call_from_thread` to fetch dimensions back to main loop.
- **Test:** `test_inline_media_tgp_async_uses_main_thread_size`: mock `_encode_tgp_placeholder`, assert it is called with explicit `max_cols`/`max_rows` args (not via `self.size`).

### H-OW-3 — `tte_runner.iter_frames` accepts `frame_rate=0` and emits 100k+ no-op ticks
- **Location:** `hermes_cli/tui/tte_runner.py:170-205` (line 199: `tc.frame_rate = max(0, _tc_fr)`).
- **Problem:** Comment line 196-198 says "frame_rate > 0 causes TTE to skip identical ticks". When caller passes `_frame_rate=0` (default in `_apply_effect_params`), `tc.frame_rate = max(0, 0) = 0`, defeating the dedup. The `run_effect` path (line 431) correctly floors to 30 with a warning; `iter_frames` does not.
- **Fix sketch:** floor `_tc_fr` to a minimum (e.g. 15) when 0 in `iter_frames`, matching `run_effect`. Surface warning so disk-cached frames are still bounded.
- **Test:** call `iter_frames("matrix", "X", params={"_frame_rate": 0})`, count frames produced before TTE termination — must be < 1000 (current behaviour: 100k+).

### H-OW-4 — `_GalleryPreview.update(frame)` always fails — `Widget` has no `update()` method
- **Location:** `hermes_cli/tui/widgets/anim_config_panel.py:622-664` (line 660 `self.update(frame)` on `class _GalleryPreview(Widget)`).
- **Problem:** `Widget` has no `.update()` method — `update()` lives on `Static`. The bare `except Exception` at line 663 silently swallows `AttributeError` every 0.5s tick. The gallery preview displays **nothing**, never has. Confirmed dead code path masked by the swallow.
- **Fix sketch:** either change base class to `Static`, or use `self.refresh()` + override `render()` to return the frame. Tighten except to `Exception as exc: _log.exception(...)`. Also `params.t += params.dt` at line 661 mutates a per-tick-fresh `AnimParams` (the next tick discards it) — promote `params` to instance state if accumulated time matters.
- **Test:** `test_gallery_preview_renders_frame`: set engine, tick once, assert the widget's rendered output contains a braille glyph (not empty).

---

## MEDIUM

### M-OW-1 — `MpvController._ipc_path` hardcoded to `/tmp/`
- **Location:** `hermes_cli/tui/media_player.py:116`.
- **Problem:** `f"/tmp/hermes-mpv-{uuid4()}.sock"` — breaks on systems without `/tmp` writable (Snap confinement, some CI), and ignores `$TMPDIR` (macOS sandboxes redirect /tmp). Two users on the same host writing to `/tmp/hermes-mpv-*.sock` get cross-user surface.
- **Fix sketch:** `f"{tempfile.gettempdir()}/hermes-mpv-{os.getuid()}-{uuid4().hex[:8]}.sock"`. Include uid to scope per-user.
- **Test:** mock `tempfile.gettempdir()` → `/foo`; assert ipc_path starts with `/foo/hermes-mpv-`.

### M-OW-2 — `TTEWidget._run_animation` finally-block uses raw `call_from_thread`, not `safe_call_from_thread`
- **Location:** `hermes_cli/tui/widgets/tte_widget.py:111-115`.
- **Problem:** The body uses `safe_call_from_thread` (good). The finally block uses raw `self.app.call_from_thread(self.remove_class, "active")` with `il-cft-exempt` justification but inconsistent with rest of codebase — DA-A migrated all such calls. The try/except around it only catches the call_from_thread failure; cleanup still misses if app shut down between body and finally.
- **Fix sketch:** replace with `safe_call_from_thread(app, self.remove_class, "active")` so the marshalling rules are centralized.
- **Test:** `test_tte_widget_cleanup_uses_safe_call`: mock `safe_call_from_thread`, force iter_frames to raise, assert safe wrapper called for cleanup.

### M-OW-3 — `ModalOverlayMixin.dismiss_overlay` bare-except swallow on `RuntimeError`
- **Location:** `hermes_cli/tui/overlays/_modal_mixin.py:202-207`.
- **Problem:** `except (NoMatches, RuntimeError)` swallows two classes; `RuntimeError` is broad — Textual raises it for unmounted-widget operations, but also for "no active app" and other state errors. The justification comment ("idempotent dismiss or mid-teardown") covers one case only.
- **Fix sketch:** narrow to `NoMatches` only; if RuntimeError must be tolerated, catch with explicit `if "not mounted" in str(exc)` discriminator (or use `is_mounted` precheck and let other RuntimeErrors propagate).
- **Test:** `test_dismiss_overlay_propagates_unexpected_runtime_error`: raise `RuntimeError("unrelated")` from `self.remove()`, assert it propagates (not swallowed).

### M-OW-4 — `SDFBaker.bake` FIFO eviction order is non-deterministic on dict swap
- **Location:** `hermes_cli/tui/sdf_morph.py:103-119`.
- **Problem:** Each `bake()` call starts with `new_cache = dict(self._cache)`. The `next(iter(new_cache))` FIFO eviction (line 116) relies on Python 3.7+ insertion order — but after `self._cache = new_cache` swap, the next bake() copies again and the **insertion order of the copy** matches the source dict. This is correct functionally, but **the source `self._cache` is mutated by concurrent bakers via the same swap** (only the local mutation is safe per the comment, but two threads calling `bake()` concurrently both read self._cache → swap, with one overwriting the other's additions). The comment claims atomic swap is safe; that ignores lost-update.
- **Fix sketch:** add `threading.Lock` around the read-modify-write of `self._cache` in `bake()`. The `get()` reader path can keep the atomic-binding pattern as-is.
- **Test:** spawn 4 threads each calling `baker.bake("ABCDEFGH")` simultaneously, assert all 8 glyphs are present in `baker._cache` after all threads complete (currently can drop entries under contention).

### M-OW-5 — `_TTE_MISSING_LOGGED` module global is not thread-safe
- **Location:** `hermes_cli/tui/tte_runner.py:19, 138-155`.
- **Problem:** `iter_frames()` reads-modifies the global `_TTE_MISSING_LOGGED` without a lock. With two concurrent splash workers (cli warmup + TTEWidget), both can pass the `if not _TTE_MISSING_LOGGED` check and double-log. Minor (logs only), but indicates the module assumes single-threaded use; the function is documented for both `App.suspend()` (sync) and `TTEWidget` (async worker).
- **Fix sketch:** wrap with a module-level `threading.Lock` or use `_TTE_MISSING_LOGGED: threading.Event` + `event.is_set() / event.set()` (atomic ops).
- **Test:** patch `importlib.import_module` to raise ImportError; spawn 4 threads calling `iter_frames`; assert `_log.info` called exactly once.

### M-OW-6 — `_AnimSurface._init_engine._Shim` captures stale `widget.app`
- **Location:** `hermes_cli/tui/widgets/thinking.py:226-231`.
- **Problem:** The `_Shim` instance is built once at `_init_engine` and passed to engine `on_mount`. If the engine later inspects `_shim.app` (some engines store the reference, e.g. for setting up workers via `app.run_worker`), it holds a stale reference if widget unmounts and remounts (`swap_engine` re-creates the shim, but engines instantiated only once may keep the old shim). Compounded by the local class definition rebuilding the type each call (minor perf).
- **Fix sketch:** Hoist `_Shim` to module level. Use a weakref to the widget rather than capturing `widget.app` directly so app teardown can be detected.
- **Test:** `test_anim_surface_shim_uses_weakref`: instantiate, unmount widget, assert engine.on_mount's shim's app resolves to None (or raises cleanly).

### M-OW-7 — `Tooltip` widget never used outside `TooltipMixin._show_tooltip` race window
- **Location:** `hermes_cli/tui/tooltip.py:94-125`.
- **Problem:** Between `t = Tooltip(...)` (line 109) and `self.app.screen.mount(t)` (line 114), if `_show_tooltip` runs concurrently due to rapid mouse enter/leave (timer not stopped because `_tooltip_timer = None` after firing), two Tooltip widgets can be created. Guard at line 98 (`_tooltip_widget is not None and .is_mounted`) only checks after mount; in-flight `Tooltip(...)` instances are not tracked. `_tooltip_timer` is set to None inside `_show_tooltip` at line 95 **before** the mount, so a reentrant enter doesn't see it.
- **Fix sketch:** reorder line 95 (`self._tooltip_timer = None`) to **after** the mount path completes (or use a sentinel `_tooltip_inflight` flag). Also call `_dismiss_tooltip()` first to guarantee at most one Tooltip widget per host.
- **Test:** rapid enter/leave/enter sequence within `_TOOLTIP_DELAY`; assert only one Tooltip child mounted on app.screen.

### M-OW-8 — Banner geo cache `gc_geo_cache` runs synchronously on save path
- **Location:** `hermes_cli/tui/_banner_geo_cache.py:119`.
- **Problem:** `save_geo` always calls `gc_geo_cache()` synchronously after a write. The PRF-16 comment says it short-circuits when under cap (line 128 — correct), but the call itself runs on whatever thread `save_geo` runs on — including the event loop during startup. With 30+ cache files, `stat()` calls (line 130) hit the disk. Move to a background thread or only run on shutdown.
- **Fix sketch:** swap `gc_geo_cache()` for a daemon-thread fire-and-forget, or schedule via the app's lifecycle (e.g. on idle).
- **Test:** patch `Path.glob` to return 100 fake entries, assert `save_geo` returns in <5ms (currently O(100 stat calls)).

### M-OW-9 — `_load_font` ignores `OSError` and silently fallbacks to PIL default → wildly different sizes
- **Location:** `hermes_cli/tui/sdf_morph.py:32-39`.
- **Problem:** When **all** truetype paths fail, falls back to `ImageFont.load_default()`. The default font is **bitmap, ~10 px** — totally different from the requested `font_size=96`. The SDF will be a tiny dot, not a glyph. No warning logged.
- **Fix sketch:** add `_log.warning("_load_font: no truetype font found; SDF will use bitmap fallback (text may be illegible)")` once on the fallback path; set a module-level "fallback warned" flag so it doesn't spam.
- **Test:** patch `_FONT_SEARCH_PATHS = []` then load; assert warning logged.

---

## LOW

### L-OW-1 — `InterruptOverlay._teardown_current` border title cleanup absent
- **Location:** `hermes_cli/tui/overlays/interrupt.py:495-555`.
- **Problem:** `_teardown_current` clears `--visible`, `--urgency-*`, `--diff-hint-visible` but never resets `self.border_title` / `self.border_subtitle` (set on _activate at line 419-425). On the next teardown without re-activation, the border still carries the previous payload's title — invisible because `display=False`, but visible during the activation transient before _render_current sets new ones.
- **Fix sketch:** `self.border_title = ""` and `self.border_subtitle = ""` in `_teardown_current` after `display = False`.
- **Test:** assert overlay.border_title == "" after dismiss_current.

### L-OW-2 — `SDFBaker` `_CACHE_MAX = 96` smaller than typical HERMES + ASCII set
- **Location:** `hermes_cli/tui/sdf_morph.py:83`.
- **Problem:** Comment claims `~6 MiB worst-case`. Engine `_text` defaults to "HERMES" (6 chars) — well under cap. But `sdf_text` is user-configurable; long phrases (e.g. "WELCOME TO HERMES AGENT CLI") + carousel switching can fill the cache. FIFO eviction means baked glyphs cycle endlessly; bake is on-demand and slow.
- **Fix sketch:** raise to 256 (still bounded ~16MiB), or make the cap a function of resolution: `_CACHE_MAX = max(96, 1_048_576 // (resolution*resolution*4))`.
- **Test:** bake 100 distinct chars at default resolution, assert cache size between 96 and 100.

### L-OW-3 — `sdf_splash` reads `cfg.sdf_font_size` via `getattr(cfg, ..., 96)` but engine reads `getattr(cfg, "sdf_font_size", 96)` separately
- **Location:** `hermes_cli/tui/sdf_splash.py:38, 74-83`.
- **Problem:** `_font` is read once; `SDFMorphEngine` receives `font_size=_font` (correct). But `dissolve_spread=0.15` and `outline_w=0.08` are hardcoded — should read from cfg for consistency with `DrawbrailleOverlayCfg.sdf_outline_width / sdf_dissolve_spread`.
- **Fix sketch:** read via `getattr(cfg, "sdf_outline_width", 0.08)` and similar.
- **Test:** `test_sdf_splash_respects_cfg_outline_width`: set cfg.sdf_outline_width=0.5, assert engine instance has matching value.

### L-OW-4 — `Tooltip` DEFAULT_CSS has `position: absolute` — not a Textual CSS property
- **Location:** `hermes_cli/tui/tooltip.py:19-31`.
- **Problem:** Textual CSS supports `dock`, `offset`, `align`; `position: absolute` is silently ignored by the Textual parser (warned in newer Textual). Layer mechanism makes this unnecessary; remove the property.
- **Fix sketch:** delete `position: absolute;` line.
- **Test:** import widget, assert no `StylesheetParseError` warning emitted.

### L-OW-5 — `MinSizeBackdrop.dismiss_overlay = pass` does not pop modal stack
- **Location:** `hermes_cli/tui/min_size_overlay.py:99-100`.
- **Problem:** Comment says "removal controlled by `_evaluate_min_size_overlay`". The mixin's `on_unmount` does the pop_modal via `_modal_registered`, but `dismiss_overlay()` is also reachable via `action_dismiss_modal` if the binding is hit (it's overridden to pass at line 102 — fine). The `pass` body in `dismiss_overlay` (line 100) means a programmatic caller (e.g. helper script) will fail to remove the widget. Document this explicitly or raise NotImplementedError.
- **Fix sketch:** raise `NotImplementedError("MinSizeBackdrop cannot be dismissed; resize the terminal")` instead of silent pass.
- **Test:** assert calling `backdrop.dismiss_overlay()` raises NotImplementedError.

### L-OW-6 — `_apply_effect_params` collects `__dict__` from class without considering slots
- **Location:** `hermes_cli/tui/tte_runner.py:293-294`.
- **Problem:** `known_keys.update(getattr(type(cfg), "__dict__", {}).keys())` only catches class-level descriptors. TTE effect configs that use `__slots__` (some newer terminaltexteffects versions do) won't expose param names this way. The "unknown param" warning then misleads users into thinking the param is invalid when it's just not introspectable.
- **Fix sketch:** also iterate `dir(cfg)` or check `hasattr(cfg, key)` as a fallback before warning.
- **Test:** mock cfg using `__slots__ = ("foo",)`; pass `params={"foo": 1}`; assert no "unknown" warning.

### L-OW-7 — `Tooltip` widget visible-text positioning math ignores tooltip body length wrap
- **Location:** `hermes_cli/tui/tooltip.py:106-110`.
- **Problem:** `est_w = len(self._tooltip_text) + 4` — but tooltip CSS sets `max-width: 60%`. Long tooltips wrap onto multiple lines yet `est_w` still uses unwrapped length, causing tooltips for long text to position too far left (capped at 0). No tooltip-height awareness either; `y = region.y + region.height` can place a 4-line tooltip off-screen at the bottom.
- **Fix sketch:** cap `est_w = min(len(self._tooltip_text) + 4, int(app_w * 0.6))`; compute wrap-line-count = ceil(len/cap) and clamp y accordingly.
- **Test:** mount a 200-char-tooltip host near app top-left edge; assert tooltip x ≥ 0 and tooltip y stays on-screen.

---

## Summary

| Severity | Count | Theme |
|---|---|---|
| HIGH | 4 | `_active_ids` race; size-read off main thread; tte frame_rate=0 footgun; `_GalleryPreview.update()` AttributeError swallowed |
| MEDIUM | 9 | tempfile portability, raw `call_from_thread`, broad `RuntimeError` swallow, SDF cache contention, TTE missing-log race, shim app capture, tooltip double-create, sync GC on save, silent font fallback |
| LOW | 7 | border-title leakage, cache cap, splash cfg passthrough, dead CSS prop, MinSize dismiss, slots blindspot, tooltip positioning |

**Top 3 fix priorities:**
1. H-OW-1 — `KittyRenderer._active_ids` race is a real correctness bug; can corrupt kitty image state for users.
2. H-OW-2 — worker-thread `Widget.size` read; same class of bug DA-A closed in 5 sites; needs the same treatment.
3. H-OW-4 — `_GalleryPreview` is non-functional under broad `except`; either fix or delete.

**No closures from prior AUD waves are re-opened.** Issues focus on: thread safety in graphics/animation surfaces (kitty, inline_media, sdf), portability (mpv ipc), and exception-swallowing patterns the broader IL-EX gates haven't covered (e.g. `Tooltip` race window, `_GalleryPreview.update()` silent fail).
