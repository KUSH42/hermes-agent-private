# Tool Panel — Keystroke Log (Convergence Plan Step 6a)

**Status:** IMPLEMENTED
**Date:** 2026-04-28
**Branch base:** `feat/textual-migration`
**Addresses:** Convergence Plan §Step 6a (tool_block_convergence_plan.md:144)
**Test file:** `tests/tui/test_keystroke_log.py`
**Estimated tests:** 15

---

## Summary

Adds an opt-in keypress recorder to `ToolPanel` that writes a JSONL event per
keypress to `~/.hermes/keystroke.jsonl`.  The log records enough context
(phase, kind, density) to answer the convergence plan's priority questions after
one week of self-use: which bindings are actually pressed, which are dead weight,
and how often the `t` kind-cycle key fires against already-classified blocks
(high rate signals classifier disagreement).  Zero overhead when disabled; never
active in CI or packaged builds.

A companion script `tools/analyze_keystroke_log.py` reads the JSONL and
produces the reports needed to drive the Step 7 priority decision.

---

## KL-1 — Recorder module

### Problem

No capture point exists.  All analysis of which bindings matter is currently
audit-derived.

### Fix

Create `hermes_cli/tui/tool_panel/_keystroke_log.py` with:

```python
"""Opt-in keypress recorder for convergence-plan Step 6a.

Enabled by:
  - env var  HERMES_KEYSTROKE_LOG=1, OR
  - ~/.hermes/config.toml  [debug] keystroke_log = true

Never active when the env var HERMES_CI=1 is set (CI guard).
"""
from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    pass  # no runtime deps needed at import time

_log = logging.getLogger(__name__)

# Keys logged verbatim; all other printable chars become "<other>".
# Includes every key in BINDINGS plus navigation keys; "c" excluded (not bound).
_ALLOWLIST: frozenset[str] = frozenset({
    "t", "T", "y", "Y", "C", "H", "I", "u", "o", "e", "p", "P",
    "r", "a", "E", "O", "f", "j", "k", "J", "K", "D", "x",
    "plus", "minus", "asterisk", "less_than_sign", "greater_than_sign",
    "question_mark",
    "escape", "enter", "tab", "space", "f1",
    "up", "down", "left", "right",
    "page_up", "page_down",
    "shift+d",
})

_ROTATE_BYTES: int = 5 * 1024 * 1024  # 5 MB
_LOG_PATH: Path = Path.home() / ".hermes" / "keystroke.jsonl"


def _is_enabled() -> bool:
    """Return True iff recording is enabled and not suppressed by CI guard."""
    if os.environ.get("HERMES_CI") == "1":
        return False
    if os.environ.get("HERMES_KEYSTROKE_LOG") == "1":
        return True
    try:
        import tomllib  # Python 3.11+
    except ImportError:
        try:
            import tomli as tomllib  # type: ignore[no-redef]
        except ImportError:
            return False
    cfg_path = Path.home() / ".hermes" / "config.toml"
    if not cfg_path.exists():
        return False
    try:
        with cfg_path.open("rb") as fh:
            data = tomllib.load(fh)
        return bool(data.get("debug", {}).get("keystroke_log", False))
    except Exception:
        _log.warning("keystroke_log: failed to parse config.toml", exc_info=True)
        return False


# Evaluated once at module import so overhead per keypress is a single bool read.
ENABLED: bool = _is_enabled()


def _redact(key: str) -> str:
    """Return key verbatim if in allowlist, else '<other>'."""
    return key if key in _ALLOWLIST else "<other>"


def _rotate_if_needed(path: Path) -> None:
    """Rotate path → path.1 when path exceeds _ROTATE_BYTES; keep one backup."""
    try:
        if path.stat().st_size >= _ROTATE_BYTES:
            rotated = path.with_suffix(".jsonl.1")
            path.rename(rotated)
    except FileNotFoundError:
        pass  # file doesn't exist yet — nothing to rotate
    except Exception:
        _log.warning("keystroke_log: rotation failed", exc_info=True)


def _base_row(
    event_type: str,
    block_id: str,
    phase: str,
    kind: "str | None",
    density: str,
    focused: bool,
) -> dict:
    return {
        "ts": round(time.time(), 3),
        "event_type": event_type,
        "block_id": block_id,
        "phase": phase,
        "kind": kind,
        "density": density,
        "focused": focused,
    }


def _append(row: dict) -> None:
    path = _LOG_PATH
    try:
        _rotate_if_needed(path)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
    except Exception:
        _log.warning("keystroke_log: write failed", exc_info=True)


def record(
    key: str,
    block_id: str,
    phase: str,
    kind: "str | None",
    density: str,
    focused: bool,
) -> None:
    """Append one key-event JSONL record.

    Called from ToolPanel.on_key (main thread) — must be fast (<50 µs).
    """
    if not ENABLED:
        return
    row = _base_row("key", block_id, phase, kind, density, focused)
    row["key"] = _redact(key)
    _append(row)


def record_mouse(
    button: str,
    x: int,
    y: int,
    widget: str,
    block_id: str,
    phase: str,
    kind: "str | None",
    density: str,
    focused: bool,
) -> None:
    """Append one mouse-event JSONL record.

    `button` must be one of: "left", "right", "middle", "scroll_up", "scroll_down".
    Called from ToolPanel.on_mouse_* handlers (main thread).
    """
    if not ENABLED:
        return
    row = _base_row("mouse", block_id, phase, kind, density, focused)
    row["button"] = button
    row["x"] = x
    row["y"] = y
    row["widget"] = widget
    _append(row)


def record_component(
    action: str,
    widget: str,
    block_id: str,
    phase: str,
    kind: "str | None",
    density: str,
    focused: bool,
    extra: "dict | None" = None,
) -> None:
    """Append one component-interaction JSONL record.

    `action` is a symbolic name from the catalogue in KL-7.
    Called from discrete interaction sites inside ToolPanel and its children.
    """
    if not ENABLED:
        return
    row = _base_row("component", block_id, phase, kind, density, focused)
    row["action"] = action
    row["widget"] = widget
    row["extra"] = extra
    _append(row)
```

#### Schema fields

All records share a common envelope plus event-type-specific fields:

**Common envelope (all event types)**

| Field | Type | Source |
|-------|------|--------|
| `ts` | float (3 dp) | `time.time()` — wall-clock; comparable across sessions |
| `event_type` | str | `"key"` \| `"mouse"` \| `"component"` |
| `block_id` | str | `vs.tool_call_id` or `"gen-{vs.gen_index}"` or `"unknown"` |
| `phase` | str | `vs.state.value` or `"unknown"` |
| `kind` | str \| null | `vs.kind.kind.value` if `vs.kind` is not None, else null |
| `density` | str | `self.density.value` (reactive, always up-to-date) |
| `focused` | bool | `self.has_focus` at moment of event |

**Key-event additional fields**

| Field | Type | Source |
|-------|------|--------|
| `key` | str | `event.key` after redaction |

**Mouse-event additional fields**

| Field | Type | Source |
|-------|------|--------|
| `button` | str | `"left"` \| `"right"` \| `"middle"` \| `"scroll_up"` \| `"scroll_down"` |
| `x` | int | `event.x` (widget-relative column) |
| `y` | int | `event.y` (widget-relative row) |
| `widget` | str | `type(event.widget).__name__` or `"unknown"` |

**Component-interaction additional fields**

| Field | Type | Source |
|-------|------|--------|
| `action` | str | symbolic action name (see KL-7 catalogue) |
| `widget` | str | `type(source_widget).__name__` |
| `extra` | dict \| null | action-specific payload (see KL-7) |

#### Privacy contract

- Only keys in `_ALLOWLIST` log verbatim; all other printable keys log as `"<other>"`.
- Mouse coordinates are widget-relative integers — no screen positions, no content.
- Component `extra` payloads contain only numeric values and enum names — no tool args, result text, file paths, or tool names.
- No tool args, result text, file paths, or tool names appear in any record type.

#### Output path + rotation

- Path: `~/.hermes/keystroke.jsonl` (append-only).
- Rotate at 5 MB → `.jsonl.1` (one backup kept; older backup overwritten).
- Rotation checked inside each `record()` call before appending.

### Tests (3)

- `test_disabled_no_file_write` — with `ENABLED=False`, all three `record*()` functions write nothing
- `test_schema_fields_and_types` — happy-path `record()` call produces JSONL with `event_type="key"` and all required fields; `record_mouse()` produces `event_type="mouse"` with `button/x/y/widget`; `record_component()` produces `event_type="component"` with `action/widget/extra`
- `test_redaction_non_allowlist` — key `"q"` logs as `"<other>"`; key `"t"` logs as `"t"`

---

## KL-2 — Hook in ToolPanel.on_key

### Problem

`ToolPanel` (`hermes_cli/tui/tool_panel/_core.py`:168) has 32 BINDINGS but no
`on_key` handler.  There is no single site that intercepts every keypress
delivered to a focused panel, including unbound keys.

### Fix

Add `on_key` to `ToolPanel` in `_core.py`.  This fires **before** Textual's
BINDINGS dispatch for every `Key` event directed at the focused widget, and
captures unbound keys that BINDINGS would silently ignore.

Add to the `TYPE_CHECKING` block in `_core.py`:
```python
if TYPE_CHECKING:
    from textual.events import Key, Click, MouseScrollUp, MouseScrollDown
```
(These are already quoted in the handler signatures so they are runtime-free; they just need to be resolvable for type checkers.)

Add `_ks_context()` to `ToolPanel` in `_core.py`:

```python
def _ks_context(self) -> "tuple[str, str, str | None]":
    """Return (block_id, phase, kind_val) for keystroke/mouse logging."""
    vs = self._view_state or self._lookup_view_state()
    if vs is not None:
        block_id = vs.tool_call_id or (
            f"gen-{vs.gen_index}" if vs.gen_index is not None else "unknown"
        )
        phase = vs.state.value
        kind_val = vs.kind.kind.value if vs.kind is not None else None
    else:
        block_id = "unknown"
        phase = "unknown"
        kind_val = None
    return block_id, phase, kind_val
```

Add `on_key` to `ToolPanel` in `_core.py`:

```python
def on_key(self, event: "Key") -> None:
    """KL-2: Keystroke recorder hook — fires before BINDINGS dispatch."""
    from ._keystroke_log import record, ENABLED
    if not ENABLED:
        return
    block_id, phase, kind_val = self._ks_context()
    record(
        key=event.key,
        block_id=block_id,
        phase=phase,
        kind=kind_val,
        density=self.density.value,
        focused=self.has_focus,
    )
```

**Why `on_key` not a watcher on each action method:**
- `on_key` fires for *every* key, including unbound ones.  The non-presses are
  the signal: a key that exists in BINDINGS but never fires means the binding
  may be removable.
- One hook, one place, no per-action modification required.

**Why `ENABLED` short-circuit at the top:**
- `ENABLED` is a module-level bool evaluated once at import.  The guard costs
  one Python bool read on every keypress when disabled — effectively zero.

### Tests (2)

- `test_hook_calls_record_when_enabled` — patch `hermes_cli.tui.tool_panel._keystroke_log.ENABLED`
  to `True`; mock `record`; simulate `Key` event on a panel with a wired
  `_view_state`; assert `record` called with correct `block_id`, `phase`,
  `kind`, `density`, `focused`
- `test_hook_skips_record_when_disabled` — patch `ENABLED=False`; simulate key;
  assert `record` not called

---

## KL-3 — Config flag

### Problem

No mechanism exists to enable recording without setting an env var.  Users
running hermes interactively need a persistent opt-in that survives across
shell sessions.

### Fix

The recorder already reads `~/.hermes/config.toml` in `_is_enabled()`.  No
additional code required beyond documenting the contract:

```toml
# ~/.hermes/config.toml
[debug]
keystroke_log = true   # enable keystroke recorder (Step 6a)
```

The `[debug]` table is the canonical location for all diagnostic flags in
hermes config (no existing key conflicts as of 2026-04-28).

The `tomllib` import falls back gracefully when `tomli` is absent or the file
does not exist — `_is_enabled()` returns False without raising.

### Tests (2)

- `test_env_var_enables_recording` — `HERMES_KEYSTROKE_LOG=1`, `HERMES_CI`
  unset → `_is_enabled()` returns True
- `test_ci_guard_suppresses_recording` — `HERMES_CI=1`, `HERMES_KEYSTROKE_LOG=1`
  → `_is_enabled()` returns False (CI wins)

---

## KL-4 — Rotation at 5 MB

### Problem

Append-only log grows unbounded; one week of normal use at ~50 keys/min is
~500 KB (small), but heavy sessions or leave-running scenarios could bloat it.

### Fix

Already implemented in `_keystroke_log.py` (`_rotate_if_needed`):
- On each `record()` call, stat the file before appending.
- If `st_size >= 5 MB`: rename `keystroke.jsonl → keystroke.jsonl.1`.
- Append to freshly-created `keystroke.jsonl`.
- One backup kept; `.jsonl.1` is overwritten on the next rotation.

`stat()` failure (file not yet created) is swallowed as expected via
`except FileNotFoundError: pass` — the only narrow case where swallowing is
correct here.

### Tests (1)

- `test_rotation_triggers_at_threshold` — write a fake `keystroke.jsonl` of
  exactly `_ROTATE_BYTES` bytes; call `record()`; assert `keystroke.jsonl.1`
  exists and `keystroke.jsonl` is a new file containing exactly one line

---

## KL-5 — Analysis harness

### Problem

Raw JSONL is not actionable.  The convergence plan requires four reports
(Step 6a:147–150); this spec adds two more (mouse heatmap + component
interactions) to cover the three event types captured.

### Fix

Create `tools/analyze_keystroke_log.py` (standalone script, no hermes imports):

```python
#!/usr/bin/env python3
"""Analyze ~/.hermes/keystroke.jsonl for convergence-plan Step 6a.

Usage:
    python tools/analyze_keystroke_log.py [path]

Reports:
  1. Per-key total count + per-(phase, kind, density) breakdown
  2. Zero-press keys from the BINDINGS allowlist
  3. `t` press rate: kind=null vs kind=non-null (classifier disagreement proxy)
  4. Density distribution at first-key time per block
  5. Mouse click heatmap: per-widget-type click counts + scroll vs click ratio
  6. Component interaction totals: per-action counts + density_toggle from→to matrix
"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

# Keys known to be bound — every key present in ToolPanel.BINDINGS.
# Does NOT include navigation-only or unbound keys (escape, tab, space, up/down/etc).
_BOUND_KEYS = frozenset({
    "t", "T", "y", "Y", "C", "H", "I", "u", "o", "e", "p", "P",
    "r", "a", "E", "O", "f", "j", "k", "J", "K", "D", "x",
    "plus", "minus", "asterisk", "less_than_sign", "greater_than_sign",
    "question_mark", "enter", "f1", "shift+d",
})


def load(path: Path) -> list[dict]:
    rows = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def report(rows: list[dict]) -> None:
    total_by_key: Counter[str] = Counter()
    breakdown: dict[str, Counter] = defaultdict(Counter)
    first_density_per_block: dict[str, str] = {}
    t_by_kind_null: Counter[str] = Counter()   # "null" vs "non-null"

    click_by_widget: Counter[str] = Counter()
    scroll_total: int = 0
    click_total: int = 0

    component_by_action: Counter[str] = Counter()
    density_toggle_matrix: Counter[tuple[str, str]] = Counter()

    for row in rows:
        etype = row.get("event_type", "key")  # back-compat: old rows lack event_type

        if etype == "key":
            key = row["key"]
            ctx = (row["phase"], row.get("kind"), row["density"])
            total_by_key[key] += 1
            breakdown[key][ctx] += 1
            block_id = row["block_id"]
            if block_id not in first_density_per_block:
                first_density_per_block[block_id] = row["density"]
            if key == "t":
                bucket = "kind=null" if row.get("kind") is None else "kind=non-null"
                t_by_kind_null[bucket] += 1

        elif etype == "mouse":
            button = row.get("button", "unknown")
            widget = row.get("widget", "unknown")
            if button in ("scroll_up", "scroll_down"):
                scroll_total += 1
            else:
                click_total += 1
                click_by_widget[widget] += 1

        elif etype == "component":
            action = row.get("action", "unknown")
            component_by_action[action] += 1
            if action == "density_toggle":
                extra = row.get("extra") or {}
                key_from = extra.get("from", "?")
                key_to = extra.get("to", "?")
                density_toggle_matrix[(key_from, key_to)] += 1

    print("=== 1. Per-key totals ===")
    for key, count in total_by_key.most_common():
        print(f"  {key:30s}  {count:6d}")
        for ctx, n in breakdown[key].most_common(5):
            print(f"    {str(ctx):60s}  {n}")

    print("\n=== 2. Zero-press bound keys ===")
    zero = sorted(_BOUND_KEYS - set(total_by_key))
    print("  " + ", ".join(zero) if zero else "  (none)")

    print("\n=== 3. `t` key — classifier disagreement proxy ===")
    for bucket, n in t_by_kind_null.items():
        print(f"  {bucket}: {n}")
    total_t = sum(t_by_kind_null.values())
    if total_t:
        non_null = t_by_kind_null.get("kind=non-null", 0)
        print(f"  rate at kind!=null: {non_null/total_t:.1%}")

    print("\n=== 4. Density at first keypress per block ===")
    density_dist: Counter[str] = Counter(first_density_per_block.values())
    for tier, n in density_dist.most_common():
        print(f"  {tier:10s}  {n:6d}")

    print("\n=== 5. Mouse — click heatmap + scroll ratio ===")
    print(f"  total clicks:  {click_total}")
    print(f"  total scrolls: {scroll_total}")
    if click_total + scroll_total:
        ratio = scroll_total / (click_total + scroll_total)
        print(f"  scroll ratio:  {ratio:.1%}")
    print("  clicks by widget type:")
    for widget, n in click_by_widget.most_common():
        print(f"    {widget:40s}  {n:6d}")

    print("\n=== 6. Component interactions ===")
    for action, n in component_by_action.most_common():
        print(f"  {action:30s}  {n:6d}")
    if density_toggle_matrix:
        print("  density_toggle from→to matrix:")
        for (frm, to), n in density_toggle_matrix.most_common():
            print(f"    {frm:12s} → {to:12s}  {n}")


if __name__ == "__main__":
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / ".hermes" / "keystroke.jsonl"
    if not path.exists():
        print(f"No log at {path}", file=sys.stderr)
        sys.exit(1)
    report(load(path))
```

### Tests (2)

- `test_analyzer_counts_match_fixture` — handcrafted 15-row JSONL fixture
  mixing `event_type` values (`key`, `mouse`, `component`); assert
  `total_by_key["t"] == 3`, `click_by_widget["ToolCallHeader"] == 2`,
  `component_by_action["density_toggle"] == 1`, density distribution matches
  expected Counter; back-compat: rows without `event_type` field treated as `"key"`
- `test_analyzer_t_rate_classifier_proxy` — fixture with 4 `t` rows: 3 with
  `kind=null`, 1 with `kind="diff"`; assert rate reported as 25% at `kind!=null`

---

## KL-6 — Mouse event hooks

### Problem

Click and scroll events on `ToolPanel` and its child blocks are not captured.
High click rate on collapsed blocks (header area) signals that expand-on-click
discoverability is failing.  Scroll events indicate content overflow that
density settings are not handling.

### Fix

Add three handlers to `ToolPanel` in `_core.py`:

```python
def on_click(self, event: "Click") -> None:
    """KL-6a: Mouse click recorder."""
    from ._keystroke_log import record_mouse, ENABLED
    if not ENABLED:
        return
    block_id, phase, kind_val = self._ks_context()
    record_mouse(
        button="left" if event.button == 1 else "middle" if event.button == 2 else "right" if event.button == 3 else "unknown",
        x=event.x,
        y=event.y,
        widget=type(event.widget).__name__ if event.widget is not None else "unknown",
        block_id=block_id,
        phase=phase,
        kind=kind_val,
        density=self.density.value,
        focused=self.has_focus,
    )

def on_mouse_scroll_up(self, event: "MouseScrollUp") -> None:
    """KL-6b: Scroll-up recorder."""
    from ._keystroke_log import record_mouse, ENABLED
    if not ENABLED:
        return
    block_id, phase, kind_val = self._ks_context()
    record_mouse(
        button="scroll_up",
        x=event.x, y=event.y,
        widget=type(event.widget).__name__ if event.widget is not None else "unknown",
        block_id=block_id, phase=phase, kind=kind_val,
        density=self.density.value, focused=self.has_focus,
    )

def on_mouse_scroll_down(self, event: "MouseScrollDown") -> None:
    """KL-6c: Scroll-down recorder."""
    from ._keystroke_log import record_mouse, ENABLED
    if not ENABLED:
        return
    block_id, phase, kind_val = self._ks_context()
    record_mouse(
        button="scroll_down",
        x=event.x, y=event.y,
        widget=type(event.widget).__name__ if event.widget is not None else "unknown",
        block_id=block_id, phase=phase, kind=kind_val,
        density=self.density.value, focused=self.has_focus,
    )
```

All three handlers reuse `_ks_context()` defined in KL-2.

**Why capture scroll:** scroll events on a non-scrollable body pane (COMPACT
tier) indicate that users expect more content — direct signal for density
resolver miscalibration.

**Widget name in `button` vs separate field:** widget is captured in the
`widget` field (not the `button` field) so the analyzer can pivot on
which widget type receives the most clicks independently of button type.

### Tests (3)

- `test_click_event_logged` — mock `record_mouse`; simulate `Click(button=1)`
  on a wired panel; assert `record_mouse` called with `button="left"` and
  correct `x`, `y`, `widget`, `block_id`
- `test_scroll_up_logged` — simulate `MouseScrollUp`; assert `button="scroll_up"`
- `test_scroll_down_logged` — simulate `MouseScrollDown`; assert `button="scroll_down"`

---

## KL-7 — Component interaction hooks

### Problem

Key and mouse events capture *input*, but discrete UI state transitions — overlay
open/close, density toggle, kind-cycle completion, hint row dismiss — are not
captured.  These are higher-signal than raw keypress counts because they
represent *intent completed*, not keys pressed.

### Fix

Add `record_component()` call-sites at each of the following transitions.
Key/density/kind/copy/scroll sites are in `_actions.py` (`_ToolPanelActionsMixin` methods);
overlay and hint sites are in `_core.py`.  The
`action` string is the canonical symbolic name; the `extra` dict carries
numeric/enum context only.

#### Interaction catalogue

| `action` | Source site | `extra` |
|----------|-------------|---------|
| `"density_toggle"` | `action_density_cycle` / `action_density_cycle_reverse` exit (`_actions.py`) | `{"from": old_tier, "to": new_tier}` |
| `"kind_override"` | `action_cycle_kind` exit (`_actions.py`) | `{"from": old_kind, "to": new_kind}` |
| `"expand_toggle"` | header click / `enter` key → `action_toggle_collapse` exit (`_actions.py`) | `{"expanded": bool}` |
| `"hint_dismiss"` | HintRow dismiss callback (`_core.py`) | `null` |
| `"overlay_open"` | overlay mount (tools/session overlays) (`_core.py`) | `{"overlay": cls_name}` |
| `"overlay_close"` | overlay unmount (`_core.py`) | `{"overlay": cls_name}` |
| `"copy_action"` | any `action_copy_*` exit (`_actions.py`) | `null` |
| `"body_scroll"` | BodyPane scroll-to-end trigger | `{"rows_visible": int}` |

Call pattern at each site (example for `density_toggle`):

```python
from ._keystroke_log import record_component, ENABLED

# inside action_density_cycle (and action_density_cycle_reverse), after new density applied:
if ENABLED:
    block_id, phase, kind_val = self._ks_context()
    record_component(
        action="density_toggle",
        widget=type(self).__name__,
        block_id=block_id,
        phase=phase,
        kind=kind_val,
        density=self.density.value,   # value AFTER toggle
        focused=self.has_focus,
        extra={"from": old_tier, "to": self.density.value},
    )
```

**Why post-action not pre-action:** `density` in the envelope reflects the
state *after* the interaction; `extra.from` captures the prior state.
Pre-action recording would require a separate pre-snapshot and doubles
complexity for no analytic gain.

**Overlay events use `cls_name` not widget id:** overlay class names are
stable enum-like identifiers; instance ids are ephemeral and not useful for
aggregation.

### Tests (2)

- `test_component_density_toggle_logged` — mock `record_component`; call
  `action_density_cycle` on a panel wired with `_view_state`; assert
  `record_component` called with `action="density_toggle"`,
  `extra={"from": ..., "to": ...}`
- `test_component_kind_override_logged` — same pattern for `action_cycle_kind`;
  assert `action="kind_override"` and `extra` contains `from`/`to` kind values

---

## Implementation order

1. **KL-1** first — recorder module (`record`, `record_mouse`, `record_component`, `_base_row`, `_append`); no deps; all other pieces import it
2. **KL-3** no additional code; doc only
3. **KL-4** covered by KL-1 implementation (`_rotate_if_needed` via `_append`)
4. **KL-2** — add `_ks_context()` helper + `on_key` hook to `_core.py`
5. **KL-6** — add `on_click`, `on_mouse_scroll_up`, `on_mouse_scroll_down` to `_core.py`; reuses `_ks_context()`
6. **KL-7** — add `record_component()` call-sites at each catalogue entry; action-method sites in `_actions.py`, overlay/hint sites in `_core.py`; reuses `_ks_context()`
7. **KL-5** — extend analyzer to handle all three `event_type` values; no hermes imports, independent of above

---

## Acceptance criteria

| Criterion | Verification |
|-----------|-------------|
| Zero overhead when disabled | `ENABLED=False` path: one bool read; all three `record*()` functions confirmed by test |
| <50 µs per keypress when enabled | Timed assertion in `test_hook_calls_record_when_enabled` wrapping `record()` |
| <50 µs per mouse event when enabled | Timed assertion in `test_click_event_logged` wrapping `record_mouse()` |
| Component sites fire post-action only | `test_component_density_toggle_logged` asserts `extra.from` ≠ `extra.to` and density value is post-toggle |
| Opt-in only — never logs in CI | `HERMES_CI=1` guard + `test_ci_guard_suppresses_recording` |
| All three event types parseable by analyzer | `test_analyzer_counts_match_fixture` with mixed-type fixture |
| Back-compat: old rows (no event_type) treated as key | asserted in `test_analyzer_counts_match_fixture` |
| Convergence plan 6a checkboxes flip | All four items in `tool_block_convergence_plan.md:146–149` checked after merge |
| 1-week self-use period gates analysis | `analyze_keystroke_log.py` run after week elapses; findings drive Step 7 |

---

## Test file layout

```python
# tests/tui/test_keystroke_log.py

class TestRecorderModule:         # 3 tests (KL-1)
    test_disabled_no_file_write          # all three record*() functions no-op
    test_schema_fields_and_types         # key / mouse / component envelopes correct
    test_redaction_non_allowlist

class TestOnKeyHook:              # 2 tests (KL-2)
    test_hook_calls_record_when_enabled
    test_hook_skips_record_when_disabled

class TestConfigFlag:             # 2 tests (KL-3)
    test_env_var_enables_recording
    test_ci_guard_suppresses_recording

class TestRotation:               # 1 test (KL-4)
    test_rotation_triggers_at_threshold

class TestAnalyzer:               # 2 tests (KL-5)
    test_analyzer_counts_match_fixture   # mixed event_type fixture; back-compat
    test_analyzer_t_rate_classifier_proxy

class TestMouseHooks:             # 3 tests (KL-6)
    test_click_event_logged
    test_scroll_up_logged
    test_scroll_down_logged

class TestComponentHooks:         # 2 tests (KL-7)
    test_component_density_toggle_logged
    test_component_kind_override_logged

# Total: 15 tests
```

All tests use `tmp_path` fixtures for file writes; no full app runs required.
`ToolPanel` hook tests use `types.SimpleNamespace` for `_view_state` and mock
`record*` functions via `unittest.mock.patch`.  Mouse event tests construct
minimal Textual `Click` / `MouseScrollUp` / `MouseScrollDown` instances using
`SimpleNamespace` stubs (no pilot required).
