# Tool results — Structured failure classification spec

**Status:** IMPLEMENTED
**Date:** 2026-10-10
**Branch base:** `feat/textual-migration`
**Source commit:** `437c263ea6948b85d438e1b9138ef40fd77e47af`
**Addresses:** Successful writes reported as tool errors; duplicated classifiers
**Test files:** `tests/agent/test_tool_result_classification.py`,
`tests/agent/test_display.py`, `tests/agent/test_tool_guardrails.py`,
`tests/run_agent/test_tool_call_guardrail_runtime.py`,
`tests/tui/test_transcript_capture.py`, `tests/tui/test_transcript_replay.py`
**Estimated tests:** 20 new test functions; 24 collected cases
**Owning reference:** `agent/tool_result_classification.py` owns shared result
classification. `tools/file_operations.py` owns file-result payloads.

---

## Summary

Hermes must report completed writes separately from post-write diagnostics.
One shared classifier must supply the display, executor, and guardrail fallback.
Structured failure fields must take precedence over text inside a result.
The change preserves terminal exit-code classification and memory-full tags.

## Scope and exclusions

The implementation changes classification helpers and their existing callers.
The implementation adds focused regression tests in the six listed files.
File-operation payloads, lint checks, language-server diagnostics, guardrail
thresholds, and the turn-end file verifier remain outside the scope.
Textual tool blocks and renderer contracts remain outside the scope.
No launcher, provider, retry, or Runpod changes belong in this spec.

[Output-history Spec A](2026-10-09-output-history-A-store-replay-spec.md)
owns archived tool sources, resolved classification, and recorded outcomes.
[Approved output-history Spec C](2026-10-09-output-history-C-navigation-sessions-spec.md)
owns cold navigation and session integration. OH-C1 uses the existing runtime
retry owner for eligible same-capture failures. Restored prior-capture entries
remain passive. TRC-3 verifies the recorded outcome without changing those
approved requirements or retry eligibility. Classification can proceed
independently; archive checks require A's capture/replay APIs. C's acceptance
must retain those checks. No historical metadata migration is proposed.

The truncated historical patch results do not establish their exact failure
cause. The spec covers reproducible classifier defects, without assigning a
cause to those two historical warnings.

## TRC-1 — Give structured results one classification owner

The shared owner must preserve completed-write semantics and inspect failure
fields at the payload root.

### Problem

`agent/display.py:1122–1152` defines `_detect_tool_failure`. Its generic branch
searches the first 500 characters, case-insensitively, for the quoted literals
`"error"` or `"failed"`, or an exact leading `Error`. A successful
write with nested lint errors receives ` [error]`. A successful patch with a
nested lint `status: "error"` can also receive ` [error]` when that field falls
within the preview window. Conversely, `{"success": false}`
does not match the heuristic and receives no failure tag.

`agent/tool_guardrails.py:186–218` duplicates the classifier. Unlike the display
classifier, its lines 197–198 use `file_mutation_result_landed` to accept
completed writes. Its docstring incorrectly says the implementations agree.

`agent/tool_result_classification.py:12–26` already owns landed-write detection.
`tools/file_operations.py:118–166` defines `WriteResult` and `PatchResult`.
`tools/file_operations.py:1029–1034` returns a completed write with nested lint
diagnostics. Lines 1125–1137 return a successful patch with separate diagnostics.
These diagnostics describe written content; they do not establish write failure.

The ownership decision follows the project conflict rule. A search of `tests/`
finds zero files naming `_detect_tool_failure`, one naming
`classify_tool_failure`, and one naming `file_mutation_result_landed`.
The guardrail pattern has the stronger direct test coverage, so its completed
write behavior wins. Blame also dates its landed-write exception to 2026-05-13,
later than the display heuristic dated 2026-02-22. The duplicate display body
must be removed. The existing shared classification module owns the replacement.

### Fix

Add `classify_tool_failure(tool_name: str, result: str | None)` to
`agent/tool_result_classification.py`. Preserve the `(bool, str)` return shape.
Use `utils.safe_json_loads`, the existing safe JSON parser, once per call.
Do not add a second parser or a new result schema.

Apply the following rules in order:

1. If `result` is `None`, return `(False, "")`.
2. For `terminal`, preserve the current exit-code rule exactly. A dictionary
   with a non-`None`, nonzero `exit_code` returns `(True, f" [exit {exit_code}]")`.
   All other terminal results return `(False, "")`. Do not apply generic rules.
3. For `memory`, retain ` [full]` when `success is False` and a string-valued
   root `error` contains `exceed the limit`. Guard the string type before testing
   membership so `error: null` cannot raise.
4. For a parsed dictionary, return `(True, " [error]")` when the root `error`
   is truthy, `success is False`, or `failed is True`.
5. For other dictionaries, return `(False, "")`. Nested diagnostics, output,
   diffs, and key names never determine tool failure. Root `error` values
   `null`, `false`, `0`, and `""` do not establish failure.
6. For malformed JSON or a parsed non-dictionary, retain the existing text
   fallback: inspect the first 500 characters for the quoted literals
   `"error"` or `"failed"` case-insensitively, or an exact leading `Error`.
   Return ` [error]` on a match; otherwise return `(False, "")`.

The rules do not infer failure from arbitrary root `status` strings, nested
`success` fields, or the words `error` and `failed` inside JSON values.
Only the listed fields are part of the structured failure rule.

Keep `file_mutation_result_landed` and `FILE_MUTATING_TOOL_NAMES` in their
existing module. The landed-write predicate and failure classifier answer
different questions. Do not replace landed-write detection with generic
classification in the turn-end verifier.

Replace the display classifier body with a thin wrapper around the shared
function. Preserve `_detect_tool_failure` as the existing import surface.
Replace the guardrail classifier body with an import of the shared function.
Preserve `agent.tool_guardrails.classify_tool_failure` for existing callers.
Remove the now-unused `file_mutation_result_landed` import from
`agent/tool_guardrails.py`; the shared module keeps defining it.
Remove the outdated duplicate-classifier docstring. Keep unrelated uses of
`safe_json_loads` in both modules.

The only new parsing failure behavior comes from the existing safe parser.
Do not add a silent exception handler. Existing silent catches in files touched
by implementation must be reported; unrelated cleanup stays outside the scope.

### Behavior table

The table defines classification outcomes, not whether diagnostics are resolved.

| Tool and result | Expected result |
|---|---|
| `write_file`, `{"bytes_written": 0, "lint": {"status": "error"}}` | `(False, "")`; an empty write completed |
| `patch`, `{"success": true, "diff": "\"error\""}` | `(False, "")` |
| `patch`, `{"success": true, "lsp_diagnostics": "ERROR"}` | `(False, "")` |
| Any non-terminal tool, `{"success": false}` | `(True, " [error]")` |
| Any non-terminal tool, `{"failed": true}` | `(True, " [error]")` |
| Any non-terminal tool, `{"success": true, "error": "write verification failed"}` | `(True, " [error]")`; root error wins |
| Any non-terminal tool, `{"error": null, "output": "\"failed\""}` | `(False, "")` |
| Any non-terminal tool, `{"nested": {"error": "diagnostic"}}` | `(False, "")` |
| Any non-terminal tool, root error after 500 characters | `(True, " [error]")`; parse the complete JSON |
| Any non-terminal tool, root `failed` equal to `false`, `0`, or a string | `(False, "")`, unless another root failure field applies |
| `terminal`, `{"exit_code": 0, "error": null, "output": "\"error\""}` | `(False, "")` |
| `terminal`, `{"exit_code": 2, "error": null}` | `(True, " [exit 2]")` |
| `terminal`, malformed JSON or missing `exit_code` | `(False, "")`; preserve current behavior |
| `memory`, `{"success": false, "error": "would exceed the limit"}` | `(True, " [full]")` |
| `memory`, `{"success": false, "error": null}` | `(True, " [error]")`; no exception |
| Non-terminal tool, `Error executing tool 'example': unavailable` | `(True, " [error]")`; preserve text fallback |
| Any tool, `None` | `(False, "")` |

### Tests (12 functions)

Add ten tests to `tests/agent/test_tool_result_classification.py`:

- `test_completed_write_keeps_lint_diagnostics_without_false_failure` — assert
  zero and positive byte counts with nested lint errors remain successful.
- `test_completed_patch_keeps_diff_and_diagnostics_without_false_failure` —
  assert nested lint errors remain successful, with the lint field inside the
  first 500 characters. Also assert diff text and language-server diagnostics
  remain successful.
- `test_explicit_failure_flags_prevent_false_success` — assert root
  `success: false` and `failed: true` fail, even with write evidence present.
- `test_root_error_wins_over_success_and_result_preview_length` — assert a
  truthy root error fails with `success: true`, including a key after 500 characters.
- `test_empty_root_errors_do_not_turn_success_into_failure` — assert each
  nonfailure value in the table remains successful without another failure flag.
- `test_nested_fields_and_nonboolean_failed_values_do_not_override_result` —
  assert nested errors and nonboolean `failed` values remain successful.
- `test_opaque_result_fallback_preserves_legacy_failure_tags` — assert malformed
  JSON, JSON lists, leading `Error`, and clean text retain the previous fallback.
- `test_terminal_exit_codes_preserve_command_failure_semantics` — assert zero,
  nonzero, missing, `null`, and malformed results follow the terminal table.
- `test_memory_full_tag_preserves_capacity_advice_without_null_error_crash` —
  assert the full tag and the null-error generic failure case.
- `test_missing_result_does_not_invent_tool_failure` — assert `None` succeeds.

Add two tests to `tests/agent/test_display.py`:

- `test_write_completion_does_not_claim_lint_error_is_write_failure` — call
  `get_cute_tool_message` with completed-write payloads and assert no ` [error]`.
- `test_patch_completion_reports_explicit_failure_without_error_text` — call
  `get_cute_tool_message` with `{"success": false}` and assert ` [error]`.

## TRC-2 — Keep executor and guardrail outcomes consistent

Production execution must use the same classification as standalone guardrails.

### Problem

`agent/tool_executor.py:304` classifies concurrent results through display.
Lines 452–457 pass that boolean as explicit `failed` to guardrails.
The sequential path repeats the pattern at lines 906–913.
`run_agent.py:3879–3892` forwards the explicit boolean unchanged.
`agent/tool_guardrails.py:292–293` calls its fallback only when `failed is None`.
The landed-write exception therefore cannot correct production false failures.
Repeated completed writes can produce false guardrail warnings.

### Fix

Keep executor call sites and the explicit `failed` override contract unchanged.
TRC-1 makes those existing calls use the shared owner through the display wrapper.
Do not add a second executor-specific exception or recompute `failed` in
`ToolCallGuardrailController.after_call`.
Do not suppress or remove lint and language-server diagnostics from tool results.
Do not change completion callbacks, ordering, or mutation-verifier behavior.

### Behavior table

The table covers guardrail decisions and persistent error warnings.

| Call | Expected |
|---|---|
| Repeated completed write or patch, nested diagnostics, sequential executor | No `Tool ... returned error` warning; no repeated-failure guidance |
| Same results, concurrent executor | Same classification; preserve result order |
| Repeated `{"success": false}` result, either executor | Error warning; repeated-failure guidance at the existing threshold |
| Completed mutation, standalone controller, omitted `failed` | Use shared classification; no failure count |
| Completed mutation, controller, explicit `failed=True` | Honor caller override and count failure |
| Failure result, controller, explicit `failed=False` | Honor caller override and clear the failure streak |

### Tests (6 functions; 10 collected cases)

Add two unparameterized tests to `tests/agent/test_tool_guardrails.py`:

- `test_shared_classifier_keeps_display_and_guardrail_failure_tags_equal` —
  compare shared, display, and guardrail results for every TRC-1 table row.
- `test_explicit_failed_override_preserves_controller_caller_authority` —
  assert explicit true counts a completed mutation as failed; explicit false
  resets that streak; omitted `failed` uses the shared classification.

Add four tests to `tests/run_agent/test_tool_call_guardrail_runtime.py`.
Parameterize each test over `write_file` and `patch`, for eight collected cases.
Use existing `_make_agent`, `_mock_tool_call`, and mocked tool handlers.
Use synthetic file paths and `caplog` for `agent.tool_executor` warnings.

- `test_sequential_completed_mutation_diagnostics_do_not_trigger_guardrails` —
  execute repeated identical calls beyond the warning threshold. Assert exact
  result preservation, no failure guidance, and no error warning.
- `test_concurrent_completed_mutation_diagnostics_do_not_trigger_guardrails` —
  assert the same conditions and preserve tool-call result ordering.
- `test_sequential_explicit_mutation_failure_still_triggers_recovery_guidance` —
  return `{"success": false}` repeatedly. Assert error warnings and the existing
  repeated-exact-failure guidance.
- `test_concurrent_explicit_mutation_failure_still_triggers_recovery_guidance` —
  assert the same failure classification and guidance after the existing threshold.

## TRC-3 — Record corrected outcomes without reclassifying earlier history

The archive boundary must preserve outcomes used by OH-C1 navigation.

### Problem

`hermes_cli/tui/services/tools.py:1814` selects DONE or ERROR from `is_error`.
Lines 1870–1878 archive that phase and the success/error outcome.
`hermes_cli/tui/services/transcript.py:733–741` stores metadata and raw results
separately. Correcting execution classification therefore changes newly
captured outcomes. A replay path that reclassifies old payloads would also
change historical behavior without an approved migration.

### Fix

The completion boolean is currently `_is_tool_error`, computed TUI-locally in
`cli.py:_on_tool_complete_body` (lines 12631-12638; it checks only root
`error` and `success`). Replace that computation with the shared
`classify_tool_failure(tool_name, function_result)` boolean and forward it
unchanged through the existing `is_error` kwarg at the call sites
(cli.py:12654, 12675, 12917). Do not add a classifier call inside
`ToolRenderingService.complete_tool_call`; the internal retry completion at
`hermes_cli/tui/services/tools.py:2029` already passes an explicit
`is_error=True`. The shared boolean replaces the TUI-local heuristic for every
newly accepted completion, not only file mutations. Archive
`phase="DONE", outcome="success"` for a completed mutation with nested lint
diagnostics. Archive `phase="ERROR", outcome="error"` for an explicit mutation
failure. Retain the original result and all lint/language-server diagnostic
text.

Historical replay must use each selected immutable revision's recorded phase
and outcome. Do not call the new classifier to reinterpret archived payloads.
Do not rewrite older records whose original outcome came from the old heuristic.
Such records retain their recorded outcome; correcting history requires a
separate migration request.

OH-C1 and the runtime retry owner retain authority over same-capture retry.
Changing the classifier must not add retry eligibility from a nested diagnostic.
Across app restarts, both successful and failed historical entries remain
passive. Keep attempt IDs, source selection, and session-generation checks
unchanged. This issue adds integration tests, not a new replay or retry rule.

### Behavior table

The archive records new outcomes and preserves earlier outcomes.

| Entry | Required outcome | Retry boundary |
| --- | --- | --- |
| New completed write/patch with nested lint error | DONE / success; diagnostics retained | No failure inferred from lint |
| New explicit failed write/patch | ERROR / error; raw result retained | Existing runtime owner decides eligibility |
| New terminal completion with nonzero exit_code | ERROR / error; exit code retained in metadata | Existing runtime owner decides eligibility |
| Earlier record tagged ERROR by the old heuristic | Recorded ERROR / error remains | No reclassification or migration |
| Prior-capture replay after restart | Recorded phase and outcome remain | Passive; no runtime retry |

### Tests (2 new functions; 2 collected cases)

Use the existing capture and replay fixtures. The capture test adds fixture
wiring that drives the real `ToolRenderingService.complete_tool_call` against
the real `TranscriptService` from `make_capture`; existing fixtures call
`TranscriptService.tool_complete` directly with caller-supplied metadata and
cannot assert on archived phase, outcome, or attempt identity. Cover payload
rows with table-driven assertions inside each named test.

- `test_mutation_archive_records_execution_outcome_without_losing_diagnostics`
  in `tests/tui/test_transcript_capture.py` — use successful write and patch
  payloads with nested lint errors, plus explicit failure payloads. Derive the
  boolean through the production classifier and pass it through the real tool
  completion owner. Assert archived DONE/success or ERROR/error metadata,
  unchanged raw result bytes, retained diagnostics, and unchanged attempt ID.
- `test_historical_mutation_outcomes_do_not_reclassify_or_enable_retry`
  in `tests/tui/test_transcript_replay.py` — reopen archived records containing
  DONE/success, explicit ERROR/error, and an older false ERROR/error record.
  Spy on the shared classifier and assert replay never calls it. Assert the
  recorded outcomes remain unchanged, prior-capture entries have passive
  actions, and replay starts no live tool, retry, or plan update.

## Implementation order

Implement the owner before verifying its production callers.

1. Record the baseline with `scripts/run_tests.sh` before changing code.
2. Add the TRC-1 shared function and delegating import surfaces.
3. Add the TRC-1 and TRC-2 tests. Preserve the existing landed-write tests.
   Add TRC-3 archive capture/replay checks without changing A/C ownership.
4. Run `scripts/run_tests.sh tests/agent/test_tool_result_classification.py::test_completed_write_keeps_lint_diagnostics_without_false_failure`.
5. Run `scripts/run_tests.sh` once for the final verification pass.
6. If the full suite cannot run, use the six listed test files as the focused
   subset. Name the omitted tests and explain the environment blocker.
7. Report baseline failures, skipped tests, and any unavailable suite coverage.
   If a new failure remains, stop according to the project's testing rules.

No tests run during spec drafting. Implementation requires explicit user approval.

## Test file layout

The additions use pure payload fixtures and existing runtime mocks.

```text
tests/agent/test_tool_result_classification.py        10 functions, 10 cases
tests/agent/test_display.py                            2 functions,  2 cases
tests/agent/test_tool_guardrails.py                    2 functions,  2 cases
tests/run_agent/test_tool_call_guardrail_runtime.py    4 functions,  8 cases
tests/tui/test_transcript_capture.py                   1 function,   1 case
tests/tui/test_transcript_replay.py                    1 function,   1 case
Total                                               20 functions, 24 cases
```

## Acceptance criteria

The implementation is complete when the following checks pass.

- Display, executor, and standalone guardrails use one shared classification owner.
- Successful writes retain diagnostics without false failure tags or guidance.
- Root failure fields trigger error classification regardless of payload length.
- Terminal exit-code tags, memory-full tags, and opaque text fallback remain stable.
- Explicit guardrail `failed` overrides retain their existing authority.
- New archive outcomes match execution; earlier recorded outcomes remain unchanged.
- Prior-capture history remains passive under OH-C1's existing retry boundary.
- The focused tests pass, and the final suite introduces no baseline-relative failures.

## Implementation verification — 2026-10-10

TRC-1 through TRC-3 are implemented on `feat/textual-migration`.
The shared classifier supplies display, executor, guardrails, and accepted
CLI completions. The CLI summary also receives the root terminal exit code
to preserve the TRC-3 archive metadata requirement. No terminal body parser,
retry owner, historical outcome, or file-result payload changes.

Scoped baseline: 114 passed. Added all 20 named functions, 24 collected cases.
Final verification: 138 classification tests plus 36 safety-guard tests pass
with one worker in 20.88s; no skipped or xfailed tests. The named write test
and both archive integration tests pass individually. Discovery found one
duplicate-capture fixture error and one missing terminal summary field; both
are fixed. Raw diagnostics, attempts, outcomes, ordering, and passive restart
replay are checked through the real production completion/archive owners.

The broad non-TUI baseline was interrupted by desktop logout and reboot.
The checkout lacked the live-system guard expected by signal-all canary tests.
The guard is restored and checked before scoped verification. The sender of
the desktop SIGTERM remains unverified. Volatile broad-suite failure logs
were lost; no broad final run or baseline-relative broad result is claimed.
Omitted coverage: all tests outside the six scope files and guard self-tests,
including the remaining Textual tree, integration, and end-to-end tests.
See the handover and persistent logs in `~/.hermes/trc-verification/`.
Existing pass-only exception handlers are inventoried there and remain
unchanged outside the replaced classification block.
