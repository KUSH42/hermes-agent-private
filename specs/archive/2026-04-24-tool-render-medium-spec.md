# Tool Rendering — MEDIUM Issues Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** M1 (emoji→ASCII silent degradation), M2 (icon_nf asymmetry), M3 (diff-target first-match strands writes), M4 (ops count suppressed at narrow width), M5 (scattered remediation dicts), M6 (hotkey collisions), M7 (duplicated path truncation), M8 (hardcoded flash red), M9 (ToolsScreen filter state cleared on close)
**Test file:** `tests/tui/test_tool_render_medium.py`
**Estimated tests:** 36

---

## Summary

Nine MEDIUM-severity issues from the 2026-04-24 design audit. None block usability individually; together they are the reason the tool-call surface looks inconsistent and brittle. This spec groups them into three clusters — icon/symbol coherence (M1, M2, M8), grouping-aggregate polish (M3, M4), and code-hygiene cleanups (M5, M6, M7, M9) — and fixes each in place.

---

## M1 — Emoji mode silently degrades to ASCII

### Problem

`hermes_cli/tui/tool_category.py:320-325` — `resolve_icon_final` forces ASCII fallback when `get_tool_icon_mode()` returns `"emoji"` because the header icon cell is 1 column wide and emoji are 2-wide. No warning, no visual cue. User sets emoji mode, sees `$`, `F`, `?`, assumes it is broken.

### Fix

**1. Widen the header icon cell to 2 columns when emoji mode is active.**

`hermes_cli/tui/tool_blocks/_header.py:212-236` — icon render block. Introduce a width probe:

```python
from hermes_cli.tui.agent_display import get_tool_icon_mode

ICON_CELL_W = 2 if get_tool_icon_mode() == "emoji" else 1
```

Pad the rendered icon with a trailing space when in single-cell mode so downstream `append_text` layout is unchanged; emoji renders natively at 2 cells.

**2. Remove the silent degradation in `resolve_icon_final` (`tool_category.py:320-325`):**

```python
# before
def resolve_icon_final(spec: ToolSpec) -> str:
    mode = get_tool_icon_mode()
    if mode == "emoji":
        # header cell is 1-wide; emoji would overflow
        return spec.icon_ascii or _CATEGORY_DEFAULTS[spec.category].ascii_fallback
    ...

# after — trust the caller; caller supplies cell width
def resolve_icon_final(spec: ToolSpec) -> str:
    mode = get_tool_icon_mode()
    if mode == "emoji":
        return _emoji_for(spec) or spec.icon_nf or spec.icon_ascii
    if mode == "ascii":
        return spec.icon_ascii or _CATEGORY_DEFAULTS[spec.category].ascii_fallback
    return spec.icon_nf or spec.icon_ascii  # nerdfont (default)
```

Add `_emoji_for(spec)` mapping (nine entries, one per `ToolCategory`).

### Behavior table

| icon mode | FILE icon | SHELL icon | MCP icon | cell width |
|-----------|-----------|------------|----------|------------|
| nerdfont  | (glyph)   | (glyph)    | 󰡨        | 1          |
| emoji     | 📄        | 🐚         | 🔌        | 2          |
| ascii     | F         | $          | #        | 1          |

### Tests (4)

- `test_emoji_mode_returns_emoji_not_ascii` — `get_tool_icon_mode()=="emoji"` → `resolve_icon_final(file_spec)` returns emoji char, not `"F"`
- `test_icon_cell_widens_in_emoji_mode` — header render buffer allocates 2-col icon cell when emoji mode
- `test_ascii_mode_still_ascii` — `"ascii"` → ASCII char
- `test_nerdfont_mode_unchanged` — default → nerdfont glyph

---

## M2 — Only VISION and MCP have category `icon_nf` defaults

### Problem

`hermes_cli/tui/tool_category.py:50-60` — `_CATEGORY_DEFAULTS` entries for FILE, SHELL, CODE, SEARCH, WEB, AGENT, UNKNOWN leave `icon_nf=""`. They rely entirely on the TCSS variable `tool-glyph-*`. VISION and MCP are asymmetric — they carry a hardcoded nerdfont glyph.

If a new skin ships without `tool-glyph-file`, FILE falls straight to the single ASCII char `F`; MCP still shows 󰡨. Resolution paths differ by category.

### Fix

Populate `icon_nf` for every category with a sensible default nerdfont glyph. TCSS variable still wins when defined (keeps skin override power), but the category default is now uniform.

```python
# tool_category.py:50-60
_CATEGORY_DEFAULTS: dict[ToolCategory, CategoryDefaults] = {
    ToolCategory.FILE:    CategoryDefaults("tool-file-accent",    "tool-glyph-file",    "F", "file_result",    15, ""),  # 
    ToolCategory.SHELL:   CategoryDefaults("tool-shell-accent",   "tool-glyph-shell",   "$", "shell_result",   10, ""),  # 
    ToolCategory.CODE:    CategoryDefaults("tool-code-accent",    "tool-glyph-code",    "P", "code_result",     6, ""),  # 
    ToolCategory.SEARCH:  CategoryDefaults("tool-search-accent",  "tool-glyph-search",  "?", "search_result",  10, ""),  # 
    ToolCategory.WEB:     CategoryDefaults("tool-web-accent",     "tool-glyph-web",     "@", "web_result",     10, ""),  # 
    ToolCategory.AGENT:   CategoryDefaults("tool-agent-accent",   "tool-glyph-agent",   "*", "agent_result",   15, ""),  # 
    ToolCategory.VISION:  CategoryDefaults("tool-vision-accent",  "tool-glyph-vision",  "V", "vision_result",  10, ""),  # 
    ToolCategory.MCP:     CategoryDefaults("tool-mcp-accent",     "tool-glyph-mcp",     "#", "mcp_result",     10, ""),  # 󰡨
    ToolCategory.UNKNOWN: CategoryDefaults("tool-unknown-accent", "tool-glyph-unknown", "?", "generic_result",  6, ""),  # 
}
```

### Tests (3)

- `test_all_category_defaults_have_icon_nf` — iterate `_CATEGORY_DEFAULTS`, assert `icon_nf != ""` for every category
- `test_file_icon_fallback_uses_nf_default` — skin missing `tool-glyph-file`, nerdfont mode → FILE icon is the `_CATEGORY_DEFAULTS[FILE].icon_nf` value
- `test_ascii_mode_still_returns_ascii` — ASCII mode unchanged by M2

---

## M3 — `_find_diff_target` takes only most recent write, strands earlier writes

### Problem

`hermes_cli/tui/tool_group.py:495-509` — reverse scan, first match. With `Read → Write₁ → Read → Write₂ → Diff`, Diff attaches to Write₂; Write₁ and its Read remain ungrouped, visually disconnected from the same edit session.

### Fix

Instead of returning the first matching candidate, **collect all candidates within the diff-attach window that touch the same target path** and group them with the diff into one unit.

```python
# tool_group.py
def _find_diff_targets(panel, window_s: float) -> list[ToolPanel]:
    """Return all write panels within the window that could share an edit session."""
    target_path = _tool_path(panel)
    if not target_path:
        return []
    out: list[ToolPanel] = []
    for sibling in reversed(_siblings_before(panel)):
        if _panel_gap_s(sibling, panel) > window_s:
            break
        name = _tool_name(sibling)
        if name in _FILE_WRITE_TOOLS and _tool_path(sibling) == target_path:
            out.append(sibling)
    return out
```

Update callers to group the diff with **all** returned writes (plus any Read that paired with them under H3's Rule 5).

### Behavior table

| sequence                                | existing behavior        | new behavior                          |
|-----------------------------------------|--------------------------|---------------------------------------|
| W₁(a) W₂(a) D(a)                        | group{W₂,D}; W₁ orphan   | group{W₁,W₂,D}                        |
| W₁(a) W₂(b) D(a)                        | group{W₂,D} wrong path   | group{W₁,D} (W₂ orphan — different path) |
| W₁(a) 30s gap W₂(a) D(a)                | group{W₂,D}              | group{W₂,D} (W₁ outside window)       |

### Tests (4)

- `test_find_diff_targets_returns_all_in_window` — two writes same path → both returned
- `test_find_diff_targets_filters_by_path` — writes on different paths → only same-path returned
- `test_find_diff_targets_window_boundary` — write just past window → excluded
- `test_diff_group_contains_all_writes` — integration: three writes + diff → one group of four panels

---

## M4 — GroupHeader "ops count" suppressed at width < 60

### Problem

`hermes_cli/tui/tool_group.py:~200-216` — op-count chip (`{N} ops`) only renders when `term_w >= 60`. On narrow terminals the aggregate is suppressed exactly when the user most needs it (they cannot see all children).

### Fix

Use a compact form at narrow widths; only suppress below a hard floor.

```python
# GroupHeader.render(), chip-emit section
if n_ops > 1:
    if term_w >= 60:
        append(f"{n_ops} ops", style="dim")
    elif term_w >= 40:
        append(f"×{n_ops}", style="dim")
    # below 40: omit entirely (header already truncated hard)
```

### Behavior table

| term_w | n_ops | chip rendered |
|--------|-------|---------------|
| 80     | 5     | `5 ops`       |
| 60     | 5     | `5 ops`       |
| 50     | 5     | `×5`          |
| 40     | 5     | `×5`          |
| 39     | 5     | (omitted)     |
| any    | 1     | (omitted)     |

### Tests (3)

- `test_ops_chip_wide_width_full_form` — `term_w=80, n=5` → `"5 ops"` in output
- `test_ops_chip_narrow_compact_form` — `term_w=45, n=5` → `"×5"` in output, `"ops"` not in output
- `test_ops_chip_tiny_width_omitted` — `term_w=35, n=5` → neither form rendered

---

## M5 — Remediation hints scattered across three module-level dicts

### Problem

Three hardcoded dicts in `hermes_cli/tui/tool_result_parse.py`:
- `_SHELL_REMEDIATIONS` (lines ~397-402)
- `_CODE_REMEDIATIONS` (lines ~488-491)
- `_MCP_REMEDIATIONS` (lines ~1048-1052)

Adding a new `error_kind` for web or file means editing multiple places. No extension point for plugins / MCP servers.

### Fix

Centralise into one keyed registry and expose a registration hook.

```python
# tool_result_parse.py (top-level)
RemediationKey = tuple[ToolCategory, str]  # (category, error_kind)

_REMEDIATIONS: dict[RemediationKey, str] = {
    (ToolCategory.SHELL, "timeout"): "increase timeout_sec parameter",
    (ToolCategory.SHELL, "signal"):  "process was killed — check memory or resource limits",
    (ToolCategory.SHELL, "auth"):    "check file permissions or run with sudo",
    (ToolCategory.CODE,  "timeout"): "increase execution timeout in config",
    (ToolCategory.CODE,  "signal"):  "script was killed — check for infinite loops or memory use",
    (ToolCategory.MCP,   "timeout"): "increase timeout or check server load",
    (ToolCategory.MCP,   "parse"):   "check server output — invalid JSON response",
    (ToolCategory.MCP,   "signal"):  "server may have crashed — check logs",
    (ToolCategory.WEB,   "auth"):    "check API credentials or auth header",
    (ToolCategory.WEB,   "timeout"): "increase request timeout or retry",
    (ToolCategory.WEB,   "network"): "check connectivity; DNS or proxy may be down",
}

def register_remediation(category: ToolCategory, error_kind: str, hint: str) -> None:
    """Register a remediation hint. MCP servers / plugins may call this."""
    _REMEDIATIONS[(category, error_kind)] = hint

def lookup_remediation(category: ToolCategory, error_kind: str | None) -> str | None:
    if error_kind is None:
        return None
    return _REMEDIATIONS.get((category, error_kind))
```

Replace inline `_SHELL_REMEDIATIONS[kind]` / `_CODE_REMEDIATIONS[kind]` / `_MCP_REMEDIATIONS[kind]` lookups in the three v4 parsers with `lookup_remediation(ctx.spec.category, error_kind)`.

### Tests (4)

- `test_lookup_remediation_shell_timeout` — returns legacy shell-timeout string
- `test_lookup_remediation_unknown_returns_none` — `(UNKNOWN, "weird")` → None
- `test_register_remediation_roundtrip` — register custom, lookup returns it; unregistered key still None
- `test_parsers_use_central_registry` — monkeypatch `_REMEDIATIONS` to inject a hint, parse result, assert chip carries it

---

## M6 — Action hotkey collisions are possible and silent

### Problem

`Action.hotkey` is a single char. All v4 parsers hand-assign: `c r e o p j R`. No runtime check that two `Action`s in the same `ResultSummaryV4` claim the same key. A future edit can silently break an existing binding.

### Fix

Assert uniqueness inside `ResultSummaryV4.__post_init__`:

```python
# tool_result_parse.py — ResultSummaryV4
def __post_init__(self) -> None:
    # (existing H1 tone validator)
    seen: dict[str, str] = {}
    for action in self.actions:
        prior = seen.get(action.hotkey)
        if prior is not None:
            raise ValueError(
                f"Action hotkey collision: '{action.hotkey}' used by both "
                f"{prior!r} and {action.kind!r}"
            )
        seen[action.hotkey] = action.kind
```

Uppercase and lowercase are distinct (`R` reconnect vs `r` retry); preserve case-sensitive comparison.

### Tests (3)

- `test_duplicate_hotkey_raises` — two Actions with `hotkey="c"` → ValueError
- `test_case_sensitive_hotkeys_ok` — `"r"` and `"R"` coexist
- `test_unique_hotkeys_construct` — full `(copy_body,retry,edit_cmd,open_first)` set constructs

---

## M7 — Path-truncation logic duplicated

### Problem

Two implementations, same intent:
- `hermes_cli/tui/tool_blocks/_header.py:465-489` — `_render_path_label`
- `hermes_cli/tui/tool_blocks/_shared.py:384-408` — `header_label_v4` PATH branch

Both truncate from the left (`…/tail`). Bugs fixed in one will not land in the other.

### Fix

Extract to `_shared.py`:

```python
def truncate_path(path: str, max_w: int, *, style_dir: str = "dim",
                  style_fname: str = "bold underline") -> Text:
    """Render path with dim dirname + emphasized basename, truncating from left."""
    ...  # single canonical implementation
```

Both call sites consume the helper; each removes their local version.

### Tests (3)

- `test_truncate_path_basic` — `/a/b/c/foo.py` fits → full render, basename bold
- `test_truncate_path_exceeds_width` — width too small → `…/c/foo.py`
- `test_truncate_path_extreme_narrow` — width < basename → basename only, prefixed `…/`

---

## M8 — Flash message style hardcoded for error path

### Problem

`hermes_cli/tui/tool_blocks/_header.py:320`:

```python
_flash_style = "dim red" if is_error else f"dim {accent_color}"
```

Hardcoded `red`. Skins that retune the error hue (e.g., `$error` mapped to `#d97757`) lose consistency.

### Fix

```python
from hermes_cli.tui.theme_service import theme_color

_flash_style = (
    f"dim {theme_color('$error')}" if is_error
    else f"dim {accent_color}"
)
```

(Use whatever existing helper the codebase uses to resolve TCSS vars at runtime; M8 does not introduce a new helper.)

### Tests (2)

- `test_flash_error_uses_theme_error_color` — monkeypatch `theme_color("$error")` → `"#abcdef"`, assert style `"dim #abcdef"`
- `test_flash_success_uses_accent` — non-error path unchanged

---

## M9 — ToolsScreen snapshot filter state cleared on close

### Problem

`hermes_cli/tui/tools_overlay.py:531-537` — on close, filter text, active categories, and errors-only flag are cleared. User setting `errors-only + filter="git"` then popping the overlay to inspect one panel, reopening: filters gone. Breaks iterative debugging.

### Fix

Persist filter state on the owning `App` (not on the screen instance, which is discarded on close). Restore on reopen within the same turn.

```python
# app-level state (wherever the ToolsScreen launcher lives)
class _ToolsScreenState:
    filter_text: str = ""
    active_categories: frozenset[ToolCategory] = frozenset()
    errors_only: bool = False
    sort_mode: int = 0
    turn_id: str | None = None  # invalidate on new turn

_tools_state = _ToolsScreenState()
```

On `ToolsScreen.__init__`, hydrate from `_tools_state` if `turn_id` matches current turn; otherwise clear. On close, snapshot current filter/category/errors-only/sort into `_tools_state`.

Invalidation rule: new turn → reset (user's debugging context is per-turn).

### Behavior table

| scenario                          | outcome                                       |
|-----------------------------------|-----------------------------------------------|
| open, set filter, close, reopen   | filter preserved                              |
| open, set filter, close, new turn, reopen | filter cleared                        |
| open, set sort=duration, close, reopen | sort preserved                           |
| first open of session             | defaults                                      |

### Tests (5)

- `test_filter_text_preserved_across_close` — open→set filter→close→reopen → filter still set
- `test_errors_only_preserved_across_close` — same for flag
- `test_filter_cleared_on_new_turn` — simulate new turn → filter empty on reopen
- `test_sort_mode_preserved_across_close` — sort cycle persists
- `test_first_open_uses_defaults` — no prior state → defaults

---

## Implementation order

1. **M7** first — pure refactor, no behavior change. Lands helper the other specs can import.
2. **M5** — registry consolidation. Touches `tool_result_parse.py` at three sites; best to do before M6 which also touches the same file.
3. **M6** — hotkey validator. Builds on the H1 validator if both specs are in flight; otherwise small standalone addition to `__post_init__`.
4. **M2** — one-line data change in `_CATEGORY_DEFAULTS`; decouples skin from icon fallback.
5. **M1** — builds on M2 (uniform `icon_nf`). Biggest behavior change; header cell width touches layout math.
6. **M8** — trivial after theme helper confirmed.
7. **M3** — grouping change. Independent of M1-M2-M5-M6-M7-M8 but shares `tool_group.py` with H2/H3; land M3 **after** HIGH spec is merged so rule chain is stable.
8. **M4** — small render polish; last.
9. **M9** — orthogonal (tools overlay, not inline); can land any time but keep last to minimise merge conflicts with M3.

---

## Test file layout

```python
# tests/tui/test_tool_render_medium.py

class TestM1EmojiIconMode: ...            # 4 tests
class TestM2CategoryIconDefaults: ...     # 3 tests
class TestM3DiffTargetCollection: ...     # 4 tests
class TestM4OpsChipCompactForm: ...       # 3 tests
class TestM5RemediationRegistry: ...      # 4 tests
class TestM6HotkeyCollisions: ...         # 3 tests
class TestM7PathTruncationHelper: ...     # 3 tests
class TestM8FlashErrorThemeColor: ...     # 2 tests
class TestM9ToolsScreenFilterPersist: ... # 5 tests
# Cross-cutting:
class TestMediumRegressions: ...          # 5 tests (icon resolution matrix, rule5+M3 interaction, registry extensibility smoke)
# Total: 36 tests
```

All tests use targeted mocks; M9 uses `Pilot` with minimal mounted screen to simulate open→close→reopen. No full app runs.
