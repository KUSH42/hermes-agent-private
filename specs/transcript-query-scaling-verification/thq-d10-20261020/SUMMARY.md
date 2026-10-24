# Why fewer layouts do not lower p95, cold active-bash — 2026-10-20

THQ-D9 removes screen layouts that change no visible row, but the movement
time comes mainly from other work. Per cold 160×48 active-bash movement,
about 63% of the time is Textual paint work. The largest single item is two
full-screen layout and paint passes, about 200 ms. Each runs at the end of a
reconcile pass, inside `restore_anchor(paint=True)`. Store reads on worker
threads add about 137 ms. Range spacers (option b) are not a main cost.

## Method

Code: `179c730fda5` (THQ-D9); later commits change no file under
`hermes_cli/` or `tests/`. Benchmark command as in the
THQ-D6 summary, run alone, with one probe plugin loaded through
`PYTHONPATH=probes` and `-p <plugin>`.

- `probes/movement_split.py`: a thread samples the main thread every 0.5 ms
  during each timed movement. It records the busy category (innermost
  Textual, Rich, or Hermes frame) or, while the loop waits in `select`, the
  innermost await of the controller's reconcile task. Each sample carries the
  time since the previous sample. It also times every `restore_anchor` and
  `_read` call directly.
- `probes/paint_wait_trace.py`: records screen idle, timer, layout,
  compositor paint, and callback events inside each painting
  `restore_anchor` call.

Both probes slow the run: p95 rises from about 750 ms to 1,232/1,291 ms in
the split run. Use the shares and the direct call times, not the absolute
p95. The probe runs fail the retained-memory growth check (the probe keeps
its samples, as in THQ-D9); `paint-wait` passes.

An earlier, unweighted version of the split counted idle time 5 to 10 times
too high. The sampler gets the GIL at once when the loop enters `select`, but
only at the 5 ms switch interval while Python code runs. That version
reported about 60% idle time; the weighted split replaces it.

## Results (`split.json`, mean of 200 movements, wall 1,064 ms)

| Item | ms per movement |
| --- | --- |
| Textual compositor | 324 |
| Textual styles cache (line rendering) | 215 |
| Loop idle, waiting for `_read` worker threads (`window.py:661`) | 147 |
| Samples weighted by a garbage collection (`animation.py:_on_gc`, inference) | 98 |
| Textual layout (arrange) | 58 |
| Loop idle, other | 78 |
| Rich, Textual CSS, other | 110 |
| Hermes window, replay, and policy code | 31 |

Direct call times per movement: `restore_anchor(paint=True)` 2 calls,
201.8 ms; `_read(navigation)` 2 calls, 68.9 ms; `_read(read_body)` 19 calls,
67.7 ms; `restore_anchor(mounted_cache=True)` 2 calls, 9.1 ms. The slowest
10% of movements (wall 1,288 ms) have the same distribution with more
compositor (427 ms) and styles-cache (264 ms) time.

## Paint waits (`paint-wait.json`, 506 calls)

`restore_anchor(paint=True)` takes p50 91.8 ms and p90 139.6 ms. Its two
`call_after_refresh` waits run only when Textual's screen update timer
fires (`UPDATE_PERIOD` 1/60 s). The timer then runs `Screen._refresh_layout`,
a full layout followed by a full compositor paint:

| Call | Wait | Timer-driven layout | Compositor paint inside it | Idle before next event |
| --- | --- | --- | --- | --- |
| median | 91.4 | 49.1 | 59.6 (two paints) | 16.5 |
| longest six | 180.5–197.9 | 148.1–169.6 | 33.9–113.6 | 12.3–28.2 |

## Findings

- Fact: two full-screen layout and paint passes per movement cost about
  200 ms. THQ-D9 removed only layouts that did not reach this path.
- Fact: about 137 ms per movement waits on worker-thread store reads. The
  19 body reads run one after another, 3.2 ms median each.
- Fact: the benchmark runs `tracemalloc` during the timed movements, so every
  allocation in the paint path costs more than in production. This affects
  every THQ benchmark result, not only this run.
- Inference: one full compositor paint of a 160×48 screen takes 30–110 ms,
  which is much more than 48 visible rows need. Its cost likely scales with
  the mounted widgets, not with the visible rows. This is not measured.
- Inference: about 98 ms per movement is cyclic garbage collection.

## Not verified

- One run per probe; p95 variance between runs is at least 20 ms.
- The compositor cost per mounted widget is not measured.
- The share of the `tracemalloc` overhead is not measured.
- Real terminal output cost is not included.
