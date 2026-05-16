# Design System Registry — Glyph + Grammar Unification (SPEC-DSR)

**Status:** IMPLEMENTED
**Date:** 2026-05-14
**Branch base:** `feat/textual-migration`
**Addresses:** DS-1, DS-2, DS-3, DS-10, TB-1, TB-2
**Test file:** `tests/tui/test_design_registry.py`
**Estimated tests:** ~24
**Concept doc:** `docs/concept.md` v3.6 — bug-fix class (adds glyph table to §grammar appendix; does not change axes).

---

## Summary

The TUI has two parallel glyph registries (`constants.py` and `body_renderers/_grammar.py`) plus 86+ literal call-sites that bypass both. Same semantic concept renders with different codepoints across surfaces (error = `✕` in `_grammar.py`, `✗` in `tool_result_parse.py`; `▸` overloaded as expand-toggle / gutter / chevron / summary-toggle / path-bullet). One constant lies about its glyph (`ICON_IMAGE = "📎"`). Skin or accessibility swaps cannot reach literal sites. Streaming kind-hint chip covers 3 of 8 classifier kinds.

This spec consolidates the registry, retires aliases, and enforces import-not-literal at AST level.

---

## Implementation order

DSR-7 and DSR-1 must land first (they define the registry). DSR-2 depends on DSR-1 (`GLYPH_ERR` defined there). DSR-3 depends on DSR-1 (`GLYPH_CHEVRON`, `GLYPH_BULLET` defined there). DSR-4 depends on DSR-1 (`KIND_ICONS` defined there). DSR-5 depends on DSR-4 (`KIND_ICONS` keyed by `ResultKind`). DSR-6 (the gate) must land last, after all literal-sweep fixes are complete.

Required order: DSR-7 → DSR-1 → DSR-2 → DSR-3 → DSR-4 → DSR-5 → DSR-6.

---

## DSR-1 — Single glyph/icon registry in `constants.py`

### Problem

`constants.py:25-49` defines `ICON_*`. `body_renderers/_grammar.py:20-35` defines `GLYPH_*` as fresh definitions. Both claim authority. Several names duplicate concepts (warning, error) — sometimes with the same codepoint, sometimes not (DSR-2). Glyphs introduced as new constants here (`GLYPH_RUNNING`, `GLYPH_STALL_*`) do not yet exist anywhere; they must be defined from scratch.

### Fix

`constants.py` becomes the single source. `body_renderers/_grammar.py` re-exports from `constants.py` with thin aliases for back-compat; no fresh definitions remain in `_grammar.py`. The following blocks are added to `constants.py`:

- **Status glyphs:** `GLYPH_OK = "✓"`, `GLYPH_ERR = "✗"`, `GLYPH_WARN = "⚠"`, `GLYPH_INFO = "ℹ"`, `GLYPH_PEND = "○"`, `GLYPH_RUNNING = "●"` (new — not previously in either module)
- **Stall glyphs (new):** `GLYPH_STALL_SOFT = GLYPH_WARN`, `GLYPH_STALL_LIKELY = GLYPH_WARN`, `GLYPH_STALL_DEAD = GLYPH_ERR` (aliases within `constants.py`; `streaming_microcopy.py` may import these instead of constructing the tier map inline)
- **Affordance:** `GLYPH_EXPAND = "▸"`, `GLYPH_COLLAPSE = "▾"`, `GLYPH_CHEVRON = "❯"`, `GLYPH_BULLET = "·"`
- **Kind icons (renderers):** `KIND_ICONS = MappingProxyType({…})` keyed by `ResultKind` — see DSR-4 for values
- **Attachment:** `ICON_ATTACHMENT = "📎"`, `ICON_IMAGE = "🖼"`, `ICON_FILE = "📄"`, `ICON_URL = "🔗"` — see DSR-7

`body_renderers/_grammar.py` change: delete the `GLYPH_ERROR`, `GLYPH_WARNING`, and `GLYPH_HEADER` definitions; replace with:

```python
from hermes_cli.tui.constants import GLYPH_ERR as GLYPH_ERROR   # back-compat alias
from hermes_cli.tui.constants import GLYPH_WARN as GLYPH_WARNING # back-compat alias
from hermes_cli.tui.constants import GLYPH_EXPAND as GLYPH_HEADER # back-compat alias
```

`body_renderers/__init__.py` re-exports `GLYPH_ERROR`, `GLYPH_META_SEP`, `GLYPH_WARNING` in `__all__` (lines 45–47, 306–308). The re-export aliases in `_grammar.py` mean `__init__.py` needs no change — the same names remain importable.

`_ASCII_GLYPHS` in `_grammar.py` (line 45–59): the `"✕": "x"` entry must be updated to `"✗": "x"` after DSR-2 lands (the canonical error glyph changes from `✕` to `✗`).

### Tests

- `test_no_duplicate_codepoints_across_registry` — asserts no two named constants in `constants.py` share the same codepoint (except intentional aliases such as `GLYPH_STALL_SOFT`)
- `test_kind_icons_cover_all_resultkind` — asserts `KIND_ICONS.keys() == set(ResultKind)` (all 8 enum values covered)
- `test_grammar_module_only_reexports` — AST-checks `_grammar.py`; no string literals assigned to names in `GLYPH_*` pattern; only imports and re-exports remain

---

## DSR-2 — Retire `✕` (U+2715); canonical error glyph is `✗` (U+2717)

### Problem

`_grammar.py:35` sets `GLYPH_ERROR = "✕"` (U+2715). The following call-sites all use `"✗"` (U+2717) as literals, producing a different codepoint in the same scrollback for the same semantic:

- `tool_result_parse.py` lines: 311, 435, 450, 520, 652, 754, 824, 839, 857, 919, 960, 977, 996, 1106 (14 sites)
- `browser_navigate.py` lines 141, 163 (`icon = "✓" if success else "✗"`)
- `browser_console.py` line 121
- `browser_snapshot.py` line 152
- `tools_overlay.py` lines 784, 786
- `status_bar.py` lines 1310, 1314, 1319 (note: some of these use `"✕"` not `"✗"`)

Additionally `tool_group.py:343` uses a literal `"✕"` (U+2715) — the wrong codepoint — alongside `"⚠"`.

`streaming_microcopy.py` already uses `GLYPH_ERROR` from `_grammar.py` (lines 14, 95) — it imports the constant, so it picks up the rename automatically.

### Fix

In `constants.py` (DSR-1): `GLYPH_ERR = "✗"` (U+2717).

In `body_renderers/_grammar.py`: `GLYPH_ERROR` becomes a re-export alias for `GLYPH_ERR` (see DSR-1). Also update `_ASCII_GLYPHS` dict: replace `"✕": "x"` with `"✗": "x"` so the accessibility fallback still works.

Replace all literal `"✗"` and `"✕"` at the sites above with `GLYPH_ERR` (import from `constants`) or `GLYPH_ERROR` (import from `_grammar` for sites already in body-renderer files). Specifically:

- `tool_result_parse.py` — all 14 sites: `from hermes_cli.tui.constants import GLYPH_ERR` at top, replace literals.
- `tool_group.py:343` — replace `"✕"` with `GLYPH_ERR`.
- `browser_navigate.py`, `browser_console.py`, `browser_snapshot.py` — use `GLYPH_ERR` from constants (these files are in `body_renderers/`; may import via `_grammar` alias if preferred).
- `tools_overlay.py` — use `GLYPH_ERR`.
- `status_bar.py` — use `GLYPH_ERR` (or `ICON_ATTACHMENT` for the `"📎 … ✕"` dismiss button; that `✕` is UI chrome, not a status glyph — see note below).

Note: `status_bar.py:1310, 1314, 1319` use `✕` as a dismiss-button icon in `AttachmentChip`, not as a status indicator. Replacing with `GLYPH_ERR` (which is `✗`) is semantically wrong there. These sites should instead use a new constant `GLYPH_DISMISS = "✕"` defined in `constants.py` (U+2715 — different semantic). Add `GLYPH_DISMISS = "✕"` to the **Affordance** block in DSR-1.

### Tests

- `test_error_glyph_is_u2717` — asserts `GLYPH_ERR == "✗"` and `GLYPH_ERROR == "✗"` (both names, both modules)
- `test_tool_result_parse_no_literal_error_glyphs` — AST-checks `tool_result_parse.py` only; no bare `"✗"` or `"✕"` string literals present (not a full-tree scan — that is DSR-6)
- `test_tool_group_uses_glyph_err` — asserts `tool_group.py` does not contain `"✕"` or `"✗"` literals
- `test_ascii_glyphs_maps_u2717_not_u2715` — asserts `_ASCII_GLYPHS["✗"] == "x"` and `"✕"` is no longer a key

---

## DSR-3 — Retire `▸` overloading; restrict to "click-to-expand" affordance

### Problem

`▸` rendered as multiple semantically distinct affordances. Full enumeration of actual sites:

| Site | Line(s) | Semantic | Target |
|---|---|---|---|
| `constants.py` | 35 | expand toggle (interactive) | Keep as `GLYPH_EXPAND` |
| `body_renderers/_grammar.py` | 20 (`GLYPH_HEADER`), 98–99 (`_TIER_GUTTER_GLYPHS_CACHE` DEFAULT/COMPACT) | gutter marker | `GLYPH_HEADER` → `GLYPH_EXPAND` alias; gutter glyphs → `GLYPH_EXPAND` (interactive gutter — expand semantics intact) |
| `streaming_microcopy.py` | 73, 83, 237 | stall-gutter prefix / thinking prefix | Replace with `GLYPH_CHEVRON` (`❯`) — read-only prefix |
| `browse_types.py` | 30, 40 | turn-start marker | Replace with `GLYPH_CHEVRON` |
| `widgets/message_panel.py` | 122 | turn glyph in panel table | Replace with `GLYPH_CHEVRON` |
| `body_renderers/diff.py` | 322, 333 | summary expand/collapse toggle (interactive) | Keep; already has both `▸` expand and `▾` collapse — replace literals with `GLYPH_EXPAND`/`GLYPH_COLLAPSE` |
| `body_renderers/search.py` | comment on line 4 only | comment, no code literal | No code change needed; update comment text |
| `app.py` | 2090 | active-label prefix in `AssistantNameplate` | Replace with `GLYPH_CHEVRON` (read-only label) |
| `tool_blocks/_streaming.py` | ~424 | fallback tool icon | Replace with `GLYPH_EXPAND` (this IS the expand icon for a tool block) |
| `services/browse.py` | 201 | collapsed/expanded state indicator | Replace literals with `GLYPH_EXPAND`/`GLYPH_COLLAPSE` |
| `services/context_menu.py` | 160, 276 | menu item label | Replace `"▸/▾  Expand/Collapse"` literal with f-string using `GLYPH_EXPAND`/`GLYPH_COLLAPSE` |
| `tool_blocks/_shared.py` | 569, 578, 596 | `[more ▸]` / `[less ◂]` button labels | Replace `▸` with `GLYPH_EXPAND`; `◂` is a separate glyph not in registry — add `GLYPH_COLLAPSE_LEFT = "◂"` to `constants.py` affordance block, or use `GLYPH_COLLAPSE` for simplicity |

**Decision for `_grammar.py` gutter glyphs:** `_TIER_GUTTER_GLYPHS_CACHE` at `DEFAULT: "▸ │"` and `COMPACT: "▸"` — these are interactive-feel gutter markers that DO indicate expand affordance (clicking the gutter expands the block). Replace the string literals `"▸ │"` and `"▸"` with f-strings using `GLYPH_EXPAND`.

### Fix

- `GLYPH_EXPAND = "▸"`, `GLYPH_COLLAPSE = "▾"` — interactive only (defined in DSR-1)
- `GLYPH_CHEVRON = "❯"` — read-only prefix (already exists in `constants.py` as `CHEVRON`; rename `CHEVRON → GLYPH_CHEVRON` for naming consistency; add `CHEVRON = GLYPH_CHEVRON` alias for back-compat since `CHEVRON` is used in `app.py:157` as `from hermes_cli.tui.constants import ICON_COPY` — check actual imports below)
- `GLYPH_BULLET = "·"` — non-directional separator prefix

**CHEVRON rename audit:** Current `constants.py:26` defines `CHEVRON = "❯"`. Grep confirms no module outside `constants.py` imports `CHEVRON` by name (only `ICON_COPY` is imported from `constants` in `app.py`). Safe to rename internally to `GLYPH_CHEVRON` and leave `CHEVRON = GLYPH_CHEVRON` alias.

Append glyph-to-affordance table to `docs/concept.md` §grammar (bug-fix-class — appendix, not axis change).

### Tests

- `test_message_panel_uses_chevron_not_expand` — asserts `message_panel.py` does not contain literal `"▸"` in string context
- `test_diff_summary_toggle_uses_expand_glyph` — asserts `diff.py` imports `GLYPH_EXPAND`/`GLYPH_COLLAPSE` and uses them in the hunk-header summary
- `test_browse_types_uses_chevron` — asserts `browse_types.py` does not contain literal `"▸"`
- `test_streaming_microcopy_uses_chevron` — asserts `streaming_microcopy.py` does not contain literal `"▸"`

---

## DSR-4 — Body-renderer `kind_icon` family unified

### Problem

`body_renderers/{fallback,browser_console,browser_snapshot,browser_navigate,log,code,json,table,shell,diff,empty,search}.py` define `kind_icon` as class variables with inconsistent types: opaque shapes (`⬜` in `fallback.py:88`, `⬛` in `browser_console.py:37`), ASCII (`<>` in `code.py:49`, `{}` in `json.py:89`, `$` in `shell.py:20`), emoji (`📸` in `browser_snapshot.py:110`, `🌐` in `browser_navigate.py:48`, `📋` in `log.py:47`, `🔍` in `search.py:446`), and geometric (`±` in `diff.py:355`, `⊞` in `table.py:84`, `○` in `empty.py:29`). `⬜` vs `⬛` indistinguishable in monochrome.

### Fix

`KIND_ICONS` is keyed by `ResultKind` (the 8 enum values: `TEXT, CODE, DIFF, SEARCH, LOG, JSON, TABLE, EMPTY`). Renderer classes without a `ResultKind` (browser variants, shell, fallback) are **not** in `ResultKind` — they use `kind_icon` as a display-only class attribute that is not covered by `KIND_ICONS`. For those, update the class attribute literal directly to the chosen mono-BMP glyph without registering in `KIND_ICONS`.

`KIND_ICONS` covers the `ResultKind` enum:

| `ResultKind` | Icon | Replaces current |
|---|---|---|
| `TEXT` | `▢` | `⬜` (FallbackRenderer) |
| `CODE` | `▷` | `<>` |
| `DIFF` | `±` | `±` (no change) |
| `SEARCH` | `⌕` | `🔍` |
| `LOG` | `≡` | `📋` |
| `JSON` | `{}` | `{}` (no change) |
| `TABLE` | `▤` | `⊞` |
| `EMPTY` | `○` | `○` (no change) |

Non-`ResultKind` renderer class attributes (update literal in-place, not in `KIND_ICONS`):

| Renderer | Current | New |
|---|---|---|
| `BrowserNavigateRenderer` | `🌐` | `→` |
| `BrowserConsoleRenderer` | `⬛` | `▣` |
| `BrowserSnapshotRenderer` | `📸` | `≣` |
| `ShellRenderer` | `$` | `$` (no change — ASCII is fine here) |

Each renderer in the `ResultKind` family reads `KIND_ICONS[self.kind]` not a literal class attribute. Renderer files that are NOT in `ResultKind` keep their class attribute; they just use the new literal value.

### Tests

- `test_kind_icons_covers_all_resultkind_values` — already in DSR-1 but verifies values match this table
- `test_kind_icons_no_emoji_in_default_family` — asserts no value in `KIND_ICONS` is in the emoji Unicode range
- `test_browser_console_and_fallback_distinguishable` — asserts `BrowserConsoleRenderer.kind_icon != FallbackRenderer.kind_icon`
- `test_code_and_json_distinguishable` — asserts `KIND_ICONS[ResultKind.CODE] != KIND_ICONS[ResultKind.JSON]`
- `test_table_and_search_icons_defined` — asserts `KIND_ICONS[ResultKind.TABLE]` and `KIND_ICONS[ResultKind.SEARCH]` are non-empty strings

---

## DSR-5 — Streaming kind-hint chip covers all classifier kinds

### Problem

`tool_blocks/_header.py` lines 203–221 define `_KIND_HINT_ICON` and `_KIND_HINT_LABEL` as class-level dicts, lazily populated in `_build_kind_hint_maps()`. Current population (lines 212–221):

```python
cls._KIND_HINT_ICON = {
    ResultKind.DIFF: "±",
    ResultKind.JSON: "{",
    ResultKind.CODE: "#",
}
```

Only 3 of 8 `ResultKind` values are covered. `JSON` icon is `"{"` (single brace) not `"{}"`. `CODE` icon is `"#"` not `"▷"`. Neither matches the DSR-4 canonical icons in `KIND_ICONS`.

### Fix

Replace `_build_kind_hint_maps()` body to populate from `KIND_ICONS` (defined in DSR-4):

```python
from hermes_cli.tui.constants import KIND_ICONS
from hermes_cli.tui.tool_payload import ResultKind
cls._KIND_HINT_ICON = dict(KIND_ICONS)   # all ResultKind values
cls._KIND_HINT_LABEL = {
    ResultKind.TEXT:   "text",
    ResultKind.CODE:   "code",
    ResultKind.DIFF:   "diff",
    ResultKind.SEARCH: "search",
    ResultKind.LOG:    "log",
    ResultKind.JSON:   "json",
    ResultKind.TABLE:  "table",
    ResultKind.EMPTY:  "empty",
}
```

No local literal icons in this method; always delegates to `KIND_ICONS`.

### Tests

- `test_streaming_hint_chip_table_log_search` — asserts `_KIND_HINT_ICON` contains `ResultKind.TABLE`, `ResultKind.LOG`, `ResultKind.SEARCH` after `_build_kind_hint_maps()` call
- `test_kind_hint_uses_registry_icons` — asserts `_KIND_HINT_ICON[ResultKind.DIFF] == KIND_ICONS[ResultKind.DIFF]` (same value as registry, not an independent literal)
- `test_kind_hint_covers_all_resultkind` — asserts `set(_KIND_HINT_ICON.keys()) == set(ResultKind)`

---

## DSR-6 — AST gate `il-glyph-1`: no glyph literals outside the registry

### Problem

86+ call-sites use string literals for registry-managed glyphs. Gate must land after DSR-1 through DSR-5 complete the literal sweep.

### Fix

New invariant in `tests/tui/test_invariants.py`:

```python
class TestIlGlyph1NoLiteralGlyphs:
    """Glyph literals must come from constants.py registry, not be inlined."""
    FORBIDDEN_CODEPOINTS = {"✓", "✗", "✕", "✘", "⚠", "ℹ", "▸", "▾", "❯",
                            "○", "●", "◌", "◆", "▶", "→", "≡", "▤", "±"}
    ALLOWED_MODULES = {"hermes_cli/tui/constants.py",
                        "hermes_cli/tui/body_renderers/_grammar.py"}  # re-exports only
```

Gate scans every `.py` under `hermes_cli/tui/` for forbidden codepoints in string literals; allowlist for test files and the two registry modules. Each remaining violation gets an `# il-glyph-exempt: <reason>` comment on the same line to opt out. Target: ≤5 exempt annotations after the sweep.

Note: the gate checks string literal AST nodes only, not comments or docstrings.

### Tests

- `test_il_glyph_1_no_literal_glyphs` — runs against full TUI tree; passes only after the DSR-2/3 literal sweep is complete
- `test_il_glyph_1_allows_exempt_marker` — asserts a file with `"▸"  # il-glyph-exempt: …` does not trigger the gate
- `test_il_glyph_1_blocks_new_literal_addition` — synthetic temp file with a new `"▸"` literal fails the gate

---

## DSR-7 — `ICON_IMAGE` rename + footer routing

### Problem

`constants.py:42` `ICON_IMAGE = "📎"` (paperclip — actually attachment semantics). `ICON_FILE = "📄"` exists but `ICON_URL` does not. `tool_panel/_footer.py` function `_artifact_icon()` (lines 131–140) constructs an inline dict with `"image": "🖼"` in its emoji-mode branch — bypassing `constants.py` entirely. New callers reading `ICON_IMAGE` get a paperclip when they expect a picture frame.

Note: `_artifact_icon()` is mode-conditional — it also has a nerdfont branch and an ASCII branch. The fix applies to the emoji-mode branch only; the nerdfont and ASCII branches are out of scope.

### Fix

In `constants.py`:
- Rename `ICON_IMAGE = "📎"` → `ICON_ATTACHMENT = "📎"`.
- Add `ICON_IMAGE = "🖼"`.
- Add `ICON_URL = "🔗"` (not currently in `constants.py`).
- `ICON_FILE = "📄"` already exists — no change.

In `tool_panel/_footer.py`, `_artifact_icon()` emoji-mode branch (currently `{"file": "📎", "url": "🔗", "image": "🖼"}`):

```python
from hermes_cli.tui.constants import ICON_ATTACHMENT, ICON_URL, ICON_IMAGE
_icons = {"file": ICON_ATTACHMENT, "url": ICON_URL, "image": ICON_IMAGE}
```

**Caller audit for `ICON_IMAGE` rename:** grep confirms no module outside `constants.py` currently imports `ICON_IMAGE` or `ICON_FILE` by name. The rename from `ICON_IMAGE = "📎"` to `ICON_ATTACHMENT = "📎"` therefore has zero external callers to update — the only effect is the new semantic name.

`widgets/message_panel.py:832` uses literal `"📎"` as an attachment count chip — this should be updated to `ICON_ATTACHMENT` as part of this fix.

`widgets/status_bar.py:1314` uses `f"📎 {self._display_name}  ✕"` — the `📎` here is attachment icon; update to `ICON_ATTACHMENT`. (The `✕` here is `GLYPH_DISMISS` — see DSR-2.)

### Tests

- `test_icon_attachment_is_paperclip` — asserts `ICON_ATTACHMENT == "📎"` and `constants.ICON_ATTACHMENT != constants.ICON_IMAGE`
- `test_icon_image_is_frame` — asserts `ICON_IMAGE == "🖼"`
- `test_footer_uses_registry_icons` — asserts `_artifact_icon("image") == ICON_IMAGE` and `_artifact_icon("url") == ICON_URL` (calls the function in emoji mode)
- `test_message_panel_no_literal_attachment_glyph` — asserts `message_panel.py` does not contain bare `"📎"` string literal

---

## Out of scope

- Color tokens (covered by SPEC-TOK).
- Microcopy voice (covered by SPEC-VOC).
- Concept-doc axis revisions (concept.md v3.6 freeze in force).
- Nerdfont and ASCII icon branches in `_artifact_icon()` — mode-specific, not unified here.

## Rollout

Single PR; the `il-glyph-1` gate may need an exemption sweep — count exemptions and target ≤5. If literal-removal touches >12 files, split into DSR-A (registry + gate disabled-by-default) and DSR-B (literal sweep + gate enabled).
