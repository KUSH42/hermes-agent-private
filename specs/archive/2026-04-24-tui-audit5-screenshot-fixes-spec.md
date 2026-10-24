# TUI — Audit 5 Screenshot Fixes Spec

**Status:** DRAFT
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** A5-FOOTER-E / A5-BLOCKED-BODY / A5-THINKING-CLIP / A5-ERR-SCROLL / A5-INPUT-STRAY
**Test file:** `tests/tui/test_audit5_screenshot_fixes.py`
**Estimated tests:** 24

---

## Summary

Five bugs surfaced by the 2026-04-24 screenshot of a blocked Bash call:
duplicate `[e]` footer binding, raw result dict leaked as tool body, clipped
`thinking` label, scrollbar on a tiny error block, and a stray `.:` fragment
below the input. All are in the tool-result → footer → chrome rendering path;
each fix is local and independently revertible.

Issue #1 from the audit (DrawbrailleOverlay placement/hiding during stream)
is explicitly **out of scope** for this spec — deferred.

---

## A5-FOOTER-E — Duplicate `[e]` key in error footer

### Problem

On a shell error with stderr, `tool_result_parse.py` emits two actions that
both claim hotkey `e`:

- `_make_copy_err(stderr_tail, raw)` → `Action("copy err", "e", "copy_err", ...)`
  (`tool_result_parse.py:300`)
- `_make_action("edit cmd", "e", "edit_cmd", cmd)`
  (`tool_result_parse.py:438, 453, 530, 676, 742, 757, 777`)

The `ToolPanel` binding table (`tool_panel/_core.py:80–86`) routes lowercase
`e` → `action_copy_err` and uppercase `E` → `action_edit_cmd`. The footer
strip (`tool_panel/_footer.py`) renders the `hotkey` field of each `Action`
as the visible key badge, so the user sees `[e] copy err  [r] retry  [e] edit cmd`
— two `[e]` badges, one unreachable.

```python
# tool_result_parse.py:438 (current)
_make_action("edit cmd", "e", "edit_cmd", cmd),
```

### Fix

Change every `edit_cmd` action's hotkey literal from `"e"` to `"E"` so the
rendered badge matches the real binding. Seven call sites, all in
`tool_result_parse.py` (lines 438, 453, 530, 676, 742, 757, 777).

```python
# tool_result_parse.py (replacement)
_make_action("edit cmd", "E", "edit_cmd", cmd),
```

No change to `_core.py` bindings (already correct). No change to footer
rendering — it already displays whatever `Action.hotkey` contains.

### Tests (4)

- `test_shell_error_edit_cmd_hotkey_is_uppercase_E` — `shell_result_v4` on
  non-zero exit emits action with `hotkey == "E"`
- `test_shell_timeout_edit_cmd_hotkey_is_uppercase_E` — timeout branch
- `test_code_error_edit_cmd_hotkey_is_uppercase_E` — code_result_v4 error path
- `test_footer_renders_no_duplicate_e_on_shell_error` — build a `ResultSummaryV4`
  via `shell_result_v4` with `is_error=True`, walk rendered footer actions,
  assert `Counter(a.hotkey for a in actions)["e"] == 1`

---

## A5-BLOCKED-BODY — Raw result dict leaked as body for blocked/structured tool results

### Problem

When a Bash call is blocked by `tools/approval.py`, the tool returns a dict:
`{"output": "", "exit_code": -1, "error": "BLOCKED: User denied. Do NOT retry.", "status": "blocked"}`.

`_raw_str` (`tool_result_parse.py:276`) falls through to `json.dumps(raw)`
and emits the whole dict as a string. That string becomes `output_raw` on
the `ToolPayload` and is fed to `ShellOutputRenderer.build` (`body_renderers/shell.py:32`),
which line-splits it and renders it verbatim. The header already shows
`✗ exit ?` (because `exit_code == -1` falls through to `code_str = "?"` at
`tool_result_parse.py:444`), so the dict-dump is pure noise.

Affected shape: any dict with keys among `{output, exit_code, error, status}`
passing through `_raw_str` for body purposes.

### Fix

Add a small normalizer used at the **body-content boundary only** (not the
header/chip path, which already surfaces `is_error` and `exit_code`). Two
pieces:

1. New helper in `tool_result_parse.py`:

```python
def _body_text_from_raw(raw) -> str:
    """Return user-facing body text. Dicts with {output, error, status}
    unwrap to the most useful human field; anything else falls through to
    _raw_str."""
    if isinstance(raw, dict):
        status = raw.get("status")
        output = raw.get("output") or ""
        error = raw.get("error") or ""
        if status == "blocked" or (not output and error):
            return str(error)
        if output:
            return str(output)
        if error:
            return str(error)
        # dict with neither output nor error — drop to empty, not dict-dump
        return ""
    return _raw_str(raw)
```

2. Replace the `_raw_str(ctx.complete.raw_result)` call **only in the places
   where the result feeds `output_raw` / body rendering**:
   - `shell_result_v4` line 406 → `_body_text_from_raw(ctx.complete.raw_result)`
   - `code_result_v4` line 495 → same
   - `unknown_result_v4` line 627 → same
   - all other `_raw_str` call sites (copy_body, copy_err payload) stay
     unchanged — copy-to-clipboard still yields the full JSON so the user
     can paste/inspect.

Additionally, in `shell_result_v4` when `raw` dict has `status == "blocked"`,
set the primary to `"✗ blocked"` and remediation to `"user denied"`:

```python
# shell_result_v4, after raw extraction
raw_dict = ctx.complete.raw_result if isinstance(ctx.complete.raw_result, dict) else None
is_blocked = raw_dict is not None and raw_dict.get("status") == "blocked"

if is_blocked:
    chips = (Chip("blocked", "exit", "error", remediation="user denied"),)
    return ResultSummaryV4(
        primary="✗ blocked",
        exit_code=exit_code,
        chips=chips,
        stderr_tail=str(raw_dict.get("error") or ""),
        actions=(
            _make_copy_err(str(raw_dict.get("error") or ""), raw_dict),
        ),
        artifacts=(), is_error=True, error_kind="blocked",
    )
```

Insert the `is_blocked` branch **before** the `is_error and error_kind is None`
exit-code detection block (line 414), so blocked results never masquerade as
timeout/signal.

### Behavior table

| `raw_result` shape                                            | Body shown                         | Header primary  |
|---------------------------------------------------------------|-----------------------------------|-----------------|
| `str`                                                         | text as-is (unchanged)            | `✓ N lines` / `✗ exit N` |
| `{"output": "stdout...", "exit_code": 0}`                     | `"stdout..."`                     | `✓ N lines`     |
| `{"output": "", "error": "oops", "exit_code": 1}`             | `"oops"`                          | `✗ exit 1`      |
| `{"status": "blocked", "error": "BLOCKED: …", "exit_code": -1}` | `"BLOCKED: …"` (one line)         | `✗ blocked`     |
| `{}` (empty dict)                                             | `""` (empty, no dict-dump)        | existing path   |

### Tests (8)

- `test_body_text_from_raw_string_passthrough`
- `test_body_text_from_raw_dict_uses_output_when_present`
- `test_body_text_from_raw_dict_uses_error_when_output_empty`
- `test_body_text_from_raw_blocked_prefers_error`
- `test_body_text_from_raw_empty_dict_returns_empty_string`
- `test_shell_result_v4_blocked_primary_is_blocked` — dict with `status=blocked`
  produces `primary == "✗ blocked"` and chip label `"blocked"`
- `test_shell_result_v4_blocked_body_does_not_contain_json_braces` — feed
  blocked dict, assert `"{" not in body_text`
- `test_shell_result_v4_blocked_copy_err_payload_is_error_message_only` —
  copy_err carries `"BLOCKED: User denied. Do NOT retry."`, not the JSON

---

## A5-THINKING-CLIP — `thinking` label clipped at bottom of chrome

### Problem

In the screenshot the `● thinking` label under `InterruptOverlay`'s
`^C interrupt · Esc dismiss` line is half-visible: the glyph row renders but
descenders and the active-phase underline are cut. Cause: `ThinkingWidget`
composes `_AnimSurface(height=1)` + `_LabelLine(height=1)` inside a Widget
whose DEFAULT_CSS has `height: 2`. When the overlay's `^C / Esc` hint docks
immediately above with no margin, terminal cell rounding clips the label cell
in some font setups (visible on the user's 120-char terminal with a
proportional font fallback).

Relevant CSS: `thinking_widget` rule in `hermes.tcss` (grep for
`ThinkingWidget {`).

### Fix

Two-part:

1. In `hermes.tcss`, bump `ThinkingWidget` height from `2` → `3`, and give
   `_LabelLine` an explicit `height: 1; margin: 0;` so it cannot be squeezed
   when the parent container is under vertical pressure.
2. In `widgets/thinking.py:248` (`class ThinkingWidget`), ensure
   `DEFAULT_CSS` matches:

```css
ThinkingWidget {
    height: 3;
    width: 1fr;
    layout: vertical;
}
ThinkingWidget > _AnimSurface {
    height: 1;
    width: 1fr;
}
ThinkingWidget > _LabelLine {
    height: 1;
    width: 1fr;
    margin: 0;
    padding: 0;
}
```

The extra row becomes a visible breathing row below the label, not clipped
padding. If vertical space is tight the reactive-based `_anim_active` gate
already hides the surface (set by `on_mount`); label remains readable.

### Tests (4)

- `test_thinking_widget_default_css_height_is_three` — parse DEFAULT_CSS,
  assert `height: 3`
- `test_thinking_widget_label_height_one_margin_zero` — introspect CSS
- `test_thinking_widget_mounts_with_three_rows_in_pilot` — mount widget in
  a minimal `App`, assert `widget.region.height >= 3` after one refresh
- `test_thinking_widget_label_visible_when_active` — set mode to
  `thinking`, pilot pause, assert `_LabelLine.renderable` is non-empty

---

## A5-ERR-SCROLL — Scrollbar on error tool block with content ≤ visible height

### Problem

In the screenshot, the blocked-Bash tool body (~4 lines) renders with a
vertical scrollbar on the right edge. The body widget (`CopyableRichLog`
inside `_streaming.py` / `_block.py`) inherits Textual's default
`scrollbar-gutter: stable` when `overflow-y: auto`, so the gutter is
reserved even when unneeded.

### Fix

In `hermes.tcss`, constrain the tool body:

```css
ToolBlock CopyableRichLog {
    scrollbar-gutter: auto;
    overflow-y: auto;
}

ToolBlock.--short-body CopyableRichLog {
    overflow-y: hidden;
}
```

Then in `tool_blocks/_block.py` (or the existing completion update path in
`tool_panel/_completion.py`), after each body refresh, toggle the
`--short-body` class on the `ToolBlock` when the rendered line count is
`<= self.region.height - header_row_count`:

```python
# _block.py  body update path — add at end of _apply_body / equivalent
short = body_line_count <= max(1, self.size.height - 2)
self.set_class(short, "--short-body")
```

Use the existing `body_line_count` already computed for other gating.

### Tests (4)

- `test_tool_block_short_body_class_when_four_lines` — mount ToolBlock with
  4-line body in `App` of height 20, assert class `--short-body` present
- `test_tool_block_not_short_when_body_exceeds_visible` — 40 lines in height
  20, assert class absent
- `test_css_rule_short_body_hides_overflow` — parse hermes.tcss, assert rule
  for `ToolBlock.--short-body CopyableRichLog` includes `overflow-y: hidden`
- `test_short_body_class_updates_on_body_refresh` — add lines after initial
  mount, re-call body update, class toggles off

---

## A5-INPUT-STRAY — Stray `.:` glyph under input chevron

### Problem

Below the `> ` input chevron (nameplate row) the screenshot shows a stray
`.:` at column 1. The `DrawbrailleOverlay` docks with `layer: overlay;
offset: 0 0` relative to screen; when the input row shrinks (nameplate +
HintBar + input-rule above it), the overlay's top-left braille cells bleed
into the row below the chevron. The overlay's `_has_nameplate_check` gate
(`drawbraille_overlay.py:890`) tests only for nameplate presence, not for
whether the overlay actually covers text rows.

### Fix

Add a bottom margin in the overlay's default offset when an input row is
present. Two small changes:

1. In `drawbraille_overlay.py`, in the method that computes render
   geometry (grep for `def _compute_bounds` or `render_region`), subtract
   `3` rows (input-rule + chevron row + input-rule-bottom) from the
   available height when `self.app.query("#input-row")` is non-empty:

```python
def _compute_bounds(self) -> tuple[int, int]:
    # existing ...
    w, h = self.size.width, self.size.height
    if self.app.query("#input-row"):
        h = max(1, h - 3)
    return w, h
```

2. In `hermes.tcss`, add:

```css
DrawbrailleOverlay {
    margin-bottom: 3;
}
```

so the overlay's backing widget itself stops above the input chrome even
before the renderer clamps.

### Tests (4)

- `test_drawbraille_bounds_shrinks_when_input_row_present` — mock overlay
  with `app.query("#input-row")` returning non-empty, assert bounds height
  reduced by 3
- `test_drawbraille_bounds_full_height_without_input_row` — no input row,
  full height returned
- `test_drawbraille_css_has_margin_bottom_three` — parse TCSS
- `test_no_braille_glyph_in_input_row_rows` — integration: mount overlay,
  render, grep the rendered output for braille glyphs in the last 3 rows,
  assert none (targeted, not full pilot)

---

## Implementation order

1. **A5-FOOTER-E** first — smallest diff (7 string replacements), unblocks
   footer assertion tests other issues share.
2. **A5-BLOCKED-BODY** — depends on stable footer tests; largest behavior
   change, touches the canonical result parser.
3. **A5-ERR-SCROLL** — CSS + single line in `_block.py`; independent.
4. **A5-THINKING-CLIP** — CSS-only + DEFAULT_CSS tweak; independent.
5. **A5-INPUT-STRAY** — overlay geometry; do last so visual QA can confirm
   all four earlier fixes in one session.

Each issue is independently mergeable; no cross-dependency in code.

---

## Test file layout

```python
# tests/tui/test_audit5_screenshot_fixes.py

class TestFooterEKeyConflict:        ...  # 4 tests  (A5-FOOTER-E)
class TestBlockedBodyNormalizer:     ...  # 8 tests  (A5-BLOCKED-BODY)
class TestThinkingWidgetClipping:    ...  # 4 tests  (A5-THINKING-CLIP)
class TestToolBlockShortBody:        ...  # 4 tests  (A5-ERR-SCROLL)
class TestDrawbrailleInputMargin:    ...  # 4 tests  (A5-INPUT-STRAY)
# Total: 24 tests
```

All tests use `_FakeInput` / `types.SimpleNamespace` / targeted mocks except
`test_thinking_widget_mounts_with_three_rows_in_pilot` and
`test_no_braille_glyph_in_input_row_rows` which need a mounted `App`
(single-widget harness).
