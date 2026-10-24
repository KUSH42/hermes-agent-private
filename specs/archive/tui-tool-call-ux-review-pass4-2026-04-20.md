# Tool Call UX Review — Pass 4 (2026-04-20)

Fresh review after Phases 1–3 implementation. Prior backlog (browse markers, prose
footnotes/citations) treated as known; not repeated here.

---

## Executive Summary

**20 issues across 8 themes (A–H).**

| Priority | Count |
|----------|-------|
| P0 — silently dropped functionality | 2 |
| P1 — behaviour/interaction defects | 9 |
| P2 — polish / discoverability | 9 |

**3-phase implementation plan** below; ~53 targeted tests.

---

## Theme A — Silently Dropped Actions (P0)

### A1 — `edit_cmd` missing from `_IMPLEMENTED_ACTIONS` (P0)

**File:** `tool_panel.py:30`

`_IMPLEMENTED_ACTIONS` does not contain `"edit_cmd"`. `shell_result_v4()` and
`code_result_v4()` both emit `Action(kind="edit_cmd", hotkey="e", ...)` on error.
`_render_footer()` guards: `if action.kind not in _IMPLEMENTED_ACTIONS: continue`.
Result: every shell/code error footer silently drops the "edit cmd" action. Users
cannot re-run or amend a failed command.

**Fix:**
1. Add `"edit_cmd"` to `_IMPLEMENTED_ACTIONS`.
2. Implement `ToolPanel.action_edit_cmd()`: retrieves `payload` from the stored
   `_last_summary.actions` matching `kind="edit_cmd"`, pre-populates
   `HermesInput.value` via `app._set_input_text(payload)`.
3. Binding: `Binding("e", "edit_cmd", "Edit cmd", show=False)`.
4. Add to `_build_hint_text()` when error + cmd payload present.

**Tests:** 3 (action wired, input pre-populated, noop when no payload)

---

### A2 — `open_url` missing from `_IMPLEMENTED_ACTIONS` (P0)

**File:** `tool_panel.py:30`, `tool_result_parse.py:691`

`web_result_v4()` emits `Action(kind="open_url", hotkey="o", ...)` on success.
Same `_IMPLEMENTED_ACTIONS` guard silently drops it. Users cannot open a fetched
URL from the result footer.

**Fix:**
1. Add `"open_url"` to `_IMPLEMENTED_ACTIONS`.
2. Implement `ToolPanel.action_open_url()`: takes `url` from first `kind="url"`
   artifact OR `_last_summary.actions` payload matching `open_url`, opens via
   `subprocess.Popen(["xdg-open"/"open", url])`.
3. Binding: reuse `Binding("o", ...)` — `action_open_primary()` already prefers
   header path; for WEB tools, header is not path-clickable, so `open_primary`
   currently falls back to `_result_paths_for_action()` which looks for
   `kind="file"` artifacts only. Fix that fallback to also include `kind="url"`.

**Tests:** 3 (action fires, url opened, fallback from open_primary for WEB tool)

---

## Theme B — Header Chrome

### B1 — Error-kind icon wasted — only chip color uses it (P1)

**File:** `tool_blocks.py:590–603`

`_error_kind_display(kind, detail, mode)` returns `(icon, label, css_var)`. In
`_render_v4()` the icon is used only to prepend to the hero chip text
(`tail.append(f"  {_ek_icon} {self._primary_hero}")`). The tool icon slot (`icon_str`)
always shows the category icon (dimmed/red). For a timed-out bash command, user sees
a bash icon (red) + `  ⏱ ✗ timeout`. The timeout clock icon is in the chip label,
not the icon slot where users look first.

**Fix:** When `_tool_icon_error and _error_kind is not None`, replace `_tool_icon`
in the icon slot with the error-kind icon during render (don't mutate `_tool_icon`;
use a local override in `_render_v4()`). The category icon is not useful when a tool
has failed — the error kind is more informative.

```python
# in _render_v4(), icon resolution block:
if self._tool_icon_error and self._error_kind:
    try:
        from hermes_cli.tui.tool_result_parse import _error_kind_display
        from agent.display import get_tool_icon_mode
        ek_icon, _, _ = _error_kind_display(self._error_kind, "", get_tool_icon_mode())
        icon_str = ek_icon   # override for this render only
    except Exception:
        pass
```

**Tests:** 3 (timeout renders clock icon, exit renders exit icon, success renders category icon)

---

### B2 — Dual line count display — `{N}L` tail + `✓ N lines` hero coexist (P1)

**File:** `tool_blocks.py:585–602`

After completion, `_render_v4()` tail section:
```python
elif self._line_count:
    tail.append(f"  {self._line_count}L", style="dim")
# Hero chip
if self._primary_hero:
    tail.append(f"  {self._primary_hero}", ...)
```

When `primary_hero = "✓ 42 lines"` and `_line_count = 42`, user sees
`  42L  ✓ 42 lines  ▸`. The `{N}L` display is redundant when the hero chip
already contains the line count.

**Fix:** Suppress `{N}L` when `_primary_hero` is set (the hero is more
informative). Keep `{N}L` only during streaming (spinner present) or when there
is no hero yet.

```python
if self._line_count and not self._primary_hero:
    tail.append(f"  {self._line_count}L", style="dim")
```

**Tests:** 2 (hero set → no NL; hero absent → NL shown)

---

### B3 — MCP streaming microcopy shows `▸ mcp · ? server` (P1)

**File:** `streaming_microcopy.py:106–108`

```python
if cat == ToolCategory.MCP:
    prov = spec.provenance or ""
    server = prov[4:] if prov.startswith("mcp:") else "?"
    return f"▸ mcp · {server} server" + _elapsed_suffix()
```

When an MCP tool is invoked via live-args classification (not registered), or when
registration doesn't include provenance, `server = "?"` → `▸ mcp · ? server`. The
tool name itself is more informative than `?`.

**Fix:** Fall back to tool method fragment (last component of `spec.name` after
`__`) when server is `?`:
```python
server = prov[4:] if prov.startswith("mcp:") else ""
if not server and "__" in spec.name:
    server = spec.name.split("__")[-1]
if not server:
    server = spec.name
return f"▸ mcp · {server}" + _elapsed_suffix()
```

**Tests:** 3 (registered provenance, unregistered fallback to name fragment, bare name fallback)

---

### B4 — Flash expiry has no repaint (P2)

**File:** `tool_panel.py:542–549`

```python
self.set_timer(1.3, lambda: setattr(header, "_flash_msg", None) or header.refresh())
```

`header.refresh()` is called at 1.3s. But `_flash_expires = time.monotonic() + 1.2` —
the TTL check in `render()` is `if self._flash_msg and now < self._flash_expires`. If
no event triggers a repaint between 1.2s (TTL expires) and 1.3s (timer fires), the
stale text lingers. This is a 100ms window — barely visible, but causes test flakiness.

**Fix:** Call `header.refresh()` at exactly `_flash_expires` (1.2s), not 1.3s. The
timer and TTL should match:
```python
header._flash_expires = time.monotonic() + 1.2
header.refresh()
self.set_timer(1.2, lambda: setattr(header, "_flash_msg", None) or header.refresh())
```

**Tests:** 1 (flash cleared on timer without stale render window)

---

## Theme C — Body / Scroll

### C1 — j/k scroll 1 line; no page/jump bindings (P1)

**File:** `tool_panel.py:723–743`

`action_scroll_body_down()` calls `log.scroll_down(animate=False)` — 1 line per
keystroke. For a 200-line bash output or 500-line file read, navigation is impractical.
vim-style modal navigation is expected by terminal users: `J`/`K` for page scroll,
`g`/`G` (or `<`/`>`) for top/bottom.

**Fix:**
- `J` → `action_scroll_body_page_down()`: `log.scroll_down(animate=False)` × N (where
  N = half the visible height, clamped to min 5).
- `K` → `action_scroll_body_page_up()`: `log.scroll_up(animate=False)` × N.
- `Binding("<", "scroll_body_top")` → `log.scroll_home()`.
- `Binding(">", "scroll_body_bottom")` → `log.scroll_end()`.

**Tests:** 4 (page down fires multiple scrolls, page up, top, bottom)

---

### C2 — No streaming tail-follow option (P2)

**File:** `tool_blocks.py` (OmissionBar area), `tool_panel.py`

During streaming, new lines past `_visible_cap` silently accumulate. The bottom
`OmissionBar` shows `↓ N new lines`. There is no way for the user to "lock to tail"
so new lines auto-advance the window.

**Fix:**
- Add `_follow_tail: bool = False` to `StreamingToolBlock`.
- `Binding("f", "toggle_tail_follow")` on `ToolPanel`.
- When `_follow_tail=True`: `append_line()` calls `rerender_window(max(0, total -
  _visible_cap), total)` after each append; OmissionBar bottom shows `[tail]`
  indicator instead of `↓ N new lines`.
- `_follow_tail` auto-resets to `False` on `complete()`.
- Add `[f]` hint to `_build_hint_text()` during streaming.

**Tests:** 3 (toggle on, new line advances window, reset on complete)

---

### C3 — Structured shell output not re-rendered at completion (P2)

**File:** `tool_blocks.py`, `body_renderer.py §ShellRenderer`

`ShellRenderer.render_stream_line()` passes ANSI through. On completion, `finalize()`
returns None → no post-process. If bash outputs JSON/YAML/XML, it stays as raw ANSI
lines — no syntax highlighting, no structured display.

**Fix:** In `ShellRenderer.finalize(all_plain, **kw)`, detect if the stripped output
is JSON (starts with `{`, `[`) or YAML (starts with `---`) after stripping ANSI. If
yes, return a `Syntax(text, "json"/"yaml", line_numbers=False)` renderable. Guard
with try/except (malformed JSON degrades gracefully to current display).

**Tests:** 3 (JSON detected and re-rendered, YAML detected, non-JSON left as-is)

---

## Theme D — Footer / Results

### D1 — User-collapse + error = stuck hidden: dead code in completion path (P1)

**File:** `tool_panel.py:465–476`

```python
def set_result_summary_v4(self, summary):
    ...
    if summary.is_error and not self._user_collapse_override:
        self.collapsed = False   # ← only fires when override=False
    elif not self._user_collapse_override:
        self._apply_complete_auto_collapse()
    # _apply_complete_auto_collapse() has error-force-expand code:
    #   if self._user_collapse_override and rs.is_error and self.collapsed:
    #       self.collapsed = False   ← NEVER REACHED from above
```

A user who manually collapses a block mid-stream (`_user_collapse_override=True`)
before the tool errors out will see `✗ exit 1` in the header but the footer
(with retry button and stderr tail) stays hidden. The dead code in
`_apply_complete_auto_collapse()` intended to fix this but is unreachable.

**Fix:** Separate the user-override-error expansion from the general auto-collapse:

```python
def set_result_summary_v4(self, summary):
    ...
    if summary.is_error:
        self.collapsed = False   # errors always expand regardless of override
    elif not self._user_collapse_override:
        self._apply_complete_auto_collapse()
    # remove dead code from _apply_complete_auto_collapse
```

Remove the `_user_collapse_override` error-expand block from
`_apply_complete_auto_collapse()` (dead code cleanup).

**Tests:** 3 (error after user-collapse → expand, non-error user-collapse → stays, auto-collapse non-error)

---

### D2 — Artifact chips non-interactive Static text (P1)

**File:** `tool_panel.py:195–204`

Artifact chips are rendered as `Text` spans appended to a `Static`. They are not
clickable. For file artifacts, user must press `o`. For URL artifacts, there is no
way to open them at all (see A2).

**Fix:** Replace artifact chip rendering with `Button` widgets (like the overflow
button) or Textual `Link` widgets. Each artifact chip gets an `on_button_pressed`
handler that calls `action_open_url()` (for URLs) or `action_open_first()` (for
files). This also enables hover styling.

Simpler alternative: keep as `Static` but add an `on_click` to `FooterPane` that
hit-tests which artifact span was clicked using `event.x` offset in the `_content`
widget. This is complex. Use Button approach.

**Tests:** 3 (click URL artifact opens URL, click file artifact opens file, no crash when no artifacts)

---

### D3 — Only first remediation hint shown (P2)

**File:** `tool_panel.py:231–239`

```python
remediation_hints = [c.remediation for c in summary.chips if c.remediation]
if remediation_hints:
    rem_text.append(remediation_hints[0], ...)   # ← first only
```

If `disconnected` chip (remediation: "restart or check server logs") AND `auth` chip
(remediation: "re-authenticate with /mcp auth") both appear, only the first shows.

**Fix:** Join all remediation hints with `  ·  ` separator:
```python
if remediation_hints:
    rem_text.append("  hint: ", style="dim")
    rem_text.append("  ·  ".join(remediation_hints), style="dim italic")
```

**Tests:** 2 (multiple hints joined, single hint unchanged)

---

### D4 — `_build_hint_text()` missing 7 bindings (P2)

**File:** `tool_panel.py:757–777`

Current hint row shows: `Enter  +/- *  j/k scroll  c copy  r retry  e stderr  o open  p paths`

Missing entirely: `C` (copy ANSI), `H` (copy HTML), `I` (copy invocation), `u`
(copy URLs), `e` (edit cmd — only shown as "stderr" alias). The `+/-/*` only
show when omission bar is present but this check is fragile (`_get_omission_bar()`
returns None for `ExecuteCodeBlock`-style blocks).

**Fix:**
- Add `C/H` after `c copy`: `t.append("C/H", ...); t.append(" color/html  ", ...)`
- Add `I` for invocation copy always.
- Add `u` when URL artifacts present.
- Add `e` for edit-cmd when error + payload present (separate from `e stderr`
  collision — the `e` key does stderr copy; edit-cmd should be `E` shift binding).

**Note:** `e` collision — `action_copy_err()` uses `e`; `edit_cmd` also uses `e` in
footer spec. Resolve: reassign `edit_cmd` to `E` (shift-e) in ToolPanel BINDINGS.

**Tests:** 3 (hint text contains C/H, hint text contains I, u shown when URL artifacts present)

---

## Theme E — Discoverability

### E1 — No `?` help binding for full key reference (P1)

**File:** `tool_panel.py:300–316`

15 bindings are defined (`enter`, `c`, `C`, `H`, `I`, `u`, `o`, `e`, `p`, `+`,
`-`, `*`, `r`, `j`, `k`). The hint row shows ~7 of them. Users don't know about
the rest unless they read source.

**Fix:** Add `Binding("?", "show_help", "Keys", show=True)` to `ToolPanel`.
`action_show_help()` mounts a simple `MarkdownViewer` or `DataTable`-backed overlay
listing all bindings with their descriptions. Reuse the existing `Info`-overlay
pattern from `overlays.py`. Dismiss on `?` or `Escape`.

**Tests:** 2 (overlay mounts on `?`, dismissed on Escape)

---

### E2 — `open_first` redundant with `open_primary` fallback path (P2)

**File:** `tool_panel.py:558–569`

`action_open_first()` is identical to the fallback path of `action_open_primary()`.
`open_first` is in `_IMPLEMENTED_ACTIONS` (so footer chips with `kind="open_first"`
display their hotkey `o`). But `action_open_primary` is bound to `o` — so `o` already
does the same thing. The standalone `action_open_first()` is dead code (no binding).

**Fix:** Remove `action_open_first()` as a standalone method. All `open_first` footer
chip clicks should route through `action_open_primary()`. Update `_IMPLEMENTED_ACTIONS`
so `open_first` maps to invoking `open_primary`.

**Tests:** 1 (open_primary covers file artifact when header not path-clickable)

---

## Theme F — Lifecycle

### F1 — `_completed_at` set but never used (P2)

**File:** `tool_panel.py:435`

`self._completed_at = time.monotonic()` is set in `set_result_summary_v4()` but
nothing reads it. This is waste that could power:
- "completed 2s ago" display in post-completion microcopy slot.
- Auto-expire auto-collapse: after 30s, re-collapse if user hasn't expanded.

**Fix (minimal):** In `clear_microcopy()` post-completion path, set a dim "completed
Xs ago" text in the microcopy slot via a `set_timer(10, ...)` callback (show after
10s of inactivity). This addresses G2 (secondary args redundant) at the same time.

**Tests:** 2 (microcopy shows age after delay, not shown before delay)

---

## Theme G — Visual / Polish

### G1 — `_hint_row` no visual separator from body (P2)

**File:** `tool_panel.py:757–777`

The hint row appears/disappears on focus with no separator. It blends visually into
tool output lines, especially for shell tools that output a trailing newline. The
transition is abrupt — one frame it's absent, next it appears as plain text.

**Fix:** Add a dim horizontal rule above the hint row in TCSS:
```css
ToolPanel > .--focus-hint {
    border-top: solid $panel-border;
    padding: 0 2;
    color: $text-muted;
}
```
And prefix hint content with 2 spaces. This creates a clear visual boundary.

**Tests:** 1 (CSS class present on hint row widget)

---

### G2 — Secondary args microcopy redundant post-completion (P2)

**File:** `tool_blocks.py:861–874`

After `complete()`, `clear_microcopy()` restores `_secondary_text` (e.g.,
`5 chars · 1 lines` for a file write). But `_primary_hero` in the header already
shows `✓ +1 -0` or `✓ wrote 1 lines`. The microcopy slot shows the same information
in a different format below the header.

**Fix:** Do not restore secondary args post-completion. Instead, clear the microcopy
slot entirely (or show nothing). Secondary args (input metadata) were useful during
streaming to give context; after completion the result summary is authoritative.
The `F1` fix (`_completed_at` → "completed Xs ago") is a better use of this slot.

```python
def clear_microcopy(self) -> None:
    self._microcopy_active = False
    mc = self._mc_widget()
    if mc is None:
        return
    mc.remove_class("--active")
    mc.remove_class("--secondary-args")
    mc.update("")
    # secondary args intentionally NOT restored post-completion
```

**Tests:** 2 (microcopy cleared post-completion, secondary args not restored)

---

### G3 — Chip tone-style dict hardcoded inline in `_render_footer` (P2)

**File:** `tool_panel.py:169–175`

```python
tone_style = {
    "success": "bold green", "warning": "bold yellow", "error": "bold red",
    "accent": "bold cyan", "neutral": "dim",
}.get(chip.tone, "dim")
```

Identical mapping also exists in `set_result_summary_v4()` for promoted chips
(`tool_panel.py:449`). Any change to chip colors requires two edits.

**Fix:** Extract to module-level constant `_TONE_STYLES: dict[str, str]` in
`tool_panel.py`. Both sites reference it.

**Tests:** 0 (refactor; covered by existing chip render tests)

---

## Theme H — MCP-Specific

### H1 — MCP `parse`/`signal` error kinds have no remediation hint (P1)

**File:** `tool_result_parse.py` — MCP parser section

Current remediation coverage (from `Chip.remediation`):
- `disconnected` → "restart or check server logs"
- `auth` → "re-authenticate with /mcp auth"

Missing:
- `parse` (malformed JSON from MCP server) → no hint
- `signal` (killed by OS signal) → no hint
- `timeout` → no hint (though this appears in shell/web too)

**Fix:** In the MCP result parser, add remediation hints:
- `parse` error chip: `remediation = "check server output — invalid JSON response"`
- `signal` error chip: `remediation = "server may have crashed — check logs"`
- `timeout` error chip: `remediation = "increase timeout or check server load"`

**Tests:** 3 (parse chip has remediation, signal chip has remediation, timeout chip has remediation)

---

## Implementation Plan

### Phase 1 — P0 drops + critical wiring (est. 12 tests)

**Issues:** A1, A2, D1, E2

| Change | File |
|--------|------|
| Add `edit_cmd`, `open_url` to `_IMPLEMENTED_ACTIONS` | `tool_panel.py` |
| Implement `action_edit_cmd()` → `app._set_input_text(payload)` | `tool_panel.py` |
| Implement `action_open_url()` → open URL from artifact/payload | `tool_panel.py` |
| Fix `open_primary` fallback to include `kind="url"` artifacts | `tool_panel.py` |
| Fix error-expansion to ignore `_user_collapse_override` | `tool_panel.py` |
| Remove dead `action_open_first()` method; route footer chip through `open_primary` | `tool_panel.py` |
| Reassign `edit_cmd` binding to `E` (resolve `e` collision with `copy_err`) | `tool_panel.py` |

**New test file:** `tests/tui/test_ux_phase4_p1.py` (12 tests)

---

### Phase 2 — P1 behaviour fixes (est. 22 tests)

**Issues:** B1, B2, B3, C1, D2, E1, H1

| Change | File |
|--------|------|
| Error-kind icon override in icon slot during `_render_v4()` | `tool_blocks.py` |
| Suppress `{N}L` tail when `_primary_hero` set | `tool_blocks.py` |
| MCP microcopy fallback to tool name fragment | `streaming_microcopy.py` |
| `J`/`K` page-scroll, `<`/`>` top/bottom bindings | `tool_panel.py` |
| Artifact chips as Button widgets with click handlers | `tool_panel.py` |
| `?` help overlay using Info overlay pattern | `tool_panel.py`, `overlays.py` |
| MCP parse/signal/timeout remediation hints | `tool_result_parse.py` |

**New test file:** `tests/tui/test_ux_phase4_p2.py` (22 tests)

---

### Phase 3 — P2 polish (est. 19 tests)

**Issues:** B4, C2, C3, D3, D4, F1, G1, G2, G3

| Change | File |
|--------|------|
| Fix flash timer/TTL alignment (1.2s both) | `tool_panel.py` |
| `f` follow-tail binding + `_follow_tail` attr on STB | `tool_panel.py`, `tool_blocks.py` |
| `ShellRenderer.finalize()` JSON/YAML detection + re-render | `body_renderer.py` |
| Join multiple remediation hints with `·` separator | `tool_panel.py` |
| Add `C/H/I/u/E` to `_build_hint_text()` | `tool_panel.py` |
| `_completed_at` → "completed Xs ago" microcopy via `set_timer` | `tool_panel.py`, `tool_blocks.py` |
| `--focus-hint` CSS border-top separator | `hermes.tcss` |
| Clear secondary args on completion (no post-completion restore) | `tool_blocks.py` |
| Extract `_TONE_STYLES` module constant | `tool_panel.py` |

**New test file:** `tests/tui/test_ux_phase4_p3.py` (19 tests)

---

## Architecture Notes

### `action_edit_cmd` + input pre-population
`HermesApp._set_input_text(text)` — check if this method exists; if not, use
`self.app.query_one(HermesInput).value = text`. Must call from event loop thread
(ToolPanel action already on loop).

### Artifact chip buttons
`FooterPane` currently composes `_content = Static(...)`. For artifact buttons, add
them in `_render_footer()` via `self.mount(Button(..., classes="--artifact-chip"))`.
Must remove old chip buttons before re-render (same pattern as `--artifact-overflow`).
Button CSS: `height: 1; border: none; background: transparent; min-width: 0`.

### `?` help overlay
Reuse `InfoOverlay` pattern from `overlays.py`. Content is a static `Markdown` widget
with the binding table. Mount at `ToolPanel.LAYER` or app-level. Add
`ToolPanelHelp` to `_dismiss_all_info_overlays` list and escape priority block.

### `_follow_tail` → window advance
In `StreamingToolBlock.append_line()`, after appending to `_all_plain`:
```python
if self._follow_tail:
    total = len(self._all_plain)
    self.rerender_window(max(0, total - self._visible_cap), total)
```
This creates a repaint per line — acceptable because `_visible_cap` is 200 and
`rerender_window` batches. Consider debounce: only re-render every 5 lines.

### `ShellRenderer.finalize` JSON detection
```python
def finalize(self, all_plain, **kw):
    text = "\n".join(all_plain).strip()
    if text.startswith(("{", "[")):
        try:
            json.loads(text)
            return Syntax(text, "json", line_numbers=False, theme="monokai")
        except Exception:
            pass
    if text.startswith("---"):
        return Syntax(text, "yaml", line_numbers=False, theme="monokai")
    return None
```

---

## Known Backlog (not in this pass)

- Browse mode visual markers (gutter pips, minimap) — `/home/xush/.hermes/tui-browse-mode-markers-spec.md`
- Citations & SourcesBar (Phase B) — `/home/xush/.hermes/tui-citations-sourcesbar-spec.md`
- `_classify_args` / `_classify_by_schema` deduplication (P3 code quality)
- AGENT collapse threshold tuning (threshold=5 for think/plan vs 15 now)
- `_completed_at` → auto-expire-collapse after 30s idle (speculative)
