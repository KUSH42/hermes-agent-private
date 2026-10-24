# Tool UX Audit — Pass 8 Spec

**Draft 1 · 2026-04-21**

---

## Background

Pass 8 is the eighth systematic audit of the tool call display system. Passes 1–7 fixed 100+ issues. This pass focuses on the remaining subtler bugs verified directly in the live code.

**Branch:** `feat/tool-ux-audit-pass8` off `main`

**Codebase snapshot (key anchors verified in source):**
- `ToolPanel.BINDINGS` contains two `"question_mark"` entries (lines 425, 428) — one for `show_help`, one for `show_context_menu` — the second silently shadows the first in Textual
- `FooterPane.on_button_pressed` artifact chip open swallows all exceptions (lines 341–349) — no user feedback on failure
- `microcopy_line` CODE category has no rate_bps branch (line 122) — SHELL and FILE show rate, CODE does not
- `OmissionBar.compose()` calls `_reset_label()` once at compose time (line 1490) — not updated when skin/icon mode changes
- `_build_hint_text` does not check if tail-follow is relevant when showing `f` hint — the `f` key is never shown in hints but the feature exists
- `GroupHeader.render()` doesn't show error count numerically — only CSS class color change signals error state
- `ToolBlock._render_body()` word-diff pending_removed flush logic runs before the `pending_removed is not None` check in the "context" diff line path — already correct, but trailing pending_removed after the loop is correctly flushed
- `action_copy_err` checks `rs.stderr_tail` (line 813) but the copy_err Action is often set even when `stderr_tail=""` — the copy_err payload comes from `_last_line_v4` of raw result
- `ToolsScreen` filter-row escape handling only fires on `on_key`, not when `action_dismiss_overlay` (Esc) fires — filter could remain open if dismiss is triggered without key capture
- `watch_collapsed` in `ToolPanel` correctly handles the `B3` artifact reset but the `_rebuild_chips()` call may fire before `_footer_pane` is mounted

20 items identified. Organized into 4 phases (A–D, 5 items each).

---

## Phase A — Binding conflicts & keyboard gaps (5 items)

### A1 — Duplicate `question_mark` binding shadows `show_help`

**Problem:**
In `ToolPanel.BINDINGS` (lines 425 and 428), `"question_mark"` is bound to both `show_help` and `show_context_menu`. In Textual 8.x, when two bindings share the same key in the same widget, the second one wins. The `show_help` action (which opens `ToolPanelHelpOverlay`) is therefore unreachable via keyboard. Users can't open the key reference overlay.

**Root cause:**
Pass 7 added `Binding("question_mark", "show_context_menu", ...)` without removing the earlier `show_help` binding. Both exist side-by-side.

**Fix:**
Remove the `show_help` binding from `BINDINGS`. The `?` key exclusively triggers `show_context_menu`. Move the help overlay logic into `action_show_context_menu` as a fallback when context menu items list is empty (i.e., header has no path or command). This consolidates `?` as the single contextual action key.

Alternatively, rebind `show_help` to `shift+question_mark` (`?` in shifted context = `S-?`). But Textual does not support `shift+question_mark` as a key name — use `f1` instead for help.

**Chosen fix:** Rebind `show_help` to `"f1"` and keep `"question_mark"` for `show_context_menu`. Update hint text in `_build_hint_text`: replace `?` label with `?` (unchanged visually, but now context menu only). Add `f1` to hint hints list as `"F1"  " "  "help  "` in non-narrow mode.

**Touch:**
- `tool_panel.py` § `ToolPanel.BINDINGS` — remove duplicate `question_mark` → `show_help`; add `Binding("f1", "show_help", "Help", show=False)`
- `tool_panel.py` § `ToolPanel._build_hint_text()` — add `f1` hint in non-narrow mode

---

### A2 — `f` (tail-follow) key never shown in hints

**Problem:**
`action_toggle_tail_follow` is bound to `"f"` and works correctly during streaming (A2 from pass 7 provides feedback on completed tools). However, `_build_hint_text()` never includes `"f"  " "  "tail  "` in the hints list — even during active streaming. Users can't discover the tail-follow toggle.

**Root cause:**
`_build_hint_text` was not updated when `f` binding was added. The hint row only shows when the panel is focused, and focused panels are usually completed. But some users focus during streaming to monitor output.

**Fix:**
In `_build_hint_text()`, detect if the block is actively streaming:
```python
_block_streaming = (
    hasattr(self._block, "_completed") and
    not self._block._completed
)
```
When `_block_streaming` and not narrow, prepend `("f", " ", "tail  ")` to hints (before `c`). This gives discoverability only when the action is functional.

**Touch:**
- `tool_panel.py` § `ToolPanel._build_hint_text()` — add streaming check + `f` tail hint

---

### A3 — `action_copy_err` silently does nothing when no `stderr_tail`

**Problem:**
`action_copy_err` (key `e`) checks `if rs is None or not rs.stderr_tail: return` (line 813). But in several parsers (e.g., `shell_result_v4` when `is_error=True`), the `copy_err` Action payload is `_last_line_v4(raw)` — extracted from raw output — while `stderr_tail` uses `_last_n_chars_v4(raw)`. These can differ. More critically, when `stderr_tail` is empty but the tool errored, the `e` hint is suppressed in `_build_hint_text` (line 1131: `if rs.stderr_tail: hints.append(...)`) and `action_copy_err` also silently returns.

The `copy_err` action from the footer footer IS shown when `is_error=True` but this is not reflected in the keyboard path.

**Root cause:**
`action_copy_err` guards on `rs.stderr_tail` but should guard on whether any `copy_err` action has a payload. The footer correctly renders the `[e] copy err` action from `summary.actions` regardless of `stderr_tail`.

**Fix:**
In `action_copy_err`, also check the `copy_err` Action payload as fallback:
```python
def action_copy_err(self) -> None:
    rs = self._result_summary_v4
    if rs is None:
        return
    payload = rs.stderr_tail
    if not payload:
        # Fallback: check copy_err action payload
        for action in (rs.actions or ()):
            if action.kind == "copy_err" and action.payload:
                payload = action.payload
                break
    if not payload:
        return
    self.app._copy_text_with_hint(payload)
    self._flash_header("copied stderr")
```

Also fix `_build_hint_text` to show `e` hint when either `stderr_tail` is non-empty OR there is a `copy_err` action with payload:
```python
has_copy_err = (
    rs.stderr_tail or
    any(a.kind == "copy_err" and a.payload for a in (rs.actions or ()))
)
if has_copy_err:
    hints.append(("e", " ", "stderr  "))
```

**Touch:**
- `tool_panel.py` § `ToolPanel.action_copy_err()` — add fallback to copy_err action payload
- `tool_panel.py` § `ToolPanel._build_hint_text()` — check copy_err action payload for hint visibility

---

### A4 — `ToolsScreen` Esc dismissal doesn't clear filter

**Problem:**
`ToolsScreen.on_key` handles `escape` to hide the filter input (lines 471–479). But `Binding("escape", "action_dismiss_overlay", ...)` has `priority=True` (line 282). When Esc is pressed with the filter visible, Textual prioritizes the binding over `on_key`, causing `action_dismiss_overlay` to fire — which pops the screen — without running the filter-clear code path. If there's a visible filter, it stays set for next open (state in the closed screen is discarded, but the filter Input may leave focus issues in the parent screen).

Additionally, `action_dismiss_overlay` pops the screen without clearing `fi.value = ""`, so if the same `ToolsScreen` instance is reused (it isn't — new instance per push), the filter persists. However, the real bug is that `on_key` for `escape` is never fired because the priority binding fires first.

**Root cause:**
`priority=True` on the dismiss binding pre-empts `on_key`. The filter-clear path is unreachable from keyboard Esc when filter is shown.

**Fix:**
Remove the `on_key` escape handler for filter. Instead, handle filter clearing inside `action_dismiss_overlay`:
```python
async def action_dismiss_overlay(self) -> None:
    # Clear filter state before dismissal
    try:
        fi = self.query_one("#filter-input", Input)
        fi.display = False
        fi.value = ""
        self._filter_text = ""
    except Exception:
        pass
    self.app.pop_screen()
```
Remove the duplicate `escape` handling from `on_key` (keep `on_key` for other keys).

**Touch:**
- `tools_overlay.py` § `ToolsScreen.action_dismiss_overlay()` — add filter cleanup before pop
- `tools_overlay.py` § `ToolsScreen.on_key()` — remove escape-handling block (no longer needed)

---

### A5 — `OmissionBar` reset button label stale after skin reload

**Problem:**
`OmissionBar.compose()` calls `self._reset_label()` at compose time to get the icon-mode-aware label for the reset button (line 1490). This label is set once and never updated. When the user runs `/skin` to switch icon modes (nerdfont → emoji → ascii), the reset button still shows the old label until next full restart.

**Root cause:**
`_reset_label()` is a static computation that checks `get_tool_icon_mode()` at call time. `compose()` runs once. No refresh on skin reload.

**Fix:**
Call `refresh_skin()` on `OmissionBar` when the parent `StreamingToolBlock.refresh_skin()` fires. In `StreamingToolBlock.refresh_skin()`, after header refresh, also call reset label update on mounted bars:
```python
def refresh_skin(self) -> None:
    self._header._refresh_gutter_color()
    self._header._refresh_tool_icon()
    self._header.refresh()
    # Refresh OmissionBar reset button label on skin change
    for bar in (self._omission_bar_top, self._omission_bar_bottom):
        if bar is not None and bar.is_mounted:
            try:
                btn = bar.query_one(".--ob-cap", Button)
                btn.label = OmissionBar._reset_label()
            except Exception:
                pass
```

**Touch:**
- `tool_blocks.py` § `StreamingToolBlock.refresh_skin()` — add OmissionBar reset button label refresh

---

## Phase B — Visual feedback gaps (5 items)

### B1 — `microcopy_line` CODE category missing rate display

**Problem:**
`microcopy_line()` for `ToolCategory.CODE` (line 122) shows:
```
▸ {lines_received} lines · {bytes_received}
```
It does NOT show the transfer rate `rate_bps` even though `StreamingState.rate_bps` is provided. The SHELL and FILE categories both show `· {rate} kB/s` when `rate_bps > 0`. CODE output is byte-intensive (executing scripts with large stdout), so rate display is equally useful.

**Root cause:**
CODE category microcopy was written early and not updated when B2 (rate tracking) was added to SHELL and FILE.

**Fix:**
In `microcopy_line()`, in the `ToolCategory.CODE` branch, add rate display matching SHELL:
```python
if cat == ToolCategory.CODE:
    base = f"▸ {state.lines_received} lines · {_human_size(state.bytes_received)}"
    if state.rate_bps is not None and state.rate_bps > 0:
        base += f" · {state.rate_bps / 1024:.0f} kB/s"
    return base + _elapsed_suffix() + _stall_suffix()
```

**Touch:**
- `streaming_microcopy.py` § `microcopy_line()` CODE branch — add `rate_bps` display

---

### B2 — `GroupHeader` shows no error count in render text

**Problem:**
`ToolGroup.recompute_aggregate()` toggles the `--group-has-error` CSS class on `GroupHeader` (tool_group.py lines 382–384). This changes header color to red. But `GroupHeader.render()` doesn't show _how many_ errors exist — no numeric chip. In a group of 5 tools with 2 errors, the user sees "file group" in red but doesn't know 2/5 failed without expanding.

**Root cause:**
`recompute_aggregate()` computes `error_count` but only uses it for the CSS class toggle — it's not passed to `GroupHeader.update()`.

**Fix:**
Add `error_count: int = 0` parameter to `GroupHeader.update()`. Store it as `self._error_count`. In `GroupHeader.render()`, after the child count chip, when `self._error_count > 0`, append `f"  {self._error_count} err"` with `style="bold red"`.

In `recompute_aggregate()`, pass `error_count=error_count` to `self._header.update(...)`.

**Touch:**
- `tool_group.py` § `GroupHeader.__init__()` — add `self._error_count: int = 0`
- `tool_group.py` § `GroupHeader.update()` — add `error_count: int = 0` param, store it
- `tool_group.py` § `GroupHeader.render()` — append `N err` chip when error_count > 0
- `tool_group.py` § `ToolGroup.recompute_aggregate()` — pass `error_count=error_count` to `self._header.update()`

---

### B3 — Artifact chip open failure gives no feedback

**Problem:**
`FooterPane.on_button_pressed` opens artifact files via `subprocess.Popen(...)` but catches all exceptions silently (lines 341–349):
```python
try:
    subprocess.Popen([open_cmd, path])
except Exception:
    pass
```
When `xdg-open`/`open` fails (e.g., no associated app, file not found), the user clicks the artifact and nothing happens — no error indicator, no flash.

**Root cause:**
Exception is swallowed. `FooterPane` doesn't have access to `_flash_header()` directly (it's on `ToolPanel`), but it can post a message upward.

**Fix:**
In `FooterPane.on_button_pressed`, when `--artifact-chip` open fails, flash feedback via the parent `ToolPanel`:
```python
if "--artifact-chip" in event.button.classes:
    path = getattr(event.button, "_artifact_path", None)
    if path:
        import sys as _sys
        open_cmd = "open" if _sys.platform == "darwin" else "xdg-open"
        try:
            subprocess.Popen([open_cmd, path])
        except Exception as err:
            # Flash via parent ToolPanel
            try:
                self.parent._flash_header(f"open failed: {err}", tone="error")
            except Exception:
                pass
    event.stop()
```

**Touch:**
- `tool_panel.py` § `FooterPane.on_button_pressed()` artifact chip handler — add `except` flash via parent

---

### B4 — `ToolHeader` flash style uses `"accent"` tone incorrectly

**Problem:**
`_flash_header()` accepts `tone: str = "success"`. In `_build_hint_text` call-sites and `on_focus`, `tone="accent"` is passed. The `_TONE_STYLES` dict (line 17) maps `"accent"` → `"bold cyan"`. The flash in `_render_v4()` maps tones to styles (lines 745–750):
```python
_flash_style = {
    "success": "dim green",
    "warning": "dim yellow",
    "error": "dim red",
}.get(self._flash_tone, "dim green")
```
`"accent"` is NOT in this dict, so it falls back to `"dim green"` — same as success. The cyan hint for "Enter to toggle" appears green, not cyan. Visually indistinguishable from a success flash.

**Root cause:**
`_render_v4()` flash style dict doesn't include the `"accent"` key that `_flash_header` supports.

**Fix:**
Add `"accent"` to the flash style dict in `ToolHeader._render_v4()`:
```python
_flash_style = {
    "success": "dim green",
    "warning": "dim yellow",
    "error": "dim red",
    "accent": "dim cyan",
    "neutral": "dim",
}.get(self._flash_tone, "dim green")
```

**Touch:**
- `tool_blocks.py` § `ToolHeader._render_v4()` — add `"accent"` and `"neutral"` entries to flash style dict

---

### B5 — `ToolsScreen` footer hints missing `[s] sort` and `[C] clear`

**Problem:**
The footer static text in `ToolsScreen.compose()` (line 321) reads:
```
[Enter] jump  [Esc] close  [/] filter  [x] export  [r] refresh
```
It does NOT mention `[s] sort` (added in pass 5 D5) or `[C] clear filters` (added in pass 8 D2). Users can't discover the sort or clear-filter features from the footer. The `[s]` binding is marked `show=True` in BINDINGS (line 289) but the Textual footer bar isn't used — only the Static footer is visible.

**Root cause:**
The footer Static was written before `[s] sort` was added and not updated. D2 fix adds `[C]` but also doesn't update the footer.

**Fix:**
Update the footer Static text to include all active bindings:
```python
yield Static(
    "[Enter] jump  [Esc] close  [/] filter  [C] clear  [s] sort  [x] export  [r] refresh",
    id="tools-footer",
)
```
Note: after D2 adds the `C` binding, both this update and D2's update target the same compose line — implement together in the same edit.

**Touch:**
- `tools_overlay.py` § `ToolsScreen.compose()` — update footer static text to include sort and clear

---

## Phase C — Result parsing edge cases (5 items)

### C1 — `web_result_v4` 3xx with no code in input returns `tone="neutral"` not warning

**Problem:**
`web_result_v4()` checks tone correctly for a parsed status code (lines 740–745): `if code and code < 300: success; elif code and code < 400: warning; else: neutral`. But when `code is None` (no HTTP status detected — e.g., redirect via JSON `{"url": "..."}` without status field), the `else` branch sets `tone = "neutral"`. A redirect response with no explicit status code should at minimum be neutral — but it's losing the 3xx warning for ambiguous redirects.

Actually, the deeper issue: `display_code = f"{code}" if code else "?"` — when code is None, the primary is `"✓ ? · {size}"` and the chip is `Chip("?", "status", "neutral")`. This is confusing — a "?" success with neutral tone for an unknown redirect.

**Root cause:**
`_parse_http_response` can return `code=None` for redirect-only responses (some web tools don't return HTTP status in result). The fallback display is misleading.

**Fix:**
When `code is None` and not `is_error`, treat the result as success but with a dim "?" chip and explicit `"no status"` chip text:
```python
if code is None:
    display_code = "200"  # assume success if no error flag and no code
    display_reason = " OK"
```
Alternatively, when is_error=False and code is None, don't include a status chip at all — just show size. Update primary to `f"✓ {size_str}"`.

**Chosen fix:** When `code is None` and `not is_error`, skip the status chip entirely and set primary to `f"✓ {size_str}"`.

**Touch:**
- `tool_result_parse.py` § `web_result_v4()` — handle `code is None` non-error case separately

---

### C2 — `generic_result_v4` returns `"✓"` as primary on success

**Problem:**
`generic_result_v4` for non-error case returns `primary="✓"` (line 959). This is a bare checkmark with no context. In the header tail, this appears as `✓` with no supplementary info. At minimum, include line count matching `shell_result_v4` style.

**Root cause:**
`generic_result_v4` was kept minimal as a catch-all, but `primary="✓"` is too sparse.

**Fix:**
```python
def generic_result_v4(ctx: ParseContext) -> ResultSummaryV4:
    raw = _raw_str(ctx.complete.raw_result)
    is_error = ctx.complete.is_error
    if is_error:
        ...  # unchanged
    n = _count_nonempty_lines(raw)
    primary = f"✓ {n} lines" if n > 0 else "✓ done"
    ...
```

**Touch:**
- `tool_result_parse.py` § `generic_result_v4()` — improve primary from `"✓"` to `"✓ N lines"` or `"✓ done"`

---

### C3 — `agent_result_v4` provides no actions

**Problem:**
`agent_result_v4` on success returns no actions (line 776: `actions=()`). The AGENT category can return substantial thought text. The user has no way to copy the agent's output text via keyboard. `copy_body` action (`c`) is provided by `ToolPanel.action_copy_body()` which reads from `_all_plain`, so the copy works — but there's no matching Action in `ResultSummaryV4.actions` to show in the footer hint row. The `c` hint appears in `_build_hint_text()` unconditionally, so the feature works — but there's no `[c] copy body` in the footer.

**Root cause:**
`agent_result_v4` was written before copy_body was added to actions standard.

**Fix:**
Add `_make_copy_body(raw)` to the success actions:
```python
return ResultSummaryV4(
    primary="✓ done", exit_code=None, chips=(),
    stderr_tail="", actions=(_make_copy_body(raw),), artifacts=(), is_error=False,
)
```

**Touch:**
- `tool_result_parse.py` § `agent_result_v4()` success return — add `_make_copy_body(raw)` action

---

### C4 — `_parse_http_response` misses JSON `location` redirect indicator

**Problem:**
`_parse_http_response` (line 652) parses `status_code` from dict or regex from text. For redirect responses formatted as `{"location": "https://...", "status_code": 301}`, the status code IS parsed. But for older tools that return `{"redirect_url": "...", "ok": true}` without a numeric status, there's no redirect detection. `is_http_error` is False (code < 400), `code` is None, resulting in the "unknown success" issue from C1.

This is C1's root cause when confirmed in JSON. The fix in C1 handles it — this item is about verifying the fix is complete when JSON has `redirect_url`.

**Root cause:**
`_parse_http_response` doesn't check for `redirect_url`, `location`, or boolean `redirect` fields in JSON responses.

**Fix:**
In `_parse_http_response`, when `raw` is a dict, additionally check:
```python
if code is None:
    if raw.get("redirect_url") or raw.get("location"):
        code = 302  # synthesized redirect code
        reason = "Found"
```

**Touch:**
- `tool_result_parse.py` § `_parse_http_response()` — add `redirect_url`/`location` field detection for dict responses

---

### C5 — `file_result_v4` "no changes" path loses file artifact

**Problem:**
In `file_result_v4()` (line 345–352), when a write tool returns "no changes" (`not raw.strip()` or `"no change" in raw.lower()`), the function returns `ResultSummaryV4` with `artifacts=artifacts` correctly. BUT the `ResultSummaryV4` created in the "no changes" branch (line 349) does not include `_make_action("open first", "o", "open_first")` — wait, it does on line 352. Let me verify what IS missing.

Actually reviewing again: the "no changes" branch at line 349 returns:
```python
return ResultSummaryV4(
    primary="✓ no changes", exit_code=None, chips=(),
    stderr_tail="", actions=(_make_action("open first", "o", "open_first"),),
    artifacts=artifacts, is_error=False,
)
```
The issue is `chips=()` — no stat chip for "no changes". The fallback is also missing a `copy_body` action. Users can't copy the write confirmation text. More critically, the "no changes" path uses `n=len(lines)` from the _raw result_ (line 354) for the fallback case — but the raw result for "no changes" is often the empty string or a short message. So the `copy_body` action would copy "no changes" text.

**Real issue:** The fallback case (line 353–360) shows `Chip(f"{n}", "count", "neutral")` where `n` is `len([l for l in raw.splitlines() if l.strip()])` — for a 1-line "no changes" response, this shows `Chip("1", "count", "neutral")`. A count chip of "1" is uninformative. It should be omitted when n is 0 or 1.

**Fix:**
In the fallback "wrote N lines" branch of `file_result_v4`:
```python
chips = (Chip(f"{n}", "count", "neutral"),) if n > 1 else ()
```

**Touch:**
- `tool_result_parse.py` § `file_result_v4()` fallback path — suppress count chip when `n <= 1`

---

## Phase D — Navigation & polish (5 items)

### D1 — Focus hint row renders unconditional `border-top` even when unfocused

**Problem:**
`hermes.tcss` line 693–697:
```css
ToolPanel > .--focus-hint {
    border-top: solid $boost;
    padding: 0 2;
    color: $text-muted;
}
```
This rule applies `border-top: solid $boost` to the hint row unconditionally — even when the hint row is empty (panel unfocused). In Textual, a `border-top` always occupies one cell of vertical height. Every ToolPanel has a persistent 1-cell faint horizontal rule below it regardless of focus state, wasting vertical space.

**Root cause:**
The border was added to style the focused hint row but was not gated on a "has content" condition.

**Fix:**
Add a `--has-hint` CSS class to the hint row when focused (with content) and remove it on blur. Gate the border-top on that class:

In `watch_has_focus()`:
```python
def watch_has_focus(self, value: bool) -> None:
    if self._hint_row is None:
        return
    if value:
        self._hint_row.update(self._build_hint_text())
        self._hint_row.add_class("--has-hint")
        ...
    else:
        self._hint_row.update("")
        self._hint_row.remove_class("--has-hint")
```

In `hermes.tcss`, change the unconditional rule:
```css
ToolPanel > .--focus-hint { padding: 0 2; color: $text-muted; }
ToolPanel > .--focus-hint.--has-hint { border-top: solid $boost; }
```

**Touch:**
- `tool_panel.py` § `ToolPanel.watch_has_focus()` — toggle `--has-hint` class
- `hermes.tcss` — move `border-top` to `.--focus-hint.--has-hint` selector

---

### D2 — `ToolsScreen` filter clears category state inconsistently

**Problem:**
`ToolsScreen.on_key` escape handling (lines 471–479) clears `self._filter_text = ""` and `fi.value = ""`, then calls `_apply_filter()`. But it does NOT reset `self._active_categories` or `self._errors_only`. After pressing Esc on a filtered+categorized view, the text filter clears but the category pills remain active — confusing state.

**Root cause:**
The escape handling was written to clear text filter only, not the pill filter state.

**Fix:**
This is now folded into A4's fix. In `action_dismiss_overlay`, or in a new `action_clear_filter` action, reset all filter state:
```python
self._filter_text = ""
self._active_categories = set()
self._errors_only = False
```
But clearing categories on dismiss is aggressive — users may want to close and re-open with same filters. Only clear the text filter on ESC, not category filters. This matches standard UX (Esc = clear text input, not reset all filters).

**Revised fix:** Keep current behavior — only clear text on Esc. Document this as intentional. Add a `[C]` key to clear all filters (both text and category pills):

Add `Binding("ctrl+c", "clear_filters", "Clear filters", show=False)` (or `shift+c` as `C` is already bound elsewhere... wait, `C` is copy_ansi in ToolPanel not ToolsScreen).

In `ToolsScreen`, `C` is not bound. Add `Binding("C", "clear_all_filters", "Clear filters", show=False)`.

```python
async def action_clear_all_filters(self) -> None:
    self._filter_text = ""
    self._active_categories = set()
    self._errors_only = False
    try:
        fi = self.query_one("#filter-input", Input)
        fi.value = ""
        fi.display = False
    except Exception:
        pass
    await self._apply_filter()
    await self._rebuild()
```

Update `#tools-footer` static text to mention `[C] clear filters`.

**Touch:**
- `tools_overlay.py` § `ToolsScreen.BINDINGS` — add `Binding("C", "clear_all_filters", ...)`
- `tools_overlay.py` § `ToolsScreen.action_clear_all_filters()` — new method
- `tools_overlay.py` § `ToolsScreen.compose()` — update footer static text

---

### D3 — `StreamingToolBlock._flush_pending` microcopy update skipped when pending is empty AND completed

**Problem:**
`_flush_pending()` (line 2004):
```python
if not self._pending:
    self._update_microcopy()
    return
```
When `self._completed is True` and `self._pending` is empty, `_update_microcopy()` is called. `_update_microcopy()` checks `if elapsed_s < 0.5: return` — but after completion, `elapsed_s` is from `_stream_started_at` which may be very large. So microcopy runs and calls `self._body.set_microcopy(text)` AFTER `_clear_microcopy_on_complete()` was called. This re-shows microcopy after completion if the 60fps timer fires one extra time after `_completed` is set.

The timer is stopped in `complete()` but stopping a Textual timer is not instantaneous — one extra tick can fire.

**Root cause:**
`_update_microcopy()` doesn't check `self._completed` before running.

**Fix:**
Add a guard at the top of `_update_microcopy()`:
```python
def _update_microcopy(self) -> None:
    if self._completed:
        return  # don't re-show microcopy after completion
    ...
```

**Touch:**
- `tool_blocks.py` § `StreamingToolBlock._update_microcopy()` — add `if self._completed: return` guard

---

### D4 — First-focus "Enter to toggle" hint fires on non-collapsible panels

**Problem:**
`ToolPanel.on_focus()` (line 1070–1074) flashes `"(Enter) toggle"` on first focus regardless of whether the panel is actually collapsible:
```python
def on_focus(self) -> None:
    if not self._toggle_hint_shown:
        self._toggle_hint_shown = True
        self._flash_header("(Enter) toggle", tone="accent")
```
For panels with `_header._has_affordances = False` (≤3 output lines), the Enter key does nothing visible — the toggle is a no-op at those line counts. Showing "Enter to toggle" misleads the user into pressing Enter and seeing no effect.

**Root cause:**
The `_has_affordances` guard was not added when the first-focus hint was implemented in pass 7.

**Fix:**
```python
def on_focus(self) -> None:
    if not self._toggle_hint_shown:
        self._toggle_hint_shown = True
        header = getattr(self._block, "_header", None)
        if header is not None and getattr(header, "_has_affordances", False):
            self._flash_header("(Enter) toggle", tone="accent")
```

**Touch:**
- `tool_panel.py` § `ToolPanel.on_focus()` — add `_has_affordances` guard before hint flash

---

### D5 — `ToolBodyContainer.set_args_row` silent skip when `_args_row_mounted=True` but widget removed

**Problem:**
`set_args_row()` has this exception-path logic (line 1090–1101):
```python
except Exception:
    # D3: lazy-mount before the microcopy row
    if not self._args_row_mounted:
        ...mount logic...
        self._args_row_mounted = True
    else:
        return  # ← SILENT SKIP when _args_row_mounted=True but widget gone
```

If the `--args-row` Static widget is removed externally (e.g., a parent `clear()` call during a body rebuild), `query_one` raises `NoMatches`, but `_args_row_mounted` is `True` → the `else: return` branch silently skips re-mount. Secondary args text is then lost for the remaining lifetime of the block.

**Root cause:**
`_args_row_mounted` is a one-shot guard. Widget removal by external code is not reflected in the flag.

**Fix:**
In the `except` fallback, reset the flag before re-attempting mount:
```python
except Exception:
    self._args_row_mounted = False  # reset — widget may have been removed
    try:
        mc = self.query_one(".--microcopy", Static)
        w = Static("", classes="--args-row")
        self.mount(w, before=mc)
        self._args_row_mounted = True
    except Exception:
        return
```

**Touch:**
- `tool_blocks.py` § `ToolBodyContainer.set_args_row()` — change `else: return` to reset flag and re-attempt mount

---

## Test targets

| Phase | Item | File(s) | What to verify |
|-------|------|---------|----------------|
| A | A1 | tool_panel.py | `?` key triggers `show_context_menu` only; `f1` triggers `show_help` |
| A | A2 | tool_panel.py | streaming block has `f` in hint row; completed block does not |
| A | A3 | tool_panel.py | `action_copy_err` copies from action payload when stderr_tail is empty |
| A | A3 | tool_panel.py | `e` hint shown when copy_err action has payload but stderr_tail empty |
| A | A4 | tools_overlay.py | `action_dismiss_overlay` clears filter input and value |
| A | A5 | tool_blocks.py | reset button label updates after `refresh_skin()` call |
| B | B1 | streaming_microcopy.py | CODE category shows rate when `rate_bps > 0` |
| B | B2 | tool_group.py | `GroupHeader.render()` includes error count chip when `_error_count > 0` |
| B | B2 | tool_group.py | `recompute_aggregate` passes `error_count` to `header.update()` |
| B | B3 | tool_panel.py | artifact chip open failure flashes error via parent |
| B | B4 | tool_blocks.py | `"accent"` flash tone renders cyan in `_render_v4()` |
| B | B5 | tools_overlay.py | footer Static includes `[s] sort` and `[C] clear` text |
| C | C1 | tool_result_parse.py | `web_result_v4` code=None non-error: primary = `"✓ {size}"` no status chip |
| C | C2 | tool_result_parse.py | `generic_result_v4` success primary = `"✓ N lines"` not `"✓"` |
| C | C3 | tool_result_parse.py | `agent_result_v4` success includes `copy_body` action |
| C | C4 | tool_result_parse.py | `_parse_http_response` detects `redirect_url` field for dict responses |
| C | C5 | tool_result_parse.py | file_result_v4 fallback: count chip suppressed when `n <= 1` |
| D | D1 | tool_panel.py, hermes.tcss | hint row border-top only visible when `--has-hint` class set |
| D | D2 | tools_overlay.py | `C` key clears all filter state (text + categories + errors) |
| D | D3 | tool_blocks.py | `_update_microcopy` returns early when `_completed` is True |
| D | D4 | tool_panel.py | first-focus hint only flashes when `_has_affordances` is True |
| D | D5 | tool_blocks.py | set_args_row re-mounts when `_args_row_mounted=True` but widget absent |

---

## Files that change

1. **hermes_cli/tui/tool_panel.py**
   - `ToolPanel.BINDINGS` — remove duplicate question_mark→show_help; add f1→show_help
   - `ToolPanel._build_hint_text()` — streaming check for f hint; copy_err action check for e hint; f1 help hint
   - `ToolPanel.action_copy_err()` — fallback to copy_err action payload
   - `ToolPanel.on_focus()` — guard hint flash on `_has_affordances`
   - `ToolPanel.watch_has_focus()` — toggle `--has-hint` class on hint row
   - `FooterPane.on_button_pressed()` — flash error on artifact open failure

2. **hermes_cli/tui/tool_blocks.py**
   - `ToolHeader._render_v4()` — add `"accent"` and `"neutral"` to flash style dict
   - `StreamingToolBlock.refresh_skin()` — update OmissionBar reset button label
   - `StreamingToolBlock._update_microcopy()` — add `if self._completed: return` guard
   - `ToolBodyContainer.set_args_row()` — reset `_args_row_mounted` flag on re-mount fallback

3. **hermes_cli/tui/streaming_microcopy.py**
   - `microcopy_line()` CODE branch — add rate_bps display

4. **hermes_cli/tui/tool_result_parse.py**
   - `web_result_v4()` — handle code=None non-error case
   - `_parse_http_response()` — detect redirect_url/location in dict responses
   - `generic_result_v4()` — improve primary text
   - `agent_result_v4()` — add copy_body action on success
   - `file_result_v4()` — suppress count chip when n<=1

5. **hermes_cli/tui/tool_group.py**
   - `GroupHeader.__init__()` — add `_error_count: int = 0`
   - `GroupHeader.update()` — add `error_count` param
   - `GroupHeader.render()` — render error count chip
   - `ToolGroup.recompute_aggregate()` — pass error_count to header.update()

6. **hermes_cli/tui/tools_overlay.py**
   - `ToolsScreen.BINDINGS` — add `C` → `clear_all_filters`
   - `ToolsScreen.action_dismiss_overlay()` — clear filter on dismiss
   - `ToolsScreen.action_clear_all_filters()` — new action
   - `ToolsScreen._apply_filter()` — clamp cursor after filter update
   - `ToolsScreen.compose()` — update footer text to mention C

7. **hermes_cli/tui/hermes.tcss**
   - `.--focus-hint` → remove border-top; add `.--focus-hint.--has-hint` with border-top

---

## Implementation notes

1. Phase A must be done first — the duplicate binding fix (A1) affects which actions are reachable for testing.
2. Phase C items are pure-Python unit-testable — no Textual app needed.
3. D1/D4 CSS+Python changes are low-risk; test by checking class toggling.
4. B2 GroupHeader change requires backward-compatible default `error_count=0` in `update()` signature to avoid breaking existing callers.
