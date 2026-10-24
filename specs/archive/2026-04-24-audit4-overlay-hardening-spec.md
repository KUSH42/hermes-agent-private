# TUI Audit 4 — Overlay Hardening Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** INTR-02, CONFIG-01, REF-01, TRIGGER-03
**Test file:** `tests/tui/test_audit4_overlay_hardening.py`
**Estimated tests:** 24

---

## Summary

Four P1 issues requiring non-trivial overlay changes but no architectural extraction. INTR-02 fixes the Enter-ambiguity between diff-scroll and choice-confirm in the approval overlay. CONFIG-01 promotes YOLO and behavioral tabs above cosmetic tabs with a visual divider. REF-01 replaces the context-growth sparkline with a turn-by-turn token table and context-fill threshold. TRIGGER-03 converts HelpOverlay from a single slash-command list to a two-tab `Commands | Keys` reference and retires `KeymapOverlay` from `_legacy.py`.

---

## INTR-02 — Enter confirms choice only when focus is on choice row, not diff pane

### Problem

`overlays/interrupt.py:949`: `confirm_choice()` fires whenever Enter is pressed while the overlay is active, without checking which child has focus:

```python
def confirm_choice(self) -> None:
    if _time.monotonic() < self._enter_blocked_until:
        return
    payload = self._current_payload
    if payload is None or not payload.choices:
        self.dismiss_current("")
        return
    chosen = payload.choices[payload.selected]
    # A-2 double-Enter guard applies only to "always"/"session" kinds
    ...
```

`_render_approval` (`interrupt.py:573`) mounts `CopyableRichLog#approval-diff` (`can_focus=True` by its class) before the `#approval-choices` Static. Tab focus cycles into the diff pane. A user tabbing into the diff and pressing Enter to page-down instead confirms the currently-selected choice — which may be `"always"` (a destructive permanent grant).

### Fix

**Step 1 — Add focus guard in `confirm_choice`:**

```python
def confirm_choice(self) -> None:
    # Block Enter when the diff pane has focus (user is scrolling diff, not confirming)
    if self._diff_has_focus():
        return
    if _time.monotonic() < self._enter_blocked_until:
        return
    ...remainder unchanged...
```

**Step 2 — Add `_diff_has_focus` helper:**

```python
def _diff_has_focus(self) -> bool:
    """Return True when the approval diff log is the focused widget."""
    try:
        diff = self.query_one("#approval-diff")
        return self.screen.focused is diff
    except Exception:
        return False
```

**Step 3 — Visual cue: diff-focus chip in countdown strip.**

When `#approval-diff` has focus, the countdown strip (`#interrupt-countdown`) should show `"[diff] ↑↓ to scroll · Tab to return"` instead of the countdown bar. This communicates to the user that Enter is inactive:

```python
def _refresh_countdown_display(self) -> None:
    payload = self._current_payload
    if payload is None:
        return
    try:
        w = self.query_one("#interrupt-countdown", Static)
    except NoMatches:
        return
    # NEW: diff-focus takes priority over countdown display
    if self._diff_has_focus():
        w.update("[dim][diff] ↑↓ to scroll · Tab to return to choices[/dim]")
        return
    if payload.countdown_s is None:
        return
    ...remainder unchanged...
```

**Step 4 — Refresh on focus events.** Override `on_descendant_focus` and `on_descendant_blur` to call `_refresh_countdown_display()`:

```python
def on_descendant_focus(self, event: events.DescendantFocus) -> None:
    self._refresh_countdown_display()

def on_descendant_blur(self, event: events.DescendantBlur) -> None:
    self._refresh_countdown_display()
```

### Behavior table

| Focused widget | Enter action | Countdown strip |
|----------------|--------------|-----------------|
| Overlay / `#approval-choices` | Confirm choice (existing behavior) | Countdown or A-2 prompt |
| `#approval-diff` | **No-op** (Enter blocked) | `[diff] ↑↓ to scroll · Tab to return` |

### Tests (6)

- `test_confirm_choice_blocked_when_diff_focused` — mock `screen.focused` to diff log; call `confirm_choice()`; assert `dismiss_current` NOT called
- `test_confirm_choice_fires_when_overlay_focused` — mock `screen.focused` to overlay itself; call `confirm_choice()`; assert `dismiss_current` called
- `test_diff_has_focus_returns_true_when_diff_focused` — mock `query_one("#approval-diff")` returning mock widget; set `screen.focused` to that widget; assert `_diff_has_focus()` is True
- `test_diff_has_focus_returns_false_when_choices_focused` — set `screen.focused` to choices widget; assert `_diff_has_focus()` is False
- `test_countdown_shows_diff_hint_when_diff_focused` — mock `_diff_has_focus` returning True; call `_refresh_countdown_display`; assert countdown Static updated with `"[diff]"` text
- `test_countdown_shows_timer_when_diff_not_focused` — mock `_diff_has_focus` returning False, payload with `countdown_s=5`; assert countdown Static updated with progress bar text

---

## CONFIG-01 — ConfigOverlay tab grouping: behavioral vs cosmetic

### Problem

`overlays/config.py:41-49` — 7 tabs in flat order: `model / skin / syntax / options / reasoning / verbose / yolo`. YOLO (disables all approval prompts permanently) has the same visual weight as `syntax` (cursor colour). No separator communicates risk level.

### Fix

**Visual approach:** Add a narrow `Static` spacer tab between the behavioral and cosmetic groups in the tab bar. The tab bar uses a `Horizontal` with `Button` tabs — insert a `Static("  |  ", classes="co-tab-sep")` between `"reasoning"` and `"skin"`.

Reorder tabs into two groups:

**Behavior group (left):** `model`, `reasoning`, `verbose`, `yolo`
**Cosmetic group (right):** `skin`, `syntax`, `options`

**`config.py` — tab order constant** (create at module top if not present):
```python
_TAB_ORDER = [
    ("model",     "0", "Model"),
    ("reasoning", "1", "Reasoning"),
    ("verbose",   "2", "Verbose"),
    ("yolo",      "3", "YOLO"),
    # --- visual separator ---
    ("skin",      "4", "Skin"),
    ("syntax",    "5", "Syntax"),
    ("options",   "6", "Options"),
]
```

**`config.py` — `compose()` tab bar:** Inject separator between yolo and skin buttons:
```python
with Horizontal(id="co-tab-bar"):
    for tab_id, num, label in _TAB_ORDER:
        yield Button(label, id=f"co-tab-{tab_id}", classes="co-tab")
        if tab_id == "yolo":
            yield Static("│", id="co-tab-separator", classes="co-tab-sep")
```

**TCSS** — new rule in ConfigOverlay's `DEFAULT_CSS`:
```css
ConfigOverlay #co-tab-separator {
    color: $text-muted 40%;
    width: 3;
    content-align: center middle;
}
```

**YOLO tab badge:** Promote the `--yolo-active` subtitle chip to the tab label. In the tab-bar build, when `yolo_active`:
```python
lbl = "YOLO ●" if (tab_id == "yolo" and getattr(self.app, "yolo", False)) else label
yield Button(lbl, id=f"co-tab-{tab_id}", ...)
```

Update `_sync_yolo_tab_badge` (wherever YOLO state is reflected on the tab) to also update the button label.

**`show_overlay` tab routing** — update the `_FOCUS_TARGET` dict to reflect new tab IDs (unchanged; IDs match). Update default `show_overlay(tab="model")` — same default.

### Behavior table

| Tab | Group | Risk |
|-----|-------|------|
| model | Behavior | low — just selects a model |
| reasoning | Behavior | medium — affects quality/cost |
| verbose | Behavior | low — display toggle |
| yolo | Behavior | **HIGH — disables safety gates** |
| `│` | separator | — |
| skin | Cosmetic | low |
| syntax | Cosmetic | low |
| options | Cosmetic | low |

### Tests (4)

- `test_tab_order_behavioral_before_cosmetic` — inspect `_TAB_ORDER`; assert `"yolo"` index < `"skin"` index
- `test_separator_in_compose` — assert compose yields `Static` with `id="co-tab-separator"` between yolo and skin
- `test_yolo_tab_badge_shows_active_indicator` — set `app.yolo = True`; call compose or `_sync_yolo_tab_badge`; assert button label contains `"●"`
- `test_yolo_tab_badge_hidden_when_inactive` — set `app.yolo = False`; assert button label is `"YOLO"` without `"●"`

---

## REF-01 — UsageOverlay: replace sparkline with context-fill table

### Problem

`overlays/reference.py:272-291` — `_build_sparkline` draws an 8-level sparkline from the last 40 turns without axis labels, y-axis values, or a threshold line. The sparkline shows "tokens went up" but not "you are at 82% of the context window". The compaction bar in StatusBar already communicates fill percentage more directly.

### Fix

**Replace `_build_sparkline` with `_build_turn_table`:**

```python
def _build_turn_table(
    self, turn_log: list[int], compressor: object | None
) -> str:
    """Return last 10 turns as a formatted table with context-fill %."""
    if not turn_log:
        return ""
    ctx_len = getattr(compressor, "context_length", 0) if compressor else 0
    window = turn_log[-10:]
    header = "[dim]── Recent turns (tokens / ctx%)[/dim]"
    rows = [header]
    for i, tok in enumerate(window, start=max(1, len(turn_log) - len(window) + 1)):
        pct = min(100, tok / ctx_len * 100) if ctx_len else 0
        bar_len = round(pct / 100 * 20)
        bar = "█" * bar_len + "░" * (20 - bar_len)
        pct_str = f"{pct:4.0f}%" if ctx_len else "   ?"
        rows.append(f"  T{i:>3}  {tok:>8,}  {bar} {pct_str}")
    # threshold line: context_length if known
    if ctx_len:
        rows.append(f"[dim]  Context limit: {ctx_len:,}[/dim]")
    return "\n".join(rows)
```

**`show_overlay` / `_refresh_content`** — pass `compressor` to `_build_turn_table` instead of calling `_build_sparkline`. Replace the sparkline section in `parts`:

```python
# was: parts.append(self._build_sparkline(turn_log))
parts.append(self._build_turn_table(turn_log, compressor))
```

`compressor` is already available in `show_overlay` via `getattr(agent, "compressor", None)`.

### Tests (4)

- `test_turn_table_empty_when_no_log` — call `_build_turn_table([], None)`; assert returns `""`
- `test_turn_table_shows_last_10_turns` — pass 15-entry log; assert result contains `T6`–`T15` not `T1`–`T5`
- `test_turn_table_includes_pct_bar_when_ctx_len` — pass `compressor` with `context_length=100000`, turn of 50000; assert `"50%"` in result
- `test_turn_table_omits_threshold_when_no_compressor` — pass `compressor=None`; assert `"Context limit"` not in result

---

## TRIGGER-03 — HelpOverlay 2-tab: Commands | Keys

### Problem

`overlays/reference.py:92-200` — HelpOverlay shows a filtered list of slash commands. Keybinding reference lives in `KeymapOverlay` (`_legacy.py`) opened by an undiscoverable command. Users looking for "all shortcuts" find a command list, not a key map. There is no single index.

### Fix

**Step 1 — Add a tab bar to HelpOverlay.** Convert the single-pane widget into a 2-tab layout: `Commands` (existing) and `Keys` (new):

```python
# overlays/reference.py — HelpOverlay.compose()
def compose(self) -> ComposeResult:
    with Horizontal(id="help-tab-bar"):
        yield Button("Commands", id="help-tab-cmds", classes="help-tab --active")
        yield Button("Keys",     id="help-tab-keys", classes="help-tab")
    # Commands pane (existing)
    with Vertical(id="help-pane-cmds"):
        yield Input(placeholder="Filter commands...", id="help-search")
        yield Vertical(id="help-content")
    # Keys pane (new)
    with Vertical(id="help-pane-keys", classes="--hidden"):
        yield Input(placeholder="Filter keys...", id="help-keys-search")
        yield Vertical(id="help-keys-content")
```

**Step 2 — Build keys list from BINDINGS.** Add `_build_keys_content` method:

```python
def _build_keys_content(self, query: str = "") -> None:
    from textual.binding import Binding as _Binding
    container = self.query_one("#help-keys-content")
    container.remove_children()
    entries: list[tuple[str, str]] = []
    for binding in self.app.BINDINGS:
        if not isinstance(binding, _Binding):
            continue
        key = binding.key
        desc = binding.description or binding.action
        if not desc:
            continue
        if query and query.lower() not in key.lower() and query.lower() not in desc.lower():
            continue
        entries.append((key, desc))
    for key, desc in sorted(entries, key=lambda x: x[0]):
        container.mount(
            Static(f"  [bold]{key:<20}[/bold]  {desc}", classes="help-key-row")
        )
```

**Step 3 — Tab switching.** Add `on_button_pressed` handler:

```python
def on_button_pressed(self, event: Button.Pressed) -> None:
    btn_id = event.button.id or ""
    if btn_id == "help-tab-cmds":
        self._show_tab("cmds")
    elif btn_id == "help-tab-keys":
        self._show_tab("keys")

def _show_tab(self, tab: str) -> None:
    for t in ("cmds", "keys"):
        pane = self.query_one(f"#help-pane-{t}")
        btn  = self.query_one(f"#help-tab-{t}", Button)
        if t == tab:
            pane.remove_class("--hidden")
            btn.add_class("--active")
        else:
            pane.add_class("--hidden")
            btn.remove_class("--active")
    if tab == "keys":
        self._build_keys_content()
        try:
            self.query_one("#help-keys-search", Input).focus()
        except NoMatches:
            pass
    else:
        try:
            self.query_one("#help-search", Input).focus()
        except NoMatches:
            pass
```

**Step 4 — Wire keys search.** Add `on_input_changed` branch for `#help-keys-search`:

```python
def on_input_changed(self, event: Input.Changed) -> None:
    if event.input.id == "help-search":
        self._populate(...)  # existing
    elif event.input.id == "help-keys-search":
        self._build_keys_content(event.value)
```

**Step 5 — Retire KeymapOverlay.** Remove `KeymapOverlay` class from `_legacy.py`. Remove any `query_one(KeymapOverlay)` references from `app.py` and `commands.py`. Remove `_dismiss_all_info_overlays` entry if present. Confirm no external callers with `grep -rn "KeymapOverlay"`.

**TCSS additions:**
```css
HelpOverlay #help-tab-bar { height: 1; }
HelpOverlay .help-tab { width: auto; min-width: 12; }
HelpOverlay .help-tab.--active { color: $accent; }
HelpOverlay .--hidden { display: none; }
```

### Tests (10)

- `test_help_overlay_has_two_tabs` — assert compose yields buttons `help-tab-cmds` and `help-tab-keys`
- `test_commands_pane_visible_by_default` — assert `#help-pane-cmds` not hidden, `#help-pane-keys` hidden on mount
- `test_keys_tab_click_shows_keys_pane` — press `help-tab-keys` button; assert `#help-pane-keys` shown, `#help-pane-cmds` hidden
- `test_commands_tab_click_restores_commands_pane` — switch to keys then back; assert commands pane visible
- `test_build_keys_content_populates_rows` — mock `app.BINDINGS` with 3 Bindings; call `_build_keys_content(""`); assert 3 `.help-key-row` Static widgets mounted
- `test_build_keys_content_filters_by_query` — 3 Bindings, query `"ctrl"`; assert only matching rows mounted
- `test_build_keys_content_empty_for_no_desc` — Binding with empty description; assert not shown
- `test_keys_search_filters_live` — fire `Input.Changed` on `#help-keys-search`; assert `_build_keys_content` called with new value
- `test_keymap_overlay_not_in_legacy` — assert `KeymapOverlay` cannot be imported from `hermes_cli.tui.overlays._legacy`
- `test_keymap_overlay_not_referenced_in_app` — `grep "KeymapOverlay"` in `app.py` returns nothing

---

## Implementation order

1. INTR-02 — standalone interrupt.py change; no dependencies
2. CONFIG-01 — tab reorder only; no logic changes
3. REF-01 — replace `_build_sparkline` with `_build_turn_table`; thread `compressor` param
4. TRIGGER-03 — largest change; HelpOverlay tab restructure + KeymapOverlay retire

---

## Test file layout

```python
# tests/tui/test_audit4_overlay_hardening.py

class TestApprovalDiffFocusGuard:   # 6 tests  (INTR-02)
class TestConfigTabGrouping:        # 4 tests  (CONFIG-01)
class TestUsageTurnTable:           # 4 tests  (REF-01)
class TestHelpOverlayTwoTabs:       # 10 tests (TRIGGER-03)
# Total: 24 tests
```

`TestApprovalDiffFocusGuard` uses `InterruptOverlay.__new__` + mock `screen.focused` + mock `query_one`.
`TestHelpOverlayTwoTabs` may require async app runner for DOM tests (rows mounted via `mount`).
