# Bottom Chrome — Row Consolidation

**Status:** IMPLEMENTED
**Date:** 2026-04-28
**Branch base:** `feat/textual-migration`
**Addresses:** BD-1, BD-2
**Test file:** `tests/tui/test_bottom_chrome_consolidation.py`
**Estimated tests:** 12

---

## Summary

The bottom chrome stack currently occupies 5 always-visible rows (AssistantNameplate, HintBar, TitledRule, PlainRule, StatusBar) plus a conditional 6th (SessionBar when sessions > 1). Two consolidations recover 1–2 rows: BD-1 merges nameplate and hintbar into a single `Horizontal` row via a CSS container change; BD-2 folds the session indicator into StatusBar's left edge and hides the standalone SessionBar, replacing its interactive buttons with a key binding.

---

## BD-1 — Merge AssistantNameplate + HintBar into one row

### Problem

`hermes_cli/tui/app.py:667–675`

```python
yield AssistantNameplate(
    name=self._config.model_name or "Hermes",
    ...
)
yield HintBar()
```

Two separate `height: 1` widgets stacked vertically. Nameplate shows the animated assistant name; HintBar shows context-appropriate keybinding hints. Together they consume 2 rows but carry complementary information — the nameplate rarely updates during active work, so its row is mostly decorative chrome when the user is focused on the output panel.

### Fix

Wrap both in a `Horizontal` container in `app.compose()`:

```python
with Horizontal(id="nameplate-hint-row"):
    yield AssistantNameplate(
        name=self._config.model_name or "Hermes",
        ...
    )
    yield HintBar()
```

Add to `hermes.tcss` (or `DEFAULT_CSS` on HermesApp):

```css
#nameplate-hint-row {
    height: 1;
    width: 1fr;
}
#nameplate-hint-row AssistantNameplate {
    width: 24;
    min-width: 12;
    padding: 0 1;
}
#nameplate-hint-row HintBar {
    width: 1fr;
    padding: 0 0;
}
```

The `width: 24` for nameplate pins its allocation; `HintBar` takes the remainder. `AssistantNameplate.DEFAULT_CSS` already has `width: 1fr` — the container rule overrides it via specificity (`#nameplate-hint-row AssistantNameplate` > `AssistantNameplate`).

HintBar has no `watch_size()` — width-responsive variant selection happens inside `render()` via `self.content_size.width`. The thresholds (`>= 118` long, `>= 78` medium, `>= 48` short, else minimal) are inline in `render()` and fire against HintBar's own content width, which will be the fractional width after the container change. No code change to HintBar internals is needed.

### Behavior table

| Terminal width | HintBar effective width | Hint variant |
|---------------|------------------------|--------------|
| 120 | 96 | medium |
| 80 | 56 | short |
| 60 | 36 | minimal |
| 40 | 16 | minimal |

### Constraints

- Do not add `overflow: hidden` — nameplate needs space for animation; truncation happens via Rich's own `no_wrap`.
- `AssistantNameplate` uses `render()` which returns a `Text` object. Inside a `Horizontal`, Textual sizes it at the CSS-specified `width: 24`. The inner rendering is unaffected.
- If `NO_ANIMATIONS` env var is set, nameplate becomes a static label; the CSS widths are unchanged.

### Tests (6)

- `test_nameplate_hint_row_in_compose` — `#nameplate-hint-row` is a direct child of HermesApp; AssistantNameplate and HintBar are children of it (not siblings in the main compose)
- `test_nameplate_hint_row_height` — `#nameplate-hint-row` has `height: 1` CSS
- `test_nameplate_width_pinned` — AssistantNameplate CSS in context of `#nameplate-hint-row` resolves `width: 24`
- `test_hintbar_takes_remaining_width` — HintBar CSS resolves `width: 1fr` inside row
- `test_hintbar_render_uses_own_content_width` — HintBar `render()` reads `self.content_size.width` (not terminal width); with a 96-col effective width the medium variant is returned
- `test_total_bottom_chrome_height_reduced` — count of always-visible `height: 1` widgets below OutputPanel is N-1 compared to pre-BD-1 baseline (guard against regression)

---

## BD-2 — Fold SessionBar indicator into StatusBar; promote `S` key for session panel

### Problem

`hermes_cli/tui/app.py:676`

```python
yield SessionBar()
```

`SessionBar` is `display: none` by default; when sessions > 1, the `--sessions-enabled` CSS class makes it `display: block`, adding a row of clickable session buttons. Two issues:

1. The row adds 1 chrome line that is present or absent based on state — visually unstable.
2. The clickable buttons duplicate functionality already available via key bindings (the session switching keys).

### Fix

**Part A — Update session indicator format in StatusBar.**

`StatusBar.render()` already reads `app.session_label` (a `reactive[str]` on HermesApp) and displays it when `session_count > 1`. No new reactive is needed on StatusBar.

Change `SessionsService.refresh_session_bar()`, `init_sessions()`, and `poll_session_index()` to also update `app.session_label` with the compact `[n/m]` format (all three set `session_count`; all three must set `session_label` consistently):

```python
# In SessionsService.refresh_session_bar() and init_sessions(), after setting session_count:
records = self.app._session_records_cache
active_id = self.app._session_active_id
session_count = len(records)
if session_count > 1:
    try:
        active_idx = next(
            i + 1 for i, r in enumerate(records) if getattr(r, "id", None) == active_id
        )
    except StopIteration:
        active_idx = 1
    self.app.session_label = f"[{active_idx}/{session_count}]"
else:
    self.app.session_label = ""
```

`StatusBar.render()` already suppresses `session_label` when `session_count <= 1` and appends it after the model/bar fields when > 1. No change to StatusBar render logic is required.

Format: `[1/3]` — compact, replaces the existing human-readable title/ID label.

**Part B — Hide SessionBar permanently; bind `S` key to the existing session action.**

In `hermes.tcss`, add:

```css
SessionBar { display: none !important; }
```

Add a key binding in HermesApp for `S` → `action_open_sessions` (already exists at `app.py:2469`; currently bound only to `ctrl+shift+h`). `action_open_sessions()` calls `SessionsService.open_sessions()` which opens `SessionOverlay` (the existing session browser overlay in `overlays/_legacy.py`).

**Part C — Remove `--sessions-enabled` CSS class application.**

The HermesApp code that adds `--sessions-enabled` to SessionBar can be left or removed (the `!important` override renders it moot). Prefer removing the call sites to avoid dead code.

### Behavior table

| Condition | Before BD-2 | After BD-2 |
|-----------|-------------|-----------|
| sessions = 1 | SessionBar hidden, StatusBar shows nothing | StatusBar shows nothing, SessionBar hidden |
| sessions = 3, active = 2 | SessionBar row appears with ● ○ ○ buttons | StatusBar shows `[2/3]` prefix; no extra row |
| User wants to switch session | Click session button in SessionBar row | Press `S` → SessionOverlay |

### Risks

- `SessionOverlay` must have dismiss-and-switch before shipping Part B — confirmed: `Binding("escape", "dismiss")` and `Binding("enter", "select")` are present in `overlays/_legacy.py`. Note: `_SessionsTab` (in `session_widgets.py`) is a separate widget that is not currently mounted anywhere; do not reference or depend on it.
- The YOLO stripe (bold color at StatusBar position 0) does not conflict with `[1/3]`: YOLO stripe is left-anchored, while `session_label` appends after the model/bar content via the existing render path. Both can coexist. No special handling needed.

### Tests (6)

- `test_session_label_empty_when_single_session` — `app.session_label` is `""` after `refresh_session_bar()` with session_count <= 1
- `test_session_label_set_when_multiple` — `app.session_label` is `"[2/3]"` after `refresh_session_bar()` with active=2, count=3
- `test_session_indicator_in_statusbar_render` — when `app.session_label = "[1/2]"` and `session_count = 2`, StatusBar render output contains `[1/2]`
- `test_session_bar_css_hidden` — `SessionBar` CSS resolves `display: none` (i.e. `!important` override is present); class `--sessions-enabled` has no effect on computed display
- `test_s_key_opens_sessions_overlay` — pressing `S` posts `action_open_sessions`; mock `SessionsService.open_sessions` to verify it is called
- `test_total_bottom_chrome_height_reduced_session_case` — when sessions > 1, total visible chrome height is same as single-session case (no extra row appears)

---

## Implementation order

1. BD-1 first — CSS container change; low risk; immediately saves 1 row for all users
2. BD-2-A (indicator in StatusBar) — before Part B, so the replacement is visible before the bar disappears
3. BD-2-B+C (hide SessionBar + add S key) — final step; verify SessionOverlay dismiss-and-switch confirmed present

---

## Test file layout

```python
# tests/tui/test_bottom_chrome_consolidation.py

class TestNameplateHintMerge:   # 6 tests (BD-1)
    def test_nameplate_hint_row_in_compose(self): ...
    def test_nameplate_hint_row_height(self): ...
    def test_nameplate_width_pinned(self): ...
    def test_hintbar_takes_remaining_width(self): ...
    def test_hintbar_render_uses_own_content_width(self): ...
    def test_total_bottom_chrome_height_reduced(self): ...

class TestSessionInlineIndicator:  # 6 tests (BD-2)
    def test_session_label_empty_when_single_session(self): ...
    def test_session_label_set_when_multiple(self): ...
    def test_session_indicator_in_statusbar_render(self): ...
    def test_session_bar_css_hidden(self): ...
    def test_s_key_opens_sessions_overlay(self): ...
    def test_total_bottom_chrome_height_reduced_session_case(self): ...

# Total: 12 tests
```

BD-1 tests use a minimal App mounting the nameplate-hint row (not full HermesApp — see `feedback_hermesapp_css_varspec_crash.md`). BD-2-A tests mock the `StatusBar` directly; BD-2-B/C test the CSS and key binding with a minimal harness.
