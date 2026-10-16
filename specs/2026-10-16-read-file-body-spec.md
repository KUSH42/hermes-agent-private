# Tool rendering — Decoded read-file body

**Status:** IMPLEMENTED
**Implementation:** complete
**Acceptance:** passed
**Date:** 2026-10-16
**Branch base:** `dev`
**Source revision:** `b4ec5cac206`
**Concept owners:** `docs/concept.md`, “KIND owns recognition”, “Renderer
purity rules”, and “Body truncation contract”; `docs/renderers-concept.md`,
“Registry registration”, “User override surface”, and “Swap semantics”
**Addresses:** RFB-1; read-body failure recorded in
`specs/fri-verification/SUMMARY.md`
**Test file:** `tests/tui/test_read_file_body.py`
**Estimated tests:** 10 test functions, with parameterized cases
**Review:** 3 passes; zero remaining HIGH, MEDIUM, or LOW issues

## Summary

A successful `read_file` call must display its decoded file text. The default
body must preserve source line numbers and line breaks without showing the
transport wrapper. A partial HAR file is text; the reader must not parse that
partial file as a complete JSON document.

## Scope and owners

This change covers default completed read bodies after a start callback,
with archive capture enabled or disabled. It covers normal and verbose
display, empty files, density changes, and late stream delivery.

`tools/file_tools.py` and `tools/file_operations.py` own producer output.
`hermes_cli/tui/file_result_model.py::read_file_content` owns decoding the
read envelope. Reuse that function; do not add another envelope parser.
`agent/tool_result_classification.py::classify_tool_failure` owns failure
recognition. Use its boolean result before decoding; preserve its rules and
the existing decoder behavior for current callers.

`docs/concept.md` owns KIND, PHASE, and DENSITY. This change uses existing
values and adds no axis. `docs/renderers-concept.md` owns the renderer author
surface and completion swap. No new concept or concept amendment is required.
Use constructor inputs and the existing ClassVars; add no dispatch variable.

The earlier file-result spec changes read summaries and excludes read-body
changes. This spec owns that separate follow-up. It does not revise the earlier
spec's requirements or erase its failed acceptance evidence.

Excluded: producer output, model messages, archive storage, archive copy and
export, summaries, static CLI previews without a start callback, gateway code,
new syntax highlighting, and changes to explicit renderer overrides.
History bodies already marked for paging keep their existing paged caption.
Existing limits and resource refusal behavior remain owned by the history
policy. No new size threshold belongs to this spec.

## RFB-1 — Render the returned content instead of its envelope

### Problem and evidence

The reported screenshot shows a `read_file` body with a `content` key,
escaped quotes, and literal `\n` sequences. Producer line numbers appear inside
that escaped string. The screenshot alone does not prove file corruption.
The original HAR file has not been inspected for this draft.

The source path explains the display:

1. `cli.py:13275-13280` decodes read content into completion lines.
2. With archive capture enabled, `hermes_cli/tui/services/tools.py:2015-2025`
   also reserves the complete result and stores the envelope in
   `block._renderer_output_raw`.
3. `hermes_cli/tui/tool_panel/_completion.py:255-278` prefers that full result
   when constructing the classification and rendering payload.
4. `hermes_cli/tui/content_classifier.py:122-165` recognizes the envelope as
   JSON. The completed registry walk selects `JsonRenderer`.
5. `hermes_cli/tui/body_renderers/json.py:95-99` pretty-prints the envelope.
   Its `content` string therefore retains escaped line breaks and quotes.

`specs/fri-verification/SUMMARY.md:92-107` records the same raw read body in
both archive and unchanged-baseline terminal evidence. That report explicitly
leaves read-body changes for a separate scope decision.

A source-level probe at the revision above reproduces the selection with a
synthetic envelope. Its content has lines 150–152 from a partial response
object, and its path is `/tmp/capture.har`. The probe calls `classify_content`,
then `pick_renderer` at COMPLETING and DEFAULT, then renders with Rich at
100 columns. It returns `ResultKind.JSON` and `JsonRenderer`; the rendered
body contains both the `content` key and literal `\n`. Decoding the envelope
returns the original synthetic text unchanged. This probe verifies dispatch,
not the complete application or the reported HAR file.

### Fix

Add a completed-body `ReadFileRenderer` in
`hermes_cli/tui/body_renderers/read_file.py`. Register it before generic
kind renderers, using the existing tool-name-specific registry contract.

- Set `kind = ResultKind.TEXT`, `_kind_axis_keyed = False`,
  `supports_streaming = False`, and `truncation_bias = "head"`.
  Use the base completed-phase acceptance. Add no streaming implementation.
- In `services/tools.py::complete_tool_call`, extend the existing
  `completed_output_raw` handoff to `read_file`, including archive-disabled
  completion. Pass the original producer envelope, never joined display
  lines. Keep the paged-output and reserved-payload branches ahead of this
  handoff in `close_streaming_tool_block`; preserve their existing behavior.
- Match only the exact tool name `read_file` when
  `classify_tool_failure` reports no failure and `read_file_content` returns
  a string, including an empty string. A truthy outer `error`,
  `success: false`, or `failed: true` follows the existing failure classifier;
  a missing or false-valued `error` alone does not establish failure.
  Honor the existing error lock before renderer selection.
- Construct a renderer-local copy of `ToolPayload` with decoded `output_raw`
  and `line_count` derived from that decoded string. Forward all base
  constructor inputs with this local payload. Use it for base widget
  rendering, row counts, clamping, and `copy_text`. Keep the shared original
  payload unchanged for classification, overrides, and archive storage.
  This prevents the base `build_widget(clamp_rows=...)` path from clamping
  the envelope instead of decoded lines.
- Decline classification objects marked `_user_forced`. Explicit renderer
  overrides retain their current behavior, including transport inspection.
  Reverting an override restores the default decoded body.
- Build literal Rich `Text` from the decoded string, without `.strip()`.
  Preserve whitespace, source prefixes, actual newlines, literal backslashes,
  Unicode, and markup-looking text. Decode only the outer envelope once.
  Do not parse or pretty-print the file content. Do not add a second gutter.
- For empty content, render the existing empty-body presentation without
  exposing the envelope. Empty content is recognized success, not a parse
  failure. Reuse the existing empty-state wording.
- Let the existing non-streaming swap clear prior streamed lines and reject
  late chunks. Do not alter the generic swap algorithm.
- Register the renderer's bounded widget shape in
  `hermes_cli/tui/transcript/live.py::RENDERER_SLOTS`. Use the base renderer
  widget path. Keep the existing payload reservation and capacity fallback.
- Leave raw payloads and archive records intact. Non-archive body copy uses
  the decoded text through the renderer's `copy_text`; archive copy and
  export retain the existing source contract in `docs/output-history-c.md`.

This direct renderer avoids changing every generic renderer or replacing
the shared raw payload. It also avoids classifying a partial JSON file as a
complete JSON document. The existing classifier receives the original
envelope in both archive modes. Archive-disabled header KIND can therefore
change from its decoded-content classification to the envelope classification.
For the synthetic HAR fixture, the header KIND is JSON in both modes while
the body shows decoded text. The tool-specific body takes precedence under
the registry contract. Classifier algorithm changes remain outside this fix.

### Behavior table

| Input or state | Default completed body |
| --- | --- |
| Successful numbered HAR slice | Decoded lines with the original prefixes; no transport wrapper |
| Source contains literal `\n` or a `content` key | Preserve that source text; decode no second layer |
| Empty string content | Existing empty-body presentation |
| Malformed envelope or missing/non-string content | Existing fallback; renderer declines |
| Error result, including error with string content | Existing error body; renderer declines |
| Dedup status without content | Existing status presentation |
| Other tool returns a `content` field | Existing renderer selection |
| Explicit renderer override | Existing override behavior |
| History policy requires paging | Existing paged caption and detail actions |

### Acceptance criteria and tests

The proposed test file owns these checks. Test names state the failure each
check prevents. Use synthetic fixtures, never captured HAR credentials.

| Criterion | Named test | Required observation |
| --- | --- | --- |
| RFB-1-AC1 | `test_completed_read_preserves_partial_har_lines_without_transport_escapes` | A real service start/completion mounts decoded lines 150–152 exactly once. Parameterize archive on/off and normal/verbose display. No outer `content` key or transport escapes appear. Header KIND is JSON in both archive modes. |
| RFB-1-AC2 | `test_read_preserves_literal_source_text_without_second_decode` | The mounted body preserves whitespace, Unicode, markup, literal backslashes, and source text that itself is a valid content envelope. Parameterize archive on/off to prevent a second decode. |
| RFB-1-AC3 | `test_empty_read_never_reveals_transport_json` | An empty successful read mounts the existing empty presentation, with no wrapper or parse error. |
| RFB-1-AC4 | `test_unrecognized_read_results_keep_error_and_status_behavior` | Parameterized malformed, missing, non-string, error-plus-content, `success: false`, `failed: true`, and dedup results decline the new renderer and retain existing behavior. False-valued or missing `error` alone permits valid string content. |
| RFB-1-AC5 | `test_read_renderer_does_not_capture_other_tools` | Other FILE tools and JSON-returning tools keep their previous dispatch. |
| RFB-1-AC6 | `test_read_body_survives_density_changes_without_duplicate_lines` | Use decoded content longer than `DEFAULT_BODY_CLAMP`. Cycle each supported density and expand the completed panel in both archive modes. DEFAULT retains the decoded head and correct omission count; expanded content has no wrapper or second gutter. |
| RFB-1-AC7 | `test_read_completion_drops_late_raw_stream_lines` | Deliver a late chunk after completion; the decoded body remains installed with no appended transport line. |
| RFB-1-AC8 | `test_read_override_and_revert_preserve_user_control` | Force an existing renderer through the panel action, then revert. The override follows existing dispatch; revert restores decoded content. |
| RFB-1-AC9 | `test_read_presentation_preserves_archive_source_and_copy_contracts` | Original payload and stored archive bytes stay equal to the synthetic producer result. Non-archive copy returns decoded content; archive copy/export follow their existing source contract. |
| RFB-1-AC10 | `test_read_renderer_respects_history_capacity_and_paging` | The renderer mounts within the existing reservation. A forced capacity refusal and an already-paged result keep the existing fallback, with no retained uncharged widget. |
| RFB-1-AC11 | Physical terminal procedure | At 80×24 and 160×48, complete the synthetic HAR read through supported Textual dispatch. Inspect default, expanded, and verbose bodies for real line breaks, one source prefix, no wrapper, and no duplicate body. Record OS, terminal, skin, archive mode, revision, and captures. |

Use mounted Textual tests for AC1–AC10. A direct renderer test alone cannot
prove completion, replacement, resource handling, or archive behavior.

## Implementation order

The user authorized implementation on 2026-10-16. The tasks below record
implementation and verification; the review record retains its original scope.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result |
| --- | --- | --- | --- | --- | --- |
| RFB-T1 | AC1–AC10 | Approval | Record the mapped renderer and service baseline; add the scoped regression cases. | complete | Record existing failures and skips separately. Confirm the current HAR case exposes the wrapper. |
| RFB-T2 | AC1–AC10 | RFB-T1 | Add the read renderer, registry entry, original-envelope handoff, bounded widget registration, and decoded body copy. | complete | Run changed tests by exact node ID; each asserted behavior passes. |
| RFB-T3 | AC1–AC11 | RFB-T2 | Verify mapped checks and physical terminal presentation; record evidence and update the TUI skill. | complete | All acceptance criteria have passing evidence or explicit unresolved results. |

## Verification evidence

Implementation and the specified acceptance checks pass. The
[evidence report](read-file-body-verification/SUMMARY.md) records commands,
results, terminal captures, limits, and rejected harness attempts.

| Criterion | Result | Revision and environment | Procedure and evidence | Next action |
| --- | --- | --- | --- | --- |
| AC1–AC10 | passed | `99d80d78f1d` plus this change; Linux, Python 3.11.13 | 32 mounted cases and 430 mapped checks pass; see the evidence report. | None for these criteria. |
| AC11 | passed | Same source base plus this change; Linux, tmux 3.4, Textual | 16 producer-path terminal cases pass at both sizes, with archive bytes checked. See captures in the evidence directory. | None for the specified synthetic procedure. |

Use `scripts/run_tests.sh` with the new test file and
`tests/tui/test_tool_body_renderer_regression.py`,
`tests/tui/test_renderer_registry_streaming.py`, and
`tests/tui/test_invariants.py`. Also run
`tests/tui/test_tool_call_state_machine.py` and
`tests/tui/test_tool_call_lifecycle_regression.py` for the service handoff.
Do not run the whole TUI directory. Doc-only drafting skips test baselines.

## Rollout and recovery

This scope changes presentation only. It adds no deployment or durable-data
migration. Recovery removes the scoped renderer and its registrations, and
reverts the `read_file` completed-envelope handoff. Reverting only the
renderer can expose the wrapper through generic rendering with archives
disabled. Stored archive and model data require no conversion.

## Open decisions

None. Implementation and the specified acceptance checks pass. The evidence
report states the limits of synthetic and mounted-panel verification.

## Review record

Pass 1 found 2 HIGH and 1 MEDIUM issues. All three are fixed in this spec.
The fixes define the archive-disabled envelope handoff, a decoded local
payload for clamping, and the existing failure classifier as the owner.
No finding is rejected. The revised spec has 223 lines.

Pass 2 found 2 MEDIUM issues. Both are fixed: the spec permits the header
classification effect of retaining the envelope, and recovery also reverts
that handoff. No finding is rejected. The revised spec has 232 lines.

Pass 3 found zero HIGH, MEDIUM, or LOW issues. The spec is APPROVED.
The final spec has 238 lines. `git diff --check` passes.
Implementation and runtime checks remain unrun; this review changes no code.
Test baselines and test execution are skipped for this documentation-only
change. Skill and memory updates are skipped: all findings belong to this
spec, and no reusable facts outside source or history were found.

Implementation started on 2026-10-16 by explicit user instruction. The mapped
baseline runs through `scripts/run_tests.sh`; output: `/tmp/rfb-baseline.log`.
Unrelated streaming-effect edits remain outside this change.

Baseline: 430 passed, one warning, in 17.11 seconds. The first run was
interrupted at user request after 273 passes; it is not a passing baseline.
The corrected mounted regression fails in all four HAR cases before the fix
(`/tmp/rfb-red.log`). Renderer, registry, service handoff, and slot changes
are installed; scoped verification runs in `/tmp/rfb-targeted.log`.

Scoped tests pass. The mapped post-change run found one new ILMCP-1
invariant failure (459 passed, one warning). RFB-1 requires exact built-in
matching, so the renderer now declares the required exemption and reason.
The exact invariant test passes. Empty-content DEFAULT clamping now preserves
the empty message; its two density cases pass. These changes supersede the
first post-change evidence. Sixteen physical terminal cases pass; final
mapped verification and durable evidence remain in progress.

Final implementation evidence: 462 passed, one pre-existing warning, in
22.92 seconds. No tests are skipped or marked xfail. Sixteen terminal cases
pass through real producer dispatch and CLI completion, with proper turn
startup and mounted start panels. Archive cases verify the stored original
envelope. Static previews without an envelope keep their override fallback.
The TUI skill is updated, and `agents-links check` passes. See the evidence
report for rejected harness attempts and the complete acceptance mapping.
