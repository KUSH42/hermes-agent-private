# SLI verification record

Date: 2026-10-15. Spec: `~/.hermes/spec_tool_blocked_slot_identity.md`.

Source commits: baseline at `e8758f757a0`; implementation `d96cd9ea5e3` (SLI-3),
`aa33242c958` (SLI-2), `f1357b27e2d` (SLI-1 and callback registration).

## Runs

| Log | Command scope | Result |
|---|---|---|
| `baseline.log` | `tests/agent/` plus 21 targeted files (list in the log) | 35 failed, 4567 passed |
| `pre_fix_new_tests.log` | both new test files against the old production code | 40 failed (all parameter cases) |
| `single_regression.log` | `TestBlockedSlotCLI::test_gpr_3_blocked_same_name_call_does_not_consume_allowed_slot` | 2 passed (both executor paths) |
| `after.log` | baseline scope plus `test_tool_blocked_slot_identity.py` | 36 failed, 4606 passed |

New failure in `after.log`: `test_tool_call_state_machine.py::TestCliAdapters::test_cli_tool_start_forwards_only`.
Cause: its `MagicMock(spec=HermesCLI)` self returned a mock from the extracted
`_pop_pending_generation_slot`. Fix: bind the real helper (in `aa33242c958`).
The last line of `after.log` records the single-file confirmation (77 passed).
The other 35 failures equal the baseline list (`baseline_failures.txt`).
No third full run was started.

Parameter cases: 23 in `tests/agent/test_tool_blocked_callback.py` (8 named
tests); 17 in `tests/tui/test_tool_blocked_slot_identity.py` (15 named tests).
Skips: none. xfail: none.

Old-code checks: reverting only `stream_ingress.py` fails 7 of 8 ingress tests
(after the archive test was strengthened); reverting only `services/tools.py`
fails 7 of 8. The runtime-cancel test passes on old code by design: it guards
existing rules.

Static checks: `ruff --select=F841,F821,F811 hermes_cli/tui/` count 37, equal to
the baseline. `test_invariants.py` passes inside `after.log`. `vulture
--min-confidence 80` on the changed TUI modules reports only pre-existing
unused imports.

## Pending gates

- ORD integration passes in `tests/tui/test_tool_mount_order.py`:
  `test_sli_3_ord_survivor_retains_own_anchor_after_block_and_reload`. The survivor
  keeps its own anchor through cancellation and cold reload. ORD evidence:
  `../ord-verification/SUMMARY.md`.
- No live-terminal (tmux) check ran. Pilot evidence proves widget identity and
  archive state only.

## Delivery-failure continuation check

The reported missing-result risk does not reproduce. The outer exception
handler in `agent/conversation_loop.py` fills unanswered calls before the
interrupt ends the turn. Completed results remain unchanged. The CLI keeps
the returned history for the next request. No production change is required.

The added test
`test_sli_delivery_failure_repairs_history_before_next_request` covers both
executors, plugin and guardrail blocks, and first/middle/last blocked positions.
All 12 cases pass. Each case drives the real conversation loop, checks the
history passed to persistence, and submits a second request to a strict mock
provider. The provider requires exactly one contiguous result for each call.
Live-provider acceptance and live-terminal display remain unverified.

| Log | Scope | Result |
|---|---|---|
| `delivery-failure-baseline.log` | `tests/agent/` | 6 failed, 3418 passed |
| `delivery-failure-loop-baseline.log` | `tests/run_agent/` | 2 failed, 1400 passed, 3 skipped |
| `delivery-failure-single-fixed.log` | new test, all parameters | 12 passed |
| `delivery-failure-without-repair.log` | plugin/middle/sequential, repair disabled in memory | 1 expected failure: calls 1 and 2 lack results |
| `delivery-failure-after.log` | `tests/agent/` | 6 failed, 3430 passed; same failures as baseline |
| `delivery-failure-loop-after.log` | `tests/run_agent/` | 2 failed, 1400 passed, 3 skipped; same failures and skips as baseline |

The first individual run had 4 assertion failures because request preparation
removes internal `tool_name` metadata. The test now compares the provider's
`role`, `name`, `content`, and `tool_call_id` fields. Production code is unchanged.
The agent baseline's six failures come from missing provider configuration.
The conversation baseline's two failures are auxiliary-provider priority tests
with providers marked unhealthy. The three skipped tests are pre-existing.
Failure identities match both baselines exactly. No new failure remains.
Ruff (`F821,F841,F811`) and `git diff --check` pass. The full repository suite is not run:
project instructions prohibit the full TUI suite. Both relevant non-TUI test
directories run before and after the test change. No TUI code changes.

Housekeeping: the handover, spec verification note, workstream memory, and
memory indexes are updated. Skill changes are skipped: no TUI implementation
changes and no applicable user-authored Codex skill was found. New feedback
memory is skipped: the check produces no new reusable correction.

Follow-up test and memory-index commit: `ad814b8e3a8` on
`feat/textual-migration`; local, not pushed.
