# TUI Tool Call UX — Pass 3 Implementation Spec

**Status:** Draft v1 — spec verified correct, ready to implement  
**Branch:** `feat/textual-migration`  
**Review source:** `tui-tool-ux-pass3-spec.md`  
**Tests targeted:** ~24  
**Do not implement until fix-review loop passes with 0 issues.**

Issues verified against live code; 4 review items downgraded (elapsed time,
ToolGroup badge, dual-collapsed-state, diff-bg stale) — already implemented or
accepted limitations. Remaining 11 confirmed bugs below.

---

## §1. P0-A — Register MCP BodyRenderer

**File:** `hermes_cli/tui/body_renderer.py`  
**Problem:** `_build_renderers()` (line 437) has no `ToolCategory.MCP` entry.
`BodyPane.__init__` swallows the resulting `KeyError`; `self._renderer = None` for
all MCP tools. Any code path that calls `renderer.finalize()` or
`renderer.render_stream_line()` silently does nothing.

**Fix:**

1. Add `MCPBodyRenderer` class after `TextRenderer` (after line 430, before `_build_renderers` at line 437):

```python
class MCPBodyRenderer(BodyRenderer):
    """MCP tool body — stream ANSI passthrough; finalize extracts text content."""

    def render_stream_line(self, raw: str, plain: str) -> "ConsoleRenderable":
        return Text.from_ansi(raw)

    def finalize(self, all_plain: list[str], **kwargs: object) -> "ConsoleRenderable | None":
        import json
        joined = "\n".join(all_plain)
        try:
            obj = json.loads(joined)
            items = obj.get("content", []) if isinstance(obj, dict) else []
            texts = [
                i["text"] for i in items
                if isinstance(i, dict) and i.get("type") == "text" and "text" in i
            ]
            if texts:
                return Text("\n\n".join(texts))
        except (json.JSONDecodeError, TypeError, KeyError):
            pass
        return None   # no rewrite — keep as-is
```

2. Add `ToolCategory.MCP: MCPBodyRenderer` to `_build_renderers()` (line 437, after the `AGENT` entry at line 445).

### Tests (3)

- `test_mcp_body_renderer_registered` — `BodyRenderer.for_category(ToolCategory.MCP)` returns non-None without raising
- `test_mcp_finalize_extracts_text_content` — JSON with `content=[{"type":"text","text":"hi"}]` → `Text("hi")`
- `test_mcp_finalize_non_json_returns_none` — plain string → returns `None`

---

## §2. P0-B — Footer retry action

**Files:** `hermes_cli/tui/tool_panel.py`  
**Problem:** `_IMPLEMENTED_ACTIONS` (line 30) excludes `"retry"`.
`action_retry()` is not defined on `ToolPanel`. The `[r] retry` button is generated
by `tool_result_parse.py` (lines 406, 420, 474, 632, 647, 667, 773) but silently
dropped in `FooterPane.update_summary_v4()`. `HermesApp._initiate_retry()` already
exists and restores the last user message into the input for re-submission.

**Fix:**

1. Add `"retry"` to `_IMPLEMENTED_ACTIONS` (line 31):
```python
_IMPLEMENTED_ACTIONS: frozenset[str] = frozenset({
    "copy_body", "open_first", "copy_err", "copy_paths", "retry",
})
```

2. Add `action_retry()` to `ToolPanel` (after `action_copy_paths` which ends at line 465, before the `watch_has_focus` comment at line 467):
```python
def action_retry(self) -> None:
    rs = self._result_summary_v4
    if rs is None or not rs.is_error:
        return
    try:
        self.app._initiate_retry()
    except Exception:
        self._flash_header("retry failed")
```

3. Add `Binding("r", "retry", "Retry", show=False)` to `ToolPanel.BINDINGS` (line 223).

4. `_build_hint_text()` (line 479): add retry hint when result is error:
```python
rs = self._result_summary_v4
if rs is not None and rs.is_error:
    t.append("r", style="bold"); t.append(" retry  ", style="dim")
```
(Place before the `c copy` line so recovery actions cluster at the front.)

### Tests (4)

- `test_retry_in_implemented_actions` — `"retry" in _IMPLEMENTED_ACTIONS`
- `test_retry_chip_shown_when_is_error` — FooterPane with `is_error=True` result → `[r]` chip rendered
- `test_retry_chip_hidden_when_no_error` — `is_error=False` → no `[r]` chip
- `test_action_retry_calls_initiate_retry` — mock `app._initiate_retry`; call `action_retry()` → called once

---

## §3. P0-C — Use `_label_rich` in ToolHeader for execute_code

**Files:** `hermes_cli/tui/tool_blocks.py` → `ToolHeader._render_v4()`  
**Problem:** `_label_rich: Text | None = None` (line 332) is set from
`execute_code_block.py` at lines 222 and 285. `_render_v4()` (line 382) calls
`header_label_v4()` with `self._label` (plain string) only — `_label_rich` is
never read. ECB headers are always plain italic text.

**Fix:** In `_render_v4()` (lines 382–490, around line 475 where `label_text` is assembled via `header_label_v4`),
check `_label_rich` and substitute, truncated to `available` cells:

```python
if self._label_rich is not None:
    # Syntax-highlighted label from execute_code — truncate to available width
    label_text = self._label_rich
    if label_text.cell_len > available:
        label_text = label_text.divide([available])[0]
        label_text.append("…", style="dim")
else:
    label_text = header_label_v4(
        spec, self._header_args or {}, self._label,
        self._full_path, available,
        accent_color=getattr(self, "_focused_gutter_color", ""),
    )
```

The `label_text` variable is used immediately after in `t.append_text(label_text)` —
no other callers need changing.

### Tests (2)

- `test_label_rich_used_when_set` — ToolHeader with `_label_rich = Text("import yaml", style="green")`; `_render_v4()` output contains "import yaml"
- `test_label_rich_truncated_to_available_width` — `_label_rich` of 60 cells at `available=20` → output cell_len ≤ 21 (20 + "…")

---

## §4. P1-A — Preserve ANSI on OmissionBar re-render

**File:** `hermes_cli/tui/tool_blocks.py`  
**Problem:** `rerender_window()` (line 1345) writes `Text(plain)` — plain text,
no ANSI. `_all_plain: list[str]` stores clipboard-safe stripped text. Coloured
shell output, diff lines, and syntax-highlighted content lose all markup on any
OmissionBar navigation.

**Fix:** Add a parallel `_all_rich: list[Text]` list. `append_line()` stores
both. `rerender_window()` reads from `_all_rich`.

1. `StreamingToolBlock.__init__` (line ~1027): add `self._all_rich: list[Text] = []`

2. `StreamingToolBlock.append_line(self, raw: str)` (line 1090). `plain` is already computed
   at line 1098 via `plain = _strip_ansi(raw)`. After `self._all_plain.append(plain)` (line 1103), add:
   ```python
   self._all_rich.append(Text.from_ansi(raw))
   ```

3. `rerender_window()` (line 1345–1355): replace `Text(plain)` with `_all_rich`:
   ```python
   for rich_line, plain in zip(self._all_rich[start:end], self._all_plain[start:end]):
       log.write_with_source(rich_line, plain)
   ```

4. `reveal_lines()` (lines 1363–1365) and `collapse_to()` (lines 1374–1377) —
   same swap: iterate `zip(self._all_rich[start:end], self._all_plain[start:end])`.

5. `copy_content()` stays unchanged (reads `_all_plain` — correct for clipboard).

**Memory note:** `Text` objects are heavier than `str`. The visible cap means at
most `_VISIBLE_CAP + overflow` are ever accumulated per block. Acceptable.

**`ToolBlock`** (static, non-streaming) uses `_lines: list[Text]` and `_plain_lines: list[str]` — already has the dual structure. No change needed.

**`WriteFileBlock`** — no `append_line` override found; inherits from `StreamingToolBlock`. No separate change needed.

### Tests (4)

- `test_all_rich_appended_on_append_line` — after `append_line("\\x1b[32mhi\\x1b[0m", "hi")`, `_all_rich[0]` is a `Text` with a green span
- `test_rerender_preserves_ansi` — append coloured line, trigger rerender, query log content → retains style
- `test_all_rich_length_matches_all_plain` — after N appends, `len(_all_rich) == len(_all_plain)`
- `test_copy_content_uses_plain` — `copy_content()` returns `_all_plain` joined, no ANSI escapes

---

## §5. P1-B — Top OmissionBar for ExecuteCodeBlock

**File:** `hermes_cli/tui/execute_code_block.py`  
**Problem:** `StreamingToolBlock.on_mount()` (tool_blocks.py line 1067) skips bar
mounting for ECB because `self._body` (a `ToolBodyContainer`) is not yet mounted
— `ExecuteCodeBlock` yields `ExecuteCodeBody` instead. Only a bottom bar is lazily
mounted in `_flush_pending()` (line 341). Users can't scroll up past the cap in
`OutputSection`.

**Fix:** Mount both omission bars in `ExecuteCodeBlock._apply_execute_mount_overrides()`
(runs via `call_after_refresh` after full mount). By that point, `OutputSection`
is in the DOM.

In `_apply_execute_mount_overrides()` (find the method in execute_code_block.py),
after body override setup:

```python
# Mount dual omission bars on OutputSection (mirrors StreamingToolBlock.on_mount)
# OmissionBar already imported at top of execute_code_block.py (line 24)
output_section = self.query_one(OutputSection)
rl = output_section.query_one(CopyableRichLog)
top_bar = OmissionBar(
    parent_block=self, position="top", classes="--omission-bar-top"
)
bot_bar = OmissionBar(
    parent_block=self, position="bottom", classes="--omission-bar-bottom"
)
# Top bar must be before the RichLog; bottom bar appends after (default)
output_section.mount(top_bar, before=rl)
output_section.mount(bot_bar)
self._omission_bar_top = top_bar
self._omission_bar_top_mounted = True
self._omission_bar_bottom = bot_bar
self._omission_bar_bottom_mounted = True
```

Remove the lazy bottom-bar mount from `_flush_pending()` (the
`elif not self._omission_bar_bottom_mounted:` block at lines 340–347) — it is
now always pre-mounted.

### Tests (3)

- `test_ecb_mounts_top_omission_bar` — after mount, `_omission_bar_top_mounted == True`
- `test_ecb_mounts_bottom_omission_bar` — `_omission_bar_bottom_mounted == True`
- `test_ecb_top_bar_shown_after_cap` — simulate >200 stdout lines; top bar `display != "none"`

---

## §6. P1-C — Fix FILE microcopy `N/?` denominators

**File:** `hermes_cli/tui/streaming_microcopy.py`  
**Problem:** FILE branch formats `▸ {received}/{total} lines · {kb}/{total_kb}`.
`StreamingState.total_lines` and `total_bytes` default to `None` and are never set
anywhere. User always sees `▸ 47/? lines · 12kB/?`.

**Fix (simpler, honest):** Remove denominators from FILE template.

In `microcopy_line()` (line 49), FILE branch starting at **line 58**
(`if spec.primary_result in ("lines", "bytes"):`):

```python
# Before (live code, lines 60-63)
total_str = str(state.total_lines) if state.total_lines is not None else "?"
total_kb = _kb(state.total_bytes) if state.total_bytes is not None else "?"
return f"▸ {state.lines_received}/{total_str} lines · {_kb(state.bytes_received)}/{total_kb}"

# After — drop denominators
return f"▸ {state.lines_received} lines · {_kb(state.bytes_received)}"
```

Lines 60–63 (the 3-line `total_str`/`total_kb`/`return`) are replaced with
the single `return` above. The second FILE path (`return f"▸ ... lines written"`)
at line 66 is already clean — no change needed there.

### Tests (2)

- `test_file_microcopy_no_question_marks` — `microcopy_line(file_spec, state)` with defaults → no `?` in result
- `test_file_microcopy_format` — `lines_received=47, bytes_received=12288` → `"▸ 47 lines · 12kB"`

---

## §7. P1-D — Clear MCP microcopy on completion

**File:** `hermes_cli/tui/tool_blocks.py`  
**Problem:** `_clear_microcopy_on_complete()` (line 1175) has explicit guard:
```python
if spec.category == ToolCategory.MCP:
    return  # MCP provenance line persists
```
Every completed MCP block permanently shows `▸ mcp · {server} server` — reads as
still-running. MCP provenance is already in the footer via `mcp-source` chip.

**Fix:** Delete the guard (lines 1183–1184). MCP microcopy clears the same as
all other categories.

```python
def _clear_microcopy_on_complete(self) -> None:
    mc = self._microcopy_widget
    if mc is None:
        return
    mc.remove_class("--active")
    mc.update("")
```

### Tests (2)

- `test_mcp_microcopy_cleared_on_complete` — MCP block `_clear_microcopy_on_complete()` → microcopy text is `""`
- `test_non_mcp_microcopy_still_cleared` — SHELL block same call → still clears (regression guard)

---

## §8. P2-A — Rename `[↑cap]` to `[reset]`

**File:** `hermes_cli/tui/tool_blocks.py` → `OmissionBar.compose()` (starts line 923; `[↑cap]` button at line 931)  
**Problem:** `Button("[↑cap]", classes="--ob-cap")` is opaque. Users don't know
what "cap" means. `[reset]` communicates "back to default view."

**Fix:** Change the button label at line 931:
```python
# Before (line 931)
yield Button("[↑cap]", classes="--ob-cap")
# After
yield Button("[reset]", classes="--ob-cap")
```

No other changes — `on_button_pressed` matches on CSS class `"--ob-cap"` in the
`classes` set, not on label text.

### Tests (1)

- `test_omission_bar_bottom_has_reset_button` — bottom OmissionBar compose → button with label `"[reset]"` present; no button with label `"[↑cap]"`

---

## §9. P2-C — Remove dead `--flash-complete` CSS

**File:** `hermes_cli/tui/hermes.tcss`  
**Problem:** `ToolHeader.--flash-complete { background: $success 18%; }` (line 310)
is never applied. `flash_complete()` delegates to `flash_success()` which applies
`--flash-success`, a different class. Dead CSS rule.

**Fix:** Delete the `--flash-complete` block from `hermes.tcss`. Three lines.

### Tests (1)

- `test_flash_complete_class_not_in_tcss` — read `hermes.tcss` content; assert `"--flash-complete"` not present

---

## §10. P2-E — Replace emoji artifact icons with ASCII fallbacks

**File:** `hermes_cli/tui/tool_panel.py` (line 156)  
**Problem:** `📎`, `🔗`, `🖼` are multi-codepoint emoji — double-width or broken
in most terminal fonts. Rest of UI uses single-cell characters.

**Fix:** Follow the established `auto`/`nerdfont` → nerd-font, `emoji` → emoji,
`ascii` → brackets pattern via `get_tool_icon_mode()` from `agent.display`:

```python
from agent.display import get_tool_icon_mode as _gim
_mode = _gim()
if _mode in ("auto", "nerdfont"):
    _ARTIFACT_ICONS = {"file": "\uf15b", "url": "\uf0c1", "image": "\uf03e"}
elif _mode == "emoji":
    _ARTIFACT_ICONS = {"file": "📎", "url": "🔗", "image": "🖼"}
else:  # ascii
    _ARTIFACT_ICONS = {"file": "[F]", "url": "[L]", "image": "[I]"}
icon = _ARTIFACT_ICONS.get(artifact.kind, "[?]")
```

Nerd-font glyphs used: `\uf15b` (nf-fa-file), `\uf0c1` (nf-fa-link),
`\uf03e` (nf-fa-image) — all single-cell, widely available in Nerd Fonts v2+.

### Tests (3)

- `test_artifact_icons_nerdfont_mode` — mode="nerdfont" → file icon is `"\uf15b"`, no emoji
- `test_artifact_icons_emoji_mode` — mode="emoji" → file icon is `"📎"`
- `test_artifact_icons_ascii_mode` — mode="ascii" → file icon is `"[F]"`, no multi-byte chars

---

## §11. P2-F — `collapse_lines` feedback at minimum window

**File:** `hermes_cli/tui/tool_panel.py` → `action_collapse_lines()` (line 518)  
**Problem:** When `visible_start=0` and `visible_end=_VISIBLE_CAP` (default),
`rerender_window(max(0,-50), max(200,150))` = `rerender_window(0,200)` — no change.
`-` key appears dead.

**Fix:** Add a no-op guard with flash feedback:
```python
def action_collapse_lines(self) -> None:
    bar = self._get_omission_bar()
    if bar is None:
        return
    from hermes_cli.tui.tool_blocks import _PAGE_SIZE, _VISIBLE_CAP
    new_start = max(0, bar._visible_start - _PAGE_SIZE)
    new_end   = max(_VISIBLE_CAP, bar._visible_end - _PAGE_SIZE)
    if new_start == bar._visible_start and new_end == bar._visible_end:
        # Already at minimum window — flash to indicate no-op
        self._flash_header("at minimum")
        return
    bar._parent_block.rerender_window(new_start, new_end)
```

### Tests (1)

- `test_collapse_at_minimum_flashes_no_op` — block at default window, call `action_collapse_lines()` → `_flash_header` called with `"at minimum"`, `rerender_window` not called

---

## §12. Test file locations

| Section | Test file |
|---------|-----------|
| §1 MCP renderer | `tests/tui/test_body_renderer.py` (new or existing) |
| §2 Footer retry | `tests/tui/test_tool_panel.py` |
| §3 _label_rich | `tests/tui/test_tool_blocks.py` |
| §4 ANSI preservation | `tests/tui/test_tool_blocks.py` |
| §5 ECB top OmissionBar | `tests/tui/test_tool_blocks.py` or `test_streaming_tool_block.py` |
| §6 FILE microcopy | `tests/tui/test_tool_blocks.py` (or new `test_microcopy.py`) |
| §7 MCP microcopy clear | `tests/tui/test_tool_blocks.py` |
| §8 `[reset]` label | `tests/tui/test_omission_bar.py` |
| §9 Dead CSS | `tests/tui/test_tool_blocks.py` (file content assertion) |
| §10 Artifact icons | `tests/tui/test_tool_panel.py` |
| §11 Collapse no-op | `tests/tui/test_tool_panel.py` |

**Total tests targeted: ~24**

---

## §13. Implementation order

1. §6 (microcopy `N/?`) — 3 lines, zero risk  
2. §7 (MCP microcopy) — 3 lines, zero risk  
3. §9 (dead CSS) — 3 lines, zero risk  
4. §8 (`[reset]` label) — 1 line  
5. §10 (artifact icons) — 1 line  
6. §11 (collapse no-op flash) — 10 lines  
7. §1 (MCP renderer) — new class, isolated  
8. §3 (_label_rich in header) — targeted, high visibility  
9. §2 (footer retry) — adds `action_retry()` and binding  
10. §4 (ANSI preservation) — `_all_rich` list, moderate scope  
11. §5 (ECB top bar) — mount path change, moderate risk  
