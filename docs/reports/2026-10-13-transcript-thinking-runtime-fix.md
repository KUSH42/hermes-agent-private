# Transcript visibility and thinking motion verification

The runtime fix preserves live archive visibility and separates thinking label
motion from braille computation. Live terminal acceptance remains unverified.
The running terminal must restart before checking the changed code.

## Changes

Only user-origin scrolls trigger automatic archive pagination. Reconciliation
releases nested archive views before unloading their live shell. Detached
views reload even when their revision is unchanged. Body hosts are checked
again after frame admission yields. Textual `is_mounted` can remain true after
removal; `is_attached` checks the current widget tree.

Thinking braille and label effects use separate decoration subscriptions.
The state callback replaces a suspended braille engine with the existing
`_DEFAULT_ENGINE` through `_replace_timer`. Frame budgets stay unchanged.
Animation-worker adapters remain disabled.

Contract owners are `docs/reference_output_panel_mount_order.md`,
`docs/output-history-c.md`, and `docs/streaming-concept.md`. Motion background
is in the DRAFT `docs/motion-concept.md`. No concept clauses change.

## Verification

The initial owner baseline has 72 passes and six failures. The archive and
thinking-v2 baseline adds 68 passes. Final verification has 145 passes, six
failures, and no skipped tests. All five new regression tests pass.

```bash
scripts/run_tests.sh tests/tui/test_frame_scheduler.py tests/tui/test_output_panel.py tests/tui/test_thinking_widget_anim.py tests/tui/test_thinking_widget_activate.py tests/tui/test_output_panel_mount_invariant.py tests/tui/test_transcript_window.py tests/tui/test_transcript_capture.py tests/tui/test_thinking_widget_v2.py
```

The six unchanged failures are:

- `test_output_panel.py::test_queue_sentinel_flushes_live_line`: the buffered
  value remains `partial`.
- `test_output_panel.py::test_queue_backpressure_does_not_crash`: required
  stream admission raises `StreamDeliveryError: capacity`.
- Four `test_thinking_widget_anim.py::TestTWD_FpsScaling` tests: constructor-free
  fixtures lack `_timer`.

The complete-turn test first failed during a mount, passed a rerun, then
failed while a detached view remained indexed. The final fix checks attachment
state and reloads stale views. The deterministic detached-view test and the
complete-turn test pass individually and in final verification.

Ruff F checks have 19 findings before and after the change, with no new
findings. Compilation and `git diff --check` pass. Ruff is available through
the system command; the project environment lacks the Ruff module.

## Limits and skipped checks

The whole repository suite is not run. Project rules require targeted
Textual test files and prohibit the entire TUI suite. No new dependency is
added. Live terminal behavior and live CPU or input latency are not measured.

An exploratory braille baseline has 73 passes and three existing renderer-stub
failures. Those files are unchanged and are not part of final verification.
Existing exception catches with explanatory swallow comments remain unchanged.
No empty exception handler is added.
