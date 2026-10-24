# OutputPanel — Viewport Fill Diagnostic Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** AUD-NEWS-M1 (audit_2026-05-09_browser_news_session.md)
**Test file:** `tests/tui/test_viewport_fill_diag.py`
**Estimated tests:** 6

---

## Summary

Screenshot 2026-05-09 18-16-01.png shows the OutputPanel with an empty band occupying the top ~25-30% of the viewport, even though content is present below and `↓ scrolled` indicates the user is in scroll-back mode (ANCHORED/JUMPED). We do not yet know which of three plausible causes is in play: (a) a `BodyFrame` reserves min-height for an empty stalled body, (b) a bottom-anchored viewport with insufficient content fill, (c) stale `_last_resize_geom` cache. This spec is **diagnostic-first**: instrument the resize handler so the next reproduction emits a structured warning identifying the cause, and ship a single small fix for whichever bucket the data points to.

---

## VFD-D1 — Add structured underfill diagnostic

### Problem

We cannot tell from the screenshot which path produced the underfill. Adding a targeted diagnostic in the resize handler narrows the root cause without committing to a guess.

### Fix

**Step 1 — Add `_underfill_logged_for_geom` to `OutputPanel.__init__`** (`hermes_cli/tui/widgets/output_panel.py`, after line 90):

```python
# VFD-D1: geom-keyed gate so underfill warning fires at most once per resize key.
self._underfill_logged_for_geom: tuple[int, int] | None = None
```

**Step 2 — Append the underfill probe inside the geometry-changed block of `OutputPanel.on_resize`**, immediately after the `_last_resize_geom` update at line ~545. The call must be inside `if new_w != last_w or new_h != last_h:` so it runs only when layout changed (not on every resize event):

```python
if new_w != last_w or new_h != last_h:
    self._resolve_layout()
    self._last_resize_geom = (new_w, new_h)
    self._check_underfill()   # VFD-D1 — added here
```

**Step 3 — Add the `_check_underfill` method** to `OutputPanel`:

```python
def _check_underfill(self) -> None:
    """VFD-D1: emit a structured WARNING when the viewport is underfilled.

    Underfill = visible message widgets occupy <50% of the viewport height
    while there is at least one MessagePanel in the DOM and the scroll state
    is not PINNED (ANCHORED or JUMPED means content should fill the visible
    area or scroll naturally).

    The gate fires at most once per (width, height) resize key to prevent
    log spam during rapid window drags.
    """
    from hermes_cli.tui.widgets.message_panel import MessagePanel

    # Only log when the user has scrolled away from the live edge.
    if self.scroll_state == ScrollState.PINNED:
        return

    panels = list(self.query(MessagePanel))
    if not panels:
        return  # No turns yet; nothing to diagnose.

    total_widget_height = sum(
        getattr(getattr(w, "region", None), "height", 0) for w in panels
    )
    viewport_h = max(getattr(self.size, "height", 0), 1)
    fill_ratio = total_widget_height / viewport_h

    if fill_ratio >= 0.5:
        return

    geom_key = self._last_resize_geom
    if geom_key == self._underfill_logged_for_geom:
        return  # Already logged for this geometry; suppress duplicate.

    _log.warning(
        "viewport underfill: fill_ratio=%.2f viewport_h=%d total_widget_h=%d "
        "message_panels=%d scroll_state=%s last_resize_geom=%r",
        fill_ratio, viewport_h, total_widget_height, len(panels),
        self.scroll_state, self._last_resize_geom,
    )
    # Per-widget detail for the latest 10 panels.
    for w in panels[-10:]:
        _log.warning(
            "  underfill widget: %s h=%d",
            type(w).__name__,
            getattr(getattr(w, "region", None), "height", 0),
        )
    self._underfill_logged_for_geom = geom_key
```

**Key implementation notes:**

- `_mounted_message_widgets` does not exist in `OutputPanel`; use `self.query(MessagePanel)`.
- `_turns` does not exist; use `len(list(self.query(MessagePanel)))` for the turn count.
- `_is_scrolled_to_top`, `_is_scrolled`, and `_scroll_anchor` do not exist. The actual scroll-state is `self.scroll_state` (type `ScrollState`, enum values `PINNED` / `ANCHORED` / `JUMPED`). PINNED = at live edge (bottom); ANCHORED = user scrolled up; JUMPED = programmatic browse jump.
- The diagnostic lives in `on_resize` (not inside `_resolve_layout`). `_resolve_layout` walks `ToolPanel` pressure/tier blocks via `_iter_visible_blocks()` — it has no visibility into `MessagePanel` heights. The resize handler is the correct observation point.
- `region.height` reflects the last Textual layout pass; wrap each access with `getattr` to handle unplaced widgets gracefully.

### Behavior table

| fill_ratio | MessagePanels in DOM | scroll_state | Log emitted |
|---|---|---|---|
| ≥ 0.5 | any | any | no |
| < 0.5 | 0 (empty) | any | no |
| < 0.5 | > 0 | PINNED (live edge/bottom) | no — auto-scroll will fix it |
| < 0.5 | > 0 | ANCHORED or JUMPED | yes — one per (w, h) geom key |
| < 0.5 | > 0 | ANCHORED or JUMPED | no — same geom key already logged |

### Tests (4)

- `test_underfill_logs_on_short_content` — mock 1 `MessagePanel` with `region.height = 5`, `OutputPanel.size.height = 50`, `scroll_state = ScrollState.ANCHORED` → `_log.warning` called once.
- `test_underfill_quiet_when_full` — `region.height = 40`, `viewport_h = 50` (fill_ratio 0.8) → no warning.
- `test_underfill_quiet_when_pinned` — `scroll_state = ScrollState.PINNED`, fill_ratio 0.1 → no warning even with minimal content.
- `test_underfill_dedup_per_geom` — trigger `_check_underfill()` twice with the same `_last_resize_geom` → warning emitted exactly once; update geom key → second distinct warning emitted on the next call.

---

## VFD-M1 — Strip body-frame min-height for empty stalled bodies

### Problem (hypothesis)

If `hermes.tcss` has a `min-height` rule on a `BodyFrame` or `BodyPane` selector that fires for streaming bodies that never fill, an abandoned/stalled child reserves vertical space. The SPEC-TBV work widened `BodyFrame.body` to `None` already — but a residual CSS `min-height` may still be in effect.

### Fix (conditional — only land if VFD-D1 logs implicate empty-body reserve)

Audit `hermes.tcss` for any selector targeting a tool body container (`ToolPanel BodyPane`, `BodyFrame`, etc.) with `min-height` or `height: <fixed>` that applies when the body is empty. The current `BodyFrame DEFAULT_CSS` uses `height: auto` with no `min-height`, so the risk is an `.tcss` rule that adds one. Candidate selectors to audit:

- `ToolPanel BodyPane` (line ~890 in hermes.tcss)
- Any selector matching `BodyFrame` or its child classes (`.body-frame--body`, `.body-frame--header`)

If a min-height is found that fires when the body widget is empty:
- Remove it, or
- Gate it on a `--has-content` CSS class that the body sets when it receives its first line.

**Do not add a `--has-content` class toggle unless the audit confirms a min-height rule is causing the reserve.** This fix is conditional on diagnostic data from VFD-D1.

### Tests (2)

- `test_empty_stalled_body_zero_height` — mount a `BodyFrame(header=…, body=None, footer=None)`, call `app.run_test` layout pass, assert `body_frame.region.height == 0` (or == 1 for header only — confirm actual measured height in the test; the assertion is that no phantom extra rows appear).
- `test_filled_body_keeps_height` — mount `BodyFrame` with a `Static` body of known content rows, assert `region.height >= 1` (body rows preserved after layout).

---

## Implementation order

1. **VFD-D1 first.** Land `_underfill_logged_for_geom` init + `_check_underfill()` + the `on_resize` call site. Ship, reproduce, read the log.
2. Based on the log fingerprint, decide which fix bucket to pursue:
   - `message_panels=0` despite visible content → query path wrong; revisit how panels are mounted.
   - `total_widget_h` is large but viewport still shows gap → stale `region` data; follow-up spec.
   - `total_widget_h` is small, panels show `h=0` → empty-body min-height residue → VFD-M1 in this spec.
   - `total_widget_h` is small but panels have real height → bottom-anchored insufficient fill → file a follow-up spec.
   - `last_resize_geom=(-1,-1)` → `_check_underfill` running before first resize → guard added below diagnostic; file bug.

---

## Test file layout

```python
# tests/tui/test_viewport_fill_diag.py

class TestUnderfillDiagnostic:   # 4 tests — D1
class TestEmptyStalledBody:      # 2 tests — M1 (only land alongside M1 implementation)
# Total: 6 tests (or 4 if M1 deferred)
```

### Test stubs for TestUnderfillDiagnostic

```python
import pytest
from unittest.mock import MagicMock, patch
from hermes_cli.tui.widgets.output_panel import OutputPanel, ScrollState


class TestUnderfillDiagnostic:
    def _make_panel(self, scroll_state=ScrollState.ANCHORED, viewport_h=50):
        """Return an OutputPanel stub with minimal fakes for _check_underfill."""
        panel = object.__new__(OutputPanel)
        panel.scroll_state = scroll_state
        panel._last_resize_geom = (80, viewport_h)
        panel._underfill_logged_for_geom = None
        # Fake size
        size = MagicMock()
        size.height = viewport_h
        panel.size = size
        return panel

    def _make_message_panel(self, height: int):
        mp = MagicMock()
        mp.region = MagicMock()
        mp.region.height = height
        return mp

    _MODULE = "hermes_cli.tui.widgets.output_panel"

    def test_underfill_logs_on_short_content(self, caplog):
        panel = self._make_panel(scroll_state=ScrollState.ANCHORED, viewport_h=50)
        mp = self._make_message_panel(5)
        with patch.object(panel, "query", return_value=[mp]):
            with caplog.at_level("WARNING", logger=self._MODULE):
                panel._check_underfill()
        assert any("viewport underfill" in r.message for r in caplog.records)

    def test_underfill_quiet_when_full(self, caplog):
        panel = self._make_panel(scroll_state=ScrollState.ANCHORED, viewport_h=50)
        mp = self._make_message_panel(40)
        with patch.object(panel, "query", return_value=[mp]):
            with caplog.at_level("WARNING", logger=self._MODULE):
                panel._check_underfill()
        assert not any("viewport underfill" in r.message for r in caplog.records)

    def test_underfill_quiet_when_pinned(self, caplog):
        panel = self._make_panel(scroll_state=ScrollState.PINNED, viewport_h=50)
        mp = self._make_message_panel(5)
        with patch.object(panel, "query", return_value=[mp]):
            with caplog.at_level("WARNING", logger=self._MODULE):
                panel._check_underfill()
        assert not any("viewport underfill" in r.message for r in caplog.records)

    def test_underfill_dedup_per_geom(self, caplog):
        panel = self._make_panel(scroll_state=ScrollState.ANCHORED, viewport_h=50)
        mp = self._make_message_panel(5)
        with patch.object(panel, "query", return_value=[mp]):
            with caplog.at_level("WARNING", logger=self._MODULE):
                panel._check_underfill()
                panel._check_underfill()  # same geom key — should not re-log
        underfill_logs = [r for r in caplog.records if "viewport underfill" in r.message]
        assert len(underfill_logs) == 1
        # Changing geom key → fires again
        panel._last_resize_geom = (80, 60)
        panel.size.height = 60
        with patch.object(panel, "query", return_value=[mp]):
            with caplog.at_level("WARNING", logger=self._MODULE):
                panel._check_underfill()
        underfill_logs2 = [r for r in caplog.records if "viewport underfill" in r.message]
        assert len(underfill_logs2) == 2
```
