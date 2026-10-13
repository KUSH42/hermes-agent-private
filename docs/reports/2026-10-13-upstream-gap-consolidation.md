# Upstream gap consolidation

The retained spinner branch reveals one confirmed Textual defect. Skin refresh
replaces supported spinner styles with `dots`, including the disabled style
`none`. Five regression cases fail before the repair and pass afterward.
The final targeted run has 604 passes and one unchanged baseline failure.
This review does not claim that every historical branch is fully recovered.

## Repair and contract

`hermes_cli/spinner_frames.py::SPINNER_FRAMES` owns the shared frame registry.
`cli.py::_SPINNER_STYLES` and `services/theme.py::SPINNER_FRAMES` import that
registry. Startup and skin refresh now support the same style names.
The refresh path still resets the frame index through `SpinnerService`.
Title safety and title configuration stay under their existing CLI owners.

The earlier CLI map and later Textual map conflict on `bounce` and `pulse`.
Two test files name the Textual map: `test_skin_completeness.py` and
`test_skin_animation_v.py`. One names the CLI map: `test_cli_init.py`.
Under the project conflict rule, the shared registry preserves the Textual
sequences for these two styles. CLI startup now uses those sequences too.
All other CLI frame sequences remain unchanged.

`docs/motion-concept.md`, M-5, describes skin selection without changing motion
triggers or tiers. The repair changes frame selection only. The concept is
DRAFT; this report cites the existing direction and adds no concept clause.

## Retained branch evidence

The comparison uses local refs and the current test inventory. Source test
counts below come from Python abstract syntax trees. The targeted run executes
current tests, not exported historical test files. Identical means the test
function's syntax tree matches after removing source locations.

| Local ref | Source Rich tests | Identical current tests | Inventory result |
| --- | ---: | ---: | --- |
| `fork/fix/markdown-code-span-bold-rendering` | 183 | 142 | One old ordered-list test has a current replacement |
| `fork/feat/rich-output-renderer` | 146 | 127 | Same ordered-list replacement |
| `fork/feat/rich-diff-renderer` | 58 | 52 | All test names retained |
| `fork/feat/tool-output-highlighting` | 100 | 93 | All test names retained |
| `fork/feat/markdown-block-rendering` | 100 | 93 | All test names retained |

The old `test_ordered_list_unchanged` expects `1. item` verbatim. Current
`test_ordered_list_rendered` asserts the dim numeral and retained item text.
Current streaming tests cover bold, italic, strikethrough, underline, and
inline code on the same line. This inventory establishes retained coverage;
changed test bodies and whole-commit equivalence remain review limits.

`fork/feat/spinner-styles` retains the expanded frame catalogue and title
safety tests. The skin-refresh regression demonstrates a remaining integration
gap in that behaviour. `feat/textual-migration-v3-archive` contains the two
candidates already closed by later recovery-ledger entries.

Several old handover refs no longer resolve locally, including `pr-4504`,
`pr-4471`, `pr-4470`, and `feat/markdown-block-rendering-v2`. Their historical
rows remain unresolved where no later disposition exists. No fetch runs.
Gateway gaps, excluded banner update checks, and the DRAFT destructive-command
confirmation spec retain their recorded scope limits.

The transcript repair has a separate history. Its
[U2 disposition](2026-10-13-transcript-panel-open-items.md#u2-disposition)
records the user's correction; spinner recovery does not change that result.

## Verification and limits

Run the same selection before and after the repair:

```bash
scripts/run_tests.sh tests/cli/test_cli_init.py tests/cli/test_terminal_title_osc.py tests/tui/test_skin_completeness.py tests/tui/test_skin_animation_v.py tests/tui/test_status_line_uniformity.py tests/test_rich_output.py tests/test_display.py -q --tb=short
```

Baseline: 599 passed, one failed, zero skipped. Final: 604 passed, one failed,
zero skipped. Both runs fail only at
`TestApplyInlineMarkdown.test_image_placeholder`. The assertion rejects
`img.png`, which appears in a file-link escape sequence. The unrelated test
remains unchanged. No third broad run runs.

Run the new regression alone before and after the repair:

```bash
scripts/run_tests.sh tests/tui/test_skin_completeness.py::TestSKN13SpinnerStyle::test_skin_refresh_preserves_supported_styles_instead_of_resetting_to_dots -q --tb=short
```

All five cases fail before the repair and pass afterward. The cases exercise
`spin`, `twin`, `ping`, `bar`, and `none`, and check frame-index reset.
Logs remain in `/tmp/upstream-gap-consolidation-baseline.txt`,
`/tmp/upstream-gap-consolidation-final.txt`,
`/tmp/upstream-spinner-reproduction.txt`, and
`/tmp/upstream-spinner-verification.txt`.

The F841/F821/F811 check retains 12 CLI diagnostics and two skin-test
diagnostics. The theme service and new registry have none. Baseline and final
code/message inventories match. Existing broad silent catches remain in the
CLI startup skin read and skin-completeness fixtures; this repair changes no
error-handling block. The new regression does not swallow exceptions.

The full repository suite is omitted because it includes the prohibited full
TUI directory run. Live terminal appearance and performance are unverified.
No dependency update, trial cherry-pick, stash change, remote change, or push
runs. The repository TUI skill and module map record the shared owner.
User-authored Codex skill updates are skipped because no matching TUI skill
exists. Project-fact memory is skipped because tracked evidence records the
findings. Feedback memory records the explicit U2 correction.
