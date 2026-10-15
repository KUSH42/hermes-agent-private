# Animation / Graphics — AUD4-AN Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** H-AN-1, H-AN-2, H-AN-3, M-AN-1..8, L-AN-1..8 (see `audit_2026_05_18_v2/partial_animation.md`)
**Test file:** `tests/tui/test_aud4_an_fixes.py`
**Estimated tests:** ~20 (runnable) + 3 (doc-only checks)

---

## Summary

Close 19 issues in the animation / graphics surface: `animation.py` (AnimationClock
thread-safety registration + race-prone module flag), `widgets/inline_media.py`
(async TGP image_id leak on unmount-before-callback), `sdf_morph.py` (class-level
`_bake_lock` serializing splash and overlay bakers), `kitty_graphics.py`
(`_alloc_id` last-resort collision + `delete_all_sequence` mismatch),
`drawbraille_overlay.py` (redundant `resolve_colors` thrash on `show()`,
cross-instance `_noise_grid.cache_clear` in `on_resize`), `widgets/thinking.py`
(per-tick `_hex_to_rgb` re-parses), `widgets/image_bar.py` (missing super-chain
exemption), `anim_orchestrator.py`, `tte_runner.py`, `osc_progress.py`,
`braille_canvas.py`, `sdf_splash.py`. The three HIGHs are the load-bearing
edits; everything else is hygiene/perf polish that matches existing AUD3
patterns (prior art: `KittyRenderer._alloc_id` `_id_lock`, `_get_sine_table`
clamp wrapper, `_animate_consumers_registered` double-register guard).

---

## H-AN-1 — `AnimationClock` thread-safety assert never armed in production

### Problem

`hermes_cli/tui/animation.py:23-43, 366-369, 392-395` and
`hermes_cli/tui/app.py:1001-1002`.

`_event_loop_thread` is initialised to `None` at module load. `_is_event_loop_thread()`
returns `True` whenever the registration is `None` — a safe-degrade for tests.
The production wiring **never calls `_set_event_loop_thread()`** — confirmed by
grep across `hermes_cli/`; only `tests/tui/test_lifecycle_ii.py:501-503` calls
it. The `assert _is_event_loop_thread()` at `animation.py:366` (subscribe) and
`:392` (unsubscribe) therefore never fires in real runs: subscribe/unsubscribe
from a worker thread silently corrupts the plain-dict `_subscribers`/`_handles`
fields.

```python
# hermes_cli/tui/app.py:1000-1002 (current)
# il-service-exempt: AnimationClock is a shared tick utility, not a teardown-managed service
self._anim_clock = AnimationClock()
self._anim_clock_h = self.set_interval(1 / 15, self._anim_clock.tick)
```

### Fix

Call `_set_event_loop_thread()` in `HermesApp.on_mount` immediately after
constructing the clock, before `set_interval` schedules the first tick. The
helper is already idempotent (assigns the module global) and tests that need
the bypass keep working: they either (a) explicitly call
`_set_event_loop_thread(None)` to clear, or (b) run under `App.run_test` where
`on_mount` re-records the test's event-loop thread (which is the thread
under test).

```python
# hermes_cli/tui/app.py:1000-1002 (replacement)
from hermes_cli.tui.animation import _set_event_loop_thread  # local: avoid import cycle if not already imported
# il-service-exempt: AnimationClock is a shared tick utility, not a teardown-managed service
self._anim_clock = AnimationClock()
_set_event_loop_thread()  # H-AN-1: arm subscribe/unsubscribe thread-safety assertion in production
self._anim_clock_h = self.set_interval(1 / 15, self._anim_clock.tick)  # il-timer-exempt: app-level; stopped in on_unmount
```

`_set_event_loop_thread` defaults to `threading.current_thread()` when called
with no argument (`animation.py:26-33`). `on_mount` is dispatched by Textual on
the event-loop thread, so the recorded thread is the right one.

Test-side bypass: tests that need the assert disabled (existing pattern in
`test_animation.py`) keep calling `_set_event_loop_thread(None)` in their
fixtures; no test source changes required for the bypass to keep working.

### Tests (2)

- `TestHAnClock::test_event_loop_thread_recorded_on_mount` — clear
  `animation._event_loop_thread = None` in fixture; mount `HermesApp` under
  `App.run_test`; after `await pilot.pause()`, assert
  `animation._event_loop_thread is threading.current_thread()`.
- `TestHAnClock::test_subscribe_from_worker_thread_raises` — record the
  current thread via `_set_event_loop_thread()`; create an `exception_holder: list = []`;
  spawn a `threading.Thread` that calls `clock.subscribe(lambda: None, name="t")`
  inside a try/except that appends any exception to `exception_holder`; join the
  thread and assert `exception_holder` contains an `AssertionError`. Today this
  thread silently mutates `_subscribers`; after the fix it raises.

---

## H-AN-2 — Async TGP image_id leak on widget unmount between encode and apply

### Problem

`hermes_cli/tui/widgets/inline_media.py:283-292`.

`InlineImage._prepare_tgp_async` (`@work(thread=True)`) calls
`_encode_tgp_placeholder` which calls `renderer._alloc_id()` (line 308) — the
id is added to `KittyRenderer._active_ids` under `_id_lock`. The worker then
dispatches `_apply_tgp_result` via `safe_call_from_thread`. But
`_apply_tgp_result` (lines 312-324) short-circuits at lines 314-315 when `not self.is_mounted`. In that
case the allocated id is **never released**: `self._image_id` stays `None`,
so `on_unmount` (line 379-386) skips the `delete_sequence` call. The id
remains in `_active_ids` for the lifetime of the singleton `KittyRenderer`,
slowly growing the active-id set and increasing the probability of an
`_alloc_id` 256-probe fall-through (M-AN-3).

Worker exception path (line 287-289) is **also a leak** if the exception
fires after `_alloc_id` but inside `_encode_tgp_placeholder` (e.g. `_fit_image`
raises after the id has been allocated — sequence build can OOM on
pathological inputs).

```python
# inline_media.py:282-292 (current)
@work(thread=True)
def _prepare_tgp_async(self, img: "Any", max_cols: int, max_rows: int) -> None:
    try:
        result = self._encode_tgp_placeholder(img, max_cols, max_rows)
    except Exception:
        _log.debug("InlineImage._prepare_tgp_async encode failed", exc_info=True)
        return
    if self.is_mounted:
        from hermes_cli.tui.services._thread_utils import safe_call_from_thread
        safe_call_from_thread(self.app, self._apply_tgp_result, *result)
```

### Fix

Allocate `image_id` inside `_apply_tgp_result` (main thread), not inside
`_encode_tgp_placeholder`. The worker pre-encodes the PNG bytes and dimensions;
the main-thread callback allocates the id, builds the TGP escape sequence,
and applies the result under the `is_mounted` guard. This matches the
AUD3 `KittyRenderer._alloc_id` lock-fix pattern (`kitty_graphics.py:522-534`):
allocation now occurs at the point where lifetime is owned.

Prior art: `KittyRenderer._id_lock` guards the allocate-and-mark-active
transition; we extend the same single-owner principle to the lifecycle —
only widgets that observably mount get an id.

```python
# inline_media.py: replacement (worker computes bytes; main thread allocates id + builds seq)
def _encode_tgp_payload(
    self, img: "Any", max_cols: int | None = None, max_rows: int | None = None
) -> tuple[bytes, int, int]:
    """Worker-side: return (resized_png_bytes, cols, rows). No renderer state mutation."""
    from hermes_cli.tui.kitty_graphics import _cell_px, _fit_image
    import io as _io
    if max_cols is None:
        max_cols = self.size.width or 80
    if max_rows is None:
        max_rows = self.max_rows
    cw, ch = _cell_px()
    resized, cols, rows = _fit_image(img.convert("RGBA"), max_cols, max_rows, cw, ch)
    buf = _io.BytesIO()
    resized.save(buf, format="PNG")
    return buf.getvalue(), cols, rows

@work(thread=True)
def _prepare_tgp_async(self, img: "Any", max_cols: int, max_rows: int) -> None:
    try:
        payload = self._encode_tgp_payload(img, max_cols, max_rows)
    except Exception:
        _log.debug("InlineImage._prepare_tgp_async encode failed", exc_info=True)
        return
    if not self.is_mounted:
        return  # H-AN-2: short-circuit before allocating any renderer state
    from hermes_cli.tui.services._thread_utils import safe_call_from_thread
    safe_call_from_thread(self.app, self._apply_tgp_payload, *payload)

def _apply_tgp_payload(self, png_bytes: bytes, cols: int, rows: int) -> None:
    """Main thread: allocate id + build sequence only if still mounted."""
    if not self.is_mounted:
        return  # H-AN-2: callback can still fire after worker dispatch + unmount race
    from hermes_cli.tui.kitty_graphics import (
        _get_renderer, transmit_only_sequence_from_png, build_tgp_placeholder_strips,
    )
    renderer = _get_renderer()
    image_id = renderer._alloc_id()
    seq = transmit_only_sequence_from_png(image_id, png_bytes, cols, rows)
    self._emit_raw(seq)
    self._tgp_seq = seq
    self._image_id = image_id
    self._tgp_transmitted = True
    self._tgp_placeholder_strips = build_tgp_placeholder_strips(image_id, cols, rows)
    self._rendered_rows = rows
    self.styles.height = rows
    self.refresh()
```

Sync path (line 280 — `_apply_tgp_result(*self._encode_tgp_placeholder(img))`):
Keep the original `_encode_tgp_placeholder` + `_apply_tgp_result` pair as a
back-compat shim. The sync path is already main-thread and does not suffer
from the unmount race (id allocation at line 308 happens immediately before
apply); no refactor needed.

Add `transmit_only_sequence_from_png(image_id, png_bytes, cols, rows)` to
`kitty_graphics.py` as a thin wrapper over the existing
`transmit_only_sequence` that accepts pre-encoded bytes. If the existing
helper already accepts bytes, reuse it directly.

### Behavior table

| Path | Pre-fix | Post-fix |
|---|---|---|
| Sync (small image) | Works | Unchanged |
| Async, widget still mounted at callback | Works; id tracked | Works; id allocated on callback |
| Async, widget unmounted before callback | **id leaked** in `_active_ids` | No id allocated; nothing to leak |
| Async, encode raises after alloc | **id leaked** | No id allocated yet; nothing to leak |

### Tests (2)

- `TestHAnTgpLeak::test_async_unmount_releases_no_id` — patch
  `_encode_tgp_payload` to a stub; spy on `KittyRenderer._alloc_id` (count
  calls); mount an `InlineImage`, set the image to a path > LARGE_IMAGE_BYTES
  to trigger async path, immediately `remove()` the widget before the
  worker completes (await on a controlled event), assert
  `renderer._alloc_id.call_count == 0` and `_active_ids == set()`.
- `TestHAnTgpLeak::test_async_worker_exception_no_alloc` — patch
  `_encode_tgp_payload` to raise; mount widget; trigger async path; await
  worker completion; assert `_alloc_id` never called.

---

## H-AN-3 — `SDFBaker._bake_lock` class attribute serializes baker instances

### Problem

`hermes_cli/tui/sdf_morph.py:90-104`.

```python
class SDFBaker:
    _CACHE_MAX: int = 256
    _bake_lock = threading.Lock()  # class-level → shared across all instances
    ...
    def bake(self, chars: str) -> None:
        ...
        with self._bake_lock:  # serializes with every other SDFBaker instance
```

The lock is declared as a class attribute, so **every** `SDFBaker` instance
shares one lock. Concrete scenario: `sdf_splash.run_sdf_splash` spawns a
baker on a worker thread with `bake_timeout_s=10s`. `SDFMorphEngine._ensure_baker`
spawns a second baker via `on_mount`'s worker. If the splash baker is still
mid-`distance_transform_edt` when the overlay's engine mounts, the overlay's
bake worker blocks on the splash baker's lock. The splash baker's per-glyph
timeout check (`sdf_morph.py:123`) only unblocks *itself*, not waiters — it
exits its critical section only when the loop completes or times out, so
the overlay can lose 5–10 seconds of its own bake budget.

Verified no test relies on the class-level lock: only test_invariants.py
mentions `_bake_lock` to assert it exists, not its kind. Tests in
`tests/tui/test_sdf_*.py` instantiate distinct bakers and never serialize on
the lock explicitly.

### Fix

Move `_bake_lock` into `__init__` as an instance attribute. The original
docstring claim ("Thread-safe via Event") is preserved — within a single
instance, the lock still serializes concurrent `bake` calls.

```python
# sdf_morph.py:90-105 (replacement)
class SDFBaker:
    """Bakes character glyphs to normalized SDF arrays. Thread-safe via Event."""

    _CACHE_MAX: int = 256  # SKN3-12

    def __init__(self, resolution: int = 128, font_size: int = 96,
                 timeout_s: float = 5.0) -> None:
        self._resolution = resolution
        self._font_size = font_size
        self._timeout_s = timeout_s
        self._cache: dict[str, np.ndarray] = {}
        self.ready = threading.Event()
        self.failed = threading.Event()
        self._start_time: float = 0.0
        self._bake_lock = threading.Lock()  # H-AN-3: instance-level; no cross-instance serialization
```

`PIL.ImageFont.truetype` is thread-safe per upstream — no shared global
needs protecting. `_load_font` uses a module-level lru_cache that is
read-only after first miss, also safe.

### Tests (2)

- `TestHAnBakerLock::test_instances_have_distinct_locks` — instantiate two
  `SDFBaker` objects; assert `b1._bake_lock is not b2._bake_lock`.
- `TestHAnBakerLock::test_baker_b_not_blocked_by_baker_a` — patch `b1._bake_char`
  with a stub that sleeps 1 s; launch `b1.bake("ABC")` on a daemon thread;
  while it sleeps, time `b2.bake("X")` (with a fast `_bake_char` stub) and
  assert it completes in < 100 ms.

---

## M-AN-1 — `DrawbrailleOverlay.show()` thrashes `resolve_colors` 3× per show

### Problem

`hermes_cli/tui/drawbraille_overlay.py:710-745` (reactive writes at lines 723, 725, 731) writes
`self.color`, `self.color_b`, `self.multi_color` in sequence. Each write fires
its own watcher (`watch_color`/`watch_color_b`/`watch_multi_color` at lines
624-643), and each watcher calls `self._renderer.resolve_colors(...)` with the
same three values. ~9 redundant `_resolve_color` CSS-var lookups per `show()`
(every `agent_running` flip).

### Fix

Add a `_suppress_color_resolve` flag, set it before the three writes, clear
after, then call `resolve_colors` once explicitly.

```python
# drawbraille_overlay.py: at top of show(), inside watch_color/_b/multi_color
def watch_color(self, value: str) -> None:
    if getattr(self, "_suppress_color_resolve", False):
        return
    try:
        self._ensure_renderer()
        self._renderer.resolve_colors(value, self.color_b, self.multi_color, self.app)
    except Exception:
        _log.debug("watch_color: resolve failed for %r", value, exc_info=True)

def watch_color_b(self, value: str) -> None:
    if getattr(self, "_suppress_color_resolve", False):
        return
    try:
        self._ensure_renderer()
        self._renderer.resolve_colors(self.color, value, self.multi_color, self.app)
    except Exception:
        _log.debug("watch_color_b: resolve failed for %r", value, exc_info=True)

def watch_multi_color(self, value: list) -> None:
    if getattr(self, "_suppress_color_resolve", False):
        return
    try:
        self._ensure_renderer()
        self._renderer.resolve_colors(self.color, self.color_b, value, self.app)
    except Exception:
        _log.debug("watch_multi_color: resolve failed for %r", value, exc_info=True)

# In show() (drawbraille_overlay.py:710):
def show(self, cfg: DrawbrailleOverlayCfg) -> None:
    self._ensure_orchestrator()
    self._ensure_renderer()
    if not cfg.enabled:
        return
    self._cfg = cfg
    if self._renderer._fade_state == "out":
        self._renderer.start_fade_in(cfg)
        return
    self._suppress_color_resolve = True
    try:
        self.animation = cfg.animation
        self.color = cfg.color
        self.gradient = cfg.gradient
        self.color_b = cfg.color_secondary
        # ... rest of the reactive writes unchanged ...
        self.multi_color = list(cfg.multi_color)
        # ... remaining writes ...
    finally:
        self._suppress_color_resolve = False
    # Explicit single resolve with the final values:
    try:
        self._renderer.resolve_colors(self.color, self.color_b, self.multi_color, self.app)
    except Exception:
        _log.debug("show: final resolve_colors failed", exc_info=True)
    # ... rest of show() unchanged ...
```

Initialise `self._suppress_color_resolve = False` in `__init__`.

### Tests (1)

- `TestMedAn::test_show_calls_resolve_colors_once` — spy on
  `_renderer.resolve_colors`; call `overlay.show(cfg)`; assert
  `call_count == 1` (today: 3).

---

## M-AN-2 — `_AnimSurface.tick_anim` re-parses unchanged hex strings

### Problem

`hermes_cli/tui/widgets/thinking.py:281-307`. Each tick re-parses
`background_hex`/`accent_hex`/`peak_hex` via `_hex_to_rgb` even when they
haven't changed.

### Fix

Cache previous hex string per field; recompute only on change.

```python
# tick_anim: replace the unconditional re-parses
if accent_hex != getattr(self, "_accent_hex", None):
    self._accent_hex = accent_hex
    self._dim_rgb = _hex_to_rgb(accent_hex)
if peak_hex != getattr(self, "_peak_hex", None):
    self._peak_hex = peak_hex
    self._peak_rgb = _hex_to_rgb(peak_hex)
if background_hex != getattr(self, "_background_hex", None):
    self._background_hex = background_hex
    self._background_rgb = _hex_to_rgb(background_hex)
# chroma_a/_b keep their existing on-change writes
```

### Tests (1)

- `TestMedAn::test_tick_anim_caches_hex` — monkey-patch
  `widgets.thinking._hex_to_rgb` with a counter; call `tick_anim` 10× with
  identical kwargs; assert call count ≤ 5 (first tick parses all distinct
  inputs; later ticks parse only the drifting chroma_a/_b — 0 here since
  they're also unchanged).

---

## M-AN-3 — `KittyRenderer._alloc_id` last-resort assignment leaks the previous occupant

### Problem

`hermes_cli/tui/kitty_graphics.py:522-534`. When all 256 probed ids are live,
the fall-through path at line 533 calls `self._active_ids.add(iid)` on the
**last** probed id (already in the set), and returns it. The caller treats
this id as freshly allocated; the original owner's later `delete_sequence`
removes the entry, and the two widgets now both think they own image `iid`.

### Fix

When the 256-probe loop exhausts, raise an `RuntimeError` so the caller can
fall back to halfblock. This matches the existing graceful-degrade pattern
(GraphicsCap fallback chain).

```python
# kitty_graphics.py:522-534 (replacement)
def _alloc_id(self) -> int:
    with self._id_lock:
        for _ in range(256):
            iid = self._next_id
            self._next_id = (self._next_id % 4_294_967_295) + 1
            if iid not in self._active_ids:
                self._active_ids.add(iid)
                return iid
        # M-AN-3: pool exhausted — let caller fall back to halfblock rendering.
        raise RuntimeError("KittyRenderer: image id pool exhausted (256 consecutive IDs in use)")
```

Callers (`render`, `_apply_tgp_payload` per H-AN-2, `_encode_tgp_placeholder`
back-compat path) wrap `_alloc_id` in `try/except RuntimeError` and fall back
to halfblock rendering (mirror `inline_media._prepare_halfblock`).

### Tests (1)

- `TestMedAn::test_alloc_id_exhausted_raises` — instantiate `KittyRenderer`;
  prefill `_active_ids` with `range(1, 257)` and set `_next_id = 1`; assert
  `_alloc_id()` raises `RuntimeError`.

---

## M-AN-4 — `BrailleCanvas.frame()` ignores explicit bounds; fragile contract

### Problem

`hermes_cli/tui/sdf_morph.py:285-295` and `hermes_cli/tui/braille_canvas.py:35-58`.
`_mask_to_canvas` clears the canvas before painting, so the current pipeline
is safe. But the contract is fragile — any future caller that forgets the
clear would produce inconsistent-width output.

### Fix

Add `max_w: int | None = None`, `max_h: int | None = None` to
`BrailleCanvas.frame()`. When provided, clamp the row loop to `range(min(max_h, max_row))`
and each row to `range(min(max_w, max_col))` characters. Default `None` preserves
current behaviour. Update `_mask_to_canvas` calls in `sdf_morph.py:289-295` to pass
`max_w=(dot_w // 2)`, `max_h=(dot_h // 4)` when calling `canvas.frame()`.

### Tests (1)

- `TestMedAn::test_braille_canvas_frame_respects_explicit_bounds` — set a
  pixel at col=200 on a `BrailleCanvas`; call `frame(max_w=5)`; assert
  all returned lines are ≤ 5 characters wide (each line respects max_w).

---

## M-AN-5 — `DrawbrailleOverlay.on_resize` clobbers cross-instance noise cache

### Problem

`hermes_cli/tui/drawbraille_overlay.py:611` calls
`sdf_morph._noise_grid.cache_clear()` on every resize. The cache is keyed on
`(w, h, t_q)` — distinct sizes already produce distinct cache entries; the
explicit clear is redundant and (more importantly) wipes entries that other
mounted overlays might still need. `on_unmount` at line 593 already gates
cache_clear on `_instance_count == 0`.

### Fix

Delete the `_noise_grid.cache_clear()` call at line 611. Keep the on_unmount
gated clear at line 593.

### Tests (1)

- `TestMedAn::test_on_resize_preserves_cache_entries` — populate
  `_noise_grid` with one entry by calling it with `(10, 10, 0)`; mount an
  overlay (or stub the resize event handler), fire `on_resize` with a
  different size; assert
  `sdf_morph._noise_grid.cache_info().currsize >= 1` (entry not wiped).

---

## M-AN-6 — `ImageBar.on_unmount` missing super chain / exempt comment

### Problem

`hermes_cli/tui/widgets/image_bar.py:168-170`. No super chain, no
`il-super-chain-1-exempt` annotation. `AttachmentBar`'s parent has no
`on_unmount`, but the hygiene gate flags this as a latent risk.

### Fix

Add the safe-getattr super pattern used elsewhere (per `feedback_super_chain_safe_getattr.md`):

```python
def on_unmount(self) -> None:
    """HYG4-12: stop shimmer interval on widget removal to prevent in-flight tick races."""
    self._shimmer_stop()
    parent_fn = getattr(super(), "on_unmount", None)
    if callable(parent_fn):
        parent_fn()
```

### Tests (1)

- `TestMedAn::test_image_bar_on_unmount_chains` — mock the parent class's
  `on_unmount` method; call `ImageBar.on_unmount()`; assert the parent mock
  was called, or (if no parent has `on_unmount`) assert no `AttributeError`
  was raised.

---

## M-AN-7 — `_anim_clock_h.stop()` not guaranteed before `_anim_clock` GC

### Problem

`hermes_cli/tui/animation.py:390-399` and `hermes_cli/tui/app.py:1001`. When
the app tears down, `_anim_clock_h` is stopped but `_subscribers` may still
hold live `_ClockSubscription` handles. Subscriber widgets may unmount and
call `clock.unsubscribe` against an effectively-disposed clock.

### Fix

Add a `_disposed: bool = False` flag to `AnimationClock.__init__`. Set it
from `HermesApp.on_unmount` (after `_anim_clock_h.stop()`). Make
`subscribe`/`unsubscribe`/`tick` no-op when `_disposed`. `unsubscribe` is
already defensive (`pop(..., None)`); the flag makes the no-op explicit and
covers `subscribe` too.

```python
# animation.py: AnimationClock.__init__
self._disposed: bool = False

# subscribe (before the assert):
if self._disposed:
    return _ClockSubscription(self, -1)  # detached handle

# unsubscribe (replace body):
def unsubscribe(self, sub_id: int) -> None:
    if self._disposed:
        return
    assert _is_event_loop_thread(), (...)
    self._subscribers.pop(sub_id, None)
    self._sub_names.pop(sub_id, None)
    self._subscriber_failures.pop(sub_id, None)
    self._handles.pop(sub_id, None)

# tick: early-return if _disposed.

# app.py: in on_unmount, after stopping _anim_clock_h:
if getattr(self, "_anim_clock", None) is not None:
    self._anim_clock._disposed = True
```

### Tests (1)

- `TestMedAn::test_disposed_clock_subscribe_unsubscribe_noop` — set
  `clock._disposed = True`; call `clock.unsubscribe(999)`; assert no
  exception. Call `clock.subscribe(lambda: None, name="t")`; assert the
  returned handle's `sub_id == -1` and `clock._subscribers` is empty.

---

## M-AN-8 — `_animation_consumers_registered` sticky across hot-reload tests

### Problem

`hermes_cli/tui/animation.py:161-178`. The module-global boolean is never
reset. Test sessions that re-init `ThemeService` per test (fresh `HermesApp`)
silently skip registering the sine-table / rich-to-hex cache-clear hooks for
subsequent apps.

### Fix

Expose `_reset_animation_consumers_registered()` for test teardown. Document
that production never calls it. The flag stays module-global so production
single-process semantics are unchanged.

```python
def _reset_animation_consumers_registered() -> None:
    """Test-only: reset the dedup flag so a fresh ThemeService re-registers consumers."""
    global _animation_consumers_registered
    _animation_consumers_registered = False
```

### Tests (1)

- `TestMedAn::test_reset_re_registers_consumers` — call
  `_register_animation_skin_consumers()`; assert flag True; call
  `_reset_animation_consumers_registered()`; assert flag False; call
  register again; spy on `register_skin_consumer` and assert it received
  `_clear_sine_table_cached` on the second registration.

---

## LOW-tier fixes (L-AN-1..8)

### L-AN-1 — `osc_progress` doc-only motion-gating note

**Problem:** `hermes_cli/tui/osc_progress.py:50-69` checks `is_supported()`
but not `app.motion.should_animate(...)`. Intentional but undocumented.

**Fix:** Add a docstring/header comment to the module explaining the
deliberate non-gating (taskbar progress is non-visual; reduced-motion does
not apply). No code change.

**Test:** None (doc only).

### L-AN-2 — `BrailleCanvas.frame()` two-pass max scan

**Problem:** `braille_canvas.py:45-46` walks `self._chars` twice; trivial
perf cost.

**Fix:** Single-pass max tracking:

```python
max_col = max_row = 0
for c, r in self._chars:
    if c > max_col: max_col = c
    if r > max_row: max_row = r
max_col += 1
max_row += 1
```

**Test:** `TestLowAn::test_braille_frame_single_pass_correct` — populate
canvas with 4 distinct (col,row) pairs; call `frame()`; assert returned
geometry matches pre-fix output (regression check).

### L-AN-3 — `tte_runner.iter_frames` conflates two failure modes

**Problem:** `tte_runner.py:201-205` — single `except Exception` covers
both `get_active_skin()` and `cfg.final_gradient_stops` assignment;
warning message ("skin regression most likely") is wrong for the second.

**Fix:** Split into two try blocks with distinct log messages.

**Test:** `TestLowAn::test_skin_failure_logged_distinctly` — patch
`get_active_skin` to raise; capture log; assert message mentions skin.
Patch `tc.frame_rate = X` (or the gradient assign) to raise; assert
message mentions TTE config.

### L-AN-4 — `AnimOrchestrator.advance_carousel` post-suspend jitter

**Problem:** `anim_orchestrator.py:432-449` (`transition_to_active`) does
not reset `_carousel_last_switch`; long suspend → instant switch on resume.

**Fix:** Add `self._carousel_last_switch = time.monotonic()` to
`transition_to_active`.

**Test:** `TestLowAn::test_transition_resets_carousel_clock` — set
`_carousel_last_switch = time.monotonic() - 999`; call
`transition_to_active(cfg)`; immediately call `advance_carousel(now, cfg)`;
assert no switch fires on the very next tick.

### L-AN-5 — `_fnv1a_32` perf doc-only

**Problem:** `animation.py:101-107` — pure-Python loop; ≤1 call per tool;
trivial cost.

**Fix:** None — documentation-only acknowledgment in module header.

**Test:** None (doc only).

### L-AN-6 — `_TTE_MODS` cache doc-only

**Problem:** `tte_runner.py:26-35` — process-lifetime cache; in-process
reload won't pick up new modules. Acceptable.

**Fix:** None — documentation-only.

**Test:** None (doc only).

### L-AN-7 — `delete_all_sequence` not paired with `_active_ids.clear()`

**Problem:** `kitty_graphics.py:519-520`. Terminal-side delete-all leaves
the renderer believing all ids are still in use → accelerates M-AN-3
collision path.

**Fix:**

```python
def delete_all_sequence(self) -> str:
    with self._id_lock:
        self._active_ids.clear()
    return "\x1b_Ga=d,d=A;\x1b\\"
```

**Test:** `TestLowAn::test_delete_all_clears_active_ids` — call
`_alloc_id` 5 times; call `delete_all_sequence`; assert
`renderer._active_ids == set()`.

### L-AN-8 — `sdf_splash` writes ANSI to stdout without TTY check

**Problem:** `sdf_splash.py:91-92, 100-101, 106-107` — writes
`\x1b[?25l\x1b[2J\x1b[H` unconditionally; pollutes pytest `capsys` and
CI captured output.

**Fix:** Wrap each write with `if sys.stdout.isatty():`. The frame-write
loop also needs the guard; if `isatty()` is False, skip frame emission
and the function effectively becomes a sleep (the timing loop stays for
splash budget accounting).

```python
_tty = sys.stdout.isatty()
try:
    if _tty:
        sys.stdout.write("\x1b[?25l\x1b[2J\x1b[H")
        sys.stdout.flush()
    while time.monotonic() < deadline:
        ...
        if frame and _tty:
            sys.stdout.write("\x1b[H" + frame)
            sys.stdout.flush()
        time.sleep(1 / 15)
finally:
    if _tty:
        sys.stdout.write("\x1b[?25h\x1b[2J\x1b[H")
        sys.stdout.flush()
```

**Test:** `TestLowAn::test_run_sdf_splash_no_output_without_tty` — patch
`sys.stdout.isatty` to return False; run `run_sdf_splash` with a tiny
`total_duration_s=0.05`; capture stdout via `capsys`; assert captured
output contains no `\x1b` bytes.

---

## Implementation order

1. **H-AN-1** (`_set_event_loop_thread` in `on_mount`) — single-line wiring;
   establishes the thread-safety foundation for AnimationClock.
2. **H-AN-3** (`_bake_lock` instance) — small surgical move; no dependencies.
3. **M-AN-3** (`_alloc_id` exhaustion raises) — must land **before** H-AN-2,
   so H-AN-2's main-thread allocation has a defined failure mode.
4. **L-AN-7** (`delete_all_sequence` clears active_ids) — small fix that
   slows the M-AN-3 path; ship alongside.
5. **H-AN-2** (TGP image-id leak) — moves allocation to main thread;
   touches `inline_media.py` + `kitty_graphics.py` helper for png-bytes seq.
6. **M-AN-7** (clock `_disposed` flag) — follows from H-AN-1 (consistent
   clock-lifecycle posture).
7. **M-AN-8** (`_reset_animation_consumers_registered`) — test-only hook;
   independent.
8. **M-AN-1** (`show()` resolve_colors batch) — local to overlay; independent.
9. **M-AN-2** (thinking hex cache) — local; independent.
10. **M-AN-5** (drop on_resize cache_clear) — single line; independent.
11. **M-AN-4** (BrailleCanvas.frame bounds) — touches signature; ship after
    M-AN-5 to keep sdf_morph diff isolated.
12. **M-AN-6** (ImageBar super chain) — independent.
13. **L-AN-1..8** — batch by file; all small and independent of HIGH/MED.

---

## Test file layout

```python
# tests/tui/test_aud4_an_fixes.py

class TestHAnClock:       # 2 tests (H-AN-1)
class TestHAnTgpLeak:     # 2 tests (H-AN-2)
class TestHAnBakerLock:   # 2 tests (H-AN-3)
class TestMedAn:          # 8 tests (M-AN-1..8, one per issue)
class TestLowAn:          # 5 runnable tests + 3 doc-only (L-AN-1/5/6 check comment existence; L-AN-2/3/4/7/8 are code fixes)
# Total: ~20 runnable tests + 3 comment checks
```

All tests use `types.SimpleNamespace` / targeted mocks. H-AN-1's first test
needs `App.run_test` (mounted DOM); all others are unit-level.

L-AN-1/L-AN-5/L-AN-6 are doc-only issues: verify a comment/docstring exists with
`assert "string" in inspect.getsource(...)` or similar — no code fix needed.
