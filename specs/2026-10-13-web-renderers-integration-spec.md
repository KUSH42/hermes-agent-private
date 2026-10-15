# Web renderers — completion, summaries, and acceptance

**Status:** APPROVED
**Implementation:** complete
**Acceptance:** partial
**Date:** 2026-10-13
**Branch base:** `feat/textual-migration`
**Source revision:** `9bd8ee4da3e`
**Addresses:** WR-L1, WR-L2
**Test file:** `tests/tui/test_web_integration.py`
**Estimated tests:** 13
**Plan:** [2026-10-13-web-renderers-plan.md](2026-10-13-web-renderers-plan.md)

## Summary

Connect semantic bodies to real tool completion. Keep streaming literal,
retain raw inspection, and verify the complete Textual presentation.

## Shared requirements

The approved owner is `docs/web-renderers-concept.md`, version 0.1.
Producer schemas remain owned by `tools/web_tools.py` and
`plugins/web/firecrawl/provider.py`. Do not change those producers.
`docs/concept.md`, “Per-tier behavior contract” and “Body truncation
contract,” owns PHASE × KIND × DENSITY and row budgets.
`docs/renderers-concept.md`, “Lifecycle hooks,” “Registry registration,”
and “Swap semantics,” owns renderer dispatch and mounting.

This spec proposes changes. No behavior described below is implemented or
verified by this spec. Use synthetic fixtures and no network calls.

## WR-L1 — Select semantic completion without duplicate output

### Problem

`body_renderers/__init__.py:120–137` registers JSON and search renderers for
completion, while lines 108–114 select category renderers for streaming.
`streaming.py:660–675` formats search completion independently. Extraction
uses ANSI streaming and generic JSON finalization. The classifier also
limits input to `_CLASSIFY_MAX_BYTES` at `content_classifier.py:207`.
Large returned bodies cannot rely on classifier recognition alone.

### Fix

Depend on WR-I, WR-S, and WR-E. Register both new tool-name renderers before
kind-axis renderers in `_PHASE_C_RENDERERS`. Keep streaming-category lookup
unchanged. The recognized-model predicate examines the complete
`payload.output_raw`; do not raise the classifier's global size limit.

For exact invoked names `web_search` and `web_extract`, secure the real live
path in `tool_blocks/_streaming.py::StreamingToolBlock.append_line`. Construct
Rich `Text` from `literal_web_text(raw)` before ANSI decoding and bypass
`_linkify_text`; partial input produces no automatic URL links. Keep existing
line caps and omission indicators. Preserve retained-copy buffers according
to their existing meanings; display escaping must not overwrite copy sources.
Apply the same literal rule to both renderer hooks, `build`, and `preview`.
Never interpret partial JSON or claim zero results before completion.

Make both streaming `finalize` methods use WR-I and the corresponding
semantic renderer's `build` for recognized completed web payloads. Obtain
the invoked name from the renderer payload; never guess from JSON shape.
Accept optional `completed_output_raw` as the authoritative complete string,
including an empty string. Otherwise use nonempty `payload.output_raw` only
when the caller identifies that payload as complete. Joining `all_plain` is
allowed only when a direct caller declares `input_complete=True` and supplies
uncapped original lines. If no complete input exists, return literal received
text without semantic interpretation. Preserve whitespace and JSON escapes.

Current web finalizers have no production completion caller. Do not add one.
For exact invoked web tools, `services/tools.py::complete_tool_call.raw_result`
owns the authoritative completed string. Add optional `completed_output_raw`
to `close_streaming_tool_block`, using `None` for an absent argument. Pass
`raw_result` from `complete_tool_call` through that argument for both web tools.
Do not reconstruct completed web JSON from received display lines.

Install `_renderer_output_raw` with this precedence: existing paged archive
handling first, admitted archive payload second, explicitly supplied completed
string third, existing line reconstruction last for unrelated tools. Preserve
an explicitly supplied empty string. In
`tool_panel/_completion.py::_update_kind_from_classifier`, test authoritative
web cache presence with `is not None`, not truthiness, before constructing
`ToolPayload`. No complete string means literal fallback, never semantic
interpretation of capped buffers. Capacity-limited archive bodies keep their
paged inspection owner.

Tests and direct finalizer callers must supply complete input explicitly.
Never treat capped, stripped, or evicted `_all_plain` as complete input.
Remove old web-specific finalizer formatting; keep unrelated grep, glob,
fetch, HTTP, and browser branches unchanged.

Route actual COMPLETING/DONE mounting through existing `_swap_renderer`.
Keep its swapped flag and both streaming-line clears. Do not add another
mount or clear path. Keep ERR locking, CANCEL inspection, focus, and scroll
behavior under their existing owners.

Both semantic `build_widget` methods return one `CopyableRichLog` with Rich
renderables, without child widgets for sections. Register `WebSearchRenderer`
and `WebExtractRenderer` in `transcript/live.py::RENDERER_SLOTS` with
`("log",)` each. Use existing child and payload reservations; do not bypass
capacity accounting. If capacity requires a paged body, preserve that path
and its raw archive inspection instead of forcing an in-memory semantic body.
Resource-limited paged fallback is an explicit exception to semantic HERO;
record that fallback separately in acceptance evidence.

In `content_classifier.py::classify_content`, interpret exact invoked web
tools before slicing input or calling `_cached_classify`. Recognized search
returns a fresh SEARCH result with confidence 1.0 and metadata `hit_count`,
`query`, `json=True`, and `source="web"`; `hit_count` includes both groups.
Recognized extraction returns a fresh TEXT result with confidence 1.0 and
metadata `page_count` and `page_error_count`. Model counts own these values.
Empty recognized lists use the same kinds, not EMPTY.

For unrecognized invoked web envelopes, return a fresh TEXT result with
confidence 1.0 and no invented counts. Keep the prefix cache and existing
results-list behavior for other tools unchanged. Remove extraction-as-SEARCH
only for the exact invoked web tool. Do not mutate cached classifications.
Two complete web payloads with identical classifier prefixes must never share
counts derived from different suffixes.

Respect explicit user KIND overrides: the semantic renderer's `can_render`
must return false when `cls_result._user_forced` is true. Reverting the
override restores tool semantics from the same complete payload. In
`tool_panel/_actions.py::_build_panel_payload`, read the current block's
`_renderer_output_raw` for exact web tools when present (`is not None`).
This function owns post-completion override payload construction. Route
`force_renderer` through that function. In `tool_blocks/_streaming.py`, route
`_do_cycle_kind`, `_do_kind_revert`, and `_auto_renderer_kind` through the same
function when constructing post-completion payloads. Keep mid-stream guards.
Never reconstruct completed web JSON from `panel.copy_content()` or block
body-copy text. Set `line_count` from the authoritative result's lines.
Preserve empty authoritative strings and existing paged archive handling.
Body-copy text remains separate from renderer input. If authoritative data is
absent, keep literal fallback without inventing a recognized semantic result.
No new axis, dispatch ClassVar, or renderer cycle member is required.

For unrecognized envelopes, select the existing fallback and retain raw data.
W-4/W-5 apply to every display and action path for these invoked tools,
including overrides, previews, whole-call errors, and build-failure fallback.
In `FallbackRenderer` and its JSON-string fallback, branch on the exact web
tool name before ANSI decoding and use literal `Text`. Forced JSON retains
its structural presentation but must escape controls in source strings and
must not use source text as markup, ANSI, or link targets. Shared streaming,
error, and archive projection paths must apply the same web-scoped display
rule. Keep raw payloads and every copy source unchanged.
Cancellation must never produce `No results` or `No pages returned` from
incomplete data. Renderer exceptions follow existing logged swap fallback.

### Behavior table

The shared swap lifecycle remains the only completion mounting owner.

| State or input | Path |
| --- | --- |
| STARTED/STREAMING web tool | Literal received text |
| Recognized completed payload | Tool-name semantic renderer |
| Completed empty list | Semantic empty message |
| Invalid complete envelope | Literal plain fallback |
| Valid payload larger than classifier input limit | Complete semantic body |
| Explicit JSON/PLAIN override | Existing override renderer |
| Override reverted | Semantic body rebuilt from complete payload |
| ERR/CANCEL | Shared error/cancel contract; received data retained |

### Acceptance criteria

Drive a mounted `ToolPanel` through its existing streaming and completion
entry points. Supply partial chunks, final complete payloads, a late chunk,
and a result larger than the classifier limit. Assert one semantic widget,
no remaining transient JSON, complete content, stable focus, and raw data
retention. Exercise cancellation and a renderer build exception. Any duplicate
body, false empty success, stale chunk, or lost inspection data fails.
Record tests and mounted captures in integration evidence.

### Tests (7)

- `test_web_partial_json_never_declares_empty_success` — drive the mounted
  `ToolRenderingService.append_streaming_line` path with OSC links, CSI styles,
  and unsafe URLs; assert literal live text, no injected spans, and no false
  empty message. Also assert safe renderer `build` and `preview` output.
- `test_web_completion_does_not_duplicate_transient_output` — both tools
  replace temporary JSON once and drop late chunks through the shared swap.
  Disable archive storage and supply capped chunks plus `result_lines` that
  differ from `raw_result`; repeat with absent `result_lines`. Assert counts,
  HERO content, override/revert payloads, and raw inspection retain exact
  `raw_result`. Include an authoritative empty string: no display-line fallback
  or invented zero-result success is permitted.
- `test_web_finalize_and_completion_share_field_rules` — call actual finalize
  and completed build on the same fixtures; semantic text and links agree.
  Include single-line JSON beyond the line cap and escaped-control fields.
  Missing authoritative input must keep literal text without interpretation.
- `test_large_web_result_bypasses_classifier_prefix_loss` — returned content
  beyond the classifier size limit remains available in HERO. Two payloads
  with identical prefixes and different suffixes return different full counts.
- `test_web_kind_override_and_revert_preserve_user_choice` — forced JSON and
  PLAIN retain their action meanings and show controls literally; reverting
  restores semantic content. Exercise actual panel and block override/revert
  entry points, not only `pick_renderer`; assert complete authoritative JSON
  remains the input after semantic body-copy text replaces the displayed body.
- `test_web_error_and_cancel_keep_received_data_inspectable` — state ownership
  and raw retention survive interrupted completion.
- `test_web_build_failure_uses_logged_existing_fallback` — a build exception
  cannot erase received data or bypass the swap failure path. Inject ANSI
  controls into failure fallback and assert literal displayed text.

## WR-L2 — Align counts, actions, and final acceptance evidence

### Problem

`tool_result_parse.py:648–712` counts only `data.web` and extracts artifacts
from text-shaped search data. `web_result_v4` at line 796 expects generic
HTTP results. `tool_panel/_actions.py:290–311` opens result URL artifacts.
These paths must share validated targets and complete-result counts.

### Fix

In `tool_result_parse.py::parse(ctx)`, bypass `_strip_truncation_hint` for
exact invoked names `web_search` and `web_extract`, before category dispatch.
A producer-shaped hint inside JSON content or a URL is literal returned data,
not transport metadata. Do not remove that text or offer hint-derived retry
pagination for these tools. Keep hint handling unchanged for other tools.
In `search_result_v4` and `web_result_v4`, branch on the exact invoked name
and call WR-I with the untouched completion string for recognized payloads. Preserve existing whole-call
error handling before semantic success summaries. Use the model counts for
`<N> results` and `<N> pages · <M> page errors`. Keep outcome decoration under
the existing summary owner. Page errors do not set summary `is_error`.

For recognized success results, build URL artifacts and URL actions from
model-approved targets only. For whole-call errors, filter every invocation
URL artifact through `web_link_target` before returning any error summary,
including timeout and permission-error branches. Keep error outcomes and
recovery actions under existing ownership. For unrecognized envelopes, keep
fallback summary semantics but filter every URL artifact through the same
predicate. Never infer a successful source from an invocation argument.
Retain source order; keep existing artifact caps and duplicate action policy.
Those action limits must not remove duplicate entries from semantic bodies.
Unsafe URLs remain available as literal content and raw data, without actions.
Do not turn web URLs into file paths in `StreamingSearchRenderer` sidecars.

Preserve the existing meanings of `action_copy_body`, `action_copy_json`,
`action_copy_output`, and archive inspection. Rendering must not overwrite
raw buffers, completion results, or existing copy sources. Add no copy action.
Test the actual archive/copy paths against their pre-change behavior and prove
DEFAULT omissions cannot remove data from the raw inspection path.
Do not change the generic opener's canonicalization policy. W-5's exact target
requirement applies to stored renderer/action targets; the existing opener
retains its separate process-launch contract.

Capture both tools at HERO, DEFAULT, COMPACT, and TRACE, using the default
skin and one installed contrasting skin. Include empty lists, malformed
entries, long Unicode snippets, paragraphs/code, errors, policy-only pages,
and unsafe URL text. Use viewport sizes 40×20 and 100×35.

Run a real terminal check for OSC/CSI injection, hyperlink target encoding,
focus, scrolling, and resize. Record OS, TERM, terminal emulator, PTY size,
skin, fixture, revision, command, and observed behavior. Headless Pilot
captures cannot establish terminal escape safety or terminal focus behavior.
If the real terminal check cannot run, retain `Acceptance: partial` and name
each unverified criterion. Never infer acceptance from the spec's status.

### Acceptance criteria

With the count fixtures from WR-I, call the existing public `parse(ctx)`
entry point. Assert exact pre-clamp counts, safe URL artifacts/actions,
unchanged whole-call error state, and existing fallback for invalid envelopes.
Through real panel copy and inspection actions, compare retained raw data
before and after density changes. Any rewritten raw payload, false zero
count, unsafe action target, or page-error promotion fails.

For visual acceptance, run the capture matrix and terminal checks above.
Pass requires readable page identity, visible omissions, literal tool data,
complete HERO content, stable owner-defined focus/scroll behavior, and
correct count summaries. Store output and captures in integration evidence.
Unavailable terminal or skin evidence remains explicitly unverified.

### Tests (6)

- `test_web_summary_counts_complete_payload_before_clamping` — search includes
  both groups; extraction includes malformed slots and each failed page once.
- `test_web_summary_actions_use_only_validated_targets` — invalid URLs cannot
  appear as openable artifacts while complete safe targets remain exact.
  Include unsafe invocation URLs in timeout and permission-error summaries.
  Through public `parse(ctx)`, include the literal text
  `[Hint: Results truncated. Use offset=3 to see more]` inside extraction
  content and a safe URL. Assert the exact artifact target, unchanged input,
  unchanged model content, and no hint-derived pagination action.
- `test_web_page_errors_do_not_promote_whole_call_failure` — partial page
  failures preserve the runtime's success state and remain discoverable.
- `test_web_raw_copy_and_inspection_survive_density_changes` — clamp and swap
  operations cannot rewrite existing raw-copy or inspection sources. Disable
  archive storage and exercise actual body-copy, JSON-copy, output-copy, and
  inspection actions before and after DEFAULT, HERO, and override/revert.
  Body-copy after semantic search and extraction completion returns each
  renderer's `copy_text()`, including extraction paragraphs and error labels.
  After override/revert, semantic body-copy returns complete normalized text
  again. Raw inspection retains exact producer JSON. Assert each other action against
  its existing source, not against a common invented clipboard value.
- `test_web_archive_capacity_preserves_completion_and_inspection` — enable
  archive leases for both tools, complete them, and change density. Assert
  each log tree stays within its registered slot and payload reservations.
  Reject a reservation deliberately; assert paged fallback and raw inspection.
- `test_web_registry_preserves_unrelated_tool_renderers` — minimal category
  probes, grep/glob, browser, generic HTTP, and other results-shaped tools
  keep their existing renderer paths.

## Implementation order

1. Complete WR-I, WR-S, and WR-E.
2. Implement WR-L1 before result summary acceptance.
3. Implement WR-L2, then record visual and terminal evidence.

## Verification and change control

Before implementation, review this draft against its named owners. Set
`Status` to `APPROVED` only after a requested review loop finds zero issues.
If approved behavior changes, return the spec to `DRAFT` and clear the
changed issue's acceptance evidence.

Run the targeted baseline and verification commands in the realization
plan. Run each added test individually between those passes. Record failures
against the baseline. Do not run the whole TUI directory. Update the
`tui-development` skill after implementation. Set `IMPLEMENTED` only after
code and tests merge. Set `Acceptance` from recorded evidence separately.

## Test file layout

Use `tests/tui/test_web_integration.py`. Group tests by the
issue IDs below. Parametrized cases count as one estimated test function.
Use `ToolPayload`, `types.SimpleNamespace`, and targeted mocks. Mount a
Textual widget only when the check needs density, wrapping, or lifecycle.
The test lists below contain 13 proposed test functions.

## WR-L implementation checkpoint

The 2026-10-13 working tree has completion, summary, action, and literal
streaming changes. All 26 new cases pass. The combined pass reports
18 failures: five baseline failures, six new regressions, and seven failures
in additional targets without a baseline comparison. Implementation stops
under the post-change failure rule. No commit or merge occurs.

The evidence report is
`hermes-agent/docs/reports/2026-10-13-web-renderers-integration.md`.
It records 64 mounted captures and three tmux terminal flows. Physical
terminal behavior and mouse link activation remain unverified.

## Continuation checkpoint

The six recorded regressions are fixed. All 26 WR-L cases pass. The expanded
unchanged-source baseline reports 23 failed and 1050 passed. Verification
reports 23 failed and 1076 passed: 22 failure names match, archive registration
passes, and one new failure requires explicit `kind_icon` declarations on
both semantic renderers. The seven added-target failures also reproduce on
unchanged source. Implementation remains partial and uncommitted under the
post-change failure rule. Physical terminal and mouse acceptance remain
unverified. The integration report owns commands, logs, and the user procedure.

## Verified implementation and deferred acceptance

Commit `14e33f476df` contains the integration implementation, tests, harness,
captures, and evidence. The final bounded verification reports 22 baseline
failures, 1083 passes, and zero new failures. All 32 integration cases pass.
The integration report owns the failure comparison and terminal evidence.

Implementation is complete. On 2026-10-13, the user deferred the remaining
physical checks. Extraction clipboard receipt, contrasting-skin physical
checks, scrolling fixture identity, Kitty version, and `$TERM` remain
unverified. Acceptance remains partial. Status remains APPROVED until code
and tests merge, as required by the verification and change control section.
