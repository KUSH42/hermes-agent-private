# Lifecycle action evidence

Stage 2 is complete. Retry, call-ID reuse, late output, and approval preview
have observed headless traces. Production code is unchanged. Physical-terminal
appearance, actual tool execution, and successful retry dispatch remain
unverified. No lifecycle policy or implementation is approved.

## Evidence scope

The [probe](assets/2026-10-08-tool-rendering-stage-2/probe.py) imports the
stage-1 harness. It reuses the isolated `HERMES_HOME`, callback CLI, recording
metadata, worker-thread callbacks, and `HermesApp.run_test` helpers.

| Item | Recorded value |
| --- | --- |
| Source | `341798397b9f9b1a11fb2d0d7628be675f427f5a` |
| Branch | `feat/textual-migration` |
| Initial dirty paths | None |
| Size | 100 × 40 terminal cells |
| Configuration | Layout v1; reduced motion; component defaults; no named skin |
| Runtime boundary | Recording `model_tools.handle_function_call` and synthetic agent `run_conversation` stubs |
| Dispatch result | Zero requests in all four traces |
| Replaced capture | Local edit snapshot capture returns `None` |
| Streaming boundary | Record registered terminal callbacks; retain the old callback for the stale-event replay |
| Approval boundary | Real `HermesCLI._write_approval_callback`, real overlay watcher, real preview handler, and real `o` key |

The [traces](assets/2026-10-08-tool-rendering-stage-2/traces.json) record
view state, history, retained lines, panel binding, renderer eligibility,
transition requests, UI starts, retry routing, and runtime requests.
The stubbed terminal callback registry does not execute a terminal command.
The approval callback computes a diff for a nonexistent synthetic path.
An `allow` answer in the probe does not write a file.

## Observed lifecycle actions

The rows below describe observed behavior. Source-only conclusions follow
separately.

| Action | Observed result |
| --- | --- |
| Error completion | STARTED → STREAMING → COMPLETING → ERROR; live lookup becomes `None`; history contains the mounted error view |
| Focused block `r` | Calls session `initiate_retry`; no per-tool service request or runtime request |
| Direct block `action_retry()` | Repeats the session fallback; no state change or runtime request |
| Service retry diagnostic | `retry_tool_call(id)` receives the archived ID; returns without a new UI start or runtime request |
| Late output after ERROR | Retained original lines and error payload remain unchanged |
| Start with a reused live ID | Prior view enters REMOVED; new distinct view enters STARTED; prior panel remains mounted |
| Old registered callback after reuse | New view enters STREAMING and receives `late from original attempt`; prior evidence remains unchanged |
| Old completion after reuse | New view enters COMPLETING → DONE and leaves the live index |
| New output after stale completion | Output is dropped; both archived views remain unchanged |

The error panel has `panel_summary_error=True`, but `panel_bound_id=None`.
`action_retry` therefore takes its session fallback. The real session handler
rejects retry while `app.agent_running=True` (`services/commands.py:2044–2046`).
This trace does not establish idle-session replay behavior.

The service diagnostic is a separate call through the real service API.
It is not evidence that the block action reaches that API. The service requires
a live view at `services/tools.py:1751–1758`. ERROR completion has already
archived the view at `services/tools.py:1728–1733`.

The error trace retains `original evidence` in the streaming block. Its
`stderr_tail` and `payload` contain the serialized error envelope. The probe
records retention; it does not approve that envelope as user-facing evidence.

## Observed approval preview

Both approval callbacks open a visible `InterruptKind.APPROVAL` overlay.
Both live views have `awaiting_user_input=True` before preview actions.

| Start path | Renderer in view panel | Preview flag | Preview handler | `o` key |
| --- | --- | --- | --- | --- |
| Direct write start | `FileRenderer` | False | No preview modal; approval remains pending | Resolves `once`; callback returns `allow`; awaiting clears |
| Generated write adopted at start | No panel reference | False | No preview modal; approval remains pending | Same `once` resolution and `allow` answer |

The generated replay opens generation, feeds synthetic arguments, and waits
for mounting before start. The generated view still has no panel reference.
That result does not mean the write block itself is absent from the DOM.

The [direct overlay capture](assets/2026-10-08-tool-rendering-stage-2/approval-direct.svg)
and [generated overlay capture](assets/2026-10-08-tool-rendering-stage-2/approval-generated.svg)
show the pending overlays before either preview action. These captures establish
headless text and geometry, not physical-terminal appearance.

`InterruptOverlay.action_open_proposed` checks the preview flag at
`overlays/interrupt.py:1157`. The direct view mounts `FileRenderer`, but the flag
remains false. Renderer swapping sets the flag at
`tool_panel/_completion.py:332`; the trace never reaches that assignment before
approval.

The `o` binding names `open_proposed` at `overlays/interrupt.py:238`.
The choice accelerator handler also matches the first letter of `once` at
`overlays/interrupt.py:930–934`. The observed key chooses `once` rather than
opening a preview. The trace does not establish preview-modal acceptance.

## Source-only limits and policy choices

The retry service's surviving branch calls `start_tool_call`, then assigns
`retry_of` and increments `retry_count` (`services/tools.py:1775–1785`).
The source contains no runtime dispatch in that branch. Fixing archived lookup
alone cannot establish actual re-execution. That branch is not exercised here.

History retains at most ten views per ID (`services/tools.py:1732–1735`).
The probe observes one error view and two reused-ID views; it does not test
the ten-view limit. The concept calls history append-only and describes
preemption as CANCEL; current preemption is REMOVED. These are existing
contract differences, not approved policy changes.

Current output and completion callbacks identify the call by ID alone.
The stale-event replay demonstrates that ID lookup cannot distinguish attempts
after reuse. Stage 4 must choose attempt identity or a restriction on reuse.
Retention limits, retry scrollback, terminal-state meaning, and key precedence
also require explicit policy choices. The concept and restricted remediation
surface remain unchanged. The instruction conflicts recorded in the assessment
do not block evidence gathering.

## Owners and proposed assertions

These candidates belong in stage 4 specs. They are not new tests or approved
contracts.

| Smallest candidate | Owner | Candidate assertion |
| --- | --- | --- |
| Bind each mounted panel to its view | `services/tools.py` start/adoption paths | `test_error_retry_targets_its_tool_instead_of_the_turn`: real callbacks and `r` reach the per-tool handler with the failed ID |
| Resolve archived error attempts and dispatch actual retry | `services/tools.py:retry_tool_call`; runtime integration | `test_failed_tool_retry_dispatches_once_and_preserves_evidence`: one recording dispatch uses original tool/args; prior evidence stays inspectable; new attempt links to prior and increments retry count |
| Reject stale events after ID reuse | CLI callback identity and service lookup | `test_old_attempt_cannot_write_or_finish_its_replacement`: old output and completion leave the replacement live and unchanged |
| Initialize preview eligibility before approval | Start/adoption paths; panel renderer owner | `test_pending_write_preview_is_available_before_execution`: real approval callback opens the overlay; preview handler opens proposed content without resolving approval |
| Restore generated panel association | Generation/start adoption in `services/tools.py` | `test_generated_write_retains_panel_for_approval_inspection`: adopted view references the mounted panel and has correct preview eligibility |
| Resolve preview key/choice collision | `overlays/interrupt.py` binding and accelerator handler | `test_preview_key_does_not_authorize_a_write`: agreed preview key opens the modal; callback remains pending until a separate approval choice |

The agreed attempt identity, retention policy, and preview key must be named
before implementation. No broad lifecycle rewrite follows from these traces.

## Verification and skips

Run the four replays from the repository root:

```bash
PYTHONPATH=. TZ=UTC LANG=C.UTF-8 venv/bin/python docs/reports/assets/2026-10-08-tool-rendering-stage-2/probe.py
```

The final replay completes and writes four traces and two SVG captures.
Trace checks confirm ERROR archival, two session retry requests, the separate
service diagnostic, stale-event contamination, opened approval overlays,
unavailable preview, `allow` resolution from `o`, and zero runtime requests.

The existing terminal-state check passes:

```bash
scripts/run_tests.sh tests/tui/test_tool_call_lifecycle_regression.py::TestLiveOutputLifecycle::test_append_tool_output_terminal_state_noops -q
```

Result: `1 passed in 0.99s`. This check tests a terminal view directly; it does
not cover reused-ID events or the mounted retry action.

The first discovery replay used an exit-code-only error fixture. The CLI routed
that result to DONE because its error gate reads `error` or `success=False`.
The corrected fixture includes both fields. A later trace-check assertion
expected per-tool retry requests; recording showed the panel's missing binding
and session fallback instead. The corrected check asserts the observed route.
No production fix or test weakening occurred.

Full-suite baseline and verification runs are skipped because production code
and tests are unchanged. The whole TUI suite is prohibited. The changed-test
single run is skipped because no test changes. Physical-terminal checks,
real producer execution, idle-session retry, the ten-view retention limit,
and successful preview-modal display are unverified. No npm check is used.

Skill updates are skipped because the checked Codex skill tree has no qualifying
user-authored domain skill; project `.codex` is a file. The implementation-only
TUI skill rule does not apply to report assets. Memory updates are skipped:
this note and the plan record the findings and handoff in git. No additional
external constraint or user correction requires durable memory.

## Next stage

Stage 3 classifies the assessment's 20 failures. Read the linked failure log
and diagnose representative failures with targeted single-test commands.
Do not implement fixes or weaken tests. Physical acceptance remains open.
