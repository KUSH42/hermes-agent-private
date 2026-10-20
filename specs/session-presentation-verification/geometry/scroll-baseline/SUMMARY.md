# Range geometry pre-code baseline

The unchanged-page check does not reproduce the recorded scroll jump on
`a47f64b9baa`. The three-run gap baseline is complete. Its largest gap is
43.094 ms.
Final verification passes 69 tests with zero skips. TG-AC2 through
TG-AC4 remain unverified. This task changes no production code, archive
source, dependency, or concept contract.

## Scope and procedure

The [series index](../../../2026-10-20-session-presentation-index.md#implementation-order)
owns SPR-T4. The [range contract](../../../2026-10-20-transcript-geometry-range-spec.md#acceptance-criteria)
owns TG-AC3's causal check and TG-AC4's gap comparison. The baseline revision
has SPR-T2 and SPR-T3 and no TG-2 change. The user authorizes a test-fixture
repair after the prescribed gap case fails before measurement.

The probe reconstructs 300 synthetic reasoning entries. Entry `1` is the
root; the newest mounted page excludes it. The original temporary test is
removed, so this probe uses the retained failure record and current storage
helpers. The historical values `325 → 308` are not exact replay inputs.
The retained XML identifies `WindowPanel` as the original host.

The probe uses that fixture and the full `HermesApp` at 80×24 and 160×48.
It establishes reading intent, waits for the initial page request, then
records three reconciliation passes. Each record includes selected page
IDs, spacer totals, scroll, virtual height, source anchor, capture calls,
and restore calls. A changed selected page excludes the pass from the
unchanged-page result. All passes must preserve the source anchor.

`docs/reference_output_panel_mount_order.md`, “Archive mode,” owns mount
placement. `docs/streaming-concept.md`, I-4, owns legacy resize size sync;
it does not establish archive range acceptance. `docs/motion-concept.md`,
M-9 rule 4, cites THQ-D6's accepted gap. This task changes none of those
contracts or thresholds.

## Scroll evidence

The [renewed observations](scroll-observations.json.gz) record all four cases.
The two `WindowPanel` cases preserve offset, height, and source through all
six unchanged passes. No scroll-failure causal path is established. The
full-app 80×24 case also keeps its source and geometry. The full-app 160×48
probe can refill its page; those passes preserve their source but do not
qualify as unchanged-page evidence. The final record has ten eligible
unchanged-page passes and twelve equal source-anchor pairs.

| Host | Size | Unchanged passes | Scroll offset | Virtual height |
| --- | --- | --- | --- | --- |
| `WindowPanel` | 80×24 | 3 | 564 | 604 |
| `WindowPanel` | 160×48 | 3 | 524 | 604 |
| `HermesApp` | 80×24 | 3 | 572 | 607 |
| `HermesApp` | 160×48 | 1 | 532 | 607 |

The first diagnostic has two cleanup failures: it names a nonexistent
`_hint_write_task`. The corrected probe awaits `_geometry_writer_task`.
An early full-app diagnostic also uses programmatic scrolling while pinned;
its follow movement is excluded. `action_pause_scroll()` does nothing while
idle. The final probe uses `_scroll_by_user()` and checks anchored state.
A later diagnostic allows the initial page request to settle before capture.
All earlier raw observations remain local and retain their own provenance.

## Gap baseline

The first prescribed THQ-D14 case fails before collecting either cycle.
`hermes_cli/tui/transcript/regions.py:79–80` calls `service.pinned(region)`,
but `tests/tui/test_transcript_window.py:87–94` on the baseline omits that
method. `tests/tui/test_transcript_resources.py:698` fails its seek assertion.
`window.seek()` returns false;
both `p95_ms` and `frame_gap_max_ms` are null. This run cannot define a gap
baseline or prove a runtime latency regression. The
[sanitized failure log](initial-gap-failure.log.gz) retains the traceback.

The prepared fixture patch binds the production `TranscriptService.pinned`
method and supplies its app. The user approves that repair on 2026-10-20.
The benchmark keeps its workload, assertions, timeout, and thresholds.
No constant-false pin stub or runtime workaround replaces the production
method. The before-repair owner check passes 65 tests with zero skips. Three
fresh-process cases then pass p95, with 100 movements per cycle and zero
skips. Source hashes match before and after each run and across all three.
The [measurement record](verified.json) retains raw precision, commands,
environment, limits, source hashes, and the failed first attempt.

| Run | p95 ms, cycles 1/2 | Largest gaps ms, cycles 1/2 |
| --- | --- | --- |
| 1 | 188.621 / 223.578 | 34.918 / 34.318 |
| 2 | 206.284 / 207.335 | 33.194 / 43.094 |
| 3 | 220.510 / 229.374 | 39.476 / 33.442 |

TG-AC4's later comparison uses the largest raw value from all six cycles:
43.09423398808576 ms. The displayed table rounds values for reading.
THQ-D6's separate accepted gap remains 33 ms; all three cases exceed it.
No paint gate closes and no threshold changes. The next comparison needs
three runs with the same fixture repair and TG-2 changes only. If other
production code changes, repeat both pre-code steps under TG-AC3.

## Environment and exclusions

The initial host snapshot has 28 logical CPUs, 9,472 MiB available RAM,
and 9,423 MiB used swap. The existing bounded runner verifies
CPUQuota=200%, MemoryMax=6 GiB, MemorySwapMax=0, Nice=15, idle I/O, and one
serial test worker before pytest.
The scroll checks keep the canonical 30-second timeout. The prescribed
benchmark keeps its existing 600-second timeout and runs without diagnostic
hooks or `tracemalloc`. The Hermes background terminal tool is unavailable;
the command tool tracks each waiting transient service. No shell background
wrapper is used.

The full repository and full TUI suites do not run. Project instructions
require targeted TUI checks. Geometry PTY, spacer-state, recovery, providers,
clean-checkout verification, startup, integration, and earlier paint gates
remain unverified. A pre-code baseline cannot satisfy TG-AC2 through TG-AC4.
The earlier 288-pass owner selection is not renewed here. Its two recorded
frame-continuity failures are not rerun. The final fixture check renews only
the affected window owner and this probe: 65 plus four tests pass, with zero
failures, errors, or skips. Final source hashes match the three timing runs,
and all recorded memory events remain zero. No production diff is present.

## Closing checks

The canonical TUI skill records reading intent, unchanged-page eligibility,
and the shared pin-method fixture. Skill link checks pass. Project,
feedback, user, and reference memory writes are skipped: code, specs,
evidence, and history own the facts. No new lasting preference is introduced.
The project has no applicable Markdown formatter for this task. Deployment
and durable-data recovery do not apply to a fixture-only change; no runtime
or cache migration occurs. The evidence collector first expects a
resource-test hash in the final owner manifest. That manifest covers different tests; a direct current-file
hash completes the comparison. This collector correction changes no test
or measurement and requires no rerun. All 72 local file links resolve.
Source hashes match; `git diff --check` passes. The final owner check has 69 passes and zero skips. The commit
includes the fixture, probe, sanitized evidence, plan, handover, range
evidence updates, and skill notes. Raw logs, XML, and earlier diagnostic
records remain local. No push occurs.

File audit: 72 repository files read; 201 repository files written, including
local generated evidence and bytecode. Reads exceed twice the files cited
in the final response because fixture diagnosis, runner inspection, and
raw evidence checks require that scope. The existing geometry authorization
covers reads beyond 25 files.
