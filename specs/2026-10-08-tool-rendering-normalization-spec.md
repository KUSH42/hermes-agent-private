# Tool rendering — Read forwarding and search pagination spec

**Status:** IMPLEMENTED
**Date:** 2026-10-08
**Branch base:** `feat/textual-migration`
**Addresses:** N1, N2
**Test file:** `tests/tui/test_tool_call_lifecycle_regression.py`, `tests/tui/test_tool_result_parse.py`
**Estimated tests:** 5

## Summary

Read forwarding and search pagination closes the bounded issues below. Deferred work has explicit blockers.
An approved header covers only the included fixes, not deferred policy choices.

## Scope and evidence

Stage 4 is specification work only. Implementation requires a separate user
message. Source references use repository HEAD `10bfb2a8546`. Stage 1–3 notes
under `docs/reports/` own observations and their execution limits. Physical
appearance and real tool execution remain unverified.

Use `scripts/run_tests.sh` for the named owner files before and after an
implementation. Run a changed test by its exact node ID between those runs.
Never run the entire TUI directory. Include `test_invariants.py` for production
changes to tool rendering. Preserve baseline failures outside the selected
scope. Use synthetic data, temporary HOME/HERMES_HOME, and recording stubs.

The current renderer uses `build_widget`; the concept's `render` reference is
stale. Keep the concept and instruction files unchanged. The remediation
restriction remains active despite the historical Spec C status header.

## N1 — Forward successful read content into the started block

### Problem

`cli.py:12736–12745` excludes FILE from completion body forwarding.
Stage 1 records empty mounted read bodies in normal and verbose modes.
`FileRenderer` already exists; a new read renderer does not fix missing input.

### Fix

In `_on_tool_complete`, before the generic category branch, recognize successful
`read_file` results with a JSON object whose `content` value is a string.
Set `_result_lines` to that string's `splitlines()` result, including `[]` for
an empty string. Use the existing `_is_tool_error` decision. Apply this branch only when
`_was_streaming` is true and no diff body has already been selected.
If JSON decoding fails, or
content is absent or non-string, keep the previous forwarding behavior. Log
decoding failures at debug level with a traceback. Do not forward the envelope
as file content. Do not alter terminal or execute_code live-stream handling.
`tools/file_tools.py` owns the read wire format; cite that owner in the branch.
Replace the touched enclosing `except Exception: pass` at `cli.py:12775–12776`
with a debug log including `exc_info=True`. The existing silent catch is an
error-handling gap in this changed block.
No producer, schema, KIND vocabulary, registry, or density change is included.

### Behavior table

The table defines completion forwarding after a real start callback.

| Result | Expected forwarding |
| --- | --- |
| Success with two content lines | Both lines, normal and verbose |
| Success with empty content | Empty list |
| Error or missing/non-string content | Previous behavior |
| Terminal that streams live | No repeated completion body |

### Tests (3)

Add `test_started_read_keeps_content_available_for_inspection`, parameterized
for normal and verbose display, asserting forwarded lines and mounted content.
Add `test_empty_read_does_not_expose_its_transport_envelope`, asserting `[]` and
no raw JSON in the mounted body. Add
`test_invalid_read_envelope_preserves_existing_error_behavior`, parameterized
for malformed JSON, missing content, non-string content, and an error result.
Assert no envelope is forwarded as read content and errors remain errors.
Keep the existing live-terminal nonduplication regression green.

## N2 — Preserve search pagination metadata through summary dispatch

### Problem

`tool_result_parse.py:1238–1244` discards `_strip_truncation_hint`'s offset.
`search_result_v4:663` parses again after metadata has already disappeared.
Stage 1 records offset 50 without a truncation chip or load-next action.

### Fix

Determine the category before cleaning the context. Compare against the
existing `ToolCategory.SEARCH` enum. For SEARCH, pass the
original context to `search_result_v4`. That parser remains the single owner
of trailer cleaning and offset extraction through `_strip_truncation_hint`.
Other categories retain current cleaning. Do not change the producer result.
Preserve the existing pagination action kind and payload. Describe the status
chip as truncation, not as a count of remaining matches: use `truncated` with
status/warning styling. Offset is a cursor, not a remaining-result count.
This fix restores action availability; actual pagination dispatch is excluded.

### Behavior table

The table distinguishes metadata from runtime execution.

| Search input | Expected summary |
| --- | --- |
| Recorded 55-hit envelope plus offset=50 hint | 55 matches, truncation chip, retry action payload `50` |
| Same envelope without hint | Existing count; no pagination action |
| Non-search result with matching hint | Existing cleaned-summary behavior |

### Tests (2)

Add `test_search_dispatch_keeps_next_page_available`, parameterized for hint
present/absent, through public `parse`, asserting count, chip, and payload.
Add `test_non_search_dispatch_keeps_trailer_out_of_summary`, asserting the
existing non-search cleaning behavior. Do not test only `search_result_v4`.

## Deferred scope and policy blockers

Read summary/copy still describe envelope bytes. Recommend returned-content
UTF-8 bytes and decoded-content copy; choosing whole-file size instead requires
user approval. Files/count/empty search bodies need a separate mode-aware
contract. Recommend file rows, count rows, and a no-results message respectively.
Those choices are not included or approved. Truncated search body recognition
also remains open; summary repair alone does not repair the mounted body.
Static verbose completion without a start calls an absent app facade; keep
that secondary path deferred until its supported lifecycle is decided.

The October 6 envelope draft remains DRAFT. Its producer mutation and new read
renderer are not adopted. Stage 1 shows forwarding must be repaired first and
that exact empty search is TEXT. Neither draft approves the other.

## Implementation order and verification

Implement N1, then independent N2. Use existing callback probes as fixture
references; preserve real callbacks and mounted bodies. Run the two named
owner files and `tests/tui/test_invariants.py` before and after implementation.
Estimated tests count named functions, not parameterized cases.

## Review record

Current-session review: one HIGH issue (the touched forwarding catch silently
discards failures), one MEDIUM issue (start/diff gate), and one LOW issue
(test function count). Fixed all three above. Zero remaining included-scope
issues. Deferred policies remain outside this approved scope.
No production changes or tests run during review.
