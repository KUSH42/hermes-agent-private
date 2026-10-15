# Web renderers — page bodies and errors

**Status:** APPROVED
**Implementation:** complete
**Acceptance:** partial
**Date:** 2026-10-13
**Branch base:** `feat/textual-migration`
**Source revision:** `9bd8ee4da3e`
**Addresses:** WR-E1, WR-E2
**Test file:** `tests/tui/test_web_extraction.py`
**Estimated tests:** 12
**Plan:** [2026-10-13-web-renderers-plan.md](2026-10-13-web-renderers-plan.md)

## Summary

Show returned page content with paragraphs, indentation, and page identity.
Keep page errors visible without changing whole-call state.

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

## WR-E1 — Render extraction as page sections

### Problem

`hermes_cli/tui/content_classifier.py:149–155` assigns extraction SEARCH.
`body_renderers/search.py:118–132` reduces a page to its first content line.
`body_renderers/streaming.py:734–749` pretty-prints extraction JSON instead
of rendering returned page bodies.

### Fix

Depend on WR-I. Add `WebExtractRenderer` in
`hermes_cli/tui/body_renderers/web_extract.py`. Use
`_kind_axis_keyed = False`, `kind = ResultKind.TEXT`,
`supports_streaming = False`, and `truncation_bias = "tail"`.
Accept only `web_extract` with a recognized model. Add no KIND axis value.
Registration and classifier integration belong to WR-L.

Build one page section per original entry. Show ordinal and title, URL,
content, error, policy label, and disclosures in that order. Use grammar
rules between sections. Preserve paragraphs, blank lines, indentation, and
Markdown markers as literal text. Do not run Markdown or ANSI rendering.
HERO provides the entire returned content through a scrollable log.

Use model-owned title and empty-state rules. A policy block shows
`Blocked by policy`. If content and error coexist, show both. For a malformed
entry, show its original ordinal with `Unrecognized result`.
`summary_line` returns `<N> pages · <M> page errors`, including zero errors.
The renderer must not write tool state or whole-call error fields.

Implement `copy_text()` to retain semantic body-copy meaning. Return complete
page sections as plain logical lines before wrapping or clamping, in WR-E1
order: ordinal/title, nonblank URL, content, error, policy label, disclosures,
and empty state. Separate pages with one blank line. Preserve content line
breaks and indentation, apply `literal_web_text`, and omit styles, decorative
rules, and clamp markers. Raw inspection and existing JSON/output-copy sources
retain their existing owners. Overrides keep their own body-copy behavior;
reverting restores semantic page output from the complete raw payload.

### Behavior table

E-1 through E-5 remain the behavior owner.

| Page result | Section body |
| --- | --- |
| Content only | Exact returned content |
| Content and nonblank error | Content and labeled error |
| Valid policy block without error | `Blocked by policy` |
| No content and no error or block | `No content returned` |
| Empty `results` | `No pages returned` |
| Malformed policy with no content/error | Field disclosure and `No content returned` |

### Acceptance criteria

Build HERO widgets from synthetic two-page payloads, including paragraphs,
code indentation, successful content, an error, and policy-only metadata.
Read the body through scrolling. Assert exact content, separate page
identity, every error label, and unchanged tool state. Any first-line-only
body, merged page section, or invented whole-call failure fails. Record
unit output and mounted captures in extraction evidence.

### Tests (7)

- `test_extraction_body_preserves_paragraphs_and_indentation` — full returned
  content remains readable rather than becoming a search snippet.
- `test_extraction_body_separates_multiple_pages` — duplicate titles or URLs
  cannot merge page content across original entry positions.
- `test_page_error_remains_visible_among_successful_pages` — both sections
  survive and the successful call keeps its owner-provided state.
- `test_extraction_displays_content_and_error_together` — partial returned
  content remains useful when the page also reports an error.
- `test_policy_only_page_is_not_empty_success` — recognized policy metadata
  displays its label without an error string.
- `test_extraction_empty_and_malformed_states_remain_distinct` — parameterize
  empty lists, absent content, blank errors, and malformed policy metadata.
- `test_extraction_links_and_content_remain_literal` — approved link targets
  retain exact values while markup and command sequences remain inert.

## WR-E2 — Clamp page content without losing identity

### Problem

`body_renderers/base.py:220–224` clamps raw result lines.
A plain tail of several pages can lose the title of its visible content.
Page errors can also disappear behind a display omission.

### Fix

Override extraction `build_widget` to clamp semantic display rows with the
shared tail policy. Use the resolver's row budget and Rich wrapping.
Associate every row with its page ordinal. First build the complete sequence
in WR-E1 order, including identity, content, errors, policy labels,
disclosures, and empty-state rows. Return that sequence unchanged if it fits.

For truncation, use page evidence rows as candidates: wrapped content, error,
policy, disclosure, and `No content returned` rows. Thus a page without content
still participates. Extract suffix-index selection into
`base.py::tail_indices(count, keep_count)`, shared by the existing tail clamp
and this renderer. Keep existing tail-marker behavior for other renderers.
Start with all evidence candidates, then decrease `keep_count` one at a time.

For each selected suffix, restore the title/ordinal and nonblank URL of each
represented page. Restore its complete error, policy, and disclosure rows,
without duplicates. Preserve original page and row order. Reserve section
separators and omission markers, then measure the wrapped result again.
If the result fits, use it. Otherwise try the next smaller suffix.

Before testing the final one-candidate suffix, shorten identity labels to one
row each with visible ellipses, retaining complete safe link targets. Shorten
an oversized error label to one row with its own omission marker. If required
identity, status, disclosures, and markers still exceed the budget, show only
a counted omission summary. Never show unidentified content. Use the shared
single-row compact marker from WR-S2; WR-E2 therefore depends on that helper,
not on search body implementation. Zero rows use TRACE suppression.

Every displayed page retains its error or policy status. For pages omitted
from DEFAULT, the omission marker includes the number of omitted pages and
omitted page errors. Count errors once per page through WR-I. A clipped
error label has its own omission marker. HERO and raw inspection expose the
complete error. Do not change PHASE to expose a page error.

Use shared grammar markers and skin tokens. Do not add a character limit,
color, or density threshold. Preserve the original content in the model and
payload so resizing and density changes rebuild without cumulative loss.

### Behavior table

Shared tail selection governs DEFAULT; this spec restores section context.

| Condition | Result |
| --- | --- |
| One page exceeds budget | Marked earlier-content omission with page identity |
| Tail spans multiple pages | Separate identified sections |
| Failed page omitted | Marker names omitted page-error count |
| Budget cannot fit identity and content | Counted omission summary |
| HERO after DEFAULT | All returned content and errors restored |

### Acceptance criteria

Through mounted `BodyPane.apply_density`, apply DEFAULT to three pages with
long content and one failed page. Test widths 40 and 100 and budgets one,
two, and the current resolver DEFAULT budget. Assert each visible content
segment has page identity, row count fits, omitted errors are disclosed,
and HERO restores complete content. Any silent omission or state change
fails. Record tests and captures in extraction evidence.

### Tests (5)

- `test_extraction_tail_keeps_page_identity` — long content cannot outlive
  its title and URL during truncation.
- `test_extraction_clamp_separates_page_segments` — visible suffixes from
  two pages never become one unlabeled body; error-only, policy-only,
  disclosure-only, and empty final pages survive when the complete body fits.
  Under pressure, the newest evidence rows seed the selected page sections.
- `test_extraction_omitted_errors_remain_discoverable` — omitted page errors
  appear in a count and remain fully available in HERO.
- `test_extraction_small_budgets_disclose_omissions` — tiny budgets preserve
  the clamp without orphan content or silently lost errors.
- `test_extraction_density_and_resize_preserve_raw_content` — repeated
  rebuilding cannot destroy paragraphs, code indentation, or raw inspection.

## Implementation order

1. Complete WR-I and the shared compact-marker helper from WR-S2.
2. Implement WR-E1 before page clamping.
3. Implement WR-E2 before lifecycle acceptance in WR-L.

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

Use `tests/tui/test_web_extraction.py`. Group tests by the
issue IDs below. Parametrized cases count as one estimated test function.
Use `ToolPayload`, `types.SimpleNamespace`, and targeted mocks. Mount a
Textual widget only when the check needs density, wrapping, or lifecycle.
The test lists below contain 12 proposed test functions.

## WR-E implementation checkpoint

WR-E1 and WR-E2 have complete implementations with 12 test functions
(33 cases). All cases pass individually and in targeted verification.
The combined pass retains five baseline failures: 909 passes and no new
failures. Mounted captures cover DEFAULT and HERO at widths 40 and 100.
See [extraction evidence](hermes-agent/docs/reports/2026-10-13-web-renderers-extraction.md).
Real terminal acceptance and WR-L dispatch remain pending. Status remains
APPROVED until code and tests merge. Acceptance is partial.
