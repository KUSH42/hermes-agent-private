# AssistantNameplate Effects Spec

**Status:** Draft 3 — 2026-04-20  
**Scope:** New `AssistantNameplate` widget above the input bar with state-reactive
morphing effects: Matrix decrypt reveal, idle stream effect, glitch spikes on
tool call transitions, morph on agent state changes.

---

## Goal

Replace the static assistant name display above the input bar with a live
widget that communicates agent state through character-level animation — without
being distracting during normal use. Effects are subtle when idle, expressive
on transitions.

---

## Non-goals

- Does not touch `LiveLineWidget`, `StreamingCodeBlock`, or any output path.
- Does not replace the `HintBar` — they coexist; nameplate is above it or
  integrated into the same row.
- No sound. No full-screen effects.
- Effects do not block input or interfere with keyboard handling.

---

## Widget placement

```
╭──────────────────────────────────────────────────────────────────╮
│  (output area)                                                   │
│                                                                  │
╰──────────────────────────────────────────────────────────────────╯
  H̴̗̅ë̸͓́r̵̩͊m̴͚̌ë̸͓́s̵͉̎                          ← AssistantNameplate
──────────────────────────────────────────────────────────────────
  > _                                                              ← HermesInput
  ↑↓ history  Ctrl+F search  Ctrl+R reverse                       ← HintBar
```

`AssistantNameplate` sits in its own 1-line row between `OutputPanel` and the
input stack (`HermesInput` + `HintBar`). It is a `Widget`-based widget that
renders a `Rich Text` object updated by a timer.

---

## State machine

```
STARTUP ──decrypt_reveal──► IDLE
IDLE ──agent_running=True──► MORPH_TO_ACTIVE
MORPH_TO_ACTIVE ──done──► ACTIVE_IDLE
ACTIVE_IDLE ──spinner_label changes──► GLITCH ──done──► ACTIVE_IDLE
ACTIVE_IDLE ──agent_running=False──► MORPH_TO_IDLE
MORPH_TO_IDLE ──done──► IDLE
(any active state) ──agent_error=True + agent_running=False──► ERROR_FLASH ──done──► MORPH_TO_IDLE
```

Transitions:
- `watch_agent_running` drives `IDLE ↔ ACTIVE_IDLE` transitions.
- `watch_spinner_label` in `HermesApp` (already exists at `app.py:1822`) is
  **extended** — when `spinner_label` goes non-empty, fire `glitch()` on the
  nameplate and `set_active_label(f"▸ {label[:16]}")`.
- Mid-transition interrupts: if `transition_to_active()` is called while
  `MORPH_TO_IDLE` is running, immediately snap to IDLE frame then start
  `MORPH_TO_ACTIVE`. If `transition_to_idle()` is called during
  `MORPH_TO_ACTIVE`, snap to ACTIVE_IDLE frame then start `MORPH_TO_IDLE`.
  `glitch()` called during any non-`ACTIVE_IDLE` state is a no-op.

**Internal helpers (all operate on `self._frame`):**

- `_init_decrypt()`: populates `_frame` with one `_NPChar` per character of
  `self._target_name`. Each char starts with a random pool char, `locked=False`,
  `lock_at = base_delay + i*2 + randint(-1, 1)`, and decrypt style.

- `_init_morph(source: str, target: str)`: populates `_frame` for a morph
  animation. For each position up to `max(len(source), len(target))`: if the
  position exists in both, create a cross-dissolve char (random pool, will snap
  to `target[i]` after 3–5 ticks × `_morph_speed`); if position only in target,
  start as space and materialise; if only in source, start as source char and
  decay to space. Colour gradient from source-style to target-style.

- `_snap_to_idle()`: sets every `_NPChar` in `_frame` to its `target` char
  with `locked=True` and `nameplate-idle-color` style. Used when interrupting
  `MORPH_TO_IDLE` to restart as `MORPH_TO_ACTIVE`. Rebuilds `_frame` to match
  `self._target_name` length if needed.

- `_snap_to_active()`: rebuilds `_frame` from `self._active_label` chars, all
  locked, with `nameplate-active-color` style. Used when interrupting
  `MORPH_TO_ACTIVE` to restart as `MORPH_TO_IDLE`.

- `_init_frame_for(text, active_style=False)`: rebuilds `_frame` as
  fully-locked chars for the given text. Style is `nameplate-active-color` if
  `active_style=True`, else `nameplate-idle-color`. Used by `set_active_label`
  to update the displayed label in-place without triggering a morph.

---

## Effects

### 1. Decrypt Reveal (STARTUP → IDLE)

Matrix-style: each character position independently cycles through a random
character pool before snapping to the target character.

Character pool: `"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789!@#$%^&*"`

Algorithm per character position `i`:
- `reveal_tick[i]` = `base_delay + i * 2 + randint(-1, 1)` where
  `base_delay = 2`, giving the last char of `"Hermes"` (len=6) a lock tick of
  `2 + 5*2 + jitter = ~12`. At 20fps → ~0.6s total. Adjust `base_delay` and
  per-char step to land in 0.5–0.8s range.
- Each tick before lock: show `random.choice(pool)` in `nameplate-decrypt-color`
- Once locked: show target char in `nameplate-idle-color`, style transitions to
  normal
- Positions lock left-to-right with jitter as above

On completion: transition to IDLE.

Duration target: **~0.6s** at 20fps (12–16 ticks max).

**Implementation note:** This effect is custom (per-character lock model not
expressible via `StreamEffectRenderer.render_tui`). Implement `_tick_startup`
directly with `_NPChar` list.

### 2. Idle Effect (IDLE state)

The idle animation is driven by an existing `StreamEffectRenderer` from
`hermes_cli/stream_effects.py`. **Do not reinvent shimmer or breathe logic.**

Config key `nameplate_idle_effect` selects any value from `VALID_EFFECTS` (the
13 effects: `none`, `flash`, `gradient_tail`, `glow_settle`, `decrypt`,
`shimmer`, `breathe`, `glitch_morph`, `cascade`, `nier`, `zalgo`, `cosmic`,
`generator`). Default: `"shimmer"`.

Each idle tick:
```python
# accent_hex and text_hex resolved from CSS variables at mount time
result: Text = self._idle_fx.render_tui(self._target_name, accent_hex, text_hex)
self._idle_fx.tick_tui()
```

The full name string is passed as `buf`. `render_tui` returns a styled `Text`
object — use it directly as the render output.

**Timer rate for idle:** 6fps (`set_interval(1/6, ...)`) — shimmer/breathe
period is measured in seconds; 6fps is indistinguishable from 20fps for slow
colour waves and costs ~3× less CPU. During `STARTUP`, `MORPH_*`, and `GLITCH`
states, timer runs at 20fps.

**Dual-timer approach:** Use a single `_timer` but change its interval:
- On entering `STARTUP`/`MORPH_*`/`GLITCH`: `self._timer.stop(); self._timer =
  self.set_interval(1/20, self._advance)`
- On entering `IDLE`: `self._timer.stop(); self._timer =
  self.set_interval(1/6, self._advance)`

When `nameplate_effects: False`: no timer started; `render()` returns plain
`Text(self._target_name)`. (See Config section.)

### 3. Morph To Active (IDLE → ACTIVE_IDLE)

Source: `"Hermes"` → Target: `"● thinking"`

Character-by-character morph using `_NPChar` list:
- Positions that exist in both source and target: cross-dissolve through random
  chars (3–5 ticks each, scaled by `nameplate_morph_speed`)
- Positions new in target (target longer): materialize left-to-right
- Positions removed (target shorter): decay to space

Total duration: ~0.4s at 20fps. Colour shifts from `nameplate-idle-color` to
`nameplate-active-color` during morph.

Target text for active state is configurable via `set_active_label()`. Default
`"● thinking"`. When spinner label changes (non-empty), target becomes
`"▸ {label[:16]}"`.

### 4. Glitch Spike (ACTIVE_IDLE, triggered by spinner_label change)

Brief 4-frame burst at 20fps: 1–3 random character positions replaced with
random pool chars. Frame 1–2: corrupted. Frame 3: partial recovery. Frame 4:
clean.

Duration: ~200ms. Does not interrupt or restart the active-idle label.
No-op if state is not `ACTIVE_IDLE`.

**Trigger:** `watch_spinner_label` in `HermesApp` — extend the existing watcher
at `app.py:1822`. When `spinner_label` becomes non-empty:
```python
np = self.query_one("#nameplate", AssistantNameplate)
np.glitch()
np.set_active_label(f"▸ {spinner_label[:16]}")
```

### 5. Morph To Idle (ACTIVE_IDLE → IDLE)

Reverse of Morph To Active. Current active label → `self._target_name`.

On completion: enter IDLE state; restart timer at 6fps; idle effect resumes.

### 6. Error Flash (optional, triggered on agent error)

When `watch_agent_running(False)` is called: if `self._last_was_error` is
`True`, enter `ERROR_FLASH` state instead of `MORPH_TO_IDLE`. Entire name
flashes to `nameplate-error-color` for 2 frames (at 20fps), then transitions
to `MORPH_TO_IDLE`. After either path, reset `_last_was_error = False`.

`_last_was_error` is set to `True` by calling `nameplate.mark_error()` from
`HermesApp`. The call site is `watch_agent_running` itself — before the state
transition check — when the app detects that the final tool result was an error.
The error detection mechanism (e.g. checking `self._last_tool_error` flag on
HermesApp) is outside this widget's scope; the caller is responsible for
calling `mark_error()` before or alongside `transition_to_idle()`.

Uses `$error` CSS variable (already declared in `hermes.tcss`).

Add `_NPState.ERROR_FLASH` to the enum.

---

## Data model

```python
@dataclass
class _NPChar:
    target: str       # final character
    current: str      # displayed character (may be random during effects)
    locked: bool      # True = no more animation for this position
    lock_at: int      # tick number when this position snaps to target
    style: Style      # Rich style for this character


class _NPState(Enum):
    STARTUP = "startup"
    IDLE = "idle"
    MORPH_TO_ACTIVE = "morph_to_active"
    ACTIVE_IDLE = "active_idle"
    GLITCH = "glitch"
    MORPH_TO_IDLE = "morph_to_idle"
    ERROR_FLASH = "error_flash"


class AssistantNameplate(Widget):
    """Animated assistant name widget above the input bar."""

    DEFAULT_CSS = """
    AssistantNameplate {
        height: 1;
        width: 1fr;
        padding: 0 1;
        background: transparent;
    }
    """

    def __init__(
        self,
        name: str = "Hermes",
        effects_enabled: bool = True,
        idle_effect: str = "shimmer",
        morph_speed: float = 1.0,
        glitch_enabled: bool = True,
        **kwargs,
    ) -> None:
        super().__init__(**kwargs)
        self._target_name: str = name
        self._active_label: str = "● thinking"
        self._state: _NPState = _NPState.STARTUP
        self._frame: list[_NPChar] = []
        self._tick: int = 0
        self._timer: Timer | None = None
        self._effects_enabled: bool = effects_enabled
        self._idle_effect_name: str = idle_effect
        self._morph_speed: float = morph_speed
        self._glitch_enabled: bool = glitch_enabled
        self._idle_fx: StreamEffectRenderer | None = None
        self._glitch_frame: int = 0
        self._error_frame: int = 0
        self._last_was_error: bool = False
        self._accent_hex: str = "#888888"
        self._text_hex: str = "#cccccc"

    def on_mount(self) -> None:
        # Resolve CSS variable hex values
        css_vars = self.app.get_css_variables()
        self._accent_hex = css_vars.get("nameplate-active-color", "#888888")
        self._text_hex = css_vars.get("foreground", "#cccccc")
        if not self._effects_enabled:
            return
        # make_stream_effect reads cfg["stream_effect"] for the effect name
        idle_name = self._idle_effect_name
        if idle_name not in VALID_EFFECTS:
            import logging
            logging.getLogger(__name__).warning(
                "nameplate_idle_effect %r not in VALID_EFFECTS; falling back to shimmer",
                idle_name,
            )
            idle_name = "shimmer"
        self._idle_fx = make_stream_effect({"stream_effect": idle_name})
        self._init_decrypt()
        self._timer = self.set_interval(1 / 20, self._advance)

    def on_unmount(self) -> None:
        if self._timer:
            self._timer.stop()

    def render(self) -> Text:
        if not self._effects_enabled:
            return Text(self._target_name)
        if self._state == _NPState.IDLE and self._idle_fx is not None:
            return self._idle_fx.render_tui(
                self._target_name, self._accent_hex, self._text_hex
            )
        t = Text()
        for ch in self._frame:
            t.append(ch.current, style=ch.style)
        return t

    def transition_to_active(self, label: str = "● thinking") -> None:
        self._active_label = label
        if self._state == _NPState.MORPH_TO_IDLE:
            self._snap_to_idle()
        self._state = _NPState.MORPH_TO_ACTIVE
        self._init_morph(self._target_name, self._active_label)
        self._set_timer_rate(20)

    def transition_to_idle(self) -> None:
        if self._last_was_error:
            self._last_was_error = False
            self._state = _NPState.ERROR_FLASH
            self._error_frame = 0
            self._set_timer_rate(20)
            return
        if self._state == _NPState.MORPH_TO_ACTIVE:
            self._snap_to_active()
        self._state = _NPState.MORPH_TO_IDLE
        self._init_morph(self._active_label, self._target_name)
        self._set_timer_rate(20)

    def glitch(self) -> None:
        if self._state != _NPState.ACTIVE_IDLE or not self._glitch_enabled:
            return
        self._state = _NPState.GLITCH
        self._glitch_frame = 0
        self._set_timer_rate(20)

    def set_active_label(self, label: str) -> None:
        self._active_label = label
        if self._state == _NPState.ACTIVE_IDLE:
            self._init_frame_for(label, active_style=True)
        # During MORPH_TO_ACTIVE: update _active_label; morph completes to new label.
        # During other states: stored for next transition.

    def mark_error(self) -> None:
        self._last_was_error = True

    def _set_timer_rate(self, fps: int) -> None:
        if self._timer:
            self._timer.stop()
        self._timer = self.set_interval(1 / fps, self._advance)
```

**Import from `stream_effects.py`:**
```python
from hermes_cli.stream_effects import make_stream_effect, StreamEffectRenderer, VALID_EFFECTS
```

**Key note:** `make_stream_effect(cfg)` reads `cfg["stream_effect"]` (not
`cfg["name"]`). Always pass `{"stream_effect": effect_name}`.

---

## `_advance()` dispatch

```python
def _advance(self) -> None:
    self._tick += 1
    match self._state:
        case _NPState.STARTUP:     self._tick_startup()
        case _NPState.IDLE:        self._tick_idle()
        case _NPState.MORPH_TO_ACTIVE | _NPState.MORPH_TO_IDLE:
                                   self._tick_morph()
        case _NPState.ACTIVE_IDLE: pass   # timer is stopped; this branch unreachable
        case _NPState.GLITCH:      self._tick_glitch()
        case _NPState.ERROR_FLASH: self._tick_error_flash()
    self.refresh()
```

**ACTIVE_IDLE timer:** Upon entering `ACTIVE_IDLE` (morph completion OR glitch
end), call `self._timer.stop(); self._timer = None`. The label is static — no
animation needed. The timer restarts when `glitch()` or `transition_to_idle()`
is called.

`_tick_idle()` calls `self._idle_fx.tick_tui()` and nothing else (render reads
`render_tui` output lazily on next `render()` call). When `_idle_fx` is `None`
(effect `"none"`), `_tick_idle` is a no-op; `render()` returns plain text.

`_tick_glitch()`: increment `_glitch_frame`; corrupt 1–3 random char positions
in `_frame` on frames 1–2; restore originals on frame 3; fully clean + set
state to `ACTIVE_IDLE` + stop timer on frame 4.

`_tick_error_flash()`: increment `_error_frame`; render entire name in error
style on frames 1–2; on frame 3 directly set
`self._state = _NPState.MORPH_TO_IDLE` and call
`self._init_morph(self._active_label, self._target_name)` — do NOT call
`transition_to_idle()` (it re-checks `_last_was_error` and calls
`_set_timer_rate`, neither of which is needed here; timer is already at 20fps).

---

## App integration

**`HermesApp.compose`** — yield `AssistantNameplate` between `OutputPanel` and
the input stack. Config is read from `self._nameplate_*` plain attrs wired
through `cli.py` (same pattern as `self._math_enabled`, `self._stream_effect`,
etc.) — **not** from `self.cli._cfg` inside `compose()` (cli may not be set
yet at compose time).

```python
yield OutputPanel(...)
yield AssistantNameplate(
    id="nameplate",
    name=getattr(self, "_nameplate_name", "Hermes"),
    effects_enabled=getattr(self, "_nameplate_effects", True),
    idle_effect=getattr(self, "_nameplate_idle_effect", "shimmer"),
    morph_speed=getattr(self, "_nameplate_morph_speed", 1.0),
    glitch_enabled=getattr(self, "_nameplate_glitch", True),
)
yield HermesInput(...)
yield HintBar(...)
```

In `cli.py` (same block where `_math_enabled` etc. are set on `HermesApp`):
```python
display = cfg.get("display", {}) if isinstance(cfg, dict) else {}
app._nameplate_effects       = bool(display.get("nameplate_effects", True))
app._nameplate_idle_effect   = str(display.get("nameplate_idle_effect", "shimmer"))
app._nameplate_morph_speed   = float(display.get("nameplate_morph_speed", 1.0))
app._nameplate_glitch        = bool(display.get("nameplate_glitch", True))
app._nameplate_name          = str(display.get("nameplate_name", "Hermes"))
```

**`watch_agent_running`** — extend existing watcher:
```python
try:
    np = self.query_one("#nameplate", AssistantNameplate)
except NoMatches:
    np = None
if np:
    if agent_running:
        np.transition_to_active(label=self.spinner_label or "● thinking")
    else:
        np.transition_to_idle()
```

**`watch_spinner_label`** — extend **existing** watcher at `app.py:1822`
(do not create a duplicate):
```python
try:
    np = self.query_one("#nameplate", AssistantNameplate)
    if spinner_label:
        np.glitch()
        np.set_active_label(f"▸ {spinner_label[:16]}")
except NoMatches:
    pass
```

Note: `_on_tool_complete` is **not used** for nameplate wiring — the
`watch_spinner_label` transition already captures tool-call boundaries.

---

## Config

Under `display` in `DEFAULT_CONFIG`:

```python
"nameplate_effects": True,           # master switch
"nameplate_idle_effect": "shimmer",  # any value from VALID_EFFECTS
"nameplate_morph_speed": 1.0,        # multiplier for transition speed
"nameplate_glitch": True,            # glitch on tool-call transitions
"nameplate_name": "Hermes",          # text to display
```

`nameplate_idle_effect` accepts any string in `VALID_EFFECTS` from
`hermes_cli/stream_effects.py`. Invalid value → fall back to `"shimmer"` with
a logged warning.

When `nameplate_effects: False`: no timer started regardless of
`nameplate_idle_effect`; `render()` returns plain `Text(self._target_name)`.
The `nameplate_idle_effect: "none"` setting separately disables the idle
animation while keeping decrypt/morph/glitch effects active.

---

## CSS variables

Declared in `hermes.tcss`. **Gotcha:** TCSS parses `$var-name` refs at parse
time — new vars MUST be declared in the `.tcss` file. Also, Textual TCSS does
**not** support variable-in-variable declarations (`$a: $b` is invalid). All
new variable values must be literal colours.

```css
/* In hermes.tcss: */
AssistantNameplate {
    height: 1;
    width: 1fr;
    padding: 0 1;
    background: transparent;
}

$nameplate-idle-color: #888888;
$nameplate-active-color: #7b68ee;   /* medium slate blue — close to default $accent */
$nameplate-decrypt-color: #00ff41;  /* classic Matrix green */
```

`nameplate-error-color` reuses existing `$error` — no new declaration needed.

Add to `COMPONENT_VAR_DEFAULTS` in `perf.py` / theme manager so skins can
override them:
```python
"nameplate-idle-color": "#888888",
"nameplate-active-color": "#7b68ee",
"nameplate-decrypt-color": "#00ff41",
```

At `on_mount`, resolve hex values via `get_css_variables()` (already in data
model above).

---

## File scope

| File | Change |
|------|--------|
| `hermes_cli/tui/widgets.py` | Add `AssistantNameplate`, `_NPChar`, `_NPState` |
| `hermes_cli/tui/app.py` | Yield `AssistantNameplate`; extend `watch_agent_running` + `watch_spinner_label` (existing at line 1822) |
| `hermes_cli/tui/hermes.tcss` | Add `AssistantNameplate` CSS block + `$nameplate-*` var declarations |
| `hermes_cli/config.py` | Add `display.nameplate_*` config keys |
| `cli.py` | Set `app._nameplate_*` plain attrs from `display` config (same block as `_math_enabled` etc.) |
| `tests/tui/test_nameplate.py` | New — ~39 tests |

---

## Tests (~39)

State machine:
1. `test_initial_state_is_startup`
2. `test_startup_completes_to_idle_after_ticks`
3. `test_transition_to_active_changes_state`
4. `test_transition_to_idle_from_active_changes_state`
5. `test_glitch_returns_to_active_idle_and_stops_timer`
6. `test_glitch_noop_during_morph_to_active`
7. `test_transition_to_active_during_morph_to_idle_snaps`
8. `test_transition_to_idle_during_morph_to_active_snaps`

Decrypt reveal:
9. `test_decrypt_chars_cycle_before_lock`
10. `test_decrypt_locks_left_to_right`
11. `test_decrypt_final_frame_matches_target`
12. `test_decrypt_completes_within_max_ticks`
    — max ticks upper bound: `base_delay + (len-1)*step + jitter_max`
      = `2 + (6-1)*2 + 1 = 13`; test asserts completion by tick 15 (buffer)

Idle stream effect:
13. `test_idle_uses_stream_effect_render_tui`
14. `test_idle_effect_none_returns_plain_text`
15. `test_idle_effect_configurable_from_valid_effects`
16. `test_idle_invalid_effect_falls_back_to_shimmer`
17. `test_make_stream_effect_called_with_stream_effect_key`
    — verify `make_stream_effect({"stream_effect": name})` not `{"name": name}`

Morph:
18. `test_morph_to_active_frame_count`
19. `test_morph_to_active_final_matches_active_label`
20. `test_morph_to_idle_final_matches_target_name`
21. `test_morph_respects_speed_multiplier`
22. `test_set_active_label_during_morph_to_active_updates_target`
    — calling `set_active_label()` mid-morph updates `_active_label`; morph
      completes to new label

Glitch:
23. `test_glitch_corrupts_some_chars`
24. `test_glitch_resolves_after_4_ticks`
25. `test_glitch_noop_when_not_active_idle`

Error flash:
26. `test_error_flash_enters_error_flash_state`
27. `test_error_flash_applies_error_style_for_2_frames`
28. `test_error_flash_transitions_to_morph_to_idle_after_2_frames`
29. `test_no_error_flash_when_mark_error_not_called`

Timer rate:
30. `test_timer_rate_20fps_during_startup`
31. `test_timer_rate_6fps_during_idle`
32. `test_timer_rate_20fps_during_morph`
33. `test_timer_stopped_during_active_idle`

Config:
34. `test_effects_disabled_no_timer_started`
35. `test_nameplate_name_passed_to_widget`
36. `test_active_label_updates_during_active_idle`

App integration:
37. `test_agent_running_true_triggers_transition_to_active`
38. `test_agent_running_false_triggers_transition_to_idle`
39. `test_spinner_label_nonempty_triggers_glitch_and_label`

---

## Acceptance criteria

- On TUI startup: name decrypts from random chars, Matrix-style, in ~0.6s.
- When agent starts: name morphs to active label (e.g. `"● thinking"`).
- While active: each spinner_label change triggers a brief 4-frame glitch.
- When agent stops: name morphs back to `"Hermes"`.
- Idle: stream effect from `nameplate_idle_effect` config (default shimmer),
  rendered via `StreamEffectRenderer.render_tui` with `{"stream_effect": name}`.
- Mid-transition interrupts handled without crash (snap + restart morph).
- ACTIVE_IDLE state stops its timer; glitch and morph restart it as needed.
- `nameplate_effects: False` disables all animation; widget renders as plain text.
- `nameplate_idle_effect: "none"` disables idle animation; other effects still run.
- `nameplate_idle_effect` accepts any `VALID_EFFECTS` value; invalid → shimmer fallback.
- Error flash (2 frames) precedes morph-to-idle when `mark_error()` was called.
- Config wired via `app._nameplate_*` plain attrs set in `cli.py` before `compose()`.
- TCSS vars declared in `hermes.tcss` as literal colours (no variable-in-variable).
- All 39 tests pass. No regressions in existing TUI suite.
