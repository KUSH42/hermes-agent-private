# Web renderers — Markdown bodies

**Status:** APPROVED
**Implementation:** complete
**Acceptance:** partial
**Date:** 2026-10-13
**Branch base:** `feat/textual-migration`
**Source revision:** `51bc46d6445`
**Addresses:** WR-M1
**Test file:** `tests/tui/test_web_markdown.py`
**Estimated tests:** 14 functions
**Split:** footer wrapping (WR-F1) moved to [its own spec](2026-10-13-web-renderers-footer-wrap-spec.md) on 2026-10-13.

## Summary

Render returned web snippets and page content as Markdown. Preserve source
order, raw results, copy actions, density limits, and safe link validation.
This spec changes one presentation surface, plus the web result model fields
it needs and five concept amendments.

## Evidence and scope

The companion
[semantic output and copy-control spec](2026-10-13-web-renderers-output-copy-spec.md)
owns default JSON visibility and compact copy controls in live and replayed
results. The [footer wrapping spec](2026-10-13-web-renderers-footer-wrap-spec.md)
owns URL button wrapping. This document owns Markdown bodies only.

The user supplied a production screenshot on 2026-10-13. It shows Markdown
headings, links, and image syntax printed as source text.

Source inspection explains the symptom:

- `hermes_cli/tui/web_result_model.py:157` collapses snippet whitespace.
- `hermes_cli/tui/body_renderers/web_search.py:72` makes snippets into `Text`.
- `hermes_cli/tui/body_renderers/web_extract.py:71` makes content into `Text`.

The screenshot establishes a symptom, not measured geometry, clipboard receipt,
or terminal version. Implementation must reproduce the symptom with
synthetic fixtures before applying the fix.

Scope covers completed `web_search` snippets and `web_extract` content.
Streaming partial JSON, raw overrides, other body renderers, producers,
gateways, and assistant responses remain outside scope.
No network request, image download, model call, or new dependency is required.

## Rejected alternative: ResponseFlowEngine

Decided by the user on 2026-10-13: keep Rich `Markdown`. The alternative is
`ResponseFlowEngine` (`hermes_cli/tui/response_flow.py`) with the line-level
pipeline in `agent/rich_output.py` (`apply_block_line`,
`apply_inline_markdown`, `render_stateful_blocks`). Reasons for rejection:

- The engine is a stateful per-turn streaming processor bound to one
  `MessagePanel`. It writes to the panel log and mounts code widgets. It does
  not return width-bound `Text` rows, which `display_body` and `clamp_rows` need.
- `agent/rich_output.py` produces ANSI strings line by line. It has no token
  hook to validate each link destination (rule W-5a), and its URL handling
  auto-links bare URLs by regex.
- The project rules forbid changes to `agent/rich_output.py`.

Accepted deviation: web results do not share every visual detail of assistant
replies (for example bullet and table glyphs, and the `/markdown` toggle does
not apply). A future spec may unify them if the engine gains a pure
rows-at-width entry point and a link-validation hook.

## Library evidence (proved 2026-10-13)

A throwaway script ran against `rich==14.3.3` (pinned in `pyproject.toml`) and
`markdown-it-py==4.0.0` (a transitive dependency, pinned only by `uv.lock`; a
non-uv install may resolve another version). These results replace earlier
unproven claims. A test asserts `markdown_it.__version__ == "4.0.0"`, so a
version change fails loudly and the href facts are rechecked. A dependency
upgrade must rerun the matching tests.

markdown-it `href` (token `attrs["href"]`):

| Source destination | `href` value |
| --- | --- |
| `https://example.com/a?x=1` | unchanged |
| `[a](<https://example.com/a b>)` | `https://example.com/a%20b` |
| `https://example.com/é` | `https://example.com/%C3%A9` |
| `https://example.com/&#27;x` | `https://example.com/&#27;x` (entity kept) |
| `https://example.com/%1Bx` | `https://example.com/%1Bx` (kept) |
| `https://example.com/?a=1&amp;b=2` | `https://example.com/?a=1&b=2` (decoded) |
| reference-style and autolink | the resolved URL |
| `[a]()` | `""` (a `link_open` token exists) |
| `/x` and `#x` | unchanged (a `link_open` token exists) |
| `javascript:alert(1)` and a raw `\x1b` in the destination | no `link_open` token; the parser leaves literal text |

`html.unescape` must not be used for the check: it drops `&#27;` to the empty
string (verified), which would hide the control. The check value is
`urllib.parse.unquote(href)`, which exposes `%1B` as `\x1b` and keeps `&#27;`
as text; a numeric reference (`&#`, any case) in `href` makes the link
non-actionable. markdown-it already decodes named entities such as `&amp;`. The parser already
rejects some unsafe forms. The helper must not rely on that: it validates every
`link_open` it receives.

Parser exception: markdown-it replaces a raw NUL and an entity-encoded control in prose `text` tokens (for example `&#27;`) with U+FFFD before the helper sees the token; `code_inline`, `fence`, and `code_block` content keeps the entity text literally. These display as `\ufffd` (the character U+FFFD), not as `\u0000`; this is safe and accepted, and `test_web_rich_tags_and_controls_cannot_change_terminal_state` pins it. Controls that markdown-it keeps are escaped by the helper.

Other markdown-it facts: an `image` token has `content` equal to the raw alt
text (for example `alt *x*`) and `attrs["alt"]` equal to `""`. Inline HTML
produces `html_inline` children. A block-level comment produces `html_block`.

Rich 14.3.3 `Markdown`:

- The default table truncates cells with `…` and loses text. The helper's
  replacement table element is required, not optional.
- A `Table` with `overflow="fold"` columns breaks words at the cell edge and
  keeps all text (6 columns at width 40 fits and retains every character).
- `Table.__rich_measure__` reports `minimum` equal to the unbroken widths: 103
  cells for a default `Table` and 96 with the stock Markdown table parameters, for the 6-column
  fixture (headers `a`..`f`, cells `longcellvalue0`..`longcellvalue5`), although folding fits it in 40. Tests assert the stack decision, not the number. The stacked
  fallback rule therefore triggers whenever any unbroken word exceeds its
  column share. This is deterministic and keeps all text. Accepted.
- Every rendered row is padded with spaces to the console width, including code
  blocks, headings, and list rows. The rstrip rule in the helper is required.
- The `image` element prefixes an emoji (observed `🌆`). `:smile:` in body
  text stays literal. `[red]lit[/red]` stays literal, because `Markdown` does not parse Rich
  markup in body text.

## Contract owners and proposed changes

The following documents own the existing contracts:

- `docs/web-renderers-concept.md`, W-1 through W-6, S-4, and E-3, owns web
  interpretation, literal text, snippet normalization, and safe targets.
- `docs/concept.md`, “Body truncation contract” and “Minimum viable width,”
  owns density budgets, omission disclosure, and panel visibility floors.
- `docs/renderers-concept.md`, “Lifecycle hooks” and “Swap semantics,” owns
  completion mounting and renderer replacement.

WR-M1 deliberately changes the literal-only policy in W-4 and E-3 and the
whitespace-collapse policy in S-4. Propose these amendments during approval:

1. Permit Markdown only in completed snippets and extraction content.
2. Preserve paragraph boundaries and code indentation in snippets, and treat
   `\r\n` and `\r` as newlines (today `\r` is escaped).
3. Keep titles, identity URLs, errors, disclosures, and Rich tags literal.
4. Validate Markdown link destinations through the W-5 URL owner.
5. Add rule W-5a directly after W-5: "A Markdown link is actionable only if
   it passes the link policy in the web Markdown helper, which owns the
   control-character and `href` checks and calls W-5 for the final target." W-5 text stays intact: existing entry URL targets retain the exact
   producer-supplied value.

This draft does not edit the web concept. Order of events:

1. The user approves this spec (status APPROVED) and the five amendments.
2. The implementer applies the amendments to `docs/web-renderers-concept.md`
   as the first commit of the implementation, and sets that concept DRAFT
   under the project spec workflow.
3. The concept approval gate completes before any code commit.

Until step 2, the existing W-4, E-3, and S-4 clauses and their tests stay
valid. The companion specs do not depend on the amendments.
The shared density concept requires no new axis, budget, or clause.

## WR-M1 — Render completed returned content as safe Markdown

### Problem

The source owners above intentionally render Markdown markers literally.
Search normalization also removes newlines before rendering. Passing the
current normalized snippet to a Markdown parser cannot restore paragraphs,
lists, or code blocks. Density selection measures literal rows today.

### Fix

Use the existing `description`-then-`snippet` precedence in
`web_result_model._entry`, which keeps its raw `description.strip()` test (so a control-only `description` such as `\x0b` still falls back to `snippet`, as today). Replace whitespace collapse with
`literal_web_text` while preserving newlines and indentation. Normalize `\r\n` and `\r` to `\n` before escaping. Remove only leading and trailing blank lines (lines of only space, `\t`, or
`\n`); keep trailing spaces and tabs
within a line, because two trailing spaces are a Markdown hard line break;
keep leading indentation. Trim before escaping; the escaped field is
`literal_web_text(trimmed)`, so a control such as `\x0b` is never trimmed. Add
a fixture with a trailing `\x0b`.
One blank predicate applies to both fields: a value is blank when `str.strip()` of the trimmed, escaped text is empty (this includes `"\u00a0"`). A blank `snippet` is absent (`None`). A control-only value such as `\x0b` stays present as `\u000b`, as today. A `content` stays a string. This is a change from today for blank `content`: after trimming, the blank predicate replaces it with `""` in both `content` and `raw_content` (a separate step from trimming; the renderer's existing `.strip()` check then shows the no-content status). `raw_content` is `None` exactly when `content` is `None`.
Example: `"  \n a  \n\n"` becomes `" a  "`. This normalization and trimming
applies to both `snippet` (`web_search`) and `content` (`web_extract`). Keep the retained raw payload unchanged.

Existing assertions that WR-M1 changes: `tests/tui/test_web_interpretation.py:70`
(`test_missing_fields_do_not_invent_source_data`; the assertion is at `:78`) expects the collapsed
`"Full snippet"` for the input `" Full\n\t snippet "`. After this change, the
`web_search` expected value is `literal_web_text(" Full\n\t snippet ")`; the
implementer updates that one assertion and records the exact string. The
`web_extract` expectation (`None`, because `snippet` is not content there)
does not change. The implementer greps the other web test files for whitespace
assertions and lists any further change in the report. The new fields use
`compare=False`, so entry equality is unchanged.

Add one shared presentation helper in
`hermes_cli/tui/body_renderers/web_markdown.py`. Both semantic web renderers
must use that helper for snippet/content rows. The helper owns the Markdown
policy below; other files must import the policy rather than copy it.

Use the installed Rich Markdown parser and renderer. `rich.markdown.Markdown.__init__` parses on construction, so the helper's subclass calls `super().__init__`, rewrites the token list, and assigns the result to `self.parsed` before rendering. For an actionable link the rewrite sets the token `attrs["href"]` to the value `web_link_target` returns, because Rich builds `Style(link=...)` from that attribute. The renderer is constructed with `hyperlinks=True` (the Rich default), so an actionable label carries `Style(link=target)` and takes the `markdown.link_url` style instead of a printed `(href)` suffix. The helper passes a
`Markdown` subclass whose `elements` mapping replaces the keys `table_open` (table), `fence` and `code_block` (code), and `heading_open` with a `Heading` subclass whose `LEVEL_ALIGN` maps every level (including `h1`, centered by default) to `left`, so it controls column overflow, code wrapping, and heading alignment. The stock `thead_open`, `tbody_open`, `tr_open`, `th_open`, and `td_open` elements stay. The replacement table keeps the stock `Table` parameters (box, padding, edges) and changes only `overflow="fold"` on every column. Sanitize
tokens before rendering; do not validate only the resulting styled segments.
Rich drops or alters four token types (`html_block`, `html_inline`, `image`,
`link_open`), so the helper must rewrite each one before rendering: `html_inline` becomes a literal `text` token with the same content; `html_block` becomes the three tokens `paragraph_open`, `inline` (one `text` child holding the block content with its newlines and indentation, minus one trailing `\n` if present, because Rich otherwise emits an extra blank row), and `paragraph_close`;
`image` becomes literal text `alt (destination)`, where `destination` is the check value of `attrs["src"]` (the same `urllib.parse.unquote(...)` form as for links) passed through `literal_web_text`, with an empty `alt` giving `(destination)`, an empty destination giving `alt` only, both empty emitting nothing, and `alt` taken from the
token `content` (not `attrs["alt"]`, which is empty), with no link and no Rich
emoji prefix; `link_open` with a non-actionable or empty destination, through its matching
`link_close`, becomes the literal label text followed by ` (destination)`.
The label children are flattened to plain text before the destination is appended (`softbreak` becomes a space, `hardbreak` becomes `\n`, other children contribute their content; nested emphasis, code, and images lose their style; a nested image contributes its `alt (destination)` text; fixture: `[![a](https://example.com/i.png)](/rel)`). If the flattened label text equals the check value (both before `literal_web_text`; the autolink case), emit the text once. If the
destination is empty, emit the label only; if the label and the destination are both empty (`[]()`), emit nothing. An actionable link whose flattened label is empty (`[](https://example.com/a)`) is rewritten as non-actionable text showing `literal_web_text(check value)`, so no text is lost. Add fixtures for `[]()` and the empty-label link. This covers inline, reference-style, and autolink
forms; add one fixture for each. Rich leaves `:smile:` literal in body text, and `test_web_rich_tags_and_controls_cannot_change_terminal_state` pins that. Rich list bullets and rule glyphs are allowed because they
add no emoji or fixed color. The behaviors in "Library evidence" (Rich pinned as `rich==14.3.3` in `pyproject.toml`) are pinned by the tests below, so a Rich upgrade must rerun them.
Use `web_result_model.web_link_target` for every link destination.
`_entry` stores only escaped text (`literal_web_text` output), so
`WebResultEntry` must also carry `raw_snippet` (unescaped `description`/
`snippet`, `web_search`) and `raw_content` (unescaped content, `web_extract`).
Each raw field is the same string as its escaped field after newline
normalization and trimming, but before `literal_web_text`. It is `None`
exactly when the escaped field is `None`. Both fields are declared `= field(default=None, repr=False, compare=False)`,
after the existing defaulted fields, and `_entry` populates them. They never appear in
`copy_text`. The helper parses the raw field for the active tool and applies `literal_web_text` to the content of every `text`, `code_inline`, `fence`, and `code_block` token and to every rewritten html, image, and link-label text, before rendering (so escaped controls count as cells when Rich wraps). Escaping after `console.render` is wrong. A link is actionable only if all of these hold: its raw field contains no
`Cc` character other than `\n` and `\t` (markdown-it keeps no destination
span, so one control anywhere in the field makes every link in that field
literal), the check value `urllib.parse.unquote(href)` has no
`Cc` character, `href` contains no numeric character reference (`&#`, which also covers `&#x` and `&#X`), and `web_link_target(href)` returns a target. Here `href` is
the markdown-it token `href` (the normalized form). The returned target is
the only value stored in `Style(link=...)`. A numeric
reference such as `&#27;` fails the third check and a percent-encoded control
such as `%1B` fails the second check. The
text shown for a non-actionable destination is the check value passed through
`literal_web_text`, and then each remaining `\n` and `\t` in that text is shown as the escape `\u000a` or `\u0009`, so a destination never breaks across rows. Do not pass
returned text through Rich markup parsing.

Reuse current skin-derived colors for headings, links,
code, and quotes. Do not add fixed renderer colors.

The helper renders through a private `Console(width=width)` whose `console.render(markdown)` segments the helper reads directly (no export), with a `Theme` that sets every
`markdown.*` style Rich defines (keys: `rich.default_styles.DEFAULT_STYLES`)
to a skin-derived style: headings `h1`-`h6` to `accent` (bold); `markdown.link`,
`markdown.link_url` to `info`; `markdown.code`, `markdown.code_block`, and
`markdown.block_quote` to `muted`; `markdown.emph`, `markdown.em`, `markdown.strong`, and
`markdown.s` keep italic, bold, and strike attributes with no color;
`markdown.item.bullet`, `markdown.item.number`, and `markdown.hr` to `muted`; `markdown.table.header` to bold with no color, which is also the style of the `header:` label in a stacked table; `markdown.table.border` to `muted`; and
every other `markdown.*` key to the empty style. No style sets a background. A test enumerates
`DEFAULT_STYLES` keys starting with `markdown.` and fails if the theme leaves one unset.
Code blocks, fenced or indented, render as `muted` plain text through the
replacement code element (no left padding, trailing blank lines of the block removed), which expands tabs (size 8), then wraps each line with `Text.wrap` at the element width using `overflow="fold"` (whitespace trimmed at a wrap point is accepted), because Rich counts a tab as 0 cells: no pygments theme, no syntax highlighting, and no
language label. The info string is dropped from the display and stays in the source.

The helper is `render_markdown_rows(raw: str, width: int, colors) -> list[Text]`,
where `colors` is `SkinColors` (`body_renderers/_grammar.py:107`), the same
object as `self.colors`. Styles: prose uses no color, headings use `accent`,
links use `info`, code and quotes use `muted`. It splits the segments into rows with `Segment.split_lines`, builds one `Text` per row by appending each segment's text with its style (including `link`), expands any remaining tabs with `Text.expand_tabs(8)` (the `Text.wrap` default), rstrips Rich's trailing padding, and clears background styles on padded
rows, so a row of at most `width` cells survives the renderers' existing
`Text.wrap` as one row. After rendering it removes leading and trailing blank rows; blank rows between blocks stay and count as rendered rows. The rstrip and background clearing are defensive: the theme and replaced elements set no background, and `test_web_markdown_theme_follows_skin_without_fixed_colors` pins that no row carries one. It is a pure function of its arguments; it caches nothing. `display_body` today renders all content at the current width before it clamps, and renders each entry again for the clamp search; the cost is therefore two full renders per width or density change; the identity-only paths (`short_identity`, `shortened()`) call the methods with `width=None` and render no Markdown. This spec accepts that cost and adds no bound beyond the producers' own content limits. Before rendering a quote or list child, guard the effective child width
computed by the stock Rich element. If any child would receive fewer than
one cell, abandon Markdown rendering for the complete field and return its
escaped source through plain `Text.wrap` rows at the helper width, with
`overflow="fold"` and no style. Discard any partial Markdown rows. This
whole-field fallback retains nested content even when preceding prose renders
successfully. The guard applies at every quote and list nesting level and
uses the element's actual child-width calculation rather than a copied
indentation constant. If a non-empty source renders to zero rows (for example only link reference definitions), the helper returns the escaped source text wrapped as plain rows, so the renderer shows the source and not the no-content status. The rows come from `Text.wrap` at `width` with no style; `test_incomplete_markdown_keeps_content_discoverable` pins it. It adds
no inter-entry blank rows; the renderers keep that spacing. `display_body`
keeps returning `Text` built from those rows, so the `clamp_rows` and
`copy_text` call sites do not change.

Render Markdown to styled physical rows at the actual body content width.
Use those rows in the existing search priority and extraction tail-selection
algorithms. Identity, errors, policy labels, and disclosures retain their
existing separate row groups. DEFAULT omissions count rendered rows. HERO
retains every content row through vertical scrolling. No row may exceed the
available width; wide code and table cells must wrap, without deleting text. Use `overflow="fold"` on every column. The table renders as a Rich table
when `Table.__rich_measure__(...).minimum` (which already includes borders and
cell padding) is at most the `options.max_width` that the replacement table element receives (the body width for a top-level table, a smaller width inside a list or quote). Otherwise it renders stacked: for each
body row, one `header: value` line per column in column order, with the cell's
inline styles and link targets kept, an empty cell shown as `header:`, an empty header cell shown as `: value`, a header and body cell that are both empty shown as `:`, a body row with fewer cells than the header treated as having empty cells (defensive: markdown-it already pads short rows and drops extra cells), and one
blank row between body rows. A table with zero body rows renders only its header: in the fits case as a Rich table with no body rows, in the stacked case as one line of the header names joined by ` | ` and wrapped by `Text.wrap` at the width. The `minimum` is the sum of each column's longest unbroken word plus borders and padding. Cells that fit by this measure wrap at spaces; `overflow="fold"` is a safety net for a word that still exceeds its assigned column, and the stacked layout handles tables whose combined unbroken words cannot fit. Fixtures: a 6-column table at body width
40 (stacks; headers `a`..`f`, one body row `longcellvalue0`..`longcellvalue5`) and a 2-column table whose cells hold several short words at width 40 (renders as a table, wraps at spaces, no stacking, all text retained), and a table nested in a list item whose minimum fits the body width but not the list item's narrower `options.max_width` (stacks).

Today `web_search.copy_text()` returns `self.build().plain` and `web_extract.copy_text()` returns `Text("\n").join(self._logical_lines(copy=True)).plain`; `build()`
shares `_entry_lines` (search) and `_logical_lines` (extract) with the display
path. The shared methods gain the keyword `width: int | None = None`:
`web_search._entry_lines(entry, *, width=None)` and `_logical_lines(*, width=None)`;
`web_extract._page_lines(entry, *, width=None)` and
`_logical_lines(*, copy=False, width=None)`. `copy` keeps its meaning (blank row
instead of a rule between pages) and is independent of `width`. With
`width=None` they emit the escaped, newline-preserved source text and never call
`render_markdown_rows`; with an integer width they call it at that width.
`build()` and both `copy_text()` methods keep calling the methods without a
width, so `build()` stays the source view and `copy_text()` needs no change in
form. `display_body` passes its `width` (after `max(1, width)`) to every call of
these methods that needs snippet or content rows. Every call that reads only identity or error rows passes no width: the `_entry_lines(entries[index])[0]` call under `short_identity` in `web_search`, and the `_page_lines(entry)[0]` and `_page_lines(entry)[2][0]` calls in `web_extract`. A test compares
`copy_text()` against the source text for a Markdown fixture.

Keep `copy_text()` source-oriented. `copy_text` reads only the escaped,
newline-preserved fields, never the raw fields. Keep its current layout (entry
separators and identity rows); only the snippet/content source changes to
newline-preserved text. Return complete semantic source text with
Markdown syntax, preserved newlines, and escaped controls. The companion
spec's copy controls call this method and add no second copy source. Do not derive body
copy from formatted or clamped rows. Existing JSON/output/archive actions
retain their current sources. Inline content links do not create extra footer
artifacts or summary counts; those remain owned by entry URL interpretation.

### Behavior table

The following cases define the supported presentation.

| Returned content | Expected presentation |
| --- | --- |
| Heading, emphasis, list, quote, rule | Render Markdown structure using the active skin. |
| Inline code or fenced/indented code | Preserve literal code and indentation; wrap to width. |
| Paragraphs and soft line breaks | Preserve paragraph separation; use Markdown soft-break rules. |
| Table wider than the body | Wrap cells; if columns cannot fit, stack rows as `header: value` lines. Retain all text. |
| `[Guide](https://example.com/a?x=1)` | Show linked label; exact normalized `href` target passes `web_link_target`. |
| Empty destination, or non-actionable autolink equal to its label | Show the label only, or the text once. An actionable autolink keeps its label and link. |
| Relative, fragment-only, invalid, or non-HTTP destination | Show label and destination as literal text, without a link action. |
| Image syntax | Show alt text and destination as text; fetch nothing and create no image link. |
| Raw HTML or HTML comment | Show the supplied HTML as literal text; execute nothing. |
| `[red]literal[/red]` without a Markdown reference definition | Retain literal Rich tags; apply no Rich color instruction. |
| Bare URL in prose (no Markdown link syntax) | Literal text; no link, because linkify is off. |
| Escape/control sequence anywhere, including code or destination | Display escaped controls; create no control-bearing link. |
| Unclosed fence or unmatched emphasis | Use parser recovery; retain text without throwing. |
| Partial JSON during STREAMING | Retain the existing literal streaming presentation. |
| Explicit raw or other renderer override | Retain the selected renderer; do not force Markdown. |

### Acceptance criteria

Use synthetic search and extraction payloads through real completion dispatch
in a mounted `ToolPanel`. Capture evidence in
`docs/reports/2026-10-13-web-markdown/`; the implementation creates
this directory.

1. Complete both tools with headings, emphasis, paragraphs, lists, code,
   tables, HTML, images, and Rich tags. At HERO body content widths 40 and 100 (the width passed to the helper), inspect
   rendered rows and styles. All text remains reachable, Markdown structure
   is styled, and literal-only cases remain literal. Missing text or a row
   wider than the body fails. Use mounted tests and SVG captures from `App.export_screenshot()`.
2. Complete both tools with safe and unsafe inline destinations and controls.
   Inspect link styles and opener calls. Only validated HTTP(S) destinations
   are actionable; unsafe values remain visible. An unsafe target, changed
   entry URL target, or content-derived footer artifact fails. Use mounted
   tests and a terminal byte stream recorded with tmux `pipe-pane` through `~/.hermes/tui-e2e-harness/` for escape behavior.
3. Change HERO to DEFAULT, then HERO, and resize 100×35 to 40×20 and back. Resize further until the measured block
   width is below 40 and record that size. Below `MIN_BLOCK_COLS` (40,
   `hermes_cli/tui/tool_panel/layout_resolver.py:66`) the block shows the degenerate one-line form named in `docs/concept.md` "Minimum viable width"; content must return
   complete after resizing back.
   Check the `clamp_rows` values passed to `display_body` (concept.md “Body truncation contract”), omission markers, source order, page
   identity, and complete HERO content. Copy through actual panel actions.
   Changed raw data or width/density-dependent copy text fails. Use mounted
   tests; record physical scrolling and focus separately.

### Tests — 14 functions (`tests/tui/test_web_markdown.py`)

Parametrize shared cases for both tools where applicable.

- `test_snippet_keeps_markdown_structure_for_readable_results` — preserve
  newlines and indentation while retaining field precedence and absent rules,
  including the trailing `\x0b` fixture, whitespace-only `content` becoming
  `""`, and the `None` rules of `raw_snippet` and `raw_content`.
- `test_completed_web_markdown_formats_structure_for_reading` — headings,
  emphasis, paragraphs, lists, and quotes produce styled rows.
- `test_web_code_stays_literal_to_preserve_returned_examples` — code content
  and indentation survive Markdown rendering.
- `test_web_markdown_wraps_code_and_tables_without_losing_evidence` — also covers the stacked-table rules (empty header, empty cell, both empty, zero body rows in the fits and stacked cases); wide
  code/table fixtures retain all text within width, including the 6-column
  table at width 40 that stacks as `header: value` lines, the folding 2-column fixture, the nested-table fixture, a long tab-indented code line that wraps in the code element and then stays the same rows after `Text.wrap`, and an assertion that rows carry no trailing padding or background.
- `test_web_markdown_links_use_validated_targets_for_safe_navigation` — also covers `[]()` and an empty-label link, and a bare URL in prose (literal text, no link); safe
  destinations retain validated targets; relative, fragment-only, control,
  entity-encoded control, empty-destination, reference-style, autolink, and
  non-HTTP links give the outcomes of the behavior table: HTTP(S) is actionable with the `web_link_target` value; relative, fragment-only, non-HTTP, control-bearing, and entity-encoded-control destinations show `label (destination)` with no link; an empty destination shows the label only; an autolink equal to its label shows the text once. A non-ASCII and a
  space-bearing destination pin the `href` value.
- `test_web_images_and_html_cannot_fetch_or_execute_content` — also covers the `html_inline` rewrite; images and
  HTML remain readable text without fetching or actions; image text has no
  emoji prefix; covers empty alt, empty destination, both empty, the
  nested image-in-link fixture, and the multi-line `html_block` with indentation.
- `test_web_rich_tags_and_controls_cannot_change_terminal_state` — Rich tags
  and `:smile:` remain literal and controls remain escaped, including inside code.
- `test_markdown_it_version_pin_keeps_href_facts_valid` — asserts
  `markdown_it.__version__ == "4.0.0"`, so a changed parser version fails
  loudly before the href facts drift.
- `test_incomplete_markdown_keeps_content_discoverable` — unmatched syntax
  recovers without dropping content; covers the zero-row fallback (only link
  reference definitions) and the child-width fallback. At width 40, ordinary
  prose followed by deeply nested quotes or lists retains the complete escaped
  field as plain rows; every row fits and no partial styled rows remain.
- `test_markdown_density_counts_visible_rows_to_preserve_identity` — DEFAULT
  respects budgets and markers; HERO restores complete content.
- `test_web_body_copy_keeps_source_for_faithful_reuse` — full Markdown source
  survives copy, resize, and density changes; raw inspection is unchanged.
- `test_streaming_and_overrides_keep_their_selected_presentation` — partial
  JSON and explicit overrides do not enter Markdown completion rendering.
- `test_web_markdown_theme_follows_skin_without_fixed_colors` — every
  `markdown.*` default style key is overridden; no row carries a background
  or a color outside `SkinColors`; fenced code with an info string is plain
  `muted` text.
- `test_inline_links_do_not_change_source_counts_or_footer_actions` — entry
  URLs remain the summary/artifact owner.

## Implementation order and verification

Before writing code, complete the concept amendment and spec approval gates.
Run the relevant targeted baseline once through `scripts/run_tests.sh`.
Include `tests/tui/test_web_extraction.py`, `test_web_integration.py`,
`test_web_interpretation.py`, `test_web_search.py`,
`test_tool_body_renderer_regression.py`,
`test_renderer_registry_streaming.py`, and `tests/tui/test_invariants.py`.
Record the exact selected file list.
Run each new test as `scripts/run_tests.sh path::test_name`, then run one
combined verification with the same baseline targets plus the new file.
Compare failure names against baseline; fix every new failure. Do not run
the whole TUI directory. Report every skip and unavailable terminal check.

Update the TUI skill after implementation. No code, tests, captures, or
terminal checks are produced by this drafting task. Earlier deferred web
acceptance remains separate and does not count as evidence for this spec.

## Change control

Markdown review pass 14 on 2026-10-13 reports zero HIGH, MEDIUM, and LOW
issues. This spec is APPROVED through the review workflow. The user approved all five concept amendments on 2026-10-13 before implementation.
If approved behavior changes, return affected contracts to DRAFT and reset
their acceptance evidence. Set IMPLEMENTED only after code and tests merge.
Set Acceptance from recorded evidence, separately from lifecycle status.

## Implementation evidence — 2026-10-13

The five concept amendments were committed before the code change. The user
approval completes the concept gate. Implementation is complete on the branch;
Status remains APPROVED until code and tests merge. The approved combined
verification reports 610 passed, with no skips. Evidence and exact test targets
live in `docs/reports/2026-10-13-web-markdown/README.md`. Acceptance remains
partial because the shared panel does not enforce its documented width floor.
Native terminal clipboard and hyperlink browser receipt remain unverified.
