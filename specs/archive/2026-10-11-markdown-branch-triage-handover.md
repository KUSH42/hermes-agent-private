# Markdown branch triage handover

Date: 2026-10-11
Scope: `feat/markdown-stateful-blocks` (54 commits not in HEAD by `git cherry`) versus HEAD `feat/textual-migration`.
Status: ALL DONE 2026-10-11. Steps 1 to 3 triage; step 4 port committed (366 pass, 1 pre-existing failure).

## Result (steps 1 to 3)

No real regression found. HEAD has no markdown behavior that the branch has and HEAD lacks.

Method: ran the branch's `tests/test_rich_output.py` (352 tests) against HEAD's `agent/rich_output.py`.
Two removed private constants (`_DIFF_BG_ADD_HL`, `_DIFF_BG_DEL_HL`) broke collection.
I shimmed them with the branch values in a temporary test copy. The copy and the scratch worktree are deleted.

Counts: 323 pass, 29 fail. 1 failure also fails on HEAD's own test file (`TestApplyInlineMarkdown::test_image_placeholder`, pre-existing, not part of this task). 28 failures are branch-only.

## Classification of the 28 branch-only failures (all STALE EXPECTATION)

| Group | Approx. count | Cause | Evidence |
|---|---|---|---|
| Inline code background `\x1b[48;5;237m` missing | about 17 | HEAD renders inline code as fg `\x1b[97m` with no background. | Commit `937f367c0f7` (skin wiring); HEAD's own tests pass. |
| Link, task-list and ref-link SGR format (`\x1b[4m`, `\x1b[1;32m`, `\x1b[38;2;88;166;255m`) | about 8 | HEAD merges SGR codes (`4;38;2;88;166;255`, `1;38;2;76;175;80`). | HEAD's own tests use `re.search(r"\x1b\[4[;m]", ...)`. |
| Image output contains `file://img.png` | 1 to 2 | HEAD emits an OSC 8 hyperlink for images. | Commit `51f6e0c3ba9`. |
| Diff highlight colours (`#b43030`, `48;2;180;48;48`) | 2 to 3 | HEAD uses two skin shades per changed span (`#781414`, `#9b1c1c`). Paired highlights still appear in HEAD output. | Commit `937f367c0f7`. |

Counts are approximate: I grouped by failure message and did not tally each test. Total is 28. The group split does not change the conclusion.

The exact failing test names were in `$CLAUDE_JOB_DIR/tmp/only.txt` and are not kept. Regenerate them only if you need them (see Commands).

## Open item (step 4, LOW effort)

Branch tests that HEAD's test file lacks (they PASS on HEAD source, so behavior is correct, coverage is missing):
- `TestFormatResponseResetSuffix` (5 tests): `test_reset_suffix_default_empty_string`, `test_reset_suffix_empty_string_behaves_like_default`, `test_reset_suffix_not_leaked_into_code_blocks`, `test_reset_suffix_present_after_bold`, `test_reset_suffix_present_after_inline_code`.

Steps:
1. Run `git show feat/markdown-stateful-blocks:tests/test_rich_output.py` and copy the class `TestFormatResponseResetSuffix` into `tests/test_rich_output.py`.
2. Check each test has a name or docstring that says why the behavior matters (rule 9).
3. Run `python -m pytest tests/test_rich_output.py -q -n0`. Expected: only the pre-existing `test_image_placeholder` fails.
4. Commit: `test(agent): port reset-suffix tests for format_response`.
5. Mark the branch SUPERSEDED in ledger Part 4 and in item 5 of `2026-10-10-upstream-gap-handover.md`.

## Stop rules

- Do not port the 28 stale tests. HEAD's own tests already cover the new behavior.
- Do not change `agent/rich_output.py`.
- Do not run `tests/tui/`.
- After step 5, stop. Do not start the next branch without a user "go".

## Commands

- Branch tests: `git show feat/markdown-stateful-blocks:tests/test_rich_output.py`
- HEAD baseline: `python -m pytest tests/test_rich_output.py -q -n0` (361 pass, 1 pre-existing failure)

## Next after this

Remaining markdown and rich branches: `pr-4582` (53), `pr-5084` (42), `kush42/pr5084-followup` (43), `pr-4513` (37). The same method applies: run the branch tests against HEAD source, then classify. Raise effort only for the classify step.


## Per-branch results (moved from HANDOVER.md 2026-10-11)

Scope: `feat/markdown-stateful-blocks` (54 commits not in HEAD) versus HEAD. Result: no real regression. HEAD has no markdown behavior that the branch has and HEAD lacks.

Method: ran the branch's `tests/test_rich_output.py` against HEAD's `agent/rich_output.py`. Counts: 323 pass, 29 fail. One failure (`TestApplyInlineMarkdown::test_image_placeholder`) also fails on HEAD's own file. The other 28 are stale expectations:
- about 17: inline code background `\x1b[48;5;237m` missing; HEAD uses fg `\x1b[97m` (commit `937f367c0f7`).
- about 8: link, task-list and ref-link SGR codes are merged in HEAD.
- 1 to 2: image output uses an OSC 8 hyperlink (commit `51f6e0c3ba9`).
- 2 to 3: diff highlight uses two skin shades (commit `937f367c0f7`).

Step 4 port is committed: `TestFormatResponseResetSuffix` (5 tests). `tests/test_rich_output.py`: 366 pass, 1 pre-existing failure.

`pr-4582` (53 commits) result: no real regression. Ran its `test_rich_output.py`, `test_theme_integration.py`, `test_display.py` against HEAD: 449 pass, 19 fail, all stale:
- 8 `TestApplyInlineMarkdown`: same inline-code fg and image OSC 8 causes as above.
- 4 intra-diff tests expect a bold changed span; HEAD uses two skin shades (`937f367c0f7`).
- 7 `test_theme_integration.py`: import private helpers (`_pt_style`, `_build_skin_config`, `_BUILTIN_SKINS`) that HEAD refactored away. HEAD keeps the feature (`SkinConfig.syntax_scheme`, `SYNTAX_SCHEMES`, `tests/tui/test_skin_palette.py`). Assumption: not checked one by one.
No port made. Working tree unchanged.

`pr-5084` (42 commits; adds `agent/rich_output.py`, `agent/display.py` and `cli.py` changes, `/markdown` toggle) result: no real regression. Its two test files fail to import on HEAD (`_DIFF_BG_ADD_HL`, `_DIFF_BG_DEL_HL` in `agent.rich_output`; `_HIGHLIGHT_MAX_LINES` in `agent.display`). With stub values for those names: 372 pass, 40 fail, all stale:
- about 31: inline-code fg, link, bare-URL, task-list, ref-link and image SGR changes (same causes as above).
- 3 `TestParseDiffFilename`: HEAD keeps the full path in diff headers (`578310c87e5`); the branch strips it.
- 3 intra-diff/pairing tests use the removed bright-bg constants; HEAD uses skin shades (`937f367c0f7`).
- 2 `TestHighlightTruncation`: HEAD names the limit `_PREVIEW_MAX_LINES` (`agent/display.py:707`) and has a setter; the stubbed constant breaks the tests.
Not checked: the `/markdown` toggle and fast-path detection (commit `c21192530dd`) in `cli.py`; no test file covers them. Ported 2026-10-11 as `003ae370729` (`/markdown`, alias `/md`). Off keeps tables framed and does not gate the inline-code-label site. Overlap: env `HERMES_MARKDOWN=0` (`MARKDOWN_ENABLED`, `response_flow.py:63`) already disables the engine at import time. The new toggle is a separate runtime style gate. Decision 2026-10-11: keep both; the module docstring now names the difference.
One port: the `/markdown` toggle. No other port.

`kush42/pr5084-followup` (43 commits = `pr-5084` plus `1811505ecf3`) result: no real regression, no port. Only `1811505ecf3` is new; its 4 fixes on HEAD:
- `_parse_diff_filename` keeps the relative path: already on HEAD (`578310c87e5`). Same for the `width=0` terminal fallback (`rich_output.py:710`).
- `cli.py` streaming applies markdown even when code highlight is off: HEAD has no `_code_highlight_active` gate at those sites. Branch test `TestCliMarkdownStreaming` passes on HEAD.
- `omitted_files` in `_summarize_rendered_diff_sections`: branch change equals the old branch value. HEAD counts only files after the cut (`display.py:653`). Design difference; not changed. Distinct-path display test passes on HEAD.
- 3 `TestCliSkinPromptIntegration` tests fail with the branch's copy of `test_cli_skin_integration.py`; HEAD's own copy passes 15/15 (stale branch expectations, cause not checked).
Branch `test_display.py` fails to import (`_HIGHLIGHT_MAX_LINES`), same as `pr-5084`. Working tree unchanged.

`pr-4513` (37 commits; renderer series plus `agent/redact.py` and `tools/file_tools.py`) result: no real regression, no port. Ran its `test_rich_output.py` and `test_display.py` against HEAD with stub values for `_DIFF_BG_ADD_HL`/`_DIFF_BG_DEL_HL`: 372 pass, 28 fail, all stale:
- 18 inline-code (`TestApplyBlockLine`, `TestApplyInlineMarkdown`, `TestFormatResponseInlineMarkdown`, highlighter): HEAD uses fg `\x1b[97m`.
- 7 link, bare-URL, image, task-list and ref-link SGR changes. 1 intra-diff (two skin shades).
- 2 image tests: OSC 8 hyperlink; `test_image_placeholder` also fails on HEAD's own file.
Non-renderer parts: `redact.py` fast path (marker scan for texts over 8192 chars) is obsolete; HEAD gates each regex by substring (`redact_sensitive_text`) and has patterns the branch markers miss (Signal phone, Discord mention). `file_tools.py` drops the `_max_read_chars_cached` cache to unblock tests; HEAD keeps the cache and `tests/tools/test_file_read_guards.py` resets it. `6191385ccae` (always render markdown in CLI streaming) is already on HEAD. Working tree unchanged.

Markdown branch triage is complete. Move detail to `archive/2026-10-11-markdown-branch-triage-handover.md` at the next session; do not start another branch. Do not port stale tests. Do not change `agent/rich_output.py`. Do not run `tests/tui/`.
