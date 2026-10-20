# Session rendering implementation handover

The rendering implementation is repaired but not accepted. The five failing
owner checks pass as focused nodes, and the four-case PTY matrix passes. The
third full serial selection has not run: WR-009 requires user approval for it.
The SR-2 review and the cross-session root-ID check remain open. No
implementation commit or push occurs.

## Authorization and scope

The user requests implementation of the first approved spec in the
[series index](2026-10-20-session-presentation-index.md). This means the
[approved rendering index](2026-10-20-session-rendering-spec.md) and both
approved children: [regions](2026-10-20-session-rendering-regions-spec.md)
and [complete copy](2026-10-20-session-reasoning-copy-spec.md).
SPR-T2 and SPR-T2-COPY remain in progress. The series index retains the only
execution list. Geometry and startup remain DRAFT and outside this task.
The user permits reads beyond the 25-file limit for this implementation.
No agent delegation occurs.

Work remains on `dev`, based on `ace6fd64ae7`. Concept files remain unchanged.
The first session requests handover after the first final serial owner pass.
The continuation session on 2026-10-20 repairs the five failures and renews
the terminal evidence. All test and PTY processes from both sessions have exited.

## Retained implementation

The following changes are uncommitted and require repair and verification.

| File | Retained change |
| --- | --- |
| `hermes_cli/tui/transcript/regions.py` — new | Controller-owned `ReasoningRegions`: selected root lookup, passive runs, staged publication, shared collapse, local-choice charges, retirement by charge identity, and row use and budget truncation of the last published pass |
| `hermes_cli/tui/transcript/replay.py` | `HistoryControls`, `ReasoningRegion` (with `budget_dropped`), shared header geometry, region copy binding, and fallback notice state across entries |
| `hermes_cli/tui/transcript/window.py` | Region integration, region row budget handoff, detached-region recheck, retained-choice pruning, pin checks, cleanup, and region widget reservation support |
| `hermes_cli/tui/transcript/store.py` | `Page.token` and `reasoning_target` adapter |
| `hermes_cli/tui/transcript/snapshot.py` | Immutable `ReasoningSourceTarget`, exclusive snapshot target, bounded resolution, and one complete source record |
| `hermes_cli/tui/transcript/copy.py` | Complete reasoning copy/export binding and repeated-cancellation protection for pending workers |
| `hermes_cli/tui/services/transcript.py` | Same-session reasoning-collapse admission, current-capture metadata path, and generation-guarded rollback |
| `hermes_state.py` | Selected-reference source resolution in one read transaction; sealed reasoning override exception |
| `hermes_cli/tui/hermes.tcss` | Shared reasoning gutter styling |
| `tests/tui/test_session_rendering.py` — new | 37 passing cases in the final pass, plus `test_regression_spr_t2_forget_removes_region_charges_by_identity` |
| `tests/tui/test_transcript_panel_integration.py` | Updated region, collapse, control, and spacing expectations |
| `tests/tui/test_transcript_window.py` | One changed title assertion; preserve the earlier screen-host change described below |

The database query resolves a source through selected revision ranges,
session/capture ownership, and the page token's lineage cutoff. It does not
use the moving recovery cursor. It reads the frozen source extent without
an entry-publication clamp. Stored projections and source bytes remain
immutable. No schema, dependency, or archive migration is added.

An unpublished parser child can appear between code and fallback entries.
The region builder retains that child's run membership without showing a
body or splitting the reasoning region. The parser remains unchanged.

## Verification result

The baseline passes 500 tests with zero failures, errors, or skips. The two
baseline directories are
`specs/transcript-paint-checkpoints-verification/session-rendering-baseline/`
and `specs/transcript-paint-checkpoints-verification/session-rendering-contract-baseline/`.

The last full serial selection is the second run under WR-009. It contains
537 tests: **532 passed, five failed, zero errors, zero skips**. Its evidence
lives under `specs/session-presentation-verification/rendering/final/`:
`command.json`, per-file logs, and JUnit XML files `0.xml` through `9.xml`.
The runner is [run.py](session-presentation-verification/rendering/run.py).
The repairs below change `regions.py`, `window.py`, `replay.py`, and the new
test file, so that selection is stale for every owner file. The per-file
counts it records no longer describe the current tree.

Both full runs use `scripts/run_tests.sh`, serial files, `-n 0`, and the
unchanged 30-second timeout. The wrappers verify effective CPUQuota=200%,
MemoryMax=6G, MemorySwapMax=0, Nice=15, and idle I/O before tests start.
`nice -n 15` adds to the caller's nice value; the wrapper must set the
absolute value with `renice -n 15 -p $$`. These limits do not establish
desktop responsiveness. The repository-wide suite is omitted under the
targeted TUI test rule.

The focused repair evidence lives under
`specs/session-presentation-verification/rendering/repair-focused/`. It runs
the five earlier failing nodes and the new regression test, one node per
JUnit file `0.xml` through `5.xml`. Result: six passed, zero errors, zero
failures, zero skips, matching source hashes before and after, and zero cgroup
memory events. The new regression test fails against the old `forget` body.

Run the third full selection only after user approval under WR-009:

```bash
systemd-run --user --scope --quiet -p CPUQuota=200% -p MemoryMax=6G -p MemorySwapMax=0 \
  bash -c 'renice -n 15 -p $$ >/dev/null && exec ionice -c 3 venv/bin/python specs/session-presentation-verification/rendering/run.py final-2 \
  tests/tui/test_session_rendering.py tests/tui/test_transcript_replay.py tests/tui/test_transcript_capture.py \
  tests/tui/test_transcript_window.py tests/tui/test_transcript_copy.py tests/tui/test_archive_code_controls.py \
  tests/tui/test_transcript_store.py tests/tui/test_transcript_sessions.py \
  tests/tui/test_transcript_panel_integration.py tests/tui/test_invariants.py'
```

The expected result is 538 passed, zero failures, errors, and skips. Confirm
the file list against `final/command.json` before the run.

## Repaired failures and causes

These findings belong to SPR-T2. Each repair is verified by its focused node.

| Failing test | Cause and repair |
| --- | --- |
| `test_regression_scroll_into_unloaded_range_fills_the_page` in panel integration | `Reservation` is a dataclass. A released charge no longer compares equal to an unreleased sibling, so `list.remove` in `ReasoningRegions.forget` removed a sibling's charge and later raised `ValueError`. `forget` now removes charges by identity. |
| `test_regression_forward_page_near_end_keeps_a_full_page` in panel integration | The region pass stopped at its row budget, but the window counted the new region views at one row each, because they had no layout. The later answer entry then mounted and moved the page end to the live edge. The region controller now reports its row use and budget truncation; the window starts its budget from those values. |
| `TestYieldAndUnload::test_reconciliation_rechecks_detached_host` in panel integration | Regions publish before the later `read_body` call that detaches the shell. After the entry loop, a detached region now sets `pending`; the next pass drops the detached views and restages the run under the cold shell. |
| `TestILEX1::test_il_ex_1_no_silent_swallow` and `test_ilex_2_no_untagged_swallows` in invariants | The intentional `StaleArchiveRead` handler in `ReasoningRegions.reconcile` now carries the same `il-ex-1-exempt` reason as the equivalent window handler. |

Two checks remain open. Bind identical root IDs from different source
sessions without merging them, including root-body reentry. Existing region
keys include the source session, but the controller's `views` mapping still
uses entry IDs alone. No collision fixture runs. Review the code-first root
choice against SR-2: `code_can_toggle` now excludes entry kind `reasoning`,
so the region owns its single root collapse action. Separate code entries
retain their controls. The 37-case pass covers code-first source copy, but
does not settle any conflict with the unchanged-code-eligibility clause.

## Real terminal evidence

[pty_probe.py](session-presentation-verification/rendering/pty_probe.py)
uses a Linux PTY with `TERM=xterm-256color` and real `HermesApp.run()`.
`cli.py` selects this same Textual class and calls `run`; Ink is not used.
The fixture substitutes an offline CLI object and clipboard collector.
No provider request runs. Parent and child verify the resource limits.

`terminal-attempt-7/` holds the current evidence. `matrix.json` records
`passed: true` for all four cases at `2026-10-20T14:46:05.210259Z`: 80×24 and
160×48, each with the default and mono skins. Each case checks native Enter
activation for collapse, complete reasoning copy, expansion, and code copy.
Each case also checks backward/forward paging, cold root reveal, a real fixed
live tool between runs, inherited source cutoff, and SIGWINCH resize. Each
`result.json` records source hashes. SVG captures and raw PTY bytes remain
local. Every recorded compositor frame checks duplicate entry identities.
This is not a paint-latency gate.

The earlier 160×48 default failure, `RevealResult(status='unavailable',
reason='read_failure')`, does not recur after the retirement repair. The
causal link is inferred from that change; no separate reveal test isolates it.
Attempts 1 through 6 and `terminal-reveal-diagnostic/` remain local for
diagnosis. Geometry, startup readiness, earlier timer/paint gates, real
providers, and production readiness remain unverified.

## Workspace and commit boundary

Preserve the pre-existing working changes in both report SVGs,
`hermes_cli/tui/frame_screen.py`, `tests/tui/test_frame_scheduler.py`,
`skills/tui-development/references/frame-scheduling.md`, and
`specs/transcript-paint-checkpoints-verification/run.py`.
The first seven added lines under the TUI skill changelog also predate this
implementation. `tests/tui/test_transcript_window.py` already adds
`WindowApp.get_default_screen`; only the title assertion belongs here.
Other old untracked verification directories remain outside this task.

Keep the new `regions.py`, test file, and rendering evidence directory; they
are untracked implementation work. Evidence JSON, XML, logs, failure traces,
and PTY bytes can contain absolute local paths or host metadata. Sanitize
those artifacts before staging. Generated `home/` trees belong to the probe
and need not enter a commit. No source data outside synthetic fixtures is used.

Ruff on changed runtime files, test files, and both new harness files passes.
`git diff --check` passes on runtime and test files after the repairs.
Existing silent catches remain in `hermes_state.py` rollback cleanup and
unrelated window cancellation paths. They are not repaired by this task.

The TUI skill and its output-history reference record the reusable facts and
the incomplete state. Project, feedback, user, and reference memory writes
are skipped: source, specs, evidence, and this handover own the facts.
Do not mark the rendering children IMPLEMENTED or their acceptance passed.

Do not mark SPR-T2 or SPR-T2-COPY complete before the third full selection
passes and the two open checks have a result.
