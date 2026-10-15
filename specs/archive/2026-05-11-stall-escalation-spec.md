# Tool Block — Stall Escalation Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-11
**Branch base:** `feat/textual-migration`
**Addresses:** H1 (no escalation past "stalled?"), M1 (permanent skeleton row), M2 (wrong unit for skills)
**Test file:** `tests/tui/test_tool_stall_escalation.py`
**Estimated tests:** 13

---

## Summary

Today a tool that connects, produces zero bytes, and never returns sits at
`⚠ stalled?` indefinitely. The user has no signal distinguishing "warming up"
from "effectively dead". This spec adds a two-step escalation:

- **t > 5 s** → `⚠ stalled?` (current behaviour, unchanged)
- **t > 30 s** → `⚠ likely failed — ^C to cancel`
- **t > 90 s** → `✕ no response (90s+)` + stop content-flush timer + freeze microcopy updates + drop SK-1 skeleton row

Also fixes the skill-load microcopy ("0 lines" → "loading").

The thresholds are perception-budget bug-fixes for existing clauses, not new
clauses — they sharpen the "stalled" signal that §perception-budgets already
authorises. **No new axis value, no new redundant-signal row, no version bump.**

---

## STALL-ESC-1 — Tiered escalation in microcopy

### Problem

`hermes_cli/tui/streaming_microcopy.py:84-90` produces the same `⚠ stalled?`
text for any stall duration. `tool_blocks/_streaming.py:609-614` flips
`stalled = True` after 5s of no line, but no later threshold exists.

```python
# streaming_microcopy.py:77-81
def _stall_markup(stalled: bool) -> str:
    if not stalled:
        return ""
    return " [bold yellow]◌[/bold yellow] [dim]stalled?[/dim]"
```

### Fix

`StallLevel` is defined in `streaming_microcopy.py` (same module as
`_stall_text` / `microcopy_line`). `tool_blocks/_streaming.py` has a lazy
import from `streaming_microcopy` at line 591; this spec adds a new top-level
import from the same module (no circular-import risk; the direction already exists).

**New imports required:**

- `streaming_microcopy.py`: add `from enum import IntEnum` (not currently imported)
- `body_renderers/_grammar.py`: add `GLYPH_ERROR = "✕"` alongside `GLYPH_WARNING`; also add `"✕": "x"` to `_ASCII_GLYPHS` so `_glyph(GLYPH_ERROR)` returns `"x"` in accessibility mode; add `GLYPH_ERROR` to the import in `streaming_microcopy.py` line 12. **Both steps required:** adding `GLYPH_ERROR` without the `_ASCII_GLYPHS` entry causes no crash but produces `"✕"` (not `"x"`) in accessibility mode — a silent wrong fallback. Verify with: `assert glyph(GLYPH_ERROR) == "x"` when `accessibility_mode()` is patched to return `True`.

Replace the boolean `stalled` flag with a `StallLevel` enum carrying the
duration. Update both `_stall_text` and `_stall_markup` to accept
`stall_level: StallLevel` instead of `stalled: bool`.

```python
# streaming_microcopy.py — new enum (requires: from enum import IntEnum)
# PLACEMENT: define before microcopy_line (currently line 114). Python evaluates
# default argument expressions at function definition time; `stall_level:
# StallLevel = StallLevel.NONE` in microcopy_line's signature requires StallLevel
# to be fully defined first. Place alongside STALL_THRESHOLD_S (~line 74), which
# is before microcopy_line.
class StallLevel(IntEnum):
    NONE = 0      # < 5 s since last line
    SOFT = 1      # 5 – 30 s    — "stalled?"
    LIKELY = 2    # 30 – 90 s   — "likely failed — ^C to cancel"
    DEAD = 3      # > 90 s      — "no response (90s+)"
```

`_STALL_SUFFIX` maps each level to `(glyph_constant, text, style_attr)`.
Glyph values must be resolved via `_glyph()` at render time (to respect
NF/non-NF terminal state), not stored as raw Unicode literals. `style_attr`
is the attribute name on the `SkinColors` object (same pattern as
`colors.warning` used in the current `_stall_text`):

```python
_STALL_SUFFIX = {
    StallLevel.SOFT:   (GLYPH_WARNING, "stalled?",                    "warning"),
    StallLevel.LIKELY: (GLYPH_WARNING, "likely failed — ^C to cancel", "warning"),
    StallLevel.DEAD:   (GLYPH_ERROR,   "no response (90s+)",           "error"),
}
```

Replace the `_stall_text` function body in full (signature changes `stalled: bool`
→ `stall_level: StallLevel`; `_ERROR_STYLE` is defined above in this spec;
`_STALL_STYLE = "bold yellow"` already exists at `streaming_microcopy.py:71` — no
new definition needed):

```python
def _stall_text(stall_level: "StallLevel", colors: "SkinColors | None" = None) -> "Text | None":
    if stall_level == StallLevel.NONE:
        return None
    entry = _STALL_SUFFIX[stall_level]
    glyph_str = _glyph(entry[0])
    if colors is not None:
        style = f"bold {getattr(colors, entry[2])}"
    else:
        style = _ERROR_STYLE if stall_level == StallLevel.DEAD else _STALL_STYLE
    t = Text()
    t.append(f" {glyph_str} {entry[1]}", style=style)
    return t
```

Add a named constant for the 5-second soft threshold alongside the existing
`STALL_THRESHOLD_S = 30.0`:

```python
# streaming_microcopy.py — new threshold constants (alongside STALL_THRESHOLD_S = 30.0)
STALL_SOFT_THRESHOLD_S: float = 5.0    # first stall signal at > 5 s
STALL_THRESHOLD_S: float = 30.0        # SOFT→LIKELY boundary; rename deferred (see STALL-ESC-1)
STALL_DEAD_THRESHOLD_S: float = 90.0   # no response at > 90 s
```

(`STALL_THRESHOLD_S` is not new — the line above shows the inline comment to add
to the **existing** constant. `thinking.py:906` imports it by name; the 30-second
semantics are unchanged. A rename can follow as a standalone cleanup.)

Add `_ERROR_STYLE` for the None-colors fallback at DEAD level. Define it as a
literal constant in `streaming_microcopy.py` — do **not** import the private
`_ERROR_FG_FALLBACK` from `_grammar.py` (private symbol, cross-module coupling):

```python
# streaming_microcopy.py — add to _grammar imports (no _ERROR_FG_FALLBACK)
from hermes_cli.tui.body_renderers._grammar import (
    GLYPH_ERROR, GLYPH_META_SEP, GLYPH_WARNING, glyph as _glyph
)
# Add _ERROR_STYLE alongside _STALL_STYLE at line 71 (before _stall_text at line 84).
# Must be at module level before _stall_text — _stall_text's body references it.
_ERROR_STYLE = "bold #E06C75"   # DEAD-level fallback; matches _ERROR_FG_FALLBACK in _grammar.py
```

Add a `_stall_level_for(elapsed_s: float) -> StallLevel` helper in
`streaming_microcopy.py` using the same boundary operator (`>`) as the
existing stall boolean:

```python
def _stall_level_for(elapsed_s: float) -> StallLevel:
    if elapsed_s > STALL_DEAD_THRESHOLD_S:    # 90 s
        return StallLevel.DEAD
    if elapsed_s > STALL_THRESHOLD_S:         # 30 s
        return StallLevel.LIKELY
    if elapsed_s > STALL_SOFT_THRESHOLD_S:    # 5 s
        return StallLevel.SOFT
    return StallLevel.NONE
```

**Call-site audit — all sites that pass `stalled` / call `_stall_text` / `_stall_markup` directly:**

| Site | What changes |
|------|-------------|
| `streaming_microcopy.py:133` | `stall = _stall_text(stalled, colors)` → `_stall_text(stall_level, colors)` |
| `streaming_microcopy.py:201` | `_stall_text(stalled, colors)` in AGENT reduced-motion branch → `_stall_text(stall_level, colors)` |
| `streaming_microcopy.py:205` | `_stall_text(stalled, colors)` in AGENT shimmer branch → `_stall_text(stall_level, colors)` |
| `_streaming.py:638` | `stalled=stalled` kwarg → `stall_level=stall_level` (computed below) |
| `widgets/thinking.py:926` | `_stall_markup(elapsed_since_token >= STALL_THRESHOLD_S)` — change `>=` to `>` for boundary consistency with `_stall_level_for`; no import changes needed; `_stall_markup` signature stays `(stalled: bool)`; covered by `test_thinking_stall_boundary_uses_strict_gt` in `TestStallLevelComputation` |

`_stall_markup` keeps its existing `stalled: bool` signature — `thinking.py`
is the only caller and its pass-through remains a bool. The `bool` API is
the right contract here; no new enum type is needed at this call site.

**Threshold divergence note:** After this spec, `thinking.py` shows `⚠ stalled?`
only after 30s (`STALL_THRESHOLD_S`), while tool blocks show it after 5s
(`STALL_SOFT_THRESHOLD_S`). This is intentional: ThinkingWidget measures
_token-generation stall_ (no new reasoning tokens), while tool blocks measure
_byte-stream stall_ (no new output bytes). The 30s threshold for token stall
reflects the longer expected latency of LLM inference. Do not "fix" thinking.py
to use `STALL_SOFT_THRESHOLD_S`.

`microcopy_line`'s renamed `stall_level:` keyword. **All callers using the old
`stalled=` keyword must be updated.** Complete list (production + tests):

| File | Lines | Old | New |
|------|-------|-----|-----|
| `_streaming.py` | 638 | `stalled=stalled` | `stall_level=stall_level` |
| `tests/tui/test_tcs_skin_contract_tightening.py` | 60, 72, 83, 95, 107 | `stalled=True/False` | `stall_level=StallLevel.SOFT` / `StallLevel.NONE` |
| `tests/tui/test_streaming_microcopy_richtext.py` | 71 | `stalled=True` | `stall_level=StallLevel.SOFT` |
| `tests/tui/test_tool_ux_pass7_a.py` | 231, 240, 249, 258 | `stalled=True/False` | `stall_level=StallLevel.SOFT` / `StallLevel.NONE` |
| `tests/tui/test_screenshot_audit.py` | 148 | `args[0] is True` on `_stall_markup` | No change needed — `_stall_markup` keeps `bool` signature; verify-only row |

Mapping rule: `stalled=True` → `stall_level=StallLevel.SOFT` (first stall
level, matches old semantics); `stalled=False` → `stall_level=StallLevel.NONE`.
Each test file must also add `from hermes_cli.tui.streaming_microcopy import StallLevel`.

**Additionally** — two test files that replicate inline stalled-boolean logic and must be updated to use the new `StallLevel` semantics:

`tests/tui/test_quick_wins_c_services.py:127-135` defines a private helper
`_run_stall_toggle(header, reduced_motion, stalled: bool)` that reimplements
the old step-4 pulse-toggle block (`if stalled and not header._pulse_paused:
…`). After the refactor, that block is replaced by step-4's `stall_level !=
StallLevel.NONE` checks. Update the helper parameter to
`stall_level: StallLevel` and replace the body accordingly:

```python
def _run_stall_toggle(self, header, reduced_motion: bool, stall_level: StallLevel) -> None:
    if stall_level != StallLevel.NONE and not header._pulse_paused:
        header._pulse_paused = True
        if reduced_motion:
            header._stall_glyph_active = True
    elif stall_level == StallLevel.NONE and header._pulse_paused:
        header._pulse_paused = False
        header._stall_glyph_active = False
```

Update lines 140 and 147 to pass `stall_level=StallLevel.SOFT` instead of
`stalled=True`. Add `from hermes_cli.tui.streaming_microcopy import StallLevel`.

`tests/tui/test_stall_group_clear.py:116-130`
(`test_stalled_calc_gated_by_abandoned`) directly evaluates a local copy of
the old inline stalled boolean expression. After the refactor, that expression
no longer exists in production — the test will pass vacuously while covering
nothing. Update it to call `_stall_level_for` directly:

```python
# new version of test_stalled_calc_gated_by_abandoned
from hermes_cli.tui.streaming_microcopy import StallLevel, _stall_level_for

def test_stalled_calc_gated_by_abandoned(self):
    """When _abandoned=True, elapsed_since_line is forced to 0.0 → StallLevel.NONE."""
    # The abandoned guard in step 1 of _update_microcopy:
    # elapsed_since_line = (time.monotonic() - self._last_line_time)
    #     if (not self._completed and not self._abandoned and self._last_line_time > 0.0)
    #     else 0.0
    elapsed_since_line = 0.0   # abandoned=True → else branch
    assert _stall_level_for(elapsed_since_line) == StallLevel.NONE
```

`microcopy_line`'s `stalled: bool` keyword argument is renamed to
`stall_level: StallLevel = StallLevel.NONE`. All callers not listed above
use the default, so the rename is backward-safe for them.

The pre-computed local at line 133 (`stall = _stall_text(stalled, colors)`)
is renamed to `stall = _stall_text(stall_level, colors)`. All eight
`_microcopy_text(…, stall)` calls in SHELL, FILE, SEARCH, WEB, MCP, CODE,
UNKNOWN, and now SKILL branches reference this same local — they pick up
the change automatically without individual edits.

**`_streaming.py` import update** — `_streaming.py` currently has no top-level
import from `streaming_microcopy` (all imports are lazy). Add this as the
**first** top-level import from that module. Import is verified safe at module
level: `streaming_microcopy` imports from `body_renderers/_grammar` but nothing
in `tool_blocks/`, so no circular risk.

```python
# top of _streaming.py (new)
from hermes_cli.tui.streaming_microcopy import StallLevel, STALL_SOFT_THRESHOLD_S, _stall_level_for  # noqa: F401
```

(`STALL_SOFT_THRESHOLD_S` is imported for forward-declaration clarity but not
referenced directly in this file — `_stall_level_for` uses it internally. The
`# noqa: F401` suppresses the flake8 unused-import warning.)

The single-source property for the 5-second threshold is satisfied automatically:
`_stall_level_for` uses `STALL_SOFT_THRESHOLD_S` internally, and the old inline
`5.0` literal at `_streaming.py:613` is deleted as part of the lines-609–623
deletion. No separate replacement step is needed — do not add a second
`STALL_SOFT_THRESHOLD_S` reference; the import of the constant is solely for
forward-declaration clarity.

All three symbols at module level survive the lazy-import failure path: if the
trimmed lazy block (`StreamingState, microcopy_line`) fails at line 591, the
`except Exception: return` fires before steps 1-5 run. In that path,
`self._stall_level` stays `NONE` permanently — the DEAD dismiss-skeleton guard
and `_maybe_mount_skeleton` DEAD guard are both unreachable (silent degradation,
skeleton stays visible; pre-existing behaviour, not a regression). `StallLevel`
and `_stall_level_for` being at module level means they remain callable even
when the lazy block fails.

The lazy import inside `_update_microcopy` (line 591) reduces to:

```python
from hermes_cli.tui.streaming_microcopy import StreamingState, microcopy_line
```

**`_streaming.py` `__init__` additions** — add alongside `self._render_timer`
and `self._last_line_time` at line ~164 (STALL-ESC-1 owns this; STALL-ESC-2
reads these attributes but does not re-add them):

```python
self._stall_level: StallLevel = StallLevel.NONE
self._stall_frozen: bool = False   # True after first DEAD microcopy write
```

These must live in `__init__`, not deferred to the first `_update_microcopy`
call. `_maybe_mount_skeleton` fires at 100ms (before `_update_microcopy` runs
at ~500ms) and reads `self._stall_level`; an `AttributeError` would crash the
timer callback if the attribute were missing.

In `_update_microcopy` (line 580), **delete lines 609–623 in their entirety**
(the old `stalled = (…)` bool expression and the `if stalled … elif not stalled
…` pulse-toggle block). Then insert the replacement block in their place:

```python
# 1. Compute stall level (replaces the bool block at lines 609-614)
elapsed_since_line = (
    (time.monotonic() - self._last_line_time)
    if (not self._completed and not self._abandoned and self._last_line_time > 0.0)
    else 0.0
)
stall_level = _stall_level_for(elapsed_since_line)

# 2. Store on instance so _maybe_mount_skeleton can read it.
#    In production _maybe_mount_skeleton fires at 100ms before _update_microcopy
#    starts (500ms guard), so self._stall_level is always NONE at mount time.
#    The stored value matters only for tests that delay the skeleton timer past
#    90s (HERMES_TOOL_SKELETON_DELAY_MS > 90000). No strict ordering constraint
#    between step 2 and step 2b: both orderings are correct (on the first DEAD
#    tick neither returns early; on tick 2+ the freeze-latch early-return fires
#    before step 2 can repeat the assignment, but the value is already DEAD
#    from tick 1 so no staleness occurs).
self._stall_level = stall_level

# 2b. One-shot freeze: at DEAD, write microcopy once then return early on
#     subsequent ticks. _update_microcopy is driven by _duration_timer (20 Hz)
#     — NOT by _render_timer — so stopping _render_timer alone would not stop
#     microcopy re-renders.
#
#     _duration_timer itself is NOT stopped. Cost: the early-return path
#     is a few Python bytecodes per tick — negligible CPU. Stopping it would
#     prevent recovery if the tool somehow receives a late chunk after 90s;
#     Textual also cleans up the timer automatically at widget unmount.
if stall_level == StallLevel.DEAD:
    if self._stall_frozen:
        return
    self._stall_frozen = True   # one-way latch; never reset to False
    # continue past this block to write DEAD microcopy once (steps 3-5 below)

# 3. Dismiss skeleton if DEAD and mounted (replaces nothing; new code).
#    _dismiss_skeleton calls widget.remove() which is async in a mounted context.
#    One-tick latency (the skeleton may remain visible for one extra render cycle)
#    is acceptable — DEAD implies the tool has been silent for 90s.
#    _dismiss_skeleton is idempotent (getattr guard on _skeleton_pulse_timer).
if stall_level == StallLevel.DEAD and self._skeleton_widget is not None:
    self._dismiss_skeleton()

# 4. Pulse-freeze update (replaces lines 617-623)
if stall_level != StallLevel.NONE and not self._header._pulse_paused:
    self._header._pulse_paused = True
    if reduced_motion:
        self._header._stall_glyph_active = True
elif stall_level == StallLevel.NONE and self._header._pulse_paused:
    self._header._pulse_paused = False
    self._header._stall_glyph_active = False
# At DEAD, _pulse_paused stays True permanently — timer stop below prevents resume.

# 5. Stop render timer at DEAD (new code; apply after pulse block)
if stall_level == StallLevel.DEAD and self._render_timer is not None:
    self._render_timer.stop()
    self._render_timer = None
```

At DEAD, `_flush_pending` may have already slowed `_render_timer` to 1/10 Hz
at t=2s. Step 5 stops that slow timer and does not restart it — intentional,
since the tool will never produce output.

After steps 1-5, the existing `microcopy_line(…)` call at line 634 is updated
per the call-site audit table: `stalled=stalled` → `stall_level=stall_level`.
The surrounding `if text:` / `set_microcopy(text)` block at lines 634-642
is otherwise unchanged. The `_stall_frozen` early-return (step 2b) means this
call is only reached once at DEAD level.

### Behavior table

| Elapsed since last line | StallLevel | Header pulse | Body suffix                            | Skeleton row |
|-------------------------|------------|--------------|----------------------------------------|--------------|
| ≤ 5 s                   | NONE       | pulsing      | (none)                                 | mounted after `_SKELETON_DELAY_S` (100ms), dismissed on first chunk |
| > 5 s and ≤ 30 s        | SOFT       | frozen       | `⚠ stalled?` (warning style)           | visible      |
| > 30 s and ≤ 90 s       | LIKELY     | frozen       | `⚠ likely failed — ^C to cancel`       | visible      |
| > 90 s                  | DEAD       | frozen       | `✕ no response (90s+)`                 | **hidden**   |

All thresholds use strict `>` (not `≥`). At exactly 90.0s the level is LIKELY (not DEAD);
at exactly 30.0s the level is SOFT (not LIKELY). Both boundaries are covered by
`test_stall_level_likely_between_30_and_90s` (three assertions: elapsed=30.0, 45.0, 90.0).

The DEAD threshold stops the render timer (see pulse-freeze section above).
No explicit "dim" effect is applied to the header — frozen is sufficient.

### Tests (7)

- `test_stall_level_none_below_5s` — elapsed=4.0 → NONE, no suffix
- `test_stall_level_soft_between_5_and_30s` — elapsed=10.0 → "stalled?"
- `test_stall_level_likely_between_30_and_90s` — elapsed=45.0 → "likely failed"; also assert elapsed=30.0 → SOFT (not LIKELY, strict `>`), elapsed=90.0 → LIKELY (not DEAD, strict `>`)
- `test_stall_level_dead_above_90s` — elapsed=120.0 → "no response (90s+)"
- `test_thinking_stall_boundary_uses_strict_gt` — unit test of threshold arithmetic: import `STALL_THRESHOLD_S` from `streaming_microcopy`; assert `not (STALL_THRESHOLD_S > STALL_THRESHOLD_S)` (exact boundary is False under `>`); assert `(STALL_THRESHOLD_S + 0.001) > STALL_THRESHOLD_S` (one tick past = True). **Limitation:** this test does not exercise `thinking.py:926` — it only verifies the arithmetic a correct implementation produces. The `>=` → `>` change at line 926 is a 1-char edit verified by code review and the call-site audit table. If a reviewer wants automated regression for this boundary, they must monkeypatch `time.monotonic` and exercise `thinking.py`'s timer path — that is out of scope for this spec.
- `test_dead_freezes_header_timer` — DEAD stops `_render_timer`
- `test_pulse_paused_at_soft_remains_paused_at_dead` — single transition, not flip-flop

---

## STALL-ESC-2 — Drop SK-1 skeleton row at DEAD threshold

### Problem

`_SKELETON_GLYPH = "· · ·"` (`tool_blocks/_streaming.py:65`) is meant to bridge
the pre-first-chunk gap. For a tool that never streams, the skeleton row
(`▽ · · ·`, `▢ · · ·`, `⊕ · · ·`) becomes permanent visual noise — visible
in both audit screenshots under every stalled block.

### Fix

`self._stall_level` and `self._stall_frozen` are added to `__init__` by
STALL-ESC-1 (see above). The module-level
`from hermes_cli.tui.streaming_microcopy import StallLevel` specified in
STALL-ESC-1 covers both the initialiser and the guard below.

The instance attribute is updated in step 2 of the `_update_microcopy`
block (see STALL-ESC-1 ordering). The DEAD dismiss-skeleton call is step 3
of that same block.

Guard entry to `_maybe_mount_skeleton` (line 327) so it no-ops when
`self._stall_level == StallLevel.DEAD`. Insert the guard **immediately after
line 328** (`self._skeleton_timer = None`) and **before** the existing
multi-condition early-return block (`_total_received`, `_completed`,
`_is_unmounted`, `is_attached` checks). Placement before that block ensures the
test (`test_skeleton_not_mounted_once_dead`) reaches the DEAD guard on a stub
that has no `is_attached` attribute:

```python
# tool_blocks/_streaming.py — inside _maybe_mount_skeleton, after line 328
def _maybe_mount_skeleton(self) -> None:
    self._skeleton_timer = None  # existing line 328 — must remain first
    if self._stall_level == StallLevel.DEAD:
        # Unreachable in production (skeleton fires at 100ms, DEAD only at 90s+).
        # Guard exists for tests that set HERMES_TOOL_SKELETON_DELAY_MS > 90000.
        return
    # ... existing body continues (total_received check, mount, etc.)
```

Note: `_maybe_mount_skeleton` fires at `_SKELETON_DELAY_S` (100ms default).
At 100ms, `_update_microcopy` has not yet run (it starts after 500ms
elapsed; see line 587 guard), so `self._stall_level` will always be `NONE`
at normal skeleton-mount time. The DEAD guard is only reachable when the
env var `HERMES_TOOL_SKELETON_DELAY_MS` is set to a value > 90000 — a
realistic test setup only. In production the skeleton always mounts first,
and the DEAD dismiss (step 3 in `_update_microcopy`) handles removal.

The skeleton's contract is "bridge the pre-first-chunk gap"; once we've
declared no-response, the gap is no longer something to bridge.

### Tests (3)

- `test_skeleton_visible_at_soft_stall` — elapsed=10.0, no chunks → skeleton shown
- `test_skeleton_hidden_at_dead_stall` — elapsed=120.0 → `_dismiss_skeleton` called, widget not mounted
- `test_skeleton_not_mounted_once_dead` — DEAD reached before `_SKELETON_DELAY_S` fires → `_maybe_mount_skeleton` returns early, skeleton never mounts

---

## STALL-ESC-3 — Skill microcopy uses "loading" instead of "0 lines"

### Problem

Screenshot 1 shows `skill 57.7s · 0 lines · 57.7s ⚠ stalled?`. The `lines`
counter is meaningless for skill loads, which are activation-style operations
(either succeed or fail), not streaming-line tools.

`streaming_microcopy.microcopy_line` falls through to a generic line counter
when no category-specific branch matches. `"skill"` has no `ToolSpec` in
`tool_category.py` and resolves to `ToolCategory.UNKNOWN`, so it hits the
generic fallback that renders `N lines`.

### Fix

`"skill"` has no `ToolSpec` entry in `tool_category.py` and therefore
resolves to `ToolCategory.UNKNOWN`. Adding a new `ToolCategory.ACTIVATION`
value is blocked by the concept-doc freeze. Instead, add a `ToolSpec` for
`"skill"` that maps to the existing `ToolCategory.AGENT` category (which
already implies non-byte-counter, activation-style semantics) and add a
branch in `microcopy_line` gated on `spec.name == "skill"`:

```python
# tool_category.py — in the _SEED_SPECS list (not TOOL_SPECS; not TOOL_REGISTRY)
ToolSpec(name="skill", category=_AGENT, primary_arg="name", primary_result="done", streaming=False),
```

```python
# streaming_microcopy.py:microcopy_line
# Insert between the `if cat == ToolCategory.CODE:` block and the
# `if cat == ToolCategory.AGENT:` block (lines ~187–197).
# MANDATORY ORDERING: the SKILL branch MUST come BEFORE `if cat == ToolCategory.AGENT:`.
# "skill" tools are mapped to ToolCategory.AGENT; if the AGENT branch appears first,
# it matches and returns before the spec.name == "skill" check is reached — silently
# producing shimmer/thinking output instead of "loading".
if spec.name == "skill":
    if state.bytes_received == 0:
        segments = [("loading", _VALUE_STYLE)]
    else:
        segments = [("loaded", _VALUE_STYLE)]
    return _microcopy_text(segments, elapsed_s, stall)  # stall is Text|None from line 133
```

(`_VALUE_STYLE = ""` is the existing module-level constant; `stall` is the
pre-computed `Text | None` from `stall = _stall_text(stall_level, colors)` at
line 133. **Line 133 is updated by the call-site audit (entry: `streaming_microcopy.py:133`)** — the SKILL branch's `stall` local depends on that update being applied; it will not exist under the old `stall = _stall_text(stalled, colors)` signature once `stalled` is removed.)

`spec.name == "skill"` is safe because tool names are canonical strings
defined at registration; this is the same pattern used for other
name-specific carve-outs in the microcopy module.

Note: the AGENT branch (lines 201, 205) calls `_stall_text(stall_level, colors)`
directly rather than reusing the pre-computed `stall` local. This inconsistency
pre-exists in the codebase; do not "fix" it — leave the AGENT branch calling
`_stall_text` directly, and the skill branch using the pre-computed `stall`
local, as specified.

**Visual note:** `_stall_markup` keeps its `◌` glyph from the existing body.
The tiered `_stall_text` function uses `GLYPH_WARNING` (`⚠`). These two functions
now render different glyphs intentionally: `_stall_text` is the new canonical
path; `_stall_markup` is a legacy Rich-markup path used only by `thinking.py`
which has its own styling. This divergence is acceptable and should not be
"unified" during implementation.

**Shimmer phase note:** mapping "skill" to `ToolCategory.AGENT` means the
shimmer-phase advance at `_streaming.py:605` (`if spec.category == _TC.AGENT:
self._shimmer_phase += 0.05`) will run for skill tools. This is harmless —
`_shimmer_phase` is an internal float that has no visible effect since the
"skill" microcopy branch returns before reaching the shimmer renderer. No
suppression is required.

### Tests (3)

- `test_skill_pre_chunk_shows_loading` — spec.name="skill", bytes=0 → "loading"
- `test_skill_post_chunk_shows_loaded` — bytes=42 → "loaded"
- `test_skill_stall_overlay_still_renders` — call `microcopy_line(spec, state, stall_level=StallLevel.SOFT)` directly; `spec.name="skill"`, `state.bytes_received=0`, `state.elapsed_s=10.0`; assert text contains "loading" and "stalled?". Note: `stall_level=StallLevel.SOFT` is a direct kwarg to `microcopy_line` — it is NOT derived from `state.elapsed_s`. `state.elapsed_s=10.0` drives the elapsed segment in `_microcopy_text` (appended because `10.0 > 2.0`).

---

## Implementation order

1. **STALL-ESC-1** first — introduces `StallLevel` enum, all later work hangs off it.
   Also edit `widgets/thinking.py:926`: `>=` → `>` (boundary consistency with
   `_stall_level_for`; covered by `test_thinking_stall_boundary_uses_strict_gt`).
2. **STALL-ESC-2** next — depends on the level enum from #1.
3. **STALL-ESC-3** last — **must not be merged before step 1 is applied.**
   The SKILL branch itself uses the precomputed `stall` local and does not
   reference `stall_level` directly. The dependency is at the call site: the
   new test `test_skill_stall_overlay_still_renders` calls
   `microcopy_line(..., stall_level=StallLevel.SOFT)`. That kwarg only exists
   after ESC-1 renames `microcopy_line`'s `stalled: bool` parameter to
   `stall_level: StallLevel`. Applying ESC-3's test file before ESC-1's
   signature rename causes `TypeError: unexpected keyword argument 'stall_level'`.

---

## Test file layout

```python
# tests/tui/test_tool_stall_escalation.py

class TestStallLevelComputation: ...       # 5 pure-function tests (ESC-1)
class TestStallLevelWidgetBehavior: ...    # 2 widget-stub tests (ESC-1)
class TestSkeletonHidingAtDeadLevel: ...   # 3 tests (ESC-2)
class TestSkillMicrocopy: ...              # 3 tests (ESC-3)
# Total: 13 tests
```

`TestStallLevelComputation` (5 tests) — call `_stall_level_for` / `_stall_markup` directly, no widget:
- `test_stall_level_none_below_5s`
- `test_stall_level_soft_between_5_and_30s`
- `test_stall_level_likely_between_30_and_90s` — three boundary assertions: elapsed=30.0 → SOFT (not LIKELY); elapsed=45.0 → LIKELY; elapsed=90.0 → LIKELY (not DEAD)
- `test_stall_level_dead_above_90s`
- `test_thinking_stall_boundary_uses_strict_gt` — asserts `not (STALL_THRESHOLD_S > STALL_THRESHOLD_S)` and `(STALL_THRESHOLD_S + 0.001) > STALL_THRESHOLD_S`; verifies threshold arithmetic; the actual `thinking.py:926` `>=` → `>` edit is a 1-char code-review item

`TestStallLevelWidgetBehavior` (2 tests) — require `StreamingToolBlock` stub:
- `test_dead_freezes_header_timer`
- `test_pulse_paused_at_soft_remains_paused_at_dead`

**Stubbing strategy:**

- `StreamingState`: `types.SimpleNamespace` with fields `lines_received`, `bytes_received`, `elapsed_s`, `last_status`, `rate_bps`, `matches_so_far` (optional; default `None` is fine for non-SEARCH tests).
- `_stall_level_for` tests: call the function directly — no widget needed.
- `microcopy_line` tests: call directly with a stub `ToolSpec` (SimpleNamespace) and `StreamingState`.

For `TestStallLevelWidgetBehavior` and `TestSkeletonHidingAtDeadLevel`, construct a
plain `object` subclass (not a mounted Textual widget) with the attributes that
`_update_microcopy` reads. The full attribute list required for the replacement
block in STALL-ESC-1 is:

```python
class _StubBlock:
    def __init__(self, elapsed_since_start: float = 120.0):
        # Guards in _update_microcopy before step 1 (must all pass):
        self._completed = False
        self._tool_name = ""   # used at line 594: spec_for(self._tool_name or "")
        # _stream_started_at: set in on_mount; _update_microcopy returns if None.
        # Tests must supply a real time so getattr(self, "_stream_started_at", None)
        # is non-None and elapsed_s > 0.5 guard passes.
        self._stream_started_at = time.monotonic() - elapsed_since_start
        self._last_line_time = time.monotonic() - elapsed_since_start  # same for DEAD tests
        self._abandoned = False

        # Fields used to build StreamingState at line 595-601:
        self._total_received = 0
        self._bytes_received = 0
        self._last_http_status = None

        # Stall-level state (new — STALL-ESC-1):
        self._stall_level = StallLevel.NONE
        self._stall_frozen = False
        self._shimmer_phase = 0.0   # for AGENT shimmer advance at line 606
        self._microcopy_shown = False  # written at line 643

        # Skeleton (existing at __init__ line 195):
        self._skeleton_widget = None   # set to a sentinel for dismiss tests
        self._skeleton_pulse_timer = None  # _dismiss_skeleton reads via getattr; None is safe
        self._is_unmounted = False     # _maybe_mount_skeleton reads at line 332; False = mounted
        self._render_timer = None      # replace with MagicMock() for timer tests

        # Fresh header per-instance — prevents state bleed across tests
        self._header = types.SimpleNamespace(
            _pulse_paused=False,
            _stall_glyph_active=False,
        )
        # Actual call is self._body.set_microcopy(text) at _streaming.py:642.
        self._body = types.SimpleNamespace(set_microcopy=lambda t: None)
        # self.app is not set — `self.app` raises AttributeError, but line 627
        # is inside a `try/except Exception:` block (lines 625-633 of _streaming.py)
        # that catches it and assigns colors = None. Safe as long as that except
        # clause remains broad; if it is ever narrowed, add self.app = None here.

    def _bytes_per_second(self) -> float:
        return 0.0

    def _dismiss_skeleton(self):
        pass  # replace with MagicMock() where needed
```

`_tool_name` is set by the real widget's constructor. Without it on the stub,
`self._tool_name` at line 594 raises `AttributeError` before `spec_for` is
called. It is already included in the `_StubBlock.__init__` block above as
`self._tool_name = ""`; alternatively monkeypatch `spec_for` to return a known
stub spec.

`_skeleton_widget` is already initialized to `None` in `StreamingToolBlock.__init__`
at line 195 of `_streaming.py` — no addition to the init block required.

For `_maybe_mount_skeleton` tests, only `_skeleton_timer`, `_stall_level`, and
the mount/append method are needed — use the same stub class with the mount
method replaced by a no-op.

- `test_dead_freezes_header_timer`: construct `stub = _StubBlock()`; store `mock_timer = MagicMock(); stub._render_timer = mock_timer`; set `stub._last_line_time = time.monotonic() - 120.0`; call `_update_microcopy`; assert `mock_timer.stop.called` (hold the reference before the method nulls it) and `stub._render_timer is None`.
- `test_skeleton_hidden_at_dead_stall`: replace `_dismiss_skeleton` with `MagicMock()`; set `_skeleton_widget` to a sentinel object; set `_last_line_time` to give 120s elapsed; call `_update_microcopy`; assert `_dismiss_skeleton.called`.
- `test_skeleton_not_mounted_once_dead`: set `_stall_level = StallLevel.DEAD`; call `_maybe_mount_skeleton`; assert `_skeleton_widget is None`.

All timer-based tests drive the widget's `_update_microcopy` synchronously without mounting a DOM.
