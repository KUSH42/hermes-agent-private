# Order-2 implementation evidence

The user authorizes TGP, TRB, TRF, and the approved FU-2 amendment on
2026-10-15. Baseline: `973a3644f44`; branch:
`feat/order-2-tool-identity`. The source diff and this evidence travel
in the same implementation commit. Environment: Linux, Python 3.11.13,
repository virtualenv, four pytest workers, hermetic test wrapper.

Implementation and scoped acceptance pass. All new checks and both final
live fixtures pass. One pre-existing regression failure remains. The full
suite, real-provider behavior, and FU-1 limits remain unverified. The final
comparison has one comment-only correction verified by its focused test;
the tested runtime AST stays identical.

## Acceptance criteria

The approved specs own requirements. This table links their criteria to
observed results without defining another task list.

| Owner | Evidence | Result |
| --- | --- | --- |
| TGP-1 selection and compatibility | `TestCliIdentitySelection`, `acceptance.log` | Reordered same-name IDs retain slots; a missing preview cannot consume an identified slot; fallback excludes identified slots; repair, block, retry, and legacy paths pass. |
| TGP shutdown delivery and IC-D5 | `TestCliDeliveryLiveness`, lock-release check, `acceptance.log` | Generation/delta admission finishes with projection paused; stopped ingress reports required failure; retirement joins; stale delivery has no effects; dispatch releases the CLI lock. |
| TGP-2 projection | `TestSelectorExactOnly`, `acceptance.log` | Exact-only misses retain unmatched mounts and panels; exact matches adopt; retries preserve pending generations. |
| TGP-3 anchors and reload | `TestIdentityPlacement`, `acceptance.log`; `live-pairing/` | Sparse slots, reversed starts, blocked siblings, intermediate stream reset, and archive reload preserve generation ownership and boundaries. |
| TRB-1 emissions | `TestResponseCloseEmission`, `acceptance.log` | All eight scripted paths, speech-only delivery, and idempotence pass. |
| TRF-1 failure end state | `TestResponseCloseFailures`, `acceptance.log`, `shutdown-check.log` | Every emission point handles projection/stale failure; no extra provider or budget-summary request starts; turn-exit failure preserves the next turn. |
| TRB-2 CLI retirement | `TestCliResponseBookkeeping`, `acceptance.log` | All outcomes clear pending slots; late closes preserve another response; guarded old producers have no effects across multiple closes or a real turn reset. |
| TRB-2 removal barrier | `TestRemovalBarrier`, `acceptance.log`, `shutdown-check.log` | Success resumes once; done-but-unvalidated, failed, and cancelled futures block projection; abort retains the barrier; committed rebind and off-loop shutdown retire its token; failed detach retains charges; release remains single-owner. |
| TRB-3 retirement and reload | `TestResponseRetirement`, `acceptance.log`; `live-retirement/` | Delayed mount acknowledgement blocks later projection while admission continues; rejected and abandoned panels detach before replacement; output reaches the surviving generation and its archive anchor remains stable. |
| Regression comparison | `baseline.log`, `baseline-callers.log`, `final-regression.log`, `regression-fixes.log`, `final-verified.log` | 1,697 passes; one baseline failure; the new comment-only failure passes its focused correction. No new runtime failure. |

## Commands and test scope

The test wrapper owns environment isolation and worker count. Reproduce the
baseline and acceptance checks with these commands from the repository root:

```bash
scripts/run_tests.sh $(cat specs/order-2-verification/regression-files.txt) -q --tb=short
scripts/run_tests.sh tests/tui/test_tool_call_state_machine.py tests/tui/test_tool_call_lifecycle_regression.py tests/tui/test_streaming_callback_registry.py -q --tb=short
scripts/run_tests.sh $(cat specs/order-2-verification/acceptance-nodes.txt) -q --tb=short
scripts/run_tests.sh $(cat specs/order-2-verification/final-files.txt) tests/agent/test_tool_response_boundaries.py tests/tui/test_tool_generation_identity_projection.py tests/tui/test_tool_response_boundaries.py -q --tb=short
venv/bin/python specs/order-2-verification/live_check.py
```

`baseline.log`: 1,492 passes and one pre-existing failure,
`tests/tui/test_tool_blocks.py::test_T5_last_file_tool_block_cleared_on_turn_end`.
`baseline-callers.log`: 127 passes and one pre-existing warning.
`acceptance.log`: 82 passes, zero failures or skips. The later
`shutdown-check.log` adds one race case and reruns close-failure cases:
19 passes. `acceptance-nodes.txt` includes that added case for reproduction.
Do not add overlapping run totals.

The repository prohibits the full TUI suite because it times out. The
44-file regression list covers the spec-owned baseline and immediate CLI
callers. No full-suite, build, formatter, or real-provider check runs.
The first final comparison reports 1,692 passes and seven failures:
one baseline failure and six new failures. All six new failures pass their
focused checks in `regression-fixes.log`. The user authorizes the broader
comparison on 2026-10-15 after first selecting focused verification.
`final-verified.log` records 1,697 passes, two failures, zero skips, and one
pre-existing coroutine warning. The baseline failure is unchanged. The new
comment-specificity failure passes after its comment-only correction in
`comment-check.log` (1 pass). `static-checks.log` confirms the before/after
runtime ASTs are identical. No fourth scoped run follows the comment fix.
Do not describe the broad run as entirely passing.

The six fixes preserve append-only constructor callbacks, apply the existing
bound-service delegate convention, annotate intentional exception handling,
and put generation-cancellation fixtures on the required event loop.

Existing empty exception handlers remain outside this change: 14 in
`agent/agent_init.py`, 20 in `agent/chat_completion_helpers.py`, 20 in
`agent/conversation_loop.py`, 130 in `cli.py`, 50 in `hermes_cli/tui/app.py`,
15 in `hermes_cli/tui/services/tools.py`, and 33 in `run_agent.py`.
An AST count finds these unchanged handlers; no empty handler is added.

Source and document whitespace checks pass. Raw pytest diagnostic logs keep
six original trailing-whitespace lines and are excluded from that check.
The original tool output stays unchanged.

No dependency changes, deployment, or durable-data migration occur.

## Live terminal evidence

The live script starts the real `hermes` entry point with an isolated
`HERMES_HOME`, a local Anthropic Messages server, and synthetic credentials.
The test-only probe observes panel identities and attachment state; it adds
no production dispatch path. The two fixtures run at 120x40 with
`TERM=xterm-256color` on Linux. Each directory contains startup, changing
terminal frames, final capture, projection observations, and `result.json`.
Both fixtures execute synthetic `printf` commands and complete normally.
`live-check-fixed.log` records the first passing results. The later
`live-check-verified.log` checks the final bound-service cancellation API;
its results supersede the earlier live evidence.

The first live attempt exposes a same-turn reset that clears admitted ORD
mounts before execution. `StreamIngress.bind_turn` now preserves mounts
when capture/turn identity is unchanged. The sparse/reload regression
includes the real pre-execution reset. Initial development logs retain
fixture failures and this diagnostic result; final evidence supersedes them.

## Recovery and maintenance

Revert the implementation commit to restore the prior behavior. No push or
shared service change runs. Skill notes record callback, barrier, and reset
ownership. Workstream memories and the current handover reflect the final
verification and remaining work. New feedback, role/preference, and reference
memories are skipped because the task adds no distinct lasting fact outside
the tracked source, evidence, and skill notes. Placement remains active, so
archival is skipped.
