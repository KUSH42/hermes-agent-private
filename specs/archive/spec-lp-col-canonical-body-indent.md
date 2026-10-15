# Layout — Canonical Body Indent (LP-COL) Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** Audit `audit_layout_output_message_panels_2026-05-09.md` issues:
- H1 → LP-COL-2 (UserMessagePanel / ToolPanel left-edge mismatch)
- H2 → LP-COL-3 (FooterPane indent 1-col jog)
- M1 → LP-COL-4 (CodeSection / OutputSection 6-col indent misalignment)
- M2 → LP-COL-5 (compact-density comment gap)
- L1 → LP-COL-5 (dead-rule audit note)
**Test file:** `tests/tui/test_lp_col_canonical_indent.py`
**Estimated tests:** ~22
**Owner paths:** `hermes_cli/tui/hermes.tcss`, `hermes_cli/tui/tool_panel/_footer.py`,
`hermes_cli/tui/widgets/message_panel.py`, `hermes_cli/tui/widgets/output_panel.py`

---

## Summary

OutputPanel currently has three competing left-edge contracts: 2-col padding
(UserMessagePanel, CopyableBlock margin), 1-cell vkey border (no layout space consumed —
ToolPanel, ReasoningPanel), 6-col padding (CodeSection/OutputSection inside tool body).
Result: user message text, tool body text, and tool footer chips each land in a different
column. This spec defines **one canonical body indent** (`$body-indent: 2`) and pins every
top-level surface and tool body content to it. vkey border accents remain visual but are
paired with explicit padding so the layout column matches across surfaces.

Invariant gate: `tests/tui/test_invariants.py` (IL-1..IL-8) must stay green on every PR
that touches the owner paths above (project rule: `.claude/CLAUDE.md` §Tool call system).

---

## LP-COL-1 — Define canonical indent variable

### Problem

No single source of truth for the body column. Each surface picks its own
padding/margin/border combination, making cross-surface alignment impossible to audit
statically.

### Fix

Add to `hermes_cli/tui/hermes.tcss` at the top variable block (Textual requires TCSS
variables to be declared in the TCSS file itself — see
`docs/reference_tcss_variable_gotcha.md`):

```tcss
/* canonical horizontal indent for top-level message content */
$body-indent: 2;
```

Also expose as a Python constant in `hermes_cli/tui/widgets/output_panel.py` for use in
Python-side style queries and tests:

```python
# hermes_cli/tui/widgets/output_panel.py
BODY_INDENT_COLUMNS: int = 2  # mirrors $body-indent in hermes.tcss
```

All TCSS rules introduced by this spec reference `$body-indent` where a single literal is
sufficient. Where the canonical 2 is split across two surfaces (e.g. LP-COL-2 uses
`padding-left: 1` on ToolPanel and `padding-left: 1` on BodyPane), the individual values
remain literals because `$body-indent / 2` is not valid TCSS; a comment must reference
`$body-indent` to document the intent.

### Tests (2)

- `test_body_indent_constant_exposed` — import `BODY_INDENT_COLUMNS` from
  `hermes_cli.tui.widgets.output_panel`, assert `== 2`
- `test_tcss_references_body_indent` — open `hermes_cli/tui/hermes.tcss`, assert the
  string `$body-indent: 2` appears in the variable block

---

## LP-COL-2 — UserMessagePanel left edge matches tool body (H1)

### Problem

`widgets/message_panel.py:810` (UserMessagePanel `DEFAULT_CSS`) declares `padding: 0 2`.
ToolPanel uses `border-left: vkey` (a Textual gutter character that consumes no layout
space) so its body content starts ~1 col left of UserMessagePanel content. Visible in
2026-05-09 screenshot.

### Fix

ToolPanel: keep `border-left: vkey` for the visual accent rail **and** add explicit
`padding-left` values so the rendered text column matches UserMessagePanel.

`hermes.tcss` ToolPanel block — add `padding-left`:

```tcss
ToolPanel {
    height: auto;
    padding-left: 1;          /* half of $body-indent; vkey rail is visual-only */
}
ToolPanel BodyPane {
    padding-left: 1;          /* + parent padding-left 1 = $body-indent (2) total */
}
```

UserMessagePanel keeps `padding: 0 2` unchanged (canonical anchor). Net effect: every
top-level block's first content column is 2.

Note: the two `padding-left: 1` values sum to `$body-indent` (2). They cannot use
`$body-indent` directly because TCSS arithmetic is not supported; each carries a comment
referencing the constant.

### Behavior table

| Surface | CSS mechanism | Effective body col |
|---------|---------------|--------------------|
| UserMessagePanel | `padding: 0 2` (`message_panel.py:810`, left = 2) | 2 |
| ReasoningPanel | `margin: 0 2` (`hermes.tcss:229`, left = 2) | 2 |
| CopyableBlock | `margin: 0 2` (`widgets/renderers.py:326`, left = 2) | 2 |
| ToolPanel BodyPane | `padding-left:1` (ToolPanel) + `padding-left:1` (BodyPane) + vkey (visual only) | 2 |

### Tests (5)

- `test_user_message_first_text_col_eq_2` — mount `UserMessagePanel` via `run_test`, query
  `widget.styles.padding.left`, assert `== 2`
- `test_tool_panel_body_first_text_col_eq_2` — mount `ToolPanel` + `BodyPane` via
  `run_test`, query accumulated `padding_left` through parent chain, assert `== 2`
- `test_reasoning_panel_first_text_col_eq_2` — mount `ReasoningPanel`, query
  `widget.styles.margin.left`, assert `== 2`
- `test_copyable_block_first_text_col_eq_2` — mount `CopyableBlock`, query
  `widget.styles.margin.left`, assert `== 2`
- `test_user_message_and_tool_body_columns_equal` — mount both surfaces in a single
  `run_test` app, assert effective left-indent of BodyPane text equals effective
  left-indent of UserMessagePanel text

---

## LP-COL-3 — FooterPane indent matches BodyPane (H2)

### Problem

`tool_panel/_footer.py:380` (`FooterPane.DEFAULT_CSS`) declares `padding: 0 1`. After
LP-COL-2, BodyPane content lands at col 2 (parent `padding-left:1` + own
`padding-left:1`). FooterPane, which is a sibling of BodyPane inside ToolPanel, only
inherits the parent's `padding-left:1` — its own `padding: 0 1` adds a further 1 on the
left, so footer chips/stderr tail also land at col 2. **No change to FooterPane's own
`padding` value is needed**, but the DEFAULT_CSS comment must be updated to make the
dependency on LP-COL-2 explicit so future maintainers do not remove the parent padding.

### Fix

Update `tool_panel/_footer.py` `FooterPane.DEFAULT_CSS` comment to document that
`padding: 0 1` is intentional in conjunction with ToolPanel's `padding-left: 1` (added by
LP-COL-2):

```python
# tool_panel/_footer.py FooterPane.DEFAULT_CSS
DEFAULT_CSS = """
FooterPane {
    height: auto;
    /* padding-left: 1 here + ToolPanel padding-left: 1 (LP-COL-2) = $body-indent (2). */
    /* Do not change without updating hermes.tcss ToolPanel padding-left. */
    padding: 0 1;
    display: none;
    color: $text-muted;
    layout: vertical;
}
"""
```

No numeric value changes — only comments added. Alignment correctness is verified by
tests against the rendered column.

### Tests (3)

- `test_footer_chip_col_eq_body_col` — mount a `ToolPanel` with both `BodyPane` (one line
  of text) and `FooterPane` (one chip) via `run_test`; query `styles.padding.left` on each
  and add parent `ToolPanel.styles.padding.left`; assert totals equal
- `test_stderr_tail_col_eq_body_col` — same setup with stderr tail widget in FooterPane;
  assert accumulated left equals `BODY_INDENT_COLUMNS`
- `test_footer_action_chip_col_eq_2` — mount standalone `FooterPane` with parent
  `padding-left: 1` applied via CSS class; assert chip's effective left column == 2

---

## LP-COL-4 — Tool body content unified column (M1)

### Problem

`hermes.tcss:648–649`:

```tcss
CodeSection { padding-left: 6; }
OutputSection { padding-left: 6; }
```

ExecuteCodeBlock body sections sit at col 6 (aligned to the header label column).
Non-section body content (`ToolBodyContainer CopyableRichLog`, `hermes.tcss:636`,
`padding-left: 0`) starts at col 0 relative to BodyPane → cross-tool misalignment of 6
cols for section-based tools vs. 0 for non-section tools.

### Fix

Drop the 6-col label-alignment indent. After LP-COL-2, the canonical body col is 2 for
every kind of tool content. Header label/icon column alignment is achieved by the header's
internal layout, not by indenting body content under it.

```tcss
/* hermes.tcss */
ToolBodyContainer CopyableRichLog {
    padding-left: 0;        /* unchanged — parent BodyPane padding-left carries to col 2 */
    height: auto;
    overflow-y: hidden;
    overflow-x: hidden;
}

CodeSection { padding-left: 0; }     /* was: 6 — body now aligns with BodyPane col 2 */
OutputSection { padding-left: 0; }   /* was: 6 — body now aligns with BodyPane col 2 */
```

**Risk flag:** if any renderer relies on the 6-col offset for visual alignment of
sub-elements (e.g. inline label continuation), it must be retrofitted to align via header
internal layout. This is a separate follow-up spec; do not block this spec on it. Flag
affected renderers in the PR description.

Exception handling note: no new exception paths are introduced by this change. The TCSS
change is load-time only; no Python exception handling is required.

### Tests (5)

- `test_code_section_col_eq_2` — mount `CodeSection` inside a `BodyPane` with parent
  `padding-left: 1`; query `styles.padding.left`; assert accumulated left col == 2
- `test_output_section_col_eq_2` — same for `OutputSection`
- `test_shell_stderr_col_eq_2` — mount `CopyableRichLog` inside `ToolBodyContainer` inside
  a `BodyPane`; assert accumulated left == 2
- `test_search_result_col_eq_2` — same with a search-result renderer widget
- `test_execute_codeblock_and_shell_columns_equal` — mount both a `CodeSection`-based tool
  body and a plain `CopyableRichLog` tool body; assert their effective first-text columns
  are equal

---

## LP-COL-5 — Compact-density comment and dead-rule audit (M2, L1)

### Problem

- **M2:** `hermes.tcss:760` density-compact `UserMessagePanel` padding override
  (`padding: 0 1`) has no comment cross-referencing the base LP-COL-2 canonical rule.
  Future maintainers may remove or change the compact override without realising it breaks
  the compact-mode column contract.

- **L1 (note only):** `hermes.tcss:878` `ToolPanel { margin-bottom: 0; }` was flagged in
  the audit as potentially dead. Examination shows it is **not dead** — it is the base
  specificity-0,1,0 rule that the tier rules (specificity 0,1,1) override for hero/default.
  compact/trace tiers inherit the `0` from this base rule. No deletion is needed; a
  clarifying comment is sufficient.

### Fix

Add comment above the compact override at `hermes.tcss:760`:

```tcss
/* Compact-density override of base UserMessagePanel padding (0 2 → 0 1).
 * Pairs with LP-COL-2 canonical indent ($body-indent: 2 → 1 in compact).
 * When changing $body-indent, also update this rule. */
HermesApp.density-compact UserMessagePanel { margin: 0; padding: 0 1; }
```

Add comment above the margin-bottom base rule at `hermes.tcss:878`:

```tcss
/* Base margin-bottom: 0 for ToolPanel. Intentional: compact/trace tiers inherit this
 * value; hero/default tiers override to 1 via the rules below (specificity 0,1,1
 * wins over this rule's 0,1,0). Do not delete — removing breaks compact/trace spacing. */
ToolPanel { margin-bottom: 0; }
```

### Tests (2)

- `test_compact_padding_documented` — open `hermes_cli/tui/hermes.tcss`, assert the
  sentinel comment string `Pairs with LP-COL-2 canonical indent` appears on the line
  immediately before `HermesApp.density-compact UserMessagePanel`
- `test_margin_bottom_base_rule_commented` — open `hermes_cli/tui/hermes.tcss`, assert
  the sentinel string `Do not delete` appears in the comment block immediately preceding
  `ToolPanel { margin-bottom: 0; }`

---

## Implementation order

1. **LP-COL-1** — establishes the indent constant and Python export; no behavior change.
2. **LP-COL-2 + LP-COL-3 + LP-COL-4** as one atomic PR — they share the same column
   contract; partial landing leaves visible misalignment intact. LP-COL-3 depends on
   LP-COL-2's parent `padding-left: 1` for its column math to hold.
3. **LP-COL-5** — comment-only cleanup; independent, can land any time after LP-COL-2.

---

## Test file layout

```python
# tests/tui/test_lp_col_canonical_indent.py

class TestCanonicalIndentConstant: ...       # 2 tests (LP-COL-1)
class TestUserAndToolBodyAlignment: ...      # 5 tests (LP-COL-2)
class TestFooterPaneIndent: ...              # 3 tests (LP-COL-3)
class TestToolBodyContentUnified: ...        # 5 tests (LP-COL-4)
class TestColCleanup: ...                    # 2 tests (LP-COL-5)
class TestCrossSurfaceIntegration: ...       # 5 tests (cross-surface column parity)
# Total: ~22
```

Cross-surface integration tests (in `TestCrossSurfaceIntegration`):
- `test_all_top_level_surfaces_col_eq_2` — mount UserMessagePanel, ReasoningPanel,
  CopyableBlock, ToolPanel BodyPane; assert all effective left cols == 2
- `test_footer_matches_body_col` — mount full ToolPanel; assert FooterPane col == BodyPane col
- `test_code_section_matches_plain_body_col` — assert CodeSection col == CopyableRichLog col
- `test_compact_density_all_surfaces_col_eq_1` — same mounts with `density-compact` CSS
  class applied; assert all cols == 1
- `test_indent_constant_matches_tcss_declaration` — assert `BODY_INDENT_COLUMNS == 2` and
  TCSS file contains `$body-indent: 2`

All tests use direct widget mount via `run_test` + `widget.styles.*` property queries or
TCSS file content grep. No full `HermesApp` runs.

---

## Out of scope (deferred)

- Renderer header label-column alignment fix triggered by LP-COL-4 (only if a renderer
  breaks). Track separately.
- Touch surfaces beyond OutputPanel children.
- TCSS arithmetic support for `$body-indent / 2` (not a Textual feature; not planned).
