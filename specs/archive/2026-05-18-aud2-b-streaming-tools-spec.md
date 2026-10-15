# Streaming + Tool Block — AUD2-ST Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** H-ST-1..3, M-ST-1..15, L-ST-1..6 (24 issues from `/tmp/audit_streaming_tools.md`)
**Test file:** `tests/tui/test_aud2_st_streaming_tools.py`
**Estimated tests:** 35

---

## Summary

Closes the 24 streaming + tool-block findings of the 2026-05-18 v2 audit
under `services/io.py`, `services/tools.py`, `services/plan_sync.py`,
`services/feedback.py`, `response_flow.py`, `streaming_microcopy.py`,
`tool_blocks/_streaming.py`. Three HIGH all relate to event-loop /
worker-thread marshalling drift; mediums close per-turn dict leaks,
unify the triplicated ISPD-1 chokepoint (concept I-1), add a VISION
microcopy branch, and reconcile a back-to-back preemption flash.

No new concept clauses; one concept-doc clarification on `_dup_body_ring`
scope (per-turn vs per-session — L-ST-4) is permitted under the freeze.

---

## H-ST-1 — `_set_view_state` performs widget mutation after lock release without marshalling

### Problem
`services/tools.py:380-410`. Function starts at line 380; `block.set_block_state(new)`
(mutates widget state, schedules `set_timer`, calls `feedback.flash`) runs at lines
400-403 inside the `finally` block, after `_state_lock` is released. If reached from
any worker thread, the widget side-effect runs off the event loop.

### Fix
Two-part:
1. Insert a main-thread guard at the top of `_set_view_state` (line 380), before the
   recursion-depth check:
   ```python
   def _set_view_state(self, view: "ToolCallViewState", new: "ToolCallState") -> None:
       if threading.current_thread() is not threading.main_thread():
           raise RuntimeError("_set_view_state requires main thread")
       # ... existing recursion depth check follows ...
   ```
   This requires `import threading` at module top (already present).
2. Update the docstring to add: "Main-thread only. Workers must marshal via
   `safe_call_from_thread`."
3. Caller audit: all current callers (`_set_view_state` is called only from `on_view_state`
   via `_plan_broker`, and from `start_tool_call` / `append_tool_output` which are
   event-loop methods). No caller currently runs on a worker thread; document this in
   the docstring rather than adding marshal wrappers.

### Tests (2)
- `test_h_st_1_worker_thread_call_raises` — create a `threading.Thread`, invoke
  `svc._set_view_state(view, new)` from it; assert `RuntimeError` is raised.
- `test_h_st_1_main_thread_call_runs_set_block_state` — call from the main thread
  (default test context); assert `block.set_block_state` is called with `new`.

---

## H-ST-2 — `append_tool_output` F-1 phase gate bypassed when view is None

### Problem
`services/tools.py:1156-1177`. All three guards at lines 1165, 1169, and 1175 are
`if view is not None` conditions; when `view is None` none of them applies and
execution falls through to the unconditional `self.append_streaming_line(...)` at
line 1177. For an orphan `tool_call_id` (id not in `_tool_views_by_id`), F-1 is
skipped silently and the line is appended to an un-tracked block.

### Fix
After the guardrail-line check (line 1163), insert an explicit early return for
the `view is None` case:

```python
view = self._tool_views_by_id.get(tool_call_id)
if view is None:
    logger.debug("append_tool_output orphan: %s; dropping line", tool_call_id)
    return
```

This replaces the implicit fall-through. The existing guards at 1165/1169/1175
remain for non-None views.

### Tests (2)
- `test_h_st_2_orphan_drops_and_logs` — call `append_tool_output` with an
  unregistered `tool_call_id`; assert `append_streaming_line` is NOT called and
  the debug log fires.
- `test_h_st_2_tracked_id_passes_through_f1` — call with a registered view in
  `STARTED` state; assert `_set_view_state` is called with `STREAMING` and
  `append_streaming_line` is called once.

---

## H-ST-3 — `_handle_turn_abort` uses `put_nowait` on `asyncio.Queue` without `call_soon_threadsafe`

### Problem
`services/io.py:271-274`. `app._output_queue.put_nowait(_TURN_ABORT_SENTINEL)`
without marshalling. Mirror the pattern in `write_output` (line 187+).

### Fix
```python
app._event_loop.call_soon_threadsafe(
    app._output_queue.put_nowait, _TURN_ABORT_SENTINEL
)
```

### Tests (2)
- `test_h_st_3_uses_call_soon_threadsafe_from_worker` — mock `app._event_loop.call_soon_threadsafe`;
  call `io_svc._handle_turn_abort()` from a worker thread; assert `call_soon_threadsafe`
  was called with `app._output_queue.put_nowait` and `_TURN_ABORT_SENTINEL`.
- `test_h_st_3_event_loop_none_no_op` — set `app._event_loop = None`; call
  `_handle_turn_abort()`; assert no exception and `call_soon_threadsafe` is not called.

---

## M-ST-1 — ISPD-1 still duplicated across three commit wrappers

### Problem
`response_flow.py` has three independent ISPD-1 (trailing-emoji dedup) blocks:

| Site | Lines | Function |
|---|---|---|
| `_do_commit` | ~1122–1139 | shared by blank-injection and emoji path |
| `_commit_to_log` | ~1172–1186 | prose path |
| `_commit_to_log_inline` | ~1209–1236 | inline-image path |

`commit_paragraph` is the I-1 chokepoint (`response_flow.py:970`) and currently
holds ISPD-2 (exact-equal dedup) but not ISPD-1. Moving ISPD-1 here centralises
the logic and removes three duplicates.

### Fix
1. In `commit_paragraph` (`response_flow.py:970`), after the ISPD-2 block and
   before the ring check, add the ISPD-1 block (gated on `kind in ("prose", "inline")`
   to exclude `"rewrite_append"` — rewrite paths intentionally re-emit normalised text):
   ```python
   if kind in ("prose", "inline") and self._log_plains:
       last = self._log_plains[-1]
       norm_last = _ring_norm(last)
       norm_incoming = _ring_norm(plain)
       if (norm_last != last or norm_incoming != plain) and norm_last == norm_incoming:
           if len(plain) > len(last) and kind == "prose":
               self._apply_write_to_log(len(self._log_plains) - 1, rich_text)
           _log.debug("ISPD-1 (commit_paragraph): trailing-emoji dup; len_last=%d len_new=%d",
                      len(last), len(plain))
           return False
   ```
   Note: the STR2-2 ImageSpan-rewrite guard (skip `_apply_write_to_log` when prev
   entry has `ImageSpan`) stays in `_commit_to_log_inline` since `commit_paragraph`
   has no access to `spans`.
2. Delete the three duplicate ISPD-1 blocks from `_do_commit`, `_commit_to_log`,
   and `_commit_to_log_inline` (keep only the debug log in each if desired for
   site attribution, but remove the early-return logic).

### Tests (3)
- `test_m_st_1_ispd1_fires_prose_path` — feed two prose commits where second has
  a trailing emoji stripped by `_ring_norm`; assert the second commit returns `False`
  and only one line is written.
- `test_m_st_1_ispd1_fires_inline_path` — same via `_commit_to_log_inline` path.
- `test_m_st_1_rewrite_append_not_affected` — `kind="rewrite_append"` bypasses
  ISPD-1; assert both writes land regardless of trailing-emoji match.

---

## M-ST-2 — `_pending_gen_arg_deltas` leaks on cancellation

### Problem
`services/tools.py:1280-1294` (field populated) and `1536-1558` (`cancel_tool_call`).
`_pending_gen_arg_deltas` buffers arg deltas keyed by `gen_index` when the generation
block is not yet open. `cancel_tool_call` at line 1542 pops from `_tool_views_by_gen_index`
but never pops `_pending_gen_arg_deltas`, so buffered deltas leak for the lifetime of the
service.

`lc_drain_gen_queue` at line 1600 only drains `app.cli._pending_gen_queue` (block
objects for visual cleanup) — it does not clear `_pending_gen_arg_deltas`. These
are two separate structures.

### Fix
1. In `cancel_tool_call` (line 1542), after `self._tool_views_by_gen_index.pop(gen_index, None)`,
   add:
   ```python
   if gen_index is not None:
       self._tool_views_by_gen_index.pop(gen_index, None)
       self._pending_gen_arg_deltas.pop(gen_index, None)  # M-ST-2: drain buffered deltas
   ```
2. In `lc_drain_gen_queue` (line 1600), add a defensive clear of
   `_pending_gen_arg_deltas` for stale keys (gen_index not in `_tool_views_by_gen_index`):
   ```python
   stale_keys = [k for k in self._pending_gen_arg_deltas if k not in self._tool_views_by_gen_index]
   for k in stale_keys:
       self._pending_gen_arg_deltas.pop(k, None)
   ```

### Tests (1)
- `test_m_st_2_cancel_drains_pending_arg_deltas` — register a gen_index with pending
  deltas via `append_generation_args_delta` (before `open_tool_generation`); call
  `cancel_tool_call(gen_index=...)` ; assert `_pending_gen_arg_deltas` no longer
  contains the key.

---

## M-ST-3 — Per-turn dicts leak across session

### Problem
`services/tools.py:354-364` (`__init__`). `_turn_tool_calls` (line 356),
`_subagent_panels` (line 358), and `_nested_child_panels_by_tool_call_id` (line 359)
are populated during a turn (writes at lines ~854 and ~1424) and never cleared at
turn end. Over many turns, the dicts grow unboundedly.

`wire_hooks` (line 1596) currently registers only `lc_drain_gen_queue`.

### Fix
1. Add a new `lc_clear_turn_state` method to `ToolRenderingService`:
   ```python
   def lc_clear_turn_state(self, **_: object) -> None:
       """Lifecycle hook: clear per-turn state on turn end."""
       self._turn_tool_calls.clear()
       # Prune panels whose tool_call_id is no longer in _tool_views_by_id
       live = set(self._tool_views_by_id)
       self._subagent_panels = {k: v for k, v in self._subagent_panels.items() if k in live}
       self._nested_child_panels_by_tool_call_id = {
           k: v for k, v in self._nested_child_panels_by_tool_call_id.items() if k in live
       }
   ```
2. In `wire_hooks`, register the new hook on `"on_turn_end_any"`:
   ```python
   hooks.register("on_turn_end_any", self.lc_clear_turn_state, owner=self.app,
                  priority=90, name="clear_turn_state")
   ```
   Use priority 110 so `lc_clear_turn_state` runs after `lc_drain_gen_queue`
   (priority 100) — drain sees the gen queue before state is wiped. Higher
   priority number = runs later in the registry's sorted dispatch order.

### Tests (2)
- `test_m_st_3_turn_end_clears_turn_tool_calls` — populate `_turn_tool_calls` then
  invoke `svc.lc_clear_turn_state()`; assert the dict is empty.
- `test_m_st_3_prune_leaves_live_panels` — add an entry to `_subagent_panels` for a
  key in `_tool_views_by_id` and one that is not; after `lc_clear_turn_state()`,
  assert the live-key entry is retained and the stale-key entry is gone.

---

## M-ST-4 — `feedback.flash()` re-prunes registry every call

### Problem
`services/feedback.py:419-425`. Every call to `flash()` rebuilds `_channels` via a
dict-comprehension prune (checking `v.widget_ref is None or v.widget_ref() is not None`
for every registered channel). At high flash rates this is O(N) per call.

### Fix
1. Add `self._flash_count: int = 0` to `FeedbackService.__init__`.
2. Replace the unconditional prune block at line 419 with a counter-gated version:
   ```python
   self._flash_count += 1
   if self._flash_count % 16 == 0:
       self._channels = {
           k: v for k, v in self._channels.items()
           if v.widget_ref is None or v.widget_ref() is not None
       }
   ```
3. Add an opportunistic prune in `register_channel` (called rarely, so no gate needed):
   keep the existing prune logic there if it already exists, or add it before the
   channel registration.

### Tests (1)
- `test_m_st_4_prune_runs_every_16th_call` — create a `FeedbackService` with a
  channel backed by a dead `weakref`; call `flash()` 15 times; assert the dead
  channel is still in `_channels`; call once more (16th); assert the dead channel is
  pruned.

---

## M-ST-5 — `microcopy_line` has no VISION branch

### Problem
`streaming_microcopy.py:319-329`. `ToolCategory.VISION` exists in `tool_category.py`
(line 30: `VISION = "vision"`). `microcopy_line` has explicit branches for all other
categories but falls through to the warning log and `return Text()` for VISION tools.
No `assert_exhaustive` call guards the default, so future new members also fall through
silently.

### Fix
1. Add a VISION branch before the `UNKNOWN` branch (line 319):
   ```python
   if cat == ToolCategory.VISION:
       segments = [("analysing image", _VALUE_STYLE)]
       segs_w, elap_w, stall_w = _trim_segments_for_width(segments, elapsed_s, stall, width)
       return _microcopy_text(segs_w, elap_w, stall_w)
   ```
2. Replace the final `_log.warning(...)` / `return Text()` block with:
   ```python
   _log.warning("microcopy_line: unhandled category %r for tool %r", cat, spec.name)
   assert_exhaustive(cat)  # type: ignore[arg-type]
   ```
   Import `assert_exhaustive` from `hermes_cli.tui.tool_blocks._exhaustive` at the
   top of `streaming_microcopy.py` (lazy import inside the function is also acceptable
   to avoid circular dependency).

### Tests (2)
- `test_m_st_5_vision_produces_nonempty_text` — call `microcopy_line` with
  `cat=ToolCategory.VISION`; assert returned `Text.plain` is non-empty.
- `test_m_st_5_unknown_category_raises` — pass a value that is not a `ToolCategory`
  member; assert `AssertionError` is raised (from `assert_exhaustive`).

---

## M-ST-6 — Two flashes back-to-back on same preemption channel

### Problem
`services/tools.py:1331-1374`. When a preemption occurs, two flashes fire on the same
channel:
1. Line 1334: `flash("↩ replaced", tone="err-enter")` — user-visible, carries the signal.
2. Lines 1354-1370: `flash("preempted", tone="preempted", priority=WARN)` — redundant
   on the same channel; the first already communicates preemption.

The second flash immediately preempts the first (WARN priority >= err-enter priority),
replacing the `↩ replaced` message before the user can read it.

### Fix
Delete the second `flash` block (lines 1352-1374 — the `try: self.app.feedback.flash`
for `"preempted"`). Keep only the first `flash("↩ replaced", tone="err-enter")`.

### Tests (1)
- `test_m_st_6_single_flash_on_preempt` — trigger preemption via `start_tool_call`
  with an existing view; mock `self.app.feedback.flash`; assert `flash` was called
  exactly once, with `message="↩ replaced"` (not `"preempted"`).

---

## M-ST-7 — Recursion guard warning lacks caller context

### Problem
`services/tools.py:387`. The recursion guard logs only `new`:
```python
logger.warning("_set_view_state: recursive entry detected; rejecting write to %s", new)
```
When this fires in production, there is no information about which view triggered
it or what the current state is, making debugging impossible.

### Fix
Change to include `view.tool_call_id` and the current `view.state`:
```python
logger.error(
    "_set_view_state: recursive entry for view=%s; current_state=%s; rejected_new=%s",
    view.tool_call_id, view.state, new, exc_info=True,
)
```
(Note: severity also upgraded to `error` per L-ST-1.)

### Tests (1)
- `test_m_st_7_logs_caller_context` — trigger reentrant call; capture log records;
  assert the log message contains `view.tool_call_id` and `view.state`.

---

## M-ST-8 — Orphan plan transitions silently no-op

### Problem
`services/tools.py:1080-1108`. `mark_plan_running`, `mark_plan_done`, and
`mark_plan_cancelled` each iterate `planned_calls` looking for a matching
`tool_call_id`. When no match is found (e.g. the call was not in the plan),
the loop completes silently with no log.

### Fix
In each of the three functions, add a debug log after the loop when no match was
found. Use a `found` flag or check if `items` was mutated:

```python
def mark_plan_running(self, tool_call_id: str) -> None:
    items = list(getattr(self.app, "planned_calls", []))
    found = False
    for i, call in enumerate(items):
        if call.tool_call_id == tool_call_id and call.state == PlanState.PENDING:
            items[i] = call.as_running()
            found = True
            break
    if not found:
        logger.debug("mark_plan_running: tool_call_id %s not in plan rows", tool_call_id)
    self.app.planned_calls = items
```
Apply the same pattern to `mark_plan_done` and `mark_plan_cancelled`.

### Tests (3)
- `test_m_st_8_orphan_running_logs_debug` — call `mark_plan_running` with an id
  not in `planned_calls`; assert a DEBUG log containing `"not in plan rows"` fires.
- `test_m_st_8_orphan_done_logs_debug` — same for `mark_plan_done`.
- `test_m_st_8_orphan_cancelled_logs_debug` — same for `mark_plan_cancelled`.

---

## M-ST-9 — Settled-suppression blocks ERROR/CRITICAL escalation

### Problem
`services/feedback.py:440-454`. The settled-suppression check at line 443
(`_settled_tone_exempt = tone in _STATE_CHANGE_TONES`) does not exempt high-priority
flashes. A flash with `priority=ERROR` (30) or `priority=CRITICAL` (40) on a settled
block is silently dropped at line 454 (`return FlashHandle(displayed=False)`).
Error-severity flashes should always show regardless of settled state.

Priority constants in `feedback.py` are plain ints: `LOW=0, NORMAL=10, WARN=20,
ERROR=30, CRITICAL=40`.

### Fix
At line 443, add a priority bypass before the settled check:

```python
_settled_tone_exempt = tone in _STATE_CHANGE_TONES
_priority_exempt = priority >= ERROR  # ERROR=30; always show errors even on settled blocks
if not _settled_tone_exempt and not _priority_exempt:
    _record = self._channels[channel]
    _widget = _record.adapter.widget
    if _widget is not None and _widget_is_settled(_widget):
        _log.debug("flash suppressed: channel=%r settled block", channel)
        if on_expire is not None:
            ...
        return FlashHandle(displayed=False)
```

Add a note to the `_STATE_CHANGE_TONES` docstring (line ~85): "High-priority
flashes (`priority >= ERROR`) also bypass settled suppression."

### Tests (2)
- `test_m_st_9_error_bypasses_settled` — register a channel with a settled widget;
  call `flash(..., priority=ERROR)`; assert `FlashHandle.displayed is True`.
- `test_m_st_9_warn_suppressed_on_settled` — same setup but `priority=WARN`;
  assert `FlashHandle.displayed is False`.

---

## M-ST-10 — `complete()` discards caller-built `duration`

### Problem
`tool_blocks/_streaming.py:507-539`. `complete(duration: str, ...)` signature
accepts a `duration` string from the caller. At lines 531-539:
- When `_stream_started_at is not None` (almost always), `elapsed_ms` is computed
  and both `_duration` and `_duration_seconds` are set from it — the caller's
  `duration` argument is ignored.
- When `_stream_started_at is None` (only when block was never started), the
  caller's `duration` is used.

If a caller passes a duration it built (e.g. from server-reported elapsed), it is
always ignored.

### Fix
Honour the caller's `duration` when it is non-empty; fall back to monotonic-elapsed
only when caller passes an empty string:

```python
started = getattr(self, "_stream_started_at", None)
if started is not None:
    elapsed_ms = (time.monotonic() - started) * 1000.0
    self._header._elapsed_ms = elapsed_ms
    if duration:  # caller-provided takes precedence over monotonic elapsed
        self._header._duration = duration
        self._header._duration_seconds = elapsed_ms / 1000  # keep seconds accurate
    else:
        self._header._duration = _format_duration_v4(elapsed_ms)
        self._header._duration_seconds = elapsed_ms / 1000
else:
    self._header._duration = duration
    self._header._duration_seconds = 0.0
```

Update docstring: "duration: caller-provided display string; non-empty value takes
precedence over monotonic elapsed."

### Tests (1)
- `test_m_st_10_uses_caller_duration` — create a `StreamingToolBlock`, set
  `_stream_started_at` to a past time, call `complete(duration="1m 30s")`; assert
  `block._header._duration == "1m 30s"`.

---

## M-ST-11 — `_classify_with_cancel` never re-checks cancel mid-classification

### Problem
`services/tools.py:41-53`. `_classify_with_cancel` checks `cancel_event` only at
entry (line 51). If classification is already running when cancel fires, the pool
thread continues to completion. The docstring mentions this but there is no
observability — no metric for how many classifications are in-flight, so pool
saturation is invisible.

The module already has `_pool_starvation_count` (line 38) for timeout accounting.

### Fix
1. Update the `_classify_with_cancel` docstring to explicitly state:
   "Cancel is entry-only; in-flight classifiers run to completion. Use
   `_pool_inflight_count` to detect saturation."
2. Add a module-level gauge:
   ```python
   _pool_inflight_count: int = 0
   ```
3. In `_classify_with_timeout` (line 56), wrap the executor submit with
   increment/decrement:
   ```python
   global _pool_inflight_count
   _pool_inflight_count += 1
   try:
       fut = _CLASSIFIER_EXECUTOR.submit(_classify_with_cancel, payload, cancel_event)
       return fut.result(timeout=_CLASSIFIER_TIMEOUT_S)
   except concurrent.futures.TimeoutError:
       ...
   finally:
       _pool_inflight_count -= 1
   ```

### Tests (1)
- `test_m_st_11_inflight_gauge_increments` — mock `_CLASSIFIER_EXECUTOR.submit` to
  block; call `_classify_with_timeout` from a thread; while it is blocked, assert
  `_pool_inflight_count == 1`; unblock; assert `_pool_inflight_count == 0`.

---

## M-ST-12 — `rewrite_append` ignores `write_fn` return

### Problem
`response_flow.py:996-1004`. The `kind == "rewrite_append"` branch calls `write_fn`
but ignores its return value:
```python
if write_fn is not None:
    write_fn(rich_text, plain)
else:
    self._prose_log.write_with_source(rich_text, plain)
return True
```
`write_fn` can return `False` to signal that the write was rejected (e.g. by a dup
guard). The caller of `commit_paragraph` uses the return value to decide whether to
advance state, but `rewrite_append` always returns `True`.

### Fix
Check the `write_fn` return value:
```python
if kind == "rewrite_append":
    if write_fn is not None:
        result = write_fn(rich_text, plain)
        return result is not False
    else:
        self._prose_log.write_with_source(rich_text, plain)
        return True
```

### Tests (1)
- `test_m_st_12_write_fn_false_does_not_advance` — call `commit_paragraph` with
  `kind="rewrite_append"` and a `write_fn` that returns `False`; assert the return
  value of `commit_paragraph` is `False`.

---

## M-ST-13 — Shimmer computed then discarded on narrow terminals

### Problem
`streaming_microcopy.py:300-317`. In the `ToolCategory.AGENT` branch, `_thinking_shimmer`
is called first (line 307), then the result is checked against `width` (line 311-316).
If the shimmer is too wide, it is discarded and a fallback `"thinking…"` segment is
returned. The shimmer computation was wasted.

### Fix
Hoist the width check before the `_thinking_shimmer` call:

```python
if cat == ToolCategory.AGENT:
    if reduced_motion:
        segments = [("thinking…", _VALUE_STYLE)]
        segs_w, elap_w, stall_w = _trim_segments_for_width(segments, elapsed_s, stall, width)
        return _microcopy_text(segs_w, elap_w, stall_w)
    # STR6-3: skip shimmer on narrow terminals to avoid wasted computation
    if width is not None:
        from rich.cells import cell_len
        shimmer_probe = _thinking_shimmer(shimmer_phase, 0.0, colors=colors)
        if cell_len(shimmer_probe.plain) > width:
            segments = [("thinking…", _VALUE_STYLE)]
            segs_w, elap_w, stall_w = _trim_segments_for_width(segments, elapsed_s, stall, width)
            return _microcopy_text(segs_w, elap_w, stall_w)
    result = _thinking_shimmer(shimmer_phase, elapsed_s, colors=colors)
    if stall is not None:
        result.append_text(stall)
    return result
```

Note: the probe uses `elapsed_s=0.0` to estimate max shimmer width; if the shimmer
width is dynamic per elapsed, a representative value should be used.

### Tests (1)
- `test_m_st_13_narrow_skips_shimmer` — call `microcopy_line` with
  `cat=ToolCategory.AGENT`, `width=10`, `reduced_motion=False`; mock
  `_thinking_shimmer` to track call count; assert it is called at most once
  (probe only, not twice — once for probe and once for actual).

---

## M-ST-14 — `_CPYTHON_FAST_PATH` `put_nowait` cross-thread assumption

### Problem
`services/io.py:187-196` uses `_CPYTHON_FAST_PATH` imported from
`hermes_cli/tui/app_utils.py:15`. The constant is currently `False`
(making the fast path dead code), but the conditional branch still exists
and any future change to `True` would re-introduce unsafe cross-thread
`put_nowait` calls without marshalling. The constant and branch are dead
weight.

### Fix
Remove the constant and dead branch entirely:

1. In `app_utils.py` (line 15): delete `_CPYTHON_FAST_PATH = False` and
   its surrounding comment block (lines ~9-15).
2. In `services/io.py`:
   - Remove the import of `_CPYTHON_FAST_PATH` from line 12.
   - Replace the conditional at lines 187-196 with the unconditional
     `call_soon_threadsafe` path:
     ```python
     app._event_loop.call_soon_threadsafe(
         app._output_queue.put_nowait, text
     )
     ```

### Tests (2)
- `test_m_st_14_worker_call_uses_call_soon_threadsafe` — mock
  `app._event_loop.call_soon_threadsafe`; call `write_output` from a
  non-main thread; assert `call_soon_threadsafe` was called with
  `app._output_queue.put_nowait` and `text`.
- `test_m_st_14_cpython_fast_path_removed` — `from hermes_cli.tui.app_utils
  import _CPYTHON_FAST_PATH` raises `ImportError` (or assert the name is
  absent from `app_utils.__dict__`).

---

## M-ST-15 — `_flush_pending` retry ordering undocumented

### Problem
`tool_blocks/_streaming.py:837`. When the body log is not yet mounted, `_flush_pending`
re-prepends the batch back to `self._pending`:
```python
self._pending = batch + self._pending
```
This relies on `_flush_pending` being called from a Textual `set_interval` timer
(single-threaded, event-loop only), so the re-prepend is safe. Without a comment,
the ordering assumption is invisible to readers.

### Fix
Add a comment on the re-prepend line at ~837:
```python
# Textual timer fires on the event loop (single-thread) — re-prepend is safe;
# no concurrent reader can observe the partial state.
self._pending = batch + self._pending
```

### Tests (1)
- `test_m_st_15_comment_present` — read `_streaming.py` source via `inspect.getsource`
  or direct file read; assert the string `"Textual timer fires on the event loop"` is
  present in the `_flush_pending` function body.

---

## LOW issues

### L-ST-1 — `_set_view_state` recursion warning should be error

`services/tools.py:387`. Change:
```python
logger.warning("_set_view_state: recursive entry detected; rejecting write to %s", new)
```
to:
```python
logger.error("_set_view_state: recursive entry detected; rejecting write to %s -> %s",
             view.tool_call_id, new, exc_info=True)
```
Recursive entry is an invariant violation, not a recoverable warning.

**Test:** `test_l_st_1_recursion_logs_error` — trigger reentrant call via mock;
assert `logger.error` was called (not `logger.warning`).

---

### L-ST-2 — `handle_subagent_event` docstring missing swallow contract

`services/tools.py:473`. `handle_subagent_event` (no leading underscore); add a
docstring sentence: "Exceptions are swallowed after logging (see `exc_info=True`
in except block) because subagent events are advisory; a failure must not abort
the turn."

**Test:** `test_l_st_2_docstring_documents_swallow` — assert the string
`"advisory"` appears in `ToolRenderingService.handle_subagent_event.__doc__`.

---

### L-ST-3 — `ToolGroup.StreamingLineAppended` per-line message volume

`tool_group.py:491-494, 852-865`. `StreamingLineAppended` is posted per appended
line. High-rate tools (shell, file) produce hundreds of messages per second.

Batch by replacing the per-line post with an increment to a local counter and a
timer-driven flush. The `StreamingLineAppended` contract is unchanged (handler
signature stays the same); only the posting frequency changes.

**Approach:** in `StreamingToolBlock.append_line` (or wherever `post_message` fires
`StreamingLineAppended`), maintain a `_line_msg_pending: int = 0` counter;
increment instead of posting. A `set_interval(0.1, _flush_line_messages)` timer
posts one `StreamingLineAppended(batch_count)` per flush if `_line_msg_pending > 0`.
The handler in `ToolGroup` accumulates the count rather than processing per-line.

Note: this changes the message payload from `line: str` to `count: int`. If the
`line` string is consumed by the handler for `_STREAMING_ERR_RE` matching, the
regex check must be moved to the block side before batching.

**Test:** `test_l_st_3_batched_post_rate` — call `append_line` 200 times in one
tick; assert fewer than 200 `StreamingLineAppended` messages are posted.

---

### L-ST-4 — `_dup_body_ring` scope clarified in concept doc

`docs/streaming-concept.md`, I-2 clause. Clarify that `_dup_body_ring` is reset
per-turn (in `ResponseFlowEngine.flush()`) not per-session. This is a factual
correction permitted under the concept-doc freeze.

**Test:** `test_l_st_4_dup_body_ring_cleared_on_flush` — assert
`ResponseFlowEngine.flush()` clears `_dup_body_ring` (inspect attribute after call).

---

### L-ST-5 — `_assert_log_invariant` severity documented in concept doc

`docs/streaming-concept.md`. Add a note under the I-1 chokepoint clause:
"`_assert_log_invariant` violations are logged at WARNING (not ERROR) because they
represent internal consistency checks during development; a violation does not halt
the turn." Factual correction permitted under freeze.

**Test:** `test_l_st_5_assert_log_invariant_logs_warning` — trigger a violation;
assert the log record uses `WARNING` level.

---

### L-ST-6 — `ChannelAdapter.widget` property None-return undocumented

`services/feedback.py:216`. `ChannelAdapter.widget` property returns `Any | None`
and documents "or None to opt out of settled-suppression" but does not explain
when None should be returned. `HintBarAdapter` does not override `widget`, so it
returns the base-class default which is `None` (meaning no settled-suppression).

Add to the `ChannelAdapter.widget` property docstring (line 217):
"Return None for app-level adapters (e.g. HintBarAdapter) that do not target
a single widget — None opts the channel out of settled-suppression."

**Test:** `test_l_st_6_hint_bar_adapter_none_comment` — assert the string
`"None for app-level"` appears in `ChannelAdapter.widget.__doc__`.

---

## Implementation order

Dependencies and ordering constraints:

- **L-ST-1** and **M-ST-7** both modify the same recursion-guard log at
  `services/tools.py:387`. Implement together in one edit — M-ST-7's `error`
  upgrade satisfies L-ST-1 simultaneously. Do not implement separately.
- **M-ST-14** must be done before testing H-ST-3 (both touch `put_nowait` marshalling
  in io.py). After M-ST-14 removes `_CPYTHON_FAST_PATH`, H-ST-3's fix is the only
  marshal path.
- **M-ST-3** adds `lc_clear_turn_state`; its `wire_hooks` registration must come after
  `lc_drain_gen_queue` is already registered (existing code) — only add a new
  `hooks.register` call; do not reorder existing registrations.
- **M-ST-5** depends on `assert_exhaustive` import; verify `_exhaustive.py` is not
  already imported at top of `streaming_microcopy.py` before adding the import.

Recommended order:

1. **H-ST-1, M-ST-7, L-ST-1** — main-thread guard + recursion log (same function,
   implement together).
2. **H-ST-3, M-ST-14** — io.py marshalling (remove fast path first, then H-ST-3's
   fix is trivially already in place via the surviving `call_soon_threadsafe` path).
3. **H-ST-2, M-ST-2, M-ST-3, M-ST-6, M-ST-8** — `services/tools.py` cluster.
4. **M-ST-4, M-ST-9, L-ST-6** — `services/feedback.py`.
5. **M-ST-1, M-ST-12, M-ST-13** — `response_flow.py` / `streaming_microcopy.py`.
6. **M-ST-5** — VISION branch + exhaustiveness gate.
7. **M-ST-10, M-ST-11, M-ST-15** — small, independent.
8. **L-ST-2, L-ST-3, L-ST-4, L-ST-5** — low-risk polish and doc edits.

---

## Test file layout

```python
# tests/tui/test_aud2_st_streaming_tools.py

class TestHST1MainThreadGuard: ...        # 2  (H-ST-1: worker raises, main-thread happy path)
class TestHST2OrphanDrop: ...             # 2  (H-ST-2: orphan drops+logs, tracked passes F-1)
class TestHST3TurnAbortMarshall: ...      # 2  (H-ST-3: threadsafe marshal, main thread ok)
class TestMSTToolsServiceLeaks: ...       # 8  (M-ST-2 cancel, M-ST-3 clear+prune, M-ST-6 single-flash, M-ST-7 log context, M-ST-8 x3)
class TestMSTFeedbackChokepoints: ...     # 3  (M-ST-4 prune gate, M-ST-9 error bypass, M-ST-9 warn suppressed)
class TestMSTResponseFlow: ...            # 3  (M-ST-1 x3 prose/inline/rewrite)
class TestMSTMicrocopy: ...              # 3  (M-ST-5 vision nonempty, unknown raises, M-ST-13 narrow skip)
class TestMSTSmallFixes: ...              # 6  (M-ST-10 duration, M-ST-11 gauge, M-ST-12 write_fn, M-ST-14 x2, M-ST-15 comment)
class TestLSTPolish: ...                  # 6  (L-ST-1..6 one each)
# Total: 35
```

Note: M-ST-7 and L-ST-1 share the same code site; their tests (`test_m_st_7_logs_caller_context`
and `test_l_st_1_recursion_logs_error`) both live in `TestMSTToolsServiceLeaks` and are counted
there. M-ST-14 counts as 2 tests (thread-path and constant-removed).
