# Terminal — Empty result parsing spec

**Status:** IMPLEMENTED
**Date:** 2026-10-10
**Branch base:** `feat/textual-migration`
**Source revision:** `437c263ea6948b85d438e1b9138ef40fd77e47af`
**Addresses:** TERM-PARSE-1 through TERM-PARSE-3
**Test files:** `tests/tui/test_term_completion_fallback.py`,
`tests/tui/test_transcript_capture.py`, `tests/tui/test_transcript_replay.py`,
`tests/tui/test_transcript_copy.py`
**Estimated tests:** 12 new test functions; parameter cases listed below

---

## Summary

Hermes must accept a valid terminal result with no display text without
reporting a parsing failure. Invalid result shapes must return a controlled
failure value. The completion callback must finish the tool call in both cases.

## Scope and owners

The parser owner is `cli.py::_parse_terminal_result`. Its immediate caller is
`HermesCLI._on_tool_complete_body`. The terminal result producer is
`tools/terminal_tool.py:2306`. The completion consumer is
`ToolRenderingService.complete_tool_call` in `hermes_cli/tui/services/tools.py:1765`.
The existing suffix owner is
`hermes_cli/tui/guardrail_signal.py::_GUARDRAIL_SUFFIX_RE`.

This change repairs completion payload parsing. Under `docs/concept.md`, the
change introduces no PHASE, KIND, or DENSITY values. Parsing failure must not
change the tool's execution outcome. Existing exit-code classification owns
DONE versus ERR. The concept document remains unchanged.

The scope excludes tool execution, terminal retries, body renderer selection,
`_parse_execute_code_result`, and the unsupported Ink trees. The separate
tool-result classification spec owns changes to execution error detection.

[Output-history Spec A](2026-10-09-output-history-A-store-replay-spec.md)
owns tool stream/result sources and final display selection.
[Approved output-history Spec C](2026-10-09-output-history-C-navigation-sessions-spec.md)
owns archive navigation, source copy, details, and session integration.
TERM-PARSE-3 verifies their integration without changing either approved spec.
The parser fix can proceed independently. Archive acceptance requires A's
capture APIs; C's complete navigation/session implementation is not a
prerequisite for the parser fix. C's acceptance must retain these regressions.

The October 9 log omits the four returned payloads. Empty valid results can
produce the observed warning, but the draft does not claim that all four
warnings have that cause.

---

## TERM-PARSE-1 — Separate empty output from malformed payloads

### Problem

`cli.py:545–571` returns `None` for both valid empty output and invalid JSON.
At `cli.py:12896–12902`, the callback reports any nonblank result whose parsed
value is `None` as a parsing failure. A successful result with `output: ""`
and `error: null` therefore produces a false warning.

After JSON decoding, the helper calls `.get()` and `.rstrip()` without type
checks. Non-object JSON or non-string text fields can raise outside the
helper's exception block. The caller then logs only a debug message.

### Fix

Keep the signature `list[str] | None`. Define its results precisely:

- Return a list of lines for a valid object with visible text.
- Return `[]` for a valid object with no visible text.
- Return `None` for malformed JSON, non-object JSON, or invalid text fields.

Strip the suffix with the existing regex before decoding. Import the regex
outside the decode exception block. Catch `json.JSONDecodeError` only.
Document that invalid JSON intentionally returns a sentinel because the
completion caller owns the warning.

Require a decoded dictionary. For `output` and `error`, accept a string,
`null`, or a missing key. Treat `null` and missing keys as empty strings.
Reject every other type, including false values such as `0`, `false`, or `[]`.
Ignore additional fields; the producer owns their interpretation. An empty
dictionary remains a valid empty display payload for compatibility.

Preserve the existing text transformation: apply `.rstrip()` to each text
field, append a newline before a nonempty error field, and use `.splitlines()`.
If the combined string contains only whitespace, return `[]`. Preserve
existing leading blank lines, including the error-only case.

### Behavior table

The following cases define the parser contract.

| Decoded result or raw input | Expected parser result |
| --- | --- |
| `{"output":"alpha\nbeta","error":null}` | `["alpha", "beta"]` |
| `{"output":"","error":null,"exit_code":0}` | `[]` |
| `{"output":" \n\t","error":""}` | `[]` |
| `{"exit_code":0}` or `{}` | `[]` |
| `{"output":null,"error":null}` | `[]` |
| `{"output":"alpha","error":"failure","exit_code":1}` | `["alpha", "failure"]` |
| `{"output":"","error":"failure"}` | `["", "failure"]` |
| Valid empty object plus a recognized guardrail suffix | `[]` |
| Truncated JSON, blank raw input, or whitespace-only raw input | `None` |
| JSON `null`, array, string, number, or boolean | `None` |
| Object with a non-string, non-null `output` or `error` | `None` |

### Tests (6 new functions)

Add these tests to `TestHelperBehavior`. Use parameterization for listed cases.

- `test_empty_terminal_payload_is_valid_without_display_lines` — assert `[]`
  for empty output, whitespace output, null fields, missing fields, and `{}`.
- `test_empty_terminal_payload_with_guardrail_suffix_is_still_valid` — use a
  suffix accepted by the regex owner and assert `[]`.
- `test_malformed_terminal_json_cannot_be_rendered` — assert `None` for blank,
  whitespace-only, and truncated JSON input.
- `test_non_object_terminal_json_cannot_break_completion` — assert `None`
  without raising for null, array, string, number, and boolean payloads.
- `test_invalid_terminal_text_fields_cannot_break_completion` — parameterize
  both fields with integer, boolean, array, and object values; assert `None`.
- `test_terminal_error_only_text_preserves_existing_line_layout` — assert
  `["", "failure"]` for an error-only result.

Keep the existing output, output-plus-error, and suffix tests unchanged.

---

## TERM-PARSE-2 — Preserve completion and log only malformed results

### Problem

`cli.py:12895–12902` uses the parser's ambiguous sentinel to issue warnings.
The completion callback forwards parsed lines to the service. The service
already treats an empty list as no lines to append at
`hermes_cli/tui/services/tools.py:1065`.

### Fix

Keep the existing `not _stream_fired_live` gate and warning condition.
With TERM-PARSE-1, `[]` must bypass the warning and be forwarded as
`result_lines=[]`. For malformed nonblank results, `None` must emit exactly
one existing `terminal result parse failed for %s` warning and be forwarded
as `result_lines=None`.

Keep blank raw results silent, matching the existing `.strip()` condition.
Never include raw payload text in the warning. Preserve exactly one scheduled
`complete_tool_call` call, the original raw result, and its existing
`is_error`, summary, duration, and attempt values.

If live output fired, do not call the parser. Pass `result_lines=None` so
completion does not append a duplicate body. Do not change the completion
service or introduce a separate UI error for parsing failure.

### Behavior table

The callback applies these rules to streaming terminal calls.

| Live lines fired | Payload | Warning | Forwarded `result_lines` |
| --- | --- | --- | --- |
| No | Valid visible output | None | Parsed lines |
| No | Valid empty output | None | `[]` |
| No | Malformed nonblank payload | Exactly one parse warning | `None` |
| No | Blank raw payload | None | `None` |
| Yes | Any payload | No parse warning | `None`; parser not called |

### Tests (3 new functions)

Add `TestCompletionWarnings` in the existing test file. Use a minimal
`HermesCLI.__new__` instance and a mocked `_hermes_app`, following the callback
fixtures in `tests/tui/test_tool_call_lifecycle_regression.py:160`.
Set the active streaming tool ID and `_stream_lines_emitted` explicitly.
Capture scheduled calls through the mock's `call_from_thread` callback.
Use `caplog` for the warning assertions. Do not substitute an AST-only test
for invoking the production callback.

- `test_empty_terminal_completion_does_not_report_parse_failure` — invoke
  completion with a valid empty result and zero live lines. Assert no parse
  warning, exactly one completion call, `result_lines=[]`, and unchanged
  execution outcome and raw result.
- `test_malformed_terminal_completion_warns_without_losing_completion` —
  parameterize invalid JSON, non-object JSON, invalid field types, and blank
  raw input. Assert exactly one completion call and `result_lines=None`.
  Assert one parse warning for nonblank input and none for blank input.
- `test_live_terminal_completion_does_not_duplicate_output` — set a positive
  emitted-line count and spy on the parser. Assert the parser is not called,
  no parse warning appears, and completion forwards `result_lines=None` once.

---

## TERM-PARSE-3 — Preserve archive sources when empty output seals a projection

This issue verifies the completion boundary used by OH-C2 copy and details.

### Problem

`hermes_cli/tui/services/tools.py:1870–1878` forwards `result_lines` and a
`use_stream` flag to archive capture. An empty list makes that flag false.
`hermes_cli/tui/services/transcript.py:733–766` distinguishes an explicit
display projection from stream/raw-result fallback. Changing `None` to `[]`
therefore changes archived display selection, not only the warning.

Without an archive regression, a valid empty terminal result could replay its
JSON envelope or lose its retained source. OH-C2 must copy its owned source,
even when the tool widget is unloaded.

### Fix

Use the existing capture behavior. For valid empty output with no live lines,
forward the original raw result, `display_lines=[]`, and `use_stream=False`.
The archive must seal an empty display projection while retaining the complete
raw final-result source. Normal display replay must show no JSON envelope.
Raw-source inspection must still read the unchanged JSON envelope.

Keep stream and final-result source IDs distinct. Preserve existing stream-copy
selection and source cursors. Do not add a copy-specific empty-output rule.
OH-C2's source-selection owner decides copy content; an empty stream-copy
source contributes zero characters. A display-projection copy also contributes
zero body characters. Neither action substitutes the raw result envelope.

For a live-streamed call, retain `result_lines=None` and the existing stream
selection path. For malformed output, retain the existing fallback and warning.
Do not rewrite earlier archive revisions or change navigation/session ownership.
No archive schema, capture-service, or copy-service change is proposed here.
If a regression reveals a separate archive defect, report it under its A/C
owner before expanding this parser implementation.

### Behavior table

The archive uses these existing source-selection boundaries.

| Completion | Final display | Retained source and copy behavior |
| --- | --- | --- |
| Valid empty result, no live lines | Sealed empty projection | Original JSON retained; empty stream/projection copy contributes no body |
| Valid visible result, no live lines | Parsed lines | Original JSON retained; existing A/C copy selection preserved |
| Live lines fired | Existing selected stream projection | Stream and raw final result retained separately; no duplicate display |
| Malformed result | Existing fallback | Raw payload retained; no new source-selection rule |

### Tests (3 new functions)

Use `make_capture`, `entries`, and `finish` from
`tests/tui/test_transcript_capture.py`. Drain the real writer before archive
reads. Keep synthetic sources and temporary databases.

- `test_empty_terminal_capture_preserves_raw_source_without_display_json`
  in `test_transcript_capture.py` — feed the parser's `[]` through the real
  completion capture path. Assert an empty sealed projection, byte-for-byte
  raw-result preservation, distinct source IDs, and unchanged stream-copy
  selection. Spy on capture arguments to assert `use_stream=False`.
- `test_empty_terminal_replay_matches_the_completed_display`
  in `test_transcript_replay.py` — replay the committed empty-tool entry with
  `historical_factory`. Assert no JSON envelope in its displayed body and the
  recorded successful phase. Retain the existing streamed-result regression.
- `test_empty_terminal_copy_preserves_archive_source_selection`
  in `test_transcript_copy.py` — freeze display and tool source-copy plans for
  the empty entry with its widget unloaded. Assert zero body bytes from each
  owned empty source and no raw JSON substitution. Read the raw-result source
  separately and assert the complete original envelope remains available.

---

## Implementation order

Implement the parser contract before checking callback behavior.

1. Add the TERM-PARSE-1 helper tests and fix the parser.
2. Add TERM-PARSE-2 callback tests and retain the existing forwarding gate.
3. Add TERM-PARSE-3 archive regressions and verify capture, replay, and copy.
4. Verify the existing block rendering regression and targeted TUI checks.
5. Record verification evidence and update the TUI development skill with
   the `[]` versus `None` parser contract before marking this spec IMPLEMENTED.

The change can be reverted independently. No stored state or wire format
changes require migration. The classification spec is not a prerequisite.

## Test file layout and verification

The four test files own twelve new test functions.

```text
tests/tui/test_term_completion_fallback.py
  TestHelperBehavior: 6 new test functions
  TestCompletionWarnings: 3 new test functions
  Existing source-gate and mounted block regression: retained
tests/tui/test_transcript_capture.py: 1 new test function
tests/tui/test_transcript_replay.py: 1 new test function
tests/tui/test_transcript_copy.py: 1 new test function
```

For implementation, run the same targeted set before and after changes:

```bash
scripts/run_tests.sh tests/tui/test_term_completion_fallback.py tests/tui/test_tool_call_lifecycle_regression.py tests/tui/test_tool_call_state_machine.py tests/tui/test_transcript_capture.py tests/tui/test_transcript_replay.py tests/tui/test_transcript_copy.py tests/tui/test_invariants.py
```

Between those runs, verify the individual warning regression:

```bash
scripts/run_tests.sh tests/tui/test_term_completion_fallback.py::TestCompletionWarnings::test_empty_terminal_completion_does_not_report_parse_failure
```

Do not run the whole `tests/tui/` tree. The targeted set follows the project
TUI testing exception. Tests are proposed here; none run during drafting.

## Implementation evidence

TERM-PARSE-1 through TERM-PARSE-3 pass on `feat/textual-migration`.
The user approved the A/C archive-owner fix on 2026-10-10 after regression
checks found that source-copy selected raw final JSON instead of `stream-copy`.
`hermes_state.py::SessionDB.transcript_freeze_copy_plan` now prefers the recorded
`stream-copy` source, with the existing display-source fallback for other entries.
No capture schema, stored source, or earlier archive revision changes.

Baseline: 412 tests pass in the specified targeted set; 6 archive store tests
pass separately before the archive-owner change. The individual warning test
passes. Six focused checks pass after fixture corrections and the owner fix.
Final verification: 459 tests pass in 14.22 seconds, with no skips or expected
failures, using the specified targeted set plus `test_transcript_store.py`.
The implementation adds the 12 specified test functions and one source-selection
regression. The full TUI tree is excluded by the project testing rule.

Evidence: `/home/xush/.hermes/term-parse-verification/final.log` and
`hermes-agent/docs/terminal-result-parsing.md`. Existing silent exception catches
in `cli.py` and `hermes_state.py` remain outside the changed blocks.
