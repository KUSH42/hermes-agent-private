# THQ-D12 untraced baseline — 2026-10-20

All 48 `timing` case runs pass (16 cases × 3 runs; each run
`16 passed, 16 deselected` in 244–246 s). Untraced p95 is far below the
current targets: the worst cold value is 224.1 ms (target 1,300 ms) and
the worst warm value is 84.0 ms (target 350 ms). The largest frame gap
exceeds 33 ms in every case, including idle ones, because the measured gap
cannot fall below one 33.3 ms `FRAME_POLICY` period (see Findings).

## Method

Command as in the THQ-D4 summary, with `-k timing`, `--junitxml=run<n>.xml`,
and `HERMES_HISTORY_BENCHMARK_RESULTS=<this directory>/run<n>`; three runs
in sequence, no other test run at the same time. Code: `38852205f95`. Some
case files record `54f3275c8d4`, a documents-only commit made during run 1;
the tested code is identical. Load average 1.0–1.75 (`run<n>-machine.txt`).

## Results (6 values per case: 3 runs × 2 cycles; min–max, ms)

| Case | p95 | Largest frame gap |
| --- | --- | --- |
| active-bash 160×48 cold | 145.0–187.7 | 78.6–97.6 |
| active-bash 160×48 warm | 80.3–84.0 | 42.5–56.2 |
| active-bash 80×24 cold | 98.5–107.6 | 41.7–67.8 |
| active-bash 80×24 warm | 41.6–66.6 | 32.2–45.1 |
| large-assistant 160×48 cold | 81.6–85.9 | 43.1–49.7 |
| large-assistant 160×48 warm | 60.1–64.0 | 37.6–44.6 |
| large-assistant 80×24 cold | 58.7–66.9 | 31.1–42.4 |
| large-assistant 80×24 warm | 35.3–37.3 | 30.4–32.9 |
| large-tool 160×48 cold | 66.2–67.6 | 35.2–40.5 |
| large-tool 160×48 warm | 57.9–65.3 | 34.8–44.4 |
| large-tool 80×24 cold | 63.9–66.1 | 33.3–39.9 |
| large-tool 80×24 warm | 35.6–38.1 | 30.1–38.2 |
| mixed-session 160×48 cold | 143.2–224.1 | 74.5–91.2 |
| mixed-session 160×48 warm | 65.9–78.9 | 37.0–65.6 |
| mixed-session 80×24 cold | 99.4–139.4 | 44.0–70.5 |
| mixed-session 80×24 warm | 36.0–65.2 | 32.7–37.7 |

## Findings

- Fact: the spread is largest in the two cold 160×48 turn cases:
  42.7 ms (active-bash) and 80.9 ms (mixed-session).
- Fact: the benchmark ticker asks for a frame every 33.3 ms
  (`frame_period_ms`), and the gap is the time between two paints. A
  delay of a few milliseconds on one tick gives a gap above 33.3 ms. Idle
  cases (large-tool 80×24 warm) reach 38.2 ms. Inference: "largest gap
  ≤ 33 ms" cannot pass on this method; the benchmark's own dropped-frame
  count uses gaps above 1.5 periods (50 ms).
- Proposed targets (user decision): cold p95 300 ms, warm p95 120 ms,
  about 34% and 43% above the worst observed values. Proposed frame-gap
  criterion (user decision): largest gap ≤ 50 ms (1.5 periods, no dropped
  frame) in the cold 160×48 cases.
