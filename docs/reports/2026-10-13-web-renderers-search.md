# Web renderer search evidence

WR-S1 and WR-S2 have complete search-body and entry-clamp implementations.
All new tests pass. Real terminal acceptance remains unverified. Extraction
and lifecycle integration remain pending; registry dispatch is unchanged.

## Scope and environment

Verification ends at `2026-10-13T13:40:09Z`. The baseline is `a8caeedeace`
on `feat/textual-migration`. This report accompanies the implementation
commit. Linux uses Python 3.11.13, pytest 9.0.2, and the repository virtual
environment. `scripts/run_tests.sh` uses four workers and deterministic UTC,
locale, and hash settings. Synthetic fixtures make no network requests.

The approved owner is `docs/web-renderers-concept.md`, W-1 through W-6 and
S-1 through S-5. `docs/concept.md`, “Body truncation contract,” owns priority
selection and density budgets. `docs/renderers-concept.md`, “Registry
registration,” owns tool-name dispatch. WR-L will enable the registry entry.

`body_renderers/base.py::priority_indices` owns ranked selection for both
rows and search entries. Stable ties keep earlier candidates; selected
indices retain source order. Supplied scores require one finite numeric
value per candidate. Production web rendering supplies no scores.
`base.py::web_omission_marker` owns omission labels and counts.

`body_renderers/web_search.py::WebSearchRenderer` owns complete logical
body text and snippet-first clamping. `_WebSearchLog` rebuilds on width
changes. Titles, snippets, disclosures, and URLs remain literal Rich text.
Only model-approved URLs receive exact link targets. Body copy preserves
complete semantic logical lines without display-clamp markers.

## Deterministic checks

All 10 named WR-S functions pass individually through wrapper selectors.
Parametrization produces 21 cases. All 21 pass in combined verification.

| Fixture | Expected assertion |
| --- | --- |
| Reversed provider positions and duplicate URLs | Preserve list order, original ordinals, both sources, and complete body copy. |
| Web/news groups and valid emptiness | Retain ordered headings and independent empty states. Reject other tool names and invalid envelopes. |
| Malformed slots, fields, and groups | Preserve original slots, field disclosures, and complete counts. |
| Long Unicode snippet | Retain the final sentinel through HERO scrolling beyond historical clipping limits. |
| Markup, terminal controls, and unsafe URLs | Render literal text; only the exact safe target appears in link spans. |
| Scored priority helper | Preserve source order and stable ties; reject malformed and nonfinite score vectors. |
| Absent scores | Use the shared earlier-candidate fallback through the same helper. |
| Three long snippets | Remove later snippet tails before source identity; disclose each clipped snippet. |
| Budgets 0, 1, 2, 3, 4, and 8 at widths 40 and 100 | Stay within rows and terminal cells; retain omission counts and malformed-group disclosures. |
| BodyPane density changes and resizing | Restore complete content through DEFAULT, HERO, COMPACT, TRACE, and resize without changing raw payloads. |

The existing scored row-clamp regression also passes individually:
`test_truncation_bias_slow_renderer.py::TestClampApplication::test_priority_bias_search`.
Its first attempted selector used a nonexistent class; that attempt runs no
test. The corrected selector passes.

## Regression comparison

Baseline uses the ten targeted files in the realization plan. Verification
uses those same files plus `test_web_interpretation.py` and
`test_web_search.py`.

```text
Baseline:     5 failed, 712 passed in 81.99s
Verification: 7 failed, 874 passed in 85.29s
```

Five failures precede WR-S and remain unchanged:

- `test_body_renderers_v3.py::TestEmptyStateRenderer::test_empty_widget_is_static`
- `test_body_renderers_v3.py::TestFallbackRenderer::test_fallback_build_widget`
- `test_result_summary_v2.py::TestShellResultV4::test_timeout`
- `test_result_summary_v2.py::TestWebResultV4::test_timeout`
- `test_result_summary_v2.py::TestMcpResultV4::test_disconnect_error`

Two new invariant failures are corrected after combined verification:

- `TestILRZ1::test_il_rz_1_on_resize_has_delta_gate` requires an explicit width
  delta gate. The widget compares width before calling its parent handler.
- `TestILMCP1Gate::test_every_can_render_canonicalises_mcp_names` requires
  canonicalization or a documented exemption. WR-S explicitly accepts only
  the built-in `web_search` envelope; MCP tools retain existing renderers.

Both invariant selectors pass individually after corrections. The new
`test_search_density_and_resize_restore_complete_sources` also passes again
on the corrected code. The 12 small-budget cases pass again after adding
exact-link assertions for shortened labels. No third combined pass occurs. No new failure remains
in these checks. The combined run is not a green suite. No selected case is
skipped or marked xfail.

## Captures and remaining acceptance

Mounted Textual harness captures use one synthetic fixture with two groups,
a long snippet, literal title markup, and one malformed source. DEFAULT
has 12 rows at both widths. HERO has 19 rows at width 40 and 14 at width 100.

- [DEFAULT, width 40](2026-10-13-web-search-default-40.svg)
- [DEFAULT, width 100](2026-10-13-web-search-default-100.svg)
- [HERO, width 40](2026-10-13-web-search-hero-40.svg)
- [HERO, width 100](2026-10-13-web-search-hero-100.svg)

A separate scrolling fixture confirms that the final Unicode-snippet sentinel
appears in the exported terminal viewport after scrolling. These captures
establish harness evidence. Real terminal mouse navigation, external browser
launching, and the full WR-L visual matrix do not run. Search acceptance
therefore remains partial.

## Hygiene and deferred work

The TUI development skill and module map record the shared helper ownership,
resize behavior, RichLog configuration, and density test pattern. No matching
user-authored skill exists in the Codex skill directories. Project, feedback,
user, and reference memory writes are skipped: no new durable fact exists
outside source, specs, git history, and this report.

The repository full suite and complete TUI directory do not run. The approved
plan uses bounded Textual targets; the project prohibits the complete TUI
run. No new dependency, producer change, gateway change, or concept change
occurs. The existing best-effort skin lookup in `base.py` has an explicit
exception-swallow justification and remains unchanged.

WR-E is next. WR-L retains both registry entries, lifecycle integration,
summary/action integration, and final terminal acceptance.
