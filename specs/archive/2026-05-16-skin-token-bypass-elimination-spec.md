# Skin-token bypass elimination Spec

**Status:** APPROVED
**Date:** 2026-05-16
**Branch base:** `feat/textual-migration`
**Addresses:** TUI audit T2; skin H1, H2, M1–M6
**Test file:** `tests/tui/test_skin_token_coverage.py`
**Estimated tests:** 13

---

## Summary

8 production sites paint with hardcoded hex literals, bypassing the skin pipeline. Two are HIGH-visibility (interrupt countdown bar, plan panel Now/Next). The pattern is the landmine flagged by `feedback_skin_design_md_overrides_tcss.md` — silent drift when COMPONENT_VAR_DEFAULTS changes. This spec migrates every site to read from `app.get_css_variables()` or `_CVARS` and adds a token-coverage invariant.

---

## SK-1 — Refactor `InterruptOverlay._build_countdown_strip` to use skin tokens (HIGH)

### Problem
`hermes_cli/tui/overlays/interrupt.py:587-623` is `@staticmethod` (decorator at L587, `def` at L588) with hardcoded `#5f87d7`, `#FFA726`, `#ef5350`, `#6e6e6e`. No app access; entirely skin-blind.

### Fix
Accept `colors: dict[str, str]` arg (keep `@staticmethod`; do NOT promote to instance method — that would require restructuring callers). Map literals → tokens:
- `#5f87d7` → `status-context-color`
- `#FFA726` → `status-warn-color`
- `#ef5350` → `status-error-color`
- `#6e6e6e` → `running-indicator-dim-color`

Caller resolves once via `self.app.get_css_variables()` and passes dict.

### Tests
- `test_countdown_strip_uses_skin_tokens` — patch get_css_variables to return distinct colors; assert strip rendered with those colors.
- `test_countdown_strip_dark_skin_changes_colors` — load dark skin spec; render; assert no literal hex in output.

---

## SK-2 — Add `plan-now-fg` / `plan-pending-fg` skin tokens (HIGH)

### Problem
`hermes_cli/tui/widgets/plan_panel.py:158` `_NowSection { color: #ffb454; }` and `:258` `_NextSection { color: #888888 }` in DEFAULT_CSS. TOK-10 comment claims widget-scoped, but tokens are not exposed — dark skins cannot recolor.

### Fix
1. Add `plan-now-fg: "#ffb454"` and `plan-pending-fg: "#888888"` to COMPONENT_VAR_DEFAULTS as raw strings (NOT `VarSpec` objects — these are non-optional tokens with no `optional_in_skin` flag needed).
2. Declare `$plan-now-fg`, `$plan-pending-fg` at top of `hermes.tcss`.
3. Change DEFAULT_CSS to `color: $plan-now-fg;` / `color: $plan-pending-fg; opacity: 0.8;`.
4. Add to bundled DESIGN.md skin payloads (mirror existing pattern).

### Tests
- `test_plan_now_fg_resolves_from_skin` — install fake skin override, mount plan panel, assert renders with override color.
- `test_plan_pending_fg_resolves_from_skin` — same.

---

## SK-3 — `_legacy.py:538` use resolved muted color

### Problem
`_render_rows` (L279-287) resolves `color_tokens_muted` via `SkinColors.from_app` (default `"#767C8C"` at L279), then passes it to `_SessionRow.__init__` which stores it as `self._color_tokens_muted` (L510). `_build_label` (L538) ignores it and hardcodes `Style(color="#767C8C", italic=True)` for untitled-session italic rendering. Note: `color_tokens_muted` from `_render_rows` is not in scope inside `_build_label` — the correct reference is `self._color_tokens_muted`.

### Fix
Replace `Style(color="#767C8C", italic=True)` with `Style(color=self._color_tokens_muted, italic=True)`.

### Tests
- `test_untitled_session_uses_muted_token` — patch SkinColors to return distinct muted; assert label uses it.

---

## SK-4 — `streaming_microcopy.py` fallback colors → `SkinColors.default()` values

### Problem
`streaming_microcopy.py:66-67`: `accent = colors.accent if colors is not None else "#00ff99"` and `dim = colors.muted if colors is not None else "#446644"`. Runtime branch on slowpath callers. `#00ff99` is not the canonical accent default (`SkinColors.default().accent == "#0178D4"`); `#446644` is not the canonical muted default (`SkinColors.default().muted == "#888888"`).

Note: `streaming_microcopy.py` already has `SkinColors` imported under `TYPE_CHECKING` at L31 (`from hermes_cli.tui.body_renderers import SkinColors`). Do not add a second module-level import.

### Fix
At the call site inside the function body, add a lazy runtime import:

```python
from hermes_cli.tui.body_renderers import SkinColors
```

Replace fallback literals with `SkinColors.default().accent` for accent and `SkinColors.default().muted` for dim (the `.muted` field is the correct canonical reference — not `.text_muted_dim`).

Note: `_CVARS["accent-interactive"]` is `"#00bcd4"` and `_CVARS["text-muted-dim"]` returns a `VarSpec` object, not a hex string — do not use `_CVARS` directly here. Use `SkinColors.default()`.

### Additional fix — `streaming_microcopy.py:94`
`_ERROR_STYLE = "bold #E06C75"` at L94 contains a bare hex literal and will be flagged by the SK-8 gate. The line already has a prose comment. Add the exemption tag:

```python
_ERROR_STYLE = "bold #E06C75"   # il-tok-1-exempt: DEAD-level fallback constant; matches _ERROR_FG_FALLBACK in _grammar.py
```

### Tests
- `test_microcopy_fallback_uses_cvars` — call with `colors=None`; assert returned markup contains `SkinColors.default().accent` (`"#0178D4"`), not `#00ff99`, and contains `SkinColors.default().muted` (`"#888888"`), not `#446644`.

---

## SK-5 — `hermes_cli/tui/widgets/renderers.py:898` and `:1014` fix bad fallback hex

### Problem
Two identical sites in `hermes_cli/tui/widgets/renderers.py`:
- **L898:** `v.get("brand-glyph-color", v.get("primary-darken-3", "#2d4a6e"))` — `#2d4a6e` is an orphan literal absent from COMPONENT_VAR_DEFAULTS.
- **L1014:** `glyph_idle = v.get("brand-glyph-color", v.get("primary-darken-3", _skin_color("banner_dim", "#2d4a6e")))` — same orphan literal as inner fallback to `_skin_color`.

Both must be fixed in the same commit.

### Fix
- L898: Replace `"#2d4a6e"` with `_CVARS["brand-glyph-color"]` (= `"#FFD700"`).
- L1014: Replace the `_skin_color("banner_dim", "#2d4a6e")` inner fallback with `_CVARS["brand-glyph-color"]`, giving `v.get("brand-glyph-color", v.get("primary-darken-3", _CVARS["brand-glyph-color"]))`.

Import: `from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS as _CVARS` (if not already present in module).

### Tests
- `test_renderer_fallback_matches_cvars_default` — pass empty dict to the L898 code path; assert `#FFD700` painted.
- `test_renderer_glyph_idle_fallback_matches_cvars` — pass empty dict to the L1014 code path; assert `#FFD700` used for `glyph_idle`.

---

## SK-6 — `completion_list.py:137` resolve `cursor-selection-bg` at construction

File: `hermes_cli/tui/completion_list.py` (NOT under `widgets/`).

### Problem
`Style(bgcolor="#3A5A8C")` class attr; on_mount overwrites it. Comment claims it mirrors `$cursor-selection-bg` but copies literal.

### Fix
Delete the `_selected_style` field initialization from `__init__` (the `on_mount` overwrite is guaranteed). Add a comment at the deletion point: `# _selected_style is set in on_mount from $cursor-selection-bg; no pre-mount default needed`.

### Tests
- `test_completion_list_no_pre_mount_literal` — construct instance (no mount). Assert `not hasattr(instance, '_selected_style')` (deletion approach; field does not exist before mount). Do not reference `_style_match` (field does not exist; actual field is `_selected_style`).

---

## SK-7 — `nameplate.py:122-168` migrate hardcoded fallback chain

### Problem
6 hex literals in `nameplate.py` duplicating COMPONENT_VAR_DEFAULTS (#7b68ee, #cccccc, #ef5350, #00ff41, #000000 …). Module-level constants `_NP_DECRYPT_COLOR` (L27), `_NP_IDLE_COLOR` (L28), `_NP_ACTIVE_COLOR` (L29), and `_NP_DIM_COLOR` (L31) all contain bare hex and will be flagged by the SK-8 gate. Also `_derive_skin_colors` uses `#000000` as a lerp base in two places (L162, L168) — these are mathematical constants with no skin equivalent.

### Fix
Replace each literal inside `_resolve_accent_hex` and `_derive_skin_colors` with `_CVARS[key]` lookup where a CVARS equivalent exists. Document the canonical token map at top of each method.

Note: `css_vars.get("nameplate-active-color", "#7b68ee")` is in `_resolve_accent_hex` (called by `_derive_skin_colors`); the fallback replacement belongs there, not inside `_derive_skin_colors` itself.

Token map for `_resolve_accent_hex`:
- L156 `css_vars.get("nameplate-active-color", "#7b68ee")` — `#7b68ee` IS a CVARS key; replace with `_CVARS["nameplate-active-color"]` as the fallback argument. (This line is in `_resolve_accent_hex`, not `_derive_skin_colors`.)

Token map for `_derive_skin_colors` (L158–L168):
- L161 `css_vars.get("foreground", "#cccccc")` — `foreground` is NOT a COMPONENT_VAR_DEFAULTS key; tag this line `# il-tok-1-exempt: foreground CSS fallback; no CVARS equivalent`. Do NOT replace with a `_CVARS` lookup.
- L165 `css_vars.get("status-error-color", "#ef5350")` → replace fallback with `_CVARS["status-error-color"]`.
- L166 `css_vars.get("nameplate-decrypt-color", "#00ff41")` → replace fallback with `_CVARS["nameplate-decrypt-color"]`.
- `_idle_color_hex` in `_derive_skin_colors` is already skin-derived via lerp at L164 (`_lerp_hex(self._text_hex, self._accent_hex, 0.25)`); no literal to replace here.

`__init__` inline hex literals (L122–L135) — pre-mount fallbacks until `_derive_skin_colors` runs. Tag each with `# il-tok-1-exempt: pre-mount fallback; overridden by _derive_skin_colors on_mount`. Specifically:
- L122 `self._error_color_hex: str = "#ef5350"` — tag `il-tok-1-exempt: pre-mount fallback; overridden by _derive_skin_colors on_mount`.
- L123 `self._accent_hex = "#7b68ee"` — tag same.
- L125 `self._active_dim_hex = "#3d3480"` — this is a computed lerp interim; tag `il-tok-1-exempt: computed lerp interim; no skin equivalent`.
- L126 `self._text_hex = "#cccccc"` — tag `il-tok-1-exempt: pre-mount fallback; overridden by _derive_skin_colors on_mount`.
- L131 `self._idle_color_hex: str = "#888888"` — tag same.
- L135 `self._idle_color_hex: str = "#888888"` (duplicate assignment) — tag same.
Do NOT replace these `__init__` literals with `_CVARS` lookups — `_CVARS` is not imported in `nameplate.py` at module level and these run before `on_mount`.

For `_NP_DECRYPT_COLOR` (L27), `_NP_IDLE_COLOR` (L28), `_NP_ACTIVE_COLOR` (L29), `_NP_ERROR_COLOR` (L30), and `_NP_DIM_COLOR` (L31):

- `_NP_ERROR_COLOR` is `Style.parse("bold red")` — a named color, no hex literal; it will NOT be flagged by the `r"#[0-9A-Fa-f]{6}"` gate and requires no action.
- `_NP_IDLE_COLOR` (L28): **delete**. No usage site exists in the file — it is dead code after this spec's changes, and was never referenced outside its own definition line.
- `_NP_DIM_COLOR` (L31): **tag** with `# il-tok-1-exempt: pre-mount fallback constant; overridden by _derive_skin_colors on_mount`. It is used at `__init__` L128 (`self._morph_dim_style: Style = _NP_DIM_COLOR`) as a pre-mount seed and is overridden at L169 inside `_derive_skin_colors`; it cannot be deleted without leaving `_morph_dim_style` uninitialized before on_mount.
- `_NP_DECRYPT_COLOR` and `_NP_ACTIVE_COLOR`: covered by the decision rule above (tag if still read in `__init__`, delete if dead). Both are read in `__init__` (L127, L130, L134), so tag each with `# il-tok-1-exempt: pre-mount fallback constant; overridden by _derive_skin_colors on_mount`.

`_NP_ACTIVE_COLOR` at `__init__` L130 and L134 (`self._active_style: Style = _NP_ACTIVE_COLOR`): these two assignments read the module-level constant as a pre-mount fallback. They are covered by the `__init__` tagging section above — the field `_active_style` is overridden by `_derive_skin_colors` on_mount, so both assignments must receive `# il-tok-1-exempt: pre-mount fallback; overridden by _derive_skin_colors on_mount` if `_NP_ACTIVE_COLOR` is retained, or be rewritten to use `_NP_ACTIVE_COLOR` only if the constant is kept.

For `#000000` lerp bases (L162 `_lerp_hex("#000000", self._accent_hex, 0.30)` and L168 `_lerp_hex(self._text_hex, "#000000", 0.72)`): these are mathematical constants used as lerp endpoints — no skin token equivalent. Tag each `# il-tok-1-exempt: lerp base — no skin equivalent`.

Import: `from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS as _CVARS`.

### Tests
- `test_nameplate_resolves_from_skin` — patch `get_css_variables()` to return a dict with distinct values for `nameplate-active-color`, `status-error-color`, `nameplate-decrypt-color`, `foreground`; call `_derive_skin_colors(css_vars)`; assert instance color fields equal the patched values. For `foreground`: assert `_text_hex` equals the patched `foreground` value (verifying css_vars passthrough); do NOT assert CVARS substitution for foreground — no CVARS key exists, literal stays as exempted fallback. (Replaces AST-scan approach — AST zero-literal scan false-positives on correct `css_vars.get("key", "#fallback")` calls.)
- `test_nameplate_resolves_decrypt_from_cvars` — call with empty css_vars dict; assert decrypt style contains `_CVARS` value for the decrypt token, not `#00ff41`.

---

## SK-8 — Invariant gate: no skin-class literal hex outside fallback table

### Problem
New code can re-introduce literals. A broad glob across `hermes_cli/tui/*.py`, `widgets/*.py`, and `overlays/*.py` would immediately flag 260+ pre-existing untagged sites in files not touched by this spec (e.g. `animation.py`, `color_utils.py`, `browse_minimap.py`, non-targeted lines of `completion_list.py`) making the gate permanently red.

### Fix
Narrow the gate to scan ONLY the 7 files being modified by this spec:

```python
SKIN_TOK_GATE_FILES = [
    "hermes_cli/tui/overlays/interrupt.py",
    "hermes_cli/tui/widgets/plan_panel.py",
    "hermes_cli/tui/overlays/_legacy.py",
    "hermes_cli/tui/streaming_microcopy.py",
    "hermes_cli/tui/widgets/renderers.py",
    "hermes_cli/tui/completion_list.py",
    "hermes_cli/tui/widgets/nameplate.py",
]
```

Add to `tests/tui/test_invariants.py` a scan for `r"#[0-9A-Fa-f]{6}"` across exactly these 7 files.

Allow only:
- Sites tagged `# il-tok-1-exempt: <reason>` on the same line
- Sites tagged `# il-glyph-exempt: <reason>` on the same line (interrupt.py has 9 such tags at L608, L610, L876, L878, L901, L974, L995, L1104, and L1 — these are glyph literals, not skin token bypasses)
- `streaming_microcopy.py` L94 `_ERROR_STYLE` line (tagged `# il-tok-1-exempt` per SK-4 fix)

Note: `streaming_microcopy.py` L81's existing `il-tok-1-exempt` exemption is on a functional code line (lerp call); it is unaffected by the L66-67 edit; no action needed.

### Tests
- `test_no_bare_hex_in_skin_paths` (positive gate) — call gate against actual source tree; assert zero violations across the 7 gate files outside allowlist.
- `test_gate_catches_bare_hex` (negative gate) — monkeypatch or use a temp file containing a string with a bare hex literal; assert gate returns at least one violation.

---

## Implementation order

1. SK-8 gate first (red).
2. SK-2 (adds new tokens — landlord for SK-7).
3. SK-1, SK-3, SK-4, SK-5, SK-6, SK-7 in parallel.
4. Verify gate green.

## Test file layout

```python
# tests/tui/test_skin_token_coverage.py
class TestSK1Countdown: ...   # 2
class TestSK2PlanFg: ...      # 2
class TestSK3LegacyMuted: ... # 1
class TestSK4Microcopy: ...   # 1
class TestSK5RendererFallback: ... # 2
class TestSK6CompletionList: ...   # 1
class TestSK7Nameplate: ...   # 2
class TestSK8GateExempt: ...  # 2 (positive + negative scan)
# Total: 13
```

## Notes
- Per `feedback_skin_design_md_overrides_tcss.md`: any new TCSS `$var` MUST land with DESIGN.md `component_vars` entry in same commit.
- After landing, run `rm -rf ~/.cache/hermes/{tte,banner_geo,banner_data}` per `feedback_delete_startup_cache.md`.
