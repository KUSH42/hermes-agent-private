# Overlays + Widgets + Animation — AUD3-OW Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** H-OW-1..4, M-OW-1..9, L-OW-1..7 (see `aud3_overlays_widgets.md`)
**Test file:** `tests/tui/test_aud3_ow_fixes.py`
**Estimated tests:** ~24

---

## Summary

Close 20 issues in overlays/widgets/animation. Four HIGHs: serialise
KittyRenderer `_active_ids` mutation (H-OW-1), marshal InlineImage worker-
thread reads of `self.size` (H-OW-2), floor `frame_rate=0` in
`tte_runner.iter_frames` (H-OW-3), and fix `_GalleryPreview.update`
AttributeError that has been silently failing every 0.5s (H-OW-4). MED/LOW
cover modal teardown gaps, anim engine thread-safety, banner-cache I/O on
hot path, and seven hygiene items.

---

## H-OW-1 — `KittyRenderer._active_ids` mutated outside lock

### Problem

`hermes_cli/tui/kitty_graphics.py:504` — `render()` does
`self._active_ids.add(image_id)` after `_alloc_id()` returns, outside the
`_id_lock`. `hermes_cli/tui/kitty_graphics.py:516` — `delete_sequence()`
does `self._active_ids.discard(image_id)` also unlocked. `_alloc_id()`
(line 523) holds `_id_lock` only for ID generation. Two concurrent renders
(worker `InlineImage._prepare_tgp_async` + sync `_prepare_tgp`) race the
set: same ID handed out twice → kitty overwrites the first image; or a
discard races an add → orphaned IDs accumulate.

### Fix

Move `self._active_ids.add(image_id)` inside the `with self._id_lock:` block
in `_alloc_id()` so allocate-and-claim is atomic. In `delete_sequence()`,
wrap `self._active_ids.discard(image_id)` with `with self._id_lock:`. The
lock already exists; only its scope changes.

### Tests (2)

- `test_kitty_concurrent_renders_produce_distinct_ids` — spawn 8 threads each
  calling `render(img)` 50 times concurrently; assert the returned IDs are all
  unique (set size == 400).
- `test_kitty_delete_during_render_does_not_corrupt_set` — one thread renders
  while another calls `delete_sequence` on the returned ID in a tight loop;
  assert `_active_ids` never contains the same ID twice after both threads
  finish.

---

## H-OW-2 — InlineImage reads widget size from worker thread

### Problem

`hermes_cli/tui/widgets/inline_media.py:283` — `_prepare_tgp_async` is
decorated `@work(thread=True)` and runs on a Textual worker thread.
Inside, `_encode_tgp_placeholder` (line 302) reads `self.size.width` and
`self.max_rows`; `_prepare_halfblock` (line 325) and `_prepare_sixel`
(line 336) read the same fields. `Widget.size` reads compositor state on
the event loop; touching it from a worker can return stale `Size(0,0)` or
race with `on_resize`. DA-A fixed the same class of bug in 5 other sites;
this site was missed.

### Fix

Capture `max_cols = self.size.width or 80` and `max_rows = self.max_rows`
on the main thread before dispatching the worker. In `_prepare_tgp` at
`hermes_cli/tui/widgets/inline_media.py:278`, replace:

```python
self._prepare_tgp_async(img)
```

with:

```python
self._prepare_tgp_async(img, self.size.width or 80, self.max_rows)
```

Update `_prepare_tgp_async` signature to `(self, img, max_cols, max_rows)`
and pass `max_cols` / `max_rows` through to `_encode_tgp_placeholder`,
`_prepare_halfblock`, and `_prepare_sixel` (lines 302, 325, 336). Remove
the `self.size.width` / `self.max_rows` reads from inside those methods.

### Tests (2)

- `test_inline_image_tgp_async_uses_captured_size` — mock
  `_encode_tgp_placeholder`; call the dispatch path; assert it receives
  explicit `max_cols` / `max_rows` int args rather than reading `self.size`.
- `test_inline_image_size_zero_guard` — set `self.size` to `Size(0, 0)`;
  assert worker uses the 80-column fallback from the captured value, not 0.

---

## H-OW-3 — `iter_frames(frame_rate=0)` emits 100k+ no-op frames

### Problem

`hermes_cli/tui/tte_runner.py:199` — `tc.frame_rate = max(0, _tc_fr)`. When
`_frame_rate` is absent from params (the default), `_tc_fr = 0` and
`tc.frame_rate` is set to 0, bypassing TTE's identical-tick dedup (described
in the comment at lines 196-198). The `run_effect` path at line 431 correctly
floors to 30 with a warning; `iter_frames` does not apply the same floor.
Result: 100k+ near-identical frames per second until TTE terminates.

### Fix

After the `_tc_fr` assignment block (line 199), add:

```python
if _tc_fr <= 0:
    _tc_fr = 15
    _log.warning("tte_runner.iter_frames: frame_rate=0; flooring to 15 fps")
tc.frame_rate = _tc_fr
```

Use 15 fps (not 30) as `iter_frames` callers pace frames via sleep; 15 is
sufficient and consistent with existing skin presets.

### Tests (2)

- `test_iter_frames_frame_rate_zero_is_floored` — mock `tc.frame_rate`
  assignment; call `iter_frames("matrix", "X", params={"_frame_rate": 0})`;
  assert `tc.frame_rate` was set to 15, not 0.
- `test_iter_frames_frame_rate_positive_unchanged` — pass
  `params={"_frame_rate": 30}`; assert `tc.frame_rate == 30`.

---

## H-OW-4 — `_GalleryPreview.update` AttributeError silently swallowed every 0.5s

### Problem

`hermes_cli/tui/widgets/anim_config_panel.py:622` — `class _GalleryPreview(Widget)`.
Line 662 — `self.update(frame)` inside `_preview_tick`. `Widget` has no
`.update()` method; `.update()` is defined on `Static`. The bare
`except Exception: pass` at line 663 swallows the `AttributeError` silently
on every 0.5s tick. The gallery preview has never rendered an animation frame.

### Fix

Change the base class of `_GalleryPreview` from `Widget` to `Static` at
line 622:

```python
class _GalleryPreview(Static):
```

`Static.update(content)` accepts `RenderableType` and triggers a refresh;
the existing `self.update(frame)` call at line 662 will then work correctly.
Tighten the except clause from bare `except Exception: pass` to:

```python
except Exception:  # il-ex-1-exempt: safe to skip — Exception from engine.next_frame in _preview_tick; frame skipped silently, next 0.5s tick retries
    _log.debug("_GalleryPreview._preview_tick failed", exc_info=True)
```

### Tests (2)

- `test_gallery_preview_update_is_called_without_error` — construct a
  `_GalleryPreview`; call `_preview_tick()` with a mock engine that returns a
  renderable; assert no `AttributeError` is raised.
- `test_gallery_preview_set_engine_then_tick` — set a real engine key;
  tick once; assert the widget's `renderable` is non-empty (not the default
  blank).

---

## M-OW-1 — `MpvController._ipc_path` hardcoded to `/tmp/`

### Problem

`hermes_cli/tui/media_player.py:116` —
`self._ipc_path = f"/tmp/hermes-mpv-{uuid.uuid4().hex[:8]}.sock"`.
Breaks on systems where `/tmp` is not writable (Snap confinement, some CI
environments) and ignores `$TMPDIR` (macOS sandboxes redirect `/tmp`).
No per-user scoping: two users on the same host produce colliding
`hermes-mpv-*.sock` names.

### Fix

Replace line 116 with:

```python
import tempfile, os as _os
self._ipc_path = (
    f"{tempfile.gettempdir()}/hermes-mpv-{_os.getuid()}-{uuid.uuid4().hex[:8]}.sock"
)
```

`tempfile.gettempdir()` honours `$TMPDIR` and falls back to `/tmp`.
Adding `os.getuid()` scopes the socket to the current user.

### Tests (1)

- `test_mpv_controller_ipc_path_uses_tmpdir` — mock `tempfile.gettempdir()`
  to return `/foo`; construct `MpvController(...)`; assert
  `ctrl._ipc_path.startswith("/foo/hermes-mpv-")`.

---

## M-OW-2 — `TTEWidget._run_animation` finally-block uses raw `call_from_thread`

### Problem

`hermes_cli/tui/widgets/tte_widget.py:112-115` — the finally block calls
`self.app.call_from_thread(self.remove_class, "active")`. The animation body
(line 103) correctly uses `safe_call_from_thread(app, ...)`. The finally path
deviates: raw `call_from_thread` raises if the app has shut down between the
body and finally, whereas `safe_call_from_thread` silently absorbs the
"no active app" condition. The `il-cft-exempt` comment documents the deviation
but does not justify it given DA-A's migration of all equivalent sites.

### Fix

Replace the finally-block call at line 112 with:

```python
safe_call_from_thread(app, self.remove_class, "active")
```

Remove the `il-cft-exempt` comment and the inner try/except (they become
redundant once the safe wrapper handles app-shutdown conditions).

### Tests (1)

- `test_tte_widget_cleanup_uses_safe_call` — mock `safe_call_from_thread`;
  patch `iter_frames` to raise `RuntimeError`; trigger `_run_animation`;
  assert `safe_call_from_thread` was called with `self.remove_class` and
  `"active"` as arguments.

---

## M-OW-3 — `ModalOverlayMixin.dismiss_overlay` swallows broad `RuntimeError`

### Problem

`hermes_cli/tui/overlays/_modal_mixin.py:204` —
`except (NoMatches, RuntimeError):`. Catching `RuntimeError` is too broad:
Textual raises it for unmounted-widget operations, but also for
"no active app", "screen not mounted", and other unrelated state errors.
The log message at line 207 says "overlay already detached", but a
`RuntimeError` from an unrelated source would be silently absorbed with
a misleading debug message.

### Fix

Narrow the except to `NoMatches` only, and add a `is_mounted` pre-check to
guard the `RuntimeError` case:

```python
if not self.is_mounted:  # type: ignore[attr-defined]
    return
try:
    self.remove()
except NoMatches:
    _log.debug("dismiss_overlay: already detached", exc_info=True)
```

Any genuine `RuntimeError` (unexpected state) propagates to the caller.

### Tests (1)

- `test_dismiss_overlay_propagates_unexpected_runtime_error` — subclass
  `ModalOverlayMixin`; mock `self.remove()` to raise
  `RuntimeError("unrelated")`; mock `self.is_mounted` to `True`; assert
  calling `dismiss_overlay()` re-raises the error.

---

## M-OW-4 — `SDFBaker.bake` loses concurrent updates via unguarded dict swap

### Problem

`hermes_cli/tui/sdf_morph.py:103-119` — `bake()` starts with
`new_cache = dict(self._cache)` (local copy), bakes into it, then atomically
swaps `self._cache = new_cache`. The comment claims the CPython pointer swap
is safe for readers, which is correct. However, two concurrent threads both
call `bake()`, each reads the same `self._cache` snapshot, and each writes
back their own updated copy. The second thread's swap overwrites the first
thread's baked glyphs. Result: under concurrent baking, entries are silently
dropped.

### Fix

Add a `threading.Lock` at class level (e.g. `_bake_lock = threading.Lock()`)
and wrap the body of `bake()` with `with self._bake_lock:`. The `get()`
reader path is unchanged (lock-free read of an atomically swapped reference
is still safe).

### Tests (1)

- `test_sdf_baker_concurrent_bake_no_lost_glyphs` — spawn 4 threads each
  calling `baker.bake("ABCDE")` simultaneously on the same baker instance;
  after all threads complete, assert all 5 glyphs are present in `baker._cache`.

---

## M-OW-5 — `_TTE_MISSING_LOGGED` global is not thread-safe

### Problem

`hermes_cli/tui/tte_runner.py:19` — `_TTE_MISSING_LOGGED = False`.
Lines 148-154 — `iter_frames()` checks and sets this global without a lock.
Two concurrent workers (e.g. CLI warmup + `TTEWidget`) can both pass the
`if not _TTE_MISSING_LOGGED` check before either sets it, causing the
TTE-missing warning to be logged more than once.

### Fix

Replace the module-level bool with a `threading.Event`:

```python
_TTE_MISSING_LOGGED: threading.Event = threading.Event()
```

Replace `if not _TTE_MISSING_LOGGED:` / `_TTE_MISSING_LOGGED = True` with
`if not _TTE_MISSING_LOGGED.is_set():` / `_TTE_MISSING_LOGGED.set()`.
Update any test that resets the flag to call `_TTE_MISSING_LOGGED.clear()`.

### Tests (1)

- `test_tte_missing_logged_only_once_under_concurrency` — patch
  `hermes_cli.tui.tte_runner._get_tte_module` to raise `ImportError`; spawn
  4 threads calling `iter_frames("matrix", "X")`; assert `_log.info` (the
  "not installed" message) was called exactly once.

---

## M-OW-6 — `_AnimSurface._init_engine._Shim` captures hard `widget.app` reference

### Problem

`hermes_cli/tui/widgets/thinking.py:228-231` — `_Shim` is a local class
defined inside `_init_engine`. Its `__init__` sets `self.app = widget.app`,
capturing a hard reference to the app at the moment of engine init. If
`swap_engine` is called after unmount, the engine's stored shim holds a stale
app reference. Additionally, redefining the class inside each `_init_engine`
call creates a new type object per invocation (minor but unnecessary).

### Fix

Hoist `_Shim` to module level in `thinking.py`. Change `self.app =
widget.app` to store a `weakref.ref(widget)` instead, and add a property
`app` that resolves it via `ref().app if ref() is not None else None`. Engines
calling `shim.app.run_worker(...)` must guard against `None` (they already
should per DA convention).

### Tests (1)

- `test_anim_surface_shim_app_is_weakref` — construct `_AnimSurface`; trigger
  `_init_engine`; capture the shim passed to `engine.on_mount`; assert that
  the shim's internal ref is a `weakref.ref` (not a hard reference to the app).

---

## M-OW-7 — `TooltipMixin._show_tooltip` race allows double-mount

### Problem

`hermes_cli/tui/tooltip.py:95` — `self._tooltip_timer = None` is set before
the `Tooltip` widget is mounted. If a second `_show_tooltip` call fires (due
to rapid mouse enter/leave/enter within the debounce window), the guard at
line 98 (`_tooltip_widget is not None and .is_mounted`) is False because
the in-flight widget is not yet assigned to `_tooltip_widget`. Result: two
`Tooltip` instances can be mounted on `app.screen` simultaneously.

### Fix

Add an inflight sentinel flag:

```python
self._tooltip_inflight: bool = False
```

Set it to `True` at the start of `_show_tooltip` (before the mount), reset
to `False` after mount completes or on failure. Bail early if
`_tooltip_inflight` is already True. Call `_dismiss_tooltip()` first inside
`_show_tooltip` to guarantee at most one Tooltip widget per host widget.

### Tests (1)

- `test_tooltip_double_enter_mounts_only_one` — mock `app.screen.mount`;
  call `_show_tooltip` twice in rapid succession; assert `mount` was called
  exactly once.

---

## M-OW-8 — `gc_geo_cache` runs synchronously on banner save path

### Problem

`hermes_cli/tui/_banner_geo_cache.py:119` — `save_geo()` calls
`gc_geo_cache()` synchronously after each write. The PRF-16 short-circuit
(line 128) skips the sort when under cap, but the `glob()` call (line 127)
still hits the filesystem on every save. When 30+ cache files exist, the
`stat()` sort (line 130) runs `stat()` on each file synchronously, blocking
whatever thread calls `save_geo` — including the event loop during
startup.

### Fix

Replace the direct `gc_geo_cache()` call at line 119 with a daemon-thread
fire-and-forget:

```python
import threading as _threading
_threading.Thread(target=gc_geo_cache, daemon=True).start()
```

### Tests (1)

- `test_save_geo_gc_is_non_blocking` — patch `Path.glob` to return
  100 fake `MagicMock` path entries (each with a `stat().st_mtime`); assert
  `save_geo(...)` returns before the glob/stat calls complete (use a
  threading.Event inside the patched glob to block completion, confirm
  `save_geo` returns without waiting).

---

## M-OW-9 — `_load_font` silently falls back to 10 px bitmap when all truetype paths fail

### Problem

`hermes_cli/tui/sdf_morph.py:32-39` — when every path in
`_FONT_SEARCH_PATHS` raises `OSError`, the function returns
`ImageFont.load_default()`. The default PIL font is a bitmap at ~10 px,
whereas callers request `font_size=96`. The SDF will render a tiny dot
instead of a readable glyph. No warning is logged.

### Fix

Add a module-level `_FONT_FALLBACK_WARNED: bool = False` flag. After the
for-loop exhausts all paths, log once:

```python
global _FONT_FALLBACK_WARNED
if not _FONT_FALLBACK_WARNED:
    _log.warning(
        "_load_font: no truetype font found at any of %d paths; "
        "SDF glyphs will use bitmap fallback (text may be illegible)",
        len(_FONT_SEARCH_PATHS),
    )
    _FONT_FALLBACK_WARNED = True
return ImageFont.load_default()
```

### Tests (1)

- `test_load_font_warns_on_fallback` — patch `_FONT_SEARCH_PATHS` to `[]`;
  reset `_FONT_FALLBACK_WARNED = False`; call `_load_font(96)`; assert
  `_log.warning` was called with a message containing "bitmap fallback".

---

## L-OW-1 — `InterruptOverlay._teardown_current` leaves stale border title

### Problem

`hermes_cli/tui/overlays/interrupt.py:495-555` — `_teardown_current` clears
`--visible`, `--urgency-*`, `--diff-hint-visible` CSS classes but never
resets `self.border_title` / `self.border_subtitle` (set during `_activate`
at lines 419-425). On the next teardown without re-activation, the overlay
shows the previous payload's title during the activation transient before
`_render_current` sets new values.

### Fix

Add at the start of `_teardown_current` (after `self.display = False`):

```python
self.border_title = ""
self.border_subtitle = ""
```

### Tests (1)

- `test_interrupt_overlay_teardown_clears_border_title` — activate with a
  payload that sets a border title; call `_teardown_current()`; assert
  `overlay.border_title == ""`.

---

## L-OW-2 — `SDFBaker._CACHE_MAX = 96` too small for user-configurable phrases

### Problem

`hermes_cli/tui/sdf_morph.py:83` — `_CACHE_MAX = 96`. The default text is
`"HERMES"` (6 chars), but `sdf_text` is user-configurable. Long phrases plus
carousel switching cause baked glyphs to cycle out of the FIFO eviction before
re-use. Baking is blocking and slow; eviction forces re-baking on every engine
swap.

### Fix

Raise the cap to 256:

```python
_CACHE_MAX = 256
```

Bounding justification: at 64×64 resolution each `np.float32` glyph is
`64*64*4 = 16 KiB`; 256 glyphs ≈ 4 MiB, acceptable vs the prior 1.5 MiB.

### Tests (1)

- `test_sdf_cache_holds_at_least_128_glyphs` — bake 128 distinct printable
  ASCII chars; assert all 128 are present in `baker._cache` (no eviction under
  the raised cap).

---

## L-OW-3 — `sdf_splash` hardcodes `dissolve_spread`/`outline_w` instead of reading cfg

### Problem

`hermes_cli/tui/sdf_splash.py:80-81` — `dissolve_spread=0.15` and
`outline_w=0.08` are hardcoded in the `SDFMorphEngine(...)` constructor call.
`DrawbrailleOverlayCfg` exposes `sdf_outline_width` and `sdf_dissolve_spread`;
not reading them means user customisation via the config panel has no effect
on the splash.

### Fix

Replace hardcoded values with:

```python
dissolve_spread=getattr(cfg, "sdf_dissolve_spread", 0.15),
outline_w=getattr(cfg, "sdf_outline_width", 0.08),
```

### Tests (1)

- `test_sdf_splash_respects_cfg_outline_width` — construct a cfg with
  `sdf_outline_width=0.5`; assert the `SDFMorphEngine` instance is created
  with `outline_w=0.5`.

---

## L-OW-4 — `Tooltip` DEFAULT_CSS contains `position: absolute` (not a Textual property)

### Problem

`hermes_cli/tui/tooltip.py:19-31` — the DEFAULT_CSS block includes
`position: absolute;`. Textual's CSS parser does not recognise this property
and silently discards it (newer Textual versions emit a parse warning). The
positioning is handled by `offset` and `layer`; the property is dead.

### Fix

Delete the `position: absolute;` line from `Tooltip.DEFAULT_CSS`.

### Tests (1)

- `test_tooltip_css_no_unknown_properties` — import `Tooltip`; iterate
  `Tooltip.DEFAULT_CSS` lines; assert none contain `position:`.

---

## L-OW-5 — `MinSizeBackdrop.dismiss_overlay` is silent `pass` — callers get no feedback

### Problem

`hermes_cli/tui/min_size_overlay.py:99-100` — `dismiss_overlay` is overridden
with `pass`. Programmatic callers expecting a widget to disappear will silently
get nothing. The comment says removal is controlled by
`_evaluate_min_size_overlay`, but callers outside that lifecycle have no way
to know they called a no-op.

### Fix

Replace `pass` with:

```python
raise NotImplementedError(
    "MinSizeBackdrop cannot be dismissed programmatically; resize the terminal"
)
```

### Tests (1)

- `test_min_size_backdrop_dismiss_raises` — construct a `MinSizeBackdrop`;
  assert calling `dismiss_overlay()` raises `NotImplementedError`.

---

## L-OW-6 — `_apply_effect_params` misses `__slots__`-based TTE configs

### Problem

`hermes_cli/tui/tte_runner.py:293-294` —
`known_keys.update(getattr(type(cfg), "__dict__", {}).keys())` only
introspects class-level `__dict__`. TTE effect configs using `__slots__`
(some newer terminaltexteffects versions) do not expose slot names in
`__dict__`, so valid param names trigger a spurious "unknown param" warning.

### Fix

After the `__dict__` update, add:

```python
known_keys.update(getattr(type(cfg), "__slots__", ()))
```

### Tests (1)

- `test_apply_effect_params_accepts_slotted_cfg` — construct a mock cfg class
  with `__slots__ = ("foo",)` and `foo = 1`; call `_apply_effect_params` with
  `params={"foo": 2}`; assert no "unknown" warning is emitted.

---

## L-OW-7 — `Tooltip` positioning math ignores wrapping for long text

### Problem

`hermes_cli/tui/tooltip.py:106-110` — `est_w = len(self._tooltip_text) + 4`
uses the unwrapped length. The CSS sets `max-width: 60%`; long tooltips wrap
onto multiple lines, yet `est_w` still reflects full unwrapped width, causing
the tooltip to be positioned too far left. Long tooltips can also place the
bottom edge off-screen because tooltip height is not accounted for.

### Fix

Cap the estimated width to the CSS max:

```python
app_w = self.app.size.width  # type: ignore[attr-defined]
est_w = min(len(self._tooltip_text) + 4, max(1, int(app_w * 0.6)))
wrap_lines = math.ceil(len(self._tooltip_text) / max(1, est_w - 4)) + 2
y = min(region.y + region.height, self.app.size.height - wrap_lines)
```

### Tests (1)

- `test_tooltip_long_text_x_stays_non_negative` — mock `app.size` to
  `Size(80, 24)`; create a 200-char tooltip near the left edge; assert
  `tooltip.styles.offset.x >= 0`.

---

## Implementation order

1. H-OW-4 (`_GalleryPreview` base class) — single-line fix, unblocks
   seeing the gallery work at all; no dependencies.
2. H-OW-3 (`iter_frames` frame_rate floor) — single conditional; no
   dependencies.
3. H-OW-1 (KittyRenderer lock scope) — lock extension only; independent.
4. H-OW-2 (InlineImage worker capture) — touches `_prepare_tgp_async`
   signature; do after H-OW-1 to avoid merge conflicts in kitty_graphics.py.
5. M-OW-5 (`_TTE_MISSING_LOGGED` → Event) — must complete before M-OW-2
   test to avoid test-reset patterns diverging.
6. M-OW-2 (TTEWidget finally safe_call) — depends on no other MED.
7. M-OW-1, M-OW-3, M-OW-4, M-OW-6, M-OW-7, M-OW-8, M-OW-9 — independent
   of each other; implement in any order.
8. L-OW-1..7 — all independent; implement last.

---

## Test file layout

```python
# tests/tui/test_aud3_ow_fixes.py

class TestHOwKittyLock:       # 2 tests
    def test_kitty_concurrent_renders_produce_distinct_ids: ...
    def test_kitty_delete_during_render_does_not_corrupt_set: ...

class TestHOwInlineImage:      # 2 tests
    def test_inline_image_tgp_async_uses_captured_size: ...
    def test_inline_image_size_zero_guard: ...

class TestHOwFrameRate:        # 2 tests
    def test_iter_frames_frame_rate_zero_is_floored: ...
    def test_iter_frames_frame_rate_positive_unchanged: ...

class TestHOwGalleryUpdate:    # 2 tests
    def test_gallery_preview_update_is_called_without_error: ...
    def test_gallery_preview_set_engine_then_tick: ...

class TestMedOw:               # 9 tests (1 per M-OW-1..9)
    def test_mpv_controller_ipc_path_uses_tmpdir: ...
    def test_tte_widget_cleanup_uses_safe_call: ...
    def test_dismiss_overlay_propagates_unexpected_runtime_error: ...
    def test_sdf_baker_concurrent_bake_no_lost_glyphs: ...
    def test_tte_missing_logged_only_once_under_concurrency: ...
    def test_anim_surface_shim_app_is_weakref: ...
    def test_tooltip_double_enter_mounts_only_one: ...
    def test_save_geo_gc_is_non_blocking: ...
    def test_load_font_warns_on_fallback: ...

class TestLowOw:               # 7 tests (1 per L-OW-1..7)
    def test_interrupt_overlay_teardown_clears_border_title: ...
    def test_sdf_cache_holds_at_least_128_glyphs: ...
    def test_sdf_splash_respects_cfg_outline_width: ...
    def test_tooltip_css_no_unknown_properties: ...
    def test_min_size_backdrop_dismiss_raises: ...
    def test_apply_effect_params_accepts_slotted_cfg: ...
    def test_tooltip_long_text_x_stays_non_negative: ...

# Total: 24 tests
```

All tests use `types.SimpleNamespace` / targeted `unittest.mock.patch` /
`MagicMock(spec=...)`. No full app runs unless a widget requires a mounted DOM.
