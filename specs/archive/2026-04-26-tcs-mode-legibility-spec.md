# Tool Calls — Mode Legibility Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-26
**Branch base:** `feat/textual-migration`
**Addresses:** TCS audit 2026-04-26 issues M-1 (kind cycle hides current state), M-2 (group widget keyboard incomplete). M-3 (spinner identity) is handled by CL-6 in the canonical-liveness spec; this spec only references it.
**Test file:** `tests/tui/test_tool_mode_legibility.py`
**Estimated tests:** 18

---

## Summary

Two affordances on the tool block hide their state from the user. The kind cycle (`t` → CODE → JSON → DIFF → TABLE → LOG → SEARCH → auto) advances opaquely — the user sees the body change but doesn't know what *current* kind is and has no preview of what `t` will do next. The group widget accepts focus but has only one binding (`shift+enter` peek_focused) — there's no `enter` to toggle group collapse, so users navigating with the keyboard hit a dead end at the group header and must reach for the mouse.

This spec adds an explicit kind state surface (a small caption on the header rail when override is active), a backwards-cycle hotkey (`shift+T`) to undo a wrong cycle without spinning forward through every other kind, and the missing group keyboard contract (`enter` toggles collapse, focus enters/exits group via `tab`).

---

## Non-Goals

- Changing the ToolPanel cycle order (already locked at `KO-B`).
- Adding `enter → toggle_collapse` to ToolPanel — it already has it (`_core.py` BINDINGS); this spec adds it only to ToolGroup.
- Surfacing the kind override on the HintBar (already done via `KO-A..KO-D`); this spec adds it to the block header only.

---

## ML-1 — Kind override caption visible on header

### Problem

When the user presses `t` with ToolPanel focus, `action_cycle_kind` writes `view.user_kind_override` (a `ResultKind | None`). The HintBar shows the current kind via `clear_kind_override()` / `update_kind_override()` (memory `KO-A..KO-D`), but the *block header itself* — the thing the user is looking at — has no persistent indicator. If the user tabs to a different block and tabs back, they have to remember which kind was set.

### Fix

Add a `kind` segment to the header tail using `view.user_kind_override` as the source of truth (the same field `action_cycle_kind` writes):

```python
# tool_blocks/_header.py — _render_v4, after the existing primary_hero branch,
# before the chevron block (around line 319–325)

if self._panel is not None:
    _view = getattr(self._panel, "_view_state", None)
    _override = getattr(_view, "user_kind_override", None) if _view else None
    if _override is not None:
        kind_label = _override.value.lower()  # e.g. "code", "diff", "json"
        tail_segments.append(("kind", Text(
            f"  as {kind_label}",
            style=f"dim italic {self._colors().accent}",
        )))
```

Add `"kind"` to the drop-order arrays at moderate priority (high-signal when override is active; invisible otherwise):

```python
# layout_resolver.py — _DROP_ORDER_DEFAULT (insert "kind" after "duration")

_DROP_ORDER_DEFAULT: list[str] = [
    "chip",
    "linecount",
    "duration",
    "kind",        # NEW — drop before flash but after duration
    "flash",
    "chevron",
    "diff",
    "hero",
    "exit",
    "stderrwarn",
    "remediation",
]

# Same insertion in _DROP_ORDER_HERO: after "duration", before "flash".
# In _DROP_ORDER_COMPACT: after "flash", before "chevron" (parity with default priority).
```

(Note: if the recovery-contract spec removes `stderrwarn` and `remediation` from these arrays, the `kind` position is unaffected — it sits before those entries.)

### Behavior table

| State                         | Header shows                               |
|-------------------------------|--------------------------------------------|
| No kind override (auto)       | (no kind segment)                          |
| Override = CODE               | `... · as code · ...` segment              |
| Override = DIFF               | `... · as diff · ...`                      |
| Override = JSON               | `... · as json · ...`                      |
| Override = TABLE              | `... · as table · ...`                     |
| Override = LOG                | `... · as log · ...`                       |
| Override = SEARCH             | `... · as search · ...`                    |

### Tests (4)

- `test_kind_segment_absent_when_override_none`
- `test_kind_segment_shows_lowercase_value` — `view.user_kind_override=ResultKind.CODE` → segment text contains `"as code"`.
- `test_kind_segment_in_drop_order_default`
- `test_kind_segment_dropped_before_hero_under_pressure`

---

## ML-2 — `shift+T` reverts kind override on ToolPanel (canonical undo)

### Problem

`action_kind_revert` exists in `_streaming.py:714` and is already bound there (`T → kind_revert` in StreamingBlock BINDINGS, line 103). The ToolPanel mixin (`_actions.py`) has `action_cycle_kind` but no `action_kind_revert` — so pressing `T` with the ToolPanel focused does nothing. Even with the trimmed 7-stop cycle, advancing through 6 kinds to undo a one-step mistake is friction.

### Fix

Add `T → kind_revert` to ToolPanel `_core.py` BINDINGS and implement the action in `_actions.py`:

```python
# _core.py — BINDINGS (add after the "t" binding)

Binding("T", "kind_revert", "Revert kind override", show=False),  # NEW
```

```python
# _actions.py — new method on ToolPanelActionsMixin

def action_kind_revert(self) -> None:
    """Clear user_kind_override and flash confirmation."""
    view = self._view_state or self._lookup_view_state()  # type: ignore[attr-defined]
    if view is None:
        self._flash_header("no block focused", tone="warning")
        return
    if view.user_kind_override is None:
        self._flash_header("render as: no override", tone="warning")
        return
    view.user_kind_override = None
    self.force_renderer(None)  # type: ignore[attr-defined]
    self._flash_header("render as: auto", tone="accent")
```

Update the contextual hint to surface `[T]` when an override is active:

```python
# _actions.py — _collect_hints, replace the kind branch

if not streaming and not is_error and rs is not None:
    view = self._view_state or self._lookup_view_state()  # type: ignore[attr-defined]
    current = getattr(view, "user_kind_override", None) if view else None
    next_kind = self._next_kind_label(current)
    contextual.append(("t", f"as {next_kind}"))
    if current is not None:
        contextual.append(("T", "auto"))   # revert hint when override active
```

### Behavior table

| Action            | Override before | Override after | Flash                    |
|-------------------|----------------|----------------|--------------------------|
| `t` (auto)        | None           | CODE           | "render as: code"        |
| `t` (CODE)        | CODE           | JSON           | "render as: json"        |
| `T` (CODE)        | CODE           | None           | "render as: auto"        |
| `T` (auto)        | None           | None           | "render as: no override" |

### Tests (4)

- `test_shift_t_binding_present_on_tool_panel` — checks `_core.py` BINDINGS list contains `("T", "kind_revert")`.
- `test_action_kind_revert_clears_user_kind_override`
- `test_action_kind_revert_no_op_when_no_override` — flash contains "no override".
- `test_revert_hint_in_contextual_when_override_active`

---

## ML-3 — Cycle preview hint shows next kind

### Problem

After hint-pipeline spec H-2, the contextual hint says `[t] render as`. The label is opaque — user has no idea what `t` will produce. The flash on `t` says e.g. `"render as: code"` but flash is post-action, not predictive.

### Fix

Update the hint label to name the *next* kind in the cycle. The hint lives in the ToolPanel mixin (`_actions.py`), which uses the `ResultKind`-based cycle from `action_cycle_kind`. `_next_kind_label` must mirror that same cycle tuple:

```python
# _actions.py — _next_kind_label (new private method on ToolPanelActionsMixin)

_KIND_CYCLE: "tuple[ResultKind | None, ...]" = (
    None,               # auto
    ResultKind.CODE,
    ResultKind.JSON,
    ResultKind.DIFF,
    ResultKind.TABLE,
    ResultKind.LOG,
    ResultKind.SEARCH,
)

def _next_kind_label(self, current: "ResultKind | None") -> str:
    """Return the lowercase label of the kind `t` would advance to."""
    from hermes_cli.tui.tool_payload import ResultKind as _RK
    try:
        idx = _KIND_CYCLE.index(current)
    except ValueError:
        idx = -1
    nxt = _KIND_CYCLE[(idx + 1) % len(_KIND_CYCLE)]
    return nxt.value.lower() if nxt is not None else "auto"
```

The `_collect_hints` kind branch (from ML-2 fix above) already calls `_next_kind_label(current)` with `current = view.user_kind_override`.

### Behavior table

| Current override | `t` hint label |
|------------------|----------------|
| None (auto)      | `as code`      |
| CODE             | `as json`      |
| JSON             | `as diff`      |
| DIFF             | `as table`     |
| TABLE            | `as log`       |
| LOG              | `as search`    |
| SEARCH           | `as auto`      |

### Tests (3)

- `test_next_kind_label_no_override_returns_code` — None → "code" (first non-auto stop).
- `test_next_kind_label_advances` — CODE → "json", LOG → "search", SEARCH → "code".
- `test_hint_label_uses_next_kind` — mocked `view.user_kind_override=ResultKind.JSON` → hint text `"as diff"`.

---

## ML-4 — `enter` toggles ToolGroup collapse

### Problem

`tool_group.py:315–317`:

```python
BINDINGS = [
    Binding("shift+enter", "peek_focused", "peek focused", show=False),
]
```

`enter` is unbound on ToolGroup. (Note: ToolPanel has `enter → toggle_collapse` in `_core.py`, but ToolGroup is a separate `Widget` subclass — it does not inherit from ToolPanel and gets no such binding.) A keyboard user tabs onto the ToolGroup, sees the focused header (CSS `:focus > GroupHeader { background: $boost }`), and has no way to expand/collapse the group without the mouse.

### Fix

Add an `enter` binding and `action_toggle_collapse` to ToolGroup:

```python
# tool_group.py — BINDINGS

BINDINGS = [
    Binding("enter",       "toggle_collapse", "Toggle group", show=False),  # NEW
    Binding("shift+enter", "peek_focused",    "Peek focused", show=False),
]

def action_toggle_collapse(self) -> None:
    """Toggle group collapse via keyboard (parity with on_click)."""
    self._user_collapsed = not self.collapsed
    self.collapsed = self._user_collapsed
```

GroupHeader already shows `▸/▾` toggle glyph based on `_collapsed`; the on_click path (line 393) and the new keyboard path share the same `_user_collapsed` / `collapsed` state.

Hint discovery is out of scope — delegated to the global key-hint surface.

### Tests (4)

- `test_group_enter_binding_present`
- `test_action_toggle_collapse_flips_state` — collapsed=False → action → collapsed=True.
- `test_action_toggle_collapse_round_trip` — two presses returns to start.
- `test_keyboard_toggle_matches_click_path` — final state after `enter` matches `on_click` path.

---

## ML-5 — Tab navigates into and out of a group cleanly

### Problem

When the user tabs through tool blocks, the focus order may enter a collapsed ToolGroup and try to focus its children (which are hidden via `ToolGroup.--collapsed GroupBody { display: none }`). Textual may still visit those hidden children in tab order, leaving the user stuck in an invisible widget.

GroupHeader is not focusable (`can_focus = False`, line 162) and the group container is (`can_focus = True`, line 311). Tab order contract:

```
ToolGroup (collapsed)        → next ToolGroup (skip body)
ToolGroup (expanded) → child → next sibling child → ... → next ToolGroup
```

### Fix

Verify Textual's default tab order already skips hidden children for collapsed groups. If not, add:

```python
# tool_group.py — guard against focus descending into collapsed body

def on_descendant_focus(self, event: "events.DescendantFocus") -> None:
    """Prevent focus from entering a collapsed group's body."""
    if self.collapsed and event.widget is not self:
        # Re-focus the group itself; Textual's tab-to-next will then skip body.
        self.focus()
        event.stop()
```

Note: the correct Textual event attribute is `event.widget` (not `event.descendant`).

### Tests (3)

- `test_tab_order_collapsed_group_skips_body`
- `test_tab_order_expanded_group_visits_first_child`
- `test_tab_into_group_then_shift_tab_out`

---

## Files Changed

| File | Purpose |
|------|---------|
| `hermes_cli/tui/tool_blocks/_header.py` | ML-1: `kind` tail segment using `view.user_kind_override` |
| `hermes_cli/tui/tool_panel/layout_resolver.py` | ML-1: insert `"kind"` into all three drop-order arrays |
| `hermes_cli/tui/tool_panel/_core.py` | ML-2: add `Binding("T", "kind_revert", ...)` |
| `hermes_cli/tui/tool_panel/_actions.py` | ML-2: `action_kind_revert` + hint update; ML-3: `_KIND_CYCLE` + `_next_kind_label` |
| `hermes_cli/tui/tool_group.py` | ML-4: `Binding("enter", ...)` + `action_toggle_collapse`; ML-5: `on_descendant_focus` (conditional) |
| `tests/tui/test_tool_mode_legibility.py` | 18 tests (new file) |

---

## Implementation order

1. **ML-4** — add `enter` binding + `action_toggle_collapse` on ToolGroup. Smallest, highest user-perceived value.
2. **ML-2** — add `T → kind_revert` to `_core.py` + implement `action_kind_revert` in `_actions.py`. Independent.
3. **ML-3** — `_KIND_CYCLE` constant + `_next_kind_label` helper + hint update. Depends on ML-2 (hint branch is shared with revert hint).
4. **ML-1** — kind override caption on header. Depends on ML-3 (behavior table values must match the cycle).
5. **ML-5** — tab order verification. Test-first; production change conditional on findings.

---

## Test Plan

| Step | File | Tests | Focus |
|------|------|-------|-------|
| ML-4 | `test_tool_mode_legibility.py::TestGroupEnterToggle` | 4 | Binding presence, action state, round-trip, click parity |
| ML-2 | `test_tool_mode_legibility.py::TestKindRevertBinding` | 4 | ToolPanel binding presence, action clears override, no-op flash, revert hint |
| ML-3 | `test_tool_mode_legibility.py::TestNextKindHint` | 3 | `_next_kind_label` boundary values, hint text |
| ML-1 | `test_tool_mode_legibility.py::TestKindOverrideCaption` | 4 | Segment absent/present, drop-order position |
| ML-5 | `test_tool_mode_legibility.py::TestGroupTabOrder` | 3 | Tab skips collapsed body, visits expanded child, shift-tab out |

Total: 18 tests.

---

## Cross-references

- **Hint pipeline spec H-1..H-4** (IMPLEMENTED 2026-04-26) — `_collect_hints` / `_render_hints` pattern this spec modifies.
- **Canonical liveness spec CL-6** (IMPLEMENTED 2026-04-26) — resolves audit M-3 (spinner identity); this spec does not touch spinner code.
- **Recovery contract spec (future)** — if it removes `stderrwarn` / `remediation` from drop-order arrays, coordinate `kind` insertion position (currently it precedes both).
