# Slash confirmation verification

The approved behavior passes 50 new cases and a real-terminal focus check.
The targeted regression run retains 20 baseline failures. One new import-gate
failure is fixed and passes alone after the final run.

## Environment and commands

The base is `7b0b2fd1bd535d2a1366aaf5f592c6223deed63d` on the current branch.
Tests use Python 3.11.13, Linux, and `scripts/run_tests.sh` with four workers.
The working tree contains unrelated runtime edits, which remain uncommitted.

Baseline and final commands select `test_slash_command_overlays.py`,
`test_slash_command_dispatch.py`, `test_interrupt.py`,
`test_interrupt_overlay.py`, `test_interrupt_overlay_focus_restore.py`, and
`test_invariants.py` under `tests/tui/`. The final command adds
`tests/tui/test_slash_confirm.py`. Summaries retain the failed node IDs.

- Baseline: [358 passed, 20 failed](baseline-summary.txt), two warnings.
- New tests alone: [50 passed](focused-summary.txt), no skips.
- Final run: [407 passed, 21 failed](final-summary.txt), two warnings.
- After the queue-owner import exemption: [one invariant passed](import-fixed-summary.txt).
  This is the only new failure. No third broad run was made.
- `ruff check --select=F841,F821,F811` passes on the four changed production
  files. The same command on all `hermes_cli/tui/` reports existing errors.
- `git diff --check` and `/home/xush/.agents/bin/agents-links check` pass.
- The default full suite is excluded by the project TUI testing rules.

## Acceptance mapping

`TestSlashConfirmOverlay::test_safe_selection_and_resolution` covers
SC-1-AC1, AC2, AC4, and AC5 through five mounted parameter cases. The module
text names SLASH_CONFIRM and its countdown, which passes SC-1-AC6 inspection.
[Real-terminal results](live-result.json) pass SC-1-AC3: Esc dismisses the
prompt, composer focus returns, and typed text appears. The retained driver,
probe, state snapshots, and terminal captures reproduce this check at
120×40 with `TERM=xterm-256color` in a scratch profile.

`TestDestructiveSlashGate` covers SC-2-AC1 through AC14. Its parameter cases
cover both commands, reset aliases, title preservation, cancellation values,
opt-out and save failure, missing overlay, empty history, malformed config,
duplicate prompts, queue capacity, reentry, and running-agent queue behavior.
The new suite has 50 cases instead of the estimated 31 named tests.

## Scope and remaining limits

Existing silent catches in the changed modules remain unchanged. The baseline
includes three exception-policy failures in `services/commands.py`. Existing
classic CLI dead confirmation code and the stale unsupported-TUI config
comment remain outside scope. No new concept is written. No dependencies are
added. Memory and feedback updates are skipped: this task adds no lasting
facts absent from code, spec evidence, and history. The TUI skill changelog
records reusable key-routing and queue rules.
