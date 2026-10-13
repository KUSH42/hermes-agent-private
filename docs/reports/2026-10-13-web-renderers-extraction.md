# Web renderer extraction evidence

WR-E1 and WR-E2 have complete page-body and tail-clamp implementations.
All 33 extraction cases pass. Registry integration and real terminal acceptance
remain pending. The targeted regression pass retains five baseline failures.

## Scope and environment

Verification ends at `2026-10-13T13:51:13Z`. The baseline is `d4cdf50f791`
on `feat/textual-migration`. This report accompanies the implementation commit.
The repository virtual environment uses Python 3.11.13 and pytest 9.0.2.
`scripts/run_tests.sh` runs four workers with UTC, locale, and hash settings.
Synthetic fixtures make no network requests.

`docs/web-renderers-concept.md`, W-1 through W-6 and E-1 through E-5, owns
literal data, page presentation, and page-error semantics. `docs/concept.md`,
“Per-tier behavior contract” and “Body truncation contract,” owns density
budgets and tail selection. `docs/renderers-concept.md`, “Lifecycle hooks”
and “Registry registration,” owns mounting and dispatch. WR-L retains dispatch.

## Implementation and checks

`WebExtractRenderer` builds page sections in original order. Each section
contains ordinal/title, nonblank URL, content, error, policy label,
disclosures, and the applicable empty state. Shared grammar rules separate
pages. Body copy uses complete logical lines with blank page separators;
copy excludes decorative rules and display omissions. Model-owned literal
text and URL validation preserve exact safe link targets and raw payloads.
Page errors do not change whole-call state.

`base.py::tail_indices` owns suffix selection for row clamps and extraction
candidates. The existing earlier-row marker stays unchanged. A one-row tail
budget now retains only the marker; Python's previous `[-0:]` slice retained
all rows. The named identity test checks this boundary and the existing
three-row marker behavior.

DEFAULT wraps evidence rows, selects suffixes, and restores each represented
page's identity, errors, policy labels, and disclosures. The renderer measures
restored sections and omission markers against the resolver budget.
The final one-candidate attempt shortens identity and oversized error labels
with visible ellipses. Link targets stay complete. If required context cannot
fit, a counted summary replaces page content. HERO rebuilds complete content.
`base.py::web_omission_marker` owns page, page-error, content-row, and
error-row omission wording alongside the existing search wording.

All 12 named functions run individually through wrapper selectors. The
33 parametrized cases cover these fixtures.

| Fixture | Expected assertion |
| --- | --- |
| Paragraphs, blank lines, indentation, tabs, Markdown, and a long Unicode page | Preserve semantic copy and reach the final sentinel through HERO scrolling. |
| Duplicate titles and URLs | Keep separate sections with original ordinals and zero-error summary. |
| Success beside a page failure | Display both sections and preserve runtime state. |
| Partial content, error, and policy metadata | Display content and both status labels; count the page once. |
| Policy-only page | Display the policy label without an invented error string or empty-success label. |
| Empty list, missing fields, malformed slots/fields/policy, and blank content/errors | Keep empty and malformed states distinct, with complete counts. |
| Literal markup, terminal controls, unsafe URLs, and denied state | Keep data inert, link only exact approved targets, and render denial once across resize. |
| Long content at widths 40 and 100 | Retain page identity with newest content and marked earlier omissions. |
| Content/error/policy/disclosure/empty final pages | Seed selection with the newest evidence and keep distinct sections. |
| Omitted failed page and oversized error/title/URL | Disclose omitted errors and clipped labels; retain full HERO/copy data and safe targets. |
| Mounted budgets 0, 1, 2, 3, and the resolver DEFAULT budget at widths 40 and 100 | Fit row/cell budgets and avoid unidentified content. |
| Mounted density cycles and resize | Restore paragraphs, indentation, errors, semantic copy, and unchanged raw output. |

The first individual pass finds a duplicated denied marker. Rendering denial
only after layout fixes the duplicate; its single-test rerun passes.
One error-clamp assertion incorrectly requires content in the final suffix.
The approved policy selects the newest error evidence in that fixture.
The corrected test requires the content omission marker; both widths pass.
The combined verification includes both corrections.

## Regression comparison

Baseline and verification use the ten existing targets in the realization
plan, plus the completed interpretation and search tests. Verification adds
`tests/tui/test_web_extraction.py`.

```text
Baseline:     5 failed, 876 passed in 84.98s
Verification: 5 failed, 909 passed in 82.84s
```

All five failures precede WR-E and remain unchanged.

- `test_body_renderers_v3.py::TestEmptyStateRenderer::test_empty_widget_is_static`
- `test_body_renderers_v3.py::TestFallbackRenderer::test_fallback_build_widget`
- `test_result_summary_v2.py::TestShellResultV4::test_timeout`
- `test_result_summary_v2.py::TestWebResultV4::test_timeout`
- `test_result_summary_v2.py::TestMcpResultV4::test_disconnect_error`

No selected test is skipped or marked xfail. No new failure remains.
The combined run is not a green suite. No third combined run occurs.
An additional active-DEFAULT resize assertion is added after verification;
the changed density/resize function passes individually on the final code.

## Mounted captures and remaining acceptance

One synthetic fixture contains literal Markdown, paragraphs, indentation,
partial content with an error, and a policy-only page. DEFAULT uses nine
rows at both widths. HERO uses 37 rows at width 40 and 24 at width 100.
A separate scrolling fixture reaches the final long-page sentinel.

- [DEFAULT, width 40](2026-10-13-web-extraction-default-40.svg)
- [DEFAULT, width 100](2026-10-13-web-extraction-default-100.svg)
- [HERO, width 40](2026-10-13-web-extraction-hero-40.svg)
- [HERO, width 100](2026-10-13-web-extraction-hero-100.svg)

Captures establish mounted harness evidence. Real terminal mouse navigation,
external browser launch, and the full WR-L acceptance matrix do not run.
Acceptance remains partial. Both semantic renderer registry entries remain
pending under WR-L, along with lifecycle, summary, and action integration.

## Hygiene and skipped checks

The repository TUI development skill and module map record shared suffix
ownership, restored page context, compact markers, and resize/denial behavior.
No matching user-authored skill exists under the Codex skill directories.
Skill append there is skipped. Project, feedback, user, and reference memory
writes are skipped: source, specs, git history, and this report record the
new facts. No memory index change requires synchronization.

The full repository suite and complete TUI directory do not run. The project
prohibits a complete TUI run and selects bounded renderer targets. Tests
outside those targets provide no acceptance evidence. Repository-wide npm
formatting is skipped because this task uses the Python/Textual workflow;
whitespace and documentation links are checked directly.

No new dependency, producer, gateway, or concept change occurs.
The existing skin-lookup catch in `base.py` has an explicit swallow
justification and remains unchanged. No new exception handler is added.
