# PC benchmark after amendment Q (commit fe33f02c3c6)

Record time `2026-10-11T19:28:30Z`. Intel(R) Core(TM) i7-14700K, Python 3.11.13,
Textual 8.2.8, Rich 14.3.3. 30 warm-ups, 200 measurements, threshold 2 ms.
Command: `PYTHONPATH=. venv/bin/python scripts/benchmark_animation_publication.py`
(exit 0, empty stderr). Raw record: `benchmark-pc-amendment-Q.json`.
Top-level `accepted`: **true**. Values are nearest-rank p95 in milliseconds.

| Fixture | Direct I6 | Direct I6r | Direct I6 + I6r | Direct gate | Ordinary I6 | Ordinary verdict |
| --- | ---: | ---: | ---: | --- | ---: | --- |
| dense-single 200 × 60 | 0.152 | 0.061 | 0.213 | pass | 0.665 | passed |
| dense-single 240 × 80 | 0.139 | 0.055 | 0.198 | pass | 0.591 | passed |
| dense-gradient 200 × 60 | 0.329 | 0.115 | 0.447 | pass | 0.653 | passed |
| dense-gradient 240 × 80 | 0.436 | 0.164 | 0.569 | pass | 0.646 | passed |
| dense-multicolor 200 × 60 | 0.116 | 0.044 | 0.162 | pass | 0.628 | passed |
| dense-multicolor 240 × 80 | 0.105 | 0.041 | 0.146 | pass | 0.637 | passed |
| exact-policy 240 × 80 | 0.117 | 0.044 | 0.160 | pass | no ordinary run | — |

Every ordinary run completed 230 applications with 0 suspensions.

Not done on the PC: no tests, no ruff run, no change to `docs/animation-workers-c1b.md`
or to the `~/.hermes` spec copy. Amendment Q stays DRAFT; the user has not approved it.
Paint (I7), live CPU, and input latency stay unmeasured.
