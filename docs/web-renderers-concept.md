# Web renderers: search results and page content

**Status:** DRAFT
**Version:** 0.1
**Last updated:** 2026-10-13
**Implementation:** not started
**Acceptance:** unverified
**Scope:** data interpretation and body presentation for `web_search` and
`web_extract` in the Textual tool transcript.

This draft proposes the renderer contracts below. The current code does not
establish these contracts in full. Source inspection used revision
`4f905ed8fc3`; runtime tests and visual captures have not run for this draft.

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
| Extraction result format | [web_extract_tool](../tools/web_tools.py) | Returns `results` with URL, title, content, error, and optional `blocked_by_policy` |
| Tool categories | [tool_category.py](../hermes_cli/tui/tool_category.py) | Assigns search and extraction to SEARCH and WEB respectively |
| Content classification | [content_classifier.py](../hermes_cli/tui/content_classifier.py) | Recognizes nonempty web, news, and extraction lists as SEARCH when the first item has the expected shape |
| Completed search body | [search.py](../hermes_cli/tui/body_renderers/search.py) | Uses hit gutters; clips descriptions to 180 characters; shows extraction's first content line |
| Streaming body | [streaming.py](../hermes_cli/tui/body_renderers/streaming.py) | Search finalization formats nonempty `data.web`; web finalization pretty-prints JSON |
| Renderer selection | [body_renderers/__init__.py](../hermes_cli/tui/body_renderers/__init__.py) | Selects category renderers while streaming and classified renderers at completion |

Search currently has two presentation paths with different limits and link
styles. The draft requires one semantic contract across those paths. Neither
path is selected as a new canonical implementation by this document.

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
| W-3 | Accept strings for display fields. Treat null and missing fields as absent. Treat other field types as malformed; do not display Python representations of nested objects. |
| W-4 | Display titles, snippets, URLs, and errors as literal text. Tool data must not become Rich markup or terminal escape commands. |
| W-5 | Make only absolute HTTP and HTTPS URLs actionable. Preserve the exact supplied URL as the target. Other URL values remain literal text. |
| W-6 | Keep malformed entries visible through a disclosure and raw inspection. A non-object entry produces `Unrecognized result` at its original position. A malformed field produces `Unrecognized field: <field name>` beside the affected entry. |

Missing optional fields do not count as malformed fields. A missing or
wrong-type required result list makes the envelope unrecognized. An
unrecognized envelope uses the existing plain fallback and retains raw data.

## Search presentation contract

Rules S-1 through S-5 define what the user sees for a recognized search list.

| ID | Input or condition | Required presentation |
| --- | --- | --- |
| S-1 | Valid `data.web` list | Preserve list order. Show an ordinal, title, URL, and description for each entry. `position` metadata must not reorder entries. |
| S-2 | News list without a web list | Show the same fields under `News results`. If both lists exist, show `Web results` followed by `News results`, including empty groups. |
| S-3 | Missing title | Use the URL as the title. If both are absent or blank, use `Untitled result`. Omit absent URL and snippet rows. |
| S-4 | Description absent or blank | Use a string `snippet` when present. Otherwise show no snippet. Collapse snippet whitespace for display; preserve the original text in raw data. |
| S-5 | Valid empty list | Show `No results`. Do not show an empty JSON container as the semantic body. |

Ordinals describe list positions, not source file line numbers. Preserve
duplicate results because providers can return distinct snippets for one URL.
The renderer must not invent scores, dates, source names, or summaries.

In HERO, display all returned titles, URLs, and snippets within the scrollable
body. In DEFAULT, retain results from the start of the provider's list under
the shared search truncation contract. Reduce snippet rows before removing
the title and URL of a visible entry. Disclose every omitted result and every
clipped snippet; never silently apply a fixed character limit.

## Extraction presentation contract

Rules E-1 through E-5 define page bodies separately from search listings.

| ID | Input or condition | Required presentation |
| --- | --- | --- |
| E-1 | Valid `results` list | Preserve list order. Show a separate page section for each entry, with title, URL, returned content, and any error. |
| E-2 | Missing title | Use the URL as the title. If both are absent or blank, use `Untitled page`. |
| E-3 | Nonempty content | Preserve paragraph boundaries and code indentation. Show returned content as literal text in this version, including Markdown markers. Do not add a summary or describe the content as the full original page. |
| E-4 | Content absent, empty, or whitespace-only, without an error | Show `No content returned`. A valid empty `results` list shows `No pages returned`. |
| E-5 | Entry has an error | Display the error in that page section. If content also exists, display both. If `blocked_by_policy` is true, show `Blocked by policy` even when the error field is absent. |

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
| COMPACT | Search summary shows the returned entry count. Extraction summary shows page count and page-error count. Count malformed entries as returned entries; disclose malformed entries separately. |
| TRACE | Suppress the body under the shared density contract. Retain the owner-provided outcome. |
| ERR or CANCEL | Follow the shared error and cancellation contracts. Retain received content for inspection; cancellation must not imply an empty successful result. |
| Resize or density change | Rebuild from the same payload. Preserve order, content, link targets, and the shared focus and scroll contract. |
| Existing copy action | Preserve its current action meaning. A display omission must not remove data from raw-copy or inspection output. |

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
| `test_search_keeps_web_and_news_sources_visible` | Both lists produce separate groups; neither list replaces the other. |
| `test_search_missing_fields_do_not_invent_source_data` | Title fallbacks and snippet precedence match S-3 and S-4. |
| `test_empty_search_does_not_look_like_a_parse_failure` | A completed empty list shows `No results`; an incomplete result does not. |
| `test_extraction_preserves_readable_page_content` | Both paragraphs and code indentation survive; the body is not reduced to its first line. |
| `test_page_error_remains_visible_among_successful_pages` | A successful page and failed page remain separate; the failed page shows its error. |
| `test_blocked_page_is_not_reported_as_empty_success` | A true policy flag remains visible without an error string. |
| `test_malformed_results_remain_inspectable` | Wrong envelope types fall back; malformed entries and fields disclose their position or field without throwing. |
| `test_web_data_cannot_inject_markup_or_unsafe_links` | Markup and escapes cannot alter the interface; non-HTTP targets are not actionable. |
| `test_web_density_changes_preserve_raw_result` | Clamp markers disclose omissions; HERO and raw inspection retain the returned content. |
| `test_web_completion_does_not_duplicate_transient_output` | Completed semantic bodies replace transient output once through the shared lifecycle. |

Relevant existing checks include
[renderer registry tests](../tests/tui/test_renderer_registry_streaming.py),
[body renderer tests](../tests/tui/test_body_renderers_v3.py),
[URL styling regression tests](../tests/tui/test_streaming_gaps_iii.py), and
[result summary tests](../tests/tui/test_result_summary_v2.py).
Their presence does not establish acceptance of this draft.

## Open implementation gaps

Source inspection identifies four gaps that an implementation spec must resolve.

1. Separate extraction semantics from SEARCH classification and hit rendering.
2. Make streaming completion and final rendering use the same field rules.
3. Replace silent snippet clipping with density-owned omission disclosure.
4. Preserve empty results, malformed data, and page errors across completion.

Keep the status at DRAFT until the required review finishes.
Acceptance remains unverified
until tests and Textual captures establish the display behavior.
