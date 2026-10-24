# THQ-D14 pass-end layout — handover, 2026-10-20

State: the spec header owns the status (`DRAFT`), and its
[Review loop](../../2026-10-18-transcript-query-scaling-spec.md#review-loop)
section owns pass counts. Pass 15 finds 0 HIGH, 1 MEDIUM, and 1 LOW issue.
Both findings are fixed; the fixes are unreviewed. No further review runs. On
2026-10-20 the user asks for one last review pass, then confirms that
THQ-D14 proceeds while the status is `DRAFT` (`AGENTS.md`, "Specs"). The
THQ-D14 row owns the plan, the verification, and the reasons; this file
does not repeat them. The pre-change probe passes the layout-sum gate.
The baseline is complete, and the controller change is applied. Both
regression cases pass. Final functional verification passes with only the
32 opt-in benchmark skips. All three timing cases pass p95 but fail the
accepted frame gap. THQ-D14 is blocked on the user decision; code is retained.

## Execution record

The THQ-D14 row owns the plan and its state. Pass 15 is the final review;
both findings are fixed, and the fixes are unreviewed. The pre-change probe
passes its gate. The two-part controller change, pinned resize-request
correction, regressions, and final functional selection are complete.
Three focused timing cases pass p95 and fail the accepted frame gap.
Next: user decision on the gap result. No further source change, review pass,
THQ-D4 run, or push occurs in this continuation.

Historical probe detail: review pass 9 checks that Python 3.11.13 reports
the `with` line for implicit `__exit__`. The pre-change probe therefore keys
the two geometry layouts with `reconcile:1443` and `reconcile:1476`.
Those keys belong to the measured pre-change revision, not the final code.

## Updated drafts

The applied source patch matches the THQ-D14 row and includes the pinned
resize-request correction below. `git apply --reverse --check` passes.
The regression draft covers captured reading and pinned live-edge states.
It observes `Compositor.reflow` and `reflow_visible` from the first final
range update through the `restore_anchor` paint callback. It checks spacer
growth and both viewport guards before checking the layout counts.
Both regressions run only after the baseline ends.
The probe now records per-call sums; its self-check and benchmark pass.

## Review pass 15 verification

The review changes only the spec and this tracking file. `git diff --check`
passes. Runtime baseline, full-suite, single-test, benchmark, and terminal
checks are skipped for these document-only changes. The spec has 329 lines.
The two findings need no concept change. Skill and memory writes are skipped:
all findings and decisions have owners in the spec and git history. No
formatter runs; the project has no applicable Markdown format command.
No push runs.

## Pre-change probe evidence

Revision: `7deb6206c27`, with only the probe and tracking documents changed.
Production source and tests match THQ-D13. Python 3.11.13, Textual 8.2.8.
The [command](before-probe/command.json) and
[probe patch](before-probe/probe.patch.gz) reproduce the measurement.
The [run log](before-probe/resources.log.gz) reports one passing case in
46.79 seconds, with zero skips. The first service launch exits 127 before
pytest starts because its working directory is the home directory; the
[failed launch](before-probe/failed-launch.log.gz) is retained. The retry uses
`systemd-run --same-dir`. The Hermes background terminal tool is unavailable
in this session; the command tool tracks the waiting service process.

Resource limits are verified before launch and on the running service:
CPU `200000 100000`, memory 6,442,450,944 bytes, swap 0 bytes, nice 15,
and idle I/O priority. The case runs serially (`-n 0`). No other test process
runs during the benchmark. Before launch, available RAM is 13,455 MiB;
swap use is 9,377 MiB. These limits leave desktop capacity but do not prove
responsiveness.

The [layout results](before-probe/layout-units.json.gz) retain 400 pass-end
sums: median 4.196 ms, maximum 14.000 ms. The maximum passes the accepted
gap from THQ-D6. Each sum estimates the proposed merged layout; it measures
layouts only. The table reports maximum and median per individual call.

| Pass-end site on the measured source | Layout | Maximum ms | Median ms |
| --- | --- | --- | --- |
| `reconcile:1443` ranges | full | 8.064 | 1.828 |
| `reconcile:1443` ranges | scroll | 0.284 | 0.178 |
| `reconcile:1476` order | full | 9.202 | 1.348 |
| `reconcile:1476` order | scroll | 0.231 | 0.170 |
| `reconcile:1492` restore | full | 9.171 | 1.834 |
| `reconcile:1492` restore | scroll | 0.233 | 0.161 |

The case's p95 values are 124.317/193.156 ms. Largest frame gaps remain
51.306/91.929 ms; these are pre-change results, not THQ-D14 acceptance.
The probe self-check verifies one sum for an eligible call, excludes an
inactive entry, an inactive final scroll, and a missing final scroll, ignores
unrelated layouts, and restores its hooks. The check uses the checkout's
`venv`; an initial `.venv` command exits 127 before the check starts.

## Functional baseline

The baseline runs before production code or test changes, through
`scripts/run_tests.sh -n 0 --tb=short -q -p no:cacheprovider
--junitxml=specs/transcript-query-scaling-verification/thq-d14-20261020/baseline.xml
tests/tui/test_transcript_*.py tests/tui/test_invariants.py`.
The transient service is `thq-d14-baseline`, using the same verified resource
limits and `HERMES_TEST_WORKERS=1`. Result: 603 passed, 33 skipped in 623.85 seconds, zero failures. The
[baseline log](baseline.log.gz) retains output. The full repository suite is
excluded: project instructions require targeted Textual files and prohibit
the full TUI suite. No production change or changed-regression run occurs
before this baseline ends. Of the skips, 32 are opt-in benchmark cases.
The remaining lint invariant cannot find `ruff` on the service path. The
existing host Ruff 0.15.4 passes that unchanged invariant alone in
`baseline-lint.log.gz`; final runs expose that executable without installation.

## Regression and pinned correction

Both new regression cases fail on the unchanged controller: each counts
three full reflows and three visible reflows. Spacer growth and viewport
guards pass before the count assertion. `reading-before.log.gz` and
`pinned-before.log.gz` retain the expected failures. The reading case passes
after the patch (`reading-after.log.gz`).

The first pinned attempt preserves the live edge but counts two full reflows
and one visible reflow (`pinned-after.log.gz`). The diagnostic probes in
`probes/reflow_calls.py` record the cause: the explicit layout updates
`virtual_size`, which requests another layout. Before following, the pinned
restore must serve those requests for both descendants and the panel.
`walk_children` excludes the panel itself. Serving descendants alone still
fails (`pinned-corrected.log.gz`); adding `panel._check_refresh()` passes
(`pinned-corrected2.log.gz`). The existing settle callback clears the requests
already served by the explicit layout. The test assertions remain unchanged.

Removing only the new immediate follow through `probes/no_follow.py` fails
the pinned guard: first-paint scroll 275, maximum 435, with exactly one full
and one visible reflow (`no-follow.log.gz`). The deferred follow stays active.
No production mutation is used for this check. These focused development
failures do not trigger a third broad selection; final verification has not
started. No benchmark runs during these source changes.

## Final functional verification

The baseline command runs once more with the corrected service path and
`--junitxml=specs/transcript-query-scaling-verification/thq-d14-20261020/final.xml`.
The [final log](final.log.gz) reports 606 passed, zero failures, and 32 skipped
in 614.70 seconds. All skips are the opt-in history benchmark cases;
the Ruff invariant runs and passes. No third broad selection runs.
`final-source-sha256.json` records the tested controller and test hashes;
the hashes still match. `body-equivalence.json` confirms that the moved
range and ordering bodies match the baseline's abstract syntax trees.
No runtime source or test edit occurs during a benchmark.

Both TUI skill files capture the new API, resize-request cause, and regression
method. `agents-links check` passes for the four TUI skill links. New memory
entries and index writes are skipped: the code, skill, spec, and git history
own all new facts. No new user preference or correction needs a memory.
The two existing pass-only controller catches log cancellation tracebacks;
no silent catch is added or changed.

No schema, durable-data, deployment, or dependency change belongs to THQ-D14.
Recovery uses the previous controller revision. Real-session verification,
the full resource matrix, and parent terminal frames remain owned by THQ-D4.
The full repository suite and real-provider behavior remain unverified.

## Three focused timing runs

Each case runs in its own fresh process with the same verified limits,
without `tracemalloc` or a diagnostic plugin. Each completes 200 movements,
passes p95, and has zero skips. The per-run `command.json`, `resources.log.gz`,
`resources.xml.gz`, and compressed resource JSON retain the invocation and results.
Source and test hashes match `final-source-sha256.json` after all three runs.

| Run | p95 ms, cycles 1/2 | Largest gaps ms, cycles 1/2 | Gap result |
| --- | --- | --- | --- |
| [Timing 1](timing-1/command.json) | 125.410/135.940 | 59.571/57.903 | failed |
| [Timing 2](timing-2/command.json) | 116.453/129.449 | 42.072/50.813 | failed |
| [Timing 3](timing-3/command.json) | 117.300/162.745 | 44.037/65.249 | failed |

The accepted gap stays owned by THQ-D6 (33 ms); THQ-D12's proposed targets
remain undecided. The worst measured gap is 65.249 ms. Per the THQ-D14 row,
keep the code and set the task to `blocked` with the next user decision.
No extra profiling, threshold change, full matrix, combined selection, or
real-session check occurs. THQ-D4 remains pending; its row allows those
checks after this code and its p95 checks, independently of the gap result.

D-11 in `docs/motion-concept.md` stays open. Recommendations remain in the
THQ-D14 row: correct the historical collection/gap figures and distinguish
full reflows from visible reflows. This task changes no concept document.
The full repository suite, THQ-D4 acceptance, parent terminal frames,
real-session freeze check, and real-provider behavior remain unverified.

## Evidence retention

Raw logs, XML results, large measurement JSON, diagnostic JSON, and the
pre-change probe patch use deterministic gzip compression (`mtime=0`).
Decompression restores their original bytes. Commands name raw output paths;
the retained artifacts add `.gz` after verification. This keeps pytest's
raw failure whitespace and patch context intact. The controller and test
files stay unchanged after final verification. Local links and staged
whitespace checks pass after compression.

## Closing checks

All 65 staged files pass the credential/email-pattern scan; added fixture
data is synthetic. Every compressed artifact decompresses. Local document
links resolve, staged controller/test hashes match the verified manifest,
and staged whitespace checks pass. All final verification services are
inactive. Existing unrelated SVG edits and untracked evidence remain outside
the commit. The local commit uses `perf(tui): combine transcript pass-end
layouts`; no push runs.

File audit from this session's own tool calls: 126 files read and 109 files
written, including 44 raw evidence files and their 44 compressed replacements.
The retained change has 65 files. Read counts exclude `SKILL.md`, memory,
search output, subagent reads, and implicit runtime imports. Extra reads
cover contracts, regression fixtures, Textual source, and retained evidence.
