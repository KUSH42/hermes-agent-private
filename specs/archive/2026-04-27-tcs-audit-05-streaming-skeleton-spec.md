# Tool Call System — Streaming Skeleton + Hint Clear Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-27
**Branch base:** `feat/textual-migration`
**Addresses:** H5, M1 from `feat/textual-migration` UX audit (2026-04-27)
**Test file:** `tests/tui/test_streaming_skeleton.py`
**Estimated tests:** 13

---

## Summary

Two live-tail surface gaps:

1. **Pre-first-chunk skeleton** (concept §PHASE owns liveness, line 177,
   H3 v3.4) — if STARTED holds for ≥100ms without a chunk, the live-tail
   renderer mounts a skeleton row (kind icon + dim `· · ·` + motion-pulse
   on the icon). Closes the 0–120ms perceived-hang window for slow-start
   tools. Today no skeleton mounts; STARTED reads as a frozen header
   until the first chunk lands.

2. **Streaming KIND hint defensive clear** (concept §SLR-3, line 477; v3.6
   changelog) — `_streaming_kind_hint` should be cleared at COMPLETING.
   Today the writer in `services/tools.py:216–223` clears on
   COMPLETING/ERROR/CANCELLED/DONE, but the header axis watcher
   (`tool_blocks/_header.py:191–192`) has no defensive clear, and
   visibility checks rely on `not self._is_complete` rather than the hint
   value itself. A late axis update can leak the hint past COMPLETING.

Both are pure live-tail polish; no new state on view-state, no resolver
work.

---

## SK-1 — Pre-first-chunk skeleton row

### Problem

`tool_blocks/_streaming.py` mounts the live-tail container on STARTED but
shows nothing until the first chunk lands. On slow-start tools (network
spin-up, queued runtime, expensive tool fork), the 0–120ms+ window reads
as frozen — header rendered, body empty, no liveness signal.

Concept (line 177):

> If STARTED holds for ≥100ms without a chunk, the live-tail renderer
> mounts a skeleton row: kind icon (best-known guess, falls back to
> generic `▸`) + dim `· · ·` ellipsis + motion-channel pulse on the icon.
> The skeleton dismisses the instant the first chunk lands.

`.tool-skeleton` and `.tool-skeleton--dim` are new CSS classes; neither
exists in `hermes.tcss` today and both are added in this spec.

### Fix

Add a 100ms `set_timer` armed when the streaming container mounts on
STARTED. On fire, if no chunks have arrived, mount a single
`SkeletonRow` `Static` widget with kind icon + dim ellipsis. On first
`append_line`, dismiss the skeleton (unmount widget + cancel timer if
still pending). Skeleton uses motion channel via CSS pulse class
(`tool-skeleton--pulse` already exists or is added).

```python
# tool_blocks/_streaming.py
_SKELETON_DELAY_S = 0.1
_SKELETON_GLYPH = "· · ·"  # three dim middle-dots, single space between
_SKELETON_PULSE_S = 0.4    # dim/normal toggle cadence

class StreamingToolBlock(ManagedTimerMixin, ToolBlock):
    def __init__(self, ...) -> None:
        super().__init__(...)
        # ... existing __init__ body (UNCHANGED) ...
        # SK-1: skeleton is single-use per block — once dismissed, never
        # re-armed. These four attrs MUST be initialised in __init__
        # (not on_mount) so `_dismiss_skeleton()` and `complete()` are
        # safe to call on a block whose `on_mount` never ran (unit
        # tests instantiate without mounting).
        self._skeleton_widget: "Static | None" = None
        self._skeleton_timer: "Timer | None" = None
        self._skeleton_pulse_timer: "Timer | None" = None
        self._skeleton_dim: bool = True

    # NOTE: this is not a new on_mount — extend the existing on_mount at
    # _streaming.py:175. Add the two lines below at the end of the
    # existing body, AFTER `_render_timer` / `_duration_timer` setup.
    # Do not replace the existing logic.
    def on_mount(self) -> None:
        # ... existing mount logic (timers, config, microcopy widget,
        # cached body log, omission bar setup, pulse start, secondary
        # args, first-in-turn class) — UNCHANGED ...
        # Use _register_timer so ManagedTimerMixin auto-stops on unmount /
        # _stop_all_managed() — matches the rest of the class. set_timer
        # returns the Timer handle and is then registered with the mixin.
        self._skeleton_timer = self._register_timer(
            self.set_timer(_SKELETON_DELAY_S, self._maybe_mount_skeleton)
        )

    def _maybe_mount_skeleton(self) -> None:
        self._skeleton_timer = None
        # Race guard — first chunk may have landed before timer fired,
        # block may have completed, or it may have been detached from
        # the DOM between timer arming and timer firing. `is_attached`
        # covers the brief window where Textual has detached the widget
        # but `on_unmount` has not yet flipped `_is_unmounted`.
        # Counter is `_total_received` (line 250 of _streaming.py).
        if (
            self._total_received > 0
            or self._completed
            or self._is_unmounted
            or not self.is_attached
        ):
            return
        icon = self._best_kind_icon()  # streaming hint → kind icon, else ▸
        text = Text()
        text.append(f"{icon} ", style=Style(dim=True))
        text.append(_SKELETON_GLYPH, style=Style(dim=True))
        self._skeleton_widget = Static(
            text, classes="tool-skeleton tool-skeleton--dim"
        )
        # Anchor: ToolTail (`self._tail`) is the last child composed at line
        # 173. There is no `_tail_log`. Mount above `_tail` so the skeleton
        # row sits between body and tail.
        self.mount(self._skeleton_widget, before=self._tail)
        # Pulse: toggle a `--dim` CSS class on a 400ms cadence (Textual
        # has no animation API). Reduced-motion users skip the pulse —
        # row stays dim-by-default.
        # `_reduced_motion` is a HermesApp-level flag already used by
        # `_update_microcopy` at _streaming.py:451 — same probe pattern,
        # not a new attribute. Falsy default is intentional: when the
        # flag is unset (e.g. minimal test App), pulse runs.
        reduced_motion = getattr(getattr(self, "app", None), "_reduced_motion", False)
        if not reduced_motion:
            self._skeleton_pulse_timer = self._register_timer(
                self.set_interval(_SKELETON_PULSE_S, self._toggle_skeleton_pulse)
            )

    def _best_kind_icon(self) -> str:
        """Best-known icon for the skeleton row.

        Priority: streaming_kind_hint → tool icon → generic '▸'.
        """
        view = getattr(self, "_view", None)
        hint = getattr(view, "streaming_kind_hint", None) if view is not None else None
        if hint is not None:
            from hermes_cli.tui.tool_blocks._header import ToolHeader
            ToolHeader._build_kind_hint_maps()
            glyph = ToolHeader._KIND_HINT_ICON.get(hint)
            if glyph:
                return glyph
        # _tool_icon lives on the header, not the block.
        header_icon = getattr(self._header, "_tool_icon", "") or ""
        if header_icon:
            return header_icon
        return "▸"

    def _toggle_skeleton_pulse(self) -> None:
        if self._skeleton_widget is None or not self._skeleton_widget.is_mounted:
            return
        self._skeleton_dim = not self._skeleton_dim
        if self._skeleton_dim:
            self._skeleton_widget.add_class("tool-skeleton--dim")
        else:
            self._skeleton_widget.remove_class("tool-skeleton--dim")

    def append_line(self, raw: str) -> None:
        # First line dismisses the skeleton. The OR covers both states:
        #   - timer pending, no widget yet (first chunk arrives <100ms)
        #   - widget mounted, timer cleared (first chunk arrives ≥100ms)
        # After _dismiss_skeleton both attrs are None, so subsequent
        # append_line calls short-circuit at zero cost.
        if self._skeleton_widget is not None or self._skeleton_timer is not None:
            self._dismiss_skeleton()
        # ... existing append logic (increments self._total_received)

    def _dismiss_skeleton(self) -> None:
        if self._skeleton_timer is not None:
            self._skeleton_timer.stop()
            self._skeleton_timer = None
        if self._skeleton_pulse_timer is not None:
            self._skeleton_pulse_timer.stop()
            self._skeleton_pulse_timer = None
        if self._skeleton_widget is not None:
            if self._skeleton_widget.is_mounted:
                self._skeleton_widget.remove()
            self._skeleton_widget = None
```

CSS — both classes are new; neither `.tool-skeleton` nor `.tool-skeleton--dim` exists in `hermes.tcss` today, so both rules are added:

```css
/* hermes.tcss — new rules */
.tool-skeleton {
    color: $text-muted;
    height: 1;
    padding: 0 1;
}
.tool-skeleton--dim {
    /* Pulse is driven by a 400ms `set_interval` in Python that toggles
       this class on/off — Textual has no native animation API. With the
       class present the row reads dimmer; without it the row reads at
       normal $text-muted. Reduced-motion mode never starts the timer,
       so the row stays statically dim (the default rule above). */
    opacity: 0.5;
}
```

No external `_animate_pulse` helper exists in `_shared.py` (verified — zero hits). The pulse is wholly local to `StreamingToolBlock` via `_toggle_skeleton_pulse` shown above.

**`complete()` integration:** call `self._dismiss_skeleton()` near the
top of `complete()` — **before** `self._stop_all_managed()` (line 308).
Rationale:

- `_stop_all_managed()` stops timers but does **not** remove the mounted
  `_skeleton_widget` from the DOM. If `complete()` runs while the
  skeleton row is visible, dismissing first guarantees the row is
  unmounted before the rest of the completion path (header flash,
  duration update, microcopy clear) renders.
- Skeleton timers are registered via `_register_timer`, so they appear
  in the mixin's managed list. After `_dismiss_skeleton` calls
  `Timer.stop()` and zeroes the refs, `_stop_all_managed()` will iterate
  its list and call `.stop()` again on the same handles — this is safe
  because `Timer.stop()` is idempotent in Textual 8.x. Spec relies on
  this idempotency rather than de-registering from the mixin.

### Behavior table

| Chunk arrival timing                  | Skeleton lifecycle                          |
|---------------------------------------|----------------------------------------------|
| First chunk in <100ms                 | timer cancelled on first chunk; never mounted |
| First chunk in 100–500ms              | skeleton mounted at 100ms, dismissed on first chunk |
| First chunk never (block cancelled)   | skeleton mounted; dismissed on phase→CANCEL |
| STARTED with no chunks for 5s         | skeleton remains visible; pulse continues   |
| Reduced-motion mode                   | skeleton mounted, no pulse; dim icon static |

### Tests (8)

All tests run inside `App.run_test()` and use `await pilot.pause(<seconds>)`
to advance the Textual scheduler — never `time.sleep` (would block the
event loop). Sequencing requirement for the "fast chunk" test: call
`block.append_line("...")` BEFORE awaiting any pause, so the dismiss path
runs before the 100ms timer fires.

- `test_skeleton_not_mounted_when_first_chunk_arrives_before_100ms` —
  mount block; immediately call `block.append_line("hello")` (no pause);
  `await pilot.pause(0.12)`; assert `block._skeleton_widget is None` AND
  `block._skeleton_timer is None`.
- `test_skeleton_mounted_after_100ms_no_chunk` — mount block;
  `await pilot.pause(0.15)`; assert `block._skeleton_widget is not None`
  and is mounted.
- `test_skeleton_dismissed_on_first_chunk` — mount block;
  `await pilot.pause(0.15)` (skeleton mounts); call
  `block.append_line("hello")`; `await pilot.pause(0)`; assert
  `_skeleton_widget is None` and `_skeleton_pulse_timer is None`.
- `test_skeleton_uses_streaming_kind_hint_icon` — set
  `view.streaming_kind_hint = ResultKind.DIFF` before mount;
  `await pilot.pause(0.15)`; assert rendered skeleton text starts with
  `±` (diff glyph), not generic `▸`.
- `test_skeleton_falls_back_to_generic_icon` — no hint set;
  `await pilot.pause(0.15)`; assert rendered skeleton text starts with `▸`.
- `test_skeleton_dismissed_on_complete` — mount block;
  `await pilot.pause(0.15)` (skeleton up); call `block.complete("0.2s")`;
  assert `_skeleton_widget is None` (complete() must call
  `_dismiss_skeleton`; spec adds the call alongside existing terminal
  cleanup in `complete()`).
- `test_skeleton_text_dim_styled` — assert the rendered Text segments
  for the skeleton row carry `Style(dim=True)` (or the `--dim` class).
- `test_skeleton_glyph_is_three_middot` — rendered text contains
  `"· · ·"`.

Note: `complete()` must call `self._dismiss_skeleton()` so a tool that
finishes before its first chunk does not leave the skeleton row mounted.
Add this single call inside the existing `complete()` body alongside
`self._tail.dismiss()`.

---

## SK-2 — Streaming KIND hint defensive clear at COMPLETING

### Problem

`tool_blocks/_header.py:190–194`:

```python
def _on_axis_change(self, view: "Any", axis: str, old: "Any", new: "Any") -> None:
    if axis == "streaming_kind_hint":
        self._streaming_kind_hint = new
        if self.is_attached:
            self.refresh()
```

Watcher trusts the writer to clear on COMPLETING. The writer
(`services/tools.py:216–223`) does clear on entry to
`{COMPLETING, ERROR, CANCELLED, DONE}`, but defensive coding requires the
header to verify on the `"state"` axis too — if the event order is
`set_axis(view, "state", COMPLETING)` followed by a late
`set_axis(view, "streaming_kind_hint", DIFF)` write race-arriving from a
sniff buffer, the header would render the hint chip on a completed block.

Note: the phase axis is named `"state"` (per `services/tools.py:111`
`AxisName = Literal["state", "kind", "density", "streaming_kind_hint"]`),
not `"phase"`. Spec previously read `axis == "phase"` — corrected
throughout.

Visibility check at `_header.py:270, 404`:

```python
if self._streaming_kind_hint is not None and not self._is_complete and not self._tool_icon_error:
```

This guards against display *while* `_is_complete` is true, but does not
clear the hint, so a re-render that runs during the brief window where
`_is_complete` is being computed could still surface it. Cleaner is to
clear the field on PHASE→COMPLETING.

### Fix

Add an explicit clear in the `"state"` axis watcher branch. Note the
true 4-arg signature (`view, axis, old, new`) — the existing method must
keep that arity or registered watcher dispatch will raise `TypeError`.

```python
# tool_blocks/_header.py — _on_axis_change
def _on_axis_change(self, view: "Any", axis: str, old: "Any", new: "Any") -> None:
    if axis == "streaming_kind_hint":
        self._streaming_kind_hint = new
        if self.is_attached:
            self.refresh()
        return
    if axis == "state":
        # SK-2: streaming hint is a STREAMING-only signal; defensive clear
        # on any transition into a resolving/terminal state, regardless of
        # writer-side ordering.
        # Lazy import — module-level import would require restructuring;
        # this matches the existing pattern used elsewhere in _header.py.
        from hermes_cli.tui.services.tools import ToolCallState
        if new in (
            ToolCallState.COMPLETING,
            ToolCallState.DONE,
            ToolCallState.ERROR,
            ToolCallState.CANCELLED,
        ) and self._streaming_kind_hint is not None:
            self._streaming_kind_hint = None
            if self.is_attached:
                self.refresh()
```

The set is inlined (rather than declared as `_NON_STREAMING_STATES =
{...}` at module level) to keep the `ToolCallState` import lazy and
match prior `_header.py` conventions.

### Behavior table

| Sequence (axis events on view)                        | Header `_streaming_kind_hint` |
|-------------------------------------------------------|------------------|
| state=STREAMING + hint=DIFF, then state=COMPLETING    | `None`           |
| state=STREAMING + hint=DIFF, then state=ERROR (skip COMPLETING) | `None` |
| state=STREAMING + hint=DIFF, then state=CANCELLED     | `None`           |
| state=DONE first, then late hint=DIFF write           | `DIFF` field set (the late write hits the `streaming_kind_hint` axis branch, not the `state` branch added by SK-2 — SK-2 only clears on `state` transitions). Render-time guard `not self._is_complete` at `_header.py:270` suppresses the chip — no visible regression. |
| state=STREAMING + hint=DIFF, no terminal transition   | `DIFF` (rendered) |

### Tests (5)

All five tests share this setup (no live block needed):

```python
view = ToolCallViewState(call_id="t1", tool_name="x", state=ToolCallState.STREAMING)
header = ToolHeader(...)
header.attach_stream_axis_watcher(view)  # registers _on_axis_change as a watcher on `view`
```

Tests then drive the watcher via `set_axis(view, "state", …)` or
`set_axis(view, "streaming_kind_hint", …)`. Without
`attach_stream_axis_watcher`, `set_axis` dispatches to no watchers and
the header's `_streaming_kind_hint` field never updates.

- `test_hint_cleared_on_completing` — set hint=DIFF via
  `set_axis(view, "streaming_kind_hint", ResultKind.DIFF)`, then
  `set_axis(view, "state", ToolCallState.COMPLETING)` →
  `header._streaming_kind_hint is None`.
- `test_hint_cleared_on_error` — hint=JSON, then state→ERROR → cleared.
- `test_hint_cleared_on_cancel` — hint=CODE, then state→CANCELLED → cleared.
- `test_hint_persists_during_streaming` — hint=DIFF, state stays STREAMING
  (no `set_axis` for state) → hint retained on header.
- `test_late_hint_write_after_terminal_no_render` — state→DONE first
  (header clears), then late `set_axis(view, "streaming_kind_hint", DIFF)`
  arrives. The header field is set, but `_render_v4()` visibility check
  at line 270 (`not self._is_complete`) suppresses the chip. Assert
  rendered text contains no `±` glyph and no `diff` label.

---

## Implementation order

1. **SK-2** first — small (one branch in axis watcher); tightens an existing surface; lowest risk
2. **SK-1** — skeleton mount + timer; depends on no other change but has the larger CSS/widget surface

---

## Test file layout

```python
# tests/tui/test_streaming_skeleton.py

class TestStreamingHintClear: ...     # 5 tests (SK-2)
class TestSkeletonRow: ...            # 8 tests (SK-1)
# Total: 13 tests
```

`TestSkeletonRow` uses `run_test` + `pilot.pause()` for timer assertions
(0.05s for "fast chunk", 0.15s for "skeleton mounted"). The test
harness must use a minimal `class _TestApp(App)` subclass — **not**
`HermesApp`, which crashes under `run_test` with a CSS VarSpec error
(see `feedback_hermesapp_css_varspec_crash.md`). The minimal App must
load `hermes.tcss` so the new `.tool-skeleton` / `.tool-skeleton--dim`
rules resolve. `TestStreamingHintClear` is fixture-only — instantiates a
ToolHeader, calls `_on_axis_change` directly with synthetic view-state.

---

## Concept.md updates

§PHASE owns liveness, "Pre-first-chunk skeleton" subsection — append
"implemented in `tool_blocks/_streaming.py::_maybe_mount_skeleton` with
100ms `set_timer`."

§Note on streaming KIND hint (SLR-3) — append "header-side defensive
clear in `tool_blocks/_header.py::_on_axis_change` on the `\"state\"`
axis when transitioning into the inlined terminal/resolving set
`{COMPLETING, DONE, ERROR, CANCELLED}`."
