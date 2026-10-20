# Session rendering implementation handover

The rendering implementation is partial. Five new owner checks fail, and
terminal acceptance is incomplete. The user requests this handover before
those failures are repaired. No implementation commit or push occurs.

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
The user requests handover after the first final serial owner pass ends.
All test and PTY processes from this task have exited.

## Retained implementation

The following changes are uncommitted and require repair and verification.

| File | Retained change |
| --- | --- |
| `hermes_cli/tui/transcript/regions.py` — new | Controller-owned `ReasoningRegions`: selected root lookup, passive runs, staged publication, shared collapse, local-choice charges, and retirement |
| `hermes_cli/tui/transcript/replay.py` | `HistoryControls`, `ReasoningRegion`, shared header geometry, region copy binding, and fallback notice state across entries |
| `hermes_cli/tui/transcript/window.py` | Region integration, retained-choice pruning, pin checks, cleanup, and region widget reservation support |
| `hermes_cli/tui/transcript/store.py` | `Page.token` and `reasoning_target` adapter |
| `hermes_cli/tui/transcript/snapshot.py` | Immutable `ReasoningSourceTarget`, exclusive snapshot target, bounded resolution, and one complete source record |
| `hermes_cli/tui/transcript/copy.py` | Complete reasoning copy/export binding and repeated-cancellation protection for pending workers |
| `hermes_cli/tui/services/transcript.py` | Same-session reasoning-collapse admission, current-capture metadata path, and generation-guarded rollback |
| `hermes_state.py` | Selected-reference source resolution in one read transaction; sealed reasoning override exception |
| `hermes_cli/tui/hermes.tcss` | Shared reasoning gutter styling |
| `tests/tui/test_session_rendering.py` — new | 37 passing cases in the final pass |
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

The final serial selection contains 537 tests: **532 passed, five failed,
zero errors, zero skips**. Its source hashes match before and after the run.
No runtime edit follows that run. Evidence lives under
`specs/session-presentation-verification/rendering/final/`:
`command.json`, per-file logs, and JUnit XML files `0.xml` through `9.xml`.
The runner is [run.py](session-presentation-verification/rendering/run.py).

Both runs use `scripts/run_tests.sh`, serial files, `-n 0`, and the unchanged
30-second timeout. The wrappers verify effective CPUQuota=200%, MemoryMax=6G,
MemorySwapMax=0, Nice=15, and idle I/O before tests start. The final cgroup
reports zero memory-limit and out-of-memory events. These limits do not
establish desktop responsiveness. The repository-wide suite is omitted
under the targeted TUI test rule.

| Final XML | Owner file | Result |
| --- | --- | --- |
| `0.xml` | New session rendering tests | 37 passed |
| `1.xml` | Transcript replay | 9 passed |
| `2.xml` | Transcript capture | 18 passed |
| `3.xml` | Transcript window | 65 passed |
| `4.xml` | Transcript copy | 31 passed |
| `5.xml` | Archive code controls | 31 passed |
| `6.xml` | Transcript store | 6 passed |
| `7.xml` | Transcript sessions | 11 passed |
| `8.xml` | Panel integration | 78 passed, three failed |
| `9.xml` | Invariants | 246 passed, two failed |

Focused checks before the final pass establish exact producer bytes from
root-only and descendant-only references, source cutoffs, inherited copy,
capacity-refused streaming export, repeated cancellation, collapse rollback,
unsealed local choices, action coordinates, fallback recovery, and fixed-tool
ordering. The final failures prevent acceptance despite those passes.

## Open failures and inferred causes

These findings belong to SPR-T2. They remain unfixed at handover.

| Failing test | Evidence and next investigation |
| --- | --- |
| `TestYieldAndUnload::test_reconciliation_rechecks_detached_host` in panel integration | A shell detaches during the later non-reasoning `read_body` call. Reasoning regions publish earlier in the pass and remain under the detached shell. Recheck region attachment after later yielding work and renew ownership through the existing controller. Preserve cancellation-safe cleanup and charges. |
| `test_regression_scroll_into_unloaded_range_fills_the_page` in panel integration | Zero visible entries. The traceback points to `ReasoningRegions.forget`, currently line 358: `region.owned.remove(charge)` raises `ValueError`. |
| `test_regression_forward_page_near_end_keeps_a_full_page` in panel integration | Incorrect live-edge state; the same `forget` traceback occurs. |
| `TestILEX1::test_il_ex_1_no_silent_swallow` in invariants | `regions.py`, currently line 326: `except StaleArchiveRead` lacks the logging or exemption recognized by the invariant. |
| `test_ilex_2_no_untagged_swallows` in invariants | The same `StaleArchiveRead` handler fails the second exception gate. |

The likely `forget` cause is value equality. `Reservation` is a dataclass;
different sibling body reservations can compare equal. `list.remove` can
remove another reservation, then fail when that sibling retires. Confirm
with a focused regression and remove reservations by identity. This cause
is inferred from the traceback and implementation; no correction is applied.
Do not replace the failure with an empty catch.

Fix the shared retirement failure before assessing the navigation failures.
Use each exact failing node as a focused test. Do not start a third full
selection while new failures remain; follow WR-009 for another full run.
Changes to `regions.py`, window ownership, or exception behavior invalidate
the affected final evidence and both passing PTY cases.

Additional checks remain open. Bind identical root IDs from different source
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

`terminal-attempt-6/80x24-default/` and
`terminal-attempt-6/80x24-mono/` have passing `result.json` files. Both check
native Enter activation for collapse, complete reasoning copy, expansion,
and code copy. They also check backward/forward paging, root reveal, a real
fixed live tool between runs, inherited source cutoff, and SIGWINCH resize.
SVG captures and raw PTY bytes remain local. Every recorded compositor
frame checks duplicate entry identities. This is not a paint-latency gate.

The 160×48 default case fails on cold root reveal with
`RevealResult(status='unavailable', reason='read_failure')`.
The diagnostic records 135,785 ledger payload bytes, 45 metadata entries,
51 widgets, `failed=True`, and `capacity=False`. Evidence:
`terminal-reveal-diagnostic/160x48-default/failure.txt`.
The retirement failure above may explain this result; causation remains
unverified. The 160×48 mono case does not run after the matrix stops.

Earlier harness attempts remain local for diagnosis. Attempt 1 uses an
unsupported `App.bind(priority=...)` argument. Attempt 2 collides with the
application's F6 binding. Later harness control uses an atomic command file;
Enter still reaches the real terminal. Attempts 3 and 4 add an arbitrary
eight/32-step traversal gate. The final procedure tests a page operation in
each direction and explicit root reveal; the approved spec defines no fixed
number of operations to traverse the complete archive. Attempt 5 creates the
live-tool fixture while browsing cold code. Attempt 6 explicitly returns to
the live edge before creating that fixture.

The current probe source includes improved reveal diagnostics and an optional
single-case filter. It has no four-case passing matrix. Runtime repairs must
renew all four settings. Geometry, startup readiness, earlier timer/paint
gates, real providers, and production readiness remain unverified.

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
Whitespace checks pass before handover edits. The final handover verification
records document links, skill links, and staged whitespace separately.
Existing silent catches remain in `hermes_state.py` rollback cleanup and
unrelated window cancellation paths. They are not repaired by this task.

The TUI skill and its output-history reference record the reusable facts and
the incomplete state. Project, feedback, user, and reference memory writes
are skipped: source, specs, evidence, and this handover own the facts.
Do not mark the rendering children IMPLEMENTED or their acceptance passed.

Handover checks pass: 135 relative file links, `agents-links check`, and
`git diff --check`. No runtime check repeats after the user requests handover.
