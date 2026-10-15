# Tool mount order implementation

ORD-2, ORD-3, ORD-5, and ORD-6 implement admission order within message shells.
Final verification passes: 608 cases, zero failures or skips, one existing
RuntimeWarning. The synthetic-provider terminal ordering gate also passes.

## Behavior and owners

Ingress seals assistant prose at `MOUNTING_KINDS` boundaries. Nested starts
leave the parent prose source open. Charged generation records preserve the
anchor and admission ordinal selected by GPR for both capture and projection.
SLI cancellation removes only the matching unstarted record.

`transcript/store.py::display_order_key` owns display comparisons.
`TranscriptStore.mount_order_key` resolves durable anchors in the read worker.
OutputPanel paging retains integer entry sequences. Live ToolPanel and
SubAgentPanel shells cache their mounting key. Reconciliation moves archive
views around those shells. The stream preview moves between admission gaps.

`PREVIEW_CONSUMED_RANGES` records raw UTF-8 consumption. Selection ranges
continue to own copy behavior. Rendered segment coverage and ready receipts
release held preview lines. Replacement projections retain interval unions.
Numbered-code buffering retains its earliest raw boundary until projection.

The fresh-write acceptance case also requires explicit panel association before
mount. The mounted block back-reference does not exist at that point.

The implementation assumes the archive writer assigns entry sequences in
reservation submission order. The real-store admission and reload tests
exercise that assumption. The archive writer uses one FIFO worker.

These changes implement [placement stability](../concept.md#ux-guarantees-the-contract-these-intents-create)
and the ordering contract in [the mount-order reference](../reference_output_panel_mount_order.md).

## Verification

The baseline runs through `scripts/run_tests.sh`:

- Eleven targeted files: 555 passed, one existing RuntimeWarning.
- Store tests: 6 passed.
- First verification: 606 passed, one intermittent failure, the same warning.

The failed test is
`TestTurnShellOwnership::test_mixed_turn_keeps_bodies_in_owning_panels[size0]`.
Both isolated retries pass. Its unchanged `track_message` loop walks
`_entry_turn` while capture workers reserve entries. A synchronized regression
fails with `RuntimeError: dictionary changed size during iteration`. Holding
`TranscriptService._lock` during that loop fixes the regression. The regression
and original mounted test pass together. The user authorizes another targeted
verification run on October 15, 2026. That run passes all 608 cases, with the
same pre-existing unawaited discard-worker RuntimeWarning. No tests are skipped.
Ruff checks (`F821,F841,F811`) retain the five baseline diagnostics in the
eight changed source modules. The new test file passes those rules and F401.
`git diff --check` passes.

`tests/tui/test_tool_mount_order.py` contains the 29 ORD test definitions,
the SLI integration gate, and five additional defensive regression definitions.
Parameters cover both live panel types, fallback decisions, invalid durable
anchors, and generation-record cleanup.

The targeted set includes that file and these existing files:

- `test_stream_ingress.py`, `test_transcript_window.py`, and
  `test_transcript_live.py`.
- `test_transcript_capture.py`, `test_transcript_panel_integration.py`, and
  `test_transcript_store.py`.
- `test_mount_order.py`, `test_tool_call_state_machine.py`, and
  `test_tool_call_lifecycle_regression.py`.
- `test_invariants.py`, `test_tool_generation_pairing.py`, and
  `test_tool_blocked_slot_identity.py`.

All paths above are under `tests/tui/`. The whole TUI suite is prohibited by
`AGENTS.md`; the repository-wide suite is not run for this TUI change.

## Terminal acceptance

The real Textual CLI runs in tmux against a synthetic local provider. The
provider streams two paragraphs followed by 22,871 bytes of `write_file`
arguments. Captures run every 100 ms.

The successful run uses `tmux-256color`, 160 columns, and 48 rows on Linux
6.8.0-146-generic, x86_64, glibc 2.39. Of 85 captures, 73 occur during argument
streaming. Four precede the visible tool header. All 69 captures with the header
show both paragraphs above it. No ordering violation occurs.

Evidence is under
`~/.hermes/tui-e2e-harness/evidence/ord-3/20261015T054718Z/`. `captures.json`
records sampling, `result.json` records counts, and `.term` files contain pane
captures. The runner is `~/.hermes/tui-e2e-harness/ord_acceptance.py`.
An earlier run sends input before startup completes and captures no argument
stream; that run does not count as acceptance.

The write reaches the approval prompt. File execution and a real model request
are unverified. ORD's terminal gate checks placement during argument generation.

## Existing gaps left outside ORD

The AGENTS.md concept table names `docs/project_output_pane_spec.md`, which
points to the newer mount-order reference. ORD does not change that table.

Existing exception handlers still use `pass` in `services/tools.py` and
`widgets/message_panel.py`. ORD adds no silent exception handler. Handler
start lines after this change are:

- `services/tools.py`: 260, 287, 630, 653, 1079, 1087, 1094, 1178, 1188,
  1239, 1249, 1521, 1986, 2142, and 2407.
- `widgets/message_panel.py`: 478, 488, 505, 510, 512, 524, 532, 812, 887,
  and 899.

The TUI skill mirror is copy-replaced from its source as AGENTS.md requires.
The sync includes source-only notes from preceding TUI work.

Skill and project-memory maintenance runs again before commit. The existing
workstream memory and all required indexes are synchronized. No new feedback,
user, or reference memory is needed. The work produces no Codex-domain skill
appendix; the project requires the separate TUI skill source sync above.

No dependency changes occur. No subagents run. No branch is pushed.
