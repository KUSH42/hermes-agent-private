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
    thread = None     # threading.get_ident() of the running callback
    started = None    # clock value at the start of a collection inside the watch
    total = 0.0       # collection seconds inside the watch


def _on_gc(phase, info):
    # CPython reports a raising gc callback to sys.unraisablehook; it never reaches frame().
    clock = _GcWatch.clock
    if clock is None or threading.get_ident() != _GcWatch.thread:
        return
    if phase == "start":
        _GcWatch.started = clock()
    elif _GcWatch.started is not None:
        _GcWatch.total += clock() - _GcWatch.started
        _GcWatch.started = None


gc.callbacks.append(_on_gc)
```

`_invoke(sub_id, callback)` (`:561`):

1. After `started = self.now()` and `self.in_callback = True`, save
   `outer = (_GcWatch.clock, _GcWatch.thread, _GcWatch.started,
   _GcWatch.total)`, then set `_GcWatch.clock = self.now`,
   `_GcWatch.thread = threading.get_ident()`, `_GcWatch.started = None`,
   `_GcWatch.total = 0.0`.
2. In the existing `finally`, after `self.in_callback = False`, read
   `collected = _GcWatch.total`, then restore `(_GcWatch.clock,
   _GcWatch.thread, _GcWatch.started, _GcWatch.total) = outer`, adding
   `collected` to the restored `total` when the restored `clock` is not
   `None` (a nested call's collections also stalled the outer callback).
3. Return `self.now() - started - collected` instead of
   `self.now() - started`.

`threading` is already imported (`animation.py:12`); `gc` is new.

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
- Only collections on the callback's own thread count. A collection on
  another thread (for example the animation worker controller thread) is
  charged to the callback as today: when the callback releases the GIL
  (blocking I/O, a lock wait, `time.sleep`), that collection does not stall
  it, and subtracting it would hide the callback's own overrun.
- The watch uses the injected clock (`AnimationClock(clock=...)`), so a test
  with a fake clock that does not move during a collection sees 0 seconds of
  collection.
- After `importlib.reload`, both `_on_gc` functions read the same new
  `_GcWatch`; the first stop clears `started`, so a collection is counted
  once. After a `sys.modules` re-import, the old function reads the old
  `_GcWatch`, whose `clock` stays `None`, so it adds nothing.
- `_invoke` can nest: the projection path calls it while `in_callback` is
  already true (`:619-621`, then `:612`), and a callback could drive another
  clock's `frame()`. Saving and restoring the outer watch (steps 1 and 2)
  keeps the outer call's collection time, including the nested call's.

### Behavior table

| Case | Callback's own time | Collection inside the call | Returned | Suspended |
| --- | --- | --- | --- | --- |
| No collection, within budget | 3 ms | 0 | 3 ms | no |
| No collection, over budget | 5 ms | 0 | 5 ms | yes, as today |
| Collection lands in the call, own work within budget | 1 ms | 50 ms | 1 ms | no |
| Collection lands in the call, own work over budget | 5 ms | 50 ms | 5 ms | yes |
| Collection starts before the call and ends inside it | 1 ms | partial, not counted | 1 ms + partial | as today |
| Collection on another thread while the call runs | 1 ms | not counted | wall time | as today |
| Nested `_invoke` with a collection inside the inner call | 1 ms outer | 50 ms | inner and outer both exclude it | no |
| Projection or status callback | any | any | ignored | never suspended, as today |

### Tests (2)

- `test_decoration_overrun_excludes_garbage_collection` in
  `tests/tui/test_frame_scheduler.py` — `FakeTime` clock; the body runs
  under `gc.disable()` with `gc.enable()` in a `finally`, so no automatic
  collection moves the fake time (an explicit `gc.collect()` still runs and
  still fires `gc.callbacks`). A test hook appended to `gc.callbacks`
  advances the fake time by 0.05 s at each `start` phase and is removed in
  the same `finally`. Under `caplog.at_level(logging.WARNING,
  logger='hermes_cli.tui.animation')`:
  - A decoration callback advances by 0.001 s and calls `gc.collect()`.
    After `clock.frame()` the subscriber's metadata has `suspended` false and
    `eligible` true.
  - A second clock's decoration callback advances by 0.005 s and calls
    `gc.collect()`. After its `frame()` the subscriber is suspended and
    `'5.000 ms' in caplog.text`.
  - After both frames `_GcWatch.clock is None` and `_GcWatch.thread is None`.
  - A callback that starts a `threading.Thread` running `gc.collect()` and
    joins it, after advancing by 0.001 s, is suspended (0.051 s charged):
    another thread's collection is not excluded.
- `test_gc_stop_without_start_is_not_counted` — with
  `now = FakeTime(); now.advance(1.0)`, open the watch by hand
  (`_GcWatch.clock = now`, `_GcWatch.thread = threading.get_ident()`,
  `_GcWatch.started = None`, `_GcWatch.total = 0.0`), call
  `_on_gc('stop', {'generation': 2, 'collected': 0, 'uncollectable': 0})`,
  and assert no exception and `_GcWatch.total == 0.0`; reset
  `_GcWatch.clock` and `_GcWatch.thread` to `None` in a `finally`.

Mutations each test must catch:

| Mutation | Caught by |
| --- | --- |
| `_invoke` returns wall time | first test, first case |
| `_GcWatch.clock` left set after the callback | first test, third case |
| No thread check in `_on_gc` | first test, fourth case |
| A stop without a recorded start is counted (`else:`, or `started or 0`) | second test (`TypeError`, or `total == 1.0`) |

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
  collection on the callback's thread is not counted (Frame B amendment GC,
  `.handoff/frame-b/`)."
- `docs/animation-workers-c1b.md`, section "C1a limit gate check": append a
  paragraph that names this amendment, its commit, and the user's reruns
  after it.

Rollback: remove `_GcWatch`, `_on_gc`, its `gc.callbacks` entry, the
`import gc`, the `_invoke` changes, the two tests, and both evidence edits.

## What this does not settle

- The pause still happens: a collection inside a frame still delays that
  frame by tens of milliseconds. Shortening or moving collections is the
  "tune" option the user did not choose.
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
