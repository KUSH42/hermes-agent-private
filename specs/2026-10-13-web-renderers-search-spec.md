# Web renderers — search body and entry clamping

**Status:** APPROVED
**Implementation:** complete
**Acceptance:** partial
**Date:** 2026-10-13
**Branch base:** `feat/textual-migration`
**Source revision:** `9bd8ee4da3e`
**Addresses:** WR-S1, WR-S2
**Test file:** `tests/tui/test_web_search.py`
**Estimated tests:** 10
**Plan:** [2026-10-13-web-renderers-plan.md](2026-10-13-web-renderers-plan.md)

## Summary

Show search sources in provider order. Make DEFAULT omissions explicit and
make every returned source readable in HERO.

## Shared requirements

The approved owner is `docs/web-renderers-concept.md`, version 0.1.
Producer schemas remain owned by `tools/web_tools.py` and
`plugins/web/firecrawl/provider.py`. Do not change those producers.
`docs/concept.md`, “Per-tier behavior contract” and “Body truncation
contract,” owns PHASE × KIND × DENSITY and row budgets.
`docs/renderers-concept.md`, “Lifecycle hooks,” “Registry registration,”
and “Swap semantics,” owns renderer dispatch and mounting.

The implementation checkpoint below records WR-S evidence. The requirements
remain approved. Use synthetic fixtures and no network calls.

## WR-S1 — Render both source groups as semantic entries

### Problem

`hermes_cli/tui/body_renderers/search.py:109–115` clips snippets to 180
characters. Its JSON parser returns the first recognized group at lines
172–182. `streaming.py:533–582` implements a separate presentation with a
120-cell snippet limit. Search ordinals use file-line gutters.

### Fix

Depend on WR-I. Add `WebSearchRenderer` in
`hermes_cli/tui/body_renderers/web_search.py`. Use the documented
`_kind_axis_keyed = False`, `supports_streaming = False`,
`kind = ResultKind.SEARCH`, and `truncation_bias = "priority"` properties.
Accept only `payload.tool_name == "web_search"` with a recognized model.
Registration belongs to WR-L, not this issue.

Build literal Rich text from the model. Show ordinal and title, then URL,
then wrapped snippet and disclosures. Ordinals refer to source-list positions;
do not use file-line gutters or editor navigation. If both lists exist, show
`Web results` then `News results`. Each empty group shows `No results`.
A single group omits its heading. Preserve duplicates.

Use `SkinColors` and existing grammar rules in `_grammar.py`. Use
`Style(link=...)` only for model-approved URLs. Show unsafe URLs as literal
text. HERO uses a scrollable `CopyableRichLog` with full returned strings.
Implement `summary_line` from the model's total as `<N> results`.

Implement `copy_text()` so `_swap_renderer_impl` keeps normalized source text
as body-copy output rather than falling back to raw JSON. Return the complete
semantic body as plain logical lines before wrapping or density clamping.
Use the same group headings, ordinal/title, nonblank URL, normalized snippet,
disclosures, and empty states as WR-S1, in that order. Separate entries with
one blank line. Apply `literal_web_text` to data, omit styles and decorative
rules, and include no display-clamp markers. This extends source coverage
without changing body-copy into raw-payload copy. Raw inspection and existing
JSON/output-copy sources remain owned by their current action paths.
Forced overrides keep their own copy behavior; reverting restores this output.

### Behavior table

S-1 through S-5 in the owner define field behavior.

| Case | Body |
| --- | --- |
| Two lists | Two ordered groups, with independent ordinals |
| Empty group | `No results` inside the group |
| Duplicate URL with different snippets | Both entries |
| Malformed entry or field | Original slot or field disclosure |
| Missing title | Model-owned fallback |

### Acceptance criteria

Create `ToolPayload` fixtures for every table row. Call the renderer's
`build_widget` with HERO in a mounted Textual harness. Read the complete
body through scrolling. Assert both groups, original ordinals, complete
snippets, literal spans, and exact link targets. Any lost field or source
fails. Record test output and captures in the search evidence report.

### Tests (5)

- `test_search_body_preserves_source_choice_order` — reversed positions,
  duplicates, and ordinals retain provider identity.
- `test_search_body_displays_both_groups_and_empty_states` — sources and
  valid emptiness remain visible together.
- `test_search_body_discloses_malformed_source_fields` — malformed inputs
  remain readable and never raise during widget construction.
- `test_search_hero_retains_complete_snippets` — a long Unicode snippet
  survives scrolling beyond both historical clipping thresholds.
- `test_search_body_links_only_model_approved_targets` — unsafe URLs and
  markup remain literal; safe spans carry the exact target.

## WR-S2 — Clamp entries through the shared priority owner

### Problem

`body_renderers/base.py:185–193` ranks rows, not result entries.
`base.py:220–224` clamps raw JSON when `clamp_rows` is supplied.
Neither path preserves title/URL identity within a semantic search entry.

### Fix

Extract the selection operation from `BodyRenderer._priority_clamp` into
`base.py::priority_indices(count, keep_count, scores=None)`. Both the existing
row clamp and `WebSearchRenderer` must call that function. Preserve descending
score order, stable ties, original display order, and the existing earlier-row
fallback. Keep the shared omission marker formatting in the base owner.
Do not change any other renderer's selection result.

Treat each search entry as one priority candidate, flattened in Web-then-News
order. Production web rendering always passes `scores=None`: the model has
no score field. Provider `position` is not a score. Scored tests exercise
`priority_indices` directly, not a new renderer input. The helper requires
exactly `count` finite numeric scores when supplied; otherwise raise
`ValueError`. Existing row-clamp callers retain their current valid inputs.
Stable ties keep earlier candidates first; returned indices use source order.

Override `build_widget` for search so DEFAULT clamps semantic display rows,
never raw JSON. Read the row budget from the supplied decision/clamp and
width from the existing viewport layout. Add no renderer-local budget.
Count wrapped terminal-cell rows with Rich's existing wrapping behavior.

Start with the complete wrapped body. If the body fits, return it unchanged.
Otherwise use this deterministic reduction loop:

1. Keep all entries initially. Count headings, empty groups, separators,
   disclosures, and every omission marker inside the row budget.
2. Remove the last retained wrapped snippet row from the lowest-ranked entry
   that still has snippet rows. Earlier entries rank higher with absent scores.
   Keep the remaining snippet prefix. Add one marker for that clipped snippet.
   Repeat until the body fits or every retained snippet has zero content rows.
3. If the body still exceeds the budget, decrease the candidate count by one
   and call `priority_indices`. Repeat selection until the body fits or one
   entry remains. Reuse the reduced snippets; do not restore their rows here.
4. If one entry remains and its identity still exceeds the budget, shorten its
   title and URL labels to one row each. Keep its ordinal and use a visible
   ellipsis for each shortened label. Preserve the exact safe link target.
   Omit the URL row when the model has no nonblank URL.
5. If required identity, disclosures, headings, and markers still do not fit,
   show only a counted omission summary. Include all entries and malformed
   entry counts in that summary. Also count hidden group-level disclosures,
   including malformed siblings beside an empty valid group. Use plain
   `No results` only when no disclosure is hidden.

Render selected entries in original source order with their original ordinals.
The omitted-entry marker covers disclosures on omitted entries and counts
omitted malformed entries. A retained entry keeps its disclosures; the loop
must not drop those disclosures separately. Never show an orphan snippet.

Shared marker formatting remains owned by `base.py`. Add a single-row compact
form there for web omission counts, sized to the available terminal cells.
The compact summary includes omitted entry count, omitted malformed-entry
count when nonzero, and omitted group-disclosure count when nonzero. Empty
results with hidden group disclosures show `No results · N fields omitted`.
For `{"data":{"web":[],"news":7}}`, use
`No results · 1 field omitted` when the full disclosure cannot fit. The model
owns field identities; `base.py` owns these omission labels and counts.
HERO restores `Unrecognized field: data.news`. Keep numeric counts and shorten
labels first; at the supported widths 40 and
100 the marker must fit one row. Count wrapped markers at other widths and
fall back to the available row budget. Zero rows use TRACE suppression.
HERO bypasses all display clamping.

### Behavior table

The row budget belongs to the layout resolver, including degenerate budgets.

| Density or pressure | Result |
| --- | --- |
| HERO | Complete titles, URLs, snippets, and disclosures |
| DEFAULT fits | Complete semantic entries |
| DEFAULT needs space | Snippet rows reduce before source identity |
| DEFAULT still exceeds budget | Shared priority selection removes entries |
| Too few rows for one entry | Counted omission summary; no orphan snippet |
| COMPACT | Model-derived total before truncation |
| TRACE | Shared body suppression |

### Acceptance criteria

Mount search fixtures with more entries than the resolver budget. Apply
DEFAULT through `BodyPane.apply_density`, then HERO and resize at widths
40 and 100. Assert displayed row count never exceeds the supplied clamp,
selected ordinals retain source order, each removal is disclosed, and HERO
restores complete data. Include explicit aligned scores to prove priority
selection through direct helper fixtures and absent scores through the renderer.
For equal helper scores, assert earlier indices win. For three entries with
one-row titles, URLs, and three-row snippets, assert later snippet tails drop
first. Budgets one and two must show a counted summary when identity plus
required markers cannot fit. Any second ranking
rule, changed raw data, or orphan row fails. Record tests and captures.

### Tests (5)

- `test_search_priority_selection_preserves_source_order` — direct helper
  fixtures cover scores, stable ties, and invalid score vectors; production
  renderer fixtures use absent scores and preserve original ordinals.
- `test_search_absent_scores_use_shared_earlier_fallback` — no renderer-local
  priority rule can alter source selection.
- `test_search_default_reduces_snippets_before_source_identity` — each
  clipped snippet is marked before title/URL pairs disappear.
- `test_search_small_budgets_never_leave_orphan_snippets` — parameterize zero,
  one, and two rows, long labels, and empty groups to enforce the budget.
  For an empty valid group beside a malformed sibling, assert
  `No results · 1 field omitted` at one row and the complete field disclosure
  at two rows when both rows fit the viewport width.
- `test_search_density_and_resize_restore_complete_sources` — DEFAULT,
  HERO, COMPACT, and TRACE preserve raw data and complete link targets.

## Implementation order

1. Complete WR-I.
2. Implement WR-S1 before clamping.
3. Implement WR-S2 and verify existing priority-clamp regression tests.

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

Use `tests/tui/test_web_search.py`. Group tests by the
issue IDs below. Parametrized cases count as one estimated test function.
Use `ToolPayload`, `types.SimpleNamespace`, and targeted mocks. Mount a
Textual widget only when the check needs density, wrapping, or lifecycle.
The test lists below contain 10 proposed test functions.

## WR-S implementation checkpoint

WR-S1 and WR-S2 have complete body and clamp implementations. All 10 named
functions pass individually (21 parametrized cases). The combined pass has
874 passes, five baseline failures, and two new invariant failures. Both new
invariants pass individually after corrections; the density/resize test also
passes on the corrected code. No third combined run occurs.

See [search evidence](hermes-agent/docs/reports/2026-10-13-web-renderers-search.md)
for captures and skipped checks. Registry wiring remains deferred to WR-L.
Acceptance remains partial because real terminal checks do not run. Status
stays APPROVED until code and tests merge under the realization plan.
