# Tool Blocks — Browser Tool Header Completeness Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-10
**Branch base:** `feat/textual-migration`
**Addresses:** Screenshot audit 2026-05-10 HIGH-3
**Test file:** `tests/tui/test_browser_tool_headers.py`
**Estimated tests:** 8 in `test_browser_tool_headers.py` + 1 production gate in `test_invariants.py`

**Concept doc:** `docs/concept.md` v3.6 (FROZEN through 2026-05-11). This spec is a **bug-fix to existing clauses** — the concept already requires every tool call to render PHASE × KIND chrome. No new clauses are introduced; v3.6 is unchanged.

---

## Summary

Per `docs/concept.md` v3.6, every tool call MUST render a header line carrying its KIND glyph, name, and PHASE status, regardless of DENSITY. The browser_* family of body renderers (`browser_navigate`, `browser_console`, `browser_snapshot`, `browser_click`, `browser_type`) currently render naked one-liners — no glyph, no status, no header rule — as visible in the 2026-05-10 audit screenshot. This spec mirrors the BASHHDR-1/2 fix pattern: set `render_header=True` explicitly on every browser ToolSpec and add an IL gate that fails CI if any browser tool produces output without a recognizable header.

---

## BTH-1 — Set `render_header=True` explicitly on every browser_* ToolSpec seed entry

### Problem

`hermes_cli/tui/body_renderers/browser_navigate.py` and siblings render the **body** of the tool call; the header is emitted by the tool-block framework via `_header.py:317` (`if not spec.render_header: …`). The browser seed specs in `tool_category.py`'s `_SEED_SPECS` (lines 522-530) inherit the `ToolSpec` default of `render_header=True` but do not state it explicitly. The 2026-05-10 audit screenshot shows `browser_navigate(url="https://www.reuters.com")` as a bare line — the header is missing.

Root cause to confirm during implementation: check whether any caller path between `spec_for()` (`tool_category.py:438`) and `_header.py:317` falls through with a spec that has `render_header=False`, or whether the renderer registry fails to match the tool name and a fallback spec with `render_header=False` is substituted.

### Fix

In `hermes_cli/tui/tool_category.py`, add explicit `render_header=True` to each browser seed spec entry — defense-in-depth identical to the `bash` entry at line 506:

```python
# hermes_cli/tui/tool_category.py  (_SEED_SPECS, browser block)
# Note: _WEB is a module-level alias for ToolCategory.WEB — use either form.
ToolSpec(name="browser_navigate",   category=_WEB, primary_arg="url",  primary_result="status", streaming=False, render_header=True),
ToolSpec(name="browser_click",      category=_WEB, primary_arg=None,   primary_result="done",   streaming=False, render_header=True),
ToolSpec(name="browser_type",       category=_WEB, primary_arg=None,   primary_result="done",   streaming=False, render_header=True),
ToolSpec(name="browser_scroll",     category=_WEB, primary_arg=None,   primary_result="done",   streaming=False, render_header=True),
ToolSpec(name="browser_press",      category=_WEB, primary_arg=None,   primary_result="done",   streaming=False, render_header=True),
ToolSpec(name="browser_back",       category=_WEB, primary_arg=None,   primary_result="status", streaming=False, render_header=True),
ToolSpec(name="browser_snapshot",   category=_WEB, primary_arg=None,   primary_result="status", streaming=False, render_header=True),
ToolSpec(name="browser_get_images", category=_WEB, primary_arg=None,   primary_result="status", streaming=False, render_header=True),
ToolSpec(name="browser_console",    category=_WEB, primary_arg=None,   primary_result="none",   streaming=False, render_header=True),
```

Mirror the BASHHDR-1/2 pattern (project memory: `project_bashhdr_impl.md` — `render_header=True explicit on bash ToolSpec`).

**File to touch:**

- `hermes_cli/tui/tool_category.py` — browser block of `_SEED_SPECS` (lines ~522-530)

Note: `browser_click`, `browser_type`, `browser_scroll`, `browser_press`, `browser_back` have no dedicated renderer file — they are all handled by `BrowserNavigateRenderer` in `browser_navigate.py` via `_ACTION_TOOLS`. The renderer body files for the 3 that do exist are:

- `hermes_cli/tui/body_renderers/browser_navigate.py` — handles nav + action tools
- `hermes_cli/tui/body_renderers/browser_console.py`
- `hermes_cli/tui/body_renderers/browser_snapshot.py`

These body renderer files do NOT define ToolSpec entries; those live only in `tool_category.py`.

### Behavior table

| Tool call | PHASE | DENSITY | Expected header | Expected body |
|---|---|---|---|---|
| `browser_navigate(url=…)` | running | normal | `🌐 browser_navigate · ▶ navigating…` | `→ https://reuters.com` |
| `browser_navigate(url=…)` | done | normal | `🌐 browser_navigate · ✓` | `→ https://reuters.com (200, 1.2s)` |
| `browser_navigate(url=…)` | error | normal | `🌐 browser_navigate · ✗ failed` | error detail |
| `browser_navigate(url=…)` | done | compact | `🌐 browser_navigate ✓ → reuters.com` | (header-only, body folded) |
| `browser_console(level=warn)` | done | normal | `⬛ browser_console · ✓ 3 messages` | message list |

(Glyphs above are illustrative — `🌐` is `BrowserNavigateRenderer.kind_icon`, `⬛` is `BrowserConsoleRenderer.kind_icon`. The WEB category ASCII fallback glyph is `"@"` from `_CATEGORY_DEFAULTS`.)

### Tests (3)

- `test_br_navigate_renderer_emits_header` — render running browser_navigate; assert header line contains the WEB-category glyph and tool name.
- `test_br_console_renderer_emits_header` — same for browser_console.
- `test_br_snapshot_renderer_emits_header` — same for browser_snapshot.

Each test mounts the renderer in isolation (no full app), feeds a synthetic ToolCall with PHASE=running, asserts the rendered Strips include the expected header components. Click/type/scroll/press/back all route through `BrowserNavigateRenderer`; they are covered by a separate parametrized assertion in `TestILBR1Gate` (BTH-2).

---

## BTH-2 — IL gate: every browser_* tool call has a header

### Problem

Without an invariant gate, this regression can slip back. The existing IL gates (IL-1..IL-13, ILTOK-1, etc.) cover general tool-block invariants but do not specifically check the browser family.

### Fix

Add a new gate `ILBR-1` to `tests/tui/test_invariants.py`. The header is rendered by `_header.py` (not by the body renderer), controlled exclusively by `spec.render_header` on the ToolSpec (see `_header.py:317`). The gate therefore checks `TOOL_REGISTRY` directly — no renderer invocation needed:

```python
def test_ilbr_1_all_browser_specs_render_header():
    """ILBR-1: Every browser_* tool in TOOL_REGISTRY must have render_header=True.
    The header (KIND glyph + name + PHASE status) is emitted by _header.py:317
    only when spec.render_header is True.
    """
    from hermes_cli.tui.tool_category import TOOL_REGISTRY
    browser_specs = {name: spec for name, spec in TOOL_REGISTRY.items()
                     if name.startswith("browser_")}
    assert browser_specs, "ILBR-1: No browser_* tools found in TOOL_REGISTRY"
    violations = [name for name, spec in browser_specs.items() if not spec.render_header]
    assert violations == [], (
        f"ILBR-1: browser tools missing render_header=True: {violations}"
    )
```

The gate is added under "bug-fix to existing clauses" interpretation of the concept-doc freeze: the concept already requires headers; this gate enforces existing contract on a previously-uncovered family. No concept-doc edit required.

### Tests (3)

Self-tests of the gate logic (in `TestILBR1Gate` in `test_browser_tool_headers.py`):

- `test_ilbr_1_gate_catches_false_spec` — construct a minimal `ToolSpec(name="browser_x", category=ToolCategory.WEB, ..., render_header=False)`, confirm the gate predicate would flag it.
- `test_ilbr_1_gate_passes_true_spec` — same but `render_header=True`; confirm gate passes.
- `test_ilbr_1_covers_minimum_browser_tools` — assert at least 9 `browser_*` tools exist in `TOOL_REGISTRY` (covering all known seed spec entries).

(Plus the production gate `test_ilbr_1_all_browser_specs_render_header` lives in `tests/tui/test_invariants.py`.)

---

## BTH-3 — Document the `render_header` contract and gate silent overrides

### Problem

`ToolSpec.render_header` defaults to `True` (confirmed at `tool_category.py:121`), but the field has no docstring. Future tool authors may set `render_header=False` without realising they are removing the standard KIND glyph + name + PHASE status line. One existing case already exists: `terminal` at `tool_category.py:505` (`render_header=False, terminal_inline=True`) — this is intentional but currently undocumented inline.

### Fix

In `hermes_cli/tui/tool_category.py`, add an inline comment on the `render_header` field:

```python
render_header: bool = True
# Default True. Set False only when the renderer composes its own equivalent header
# (e.g. terminal_inline=True mode). Any False override must have an adjacent comment.
```

Then ensure the existing `terminal` seed spec entry has an adjacent `# header: terminal_inline renders its own chrome` comment.

### Tests (2)

- `test_toolspec_render_header_default_true` — `ToolSpec(name="x", category=ToolCategory.WEB, primary_arg=None, primary_result="none").render_header is True` (no other args needed; verifies default).
- `test_no_silent_render_header_false_overrides` — source-text scan of `tool_category.py` (regex, not AST — comments are stripped by the parser); any line containing `render_header=False` within the `_SEED_SPECS` block must have an adjacent line (previous or next) containing `# header:`.

---

## Implementation order

1. **BTH-3 first** — add the docstring/comment and `# header:` annotation on `terminal`. No default change needed (already True). Establishes the comment contract before BTH-1 touches the same file.
2. **BTH-1 second** — add explicit `render_header=True` to all browser seed specs in `_SEED_SPECS` (defense in depth + matches BASHHDR pattern).
3. **BTH-2 third** — add the `ILBR-1` gate and smoke tests to `test_invariants.py`.

---

## Test file layout

```python
# tests/tui/test_browser_tool_headers.py

class TestBrowserHeaderRender:        # 3 tests (BTH-1)
class TestILBR1Gate:                  # 3 tests (BTH-2)
class TestRenderHeaderDefault:        # 2 tests (BTH-3)
# Total: 8 tests in this file (+ 1 production gate in test_invariants.py)
```

Plus the IL gate `test_ilbr_1_all_browser_specs_render_header` lives in `tests/tui/test_invariants.py` next to the existing IL gates.

---

## Out of scope

- Changing the BROWSER kind glyph or visual style.
- Adding new browser renderer features (only fixing existing ones).
- v3.7 concept-doc edits.
