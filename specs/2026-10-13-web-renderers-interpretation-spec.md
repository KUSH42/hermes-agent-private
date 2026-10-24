# Web renderers — deterministic interpretation

**Status:** APPROVED
**Implementation:** complete
**Acceptance:** passed
**Date:** 2026-10-13
**Branch base:** `feat/textual-migration`
**Source revision:** `9bd8ee4da3e`
**Addresses:** WR-I1, WR-I2
**Test file:** `tests/tui/test_web_interpretation.py`
**Estimated tests:** 17
**Plan:** [2026-10-13-web-renderers-plan.md](2026-10-13-web-renderers-plan.md)

## Summary

Provide one display interpretation for search and extraction. Preserve
malformed data and raw inspection without changing producer schemas.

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

## WR-I1 — Normalize complete results once

### Problem

`content_classifier.py:133–155` recognizes only nonempty groups and calls
extraction SEARCH. `body_renderers/search.py:135–195` skips malformed entries
and returns after the first search group. Independent parsing loses sources.
The affected files are under `hermes_cli/tui/`.

### Fix

Add `hermes_cli/tui/web_result_model.py` as the display interpretation owner.
Export `interpret_web_result(tool_name, output_raw)`. Return `None` for an
unrecognized tool or envelope. Return an immutable recognized result for
`web_search` or `web_extract`, including empty lists.

Use frozen dataclasses and tuples for groups, entries, and disclosures.
Store each entry's original one-based ordinal and group identity. Store
validated optional strings without coercion. Store the exact URL separately
from its display text. Do not store a second copy of the raw payload.
The caller retains `ToolPayload.output_raw` or the completion's raw result.

Parse complete JSON with `json.loads`. Validate every container before field
access. Apply W-2, W-3, W-6, S-3, S-4, E-2, E-4, and E-5 from the owner.
The model owns fallback labels and disclosure strings. Consumers import
those definitions instead of repeating the rules.

Evaluate both search groups independently. Preserve malformed entry slots.
For a malformed field, apply its absent-field behavior and record its exact
field name. Missing and null optional fields produce no disclosure.
Description precedence uses a nonblank valid description, then a valid
snippet. Collapse snippet whitespace only in the display value.
Preserve page content whitespace, including blank lines and indentation.

Expose derived result count, page-error count, and validated URL targets on
the recognized result. Compute counts before display truncation. A page with
both a policy block and an error contributes one page error. Malformed data
contributes disclosures, not inferred page errors.

### Behavior table

The owner defines the cases below; this table names the implementation path.

| Input | Model result |
| --- | --- |
| Search object with one or two list groups | Recognized search, including empty groups |
| Valid group beside malformed group | Valid entries plus malformed-group disclosure |
| Neither search group is a list | `None`; preserve existing plain fallback |
| Extraction object with list `results` | Recognized pages, including empty lists |
| Non-object entry | Ordinal slot with `Unrecognized result` |
| Wrong field type | Absent-field behavior plus field disclosure |
| Valid policy object | Policy block and one page error |
| Wrong policy shape | Disclosure without a policy block |
| Malformed JSON, wrong envelope, or another tool | `None` |

### Acceptance criteria

With the synthetic inputs in the behavior table, call
`interpret_web_result` through its exported interface. Assert exact group
order, ordinals, fallback values, disclosures, and counts. Any exception,
lost entry, invented data, or altered input fails. Run on the project Python
environment. Record output in the plan's interpretation evidence report.

### Tests (10)

- `test_search_preserves_provider_order_for_source_choice` — reversed
  `position` values retain list order because provider order is user data.
- `test_search_keeps_web_and_news_sources_visible` — both groups survive,
  including one or two empty groups, so sources remain discoverable.
- `test_search_mixed_group_types_preserve_valid_sources` — absent, null,
  and malformed siblings cannot erase a valid group.
- `test_wrong_envelopes_do_not_invent_zero_counts` — invalid envelopes,
  scalar JSON, and neither-list search inputs return `None`.
- `test_missing_fields_do_not_invent_source_data` — parameterize missing,
  null, blank, and wrong-type fields; verify title and snippet precedence.
- `test_malformed_results_remain_inspectable` — malformed entries retain
  ordinals and exact field disclosures instead of disappearing.
- `test_extraction_preserves_readable_page_content` — multiline content,
  Markdown markers, and code indentation retain exact display values.
- `test_blocked_page_is_not_reported_as_empty_success` — producer-shaped
  policy metadata creates a block without requiring an error string.
- `test_malformed_policy_does_not_invent_a_block` — parameterize invalid
  policy shapes and extra metadata; verify E-5 without coercion.
- `test_web_compact_counts_describe_returned_data` — count malformed entry
  slots and deduplicate each page's error and policy status.

## WR-I2 — Keep tool text literal and URL targets safe

### Problem

`body_renderers/streaming.py:552–557` links any URL beginning with `http`.
`WebRenderer.render_stream_line` at line 732 decodes ANSI tool output.
`io_boundary.py:120–165` accepts broader schemes and canonicalizes targets.
Those policies do not establish W-4 or W-5 for web data.

### Fix

Export `web_link_target(value)` from `web_result_model.py`. Return the exact
supplied string only when W-5 succeeds. Check Unicode category `Cc` before
URL parsing. Catch parser `ValueError` as invalid input. Return `None` for
other values. Use this predicate for body links and result URL actions.
Do not narrow the generic `io_boundary` policy for unrelated tools.

For display strings, add `literal_web_text` in the same module. Keep normal
characters, newlines, and tabs. Replace each other `Cc` character with a
visible `\uNNNN` escape. Preserve raw strings elsewhere. Use Rich `Text`
with `Style(link=target)`; never interpolate data into markup or style text.
Terminal command sequences become inert visible text because their control
characters are escaped. No ANSI parsing belongs in either web tool path.

Construct summaries and fallback widgets as literal `Text` too. For an
unrecognized web envelope, keep the plain fallback semantics while applying
literal display escaping. Retain the untouched result for raw inspection.

### Behavior table

URL validity always comes from W-5, without trimming or rewriting targets.

| Supplied URL | Actionable target |
| --- | --- |
| `https://example.com/a path` | Exact supplied string |
| Uppercase HTTP scheme with a hostname | Exact supplied string |
| Non-HTTP scheme or missing hostname | None; literal display |
| Invalid bracketed hostname | None; literal display |
| Any `Cc` character, including newline or DEL | None; escaped display |

### Acceptance criteria

Pass the table inputs and markup/OSC/CSI strings through the exported model
functions. Assert exact accepted targets and no links for invalid inputs.
Inspect Rich spans through the renderer tests in WR-S and WR-E. No
source-provided markup or control sequence can create interface styles.
Any active injected span or rewritten target fails. Record deterministic
results in interpretation evidence; PTY checks belong to WR-L.

### Tests (7)

- `test_http_targets_preserve_exact_source_urls` — safe targets retain spaces,
  case, query strings, and fragments because links refer to supplied sources.
- `test_non_http_targets_cannot_trigger_source_actions` — reject other schemes.
- `test_missing_hosts_cannot_trigger_source_actions` — reject hostless URLs.
- `test_url_parse_failures_remain_literal` — malformed brackets do not throw.
- `test_control_character_urls_cannot_trigger_source_actions` — parameterize
  all `Cc` characters so parser normalization cannot bypass validation.
- `test_web_text_cannot_inject_markup_or_terminal_commands` — escape command
  controls and retain markup characters as text without losing raw data.
- `test_web_content_keeps_paragraphs_and_tabs` — safety conversion preserves
  layout characters needed to read returned content.

## Implementation order

1. Implement WR-I1 before any renderer consumer.
2. Implement WR-I2 before links or URL actions use the model.

## Implementation evidence

WR-I1 and WR-I2 are complete. All 17 named test functions pass individually;
all 143 parametrized cases also pass in the plan's combined verification run.
Three new exception-comment invariant failures are corrected and pass
individually. Five pre-existing regression failures remain unchanged.
See [interpretation evidence](hermes-agent/docs/reports/2026-10-13-web-renderers-interpretation.md).
This acceptance covers the model helpers only. Renderer integration and
terminal acceptance belong to the pending dependent specs. Status remains
APPROVED until the code and tests satisfy the project's merge gate.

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

Use `tests/tui/test_web_interpretation.py`. Group tests by the
issue IDs below. Parametrized cases count as one estimated test function.
Use `ToolPayload`, `types.SimpleNamespace`, and targeted mocks. Mount a
Textual widget only when the check needs density, wrapping, or lifecycle.
The test lists below contain 17 proposed test functions.
