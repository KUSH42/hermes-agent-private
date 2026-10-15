# Tool Call System — Color Role Reassignment Spec

**Status:** DRAFT
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** Audit issue #9 (tool-call-system UX audit, 2026-04-25)
**Test file:** `tests/tui/test_color_role_reassignment.py`
**Estimated tests:** 16

---

## Summary

In the current palette, **orange** is used as the filename color in tool body renderers (e.g. the orange `__init__.py` row visible in screenshots 05-28-31 and 05-28-41). Orange is also the only orange in the response pane, so it draws the eye to the wrong thing — the user's gaze locks on "filename" before "tool ran successfully" or "tool errored." Meanwhile, warning states (slow tools, retries, partial failures) have no dedicated color and currently overload yellow with success-adjacent semantics. This spec swaps orange → cyan for file/link affordances and reserves orange exclusively for warning-tier states.

This is a palette role swap, not a hex change. Skin authors keep authoring `$accent`, `$warning`, etc.; the change is which role each renderer asks for.

---

## COLOR-1 — Define semantic palette roles in `_grammar.py`

### Problem

`hermes_cli/tui/body_renderers/_grammar.py` (`SkinColors` class, lines ~40–100) exposes raw token names like `accent`, `accent_interactive`, `warning`, `error`, but body renderers grab tokens directly without semantic intent — `read.py` uses `accent` for filenames because "accent looks file-y in the current skin." When the skin changes orange → blue, semantics break.

### Fix

Add a semantic-roles layer above the raw tokens. Each role maps to a token; renderers consume **roles**, not tokens.

```python
@dataclass(frozen=True)
class SkinRoles:
    file_link: str        # filename, openable path, URL
    inline_code: str      # `code` spans inside prose
    warning: str          # slow tool, retry, partial failure
    error: str            # failed tool, exit-code chip non-zero
    success: str          # exit-code chip zero, completed
    dim_meta: str         # timestamps, separators, sizes
    accent_active: str    # focused element border, active selection
    chip_neutral: str     # inactive chip background

    @classmethod
    def from_skin(cls, skin: SkinColors) -> "SkinRoles":
        return cls(
            file_link    = skin.link,           # NEW: was skin.accent
            inline_code  = skin.accent,
            warning      = skin.warning,        # was overloaded with accent
            error        = skin.error,
            success      = skin.success,
            dim_meta     = skin.dim,
            accent_active= skin.accent_interactive,
            chip_neutral = skin.surface_2,
        )
```

`SkinColors` gains a new token `link` (cyan-family by default in shipped skins). All four built-in skins must define it; validate at load.

### Behavior table

| Role | Default skin token | Used by |
|------|--------------------|---------|
| `file_link` | `link` (cyan) | filenames in body, URLs, `set_primary` paths in header |
| `warning` | `warning` (orange/yellow) | slow tools, retry chip, "deprecated tool" badge |
| `error` | `error` (red) | failed tool, error exit chip |
| `success` | `success` (green) | success exit chip, ✓ glyph |
| `dim_meta` | `dim` (gray) | separators, timestamps, sizes |

### Tests (4)

- `test_skin_roles_resolve_from_default_skin`
- `test_all_four_shipped_skins_define_link_token` — catppuccin, dracula, gruvbox, solarized (or whichever 4 ship)
- `test_skin_validation_fails_when_link_missing`
- `test_roles_are_frozen` — dataclass(frozen=True) regression

---

## COLOR-2 — Migrate filename rendering to `file_link` role

### Problem

Filenames render as `accent` (orange in default skin) across:
- `body_renderers/read.py` — file path body row
- `body_renderers/search.py` — match path in result rows
- `tool_blocks/_header.py` — `set_primary(path)` styling
- `widgets/inline_media.py` — captions for file-attached media

All four read `colors.accent` directly.

### Fix

Replace `colors.accent` with `roles.file_link` in each of the four call sites. The migration is mechanical:

```diff
- self.styles.color = colors.accent
+ self.styles.color = roles.file_link
```

Where `roles` is `SkinRoles.from_skin(colors)` cached on the renderer instance.

URL strings inside body content (currently rendered via Rich `[link]` markup with default theme color) should also adopt `file_link`. Add a helper `style_link(text: str, roles: SkinRoles) -> Text` in `_grammar.py`.

### Behavior table

| Element | Before | After |
|---------|--------|-------|
| Filename row in `read` body | orange | cyan |
| Hoisted filename in header label (after CHROME-2) | orange | cyan |
| URL inside `web_fetch` result | white | cyan |
| Search result paths | orange | cyan |
| Media caption path | orange | cyan |

### Tests (5)

- `test_read_filename_uses_file_link_role`
- `test_search_result_path_uses_file_link_role`
- `test_header_primary_path_uses_file_link_role`
- `test_url_in_web_body_uses_file_link_role`
- `test_no_renderer_reads_colors_accent_for_paths` — grep-style sanity, fails if a regression reintroduces `colors.accent` for filenames

---

## COLOR-3 — Reserve `warning` role for warning-tier states

### Problem

Today nothing renders in true orange/warning at the body level. Warning is conceptually overloaded with `accent` (because filenames stole orange). After COLOR-2 frees orange, several states should claim it:

1. **Slow tool** — tool exceeds `slow_threshold_s` (default 30s). Currently shown only in PlanPanel _NowSection.
2. **Retry chip** — when `[r] retry` is offered, the chip should hint "this needed retry" tone.
3. **Tool exit code non-zero but non-fatal** — e.g. `grep` returned 1 (no matches) which is not an error. Currently shown as red `✗`; should be amber `!` instead.
4. **Truncated body** — when OmissionBar warning fires (≥80% of cap), the bar tone should be warning, not error.

### Fix

Each surface above adopts `roles.warning`:

| Surface | Glyph | Color | Source file |
|---------|-------|-------|-------------|
| Slow tool header chip | `⧗` (hourglass) | warning | `_header.py` chip composer + `tool_panel/_completion.py` slow detector |
| Retry chip background | `[r] retry` | warning text on chip_neutral bg | `_footer.py:_rebuild_action_buttons` |
| Non-fatal non-zero exit | `!` | warning | `_header.py` exit_code segment; new branch for `exit_code in {1}` and `category in {SEARCH, GREP}` |
| OmissionBar at ≥80% | `⚠ truncated soon` | warning | `tool_blocks/_streaming.py` OmissionBar |

`_header.py` gains a `_classify_exit(exit_code: int, category: ToolCategory) -> Literal["success", "warning", "error"]` helper so the rule isn't scattered.

### Behavior table

| State | Before | After |
|-------|--------|-------|
| `grep` exits 1 (no matches) | red `✗` | amber `!` |
| `bash` exits 1 | red `✗` | red `✗` (genuine error) |
| Tool runs >30s | (no chip) | amber `⧗ slow` chip |
| OmissionBar at 75% | dim text | dim text |
| OmissionBar at 85% | (no warn) | amber `⚠ truncated soon` |
| `[r] retry` chip | white on neutral | warning text on neutral |

### Tests (5)

- `test_grep_no_match_classified_as_warning`
- `test_bash_nonzero_classified_as_error`
- `test_slow_tool_renders_warning_chip`
- `test_omissionbar_at_85pct_warning_tone`
- `test_retry_chip_uses_warning_role`

---

## COLOR-4 — Migration safety: visual regression baseline

### Problem

Swapping color roles is a visual change that no functional test catches. A skin author's existing terminal screenshots will look different after this lands.

### Fix

- Add `tests/tui/snapshots/test_color_role_snapshots.py` using Textual's snapshot harness (already in test deps). One snapshot per (skin × surface):
  - 4 skins × 5 surfaces (filename/header/search-result/url/exit-chip) = 20 snapshots.
- Snapshot tests run in CI but are excluded from the default `pytest tests/tui/` quick run (gated behind `pytest -m snapshot`).
- Update CHANGELOG entry with a one-line note: "Filenames are now cyan, not orange. Orange is reserved for warning states."

### Tests (2)

- `test_snapshot_default_skin_filename` — sentinel; if hex changes, snapshot test fails and a human reviews
- `test_snapshot_marker_excluded_from_default_run` — meta-test ensuring `-m snapshot` opt-in works

(The 20 snapshot files themselves don't count toward the test count — they're fixtures.)

---

## Implementation order

1. **COLOR-1** first — adds `SkinRoles` and `link` token to skins. No behavior change yet (new code path, no consumers).
2. **COLOR-2** — migrate filename consumers to `file_link`. This is when orange leaves filenames.
3. **COLOR-3** — claim orange for warning surfaces. Independent of COLOR-2 but visually coherent only after COLOR-2.
4. **COLOR-4** — snapshot baseline. Run after COLOR-2 + COLOR-3 land so snapshots capture the new normal.

---

## Test file layout

```python
# tests/tui/test_color_role_reassignment.py

class TestColor1Roles: ...           # 4 tests
class TestColor2FileLinkMigration: ... # 5 tests
class TestColor3WarningSurfaces: ...   # 5 tests
class TestColor4Snapshots: ...         # 2 tests (snapshot files separate)
# Total: 16 tests
```

Tests use `SkinColors.from_app(_FakeApp(skin=...))` for role resolution; renderer assertions read the rendered Rich `Style` and assert on color hex.
