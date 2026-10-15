# Output Panel — Scroll Affordance De-Redundancy

**Status:** IMPLEMENTED
**Date:** 2026-05-17
**Branch base:** `feat/textual-migration`
**Addresses:** Audit 2026-05-17 (screenshot 04:13) — `↓ scrolled` chip shown simultaneously with visible scrollbar; redundant signal
**Owning concept doc:** `docs/project_output_pane_spec.md`
**Test file:** `tests/tui/test_output_panel_scroll_badge.py` (new) or extend `tests/tui/test_output_panel.py`
**Estimated tests:** 5

---

## Summary

`OutputPanelScrollBadge` (`hermes_cli/tui/widgets/output_panel.py:735-748`) shows a chip whenever the `OutputPanel` is not in PINNED state. The chip text is `↓ N new` when new content has arrived since the user scrolled up (ANCHORED state), and `↓ scrolled` when no new content has arrived (ANCHORED, count=0). Visibility is controlled by the `--visible` CSS class managed in `_update_scroll_badge()` (lines 327-338).

The `↓ N new` form carries genuine signal — the scrollbar alone cannot tell the user "stuff happened below since you scrolled up." The `↓ scrolled` form (no count) duplicates information already conveyed by the visible scrollbar thumb position. The fix is to hide the chip when there is nothing new to announce.

---

## SCR-1 — Hide scroll badge when count is zero

### Problem

**Fix site 1:** `hermes_cli/tui/widgets/output_panel.py:738-748` (`OutputPanelScrollBadge.render`):

```python
def render(self) -> str:
    try:
        panel = self.app.query_one(OutputPanel)
    except NoMatches:  # il-ex-1-exempt: swallow
        return ""
    if panel.scroll_state == ScrollState.ANCHORED:
        n = panel._anchored_pending_count
        return f"↓ {n} new" if n > 0 else "↓ scrolled"   # <-- LEAK SITE
    if panel.scroll_state == ScrollState.JUMPED:
        return "↑ jump · End to latest"
    return ""
```

**Fix site 2:** `hermes_cli/tui/widgets/output_panel.py:327-338` (`OutputPanel._update_scroll_badge`):

```python
def _update_scroll_badge(self) -> None:
    try:
        badge = self.query_one(OutputPanelScrollBadge)
    except NoMatches:  # il-ex-1-exempt: swallow
        return
    if self.scroll_state == ScrollState.PINNED:
        self._anchored_pending_count = 0
        badge.remove_class("--visible")
    else:
        badge.add_class("--visible")   # <-- shows badge for ANCHORED+count=0
    badge.refresh()
```

The badge is always shown for any non-PINNED state. `render()` returning `""` does **not** hide the widget — visibility is controlled solely by the `--visible` CSS class. Without gating `--visible` on `_anchored_pending_count > 0` for the ANCHORED case, the chip appears as a blank sliver even after fixing `render()`.

### Fix

**Fix 1 — `render()`:** Return `""` for ANCHORED with count=0:

```python
def render(self) -> str:
    try:
        panel = self.app.query_one(OutputPanel)
    except NoMatches:  # il-ex-1-exempt: swallow
        return ""
    if panel.scroll_state == ScrollState.ANCHORED and panel._anchored_pending_count > 0:
        return f"↓ {panel._anchored_pending_count} new"
    if panel.scroll_state == ScrollState.JUMPED:
        return "↑ jump · End to latest"
    return ""
```

**Fix 2 — `_update_scroll_badge()`:** Gate `--visible` on count > 0 for ANCHORED state:

```python
def _update_scroll_badge(self) -> None:
    try:
        badge = self.query_one(OutputPanelScrollBadge)
    except NoMatches:  # il-ex-1-exempt: swallow
        return
    if self.scroll_state == ScrollState.PINNED:
        self._anchored_pending_count = 0
        badge.remove_class("--visible")
    elif self.scroll_state == ScrollState.ANCHORED and self._anchored_pending_count > 0:
        badge.add_class("--visible")
    elif self.scroll_state == ScrollState.JUMPED:
        badge.add_class("--visible")
    else:
        badge.remove_class("--visible")
    badge.refresh()
```

### Behaviour table

| `scroll_state` | `_anchored_pending_count` | `render()` Before | `render()` After | Badge visible Before | Badge visible After |
|---|---|---|---|---|---|
| `PINNED` | any | `""` | `""` | No | No |
| `ANCHORED` | 0 | `"↓ scrolled"` | `""` | Yes | **No** |
| `ANCHORED` | 5 | `"↓ 5 new"` | `"↓ 5 new"` | Yes | Yes |
| `JUMPED` | any | `"↑ jump · End to latest"` | `"↑ jump · End to latest"` | Yes | Yes |

Only the `ANCHORED + count=0` row changes.

### Caller audit

Three callers invoke `_update_scroll_badge()`:

1. `_increment_anchored_pending_count` (lines 304-315) — increments `_anchored_pending_count` and calls `_update_scroll_badge()`. After the fix, when count transitions 0→1, the `elif ANCHORED and count > 0` branch correctly adds `--visible`. No changes needed.
2. `scroll_end_if_pinned` (lines 317-323) — increments count and calls `_update_scroll_badge()`. Same as above. No changes needed.
3. `watch_scroll_state` (line 340) — fires on every `scroll_state` reactive transition. For `PINNED→ANCHORED` with count=0 (first scroll-up before any new content), Fix 2 correctly withholds `--visible`. For `JUMPED→ANCHORED` with a non-zero count from a prior ANCHORED period, Fix 2 correctly adds `--visible`. No changes needed to this caller.

### Tests (5)

In `tests/tui/test_output_panel_scroll_badge.py`, class `TestScrollBadgeRender`:

- `test_badge_hidden_when_anchored_with_no_new_content` — `scroll_state=ANCHORED`, `_anchored_pending_count=0`; call `badge.render()`; assert result is `""`
- `test_badge_shown_when_anchored_with_new_content` — `scroll_state=ANCHORED`, `_anchored_pending_count=3`; assert result is `"↓ 3 new"`
- `test_badge_hidden_when_pinned` — `scroll_state=PINNED`; assert `render()` returns `""`
- `test_badge_jumped_shows_hint` — `scroll_state=JUMPED`; assert result is `"↑ jump · End to latest"` (regression guard — JUMPED branch is unchanged by this fix; confirms the branch is not accidentally deleted)
- `test_update_badge_hides_for_anchored_zero` — construct via:
  ```python
  obj = object.__new__(OutputPanel)
  obj.__dict__['_id'] = 'test-op'           # required: reactive setter uses _id for message dispatch; absent → ReactiveError
  obj.scroll_state = ScrollState.ANCHORED    # now works; reactive setter resolves via _id
  obj._anchored_pending_count = 0
  ```
  Patch `obj.query_one` to return `mock_badge = MagicMock(spec=OutputPanelScrollBadge)`, call `obj._update_scroll_badge()`; then `mock_badge.remove_class.assert_called_with("--visible")` and `assert mock_badge.add_class.call_count == 0`. Verifies Fix 2 independently of `render()`. Do NOT use `assert mock_badge.remove_class.called_with("--visible")` — `called_with` is not a MagicMock assertion and always returns a truthy mock. Do NOT omit `_id` setup — `obj.scroll_state = ...` raises `ReactiveError` without it. Do NOT call `_update_scroll_badge` without patching `query_one` — unmocked call raises `NoMatches` and returns early, making the test trivially pass.

**Test pattern:** `OutputPanelScrollBadge.render()` calls `self.app.query_one(OutputPanel)`. Because `app` is a read-only property on `textual.message_pump.MessagePump`, use `unittest.mock.patch.object(textual.message_pump.MessagePump, 'app', new_callable=PropertyMock, return_value=mock_app)` where `mock_app.query_one.return_value = mock_panel`. Use `unittest.mock.MagicMock(spec=OutputPanel)` for the panel. Because `_anchored_pending_count` is an instance attribute (not a class-level attribute), `MagicMock(spec=OutputPanel)` will raise `AttributeError` on access unless explicitly set — always set `mock_panel._anchored_pending_count = 0` (or 3, etc.) before calling `render()`. Similarly set `mock_panel.scroll_state = ScrollState.ANCHORED` (or PINNED/JUMPED). Do NOT use `object.__setattr__(badge, 'app', ...)` — this raises `AttributeError` because `app` is a data descriptor on a parent class. No mounted Textual app required.

---

## Implementation order

Two-site fix in a single commit. Fix `_update_scroll_badge` first (site 2), then `render` (site 1), so tests against `render()` are valid. No dependency between the two sites otherwise.

---

## Test file layout

```python
# tests/tui/test_output_panel_scroll_badge.py (new)
class TestScrollBadgeRender: ...   # 5 tests
# Total: 5 tests
```

---

## Out of scope

- Reworking the `ScrollState` enum or PINNED→ANCHORED transitions.
- Animating the chip's appearance / disappearance.
- Changing the `↓ N new` text or glyph.
- Coverage of duplicate agent marker or header padding — those live in `spec_chrome_dedup.md`.
