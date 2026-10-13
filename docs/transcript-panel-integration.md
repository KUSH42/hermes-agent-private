# Transcript panel integration verification

The approved repair is complete on `feat/textual-migration` on 2026-10-13.
The original repair verification has 454 passes and one HTML-copy skip.
The [open-item follow-up](reports/2026-10-13-transcript-panel-open-items.md)
adds paragraph spacing, shared recovery wording, and archive/legacy copy tests.
Final follow-up verification has 564 passes, 32 opt-in benchmark skips, and
zero failures. The follow-up report records the user correction that closes U2.

## Result and ownership

`TranscriptWindowController.host_for` places archive bodies in their turn,
reasoning region, or composed live tool body. Cold turns use `HistoricalTurn`.
Reasoning collapse uses stored overrides or bounded local state for prior
captures. Blank paragraphs reserve no entries. Final headers retain bounded
title text, UTC creation time, and response metrics.

A live mount can appear while archive projection waits. Its order key can be
absent from the current descriptor page. Insertion alone leaves earlier bodies
below the live mount. `_entry_order` owns the key lookup; `_order_children`
restores `entry_seq` order at the end of each pass, including unchanged views.
The deterministic regression fails before this repair with `[6, 2, 5, 7]`.

The approved contracts are TPI-1 through TPI-9 in the local
[repair spec](../../2026-10-13-transcript-panel-integration-repair-spec.md).
The [mount order](reference_output_panel_mount_order.md),
[streaming contract](streaming-concept.md), and
[tool block concept](concept.md) contain the approved documentation corrections.
`docs/concept.md` v3.10 restarts the tool-block convergence clock.

## Test evidence

The retained implementation baseline has 450 passed, 3 failed, and 1 skipped.
This continuation fixes all three failures, including the pre-existing
exception-comment invariant. Five targeted cases pass in 3.86 seconds.
The integration file contains 34 named tests and 40 collected cases.

Run the combined check with the canonical wrapper:

```bash
scripts/run_tests.sh \
  tests/tui/test_transcript_window.py \
  tests/tui/test_transcript_replay.py \
  tests/tui/test_transcript_live.py \
  tests/tui/test_transcript_rollout.py \
  tests/tui/test_transcript_capture.py \
  tests/tui/test_transcript_lifecycle.py \
  tests/tui/test_tool_panel.py \
  tests/tui/test_invariants.py \
  tests/tui/test_transcript_panel_integration.py -rs
```

Result: 454 passed, 1 skipped in 95.18 seconds. The skip is
`tests/tui/test_tool_panel.py:1548`: `action_copy_html had no rich content to copy`.
The full TUI directory was not run because project instructions prohibit it.
The retained baseline replaces another baseline run. No combined run was
repeated during this continuation.

`ruff check --select=F841,F821,F811 hermes_cli/tui/` reports 39 diagnostics.
The file, code, and message tuples match `HEAD`. The new integration test file
passes this selection. The existing window test file has seven unchanged F841
findings. The first lint command used an absent `venv/bin/ruff`; the corrected
command uses the installed `ruff` executable. Lint is not green.

## Terminal evidence

The supported `HermesApp` runs in tmux with `TERM=tmux-256color` on
Linux 6.8.0-146-generic, x86_64, glibc 2.39. Standard input and terminal output
remain attached to the pseudo-terminal. Both 80×24 and 160×48 pass streaming,
tool completion, automatic unload, cold reload, and session resume checks.

A longer mixed turn keeps content visible during scrolling. Synthetic SGR
wheel input passes through Textual's terminal driver. With the output pane
focused, terminal PageUp and PageDown input also moves the viewport. Each
movement retains grouping. An explicit reconciliation preserves the captured
entry and source offset and keeps every previously visible view attached.
Pagination can change the numeric scroll origin.

Artifacts remain in `/tmp/tpi-pty-verified/`: JSON tree records, SVG screenshots,
terminal captures, and four scroll records per size. Earlier failed harness
attempts are in `attempt1/`, `attempt2/`, and `attempt3/`. Those attempts redirect
terminal output, target an unloaded range, or leave keyboard focus in the
composer. Their failures are not acceptance evidence. All successful checks
use synthetic content and a fake CLI backend; no real model request runs.

U1 is verified: the real ingress path reaches tool state `DONE` with the live
view's attempt token. The original reproduction's missing-view cause remains
unknown. The follow-up report's U2 disposition records the user correction.
The follow-up gives recovery wording one owner:
`hermes_cli/tui/transcript/resources.py::HISTORY_UNAVAILABLE_TEXT`.
The original test and lint figures above remain historical repair evidence.
