# Audit 1 — Error Prominence & Compaction Urgency Spec

**Status:** IMPLEMENTED

**Sources:** Hermes TUI Audit 1 (`2026-04-24-tui-audit-1-agent-state.md`) issues A3, A7
**Branch target:** `feat/textual-migration`
**Files touched:** `widgets/nameplate.py`, `widgets/status_bar.py`, `services/watchers.py`, `hermes.tcss`
**Test file:** `tests/tui/test_audit1_error_prominence.py`
**Total tests:** 15

---

## Issue inventory

| ID | Severity | Theme | Problem |
|----|----------|-------|---------|
| A3 | P0 | ERROR-PROMINENCE | Error state is visually weaker than healthy operation's pulse animations |
| A7 | P1 | ERROR-PROMINENCE | Compaction ≥85% has no urgency signal beyond color |

---

## A3 — Error state visual takeover

### Background

When `status_error` transitions from `""` to non-empty: AssistantNameplate continues its idle/active pulse animation; StatusBar renders `⚠ {msg}` at the far right competing with shimmer effects; HintBar shows its normal idle tips. Three pulse animations scream "alive" while the error quietly hides at the screen edge. The asymmetry inverts importance — errors are the moments requiring user action.

### Design

Three coordinated changes when `status_error` goes `"" → non-empty`, driven by the existing `hooks.on_error_set` / `hooks.on_error_clear` lifecycle transitions.

#### A3-1: Freeze nameplate pulse, switch to error color

`AssistantNameplate` registers `on_error_set` and `on_error_clear` hooks in `on_mount` (alongside existing hooks):

```python
# nameplate.py — in on_mount:
self._handles += [
    self.app.hooks.register("on_error_set",   self._on_error_set,   owner=self, priority=100, name="nameplate_error_set"),
    self.app.hooks.register("on_error_clear", self._on_error_clear, owner=self, priority=100, name="nameplate_error_clear"),
]
```

New methods on `AssistantNameplate`:

```python
def _on_error_set(self, **_) -> None:
    self._pulse_stop()
    self.remove_class("--active", "--idle")
    self.add_class("--error")
    self.refresh()

def _on_error_clear(self, **_) -> None:
    self.remove_class("--error")
    self._activate_idle_phase()
```

`_error_color_hex` read at `on_mount` from component vars:
```python
self._error_color_hex: str = _get_component_var("status-error-color", "#ef5350")
```

CSS addition in `hermes.tcss` (after existing `AssistantNameplate` rules):
```css
AssistantNameplate.--error {
    color: $status-error-color;
}
```

No animation in `--error` state. The nameplate renders its name in `_error_color_hex` statically. `_pulse_stop()` is called first to cancel any running timer.

#### A3-2: HintBar auto-route on error set/clear

In `services/watchers.py`, `on_status_error(value: str)`, after the existing `inp.error_state = value` line:

```python
if value:
    self.app.feedback.flash(
        "hint-bar",
        f"⚠ {value}",
        duration=9999,   # persistent; never expires — cancelled explicitly on clear
        priority=10,     # P0 priority: above normal (0), below nothing
    )
else:
    self.app.feedback.cancel("hint-bar")
```

`duration=9999` is the established "never expire" sentinel (rev-search legend pattern). The `cancel()` call on clear restores the hint bar to idle tip rotation. This is additive — the existing `inp.error_state` mutation is unchanged.

#### A3-3: StatusBar error LEFT-anchored

When `status_error` is non-empty, render the error as the **first segment** at the left of StatusBar, before all other segments. Currently it appends at the right edge.

In `status_bar.py`, at the top of the main render method (before width-branch logic):

```python
if status_error:
    err_text = Text()
    err_text.append(f"⚠ {status_error[:40]}", style=_err_color)
    err_text.append("  ")
    # Append minimal trailing info (model only, no compaction bar, no session)
    _append_model(err_text, ...)
    return err_text
```

Truncate `status_error` at 40 chars to prevent line-wrap. Return early — the normal multi-segment layout is bypassed when an error is active. This ensures the error dominates the bar with no competing segments.

### Tests (A3)

- `test_a3_nameplate_adds_error_class` — trigger `on_error_set` hook; assert nameplate has `--error` and NOT `--active` or `--idle`.
- `test_a3_nameplate_pulse_stopped_on_error` — mock `_pulse_stop`; trigger `on_error_set`; assert `_pulse_stop` called.
- `test_a3_nameplate_restores_idle_on_error_clear` — trigger `on_error_clear`; assert `--error` removed, `_activate_idle_phase` called.
- `test_a3_hintbar_flashed_on_error` — mock `app.feedback.flash`; set `status_error="oops"`; assert flash called with `priority=10, duration=9999` and `"oops"` in message.
- `test_a3_hintbar_cancelled_on_error_clear` — mock `app.feedback.cancel`; set `status_error=""`; assert `cancel("hint-bar")` called.
- `test_a3_statusbar_error_left_anchored` — render StatusBar with `status_error="API timeout"` at width=80; assert `"⚠"` appears within first 10 chars of rendered string.
- `test_a3_statusbar_error_truncated` — render with `status_error="x"*50`; assert rendered error segment ≤ 45 chars.
- `test_a3_statusbar_no_early_return_when_no_error` — render with `status_error=""`; assert normal multi-segment layout (compaction bar present when progress > 0).

---

## A7 — Compaction urgency: HintBar flash at warn threshold + `[!]` badge at critical threshold

### Background

The compaction bar color lerps green→yellow→red, but color alone is low-bandwidth. A user with reduced-color or peripheral-only vision gets no urgency signal.

The existing code already has two inline literal flashes in `services/watchers.py` (`>= 0.9` and `>= 0.99`) and inline color breakpoints in `status_bar.py` `_compaction_color()` (`0.91`, `0.85`, `0.50`). None of these are named constants or config-readable — they cannot be adjusted without editing source. This spec consolidates all compaction thresholds into a single configurable set and adds two new signals at the warn and critical levels.

### Design

#### Step 0 — Extract all compaction thresholds into named constants

Add to `hermes_cli/tui/widgets/status_bar.py` (module level, near `_COMPACTION_ZERO_PROBES`):

```python
# Compaction bar thresholds — all sourced from display config so users can adjust.
# Defaults match the existing hardcoded values; read once in StatusBar.render().
_COMPACT_COLOR_MID   = 0.50   # green→yellow lerp start
_COMPACT_COLOR_WARN  = 0.85   # yellow→red lerp start; also HintBar flash trigger
_COMPACT_COLOR_CRIT  = 0.91   # full red
_COMPACT_BADGE_CRIT  = 0.95   # [!] badge appears
```

These replace the four inline literals in `_compaction_color()` and the bar-render path. At runtime, read the configurable versions from `display` config (same dict `StatusBar` already reads for `context_pct`, `yolo_mode`, etc.):

```python
# In StatusBar.render() alongside other _display_cfg reads:
_compact_warn  = float(_display_cfg.get("compact_warn_threshold",  _COMPACT_COLOR_WARN))
_compact_crit  = float(_display_cfg.get("compact_badge_threshold", _COMPACT_BADGE_CRIT))
```

Pass `_compact_warn` and `_compact_crit` into `_compaction_color()` and the badge check.

Also update `services/watchers.py` `on_status_compaction_progress` to read thresholds from the same config source rather than using the inline `0.9` and `0.99` literals:

```python
# In WatchersService — read once on init or lazily from app config:
_warn  = float(self.app.config.get("display", {}).get("compact_warn_threshold",  0.85))
_crit  = float(self.app.config.get("display", {}).get("compact_badge_threshold", 0.95))
# Replace existing 0.9 / 0.99 literals with _warn / _crit respectively
```

#### A7-1: warn threshold — one-shot HintBar flash

Replace the existing `>= 0.9` flash in `on_status_compaction_progress` with a threshold-driven flash that fires at `_warn`:

```python
# In on_status_compaction_progress(value):
if value >= _warn and not self._compact_warn_flashed:
    self._compact_warn_flashed = True
    self.app.feedback.flash(
        "hint-bar",
        f"Context {int(_warn * 100)}% full — /compact available",
        duration=8.0,
        priority=5,  # below error (10), above default (0)
    )
elif value < _warn:
    self._compact_warn_flashed = False  # reset so it re-fires after a drop+climb
```

The flash message includes the threshold percentage so it stays accurate if the user configures a different value.

#### A7-2: critical threshold — persistent `[!]` badge on bar

In `status_bar.py`, use `_compact_crit` (read from config above) as the badge threshold:

```python
# Before the ▰▱ cell building:
if progress >= _compact_crit:
    text.append("[!] ", style="bold red blink")
```

`blink` degrades gracefully on terminals without ANSI blink (static bold red). Badge disappears when progress drops below `_compact_crit`.

### Tests (A7)

Tests parameterise over the threshold value rather than asserting specific percentages:

- `test_a7_warn_flash_at_threshold` — set `_warn=0.85`; set progress to `_warn`; mock `feedback.flash`; assert flash called with `f"{int(_warn*100)}%"` in message.
- `test_a7_warn_flash_only_once` — set progress to `_warn` then `_warn + 0.05`; assert flash called exactly once.
- `test_a7_warn_flash_resets_below_threshold` — fire at `_warn`, drop to `_warn - 0.15`, fire at `_warn` again; assert flash called twice total.
- `test_a7_warn_not_below_threshold` — set progress to `_warn - 0.01`; assert flash NOT called.
- `test_a7_badge_present_at_crit` — render StatusBar with `progress=_crit`; assert `"[!]"` in rendered string.
- `test_a7_badge_absent_below_crit` — render with `progress=_crit - 0.01`; assert `"[!]"` NOT in rendered string.
- `test_a7_config_override_warn` — set `display.compact_warn_threshold=0.70`; set progress to `0.72`; assert flash fires at the configured level.
- `test_a7_inline_literals_removed` — `grep`/`ast` scan of `watchers.py` and `status_bar.py`; assert `0.9`, `0.99`, `0.91`, `0.85` do NOT appear as bare float literals in compaction-related logic (i.e. they are replaced by named constants or config reads).

---

## Commit plan

Single commit: `fix(tui): audit1 error prominence — A3 error takeover, A7 compaction urgency`

**Dependency note:** A3-2 uses `hooks.on_error_set` — confirm transition name is registered before shipping. Current `EXPECTED_SNAPSHOT` in `test_lifecycle_hooks_phase_c.py` must be updated if new hook registrations are added (Phase D enforcement pattern). A3-1 requires `on_error_set` and `on_error_clear` to be the firing points in `WatchersService.on_status_error` — verify they are fired there before implementing.
