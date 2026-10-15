# Partial Audit — Animation / Rendering / Graphics Surface

**HEAD:** `fc7975c38` on feat/textual-migration
**Worktree:** `/home/xush/.hermes/hermes-agent/.claude/worktrees/impl-rsg-inline-ghost`
**Date:** 2026-05-18
**Scope:** anim_engines, anim_orchestrator, animation, drawbraille_overlay,
drawbraille_renderer, braille_canvas, sdf_morph, sdf_splash, banner/TTE caches,
tte_runner, character_pacer, sub_agent_reasoning, thinking widget,
managed_timer_mixin, kitty_graphics, inline_media, image_bar, osc_progress,
agent_phase.

Recent AUD3 surfaces verified intact: ManagedTimerMixin idempotency,
`_animation_consumers_registered` double-register guard (animation.py:161-168),
`KittyRenderer._alloc_id` lock (kitty_graphics.py:522-534), SDFBaker timeout
+ swap-atomic cache (sdf_morph.py:106-149), `_get_sine_table` clamp+warn
wrapper (animation.py:115-134).

---

## HIGH

### H-AN-1: `AnimationClock.subscribe/unsubscribe` thread-safety assert is dead code in production

**File:** `hermes_cli/tui/animation.py:23-43, 366-369, 392-395`
**App wiring:** `hermes_cli/tui/app.py:1001-1002` (clock instantiated; `_set_event_loop_thread` **never called**)

`_event_loop_thread` is initialised to `None` at module-load. `_is_event_loop_thread()`
returns `True` whenever the registration is `None` (intentional safe-degrade for
tests). But production `HermesApp.on_mount`/`compose` **never invokes
`_set_event_loop_thread(threading.current_thread())`** — confirmed by `grep -rn`
across all of `hermes_cli/`. Only `tests/tui/test_lifecycle_ii.py:501-503` calls
it. The "THR2-11: MUST be called from the event-loop thread" assertion at
lines 366 and 392 therefore never fires in real runs; subscribe/unsubscribe from
a worker thread silently corrupts `_subscribers` (plain dict, not thread-safe).

**Fix:** call `_set_event_loop_thread()` in `HermesApp.on_mount` immediately
after `self._anim_clock = AnimationClock()` (app.py:1001), before the first
`set_interval`/subscriber call.

**Test:** new `test_anim_clock_thread_registered` — patches
`_event_loop_thread` to None pre-test, mounts HermesApp via `App.run_test`,
asserts `_event_loop_thread is threading.current_thread()` post-mount, then
calls `clock.subscribe(...)` from a worker thread (via
`threading.Thread(target=...)`) and asserts `AssertionError` is raised.

---

### H-AN-2: Async TGP image_id leak on widget unmount between encode and apply

**File:** `hermes_cli/tui/widgets/inline_media.py:282-321`

`InlineImage._prepare_tgp_async` (line 282, `@work(thread=True)`) calls
`_encode_tgp_placeholder` which allocates an image id via
`renderer._alloc_id()` (line 308) and adds it to `KittyRenderer._active_ids`
(kitty_graphics.py:530). On success it dispatches `_apply_tgp_result` via
`safe_call_from_thread`. But `_apply_tgp_result` line 313-314 short-circuits
when `not self.is_mounted`. In that case the allocated id is **never released**
— `self._image_id` is still `None`, so `on_unmount` (line 379-386) skips the
`delete_sequence` call. The id stays in `_active_ids` for the lifetime of the
`KittyRenderer` singleton, slowly growing the per-process active-id set.
Worker exception path (line 287-289) has the same leak.

**Fix:** allocate `image_id` inside `_apply_tgp_result` (main-thread), not
inside `_encode_tgp_placeholder`. Pre-encode the PNG bytes and dimensions in
the worker; build the TGP escape sequence in `_apply_tgp_result` after the
`is_mounted` check, allocating the id only when the widget is alive. Apply
the same fix to the `except` branch — if encode throws, no id has been
allocated yet.

**Test:** new `test_inline_image_async_unmount_releases_id` — patches
`_encode_tgp_placeholder` to record the `_alloc_id` call count; mounts an
`InlineImage`, sets image to a large path (> LARGE_IMAGE_BYTES) to trigger
async path, removes the widget before the worker completes, asserts
`renderer._active_ids` is empty after `await app._dom_ready`.

---

### H-AN-3: SDFBaker `_bake_lock` is a class attribute — cross-instance serialization

**File:** `hermes_cli/tui/sdf_morph.py:94, 110`

`_bake_lock = threading.Lock()` is declared as a class-level attribute, so
**every** `SDFBaker` instance shares the same lock. Concrete scenario: the
pre-Textual `sdf_splash` (`sdf_splash.py:39` spawns one baker on a thread
with `bake_timeout_s=10s`) and `SDFMorphEngine._ensure_baker` (sdf_morph.py:300,
spawned via `on_mount` worker) both acquire the same lock. If the splash
baker is still mid-`distance_transform_edt` when the overlay's engine
mounts, the overlay's bake worker blocks until the splash baker finishes
**or** its 5-second `bake_timeout_s` expires from outside (timeout is
checked between glyphs inside the lock-holder's loop — does not unblock
waiters early). This wastes the overlay's first 5-10 seconds of bake budget.

**Fix:** make `_bake_lock` an instance attribute — assign `self._bake_lock =
threading.Lock()` in `__init__`. If serialization across instances was
intentional (e.g. to protect a PIL global), document it; `_load_font` does
not need such protection (PIL `ImageFont.truetype` is thread-safe per
upstream).

**Test:** new `test_sdf_baker_instances_independent_locks` — instantiates
two `SDFBaker` objects, asserts `b1._bake_lock is not b2._bake_lock`; starts
`b1.bake("ABCDEFG")` on a daemon thread that holds the lock under a stubbed
`_bake_char` that sleeps 1s; asserts `b2.bake("X")` completes within 100 ms
(does not block on b1).

---

## MEDIUM

### M-AN-1: `DrawbrailleOverlay.show()` triggers 3 redundant `resolve_colors` calls per show

**File:** `hermes_cli/tui/drawbraille_overlay.py:722-732`

In `show()`, the lines `self.color = cfg.color`, `self.color_b =
cfg.color_secondary`, and `self.multi_color = list(cfg.multi_color)` each
fire their respective `watch_color`/`watch_color_b`/`watch_multi_color`
(lines 624-643), and each watcher unconditionally calls
`self._renderer.resolve_colors(...)` with the **same** three arguments in
every call. After the third write the renderer's cached hex is correct, but
the first two calls did extra `_resolve_color` (CSS-var lookup) +
`_rgb_cached` parses. With ~3 lookups per call this is ~9 redundant
resolutions per `show()` (every agent_running flip).

**Fix:** batch the reactives via a `_suppress_color_resolve` flag set at the
start of `show()` and cleared at the end, then call `resolve_colors` once
explicitly. Or use Textual's `with self.app.batch_update():` — but that
doesn't gate watcher firing, only DOM diff. Recommended: bypass watchers by
writing the renderer fields directly.

**Test:** spy on `_renderer.resolve_colors`; call `show(cfg)`; assert
`call_count == 1`.

---

### M-AN-2: `_AnimSurface.tick_anim` recomputes `_hex_to_rgb` for unchanged hex strings

**File:** `hermes_cli/tui/widgets/thinking.py:281-307`

Each tick the surface re-parses `background_hex`, `accent_hex`, `peak_hex`,
`chroma_a`, `chroma_b` via `_hex_to_rgb` even when the inputs haven't
changed since the last tick (the parent passes the same `peak_hex`/`bg_hex`
on most ticks; chroma_a/b drift every tick but background/accent/peak
typically don't). At 12 Hz × N thinking widgets × 5 parses/tick this is
trivial in absolute terms, but `_hex_to_rgb` does a `_normalize_hex` regex
match per call.

**Fix:** cache previous hex string → rgb on each field; recompute only when
the hex string differs.

**Test:** instrument `_hex_to_rgb` (monkey-patch with a counter); call
`tick_anim` 10× with identical kwargs; assert ≤5 calls (one per distinct
input on first tick, then 2 per tick for the drifting chroma_a/b only).

---

### M-AN-3: `KittyRenderer._alloc_id` last-resort assignment leaks the previous occupant

**File:** `hermes_cli/tui/kitty_graphics.py:522-534`

When all 256 probed IDs are live, the fall-through path at line 533 calls
`self._active_ids.add(iid)` on the **last** probed value (already in the
set), and returns it. The caller treats this id as freshly allocated and
will later issue `delete_sequence` on it — that `discard` removes the entry,
but the original owner of that id (a still-mounted `InlineImage`) is now
sharing an id with the new caller. When the original widget unmounts and
calls `delete_sequence`, it deletes the **new** widget's image instead, and
vice versa.

**Fix:** when the 256-probe loop exhausts, either (a) raise an exception (no
ids available) so the caller can fall back to halfblock, or (b) clear
`_active_ids` (assume orphaned) and restart the search. Option (a) is
simpler and matches the existing graceful-degrade pattern; option (b) needs
a global "cleanup all on the terminal" sequence.

**Test:** monkey-patch `KittyRenderer` so `_active_ids` is pre-populated with
all ids in `[1, 256]`; call `_alloc_id`; assert it raises or returns an id
not already in the set after a self-clear.

---

### M-AN-4: `SDFMorphEngine._mask_canvas.frame()` ignores explicit dot_w/dot_h bounds

**File:** `hermes_cli/tui/sdf_morph.py:285-295`, `hermes_cli/tui/braille_canvas.py:35-58`

`_mask_to_canvas` calls `canvas._chars.clear()`, then sets pixels only for
positions inside `mask[:dot_h, :dot_w]`. But `BrailleCanvas.frame()`
(line 45) computes `max_col` from **all set pixels' col indices** (`max(c
for c, _ in self._chars)`). If a previous frame had wider mask coverage
that left orphan entries beyond the current `dot_w/4`, the rendered frame
would extend past the requested width.

The `_chars.clear()` at line 291 prevents stale data from prior calls, so
the current pipeline is safe. However the contract is fragile — any future
caller that forgets to `clear()` first will produce inconsistent-width
output.

**Fix:** make `BrailleCanvas.frame(max_w=None, max_h=None)` accept explicit
bounds, defaulting to current behaviour. Or document the `_chars.clear()`
precondition in the docstring of `_mask_to_canvas`.

**Test:** add `test_mask_to_canvas_uses_explicit_bounds` — pre-populate
the engine's `_mask_canvas` with a wide pixel (e.g. x=200), call
`_mask_to_canvas` with `dot_w=10, dot_h=10`, assert returned frame is
≤5 cells wide (10 dots ÷ 2 dots/cell).

---

### M-AN-5: `DrawbrailleOverlay.on_resize` clears the global SDF noise cache

**File:** `hermes_cli/tui/drawbraille_overlay.py:611`

Every `on_resize` event calls `sdf_morph._noise_grid.cache_clear()`. The
noise cache is keyed on `(w, h, t_q)` — distinct widths/heights already
produce distinct cache entries, so the clear is redundant. With multiple
overlay instances (test fixtures, multi-pane setups), one instance's resize
wipes the cache for all instances, defeating its purpose.

**Fix:** drop the cache_clear in `on_resize`. The on_unmount path already
clears the cache when the last instance unmounts (line 593 — gated by
`_instance_count == 0`). The PRF-3 comment claims this evicts "stale (w,h)
entries" — but stale entries are LRU-evicted naturally when 200 unique keys
are exceeded; explicit clearing has no correctness benefit.

**Test:** mount two overlays, resize one, assert
`sdf_morph._noise_grid.cache_info().currsize` is unchanged (entries from
the unresized overlay survive).

---

### M-AN-6: `ImageBar.on_unmount` does not chain to `super().on_unmount`

**File:** `hermes_cli/tui/widgets/image_bar.py:168-170`

```python
def on_unmount(self) -> None:
    """HYG4-12: stop shimmer interval on widget removal..."""
    self._shimmer_stop()
```

No super chain, no `il-super-chain-1-exempt` comment. AttachmentBar →
Widget; Textual `Widget` has no `on_unmount`, but ImageBar may grow a
mixin parent in future. The hygiene gate (super-chain audit) silently
passes this site only because the file is not in the audit's owner-path
list.

**Fix:** add `parent_fn = getattr(super(), "on_unmount", None); parent_fn()
if callable(parent_fn) else None`, or add an `il-super-chain-1-exempt`
comment with the same reasoning used in `inline_media.py:378` (sibling
class).

**Test:** add `test_image_bar_on_unmount_chains` to the super-chain
invariant gate's allowlist of inspected widgets.

---

### M-AN-7: `_anim_clock_h.stop()` not guaranteed before `_anim_clock` GC

**File:** `hermes_cli/tui/app.py:1001-1002, 1214` (cited; not directly read here)

The on-shutdown loop iterates timer handles. `_anim_clock_h` is stopped, but
the `AnimationClock` object retains the `_subscribers` dict containing live
`_ClockSubscription` handles. When those subscribers' widgets unmount, they
call `clock.unsubscribe`. If the clock itself is GC'd before all
subscribers are torn down (e.g., HermesApp.__del__ races widget teardown),
the call hits a freed object. The `_handles[sub_id]` pop in `unsubscribe`
would throw `KeyError` on missing entry, then propagate.

**Fix:** in `AnimationClock.unsubscribe`, document that it must be called
strictly before the clock is GC'd; harden `_handles.pop(sub_id, None)`
(already defensive); add a `_disposed` flag set in app on_unmount that
makes `subscribe/unsubscribe` no-ops post-dispose.

**Test:** simulate teardown by setting `_disposed = True`, call
`clock.unsubscribe(99)` for an unknown id; assert no exception.

---

### M-AN-8: `_register_animation_skin_consumers` race-prone for hot-reload tests

**File:** `hermes_cli/tui/animation.py:161-178`

The boolean `_animation_consumers_registered` is module-global and never
reset. In test sessions that re-init `ThemeService` (e.g. fresh
`HermesApp` per test), the second `ThemeService.__init__` skips registering
because the flag is sticky. Cache-clear hooks (sine table, rich-to-hex)
silently stop being skin-clear-attached for subsequent test apps.

**Fix:** expose `_reset_animation_consumers_registered()` for test teardown,
or key the flag on the `ThemeService` instance rather than module-global.

**Test:** `test_skin_consumers_re_registered_per_app_init` — instantiate two
`ThemeService`s in sequence, assert both call `register_skin_consumer`
for `_clear_sine_table_cached` (use a counter).

---

## LOW

### L-AN-1: `osc_progress` does not gate on motion service

**File:** `hermes_cli/tui/osc_progress.py:50-69`

`osc_progress_start`/`osc_progress_end` check `is_supported()` but not
`app.motion.should_animate(...)`. If reduced-motion is enabled the
indeterminate taskbar progress bar still pulses (terminal-side animation).
Probably intentional — taskbar progress is non-visual to most accessibility
modes — but worth a comment-only clarification.

**Fix:** add a doc note in module header explaining the deliberate
non-gating; or gate via `Channel.OSC_PROGRESS` if motion enum supports it.

**Test:** none — documentation-only.

---

### L-AN-2: `BrailleCanvas.frame()` two-pass max scan when N is large

**File:** `hermes_cli/tui/braille_canvas.py:35-58`

The two `max(...)` generators at lines 45-46 walk `self._chars` twice
(O(2N)). For dense canvases (e.g. SDF dissolve at high resolution, N can be
~10 000), this is a measurable but minor cost. A single pass tracking both
maxima would halve the scan.

**Fix:**
```python
max_col = max_row = 0
for c, r in self._chars:
    if c > max_col: max_col = c
    if r > max_row: max_row = r
max_col += 1; max_row += 1
```

**Test:** none required — perf-only.

---

### L-AN-3: `tte_runner.iter_frames` swallows `final_gradient_stops` config error silently

**File:** `hermes_cli/tui/tte_runner.py:201-205`

The catch-all `except Exception:` at line 202 logs a warning but does not
distinguish between "skin colour fetch failed" and "TTE config raised on
assignment". The single warning message points to the wrong feedback file
("skin regression most likely") even when the failure was something else.

**Fix:** split the try block into two — one for `get_active_skin()`, one
for the `cfg.final_gradient_stops = ...` assignment — with distinct log
messages.

**Test:** monkey-patch `get_active_skin` to raise; assert log line
mentions skin failure. Then monkey-patch `setattr(cfg, ...)` to raise;
assert log line mentions TTE config failure.

---

### L-AN-4: `AnimOrchestrator.advance_carousel` uses wall-clock `time.monotonic`, can misbehave under `time.sleep` pause

**File:** `hermes_cli/tui/anim_orchestrator.py:294-296, 314-326`

Carousel intervals are tracked via `time.monotonic()`. If the process is
suspended (SIGSTOP / Ctrl-Z resume), the elapsed wall time may exceed the
interval many times over; the next tick advances exactly once instead of
treating the suspend as a single elapsed interval. Behaviour acceptable;
but a `_carousel_last_switch = now` reset on `transition_to_active` would
avoid jarring instant-switches after long suspensions.

**Fix:** add `self._carousel_last_switch = time.monotonic()` to
`transition_to_active` (orchestrator.py:432-449).

**Test:** simulate by setting `_carousel_last_switch` to `now - 999`,
invoking `transition_to_active(cfg)`, asserting subsequent
`advance_carousel(now, cfg)` does not switch on the very next tick.

---

### L-AN-5: `_fnv1a_32` walks bytes — minor: use `int.from_bytes` for short keys

**File:** `hermes_cli/tui/animation.py:101-107`

Pure-Python loop over `s.encode()` is ~4× slower than a numpy-vectorised
equivalent. Called from per-tool spinner identity; called ≤ once per tool
call. Trivial cost; flagged only for completeness.

**Fix:** keep as-is; documentation-only.

---

### L-AN-6: `_TTE_MODS` cache shared across distinct skin sessions

**File:** `hermes_cli/tui/tte_runner.py:26-35`

The module cache `_TTE_MODS` lives for the process lifetime. Reloading TTE
(e.g. after an in-process pip install in tests) won't pick up the new
module. Acceptable; documentation-only.

---

### L-AN-7: `KittyRenderer.delete_all_sequence` not paired with `_active_ids.clear()`

**File:** `hermes_cli/tui/kitty_graphics.py:519-520`

`delete_all_sequence()` returns the `a=d,d=A` sequence (deletes all images
terminal-side) but **does not clear** `self._active_ids`. After the caller
emits this sequence, the terminal has zero active images but the renderer
still believes all ids are in use → `_alloc_id` continues skipping them
until the 256-attempt loop runs out, triggering the M-AN-3 collision path.

**Fix:** make `delete_all_sequence` clear `self._active_ids` under `_id_lock`:
```python
def delete_all_sequence(self) -> str:
    with self._id_lock:
        self._active_ids.clear()
    return "\x1b_Ga=d,d=A;\x1b\\"
```

**Test:** call `_alloc_id` 100 times to populate, call
`delete_all_sequence`, assert `_active_ids == set()`.

---

### L-AN-8: `sdf_splash.run_sdf_splash` writes ANSI directly to stdout without TTY check

**File:** `hermes_cli/tui/sdf_splash.py:88-107`

The function writes `\x1b[?25l\x1b[2J\x1b[H` to `sys.stdout` unconditionally
(after the baker readiness checks). If stdout is being captured (pytest
`capsys`, CI redirection), the escape sequences end up in the captured
output. The `# il-osc-exempt: startup` annotations acknowledge this is
pre-App lifecycle, but a guard `sys.stdout.isatty()` would prevent test
output pollution and headless-CI artifacts.

**Fix:** wrap the writes in `if sys.stdout.isatty():`.

**Test:** call `run_sdf_splash(cfg)` under `capsys`; assert captured output
contains no escape sequences when isatty=False.

---

## Notes / verified clean

- ManagedTimerMixin idempotency contract is intact; `__init_subclass__` MRO
  guard works for all consumers (DrawbrailleOverlay, ThinkingWidget).
- The recent AUD3 `_NotifyListener` batch dispatch is unrelated to the
  animation pipeline.
- AUD3 `KittyRenderer._alloc_id` lock fix (kitty_graphics.py:498, 523)
  verified: lock acquired around id allocation and active-set mutation.
- Banner geo/data caches both have proper TTL + mtime invalidation +
  GC threading.
- `osc_progress` correctly handles `TMUX` wrap and gracefully swallows
  stdout write failures.
- `BrailleCanvas` empty-canvas guard at line 43 prevents the `max()`
  ValueError on `_chars={}`.
- `agent_phase.Phase` is a clean StrEnum, no transitions hidden in the
  module.
- `_animation_consumers_registered` AUD3 guard (animation.py:165-168)
  correctly prevents double-register on a single process; cross-app reset
  is M-AN-8.
- `SDFMorphEngine._ensure_baker` (sdf_morph.py:297-305) lazy init prevents
  carousel-skipped engines from allocating bakers.
- `CharacterPacer` weakref pattern (character_pacer.py:42-51) correctly
  handles `MagicMock` test stubs via the `TypeError` fallback to strong
  ref / lambda closure.

---

## Summary

22 findings: 3 HIGH, 8 MEDIUM, 8 LOW. The HIGHs concentrate around
thread-safety and resource leakage: the `AnimationClock` thread-safety
assertion is **never armed in production** (`_set_event_loop_thread`
is only called from tests); the async TGP image-id path leaks ids when
the widget unmounts between encode and apply; and `SDFBaker._bake_lock`
is a class attribute that serializes the splash and overlay bakers
unnecessarily. MEDIUMs focus on redundant work (`show()` triggers three
identical `resolve_colors` calls), state mismatches (`_alloc_id`
fall-through collision; `delete_all_sequence` not clearing
`_active_ids`), and a missing super-chain in `ImageBar`. LOWs are mostly
cosmetic / perf / TTY-safety polish. Recent AUD3 invariants verified
intact.
