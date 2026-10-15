# Approval — Denied-State Marker Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-19
**Branch base:** `feat/textual-migration`
**Addresses:** APV-D / APV-E follow-up — denied tool calls render as blank or "awaiting" rather than as denied. `ClassificationResult` carries no denial signal.
**Test file:** `tests/tui/test_apv_denied_marker.py`
**Estimated tests:** ~14

---

## Summary

When a user denies a tool call via the approval overlay, the tool block
clears `awaiting_user_input` and falls through to whichever renderer was
bound. The renderer has no way to distinguish "denied" from "completed
with empty output" — body is blank or dimmed `output_raw`. Users cannot
tell that *they* denied the tool, only that something is missing.

This spec adds a `denied: bool = False` field to `ToolCallViewState`,
threads it through the approval callback path, and adds a renderer-side
marker ("⊘ Denied by user") that takes precedence over result rendering
for all KINDs.

---

## APV-DM-1 — Add `denied` to ToolCallViewState

### Problem

`ToolCallViewState` (`hermes_cli/tui/services/tools.py:145`) has
`awaiting_user_input` (line 186) but no terminal flag for denial. The
approval callback path (`_write_approval_callback` in the repo-root `cli.py:12536`)
only clears the awaiting flag via `mark_tool_awaiting_approval(id, False)`.

### Fix

- Add `denied: bool = False` to `ToolCallViewState` (NOT in `_AXIS_FIELDS`
  — denial is a presentation-time decoration, not an axis dimension).
- `StreamingToolBlock.set_denied()` sets `denied=True` AND clears
  `awaiting_user_input` atomically.
- `_write_approval_callback` calls `set_denied()` on deny path instead
  of just clearing awaiting.

### Tests (5)

- `test_denied_field_default_false`
- `test_denied_not_in_axis_fields` (invariant gate)
- `test_set_denied_clears_awaiting_atomically`
- `test_approval_callback_deny_path_sets_denied`
- `test_approval_callback_allow_path_leaves_denied_false`

---

## APV-DM-2 — Renderer-side denied marker (precedence over result)

### Problem

Each body renderer has its own `build()` path. There is no single
chokepoint to render "denied" without per-renderer changes.

### Fix

Add a single check at the top of `BodyRenderer.build()` (base class):

```python
if self.view_state and self.view_state.denied:
    return self._render_denied_marker()
```

`_render_denied_marker()` returns a single-line `Text("⊘ Denied by user",
style=fg)` where `fg = self.app.get_css_variables().get("tool-denied-fg", "#ff6b6b")`.
Precedence: `denied > awaiting > normal result`. Subclasses do not override.

**Skin token declaration:** Add to `COMPONENT_VAR_DEFAULTS` in
`hermes_cli/tui/theme_manager.py`:
```python
"tool-denied-fg": VarSpec(default="#ff6b6b", optional_in_skin=True, description="Denied tool call marker foreground color", category="tool"),
```
Access at render time via `app.get_css_variables().get("tool-denied-fg", "#ff6b6b")`.
Do NOT use `SkinColors` attributes or a `skin.token()` method — neither exists.

### Tests (5)

- `test_denied_marker_precedence_over_awaiting`
- `test_denied_marker_precedence_over_result`
- `test_denied_marker_uses_skin_token`
- `test_file_renderer_denied_marker` (subclass coverage)
- `test_browser_renderer_denied_marker`

---

## APV-DM-3 — DSR glyph for denied phase

### Problem

`docs/concept.md` DSR-3a covers expand/collapse glyph orientation but
has no glyph for the denied phase. Header currently shows ✓ or ✗
inconsistently.

### Fix

Add to DSR (concept doc edit — concept freeze lifted 2026-05-11, spec
lands after): denied phase uses ⊘ in tool header, dim color.
`ToolHeader.set_denied_mode()` sets both glyph and color.

If freeze still active at implementation time, ship code without doc
edit and file the concept addition as a follow-up.

### Tests (3)

- `test_tool_header_denied_glyph_is_circle_slash`
- `test_tool_header_denied_glyph_is_dim`
- `test_tool_header_set_denied_mode_idempotent`

Note: concept doc freeze lifted 2026-05-11. APV-DM-3 concept-doc edit
lands in the same commit; no skip guard needed.

---

## Out of scope

- Retry-after-deny policy — see `spec_denial_retry_policy.md`.
- Per-renderer custom denied displays (e.g. FileRenderer showing the
  proposed diff with strikethrough). Future polish.
- Audit-log integration (recording who denied when). Separate concern.

---

## Implementation order

1. APV-DM-1 first — data model.
2. APV-DM-2 — renderer chokepoint. Visible behaviour change lands here.
3. APV-DM-3 last — concept-doc edit gated on freeze status.
