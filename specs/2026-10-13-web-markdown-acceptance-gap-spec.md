# Tool panels — Width floors spec (WG-1)

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-13 (revised and split 2026-10-15)
**Branch base:** `feat/textual-migration`
**Addresses:** WG-1 (completion plan A3, WR-M1 remaining width-floor gap)
**Test files:** `tests/tui/test_tool_panel.py`, `tests/tui/test_web_markdown.py`
**Estimated tests:** 9 new functions, with parameter cases
**Depends on:** `spec_tool_panel_width_floor_resolver.md` (WFR; resolver decisions) and `spec_web_output_test_harness.md` (WH; harness and capture scene)
**Related specs:** `spec_web_native_link_receipt.md` (WG-2, split from this file)
**Recommended profile:** H. The "Recommended implementation order and model guidance" section of `specs/tool-placement-completion-plan.md` (order 7) owns the profile's model and reasoning effort. The profile approves nothing.

Review log: pass 1 (2026-10-15) found 8 HIGH, 12 MEDIUM, 6 LOW; all applied;
none rejected. Pass 2 (2026-10-15) found 3 HIGH, 11 MEDIUM, 5 LOW; all
applied; none rejected. Pass 3 (2026-10-15) found 5 HIGH, 7 MEDIUM, 3 LOW; all
applied; none rejected. Pass 4 (2026-10-15, with WH) found 5 HIGH, 12
MEDIUM, 3 LOW across both files; all applied; none rejected. Pass 5
(2026-10-15, with WH pass 2) found 4 HIGH, 11 MEDIUM, 4 LOW across both
files; all applied; finding 15 was already resolved by the concept v3.12
edit made during the pass; none rejected. Pass 6 (2026-10-15, with WH
pass 3) found 2 HIGH, 6 MEDIUM, 5 LOW in this file; 12 applied; finding 9
rejected because this file's table maps `surface` to presentation and copies
no row of WFR's geometry table. By the user's 2026-10-15 instruction, no
further review pass starts. After pass 3, the user approved a split: WG-2 moved to
`spec_web_native_link_receipt.md`, and the harness and capture scene moved to
`spec_web_output_test_harness.md`. After pass 5, with the user's permission
(2026-10-15), the resolver part (former Fix steps 1-8 and their 5 tests)
moved to `spec_tool_panel_width_floor_resolver.md` (WFR). The filename stays
because the plan and handover cite it.

## Summary

Enforce the existing shared tool-panel width floors. Completed web Markdown
already renders safely; the earlier evidence report records 610 passing
tests, with no skips, as a historical snapshot, not a current run. The new
acceptance checks remain unverified until implementation and native checks
run. Native browser receipt is WG-2's gate. Clipboard receipt belongs to the
output-copy spec (`2026-10-13-web-renderers-output-copy-spec.md`, WR-C1
criterion 4).

## Scope and contract owners

This spec changes shared panel presentation. It does not change Markdown
parsing, link policy, or copy behavior.

- `docs/concept.md:416`, "Minimum viable width," owns the width-floor contract.
  The change implements that clause; it adds no axis value or concept clause.
  This spec reads "a placeholder at the panel level" as one placeholder per
  `ToolPanel`, not one per `OutputPanel`.
- `docs/concept.md:244`, UX guarantee 8 "Placement stability," owns panel
  placement. A floor transition must not remove, re-mount, move, or replace
  the panel. The concept's test row at `docs/concept.md:964` defines the
  recorded tuple and the assertions.
- `docs/concept.md:82–91`, "Multi-block rhythm" (v3.12), owns the gap after a
  panel: one row after every top-level tool block at every tier, none after
  nested child panels. Floor mode does not change any margin: the gap after a
  floored panel equals its measured `margin-bottom` before the floor.
- `hermes_cli/tui/tool_panel/layout_resolver.py:61–62`, `THRESHOLDS`, owns
  `MIN_BLOCK_COLS` and `MIN_VIEWPORT_COLS`. Tests must import these values.
- WFR owns the resolver's floor decisions (`surface`), stored geometry,
  notification, the replay exemption, and the swap's decision source.
- `docs/reference_output_panel_mount_order.md`, "Dynamic mount order," owns
  OutputPanel mount placement. Floor changes must preserve that placement and
  existing scroll logic.
- `hermes_cli/tui/hermes.tcss` owns `ToolPanel` stylesheet rules. The floor
  rules go there.
- `docs/reports/2026-10-13-web-markdown/README.md:38–43` records the width gap.

All source references describe the checkout on 2026-10-15. Re-grep before
implementation. The prior WR-M1 spec (`2026-10-13-web-renderers-markdown-spec.md`) keeps its independent lifecycle and
acceptance fields. Passing this spec supplies evidence for its remaining width
criterion; merge status must still be checked separately.

### Flagged drift

Rhythm drift (resolved 2026-10-15): the concept said COMPACT and TRACE
panels get no trailing gap, while `hermes.tcss:952–962` (LP-RHYTHM-1) gives
every `ToolPanel` `margin-bottom: 1`. With the user's approval, concept v3.12
now matches the stylesheet. This spec relies on neither; it requires only
that floor mode leaves margins unchanged.

ChildPanel view state: production creates `ChildPanel`s only at
`services/tools.py:792` and never gives them a view state, so
`_resolve_pass` skips them (`output_panel.py:745`). This spec therefore does
not give `ChildPanel` its own floor; a child is hidden with its delegate
parent's `BodyPane` when the parent is floored, and otherwise keeps its
existing presentation. Own floors for child panels are an open item (plan row
FU-6).

## WG-1 — Enforce width floors without losing panel state

### Problem

At a measured block width of 32 columns, the body remains visible.
The contract instead requires `· <category> · <outcome>` without body or footer.
Below the viewport floor, the contract requires a panel placeholder.

WFR makes the resolver report a floor as `LayoutDecision.surface`. Nothing
applies that surface to a panel yet.

`ToolPanel._apply_layout`, at `tool_panel/_core.py:564`, applies density,
header, body, and footer independently. `ToolPanel.compose`, at line 286,
yields the lifted header, the collapsed action strip, `BodyPane`,
`FooterPane`, and the hint row. `ChildPanel.compose`
(`tool_panel/_child.py:39–54`) overrides it without calling super and sets
`_collapsed_strip = None`. A delegate panel's `BodyPane` hosts a
`SubAgentPanel` with its `ChildPanel`s (`services/tools.py:756–798`).

Visibility writers:

- `BodyPane` (`tool_panel/_footer.py:151`) has no inline display writer. All
  body writers write widgets inside it: the block's `ToolBodyContainer`
  (`_core.py:483`, `_child.py:100`, `write_file_block.py:298`,
  `execute_code_block.py:553`), and the COMPACT summary frame that
  `BodyPane._render_compact_body` mounts (`_footer.py:357–366`).
- The footer has six inline writers: `_core.py:657` and `_completion.py:709`
  on the panel's `FooterPane`, and `_footer.py:742`, `:748`, `:751`, `:753`
  in `FooterPane` itself. Inline styles take precedence over stylesheet
  rules.
- `hermes.tcss:1008` shows the hint row of a minified errored panel
  (`ToolPanel.--minified.tool-panel--error .--focus-hint { display: block; }`).
  A floor rule must win against it.

### Fix

WFR makes the resolver the single owner of width-floor decisions. This spec
makes `ToolPanel` the single owner of their visible application, for every
`ToolPanel` except `ChildPanel` (see "Flagged drift"), including non-web
renderers. Steps 1-8 are WFR's Fix steps 1-8; the numbering below continues
at 9 so that existing references stay valid.

9. **Panel resize hook.** In `ToolPanel.on_resize` (`_actions.py:808`),
   compare the new width with `_last_resize_w` before updating it. If it
   changed, find the owning OutputPanel as the first `OutputPanel` in
   `self.ancestors`. If one exists and its `_floor_resolve_pending` flag is
   False, set the flag and schedule `call_after_refresh` of a new
   `OutputPanel._floor_resolve()` method. That method first sets
   `_floor_resolve_pending = False`, then calls `self._resolve_layout()`.
   The flag is an `OutputPanel` attribute initialized to False. Floor mode
   keeps the measured content width unchanged (Fix step 12), and the
   `OutputPanel` keeps a stable scrollbar gutter (`hermes.tcss:217`), so the
   hook cannot oscillate.
10. **Floor widget.** Add `ToolPanel._make_floor_static()`, which returns one
    non-focusable `Static` with class `--floor-text`. Store it as
    `self._floor_text`. In `ToolPanel.compose`, yield it immediately after the
    lifted header (first when no header exists), before every other child.
    Add `ToolPanel .--floor-text { display: none; }` to `ToolPanel.DEFAULT_CSS`
    (`_core.py:165`), so the widget is hidden in apps that do not load
    `hermes.tcss`. `ChildPanel.compose` is unchanged (see "Flagged drift,"
    ChildPanel view state).
11. **Floor-mode state and guarded footer.** Add `self._floor_surface`
    (initialized to `"normal"`); floor mode means
    `self._floor_surface != "normal"`. Add
    `self._floor_entry_tier: DensityTier | None = None`. Add
    `ToolPanel._write_footer_display(visible: bool)`: outside floor mode it
    sets the footer's `display` to `visible` at once; in floor mode it writes
    nothing and keeps nothing, because restore (Fix step 16) runs the footer
    stage, which recomputes footer visibility from current content and the
    decision. Migrate the six
    footer writers listed above to this method. `FooterPane` writers call it
    on the first `ToolPanel` in `self.ancestors`; if none exists, they write
    directly. Body writers are not migrated: they write inside `BodyPane`,
    which Fix step 12 hides as a whole.
12. **Apply floor.** For a floor decision on a `ToolPanel` that is not a
    `ChildPanel`, `_apply_layout` (`_core.py:564-679`) runs or skips its
    stages as follows, then applies the floor:

    | Stage (lines) | Floor decision |
    |---|---|
    | Axis-bus write (580-597) | run |
    | Tier class (599-602) | run |
    | ERR phase class (604-614) | run |
    | Density flash (616-632) | skip |
    | Reactives `density`, `collapsed`, `_auto_collapsed` (634-639) | skip |
    | History override record (640-648) | run |
    | Footer density and visibility (650-657) | skip |
    | Header tier mirror (659-663) | run |
    | Body delegation (665-679) | skip |

    A `ChildPanel` ignores floor decisions: if `isinstance(self, ChildPanel)`
    and the decision's surface is not `"normal"`, `_apply_layout` returns
    before its first stage. Every resolve on a `ChildPanel` passes
    `floors_enabled=False`. The two call sites are `action_toggle_collapse`
    (`_actions.py:195-212`) and the completion resolve in
    `_apply_complete_auto_collapse` (`_completion.py:607-622`, reached from
    `set_result_summary` and `_child.py:89-90`); each passes the flag when
    `self` is a `ChildPanel`.
    - First, if the focused widget is a descendant of a surface that floor
      mode hides (for example a footer chip, or a `ChildPanel` inside the
      hidden `BodyPane`), call `panel.focus()` on the panel that applies the
      floor, before hiding any surface.
    - On entry into floor mode (previous `_floor_surface` was `"normal"`):
      set `_floor_entry_tier` to the resolver's current tier, and set the
      footer's `display` to False directly.
    - Set `_floor_surface` to `decision.surface`.
    - Add class `--width-floor` to the panel.
    - Hide `BodyPane`, the lifted header, the collapsed action strip (when it
      exists), and the hint row through rules in `hermes.tcss` of the form
      `ToolPanel.--width-floor > <child> { display: none !important; }`. Add
      `.--floor-text { display: none; }` and
      `ToolPanel.--width-floor > .--floor-text { display: block; }`.
      `hermes.tcss` already uses `!important` (line 357). The marker makes
      the floor rules win against `hermes.tcss:1008` and every other
      `display` rule for those children;
      `test_floor_panel_hides_all_auxiliary_rows_for_one_line_reading` pins
      this for a minified errored panel. None of these children has an
      inline display writer.
    - Keep the panel's margins and the reserved left border
      (`hermes.tcss:911`). The border column is the layout gutter that
      concept v3.11 reserves from first paint (`docs/concept.md:1056–1057`),
      not block surface; it keeps its color in both floor forms. The measured
      content width does not change when the floor applies. The panel shows
      one content row.
13. **Floor text.** In degenerate mode, write literal `Text` containing
    `· {panel._category.value} · {view_state.state.value}`. `ToolCategory`
    (`tool_category.py:23`) owns category values. `ToolCallState`
    (`services/tools.py:103`) owns outcome values. Do not create a second map.
    In viewport-placeholder mode, write literal `viewport too narrow` from one
    named module constant in `tool_panel/_core.py`. Crop to the measured
    panel content width without wrapping; for example at a 20-column
    terminal the content is 18 columns and shows `viewport too narro`.
    Literal-text assertions use a content width of at least 19 columns or
    compare against the cropped prefix.
14. **Deferral surfaces.** With unknown geometry, the panel shows its existing
    normal presentation. `_resolve_pass` skips a panel without view state
    (`output_panel.py:745–746`); until view state exists, both floor forms
    wait and the panel shows its existing pre-state presentation.
15. **Phase updates.** In `ToolPanel._on_view_axis_change` (`_core.py:436`),
    refresh the floor text when the state axis changes and floor mode is
    active. The watcher exists only after `_attach_axis_watcher`
    (`_core.py:416`) runs, which production does through
    `ToolRenderingService._associate_tool_panel` (`services/tools.py:1395`) or
    `_lookup_view_state` (`_core.py:524`); the WH harness binds views through
    `_associate_tool_panel`. Completion, streaming, and cancellation continue
    to update the payload and renderer while surfaces are hidden. Do not clear
    buffered output, dispose the renderer, or change user overrides.
16. **Restore.** For a normal decision while in floor mode: set
    `_floor_surface = "normal"`, remove `--width-floor`, and then run every
    `_apply_layout` stage for the decision. The footer stage (650-657) is the
    last footer writer on restore. Body delegation (665-679) runs when
    `decision.tier != _floor_entry_tier`, or when the view state is ERROR and
    `BodyPane._err_body_locked` is False (the error body is mounted only by
    body delegation, `_core.py:675`); otherwise it is skipped. Then clear
    `_floor_entry_tier`. Skipping body delegation at an unchanged tier
    keeps the body widgets mounted (including a delegate's `SubAgentPanel`
    and `ChildPanel`s), as a width change at the same tier does today. A tier
    change (for example CANCELLED, which the resolver computes as COMPACT)
    runs body delegation as any tier change does today. A body built while
    narrow already used normal rows (WFR Fix step 6).

**Nested panels.** A delegate panel's `ChildPanel`s live inside its
`BodyPane` (`services/tools.py:756–798`). When the delegate panel is in floor
mode, its children are hidden with the `BodyPane`, and only the delegate's
floor row shows. `ChildPanel`s do not apply floors of their own (see
"Flagged drift").

**Overrides.** Floors take precedence over focus, error recovery, HERO
locks, and parent clamps. Those inputs stay stored and take part in normal
resolution after the width returns. A stored user override
(`_user_collapse_override` with `_user_override_tier`, written only by
`action_toggle_collapse`, `_actions.py:176–189`) survives a floor. A density
chosen with `D` or `shift+d` (`_actions.py:1077–1100`) is not a resolver input
today: the next notified decision overwrites it (`_core.py:677`). A floor
transition notifies, so after restore that density returns to the resolver
tier. This is existing behavior and is accepted; this spec does not make the
density cycle durable.

**User actions in floor mode.** The panel stays focusable. Actions that write
collapse or compact intent still write it through their existing handlers;
the visible surface stays the floor form, and the intent takes effect when the
width returns.
- `action_toggle_collapse` (Enter, `ToolPanel` binding at `_core.py:185`):
  in floor mode only, it chooses its target from `_user_override_tier` when
  `_user_collapse_override` is True, and from `_resolver.tier` otherwise.
  Outside floor mode it keeps today's rule (`_actions.py:176–182`, target from
  `_resolver.tier`). Two presses in floor mode on a panel whose stored
  override is COMPACT or DEFAULT therefore return the stored override to its
  first value.
- `ChildPanel.action_toggle_compact` (`alt+c`, `_child.py:23`, `:82`) keeps
  its behavior; a child's intent written before its parent's floor survives
  the floor.
- The header flash is not visible while the header is hidden; this is
  accepted behavior. Scroll actions change nothing visible while the body is
  hidden.

### Behavior table

WFR's behavior table (rows R1-R9) owns the mapping from geometry to
`surface`. This table owns what each surface looks like on a `ToolPanel`
that is not a `ChildPanel`.

| `surface` | Presentation |
| --- | --- |
| `"viewport_placeholder"` | One content row `viewport too narrow` (cropped to the content width); no header, body, footer, strip, or hints |
| `"degenerate"` | One content row with category and outcome; no header, body, footer, strip, or hints |
| `"normal"` | Existing density and renderer behavior |

### Acceptance criteria

Use the WH harness (`WebOutputApp`) with mounted panels, real
`ToolRenderingService.complete_tool_call` dispatch for DONE and ERROR, and
`ToolRenderingService.cancel_tool_call` (`services/tools.py:2065`) for
CANCELLED. Record evidence in
`docs/reports/2026-10-13-web-markdown-acceptance-gap/`.

1. Placement across both floors. Fixture: `raw_result(name, STRUCTURE)`
   (`tests/tui/test_web_markdown.py:55`) for `web_search` and
   `web_extract`, completed in `WebOutputApp`. Resize so the measured block
   width is `MIN_BLOCK_COLS` minus one, exactly `MIN_BLOCK_COLS`, and
   `MIN_BLOCK_COLS` plus one, with `app.screen.size.width` at least
   `MIN_VIEWPORT_COLS`; then resize so `app.screen.size.width` is
   `MIN_VIEWPORT_COLS` minus one, exactly `MIN_VIEWPORT_COLS`, and
   `MIN_VIEWPORT_COLS` plus one. WFR rows R1, R3, and R4
   with this table's presentation must hold. Record the `docs/concept.md:964` tuple and
   the measured `margin-bottom` for each panel before and after each
   transition. Fail on: a visible hidden surface, wrapped floor text, a body
   row below the block floor, a changed `margin-bottom`, any change in the
   recorded tuple, or any `remove` or `move_child` call on the panel.
   Verification: `test_floor_boundaries_keep_placement_and_hide_surfaces`,
   which also saves one SVG screenshot per state with `app.save_screenshot`
   to `docs/reports/2026-10-13-web-markdown-acceptance-gap/floor-<name>-<state>.svg`;
   criterion 4 covers the terminal resize itself.
2. Completion while narrow. Run matrix: outcome (DONE, ERROR, CANCELLED) ×
   floor (degenerate, placeholder) = 6 runs, plus one control run per
   outcome that never narrows. Each run starts a call at normal width with 5
   streamed lines; the narrowed runs narrow the terminal, finish the call
   (DONE and ERROR through `complete_tool_call`, CANCELLED through
   `cancel_tool_call`), and widen the terminal again. Result: the restored
   panel's body rows, footer visibility, and tier equal those of the
   control run for the same outcome (CANCELLED typically restores at the
   resolver's COMPACT tier with its summary row; the control run defines the
   expected form). Fail on: any difference from the control run, a stale
   outcome, or a changed payload. Verification:
   `test_floor_completion_then_restore_keeps_truthful_status_and_body`;
   criterion 4 repeats the DONE case natively.
3. User state across a floor. Resize normal → degenerate → placeholder →
   normal for each of these panels, one run each:
   - (a) a focused web panel with no user override: `_user_collapse_override`
     False and `_user_override_tier` `None` after restore;
   - (b) a panel with stored override COMPACT, focused, with two Enter
     presses while degenerate: stored override COMPACT after restore;
   - (c) a panel with stored override DEFAULT: unchanged after restore;
   - (d) a delegate panel whose `ChildPanel` had `alt+c` pressed before the
     resize: after restore the `ChildPanel` is still mounted in the
     delegate's `BodyPane`, and its `_compact_mode` and
     `_user_touched_compact` are unchanged;
   - (e) a completed non-web `terminal` panel: tier, `_user_collapse_override`,
     `_user_override_tier`, and body rows equal their values before the
     resize;
   - (f) a panel whose focused widget is a footer chip: focus on the panel
     after the floor applies;
   - (g) a delegate panel with a focused `ChildPanel`, narrowed until the
     delegate's floor applies: the child is hidden and focus is on the
     delegate panel; after restore the child is still mounted in place.
   Runs (a), (e), and (f) also check scrolling: floor mode adds no scroll
   write of its own, so `OutputPanel._user_scrolled_up` after restore equals
   its value before the resize. The exact scroll offset follows the existing
   fraction logic (`widgets/output_panel.py:833-840`) and is not asserted;
   floor mode can clamp `scroll_y` to 0, so a user-scrolled position is not
   kept. Plan row FU-7 records that gap. In every run the criterion-1 tuple
   stays unchanged. Fail on: any stated value that differs, focus elsewhere,
   or a moved panel. Verification: mounted assertions. Runs (b), (c), (d),
   (f), (g), the scroll checks, and criterion 2's ERROR and CANCELLED runs
   have no native evidence; while they remain mounted-only, `Acceptance`
   stays `partial`.
   Separate check (no resize): (h) normal mode, errored panel with stored
   override COMPACT and one Enter press: the target comes from
   `_resolver.tier` as today, so the stored override becomes COMPACT when
   the resolver tier is DEFAULT. A `ChildPanel` narrower than
   `MIN_BLOCK_COLS` inside a normal delegate: one Enter press toggles its
   collapse as today and never adds `--width-floor`.
4. Native resize check: run `scripts/capture_web_markdown.py --floor-scene
   --focus-log <path>` (WH-2) through tmux in a real pseudoterminal: 100x35
   (normal) → 36x20 (degenerate: block below `MIN_BLOCK_COLS`, viewport at
   least `MIN_VIEWPORT_COLS`) → press `f` → 20x12 (placeholder) → 100x35.
   - Read the block widths from the focus log (WH-2 Fix step 4). If 36x20
     does not give a block width below the floor, lower the width until it
     does and record the size used.
   - Expected focus in every log line written after the scene set focus
     (WH-2 Fix step 3): `scene-web-extract`. Fail on any other focused widget
     in those lines.
   - Run every native capture with `HERMES_DETERMINISTIC=1`, which fixes
     time-varying header text (`_completion.py:84`, `:714`).
   - Control run: a separate run at 100x35 that never narrows; press `f`
     and capture the settled pane. It defines each panel's expected rows,
     including the completed `web_search` result.
   - Settled floor captures must show one content row per visible top-level
     panel, unchanged gaps, no body or footer, and no row for the hidden
     child while the delegate is floored.
   - Restoration capture, taken after the final restore and before any key
     press: each panel shows the same rows as in the control capture.
   - Then press Enter once. Expected: the focused panel shows the form of
     the tier that `action_toggle_collapse` (`_actions.py:176-181`) selects
     from the restored tier: the compact summary row when the restored tier
     is not COMPACT, and the expanded body when it is COMPACT. Record the
     restored tier from the restoration capture. The stored override value
     is checked by mounted assertions only.
   - Record OS, terminal name and version, `$TERM`, tmux version, skin,
     dimensions, pane captures, `pipe-pane` bytes, and the focus log.
   Missing native evidence leaves acceptance partial.

### Tests — 9 new functions

Parameterize boundary cases from imported thresholds and state enums. Both
files use module-level test functions; follow that convention.

- `tests/tui/test_tool_panel.py` (8):
  - `test_floor_boundaries_keep_placement_and_hide_surfaces` — criterion 1.
  - `test_floor_panel_hides_all_auxiliary_rows_for_one_line_reading` —
    measured content height, literal text, kept left border, unchanged
    `margin-bottom`, and hidden header, `BodyPane` (including a COMPACT
    summary), footer, strip, and hints, including after `set_result_summary`
    runs and for a `--minified` errored panel.
  - `test_floor_completion_then_restore_keeps_truthful_status_and_body` —
    criterion 2, the 6-run matrix against the control runs.
  - `test_non_web_panels_share_the_floor_contract` — a non-web panel mounts
    floor text first after the header and uses the shared path; a
    `ChildPanel` mounts no floor text.
  - `test_floor_resize_preserves_focus_and_scroll_state` — criterion 3 runs
    (a), (e), (f), and the scroll checks.
  - `test_floor_preserves_collapse_intent_and_toggles_stored_intent` —
    criterion 3 runs (b), (c), (d), the separate check (h), and the narrow
    `ChildPanel` Enter check.
  - `test_delegate_floor_hides_children_and_moves_focus_to_parent` —
    criterion 3 run (g).
  - `test_first_measured_layout_replaces_unknown_geometry` — mount a
    completed `web_extract` panel in `WebOutputApp` at 32x20: after the first
    resolve pass the surface is `"degenerate"` and the floor text equals
    `f"· {panel._category.value} · {ToolCallState.DONE.value}"`;
    after a resize to 100x35 the surface is `"normal"`.
- `tests/tui/test_web_markdown.py` (1):
  - `test_web_markdown_returns_complete_after_width_floor_recovery` — in
    `WebOutputApp`, both tools show, after a narrow-and-restore, the same
    rendered rows and renderer state as a control run at 100 columns.
Strengthen the existing
`test_markdown_density_counts_visible_rows_to_preserve_identity`
(`test_web_markdown.py:249`) narrow-layout loop at lines 272–281: run it in
`WebOutputApp`, replace the gap-only observation with floor assertions,
replace `'Section 19' in log_text(app)` with equality to the rows captured at
100 columns before the loop, and query the `OutputPanel` instead of
`VerticalScroll` for the kept scroll assertion.

## Implementation order

1. Implement WFR, then implement and pass the WH harness spec. If WH's stop
   rule fires, stop.
2. Record the targeted baseline with `scripts/run_tests.sh` for these files
   under `tests/tui/`: `test_density_resolver.py`, `test_tool_panel.py`,
   `test_tool_blocks.py`, `test_invariants.py`, `test_web_markdown.py`,
   `test_web_integration.py`, `test_tool_body_renderer_regression.py`,
   `test_renderer_registry_streaming.py`, `test_resize_output_panel.py`,
   `test_decision_threading.py`, `test_layout_resolver_pressure.py`,
   `test_child_panel.py`, `test_output_panel.py`, and
   `test_transcript_replay.py`.
3. Implement WG-1 in the panel path. Verify each new or
   changed test through the wrapper's single-test node syntax.
4. Run one targeted verification pass with the same files. Report skipped,
   xfailed, pre-existing failing, or unavailable tests separately.
5. Run the criterion-4 native check.
6. Update the evidence report and the TUI skill. Set acceptance from recorded
   results. Check merge evidence before setting lifecycle status to
   IMPLEMENTED.

The full repository suite and the whole TUI directory are outside this
targeted verification. No dependency change is required. Drafting this spec
runs no tests and changes no production code.

## Change control

The spec remains DRAFT until review reaches zero remaining issues.
Implementation requires explicit user instruction. A behavior change after
approval returns the spec to DRAFT and marks affected acceptance checks
unverified.

## Test file layout

```python
# tests/tui/test_tool_panel.py         — 8 module-level test functions (WG-1)
# tests/tui/test_web_markdown.py       — 1 module-level test function (WG-1)
# Total: 9 tests
```
