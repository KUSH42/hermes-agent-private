# Footer artifact wrapping evidence

The shared footer wraps artifact buttons within its content box. Reflow retains
button identity, source labels, action targets, tooltips, and budget ownership.
The compact CSS rule now suppresses artifacts when both footer classes exist.

## Scope and contract

The approved change spec is
`2026-10-13-web-renderers-footer-wrap-spec.md` under the Hermes home directory.
Source base: `51bc46d6445`. Branch: `feat/textual-migration`.

[Tool block concept](../../concept.md), “Minimum viable width,” owns visibility
floors. [Web renderer concept](../../web-renderers-concept.md) owns artifact
interpretation. Neither contract changes. The implementation changes only the
shared footer presentation and its tests.

## Automated checks

The installed Textual version is 8.2.8. A disposable mounted multiline Button
check passes. The unchanged-code regression fails: a button ends at column 148
while the artifact content box ends at column 59.

Baseline: **439 passed, 8 failed**, with no skips. The selected files are:

- `tests/tui/test_footer_action_buttons.py`
- `tests/tui/test_tbv_footer_focus.py`
- `tests/tui/test_tool_body_footer_hygiene.py`
- `tests/tui/test_compact_error_footer.py`
- `tests/tui/test_tool_footer_fallback.py`
- `tests/tui/test_tool_ux_pass5_d.py`
- `tests/tui/test_ux_phase4_p3.py`
- `tests/tui/test_tool_panel.py`
- `tests/tui/test_invariants.py`

Each of the 16 new test functions passes through the single-test wrapper syntax.
The width-parameterized expansion test has two cases, for 17 new test cases.
The regression also exercises `ToolPanel.set_result_summary` in real HermesApp.

The first combined verification adds `tests/tui/test_web_footer_wrap.py` to the
baseline selection: **455 passed, 9 failed**. Eight failures match the baseline.
The new `TestILRZ1::test_il_rz_1_on_resize_has_delta_gate` failure requires the
resize handler to expose its gate. The handler now checks `width_changed` or
layout dirtiness before reflow. The invariant and both reflow tests pass in
individual checks after that fix. The user approved a third combined run.

Final combined result: **456 passed, the same 8 baseline failures**, with no
skips. No new failures remain. Exact commands and results are in the adjacent
logs. Logs replace local home paths with placeholders and remove trailing
whitespace. No repository-wide suite runs: project instructions require targeted TUI
checks and prohibit the whole `tests/tui/` suite.

The eight baseline failures remain outside scope:

- `TestActionButtonsMounted::test_action_button_label_format`
- `test_multiple_remediation_hints_joined`
- `test_single_remediation_hint_unchanged`
- `test_set_age_microcopy_method_exists`
- `test_age_microcopy_only_when_complete`
- `TestTBVM3CompactBodyFrame::test_compact_body_wrapped_in_body_frame`
- `TestTBVM3CompactBodyFrame::test_compact_summary_text_preserved`
- `TestTBVM3CompactBodyFrame::test_compact_no_output_fallback_path`

## Mounted captures and acceptance limits

Run the capture procedure from the repository root:

```bash
PYTHONPATH=. venv/bin/python docs/reports/2026-10-13-web-footer-wrap/capture.py
```

The procedure uses the test-owned synthetic web and mixed fixtures. Twelve SVG
captures cover Textual dark and light themes, pane widths 60 and 100, and compact
suppression after 100 → 50. `captures.json` records measured widths and heights.
Pane width 100 uses terminal size 110×35 to leave the pane narrower than the
terminal. These captures prove mounted geometry only.

Physical-terminal checks remain unverified. No physical terminal version,
`$TERM`, production skin comparison, or manual focus/hover/activation evidence
is available from the headless pilot. The spec acceptance stays partial.
The spec stays APPROVED until code and tests merge, as its lifecycle requires.

## Maintenance checks

The TUI source skill and repo skill receive the same reusable wrapping entry.
The source skill predates unrelated repo entries, so a full copy replacement
would discard those entries. Both files retain their existing content.
Project memory records the physical acceptance gap. Feedback and user memory
updates are skipped because the task adds no correction or preference.
No user-authored Codex skill covers this TUI domain.

Three existing broad teardown catches in `_rebuild_artifact_buttons` remain.
Each has an explicit comment for discarded teardown errors; this task does not
change those catches. No dependency or concept document changes are required.
