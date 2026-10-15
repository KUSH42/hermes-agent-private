# Tool Call UX Audit Pass 6 — Output Panel + Tool Blocks

**Status:** Approved
**Date:** 2026-04-22
**Branch base:** `feat/textual-migration`
**Scope:** `hermes_cli/tui/widgets/{__init__,message_panel}.py`, `tool_blocks/{_header,_shared,_streaming}.py`, `sub_agent_panel.py`, `child_panel.py`, `tool_panel.py`, `tool_panel_mini.py`, `app.py`, `hermes.tcss`

Addresses 19 findings from the 2026-04-22 output-pane audit. Grouped by theme (A–I) following audit letters. Each fix specifies file, function/line, change, and acceptance test.

---

## Phase 0 — Preconditions

- Work from `feat/textual-migration`.
- Branch: `fix/tool-ux-pass6`.
- Keep each theme in a separate commit so a theme can be reverted independently.
- Tests under `tests/tui/`; run only targeted test files per pass (full suite takes 16+ min).

---

## Files Changed

| File | Changes |
|------|---------|
| `hermes_cli/tui/widgets/message_panel.py` | E1: re-enable ThinkingWidget; I1: collapsed stub glyph |
| `hermes_cli/tui/widgets/__init__.py` | E1: deactivate() already wired in flush_live — no change needed; B1: deferred collapse trigger in watch_scroll_y |
| `hermes_cli/tui/app.py` | E1: activate() call in watch_agent_running |
| `hermes_cli/tui/tool_panel.py` | D1: add_class("tool-panel--error"); C2: synthesize retry action; A2: remove chip promotion; A3: exact dedup; B1: defer auto-collapse; B2: multi-tick age; B3: mini hover handlers; G1: keybind swap; G2: hint cap |
| `hermes_cli/tui/tool_blocks/_header.py` | A1: _trim_tail helper; A2: remove line-count from header tail |
| `hermes_cli/tui/tool_blocks/_shared.py` | D2: OmissionBar narrow collapse; H1: visible_cap param |
| `hermes_cli/tui/tool_blocks/_streaming.py` | D3: force cap bar on truncation; H1: pass visible_cap to set_counts |
| `hermes_cli/tui/sub_agent_panel.py` | F1: binary Space + c compact; F3: depth clamp |
| `hermes_cli/tui/child_panel.py` | F2: watch_collapsed wire-up + Enter binding; F3: depth clamp |
| `hermes_cli/tui/tool_panel_mini.py` | B3: watch_mouse_hover + _expand() class-based |
| `hermes_cli/tui/hermes.tcss` | C1: heavier error banner; D1: compact error footer; B3: --minified class; I1: reasoning-collapsed tint |

---

## Theme E — Thinking state feedback **(P0 first)**

### E1. Re-enable ThinkingWidget

**File:** `widgets/message_panel.py:32-137`

**Change:**
- Replace `DEFAULT_CSS = "ThinkingWidget { height: 0; display: none; }"` with:
  ```
  ThinkingWidget { height: 0; display: none; }
  ThinkingWidget.--active { height: 3; display: block; }
  ```
- `activate()`: add `--active` class, start `_shimmer_timer = self.set_interval(0.25, self._tick_shimmer)`, call `_build_helix_if_needed()`. Guard: if `_shimmer_timer is not None` return immediately (idempotent).
- `deactivate()`: if `_shimmer_timer is not None`, stop and set to None; `remove_class("--active")`.

**Wire-up:**
- `activate()`: in `hermes_cli/tui/app.py` `watch_agent_running(self, value: bool)`, inside the `if value:` branch, after `output.reset_turn_capture()`, add:
  ```python
  try:
      output.query_one(ThinkingWidget).activate()
  except NoMatches:
      pass
  ```
- `deactivate()`: already called from `OutputPanel.flush_live()` (line ~373) via `self.query_one(ThinkingWidget).deactivate()` — no change needed there.

**Acceptance:**
- Between user submit and first assistant chunk, three terminal rows show the braille helix + "Thinking…" with cycling dots.
- Timer stops and widget collapses when `flush_live()` fires (first response chunk, tool start, or agent idle).
- Second `activate()` call while timer is running is a no-op.

**Test:** `tests/tui/test_thinking_widget_activate.py` — mount widget, call activate, tick 3 timer intervals, assert frame advances and `_dot_phase` cycles; call deactivate, assert height=0 and `_shimmer_timer is None`.

---

## Theme D — Density / compact mode

### D1. Keep error footer visible in compact

**File:** `hermes.tcss:583-584` and `tool_panel.py` `set_result_summary`

**Part A — add the CSS class to the ToolPanel element:**
In `tool_panel.py` `set_result_summary`, after `final_state = "error" if summary.is_error else "ok"`, add:
```python
if summary.is_error:
    self.add_class("tool-panel--error")
else:
    self.remove_class("tool-panel--error")
```
Note: `tool-panel--error` is already in `COMPONENT_CLASSES` (line 447) but was never applied to the ToolPanel instance itself. This wires the class.

**Part B — CSS rule:**
Replace
```
HermesApp.density-compact ToolPanel FooterPane         { display: none; }
HermesApp.density-compact ToolPanel:focus FooterPane   { display: block; }
```
with
```
HermesApp.density-compact ToolPanel FooterPane                   { display: none; }
HermesApp.density-compact ToolPanel:focus FooterPane             { display: block; }
HermesApp.density-compact ToolPanel.tool-panel--error FooterPane { display: block; }
```

**Acceptance:** In compact density, a failed tool call shows FooterPane (chips, stderr_tail, retry action) without focus. Success calls remain footer-hidden until focused.

**Test:** `tests/tui/test_compact_error_footer.py` — mount ToolPanel, call `set_result_summary` with `is_error=True`, set app class `density-compact`, assert `_footer_pane.styles.display != "none"`.

### D2. OmissionBar narrow-width collapse

**File:** `tool_blocks/_shared.py` `OmissionBar`

**Change:**
- In `on_resize`, when crossing `THRESHOLD_NARROW`, set an instance flag `self._narrow = True/False` and call `self._sync_narrow_layout()`.
- `_sync_narrow_layout()`:
  - narrow=True: hide buttons `.--ob-up`, `.--ob-down-all` (keeping only `[reset]` and `[↓]` on bottom bar). Show the count label only if it fits. Change `[↓]` label to `[↓pg]` (fixed width, no dynamic N).
  - narrow=False: restore all buttons to original labels.
- Keep ContextMenu out of scope — the overflow-menu approach is too complex for this bar; simple button hiding is sufficient.

**Acceptance:** At width < `THRESHOLD_NARROW` (60), bottom bar shows 2 buttons (`[reset]`, `[↓pg]`). Above threshold, full 4 buttons.

**Test:** `tests/tui/test_omission_bar_narrow.py`.

### D3. Force-mount cap message when truncation exists

**File:** `tool_blocks/_streaming.py:555-600` `_refresh_omission_bars`

**Change:** After the existing `show_bottom = visible_end < total` logic, add:
```python
if not show_bottom and getattr(self, "_truncated_line_count", 0) > 0:  # _truncated_line_count pre-existing
    show_bottom = True
    cap_msg = f"1 line truncated (>{_VISIBLE_CAP} chars)"
    # Only show cap_msg; hide navigation buttons when all lines visible
    # _omission_bar_bottom is pre-existing, set by _build_omission_bars()
    _bar = getattr(self, "_omission_bar_bottom", None)
    if _bar is not None:
        _bar.set_counts(
            visible_start=0,
            visible_end=total,
            total=total,
            cap_msg=cap_msg,
            visible_cap=getattr(self, "_visible_cap", _VISIBLE_CAP),
        )
        try:
            _bar.query_one(".--ob-up", Button).display = False
            _bar.query_one(".--ob-down", Button).display = False
            _bar.query_one(".--ob-down-all", Button).display = False
        except NoMatches:
            pass
```
Note: `.--ob-down` (the single-page scroll button) is hidden here — hiding it in truncation mode is safe even if D2 narrow-mode is also active (narrow mode already hides the other buttons; D3 additionally suppresses `.--ob-down` when showing cap-only).

**Acceptance:** A 3-line tool call with one 10 KB line truncated shows the cap message bar with truncation text even when no lines are hidden.

**Test:** `tests/tui/test_truncation_visible.py`.

---

## Theme C — Error communication

### C1. Heavier error banner

**File:** `hermes.tcss:670`

**Change:** Replace
```
StreamingToolBlock .error-banner { color: $error; padding: 0 1; height: 1; }
```
with
```
.error-banner {
    color: $error;
    background: $error 10%;
    border-left: vkey $error 80%;
    padding: 0 1;
    height: auto;
    max-height: 3;
    overflow: hidden;
}
```

Dropping the `StreamingToolBlock ` prefix means static `ToolBlock` errors (diff/file) also get styling.

**Acceptance:** Error banner on a failed shell or failed diff tool has background tint + left gutter + up to 3 wrapped remediation lines.

**Test:** `tests/tui/test_error_banner_style.py` — check CSS classes and styles applied to `.error-banner` Static.

### C2. Surface retry as a visible footer action

**File:** `tool_panel.py` `set_result_summary` / `FooterPane._render_footer`

**Change:** In `FooterPane._render_footer`, at the start of the action row rendering block, when `summary.is_error` and no `retry`-kind action in `summary.actions`, prepend a synthesized retry action:
```python
from hermes_cli.tui.tool_result_parse import Action

actions_to_render = list(summary.actions)
if summary.is_error and not any(a.kind == "retry" for a in actions_to_render):
    actions_to_render.insert(0, Action(
        label="retry",
        hotkey="r",
        kind="retry",
        payload=None,
    ))
```
Note field order is `label, hotkey, kind, payload` (matches `Action` dataclass definition in `tool_result_parse.py:189`).

**Acceptance:** Every failed tool call shows `[r] retry` in the footer action row regardless of server-emitted actions.

**Test:** `tests/tui/test_retry_always_shown.py`.

---

## Theme A — Header bar overload

### A1. Bound tail and trim right-first

**File:** `tool_blocks/_header.py` `_render_v4`

**Problem:** `tail` is built as a single `rich.Text` object — individual components can't be removed after-the-fact. Instead, build tail as a list of named segments, then trim by dropping from lowest-priority end.

**Change:** Introduce `_TailSegment = tuple[str, Text]` (name, text). Build tail as:
```python
tail_segments: list[tuple[str, Text]] = []
# Add in priority order (highest last = first to drop):
if self._browse_badge: tail_segments.append(("badge", Text(...)))
if spinner: tail_segments.append(("spinner", Text(...)))
if duration: tail_segments.append(("duration", Text(...)))
if primary_hero: tail_segments.append(("hero", Text(...)))
for chip in chips: tail_segments.append(("chip", Text(...)))
if diff_counts: tail_segments.append(("diff", Text(...)))
elif line_count: tail_segments.append(("linecount", Text(...)))
if has_affordances: tail_segments.append(("chevron", Text(...)))
if flash: tail_segments.append(("flash", Text(...)))
if stderr_warn: tail_segments.append(("stderrwarn", Text(...)))
```

Define drop order (drop from end of this list first): `flash`, `stderr_warn`, `linecount`, `chevron`, `diff`, `chip` (last first), `hero` (truncate to 20 cells before dropping).

Extract helper:
```python
MIN_LABEL_CELLS = 12

def _trim_tail_segments(
    segments: list[tuple[str, Text]],
    budget: int,
) -> list[tuple[str, Text]]:
    DROP_ORDER = ["flash", "stderrwarn", "linecount", "chevron", "diff", "chip", "hero"]
    result = list(segments)
    total_w = sum(s.cell_len for _, s in result)
    for name in DROP_ORDER:
        if total_w <= budget:
            break
        # Remove last occurrence of this name
        for i in reversed(range(len(result))):
            if result[i][0] == name:
                total_w -= result[i][1].cell_len
                result.pop(i)
                break
    return result
```

In `_render_v4`:
```python
term_w = self.size.width
FIXED_PREFIX_W = gutter_w + icon_cell_w + space_after_icon + shell_prompt_w
tail_budget = max(0, term_w - FIXED_PREFIX_W - MIN_LABEL_CELLS - 2) if term_w > 0 else 80
tail_segments = _trim_tail_segments(tail_segments, tail_budget)
tail = Text()
for _, seg in tail_segments:
    tail.append_text(seg)
```

**Acceptance:** On 50-col terminal with long primary_hero + 2 chips + duration, header renders on one row, label always shows at least 12 cells.

**Test:** `tests/tui/test_header_tail_trim.py` — parametrized across widths 40/60/80/120.

### A2. Single canonical home per fact

**File:** `tool_panel.py:816-837` + `tool_blocks/_header.py:250-251`

**Rules:**
- Primary hero → ToolHeader only. Keep as-is.
- Diff counts (+/-) → ToolHeader only. Keep as-is.
- Line count → ToolHeaderBar only. In `_header.py` `_render_v4` (segment build after A1), remove the `("linecount", ...)` segment entirely.
- Chips → FooterPane only. In `tool_panel.py:826-832`, remove the loop that sets `header._header_chips`; set `header._header_chips = []` unconditionally.

`_header_chips` stays as an attribute (to avoid breaking downstream test stubs that check it) but is always empty after this change.

**Acceptance:** No fact appears in more than one widget simultaneously. Line count visible only in ToolHeaderBar; chips visible only in FooterPane.

**Test:** `tests/tui/test_fact_canonicalization.py` — render header and footer, assert chip text absent from header rendered output; line count absent from header, present in ToolHeaderBar.

### A3. Chip dedup uses exact match

**File:** `tool_panel.py:825`

**Change:** `if chip.text in primary_text: continue` → `if chip.text.strip() == primary_text.strip(): continue`

**Test:** `tests/tui/test_chip_dedup_exact.py` — primary="exit 0", chip="0" → chip kept; primary="ok", chip="ok" → chip dropped.

---

## Theme B — Completion transitions

### B1. Don't auto-collapse when user is reading

**File:** `tool_panel.py` `_apply_complete_auto_collapse` + `widgets/__init__.py` `OutputPanel.watch_scroll_y`

**Part A — guard in `_apply_complete_auto_collapse`:**
```python
def _apply_complete_auto_collapse(self) -> None:
    if getattr(self, "_user_collapse_override", False):  # pre-existing attr; getattr for safety
        return
    # Guard: don't collapse while user is focused on or reading this panel
    if self.has_focus or bool(list(self.query("*:focus"))):
        self._should_auto_collapse = True
        return
    try:
        output = self.app.query_one("#output-panel")
        if getattr(output, "_user_scrolled_up", False):
            # Check if user is inside this block's visible window
            block = getattr(self, "_block", None)  # pre-existing attr set in _maybe_open_block
            if block is not None:
                vs = getattr(block, "_visible_start", 0)
                vc = getattr(block, "_visible_count", 0)
                total = len(getattr(block, "_all_plain", []))
                if total > 0 and (vs + vc) < total:
                    self._should_auto_collapse = True
                    return
    except Exception:
        pass
    self._should_auto_collapse = False
    # ... rest of existing collapse logic unchanged
```

Add `self._should_auto_collapse: bool = False` to `__init__`.

**Part B — deferred trigger in `OutputPanel.watch_scroll_y`:**
After the existing `_user_scrolled_up = False` reset and tail dismiss, add:
```python
# Trigger any deferred auto-collapses now that user is at the live edge
from hermes_cli.tui.tool_panel import ToolPanel as _TP
for panel in self.query(_TP):
    if getattr(panel, "_should_auto_collapse", False):
        panel._apply_complete_auto_collapse()
```

**Acceptance:** Long streaming tool completes while user is scrolled up → stays expanded. Scrolling to live edge triggers the deferred collapse with existing 1.2s flash.

**Test:** `tests/tui/test_auto_collapse_defer.py`.

### B2. Age microcopy multi-tick + lifecycle-safe

**File:** `tool_panel.py:807-813`

**Change:** Replace the one-shot timer with a scheduled series, guarded for lifecycle:
```python
def _schedule_age_ticks(self) -> None:
    for delay in (10.0, 60.0, 300.0):
        self.set_timer(delay, self._tick_age)

def _tick_age(self) -> None:
    if not self.is_mounted:
        return
    completed_at = getattr(self, "_completed_at", None)  # pre-existing attr set in set_result_summary
    if completed_at is None:
        return
    elapsed = int(time.monotonic() - completed_at)
    block = getattr(self, "_block", None)  # pre-existing attr set in _maybe_open_block
    if block is None or not getattr(block, "is_mounted", False):
        return
    if hasattr(block, "set_age_microcopy"):
        block.set_age_microcopy(_format_age(elapsed))

def _format_age(elapsed_s: int) -> str:
    if elapsed_s < 60:
        return f"completed {elapsed_s}s ago"
    if elapsed_s < 3600:
        return f"completed {elapsed_s // 60}m ago"
    return f"completed {elapsed_s // 3600}h ago"
```

In `set_result_summary`, replace `self.set_timer(10.0, _show_age)` with `self._schedule_age_ticks()`.

`_format_age` is a module-level helper in `tool_panel.py`.

No `on_unmount` needed — Textual cancels pending timers on widget removal automatically.

**Acceptance:** Microcopy updates at 10s ("completed 10s ago"), 1m ("completed 1m ago"), 5m ("completed 5m ago"). No exception if block evicted before any tick.

**Test:** `tests/tui/test_age_microcopy_lifecycle.py`.

### B3. Mini-mode swap with visual bridge

**File:** `tool_panel.py:763-783` + `hermes.tcss`

**CSS-only approach is infeasible** (CSS `+` selects forward siblings; `ToolPanel` precedes `ToolPanelMini` in DOM so `ToolPanelMini:hover + ToolPanel.--minified` has wrong direction and `:has()` is not supported in Textual TCSS).

**Python-driven approach:**

**In `tool_panel.py` `_maybe_activate_mini`:** replace `self.display = False` with `self.add_class("--minified")`. The rest of the method is unchanged.

**In `hermes_cli/tui/tool_panel_mini.py`:**

`ToolPanelMini` already receives `source_panel: Widget` and stores it as `self._source_panel`.

1. Add `watch_mouse_hover` to show/hide source panel on hover:
   ```python
   def watch_mouse_hover(self, value: bool) -> None:
       src = self._source_panel  # pre-existing: set in __init__ from source_panel param
       if src is not None and src.is_mounted:
           if value:
               src.remove_class("--minified")
           else:
               src.add_class("--minified")
   ```
   (`mouse_hover` is a built-in reactive on `Widget` in Textual 8.x — no extra setup needed.)

2. Update `_expand()` to use the new class-based approach:
   ```python
   def _expand(self) -> None:
       self._show_toast_once()
       self._source_panel.remove_class("--minified")  # pre-existing attr; was: self._source_panel.display = True
       self.remove()
   ```

TCSS addition:
```
ToolPanel.--minified {
    height: 0;
    overflow: hidden;
}
```
No CSS transition — `height: auto` transitions are unreliable in Textual. Snap on hover is acceptable.

**Acceptance:** After mini swap, hovering the mini row reveals the original panel; mouse-leave re-collapses it. Clicking/Enter still fully expands (removes mini widget).

**Test:** `tests/tui/test_mini_swap_transition.py` — set `mouse_hover=True` on mini widget, assert source panel loses `--minified` class; set `False`, assert class re-added; call `_expand()`, assert source visible and mini removed.

---

## Theme F — Nested agents

### F1. Space toggles binary; introduce `c` for compact

**File:** `sub_agent_panel.py:89-94,199-201`

**Change:**
- Replace `Binding("space", "cycle_collapse", show=False)` with `Binding("space", "toggle_collapse", show=False)`.
- Add `Binding("c", "toggle_compact", show=False)`.
- Replace `action_cycle_collapse` with:
  ```python
  def action_toggle_collapse(self) -> None:
      if self.collapse_state == CollapseState.COLLAPSED:
          self.collapse_state = CollapseState.EXPANDED
      else:
          self.collapse_state = CollapseState.COLLAPSED

  def action_toggle_compact(self) -> None:
      if self.collapse_state == CollapseState.COMPACT:
          self.collapse_state = CollapseState.EXPANDED
      else:
          self.collapse_state = CollapseState.COMPACT
  ```

**Acceptance:** Space on SubAgentPanel toggles EXPANDED↔COLLAPSED (two-state); `c` toggles EXPANDED↔COMPACT.

**Test:** `tests/tui/test_subagent_bindings.py`.

### F2. ChildPanel Enter wire-up (binary collapse)

**File:** `child_panel.py`

**Background:** ChildPanel extends ToolPanel (binary `collapsed` reactive), NOT SubAgentPanel — so it has no `CollapseState`/compact mode. The original bug is that `watch_collapsed(self, old, new)` is `pass` (line 43-44), so toggling `collapsed` has no visible effect and Enter (which calls `action_toggle_collapse`) appears broken.

**Change:**
1. Implement `watch_collapsed`:
   ```python
   def watch_collapsed(self, old: bool, new: bool) -> None:
       try:
           self.query_one(".tool-body-container").display = not new
       except NoMatches:
           pass
   ```
2. Add `action_toggle_collapse` explicitly (do not rely on ToolPanel MRO — ToolPanel may name its collapse action differently):
   ```python
   def action_toggle_collapse(self) -> None:
       self.collapsed = not self.collapsed
   ```
3. Add Enter binding:
   ```python
   BINDINGS = [
       *ToolPanel.BINDINGS,
       Binding("enter", "toggle_collapse", show=False, priority=True),
   ]
   ```

**Acceptance:** Enter on a focused ChildPanel hides/shows the body (same as Space). No visual gap when collapsed — body container display=none.

**Test:** `tests/tui/test_child_panel_enter.py`.

### F3. Clamp depth class to 3

**File:** `sub_agent_panel.py:111-112`, `child_panel.py:23-24`

**Change:**
```python
if depth >= 1:
    self.add_class(f"--depth-{min(depth, 3)}")
```

**Acceptance:** depth=5 panel renders with depth-3 indent (padding-left: 6); no missing CSS class warning.

**Test:** `tests/tui/test_depth_clamp.py`.

---

## Theme G — Hints & discoverability

### G1. Swap `?` and `F1` to vim-style conventions

**File:** `tool_panel.py:478-481`

**Current state** (set by a prior pass — A1 moved help to F1, D1 put context-menu on `?`):
```python
Binding("f1",            "show_help",         "Keys", show=False),
Binding("question_mark", "show_context_menu",  "Menu", show=False),
```

**Change to:**
```python
Binding("question_mark", "show_help",         "Help", show=False),
Binding("f1",            "show_context_menu",  "Menu", show=False),
```
Rationale: vim-style TUIs conventionally use `?` for help; `F1` for menus. Right-click still works for context menu via `_header.py on_click`.
Note: `action_show_help` and `action_show_context_menu` are pre-existing methods on `ToolPanel` — this change only reassigns which key triggers each.

Update `_build_hint_text` anywhere it emits `"? menu"` → emit `"? help"` instead.

**Acceptance:** `?` on a focused ToolPanel opens the `ToolPanelHelpOverlay`; `F1` opens context menu at header center.

**Test:** `tests/tui/test_help_keybind.py`.

### G2. Cap hints at 6; group with dividers

**File:** `tool_panel.py:1400-1496` `_build_hint_text`

**Change:**
- Change `max_hints = 3 if narrow else len(hints)` to `max_hints = 3 if narrow else 6`.
- After slicing, if `len(hints) > max_hints`, append a single dim `"  ? more"` entry.
- Replace the two-space gap between hints with `" │ "` separator in dim style.

**Acceptance:** Hint row on 140-col terminal shows ≤6 key-hints + "? more" overflow indicator if truncated.

**Test:** `tests/tui/test_hint_row_cap.py`.

---

## Theme H — OmissionBar + caps

### H1. Honour per-block `_visible_cap`

**File:** `tool_blocks/_shared.py:509-600` `OmissionBar.set_counts`, `tool_blocks/_streaming.py` `_refresh_omission_bars`

**Change in `set_counts` signature:**
```python
def set_counts(
    self,
    visible_start: int,
    visible_end: int,
    total: int,
    above: int | None = None,
    below: int | None = None,
    cap_msg: str | None = None,
    visible_cap: int = _VISIBLE_CAP,   # new
) -> None:
```

Replace the `at_default` check from:
```python
at_default = (
    visible_start == 0
    and (visible_end - visible_start) <= _VISIBLE_CAP
)
```
to:
```python
at_default = (
    visible_start == 0
    and (visible_end - visible_start) <= visible_cap
)
```

**Change in `_refresh_omission_bars`** (`_streaming.py`): pass `visible_cap=getattr(self, "_visible_cap", _VISIBLE_CAP)` to both `set_counts` calls.

**Acceptance:** With `display.tool_visible_cap=500` in config, reset button stays disabled until visible window exceeds 500 lines.

**Test:** `tests/tui/test_omission_bar_cap.py`.

---

## Theme I — Reasoning panel

### I1. Collapsed stub as clear affordance

**File:** `widgets/message_panel.py:209-226` `_update_collapsed_stub` + `hermes.tcss`

**Change in `_update_collapsed_stub`:**
```python
def _update_collapsed_stub(self) -> None:
    # _plain_lines and _collapsed_stub are pre-existing ReasoningPanel ivars (list[str] and Static)
    n = len(self._plain_lines)
    try:
        k = self.app.get_css_variables().get("primary", "#5f87d7")
    except Exception:
        k = "#5f87d7"
    t = Text()
    t.append("▸ ", style=f"bold {k}")
    t.append(f"Reasoning collapsed · {n}L · ", style="dim")
    t.append("click to expand", style=f"dim {k}")
    self._collapsed_stub.update(t)
```

TCSS addition (after existing `ReasoningPanel #reasoning-collapsed` rule):
```
ReasoningPanel #reasoning-collapsed {
    background: $primary 5%;
    padding: 0 1;
    height: 1;
    display: none;
}
```
(Replaces existing `height: 1; display: none;` — same values, now with background tint.)

**Acceptance:** Collapsed reasoning row has background tint + bold glyph + primary-colored "click to expand" — visually distinguishable from a blank gap.

**Test:** `tests/tui/test_reasoning_collapsed_stub.py`.

---

## Systemic cleanup (deferred if out of budget)

- **S1.** Delete dead preview paths: `BodyPane._update_preview` and `ToolPanel.watch_detail_level` compat actions (`action_set_level_0/1/2/3`, `action_cycle_detail_forward/reverse`, `action_toggle_l1_l2`).
- **S2.** Deduplicate `action_copy_output` (pyperclip) vs `action_copy_body` — keep `action_copy_body`; `y` and `c` both route to it.
- **S3.** Remove `_header_chips` rendering path from `_header.py` `_render_v4` once A2 lands (always empty, dead segment).

---

## Test budget

- 19 new test files, ~45 tests total (2–3 assertions per file average).
- All targeted (per-file) runs; no full `tests/tui/` execution needed.
- Per feedback: one discovery run → fix all → one verification run.

## Rollout order

1. **E1** — thinking widget (P0, isolated, no deps).
2. **C1 + C2** — error banner weight + retry visibility (P0 safety).
3. **D1** — compact error footer (one CSS rule + one `add_class` call).
4. **A1 + A2 + A3** — header canonicalization (biggest refactor; gate with tests before proceeding).
5. **B1 + B2 + B3** — completion UX.
6. **F1–F3** — nested agent bindings.
7. **G1 + G2** — keybind convention + hint row cap.
8. **D2 + D3 + H1** — OmissionBar polish.
9. **I1** — reasoning stub.
10. **S1–S3** — cleanup if time permits.

Each step lands as its own commit on `fix/tool-ux-pass6`; PR into `feat/textual-migration`.
