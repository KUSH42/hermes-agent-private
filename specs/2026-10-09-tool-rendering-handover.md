# Tool rendering remediation — handover (2026-10-09)

Branch: `feat/textual-migration`. Latest work: `e7a49cb8276` (N1 read forwarding, N2 search pagination).

## Spec status (files in `~/.hermes/`)

| Spec | Status |
| --- | --- |
| baseline-motion-theme, baseline-recovery, baseline-search, baseline-url | IMPLEMENTED |
| normalization (N1, N2) | IMPLEMENTED |
| lifecycle-stale-events | IMPLEMENTED |
| lifecycle-retry | IMPLEMENTED (L-R1) |
| tool-retry-runtime (L-R2) | IMPLEMENTED (commits eea6a551224, b99c423499c, 62abe81df30) |
| lifecycle-approval | DRAFT |
| lifecycle-approval-callback | DRAFT (split from lifecycle-approval 2026-10-11) |

Rule: do not implement a DRAFT spec. Each needs the review loop first (user asks for it), then APPROVED.

## Open items, none approved

Normalization spec "Deferred scope" items. Each needs a new spec or a user decision.

1. Read summary and copy count envelope bytes. Decision needed: returned-content UTF-8 bytes (recommended) or whole-file size.
2. Search body modes (files, count, empty). Needs a mode-aware contract. Recommended: file rows, count rows, "no results" message.
3. Truncated search body recognition. The summary now shows the chip, but the mounted body is not repaired.
4. Static verbose completion with no start callback calls an absent app facade. Decision needed: is that lifecycle supported?
5. Next-page action: the `retry` action carries offset 50, but no dispatch consumes it. Excluded from N2.

Suggested grouping: one spec for items 1 and 3 (read/search body and summary), one for item 5, item 4 after a lifecycle decision.

## Open findings from the N1/N2 work

- `tests/tui/test_tool_body_compose.py::TestB1ActionChipsRow::test_action_chip_text_format` and `::test_action_chip_copy_err_has_error_class` fail on unchanged code (label `c copy body` vs `[c] copy body`). Not fixed.
- ruff F-rule hit at `hermes_cli/tui/tool_result_parse.py:124` (`global _RECOVERY_BY_CATEGORY`). Not mine; check against the `test_ruff_f841_f821_baseline` gate.
- Search error results now keep the truncation hint in their error text (parse no longer strips for SEARCH). No test covers it.
- Chip text changed `+N more` to `truncated`. Any docs or skin text that quote the old label are unchecked.
- `docs/concept.md` unchanged; its `render` reference is stale (renderer uses `build_widget`).

## Verification commands

`scripts/run_tests.sh tests/tui/test_tool_call_lifecycle_regression.py tests/tui/test_tool_result_parse.py tests/tui/test_invariants.py -q`
Last result: 293 passed. Never run the whole `tests/tui/` directory.

## Not verified

Real tool execution and physical TUI appearance. Stage notes in `hermes-agent/docs/reports/2026-10-08-tool-rendering-*.md` own the observations.
