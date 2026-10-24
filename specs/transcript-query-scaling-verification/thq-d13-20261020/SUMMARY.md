# THQ-D13 startup heap freeze — 2026-10-20

`gc.freeze()` once after the first refresh lowers the largest frame gap in
all 16 `timing` cases against THQ-D12. The largest gaps stay above 33 ms
in the cold 160×48 and cold 80×24 turn cases (active-bash, mixed-session;
worst 71.5 ms). Both `memory` cases pass the retained-memory plateau.
Unverified: the check in a real `hermes` session.

## Change

- `hermes_cli/tui/gc_policy.py`: `freeze_startup_heap()` and
  `release_startup_heap()`.
- `HermesApp.on_mount` calls `call_after_refresh(freeze_startup_heap)`;
  `HermesApp.on_unmount` calls `release_startup_heap()` first.
- The history benchmark app makes the same two calls (cites `app.py` as
  owner).
- `tests/tui/test_gc_policy.py`: two `test_regression_thq_d13_*` tests.

## Object counts (`probes/gc_objects.py`, focused cold 160×48 active-bash)

| Run | Generation 2 objects after setup | Frozen | Full collections | Mean objects scanned | Mean / max ms |
| --- | --- | --- | --- | --- | --- |
| `none` (no freeze) | 128,276 | 0 | 236 | 155,307 | 26.7 / 36.3 |
| `setup` (freeze after setup) | 128,196 | 131,825 | 233 | 41,690 | 5.1 / 16.6 |

Fact: startup objects are about 83% of the objects that each full
collection scans without a freeze (128,276 of 155,307), which meets the
THQ-D13 condition for the freeze.

## Timing (`run1..3`, 16 cases each, 6 values per case: min–max, ms)

Command as in `../thq-d12-20261020/SUMMARY.md`; code `1a97972b76b` with
the uncommitted THQ-D13 change; each run `16 passed, 16 deselected`
(225.8 s for run 1). Load average 1.07–2.34 (`run<n>-machine.txt`).

| Case | p95 THQ-D12 | p95 THQ-D13 | Largest gap THQ-D12 | Largest gap THQ-D13 |
| --- | --- | --- | --- | --- |
| active-bash 160×48 cold | 145.0–187.7 | 124.8–170.7 | 78.6–97.6 | 47.5–71.5 |
| active-bash 160×48 warm | 80.3–84.0 | 42.1–47.2 | 42.5–56.2 | 17.2–31.1 |
| active-bash 80×24 cold | 98.5–107.6 | 83.7–126.5 | 41.7–67.8 | 34.1–70.6 |
| active-bash 80×24 warm | 41.6–66.6 | 35.3–37.3 | 32.2–45.1 | 17.0–33.4 |
| large-assistant 160×48 cold | 81.6–85.9 | 65.7–80.9 | 43.1–49.7 | 28.8–36.3 |
| large-assistant 160×48 warm | 60.1–64.0 | 36.3–41.2 | 37.6–44.6 | 18.5–35.0 |
| large-assistant 80×24 cold | 58.7–66.9 | 33.4–65.7 | 31.1–42.4 | 16.0–31.2 |
| large-assistant 80×24 warm | 35.3–37.3 | 35.7–36.7 | 30.4–32.9 | 17.1–21.6 |
| large-tool 160×48 cold | 66.2–67.6 | 33.7–47.5 | 35.2–40.5 | 15.8–28.5 |
| large-tool 160×48 warm | 57.9–65.3 | 37.5–38.6 | 34.8–44.4 | 17.1–33.8 |
| large-tool 80×24 cold | 63.9–66.1 | 33.3–42.3 | 33.3–39.9 | 13.2–27.7 |
| large-tool 80×24 warm | 35.6–38.1 | 35.6–37.0 | 30.1–38.2 | 17.5–20.9 |
| mixed-session 160×48 cold | 143.2–224.1 | 124.3–157.1 | 74.5–91.2 | 49.5–71.5 |
| mixed-session 160×48 warm | 65.9–78.9 | 35.9–37.7 | 37.0–65.6 | 19.7–33.2 |
| mixed-session 80×24 cold | 99.4–139.4 | 84.7–127.3 | 44.0–70.5 | 34.4–70.6 |
| mixed-session 80×24 warm | 36.0–65.2 | 35.5–36.4 | 32.7–37.7 | 19.3–33.6 |

Inference: the THQ-D12 finding that a gap cannot fall below one 33.3 ms
period does not hold with the freeze; idle cases now reach 13–22 ms. The
remaining cold gaps match the reconcile pass end that THQ-D14 owns.

## Memory (`memory`, traced)

`2 passed, 30 deselected` in 361.4 s. Retained bytes per cycle:
active-bash 11,678,126 / 11,929,017; mixed-session 11,709,723 /
11,933,690. The THQ-D11 active-bash value without a freeze was
13,680,981 / 14,000,860.

## Tests

Targeted tests: 315 passed, 32 skipped before (`baseline-tests.txt`);
317 passed, 32 skipped after (`after-tests.txt`; inference: the two
more are the new tests).
`tests/tui/test_gc_policy.py` alone: 2 passed. `ruff --select=F841,F821,F811`
on the changed files reports one F811 at `app.py:1371`; the unchanged
`app.py` reports the same error.

## Not done

- Check in a real `hermes` session (THQ-D13 row).
