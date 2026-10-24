# Web renderer integration checkpoint

WR-L remains partially accepted. All 32 integration cases pass. The six
recorded regressions and explicit icon declarations are fixed. Latest
verification reports 22 baseline failures and 1,083 passes, with no new
failures. Kitty body copy includes the complete safe URL, and the user
reports working scrolling. Kitty hover is user-confirmed after the border fix.
The earlier user-confirmed safe link target remains recorded below.

## Scope and owners

The baseline revision is `5a76bff212b` on `feat/textual-migration`.
Commit `14e33f476df` contains the integration changes. The approved contract is
[web-renderers-concept.md](../web-renderers-concept.md), W-1 through W-6.
[concept.md](../concept.md), “Body truncation contract,” owns density budgets.
[renderers-concept.md](../renderers-concept.md), “Swap semantics,” owns mounting.
The concept remains unchanged. The integration spec remains APPROVED.

The implementation connects both semantic renderers to completion dispatch.
`complete_tool_call.raw_result` supplies authoritative input through
`close_streaming_tool_block.completed_output_raw`. An empty string remains
an authoritative value. Overrides read the same cache. Missing completion
input uses literal fallback. Archive capacity retains its paged fallback.

`web_result_model.WEB_TOOL_NAMES` owns the literal-display scope.
`classify_content` interprets complete web results before prefix slicing.
Summaries use model counts and validated URLs. Producer-shaped truncation
hints remain returned data. Search sidecars do not create file paths from
web URLs. No producer, dependency, gateway, or concept changes occur.

## Initial automated evidence

The baseline uses the ten realization-plan targets and the three existing
web test files. Verification adds `test_web_integration.py` and six targets:
`test_copyable_richlog.py`, `test_osc8.py`, `test_transcript_live.py`,
`test_transcript_copy.py`, `test_transcript_replay.py`, and
`test_transcript_capture.py`. Both passes use `scripts/run_tests.sh`.

```text
Baseline:     5 failed, 909 passed in 85.88s
Verification: 18 failed, 1051 passed in 105.75s
New WR-L cases: 26 passed across 13 named test functions
```

Each WR-L function also passes through an individual wrapper selector.
Initial selector attempts exposed a wrong import, a reserved Textual
property, and an unavailable clipboard dependency. The fixture corrects the
import and property, and mocks the clipboard module. No dependency is added.
No selected case is skipped or marked xfail. The full repository suite and
whole TUI directory do not run. The approved plan uses bounded targets.
No third combined pass runs.

Five failures match the recorded baseline:

- `test_body_renderers_v3.py::TestEmptyStateRenderer::test_empty_widget_is_static`
- `test_body_renderers_v3.py::TestFallbackRenderer::test_fallback_build_widget`
- `test_result_summary_v2.py::TestShellResultV4::test_timeout`
- `test_result_summary_v2.py::TestWebResultV4::test_timeout`
- `test_result_summary_v2.py::TestMcpResultV4::test_disconnect_error`

Six failures are new against that baseline:

| Test | Failure evidence | Remaining action |
| --- | --- | --- |
| `TestSTR311WebSearchUrlStyle::test_web_search_url_with_space_renders_styled` | Imports removed `_render_web_search_results`. | Test the approved semantic renderer with an exact invoked name and complete input. |
| `TestExistingTestSweep::test_test_body_renderer_passes` | Nested `test_search_renderer_web_search_json_truncates_long_description` expects the removed fixed snippet cap. | Update that fixture to explicit completion and complete semantic snippets. |
| `TestNoCrossPackagePrivateImports::test_no_private_cross_pkg_imports` | Three `_build_panel_payload` imports cross package boundaries. | Resolve the approved shared seam under the private-import gate. |
| `test_il8_baseline_is_tight` | `streaming.py: actual=1 baseline=2`. | Tighten the inventory after removing the old formatter's catch. |
| `TestIlGlyph1NoLiteralGlyphs::test_il_glyph_1_no_literal_glyphs` | New summary contains a literal `✓`. | Use the existing outcome glyph owner. |
| `test_getattr_literal_name_has_writer_baseline` | `53` private reads without writers; baseline `51`. | Remove or justify the two new synthetic classification-marker reads. |

These seven added-target failures have no pre-change evidence in this task:

- `test_copyable_richlog.py::test_write_direct_text_captured_in_plain_lines`
- `test_copyable_richlog.py::test_write_direct_str_captured_in_plain_lines`
- `test_copyable_richlog.py::test_write_direct_multiple_calls_accumulate`
- `test_copyable_richlog.py::test_write_mixed_direct_and_wws`
- `test_copyable_richlog.py::test_copy_content_includes_direct_writes`
- `test_copyable_richlog.py::test_clear_resets_after_direct_writes`
- `test_osc8.py::test_inject_osc8_relative_path_uses_cwd`

The six RichLog failures concern direct-write copy capture. The OSC test
expects a patched working directory. Their causes remain unverified.
Do not label these failures pre-existing without checking unchanged source.

## Mounted and terminal evidence

The [capture manifest](2026-10-13-web-integration-captures/manifest.json)
records 64 SVG panels. Each tool has mixed and empty fixtures at HERO,
DEFAULT, COMPACT, and TRACE. Each fixture uses widths 40×20 and 100×35,
with the bundled `hermes` skin and installed `dracula` skin. The mixed
fixtures include malformed entries, Unicode snippets, paragraphs, code,
page errors, policy blocks, unsafe URLs, and literal controls.
All 64 captures retain the exact producer payload.

Reproduce the mounted matrix with the repository virtual environment:

```bash
venv/bin/python scripts/capture_web_renderers.py \
  --output docs/reports/2026-10-13-web-integration-captures
```

The [terminal record](2026-10-13-web-integration-captures/terminal.json)
records Linux, kernel version, TERM, revision, command, skin, and PTY sizes.
Three tmux 3.4 virtual-terminal flows cover both tools with `hermes` and
search with `dracula`. `script` records the actual terminal byte stream.
Each flow resizes 100×35 → 40×20 → 100×35 and sends scroll and Tab keys.

All three flows show literal markup and escaped controls. The byte stream
contains the exact safe target `https://example.com/guide?x=[bold]` and no
injected OSC target. Narrow-width scrolling, resizing, and focus changes
alter the expected terminal cells. Extraction also scrolls at 100×35.
Search fits at that size, so its wide-width scroll command leaves cells
unchanged. Physical emulator behavior and mouse link activation remain
unverified. Acceptance remains partial.

The checks expose three integration details:

- The second shared streaming clear must preserve the installed semantic log.
- Textual can run the parent resize handler before the semantic handler.
  Each semantic log uses `_web_width`, separate from parent `_render_width`,
  and automatic height. Otherwise initial terminal mounting can show no body.
- `CopyableRichLog.write_with_source` can inject OSC links independently of
  `_linkify_text`. Its new `auto_links=False` argument keeps web streams
  literal while preserving the existing plain-copy source.

## Initial checkpoint and hygiene

Fix the six new regressions before another combined verification pass.
Establish unchanged-source evidence for the seven added-target failures.
Obtain authorization before a third combined pass. Complete the remaining
terminal acceptance checks before claiming full acceptance.

The TUI development skill and module map record the new APIs and resize
behavior. Source and repository skill copies already differ outside WR-L;
this checkpoint appends WR-L knowledge without replacing unrelated content.
No matching user-authored Codex skill exists. Project, feedback, user, and
reference memory writes are skipped because the report and source record
all new facts. No commit or push occurs: verification remains incomplete.

## Continuation verification

The continuation fixes the six recorded regressions. Streaming blocks call
`ToolPanel.build_renderer_payload()`, which exposes the existing payload
owner without importing a private helper across package boundaries. The
success summary imports `constants.GLYPH_OK`. The two `_user_forced` reads
cite `pick_renderer` because `object.__setattr__` writes the dynamic marker.
The exception inventory decreases from two to one for `streaming.py`.
Older finalizer tests now name `web_search` and supply complete input.
The snippet assertion checks complete text; the URL assertion checks the
exact supplied target. Six targeted checks pass. The two strengthened
selectors also pass, as do the title and URL selectors.

A detached worktree at `5a76bff212b` establishes unchanged-source evidence.
The added RichLog/OSC targets report seven failed and 55 passed. All seven
failure names match the initial verification. Direct-write tests construct
unmounted logs; `CopyableRichLog.write` waits for `_size_known` before copy
capture. The relative-path test patches `os.getcwd` without invalidating
`osc8._get_cwd_cached`. Those existing failures remain outside WR-L.

The local realization-plan file contains duplicated integration-spec text
and no original target command. The continuation leaves that document's
scope unchanged and records an explicit expanded target list instead.
The [target list](2026-10-13-web-integration-captures/continuation-targets.txt)
contains 21 existing test files. Verification adds `test_web_integration.py`.
Both commands use `scripts/run_tests.sh`, the same environment, and four
workers. No whole TUI or repository suite runs.

| Run | Result | Evidence |
| --- | --- | --- |
| Expanded unchanged-source baseline | 23 failed, 1050 passed in 106.97 s | [Baseline log](2026-10-13-web-integration-captures/continuation-baseline.txt) |
| Expanded verification | 23 failed, 1076 passed in 76.86 s | [Verification log](2026-10-13-web-integration-captures/continuation-verification.txt) |
| Added-target unchanged-source check | 7 failed, 55 passed in 1.72 s | [Added-target log](2026-10-13-web-integration-captures/continuation-added-baseline.txt) |

Failure-name comparison finds 22 unchanged failures, one resolved failure,
and one new failure. The resolved check is
`test_transcript_live.py::test_every_body_renderer_has_a_component_contract`.
The new failure is
`test_truncation_bias_slow_renderer.py::TestTruncationBiasDeclared::test_each_renderer_declares_kind_icon`:

```text
E AssertionError: missing kind_icon: ['WebSearchRenderer', 'WebExtractRenderer']
```

The next continuation must resolve the explicit icon contract for both
registered renderers before another combined verification pass. The current
session makes no further code change after that failure. No additional suite
run or commit occurs. No selected case is skipped or marked xfail.
Existing silent exception handlers remain in modified files, including
`streaming.py`, `_actions.py`, and `_footer.py`; WR-L does not change them.

The repository TUI skill and module map now document the public payload
method and the need for explicit finalizer input in tests. No matching
user-authored Codex skill exists. Skill append and memory writes are skipped:
source, tests, and this report record the facts. `git diff --check` passes.
The earlier 64 captures remain evidence from the initial checkpoint; the
continuation does not regenerate them. Physical acceptance remains partial.

## Physical terminal procedure

Run the fixtures in a physical terminal from the repository root:

```bash
venv/bin/python scripts/capture_web_renderers.py --tool web_search
```

1. Check that `[red]Literal title[/red]` appears literally.
2. Check that `INJECTED` and `RED` cannot inject colors or an `evil.example` link.
3. Use the terminal's hyperlink gesture on the safe URL. Check the exact
   target `https://example.com/guide?x=[bold]`.
4. Press `e`, then `b`, to scroll down and back.
5. Press Tab and Shift+Tab. Check visible focus.
6. Resize to approximately 40×20, then 100×35. Check visible content.
7. Press `d`, then `h`, to compare DEFAULT and HERO.
8. Press `q` to exit.

Repeat with extraction:

```bash
venv/bin/python scripts/capture_web_renderers.py --tool web_extract
```

Check separate page sections, `PAGE_FAILED`, `Blocked by policy`, and
`CONTENT_END` at the bottom in HERO. Repeat both fixtures with the contrasting
skin by adding:

```bash
--skin "$HOME/.hermes/skins/dracula/DESIGN.md"
```

Record terminal name and version, OS, `$TERM`, viewport sizes, skin, fixture,
and failed checks. If hyperlink activation is unavailable, record that check
as unverified. The harness mocks application services; the hyperlink check
uses the physical terminal's own hyperlink gesture.

## User terminal evidence — 2026-10-13

The user reports the safe hyperlink target is correct. Three screenshots
show literal markup, escaped OSC/CSI sequences, and wrapping after resize.
The user reports that `b` and `e` make no visible change in the search fixture,
URL right-click offers no context menu, copy body does not copy the link,
and hover makes footer text unreadable.

Mounted reproduction checks the actual harness actions:

| Fixture | Viewport | Scroll range | After `e` | After `b` |
| --- | --- | --- | --- | --- |
| Search | 163×42 | 0 rows | 0 | 0 |
| Search | 109×30 | 0 rows | 0 | 0 |
| Search | 40×20 | 23 rows | 23 | 0 |
| Extraction | 100×35 | 31 rows | 31 | 0 |

Both wide search viewports contain the entire fixture. No visible movement
is expected there. Physical scrolling remains unverified until the user
checks an overflowing fixture. Use search at 40×20 or extraction at 100×35.

`WebApp.theming.copy_text_with_hint` is a `MagicMock`. The capture harness
inherits that mock. Actual `action_copy_body` calls pass the full safe URL
in all four mounted cases, but no system clipboard write occurs. Therefore,
the physical procedure cannot verify clipboard behavior with this harness.
The earlier procedure omitted this limitation. A clipboard-capable harness
or the production application is required for that acceptance check.

The body URL has no application right-click context-menu handler. A physical
terminal's own context menu remains outside this renderer's implementation.
Correct target activation is recorded as user-confirmed; the terminal name,
version, OS, and `$TERM` remain unknown.

The footer artifact hover has unreadable text in the supplied screenshots.
Record hover contrast as failed. The cause remains unverified; do not assign
that failure to a skin token without reproducing the computed styles.
Acceptance remains partial. No production code changes or suite reruns occur
in this evidence update. The explicit `kind_icon` regression remains open.
Skill and memory writes are skipped because this report records the findings.

## Icon, hover, and clipboard continuation

Both semantic renderers now explicitly declare `kind_icon`, as required by
[renderers-concept.md](../renderers-concept.md), “The BodyRenderer ClassVar
surface.” `StreamingSearchRenderer.kind_icon` owns the search value;
`WebRenderer.kind_icon` owns the extraction value. Completion uses those
owners instead of copying glyph literals.

Mounted reproduction confirms the hover cause. Artifact text retains
`$accent-muted`, while inherited Button hover changes the background.
With Hermes, the text RGB is `(89, 62, 25)` and hover background RGB is
`(13, 13, 13)`. `FooterPane` now sets artifact hover text to `$accent` and
background to `$accent 10%`, matching the existing action-chip pattern.
After the fix, Hermes hover text is `(255, 191, 0)`; Dracula hover text is
`(255, 121, 198)`. Both backgrounds use the same RGB with alpha `0.1`.
No skin token or concept contract changes.

`CaptureApp` now replaces the inherited clipboard mock with a handler that
calls Textual `App.copy_to_clipboard`. Textual sends OSC 52 to the terminal.
The harness notification reports that sending occurred; receipt remains a
physical terminal check. Automated routing checks retain the complete safe
URL. The body URL still has no application right-click context menu.

Two new test functions add six cases. Hover checks cover both tools with
the bundled Hermes and Tokyo Night skins. Extraction first scrolls its
footer into view; the initial fixture omitted that step and raised
`textual.pilot.OutOfBounds`. The corrected four-case selector passes.
Clipboard routing adds two cases. The icon selector and clipboard selector
also pass. All seven selected cases pass before combined verification.

Both combined passes use the existing 21-file target list plus
`test_web_integration.py`, through `scripts/run_tests.sh` with four workers.

| Run | Result | Evidence |
| --- | --- | --- |
| Current-tree baseline before these fixes | 23 failed, 1076 passed in 77.62 s | [Baseline log](2026-10-13-web-integration-captures/completion-baseline.txt) |
| Verification after these fixes | 22 failed, 1083 passed in 88.62 s | [Verification log](2026-10-13-web-integration-captures/completion-verification.txt) |

Failure-name comparison finds zero new failures and resolves
`TestTruncationBiasDeclared::test_each_renderer_declares_kind_icon`.
All 32 integration cases pass across 15 functions. No selected case is
skipped or marked xfail. No third combined pass runs. The whole repository
suite and whole TUI directory remain excluded under the targeted TUI rule.
The existing silent handlers reported above remain unchanged.

The TUI skill and module map record icon ownership, hover styling, footer
scrolling in tests, and the clipboard channel. Skill copy-replacement is
skipped because source and repository copies contain unrelated differences.
No matching user-authored Codex domain skill exists. Project, feedback,
user, and reference memory writes are skipped: source, tests, and this report
record the facts. The earlier captures are not regenerated; their hover
appearance predates the fix. Physical acceptance remains partial.

Commit `dfb6310f377` contains only the verified icon declarations.
Commit `1de1773f97e` contains only the artifact hover fix. Broader WR-L,
capture harness, tests, skill updates, and evidence are included in the
integration checkpoint commit. No push occurs.

## Kitty continuation evidence

The user reports working scrolling and supplies copied search body text.
The copy includes `https://example.com/guide?x=[bold]`, complete snippets,
literal markup, escaped controls, malformed-entry disclosure, and the empty
news group. Search body clipboard receipt is user-confirmed. The terminal
is Kitty; version and `$TERM` remain unknown. Extraction clipboard receipt
and the scrolling fixture identity remain unverified.

The user still reports unreadable hover text. Mounted style checks pass,
but that result does not establish physical acceptance. The user is asked
to restart the fixture because running Textual applications retain loaded
styles, and to identify whether the button or popup is unreadable. No cause
was assigned before that check returned. Hover acceptance remains partial.

The restarted-fixture screenshot shows a blank artifact button on hover.
Mounted rendered-strip inspection reproduces the blank label. Inherited
Button hover adds a `tall` top border, changing the one-row chip's content
height from one to zero. The first color-only test misses that failure.
The artifact hover rule now explicitly retains `border: none`. The test
asserts one content row and visible URL text after hover. All four cases
pass in 1.55 s. After another fixture restart, the user confirms readable
hover in Kitty. Search hover acceptance passes.
The combined verification above predates this border correction. Another
bounded pass runs with the user's explicit authorization under the
third-run rule. Its final result is 22 failed and 1083 passed in 86.79 s;
the [final verification log](2026-10-13-web-integration-captures/hover-verification.txt)
records the output. Failure-name comparison finds zero new failures and the
same resolved icon regression. All 32 integration cases pass. No case is
skipped or marked xfail. No further combined pass runs.

The final hygiene check updates the TUI skill and module map. Memory writes
remain skipped because source, tests, and this report record the facts.
The 64 earlier captures remain unchanged. Extraction clipboard receipt,
contrasting-skin physical checks, Kitty version, and `$TERM` remain
unverified. Acceptance remains partial; source spec lifecycle fields remain
APPROVED, partial implementation, and partial acceptance.

## Plan and integration commit

The repository plan now records the completed implementation, the two fix
commits, final test evidence, and the remaining physical checks. The
integration commit includes the implementation, tests, harness, captures,
report, and TUI skill updates. Local checkout and home paths in three older
test logs are replaced with `<repo>` and `<home>` before commit. Test names,
failures, counts, and timing remain unchanged.

No code changes occur during this documentation and commit step. Tests are
not rerun because the final authorized pass verifies the same code and
tests. Documentation links pass. The staged whitespace check passes for
code and documentation. Raw pytest logs and fixed-width terminal captures
retain trailing spaces; those evidence files are excluded from that check.
Skill
and memory writes are skipped because the preceding continuation records
the reusable details in the TUI skill, source, tests, and report.

## Deferred physical acceptance — 2026-10-13

The user deferred the remaining physical terminal checks. Implementation is
complete in `14e33f476df`; the source integration spec now records complete
implementation and partial acceptance. Its APPROVED status retains the
separate merge gate. Earlier checkpoints describe historical states.

These checks remain unverified:

- Extraction body clipboard receipt in Kitty.
- Both fixtures with the installed contrasting skin in a physical terminal.
- The fixture and viewport used for the confirmed scrolling check.
- Kitty version and `$TERM`.

Resume with the physical terminal procedure above when the user returns to
acceptance work. No new terminal evidence is recorded, and acceptance remains
partial. The existing evidence remains 32 passing integration cases,
1083 passing bounded tests, 22 baseline failures, and zero new failures.

This continuation changes documentation and source spec metadata only.
Tests are not rerun because code and tests are unchanged. The single-test
run is skipped because no test changes. TUI skill updates and all memory
writes are skipped because this report records the deferral and no new
reusable domain fact is produced.
