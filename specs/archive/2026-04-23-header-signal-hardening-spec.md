# Tool Block Header Signal Hardening Spec

**Issues addressed:** B-1, C-3, F-1, F-2, F-3 from 2026-04-23-tool-block-ux-audit.md  
**Priority:** P1 (B-1, F-1) and P2 (C-3, F-2, F-3)  
**Status:** IMPLEMENTED

---

## Summary

Five targeted fixes to `_header.py` and related modules. Changes are confined
to `_render_v4`, `_refresh_gutter_color`, `_DROP_ORDER`, `_TONE_STYLES`, and
`FooterPane._render_footer` — no new state axes, no new widget classes.

---

## B-1 — Always fill the chevron slot

**File:** `hermes_cli/tui/tool_blocks/_header.py:288–290`

**Problem:** When `_has_affordances=False` (≤3 body lines), no chevron
segment is appended. The header gives the user no visual cue that it is
or isn't interactive.

**Fix:** Add an `else` branch that appends a faint `·` placeholder so the
slot is always present.

```python
# before (lines 288–290):
if self._has_affordances:
    is_collapsed = self._panel.collapsed if self._panel is not None else self.collapsed
    tail_segments.append(("chevron", Text("  ▸" if is_collapsed else "  ▾", style="dim")))

# after:
if self._has_affordances:
    is_collapsed = self._panel.collapsed if self._panel is not None else self.collapsed
    tail_segments.append(("chevron", Text("  ▸" if is_collapsed else "  ▾", style="dim")))
else:
    # B-1: non-interactive signal — always fill chevron slot
    tail_segments.append(("chevron", Text("  ·", style="dim #444444")))
```

`·` (U+00B7, MIDDLE DOT) is 1 cell wide, effectively invisible at a glance
but detectable by the eye at rest. `#444444` is darker than dim default so
it reads as "inactive" rather than "active dim".

**No changes needed to `on_click` or `_has_affordances` logic** — the
`·` is purely decorative; click routing already ignores non-affordance
headers via the existing guards.

---

## C-3 — Keep category icon on error; render error_kind as hero prefix only

**File:** `hermes_cli/tui/tool_blocks/_header.py:193–201`

**Problem:** When `_tool_icon_error and _error_kind`, lines 193–201 replace
`icon_str` with the error_kind glyph (e.g. `⏳` for timeout in emoji mode,
`"[T]"` in ascii mode — via `_error_kind_display`). The category icon
(file/shell/web/mcp) disappears. Two errors of different categories look
identical — only the hero glyph (lines 247–255) still carries error_kind.

**Fix:** Remove the `icon_str` substitution entirely. The error_kind glyph as
hero prefix (lines 247–255) is correct and sufficient.

```python
# Remove this block entirely (lines 193–201):
if self._tool_icon_error and self._error_kind:
    try:
        from hermes_cli.tui.tool_result_parse import _error_kind_display
        from agent.display import get_tool_icon_mode
        _ek_icon, _, _ = _error_kind_display(self._error_kind, "", get_tool_icon_mode())
        if _ek_icon:
            icon_str = _ek_icon
    except Exception:
        pass
```

After this change:
- Icon column: category icon, styled in error color (lines 209–211 already
  handle this — `bold {err_color}` when `_tool_icon_error`)
- Hero prefix: error_kind glyph + hero text (lines 247–255, unchanged)

---

## F-1 — Flash segment drops last, not first

**File:** `hermes_cli/tui/tool_blocks/_header.py:32`

**Problem:** `_DROP_ORDER` puts `"flash"` first, meaning it is the first
tail segment trimmed under width pressure. Flash is user-action feedback
("✓ Copied", "▾ auto-collapsed") — the most time-sensitive signal in the
tail. It should survive until the very last.

**Fix:** Move `"flash"` to the end of `_DROP_ORDER`.

```python
# before (line 32):
_DROP_ORDER = ["flash", "linecount", "chip", "hero", "diff", "stderrwarn", "exit", "chevron"]

# after (F-1 + F-2 combined):
_DROP_ORDER = ["linecount", "duration", "chip", "hero", "diff", "stderrwarn", "exit", "chevron", "flash"]
```

Note: `"duration"` is added here for F-2 simultaneously. `"chip"` is
retained (dead entry in current `_render_v4` but harmless; no segment named
`"chip"` is appended so it never fires).

Additionally, constrain flash text to ≤14 message characters when terminal
is narrow to avoid it dominating a tight budget. In `_render_v4`, when
appending the flash segment, replace the existing block at lines 294–298:

```python
# replace existing lines 294–298:
now = time.monotonic()
if self._flash_msg and now < self._flash_expires:
    accent_color = getattr(self, "_focused_gutter_color", "#5f87d7")
    _flash_style = "dim red" if self._flash_tone == "error" else f"dim {accent_color}"
    _msg = self._flash_msg
    if term_w > 0 and term_w < 80:
        _msg = _msg[:14] + "…" if len(_msg) > 14 else _msg
    tail_segments.append(("flash", Text(f"  ✓ {_msg}", style=_flash_style)))
```

The narrow-clip acts on the raw `_flash_msg` string (not the rendered Text),
capping the message portion at 14 characters. The `"  ✓ "` prefix (4 chars)
is always appended after, so the longest rendered flash string on narrow
terminals is `2 + 2 + 14 + 1 = 19` cells. Test H-F1-02 verifies this with
a long message on w=40, checking `len(_msg) <= 15` (14 chars + "…").

---

## F-2 — Duration in `_DROP_ORDER`; single append point

**File:** `hermes_cli/tui/tool_blocks/_header.py:243–244, 292–293`

**Problem:** Duration is appended in two mutually-exclusive branches (spinner
path at line 244, completed path at line 293). Not a runtime bug, but confusing
and fragile. Also `"duration"` is not in `_DROP_ORDER`, so it is never trimmed
even on 20-cell terminals.

**Fix (part of F-1 `_DROP_ORDER` change):** `"duration"` inserted between
`"linecount"` and `"chip"` — it drops after line count but before chip/hero,
since duration is redundant when the hero already conveys the result.

**Refactor:** Extract a `_pending_dur: str | None = None` local, set it in
each branch, append exactly once immediately after the spinner/completed
if/else block and before the chevron append.

```python
# in _render_v4, the structure becomes:
_pending_dur: str | None = None

if self._spinner_char is not None:
    # ... spinner branch — append spinner segment ...
    if self._duration:
        _pending_dur = self._duration   # ← replaces inline append at line 244
else:
    # ... completed branch — append hero/diff/linecount/chevron ...
    if self._duration:
        _pending_dur = self._duration   # ← replaces inline append at line 293

# F-2: single duration append point — outside both branches
if _pending_dur:
    tail_segments.append(("duration", Text(f"  {_pending_dur}", style="dim")))
```

Because duration is now appended AFTER the if/else block (outside both
branches), it is appended AFTER the chevron (which is appended inside the
completed else-branch). The `_DROP_ORDER` ordering `"duration"` before
`"chevron"` governs trim priority: duration is dropped first under pressure
even though it appears later in the list. `_trim_tail_segments` iterates
`_DROP_ORDER` linearly, not by segment list position, so appending order
does not affect trim priority.

---

## F-3 — Gutter color derived from `$accent-interactive`; audit `bold cyan`

**Files:** `hermes_cli/tui/tool_blocks/_shared.py:119`, `_header.py:117–128`,
`hermes_cli/tui/tool_panel.py:26–32`

**Problem 1:** `_focused_gutter_color` resolves via `css.get("rule-accent-color",
_GUTTER_FALLBACK)` (line 120 of `_header.py`). `_GUTTER_FALLBACK = "#FFD700"`
(gold, `_shared.py:119`). The same "accent" role in `tool_panel.py:30` is
`"bold cyan"`. Two different "accent" colors in the same component set.

**Problem 2:** `_TONE_STYLES["accent"] = "bold cyan"` is a hardcoded literal
unconnected to any CSS token. It is consumed by `FooterPane._render_footer`
(line 261: `tone_style = _TONE_STYLES.get(chip.tone, "dim")`), not by
`_flash_header` (which routes through `FeedbackService` and does not access
`_TONE_STYLES` directly).

**Fix A — `_refresh_gutter_color` in `_header.py`:**

Replace only the `_focused_gutter_color` assignment (line 120). The other
three assignments (`_diff_add_color`, `_diff_del_color`, `_running_icon_color`)
are unchanged.

```python
def _refresh_gutter_color(self) -> None:
    try:
        css = self.app.get_css_variables()
        # F-3: prefer $accent-interactive → $primary → fallback
        self._focused_gutter_color = (
            css.get("accent-interactive") or
            css.get("primary") or
            _GUTTER_FALLBACK
        )
        self._diff_add_color = css.get("addition-marker-fg", _DIFF_ADD_FALLBACK)
        self._diff_del_color = css.get("deletion-marker-fg", _DIFF_DEL_FALLBACK)
        self._running_icon_color = css.get("status-running-color", _RUNNING_FALLBACK)
    except Exception:
        self._focused_gutter_color = _GUTTER_FALLBACK
        self._diff_add_color = _DIFF_ADD_FALLBACK
        self._diff_del_color = _DIFF_DEL_FALLBACK
        self._running_icon_color = _RUNNING_FALLBACK
```

**Fix B — `_TONE_STYLES["accent"]` in `tool_panel.py`:**

`_TONE_STYLES` is used by `FooterPane._render_footer` to style chip text
(line 261). Replace the hardcoded `"bold cyan"` with a sentinel empty
string and resolve dynamically at render time in `_render_footer`:

```python
# tool_panel.py: replace line 30
_TONE_STYLES: dict[str, str] = {
    "success": "bold green",
    "warning": "bold yellow",
    "error": "bold red",
    "accent": "",  # resolved dynamically — see FooterPane._render_footer
    "neutral": "dim",
}
```

In `FooterPane._render_footer` (around line 261), replace the existing chip
style lookup:

```python
# before (line 261):
tone_style = _TONE_STYLES.get(chip.tone, "dim")

# after:
tone_style = _TONE_STYLES.get(chip.tone, "dim")
if not tone_style and chip.tone == "accent":
    try:
        css = self.app.get_css_variables()
        _ac = css.get("accent-interactive") or css.get("primary") or "#5f87d7"
        tone_style = f"bold {_ac}"
    except Exception:
        tone_style = "bold #5f87d7"
```

`_GUTTER_FALLBACK` in `_shared.py` stays `"#FFD700"` (used only when
`get_css_variables()` throws — no runtime skin loaded). That's fine as an
emergency fallback; the normal path now reads the skin token.

---

## Tests

**File:** `tests/tui/test_header_signal_hardening.py` (new)

| ID | Test | Assertion |
|----|------|-----------|
| H-B1-01 | `_has_affordances=False` emits `·` placeholder | `"chevron"` in trimmed segment names; segment text is `"  ·"` |
| H-B1-02 | `_has_affordances=True, collapsed=True` emits `▸` | chevron segment text is `"  ▸"` |
| H-B1-03 | `·` placeholder survives `_trim_tail_segments` at budget=4 | flash/linecount trimmed first; chevron remains |
| H-C3-01 | Error panel keeps category icon, not error_kind icon | `icon_str == category_icon` even when `_error_kind="timeout"` |
| H-C3-02 | Hero prefix still shows error_kind glyph | error_kind icon present in hero segment text (e.g. `"⏳"` for emoji mode, `"[T]"` for ascii mode) |
| H-C3-03 | Two errors of different categories have different icons | `icon_str(shell_err) != icon_str(file_err)` |
| H-F1-01 | `flash` segment survives when `linecount/hero` trimmed | `"flash"` is last entry in `_DROP_ORDER` |
| H-F1-02 | On narrow terminal (w=40), flash message capped at 14 chars | `len(_msg) <= 15` (14 + "…") before `"  ✓ "` prefix |
| H-F1-03 | Non-narrow (w=80): flash message untruncated | `_msg == self._flash_msg` |
| H-F2-01 | Duration present in `_DROP_ORDER` | `"duration" in _DROP_ORDER` |
| H-F2-02 | Spinner branch sets `_pending_dur`; one duration segment appended | count of `"duration"` tuples in tail_segments == 1 |
| H-F2-03 | Completed branch sets `_pending_dur`; one duration segment appended | count of `"duration"` tuples in tail_segments == 1 |
| H-F2-04 | Duration drops before chevron under pressure | `_DROP_ORDER.index("duration") < _DROP_ORDER.index("chevron")` |
| H-F3-01 | `_focused_gutter_color` reads `accent-interactive` when present | mock `get_css_variables()` → assert color matches mock value |
| H-F3-02 | Falls back to `$primary` when `accent-interactive` absent | mock css with only `primary` → assert color matches |
| H-F3-03 | Falls back to `_GUTTER_FALLBACK` when both absent | mock empty css dict → assert `color == _GUTTER_FALLBACK` |
| H-F3-04 | `FooterPane._render_footer` "accent" chip gets skin-aware color | mock css vars; assert `"bold cyan"` not in chip style |

**All tests:** pure-unit via `_H` helper (no `run_test`). Total: **17 tests**.

---

## Implementation order

1. `_DROP_ORDER` change (F-1 + F-2 combined — one line change)
2. Duration single-append refactor (F-2)
3. Flash narrow-clip (F-1)
4. Remove `icon_str` substitution (C-3)
5. `·` placeholder else-branch (B-1)
6. `_refresh_gutter_color` token cascade (F-3A)
7. `_TONE_STYLES["accent"]` sentinel + `FooterPane._render_footer` resolver (F-3B)
8. Tests
