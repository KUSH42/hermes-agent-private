# Frame B amendment GC: a decoration overrun excludes garbage collection

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Parent:** Frame B (`2026-10-10-textual-frame-pipeline-spec-B.md`, in the
user's `~/.hermes`; not readable from the cloud session), the decoration
suspension rule. Implementation evidence: `docs/frame-scheduling-b.md`.
**Source revision:** `211c0aa`
**Test file:** `tests/tui/test_frame_scheduler.py`
**Estimated tests:** 2

The user chose this fix on 2026-10-12 ("exclude") over tuning collection
thresholds. It changes when `AnimationClock` suspends a decoration
subscriber. It changes no frame budget value, no cadence, no other
subscriber kind, and no garbage-collection setting. Motion policy stays
owned by `docs/motion-concept.md`; `AnimationClock` stays the one frame owner
(M-3).

## GC-1 — Time spent in garbage collection is not the callback's overrun

### Problem

`AnimationClock.frame` suspends a decoration subscriber for good when one
call of its callback takes longer than `FramePolicy.decoration_seconds`
(4 ms): `hermes_cli/tui/animation.py:664-671` compares the value returned by
`_invoke` (`:561-584`, wall time of the call) with the budget, sets
`meta.suspended` and `meta.eligible` to `False`, and logs "Frame decoration
suspended after … ms overrun".

CPython runs its cyclic garbage collector inside whatever Python code
allocates when a generation threshold is crossed. A generation-2 collection
walks every tracked object, so on a heap of a few hundred thousand objects it
takes tens of milliseconds. When it lands inside a decoration callback, the
callback is charged for it and suspended, although its own work stayed
within budget.

Evidence:

| Where | What | Result |
| --- | --- | --- |
| User's host, `rerun-1.json` to `rerun-4.json` (2026-10-12, 02:11:52Z to 02:17:54Z) | C1b publication benchmark, ordinary-subscriber procedure | each run suspended once on a dense-single fixture after a 45.901 ms to 56.187 ms overrun; the direct procedure passed every fixture (I6 + I6r p95 at most 0.798 ms) |
| Cloud session, benchmark with `gc.callbacks` timing around `AnimationClock._invoke` | one suspension | the 70.6 ms callback contained 70.3 ms of one generation-2 collection |
| Cloud session, heap census between fixtures | tracked objects kept by the harness | about 150,000 to 340,000, mostly `Strip`, `Segment`, `FIFOCache`; not a harness hoard |
| Cloud session, `gc.freeze()` before each procedure | suspension | still occurred (146 ms, of which 145.6 ms collection) |

A real Textual session holds a heap at least that large, so the same
suspension can happen in production once decoration runs on the prepared
path.

### Fix

`hermes_cli/tui/animation.py` gains `import gc` and a module-level watch that
times collections only while a clock callback runs, using that clock's own
time source:

```python
class _GcWatch:
    """Collection time inside the running clock callback; one per process."""
    clock = None      # the running callback's AnimationClock.now, else None
    started = None    # clock value at the start of a collection inside the watch
    total = 0.0       # collection seconds inside the watch


def _on_gc(phase, info):
    # gc.callbacks must not raise; a clock that raises would also break frame().
    clock = _GcWatch.clock
    if clock is None:
        return
    if phase == "start":
        _GcWatch.started = clock()
    elif _GcWatch.started is not None:
        _GcWatch.total += clock() - _GcWatch.started
        _GcWatch.started = None


gc.callbacks.append(_on_gc)
```

`_invoke(sub_id, callback)` (`:561`):

1. After `started = self.now()` and `self.in_callback = True`, set
   `_GcWatch.clock = self.now`, `_GcWatch.started = None`,
   `_GcWatch.total = 0.0`.
2. In the existing `finally`, after `self.in_callback = False`, set
   `_GcWatch.clock = None`.
3. Return `self.now() - started - _GcWatch.total` instead of
   `self.now() - started`.

Nothing else changes. The overrun test at `:667` and the warning at `:670`
read the returned value, so the warning reports the callback's own time.
The frame's own budget check (`self.now() - started >= budget` at `:649`)
keeps wall time, so a long collection still ends that frame's decoration
round early. Projection callbacks also go through `_invoke` (`:612`) and
ignore its return value, so they are unaffected.

Rules for the watch:

- A collection counts only when both its start and its stop happen while
  the watch is open. A collection that started before the callback, or that
  ends after it (on another thread), adds nothing; the overrun is then
  charged to the callback as today.
- A collection on another thread while the watch is open counts: it holds
  the GIL, so it also stalls the callback.
- The watch uses the injected clock (`AnimationClock(clock=...)`), so a test
  with a fake clock that does not move during a collection sees 0 seconds of
  collection.
- A module reload appends a second `_on_gc`. The old function reads the old
  module's `_GcWatch`, whose `clock` stays `None`, so it adds nothing.
- `in_callback` already blocks nested `_invoke` calls inside a callback, so
  the watch is never reopened while open.

### Behavior table

| Case | Callback's own time | Collection inside the call | Returned | Suspended |
| --- | --- | --- | --- | --- |
| No collection, within budget | 3 ms | 0 | 3 ms | no |
| No collection, over budget | 5 ms | 0 | 5 ms | yes, as today |
| Collection lands in the call, own work within budget | 1 ms | 50 ms | 1 ms | no |
| Collection lands in the call, own work over budget | 5 ms | 50 ms | 5 ms | yes |
| Collection starts before the call and ends inside it | 1 ms | partial, not counted | 1 ms + partial | as today |
| Collection on another thread, start and stop inside the call | 1 ms | 50 ms | 1 ms | no |
| Projection or status callback | any | any | ignored | never suspended, as today |

### Tests (2)

- `test_decoration_overrun_excludes_garbage_collection` in
  `tests/tui/test_frame_scheduler.py` — `FakeTime` clock. A test hook
  appended to `gc.callbacks` advances the fake time by 0.05 s at each
  collection `start` and is removed in a `finally`. A decoration callback
  advances the fake time by 0.001 s and calls `gc.collect()`: after
  `clock.frame()` the subscriber is not suspended and is still eligible. A
  second clock's decoration callback advances by 0.005 s and calls
  `gc.collect()`: it is suspended, and the warning reports 5.000 ms. After
  both frames `_GcWatch.clock is None`.
- `test_garbage_collection_outside_callback_is_not_counted` — a collection
  run with `gc.collect()` between two frames, with the same advancing hook,
  leaves `_GcWatch.total` unchanged from the last callback and suspends
  nothing; a callback that advances by 0.005 s without collecting is still
  suspended (the existing `test_overrun_freezes_only_decoration` covers the
  same rule and stays unchanged).

Mutations each test must catch: returning wall time from `_invoke`
(first test); leaving `_GcWatch.clock` set after the callback (first test's
last assertion); counting a stop without a recorded start (second test).

### Verification

The targeted files of `AGENTS.md` for `animation.py`:
`tests/tui/test_frame_scheduler.py`, `tests/tui/test_animation.py`,
`tests/tui/test_frame_pipeline_load.py`, and the 13 C1b files; the pinned
ruff gate. Then the user reruns
`scripts/benchmark_animation_publication.py` on the host several times; the
C1a mounted-timing gate holds when every run is accepted with no suspension.

## Implementation order

One step: the watch, the `_invoke` change, then the tests.

## Scope and rollback

Scope: `hermes_cli/tui/animation.py`, `tests/tui/test_frame_scheduler.py`,
and the evidence in `docs/frame-scheduling-b.md` and
`docs/animation-workers-c1b.md`. Rollback: remove `_GcWatch`, `_on_gc`, its
`gc.callbacks` entry, the `import gc`, the three `_invoke` lines, and the two
tests.

## What this does not settle

- The pause still happens: a collection inside a frame still delays that
  frame by tens of milliseconds. Shortening or moving collections is the
  "tune" option the user did not choose.
- It does not approve the C1a limit values. That needs the user's reruns.
- Frame B's own text in `~/.hermes` needs the same rule; this file is the
  repo-side amendment.

## Review record

None yet.
