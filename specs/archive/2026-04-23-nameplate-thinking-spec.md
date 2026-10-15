# Nameplate & ThinkingWidget Lifecycle Spec

**Date:** 2026-04-23  
**Source audit:** `2026-04-23-startup-idle-states-audit.md` Themes C, D, E, F, G  
**Findings addressed:** C-1 through C-6, D-1 through D-7, E-2, E-3, F-2, G-1  
**Status:** IMPLEMENTED

---

## Summary

Two systems that should work together to signal "agent is thinking" are currently fighting each other: `AssistantNameplate` is hidden the moment `ThinkingWidget` activates (finding C-1 — Critical). The ThinkingWidget's long-wait escalation is also flat (D-1 — High), its fade-out is invisible (D-3 — Medium), and it causes layout shift at stream start (D-4 — High). This spec fixes all of them in phases ordered by severity.

Phases 1–3 are CSS/TCSS-only or trivial logic (< 10 lines). Phases 4–6 are medium-complexity. Phase 7 (engine whitelist + reduced-motion) is self-contained config/data work.

---

## Phase 1 — Unhide nameplate during thinking (C-1) [Critical]

**Problem:** `hermes.tcss:647` hides `AssistantNameplate` exactly when the active pulse shimmer is designed to play:

```css
HermesApp.thinking-active AssistantNameplate { display: none; }
```

The nameplate timer keeps ticking on a hidden widget. The companion rule at `hermes.tcss:642` also hides it in compact mode — that one is intentional (space-saving) and must be kept.

**Fix:** Delete only the `thinking-active` rule at L647. The `density-compact` rule at L642 is untouched.

```css
/* REMOVE this rule from hermes.tcss:647 */
HermesApp.thinking-active AssistantNameplate { display: none; }

/* KEEP this rule at hermes.tcss:642 — compact mode hides it intentionally */
/* HermesApp.density-compact AssistantNameplate { display: none; } */
```

No Python changes. No new CSS vars.

**Tests:**
- `T-NTS-01` — With `thinking-active` class on app (but NOT `density-compact`), `AssistantNameplate` does NOT have `display: none`.
- `T-NTS-02` — CSS rule `HermesApp.thinking-active AssistantNameplate { display: none; }` is absent from `hermes.tcss` (grep test). The `density-compact` variant is still present.

---

## Phase 2 — Nameplate colors from theme (C-2, C-5)

**Problem C-2:** Idle color is hardcoded `#888888` via module-level constant `_NP_IDLE_COLOR = Style.parse("#888888")` at `widgets/__init__.py:613`. Used in at least 5 places: `render()` (L784), `_tick_startup` (L829), `_tick_morph` (L849), `_init_morph` (L933), and one additional usage (L944). Reads as "disabled" on themed terminals.

**Problem C-5:** Active color is hardcoded `_NP_ACTIVE_COLOR = Style.parse("bold #7b68ee")` at `widgets/__init__.py:614` — a module-level constant, NOT derived from any CSS var at runtime. The `$nameplate-active-color: #7b68ee` declaration in `hermes.tcss:894` is effectively dead code since no Python reads it. Skin authors who change `$accent` see no change in the nameplate.

**Fix C-5 — `widgets/__init__.py:697` (`on_mount`):** Compute `_active_style` from the live accent hex at mount time. The `_accent_hex` field is already populated in `on_mount` before this point:

```python
# In AssistantNameplate.on_mount (widgets/__init__.py:697):
# After self._accent_hex is set:
self._active_style = Style.parse(f"bold {self._accent_hex}")
```

Replace **all usages** of `_NP_ACTIVE_COLOR` in instance methods with `self._active_style`. There are 5 usages: L849, L884, L889 (all three in `_tick_morph`/`_tick_glitch`), L933, L944. Example for the `_tick_glitch` usages:

```python
# widgets/__init__.py:884, 889 — _tick_glitch():
ch.style = self._active_style  # was: _NP_ACTIVE_COLOR
```

**Fix C-2 — `widgets/__init__.py:697` (`on_mount`):** Compute `_idle_color_hex` as a 25% accent tint, immediately after `_active_style`:

```python
# In AssistantNameplate.on_mount (widgets/__init__.py:697):
self._active_style = Style.parse(f"bold {self._accent_hex}")
self._idle_color_hex: str = _lerp_hex(
    self._text_hex,   # base text color from $foreground CSS var
    self._accent_hex,
    0.25,
)
```

Replace **all 5 usages** of `_NP_IDLE_COLOR` in instance methods with `Style.parse(self._idle_color_hex)`:

```python
# widgets/__init__.py:784 — render(), IDLE branch:
return Text(self._target_name, style=Style.parse(self._idle_color_hex))

# widgets/__init__.py:829 — _tick_startup():
ch.style = Style.parse(self._idle_color_hex)

# widgets/__init__.py:849 — _tick_morph():
dst_style = self._active_style if self._state == _NPState.MORPH_TO_ACTIVE else Style.parse(self._idle_color_hex)

# widgets/__init__.py:933 — _init_morph():
style = self._active_style if self._state == _NPState.MORPH_TO_ACTIVE else Style.parse(self._idle_color_hex)

# widgets/__init__.py:944:
style = self._active_style if active_style else Style.parse(self._idle_color_hex)
```

`_NP_IDLE_COLOR` and `_NP_ACTIVE_COLOR` module constants can remain as fallbacks for unmounted instances — do not delete them.

**Note on `$nameplate-idle-color` TCSS var:** The `$nameplate-idle-color: #888888` declaration at `hermes.tcss:893` is now dead code (no Python reads it). Leave it in place as a documentation hint for skin authors — do NOT remove it, to avoid confusing skin maintainers who may expect to tune it. Add a TCSS comment noting it's not runtime-read.

**Note on `$nameplate-active-color` TCSS var:** The `$nameplate-active-color: #7b68ee` declaration at `hermes.tcss:894` is similarly dead code. Leave in place with same rationale.

**Tests:**
- `T-NTS-03` — After `on_mount`, `_idle_color_hex` contains an accent-tinted color (not pure `#888888`) when skin has a non-grey accent.
- `T-NTS-04` — After `on_mount`, `_active_style` contains bold + the accent hex (not hardcoded `#7b68ee`).
- `T-NTS-05` — `render()` in IDLE state uses `_idle_color_hex`, not the literal `#888888` constant.

---

## Phase 3 — Shimmer wave fix (C-3) + glitch phase reset (C-4) + resize refresh (C-6)

### C-3 — Wave offset & speed

**Problem:** `i * 0.55 rad` phase offset for a 6-char name spans only 2.75 rad — the wave never fully traverses the name. `_active_phase += 0.18` gives a ~2.9 s cycle, too slow.

**Fix** in `_tick_active_idle` (`widgets/__init__.py:845-846`) and `_render_active_pulse` (`widgets/__init__.py:794-801`):

```python
# _tick_active_idle (widgets/__init__.py:845-846):
def _tick_active_idle(self) -> None:
    self._active_phase += 0.28  # was 0.18; ~1.8 s full cycle

# _render_active_pulse (widgets/__init__.py:794-801):
def _render_active_pulse(self) -> Text:
    t = Text()
    n = max(3, len(self._frame))
    offset = math.pi / n  # spans exactly π across the name regardless of length
    for i, ch in enumerate(self._frame):
        wave = (math.sin(self._active_phase - i * offset) + 1.0) / 2.0
        color = _lerp_hex(self._active_dim_hex, self._accent_hex, wave)
        t.append(ch.target, style=Style.parse(f"bold {color}"))
    return t
```

### C-4 — Glitch phase reset

**Problem:** `_tick_glitch` transitions to `ACTIVE_IDLE` without resetting `_active_phase`, causing a wave position jump.

**Fix** in `_tick_glitch` — insert the reset inside the `else:` branch at `widgets/__init__.py:889` (the branch that fires the ACTIVE_IDLE transition), immediately before the state assignment:

```python
# widgets/__init__.py — inside _tick_glitch, inside the else: branch at ~L889:
self._active_phase = 0.0  # reset so wave restarts cleanly from glitch
self._state = _NPState.ACTIVE_IDLE
self._set_timer_rate(12)
```

### C-6 — Resize refresh

**Problem:** `on_resize` updates `_canvas_width` but never calls `self.refresh()`.

**Fix** in `on_resize` (`widgets/__init__.py:726-731`):

```python
def on_resize(self, event) -> None:
    new_w = event.size.width
    # ... existing hysteresis check ...
    if abs(new_w - self._canvas_width) > HYSTERESIS * 2:
        self._canvas_width = new_w
        self.refresh()   # ← add this
```

**Tests:**
- `T-NTS-06` — `_render_active_pulse` for a 6-char name uses offset `π/6`; for a 3-char name uses `π/3`.
- `T-NTS-07` — `_tick_active_idle` increments `_active_phase` by `0.28`.
- `T-NTS-08` — After `_tick_glitch` transitions to `ACTIVE_IDLE`, `_active_phase == 0.0`.
- `T-NTS-09` — `on_resize` with width change > hysteresis calls `self.refresh()`.

---

## Phase 4 — ThinkingWidget config pre-warm (D-7)

**Problem:** `_load_config()` reads YAML from disk on first `activate()` — on the UI thread, synchronously.

**Fix:** Call `self._load_config()` from `on_mount` so the disk read happens during app startup, not at first keystroke.

```python
# thinking.py — add to ThinkingWidget:
def on_mount(self) -> None:
    self._load_config()
```

One-line change. `_load_config` is idempotent (guarded by `_cfg_loaded`).

**Tests:**
- `T-NTS-10` — `on_mount` calls `_load_config`. (`_cfg_loaded` is True after `on_mount`.)
- `T-NTS-11` — A second `activate()` call after `on_mount` does not call `read_raw_config` again.

---

## Phase 5 — LONG_WAIT label escalation (D-1)

**Problem:** After 8 s the label shows `Thinking… (Ns)` indefinitely with no escalation at 30/60/120 s.

**Fix** in `_tick` (`thinking.py:455-460`):

```python
if self._substate == "LONG_WAIT" and self._cfg_show_elapsed:
    n = int(elapsed)
    if elapsed >= 120:
        prefix = "Working hard"
    elif elapsed >= 60:
        prefix = "Still thinking"
    elif elapsed >= 30:
        prefix = "Thinking deeply"
    else:
        prefix = "Thinking"
    label_text = f"{prefix}… ({n}s)"
else:
    label_text = self._base_label
```

**Thresholds** are not test-locked (existing T9 only asserts `(Ns)` substring — still passes at any prefix).

**Tests:**
- `T-NTS-12` — At elapsed=5s, label = `"Thinking… (5s)"`.
- `T-NTS-13` — At elapsed=35s, label = `"Thinking deeply… (35s)"`.
- `T-NTS-14` — At elapsed=65s, label = `"Still thinking… (65s)"`.
- `T-NTS-15` — At elapsed=130s, label = `"Working hard… (130s)"`.
- `T-NTS-16` — *(see Phase 7 T-NTS-26 — tests the D-6 deterministic path implemented there)*

---

## Phase 6 — Flash effect swap + fade-out + layout reserve (D-2, D-3, D-4)

### D-2 — Fix misleading STARTED effect

The comment at `thinking.py:467` says "STARTED: use flash effect for first cycle" but the code never actually creates `_label_line` with the flash effect — it uses `resolved_effect` from the start. Fix the code, not just the comment.

**Fix — `activate()` (`thinking.py:371`):** Create `_label_line` with `effect="flash"` for the STARTED phase. Also persist `resolved_effect` as `self._resolved_effect` (a new instance attribute) so `_tick` can access it at the STARTED→WORKING transition without capturing a local variable across method boundaries:

```python
# thinking.py:357 — after resolved_effect is determined, add:
self._resolved_effect: str = resolved_effect

# thinking.py:371 — create label with flash for STARTED phase:
self._label_line = _LabelLine("flash", id="thinking-label")
# Note: _LabelLine is defined earlier in thinking.py — no import needed
```

**Fix — `_tick()` (`thinking.py:450-451`):** On STARTED→WORKING transition, swap `_label_line`'s effect to the configured one using `self._resolved_effect` and the lock already stored on `_label_line` (from Phase 8 E-3):

```python
# thinking.py:450-451 — on STARTED→WORKING transition:
if self._substate == "STARTED" and elapsed >= 0.5:
    self._substate = "WORKING"
    if self._label_line is not None:
        try:
            from hermes_cli.stream_effects import make_stream_effect
            self._label_line._effect = make_stream_effect(
                {"stream_effect": self._resolved_effect},
                lock=self._label_line._lock,   # use the label's lock, not None
            )
        except Exception:
            pass
```

`make_stream_effect` lives in `hermes_cli/stream_effects.py` — correct import, not circular.

### D-3 — Visible fade via CSS opacity

**Problem:** `deactivate()` sets `_substate = "ABOUT_TO_STREAM"` but the widget renders identically for 150 ms before `_do_hide` snaps it off.

**Fix:** Add `--fading` CSS class on `deactivate()` and a TCSS rule:

```python
# thinking.py:388 — deactivate():
def deactivate(self) -> None:
    if self._substate == "ABOUT_TO_STREAM":
        return
    self._substate = "ABOUT_TO_STREAM"
    self.add_class("--fading")          # ← add
    self.set_timer(0.15, self._do_hide)
```

```python
# thinking.py:395 — _do_hide():
def _do_hide(self) -> None:
    if not self.is_attached:
        return
    ...
    self.remove_class("--active", "--fading", *_ALL_MODE_CLASSES)   # include --fading
    ...
```

```css
/* hermes.tcss — ThinkingWidget section */
ThinkingWidget.--active {
    opacity: 1;    /* declares start state so transition has a known value to animate from */
}
ThinkingWidget.--fading {
    opacity: 0.0;
    transition: opacity 150ms in_out_cubic;
}
```

The `opacity: 1` on `--active` is required: Textual 8.x CSS transitions only fire when animating between two *declared* values. Without it, adding `--fading` snaps to `opacity: 0` without animating. `ThinkingWidget.--active` already exists in `hermes.tcss` — add `opacity: 1` to it.

### D-4 — Layout reserve row

**Problem:** `_do_hide` stops timers, nulls `_anim_surface`/`_label_line`, removes CSS classes, and sets `display: none` in one paint. `LiveLineWidget` jumps up; first stream token appears in the vacated space.

**Fix:** Hold a 1-row spacer for the duration of the first stream chunk. After `_do_hide` completes its teardown, set `--reserved` class and substate instead of collapsing immediately:

```python
# thinking.py — _do_hide(), after timer stop + class removal + _anim_surface/_label_line = None:
self._substate = "--reserved"
self.add_class("--reserved")   # ← must add class so CSS rule activates
# Do NOT set display:none yet — keep 1 row reserved.
# The reserve is cleared when the first live-line token arrives.
```

```css
/* hermes.tcss */
ThinkingWidget.--reserved {
    height: 1;
    display: block;
    opacity: 0;
}
```

Wire the reserve clearance: in `OutputPanel.flush_live` or `LiveLineWidget.feed_partial` (the first-chunk path), after mounting the live line, query `ThinkingWidget` and call `clear_reserve()`:

```python
# thinking.py — new method:
def clear_reserve(self) -> None:
    """Called by output system on first streamed chunk to collapse the held row."""
    if self._substate == "--reserved":
        self.remove_class("--reserved")
        self._substate = None
        # Now truly hidden — height collapses to 0 via DEFAULT_CSS
```

The call site in the output/live-line path. `ThinkingWidget` is a direct child of `OutputPanel`, so use the narrower scope:

```python
# In OutputPanel first-chunk path (consistent with existing deactivate call at __init__.py:385):
try:
    tw = self.query_one(ThinkingWidget)
    tw.clear_reserve()
except Exception:
    pass
```

**Tests:**
- `T-NTS-17` — `activate()` creates `_label_line` with `effect="flash"`; `_tick` at 0.6 s swaps effect to `self._resolved_effect`.
- `T-NTS-18` — `deactivate()` adds `--fading` CSS class; `_do_hide` removes it.
- `T-NTS-19` — `ThinkingWidget.--fading` rule present in hermes.tcss (grep).
- `T-NTS-20` — After `_do_hide()`, `has_class("--reserved")` is True, `_anim_surface is None`, `_label_line is None`, and `_substate == "--reserved"`.
- `T-NTS-21` — After `clear_reserve()`, `_substate is None` and `--reserved` class absent.
- `T-NTS-22` — `clear_reserve()` is a no-op when `_substate != "--reserved"`.

---

## Phase 7 — Narrow-terminal demotion + engine whitelist split + reduced motion (D-5, D-6, F-2, G-1)

### F-2 — Narrow-terminal auto-demotion + G-1 reduced-motion (combined `_resolve_mode`)

The canonical final body of `_resolve_mode` (`thinking.py:291`) incorporates both F-2 (width demotion) and G-1 (reduced-motion guard). Show as one block to avoid implementation confusion:

```python
def _resolve_mode(self, explicit: ThinkingMode | None) -> ThinkingMode:
    if explicit is not None:
        return explicit
    try:
        # Reduced motion: always use LINE to skip all animation
        if self.app.has_class("reduced-motion"):
            return ThinkingMode.LINE
        if getattr(self.app, "compact", False):
            return ThinkingMode.COMPACT
        # Auto-demote on narrow terminals regardless of user config
        w = self.app.size.width
        if w > 0 and w < 70:
            return ThinkingMode.LINE
        if w > 0 and w < 100:
            return ThinkingMode.COMPACT
    except Exception:
        pass
    self._load_config()
    try:
        return ThinkingMode(self._cfg_mode)
    except ValueError:
        return ThinkingMode.DEFAULT
```

### D-5 — Engine whitelist split

**Note:** Before aliasing `_WHITELIST_DEEP`, grep for external callers with `grep -rn "_WHITELIST_DEEP" hermes_cli/` to confirm only `thinking.py` itself references it. If any external caller exists, add the alias WITHOUT removing the original name.

**Fix** in `thinking.py:31-42` — add two new frozensets and alias:

```python
# Replace _WHITELIST_DEEP with:
_WHITELIST_DEEP_AMBIENT: frozenset[str] = _WHITELIST_SMALL | frozenset({
    "neural_pulse", "mandala_bloom", "fluid_field", "conway_life",
})

_WHITELIST_DEEP_INTENSE: frozenset[str] = _WHITELIST_DEEP_AMBIENT | frozenset({
    "vortex", "kaleidoscope", "plasma", "matrix_rain", "wireframe_cube",
    "torus_3d", "sierpinski", "flock_swarm", "strange_attractor",
    "hyperspace",
})

# Alias for backward compat — remove after confirming no external callers:
_WHITELIST_DEEP = _WHITELIST_DEEP_AMBIENT
```

Update `_resolve_engine` (`thinking.py:308`):

```python
self._load_config()
allow_intense = bool(self._cfg_allow_intense)  # new config key — see below
if mode == ThinkingMode.DEEP:
    whitelist = _WHITELIST_DEEP_INTENSE if allow_intense else _WHITELIST_DEEP_AMBIENT
else:
    whitelist = _WHITELIST_SMALL
```

Add `_cfg_allow_intense: bool = False` to class attrs. Read from `tui.thinking.allow_intense` in `_load_config`.

### D-6 — Deterministic fallback with visible state

**Fix** in `activate()` (`thinking.py:346-347`):

```python
# Replace:
if os.environ.get("HERMES_DETERMINISTIC"):
    return

# With:
if os.environ.get("HERMES_DETERMINISTIC"):
    # Show a static LINE-mode indicator so class-based observers work.
    self.add_class("--active", "--mode-line")
    self.app.add_class("thinking-active")
    self._substate = "WORKING"
    self._activate_time = time.monotonic()
    if self._label_line is None:
        # _LabelLine is defined earlier in this file — no import needed
        self._label_line = _LabelLine("breathe", id="thinking-label")
        self.mount(self._label_line)
        self._label_line.update_static("Thinking…")  # see below
    return  # no timer started — deterministic
```

Add `update_static(text: str)` to `_LabelLine` — calls `self.update(RichText(text))` without starting the tick, used only in deterministic mode:

```python
# _LabelLine — new method:
def update_static(self, text: str) -> None:
    from rich.text import Text as RichText
    self.update(RichText(text))
```

### G-1 — Reduced motion

The `cli.py` portion of G-1 is handled in Spec 1 Phase 4. This phase covers ThinkingWidget and AssistantNameplate.

**How the `reduced-motion` class gets set:** `HermesApp.on_mount` in `hermes_cli/tui/app.py` already adds `reduced-motion` when `HERMES_REDUCED_MOTION` env var is set. It does NOT yet read `tui.reduced_motion` from config. Add that read to `HermesApp.on_mount`:

```python
# hermes_cli/tui/app.py — HermesApp.on_mount, after the HERMES_REDUCED_MOTION env var check:
try:
    from hermes_cli.config import read_raw_config
    if read_raw_config().get("tui", {}).get("reduced_motion"):
        self.add_class("reduced-motion")
except Exception:
    pass
```

**Fix in `_resolve_mode`** — already incorporated in the canonical body above (F-2 + G-1 combined block). No separate edit needed.

**Fix in `_tick_active_idle` (`widgets/__init__.py:845-846`)** — guard at top:

```python
def _tick_active_idle(self) -> None:
    if self.app.has_class("reduced-motion"):
        return   # static nameplate in reduced-motion mode
    self._active_phase += 0.28
    self.refresh()
```

**Tests (Phase 7):**
- `T-NTS-23` — At width=60, `_resolve_mode(None)` returns `ThinkingMode.LINE`.
- `T-NTS-24` — At width=85, `_resolve_mode(None)` returns `ThinkingMode.COMPACT`.
- `T-NTS-25` — `kaleidoscope` engine rejected in DEEP mode when `allow_intense=False`; accepted when `allow_intense=True`.
- `T-NTS-26` — Under `HERMES_DETERMINISTIC`, `activate()` adds `--active`/`--mode-line` and `thinking-active` class, mounts a `_LabelLine`, and calls `update_static("Thinking…")` on it. No timer is started (D-6 deterministic path).
- `T-NTS-27` — App with `reduced-motion` class → `_resolve_mode(None)` returns `ThinkingMode.LINE`.
- `T-NTS-28` — App with `reduced-motion` class → `_tick_active_idle` is a no-op (no `_active_phase` change).

---

## Phase 8 — Skin refresh mid-turn (E-2) + lock safety (E-3)

### E-2 — Color refresh on skin change

**Fix** in `set_mode` (`thinking.py:421`):

```python
def set_mode(self, mode: ThinkingMode) -> None:
    if self._timer is None:
        return
    self._refresh_colors()        # ← add: pick up any mid-turn skin change
    self.remove_class(*_ALL_MODE_CLASSES)
    ...
```

### E-3 — Thread-safe lock for `_LabelLine`

**Fix in `activate()` (`thinking.py:371`)** — pass a lock when creating `_LabelLine`:

```python
import threading
self._label_line = _LabelLine("flash", id="thinking-label", _lock=threading.Lock())
```

**Fix in `_LabelLine.__init__`** — accept `_lock` via `kwargs.pop` (keeps `**kwargs` passthrough intact). Current signature is `def __init__(self, effect_key: str, **kwargs: Any)` with `super().__init__("", **kwargs)`:

```python
def __init__(self, effect_key: str, **kwargs: Any) -> None:
    _lock = kwargs.pop("_lock", None)        # extract before super() sees kwargs
    super().__init__("", **kwargs)
    self._effect_key = effect_key
    self._effect = None
    self._lock = _lock or threading.Lock()
    # Note: _init_effect() is called from on_mount, not here
```

**Fix in `_init_effect`** — use `self._lock` when calling `make_stream_effect`:

```python
def _init_effect(self) -> None:
    try:
        from hermes_cli.stream_effects import make_stream_effect
        self._effect = make_stream_effect(
            {"stream_effect": self._effect_key}, lock=self._lock
        )
    except Exception:
        logger.debug("ThinkingWidget: effect init failed", exc_info=True)
        self._effect = None
```

**Tests:**
- `T-NTS-29` — `set_mode()` calls `_refresh_colors()` (mock and assert called).
- `T-NTS-30` — `_LabelLine` stores `_lock` and passes it to `make_stream_effect`.

---

## Affected files

| File | Changes |
|------|---------|
| `hermes_cli/tui/hermes.tcss` | Phase 1: delete `thinking-active` nameplate rule (L647); Phase 3 D-3: add `ThinkingWidget.--fading`; Phase 6 D-4: add `ThinkingWidget.--reserved`; Phase 2 C-5: leave `$nameplate-active-color` in place with dead-code note |
| `hermes_cli/tui/widgets/__init__.py` | Phase 2: `_active_style` + `_idle_color_hex` in `on_mount` (L697), replace all 5 `_NP_IDLE_COLOR` + `_NP_ACTIVE_COLOR` usages in instance methods; Phase 3: wave offset + speed (L794-L801, L845-L846), glitch phase reset inside else at L889, resize refresh |
| `hermes_cli/tui/widgets/thinking.py` | Phase 4: `on_mount`; Phase 5: label escalation; Phase 6: `self._resolved_effect` attr, flash effect swap in `_tick`, `--fading`/`--reserved` classes in `deactivate`/`_do_hide`, `clear_reserve()` method; Phase 7: narrow demotion + whitelist split + deterministic static state; Phase 8: E-2/E-3 |
| `hermes_cli/tui/widgets/output_panel.py` | Phase 6 D-4: `self.query_one(ThinkingWidget).clear_reserve()` on first live-line chunk |
| `hermes_cli/tui/app.py` | Phase 7 G-1: `HermesApp.on_mount` reads `tui.reduced_motion` config key and adds `reduced-motion` CSS class |
| `tests/tui/test_nameplate_thinking.py` | New — 30 tests (T-NTS-01 through T-NTS-30) |
| `cli.py` | **Not touched** — G-1 reduced-motion early exit in `_get_startup_text_effect_config` lives in Spec 1 Phase 4 |

---

## Timing constants — unchanged

| Constant | File | Value | Reason locked |
|----------|------|-------|---------------|
| STARTED→WORKING | thinking.py:450 | 500 ms | T8 hardcodes 0.6 s probe |
| WORKING→LONG_WAIT | thinking.py:452 | 8 s default | T9 hardcodes 10 s probe |
| ABOUT_TO_STREAM fade | thinking.py:393 | 150 ms | T10 awaits 0.3 s pause |

All label escalation thresholds (30/60/120 s in Phase 5) are new — not locked by existing tests.
