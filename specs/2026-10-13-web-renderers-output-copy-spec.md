# Web renderers — Semantic output defaults and compact copy controls

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-13 (acceptance extended 2026-10-15; WR-O1 and WR-C1 behavior changed in review passes 11-12, 2026-10-15)
**Branch base:** `feat/textual-migration`
**Source revision:** `51bc46d6445`
**Addresses:** WR-O1, WR-C1
**Test file:** `tests/tui/test_web_output_copy.py`
**Estimated tests:** 14 functions (13 if implementation step 1 does not reproduce raw JSON)
**Recommended profile:** H, because WR-O1 changes shared replay ownership. The plan's "Recommended implementation order and model guidance" (order 8, `specs/tool-placement-completion-plan.md`) owns this profile and defines its model and reasoning effort. The profile approves nothing.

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
- `hermes_cli/tui/tool_panel/_completion.py:354-357` already clears transient
  raw content before mounting a completed renderer.
- `hermes_cli/tui/tool_panel/_actions.py:284` owns live body copy.
- `hermes_cli/tui/transcript/copy.py` owns frozen archive copy and retry.
- `hermes_cli/tui/widgets/code_blocks.py:39` defines `CodeBlockFooter`;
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
(`_completion.py:354-357`). If the live path also fails, the cause is a separate
defect: record it in the evidence directory and stop for a user decision.
Replay is the covered path in this spec. If replay does not reproduce raw
JSON, record that in `repro.md`, stop for a user decision, and claim no
regression test.

### Fix

For a completed web entry without an explicit renderer override, call
`pick_renderer(cls_result, payload, phase=..., density=..., user_kind_override=...)`
(`body_renderers/__init__.py:206`). The tool name is
`metadata["tool_name"]` of the archive descriptor, and the payload is the
complete result source `metadata["result_source_id"]`, read as "Replay
loading sequence" defines. If selection returns `WebSearchRenderer` or
`WebExtractRenderer`, mount that body as the sole default result
presentation. Show no duplicate raw envelope above or below the semantic
body. For an entry without an explicit override, any other selection (for
example `JsonRenderer` for an envelope that fails `can_render`, or
`EmptyStateRenderer`) keeps the existing literal-text segments and their
fallback notice; replay never mounts a non-web renderer by default. Apply the
same selection rule to initial completion and, for eligible entries (below),
to archived viewport remount and session replay. Live completion already
skips the swap for a paged result (`_completion.py:462-465`); the eligibility
rule excludes the same entries on replay.

Eligible entries. An entry takes the loading path below only when all hold:
its tool name is in `WEB_TOOL_NAMES`; it is sealed (not mapped to
"interrupted", `replay.py:443-444`); its recorded phase is DONE;
`metadata["result_source_id"]` is present; `metadata["paged_output"]` is
not true (the flag is set when the result is larger than
`policy.specialized_payload_bytes`, `services/stream_ingress.py:589`); and
`compose` does not take an early return for it (collapsed,
`replay.py:481-482`; unavailable; or unsupported format). Every other entry
keeps the existing `compose` path unchanged, including interrupted, ERROR,
CANCELLED, paged (with `PAGED_CAPTION`, `replay.py:478-480`), and
missing-source entries. Define the rule once as
`web_replay_eligible(descriptor, *, collapsed, unavailable) -> bool` in
`transcript/replay.py`; `compose` and `projected_widget_count` both call it.

Replay inputs. `HistoricalEntry` builds `ToolPayload(tool_name, category,
args, input_display=None, output_raw, line_count)` as `_completion.py:270`
does, with these sources: `tool_name` is `metadata["tool_name"]`; `category`
is `spec_for(tool_name).category` (`replay.py:428`); `args` is intentionally `{}` because current semantic web renderers use
the result payload without arguments. Preserve the archive's existing
argument source and `arguments_source_id`; step 1 checks each web renderer
for argument use and records its argument-free form; `output_raw` is the complete
text of the source `metadata["result_source_id"]`; `line_count` is `len(output_raw.splitlines())`. The
`ClassificationResult` is recomputed from `output_raw` with
`_classify_with_timeout(payload)` inside the loading worker, never on the
event loop; the recorded `kind` string is not used for selection. The
recorded `user_kind_override` is a string value (`_core.py:644`); convert it
to `ResultKind` the way `replay.py:427` converts the recorded kind; an
unknown value counts as no override. `phase` is
the recorded phase mapped as in `resolve_historical_density`. That method
keeps the `LayoutDecision` from its `resolve_full` call: it stores `.tier` in
`view_state.density` as today (`replay.py:438`), and it also stores the
decision in a new `view_state.decision` field and its `footer_visible` in a
new `view_state.footer_visible` field. `density` is `view_state.density`.
The renderer is built as `renderer_cls(payload, cls_result, app=self.app,
decision=view_state.decision, view_state=None)`
(`body_renderers/base.py:106-113`); replay has no live view state. For a web entry that mounts an `OutputCopyRow`, pass
`has_footer_content=True` to that call. Other entries keep their existing
inputs. Preserve recorded phase and `user_collapsed` inputs; the resolved
decision owns visibility. `view_state` is the existing `SimpleNamespace` of
`HistoricalEntry`.

Replay loading sequence. For an eligible entry, `HistoricalEntry.compose`
yields one placeholder `Static` row (`id="history-web-loading"`, text
“Loading result…”) and no literal-text segments. A worker reserves from
`ResidentLedger`, then loads the complete source: it reads
`metadata["result_source_id"]` with `TranscriptStore.read_source(source_id,
start_byte, byte_limit)` (`transcript/store.py:82`), page by page from byte 0
to `source_extent(source_id)` (`store.py:86`). It then builds the payload and
classifies. On the event loop it mounts the renderer body as one widget at the
placeholder's position (before the `OutputCopyRow`) and then removes the
placeholder. If `ResidentLedger.reserve()` raises `CapacityError` for the
source bytes, the worker releases every reservation it holds; the entry
mounts the existing literal segments, and the controller calls its existing
capacity notice `TranscriptWindowController._capacity()`
(`window.py:723-729`), which shows the service's notice or `CAPACITY_TEXT` in
the controller's top row and adds no child to the entry. All asynchronous body replacements use a new controller-owned
`TranscriptWindowController.replace_web_body` protocol, including semantic
success and paged fallback. Before any DOM change, capture the logical anchor
with `capture_anchor()`. Verify that the entry ID, descriptor current revision,
service generation, and mounted-view identity still match the load request.
If the request is stale or the entry is unmounted, discard the result and
release its reservations without changing the DOM. For a valid replacement,
reserve its widget capacity first, replace the body, invalidate the entry's
cached height for the current revision and width, await layout, and call
`restore_anchor` with the captured anchor and a validity predicate covering
those same request values. Recheck validity after every await. Run
`replace_web_body` inside the controller's existing `_run` task: queue the
replacement and call `schedule()` (`transcript/window.py:506-520`), so
replacements and `reconcile` (`window.py:778`) never interleave and neither
captures an anchor from a partly replaced body. Preserve user scrolling during the await through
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
for complete-source loading and semantic render allocations.
`metadata["paged_output"]` (eligibility) and a failed `ResidentLedger.reserve()`
decide "cannot fit"; this spec adds no limit. Reserve the source bytes before
loading, under the key `"history-web-source:" + entry_id`. That reservation
owns the bytes of `output_raw`, which the mounted renderer payload keeps
resident, for as long as the renderer body is mounted. Release it when that
body is removed (unmount or a later replacement), on load failure, and on a
stale result. Do not materialize an unlimited entry or parse a partial JSON
page as a whole result. If the complete result cannot fit, retain the
existing literal-segment view and show the capacity notice through
`_capacity()`. Do not silently hide the only available result.

Widget admission remains owned by `projected_widget_count` in
`transcript/replay.py`. Its callers (`window.py:1133`, `:1171`) keep passing
only the descriptor, the segments, and the existing flags. It gains one
keyword, `web_loading: bool | None = None`. With `None`, it counts what
`compose` yields, using `web_replay_eligible`: for an eligible entry, one
loading placeholder in place of the segment subtree; otherwise today's
count. With `False`, it counts the literal-segment presentation of an
eligible entry (the capacity fallback). For every web tool entry it counts
the `OutputCopyRow` as `len(OUTPUT_COPY_SLOTS)` instead of the old
`history-copy` button's 1; it never counts both controls. It never counts a
renderer body, because the renderer does not exist before loading:
`replace_web_body` computes the replacement count as the compose count minus
1 (the placeholder) plus `renderer_widget_limit(renderer)` (`live.py:221`),
for a semantic renderer and an override renderer (for example
`JsonRenderer`) alike. Hidden widgets still consume capacity. Before allocating or mounting a replacement,
resize the controller's entry reservation with
`Reservation.resize(..., widgets=...)` to cover the replacement and any
old/new overlap. Remove the old subtree before shrinking that reservation to
the final count. If additional capacity cannot be reserved, keep the current
reserved presentation and call `_capacity()` as above; add no child to the
entry. Do not mount an unreserved fallback. On unmount or stale
completion, release all entry and pending-result reservations through their
existing owners. Payload-byte admission and widget admission both apply.

Keep existing explicit raw/JSON overrides and inspection paths. The override
record is `user_kind_override` with `user_collapse_override`, stored through
`history.update_overrides` (`tool_panel/_core.py:643-648`). Replay reads that
record from the entry's archive metadata and passes it to `pick_renderer`;
any non-`None` `user_kind_override` bypasses the semantic web renderer, and
replay mounts the renderer that `pick_renderer` returns for that value, or the
existing literal-text segments when it returns `FallbackRenderer`. The live
panel sets and clears the override with `action_cycle_kind` and
`action_kind_revert` (`_actions.py:1171-1215`); replay has no such control and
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
| Paged result (`paged_output`) | Existing paged caption and literal segments. |
| Source bytes cannot be reserved | Literal segments and the controller's capacity notice (`_capacity()`). |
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
   Compare byte for byte the archive bytes of `metadata["result_source_id"]`
   (read through `read_source`) with the payload that `archive_copy`
   captures for the entry. The detail reader stays unchanged and is not the
   comparison source, because it escapes control characters
   (`detail.py:95-99`).
   A duplicate JSON body, lost source, or repeated tool call fails. Use mounted
   integration tests and captures.
2. On a live panel, cycle the kind (`action_cycle_kind`), resize, change
   density, and remount the entry; revert with `action_kind_revert`. Replay
   fixtures carry the recorded `user_kind_override` and none. Check that the
   recorded view survives and that no override restores semantic output. A
   changed unrelated entry or lost selection fails.
   Use mounted tests. Record the physical focus and scroll checks in
   `terminal-checks.md` with the code revision (`git rev-parse HEAD`),
   terminal name and version, `$TERM`, size (`tput cols; tput lines`), OS,
   skin, and the session command; without them the checks are unverified.
3. Supply invalid JSON, interrupted output, missing archive source, and a
   capacity-limited source. Check the existing fallback and retry states.
   False semantic counts, parsing only one page, unreserved loading, or a
   leaked reservation fails. Use archive store/ledger tests with constrained
   capacity; no new numerical capacity limit belongs in this spec.

### Tests — 8 functions

Parametrize shared fixtures for both tools.

- `test_regression_wr_o1_replayed_web_result_shows_semantic_body` — step 1
  test; fails on the unchanged code for the replay path, passes after the
  fix. If step 1 does not reproduce raw JSON, this test is not written and
  the total is 13 (Implementation order step 1). Why: it pins the defect the
  screenshot showed.
- `test_completed_web_defaults_to_semantic_body_without_duplicate_json` —
  completion displays one semantic result and retains the raw source. Why:
  users must see the result once and keep the raw source for copy.
- `test_replayed_web_uses_complete_source_for_consistent_presentation` —
  archive replay and viewport remount match live semantic content. Why: a
  result must not change form when it becomes historical.
- `test_empty_and_malformed_entries_remain_semantic_and_inspectable` —
  recognized envelopes keep empty states and disclosures without raw clutter.
  Why: an empty or partly malformed result must still read as a result.
- `test_raw_override_survives_reflow_until_user_returns_to_auto` — a recorded
  `user_kind_override` persists per entry through resize and remount, reverting
  restores semantic output, and no other entry changes. Why: a user's raw
  choice must hold until the user reverses it.
- `test_replay_web_loading_placeholder_keeps_scroll_anchor` — the placeholder
  to semantic body (and to paged fallback) height change leaves the anchor,
  including when the entry is above the viewport. Unmount before loading
  completes discards the stale result and releases its reservations. Also: a
  `reconcile` requested while a replacement is queued runs only after that
  replacement finishes, never between its steps. Why: an asynchronous body
  change must not move the reader.
- `test_unrenderable_or_partial_web_result_keeps_visible_fallback` — invalid,
  interrupted, missing-source, paged, and unsupported-format entries remain
  visible. Why: a fallback must never hide the only available result.
- `test_archive_capacity_fallback_preserves_source_without_leaking_budget` —
  capacity failure retains paging/retry and releases reserved allocations.
  Loading, semantic replacement, paged fallback, and unmount keep ledger
  widget counts equal to the reserved mounted subtrees and pending allocations;
  the mounted count never exceeds the existing policy limit. Why: a leaked
  reservation slowly blocks every later history mount.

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
not depend on artifacts or on `FooterPane.display`. The WEB `c copy` hint
chip (`_footer.py:99`) stays. Live mount point: `ToolPanel.set_result_summary`
(`_completion.py:638`) mounts the row for a web `ToolPanel` that is not a
`ChildPanel`, guarded by `self._output_copy_row is None`, so it mounts at most
once per panel. It runs once per DONE or ERROR completion whether or not the
renderer swap runs, so a paged body, a classifier exception
(`_completion.py:285`), `_err_body_locked`, a deferred swap, `_owns_rendering`,
and a `CapacityError` in the swap all still get the row. `action_cycle_kind`
and `action_kind_revert` call `_swap_renderer_impl` again but never mount a
row. A CANCELLED live call does not reach `set_result_summary`, so it gets no
live row and keeps its `c` binding. The row mounts after `BodyPane` and before
`FooterPane`, never in `compose`, so no capacity is charged during streaming.
Its initial `display` is `self._resolver._last_decision.footer_visible`, or
False when that decision is `None`; later `_apply_layout` calls own it.

Historical entries: today `HistoricalEntry.compose` yields the large
`history-copy` button for every tool entry before its early returns
(`replay.py:461`). For every web tool entry (eligible or not), it yields no
`history-copy` button; instead it yields one `OutputCopyRow` as its last
child: after the trailing `BodyRangeSpacer` (`replay.py:495-497`) when one
exists, otherwise after the loading placeholder or the last literal segment,
and on each early-return path (unavailable, unsupported format, collapsed,
`replay.py:464-482`) immediately before the `return`. Visibility follows the
resolved decision (below), so a collapsed entry has the row mounted and
hidden. A paged entry has one row for the whole entry. `projected_widget_count`
counts the row on every path, replacing the old button's count. The
`history-copy` button stays for code entries and for other tool kinds.

For live mounting with an enabled transcript service, reserve the copy
subtree before construction through `transcript.live.reserve_components` and
the existing live shell lease. Define its component slots once as
`OUTPUT_COPY_SLOTS = ("row", "action")` in `transcript/live.py`, next to the
other slot tuples and `RENDERER_SLOTS` (`live.py:45-57`, `:189`). Pass them to
`reserve_components`; do not add a second charge to `TOOL_SLOTS`.
`projected_widget_count` counts the row as `len(OUTPUT_COPY_SLOTS)`; WR-O1
owns the renderer-body count.
The row owns the returned reservation and releases it after the subtree is
removed, or immediately if construction fails. If admission raises
`CapacityError`, leave the row unmounted and retain the existing live `c`
action. If no transcript lease exists because archiving is disabled, mount
the row through the current non-archive path without ledger accounting.
Hidden rows keep their reservation until removal. Historical admission uses
`projected_widget_count` as WR-O1 defines; do not apply a live charge there.

`OutputCopyRow` is a one-row `Widget` with `layout: horizontal` (the same base
as `CodeBlockFooter`) that holds one focusable `Static` subclass with class
`action` (`can_focus=True`, with Enter, Space, and click handlers) and the
text `f"{ICON_COPY} {OUTPUT_COPY_LABEL}"` (`ICON_COPY`, `constants.py:63`).
`OUTPUT_COPY_LABEL = "Copy output"`, without the icon, is one module
constant in `code_blocks.py`; the existing literals at
`tool_panel/_core.py:186`, `replay.py:461`, and
`services/context_menu.py:181` import it instead of repeating it, so their
text does not change. Share styling
with `CodeBlockFooter` through one module constant `ACTION_ROW_CSS` in
`code_blocks.py`. It holds exactly the rules both widgets share today: height
1, `margin-left: 1`, transparent background, horizontal layout, and the
`> Static` and `> .action:hover` rules, written with a `{widget}` placeholder
that each `DEFAULT_CSS` formats with its own type name. `CodeBlockFooter`
keeps its other rules (`margin-top: 0`, `> .sep`, and `--flash-copy`,
`code_blocks.py:42-64`) in its own `DEFAULT_CSS` after the formatted
constant, and keeps its `CodeFooterAdapter` channel; `OutputCopyRow` registers
no flash channel. `OutputCopyRow`'s own `DEFAULT_CSS`, after the formatted
constant, adds `OutputCopyRow > .action:focus { color: $accent; text-style:
bold underline; }` for visible keyboard focus. `CodeBlockFooter` gets no
focus rule, because its actions are not focusable. A new test checks that both widgets' `DEFAULT_CSS` contain
the formatted constant and that a mounted `CodeBlockFooter` and
`OutputCopyRow` have equal computed values for the shared properties; it does
not pin the full CSS text. Do not reuse the
`code-copy-action` ID or code-copy dispatch. Keep the action keyboard-focusable
with an accessible “Copy output” label. Visibility rule: the live row's `display` is set in the same
block of `ToolPanel._apply_layout` that sets `FooterPane.display`
(`_core.py:657`), to `decision.footer_visible`; a historical row uses
`view_state.footer_visible` (WR-O1, "Replay inputs"), with the
footer-content input defined there. Density alone does not hide the row. Explicit collapse and
the other resolver inputs decide visibility. Neither row is forced visible. A key press on `c` and a
click on the control are separate inputs; each fires exactly one copy.

Route live activation through `ToolPanel.action_copy_body`. Route historical
activation through `archive_copy(app, row, code_only=False)`, where `row` is the
`OutputCopyRow`. The parent walk (`copy.py:97-137`) reaches the
`HistoricalEntry`, which has `_history_entries` and no `_history_turn_id`, so
the payload is the single entry's source and not the whole turn. A test
asserts this. The payload is whatever
those existing owners produce; this spec adds no clipboard representation:

- Live panel with an enabled transcript service and `_history_entries`:
  `archive_copy` runs with `source_copy=True` (`copy.py:97-137`) and copies the
  retained archive source, which for web tools is the raw envelope.
- Live panel without an archive: `copy_content()`, the semantic body text.
- Historical entry: `archive_copy`, the retained archive source.

Record for the user: with the archive enabled, “Copy output” on a semantic
body copies the raw envelope, not the displayed text. The user decided on
2026-10-13 to keep that existing behavior: the archive source is the payload.

Success feedback: the control label never changes. Success shows only
through existing signals: live non-archive copy shows the
`copy_text_with_hint` hint (`_actions.py:290`) and flashes the tool header
with the `_flash_header` call at `_actions.py:294`; archive copy, live or
historical, shows the `copy_text_with_hint` hint that `copy_archive` emits
(`copy.py:192`). A historical entry has no tool-header channel and gets only
the hint. The control adds no success callback. While archive copy is
pending, no success signal appears before `copy_text_with_hint` runs;
existing intermediate dialogs and hints (for example
`IncompleteHistoryDialog`, `copy.py:169-170`) keep their behavior. If copy fails or requires retry, retain the existing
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

Criteria 1 and 2 use the real copy controls and a mocked clipboard transport
in mounted tests.
Use the same evidence directory as WR-O1.

1. Complete and replay both web tools. Inspect the compact control and confirm
   that no large duplicate copy button exists. Activate using click, Enter,
   and Space. Compare captured clipboard payloads with each existing copy
   owner, including content omitted at DEFAULT. Changed sources, lost content,
   or double dispatch fails. Use mounted tests at widths 40 and 100.
2. Force successful, delayed, failed, and retryable archive copy. Check feedback
   and retained retry controls. Premature success, a lost retry path, or a
   leaked reservation fails. Use controlled asynchronous archive tests.
3. Check default and contrasting skins in a physical terminal. Pass: the
   action occupies one row; under the pointer its text color changes from the
   skin's `$text-muted` to `$accent`; with keyboard focus it shows the
   `:focus` style (accent color, bold, underline). Fail: a second row, no
   color change on hover, or no visible change on focus. Record in
   `terminal-checks.md` the code revision, terminal name and version, `$TERM`,
   size, OS, both skins, and the session command; without them the check is
   unverified. Clipboard receipt belongs only to criterion 4;
   mounted tests prove transport routing only.
4. Native clipboard receipt: WR-C1 acceptance requires
   `spec_web_native_clipboard_receipt.md` (WCR) to reach `Acceptance:
   passed` under WCR's own acceptance rule. That spec owns the native method
   and evidence.

Header `Acceptance` for this spec: `failed` if any WR-O1 or WR-C1 criterion
failed or WCR is `failed`; `passed` if every WR-O1 and WR-C1 criterion passed
and WCR is `passed`; `partial` if at least one criterion passed and none
failed; `unverified` otherwise.

### Tests — 6 functions

Use parameterized cases without redefining clipboard behavior.

- `test_web_copy_control_matches_compact_code_affordance_without_duplicates`
  — one compact output action replaces the large historical button, on every
  historical path including the early returns. Also covers live copy-row
  admission: failure (no row, existing `c` action retained), success,
  construction failure, and removal with the charge released. Also: no live
  row while the call streams; exactly one live row after completion and after
  `action_cycle_kind` and `action_kind_revert`; a paged and an errored web
  result each get one row; the live row is hidden when
  `decision.footer_visible` is False. Why: the large button's removal must not
  lose or duplicate the copy control.
- `test_web_copy_control_is_keyboard_and_mouse_accessible` — focus, Enter,
  Space, and primary click each dispatch exactly once. Why: one user action
  must copy once.
- `test_web_copy_control_preserves_complete_owner_defined_payload` — live
  and archived copies match their existing owners despite visual omissions.
  Why: copy must never lose content that the display omits.
- `test_action_rows_share_one_rule_set` — both widgets' `DEFAULT_CSS`
  contain the formatted `ACTION_ROW_CSS`, and their computed shared
  properties are equal. Why: the copy controls must look alike without a
  second copy of the rules.
- `test_historical_copy_row_copies_single_entry_not_whole_turn` — the payload
  equals that entry's source. An ordinary completed entry shows the row;
  explicit collapse hides it. A COMPACT entry with footer content and no
  explicit collapse follows the resolver and shows the row. Why: a historical
  copy must not copy the whole turn.
- `test_archive_copy_feedback_waits_for_success_and_retains_retry` — delayed,
  failed, and retryable copies produce correct feedback and release resources.
  Why: feedback must never claim a copy that did not happen.

## Implementation order and verification

Implement WR-O1 first to establish live/replay body ownership. Implement
WR-C1 next using the resulting presentation. If the Markdown companion is
implemented separately, replay must reuse that renderer rather than fork its
formatting policy. Raw-only fallback does not depend on Markdown approval.

Step 1: add the reproduction test from WR-O1 Problem and confirm it fails on
the unchanged code. Step 2: run one targeted baseline through
`scripts/run_tests.sh` before code changes. Include
`tests/tui/test_web_integration.py`, `test_transcript_replay.py`,
`test_transcript_copy.py`, `test_transcript_window.py` (covers
`projected_widget_count` and the controller), `test_tool_panel.py` and
`test_density_resolver.py` (the `.claude/CLAUDE.md` set for `tool_panel/`),
`test_ux_audit_pass9.py` (names `CodeBlockFooter`),
`test_transcript_panel_integration.py` (asserts reservations equal
`projected_widget_count` and counts `.history-copy`), and
`tests/tui/test_invariants.py`, all under `tests/tui/`. Record exact
targets.
Run every new test individually, then one bounded combined verification with
the same targets plus the new test file. Compare failure names against
baseline. Report skips and unavailable terminal checks. Never run
`tests/tui/`. Update the TUI skill after implementation.

## Existing concept drift

`docs/concept.md`, "Per-tier behavior contract" (lines 373-382), describes
a hidden footer at COMPACT and at TRACE. Current
`ToolBlockLayoutResolver.resolve_full` (`layout_resolver.py:403-407`) permits
a footer at COMPACT and at TRACE when `has_footer_content=True` and
`user_collapsed=False`. This spec
follows the current resolver as the visibility owner and adds no tier-based
rule. The concept drift remains flagged for a separate factual correction;
this spec review does not edit the concept.

## Change control

Output-copy review pass 6 on 2026-10-13 reports zero HIGH, MEDIUM, and LOW
issues. This companion was APPROVED through the project review workflow.

2026-10-15: the user put native clipboard receipt in scope and asked to
extend this spec's acceptance. WR-C1 acceptance criterion 4 is new, and
criterion 3 now points to it. The new gate is not an editorial fix, so the
status returns to DRAFT until a fresh review reaches zero issues. Review
passes 11 and 12 then changed WR-O1 and WR-C1 behavior (see the review log);
payload owners and test counts are unchanged. WR-O1 and WR-C1 acceptance
evidence is unverified.

Review log: pass 7 (2026-10-15) found 2 HIGH, 6 MEDIUM, 4 LOW. Applied 11
(finding 8 in part); rejected finding 12 and the revision part of finding 8: the branch base
and source revision name the source repository's integration branch and
pinned revision; this seed checkout has only `master` and no history, which
the user asked not to rely on. Line citations were re-pinned to the current
tree.
Pass 8 (2026-10-15) found 2 HIGH, 6 MEDIUM, 6 LOW; all applied; none
rejected. Pass 9 (2026-10-15) found 1 HIGH, 6 MEDIUM, 5 LOW, all in criterion
4 except one plan-row finding. By the split rule recorded on 2026-10-15
(split criterion 4 out if it produced another HIGH), criterion 4's method
moved to `spec_web_native_clipboard_receipt.md`, where the pass-9 findings
are applied; criterion 4 here is now a one-line gate.

Changes since the pass-6 approved text, by section (passes 7-10):
- Header: `Status` (APPROVED to DRAFT) and `Date` note.
- "Evidence and boundaries": citation re-pins (`_completion.py:354-357`,
  `code_blocks.py:39`).
- WR-O1 "Fix": citation re-pins (`_completion.py:354-357`,
  `_core.py:643-648`, `_actions.py:1171-1215`).
- WR-C1 "Fix": citation re-pins (`tool_panel/_core.py:186`,
  `services/context_menu.py:181`, `_core.py:657`, `copy.py:97-137`), and
  the success-feedback sentence now cites the `_flash_header` call at
  `_actions.py:294` instead of quoting its literal argument (the argument
  carries a size suffix for large payloads; behavior unchanged).
- WR-C1 "Acceptance criteria": the intro sentence now limits the mocked
  transport to criteria 1 and 2; criterion 3 no longer checks pasted output
  and points to criterion 4; criterion 4 is the WCR gate.
- "Change control" (this text) and the new "Test file layout" section.
No change in passes 7-10 alters WR-O1 or WR-C1 behavior, payload owners,
or test counts.
Pass 10 (2026-10-15) found 0 HIGH, 2 MEDIUM, 1 LOW for this file (plus WCR
findings recorded there); all applied; none rejected. The loop reached 10
passes; the user then allowed 5 more (passes 11-15). Pass 11 (2026-10-15)
found 2 HIGH, 11 MEDIUM, 3 LOW, including WR-O1 and WR-C1 behavior text that
pass 6 had approved; all applied; none rejected. Behavior changes in pass 11:
non-web selections keep literal segments; only sealed DONE entries take the
loading path; web entries get the compact row on every path, including early
returns; the live row mounts at completion; the CSS pin became a shared-rule
test. Pass 12 (2026-10-15) found 2 HIGH, 9 MEDIUM, 6 LOW; all applied; none
rejected. Behavior changes in pass 12: paged and missing-source entries are
not eligible; the source is `result_source_id`; the source-byte reservation
is held while the renderer body is mounted; the capacity notice is the
controller's `_capacity()`; the live row mounts from `set_result_summary`
(DONE and ERROR, not CANCELLED); the action has class `action` and a focus
rule; `OUTPUT_COPY_LABEL` is "Copy output" without the icon. By the user's
2026-10-15 instruction, no further review pass starts; passes 13-15 of the
extension are not used.

No production code or tests are written during this review task.
Set IMPLEMENTED only after code and tests merge. Acceptance remains separate
and follows recorded evidence. Earlier deferred terminal checks provide no
acceptance evidence for this change.

## Test file layout

```python
# tests/tui/test_web_output_copy.py (new; module-level test functions, as the
# sibling web test modules use)
# WR-O1: 8 test functions (7 if implementation step 1 does not reproduce raw JSON)
# WR-C1: 6 test functions
# Total: 14 tests (13 in that case)
```
