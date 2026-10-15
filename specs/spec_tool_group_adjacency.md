# TUI — Remove Tool Grouping Spec

**Status:** IMPLEMENTED
**Implementation:** complete <!-- not started | partial | complete -->
**Acceptance:** partial <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-15
**Branch base:** `feat/textual-migration`
**Addresses:** GRP-1..GRP-3 (tool grouping moves placed blocks; plan accent and ERR borders shift content)
**Test file:** `tests/tui/test_tool_grouping_removed.py`
**Estimated tests:** 7 (6 in the test file, 1 gate in `test_invariants.py`); existing grouping tests deleted (GRP-3)
**Concept:** `docs/concept.md` v3.11 — UX guarantee 8 (Placement stability) and
§"Independent tool blocks". User decision 2026-10-15: remove grouping.
**Prerequisite:** commit `docs/concept.md` v3.11 (uncommitted in the working
tree on 2026-10-15) before GRP-1.

History of this file: it first specified a ToolGroup adjacency fix
(TGA-1..4), then rail groups (RG-1..5). The user removed grouping on
2026-10-15. RG-3 (gutter reservation) survives as GRP-2.

Review log: pass 1 (2026-10-15) found 5 HIGH, 11 MEDIUM, 6 LOW; all applied.
Pass 2 (2026-10-15) found 2 HIGH, 1 MEDIUM, 1 LOW; all applied; none rejected.
Pass 3 (2026-10-15) found 0 HIGH, 0 MEDIUM, 0 LOW; APPROVED.

---

## Summary

Tool grouping moves placed tool panels. It wraps them in a `ToolGroup`
container after mount, and a stall sweep replaces panels with a chip. It also
pulls a tool above text written before it. The user decided to remove
grouping. Each tool block stays independent: density tiers compact finished
blocks, each block shows its own PHASE and errors, `Enter` collapses one
block, and in browse mode `a` expands all and `A` collapses all
(`services/keys.py:469-482`). This spec also reserves the left gutter column
on every tool panel, including ChildPanel, so plan accent and ERR tint stop shifting
content by one column.

---

## GRP-1 — Stop forming groups

### Problem

In `MessagePanel._mount_nonprose_block`, under the `# Top-level path` comment
(`hermes_cli/tui/widgets/message_panel.py:597-603` at `deb502127a5`):

```python
try:
    from hermes_cli.tui.tool_group import _maybe_start_group
    _maybe_start_group(self, block)
except Exception:  # il-ex-1-exempt: swallow, intentional_fire_and_forget
    # CSS variable lookup failed; use default colour
    pass
```

This is the only caller of `_maybe_start_group`. The `except` block also
breaks the project exception rule (`.claude/CLAUDE.md` §"Exception handling").

### Fix

Delete that `try`/`except` block (identify it by content; ORD-3 step 5 adds
lines to the same method). The bootstrap and append branches that follow
stay unchanged.

### Acceptance criteria

- Fixture: Pilot app, two shell ToolPanels mounted 100 ms apart (inside the
  old 500 ms shell-batch window, `tool_group.py:1356`). Action: mount through
  `MessagePanel._mount_nonprose_block`, then `pilot.pause()` five times.
  Result: both panels are direct children of the `MessagePanel` in mount
  order. Failure: any other parent or order. Verification: Pilot test.

### Tests (2)

- `test_regression_grp_1_second_shell_call_not_reparented` — the acceptance
  fixture; assert `panel.parent is message_panel` for both and their relative
  order. Why: placement stability. It fails before the fix, because the
  worker reparents both panels into a group.
- `test_grp_1_prose_between_tools_stays_between` — Pilot: panel, prose
  block, panel; the child order is unchanged after `pilot.pause()`. Why:
  grouping used to pull the second tool above the text.

---

## GRP-2 — ToolPanels reserve their left gutter column

### Problem

A Textual left border takes one layout column: `styles.gutter` is padding
plus `border.spacing`, and `spacing` is 1 for any left edge
(`venv/lib/python3*/site-packages/textual/css/styles.py:607-613`,
`_style_properties.py:379-391`). The comments at `hermes.tcss:921` and
`hermes.tcss:933-944` (LP-COL-2) state that `vkey` takes no layout space;
that statement is wrong.

Today a ToolPanel has no left border by default
(`hermes.tcss:904-907`, GUT-D M-GUT-8 removed the base rule). Its body sits
at column 2: ToolPanel `padding-left: 1` plus BodyPane `padding-left: 1`
(`hermes.tcss:940-945`). A border appears later and pushes the content one
column right, to column 3:

- plan accent, when `tool-panel--accent` is added. The class can arrive
  after mount through the `planned_calls` watch
  (`tool_panel/_core.py:334`, handler `_on_planned_calls_changed` at line
  386);
- ERR tint at completion (`hermes.tcss:917`, `ToolPanel.tool-panel--error`).

The completed-accent rule (`hermes.tcss:919`) only recolours an existing
accent border.

### Fix

1. Before `hermes.tcss:908`, add:

   ```css
   /* Placement stability (concept.md v3.11 guarantee 8): reserve the gutter
      column from first paint, so accent and ERR change only its colour.
      A left border takes one layout column (Textual styles.gutter). */
   ToolPanel { border-left: vkey transparent; }
   ```

   The installed Textual parses `transparent`
   (`venv/lib/python3*/site-packages/textual/color.py:801`).
2. In the LP-COL-2 block (`hermes.tcss:933-945`), change `ToolPanel
   { padding-left: 1; }` to `padding-left: 0`. ChildPanel inherits the same border and padding. Body column on a top-level
   panel: border (1) + BodyPane padding (1) = 2, the LP-COL body indent,
   with or without an accent. ChildPanel also uses border 1 + BodyPane padding 1 = 2; its depth offset stays unchanged.
3. Rewrite the comments at `hermes.tcss:921` and `hermes.tcss:933-938` to say
   that a left border takes one column and that the reserved border replaces
   the old ToolPanel padding.
4. FooterPane: the LP-COL-3 comment in `tool_panel/_footer.py`
   (`FooterPane.DEFAULT_CSS`) relies on the parent's left inset of 1. The
   border now supplies that inset; update the comment, not the value.
5. Update `tests/tui/test_lp_gutter_philosophy.py` and
   `tests/tui/test_gutter_column_alignment.py` (lines 98-113) where they
   assert `ToolPanel { padding-left: 1 }`.

### Acceptance criteria

- Fixture: Pilot app with a top-level ToolPanel that has no plan entry.
  Action: mount, add `tool-panel--accent`, then complete as an error through
  `ToolRenderingService.complete_tool_call(..., is_error=True)`. Result:
  `panel.query_one(BodyPane).content_region.x` is identical at all three
  steps, and equals the `content_region.x` of a `UserMessagePanel` body in the
  same app. Failure: any difference. Verification: Pilot test.
- Real terminal: `~/.hermes/tui-e2e-harness/` with a fake server that sends
  one failing `terminal` call; tmux captures at STARTED and after ERR. Pass:
  the first header glyph is in the same column in both captures. Record
  terminal type, size, and OS in the PR.

### Tests (3)

- `test_regression_grp_2_error_completion_does_not_shift_body` — the
  acceptance fixture. Why: a completing tool must not move. It fails before
  the fix: the ERR border moves the body from column 2 to 3.
- `test_grp_2_late_plan_accent_does_not_shift_body` — add the accent class
  after mount; `BodyPane.content_region.x` unchanged. Why: a late plan batch
  must not move a placed tool.
- `test_grp_2_child_panel_accent_and_error_keep_body_column` — mount a
  ChildPanel inside a SubAgentPanel; record BodyPane.content_region.x before
  accent, after accent, and after error completion. Assert the same column
  at all three steps. Why: the reserved gutter contract includes children.

---

## GRP-3 — Delete the grouping code

### Problem

After GRP-1, nothing creates a group. `hermes_cli/tui/tool_group.py`
(1,501 lines) and its consumers are dead.

### Fix

Delete `hermes_cli/tui/tool_group.py`. Then make each change below. Line
numbers are at `deb502127a5`.

| Site | Change |
|---|---|
| `widgets/output_panel.py:782-795` | delete the group tier pass, including its comment |
| `services/keys.py:438-452` | delete the `ToolGroup` branch inside `elif key == "enter":`; keep line 437 and the `headers` branch |
| `services/keys.py:485-499` | delete the `GroupBody` branch of `escape` |
| `services/browse.py:221-228`, `238-255`, `265-268` | delete the group class import, the group anchor branch, and the group branch of the `_TH` case |
| `services/browse.py:17` | delete the `GLYPH_COLLAPSE, GLYPH_EXPAND` import if line 249 was its only user (it is, at `deb502127a5`) |
| `tools_overlay.py:752-760` | delete "expand enclosing ToolGroup" |
| `tool_panel/_completion.py:288-305` | delete `_emit_diff_stat_for_renderer` |
| `tool_panel/_completion.py:417-418` | delete its call |
| `tool_panel/_completion.py:732` | delete `self.post_message(self.__class__.Completed())` |
| `tool_panel/_core.py:163-164` | delete `class Completed(Message)`; `tool_group.py:949` was its only handler |
| `tool_panel/_core.py:150` | delete the docstring sentence that names ToolGroup |
| `tool_panel/_core.py:188` | delete `"tool-panel--grouped"` from `COMPONENT_CLASSES` |
| `body_renderers/diff.py:399-404` | delete the `diff_lines` property and the `_diff_lines` field it reads, once grep shows no reader left in `hermes_cli/` |
| `tool_blocks/_streaming.py` | delete lines 228 (`_abandoned` field), 248-254 (`_line_err_count`, the line-message counters, and `_line_msg_timer`), 297-298 (the line-message timer), 428-434 and 438-455 (`StreamingLineAppended` counting and `_flush_line_messages`), 578 (`_line_err_count` write). Keep lines 435-437 (the animation-clock visibility block); delete `_flush_line_messages` by method name |
| `tool_blocks/_streaming.py` `_mark_abandoned` (starts at line 645) | delete the method. Replace its ILMSG-2 comment with a comment next to `_update_microcopy`'s direct `set_microcopy` write: "ILMSG-2: _update_microcopy owns the internal streaming status and _microcopy_shown flag. It writes to the body directly so the status write and flag update stay together." retain the ILMSG-2 marker |
| `tool_blocks/_streaming.py:773`, `808`, `1234` | remove the `self._abandoned` term from each condition (lines 771-772 comment goes too) |
| `services/tool_microcopy.py:6`, `62-65` | remove the `_abandoned` term and the `abandoned=%s` log field; update the producer comment at line 6 |
| `tests/tui/test_invariants.py:3541`, `3547` | change the ILMSG-2 allowlist text to name only `_update_microcopy` |
| `services/plan_sync.py:6-7` | delete the docstring sentence "Group rollup is owned by tool_group._recompute_group_state" |
| `tool_panel/layout_resolver.py:56-59` | delete the "Group caps" comment and `GROUP_CAP_DEFAULT`, `GROUP_CAP_COMPACT`, `GROUP_CAP_TRACE` |
| `resize_utils.py:8` | delete `THRESHOLD_TOOL_NARROW` (only user: `tool_group.py:42`) |
| `pane_manager.py:63` | change the comment `# = resize_utils.THRESHOLD_TOOL_NARROW` to `# minimum centre width` |
| `hermes_cli/config.py:1172-1175` | delete `shell_pipeline_ms` and `diff_attach_window_s` and their comments |
| `hermes.tcss` | delete every rule whose selector names `ToolGroup`, `GroupHeader`, or `GroupBody` (including `hermes.tcss:1050-1054`), and the line 1006-1007 comment block |

Keep `parent_clamp` in `layout_resolver.py`: `SubAgentPanel` still sets it
(`sub_agent_panel.py:303-312`). The chip CSS lived in `tool_group.py`
`DEFAULT_CSS` and goes with the file.

Configuration: after deletion, `display.tool_grouping` and the
`HERMES_TOOL_GROUPING` environment variable (read at `tool_group.py:115-122`)
are ignored. `display.tool_group_widget` was never read (docstrings only,
`tool_group.py:10,470`). `shell_pipeline_ms` and `diff_attach_window_s` leave
`DEFAULT_CONFIG`; a user file that sets them keeps an ignored key. No config
version bump: nothing is transformed. Grep `docs/` and `website/` for all
five names and delete instructions.

Tests: find affected files with

```
grep -rlE "ToolGroup|GroupHeader|GroupBody|tool_group|_maybe_start_group|GROUP_CAP_|_mark_abandoned|_abandoned|_emit_diff_stat_for_renderer|StreamingLineAppended|DiffStatUpdate|ToolPanel.Completed|shell_pipeline_ms|diff_attach_window_s|THRESHOLD_TOOL_NARROW|tool-panel--grouped|diff_lines" tests/
```

Record the file count in the PR. Known members include
`test_layout_resolver_pressure.py:66-68`, `test_stall_group_clear.py:50-106`,
`test_tool_stall_escalation.py`, `test_aud2_st_streaming_tools.py`,
`test_quick_wins_c_services.py:90-103`, `test_streaming_pipeline_gaps.py:182`,
`test_renderer_swap.py:249`, `test_tool_render_high.py:188-615`,
`test_tool_spec.py:414`, `test_tool_panel.py:558-576`, and `test_patch_control_codes.py:39`.
In the mixed control-code test, remove only the deleted `renderer.diff_lines`
assertion. Keep renderer-selection, rendered-output, summary, and
source-preservation assertions. Delete tests that
cover only removed behavior; in mixed files keep the rest. List every
deleted test name in the PR description.

After the deletion, run `ruff check --select=F401,F841,F821,F811
hermes_cli/tui/` and `vulture hermes_cli/tui/ --min-confidence 80`, and
resolve new hits. F401 is added here so unused imports left by the deletion
are found.

### Tests (2)

- `test_grp_3_tool_group_module_removed` —
  `importlib.util.find_spec("hermes_cli.tui.tool_group") is None`, and an AST
  scan of every `*.py` under `hermes_cli/` finds no `Name`, `Attribute`, or
  import alias equal to `ToolGroup`, `GroupBody`, or `GroupHeader`. Comments
  are not scanned. Why: a stray import revives a dead path.
- `test_regression_grp_3_no_live_tool_panel_moves` — gate in
  `tests/tui/test_invariants.py`. Rule: in `widgets/message_panel.py`,
  `services/tools.py`, and `transcript/window.py`, parse each function with
  `ast`; a call `X.remove()` or `P.move_child(X, ...)` fails the gate when
  `X` is a `Name` whose identifier matches the regex
  `(^|_)(panel|tool_panel|block)$`, unless the enclosing function is in this
  allowlist:
  - `services/tools.py::ToolRenderingService.remove_streaming_tool_block`
    (`tools.py:1247`, explicit removal by the runtime);
  - `services/tools.py::ToolRenderingService.lc_drain_gen_queue`
    (`tools.py:2260`, turn-end cleanup of unstarted blocks);
  `ToolRenderingService._discard_generation` (GPR-1 in
  `spec_tool_generation_pairing.md`) removes through `detach_live_shell` in
  `transcript/live.py`, and `services/transcript.py::detach_view`
  (output-history C unload) is also outside the scanned files, so neither
  needs an entry. Why: placement stability needs a mechanical gate. The
  gate must fail on `tool_group.py` content pasted into a scanned file; prove
  it with a negative fixture in the test.

---

## Implementation order

1. Commit `docs/concept.md` v3.11.
2. GRP-2 — independent; fixes the column shift.
3. GRP-1 — stops grouping.
4. GRP-3 — deletion, in its own commit so it can be reverted alone. The GRP-1
   test asserts only parent and order, so it stays valid if GRP-3 is reverted.

Targeted test runs: `test_tool_grouping_removed.py`, `test_tool_panel.py`,
`test_tool_call_state_machine.py`, `test_mount_order.py`,
`test_lp_gutter_philosophy.py`, `test_gutter_column_alignment.py`,
`test_gutter_nested_rails.py`, the edited test files, and
`test_invariants.py`.

---

## Change control

If an `APPROVED` spec changes behavior, set `Status` back to `DRAFT`, name the
changed issue IDs, and mark their evidence unverified. Editorial fixes do not
reset approval. `Acceptance` stays `unverified` until evidence exists; do not
infer it from `IMPLEMENTED`.

---

## Test file layout

```python
# tests/tui/test_tool_grouping_removed.py

class TestNoGrouping: ...      # GRP-1, 2 tests
class TestGutterReserve: ...   # GRP-2, 3 tests
class TestModuleRemoved: ...   # GRP-3, 1 test
# Total: 6 tests in this file + 1 gate in test_invariants.py = 7
```
