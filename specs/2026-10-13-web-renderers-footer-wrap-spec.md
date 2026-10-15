# Web renderers — Wrapping URL footer

**Status:** APPROVED
**Implementation:** complete
**Acceptance:** partial
**Date:** 2026-10-13
**Branch base:** `feat/textual-migration`
**Source revision:** `51bc46d6445`
**Addresses:** WR-F1
**Test file:** `tests/tui/test_web_footer_wrap.py`
**Estimated tests:** 16 functions
**Split from:** [Markdown spec](2026-10-13-web-renderers-markdown-spec.md) on 2026-10-13. The two specs are independent.

## Summary

Wrap footer URL buttons within the panel width so every displayed action
remains reachable. Preserve source order, targets, tooltips, open and copy
dispatch, budget reservation, and footer visibility policy. This spec changes
one presentation surface only.

## Evidence and scope

The user supplied a production screenshot on 2026-10-13. It shows footer URL
buttons that extend past the right viewport edge. The screenshot establishes a
symptom, not measured geometry or terminal version. Implementation step 2
adds `test_regression_wr_f1_footer_buttons_overflow_viewport`. It builds ten
synthetic long URL artifacts at width 60 and fails on revision `51bc46d6445`
because a button region exceeds the content box. The fix makes it pass.

Source inspection:

- `hermes_cli/tui/tool_panel/_footer.py` (`:597`, CSS rule `FooterPane > .artifact-row`) sets horizontal layout.
- `hermes_cli/tui/tool_panel/_footer.py:702` mounts a `Horizontal` artifact row.

Scope covers the shared footer artifact row. Shared footer wrapping applies to
every tool's artifact row, including file artifacts in mixed rows. Markdown
bodies, producers, and gateways are outside scope. The companion
[semantic output and copy-control spec](2026-10-13-web-renderers-output-copy-spec.md)
owns compact copy controls that appear in the same footer.
No network request, model call, or new dependency is required.

## Contract owners

- `docs/concept.md`, "Minimum viable width," owns panel visibility floors.
- `docs/web-renderers-concept.md` owns web artifact interpretation. This spec
  changes no web concept clause and needs no concept amendment.

## Library evidence (proved 2026-10-13)

A throwaway script (Textual 8.2.8, `app.run_test(size=(40, 10))`) mounted a
`Vertical` with `height: 0` and three `Button` children. Each child received
inline `position: absolute`, `offset`, `width`, and `height`. Results:

- Child regions equal the assigned offset and size (for example `x=12, y=0,
  width=10, height=2`). The container region takes the inline height.
- Focus on a child survives `pilot.resize_terminal(30, 10)`. Region values stay
  as assigned until reflow reassigns them.

A second disposable inline Python proof ran with Textual 8.2.8 in
`app.run_test(size=(40, 10))`. The Button received
`Text("first row\nsecond row\nthird row")`, absolute position, width 12,
height 3, and production chip CSS (`border: none`, `min-width: 0`,
`text-align: left`, transparent background, and the existing hover background).
Computed padding was zero and `line-pad` was 1. Its region was
`Region(x=0, y=0, width=12, height=3)`. Rendered rows were
`" first row  "`, `" second row "`, and `" third row  "`.
Hover applied the same background to all three rows. One click emitted
exactly one `Button.Pressed`. No proof file was written.

The pre-approval multi-line Button gate passes. This library proof verifies
label rendering, hover, and click dispatch only. Mounted integration and
physical-terminal acceptance remain unverified. If a future library change
fails this proof, return the spec to DRAFT. The handlers at
`_footer.py:913-923` read `event.button` from `Button.Pressed`, so a `Static`
replacement requires its own design and spec.

## WR-F1 — Wrap footer artifacts within available width

### Problem

`FooterPane` places artifact buttons in a `Horizontal` container. Multiple
long URL labels exceed available width. `_rebuild_artifact_buttons` at
`_footer.py:765` preserves targets but provides no wrapping arrangement.
The resize handler at line 937 only updates the existing compact class.
The CSS cascade also defeats intended compact suppression: the
`FooterPane.has-artifacts > .artifact-row` rule follows the equally specific
`FooterPane.compact > .artifact-row` rule, so `display: block` wins when both
classes exist. A disposable mounted Textual probe confirms that the row
remains displayed with both classes set.

### Fix

Replace `Horizontal(classes="artifact-row")` (`_footer.py:702`) with a new
`ArtifactWrapRow` container class in `_footer.py`. It lays out its children in
`on_resize` and after each `_rebuild_artifact_buttons` call. Buttons stay
direct children of the container; no per-line row widgets exist, so the child
selectors at `_footer.py:603,610` keep matching and focus survives reflow.
Move `FooterPane.compact > .artifact-row` after
`FooterPane.has-artifacts > .artifact-row` so compact suppression wins when
both classes exist. Keep the compact rule's `display: none` value. Edit the CSS rule
`FooterPane > .artifact-row` to use `layout: vertical` and `height: 0`; reflow
replaces the height inline. Reflow sets the container's inline `height` to the
sum of row heights. Reflow sets each button's inline
`position: absolute`, `offset` (measured from the container's content-box
origin; the artifact row has no padding, and a test asserts this), `width`,
and `height` styles. Each button keeps its source label in a private attribute
`_source_label`, and reflow always wraps from `_source_label`, never from the
rendered text. Each button renders its own pre-wrapped multi-line
`Text`. Width rules: `assigned_width` is the button's cell width in the row.
`text_width = assigned_width - horizontal_padding`, where
`horizontal_padding` is the button's computed `styles.padding` (left plus
right) plus `2 * line-pad`; Textual's Button default `line-pad` is 1
(`textual/widgets/_button.py:118-122`). The extended CSS rules also set
`text-align: left` so each wrapped line aligns left.
`rich.cells.cell_len` measures every width. The natural width of a button is
`cell_len(label) + horizontal_padding`. The `Text` is wrapped to
`text_width`, left aligned on every line, and the button height equals its
line count. The inline height overrides `.--artifact-chip { height: 1; }`; the
CSS rule stays as the default. The container keeps `classes="artifact-row"`
so the selectors `FooterPane > .artifact-row` and
`FooterPane.compact > .artifact-row` still match. Extend the two CSS
selectors at `_footer.py:603,610` to also match `.--artifact-overflow` and
`.--artifact-collapse` (both `BudgetButton`). The restyle of these two
buttons is intentional: they lose their default Button border, `min-width`,
and colors, and take the chip look; a test pins it. Those selectors apply the same
properties as the chip rule (`border: none`, `background: transparent`,
`min-width: 0`, `color`, and the hover rule); only `height` and `width` come
from inline styles. The wrapped `Text` is only the rendered label; each
button keeps `_artifact_path`, `_artifact_kind`, and `_tooltip_text`
unchanged.

Trigger rules:

- `_rebuild_artifact_buttons` is synchronous, so after the `mount(*buttons)`
  call (`_footer.py:848`) it calls `self.call_after_refresh(row.reflow)`.
  Reflow lays out only
  mounted children and excludes children that are being removed. The
  existing tests that replace `_artifact_row` with a `MagicMock` or a
  `fake_mount` must keep passing; reflow is a no-op on a non-mounted row.
- On resize events, reflow runs when the layout-dirty flag is set or the
  content width differs from the width of the last non-skipped reflow. It runs
  at most once per resize event, including when a vertical scrollbar
  appears or disappears. Reflow uses the current content-box width, so
  every visible button stays inside that box. Once width is stable and the
  dirty flag is clear, subsequent resize events do not reflow.
- A zero width or a `display: none` row skips reflow and keeps the last
  layout. Until the first non-skipped reflow, the row keeps `height: 0`.
- Every rebuild sets a layout-dirty flag. Reflow runs when the flag is set
  or the width changed (the same rule as the resize bullet), and a non-skipped reflow clears the flag. Reflow also
  runs when `compact` is removed from `FooterPane` (a class-change hook), so
  a rebuild while compact is laid out when the row is shown again.

Keep the existing Button subclasses, target fields, tooltips,
open/copy dispatch, budget reservation, and summary artifact order.

Arrange visible buttons left to right in source order. The `+N more` and
`fewer` buttons always come last. Measure label widths
with the rule above. If the next button does not fit, place that button on
the next row. If one label exceeds available width, give that button the full
row and wrap its label at grapheme boundaries: never split a grapheme (a
combining mark stays with its base character), never exceed `text_width`, and
move a wide character that does not fit to the next line.
Retain every label character; do not truncate URLs with ellipses. Button
height equals its wrapped label height. Row height equals the tallest button
in that row. Container height equals the sum of row heights, without blank
trailing rows. Width comes from the artifact container's content box.

Reflow follows the skip rule above. Preserve mounted button
identity during resize so focused actions keep focus. An artifact update may
rebuild buttons, as `_rebuild_artifact_buttons` does today. Normal wrapping never
hides artifacts. `_ARTIFACT_DISPLAY_CAP` in `tool_result_parse.py` still owns
initial button count; `+N more` and `fewer` participate in the same layout.
Expansion wraps every retained artifact; collapse restores the existing cap.

Keep `border: none` on normal and hovered artifact buttons. Preserve current
hover colors. Hover applies one background to the whole button, so every
wrapped label row stays readable. Preserve resolver
footer visibility and restore the intended compact suppression. `FooterPane.on_resize`
calls `crosses_threshold` with `THRESHOLD_NARROW` (60) and `HYSTERESIS` (2),
`resize_utils.py:7,41`. It sets `compact` only when the width crosses the
dead band [58, 62), starting from
`_last_resize_w = 0`; a pane first sized below 58 never gains `compact`. The
reordered CSS then hides `.artifact-row` while `compact` is set, including
when `has-artifacts` is also set. Tests reach each
state by sequence: mount at pane width 100, resize to pane width 50 (compact), resize to 100
(not compact); a resize from 100 to 60 stays not compact. When
the footer is hidden by policy, do not force the footer visible to wrap it.
Wrapping is exercised only at widths above the owner floors
(`MIN_BLOCK_COLS` 40 and `MIN_VIEWPORT_COLS` 24 in `layout_resolver.py:66-67`);
below them the existing placeholder policy applies unchanged.
The footer remains in the existing vertical transcript scroll flow; add no
horizontal scrolling and no separate footer scroll region.

### Behavior table

These cases define reflow without changing artifact semantics.

| Condition | Expected |
| --- | --- |
| All visible buttons fit | Keep one row and source order. |
| Combined width exceeds row | Move whole buttons to following rows. |
| One URL exceeds row width | Wrap the full label within one multiline button. |
| Expanded artifact list | Wrap all retained artifacts and the collapse button. |
| Resize with focused button | Reflow the same button; preserve focus and target. |
| Unicode label | Measure terminal cells; keep labels within the content box. |
| Hidden footer or `compact` class set (width crossed below 58) | Preserve existing visibility policy; the artifact row stays hidden. |
| Empty artifacts or suppressed single file artifact | Retain the existing empty/suppressed presentation. |

### Acceptance criteria

Use the public summary update and actual completion paths in mounted panels.
Use the evidence directory named in the verification section.

1. Supply ten synthetic long URL artifacts, including a label longer than
   the footer width. At `FooterPane` widths 60 and 100, expand and collapse actions.
   Mount the `FooterPane` in a host container whose `width` style is the pane
   width (the pane is narrower than the terminal), and change that style with
   `pilot.pause()` so real `Resize` events reach `FooterPane.on_resize`. Pane
   widths stay at or above `MIN_BLOCK_COLS` (40). After the sequence 100 → 50, verify only
   that the artifact row is hidden by compact suppression and that no button region is visible.
   Inspect every visible button region and rendered label. All regions must
   stay within the footer content box; full labels must remain reachable.
   Off-screen horizontal content or lost label text fails. Use mounted tests
   and captures, with footer visibility enabled by existing policy.
2. Focus a URL button, resize narrow then wide, hover, and activate the button.
   Check unchanged focus identity, readable label rows, and exact target.
   Repeat for mixed URL/file artifacts. Changed targets, zero-height labels,
   or lost focus fails. Use mounted tests and opener mocks.
3. Run two synthetic tool fixtures in a physical terminal: a web-search
   result with ten long URL artifacts, and a mixed URL and file artifact
   result (the test fixtures in `test_web_footer_wrap.py` own both). Use the
   sizes in this table, each with default and contrasting skins:

   | Terminal size | Measured `FooterPane` width | Check |
   | --- | --- | --- |
   | Smallest width that gives at least 60 (expected 70×20) | at least 60 | wrapping, activation, focus, hover |
   | 100×35 | at least 60 | wrapping, activation, focus, hover |
   | 100×20, resized until below 58 | below 58 | compact suppression only |

   Scroll to the footer. Record the measured `FooterPane` width for each size
   (it is below the terminal width). If a wrapping row measures below 60,
   widen the terminal and record the new size. Record terminal
   version, OS, `$TERM`, sizes, skin, revision, command, and observed results.
   Missing physical evidence remains unverified, even if mounted tests pass.

### Tests — 16 functions (`tests/tui/test_web_footer_wrap.py`)

The tests exercise geometry and existing action semantics.

- `test_footer_packs_artifacts_in_order_to_keep_actions_reachable` — multiple
  labels form additional rows without horizontal overflow.
- `test_long_url_wraps_without_losing_the_action_label` — one oversized URL
  renders every character within the footer width.
- `test_unicode_artifact_width_uses_cells_to_avoid_clipping` — wide characters
  and combining characters fit measured regions.
- `test_footer_resize_preserves_focus_for_keyboard_navigation` — button
  identity, focus, order, and target survive reflow.
- `test_wrapped_artifact_hover_retains_readable_content_rows` — each label
  row remains visible with no border and the existing skin colors.
- `test_wrapped_url_activation_keeps_the_original_target` — clicking or
  keyboard activation uses the retained target.
- `test_artifact_expansion_wraps_all_retained_sources` — cap, more, and fewer
  retain their owner-defined count and restore the correct visible set.
- `test_mixed_artifacts_keep_existing_open_and_copy_actions` — file and URL
  actions preserve their respective dispatch.
- `test_hidden_footer_and_suppressed_artifacts_keep_density_policy` — no
  forced visibility or empty artifact-row height appears. After initial
  resize settles, set both `compact` and `has-artifacts`; assert computed
  `display: none` and no visible button region. This pins the cascade fix.
- `test_rebuild_while_compact_reflows_when_row_is_shown_again` — the sequence
  compact, rebuild, uncompact lays out the new buttons at the same width.
- `test_reflow_skip_and_dirty_rules_keep_last_layout` — a width-unchanged
  resize, a zero-width or `display: none` row, a rebuild while skipped, and a
  `MagicMock` row follow the trigger rules.
- `test_reflow_tracks_scrollbar_width_to_keep_actions_reachable` — adding
  and removing an ancestor scrollbar triggers reflow at the changed content
  width; all button regions stay inside the content box. Once width
  stabilizes, further resize events do not reflow.
- `test_overflow_and_collapse_buttons_take_chip_style` — pins the intentional
  restyle of `+N more` and `fewer`.
- `test_artifact_row_has_no_padding_for_offset_origin` — the offset origin
  assumption holds.
- `test_regression_wr_f1_footer_buttons_overflow_viewport` — Step 2 regression test;
  fails on `51bc46d6445`, passes after the fix.
- `test_footer_reflow_keeps_following_transcript_content_reachable` — a
  taller footer pushes subsequent content into the existing scroll flow.

## Implementation order and verification

Before writing code, complete the spec approval gate. Then:

- Step 0: confirm the pre-approval multi-line `Button` proof recorded in
  "Library evidence" still applies to the installed library. If the library
  changes, repeat the disposable inline proof and record its result in this
  spec. On failure, stop; the fallback there applies.
- Step 1: run the relevant targeted baseline once through
  `scripts/run_tests.sh`, before any new test file exists.
- Step 2: add the regression test and confirm it fails on the unchanged code.

The baseline run covers these files:
`tests/tui/test_footer_action_buttons.py`, `test_tbv_footer_focus.py`,
`test_tool_body_footer_hygiene.py`, `test_compact_error_footer.py`,
`test_tool_footer_fallback.py`, `test_tool_ux_pass5_d.py`,
`test_ux_phase4_p3.py`, `test_tool_panel.py`, and
`tests/tui/test_invariants.py`. The three added compatibility files exercise
`MagicMock`, `fake_mount`, and partially constructed footer fixtures.
Record the exact selected file list.
Run each new test as `scripts/run_tests.sh path::test_name`, then run one
combined verification with the same baseline targets plus the new file.
Compare failure names against baseline; fix every new failure. Never run
`tests/tui/`. Report every skip and unavailable terminal check.
Capture evidence in `docs/reports/2026-10-13-web-footer-wrap/`; the
implementation creates this directory.

Update the TUI skill after implementation. Drafting permits the disposable
inline library proof recorded above. Drafting produces no production code,
test files, captures, or physical-terminal acceptance checks.

## Change control

Footer review pass 8 on 2026-10-13 reports zero HIGH, MEDIUM, and LOW
issues. This spec is APPROVED through the review workflow; the pre-approval
multi-line Button gate also passes.
If approved behavior changes, return affected contracts to DRAFT and reset
their acceptance evidence. Set IMPLEMENTED only after code and tests merge.
Set Acceptance from recorded evidence, separately from lifecycle status.

## Implementation evidence — 2026-10-13

The shared footer implementation and all 16 named test functions are complete.
Mounted captures cover web and mixed fixtures at pane widths 60 and 100, with
compact suppression after 100 → 50. The regression also uses real HermesApp
completion through `ToolPanel.set_result_summary`.

Evidence: `docs/reports/2026-10-13-web-footer-wrap/README.md` in the repository.
Physical-terminal and production-skin acceptance remain unverified. Status
stays APPROVED until code and tests merge. Acceptance is partial.
