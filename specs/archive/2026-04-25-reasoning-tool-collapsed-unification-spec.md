# Reasoning ↔ Tool — Collapsed-State Visual Unification Spec

**Status:** DRAFT
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** Audit issue #5 (tool-call-system UX audit, 2026-04-25)
**Test file:** `tests/tui/test_collapsed_state_unification.py`
**Estimated tests:** 18

---

## Summary

Reasoning blocks and tool blocks play the same role in the response transcript — "the model did a thing the user can expand to inspect" — but their collapsed visuals are unrelated. Reasoning collapses to a single thin horizontal bar with a chevron on the right (`📖 Reasoning  1L  ▶`, screenshot 05-28-41 line ~107). Tools collapse to a header row with a 4-cell icon column, an indented label, and a right-tail of chips. The user has to learn two visual languages for the same affordance, and the eye can't establish a rhythm scrolling through a transcript that mixes the two.

This spec unifies the **collapsed** state. Both adopt the same row anatomy: `gutter | icon | label | meta tail | chevron`. Reasoning keeps its 1-line bar style; tools adopt the same density when collapsed. Expanded state remains independent (reasoning shows prose; tools show body renderer output) — only the closed visual is unified.

---

## UNIFY-1 — Define a shared `CollapsibleRow` visual contract

### Problem

`widgets/reasoning_panel.py` (`_ReasoningHeader`) and `tool_blocks/_header.py` (`ToolHeader`) each implement their own collapsed-row layout. The two diverge on:

| Dimension | Reasoning | Tool |
|-----------|-----------|------|
| Gutter glyph | none / thin green stripe | colored bar (4 cells) |
| Icon | `📖` flush-left | `📄` indented past gutter |
| Label | `Reasoning  1L` | `read  __init__.py` (after CHROME-2) |
| Meta tail | `▶` chevron only | exit chip + size + duration + chevron |
| Background | dim green band | none |
| Height | 1 line | 1 line (when collapsed) |

### Fix

Introduce a shared mixin / base widget `CollapsibleRow` in `tool_blocks/_shared.py` that defines the row contract:

```python
class CollapsibleRow:
    """Visual contract shared by reasoning + tool collapsed headers.

    Anatomy (left → right):
      [gutter 1c] [icon 2c] [space 1c] [label] [meta-tail right-aligned] [chevron 1c]
    """
    GUTTER_WIDTH: ClassVar[int] = 1
    ICON_WIDTH: ClassVar[int] = 2
    LABEL_GAP: ClassVar[int] = 1

    def compose_row(
        self,
        gutter_color: str,
        icon: str,
        label: Text,
        tail_segments: list[Segment],
        chevron: Literal["▶", "▼", " "],
    ) -> Text: ...
```

Both `_ReasoningHeader` and `ToolHeader` subclass `CollapsibleRow` and call `compose_row` from their render path. They differ only in what `tail_segments` they pass.

### Behavior table

| Widget | Gutter color | Icon | Label | Tail (collapsed) |
|--------|--------------|------|-------|------------------|
| Reasoning | `roles.dim_meta` (or muted accent) | `📖` | `Reasoning  1L` | (empty) |
| Tool (success) | `roles.success` | category icon | `read  __init__.py` | `✓ 11.8kb · 1.3s` |
| Tool (error) | `roles.error` | category icon | `read  missing.py` | `✗ 1 · 0.2s` |
| Tool (running) | pulsing `roles.accent_active` | category icon (pulsing) | `read` | spinner `· 12s` |

### Tests (5)

- `test_collapsible_row_gutter_width_constant`
- `test_collapsible_row_compose_returns_single_line`
- `test_reasoning_header_uses_compose_row`
- `test_tool_header_uses_compose_row`
- `test_compose_row_truncates_label_under_narrow_width`

---

## UNIFY-2 — Reasoning gets a per-state gutter color

### Problem

Reasoning today has no gutter color; the row is rendered with a uniform dim band. There's no way to distinguish "model is thinking now" from "model already finished thinking 2 minutes ago" without expanding. Tools have this distinction via gutter color (running pulse vs. success green).

### Fix

`_ReasoningHeader` adopts the same gutter palette as tools, mapped to its own states:

| Reasoning state | Gutter color | Icon |
|-----------------|--------------|------|
| Streaming (model is thinking right now) | pulsing `roles.accent_active` | `📖` (pulsing) |
| Completed | `roles.dim_meta` | `📖` |
| Errored (rare; thinking aborted) | `roles.error` | `📖` |

The pulse animation reuses the existing `PulseMixin` from tools — single implementation, two consumers.

### Tests (4)

- `test_reasoning_streaming_uses_accent_active_gutter`
- `test_reasoning_completed_uses_dim_gutter`
- `test_reasoning_streaming_pulses` — verify PulseMixin is wired
- `test_reasoning_errored_uses_error_gutter`

---

## UNIFY-3 — Reasoning tail meta surfaces line count + duration

### Problem

Reasoning's collapsed tail today shows only `1L  ▶`. There's no duration. For long thinks (e.g. 20s of reasoning before a tool call), the user can't see the cost without expanding. Tools always show duration in the tail.

### Fix

Reasoning collapsed tail adopts the same segment grammar:

```
📖  Reasoning   142L  ·  4.3s  ▶
```

Segments: `linecount`, `duration`. Drop order matches tools (linecount drops before duration). For very short reasoning (`<3s`, `<10L`), the tail can compact to just `▶`.

The chevron placeholder rules from TAIL-2 (header-tail-separator-polish-spec) apply identically — non-collapsible reasoning (which doesn't really exist; reasoning is always collapsible) reserves the chevron column.

### Behavior table

| Reasoning length | Tail rendered |
|------------------|---------------|
| 1 line, 0.4s | `▶` (no tail meta) |
| 142 lines, 4.3s | `142L  ·  4.3s  ▶` |
| 142 lines, 4.3s, narrow width | `142L  ▶` (duration drops first) |

### Tests (4)

- `test_reasoning_tail_shows_linecount_and_duration`
- `test_reasoning_tail_compacts_for_short_thinks`
- `test_reasoning_tail_drops_duration_under_width_pressure`
- `test_reasoning_tail_uses_same_separator_as_tools`

---

## UNIFY-4 — Auto-collapse animation parity

### Problem

Tools have a `--completing` CSS class triggered on completion that gives a 2-tick visual transition before final collapse (audit error_recoverability spec, B-2). Reasoning collapses instantly when the model stops thinking — no transition. The eye-catching difference is jarring when reasoning + a follow-up tool both finish in the same frame.

### Fix

Reasoning adopts the same `--completing` class for a 250ms transition between "active green band" → "dim collapsed bar." Reuse the `_completing_collapse_timer` machinery from `_block.py`; factor it into a shared helper in `_shared.py`.

Respect the `HERMES_DETERMINISTIC` env flag — when set, transition is inlined as in tools.

### Tests (3)

- `test_reasoning_applies_completing_class_on_finish`
- `test_reasoning_completing_class_removed_after_250ms`
- `test_reasoning_inlines_transition_in_deterministic_mode`

---

## UNIFY-5 — Expanded states stay independent (non-goal documentation)

### Problem

A naïve unification would also unify the *expanded* visual. That would be wrong — reasoning expanded shows prose; tools expanded show body renderer output (code, diff, search list, etc.). They have different content shapes and different interaction patterns.

### Fix

This is a non-goal documentation section, not a code change. Add a docstring block to `CollapsibleRow` explicitly stating that subclasses are free to render arbitrary expanded content; only the **collapsed** row anatomy is contracted.

### Tests (2)

- `test_reasoning_expanded_renders_prose_not_tool_body` — sanity regression
- `test_tool_expanded_renders_body_renderer_not_prose` — sanity regression

---

## Implementation order

1. **UNIFY-1** first — define the contract; no behavior change yet (both widgets continue rendering as today, just routed through `compose_row`).
2. **UNIFY-2** — apply gutter colors to reasoning. Visible change.
3. **UNIFY-3** — add tail meta to reasoning. Visible change.
4. **UNIFY-4** — transition animation parity. Polish.
5. **UNIFY-5** — docstring + sanity tests. Last.

CHROME-1/2 (chrome reduction spec) and TAIL-1/2 (header tail polish spec) should land **before** this spec — UNIFY-3 reuses their separator rules and UNIFY-1 measures gutter widths after CHROME-3 standardizes them.

---

## Test file layout

```python
# tests/tui/test_collapsed_state_unification.py

class TestUnify1RowContract: ...        # 5 tests
class TestUnify2ReasoningGutter: ...    # 4 tests
class TestUnify3ReasoningTail: ...      # 4 tests
class TestUnify4CompletingTransition: ...# 3 tests
class TestUnify5ExpandedIndependence: ... # 2 tests
# Total: 18 tests
```

Tests construct `_ReasoningHeader` and `ToolHeader` directly with synthetic state and assert on the rendered Rich text. The `--completing` transition tests use `HERMES_DETERMINISTIC=1` and `pilot.pause()` to step ticks.
