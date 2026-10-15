# Web renderers — Semantic output defaults and compact copy controls

**Status:** APPROVED
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-13
**Branch base:** `feat/textual-migration`
**Source revision:** `51bc46d6445`
**Addresses:** WR-O1, WR-C1
**Test file:** `tests/tui/test_web_output_copy.py`
**Estimated tests:** 14 functions

## Summary

Show recognized completed web results through their semantic renderer by
default. Keep the raw JSON available through explicit inspection. Replace the
large output-copy button with a compact control styled like the existing
copyable code-block control. Apply both rules to live results and transcript
replay. Keep existing copy sources and clipboard behavior.

## Evidence and boundaries

The user supplied `Screenshot from 2026-10-13 19-50-11.png`. The screenshot
shows a completed search result with a large “Copy output” button followed
by the producer JSON envelope. The screenshot does not prove the reason the
raw presentation appears or whether the user selected an override.

Relevant source owners are:

- `hermes_cli/tui/transcript/replay.py:461` mounts the large `history-copy`
  button. `HistoricalEntry.compose` then mounts stored text segments.
- `hermes_cli/tui/transcript/replay.py:168` renders web segments literally.
- `hermes_cli/tui/tool_panel/_completion.py:363` already clears transient
  raw content before mounting a completed renderer.
- `hermes_cli/tui/tool_panel/_actions.py:284` owns live body copy.
- `hermes_cli/tui/transcript/copy.py` owns frozen archive copy and retry.
- `hermes_cli/tui/widgets/code_blocks.py:40` defines `CodeBlockFooter`;
  its one-row actions, hover, and copy feedback provide the visual reference.

Scope is the completed web tools named by `web_result_model.WEB_TOOL_NAMES`.
Other tool bodies and historical code-copy semantics remain unchanged.
This draft interprets “like the copy button” as a compact interaction and
visual treatment, not a new clipboard representation.

The companion
[Markdown spec](2026-10-13-web-renderers-markdown-spec.md) and [footer wrapping spec](2026-10-13-web-renderers-footer-wrap-spec.md)
own formatted web content and URL reflow. This spec owns live/replay default
selection and output-copy controls. Review and approve the specs separately.

`docs/web-renderers-concept.md`, W-1, W-2, W-6, and “Phase, density, and
interaction,” owns retained raw data, fallback, overrides, and copy meanings.
`docs/renderers-concept.md`, “Registry registration” and “Swap semantics,”
owns renderer selection and mounting. `docs/concept.md`, “Body truncation
contract,” owns density. This spec must not define a second renderer registry,
archive format, URL validator, density budget, or clipboard implementation.

## WR-O1 — Default to semantic output and retain explicit raw inspection

### Problem

The historical entry path renders stored projection text without applying
the semantic completion renderer. A recognized search result can therefore
appear as JSON when an older tool result becomes historical. Source inspection
identifies a possible path; it does not prove the screenshot came from replay.
Implementation step 1 reproduces the screenshot with synthetic fixtures in each
path (live completion, viewport remount, session replay) and records which
path shows raw JSON. Live completion already swaps the renderer
(`_completion.py:363`). If the live path also fails, the cause is a separate
defect: record it in the evidence directory and stop for a user decision.
Replay is the covered path in this spec. If replay does not reproduce raw
JSON, record that in `repro.md`, stop for a user decision, and claim no
regression test.

### Fix

For a completed web entry without an explicit renderer override, call
`pick_renderer(cls_result, payload, phase=..., density=..., user_kind_override=...)`
(`body_renderers/__init__.py:206`). The tool name is
`metadata["tool_name"]` of the archive descriptor, and the payload is the
complete authoritative result. If selection returns a semantic web renderer,
mount that body as the sole default result presentation. Show no duplicate
raw envelope above or below the semantic body. Apply the same selection rule
to initial completion, archived viewport remount, and session replay.

Replay inputs. `HistoricalEntry` builds `ToolPayload(tool_name, category,
args, input_display=None, output_raw, line_count)` as `_completion.py:270`
does, with these sources: `tool_name` is `metadata["tool_name"]`; `category`
is `spec_for(tool_name).category` (`replay.py:428`); `args` is intentionally `{}` because current semantic web renderers use
the result payload without arguments. Preserve the archive's existing
argument source and `arguments_source_id`; step 1 checks each web renderer
for argument use and records its argument-free form; `output_raw` is the complete
retained source; `line_count` is `len(output_raw.splitlines())`. The
`ClassificationResult` is recomputed from `output_raw` with
`_classify_with_timeout(payload)` inside the loading worker, never on the
event loop; the recorded `kind` string is not used for selection. `phase` is
the recorded phase mapped as in `resolve_historical_density`. `density` and
`footer_visible` come from the `resolve_full` call in that method, stored on
`view_state`. For a web entry that mounts an `OutputCopyRow`, pass
`has_footer_content=True` to that call. Other entries keep their existing
inputs. Preserve recorded phase and `user_collapsed` inputs; the resolved
decision owns visibility. `view_state` is the existing `SimpleNamespace` of
`HistoricalEntry`, and `decision` is the `LayoutDecision` from that call.

Replay loading sequence. For a web tool entry, `HistoricalEntry.compose`
yields one placeholder `Static` row (`id="history-web-loading"`, text
“Loading result…”) and no literal-text segments. A worker reserves from
`ResidentLedger`, loads the complete source from the archive store, builds the
payload, and classifies. On the event loop it then removes the placeholder and
mounts the renderer body as one widget. If the complete source cannot fit, the
worker releases the reservation and the entry mounts the existing paged
literal segments with the capacity/retry notice. All asynchronous body replacements use a new controller-owned
`TranscriptWindowController.replace_web_body` protocol, including semantic
success and paged fallback. Before any DOM change, capture the logical anchor
with `capture_anchor()`. Verify that the entry ID, descriptor current revision,
service generation, and mounted-view identity still match the load request.
If the request is stale or the entry is unmounted, discard the result and
release its reservations without changing the DOM. For a valid replacement,
reserve its widget capacity first, replace the body, invalidate the entry's
cached height for the current revision and width, await layout, and call
`restore_anchor` with the captured anchor and a validity predicate covering
those same request values. Recheck validity after every await. Serialize the
replacement with controller reconciliation so neither path captures an anchor
from a partly replaced body. Preserve user scrolling during the await through
`restore_anchor`'s existing user-scroll handling. A replacement above the
viewport must preserve the reader's anchor. The detail reader
(`transcript/detail.py:96`) keeps its literal-text view as the explicit raw
inspection surface, so it is in scope only to confirm it stays unchanged.
WR-O1 mounts whatever `pick_renderer` returns at that time and owns no
formatting policy. If the Markdown spec lands, its tests must also cover the
replay path.

Historical rendering must use retained authoritative source, not a visible
segment or a reconstructed substring. Use the archive store and `ResidentLedger`
(`transcript/resources.py:76`, `reserve()` and the reservation's `release()`)
for complete-source loading and semantic render allocations. The existing
`service.policy` fields decide "cannot fit"; this spec adds no limit.
Reserve before loading; release on replacement, unmount, and failure. Do not
materialize an unlimited entry or parse a partial JSON page as a whole result.
If the complete result cannot fit the existing allocation limits, retain the
existing paged source view and capacity/retry notice. Do not silently hide
the only available result.

Widget admission remains owned by `projected_widget_count` in
`transcript/replay.py`. Extend that function for the web loading, semantic,
and paged presentations. Count every mounted descendant, including the
`OutputCopyRow` and its action child; replace the old `history-copy` count
rather than adding both controls. Count the loading placeholder during
loading and the renderer's full subtree in semantic presentation. Hidden
widgets still consume capacity. Before allocating or mounting a replacement,
resize the controller's entry reservation with
`Reservation.resize(..., widgets=...)` to cover the replacement and any
old/new overlap. Remove the old subtree before shrinking that reservation to
the final count. If additional capacity cannot be reserved, keep the current
reserved presentation and show the existing capacity/retry notice within
reserved space. Do not mount an unreserved fallback. On unmount or stale
completion, release all entry and pending-result reservations through their
existing owners. Payload-byte admission and widget admission both apply.

Keep existing explicit raw/JSON overrides and inspection paths. The override
record is `user_kind_override` with `user_collapse_override`, stored through
`history.update_overrides` (`tool_panel/_core.py:650-656`). Replay reads that
record from the entry's archive metadata and passes it to `pick_renderer`;
any non-`None` `user_kind_override` bypasses the semantic web renderer, and
replay mounts the renderer that `pick_renderer` returns for that value, or the
existing literal-text segments when it returns `FallbackRenderer`. The live
panel sets and clears the override with `action_cycle_kind` and
`action_kind_revert` (`_actions.py:1185-1215`); replay has no such control and
only reads the recorded value. `user_collapse_override` selects the collapsed
density as `resolve_historical_density` does today; the copy row follows the
density rule in WR-C1. A recorded override stays in force after resize and
density changes, and an entry with no recorded override uses automatic
selection. Keep override state entry-local; do not change another result's
presentation. Add no second raw toggle.

On completion, preserve the current clearing and renderer-swap lifecycle.
Replay must remain passive: mounting a historical renderer must not register
a live tool call, repeat the tool, emit a completion event, or fetch a URL.
The complete result remains retained for raw copy and inspection, irrespective
of the displayed body or DEFAULT omissions. Preserve source locators and
selection mappings; synthetic formatting rows must not invent source offsets.
For a row with no source mapping, keep the archive's unmapped-row behavior.

### Behavior table

These cases distinguish intentional raw inspection from fallback.

| Entry condition | Default presentation |
| --- | --- |
| Complete recognized result; no override | Semantic body only. |
| Recognized empty list | Semantic empty state; no raw empty container. |
| Recognized malformed entry inside a valid envelope | Semantic disclosure; raw inspection is the detail reader or a `user_kind_override` view. |
| Explicit raw/JSON override | Preserve the requested raw view. |
| Missing source, invalid envelope, or unsupported archive format | Preserve existing fallback/unavailable notice; never fabricate an empty result. |
| Complete source exceeds existing capacity | Preserve paged source and existing notice/retry behavior. |
| Interrupted or still-streaming entry | Preserve existing partial presentation; do not infer completion. |
| Resize, density change, viewport remount | Retain selection, raw source, and existing focus/anchor rules. |

### Acceptance criteria

Use synthetic web results through actual completion, archive capture, viewport
eviction/remount, and session replay. Record evidence in
`docs/reports/2026-10-13-web-output-copy/` during implementation. The
implementation creates it with `repro.md` (path of the raw-JSON screenshot
behavior), `replay-captures.md`, `copy-payloads.md`, and `terminal-checks.md`.

1. Complete search and extraction with recognized nonempty, empty, and mixed
   malformed-entry payloads. Archive and replay each entry without overrides.
   Check that the semantic body appears once and raw envelope rows do not.
   Open existing raw inspection and compare the retained source byte for byte.
   A duplicate JSON body, lost source, or repeated tool call fails. Use mounted
   integration tests and captures.
2. On a live panel, cycle the kind (`action_cycle_kind`), resize, change
   density, and remount the entry; revert with `action_kind_revert`. Replay
   fixtures carry the recorded `user_kind_override` and none. Check that the
   recorded view survives and that no override restores semantic output. A
   changed unrelated entry or lost selection fails.
   Use mounted tests and record physical focus/scroll checks separately.
3. Supply invalid JSON, interrupted output, missing archive source, and a
   capacity-limited source. Check the existing fallback and retry states.
   False semantic counts, parsing only one page, unreserved loading, or a
   leaked reservation fails. Use archive store/ledger tests with constrained
   capacity; no new numerical capacity limit belongs in this spec.

### Tests — 8 functions

Parametrize shared fixtures for both tools.

- `test_regression_wr_o1_replay_shows_raw_json_for_web_result` — step 1 test;
  fails on `51bc46d6445` for the replay path, passes after the fix.
- `test_completed_web_defaults_to_semantic_body_without_duplicate_json` —
  completion displays one semantic result and retains the raw source.
- `test_replayed_web_uses_complete_source_for_consistent_presentation` —
  archive replay and viewport remount match live semantic content.
- `test_empty_and_malformed_entries_remain_semantic_and_inspectable` —
  recognized envelopes keep empty states and disclosures without raw clutter.
- `test_raw_override_survives_reflow_until_user_returns_to_auto` — a recorded
  `user_kind_override` persists per entry through resize and remount, reverting
  restores semantic output, and no other entry changes.
- `test_replay_web_loading_placeholder_keeps_scroll_anchor` — the placeholder
  to semantic body (and to paged fallback) height change leaves the anchor,
  including when the entry is above the viewport. Unmount before loading
  completes discards the stale result and releases its reservations.
- `test_unrenderable_or_partial_web_result_keeps_visible_fallback` — invalid,
  interrupted, missing-source, and unsupported-format entries remain visible.
- `test_archive_capacity_fallback_preserves_source_without_leaking_budget` —
  capacity failure retains paging/retry and releases reserved allocations.
  Loading, semantic replacement, paged fallback, and unmount keep ledger
  widget counts equal to the reserved mounted subtrees and pending allocations;
  the mounted count never exceeds the existing policy limit. Also cover live
  copy-row admission failure (no row, existing `c` action retained), successful
  admission, construction failure, and removal with the charge released.

## WR-C1 — Use a compact output-copy control

### Problem

The `history-copy` Button uses a large standalone surface above the result.
The code-block copy affordance already uses a compact one-row action with
hover and feedback. Web result copy must remain discoverable without the
large button shown in the screenshot.

### Fix

Provide one compact “Copy output” action for each visible web result. The
live host is a new `OutputCopyRow` widget (one row, in
`hermes_cli/tui/widgets/code_blocks.py` beside `CodeBlockFooter`). The
`ToolPanel` mounts it as a direct child between the body and the `FooterPane`,
so it is outside the footer artifact row (`ArtifactWrapRow` in the
[footer wrapping spec](2026-10-13-web-renderers-footer-wrap-spec.md)) and does
not depend on artifacts or on `FooterPane.display`. The `c copy` hint chip in
`_footer.py:93-97` stays. A historical entry mounts one `OutputCopyRow` after
its last body widget; a paged entry has one control for the whole entry.
Do not mount the old large `history-copy` button for web tool entries (it
stays for code and for other tool kinds).

For live mounting with an enabled transcript service, reserve the copy
subtree before construction through `transcript.live.reserve_components` and
the existing live shell lease. Define its component slots once beside
`OutputCopyRow` in `code_blocks.py`: the row and its action child. Pass those
slots to `reserve_components`; do not add a second charge to `TOOL_SLOTS`.
The row owns the returned reservation and releases it after the subtree is
removed, or immediately if construction fails. If admission raises
`CapacityError`, leave the row unmounted and retain the existing live `c`
action. If no transcript lease exists because archiving is disabled, mount
the row through the current non-archive path without ledger accounting.
Hidden rows keep their reservation until removal. Historical admission uses
`projected_widget_count` as WR-O1 defines; do not apply a live charge there.

`OutputCopyRow` is a one-row `Widget` with `layout: horizontal` (the same base
as `CodeBlockFooter`) that holds a focusable `Static` subclass
(`can_focus=True`, with Enter, Space, and click handlers) labeled
`ICON_COPY` plus “Copy output” (`constants.py:63`). The label string is a
module constant in `code_blocks.py`; `_core.py:194`, `replay.py:461`, and
`context_menu.py:181` keep their own literals. Share styling with
`CodeBlockFooter` through one module constant `ACTION_ROW_CSS` in
`code_blocks.py`. It holds the row rules (height 1, `margin-left: 1`,
transparent background, horizontal layout) and the `> Static` and
`> .action:hover` rules, written with a `{widget}` placeholder that each
`DEFAULT_CSS` formats with its own type name. The `--flash-copy` rule stays in
`CodeBlockFooter`, which keeps its `CodeFooterAdapter` channel;
`OutputCopyRow` registers no flash channel. A new test pins that
`CodeBlockFooter.DEFAULT_CSS` equals its pre-change text. Do not reuse the
`code-copy-action` ID or code-copy dispatch. Keep the action keyboard-focusable
with an accessible “Copy output” label. Visibility rule: the live row's `display` is set in the same
block of `ToolPanel._apply_layout` that sets `FooterPane.display`
(`_core.py:662`), to `decision.footer_visible`; a historical row uses `footer_visible` from
the `resolve_full` call stored on `view_state`, with the footer-content input
defined in WR-O1. Density alone does not hide the row. Explicit collapse and
the other resolver inputs decide visibility. Neither row is forced visible. A key press on `c` and a
click on the control are separate inputs; each fires exactly one copy.

Route live activation through `ToolPanel.action_copy_body`. Route historical
activation through `archive_copy(app, row, code_only=False)`, where `row` is the
`OutputCopyRow`. The parent walk (`copy.py:97-139`) reaches the
`HistoricalEntry`, which has `_history_entries` and no `_history_turn_id`, so
the payload is the single entry's source and not the whole turn. A test
asserts this. The payload is whatever
those existing owners produce; this spec adds no clipboard representation:

- Live panel with an enabled transcript service and `_history_entries`:
  `archive_copy` runs with `source_copy=True` (`copy.py:97-139`) and copies the
  retained archive source, which for web tools is the raw envelope.
- Live panel without an archive: `copy_content()`, the semantic body text.
- Historical entry: `archive_copy`, the retained archive source.

Record for the user: with the archive enabled, “Copy output” on a semantic
body copies the raw envelope, not the displayed text. The user decided on
2026-10-13 to keep that existing behavior: the archive source is the payload.

Success feedback: the control label never changes. Success shows only
through existing signals: live non-archive copy flashes the tool header with
`_flash_header("copied text")` (`_actions.py:294`); archive copy, live or
historical, shows the `copy_text_with_hint` hint that `copy_archive` emits
(`copy.py:192`). A historical entry has no tool-header channel and gets only
the hint. The control adds no success callback. While archive copy is
pending, no signal appears. If copy fails or requires retry, retain the existing
failure/retry affordance. No copied text may be derived from clamped or
visible-only rows.

### Behavior table

These cases define interaction while preserving copy ownership.

| Condition | Expected |
| --- | --- |
| Live semantic body, no archive | Compact action invokes `copy_content()`. |
| Live semantic body, archive enabled | Compact action invokes `archive_copy`; payload is the archive source. |
| Historical web entry | Compact action invokes `archive_copy`; payload is the archive source. |
| DEFAULT body omissions | Copy source remains complete under its current owner. |
| Raw inspection selected | Preserve existing live copy meaning; archive copy remains source-based. |
| Copy succeeds | Use existing success feedback; do not imply terminal receipt. |
| Archive copy pending, fails, or needs retry | Preserve pending/failure/retry behavior; show no premature success. |
| `footer_visible` false | The copy row is hidden. Live panels retain their `c` binding; historical entries retain existing archive inspection and copy paths. |
| COMPACT, footer content present, no explicit collapse | Use the resolved visibility; COMPACT alone does not hide the row. |
| Historical copy row visible | Click, Enter, and Space activate the control; add no historical `c` binding. |

### Acceptance criteria

Use the real copy controls and mocked clipboard transport in mounted tests.
Use the same evidence directory as WR-O1.

1. Complete and replay both web tools. Inspect the compact control and confirm
   that no large duplicate copy button exists. Activate using click, Enter,
   and Space. Compare captured clipboard payloads with each existing copy
   owner, including content omitted at DEFAULT. Changed sources, lost content,
   or double dispatch fails. Use mounted tests at widths 40 and 100.
2. Force successful, delayed, failed, and retryable archive copy. Check feedback
   and retained retry controls. Premature success, a lost retry path, or a
   leaked reservation fails. Use controlled asynchronous archive tests.
3. Check default and contrasting skins in a physical terminal. Confirm the
   one-row action, readable hover, keyboard focus, and pasted output. Record
   terminal details and fixture commands. Terminal receipt stays unverified
   until pasted content is checked; mounted tests prove transport routing only.

### Tests — 6 functions

Use parameterized cases without redefining clipboard behavior.

- `test_web_copy_control_matches_compact_code_affordance_without_duplicates`
  — one compact output action replaces the large historical button.
- `test_web_copy_control_is_keyboard_and_mouse_accessible` — focus, Enter,
  Space, and primary click each dispatch exactly once.
- `test_web_copy_control_preserves_complete_owner_defined_payload` — live
  and archived copies match their existing owners despite visual omissions.
- `test_code_block_footer_css_unchanged_by_shared_action_row_css` — pins the
  pre-change `CodeBlockFooter.DEFAULT_CSS` text.
- `test_historical_copy_row_copies_single_entry_not_whole_turn` — the payload
  equals that entry's source. An ordinary completed entry shows the row;
  explicit collapse hides it. A COMPACT entry with footer content and no
  explicit collapse follows the resolver and shows the row.
- `test_archive_copy_feedback_waits_for_success_and_retains_retry` — delayed,
  failed, and retryable copies produce correct feedback and release resources.

## Implementation order and verification

Implement WR-O1 first to establish live/replay body ownership. Implement
WR-C1 next using the resulting presentation. If the Markdown companion is
implemented separately, replay must reuse that renderer rather than fork its
formatting policy. Raw-only fallback does not depend on Markdown approval.

Step 1: add the reproduction test from WR-O1 Problem and confirm it fails on
the unchanged code. Step 2: run one targeted baseline through
`scripts/run_tests.sh` before code changes. Include
`tests/tui/test_web_integration.py`, `test_transcript_replay.py`,
`test_transcript_copy.py`, the footer action tests, and
`tests/tui/test_invariants.py`. Record exact targets.
Run every new test individually, then one bounded combined verification with
the same targets plus the new test file. Compare failure names against
baseline. Report skips and unavailable terminal checks. Never run
`tests/tui/`. Update the TUI skill after implementation.

## Existing concept drift

`docs/concept.md`, "Body truncation contract," describes a hidden COMPACT
footer. Current `ToolBlockLayoutResolver.resolve_full` permits a footer in
COMPACT when `has_footer_content=True` and `user_collapsed=False`. This spec
follows the current resolver as the visibility owner and adds no tier-based
rule. The concept drift remains flagged for a separate factual correction;
this spec review does not edit the concept.

## Change control

Output-copy review pass 6 on 2026-10-13 reports zero HIGH, MEDIUM, and LOW
issues. This companion is APPROVED through the project review workflow.
No production code or tests are written during this review task.
Set IMPLEMENTED only after code and tests merge. Acceptance remains separate
and follows recorded evidence. Earlier deferred terminal checks provide no
acceptance evidence for this change.
