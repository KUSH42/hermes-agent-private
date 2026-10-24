# Startup Optimization — Parallel TTE Producer + Template Build

**Status:** IMPLEMENTED
**Date:** 2026-05-03
**Branch base:** `feat/textual-migration`
**Addresses:** startup latency on cache miss (first run / new skin)
**Test file:** `tests/tui/test_startup_parallel_tte.py`
**Estimated tests:** 15

---

## Summary

On a cache miss the TTE startup animation has two sequential phases that can run
in parallel: (1) rendering the banner template (which requires one full
`build_welcome_banner()` call) and (2) producing TTE animation frames (which
only needs `plain_hero` + effect config). Currently the producer thread does not
start until `_ensure_startup_banner_artefacts()` returns, wasting 0.5–1.5 s
on first runs depending on how many toolsets are loaded.

This spec overlaps the two phases by starting the TTE producer thread
immediately (before the template is built), building the template on the startup
thread in parallel, then making the completed template available to `_produce()`
via a shared mutable cell. `_tick()` is unchanged — it only renders pre-built
frames from `anim_frames` and never references `template` directly. On a cache
hit the template is already built before frames are available, so this change is
a no-op on warm paths.

---

## OPT1-H1 — Start producer before `_ensure_startup_banner_artefacts`

### Problem

`cli.py:4879–4891` (inside `_play_tte_in_output_panel`):

```python
self._ensure_startup_banner_artefacts(plain_hero)   # ← blocks ~0.5-1.5 s
template = (
    self._startup_banner_template
    if isinstance(self._startup_banner_template, dict)
    else None
)
...
producer_thread = _threading.Thread(target=_produce, ...)
if not _cache_hit:
    producer_thread.start()                           # ← starts after artefacts done
```

The producer thread generates TTE frames from `plain_hero` + effect config.
Neither depends on `template`. Template is only consumed by the `_tick` playback
closure and the per-frame splice inside `_produce()`. Starting the producer after
template build is purely sequential waste.

### Fix

Four coordinated changes, all inside `_play_tte_in_output_panel`:

**1. Replace `template = ...` with `template_cell = [None]` at the existing assignment site.**

`_build_static()` (~4887), `_apply_preflight()` (~4901), and `_produce()` (~5097) all
capture `template` as a closure variable. The Python closure cell is fixed at the point
each function is defined, so `template_cell` must exist in the enclosing scope before ANY
of these functions is defined. The correct placement is the same line where `template = ...`
currently lives (just after `_ensure_startup_banner_artefacts` in the current code — but
after this change the cell is initialized *before* artefact build):

```python
# Replace this:
#   template = (self._startup_banner_template
#               if isinstance(self._startup_banner_template, dict) else None)

# With this (placed before def _build_static(), def _apply_preflight(), def _produce()):
template_cell: list = [None]
```

`template_cell[0]` starts as `None` and is filled after `_ensure_startup_banner_artefacts`
returns (see change 3 below).

**2. Update every closure that reads `template` to use `template_cell[0]`.**

Four sites inside `_play_tte_in_output_panel` reference `template`; all must be
updated. Note: `_tick()` (lines ~5193–5242) does **not** reference `template` —
it only reads pre-built frames from `anim_frames` and calls `widget.set_frame(frame)`.
Do not modify `_tick()`.

| Site | Current | After |
|------|---------|-------|
| `_build_static()` line ~4887 | `if template is not None:` | `if template_cell[0] is not None:` |
| `_apply_preflight()` line ~4901 | `if template is not None:` / `template["hero_height"]` | `tmpl = template_cell[0]; if tmpl is not None: hero_height = int(tmpl["hero_height"]); hero_width = int(tmpl["hero_width"]); ...` |
| `_produce()` line ~5097 | `self._splice_startup_banner_frame(template, raw_frame)` | `self._splice_startup_banner_frame(template_cell[0], raw_frame)` |
| cache-hit frame loop line ~5030 | `self._splice_startup_banner_frame(template, raw_frame)` | `self._splice_startup_banner_frame(template_cell[0], raw_frame)` |

**Timing note for `_apply_preflight`:** `app.call_later()` posts to the Textual
event loop, which runs concurrently with the worker thread. The event loop can
process the `_apply_preflight` callback at any point after it is enqueued —
including before `_ensure_startup_banner_artefacts` returns. Therefore:

- Move `app.call_later(_apply_preflight)` to **after** `template_cell[0]` is
  populated (i.e., immediately after the `template_cell[0] = ...` assignment in
  Step C below). This guarantees `_apply_preflight` always sees the resolved
  template and renders the blank-hero spliced preflight rather than a plain static.

`_build_static()` has no timing hazard: it is only called from `_produce()`'s
`finally` block (producer thread, after all frames; `template_cell[0]` is always
populated by then) and from the cache-hit inline loop (after artefacts are built).

**3. Move the producer start to before artefact build; populate `template_cell[0]` after; move `call_later` after population.**

This replaces the existing `_ensure_startup_banner_artefacts` call + `template = ...`
assignment + `producer_thread.start()` block (currently spread across lines 4879–5167).
`template_cell` is already initialized as `[None]` earlier (change 1).

```python
# Step B — start producer immediately on cache miss (before artefacts)
if not _cache_hit:
    producer_thread = _threading.Thread(target=_produce, daemon=True,
                                        name="hermes-tte-producer")
    producer_thread.start()

# Step C — build template in parallel (was: before producer start)
# EH-OK: if _ensure_startup_banner_artefacts raises, template_cell[0] stays None;
# _produce() falls back to Text.from_ansi(raw_frame) for remaining frames and
# _build_static() falls back to _startup_banner_static — matching existing behaviour.
self._ensure_startup_banner_artefacts(plain_hero)
template_cell[0] = (
    self._startup_banner_template
    if isinstance(self._startup_banner_template, dict)
    else None
)

# Moved from before Step B: call_later must fire after template_cell[0] is populated,
# since the event loop may process it at any time after enqueue.
app.call_later(_apply_preflight)
```

Because `_produce()` reads `template_cell[0]` per frame, frames produced during
the artefact-build window (~0.5-1.5 s) use `None` (no splice → `Text.from_ansi`).
Frames produced after `template_cell[0]` is populated use the full splice. This
is acceptable: the early frames show the animation without the static chrome, and
the final static frame always uses the resolved template.

**4. Cache-hit path: artefact build still runs before the inline frame loop.**

For cache hits the producer thread is never started; `_ensure_startup_banner_artefacts`
runs synchronously before the inline frame loop, so `template_cell[0]` is
populated before any frame splice. Behavior is identical to the current code.

**No changes to `_tick()`.**  `_tick()` only pops frames from `anim_frames` and
calls `widget.set_frame(frame)`; all splicing happens inside `_produce()` at
frame-generation time. `_tick()` never references `template`.

### Behavior table

| Path | Before | After |
|------|--------|-------|
| Cache hit | Template built → frames loaded → play | Same (template built → frames loaded → play) |
| Cache miss, template OK | Template built (~0.8s) → producer starts → prefetch wait | Producer + template build overlap; prefetch wait begins immediately; early frames unspliced, late frames spliced |
| Cache miss, template fails | Template build fail → static render → producer not started | Producer starts; template build fail → `template_cell[0]` stays `None`; all frames unspliced; static fallback used |
| App stopped during parallel build | Producer drains | Producer drains; artefact build completes (fast; swallowed exception leaves `template_cell[0] = None`) |

### Tests (15)

**TestParallelTteProducer (9)**
- `test_producer_starts_before_artefacts` — mock `_ensure_startup_banner_artefacts` to record call order; verify producer thread `.start()` is called before the mock is invoked, on cache miss
- `test_producer_not_started_on_cache_hit` — verify `producer_thread.start()` never called when `_cache_hit=True`
- `test_produce_uses_cell_value_at_frame_time` — set `template_cell[0] = None` initially; after 2 frames, set `template_cell[0] = tmpl_dict`; run `_produce()` synchronously; assert `_splice_startup_banner_frame` not called for early frames, called for later frames
- `test_produce_falls_back_when_template_none` — `template_cell[0] = None` throughout; run `_produce()` synchronously; assert all frames use `Text.from_ansi(raw_frame)` without splice
- `test_preflight_uses_resolved_template` — `app.call_later(_apply_preflight)` appears in source AFTER `template_cell[0] = ...`; run `_apply_preflight` directly with `template_cell[0]` set to a valid dict; assert `_splice_startup_banner_frame` called with blank hero (not `_build_static()`)
- `test_preflight_falls_back_when_cell_none` — run `_apply_preflight` directly with `template_cell[0] = None`; assert `_splice_startup_banner_frame` never called and `_build_static()` path used instead (widget receives static frame)
- `test_parallel_build_completes_before_playback` — prefetch wait ends after `_PREFETCH_FRAMES`; assert `template_cell[0]` is non-None (artefacts resolved on main thread before `prefetch_ready.wait()` returns)
- `test_app_stop_during_parallel_build` — `app.is_running = False` mid-producer; producer sets `_app_stopped_early`; no crash; `template_cell[0]` may be None or resolved (either acceptable)
- `test_static_frame_still_built_when_template_fails` — `_build_startup_banner_template` returns None; `template_cell[0]` stays None; static fallback used; no exception

**TestTemplateCell (6)**
- `test_cell_initialized_before_produce_defined` — verify via `inspect.getclosurevars` that `_produce`'s freevars include `template_cell` and NOT `template`; assert `isinstance(inspect.getclosurevars(_produce).nonlocals["template_cell"], list)`
- `test_cell_mutable_after_thread_start` — write `template_cell[0] = tmpl_dict` after producer thread starts; subsequent calls to `_splice_startup_banner_frame` inside `_produce()` use the updated dict (assert mock splice called with `tmpl_dict` for frames produced after the update)
- `test_splice_called_with_cell_value_in_produce` — set `template_cell[0] = expected_dict` before producer runs; run producer synchronously via `_produce()`; verify `_splice_startup_banner_frame` called with `expected_dict` for each frame
- `test_no_splice_in_produce_when_cell_none` — `template_cell[0] = None`; run producer synchronously; verify `_splice_startup_banner_frame` never called and frames use `Text.from_ansi(raw_frame)` directly
- `test_prefetch_not_blocked_by_artefact_build` — mock `_ensure_startup_banner_artefacts` to sleep 0.1 s; assert `prefetch_ready` fires before mock returns on cache miss
- `test_producer_done_after_artefact_ready` — `producer_done` is set by `_produce()`'s finally block, independently of artefact timing; assert it fires after all frames appended

---

## Implementation order

1. OPT1-H1 — single self-contained change in `_play_tte_in_output_panel`

---

## Test file layout

```python
# tests/tui/test_startup_parallel_tte.py

class TestParallelTteProducer:  # 9 tests
    ...

class TestTemplateCell:          # 6 tests
    ...

# Total: 15 tests
```

### Test setup conventions

- `pytest` + `unittest.mock`. No `pytest-asyncio` needed (all tests are synchronous).
- Extract `_produce`, `_apply_preflight`, `_build_static`, `template_cell`, and the
  event references by calling a helper that invokes `_play_tte_in_output_panel` with
  `iter_frames` and `_ensure_startup_banner_artefacts` mocked so the function returns
  after setup but before playback (`prefetch_ready.set()` + `producer_done.set()` inside
  the `iter_frames` mock after yielding N frames).
- Mock `app` as `MagicMock(is_running=True)`.
- `_splice_startup_banner_frame` patched at `hermes_cli.cli.HermesCLI._splice_startup_banner_frame`.
- `iter_frames` patched at `hermes_cli.tui.tte_runner.iter_frames`.
- No full TUI app runs required.
