# TUI — Markdown Typography Polish Spec

**Status:** IMPLEMENTED
**Spec ID:** 2026-05-09-MDTYPE
**Owner:** xush
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** F6 (typography) — S2 and S3 screenshots reviewed during the 2026-05-09 working session: bullet em-dash overload, narrow-width sub-bullet collision, and dim composer placeholder. Source observations are inlined in each issue's *Problem* section below; no separate audit doc is referenced.
**Related deferred spec:** `/home/xush/.hermes/2026-05-09-code-block-phase-glyph-spec.md` (CODEPHASE-1, BLOCKED-BY-FREEZE)
**Test file:** `tests/tui/test_markdown_typography.py`
**Estimated tests:** 8

---

## Summary

Screenshot audit S2/S3 surfaced three small typography polish items, all on the markdown-rendering and composer-skin surface:

1. Em-dash overload in bullet lists (`• Title — clause — clause` reads as three em-dashes per row).
2. Sub-bullet 2-space indent collides with parent bullet at narrow widths.
3. Composer placeholder fails WCAG AA against the default `$app-bg` background.

Bundled because all three revert as one typography pass. Subsystem count: 2 (markdown ANSI renderer in `agent/rich_output.py`; skin/CSS layer in `hermes_cli/tui/hermes.tcss` + `hermes_cli/skins/hermes/DESIGN.md`). Test count: 8. Both within split-criteria limits per `.claude/CLAUDE.md` (>2 subsystems or >35 tests trigger split).

---

## Out of scope (explicit deferrals)

- **CODEPHASE-1** (streaming vs done glyph in code-block headers) — adds a new redundant-signal row and skin role; `docs/concept.md` v3.6 freeze (active through 2026-05-11) blocks new redundant-signal rows. Tracked in `2026-05-09-code-block-phase-glyph-spec.md` with status `BLOCKED-BY-FREEZE`. Re-opens only with explicit user approval to bump concept.md to v3.7 (per `.claude/CLAUDE.md` post-freeze rule).
- **`↓ scrolled` badge placement** — the audit claimed the badge scrolls with content; `hermes_cli/tui/hermes.tcss:1263-1270` defines `OutputPanelScrollBadge { dock: bottom; ... }` (a fixed-chrome rule). The audit and the code disagree; this requires diagnosis (pre-W-11 screenshot, or `--visible` state machine misfired) before a fix can be specified. Not in this spec.
- **Animated streaming glyph rotation** — motion-channel addition; concept-doc-frozen surface; deferred indefinitely.

---

## MDTYPE-1 — Bullet em-dash separator → colon normalisation

### Problem

`agent/rich_output.py:1421-1438` renders unordered list items by passing the raw content through `apply_inline_markdown`. When the source markdown is `- **Title** — body — clause`, the rendered line keeps all em-dashes verbatim and reads `• Title — body — clause` — three visually identical separators per line, which the audit flagged as overload (S3 row 4).

The fix is **not** to preserve both colon and dash forms (that would change nothing). The fix is to **normalise the title-body separator to `: `** when the source uses ` — ` as the title-body separator, leaving body em-dashes untouched. Result: `• Title: body — clause` — at most one em-dash per line, at the genuine aside position.

Current code (`agent/rich_output.py:1421-1438`):

```python
m = _MD_UL_RE.match(line)
if m:
    indent, _marker, content = m.group(1), m.group(2), m.group(3)
    level = len(indent) // 2
    bullets = _md_val("bullets") or ["•", "◦", "▸", "·"]
    bullet = bullets[min(level, len(bullets) - 1)]
    # Task list detection
    tm = _MD_TASK_RE.match(content)
    if tm:
        ...
        return f"{indent}{bullet} {checkbox_sym} {rest_rendered}"
    return f"{indent}{bullet} {apply_inline_markdown(content, reset_suffix=reset_suffix)}"
```

`apply_inline_markdown` is the inline (per-character ANSI) pass; `content` reaches it verbatim — there is no opportunity for the bullet branch to rewrite the title/body separator before inline rendering.

### Fix

Add one new module-level regex and one new helper near the existing `_MD_*_RE` constants in `agent/rich_output.py`:

```python
# Anchored at start; non-greedy title; explicit single em-dash separator.
# Body group captures everything after; em-dashes inside body are not touched.
_MD_BULLET_BOLD_TITLE_DASH_RE = re.compile(
    r"^\*\*(?P<title>.+?)\*\*\s+—\s+(?P<body>.+)$"
)

def _normalise_bullet_title_separator(content: str) -> str:
    """Rewrite '**Title** — body' → '**Title**: body'. Leaves '**Title**: body'
    and bare bullets untouched. Body em-dashes are preserved (only the
    title/body separator is rewritten)."""
    m = _MD_BULLET_BOLD_TITLE_DASH_RE.match(content)
    if m is None:
        return content
    return f"**{m.group('title')}**: {m.group('body')}"
```

Wire into the `_MD_UL_RE` branch in `agent/rich_output.py` immediately after the `level` calculation, *before* the task-list check. Apply the same call in both the task-list and plain-bullet branches:

```python
indent, _marker, content = m.group(1), m.group(2), m.group(3)
content = _normalise_bullet_title_separator(content)   # ← new line
level = len(indent) // 2
...
```

The regex uses `.+?` (non-greedy) so titles containing `*` or nested emphasis still match — the closing `**` boundary is the first `**` that is followed by a space and an em-dash. Plain bullets and colon-form bullets (`**Foo**: bar`) are passthrough; the ` — ` form is the only one rewritten.

### Behavior table

| Input markdown | Rendered output (after `apply_inline_markdown`) |
|----------------|-------------------------------------------------|
| `- **Foo**: bar` | `• <bold>Foo</bold>: bar` (unchanged passthrough) |
| `- **Foo** — bar` | `• <bold>Foo</bold>: bar` (separator rewritten) |
| `- **Foo** — bar — baz` | `• <bold>Foo</bold>: bar — baz` (intra-body em-dash preserved) |
| `- plain bullet` | `• plain bullet` (no match, passthrough) |
| `- **Foo**: bar — baz` | `• <bold>Foo</bold>: bar — baz` (passthrough; colon already used) |
| `- **Foo — bar** — baz` | `• <bold>Foo — bar</bold>: baz` (em-dash *inside* a bold title is consumed by the title group via non-greedy backtracking; the title em-dash is preserved inside the bold span, only the post-`**` separator is rewritten — documented behaviour of the new normalisation, pinned by `test_em_dash_inside_title_collapses_into_bold`) |

### Tests (4) — `class TestBulletSeparator`

- `test_dash_title_rewritten_to_colon` — input `- **Foo** — bar`. Render via `agent.rich_output.apply_block_line` (signature `apply_block_line(line: str, reset_suffix: str = "") -> str` at `agent/rich_output.py:1364`; also referenced in the module docstring at line 15). Strip ANSI from the result. Assert the rendered string contains `Foo: bar` and does NOT contain `Foo — bar`.
- `test_colon_title_unchanged` — input `- **Foo**: bar`. Assert rendered string contains `Foo: bar` (passthrough; same output as MDTYPE-1's transformed form).
- `test_em_dash_inside_body_preserved` — input `- **Foo** — bar — baz`. Assert rendered string contains both `Foo: bar` (separator rewritten) and `bar — baz` (body em-dash survives).
- `test_em_dash_inside_title_collapses_into_bold` — input `- **Foo — bar** — baz`. Assert rendered string contains `Foo — bar` (title em-dash preserved inside bold span) and `: baz` (post-bold separator rewritten). Pinned regression test for the documented edge case.

The test module does not depend on a precedent test file. Bullet glyphs are deterministic without active-skin pinning: `_md_val("bullets")` (`agent/rich_output.py:960`) reads `_MD_VAL_CACHE`, which is populated from `_MARKDOWN_DEFAULTS["bullets"] = ["•", "◦", "▸", "·"]` at `hermes_cli/skin_engine.py:509`. That default ships with every skin and is the value tests assert against. The `or ["•", "◦", "▸", "·"]` at `agent/rich_output.py:1426` is a defensive duplicate and is not what the tests rely on; the skin defaults are the single source of truth.

---

## MDTYPE-2 — Sub-bullet indent widening

### Problem

`agent/rich_output.py:1424-1425` computes nested-bullet level from raw indent: `level = len(indent) // 2`. The original `indent` (2-space-per-level source) is then re-used at line 1437 (task-list branch) and line 1439 (plain-bullet branch) as the literal output prefix. Result: the rendered nested glyph `◦` sits one cell from the parent `•` at narrow widths (S2 row 7).

### Fix

In `agent/rich_output.py`, replace both bullet-branch return statements to emit a synthesised 4-space-per-level indent independent of the source:

```python
# Replace agent/rich_output.py:1437 (task-list branch return)
return f"{'    ' * level}{bullet} {checkbox_sym} {rest_rendered}"

# Replace agent/rich_output.py:1438 (plain-bullet branch return)
return f"{'    ' * level}{bullet} {apply_inline_markdown(content, reset_suffix=reset_suffix)}"
```

`level` is computed from `len(indent) // 2` and is unchanged by this spec. Source-indent normalisation (tabs, 4-space-per-level, mixed indentation) is a pre-existing classification issue in `_MD_UL_RE` and is **explicitly out of scope** for this spec — agents producing markdown to this renderer use 2-space-per-level; non-conforming input keeps its existing (already-buggy) behaviour and is tracked separately. Ordered lists (`_MD_OL_RE` branch, return at `agent/rich_output.py:1445`) have the same indent-pass-through bug and are **also out of scope** here. Untracked — file a follow-up spec if narrow-width OL collisions surface in screenshot review; the fix would mirror the substitution exactly.

`agent/rich_output.py` outputs ANSI strings, not Textual widgets — there is no CSS `padding-left` to align.

### Tests (3) — `class TestNestedIndent`

All three tests assert against the skin-defaults bullet list (`["•", "◦", "▸", "·"]` from `_MARKDOWN_DEFAULTS["bullets"]` at `hermes_cli/skin_engine.py:509`); no active-skin pinning is required (see MDTYPE-1's *Tests* section).

- `test_plain_nested_bullets_use_four_space_indent` — render `- parent\n  - child\n    - grandchild`. Strip ANSI. Assert: parent line starts with `• ` at column 0; child line starts with `    ◦ ` (exactly 4 spaces); grandchild line starts with `        ▸ ` (exactly 8 spaces).
- `test_nested_task_list_uses_four_space_indent` — render `- [ ] task\n  - [x] subtask`. Assert: task line column 0 `• ○ task`; subtask line starts with `    ◦ ✓ subtask` (exactly 4 spaces).
- `test_top_level_bullet_unindented` — render `- top` only. Assert rendered line starts at column 0 with `• top` (no leading spaces; level-0 has zero-width prefix).

---

## MDTYPE-3 — Composer placeholder contrast

### Problem

`hermes_cli/tui/hermes.tcss:79` defines `$cursor-placeholder: #555555` and binds it at line 458 (`HermesInput > .text-area--placeholder { color: $cursor-placeholder; }`). The composer's actual background is `$app-bg`, defined at `hermes_cli/tui/hermes.tcss:76` as `#1E1E1E` (`HermesInput { background: $app-bg; }` at line 423).

The bundled default skin (`hermes_cli/skins/hermes/DESIGN.md`) overrides both keys via `component_vars`: `app-bg: '#1E1E1E'` at line 166 and `cursor-placeholder: '#555555'` at line 170. At runtime the DESIGN.md values win over the TCSS literal fallbacks, so the *active* placeholder colour is `#555555` regardless of the TCSS default.

WCAG 2.1 §1.4.3 contrast of `#555555` foreground on `#1E1E1E` background ≈ **2.3:1**, well below the AA threshold of 4.5:1 for normal text.

### Fix

Bump the placeholder hex in **both** the TCSS literal fallback and the bundled default skin so that the active colour changes regardless of which path the renderer picks:

1. `hermes_cli/tui/hermes.tcss:79` — `$cursor-placeholder: #555555;` → `$cursor-placeholder: #8a8a8a;`
2. `hermes_cli/skins/hermes/DESIGN.md:170` — `cursor-placeholder: '#555555'` → `cursor-placeholder: '#8a8a8a'`

Both edits are required as defense in depth: at runtime DESIGN.md `component_vars` are injected via `HermesApp.get_css_variables()` and override the TCSS literal, so TCSS-only would be silently overridden. Keeping the two values consistent ensures any future test or skin-reload path that bypasses `_bundled_default_payload()` still reads the same colour. Other bundled skins ship `#555555` at `hermes_cli/skins/poseidon/DESIGN.md:185` and `hermes_cli/skins/slate/DESIGN.md:153`; updating them is **out of scope** — only the default `hermes` skin is in the AA-gate for this spec. (`solarized-dark` and `matrix` use different palettes and are independent.)

Contrast of `#8a8a8a` on `#1E1E1E` ≈ **4.83:1** — clears AA. No Python changes required.

The contrast claim is bound to the default skin's `app-bg` value at spec time. The test reads the bundled default payload directly; non-default skins are out of scope here, but a future per-skin parameterisation can reuse the same `_wcag_ratio` helper.

### Test helper

`hermes_cli/skin_engine.py` does not currently expose a WCAG contrast helper (verified at spec time: searched `skin_engine.py` for `contrast` / `luminance` / `wcag` — no matches). This spec creates a new test-local helper rather than adding a production helper:

```python
# tests/tui/test_markdown_typography.py — module-level helper
def _wcag_ratio(fg_hex: str, bg_hex: str) -> float:
    """WCAG 2.1 §1.4.3 contrast ratio. Inputs are 6-char hex strings (no '#')."""
    def lum(hex6: str) -> float:
        rgb = [int(hex6[i:i+2], 16) / 255.0 for i in (0, 2, 4)]
        rgb_lin = [
            (c / 12.92) if c <= 0.03928 else (((c + 0.055) / 1.055) ** 2.4)
            for c in rgb
        ]
        return 0.2126 * rgb_lin[0] + 0.7152 * rgb_lin[1] + 0.0722 * rgb_lin[2]
    fg = lum(fg_hex.lstrip("#"))
    bg = lum(bg_hex.lstrip("#"))
    L1, L2 = max(fg, bg), min(fg, bg)
    return (L1 + 0.05) / (L2 + 0.05)
```

Token resolution: read both values directly from the bundled default skin payload's `component_vars` dict:

```python
from hermes_cli.skin_engine import _bundled_default_payload

cv = _bundled_default_payload().component_vars
fg_hex = cv["cursor-placeholder"]   # KeyError if missing — test fails loudly
bg_hex = cv["app-bg"]
```

`_bundled_default_payload()` is defined at `hermes_cli/skin_engine.py:690` and loads `hermes_cli/skins/hermes/DESIGN.md` via `load_design_md_payload`. `SkinPayload.component_vars` is declared as `Dict[str, str]` at `hermes_cli/skin_engine.py:1180`. The default DESIGN.md provides `app-bg` at line 166 and `cursor-placeholder` at line 170; after the MDTYPE-3 fix the latter is `#8a8a8a`.

No skin-activation call is required: `_bundled_default_payload()` returns the payload directly without touching global active-skin state. The contrast test does not depend on `get_active_skin()`.

### Tests (1) — `class TestPlaceholderContrast`

- `test_placeholder_contrast_meets_aa` — resolve `$app-bg` → `#1E1E1E` and `$cursor-placeholder` → `#8a8a8a` via the path above. Assert `_wcag_ratio("#8a8a8a", "#1E1E1E") >= 4.5`. Test must fail loudly (named token-missing assertion) if either token is absent — no silent passes.

---

## Implementation order

All three items revert independently and may land in any order. Recommended:

1. **MDTYPE-3** — single-line TCSS edit + new test (and test-local contrast helper). Smallest change, smallest risk.
2. **MDTYPE-1** — adds module-level regex + helper + one new line in `agent/rich_output.py`. Four new tests.
3. **MDTYPE-2** — replaces two return statements in `agent/rich_output.py`. One new test. Best landed alongside MDTYPE-1 (same file, same review surface).

---

## Documentation / mapping updates

This spec adds `tests/tui/test_markdown_typography.py`. As part of implementation, append one row to the targeted-test-mapping table in `/home/xush/.hermes/hermes-agent/.claude/CLAUDE.md` (Testing section):

```
- Changed `agent/rich_output.py` → `test_markdown_typography.py` (typography & bullet rendering)
```

The mapping update lands in the same commit as the implementation so future agents touching `agent/rich_output.py` know which test file to run.

---

## Test file layout

```python
# tests/tui/test_markdown_typography.py

def _wcag_ratio(fg_hex: str, bg_hex: str) -> float: ...   # module-level helper

class TestBulletSeparator:                # 4 tests (MDTYPE-1)
    def test_dash_title_rewritten_to_colon(self): ...
    def test_colon_title_unchanged(self): ...
    def test_em_dash_inside_body_preserved(self): ...
    def test_em_dash_inside_title_collapses_into_bold(self): ...

class TestNestedIndent:                   # 3 tests (MDTYPE-2)
    def test_plain_nested_bullets_use_four_space_indent(self): ...
    def test_nested_task_list_uses_four_space_indent(self): ...
    def test_top_level_bullet_unindented(self): ...

class TestPlaceholderContrast:            # 1 test  (MDTYPE-3)
    def test_placeholder_contrast_meets_aa(self): ...
```

Total: 8 tests, one file.
