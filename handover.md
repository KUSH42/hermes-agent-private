# Transcript panel integration handover

Last updated: 2026-10-13.

The repair spec exists and has status `DRAFT`:
`/home/xush/.hermes/2026-10-13-transcript-panel-integration-repair-spec.md`.
The spec owns the rules, fixes, and tests. This file records the state and the
open items. No production code, test, or concept doc changed for this repair.
No review loop ran. Implementation is not authorized.

## User requirements

The repair must preserve the supported Textual interface.

- Keep reasoning inside a collapsible panel.
- Omit internal `prose` labels from the transcript.
- Show transcript load buttons only when output remains unloaded.
- Place **Load later output** below all messages.
- Preserve output when the user scrolls.
- Integrate tool and message panels through live output, unloading, and replay.

## Reproduced findings (2026-10-13, commit `ce152470c08`)

One mixed turn ran through the `HermesApp` producer entry points under
`run_test` at 80×24 and 160×48. Both sizes gave the same tree. The spec section
"Evidence" has the tree and the code sites.

- Assistant prose, reasoning, and tool views mount as children of
  `OutputPanel`. The turn's `MessagePanel` stays empty, and its header never
  shows.
- The tool body renders twice: one archive view and one live `ToolPanel`.
  Likely cause (inference): `bind_widget` runs before `ToolPanel.compose`
  creates the body pane.
- `MessagePanel._history_entries` holds only the first entry of the turn.
- A blank line in assistant text makes `ArchiveParser.commit_paragraph` reserve
  a prose entry with no segment. The window mounts it with height 0.
- `tests/tui/test_transcript_rollout.py` drives `TranscriptService` directly
  and mounts no message or tool panel. Existing tests therefore pass.

An archive view is the passive widget that paints one stored transcript entry
(`HistoricalEntry` in `hermes_cli/tui/transcript/replay.py`).

## Completed symptom repairs

Two commits address visibility and controls. Neither commit proves complete
panel integration.

- `decceae048f`: restricts automatic paging to user scrolls and reloads detached
  archive views. Releases nested archive views before detaching their shell.
- `031bc188350`: adds reasoning toggles, removes prose headings, checks load
  boundaries, places later controls after messages, and prevents empty spacer
  ranges from triggering pagination.

The second commit passes 34 targeted tests with no skips. The first commit's
verification report records existing failures. Read both reports before
claiming that all transcript checks pass.

## Spec state

The spec derives all ownership from three archive fields: `turn_id`,
`parent_entry_id`, and `entry_seq`. One function, `host_for`, selects every
mount parent. The spec has 9 issues and 23 named tests in
`tests/tui/test_transcript_panel_integration.py`.

| Issue | Rule |
| --- | --- |
| TPI-1 | The message shell owns every body of its turn, ordered by `entry_seq`. |
| TPI-2 | The live tool panel hosts its archive body; the body resolves at reconcile time. |
| TPI-3 | One collapsible region for each reasoning run. |
| TPI-4 | Reasoning collapse state lives in archive metadata, with a bounded local value after resume. |
| TPI-5 | Cold replay and resume restore one shell for each turn. The archive stores the header text. |
| TPI-6 | Host recheck after each yield, no unload of the active shell, visible storage failure. |
| TPI-7 | History controls: verification only. |
| TPI-8 | A blank paragraph reserves no archive entry; the window skips stored empty entries. |
| TPI-9 | Doc changes for three contract drifts. |

User decisions of 2026-10-13, recorded in the spec:

- Reasoning uses the archive view in live and cold states.
- A new reasoning region starts expanded.
- The archive stores the header text (`response_header` metadata, TPI-5).
- The spec fixes the empty prose entries (TPI-8).
- The doc changes are approved (TPI-9). They include a clause change in
  `docs/concept.md` with a bump from v3.9 to v3.10. The bump re-opens the
  tool-block convergence clock (`.claude/CLAUDE.md`, "definition of done").

These decisions do not set the status to `APPROVED`. `AGENTS.md`, "Specs",
reserves that status for a review loop that ends with zero issues.

## Open items

The IDs below are the IDs in the spec.

Paragraph spacing (O2): archive views show no blank row between paragraphs.
`HistoricalEntry` has no margin rule, and a blank line in assistant text gives
no visible row. TPI-8 removes the empty entries but does not add spacing. No
spec owns this item.

Still unverified:

- U1: live tool completion inside the integrated panel. The reproduction
  logged `complete_tool_call: no view for call-1`. The cause is unknown.
- I2: one toggle per reasoning paragraph. Inferred from code; not reproduced.
- U2: the link between this defect and upstream gap recovery. Not examined.
- U3: live terminal appearance. No PTY check ran.
- Interrupted turns: a turn that ends without `finalize_response_metrics`
  stores no header (TPI-5). Whether an interrupted turn calls it is unchecked.
- The spec sections added on 2026-10-13 (TPI-5 header storage, TPI-8, TPI-9)
  have had no review pass.

## Next action

1. Run a spec review loop when the user asks for one. Each pass uses a fresh
   reviewer.
2. After the spec is `APPROVED` and the user asks for implementation, follow
   the spec section "Implementation order". Step 1 resolves U1 before any code
   change.
3. Use targeted Textual test files through `scripts/run_tests.sh`. Do not run
   the entire TUI directory.
