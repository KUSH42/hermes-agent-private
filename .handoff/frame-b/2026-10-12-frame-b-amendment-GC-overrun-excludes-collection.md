# Frame B amendment GC: a decoration overrun excludes garbage collection

**Status:** IMPLEMENTED
**Implementation:** complete
**Acceptance:** unverified (waits on the user's benchmark reruns)
**Parent:** Frame B (`2026-10-10-textual-frame-pipeline-spec-B.md`, in the
user's `~/.hermes`; not readable from the cloud session), the decoration
suspension rule. Implementation evidence: `docs/frame-scheduling-b.md`.
**Source revision:** `211c0aa`
**Test file:** `tests/tui/test_frame_scheduler.py`
**Estimated tests:** 3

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
| Cloud session, `gc.callbacks` thread census during the benchmark | where generation-2 collections ran | 74 of 81 off the main thread (animation worker controller, `asyncio_0`, `asyncio_1`) |

A real Textual session holds a heap at least that large, so the same
suspension can happen in production once decoration runs on the prepared
path.

### Fix

`hermes_cli/tui/animation.py` gains `import gc` and a module-level watch.
While any clock callback runs, it records the collections that overlap that
call, on any thread, using the running clock's own time source:

```python
class _GcWatch:
    """Collections overlapping running clock callbacks; one per process."""
    clock = None    # time source of the outermost open callback, else None
    depth = 0       # open _invoke calls
    running = None  # start of the collection in progress; -inf if it began while closed
    spans = []      # (start, stop) of collections that ended while the watch was open


def _on_gc(phase, info):
    # CPython reports a raising gc callback to sys.unraisablehook; it never reaches frame().
    clock = _GcWatch.clock
    if phase == "start":
        _GcWatch.running = clock() if clock is not None else float("-inf")
    elif _GcWatch.running is not None:
        if clock is not None:
            _GcWatch.spans.append((_GcWatch.running, clock()))
        _GcWatch.running = None


def _gc_overlap(started, ended):
    spans = list(_GcWatch.spans)
    if _GcWatch.running is not None:
        spans.append((_GcWatch.running, ended))
    return sum(max(0.0, min(stop, ended) - max(start, started)) for start, stop in spans)


def _register_gc_watch():
    # Drop an earlier module copy's watch (importlib.reload) so one watch runs.
    gc.callbacks[:] = [cb for cb in gc.callbacks
                       if getattr(cb, "__module__", None) != __name__
                       or getattr(cb, "__name__", None) != "_on_gc"]
    gc.callbacks.append(_on_gc)


_register_gc_watch()
```

`_invoke(sub_id, callback)` (`:561`):

1. After `started = self.now()` and `self.in_callback = True`: if
   `_GcWatch.clock is None`, set `_GcWatch.clock = self.now`; then
   `_GcWatch.depth += 1`.
2. In the existing `finally`, after `self.in_callback = False`: set
   `ended = self.now()`; `collected = _gc_overlap(started, ended)` when
   `_GcWatch.clock is self.now`, else `0.0`; `_GcWatch.depth -= 1`. When the
   depth reaches 0: `_GcWatch.clock = None`, `_GcWatch.spans.clear()`, and
   if `_GcWatch.running is not None`, set it to `float("-inf")`.
3. Return `ended - started - collected` instead of `self.now() - started`.

`threading` is not needed; `gc` is the one new import.

Nothing else changes. The overrun test at `:667` and the warning at `:670`
read the returned value, so the warning reports the callback's own time.
The frame's own budget check (`self.now() - started >= budget` at `:649`)
keeps wall time, so a long collection still ends that frame's decoration
round early. Projection callbacks also go through `_invoke` (`:612`) and
ignore its return value, so they are unaffected.

Rules for the watch:

- CPython 3.11 runs one collection at a time per process (an automatic
  collection is skipped while another runs), so one `running` value is
  enough, and spans never overlap each other.
- Any thread counts. The benchmark showed 74 of 81 generation-2 collections
  running on the animation worker controller and asyncio threads. A
  collection holds the GIL, so a callback running Python code on the main
  thread is stalled by it wherever it runs.
- A collection counts only for the part that overlaps the call
  (`max(start, started)` to `min(stop, ended)`). One that began before the
  call (`running` is `-inf`, or a start before `started`) counts from the
  call's start; one still running when the call ends counts up to the end.
- The watch uses the injected clock (`AnimationClock(clock=...)`), so a test
  with a fake clock that does not move during a collection sees 0 seconds of
  collection.
- `_invoke` nests only when a callback runs another clock's `frame()`. The
  outermost call owns the time source; spans stay until the depth returns to
  0, so the outer call also excludes a collection inside the inner call. An
  inner clock with a different time source (`self.now` is not
  `_GcWatch.clock`) excludes nothing and is charged as today.
- Module reload: the registration first removes any `_on_gc` from this
  module, so exactly one watch function runs after `importlib.reload`. After
  a `sys.modules` re-import, the old function writes only to the old
  `_GcWatch`, which no clock opens.

Accepted limit: a callback that releases the GIL (blocking I/O, a lock
wait, `time.sleep`) while another thread collects is not stalled by that
collection, yet the overlap is still subtracted, so up to that collection's
length of its own overrun is hidden. Decoration callbacks run on the event
loop and must not block; this amendment does not detect one that does.

### Behavior table

| Case | Callback's own time | Collection overlapping the call | Returned | Suspended |
| --- | --- | --- | --- | --- |
| No collection, within budget | 3 ms | 0 | 3 ms | no |
| No collection, over budget | 5 ms | 0 | 5 ms | yes, as today |
| Collection inside the call, own work within budget | 1 ms | 50 ms | 1 ms | no |
| Collection inside the call, own work over budget | 5 ms | 50 ms | 5 ms | yes |
| Collection on another thread while the call runs | 1 ms | 50 ms | 1 ms | no |
| Collection began before the call (another thread) and ends inside it | 1 ms | the part inside the call | 1 ms | no |
| Collection still running when the call ends (another thread) | 1 ms | the part inside the call | 1 ms | no |
| Nested `frame()` of a clock with the same time source, collection in the inner call | 1 ms each | 50 ms | both exclude it | no |
| Nested `frame()` of a clock with another time source | any | any | inner: wall time | as today |
| Callback releases the GIL while another thread collects | any | subtracted | may be under-reported | accepted limit |
| Projection or status callback | any | any | ignored | never suspended, as today |

### Tests (3)

All three live in `tests/tui/test_frame_scheduler.py`, which gains
`import gc`, `import logging`, `import threading`, and
`from hermes_cli.tui.animation import _GcWatch, _on_gc, _register_gc_watch`.
Each case uses a fresh
`AnimationClock(clock=now)` sharing one `FakeTime` named `now`, subscribes
its callback with `subscribe(1, cb, interval=0)`, and appends to a `seen`
list inside the callback; each case asserts its entry in `seen`, so a case
cannot pass because its callback never ran. Every test saves
`was = gc.isenabled()`, runs under `gc.disable()`, and in a `finally` calls
`gc.enable()` only if `was` is true, so no automatic collection moves the
fake time (an explicit `gc.collect()` still runs and still fires
`gc.callbacks`). Each test appends its own hook to `gc.callbacks` in its
setup, after any `_register_gc_watch()` call, because the hook must run
after `_on_gc`; the hook advances `now` by 0.05 s at each `start` phase and
is removed in the same `finally`. The same `finally` also resets
`_GcWatch.clock = None`, `_GcWatch.depth = 0`, `_GcWatch.running = None` and
`_GcWatch.spans.clear()`, so a failed case leaks nothing. Suspension is read
from the subscriber's metadata (`suspended` and `eligible`). The third test's
in-body `_register_gc_watch()` calls come after its hook; it runs no
collection afterwards, so the order does not matter there.

- `test_decoration_overrun_excludes_garbage_collection(caplog)`, under
  `caplog.at_level(logging.WARNING, logger='hermes_cli.tui.animation')`:
  1. The callback advances by 0.001 s and calls `gc.collect()`. After
     `frame()` it is not suspended.
  2. The callback advances by 0.005 s and calls `gc.collect()`. After
     `frame()` it is suspended and `'5.000 ms' in caplog.text`.
  3. After both frames, `_GcWatch.clock is None`, `_GcWatch.depth == 0` and
     `_GcWatch.spans == []`.
  4. The callback advances by 0.001 s, starts a `threading.Thread` running
     `gc.collect()`, and joins it. After `frame()` it is not suspended:
     another thread's collection is excluded.
  5. With the watch closed, the test calls `_on_gc('start', info)` by hand
     (a collection that began before the call), then runs a frame whose
     callback advances by 0.05 s (the collection's tail), calls
     `_on_gc('stop', info)`, then advances by 0.005 s. After `frame()` it is
     suspended (5 ms charged), and `_GcWatch.running is None`. `info` is
     `{'generation': 2, 'collected': 0, 'uncollectable': 0}`.
  6. The callback advances by 0.001 s, calls `_on_gc('start', info)` by hand
     (a collection still running when the call ends), advances by 0.05 s,
     and makes no stop call. After `frame()` it is not suspended; the test
     then sets `_GcWatch.running = None`.
- `test_nested_invoke_excludes_inner_collection` — clocks A and B share
  `now`. A's callback advances by 0.001 s and calls `b.frame()`; B's callback
  advances by 0.001 s and calls `gc.collect()`. After `a.frame()` neither
  subscriber is suspended and `_GcWatch.clock is None`. Then a fresh clock
  A2 on `now` and a clock C on its own `FakeTime` named `other`, with
  `other.value = now.value` set just before `a2.frame()` so the two time
  lines overlap. A2's callback advances `now` by 0.001 s and calls
  `c.frame()`; C's callback advances `other` by 0.005 s and calls
  `gc.collect()` (the hook moves `now`, not `other`). After `a2.frame()`, C
  is suspended (a clock with another time source is charged wall time) and
  A2 is not.
- `test_gc_stop_without_start_is_not_counted` — with `now.advance(1.0)`,
  open the watch by hand (`_GcWatch.clock = now`, `_GcWatch.running =
  None`, `_GcWatch.spans = []`), call `_on_gc('stop', info)`, and assert no
  exception and `_GcWatch.spans == []`; reset `_GcWatch.clock` to `None` in
  a `finally`. It then calls `_register_gc_watch()` twice and asserts that
  exactly one entry of `gc.callbacks` has
  `__module__ == 'hermes_cli.tui.animation'` and `__name__ == '_on_gc'`.

Mutations the tests must catch:

| Mutation | Caught by |
| --- | --- |
| `_invoke` returns wall time | first test, case 1 |
| Watch not closed at depth 0 (`clock` or `spans` kept) | first test, case 3 |
| Only the callback's own thread counts | first test, case 4 |
| Overlap not clipped to the call (`max(start, started)` dropped) | first test, case 5 (`-inf` start makes the return negative, so not suspended) |
| `running` not cleared at stop | first test, case 2 (and case 5) |
| In-progress collection not counted at close (`_gc_overlap` skips `running`) | first test, case 6 |
| Inner call closes the watch or clears `spans` before depth 0 | second test (A is suspended) |
| Inner call saves the outer `spans`, uses a new list, and restores the outer list when it closes | second test (A is suspended) |
| Time-source check dropped (`_GcWatch.clock is self.now`) | second test (C is not suspended) |
| A stop without a recorded start is counted | third test |
| Registration not deduplicated | third test |

The existing `test_overrun_freezes_only_decoration` stays unchanged and
still covers an overrun with no collection.

### Verification

`AGENTS.md` has no mapping for `animation.py`; run these files with
`scripts/run_tests.sh <files> -q`:
`tests/tui/test_frame_scheduler.py`, `tests/tui/test_frame_pipeline_load.py`,
and the 13 C1b files: `test_animation_worker_publication.py`,
`test_animation_worker_lifecycle.py`, `test_animation_worker_isolation.py`,
`test_anim_engines_new.py`, `test_anim_overlay.py`, `test_drawbraille_v2.py`,
`test_drawbraille_overlay.py`, `test_drawbraille_cleanup.py`,
`test_drawbraille_renderer.py`, `test_anim_orchestrator.py`,
`test_anim_crossfade_and_sdf_timeout.py`, `test_animation.py`, and
`test_invariants.py`, all under `tests/tui/`. The ruff gate is
`.venv/bin/ruff check --select=F841,F821,F811 hermes_cli/tui/`, whose count
stays 39. Then the user reruns
`scripts/benchmark_animation_publication.py` on the host several times; the
C1a mounted-timing gate holds when every run is accepted with no suspension.

## Implementation order

One step: the watch, the `_invoke` change, then the tests.

## Scope and rollback

Scope: `hermes_cli/tui/animation.py`, `tests/tui/test_frame_scheduler.py`,
and two evidence edits:

- `docs/frame-scheduling-b.md`, the paragraph beginning "Decorations use
  cached eligibility": append "A decoration callback that runs longer than
  `FramePolicy.decoration_seconds` is suspended; time spent in garbage
  collection, on any thread, during the call is not counted (Frame B amendment GC,
  `.handoff/frame-b/`)."
- `docs/animation-workers-c1b.md`, section "C1a limit gate check": append a
  paragraph that names this amendment, its commit, and the user's reruns
  after it.

Rollback: remove `_GcWatch`, `_on_gc`, `_gc_overlap`, `_register_gc_watch`,
its `gc.callbacks` entry, the `import gc`, the `_invoke` changes, the three tests and the test
file's four new imports, and both evidence edits.

## What this does not settle

- The pause still happens: a collection inside a frame still delays that
  frame by tens of milliseconds. Shortening or moving collections is the
  "tune" option the user did not choose.
- A suspension with no overlapping collection still happens as today. The
  pass-2 reviewer saw one in the cloud (4.217 ms); if the user's reruns show
  one, this amendment does not explain it.
- It does not approve the C1a limit values. That needs the user's reruns.
- Frame B's own text in `~/.hermes` needs the same rule; this file is the
  repo-side amendment.

## Review record

### Pass 1 — fresh reviewer

Found 1 HIGH, 1 MEDIUM, 5 LOW; all fixed.

- HIGH: the second test could not catch "a stop without a recorded start",
  because between frames the watch is closed. It now calls `_on_gc('stop')`
  on a hand-opened watch.
- MEDIUM: automatic collections moved the fake time and made the first test
  flaky. The test now runs under `gc.disable()`; the caplog call is named.
- LOW: a collection on another thread does not stall a callback that
  released the GIL. Only the callback's own thread counts now; a test case
  covers it.
- LOW: `_invoke` can nest (projection path). The watch is now saved and
  restored, and the false rule is gone.
- LOW: the module-reload reason was wrong. Reworded.
- LOW: the verification list and ruff command are now exact.
- LOW: the two evidence edits now name their sections and text.

### Pass 2 — fresh reviewer

Found 1 HIGH, 1 MEDIUM, 2 LOW; all fixed.

- HIGH: counting only the callback's own thread missed most of the
  evidence: 74 of 81 generation-2 collections ran off the main thread and
  still stalled it through the GIL. The watch now counts any thread's
  collection, clipped to the call; case 4 is flipped, case 5 covers a
  collection that began before the call, and the GIL-release case is a
  declared limit.
- MEDIUM: the projection path does not nest `_invoke` (`:612-621` sets
  `in_callback` but opens no `_invoke`). Nesting happens only through
  another clock's `frame()`; the text now says so, assumes a shared time
  source, and a nested test covers it.
- LOW: the test setup now names `interval=0`, a fresh clock per case, and a
  `seen` list.
- LOW: the "starts before the call" row is reachable only on another thread;
  the table says so.

### Pass 3 — fresh reviewer, with a prototype of the Fix and tests

Found 0 HIGH, 2 MEDIUM, 4 LOW; all fixed.

- MEDIUM: the "inner clock opens a new watch" mutation was ambiguous; one
  version passed every test. The row now names the save-and-restore
  version, which the second test catches.
- MEDIUM: the time-source check and the in-progress count had no test.
  Case 6 and the third clock in the second test cover them, with two new
  mutation rows.
- LOW: "`running` not cleared at stop" fails case 2 first; the row says so.
- LOW: the `finally` now keeps the caller's GC setting and resets
  `_GcWatch`.
- LOW: each test appends its hook after any re-registration, so the hook
  runs after `_on_gc`.
- LOW: the test file's new imports and the `caplog` argument are named.

### Pass 4 — fresh reviewer, with a prototype of the Fix and tests

Found 0 HIGH, 0 MEDIUM, 2 LOW; all fixed. The prototype passed all three
tests, and every mutation row failed at the named case.

- LOW: the hook-order rule contradicted the third test's in-body
  re-registration. The setup paragraph now says the order does not matter
  there.
- LOW: rollback now removes the test file's new imports.

### Pass 5 — fresh reviewer, with the prototype re-checked against this text

Zero findings. Baseline passes (the existing file plus the three new tests,
24 passed), every mutation row fails at its named case, and every line
reference and anchor holds. The loop ends here; the spec waits on the
user's approval.

## Approval

The user approved this spec on 2026-10-12 (decision card, "Approve") after
pass 5 reported zero findings. Implemented in `2e78ad5`: the 15 Verification
files give 775 passed and the 3 known failures (test_c12 crossfade, SDF bake
log, IL-8 on `animation_workers.py`), and the ruff gate count is 39.
