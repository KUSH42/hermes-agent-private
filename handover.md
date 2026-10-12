# Transcript panel integration handover

Write a repair spec before changing production code. Live message panels and
archive replay do not share complete body ownership. The link to upstream gap
recovery remains unverified. Live terminal acceptance also remains unverified.

## User requirements

The repair must preserve the supported Textual interface.

- Keep reasoning inside a collapsible panel.
- Omit internal `prose` labels from the transcript.
- Show transcript load buttons only when output remains unloaded.
- Place **Load later output** below all messages.
- Preserve output when the user scrolls.
- Integrate tool and message panels through live output, unloading, and replay.

## Confirmed findings

The following locations describe the current ownership split. Line numbers
refer to the checkout examined on 2026-10-13 and can change.

| Location | Current behavior | Repair question |
| --- | --- | --- |
| `hermes_cli/tui/services/transcript.py:1283`, `track_message` | Registers one message widget for the current turn. | How does each message section retain its owning panel? |
| `hermes_cli/tui/services/transcript.py:1290`, `bind_turn_entry` | Marks the message as a shell and records an entry identity without registering a body host. | How must replay restore message content inside the shell? |
| `hermes_cli/tui/services/transcript.py:1305`, `bind_widget` | Registers a body host when the widget exposes a supported body container. | How must tool and message ownership use compatible attachment rules? |
| `hermes_cli/tui/transcript/window.py:487` | Mounts replay into a registered host; otherwise mounts a separate entry in OutputPanel. | How must cold replay reconstruct the original grouping and order? |

These paths permit message content to render separately from its live panel.
The screenshots show empty message borders and detached reasoning. The
ownership split is a likely cause; a full mixed-turn reproduction must confirm
which paths produce each symptom.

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

## Required spec scope

Use `~/.hermes/spec-template.md` and store the repair spec under `~/.hermes/`.
Start at DRAFT. This handover does not authorize implementation or approve a
spec. Do not start a review loop unless the user requests one.

Define one owner for each message shell, reasoning region, tool panel, and
replayed body. Specify how archive identities map to those owners after a
shell disappears. Define the chronological order of interleaved prose,
reasoning, and tool calls. Define collapse-state behavior across unloading,
reload, session resume, and an active stream.

Specify attachment, detachment, and retry rules when reconciliation yields.
Preserve bounded archive residency and logical scroll anchors. Define behavior
for partial body pages and storage failures. Avoid retaining entire turns to
hide an ownership problem.

Use the existing contracts: `docs/reference_output_panel_mount_order.md` owns
mount order; `docs/streaming-concept.md` owns streaming; `docs/output-history-c.md`
describes archive navigation. Before specifying tool behavior, read
`docs/concept.md` and `docs/renderers-concept.md`. Cite the exact clauses used.
Report contract drift. New clauses in `docs/concept.md` require user approval.

## Proposed acceptance checks

The spec must give exact fixes and assertions for these proposed tests. Names
below are acceptance targets, not tests already written.

| Proposed test | Required assertion |
| --- | --- |
| `test_mixed_turn_keeps_bodies_in_owning_panels` | Prose, reasoning, and tool output remain in their owning panels and chronological order. |
| `test_cold_replay_restores_panel_grouping` | Unload and reload preserve grouping without duplicate or empty message shells. |
| `test_reasoning_collapse_survives_history_reload` | Collapse behavior matches the state policy defined by the spec. |
| `test_scroll_preserves_visible_mixed_turn` | Wheel and keyboard scrolling preserve visible content and the logical anchor. |
| `test_history_controls_match_unloaded_ranges` | Controls appear only for unloaded ranges; later output follows all messages. |
| `test_reconciliation_rechecks_detached_host` | A host removed during reconciliation cannot lose or duplicate its body. |
| `test_resume_restores_mixed_turn_order` | Resume restores panel ownership and output order from committed history. |

Run supported HermesApp acceptance with mixed output at 80×24 and 160×48.
Include streaming, tool completion, scrolling, unload/reload, and session
resume. Check the rendered tree and terminal appearance. Use targeted Textual
test files through `scripts/run_tests.sh`; do not run the entire TUI directory.

## Open items (2026-10-13)

The repair spec is
`/home/xush/.hermes/2026-10-13-transcript-panel-integration-repair-spec.md`
(status `DRAFT`). The IDs below are the IDs in that spec.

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

Reproduce one mixed turn and trace its archive identities through capture,
attachment, unloading, and replay. Then write the spec's exact ownership and
ordering rules. Resolve those rules before choosing implementation changes.
