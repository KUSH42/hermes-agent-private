# Web renderers: search results and page content

**Status:** APPROVED
**Version:** 0.1
**Last updated:** 2026-10-13
**Implementation:** partial
**Acceptance:** unverified
**Scope:** data interpretation and body presentation for `web_search` and
`web_extract` in the Textual tool transcript.

This document proposes the renderer contracts below. The current code does
not establish these contracts in full. Source inspection used revision
`4f905ed8fc3`; runtime tests and visual captures have not run for this contract.

## Purpose and boundaries

Search helps the user choose a source. Extraction helps the user read the
content returned from that source. An extraction result must not become a
search hit whose body contains only the first content line.

This document owns semantic presentation for these two tool results. It does
not require a separate renderer class for each tool. Class organization can
change without changing these contracts.

The following documents retain ownership of shared behavior:

- [Tool block concept](concept.md), “The frame at a glance” and “Per-tier
  behavior contract,”
  owns PHASE × KIND × DENSITY, error visibility, and row budgets.
- [Renderer concept](renderers-concept.md), “Lifecycle hooks,” “Registry
  registration,” and “Swap semantics,” owns renderer selection and lifecycle.
- [Tool rendering guide](tool-rendering.md), “Separate content correctness
  from visual style,” names the source owners.

Browser navigation, snapshots, console output, local file search, and generic
HTTP tools remain outside this contract. No new axis or density limit is
introduced here. No model call or network request belongs in the renderer.

## Data owners and current behavior

The tool producers own the result formats. This document cites those owners;
the examples below illustrate their formats without defining another schema.

| Responsibility | Source owner | Current behavior from source inspection |
| --- | --- | --- |
| Search result format | [web_search_tool](../tools/web_tools.py) | Returns `success` and `data.web` with title, URL, description, and position |
| Policy-block metadata | [Firecrawl extraction provider](../plugins/web/firecrawl/provider.py) | Emits `blocked_by_policy` as an object with string `host`, `rule`, and `source` fields |
| Extraction result format | [web_extract_tool](../tools/web_tools.py) | Returns `results` with URL, title, content, error, and optional `blocked_by_policy` |
| Tool categories | [tool_category.py](../hermes_cli/tui/tool_category.py) | Assigns search and extraction to SEARCH and WEB respectively |
| Content classification | [content_classifier.py](../hermes_cli/tui/content_classifier.py) | Recognizes nonempty web, news, and extraction lists as SEARCH when the first item has the expected shape |
| Completed search body | [search.py](../hermes_cli/tui/body_renderers/search.py) | Uses hit gutters; clips descriptions to 180 characters; shows extraction's first content line |
| Streaming body | [streaming.py](../hermes_cli/tui/body_renderers/streaming.py) | Search finalization formats nonempty `data.web`; web finalization pretty-prints JSON |
| Renderer selection | [body_renderers/__init__.py](../hermes_cli/tui/body_renderers/__init__.py) | Selects category renderers while streaming and classified renderers at completion |

Search currently has two presentation paths with different limits and link
styles. This document requires one semantic contract across those paths.
Neither path is selected as a new canonical implementation by this document.

### Illustrative inputs

These synthetic fixtures represent search and extraction results respectively.

```json
{
  "success": true,
  "data": {
    "web": [
      {
        "title": "Example guide",
        "url": "https://example.com/guide",
        "description": "A guide to the example system.",
        "position": 1
      }
    ]
  }
}
```

```json
{
  "results": [
    {
      "url": "https://example.com/guide",
      "title": "Example guide",
      "content": "# Example guide\n\nFirst paragraph.\n\nSecond paragraph.",
      "error": null
    }
  ]
}
```

## Shared interpretation contract

Rules W-1 through W-6 apply to both presentations.

| ID | Rule |
| --- | --- |
| W-1 | Preserve the original tool result for existing raw-copy and inspection actions. Display normalization must not overwrite the payload. |
| W-2 | Parse complete JSON deterministically. Validate envelope and entry types before field access. Never infer missing content from the query or URL. |
| W-3 | Accept strings for title, URL, description, snippet, content, and error fields. Treat null and missing fields as absent. Treat other field types as malformed; disclose the field and use its absent-field behavior. Policy metadata follows E-5. |
| W-4 | Display titles, identity URLs, errors, policy labels, and disclosures as literal text. Permit Markdown only in completed search snippets and extraction content. Rich tags remain literal. Tool data must not become Rich markup or terminal escape commands. |
| W-5 | Make a URL actionable only if parsing succeeds, its scheme is HTTP or HTTPS, its parsed hostname is nonempty, and it contains no Unicode control characters (category `Cc`). Encode links safely and preserve the exact supplied URL as the target. Other URL values remain literal text. |
| W-5a | A Markdown link is actionable only if it passes the link policy in the web Markdown helper, which owns the control-character and `href` checks and calls W-5 for the final target. |
| W-6 | Keep malformed entries visible through a disclosure and raw inspection. A non-object entry produces `Unrecognized result` at its original position. A malformed field produces `Unrecognized field: <field name>` beside the affected entry. |

Missing optional fields do not count as malformed fields. Recognize search
and extraction envelopes separately, using the invoked tool name. A search
envelope must be an object with an object `data` field. An extraction envelope
must be an object with a list `results` field. An unrecognized envelope uses
the existing plain fallback and retains raw data.

For search, evaluate `data.web` and `data.news` independently. Missing and null
groups are absent. A non-null value that is not a list is a malformed group.

| Search group values | Interpretation |
| --- | --- |
| At least one list; other group absent | Recognize and display the list. |
| Both groups are lists | Recognize and display both groups, including empty lists. |
| At least one list; other group malformed | Display the valid group and `Unrecognized field: data.web` or `Unrecognized field: data.news` for the malformed group. Retain raw inspection. |
| Neither group is a list | Use the plain fallback; do not declare zero results. |

A malformed group contributes no entries to counts. A malformed entry within
a valid list retains its original ordinal and contributes one entry.

## Search presentation contract

Rules S-1 through S-5 define what the user sees for a recognized search list.

| ID | Input or condition | Required presentation |
| --- | --- | --- |
| S-1 | Valid `data.web` list | Preserve list order among displayed entries. Show an ordinal, title, URL, and description for each entry. Ordinals are one-based positions within each original list. `position` metadata must not reorder entries. |
| S-2 | Valid `data.news` list | Show the same fields for news entries. If both lists exist, show `Web results` followed by `News results`, including empty groups. Single-group headings follow S-5. |
| S-3 | Title unavailable | Treat missing, null, blank, and malformed titles as unavailable. Use a nonblank string URL as the title, then `Untitled result`. Keep malformed-field disclosures. Omit absent or blank URL and snippet rows. |
| S-4 | Description absent or blank | Use a string `snippet` when present. Otherwise show no snippet. Preserve snippet paragraph boundaries, indentation, and in-line trailing spaces and tabs. Normalize CRLF and CR to newlines and remove only leading and trailing blank lines. Apply the same normalization to extraction content. Preserve the original text in raw data. |
| S-5 | Valid empty list | Show `No results` inside each empty displayed group. A single displayed group can omit its heading. Do not show an empty JSON container as the semantic body. |

Ordinals describe list positions, not source file line numbers. Preserve
duplicate results because providers can return distinct snippets for one URL.
The renderer must not invent scores, dates, source names, or summaries.

In HERO, display all returned titles, URLs, and snippets within the scrollable
body. In DEFAULT, select results through the priority-bias policy in
`docs/concept.md`, “Body truncation contract.” Display the selected entries
in their original list order and retain their original ordinals. The shared
clamp owner is `BodyRenderer._priority_clamp` in
[base.py](../hermes_cli/tui/body_renderers/base.py); its absent-score fallback
prioritizes earlier rows. Do not invent result scores. Reduce snippet rows
before removing the title and URL of a visible entry. Disclose every omitted
result and every clipped snippet; never silently apply a fixed character limit.

The original draft required prefix selection unconditionally. That conflicts
with `docs/concept.md`, “Body truncation contract.” This document follows the
canonical priority-bias rule. The later implementation spec must resolve the
current row-based clamp against entry boundaries without adding a second
priority rule.

## Extraction presentation contract

Rules E-1 through E-5 define page bodies separately from search listings.

| ID | Input or condition | Required presentation |
| --- | --- | --- |
| E-1 | Valid `results` list | Preserve list order. Show a separate page section for each entry, with title, URL, returned content, and any error. |
| E-2 | Title unavailable | Apply the unavailable-title rules in S-3, using `Untitled page` as the final fallback. |
| E-3 | Nonempty content | Preserve paragraph boundaries and code indentation. Render completed returned content as Markdown under W-4 and W-5a. Do not add a summary or describe the content as the full original page. |
| E-4 | Content absent, empty, or whitespace-only, without a nonblank error or recognized policy block | Show `No content returned`. A valid empty `results` list shows `No pages returned`. |
| E-5 | Entry has a nonblank string error or a recognized policy block | Display the error in that page section. If content also exists, display both. A recognized `blocked_by_policy` object shows `Blocked by policy` even when the error field is absent. |

The Firecrawl extraction provider owns policy metadata. Recognize a policy
block when `blocked_by_policy` is an object with nonblank string `host`,
`rule`, and `source` fields. Ignore additional metadata fields for display.
Missing or null metadata means no policy block. Any other value is malformed:
show `Unrecognized field: blocked_by_policy` and retain raw inspection.
An empty or whitespace-only error string is absent for error presentation.

HERO provides the complete returned content through scrolling. DEFAULT uses
the shared text truncation policy and marks omissions. Each visible content
segment must retain its page identity. A page section must not join the next
page's content without a separator.

An entry error must remain discoverable when other pages succeed. Page errors
must not mutate the tool's PHASE or turn the whole call into a renderer-owned
failure state. The tool runtime owns whole-call success and failure.

## Phase, density, and interaction

The shared concepts own state transitions and available actions. The renderer
only supplies the semantic body for the current state.

| Condition | Required behavior |
| --- | --- |
| STARTED or STREAMING | Show received text literally. Do not parse partial JSON as a completed list or declare zero results before completion. |
| COMPLETING or DONE | Interpret the complete result and apply the search or extraction contract. Replace transient text through the shared swap lifecycle. |
| COMPACT | Search summary shows the sum of entry counts across recognized web and news lists. Extraction summary shows `len(results)` pages and the page-error count. Count malformed entries as returned entries; disclose malformed entries separately. |
| TRACE | Suppress the body under the shared density contract. Retain the owner-provided outcome. |
| ERR or CANCEL | Follow the shared error and cancellation contracts. Retain received content for inspection; cancellation must not imply an empty successful result. |
| Resize or density change | Rebuild from the same payload. Preserve order, content, link targets, and the shared focus and scroll contract. |
| Existing copy action | Preserve its current action meaning. A display omission must not remove data from raw-copy or inspection output. |

A page contributes one page error if it has a nonblank string error or a
recognized policy block under E-5. If both exist, count the page once.
Malformed entries and fields are disclosures, not inferred page errors.
Counts come from the complete recognized payload, before display clamping.
If the envelope is unrecognized, use the existing fallback summary; do not
invent zero counts.

Use the shared grammar and skin tokens for section labels, links, errors, and
omission markers. Do not introduce renderer-local colors or row budgets.
At narrow widths, wrap content and preserve entry identity and error labels.
Safe URL targets remain complete even when the displayed label is clipped.

## Acceptance cases

These are proposed tests, not tests added or executed by this documentation
task. A later change spec must name exact owner paths and implementation order.

| Proposed test | Required assertion |
| --- | --- |
| `test_search_preserves_provider_order_for_source_choice` | Two results with reversed `position` values retain input order and both source URLs. |
| `test_search_keeps_web_and_news_sources_visible` | Both lists produce separate groups; neither replaces the other. Each empty group shows `No results`, including beside a nonempty group. |
| `test_search_missing_fields_do_not_invent_source_data` | Missing, null, blank, and malformed titles use S-3 and E-2 fallbacks; malformed titles remain disclosed. Snippet precedence matches S-4. |
| `test_empty_search_does_not_look_like_a_parse_failure` | A completed empty list shows `No results`; an incomplete result does not. |
| `test_extraction_preserves_readable_page_content` | Both paragraphs and code indentation survive; the body is not reduced to its first line. |
| `test_page_error_remains_visible_among_successful_pages` | A successful page and failed page remain separate; the failed page shows its error. |
| `test_blocked_page_is_not_reported_as_empty_success` | Producer-shaped policy metadata shows `Blocked by policy` without an error string; malformed metadata is disclosed without inventing a policy block. |
| `test_malformed_results_remain_inspectable` | Wrong envelope types fall back; malformed entries and fields disclose their position or field without throwing. |
| `test_web_data_cannot_inject_markup_or_unsafe_links` | Markup and escapes cannot alter the interface. Non-HTTP targets, missing hostnames, parsing failures, and control-character URLs are not actionable; safe targets retain the exact supplied URL. |
| `test_search_mixed_group_types_preserve_valid_sources` | A valid web or news list survives an absent, null, or malformed sibling; malformed siblings are disclosed. If neither group is a list, use the plain fallback rather than `No results`. |
| `test_web_compact_counts_describe_returned_data` | Search totals include both lists and malformed entries. Page totals include malformed entries. Blank or malformed errors do not count; valid policy blocks and nonblank errors count each page once. |
| `test_search_priority_selection_preserves_source_order` | Shared priority selection retains higher-scored entries, displays them in original order with original ordinals, and uses the shared fallback when scores are absent. |
| `test_web_density_changes_preserve_raw_result` | Clamp markers disclose omissions; HERO and raw inspection retain the returned content. |
| `test_web_completion_does_not_duplicate_transient_output` | Completed semantic bodies replace transient output once through the shared lifecycle. |

Relevant existing checks include
[renderer registry tests](../tests/tui/test_renderer_registry_streaming.py),
[body renderer tests](../tests/tui/test_body_renderers_v3.py),
[URL styling regression tests](../tests/tui/test_streaming_gaps_iii.py), and
[result summary tests](../tests/tui/test_result_summary_v2.py).
Their presence does not establish acceptance of this contract.

## Open implementation gaps

Source inspection identifies four gaps that an implementation spec must resolve.

1. Separate extraction semantics from SEARCH classification and hit rendering.
2. Make streaming completion and final rendering use the same field rules.
3. Replace silent snippet clipping with density-owned omission disclosure.
4. Preserve empty results, malformed data, and page errors across completion.

The review-fix loop completed on 2026-10-13 after three fresh review passes.
The final pass found zero HIGH, MEDIUM, or LOW issues. The contract is
APPROVED. Shared interpretation is implemented and tested; renderer bodies
and integration remain pending. Full acceptance remains unverified until
tests and Textual captures establish the display behavior.

## Changelog

- 2026-10-13: Apply the five user-approved WR-M1 amendments for completed
  Markdown bodies, preserved whitespace, literal identity fields, and safe links.
  Approval source: the implementation request for
  `/home/xush/.hermes/2026-10-13-web-renderers-markdown-spec.md`.

The user approved these amendments on 2026-10-13. The concept approval
gate is complete before the Markdown code commit. Acceptance remains separate.
