# ThinkingWidget Redesign Spec

**Status:** IMPLEMENTED
**Priority:** P1
**Date:** 2026-04-22
**Branch base:** `feat/textual-migration`
**Depends on:** anim-engines-new (implemented), stream_effects (implemented)

---

## 1. Problem

The current `ThinkingWidget` (`hermes_cli/tui/widgets/message_panel.py:32`)
is a fixed 3-row block: rows 0–1 show a hand-coded drawille 3-strand helix,
row 2 shows `Thinking...` with a 250ms dot cycle. Concrete gaps:

- **Hand-coded helix** duplicates math already in `anim_engines.DnaHelixEngine`
  and friends. The 30+ engines in `_ENGINES` (vortex, neural_pulse,
  kaleidoscope, mandala_bloom, plasma, matrix_rain, …) cannot be reused here.
- **No text effect.** The label is plain dim italic. `stream_effects.py`
  has 13 `StreamEffectRenderer` subclasses none used during waiting — the
  most boring visual moment in the app.
- **Fixed height of 3.** Cannot scale up for extended thinking budget or
  collapse to 1 line in dense layouts.
- **No state semantics.** Long pause and quick one look identical.
- **Abrupt vanish.** `deactivate()` collapses height to 0 the moment the
  first stream chunk arrives — jarring cut rather than graceful transition.
- **Activation/deactivation race already patched** (commit `a356e3be`,
  `_app_io.py:46-70`); redesign must preserve those invariants.

---

## 2. Goals

1. **G1** — ThinkingWidget drives any `_ENGINES` entry as the braille
   animation, not a hand-rolled helix.
2. **G2** — Label row uses a whitelisted `StreamEffectRenderer` that
   produces visible animation on a static string (no streaming tokens needed).
3. **G3** — Five modes (OFF / LINE / COMPACT / DEFAULT / DEEP) with heights
   0 / 1 / 2 / 3 / 5; DEFAULT is byte-identical to current behaviour.
4. **G4** — Four substates (STARTED → WORKING → LONG_WAIT → ABOUT_TO_STREAM)
   with visual cues; `deactivate()` plays a 150ms fade before hiding.
5. **G5** — All 4 existing `activate()` / `deactivate()` call sites work
   without change; new optional args add capability without breaking callers.
6. **G6** — 18 targeted tests pass; no regressions in existing suite.

---

## 3. Non-goals

- Not redesigning `ReasoningPanel`.
- Not changing *when* activate/deactivate is called — first non-None chunk
  still calls `deactivate()` from `_app_io.py`.
- Not building a new animation engine or stream effect.
- No new config file — rides on `hermes.yaml: tui.thinking.*`.
- No `/thinking` slash command (follow-up spec).

---

## 4. Design

### 4.1 Composition

```
ThinkingWidget (height: variable)
  ├── _AnimSurface  height=anim_rows  (Widget, render_line via AnimEngine)
  └── _LabelLine    height=1          (Static, text via StreamEffectRenderer)
```

Both children are optional: `anim_rows=0` when mode=LINE; `_LabelLine`
always present but may be hidden in mode=OFF (widget stays `display: none`).

### 4.2 Render path

**_AnimSurface:**
- Holds one `AnimEngine` instance (from `anim_engines._ENGINES`).
- On each timer tick: increments `params.t` by `dt`, calls
  `engine.next_frame(params)`, splits the returned string into lines, stores
  them; calls `self.refresh()`.
- `render_line(y)` slices the stored frame lines and wraps in `Strip`.

**_LabelLine:**
- Holds one `StreamEffectRenderer` instance created via
  `make_stream_effect({"stream_effect": effect_name}, lock=None)`.
- On each timer tick: calls `effect.tick_tui()` (advances internal state);
  calls `effect.render_tui(label_text, accent_hex, text_hex)` to get a Rich
  `Text`; calls `self.update(text)`.
- `accent_hex` / `text_hex` read from `app.get_css_variables()` at activate
  time and refreshed on theme change.

**Single timer:** One `set_interval(1/tick_hz, _tick)` in `ThinkingWidget`.
`_tick` drives both children and updates `_substate`. No child timers.

### 4.3 ThinkingMode

```python
class ThinkingMode(StrEnum):
    OFF      = "off"      # widget never shows
    LINE     = "line"     # 1 row: label only
    COMPACT  = "compact"  # 2 rows: 1 anim + label
    DEFAULT  = "default"  # 3 rows: 2 anim + label  (matches current height)
    DEEP     = "deep"     # 5 rows: 4 anim + label  (extended thinking)
```

Resolved at `activate()`:
1. Explicit `mode=` arg (extended-thinking caller passes DEEP).
2. `self.app.compact == True` → COMPACT, overrides config default.
3. Config `tui.thinking.mode` (default `default`).

### 4.4 Sizing

| Mode    | Height | Anim rows | Label |
|---------|--------|-----------|-------|
| OFF     | 0      | —         | —     |
| LINE    | 1      | 0         | 1     |
| COMPACT | 2      | 1         | 1     |
| DEFAULT | 3      | 2         | 1     |
| DEEP    | 5      | 4         | 1     |

CSS classes applied by `activate()`:

```tcss
ThinkingWidget { height: 0; display: none; }
ThinkingWidget.--active.--mode-line    { height: 1; display: block; }
ThinkingWidget.--active.--mode-compact { height: 2; display: block; }
ThinkingWidget.--active.--mode-default { height: 3; display: block; }
ThinkingWidget.--active.--mode-deep    { height: 5; display: block; }
```

Canvas width = `self.size.width - 2` (existing scrollbar margin,
`message_panel.py:82`).

### 4.5 Sub-states

| Sub-state         | When                                 | Visual cue                                               |
|-------------------|--------------------------------------|----------------------------------------------------------|
| `STARTED`         | First 500ms after `activate()`       | `flash` effect overrides label for one cycle             |
| `WORKING`         | Default steady state                 | Configured engine + text effect                          |
| `LONG_WAIT`       | After `long_wait_after_s` (8s)       | Effect continues; label text becomes `Thinking… (Ns)`   |
| `ABOUT_TO_STREAM` | Set by `deactivate()` for 150ms fade | Flash burst on label; opacity dims; then widget hides    |

`_substate` is updated inside `_tick` for time-based transitions.
`ABOUT_TO_STREAM` is set directly by `deactivate()` — see §4.6.

### 4.6 Two-phase deactivate

`deactivate()` is the only caller that needs to be async:

```
deactivate() called
  → if _substate == ABOUT_TO_STREAM: return  (already fading, no-op)
  → set _substate = ABOUT_TO_STREAM
  → call_later(0.15, _do_hide)
  (timer fires after 150ms)
  → _do_hide():
      stop timer, remove_class("--active"), remove all mode classes
```

The 150ms fade plays while OutputPanel above it streams its first chunk —
no perceived latency because both happen in parallel on the event loop.

`call_from_thread` is **not** needed: the existing call site in
`_app_io.py:70` already runs via `self.call_from_thread(...)` at the app
level, so by the time `deactivate()` executes it is on the event loop.

### 4.7 Engine whitelist

Not every engine looks good at ≤2 terminal rows of braille. Whitelists use
exact `_ENGINES` dict keys:

**Small modes (LINE / COMPACT / DEFAULT — ≤2 anim rows):**
`dna`, `rotating`, `classic`, `morph`, `thick`, `wave`,
`lissajous_weave`, `aurora_ribbon`, `rope_braid`, `perlin_flow`,
`wave_function`

**DEEP mode adds (4 anim rows):**
`vortex`, `kaleidoscope`, `neural_pulse`, `mandala_bloom`, `plasma`,
`matrix_rain`, `wireframe_cube`, `torus_3d`, `sierpinski`,
`flock_swarm`, `strange_attractor`, `hyperspace`, `fluid_field`,
`conway_life`

Non-whitelisted engine for a small mode → fall back to `dna` + debug log.

### 4.8 Text effect whitelist

Must work on a **static** string — effect must produce visible per-tick
animation via `tick_tui()` OR via `time.monotonic()` in `render_tui`.
`shimmer` is excluded because its `_pos` advances only via
`_register_terminal()` (token arrival); called on a static label it freezes.

Valid for static use (verified against source):

| Key          | Mechanism                          |
|--------------|------------------------------------|
| `breathe`    | `time.monotonic()` in `render_tui` |
| `glow_settle`| `tick_tui()` overridden            |
| `cosmic`     | `tick_tui()` overridden            |
| `nier`       | `tick_tui()` overridden            |
| `flash`      | `tick_tui()` overridden            |

**Default: `breathe`** (smooth sinusoidal pulse, works immediately on static
text, no external state required).

Non-whitelisted effect → fall back to `breathe` + debug log.

### 4.9 Effect instantiation

Effects are instantiated via the existing factory:

```python
from hermes_cli.stream_effects import make_stream_effect
effect = make_stream_effect({"stream_effect": effect_name}, lock=None)
```

`make_stream_effect` reads `cfg["stream_effect"]`, looks up `_EFFECT_MAP`,
and returns the instance. Pass `{"stream_effect": "breathe"}` for the
default.

### 4.10 Engine on_mount hook

After creating the `AnimEngine` instance, check:

```python
if hasattr(engine, "on_mount"):
    engine.on_mount(overlay_compat_shim)
```

`overlay_compat_shim` is a minimal object with `.app` property. Most
engines don't implement `on_mount`; the hasattr guard is the existing
convention from `DrawilleOverlay`.

---

## 5. Design Decisions

| Decision | Chosen | Rejected | Reason |
|---|---|---|---|
| Render label via `render_tui` + `tick_tui` | ✓ | `render(text, t)` (non-existent) | Actual StreamEffectRenderer API; `t` param does not exist |
| Default effect = `breathe` | ✓ | `shimmer` | Shimmer advances via `_register_terminal` (token-based), freezes on static text |
| Single timer in parent | ✓ | One timer per child | Avoids double-refresh; easier orphan cleanup |
| Two-phase deactivate via `call_later` | ✓ | Immediate | Eliminates jarring cut; 150ms is imperceptible alongside parallel stream |
| DEEP mode = 5 rows | ✓ | 4 rows | 5 rows = 4 anim + 1 label; gives more visual height for complex engines |

---

## 6. Configuration

Read at first `activate()`, cached:

```yaml
# hermes.yaml
tui:
  thinking:
    mode: default          # off | line | compact | default | deep
    engine: dna            # any whitelisted _ENGINES key
    effect: breathe        # any whitelisted _EFFECT_MAP key (static-safe only)
    tick_hz: 12            # animation frame rate
    long_wait_after_s: 8.0 # seconds before LONG_WAIT substate
    show_elapsed: true     # show "(Ns)" suffix in LONG_WAIT
```

No new config file — lives in existing `hermes.yaml`.

---

## 7. Files Changed

**New:**
- `hermes_cli/tui/widgets/thinking.py` — `ThinkingMode`, `_AnimSurface`,
  `_LabelLine`, `ThinkingWidget`
- `tests/tui/test_thinking_widget_v2.py` — 18 tests

**Modified:**
- `hermes_cli/tui/widgets/message_panel.py` — remove `ThinkingWidget` class
  body; add re-import shim during transition, then delete after tests pass
- `hermes_cli/tui/widgets/__init__.py` — re-export `ThinkingWidget` from
  `thinking.py`

**Unchanged (existing call sites — no edits needed):**
- `hermes_cli/tui/app.py`
- `hermes_cli/tui/_app_io.py`
- `hermes_cli/tui/_app_key_handler.py`

---

## 8. Implementation Plan

**Step 0 — Config scaffolding**
Add `tui.thinking.*` keys with defaults to `hermes.yaml`. No code reads
them yet; establishes the YAML shape.

**Step 1 — `thinking.py` skeleton**
Create `hermes_cli/tui/widgets/thinking.py` with `ThinkingMode` enum and
empty `_AnimSurface`, `_LabelLine`, `ThinkingWidget` class stubs. Export
`ThinkingWidget` from `widgets/__init__.py`. Run import smoke test.

**Step 2 — `_AnimSurface`**
Implement `_AnimSurface`: engine instantiation from `_ENGINES`, `AnimParams`
construction, `render_line()`, `_tick_anim()` (called from parent timer).
Whitelist validation with `dna` fallback.

**Step 3 — `_LabelLine`**
Implement `_LabelLine`: effect instantiation via `make_stream_effect`,
`tick_tui()` + `render_tui()` call on each tick, `update()` with Rich `Text`.
Whitelist validation with `breathe` fallback.

**Step 4 — `ThinkingWidget` composition**
Wire `activate()`, `deactivate()`, `set_mode()`, `elapsed_s()`. Single
`set_interval` timer driving both children. Mode → CSS class mapping.
`compact` reactive integration.

**Step 5 — Sub-states**
Add `_substate` tracking: `STARTED` → `WORKING` timing, `LONG_WAIT` elapsed
label suffix, `ABOUT_TO_STREAM` two-phase deactivate via `call_later`.

**Step 6 — Migration**
Replace `ThinkingWidget` body in `message_panel.py` with re-import; verify
all 4 call sites still work. Then delete re-import shim after test pass.

**Step 7 — Tests**
Write `tests/tui/test_thinking_widget_v2.py` (18 tests). Run targeted:
`pytest tests/tui/test_thinking_widget_v2.py`.

---

## 9. State Changes

N/A — `ThinkingWidget` is a pure TUI widget; no `OrchestratorState` fields
are added or modified.

---

## 10. Capabilities Required

N/A — no profile gating; widget is always active when TUI is running.
`drawille` import failure is handled gracefully (engine skips braille,
label still animates).

---

## 11. Cost Impact

No token overhead — this is a purely visual widget. No LLM calls involved.
CPU overhead: engine `next_frame()` at 12 Hz over 2–4 braille rows is
negligible (benchmarked at full-screen 30+ FPS for DrawilleOverlay).

---

## 12. Error Conditions

| Condition | Handling |
|---|---|
| `drawille` not installed | `_AnimSurface` renders blank rows; `_LabelLine` still animates; no exception |
| Engine key not in `_ENGINES` | Fallback to `dna` + `logger.debug` |
| Effect key not in `_EFFECT_MAP` / not static-safe | Fallback to `breathe` + `logger.debug` |
| Engine `next_frame()` raises | Log exception; `_AnimSurface` renders blank frame; does not crash widget |
| `deactivate()` called while already fading | No-op; `_substate == ABOUT_TO_STREAM` guard |
| `activate()` called while already active | No-op; preserves current timer (existing contract) |
| `call_later` fires after widget is unmounted | Guard: `if not self.is_attached: return` in `_do_hide` |

---

## 13. Determinism Impact

None — widget is animation only. Deterministic mode (`HERMES_DETERMINISTIC`)
should force `mode=OFF` so CI/test output is stable. Add check in
`activate()`:

```python
if os.environ.get("HERMES_DETERMINISTIC"):
    return  # stay hidden
```

---

## 14. Backward Compatibility

All 4 existing call sites unchanged:

| Call site | File | Action |
|---|---|---|
| `activate()` | `_app_key_handler.py:543,553` | Works — no-arg still defaults to DEFAULT |
| `deactivate()` | `_app_io.py:70` | Works — now async 150ms fade, call_from_thread wrapper already in place |
| `yield ThinkingWidget(id="thinking")` | `widgets/__init__.py:310` | Unchanged |
| `mount(ump, before=ThinkingWidget)` | `app.py:1067` / `__init__.py:333` | Unchanged |

Migration path: re-import shim in `message_panel.py` for 1 commit, deleted
in same PR once tests pass.

No config migration — all new `tui.thinking.*` keys have defaults baked in.

---

## 15. Test Plan

File: `tests/tui/test_thinking_widget_v2.py` (18 tests)

| #   | Test                                                                                  |
|-----|---------------------------------------------------------------------------------------|
| T1  | `activate()` no args → height 3, mode DEFAULT, two anim rows + label                  |
| T2  | `activate(mode=LINE)` → height 1, no anim rows, label present                         |
| T3  | `activate(mode=DEEP)` → height 5, four anim rows                                      |
| T4  | `activate(mode=OFF)` → widget stays hidden, no timer started                          |
| T5  | `app.compact=True` → activate uses COMPACT even when config default is DEFAULT        |
| T6  | Non-whitelisted engine for COMPACT → falls back to `dna`, no exception                |
| T7  | Non-whitelisted effect → falls back to `breathe`, no exception                        |
| T8  | Substate STARTED → WORKING after 500ms                                                 |
| T9  | LONG_WAIT after `long_wait_after_s` → label shows `(Ns)` suffix                       |
| T10 | `deactivate()` sets ABOUT_TO_STREAM; widget hides after ~150ms, not immediately        |
| T11 | `deactivate()` while already ABOUT_TO_STREAM → no-op (no double timer)                |
| T12 | `activate()` while already active → no-op (existing contract preserved)               |
| T13 | Width change causes `_AnimSurface` to rebuild params with new width                   |
| T14 | `set_mode(DEEP)` while active → CSS class updates, height changes                     |
| T15 | First non-None stream chunk in `_app_io` still calls `deactivate()` (regression)      |
| T16 | `elapsed_s()` returns 0.0 when inactive; monotonic > 0 when active                    |
| T17 | `_LabelLine` text single-line; wide chars clip at `width-2` (cell-width safe)         |
| T18 | Engine `on_mount` hook is called when the engine defines it                            |

---

## 16. Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| `breathe` default feels too subtle vs old `Thinking...` dots | Low | Low | User can change to `nier`/`flash` via config; default is deliberately calm |
| 150ms ABOUT_TO_STREAM delay adds visual noise | Low | Low | Short enough to be imperceptible at typing speed |
| Engine whitelist drifts as new engines land | Medium | Low | `_WHITELIST_SMALL` / `_WHITELIST_DEEP` constants in `thinking.py`; spec for new engines references file |
| `_app_io` call_from_thread → deactivate → call_later ordering | Low | High | `call_from_thread` already schedules on event loop; `call_later` runs after current message processed; ordering is deterministic |
| `drawille` absent breaks label animation | None | None | AnimSurface blanks out; LabelLine unaffected; already tested in existing suite |

---

## 17. Interaction with Other Specs

**Depends on (already implemented):**
- `anim-engines-new` — `WireframeCubeEngine`, `SierpinskiEngine`, etc. in DEEP whitelist
- `stream_effects.py` — `StreamEffectRenderer`, `make_stream_effect`, `BreatheEffect`, etc.

**Depended on by:**
- Future `/thinking` slash-command spec (not written yet) — will consume `ThinkingWidget.set_mode()` and config keys

---

## 18. Open Questions

- **Q1.** Should DEEP mode auto-activate when extended-thinking budget is
  non-zero, or stay manual? *Proposal: auto-activate; user opted in.*
- **Q2.** Carousel mode (cycle engines every N seconds)?
  *Proposal: defer; one engine per session is enough.*
