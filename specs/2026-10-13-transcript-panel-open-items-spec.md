# Transcript — Remaining panel integration items spec

**Status:** IMPLEMENTED
**Implementation:** complete
**Acceptance:** passed
**Date:** 2026-10-13
**Branch base:** `feat/textual-migration`
**Source revision:** `ddd847290d4`
**Addresses:** `handover.md:9-10`; `docs/transcript-panel-integration.md:3-6`,
`49-62`, and `80-88`
**Test files:** `tests/tui/test_transcript_panel_integration.py`,
`tests/tui/test_tool_panel.py`, and existing transcript tests listed below
**Estimated tests:** 7 new named tests and 1 existing test replacement

## Summary

Finish the open transcript items without reopening the completed ownership
repair. Add one visible row between adjacent prose paragraphs, give recovery
text one owner, and replace the skipped HTML-copy check with a test of archive
copy. Resolve historical provenance and lint limits through bounded evidence
checks. The review approves the proposed paragraph spacing as a spec design choice.
Implementation still requires an explicit user request.

The original drafting request authorized spec review and fixes only. The
later explicit implementation request authorizes the completed implementation.
Review results and implementation evidence are recorded below.

## Scope and evidence

The current evidence supersedes the archived continuation baseline. The
archive explicitly says its failures describe the retained baseline only.
The latest evidence records 454 passed, 1 skipped, and 39 lint diagnostics.
Those results are historical evidence; this drafting session does not rerun
them. No implementation task from TPI-1 through TPI-9 remains open.

The following table owns the follow-up disposition in this spec.

| Item | Evidence | Disposition |
| --- | --- | --- |
| O2: paragraph spacing | Integration report lines 5-6; prior repair spec, Evidence/O2 | TOP-1: presentation change |
| Repeated recovery text | Integration report lines 86-88 | TOP-2: one shared definition |
| HTML-copy skip | Integration report lines 49-51 | TOP-3: replace incomplete fixture |
| U2: upstream recovery link | Handover lines 9-10 | TOP-4: bounded provenance investigation |
| 39 lint diagnostics | Integration report lines 56-62 | TOP-5: inventory and isolate relevant diagnostics |
| U1: original missing-view cause | Integration report lines 83-85 | Keep historical cause unknown; real ingress completion is verified |
| U3: terminal appearance | Integration report, Terminal evidence | Closed by recorded PTY evidence; repeat for spacing |

Production changes stay within transcript presentation and shared text.
TOP-3 changes the tool-copy test surface. TOP-4 and TOP-5 are evidence work,
not authority for a broad recovery or lint cleanup. Gateway and Ink are
excluded. Do not fetch, merge upstream, change remote refs, or push.

## Contract owners

These contracts constrain the proposed changes.

- `docs/streaming-concept.md`, I-1, archive path: `ArchiveParser` projects
  paragraphs; `HistoricalSegment` paints stored text. Add no prose-log writer.
- `docs/streaming-concept.md`, I-2 and Vocabulary: spacing must not change
  exactly-once paragraph delivery or convert a line into a paragraph.
- `docs/reference_output_panel_mount_order.md`, Dynamic mount order and
  Archive mode: preserve shell ownership, `entry_seq` order, and live anchors.
- `docs/output-history-c.md`, Contract owners: preserve bounded residency,
  source-byte locators, frozen copy snapshots, and failed-read viewport state.
- `docs/concept.md`, Persistence and scrollback semantics: historical tool
  views remain passive. TOP-3 changes no PHASE, KIND, or DENSITY resolver.
- `hermes_cli/tui/hermes.tcss:907-921`, LP-RHYTHM-1: top-level panels own their
  trailing gap. TOP-1 adds spacing inside a message or reasoning body, with
  no additional trailing gap on the final paragraph.

No new clause or version bump in `docs/concept.md` is proposed.

## TOP-1 — Separate adjacent archive prose paragraphs

The proposed spacing restores paragraph boundaries without empty entries.

### Problem

`ArchiveParser.commit_paragraph` at
`hermes_cli/tui/transcript/parser.py:215-223` omits blank paragraph entries.
`HistoricalEntry.DEFAULT_CSS` at `transcript/replay.py:299-303` gives entries
automatic height but no paragraph gap. Adjacent prose entries therefore have
no visible separation. TPI-8 deliberately leaves this O2 observation open.

### Fix

Make `TranscriptWindowController._order_children` at
`transcript/window.py:206-217` own paragraph adjacency after ordering.
Give an attached, displayed `HistoricalEntry` the class
`history-paragraph-gap` only when its immediately preceding displayed sibling
is also a nonempty prose `HistoricalEntry`. Both descriptors must belong to
the same turn and have the same `parent_entry_id` and channel.

Use `metadata.get("projection_kind", descriptor["kind"])` to identify prose.
Require segments containing non-whitespace text. Exclude unavailable and
collapsed entries on both sides. A displayed intervening header, tool, code,
media, spacer, or recovery control breaks adjacency. Hidden siblings do not
break adjacency. An entry that emits `REASONING_CONTINUED` does not qualify as adjacent prose:
its `header` is true, its metadata channel is `reasoning`, and its descriptor
kind is not `reasoning`. The displayed label breaks paragraph adjacency.

Add one exception for the first boundary inside a reasoning root. A nested
prose `HistoricalEntry` receives the gap when its immediately preceding
displayed sibling is the root's final nonempty `HistoricalSegment`. Require
the root's projection kind to be `prose`, equal turn and channel, and
`candidate.parent_entry_id == root.entry_id`. Both entries must be available
and expanded. A displayed intervening control, spacer, or label breaks this
boundary. Code-first roots and roots without nonempty segments do not qualify.
Do not add a gap before the first root segment or between root segments.

After ordering, clear stale gap classes before calculating current adjacency.
Apply the rule at every parent ordered by reconciliation, including reasoning
regions. Use one selector in `HistoricalEntry.DEFAULT_CSS`:
`HistoricalEntry.history-paragraph-gap { margin-top: 1; }`.
The selector owns the row count; code only chooses the class.

Do not add blank segments, entries, source bytes, or widgets. Do not add gaps
between segments of one entry. Existing archives get the presentation change
without migration. Paging calculates adjacency from mounted siblings only;
do not read off-page predecessors to add whitespace.

### Behavior table

The table describes gaps added by TOP-1; existing block margins still apply.

| Displayed siblings | Added gap |
| --- | --- |
| Prose A, prose B in the same body | One row before B |
| First prose in a loaded body | Zero rows before it |
| Two segments in one prose entry | Zero rows between segments |
| Prose, code or tool, prose | Zero added rows |
| Two prose entries in expanded reasoning | One row before the second |
| First root reasoning paragraph, first nested prose paragraph | One row before the nested entry |
| Code-first reasoning root or root without nonempty segments | Zero added rows at the root boundary |
| Entry containing a continued reasoning label | Zero added rows before that entry |
| Prose, hidden sibling, eligible prose | One row before the second prose |
| Prose, displayed header, media, spacer, or recovery control, prose | Zero added rows |
| Unavailable prose on either side | Zero added rows |
| Predecessor outside the mounted page | Zero added rows before the first mounted prose |
| Previous adjacency stops qualifying after reconciliation | Remove the stale gap |
| Collapsed reasoning | Zero added rows inside hidden content |
| Different turns, parents, or channels | Zero added rows |

### Acceptance criteria

Use the real application fixture and producer receipts from
`tests/tui/test_transcript_panel_integration.py`. Record results in
`docs/reports/2026-10-13-transcript-panel-open-items.md` during implementation.

- AC-1.1: Write `First paragraph\n\nSecond paragraph\n` through
  `HermesApp.write_output`, then flush and settle. At 80×24 and 160×48,
  assert exactly two nonempty prose entries and one blank visual row between
  their content regions. Assert no blank archive entry or zero-height
  `HistoricalEntry` is added. Spacing adds no structural widget or widget
  charge.
  Any duplicated text or extra gap fails.
- AC-1.2: Write a mixed turn with reasoning, prose, code, and a tool through
  the real producer methods. Collapse and expand reasoning, finalize, unload,
  cold reload, and resume. Assert the behavior table, complete body ownership,
  and increasing `entry_seq` after every settled state. Reconcile twice;
  spacing and ledger charges must not accumulate.
- AC-1.3: Reveal a source-byte locator in the second paragraph. Remove and
  reload its predecessor, then resize between both terminal sizes. Assert
  the same source identity remains anchored, with at most one visual row of
  displacement after settling. Copy the turn; text must equal the archive
  snapshot text with no newline introduced by the CSS gap.
- AC-1.4: In a real tmux PTY, stream the same mixed turn at both sizes.
  Check wheel input, PageUp/PageDown with output focus, collapse, cold reload,
  and resume. Record terminal type, OS, sizes, captures, and source anchor
  results. Missing PTY evidence leaves this criterion unverified.

### Tests (4)

Add these tests to `tests/tui/test_transcript_panel_integration.py`.

- `test_paragraph_gap_restores_readable_boundaries_without_empty_entries`
  asserts AC-1.1 at both sizes.
- `test_paragraph_gap_survives_replay_without_spacing_other_blocks`
  asserts AC-1.2 and every exclusion in the behavior table through
  parameterized cases. Include the first root-to-nested reasoning boundary,
  code-first roots, roots without segments, continued labels, hidden siblings,
  unavailable entries, and displayed intervening controls. Assert stale gap
  removal when adjacency changes.
- `test_paragraph_gap_recomputes_at_page_edges_without_anchor_drift`
  asserts page-edge and resize geometry in AC-1.3, including a missing
  off-page predecessor.
- `test_paragraph_gap_does_not_change_snapshot_copy_text`
  asserts source and projection copy output in AC-1.3.

## TOP-2 — Give archive recovery text one definition

The change preserves exact wording and recovery actions.

### Problem

`History unavailable · Retry` repeats in `transcript/window.py:41`, `:46`,
`:317`, `:515`, `:661-662`, and `:1161`. The same literal appears in
`transcript/copy.py`, `detail.py`, `navigation.py`, `replay.py`,
and `services/transcript.py`. The integration report explicitly defers
consolidation. No shared definition was found.

### Fix

Define `HISTORY_UNAVAILABLE_TEXT` in
`hermes_cli/tui/transcript/resources.py`, beside the existing user-facing
capacity text. Replace every production copy of the exact literal under
`hermes_cli/tui/` with an import from that owner. Preserve existing buttons,
hint durations, retry behavior, logging, and reservation handling.

Keep `FAILURE_TEXT` in `services/transcript.py` unchanged: storage pause is
a different condition. Tests must import the new owner for expected labels.
One dedicated wording assertion may contain the literal to protect the UI
contract; explain that intentional comparison in the test.

### Acceptance criteria

- AC-2.1: Search production Python files under `hermes_cli/tui/`. Exactly one
  literal definition remains, in `transcript/resources.py`. Import the changed
  modules through the supported test wrapper; no circular import may result.
- AC-2.2: Inject descriptor-read failure and body-read failure through the
  existing window test fixtures. Assert the shared text, retained viewport,
  working retry, and cleared marker after recovery. Repeat for a failed copy
  and detail read using their existing fixtures. Record targeted results in
  the implementation report. A changed action or unreleased charge fails.

### Tests (2)

Use existing window and copy fixtures for these new cases.

- `test_history_recovery_surfaces_share_text_without_changing_retry`
  compares window, body, copy, and detail labels with the shared owner.
- `test_history_recovery_text_has_one_owner_to_prevent_wording_drift`
  verifies the exact UI wording and the production definition count.

## TOP-3 — Make HTML-copy verification fail instead of skip

The test must exercise the copy path selected by its fixture.

### Problem

`tests/tui/test_tool_panel.py:1518-1559` populates live `_all_rich`, then skips
when no copy is captured. `ToolPanel.action_copy_html` in
`tool_panel/_actions.py:481-483` first calls `archive_copy`.
`TranscriptPolicy.DEFAULT_MODE` is `windowed`; archive copy uses a stored
snapshot instead of live `_all_rich`. The existing fixture does not prove
archive content or worker completion. The exact skip cause is unverified.

### Fix

Replace the skipped test with an archive-backed test using the real mixed-turn
fixture from the integration tests. Produce tool content containing
`Synthetic <value> & result` through `start_tool_call`, `append_tool_output`,
and `complete_tool_call`, using the live view's attempt token.
Drain producer, projection, UI, and writer work before invoking
`ToolPanel.action_copy_html`. Capture the actual archive destination,
`app._svc_theme.copy_text_with_hint`; do not replace the action or archive
copy function. Await the `history-copy` worker through Textual's worker
manager and fail on worker error or absent callback.

Keep a separate legacy case with archive mode disabled. Populate its existing
Rich content and capture `app.theming.copy_text_with_hint`. Both cases must
fail on missing output. Remove the unconditional empty-result skip.
Do not change production copy behavior unless reproduction proves a defect;
such a defect requires a draft amendment with exact behavior first.

### Acceptance criteria

- AC-3.1: In windowed mode, invoke the real action after settled tool capture.
  Assert exactly one clipboard callback with `<pre>` HTML containing escaped
  synthetic content. Assert the callback contains content rather than a
  temporary file path. Fail if empty, duplicated, or skipped.
- AC-3.2: In legacy mode, invoke the same action with Rich content. Assert
  one HTML callback containing the synthetic content and no file-path result.
  Run both cases individually, then in the final targeted pass. Record both
  node IDs and results in the implementation report.

### Tests (1 new, 1 replacement)

The tests can live with the existing integration fixture to avoid copying it.
Remove the old skipped case from `test_tool_panel.py` when replacing it.

- `test_archive_html_copy_returns_content_so_windowed_mode_cannot_skip`
  replaces the existing skipped case and asserts AC-3.1.
- `test_legacy_html_copy_returns_content_after_archive_fixture_repair`
  asserts AC-3.2 and protects the fallback path.

## TOP-4 — Record a bounded disposition for U2

Historical provenance needs evidence, not a guessed causal link.

### Problem

`handover.md:9` and `docs/transcript-panel-integration.md:85-86` retain U2.
The original handover at `987c05758be:handover.md` also calls the upstream
recovery link unverified. Current behavior tests cannot establish ancestry.

### Fix

Inspect local history for `services/transcript.py`, `transcript/window.py`,
`transcript/replay.py`, and their live ownership callers. Compare the
integration repair with `decceae048f`, `031bc188350`, and the candidates named
in `~/.hermes/2026-10-11-code-recovery-ledger.md`. Use local `git log`,
`git show`, `git blame`, and `git merge-base --is-ancestor` only.
Read the relevant ledger sections rather than reopening every recovery item.

Record a row for each examined candidate: object ID, changed ownership lines,
ancestry result, semantic comparison, and disposition. An ancestor alone does
not prove that candidate caused the defect. If no link is demonstrated,
record `not established within the inspected local candidates`, name the
searched paths and candidates, and keep causality unknown. Do not label the
defect unrelated to upstream without evidence.

### Acceptance criteria and tests (0)

AC-4.1: The implementation report names the inspected candidates and exact
evidence commands. Each causal claim cites a diff or blame result. Update
U2's handover disposition with either verified provenance or the bounded
unknown result. Missing objects must be named; do not fetch to complete them.
This evidence task adds no tests and does not block verified spacing behavior.

## TOP-5 — Make the lint limit concrete

The scope is diagnostic triage, not removal of every historical diagnostic.

### Problem

`docs/transcript-panel-integration.md:56-62` records 39 diagnostics matching
the previous HEAD. It does not establish a green lint baseline for new work.

### Fix

Run `ruff check --select=F841,F821,F811 hermes_cli/tui/` before implementation
and after the final changes. Record sorted file, code, and message tuples.
Compare against the retained baseline and identify diagnostics in changed
lines separately. Fix diagnostics introduced by this work. For pre-existing
diagnostics, record exact locations and dispositions; propose a separate
spec if repair spans independent subsystems or changes behavior.

### Acceptance criteria and tests (0)

AC-5.1: The implementation report contains reproducible baseline and final
diagnostic inventories. No new tuple remains unexplained; every new diagnostic
caused by this change is fixed. A missing executable or incomplete run leaves
lint unverified. Remaining baseline diagnostics prevent a claim of green lint.
Triage adds no test cases.

## Implementation order

Run evidence and implementation in this order after approval.

1. Record TOP-5 lint inventory and the targeted test baseline.
2. Investigate TOP-4 and record the bounded U2 disposition.
3. Implement TOP-2 before other edits to use one recovery-text owner.
4. Implement TOP-1, then run each new spacing test individually.
5. Replace TOP-3's fixture, then run each copy test individually.
6. Run the final targeted verification and TOP-5 lint comparison.
7. Record PTY evidence and update the handover and integration report.
8. Update the TUI skill and required memory mirrors only with reusable facts.

## Verification plan

Use `scripts/run_tests.sh` for one baseline and one final targeted pass.
Include these paths; do not run the entire `tests/tui/` directory.

```bash
scripts/run_tests.sh \
  tests/tui/test_transcript_window.py \
  tests/tui/test_transcript_replay.py \
  tests/tui/test_transcript_live.py \
  tests/tui/test_transcript_rollout.py \
  tests/tui/test_transcript_capture.py \
  tests/tui/test_transcript_lifecycle.py \
  tests/tui/test_transcript_panel_integration.py \
  tests/tui/test_transcript_anchor.py \
  tests/tui/test_transcript_copy.py \
  tests/tui/test_transcript_navigation.py \
  tests/tui/test_transcript_resources.py \
  tests/tui/test_tool_panel.py \
  tests/tui/test_invariants.py -rs
```

Use pytest node IDs through the wrapper between both passes. Report every
skip and baseline failure. TOP-3 must have no skip. Do not repeat the combined
pass to diagnose a failure; use individual tests under project retry rules.

Record current revision, UTC RFC 3339 evidence times, commands, results,
terminal artifacts, and remaining unknowns in the dated report. Synthetic
content and a fake CLI backend suffice; no paid model request is required.

## Test file layout

Keep new tests with the existing fixtures instead of duplicating setup.

| File | Cases |
| --- | --- |
| `tests/tui/test_transcript_panel_integration.py` | Four spacing tests; archive and legacy HTML-copy tests |
| `tests/tui/test_transcript_window.py` | Shared recovery surfaces test, using existing failure fixtures |
| `tests/tui/test_transcript_copy.py` | Single-definition and exact wording test |
| `tests/tui/test_tool_panel.py` | Remove the old skipped HTML-copy test after its replacement passes |

Parameterization can increase collected cases beyond eight named tests.
TOP-2's shared-surfaces test may reuse copy and detail fixtures through
imports; it must not reproduce their production recovery logic.

## Rollback and change control

The spacing rule and shared text need no archive migration. Reverting their
implementation restores prior presentation with stored data intact. Keep test
repairs and evidence disposition distinguishable from production changes.

If approved behavior changes, return this spec to DRAFT and mark affected
criteria unverified. Set APPROVED only after a requested review loop reaches
zero findings. Set IMPLEMENTED only when code and tests are merged.
Set Acceptance from recorded evidence. Do not infer acceptance from status.

## Initial drafting checks and omissions

The initial drafting task produced the following checks and omissions.

This draft uses current source locations and the project template. Only this
spec is written. No code, test, handover, concept, catalog, skill, or memory
file changes in this drafting task. Implementation acceptance remains
unverified. Tests, lint execution, and PTY checks wait for implementation.
Skill and memory writes are skipped because drafting produces no reusable
implementation finding beyond the facts recorded here and in source history.
The external spec creates no tracked repository change to commit.


## Review results

The review loop changes this spec only. Code, tests, and acceptance evidence
remain unchanged. Tests, lint execution, and PTY checks are deferred until
implementation. Skill and memory writes are skipped because the reviewed
facts belong in this spec and source history. The external spec has no
tracked repository diff to commit.

- Pass 1: Fixed 1 HIGH, 1 MEDIUM, and 2 LOW findings. Added the reasoning-root
  boundary rule and explicit adjacency test cases. Corrected the recovery-text
  file list and replaced stale review statements. No findings were rejected.
- Pass 2: The fresh reviewer reports zero HIGH, MEDIUM, or LOW findings.
  The spec is APPROVED. Implementation remains not started and acceptance
  remains unverified. No findings were rejected.

## Implementation evidence

The explicit implementation request completes TOP-1 through TOP-5 on
`feat/textual-migration`. Final targeted verification has 564 passes, 32 opt-in
benchmark skips, and zero failures. Both real tmux terminal sizes pass spacing,
collapse, expansion, cold reload, resume, wheel, keyboard, and source-anchor
checks. The 39 pre-existing lint diagnostics remain unchanged. U2 is not
established within the 14 inspected local candidates; causality stays unknown.
Evidence: `docs/reports/2026-10-13-transcript-panel-open-items.md`.
The initial drafting and review notes above remain historical records.

Integration commit: `bcce09b1817` on the specified base branch,
`feat/textual-migration`. The commit remains local; no push runs.
