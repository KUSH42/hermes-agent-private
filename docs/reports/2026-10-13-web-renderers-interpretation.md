# Web renderer interpretation evidence

WR-I1 and WR-I2 have a complete shared model and passing deterministic tests.
Search bodies, extraction bodies, and lifecycle integration remain pending.
Full renderer acceptance remains unverified.

## Scope and environment

Verification ends at `2026-10-13T13:17:23Z`. The source baseline is
`733f03fad96` on `feat/textual-migration`. This report accompanies the WR-I
implementation commit; the commit contains the verified source changes.
The environment uses Linux, Python 3.11.13, pytest 9.0.2, and the repository
virtual environment. The test wrapper sets UTC and deterministic locale and
hash values. Tests use synthetic fixtures and make no network calls.

The approved owner is `docs/web-renderers-concept.md`, W-2 through W-6,
S-3/S-4, and E-2/E-4/E-5. The implementation owner is
`hermes_cli/tui/web_result_model.py`. The caller retains the raw payload.
No registry entry or renderer consumer is enabled in this phase.

## Deterministic checks

All 17 named WR-I test functions pass individually through
`scripts/run_tests.sh tests/tui/test_web_interpretation.py::<test_name>`.
Parametrization produces 143 test cases. All 143 also pass in the combined
verification run. Tests establish the following assertions:

| Fixture IDs | Expected assertions |
| --- | --- |
| Provider order and web/news groups | Preserve provider order, group identity, original ordinals, empty groups, and duplicate sources. |
| Missing fields and malformed entries | Apply title and snippet fallbacks without coercion; retain malformed slots and exact field disclosures. |
| Invalid envelopes | Return `None` rather than inventing a successful zero count. |
| Paragraphs and policy metadata | Preserve page layout; recognize producer-shaped policy objects; disclose invalid metadata. |
| Complete counts | Include malformed list slots; count each error/policy page once. |
| HTTP targets and malformed URLs | Preserve safe targets exactly; reject non-HTTP schemes, missing hosts, and parse failures. |
| All 65 Unicode `Cc` code points | Reject controls before URL parsing can remove them. |
| Markup, OSC, and CSI text | Escape terminal controls; preserve markup as literal characters, paragraphs, and tabs. |

The tests assert frozen entries and tuple collections. The model stores no
raw JSON copy. URL actions and Rich spans require WR-S/WR-E/WR-L evidence;
these helper tests do not establish terminal safety for existing renderers.

## Regression comparison

The baseline uses the ten targeted files listed in the realization plan.
Verification uses those same targets plus `test_web_interpretation.py`.
Both commands use `scripts/run_tests.sh` with four workers.

```text
Baseline:     5 failed, 712 passed in 82.92s
Verification: 8 failed, 852 passed in 96.81s
```

Five failures are present before implementation:

- `test_body_renderers_v3.py::TestEmptyStateRenderer::test_empty_widget_is_static`
- `test_body_renderers_v3.py::TestFallbackRenderer::test_fallback_build_widget`
- `test_result_summary_v2.py::TestShellResultV4::test_timeout`
- `test_result_summary_v2.py::TestMcpResultV4::test_disconnect_error`
- `test_result_summary_v2.py::TestWebResultV4::test_timeout`

The first two failures concern existing widget expectations. The other three
concern existing string error-kind fixtures. WR-I does not change those paths.

Three new invariant failures require explicit exception-comment tags and at
least six explanation words after the scanner's justification token. The
handlers retain their intended fallback behavior. After comment corrections,
each failed invariant passes through its individual pytest selector:

```text
TestILEX1::test_il_ex_1_no_silent_swallow: 1 passed in 1.38s
test_ilex_2_no_untagged_swallows:          1 passed in 1.32s
test_il8_justification_specificity:       1 passed in 1.33s
```

No new failure remains in the checks above. No third combined run occurred.
The combined run does not represent a green suite. No selected test is skipped
or marked xfail.

## Remaining work and hygiene

WR-S, WR-E, and WR-L remain unimplemented. No visual capture or real terminal
check runs in this phase. Tests outside the plan's targeted scope do not run;
the repository prohibits running the complete TUI directory.

The repository plan index had stale draft status and a 51-test estimate. The
approved source headers and later six-pass review record take precedence.
The index now records APPROVED and 52 estimated tests.

The TUI development skill and module map describe the model API and ownership.
No matching user-authored skill exists under the Codex skill directories.
Project, feedback, user, and reference memory writes are skipped: this phase
produces no durable fact beyond the source, specs, and this tracked report.
No dependency update, producer change, or gateway change occurs.
