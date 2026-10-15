# TUI Design 05 — CSS And Responsive Polish Spec

**Status:** DRAFT
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** CSS-1, CSS-2, RESPONSIVE-1
**Test file:** `tests/tui/test_css_responsive_polish.py`
**Estimated tests:** 5

---

## Summary

Clean up visual-system polish after higher-risk interaction and motion fixes: remove unsupported TCSS `opacity`, move MCP accent color into declared skin variables, and clamp drawbraille overlay size on narrow terminals.

---

## CSS-1 — TCSS uses unsupported `opacity` for meaningful states

### Problem

`hermes_cli/tui/hermes.tcss` uses `opacity:` in several meaningful UI states:

```css
ToolBodyContainer .--microcopy.--secondary-args { opacity: 0.6; }
WriteFileBlock .--wfb-writing-hint { opacity: 0.5; }
MessagePanel.--entering { opacity: 0.0; }
ReasoningPanel StreamingCodeBlock { opacity: 0.7; }
PlanPanel _NextSection { opacity: 0.8; }
ThinkingWidget.--fading { opacity: 0.0; }
ThinkingWidget.--reserved { opacity: 0; }
StatusBar.--streaming { opacity: 0.55; }
HintBar.--streaming { opacity: 0.55; }
```

Textual 8.2.3 does not support `opacity`, so these states do not render as designed.

### Fix

Replace opacity with supported color/background alpha or structural class behavior:

```css
ToolBodyContainer .--microcopy.--secondary-args {
    color: $text-muted 60%;
}

WriteFileBlock .--wfb-writing-hint {
    color: $text-muted 50%;
}

ReasoningPanel StreamingCodeBlock {
    color: $text-muted 70%;
    border: round $surface-darken-2;
}

PlanPanel _NextSection {
    color: $plan-pending-fg 80%;
}

StatusBar.--streaming,
HintBar.--streaming {
    color: $text-muted 55%;
}
```

For `ThinkingWidget.--reserved`, keep the height reservation but render blank/static content rather than relying on invisibility. For `MessagePanel.--entering` and `ThinkingWidget.--fading`, remove unsupported fade rules or replace with supported color/background transitions if still needed.

### Tests (2)

- `test_tcss_does_not_use_unsupported_opacity` — scan `hermes.tcss` and assert `opacity:` is absent.
- `test_streaming_bar_rules_use_color_alpha` — assert streaming StatusBar/HintBar rules use `color: $text-muted 55%`.

---

## CSS-2 — MCP category accent is hardcoded outside skin system

### Problem

`hermes_cli/tui/hermes.tcss:L754-L763` hardcodes MCP accent purple:

```css
ToolPanel.category-mcp.tool-panel--accent { border-left: vkey #9b59b6 80%; }
```

This bypasses the skin system and remains purple in monochrome or high-contrast skins.

### Fix

Declare a parse-time TCSS variable near the other tool variables:

```css
$tool-mcp-accent: #9b59b6;
```

Use it in the MCP selector:

```css
ToolPanel.category-mcp.tool-panel--accent { border-left: vkey $tool-mcp-accent 80%; }
```

If runtime skin overrides should control it, also add `tool-mcp-accent` to `COMPONENT_VAR_DEFAULTS` in `hermes_cli/tui/theme_manager.py`. TCSS custom vars must exist at parse time.

### Tests (2)

- `test_mcp_tool_accent_uses_declared_variable` — assert `hermes.tcss` declares `$tool-mcp-accent` and the MCP selector references it.
- `test_theme_manager_declares_tool_mcp_accent` — if adding runtime override support, assert `COMPONENT_VAR_DEFAULTS["tool-mcp-accent"] == "#9b59b6"`.

---

## RESPONSIVE-1 — Drawbraille medium/large overlays can exceed narrow terminal width

### Problem

`hermes_cli/tui/drawbraille_overlay.py:L1098-L1158` picks fixed overlay sizes:

```python
sizes = {
    "small":  (30, 8),
    "medium": (50, 14),
    "large":  (70, 20),
}
w, h = sizes.get(self.size_name, sizes["medium"])
self.styles.width = w
self.styles.height = h
```

On terminals narrower than the configured overlay, `_clamp_offset()` moves the overlay but does not shrink it. The overlay can crop or cover content instead of gracefully fitting.

### Fix

Clamp width and height before applying styles:

```python
max_w = max(1, tw - 2 * margin)
max_h = max(1, th - top_safe - bottom_safe)
w = min(w, max_w)
h = min(h, max_h)
self.styles.width = w
self.styles.height = h
self._set_anim_param_cells(w, h)
```

Apply the same clamp to non-rail named anchor and custom-position paths. Rail modes already derive width/height from terminal dimensions and do not need this exact clamp.

### Tests (1)

- `test_drawbraille_overlay_clamps_size_to_terminal` — set app size to 40 columns with margin 2, configure horizontal medium, call `_apply_layout()`, and assert width is at most 36.

---

## Implementation order

1. CSS-1 first — removes unsupported TCSS globally and may affect tests from earlier specs if left unresolved.
2. CSS-2 second — low-risk skin variable cleanup after opacity removal.
3. RESPONSIVE-1 third — Python layout clamp is independent but should be verified after visual CSS cleanup.

---

## Test file layout

```python
# tests/tui/test_css_responsive_polish.py

class TestUnsupportedOpacityRemoval: ... # 2 tests
class TestToolMcpAccentVariable: ...     # 2 tests
class TestDrawbrailleResponsiveClamp: ...# 1 test
# Total: 5 tests
```

Use text scans for TCSS guarantees and focused widget tests for drawbraille layout. Do not run the full TUI suite.
