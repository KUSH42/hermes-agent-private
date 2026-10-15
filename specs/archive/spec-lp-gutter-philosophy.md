# Layout — Gutter Philosophy (LP-GUTTER) Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** Audit `audit_layout_output_message_panels_2026-05-09.md` M3
**Depends on:** `spec-lp-col-canonical-body-indent.md` (LP-COL) — canonical `$body-indent` must be settled before implementing LP-GUTTER
**Test file:** `tests/tui/test_lp_gutter_philosophy.py`
**Estimated tests:** ~10

---

## Summary

Three sibling block types use three different gutter conventions: ReasoningPanel (`border-left: vkey` via `hermes.tcss:231` with `margin: 0 2`), ToolPanel (`border-left: vkey` per category via `hermes.tcss:861-865`), CopyableBlock (whitespace only via `margin: 0 2`), `_EchoBullet` (inline `❯` text with `padding: 0 2`). The mixed conventions imply a structural hierarchy that does not exist — reasoning content is parity with prose, not a child of it. This spec unifies the gutter convention: **every top-level message block carries a 1-cell vkey rail accent in a category-specific colour, with the text column landing at 2 (matching LP-COL `$body-indent`)**. Pure-whitespace margins and inline-bullet-only gutters are augmented or replaced by the rail model.

---

## Frame

Categories and rail colours after this spec:

| Block | Category | Rail var |
|-------|----------|----------|
| UserMessagePanel | user | `$user-accent` |
| MessagePanel (assistant prose, via CopyableBlock) | assistant | `$accent` |
| ReasoningPanel | reasoning | `$reasoning-accent` (existing) |
| ToolPanel | per category (existing) | `$tool-*-accent` (existing, untouched) |

Rail convention: `border-left: vkey <colour> 60%` on every block; `padding-left: 1` inside the widget to compensate for visual rail weight; **zero external `margin-left`** so the rail edge aligns at column 0 of the content area; total text column = rail(1) + padding-left(1) = **2** (matches LP-COL `$body-indent`).

ToolPanel category rails are unchanged by this spec.

---

## LP-GUTTER-1 — CopyableBlock carries assistant rail

### Problem

`hermes_cli/tui/widgets/renderers.py:326` — `CopyableBlock.DEFAULT_CSS` is:

```python
DEFAULT_CSS = "CopyableBlock { height: auto; margin: 0 2; }"
```

Text starts at col 2 (margin-left:2), no rail. Sits visually as plain prose with whitespace gutter while ReasoningPanel directly below carries a vkey rail. This implies prose is "above" reasoning in hierarchy — they are siblings.

### Fix

Replace `DEFAULT_CSS` in `CopyableBlock` (`hermes_cli/tui/widgets/renderers.py:326`):

```python
DEFAULT_CSS = """
CopyableBlock {
    height: auto;
    margin: 0;
    padding: 0 1;
    border-left: vkey $accent 60%;   /* $accent: existing skin var, no new declaration */
}
"""
```

Text column = rail(1) + padding-left(1) = 2 (matches LP-COL).

### Tests (2)

- `test_copyable_block_has_vkey_border` — asserts `widget.styles.border_left[0] == "vkey"` after mounting a bare `CopyableBlock` in a test app
- `test_copyable_block_first_text_col_eq_2` — asserts `widget.content_region.x == 2` (i.e. text origin is column 2)

---

## LP-GUTTER-2 — UserMessagePanel carries user rail; bullet stays inline

### Problem

`hermes_cli/tui/widgets/message_panel.py:806-812` — `UserMessagePanel.DEFAULT_CSS` is:

```python
DEFAULT_CSS = """
UserMessagePanel {
    height: auto;
    margin: 1 0 0 0;
    padding: 0 2;
}
"""
```

Text starts at col 2 (padding-left:2), no rail. Inline `❯` bullet at first line only; wrapped lines carry plain whitespace — no rail continuity. `$user-accent` CSS variable does not exist in any of the 11 bundled skin DESIGN.md files.

### Fix

**Step 1 — CSS change** (`hermes_cli/tui/widgets/message_panel.py`, `UserMessagePanel.DEFAULT_CSS`):

```python
DEFAULT_CSS = """
UserMessagePanel {
    height: auto;
    margin: 1 0 0 0;   /* keep top margin for rhythm; left margin zeroed */
    padding: 0 1;       /* was: 0 2 */
    border-left: vkey $user-accent 60%;
}
"""
```

Text column for bullet `❯` and all wrapped lines = rail(1) + padding-left(1) = 2.

**Step 2 — palette key** — Add `user-accent` to all 11 bundled skin DESIGN.md files under `x-hermes: colors:`. Each skin file lives at `hermes_cli/skins/<name>/DESIGN.md`. Initial values:

| Skin | `user-accent` |
|------|--------------|
| hermes | `'#4db6ac'` (teal complement to gold) |
| ares | `'#C7A96B'` (same as `reasoning-accent`; refine per visual review) |
| catppuccin | `'#89b4fa'` (same as `reasoning-accent`) |
| charizard | `'#F29C38'` (same as `reasoning-accent`) |
| matrix | `'#00d849'` (same as `reasoning-accent`) |
| mono | `'#aaaaaa'` (same as `reasoning-accent`) |
| poseidon | `'#5DB8F5'` (same as `reasoning-accent`) |
| sisyphus | `'#D3D3D3'` (same as `reasoning-accent`) |
| slate | `'#7eb8f6'` (same as `reasoning-accent`) |
| solarized-dark | `'#268bd2'` (same as `reasoning-accent`) |
| tokyo-night | `'#7aa2f7'` (same as `reasoning-accent`) |

Per-skin visual differentiation between `user-accent` and `reasoning-accent` is deferred to a follow-up skin audit; the initial values above are functional placeholders that ensure the rail renders.

**Step 3 — compact rule** (`hermes.tcss:760`) — The existing compact override is:

```
HermesApp.density-compact UserMessagePanel { margin: 0; padding: 0 1; }
```

After this fix, `padding: 0 1` is already the DEFAULT_CSS value and `margin: 0` zeros the top margin in compact. This rule is **compatible as-is** — no change needed to `hermes.tcss:760`.

### Behavior table

| Condition | Rail colour | Text col |
|-----------|-------------|----------|
| Skin defines `$user-accent` | `$user-accent` at 60% | 2 |
| Skin missing `$user-accent` (regression/missing) | Textual default (transparent/no border) | 2 (padding still correct) |
| `density-compact` active | Same rail, `margin: 0` removes top gap | 2 |

### Tests (3)

- `test_user_message_has_vkey_border` — mounts `UserMessagePanel("hello")` in a test app, asserts `widget.styles.border_left[0] == "vkey"`
- `test_user_accent_var_defined_in_palette` — calls `load_design_md_payload(path)` (from `hermes_cli.skin_engine`) for each of the 11 skin DESIGN.md paths returned by `_bundled_skins_dir()`, asserts each resulting `SkinPayload.colors` dict has key `"user-accent"`
- `test_user_message_wrapped_line_aligned_with_first_line` — mounts `UserMessagePanel` with a long message that wraps, asserts `content_region.x == 2`

---

## LP-GUTTER-3 — ReasoningPanel margin → zero; rail column parity

### Problem

ReasoningPanel's gutter layout is split across two files:

**`hermes_cli/tui/widgets/message_panel.py:51-56` (`DEFAULT_CSS`):**

```python
DEFAULT_CSS = """
ReasoningPanel {
    display: none;
    height: auto;
    margin: 0 2;
}
...
ReasoningPanel #reasoning-collapsed {
    background: $primary 5%;
    padding: 0 1;
    height: 1;
    display: none;
}
"""
```

**`hermes.tcss:228-232` (global override):**

```css
ReasoningPanel {
    margin: 0 2;
    border-left: vkey $reasoning-accent 60%;
}
```

The rail is defined in `hermes.tcss`. Both files declare `margin: 0 2`. With `margin: 0 2` and no `padding-left`, text begins at col 3 (margin-left:2 pushes widget right; vkey rail sits at col 2; no padding, text at col 3). After LP-GUTTER-1 and LP-GUTTER-2 set all other blocks to col 2, ReasoningPanel is misaligned.

Additionally, `#reasoning-collapsed` (the collapsed-state stub widget) has `padding: 0 1` in DEFAULT_CSS (line 62). After adding `padding-left: 1` to the parent `ReasoningPanel`, the collapsed row will inherit the parent's padding context; the child's own `padding: 0 1` must be zeroed to prevent double-padding the collapsed row relative to expanded content rows.

### Fix

**Step 1 — `message_panel.py` DEFAULT_CSS** (`hermes_cli/tui/widgets/message_panel.py:51-72`): update `ReasoningPanel` and `#reasoning-collapsed` rules:

```python
DEFAULT_CSS = """
ReasoningPanel {
    display: none;
    height: auto;
    margin: 0;              /* was: 0 2 */
    padding: 0 1;           /* new: rail compensation, text → col 2 */
}
ReasoningPanel.visible {
    display: block;
}
ReasoningPanel #reasoning-collapsed {
    background: $primary 5%;
    padding: 0;             /* was: 0 1; parent padding-left:1 already applied */
    height: 1;
    display: none;
}
ReasoningPanel.--closeable.--collapsed #reasoning-collapsed {
    display: block;
}
ReasoningPanel.--closeable:hover {
    background: $accent 5%;
}
"""
```

**Step 2 — `hermes.tcss:228-232`**: update the global override (border-left stays; margin removed since DEFAULT_CSS now owns margin: 0). In Textual, `hermes.tcss` has higher specificity than `DEFAULT_CSS`, so `padding: 0 1` must appear in both to ensure the value is applied regardless of load order:

```css
ReasoningPanel {
    padding: 0 1;           /* mirrors DEFAULT_CSS; tcss wins on specificity */
    border-left: vkey $reasoning-accent 60%;
    /* margin: 0 2 removed — DEFAULT_CSS now declares margin: 0 */
}
```

Text column = rail(1) + padding-left(1) = 2.

**Step 3 — `hermes.tcss:243`** (`ReasoningPanel StreamingCodeBlock { margin: 0 0 1 2; }`): The child code block's `margin-left: 2` is intentional indentation relative to the reasoning prose. Before this fix: code block started at col 2(parent margin) + 0(parent padding) + 2(child margin-left) = col 4 from page edge. After this fix: code block starts at rail(1) + 1(parent padding) + 2(child margin-left) = col 4 from page edge — **same absolute column, no change needed to `hermes.tcss:243`**. Add a comment noting this:

```css
ReasoningPanel StreamingCodeBlock {
    opacity: 0.7;
    border: round $surface-darken-2;
    margin: 0 0 1 2;  /* left:2 = intentional code indent inside rail; see LP-GUTTER-3 */
}
```

The compact override at `hermes.tcss:758` (`HermesApp.density-compact ReasoningPanel { margin: 0; }`) becomes a no-op after this change — **leave it in place** as a defensive dead rule.

### Tests (2)

- `test_reasoning_panel_first_text_col_eq_2` — mounts `ReasoningPanel` (with `.visible` class applied) in a minimal test app, asserts `widget.content_region.x == 2`
- `test_reasoning_aligned_with_user_and_prose` — mounts all three (UserMessagePanel, CopyableBlock, ReasoningPanel with `.visible`) in a shared container, asserts all three `content_region.x` values are equal

---

## LP-GUTTER-4 — Density-compact rail visibility regression

### Problem

`hermes.tcss:757-764` — density-compact rules zero `margin` on message panels. After LP-GUTTER-1/2/3 the gutter is a `border-left` (not margin), so rails survive compact automatically. This section adds regression tests to pin that invariant.

No code change is needed in `hermes.tcss` for LP-GUTTER-4 itself (the compact rules are already compatible as analysed in LP-GUTTER-2 and LP-GUTTER-3). The tests mount an app, apply the `density-compact` CSS class to `HermesApp`, and assert rail presence on each block type.

### Fix

No production code change. The test mechanism is: mount `HermesApp` (or a minimal equivalent with `OutputPanel` + composed children), add class `density-compact` to the root app widget via `app.add_class("density-compact")`, then query the target widgets and assert `border_left` is `"vkey"`.

### Tests (3)

- `test_compact_user_panel_has_rail` — applies `density-compact`, mounts `UserMessagePanel("x")`, asserts `styles.border_left[0] == "vkey"`
- `test_compact_reasoning_has_rail` — applies `density-compact`, mounts `ReasoningPanel` with `.visible`, asserts `styles.border_left[0] == "vkey"`
- `test_compact_copyable_block_has_rail` — applies `density-compact`, mounts `CopyableBlock`, asserts `styles.border_left[0] == "vkey"`

---

## Implementation order

1. **LP-COL** must land first — this spec depends on `spec-lp-col-canonical-body-indent.md` to settle the canonical `$body-indent` = 2 contract. Do not begin LP-GUTTER while LP-COL is still in flux.
2. **LP-GUTTER-1** (CopyableBlock) — simplest change, lowest blast radius; validates the rail + padding column model.
3. **LP-GUTTER-3** (ReasoningPanel) — moves rail from `hermes.tcss` to zero-margin model; validates column parity with LP-GUTTER-1.
4. **LP-GUTTER-2** (UserMessagePanel + `$user-accent` palette key) — biggest change; requires skin authoring updates across all 11 DESIGN.md files.
5. **LP-GUTTER-4** regression tests — last, after all three rail changes are in place.

---

## Test file layout

```python
# tests/tui/test_lp_gutter_philosophy.py

class TestCopyableBlockRail: ...       # 2 tests (LP-GUTTER-1)
class TestUserMessageRail: ...         # 3 tests (LP-GUTTER-2)
class TestReasoningPanelColumn: ...    # 2 tests (LP-GUTTER-3)
class TestCompactDensityRails: ...     # 3 tests (LP-GUTTER-4)
# Total: 10
```

LP-GUTTER-1/2/3 tests use a minimal `App` subclass with the target widget composed; no full `HermesApp` needed. LP-GUTTER-4 tests require a `HermesApp` instance with `density-compact` class added; use `run_test` with `pilot.app.add_class("density-compact")` before querying widget styles.

---

## Out of scope

- Replacing `❯` glyph or changing `_EchoBullet` semantics.
- Tool category accent palette changes (existing colours retained).
- Rail width > 1 cell (vkey only).
- Per-skin opt-out of unified rail policy (skins can re-colour but not remove).
- `docs/concept.md` — this spec does not touch the tool call subsystem and requires no new clauses in the frozen concept doc (v3.6, freeze through 2026-05-11).

---

## Risk

- **Missing `$user-accent` in a skin** — would render the rail as Textual's default (no visible border). **Mitigation:** `test_user_accent_var_defined_in_palette` (LP-GUTTER-2 test 2) asserts all 11 skins define the key; CI failure blocks ship.
- **Compact mode visual density** — three always-visible rails in compact may feel busier. **Mitigation:** LP-GUTTER-4 regression tests pin rail presence; if user feedback rejects compact rails, add `HermesApp.density-compact CopyableBlock, UserMessagePanel, ReasoningPanel { border-left: none; }` opt-out without touching LP-GUTTER logic.
- **ReasoningPanel `#reasoning-collapsed` padding** — resolved in LP-GUTTER-3 Fix Step 1: `#reasoning-collapsed` padding zeroed to `0` to prevent double-padding against parent's new `padding: 0 1`.
