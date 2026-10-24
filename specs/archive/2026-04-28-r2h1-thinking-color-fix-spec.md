# Round-2 Audit Fix — R2-H1 ThinkingWidget hex-color leak

**Status:** IMPLEMENTED
**Date:** 2026-04-28
**Branch base:** `feat/textual-migration`
**Addresses:** Round-2 live-audit finding R2-H1 (`/home/xush/.hermes/2026-04-28-live-audit-findings-r2.md`).
**Test file:** `tests/tui/test_thinking_color_validation.py`
**Estimated tests:** 6

---

## Summary

`ThinkingWidget._refresh_colors` reads CSS variables `accent` and `text` and stores them as `_accent_hex` / `_text_hex`. These are passed to `_LabelLine.tick_label()` → `StreamEffectRenderer.render_tui()` → `lerp_color()` → `_parse_rgb()`, which does `int(s[0:2], 16)` and expects a 6-char hex string.

**The CSS variable `text` resolves to the literal string `"auto 87%"`** under Textual's default theming — it's a Textual functional value, not a hex color. `_refresh_colors` does `f"#{text.lstrip('#')}"` and stores `"#auto 87%"`. Every animation tick while `agent_running=True` then calls `_parse_rgb("#auto 87%")`, which raises `ValueError: invalid literal for int() with base 16: 'au'`. The exception is swallowed at DEBUG by `tick_label`'s outer `try/except` (thinking.py:245), so the user sees the un-styled fallback (the plain label) but no crash.

Round-2 audit observed 6 such failures per turn while the agent was running. Same class of defect as round-1 H-1: a real bug invisible to the targeted suite because the catch is silent.

The audit's hypothesis ("idle-effect default `breathe` → `auto`") is incorrect — `_DEFAULT_EFFECT` is still `"breathe"` (`thinking.py:70`). The actual leak is the CSS-variable read, not the effect-key resolution.

This spec validates color values at the read boundary and adds a regression test that exercises the real Textual CSS-variable path so the default `"auto 87%"` value can never reach `_parse_rgb` again.

---

## R2-H1 — `_refresh_colors` accepts non-hex CSS values

### Problem

**File:** `hermes_cli/tui/widgets/thinking.py:394-402`

```python
def _refresh_colors(self) -> None:
    try:
        css_vars = self.app.get_css_variables()
        accent = css_vars.get("accent", "#888888")
        text = css_vars.get("text", "#ffffff")
        self._accent_hex = f"#{accent.lstrip('#')}" if accent else "#888888"
        self._text_hex = f"#{text.lstrip('#')}" if text else "#ffffff"
    except Exception:
        pass  # CSS variable parse failed; accent/text colours use hardcoded fallback
```

Verified by direct inspection (a bare Textual `App.get_css_variables()` returns `text == "auto 87%"`):

```
$ python3 -c "from textual.app import App; print(App().get_css_variables().get('text'))"
auto 87%
```

`f"#{text.lstrip('#')}"` produces `"#auto 87%"`. `lerp_color` (`hermes_cli/tui/animation.py:113`) calls `_parse_rgb` (line 101) which does `int(s[0:2], 16)` → `ValueError("invalid literal for int() with base 16: 'au'")`.

The downstream catch in `tick_label` (`thinking.py:241-247`) is correctly compliant with the project exception-handling rules — it logs at DEBUG with `exc_info=True` and falls back to plain text — but it hides the fact that **the styled-effect render path never works while this defect is present**. The widget appears un-styled to the user (a UX regression) and the swallow keeps it invisible to the suite.

The bare-`except Exception: pass` at line 401 also violates the project exception-handling rule: it swallows silently with no log call. Even with the validation fix below, the bare catch should be removed (validate inputs explicitly; let real failures log).

### Fix

Add a strict hex-color validator at the read boundary. Reject any value that isn't a 3- or 6-char hex string (with or without leading `#`); fall back to the hardcoded default. Replace the bare `except Exception: pass` with the same validator so non-hex inputs no longer reach storage in the first place.

```python
# Add to the existing import block (thinking.py ~line 11–15):
import re

# Place at module level near _DEFAULT_EFFECT (thinking.py ~line 70):
# 3- or 6-digit hex, optional leading "#". Anchored.
_HEX_COLOR_RE = re.compile(r"^#?(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")

_DEFAULT_ACCENT_HEX = "#888888"
_DEFAULT_TEXT_HEX = "#ffffff"


def _normalize_hex(value: str | None, default: str) -> str:
    """Return *value* normalized to ``#RRGGBB``; *default* if not a valid hex."""
    if not value:
        return default
    if not _HEX_COLOR_RE.match(value):
        return default
    body = value.lstrip("#")
    if len(body) == 3:
        # Expand shorthand "fff" → "ffffff"
        body = "".join(ch * 2 for ch in body)
    return f"#{body.lower()}"


def _refresh_colors(self) -> None:
    css_vars: dict[str, str] = {}
    try:
        css_vars = self.app.get_css_variables()
    except Exception:
        # No app-bound CSS yet (pre-mount or test harness without App).
        # Stay on hardcoded defaults; explicit comment documents the swallow.
        logger.warning("ThinkingWidget._refresh_colors: get_css_variables failed", exc_info=True)
        self._accent_hex = _DEFAULT_ACCENT_HEX
        self._text_hex = _DEFAULT_TEXT_HEX
        return

    self._accent_hex = _normalize_hex(css_vars.get("accent"), _DEFAULT_ACCENT_HEX)
    self._text_hex = _normalize_hex(css_vars.get("text"), _DEFAULT_TEXT_HEX)
```

Place `_HEX_COLOR_RE`, `_DEFAULT_ACCENT_HEX`, `_DEFAULT_TEXT_HEX`, and `_normalize_hex` at module level near the existing `_DEFAULT_EFFECT` constant (`thinking.py:70` area). `_normalize_hex` is a pure function and easy to unit-test.

> **Implementation note — logger name:** The fix uses `logger.warning(...)`. This module (`thinking.py:31-32`) defines `logger = logging.getLogger(__name__)` as the primary name and `_log = logger` as an alias. Use `logger`, not `_log`, to match the 8 existing call sites in this file.

Also update the class-level attribute annotations at `thinking.py:296-297` to reference the module constants instead of duplicating the literal defaults:

```python
# was:
_accent_hex: str = "#888888"
_text_hex: str = "#ffffff"

# becomes:
_accent_hex: str = _DEFAULT_ACCENT_HEX
_text_hex: str = _DEFAULT_TEXT_HEX
```

This ensures a single source of truth for the fallback values.

### Why not fix at `_parse_rgb`?

Validating in `_parse_rgb` would also work but is the wrong layer:

- `_parse_rgb` is called per-tick (~30 Hz). Doing regex validation on every call is wasted work — it's already cached in `_RGB_CACHE`. Validation belongs at the **input boundary**, once per CSS-variable read.
- Multiple call sites of `lerp_color` exist (grep `from hermes_cli.tui.animation import lerp_color`). The defensive layer should be where bad data enters the system, not at every consumer.
- Keeping `_parse_rgb` strict surfaces real bugs in *future* call sites; making it permissive hides them.

### Behavior table

| `css_vars.get("text")` | Before | After |
|------------------------|--------|-------|
| `"#ff0000"` | stored as `"#ff0000"` | stored as `"#ff0000"` |
| `"ff0000"` | stored as `"#ff0000"` | stored as `"#ff0000"` |
| `"#fff"` | stored as `"#fff"`; later crashes `_parse_rgb` (only handles 6-char) | normalized to `"#ffffff"` |
| `"auto 87%"` (Textual default) | stored as `"#auto 87%"`; crashes 6×/turn | falls back to `_DEFAULT_TEXT_HEX = "#ffffff"`; no crash |
| `None` (key missing) | stored as `"#"` then crashes `_parse_rgb` | falls back to default |
| `""` (empty string) | falls back to default (existing branch) | falls back to default |
| `get_css_variables()` raises | bare swallow, `_*_hex` left at whatever was previously stored (could be stale) | WARNING-logged (exc_info=True), both fields reset to defaults |

### Tests (6)

- `test_normalize_hex_accepts_six_char_with_hash` — `_normalize_hex("#ff0000", "#888888") == "#ff0000"`.
- `test_normalize_hex_accepts_six_char_no_hash` — `_normalize_hex("ff0000", "#888888") == "#ff0000"`.
- `test_normalize_hex_expands_three_char_shorthand` — `_normalize_hex("#abc", "#888888") == "#aabbcc"`.
- `test_normalize_hex_rejects_textual_auto_value` — `_normalize_hex("auto 87%", "#ffffff") == "#ffffff"`. **Regression test for R2-H1 specifically**.
- `test_refresh_colors_uses_default_when_app_returns_auto` — stand up a `ThinkingWidget` with a mocked `app.get_css_variables()` returning `{"accent": "#FEA62B", "text": "auto 87%"}`; call `_refresh_colors()`; assert `_text_hex == "#ffffff"` and `_accent_hex == "#fea62b"` (lowercased). Use `caplog` with `caplog.set_level(logging.WARNING, logger="hermes_cli.tui.widgets.thinking")` and assert `caplog.records` is empty (no warnings or errors emitted). This is the integration test that proves the audit's failure mode is gone end-to-end.
- `test_refresh_colors_warns_on_get_css_variables_exception` — stand up a `ThinkingWidget` with a mocked `app.get_css_variables()` that raises `RuntimeError("no css")`; call `_refresh_colors()`; assert `_accent_hex == _DEFAULT_ACCENT_HEX` and `_text_hex == _DEFAULT_TEXT_HEX`. Use `caplog` with `caplog.set_level(logging.WARNING, logger="hermes_cli.tui.widgets.thinking")` and assert exactly one WARNING record is emitted containing `"get_css_variables failed"` with `exc_info` set.

---

## Out of scope

- The bare `except Exception: pass` at the original `_refresh_colors` line 401 — handled inline above (becomes DEBUG-logged + explicit fallback).
- The `tick_label` outer try/except at `thinking.py:241-247` — kept as-is. With the input-boundary validation, that catch becomes a true safety net for unforeseen `render_tui` failures rather than a routine swallow. The DEBUG-log + plain-text fallback is correct.
- Other call sites of `lerp_color` — none currently leak non-hex inputs (grep + read confirms; documented in the implementation note above). Add validation only if a future caller needs it.

## Risk

- **Schema change for `_normalize_hex`**: returns lowercased, expanded 6-char form. If any other code in the widget depends on case or 3-char shorthand of `_accent_hex` / `_text_hex`, it would change behavior. Verified: only `tick_label` consumes these (`thinking.py:614`), and it passes them to `render_tui` which passes them to `lerp_color` which passes them to `_parse_rgb` which `lstrip("#")` and reads bytes — case-insensitive throughout.
- **Default-fallback change on app-CSS-failure**: the prior `except Exception: pass` left whatever value was previously stored. The new code resets to defaults. Net safer; the prior behavior could mask staleness. Tests assert the new behavior explicitly.

## Cross-references

- Audit: `/home/xush/.hermes/2026-04-28-live-audit-findings-r2.md` §HIGH R2-H1
- Round-1 audit (parent): `/home/xush/.hermes/2026-04-28-live-audit-findings.md`
- Predecessor specs: `2026-04-28-h1-h2-fix-spec.md`, `2026-04-28-audit-followup-spec.md`
- Related code: `hermes_cli/tui/animation.py:101` (`_parse_rgb`), `hermes_cli/stream_effects.py:454` (`render_tui`), `hermes_cli/tui/widgets/thinking.py:241-247` (`tick_label` outer catch).

## Frame impact

None. No `docs/concept.md` clauses touched. No axis-bus, renderer registry, density resolver, feedback contract, or invariant test changes. Frame-frozen-safe (active freeze 2026-04-27 → 2026-05-11).
