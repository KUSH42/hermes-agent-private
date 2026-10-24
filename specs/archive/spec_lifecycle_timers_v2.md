# Lifecycle, Timers, and Resource Cleanup v2 (SPEC-LIFE-V2)

**Status:** IMPLEMENTED
**Date:** 2026-05-13
**Branch base:** `feat/textual-migration`
**Addresses:** APP-H1, APP-L3, SVC-M2 (clipboard Timer), COMP-AUDIT-H7 (path walker), STR-PARTIAL-UNBOUNDED, STR-CLASSIFIER-POOL-LEAK, CFR-1 (crossfade leak), TMP-1 (thumbnail temp), TTE-1 (replay race), KTY-1 (cell-px cache), SDF-2 (splash escape), CCH-1 (engine reset)
**Priority:** P2
**Test files:** extend `tests/tui/test_taud2_widget_lifecycle_teardown.py`, new `tests/tui/test_app_shutdown_metrics_timer.py`, new `tests/tui/test_clipboard_service_timer_cleanup.py`, new `tests/tui/test_path_search_unmount_cancels_walker.py`, new `tests/tui/test_classifier_pool.py`, extend `tests/tui/test_anim_orchestrator.py` (add `TestPhaseSignalCrossfadeChain`), new `tests/tui/test_media_player_cleanup.py`, new `tests/tui/test_tte_widget_rapid_replay.py`, new `tests/tui/test_kitty_resize.py`, new `tests/tui/test_response_flow_partial_cap.py`, new `tests/tui/test_sdf_splash_keyboard_interrupt.py`
**Estimated tests:** 24

---

## Summary

Twelve lifecycle/resource bugs span 4 surfaces but share one shape: a resource is acquired, the cleanup path either misses a code arm or runs while a peer is still using the resource. They don't cluster geographically but they cluster behaviourally — each is one missing `finally`, one missing `is_mounted` guard, or one missing cancel.

This spec bundles them so an SRE-style cleanup review covers them at once. Per-fix detail is condensed; each fix below maps to a finding in the 2026-05-13 audit.

---

## LIFE-V2-1 — App timer sweep on shutdown

`app.py:877` (`_metrics_h`) and `app.py:1878+` (`_status_error_timer`) — neither handle is in the `on_unmount` sweep tuple at `app.py:1049-1050`. Add both to the tuple:
```python
for _attr in ("_anim_clock_h", "_spinner_h", "_fps_h", "_duration_h",
              "_sessions_poll_timer", "_git_poll_h", "_resize_timer",
              "_metrics_h", "_status_error_timer"):
```
`_status_error_timer` may not exist at mount time; the existing `getattr(self, _attr, None)` guard handles that safely. Tests: `test_app_shutdown_metrics_timer.py` × 2:
- `test_metrics_timer_stopped_on_unmount`: mock `set_interval`; assert returned handle's `.stop()` is called during `on_unmount`.
- `test_status_error_timer_stopped_on_unmount`: set `app._status_error_timer` to a mock Timer; assert `.stop()` called during `on_unmount`.

## LIFE-V2-2 — Resize debounce timer managed

`app.py:977` — `_resize_timer` is already in the `on_unmount` sweep (per LIFE-V2-1's updated tuple). However, a resize event received between the last `_resize_timer.stop()` call and unmount completes creates a new `set_timer` handle that is never stopped. Fix: in `on_resize` (`app.py:972`), guard against mounting state before creating a new timer:
```python
def on_resize(self, event: "events.Resize") -> None:
    if not self.is_mounted:
        return
    if self._resize_timer is not None:
        self._resize_timer.stop()
    self._resize_timer = self.set_timer(self._RESIZE_DEBOUNCE_S, self._flush_resize)
```
This depends on LIFE-V2-1 completing first (the existing sweep already covers `_resize_timer`; the guard prevents creating new timers after unmount begins). Tests: extend `tests/tui/test_taud2_widget_lifecycle_teardown.py` × 1:
- `test_resize_after_unmount_no_new_timer`: call `on_resize` after `is_mounted` returns False; assert `set_timer` not called.

## LIFE-V2-3 — ClipboardService Timer cleanup

`services/clipboard.py:76` creates `threading.Timer` per probe, never cancels. 80 daemon threads accumulate during paste loops.

Fix:

1. In `ClipboardService.__init__` add: `self._probe_timer: threading.Timer | None = None`

2. In `_spawn()`, replace:
```python
threading.Timer(timeout, lambda: _maybe_dispatch(False)).start()
```
with:
```python
self._probe_timer = threading.Timer(timeout, lambda: _maybe_dispatch(False))
self._probe_timer.start()
```

3. In `cancel_in_flight()`, add cancel after the `set()` call:
```python
def cancel_in_flight(self) -> None:
    self._cancel_evt.set()
    if self._probe_timer is not None:
        self._probe_timer.cancel()
        self._probe_timer = None
```

4. In `_maybe_dispatch`, after `fired_once.set()` add cancel:
```python
def _maybe_dispatch(result: bool) -> None:
    if not evt.is_set() and not fired_once.is_set():
        fired_once.set()
        if self._probe_timer is not None:
            self._probe_timer.cancel()
            self._probe_timer = None
        self._dispatch(on_done, result)
```

Tests: `test_clipboard_service_timer_cleanup.py` × 2:
- `test_probe_timer_cancelled_on_cancel_in_flight`: call `probe()`; call `cancel_in_flight()`; assert `_probe_timer.cancel()` was called (mock the Timer).
- `test_probe_timer_cancelled_when_worker_fires_first`: call `probe()` with a fast worker; let worker complete; assert timer is cancelled before callback fires.

## LIFE-V2-4 — HermesInput cancels in-flight path walker on unmount

`input/widget.py:252-255` — `on_unmount` stops debounce timer only. Does not bump `_path_search_token` or cancel `PathSearchProvider` workers. `PathSearchProvider` (`path_search.py:75`) mounts on the app (see `app.py:799`) and has no `on_unmount`.

Fix A — extend `HermesInput.on_unmount` (already at `input/widget.py:252`):
```python
def on_unmount(self) -> None:
    if self._path_debounce_timer is not None:
        self._path_debounce_timer.stop()
        self._path_debounce_timer = None
    self._path_search_token += 1  # invalidate any in-flight batches
    try:
        from hermes_cli.tui.path_search import PathSearchProvider
        provider = self.app.query_one(PathSearchProvider)
        provider.workers.cancel_group("path-search")
    except Exception:
        _log.debug("HermesInput.on_unmount: PathSearchProvider not found", exc_info=True)
```
(`workers.cancel_group` is a valid `WorkerManager` API in Textual 8.x.)

Fix B — add `on_unmount` to `PathSearchProvider` in `path_search.py` (new method after `search()`):
```python
def on_unmount(self) -> None:
    self.workers.cancel_group("path-search")
```

Tests: `test_path_search_unmount_cancels_walker.py` × 2:
- `test_hermes_input_unmount_bumps_token_and_cancels`: assert `_path_search_token` incremented and `provider.workers.cancel_group` called.
- `test_path_search_provider_on_unmount_cancels`: call `PathSearchProvider.on_unmount()` directly; assert `workers.cancel_group("path-search")` called.

## LIFE-V2-5 — `_partial` capped at 64 KiB

`response_flow.py:1160` — `self._partial += chunk` is unbounded. Cap by appending first then trimming (to avoid incorrectly capping a single large chunk before the append):
```python
self._partial += chunk
if len(self._partial) > 65536:
    _log.warning("[STREAM-BUF] partial overflow; dropping oldest %d bytes",
                 len(self._partial) - 65536)
    self._partial = self._partial[-65536:]
```
Replace the two-line block at lines 1158-1160 (the `rsplit` branch assigns `self._partial = chunk.rsplit(...)`, so cap applies only to the `else` branch at line 1160):
```python
else:
    self._partial += chunk
    if len(self._partial) > 65536:
        _log.warning("[STREAM-BUF] partial overflow; dropping oldest %d bytes",
                     len(self._partial) - 65536)
        self._partial = self._partial[-65536:]
```
Tests: `test_response_flow_partial_cap.py` × 2:
- `test_partial_capped_at_65536`: feed a 100 KiB chunk; assert `len(self._partial) <= 65536`.
- `test_partial_cap_warning_logged`: feed chunks to exceed threshold; assert `_log.warning` called with `[STREAM-BUF]`.

## LIFE-V2-6 — Classifier pool cooperative cancel

`services/tools.py:42-54` — `_classify_with_timeout` submits `classify_content` directly. `Future.cancel()` at line 46 returns `False` when the worker is RUNNING; the thread occupies the pool for the full 50 ms budget. 4 concurrent giant payloads saturate the 4-thread pool.

Fix — add `_classify_with_cancel` as a module-level function in `services/tools.py`:
```python
def _classify_with_cancel(payload: object, cancel_event: threading.Event) -> "ClassificationResult":
    """classify_content wrapper that polls cancel_event and returns TEXT early if set."""
    from hermes_cli.tui.content_classifier import classify_content, ClassificationResult
    from hermes_cli.tui.tool_payload import ResultKind
    if cancel_event.is_set():
        return ClassificationResult(kind=ResultKind.TEXT, confidence=0.0)
    return classify_content(payload)
```

Then replace `_classify_with_timeout` body:
```python
def _classify_with_timeout(payload: "Any") -> "Any":
    global _pool_starvation_count
    cancel_event = threading.Event()
    fut = _CLASSIFIER_EXECUTOR.submit(_classify_with_cancel, payload, cancel_event)
    try:
        return fut.result(timeout=_CLASSIFIER_TIMEOUT_S)
    except concurrent.futures.TimeoutError:
        cancel_event.set()
        _pool_starvation_count += 1
        logger.warning(
            "classifier exceeded 50ms budget; falling back to TEXT (starvation_count=%d)",
            _pool_starvation_count,
        )
        from hermes_cli.tui.content_classifier import ClassificationResult
        from hermes_cli.tui.tool_payload import ResultKind
        return ClassificationResult(kind=ResultKind.TEXT, confidence=0.0)
```

Note: `classify_content` itself has internal deadline checks (`content_classifier.py:65, 78, 125`) that already log and return early; the `cancel_event` gives the pool an additional signal to drop enqueued work before it even starts.

`services/tools.py` already imports `threading` at line 6 — no new import needed. Tests: `test_classifier_pool.py` × 3:
- `test_cancel_event_set_on_timeout`: mock `_CLASSIFIER_EXECUTOR.submit` to return a Future that times out; assert `cancel_event.set()` was called.
- `test_classify_with_cancel_returns_text_if_cancelled`: call `_classify_with_cancel(payload, set_event)` where event is pre-set; assert returns `ResultKind.TEXT`.
- `test_starvation_count_increments_on_timeout`: call `_classify_with_timeout` twice with a Future that always times out; assert `_pool_starvation_count == 2`.

## LIFE-V2-7 — Carousel crossfade commits predecessor before overwrite

`anim_orchestrator.py:384-400` — `on_phase_signal` already guards against early-flight overwrites (`progress < 0.5`, lines 384-391). When `progress >= 0.5` the guard does not fire and the function falls through to line 396, overwriting `_carousel_crossfade` without committing `engine_b` as the new `_current_engine_instance`. This leaks the predecessor engine.

Fix: insert a commit block immediately after the early-flight return (after line 391, before line 393) in `on_phase_signal`:
```python
# 5C: early-flight guard
if (self._carousel_crossfade is not None
        and self._carousel_crossfade.progress < 0.5):
    if next_key in self._carousel_engines:
        self._carousel_idx = self._carousel_engines.index(next_key)
    self._carousel_key = next_key
    return

# Commit predecessor when crossfade is in late flight (progress >= 0.5)
if self._carousel_crossfade is not None:
    self._current_engine_instance = self._carousel_crossfade.engine_b

eng_a = (self._current_engine_instance
         or (_ENGINES.get(self._carousel_key) or _ENGINES["dna"])())
```
(The rest of the method is unchanged.)

Tests: extend `tests/tui/test_anim_orchestrator.py` with class `TestPhaseSignalCrossfadeChain` × 2:
- `test_late_flight_crossfade_commits_engine_b`: set `_carousel_crossfade.progress = 0.7`; call `on_phase_signal` with a new phase; assert `_current_engine_instance is old_engine_b`.
- `test_early_flight_crossfade_not_overwritten`: set `_carousel_crossfade.progress = 0.3`; call `on_phase_signal`; assert `_carousel_crossfade` is unchanged.

## LIFE-V2-8 — Thumbnail temp file cleanup on failure

Two helpers leak temp files:

**`_fetch_youtube_thumbnail` (`media_player.py:261-280`):** `mkstemp` at line 274 runs inside the `try` block. If `urlretrieve` at line 277 fails, the except at line 279 returns `None` without unlinking `tmp_path`.

Fix — replace the function:
```python
def _fetch_youtube_thumbnail(url: str) -> str | None:
    import os
    tmp_path: str | None = None
    try:
        from urllib.request import urlretrieve
        parsed = urlparse(url)
        qs = parse_qs(parsed.query)
        if "v" in qs:
            vid_id = qs["v"][0]
        elif "youtu.be" in parsed.netloc:
            vid_id = parsed.path.lstrip("/").split("?")[0]
        else:
            return None
        thumb_url = f"https://img.youtube.com/vi/{vid_id}/mqdefault.jpg"
        fd, tmp_path = tempfile.mkstemp(suffix=".jpg")
        os.close(fd)
        urlretrieve(thumb_url, tmp_path)
        return tmp_path
    except Exception:  # il-ex-1-exempt: network or filesystem failure fetching thumbnail
        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        return None
```

**`_extract_video_thumbnail` (`media_player.py:283-304`):** `mkstemp` at line 288. When `ffmpeg` exits with `returncode != 0` the function falls to `return None` at line 304 without unlinking `tmp_path`. The exception arm also silently drops it.

Fix — replace the function body (after the `shutil.which` guard):
```python
fd, tmp_path = tempfile.mkstemp(suffix=".jpg")
import os
os.close(fd)
try:
    result = subprocess.run(
        ["ffmpeg", "-i", path_or_url, "-vframes", "1", "-ss", "00:00:01",
         tmp_path, "-y", "-loglevel", "quiet"],
        capture_output=True, timeout=15,
    )
    if result.returncode == 0:
        return tmp_path
    os.unlink(tmp_path)  # clean up on non-zero exit
except Exception:  # il-ex-1-exempt: ffmpeg timed out or was killed — no thumbnail
    try:
        os.unlink(tmp_path)
    except OSError:
        pass
return None
```

Tests: `tests/tui/test_media_player_cleanup.py::TestThumbnailCleanup` × 2:
- `test_extract_video_thumbnail_nonzero_returncode_unlinks`: mock `subprocess.run` to return `returncode=1`; mock `tempfile.mkstemp`; assert `os.unlink(tmp_path)` called.
- `test_fetch_youtube_thumbnail_urlretrieve_failure_unlinks`: mock `urlretrieve` to raise; mock `tempfile.mkstemp`; assert `os.unlink(tmp_path)` called.

## LIFE-V2-9 — TTEWidget rapid-replay race

`widgets/tte_widget.py:39-98` — `_run_animation` is `@work(thread=True, exclusive=True)` which means Textual cancels the previous worker when a new one starts. The worker already captures `done_event` at line 73 (`done_event = self._done_event`). The race is: `play()` calls `stop()` (line 47), which calls `_done_event.set()` and sets `_done_event = None` (lines 60-62); then `play()` assigns `self._done_event = done_event` (line 48) and starts `_run_animation`. If the old worker was still running past line 73 it holds the *old* captured reference, so the `finally` block sets the old event — correct. The real gap is that the `exclusive=True` cancel does not guarantee the old worker's `finally` runs before the new `done_event` is set.

Fix — pass `done_event` as an explicit argument to `_run_animation` so there is no shared mutable state via `self._done_event`:

In `play()`:
```python
def play(self, effect_name: str, text: str, params: dict[str, object] | None = None,
         done_event: "Any | None" = None) -> None:
    self.stop()
    self._done_event = done_event
    self.add_class("active")
    self._run_animation(effect_name, text, params, done_event)  # pass explicitly
```

Change `_run_animation` signature:
```python
@work(thread=True, exclusive=True)
def _run_animation(self, effect_name: str, text: str,
                   params: dict[str, object] | None = None,
                   done_event: "Any | None" = None) -> None:
```
Remove the `done_event = self._done_event` capture at line 73 — it is now a parameter. The rest of the method is unchanged.

Tests: `tests/tui/test_tte_widget_rapid_replay.py` × 2:
- `test_rapid_replay_done_event_fired_once`: call `play()` twice in quick succession with distinct events; assert each event's `.set()` called exactly once.
- `test_stop_before_play_does_not_clobber_new_event`: call `play(done_event=e1)`; immediately call `play(done_event=e2)`; assert `e2.set()` eventually called (not e1 again).

## LIFE-V2-10 — kitty cell-px cache invalidates on resize

`kitty_graphics.py:334` — `_cell_px_cache` is a module-global `tuple[int, int] | None`. `_reset_cell_px_cache()` at line 387 exists but is only called from tests. On a real terminal resize the cache remains stale for the session.

Fix — call `_reset_cell_px_cache()` at the top of `HermesApp.on_resize` in `app.py` (line 972), before the debounce timer is set:
```python
def on_resize(self, event: "events.Resize") -> None:
    from hermes_cli.tui import kitty_graphics as _kg
    _kg._reset_cell_px_cache()
    if not self.is_mounted:   # from LIFE-V2-2
        return
    if self._resize_timer is not None:
        self._resize_timer.stop()
    self._resize_timer = self.set_timer(self._RESIZE_DEBOUNCE_S, self._flush_resize)
```
Calling it before the debounce means the cache is cleared immediately on each resize event; any subsequent Kitty image render in `_flush_resize` gets fresh dimensions. The 60 ms debounce on the flush is acceptable — a stale cache during that window is not a correctness issue.

Tests: `tests/tui/test_kitty_resize.py` × 1:
- `test_resize_clears_cell_px_cache`: set `kitty_graphics._cell_px_cache = (8, 16)`; call `app.on_resize(mock_event)`; assert `kitty_graphics._cell_px_cache is None`.

## LIFE-V2-11 — sdf_splash escape on hang

`sdf_splash.py:35` — `baker.bake(text)` is synchronous on the main thread **before** the `try/finally` block (which is at lines 55-68). A PIL/font-load hang here leaves the terminal in its normal state (cursor visible, no screen clear — those happen at line 50 which is also after `baker.bake`), so the existing `finally` does not help. If bake hangs, the user has no escape.

Fix — add module-level imports to `sdf_splash.py`:
```python
import logging
import threading
_log = logging.getLogger(__name__)
```

Then replace the bare `baker.bake(text)` call at line 35 with:
```python
bake_done = threading.Event()
bake_exc: list[BaseException] = []

def _bake() -> None:
    try:
        baker.bake(text)
    except BaseException as e:
        bake_exc.append(e)
    finally:
        bake_done.set()

t = threading.Thread(target=_bake, daemon=True)
t.start()
if not bake_done.wait(timeout=10.0):
    # Font load timed out — skip splash entirely.
    _log.warning("sdf_splash: baker.bake timed out; skipping splash")
    return
if bake_exc:
    _log.warning("sdf_splash: baker.bake failed: %s", bake_exc[0])
    return
```
The rest of `run_sdf_splash` is unchanged.

Tests: `tests/tui/test_sdf_splash_keyboard_interrupt.py` × 1:
- `test_bake_timeout_returns_without_splash`: patch `hermes_cli.tui.sdf_splash.threading.Event` so that the mock instance's `wait()` returns `False`; patch `hermes_cli.tui.sdf_splash.threading.Thread` to avoid spawning real threads; assert `run_sdf_splash` returns without calling `sys.stdout.write` with the cursor-hide escape (`\x1b[?25l`).

## LIFE-V2-12 — Engine `on_reset` protocol

`anim_engines/_special.py:176` (Sierpinski `_trail`) and `anim_engines/_special.py:347` (MatrixRain `_trail`) — both store a `TrailCanvas` that accumulates heat. `AnimOrchestrator` caches engines by key (see `anim_orchestrator.py:112-115`); carousel away-and-back reuses the same instance with stale heat.

Fix A — add `on_reset()` to both engine classes in `anim_engines/_special.py`:
- Sierpinski (line ~176): `def on_reset(self) -> None: self._trail._heat.clear()`
- MatrixRain (line ~347): `def on_reset(self) -> None: self._trail._heat.clear()`

Fix B — call `on_reset` when an engine is evicted from the cache. In `anim_orchestrator.py`, modify the `get_engine` method at line 112 (the key-change branch):
```python
if self._current_engine_instance is None or self._current_engine_key != key:
    old = self._current_engine_instance
    cls = _ENGINES.get(key, _ENGINES["dna"])
    self._current_engine_instance = cls()
    self._current_engine_key = key
    if hasattr(self._current_engine_instance, "on_mount"):
        self._current_engine_instance.on_mount(self._overlay)
    if old is not None and hasattr(old, "on_reset"):
        old.on_reset()
```
(`_switch_engine` does not exist; the relevant code is in `get_engine` at `anim_orchestrator.py:112-118`.)

Fix C — `_ResettableEngine` Protocol is optional/informational only. Do not add it as a runtime import; use `hasattr` duck-typing as shown above. No new Protocol class needed.

Tests: add `TestEngineReset` class to `tests/tui/test_anim_engines_new.py` × 2:
- `test_sierpinski_on_reset_clears_heat`: create `SierpinskiEngine`; populate `_trail._heat`; call `on_reset()`; assert `_trail._heat` is empty.
- `test_matrixrain_on_reset_clears_heat`: same pattern for `MatrixRainEngine`.

---

## Implementation ordering

Dependencies between fixes must be implemented in order:

1. **LIFE-V2-1 first** — establishes the updated `on_unmount` sweep tuple that LIFE-V2-2 relies on.
2. **LIFE-V2-2 after LIFE-V2-1** — references the sweep established in V2-1 and adds the `is_mounted` guard.
3. **LIFE-V2-10 after LIFE-V2-2** — the `on_resize` code block shown in V2-10 includes the `is_mounted` guard from V2-2; both edits touch the same method.
4. All other fixes (V2-3 through V2-9, V2-11, V2-12) are independent and can be implemented in any order.

## Success criteria

1. All new and extended test files listed in the **Test files** header pass with no skips.
2. `tests/tui/test_taud2_widget_lifecycle_teardown.py` passes with the extended resize-guard test added in LIFE-V2-2.
3. `grep -rn "threading.Timer" hermes_cli/tui/services/clipboard.py` shows the Timer assignment stored on `self._probe_timer` (not a bare `.start()` call).
4. `grep -n "_metrics_h\|_status_error_timer" hermes_cli/tui/app.py` confirms both attributes appear in the `on_unmount` for-loop tuple.
5. No new `tests/textual_app/` directory is created; all test files live under `tests/tui/`.

## Rejected alternatives

- **Single global "resource manager" service.** Heavyweight; the per-resource fix is local and obvious.
- **Background reaper thread.** Adds another worker to harden; the cleanup-on-cancel pattern is the right answer.
