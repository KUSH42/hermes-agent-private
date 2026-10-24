# TUI Spec 15 — Lifecycle II (timers, workers, shutdown discipline)

**Date:** 2026-05-13
**Status:** IMPLEMENTED
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/2026-05-13-tui-deep-audit-v2.md` (THR2-1..18)
**Severity:** HIGH (THR2-1..3); MED (THR2-4..12); LOW (THR2-13..18)
**Test file:** `tests/tui/test_lifecycle_ii.py`
**Estimated tests:** ~30

---

## Summary

Survivor lifecycle issues after specs 05/06/10 + EXC-V2 + LIFE-V2: untracked self-perpetuating timers on widgets that aren't `ManagedTimerMixin`-clean (emoji_registry, tool_group, character_pacer, several overlay timers), unguarded `call_from_thread` shutdown races, a per-line `call_from_thread` flood from BashService that starves the event loop under `find /`-style output, and a `ThemeManager._source_path` torn read between watcher thread and event loop.

Adds a `safe_call_from_thread(app, fn, *args)` helper that becomes the canonical worker→loop boundary, replacing inconsistent ad-hoc try/except patterns.

---

## THR2-1 [HIGH] `_AnimatedEmojiWidget._advance_frame` untracked recursive timer

### Problem
`emoji_registry.py:374-379`:
```python
def _advance_frame(self) -> None:
    self._frame_idx = (self._frame_idx + 1) % len(self._frames)
    self._img.image = self._frames[self._frame_idx]
    delay = self._delays[self._frame_idx] / 1000.0
    self.set_timer(delay, self._advance_frame)
```
Self-perpetuating. No `is_mounted` guard, no ManagedTimerMixin registration, no Timer handle stored to cancel. Each emoji widget leaks one timer + closure for the lifetime of the process after unmount; only an exception inside the body breaks the chain.

### Fix
1. Make `_AnimatedEmojiWidget` inherit `ManagedTimerMixin`.
2. Replace `self.set_timer(...)` with `self._register_timer(self.set_timer(...))`.
3. Top of `_advance_frame`: `if not self.is_mounted: return`.

### Tests (2)
- `test_advance_frame_post_unmount_no_op` — mount; set `_mounted=False`; call `_advance_frame`; assert `_img.image` unchanged, no further timer scheduled.
- `test_advance_frame_timer_registered` — after `on_mount`, `len(self._tracked_timers) >= 1`.

---

## THR2-2 [HIGH] `_AnimatedEmojiWidget.on_mount` worker unguarded `call_from_thread`

### Problem
`emoji_registry.py:342-360`. Worker calls `self.app.call_from_thread(self._start_animation)` raw. On app shutdown or widget unmount mid-PIL-decode, `call_from_thread` raises `RuntimeError`. `_start_animation` also lacks `is_mounted` guard before writing `self._img.image`.

### Fix
Wrap in `try/except RuntimeError`; add `if not self.is_mounted: return` at top of `_start_animation`. (Or use the new `safe_call_from_thread` helper introduced below.)

### Tests (1)
- `test_on_mount_worker_handles_shutdown` — mock `app.call_from_thread` raising `RuntimeError`; assert worker exits cleanly with debug log.

---

## THR2-3 [HIGH] BashService event-loop flood

### Problem
`services/bash_service.py:99`:
```python
for line in self._proc.stdout:
    self.app.call_from_thread(block.push_line, raw)
```
A `find /` or `cat largelog` posts thousands of marshalled calls per second to the event loop. Each call hits the Textual scheduler, runs `block.push_line` (which writes to a RichLog and triggers reflow), then yields. Animation/spinner timers trip the >16ms `log_lag` warning continuously.

### Fix
Coalesce. Mirror the pattern already used in `services/io.py`:
```python
_BATCH_LINES = 32
_BATCH_FLUSH_MS = 40

batch: list[str] = []
last_flush = time.monotonic()
for line in self._proc.stdout:
    raw = line.rstrip("\n")
    batch.append(raw)
    now = time.monotonic()
    if len(batch) >= _BATCH_LINES or (now - last_flush) * 1000 >= _BATCH_FLUSH_MS:
        safe_call_from_thread(self.app, block.push_lines, batch)
        batch = []
        last_flush = now
if batch:
    safe_call_from_thread(self.app, block.push_lines, batch)
```
Requires adding `BashOutputBlock.push_lines(lines: list[str])` that pushes in one Rich write.

### Tests (3)
- `test_bash_output_batched` — pipe a 10_000-line stream into `_exec_sync`; assert `call_from_thread` invocations ≤ 10_000 / `_BATCH_LINES` + 1.
- `test_bash_batch_flush_on_timeout` — slow producer (1 line per 50ms); assert each line still rendered within ≤80ms.
- `test_push_lines_renders_all` — `push_lines([...])` produces N RichLog entries.

---

## THR2-HELPER — `safe_call_from_thread` helper (new, required by THR2-1..3 and migration)

Add to `services/_thread_utils.py`:

```python
import logging
_log = logging.getLogger(__name__)

def safe_call_from_thread(app, fn, *args, **kwargs) -> None:
    """Marshal a call to the event loop, swallowing shutdown RuntimeError.

    Replaces ad-hoc try/except RuntimeError patterns at every worker→loop site.
    """
    if app is None:
        return
    try:
        app.call_from_thread(fn, *args, **kwargs)
    except RuntimeError:
        _log.debug("safe_call_from_thread: app shutdown; dropped %s", fn.__name__)
```

All worker→loop sites under `hermes_cli/tui/` migrate to this helper.

### Invariant gate: ILCFT-1
`tests/tui/test_invariants.py::test_no_bare_call_from_thread` — AST sweep: every `*.call_from_thread(...)` inside a `@work(thread=True)` body OR thread-target function must be inside a `try/except` OR invoked through `safe_call_from_thread`. Exemptions tagged `# il-cft-exempt: <reason>`.

---

## THR2-4 [MED] `ThemeManager._source_path` torn read

### Problem
`theme_manager.py:484, 633, 707, 736, 839`. `_source_path` is plain attribute, mutated on event loop (`_load_path`, `load_with_fallback`) and read by `_watch_loop` background thread. No lock. Hot-swap can leave `_source_mtime_ns/_source_digest` cached against the wrong path.

### Fix
Whenever `_source_path` is rebound on the event loop, atomically reset `_source_mtime_ns = 0` and `_source_digest = ""`. Use a single `_swap_source(path)` private setter that does both writes; replace all 5 raw assignments.

### Tests (1)
- `test_swap_source_resets_fingerprints` — set path A with non-zero ns/digest; call `_swap_source(B)`; assert both reset.

---

## THR2-5 — THR2-12 [MED]

Bundled fixes:
- **THR2-5:** Drop the worker-side `is_mounted` short-circuit in `tool_panel/_footer.py:381`. Always marshal via `safe_call_from_thread`; `_swap_in_real_widget` already re-checks.
- **THR2-6:** Lock `ClipboardService._spawn`'s reassignment block. Add `self._cancel_lock = threading.Lock()` in `ClipboardService.__init__`, then guard the reassignment: `with self._cancel_lock: self._cancel_evt = threading.Event()`. (`_cancel_lock` does not currently exist and must be created.)
- **THR2-7:** Track the 10s revert-SDF / preview-engine timers in `services/commands.py:466,692`. Store handle on the service; cancel in `teardown()`.
- **THR2-8:** Add `if not self.is_mounted: return` at top of `tool_group._sweep_abandoned_children`. Register timer via ManagedTimerMixin (already a Widget).
- **THR2-9:** Wrap `call_from_thread` in `overlays/_legacy.py:243,442+` with `safe_call_from_thread`.
- **THR2-10:** Add a comment block to `services/tools._state_lock` documenting the contract: "holders MUST NOT call back into `_set_view_state`." No production logic change. The companion test `test_state_lock_no_reentry` verifies the invariant by patching `_set_view_state` to assert it is not called while the lock is held by a watcher callback.
- **THR2-11:** Add `assert _is_event_loop_thread()` in `AnimationClock.subscribe`/`unsubscribe`.
- **THR2-12:** Have `_NotifyListener` wrap callbacks with `safe_call_from_thread` once, eliminating per-caller responsibility.

### Tests (~10)
One per item, plus a few integration tests for the marshalling contract.

---

## THR2-13 — THR2-18 [LOW]

Bundled hygiene:
- **THR2-13:** Log a counter when `MpvPoller.stop` join times out. Cap concurrent pollers.
- **THR2-14:** `app.on_unmount` currently sweeps only the single `_resize_timer` attribute. Introduce `app._app_timers: list[Timer]` registry (initialized to `[]` in `__init__`); any helper that arms an app-level timer appends its handle there; `on_unmount` iterates and stops all. Replaces the ad-hoc single-field sweep.
- **THR2-15:** Idempotent `_stop_countdown_timer`; add `is_mounted` short-circuit in `_tick_countdown`.
- **THR2-16:** `CharacterPacer` holds a `weakref.proxy(owner)`; stops when owner unmounts.
- **THR2-17:** Extend Spec 10's ILMIXIN-1 gate to cover `ToolGroup`.
- **THR2-18:** `_banner_data_cache.schedule_refresh` writes to `tmpfile + os.rename` so partial files never visible. Daemon thread checks a stop event between phases.

### Tests (~6)
One per item.

---

## Implementation order

Phase 1 (HIGH): introduce `safe_call_from_thread` + ILCFT-1 invariant; THR2-1, THR2-2, THR2-3.
Phase 2 (MED structural): THR2-4 (source-path swap), THR2-7, THR2-8, THR2-12.
Phase 3 (MED hygiene): THR2-5, THR2-6, THR2-9, THR2-10, THR2-11.
Phase 4 (LOW): THR2-13..18.
