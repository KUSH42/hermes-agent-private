# Tool Call System — Focus Visibility + Settled State Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-27
**Branch base:** `feat/textual-migration`
**Addresses:** H1, H6 from `feat/textual-migration` UX audit (2026-04-27)
**Test file:** `tests/tui/test_focus_and_settled.py`
**Estimated tests:** 15

---

## Summary

Two perceptual contracts in `docs/concept.md` are unimplemented on the
header surface:

1. **Focus visibility prefix glyph** (concept.md §Focus visibility) — focused
   header gains a `›` prefix glyph before the category chip; border swaps
   to brighter accent **of the same shape** (no glyph change). Today
   `tool_blocks/_header.py` swaps gutter colour but emits no `›` prefix
   and changes the gutter character to `┃` regardless of tier (violates
   "same shape").
2. **Settled state** (concept.md §Settled state) — block enters `settled` 600ms
   after PHASE reaches DONE/ERR/CANCEL with no further events; settled
   blocks suppress all motion-channel signal except focus changes and ERR
   transitions. Today no `_settled` flag exists; skin reload, viewport
   resize, sibling reflow can leak motion onto stable history.

Both are pure header / view-state additions. No resolver work, no
renderer work.

---

## Files Changed

**Modified:**
- `hermes_cli/tui/body_renderers/_grammar.py` — add `FOCUS_PREFIX`; add `TIER_GUTTER_GLYPHS`; remove now-dead `GLYPH_GUTTER_FOCUSED`
- `hermes_cli/tui/tool_blocks/_header.py` — prepend `›` before label under focus; replace hardcoded `┃` with tier-keyed glyph lookup; adjust `FIXED_PREFIX_W` for focus cells
- `hermes_cli/tui/tool_blocks/_streaming.py` — add `_settled`/`_settled_timer` attrs; arm timer in `set_block_state`; stop timer in `on_unmount`; clear settled on non-terminal transitions
- `hermes_cli/tui/services/feedback.py` — add `widget` property to `ChannelAdapter`; implement in `ToolHeaderAdapter`; add settled guard at head of `flash()`

---

## FS-1 — Focus prefix glyph `›` before category chip

### Problem

`_header.py:235–470` (`_render_v4`) — focused state currently affects only
gutter colour (`_header.py:251–253`). Concept §Focus visibility:

> The block's left border swaps from its tier glyph to a brighter accent
> of the same shape, and the header gains a `›` prefix glyph before the
> category chip.

Geometric stability is the load-bearing claim — a TRACE block looks like a
TRACE block whether focused or not, only tint and one prefix glyph
change. Without the prefix, focus must be encoded purely in colour, which
breaks the redundant-signal rule (no glyph channel for focus).

### Fix

**Step 1 — add constant to `_grammar.py`:**

```python
# body_renderers/_grammar.py
FOCUS_PREFIX = "›"   # single-cell glyph; never truncated; skin recolours only
```

**Step 2 — prepend prefix in `_render_v4` before the label is appended to `t`:**

In `_header.py`, immediately before line 465 (`t.append_text(label_text)`):

```python
from hermes_cli.tui.body_renderers._grammar import FOCUS_PREFIX
if focused:
    focus_prefix_text = Text(f"{FOCUS_PREFIX} ", style=Style(color=accent_color, bold=True))
    t.append_text(focus_prefix_text)
```

The prefix is appended to `t` (the accumulator) **before** `label_text`; it is
**not** inserted into `label_text` itself. `label_text` is already fully
constructed at this point (either `self._label_rich` or the result of
`header_label_v4()`).

**Step 3 — adjust width budget for focus cells:**

`FOCUS_PREFIX + " "` is 2 cells. `FIXED_PREFIX_W` is computed at `_header.py:428`:

```python
FIXED_PREFIX_W = gutter_w + icon_cell_w + space_after_icon
```

Add focus cells to this total so `tail_budget` and `available` shrink correctly
under width pressure:

```python
focus_cells = 2 if focused else 0
FIXED_PREFIX_W = gutter_w + icon_cell_w + space_after_icon + focus_cells
```

The focus prefix is **never dropped** under width pressure — it is the third
never-truncated element after category and outcome. Tail segments are trimmed
first via `trim_header_tail`, which already uses `FIXED_PREFIX_W` in its budget
calculation.

### Behavior table

| Focused | Tier    | Header start                        |
|---------|---------|-------------------------------------|
| no      | DEFAULT | `    shell · git diff · DONE`       |
| yes     | DEFAULT | `    › shell · git diff · DONE`     |
| yes     | TRACE   | `    › shell · DONE`                |
| yes     | HERO    | `    › shell · git diff …`          |

(Gutter rendered as 4-space pad per current DEFAULT unfocused code; FS-2
addresses glyph content separately.)

### Tests (5)

- `test_focus_prefix_present_when_focused` — `has_class("focused")` → rendered text contains `"› "` before label text
- `test_no_focus_prefix_when_unfocused` — header without focus class → no `›` glyph in rendered output
- `test_focus_prefix_survives_narrow_width` — focused + `MIN_BLOCK_COLS+1` width → prefix retained, lower-priority tail chip dropped instead
- `test_focus_prefix_at_every_tier` — parametrised over HERO/DEFAULT/COMPACT/TRACE → `"› "` present in rendered Text for all four
- `test_focus_prefix_styled_with_accent` — assert prefix Text span has `bold=True` and colour equals `accent_color`

---

## FS-2 — Gutter glyph stability under focus

### Problem

`_header.py:251–253`:

```python
elif focused:
    color = getattr(self, "_focused_gutter_color", _GUTTER_FALLBACK)
    gutter_text = Text("  ┃ ", style=f"bold {color}")
    gutter_w = 4
```

And the current DEFAULT unfocused case (`_header.py:255–257`):

```python
else:
    gutter_text = Text("    ", style="")
    gutter_w = 4
```

Concept §Focus visibility — focused border is "**same shape**, brighter accent."
A TRACE block focused should be `·` brighter, not `┃`. A DEFAULT block focused
should be `▸ │` brighter, not `┃`. The character swap is a geometric mutation,
not a tint. Additionally, DEFAULT unfocused currently emits 4 spaces rather than
the canonical `▸ │` glyph, breaking the concept's tier-glyph contract for
unfocused blocks too.

Fixing this also makes `GLYPH_GUTTER_FOCUSED = "┃"` in `_grammar.py:24` dead
code — it must be removed.

### Fix

**Step 1 — add tier→glyph map to `_grammar.py`:**

```python
# body_renderers/_grammar.py — add import at top
from hermes_cli.tui.tool_panel.density import DensityTier

TIER_GUTTER_GLYPHS: Mapping[DensityTier, str] = MappingProxyType({
    DensityTier.HERO:    "│",    # boxed surround; outer frame rendered separately
    DensityTier.DEFAULT: "▸ │",
    DensityTier.COMPACT: "▸",
    DensityTier.TRACE:   "·",
})
```

Remove `GLYPH_GUTTER_FOCUSED = "┃"` from `_grammar.py:24` — it becomes dead code
after this change.

**Step 2 — replace gutter branch in `_render_v4` (`_header.py:251–257`):**

```python
elif focused or True:  # replaces both the focused and else branches
    from hermes_cli.tui.body_renderers._grammar import TIER_GUTTER_GLYPHS
    raw_glyph = TIER_GUTTER_GLYPHS.get(_tier, "▸ │")
    if self._tool_icon_error:
        # ERR overrides to heavy gutter regardless of tier (redundant-signal table)
        raw_glyph = "┃"
    glyph_color = self._colors().accent if focused else self._colors().border
    gutter_text = Text(f"  {raw_glyph} " if len(raw_glyph) == 1 else f" {raw_glyph} ",
                       style=f"bold {glyph_color}" if focused else "")
    gutter_w = 4
```

Note: `_tier` is already resolved earlier in `_render_v4` at line ~432; reuse
the existing local. `self._colors()` is available as an instance method — no
refactor needed.

ERR phase detection uses the existing `self._tool_icon_error` bool (set via
`ToolHeader.set_error()`), consistent with all other error branches in
`_render_v4`.

**Visible side-effect:** DEFAULT unfocused gutter changes from `"    "` (4 spaces)
to `" ▸ │ "`. This is intentional — it aligns with the concept's canonical
glyph contract.

### Behavior table

| Tier    | Focused | ERR  | Glyph rendered         |
|---------|---------|------|------------------------|
| DEFAULT | no      | no   | `▸ │` (border tint)    |
| DEFAULT | yes     | no   | `▸ │` (accent tint)    |
| DEFAULT | no      | yes  | `┃` (error tint)        |
| DEFAULT | yes     | yes  | `┃` (error tint, accent)|
| TRACE   | yes     | no   | `·` (accent tint)       |
| HERO    | yes     | no   | `│` (accent tint)       |

### Tests (5)

- `test_gutter_glyph_per_tier` — DEFAULT/COMPACT/TRACE/HERO each emit canonical glyph from `TIER_GUTTER_GLYPHS`
- `test_focus_does_not_change_gutter_glyph` — DEFAULT focused vs unfocused → same character `▸ │`
- `test_err_overrides_to_heavy_gutter` — `_tool_icon_error=True` + DEFAULT → rendered gutter contains `┃`
- `test_err_with_focus_keeps_heavy_gutter` — `_tool_icon_error=True` + focused → still `┃`
- `test_trace_focus_glyph_is_dot` — TRACE + focused → `·` in gutter, not `┃`

---

## FS-3 — Settled state flag with 600ms quiescence

### Problem

`tool_blocks/_streaming.py::StreamingToolBlock` and
`tool_blocks/_block.py::ToolBlock` have no `_settled` field, no 600ms timer,
no motion suppression hook. Concept §Settled state:

> A block enters `settled` 600ms after PHASE reaches DONE with no further
> events on it. Settled blocks suppress all motion-channel signal except
> focus changes and ERR transitions.

Without settled, every skin hot-reload, every viewport resize, every sibling
block flash can re-trigger motion on completed blocks.

Phase transitions arrive only on `StreamingToolBlock` (static `ToolBlock` is
initialized once with all lines and never transitions state). The `_settled` flag
and timer therefore belong on `StreamingToolBlock`, not on `ToolBlock`.

### Fix

**Step 1 — init attrs in `StreamingToolBlock.__init__` (`_streaming.py:~164`):**

After `self._remove_adopted_timer: "Timer | None" = None`:

```python
self._settled: bool = False
self._settled_timer: "Timer | None" = None
```

**Step 2 — arm/clear settled inside `set_block_state` (`_streaming.py:667`):**

`set_block_state` is the single point where PHASE transitions arrive on the
block widget. Extend the existing `elif new_state in (DONE, ERROR, CANCELLED)`
branch:

```python
elif new_state in (ToolCallState.DONE, ToolCallState.ERROR, ToolCallState.CANCELLED):
    self._was_generated = False
    self._arm_settled_timer()      # <-- add this
```

For non-terminal entries (GENERATED, STARTED), clear settled so a retry path
resets it:

```python
if new_state == ToolCallState.GENERATED:
    self._was_generated = True
    self._clear_settled()          # <-- add this
elif new_state == ToolCallState.STARTED:
    ...
    self._clear_settled()          # <-- add this
```

**Step 3 — add settled timer helpers on `StreamingToolBlock`:**

```python
def _arm_settled_timer(self) -> None:
    self._cancel_settled_timer()
    self._settled_timer = self.set_timer(0.6, self._on_settled_timer)

def _cancel_settled_timer(self) -> None:
    if self._settled_timer is not None:
        self._settled_timer.stop()
        self._settled_timer = None

def _on_settled_timer(self) -> None:
    self._settled = True
    self._settled_timer = None

def _clear_settled(self) -> None:
    self._settled = False
    self._cancel_settled_timer()
```

**Step 4 — stop timer in `on_unmount` (`_streaming.py:288`):**

After `if self._remove_adopted_timer is not None: self._remove_adopted_timer.stop()`:

```python
if self._settled_timer is not None:
    self._settled_timer.stop()
    self._settled_timer = None
```

Do **not** register via `ManagedTimerMixin` — `complete()` calls
`_stop_all_managed()` which would cancel the settled timer before it can fire.
The settled timer must survive `complete()`.

**Step 5 — expose `widget` property on `ChannelAdapter` + override in `ToolHeaderAdapter`:**

`ChannelAdapter` has no standard widget accessor — subclasses store the widget
under private names (`._header`, `._footer`). Add a `widget` property to the
base class so the settled guard has a uniform access path:

```python
# services/feedback.py — ChannelAdapter base class (~line 113)
class ChannelAdapter:
    ...
    @property
    def widget(self) -> "Any | None":
        """Return the target widget for this adapter, or None if not applicable."""
        return None
```

Override in `ToolHeaderAdapter` only (block-level channels are the only context
where `_settled` is meaningful — global channels like `HintBarAdapter` keep the
default `None`):

```python
class ToolHeaderAdapter(ChannelAdapter):
    ...
    @property
    def widget(self) -> "Any":
        return self._header
```

**Step 6 — add settled guard in `flash()` (`services/feedback.py`):**

The existing `flash()` signature is not changed. Add the guard immediately
after the channel-not-registered `KeyError` check (~line 265):

```python
# services/feedback.py — inside flash(), after KeyError guard
# Settled suppression: incidental flashes are blocked on completed blocks;
# exempt intents (focus, err-enter) always pass through via tone= kwarg.
_settled_tone_exempt = tone in ("focus", "err-enter")
if not _settled_tone_exempt:
    _record = self._channels[channel]   # already validated above
    _widget = _record.adapter.widget
    if _widget is not None and getattr(_widget, "_settled", False):
        _log.debug("flash suppressed: channel=%r settled block", channel)
        return FlashHandle(displayed=False)
```

Callers that should bypass suppression pass `tone="focus"` or `tone="err-enter"`.
This reuses the existing `tone` parameter rather than adding a new kwarg.

### Behavior table

| Block phase | Time since terminal | `tone=` kwarg      | Flash result         |
|-------------|---------------------|--------------------|----------------------|
| STREAMING   | n/a                 | any                | fires                |
| DONE        | <600ms              | any                | fires                |
| DONE        | ≥600ms (settled)    | (default)          | suppressed           |
| DONE        | ≥600ms (settled)    | `"focus"`          | fires                |
| DONE        | ≥600ms (settled)    | `"err-enter"`      | fires                |
| ERR         | ≥600ms (settled)    | (default)          | suppressed           |
| DONE→ERR (retry) | was settled   | any                | fires; settled cleared |

### Tests (5)

- `test_settled_armed_on_done` — `set_block_state(DONE)` called → `_settled_timer` is not None; `_settled` still False
- `test_settled_flag_set_after_600ms` — `pilot.pause(0.65)` after DONE → `_settled is True`
- `test_incidental_flash_suppressed_when_settled` — settled block, `flash(channel, msg)` (no tone) → returns `FlashHandle(displayed=False)`
- `test_focus_flash_passes_when_settled` — settled block, `flash(channel, msg, tone="focus")` → `FlashHandle(displayed=True)`
- `test_err_enter_flash_passes_when_settled` — settled block + `set_block_state(ERROR)` clears settled → flash fires; `_settled is False`

---

## Implementation order

1. **FS-1** first — pure additive header change; no behaviour at risk
2. **FS-2** — gutter stability; small refactor to `_grammar.py` constants; removes `GLYPH_GUTTER_FOCUSED` dead code
3. **FS-3** last — settled state needs `set_block_state` extension + feedback guard; deepest of the three

FS-1 + FS-2 land in one PR (both header-only); FS-3 is a separate PR
(touches `_streaming.py` + `services/feedback.py`).

---

## Test file layout

```python
# tests/tui/test_focus_and_settled.py

class TestFocusPrefix: ...           # 5 tests (FS-1)
class TestGutterStability: ...       # 5 tests (FS-2)
class TestSettledState: ...          # 5 tests (FS-3)
# Total: 15 tests
```

`TestSettledState` uses `run_test` + `pilot.pause(0.65)` for timer-firing
assertions. FS-1 and FS-2 are pure-render fixture tests (no pilot needed).

---

## Concept.md updates

§Focus visibility — append "implemented in `body_renderers/_grammar.py::FOCUS_PREFIX`,
`body_renderers/_grammar.py::TIER_GUTTER_GLYPHS`, and `_header.py::_render_v4`."

§Settled state — append "implemented in `tool_blocks/_streaming.py::StreamingToolBlock._arm_settled_timer`;
flash suppression in `services/feedback.py::flash` via `tone="focus"` / `tone="err-enter"` exemption."
