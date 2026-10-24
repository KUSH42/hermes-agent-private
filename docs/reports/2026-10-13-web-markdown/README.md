# Web Markdown acceptance evidence

WR-M1 is implemented. Acceptance is partial because the existing panel width
floor does not match `docs/concept.md`, “Minimum viable width.” Native terminal
clipboard receipt is unverified. The branch has no merge evidence.

## Verification

The selected baseline passed: **564 passed**, with no skipped tests. All
14 new test functions passed individually, including 46 parameter cases.
The first combined verification reported 605 passed and five failures.
The stale extraction indentation assertion and four exception invariant
failures were fixed. All five then passed individually. The user approved
another combined run: **610 passed**, with no skips or xfails.

The combined command uses `scripts/run_tests.sh` with these files:

- `tests/tui/test_web_extraction.py`
- `tests/tui/test_web_integration.py`
- `tests/tui/test_web_interpretation.py`
- `tests/tui/test_web_search.py`
- `tests/tui/test_tool_body_renderer_regression.py`
- `tests/tui/test_renderer_registry_streaming.py`
- `tests/tui/test_invariants.py`
- `tests/tui/test_web_markdown.py` (verification only)

The whole repository suite was not run. Project instructions require targeted
Textual files and prohibit the whole TUI directory. No dependency changed.
No new silent catch was added. The helper annotates its expected width fallback.

## Mounted evidence

`manifest.json` records measured HERO body widths of 40 and 100 for both tools.
The four `*-body-*.svg` files come from `App.export_screenshot()` after real
`ToolRenderingService.complete_tool_call` dispatch. Every recorded physical
row fits the measured body width. Unit tests inspect headings, inline styles,
links, complete code and table text, literal HTML, images, controls, and skins.

Mounted tests exercise HERO to DEFAULT to HERO and viewport resizes from
100x35 to 40x20, then 32x20, then 100x35. The `*-narrow-layout.txt` files record
block width 32 and `body_display=block`. The required degenerate one-line form
is absent. Source inspection finds `MIN_BLOCK_COLS` defined in the resolver
thresholds but unused by the panel. This pre-existing gap remains outside WR-M1.
No shared floor or density contract was changed.

Mounted tests confirm actual copy-body actions receive complete escaped
Markdown source. Raw JSON remains unchanged. DEFAULT budgets count physical
rows and disclose omissions. HERO restores complete evidence. Scroll-end
moves the physical scroll offset. Focus remains unchanged through resize.

## Terminal evidence

Run `venv/bin/python scripts/capture_web_markdown.py --tool web_search`
or use `--tool web_extract` for the production-skin synthetic fixture.
The local `tui-e2e-harness/web_markdown_acceptance.py` drives this fixture
through tmux and records `pipe-pane` bytes, physical scroll-start/end,
HERO/DEFAULT/HERO, and viewport resizes at 100x35, 40x20, and 32x20.
The `*.term` files contain the corresponding pane captures.

The compressed `*.bytes.gz` files retain terminal output. OSC 8 target
inspection found only the validated entry targets and
`https://example.com/inline`. Relative and percent-control links remain
literal. The second entry contains raw OSC and CSI controls. End captures
show those controls as `\u001b` and `\u0007`; no injected `evil.example`
OSC 8 target exists. The terminal uses the shipped `hermes` skin.

The mounted footer action invokes the URL opener with the exact entry URL.
Native terminal hyperlink browser receipt and clipboard receipt were not
measured. No browser request or real model request ran.

## Contract and assertion changes

The five approved amendments update
[`web-renderers-concept.md`](../../web-renderers-concept.md), W-4, W-5a, S-4,
and E-3. W-5 retains exact producer entry targets. Density stays owned by
[`concept.md`](../../concept.md), “Body truncation contract.” Completion stays
owned by [`renderers-concept.md`](../../renderers-concept.md), “Swap semantics.”

The interpretation assertion now expects `" Full\n\t snippet "`, rather
than `"Full snippet"`. Two extraction source assertions drop their final
blank newline. Two extraction display assertions expect rendered headings
and code rather than Markdown markers and source code-block indentation.
Other whitespace assertions remain unchanged.

## Maintenance

The repository TUI skill and gotchas reference record the new APIs and rendering
checks. The source skill receives the same entry; unrelated source differences
are preserved. Project memory records the external acceptance boundary and
synchronizes its pointer across the required indexes. Feedback, user, and
reference memory updates are skipped because the task adds no new correction,
preference, or external resource beyond the existing spec. No other user-authored
Codex skill receives an entry because no matching domain skill exists there.
