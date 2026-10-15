# tool_blocks — Group Header Post-Terminal Freeze Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** AUD-NEWS-H3, AUD-NEWS-L1 (audit_2026-05-09_browser_news_session.md)
**Test file:** `tests/tui/test_group_header_freeze.py`
**Estimated tests:** 12

---

## Codebase context

All group-header rendering lives in `hermes_cli/tui/tool_group.py`.
`GroupHeader` is the widget (lines 154–238). Its `render()` method writes:
`GLYPH_GUTTER_GROUP + toggle_arrow + summary_text + diff chips + duration + error chip + op-count`.
There is currently **no right-corner stat zone** and **no left-side outcome glyph**.

`ToolGroupState` (lines 246–258) has exactly five values:
`PENDING`, `RUNNING`, `DONE`, `ERR`, `CANCELLED`.
`_TERMINAL_GROUP_STATES = frozenset({DONE, ERR, CANCELLED})`.

`ToolGroup` tracks duration via `panel._start_time` / `panel._completed_at` on child
`ToolPanel` objects, aggregated in `recompute_aggregate()` (lines 720–814).
The group does **not** have a per-group tok/s counter.

---

## Summary

`GroupHeader.render()` shows a live duration that keeps ticking after all children
reach terminal state (the fallback `time.monotonic() - earliest` branch at line 784
fires when no child has `_completed_at`). This spec:

1. **GHF-H1** — adds a frozen terminal-summary right-corner chip to `GroupHeader`
   that replaces the live duration chip once the group reaches a terminal state.
2. **GHF-M1** — adds a left-side outcome glyph column to `GroupHeader.render()`
   keyed on `ToolGroupState`, replacing the implicit stale-child-state signal.

---

## GHF-H1 — Terminal-summary chip in GroupHeader

### Problem

`GroupHeader.render()` always emits a live duration (`Ns` / `N.Ns`) with no branch
on `ToolGroupState`. After all children complete the duration continues updating via
the `time.monotonic() - earliest` fallback, showing a stale running elapsed that is
meaningless once the group is done.

The write site is `GroupHeader.render()` in `tool_group.py` (line 196). There is no
separate "right-corner stat call site" in `tool_blocks/_streaming.py` or
`tool_panel/_header.py` — the entire `GroupHeader` render lives in `tool_group.py`.

### Fix

**Step 1 — New helper module `hermes_cli/tui/tool_blocks/_group_header_stats.py`**

```python
"""Pure formatters for GroupHeader right-corner chip (GHF-H1)."""
from __future__ import annotations

import datetime


def _clock_hhmm(ts: float) -> str:
    """Format a monotonic-epoch-relative wall-clock time as HH:MM.

    `ts` is a `time.monotonic()` value captured at group-terminal transition.
    Convert via datetime.now() offset so we don't depend on CLOCK_REALTIME
    being synced to monotonic (it is not on all platforms).

    Implementation: compute offset = datetime.now() - time.monotonic() once
    per call and apply. Accuracy is sufficient for HH:MM display.
    """
    import time
    offset = datetime.datetime.now().timestamp() - time.monotonic()
    wall = datetime.datetime.fromtimestamp(ts + offset)
    return wall.strftime("%H:%M")


def terminal_stats(tool_count: int, total_span_s: float, clock_hhmm: str) -> str:
    """Right-corner chip for a terminal group.

    Format: '<N> tool[s] · <elapsed> · <HH:MM>'
    where elapsed uses format_elapsed_short from widgets.utils.
    """
    from hermes_cli.tui.widgets.utils import format_elapsed_short
    plural = "tool" if tool_count == 1 else "tools"
    return f"{tool_count} {plural} · {format_elapsed_short(total_span_s)} · {clock_hhmm}"
```

No export from `hermes_cli/tui/tool_blocks/__init__.py` is needed; the module is
imported directly at the call site in `GroupHeader.render()`.

**Step 2 — Capture terminal timestamp in `ToolGroup`**

Add `_group_terminal_at: float | None = None` to `ToolGroup.__init__()`.

In `ToolGroup.on_tool_panel_completed()`, the execution order is:
(a) `self.recompute_aggregate()` — this calls `self._header.update(…)` internally,
(b) `self._group_state = _recompute_group_state(…)`.

The timestamp must be captured and passed to the header in the same step. Replace
steps (a) and (b) with:

```python
import time as _time

# (b) first: compute new group state
children = (
    [c for c in self._body.children if isinstance(c, _TP)]
    if self._body is not None else []
)
self._group_state = _recompute_group_state(children, current_state=self._group_state)

# capture terminal timestamp on first transition into a terminal state
if self._group_state in _TERMINAL_GROUP_STATES and self._group_terminal_at is None:
    self._group_terminal_at = _time.monotonic()

# (a) then: recompute aggregate (which calls _header.update with terminal_at)
self.recompute_aggregate()
```

`recompute_aggregate()` already builds `children` internally; the restructured call
moves the `_group_state` assignment before it so `_group_terminal_at` is set when
`recompute_aggregate()` calls `self._header.update(…)`.

Update `recompute_aggregate()` to include `terminal_at=self._group_terminal_at` and
`group_state=self._group_state.value` in the `kwargs` dict it builds and saves to
`self._last_header_kwargs` (lines 802–812). Since `_refresh_header_counts()` merges
`self._last_header_kwargs` into its own `merged` dict and calls
`self._header.update(**merged)`, propagation to `_refresh_header_counts()` is
automatic once both keys are in `_last_header_kwargs` — no separate change needed
at that call site.

Pass `_group_terminal_at` to `GroupHeader.update()` as a new keyword argument
`terminal_at: float | None = None`.  Mirror it on `GroupHeader` as
`self._terminal_at: float | None = None`.

**Step 3 — Branch in `GroupHeader.render()`**

Replace the existing duration block (lines 219–224) with:

```python
if self._terminal_at is not None:
    # GHF-H1: frozen terminal summary chip
    from hermes_cli.tui.tool_blocks._group_header_stats import terminal_stats, _clock_hhmm
    chip = terminal_stats(
        tool_count=self._child_count,
        total_span_s=self._duration_ms / 1000.0,
        clock_hhmm=_clock_hhmm(self._terminal_at),
    )
    t.append(f"  {chip}", style="dim")
elif self._duration_ms >= 50:
    # live duration while still running
    if self._duration_ms < 5000:
        t.append(f"  {int(self._duration_ms)}ms", style="dim")
    else:
        t.append(f"  {self._duration_ms / 1000:.1f}s", style="dim")
```

`total_span_s` is computed by `recompute_aggregate()` using `latest - earliest` from
child `_start_time` / `_completed_at` values and stored in `_duration_ms`.  Using
`self._duration_ms / 1000.0` inside `render()` is correct — it reflects the frozen
span captured at terminal time once `recompute_aggregate()` is no longer called with
a live `time.monotonic()` fallback.

Single write-site rule: `_terminal_at` is assigned exactly once in
`on_tool_panel_completed` (guarded by `is None`). `GroupHeader.render()` reads it;
no other path writes the right-corner chip.

### Behavior table

| `ToolGroupState` | `_terminal_at` | Right-corner chip |
|---|---|---|
| `PENDING` | `None` | duration (ms / s) or blank |
| `RUNNING` | `None` | live duration (ms / s) |
| `DONE` | set | `3 tools · 1:28 · 18:14` |
| `ERR` | set | `2 tools · 45.2s · 09:31` (severity carried by left glyph — GHF-M1) |
| `CANCELLED` | set | `1 tool · 3.1s · 10:05` |

### Tests (8)

`TestTerminalFormatter` — pure unit tests on formatters; no Textual app needed:

- `test_terminal_stats_plural` — `terminal_stats(3, 88.0, "18:14")` →
  `"3 tools · 1:28 · 18:14"`.
- `test_terminal_stats_singular` — `terminal_stats(1, 3.1, "10:05")` →
  `"1 tool · 3.1s · 10:05"`.
- `test_terminal_stats_span_frozen` — call `terminal_stats` twice at T=0 and T=5s
  with the same `total_span_s=88.0`; assert both calls return the same span string
  (verifies the formatter is pure / doesn't call `time.monotonic()`).
- `test_clock_hhmm_format` — `_clock_hhmm(ts)` returns a string matching
  `r"^\d{2}:\d{2}$"`.
- `test_group_header_terminal_chip_rendered` — construct a bare `GroupHeader`,
  call `.update(…, terminal_at=1000.0)`, call `.render()`, assert result contains
  "tool" and ":" (clock separator).
- `test_group_header_live_duration_when_running` — construct a bare `GroupHeader`,
  call `.update(…, duration_ms=3000, terminal_at=None)`, call `.render()`,
  assert result contains "3000ms" or "3.0s" and does NOT contain "tool".
- `test_group_header_terminal_replaces_live_duration` — update with
  `terminal_at=None`, capture render; then update same header with
  `terminal_at=<ts>`, capture render; assert second render contains "tool" and
  does NOT contain "ms" (the live duration form).
- `test_tool_group_captures_terminal_at` — construct a `ToolGroup` stub, call
  `on_tool_panel_completed` twice with a DONE child; assert `_group_terminal_at`
  is set and does not change on the second call (immutable once set).

---

## GHF-M1 — Left-side outcome glyph in GroupHeader

### Problem

`GroupHeader.render()` begins with `GLYPH_GUTTER_GROUP + toggle_arrow`. When a group
has `ToolGroupState.ERR` the only indication is an error count chip later in the
line (`N err`). There is no leading outcome glyph that mirrors the `✗ / ✓ / ⚠`
vocabulary used by individual `ToolHeader` rows.

The "stalled child" case described in the audit is a symptom of the group not having
its own outcome symbol — the fix is to add one keyed on `ToolGroupState`, not to
propagate child-level state.

### Fix

Add `_group_state_value: str = ""` to `GroupHeader.__init__()`.
Pass it via `GroupHeader.update(…, group_state: str = "")`.

Define `_OUTCOME_GLYPH` as a **module-level constant** in `tool_group.py` (not inside
`render()` to avoid rebuilding on every paint):

```python
# GHF-M1: group-state → (glyph, style) for left-side outcome column.
# Colors use hardcoded Rich names — il-tok-1-exempt: semantic outcome colors,
# no SkinColors token defined for group-level outcome glyphs.
_OUTCOME_GLYPH: dict[str, tuple[str, str]] = {
    "done":      ("✓", "green"),   # il-tok-1-exempt
    "err":       ("✗", "bold red"), # il-tok-1-exempt
    "cancelled": ("–", "dim"),
    # "pending" and "running": no entry → falls through to ("", "")
}
```

In `GroupHeader.render()`, insert an outcome glyph between `GLYPH_GUTTER_GROUP` and
the toggle arrow:

```python
glyph_char, glyph_style = _OUTCOME_GLYPH.get(self._group_state_value, ("", ""))
if glyph_char:
    t.append(f"{glyph_char} ", style=glyph_style)
```

Place this block immediately after the existing `GLYPH_GUTTER_GROUP` append and
before the toggle append.

`ToolGroup.recompute_aggregate()` builds `kwargs` and saves it to
`self._last_header_kwargs` before calling `self._header.update(**kwargs)`.
Add `group_state=self._group_state.value` to that `kwargs` dict.
`_refresh_header_counts()` merges `self._last_header_kwargs` with its overrides and
calls `self._header.update(**merged)` — propagation is automatic once `group_state`
is in `_last_header_kwargs`; no separate change is needed at `_refresh_header_counts`.

**State → glyph table (matches `ToolGroupState` values exactly):**

| `ToolGroupState` | `.value` | Left glyph | Style |
|---|---|---|---|
| `PENDING` | `"pending"` | _(none)_ | — |
| `RUNNING` | `"running"` | _(none)_ | — |
| `DONE` | `"done"` | `✓` | `green` |
| `ERR` | `"err"` | `✗` | `bold red` |
| `CANCELLED` | `"cancelled"` | `–` | `dim` |

`WARN` and `MIXED` are not `ToolGroupState` values; they are not used here.

### Tests (4)

`TestLeftGlyph` — bare `GroupHeader` unit tests; no Textual app needed:

- `test_left_glyph_running_no_glyph` — `.update(…, group_state="running")`,
  `.render()`, assert result does NOT contain `✓`, `✗`, or `–`.
- `test_left_glyph_done` — `.update(…, group_state="done")`, `.render()`,
  assert `✓` in result.
- `test_left_glyph_err` — `.update(…, group_state="err")`, `.render()`,
  assert `✗` in result.
- `test_left_glyph_cancelled` — `.update(…, group_state="cancelled")`, `.render()`,
  assert `–` in result.

---

## Implementation order

1. **GHF-H1a** — Add `_group_header_stats.py` (pure formatters + `_clock_hhmm`).
2. **GHF-H1b** — Add `terminal_at` kwarg to `GroupHeader.update()` / `render()` +
   `_group_terminal_at` capture in `ToolGroup.on_tool_panel_completed()`.
3. **GHF-M1** — Add `group_state` kwarg to `GroupHeader.update()` / `render()` +
   propagate from both `recompute_aggregate()` and `on_tool_panel_completed()` call
   sites (and `_refresh_header_counts()` if it calls `update()`).

GHF-H1a has no dependencies. GHF-H1b depends on GHF-H1a. GHF-M1 is independent of
GHF-H1 but share the same `GroupHeader.update()` signature change — implement in
a single pass to avoid two signature bumps.

---

## Test file layout

```python
# tests/tui/test_group_header_freeze.py

class TestTerminalFormatter:     # 8 tests — GHF-H1
class TestLeftGlyph:             # 4 tests — GHF-M1
# Total: 12 tests
```

---

## Out of scope

L1 (mixed-axis chip critique from audit) is deferred. Once GHF-H1 lands the
post-terminal form, both forms still mix count, duration, and clock — that is
acceptable for now.
