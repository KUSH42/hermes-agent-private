# Tool Call System — Skin Contract Tightening (Worktree B)

**Status:** IMPLEMENTED
**Date:** 2026-04-27
**Branch base:** `feat/textual-migration`
**Addresses:** Findings 7, 8 from `docs/audit_tool_call_system_2026-04-27.md`
**Test file:** `tests/tui/test_tcs_skin_contract_tightening.py`
**Estimated tests:** 9

---

## Summary

Two skin-contract leaks in the tool call surface:

1. **SCT-1** — `streaming_microcopy.py` hardcodes `"bold yellow"` for the stall warning (lines 136, 140), and the `⚠` glyph is a literal in 8 branches instead of going through the `_grammar.py` accessibility-fallback table.
2. **SCT-2** — error-icon resolution lives in two locations: a rich `_ERROR_DISPLAY` table in `tool_result_parse.py` (3 modes: nerdfont / emoji / ascii) plus a redundant emoji-only map in `sub_agent_panel.py:70`. The redundant copy bypasses `icon_mode` and skin overrides.

Both LOW severity but cement the skin discipline established by SC-1..SC-5.

---

## SCT-1 — Microcopy stall warning routes through SkinColors + grammar glyph table

### Problem

`hermes_cli/tui/streaming_microcopy.py`:

- Lines **136**, **140**: literal `result.append(" ⚠ stalled?", style="bold yellow")` in the AGENT branch — color hardcoded.
- Lines **86, 92, 99, 100, 108, 112, 122, 129, 146** (the `_stall_suffix()` helper and UNKNOWN branch): literal `" ⚠ stalled?"` strings — `⚠` glyph bypasses `_grammar.glyph()` accessibility fallback.

A skin defining a custom warning color sees the AGENT stall warning ignore it. Users with `accessibility_mode()` on still see the unicode `⚠` because the grammar table doesn't include it.

### Fix

Three coordinated changes.

**1. Extend `_grammar.py` glyph vocabulary.** Add a single new module-level constant `GLYPH_WARNING = "⚠"` and add `"⚠": "!"` to `_ASCII_GLYPHS`. No other consumers exist today; this constant is introduced by this spec (the line in §SCT-1 spec body — "GLYPH_WARNING already routes through `_glyph()`" was incorrect — it does not yet exist).

```python
# body_renderers/_grammar.py — additions
GLYPH_WARNING = "⚠"
_ASCII_GLYPHS["⚠"] = "!"
```

**2. Rewrite `microcopy_line` to always return `Text`** with an optional `colors: SkinColors | None` parameter.

The current `_stall_suffix() -> str` helper folds the warning into a string for SHELL/FILE/SEARCH/WEB/MCP/CODE/UNKNOWN branches. Replace it with `_apply_stall(text: Text)` which appends a styled span. The 7 string-returning branches build a `Text` instead of `str`; the existing AGENT branch already returns `Text` and only loses the hardcoded `"bold yellow"`.

```python
def microcopy_line(
    spec: "ToolSpec",
    state: StreamingState,
    reduced_motion: bool = False,
    shimmer_phase: float = 0.0,
    stalled: bool = False,
    colors: "SkinColors | None" = None,
) -> "Union[str, Text]":
    ...
    warn_style = f"bold {colors.warning}" if colors else "bold yellow"
    warn_glyph = _glyph(GLYPH_WARNING)

    def _apply_stall(t: Text) -> Text:
        if stalled:
            t.append(f" {warn_glyph} stalled?", style=warn_style)
        return t
    ...
```

Color resolution: when `colors` is provided, the stall span uses `colors.warning` (default `#FEA62B` amber per `SkinColors` line 89). When `colors=None`, retain the literal `"yellow"` so existing callers and visual baselines are unchanged. `colors.warning_dim` is rejected — a stall warning is an alarm, not a dim hint.

**Backwards-compat caveat:** existing callers of `microcopy_line` and existing tests assert exact-string equality (e.g. `assert microcopy_line(...) == "▸ 42 lines · 2.0kB"`). Switching all branches to return `Text` would break those assertions. Choose the lower-churn path:

- **Branch returns `str` when `stalled=False` and `colors=None`** (today's caller behaviour, today's test setup).
- **Branch returns `Text`** when either `stalled=True` or `colors` was supplied.

Implement by keeping the existing `str` fast-path for the non-stall, no-colors case in each category branch, and only entering the `Text` builder when needed. The signature `Union[str, Text]` already permits this. `_streaming.py:468` and the AGENT branch already handle `Text`.

**3. Migrate the sole live call site.** Update `tool_blocks/_streaming.py` (the `_render_microcopy` / `_update_microcopy` path — verify the exact function name during implementation; expected to be one site) to fetch colors via `SkinColors.from_app(self.app)` and pass `colors=`.

### Tests (5)

1. `test_stall_uses_skin_warning_full` — pass `SkinColors(warning="#ff8800", ...)` with `stalled=True`, AGENT category → output `Text` style includes `"#ff8800"`.
2. `test_stall_falls_back_to_yellow_without_colors` — `colors=None`, `stalled=True` → style includes `"yellow"`.
3. `test_warning_glyph_routes_through_grammar` — monkeypatch `accessibility_mode` to return `True` → stall suffix shows `"! stalled?"` not `"⚠ stalled?"` (covers both Text and str return paths via SHELL category).
4. `test_no_stall_returns_no_warning_styling` — `stalled=False`, AGENT category → returned `Text` contains no warning span.
5. `test_str_fast_path_preserved` — SHELL category, `stalled=False`, `colors=None` → return type is `str` (regression guard so existing equality assertions keep working).

---

## SCT-2 — Migrate `sub_agent_panel` glyph map onto canonical `_ERROR_DISPLAY`

### Problem

Two error-icon sources:

1. **`hermes_cli/tui/tool_result_parse.py:985–993`** — canonical `_ERROR_DISPLAY` keyed by kind, returning `(nerdfont, emoji, ascii, css_var_name)`. Accessed via `_error_kind_display(kind, detail, icon_mode)`.
2. **`hermes_cli/tui/sub_agent_panel.py:70–72`** — local `_GLYPHS = {"timeout": "⏱", "auth": "🔒", "network": "🌐", "signal": "💀", "exit": "✗"}`. Emoji only; no nerdfont, no ascii fallback, no css_var, no respect for `icon_mode`. Glyphs differ from the canonical table (`⏱` vs `⏳`, `💀` vs `⚡`, `🔒` vs `🔑`).

`_header.py:227–231` is **not** a duplicate map — it already calls `_error_kind_display`. Audit finding (and earlier draft of this spec) was incorrect on that point. No migration needed in `_header.py`.

The taxonomy is the existing `_ERROR_DISPLAY` set: `timeout, exit, signal, auth, network, parse`. Don't invent new keys.

### Fix

Two coordinated changes.

**1. Public helper in `tool_result_parse.py`.** Add a thin public wrapper next to `_error_kind_display`:

```python
def error_glyph(kind: str, icon_mode: str | None = None) -> str:
    """Return the icon-only column from _ERROR_DISPLAY for `kind`.

    icon_mode=None → resolve via agent.display.get_tool_icon_mode().
    Unknown kind → 'network' fallback (matches _error_kind_display).
    """
    if icon_mode is None:
        from agent.display import get_tool_icon_mode
        icon_mode = get_tool_icon_mode()
    entry = _ERROR_DISPLAY.get(kind, _ERROR_DISPLAY["network"])
    return entry[_MODE_IDX.get(icon_mode, 2)]
```

`_grammar.py` is the wrong home: `_ERROR_DISPLAY` already encodes 3 modes + css_var and lives where parsers populate `error_kind`. Moving it would require importing `agent.display` from `_grammar.py`, polluting the grammar layer with icon-mode policy. The helper is a one-line wrapper around the existing function and keeps the data + access point colocated.

**2. Migrate `sub_agent_panel.py:68–73`.** Replace the inline `_GLYPHS` dict with calls to `error_glyph(kind)`. Behaviour change: callers now respect `icon_mode` (nerdfont users see nerdfont glyphs; ascii users see `[T]/[X]/...`); glyph values become consistent with `_header.py`. Stripped because there is no overlap key (the legacy `network` glyph `🌐` becomes `📡`, `signal` `💀` becomes `⚡`, etc.) — flag the visible diff in the merge note. Acceptable per audit: the canonical glyph wins.

```python
# sub_agent_panel.py — replacement
if error_kinds:
    from hermes_cli.tui.tool_result_parse import error_glyph
    glyphs = "".join(error_glyph(k) for k in error_kinds[:3])
    segments.append(("error-kinds", _Text(f" {glyphs}", style=f"bold {warn_color}")))
```

Delete the local `_GLYPHS` dict.

### Tests (4)

1. `test_error_glyph_emoji_mode` — monkeypatch `get_tool_icon_mode` → `"emoji"`; `error_glyph("timeout") == "⏳"`.
2. `test_error_glyph_ascii_mode` — monkeypatch `get_tool_icon_mode` → `"ascii"`; `error_glyph("timeout") == "[T]"`.
3. `test_error_glyph_unknown_kind_falls_back` — `error_glyph("bogus", icon_mode="ascii") == _ERROR_DISPLAY["network"][2]` (`"[W]"`).
4. `test_sub_agent_panel_uses_canonical_glyphs` — render a SubAgentPanel with `error_kinds=["timeout", "auth"]` and `icon_mode="emoji"` → badge text contains `⏳🔑` (canonical), not the legacy `⏱🔒`.

---

## Implementation order

1. **SCT-2 step 1** — add `error_glyph()` helper next to `_error_kind_display`. Pure addition, no behaviour change.
2. **SCT-2 step 2** — migrate `sub_agent_panel.py` and delete `_GLYPHS`. Atomic with the helper above.
3. **SCT-1 step 1** — extend `_grammar.py` with `GLYPH_WARNING` + ASCII map entry.
4. **SCT-1 step 2** — rewrite `microcopy_line` with colors param + `_apply_stall`. Keep `str` fast-path for non-stall + no-colors cases.
5. **SCT-1 step 3** — migrate `tool_blocks/_streaming.py` call site.

Order matters: SCT-1 step 2 depends on `GLYPH_WARNING` from step 1.

---

## Test file layout

```python
# tests/tui/test_tcs_skin_contract_tightening.py

class TestSCT1MicrocopyStallSkin:        # 5 tests
    def test_stall_uses_skin_warning_full(self): ...
    def test_stall_falls_back_to_yellow_without_colors(self): ...
    def test_warning_glyph_routes_through_grammar(self): ...
    def test_no_stall_returns_no_warning_styling(self): ...
    def test_str_fast_path_preserved(self): ...

class TestSCT2ErrorGlyphCentralization:  # 4 tests
    def test_error_glyph_emoji_mode(self): ...
    def test_error_glyph_ascii_mode(self): ...
    def test_error_glyph_unknown_kind_falls_back(self): ...
    def test_sub_agent_panel_uses_canonical_glyphs(self): ...

# Total: 9 tests
```

All tests pure-Python: import `microcopy_line` / `error_glyph` directly, build minimal `ToolSpec` / `StreamingState` / `SkinColors` fixtures. The SubAgentPanel test (#4) mounts a minimal `App(App)` (per `feedback_hermesapp_css_varspec_crash.md` — avoid `HermesApp.run_test`) and must monkeypatch **both** `agent.display.get_tool_icon_mode` (so `error_glyph` returns the expected mode) **and** stub `app.get_css_variables` + `app.size.width` (used by `_render_badges`).

---

## Stale-test sweep

`microcopy_line` is called with `==` string assertions in:

- `tests/tui/test_streaming_microcopy.py` — equality on returned strings.
- `tests/tui/test_ux_phase2_3.py` — equality on stall-suffix substrings.
- `tests/tui/test_tool_ux_pass7_a.py` — equality on AGENT branch.

The `str` fast-path (SCT-1 step 2) preserves these for the `stalled=False, colors=None` case, which is what those tests use today. Verify with one targeted run after step 2:

```
pytest tests/tui/test_streaming_microcopy.py tests/tui/test_ux_phase2_3.py tests/tui/test_tool_ux_pass7_a.py
```

If any test passed `stalled=True` with bare-string `==`, retarget it to use `Text.plain` substring or the new `colors=` path. Document the count in the implementation PR.
