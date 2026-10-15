# UX Audit D — Motion / Feedback Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-28
**Branch base:** `feat/textual-migration`
**Addresses:** Audit findings F13 (CompletionList monochrome label),
F26 (fence-open entrance cue), F27 (Esc-during-streaming ambiguity).
**Test file:** `tests/tui/test_ux_audit_d_motion_feedback.py`
**Estimated tests:** 8

> **Scope cuts from earlier drafts.**
> - **F6 / F12** (alleged early-success-flash bug, `_settled`-suppresses-
>   user-flash bug): retracted. The only `_header.flash_*` site is in
>   `complete()` at `_streaming.py:456-459`, which is terminal by
>   construction; adoption motion uses a `FlashMessage` banner, not a
>   header tone. No bug exists.
> - **F25** (CharacterPacer for fence-body partials): retracted.
>   `StreamingCodeBlock.feed_partial` writes to `self._partial_display`,
>   which is **never assigned** anywhere in the codebase
>   (`grep -rn _partial_display hermes_cli/` returns only the two
>   references inside `feed_partial` / `clear_partial`). The partial
>   reveal is dead code today — there is nothing visible to pace. If
>   `_partial_display` is wired up later, raise pacing as its own spec.

---

## Summary

Three scoped changes:

- **D3** — CompletionList "searching…" label is non-visually present at
  row 0 in **all** color modes, not only NO_COLOR.
- **D5** — On the first fence-open of a turn, briefly highlight the
  host `StreamingCodeBlock` widget's top border so the new code area is
  not silently inserted. Uses a `set_timer` remove-class flip (no CSS
  transition — Textual 8.x transitions only animate `offset`,
  `opacity`, `color`, `background`, `hatch`; `border-top` is not in
  that list).
- **D6** — Make Esc-during-streaming actually cancel the in-flight
  response (today the streaming hint promises `Esc dismiss` but
  `OutputPanel` has no Esc binding — Esc is a no-op on the panel
  surface). Add an undocumented Space → toggle of the existing
  `_user_scrolled_up` flag so users can pause auto-scroll-on-resize
  during streaming.

  **Hint-text update is deferred to Spec E (E4).** E4 owns the
  hardcoded-key-literal sweep (per UX audit freeze table in
  `.claude/CLAUDE.md`); changing wording in `_build_streaming_hint`
  or `_build_hints("stream", ...)` is E4's territory. D6 changes
  behaviour only. Until E4 lands, the hint still says "Esc dismiss"
  while Esc actually cancels — strictly better than today (where
  Esc does nothing). E4's KEY_* migration will fix the wording.

Touches:

- `hermes_cli/tui/completion_list.py` (D3)
- `hermes_cli/tui/response_flow.py` (D5 — fence-class on first
  fence-open + per-turn reset method)
- `hermes_cli/tui/widgets/__init__.py` (D6 — `OutputPanel.BINDINGS` +
  actions; reuse existing `_user_scrolled_up`)
- `hermes_cli/tui/hermes.tcss` (D5 — `.streaming-fence-just-opened`
  rule using `border-top: heavy $accent`, no `transition:`)

Not touched: `widgets/status_bar.py` (hint composer is E4's); no
`scroll_end` wrap (the existing `:504-516` `on_resize` branch
already gates on `_user_scrolled_up`, and Space toggling that flag
plugs into the existing gate without further edits).

Skin tokens: D5 uses `$accent` (existing). No new vocab. Concept doc
(`docs/concept.md`, FROZEN at v3.6) **not edited**.

---

## D3 — CompletionList "searching" row is universally rendered

### Problem

`hermes_cli/tui/completion_list.py:209-254` (`_render_shimmer_row`)
emits the literal "searching…" text only inside the `self._no_color`
branch at :211-217, and only when `y == 0`. The colored shimmer branch
never emits the word "searching" — users on low-contrast color
terminals see only an animated shimmer with no semantic label. Per
WCAG, motion alone is not an acceptable "I'm working" signal.

### Fix

Refactor the head of `_render_shimmer_row` so the label fires at
`y == 0` regardless of color mode:

```python
def _render_shimmer_row(self, y: int) -> Strip:
    if y == 0:
        # D3: always emit the semantic label first row, regardless of
        # color mode, so monochrome / low-contrast users see the state.
        t = Text(
            "  ⌛ searching…",
            style="dim italic",
            no_wrap=True,
            overflow="ellipsis",
        )
        segs = list(t.render(self.app.console))
        return Strip(segs).extend_cell_length(self.size.width)
    if self._no_color:
        return Strip.blank(self.size.width)
    # ... existing colored shimmer body for y > 0 (unchanged)
```

The `⌛` glyph is a primary cue. Tofu fallback on terminals lacking
the glyph is acceptable; the word "searching" is the load-bearing
signal.

### Tests (2)

- `test_searching_row_color_mode_has_label` — `_no_color=False`,
  `_searching=True`; render row 0; assert rendered text contains
  `"searching"`.
- `test_searching_row_no_color_mode_has_label` — `_no_color=True`,
  `_searching=True`; render row 0; assert text contains `"searching"`
  (locks the existing parity path).

---

## D5 — Code-fence open entrance cue (assistant prose)

### Problem

When the parser hits ` ```python\n` and opens a streaming fence at
`response_flow.py:783-794`, the resulting `StreamingCodeBlock` widget
appears abruptly. Concept §motion: "motion on state change". The first
fence-open in a turn is a state change worth marking; subsequent fences
in the same turn chain visually and do not need a cue.

A `color:` rule on `StreamingCodeBlock` would be overridden by the
Pygments-styled child Text in `_render_syntax`. Use `border-top:`
instead — it paints on the widget root only and survives child
text-style assignment. **No CSS transition** — Textual 8.x transitions
only animate `offset`, `opacity`, `color`, `background`, `hatch`;
borders are not transitionable. The cue is a hard 80ms appearance
followed by a `set_timer` remove-class.

### Fix

1. **Add per-turn state on `ResponseFlowEngine`.** In
   `response_flow.py` next to `_fence_opened_at` at `:558-561`:

   ```python
   self._first_fence_in_turn: bool = True
   ```

   Add a public reset method on the engine class (anchor near other
   public methods like `flush`):

   ```python
   def reset_first_fence_for_turn(self) -> None:
       """D5: invoked by the panel at the start of each turn so the
       first fence-open cue can fire once per turn."""
       self._first_fence_in_turn = True
   ```

2. **Engine construction is per-turn today.** `ResponseFlowEngine` is
   built in `MessagePanel.on_mount` at
   `widgets/message_panel.py:355` (one panel per assistant turn), so
   `__init__` is the natural reset. The explicit
   `reset_first_fence_for_turn()` method exists so a future refactor
   that reuses an engine across turns can call it without altering
   D5's logic.

3. **Fire the cue at fence-open** at `response_flow.py:794`, right
   after `self._active_block = self._open_code_block(lang)`:

   ```python
   if self._first_fence_in_turn and self._active_block is not None:
       host = self._active_block
       host.add_class("streaming-fence-just-opened")
       # Route the timer through the panel (always mounted at this
       # call site — `process_line` only fires after MessagePanel
       # `on_mount` constructs the engine). The host widget may not
       # have completed its mount handshake yet, so `host.set_timer`
       # is unsafe.
       self._panel.set_timer(
           0.08,
           lambda h=host: (
               h.remove_class("streaming-fence-just-opened")
               if h.is_mounted else None
           ),
       )
       self._first_fence_in_turn = False
   ```

   `self._active_block` is a `StreamingCodeBlock` (`Widget` — has
   `add_class`). The timer fires from the panel (guaranteed-mounted)
   and the callback guards against the host being torn down within
   the 80ms window.

4. **TCSS** in `hermes_cli/tui/hermes.tcss`. No `transition` directive
   (Textual cannot animate borders):

   ```css
   StreamingCodeBlock.streaming-fence-just-opened {
       border-top: heavy $accent;
   }
   ```

   `$accent` is the existing skin token (verify with
   `grep -n '\$accent' hermes_cli/tui/hermes.tcss`). Effect: 80ms
   accent stripe at the top of the new fence widget, then removed.

### Tests (3)

- `test_first_fence_open_adds_class` — fresh `ResponseFlowEngine`
  (`_first_fence_in_turn=True`); feed ` ```python\n`; assert
  `_active_block.has_class("streaming-fence-just-opened")` is True;
  assert `_first_fence_in_turn` is now False.
- `test_subsequent_fence_does_not_add_class` —
  `_first_fence_in_turn=False`; feed ` ```python\n`; assert host
  widget does NOT have the class.
- `test_reset_first_fence_for_turn_re_enables_cue` — fire cue once
  (`_first_fence_in_turn=False` after); call
  `reset_first_fence_for_turn()`; assert `_first_fence_in_turn=True`
  and the next fence-open re-arms the class.

---

## D6 — Streaming Esc/Space semantics

### Problem

The streaming hint text built by `_build_streaming_hint` at
`status_bar.py:146` reads `"^C interrupt · Esc dismiss"`. `^C` is wired
to `cli.agent.interrupt()` (see `app.py:1742`). `Esc` is **not** wired
on `OutputPanel` at all — the hint advertises "dismiss" but the
binding does not exist. Should an app-level Esc handler ever bind
dismiss, an accidental Esc press cancels the in-flight response with
no recovery.

`OutputPanel` already has `_user_scrolled_up` (see
`widgets/__init__.py:249-254` docstring and the `on_resize` branch at
`:504-516`, gate at `:507`). This is the existing "user wants viewport preserved"
flag. There is no Space binding to set it interactively — users can
only set it by scroll-back, which is not always feasible during fast
streaming.

### Fix

1. **Hint-text update deferred.** Per the Summary section, hint
   composer edits (`_build_streaming_hint` at `status_bar.py:146`,
   `_build_hints("stream", ...)` at `:79-107`) are owned by Spec E
   (E4). D6 ships behaviour without advertising; E4 will sweep the
   wording when its KEY_* constants land.

2. **Add `OutputPanel.BINDINGS`** in `widgets/__init__.py:246`
   (`class OutputPanel(ScrollableContainer)`):

   ```python
   from textual.binding import Binding

   class OutputPanel(ScrollableContainer):
       BINDINGS = [
           Binding("space", "pause_scroll", "pause-scroll", show=False),
           Binding("escape", "cancel_streaming", "cancel", show=False),
       ]
   ```

   - **No** `priority=True` on either binding. Multiple existing
     overlays (e.g. `overlays/reference.py:69`, `:130`, `:241`,
     `:534`, `:635`; `overlays/skill_picker.py:100`;
     `overlays/interrupt.py:207`; `widgets/anim_config_panel.py:188`,
     `:691`; `tools_overlay.py:320`) bind their own Esc to dismiss.
     A priority Esc on `OutputPanel` would swallow those overlays'
     Esc whenever an overlay is open over a non-streaming panel
     (because Textual 8.x consumes the key as soon as a priority
     binding's action returns, even if the action itself is a no-op).
   - Without `priority`, both bindings rely on focus-bubble routing.
     When an overlay is open, the overlay grabs focus and its Esc
     wins. When the overlay is closed and `OutputPanel` (or one of
     its children) has focus, Esc reaches `OutputPanel`'s action.
   - `OutputPanel` must be `can_focus = True` so Space and Esc bind
     while the panel itself is focused; add `can_focus = True` as a
     class attribute next to BINDINGS if not already set.

3. **Action handlers** (same class, anchor near
   `widgets/__init__.py:506` `on_resize`):

   ```python
   def action_pause_scroll(self) -> None:
       if not self.app.status_streaming:
           # Idle: do nothing (tests assert this; scroll_end-on-resize
           # already respects the existing flag).
           return
       self._user_scrolled_up = not self._user_scrolled_up

   def action_cancel_streaming(self) -> None:
       if not self.app.status_streaming:
           return  # idle: existing app-level dismiss handlers fire
       try:
           cli = getattr(self.app, "cli", None)
           agent = getattr(cli, "agent", None) if cli is not None else None
           if agent is not None and hasattr(agent, "interrupt"):
               agent.interrupt()
       except Exception:
           import logging
           logging.getLogger(__name__).exception(
               "OutputPanel cancel_streaming: agent.interrupt() failed"
           )
   ```

   `agent.interrupt()` is the canonical cancel hook (`app.py:1742`).
   `cancel_all` from `io_boundary.py:523` is **not** used — it cancels
   the io_boundary worker group only, which does not include the
   live LLM stream worker.

4. **Reuse `_user_scrolled_up`.** No new reactive is added. The flag
   already exists and is already consumed at `widgets/__init__.py:507`
   (`if not getattr(self, "_user_scrolled_up", False): scroll_end`).
   Toggling it in `action_pause_scroll` directly affects the
   resize-anchor branch — no additional wiring.

5. **Do NOT reset `_user_scrolled_up` on streaming end.** A user who
   intentionally Space-toggled (or scroll-wheeled up — see
   `widgets/__init__.py:333`) during streaming has expressed an
   authoritative intent; auto-clearing on `status_streaming → False`
   would discard that intent the moment streaming finishes (which is
   not necessarily message-end on multi-buffer drains). The existing
   `watch_scroll_y` at `:279-293` already auto-clears the flag when
   the user scrolls back to the bottom, which is the correct
   user-driven reset path. No new watcher; no edit to `on_mount`
   (which already exists at `widgets/__init__.py:347` and caches the
   startup-banner width — must not be shadowed).

### Behavior table

| `app.status_streaming` | Esc                      | Space (panel focused)   |
|------------------------|--------------------------|-------------------------|
| False (idle)           | no-op (panel level)      | no-op (panel)           |
| True (streaming)       | `cli.agent.interrupt()`  | toggle `_user_scrolled_up` |

When a child (e.g. `CopyableRichLog`) is focused, Space falls through
to that child's default behaviour because Space is non-priority.

### Tests (3)

- `test_esc_during_streaming_calls_agent_interrupt` — mount
  OutputPanel with `app.status_streaming=True`; install mock chain
  via `app.cli = SimpleNamespace(agent=Mock(interrupt=Mock()))` (the
  minimal `App(App)` harness has no `.cli` attribute); focus the
  panel; press Escape; assert `app.cli.agent.interrupt` called once.
- `test_space_toggles_user_scrolled_up_during_streaming` — mount with
  `status_streaming=True`, focus the panel, `_user_scrolled_up=False`;
  press Space; assert `_user_scrolled_up=True`; press again; assert
  `False`.
- `test_user_scrolled_up_preserved_after_streaming_end` — set
  `app.status_streaming=True`, focus panel, press Space (sets
  `_user_scrolled_up=True`); flip `app.status_streaming=False`;
  assert `_user_scrolled_up` is still True. Locks the contract that
  D6 does NOT auto-reset on streaming end.

---

## Implementation order

1. **D3** — isolated, simplest.
2. **D5** — class on `_active_block`; one TCSS rule; one timer; one
   reset method.
3. **D6** — bindings + actions + hint text + watcher; touches three
   files.

---

## Test file layout

```python
# tests/tui/test_ux_audit_d_motion_feedback.py

class TestD3SearchingFallback: ...      # 2
class TestD5FenceOpenCue: ...           # 3
class TestD6StreamingEscSpace: ...      # 3
# Total: 8 tests
```

All tests use the minimal `App(App)` test harness (NOT `HermesApp`,
which crashes in `run_test()` per the documented VarSpec issue).
Pilot.pause(0.1) is sufficient to drive the 80ms D5 timer.

**D5 test scaffolding.** `ResponseFlowEngine.__init__` requires a
`panel` kwarg whose `.app.get_css_variables()` is callable. Use a
mock: `Mock(app=Mock(get_css_variables=Mock(return_value={})),
set_timer=Mock())`. The `set_timer=Mock()` lets the assertion
"class added" pass without driving the 80ms removal timer.

**D6 test scaffolding.** `app.status_streaming` is a Textual
reactive defined on `HermesApp`; on the minimal `App(App)` harness
it does not exist by default. Set it as a plain attribute on the
test app instance before pressing keys: `pilot.app.status_streaming
= True`. Likewise install the agent-mock chain explicitly:
`pilot.app.cli = SimpleNamespace(agent=Mock(interrupt=Mock()))`
before the Esc test.

---

## Concept doc compliance

- No new clauses, axes, surfaces, or vocab.
- D3: a label on an existing widget.
- D5: a TCSS class on an existing widget; existing `$accent` token; no
  CSS animation (border is not a transitionable property in Textual
  8.x).
- D6: bindings on an existing widget; existing `cli.agent.interrupt()`
  hook; existing `_build_streaming_hint` text mutation; existing
  `app.status_streaming` reactive; existing `_user_scrolled_up` flag.

Frozen-doc gate (active 2026-04-27 → 2026-05-11) respected.
