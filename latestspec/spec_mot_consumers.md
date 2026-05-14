# Motion Arbiter — Consumer Migration (SPEC-MOT-CONSUMERS)

**Status:** IMPLEMENTED
**Date:** 2026-05-14
**Branch base:** `feat/textual-migration`
**Addresses:** MOT-2 (consumer wiring), MOT-3 (off-screen gate), MOT-4 (reduced-motion consolidation + IL-motion-1), MOT-5 (/anim status/budget/motion subcommands)
**Test file:** `tests/tui/test_mot_consumers.py`
**Estimated tests:** ~28
**Concept doc:** None — extends `services/motion.py` (added in MOT-1/SPEC-MOT).

**Depends on:** SPEC-MOT Wave 1 merged (`services/motion.py`, `MotionService` in `app.py`).

---

## Summary

MOT-1 added `MotionService` as a policy skeleton. No consumers query it yet — six animation channels still gate on six independent `_animations_enabled` / `_reduced_motion` / `has_class("reduced-motion")` checks. Budget tracking (`_active` set) is always empty because nothing registers.

This spec wires the seven consumer sites, adds a visibility check for off-screen widgets, consolidates all `reduced-motion` decisions through `MotionService._reduced_motion`, and surfaces the policy state via `/anim status|budget|motion`.

---

## MOT-2 — Consumer wiring

### Problem

Seven animation paths gate on ad-hoc flags instead of `app.motion.should_animate(ch, tier)`. `MotionService._active` is always empty, so the budget check is inoperative.

Affected sites:

| File | Line | Current check | Channel | Tier |
|---|---|---|---|---|
| `services/spinner.py` | 85 | `getattr(app, "_animations_enabled", True)` | `SHIMMER` | `EXPRESSIVE` |
| `tool_blocks/_streaming.py` | 404 | `getattr(…, "_reduced_motion", False)` | `PULSE` | `EXPRESSIVE` |
| `tool_blocks/_streaming.py` | 681 | `getattr(…, "_reduced_motion", False)` | `SHIMMER` | `EXPRESSIVE` |
| `widgets/renderers.py` | 551 | `getattr(self.app, "is_reduced_motion", λ)()` | `CURSOR` | `EXPRESSIVE` |
| `widgets/renderers.py::TitledRule._on_state_change` | 905 | `getattr(self.app, "_animations_enabled", True)` guards `_pulse_start()` | `PULSE` | `EXPRESSIVE` |
| `widgets/image_bar.py` | 62–65 | `_animations_enabled + has_class("reduced-motion")` | `SHIMMER` | `EXPRESSIVE` |
| `animation.py::PulseMixin._pulse_start` | — | (no motion check) | `PULSE` | `EXPRESSIVE` |
| `drawbraille_overlay.py::_start_anim` | — | (no motion check) | `DRAWBRAILLE` | `AMBIENT` |

### Fix

**Rule:** transient per-tick effects (shimmer, cursor blink) use check-only — no register/unregister. Long-lived timer-based animations (PulseMixin, DrawbrailleOverlay) register on start and unregister on stop so the budget tracks concurrent active animations.

#### 2-A: `services/spinner.py:85` — shimmer gate

Replace:
```python
elif getattr(app, "_animations_enabled", True):
```
With:
```python
elif getattr(getattr(app, "motion", None), "should_animate", lambda *a: True)(
        _Ch.SHIMMER, _Ti.EXPRESSIVE):
```

Place the following lazy import at the very top of the `elif` block (i.e., at the start of the branch immediately above the `try:`):
```python
from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti
```
(Inside `_tick_spinner`, not at module level — spinner.py lazy-imports other things in the same pattern.)

The spinner text (the frame glyphs) always renders regardless of this check; only the shimmer color gradient is gated.

#### 2-B: `tool_blocks/_streaming.py:404` — skeleton pulse timer

Replace (line 404–408):
```python
reduced_motion = getattr(getattr(self, "app", None), "_reduced_motion", False)
if not reduced_motion:
    self._skeleton_pulse_timer = self._register_timer(
        self.set_interval(_SKELETON_PULSE_S, self._toggle_skeleton_pulse)
    )
```
With:
```python
_motion = getattr(getattr(self, "app", None), "motion", None)
_allow_pulse = (_motion.should_animate(_Ch.PULSE, _Ti.EXPRESSIVE)
                if _motion is not None else True)
if _allow_pulse:
    if _motion is not None:
        _motion.register(_Ch.PULSE)
    self._skeleton_pulse_timer = self._register_timer(
        self.set_interval(_SKELETON_PULSE_S, self._toggle_skeleton_pulse)
    )
```

Add unregister in two places to close the on_unmount gap (belt-and-suspenders):

**(a)** At the top of `_dismiss_skeleton` (the primary teardown path):
```python
_motion = getattr(getattr(self, "app", None), "motion", None)
if _motion is not None:
    from hermes_cli.tui.services.motion import Channel as _Ch
    _motion.unregister(_Ch.PULSE)
```

**(b)** In `StreamingToolBlock.on_unmount` (safety net for widgets removed without going through `_dismiss_skeleton`):
```python
_motion = getattr(getattr(self, "app", None), "motion", None)
if _motion is not None:
    from hermes_cli.tui.services.motion import Channel as _Ch
    _motion.unregister(_Ch.PULSE)
```
`unregister` uses `discard` semantics — safe to call even if never registered.

Add lazy import at top of `_maybe_mount_skeleton` (shared by 2-B and 2-C):
```python
from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti
```

#### 2-C: `tool_blocks/_streaming.py:681` — microcopy shimmer

Replace (line 681):
```python
reduced_motion = getattr(getattr(self, "app", None), "_reduced_motion", False)
```
With:
```python
_motion = getattr(getattr(self, "app", None), "motion", None)
reduced_motion = (not _motion.should_animate(_Ch.SHIMMER, _Ti.EXPRESSIVE)
                  if _motion is not None
                  else getattr(getattr(self, "app", None), "_reduced_motion", False))
```

Place the lazy import at the top of `_update_microcopy` (the method that contains line 681):
```python
from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti
```
The `reduced_motion` variable name is preserved so the existing `microcopy_line(…, reduced_motion=reduced_motion, …)` call on line 738 requires no change.

#### 2-D: `widgets/renderers.py:551` — cursor blink startup gate

**Note:** `getattr(self.app, "is_reduced_motion", lambda: False)()` calls a method that does not exist on `HermesApp` — the fallback lambda always returns `False`, making this check a no-op today. The fix below is both a bug fix and the migration to MotionService.

Replace:
```python
if self._blink_enabled and getattr(self.app, "is_reduced_motion", lambda: False)():
    self._blink_enabled = False
```
With:
```python
from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti
_motion = getattr(getattr(self, "app", None), "motion", None)
if self._blink_enabled and (
    _motion is not None
    and not _motion.should_animate(_Ch.CURSOR, _Ti.EXPRESSIVE)
):
    self._blink_enabled = False
```

(Lazy import at top of the replacement block, inside whichever method contains line 551.)

#### 2-E: `widgets/renderers.py::TitledRule._on_state_change:905` — remove redundant `_animations_enabled` outer guard

The check at line 905:
```python
if getattr(self.app, "_animations_enabled", True):
    self._pulse_start()
```
is an outer guard for `_pulse_start()`. After fix 2-G, `_pulse_start` gates itself via `should_animate(PULSE, EXPRESSIVE)`. The outer `_animations_enabled` check is redundant and bypasses the budget-aware gate.

Replace:
```python
if getattr(self.app, "_animations_enabled", True):
    self._pulse_start()
```
With:
```python
self._pulse_start()
```

No import changes needed in this file for this fix.

#### 2-F: `widgets/image_bar.py:62–65` — image shimmer gate

Replace (lines 62–65):
```python
# STR-14: respect reduced-motion CSS class as well as _animations_enabled flag
_no_anim = not getattr(self.app, "_animations_enabled", True)
try:
    _no_anim = _no_anim or self.app.has_class("reduced-motion")
except Exception:  # il-ex-1-exempt: app unavailable during teardown; proceed without check
    pass
```
With:
```python
_motion = getattr(getattr(self, "app", None), "motion", None)
try:
    _no_anim = (_motion is not None
                and not _motion.should_animate(_Ch.SHIMMER, _Ti.EXPRESSIVE))
except Exception:  # il-ex-1-exempt: motion service unavailable during teardown
    _no_anim = True
```

Add `from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti` locally.

#### 2-G: `animation.py::PulseMixin._pulse_start` — gate + register

Insert the motion check AFTER the idempotency guard (`if self._pulse_timer is not None: return`), so a already-running pulse is never re-registered:

```python
def _pulse_start(self) -> None:
    if self._pulse_timer is not None:
        return  # already running — preserve idempotency
    _app = getattr(self, "app", None)
    _motion = getattr(_app, "motion", None)
    if _motion is not None:
        from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti
        if not _motion.should_animate_widget(self, _Ch.PULSE, _Ti.EXPRESSIVE):
            return  # budget, reduced-motion, or off-screen blocks pulse
        _motion.register(_Ch.PULSE)
    self._pulse_tick = 0
    # ... rest of existing _pulse_start body (clock.subscribe / set_interval) ...
```

Note: uses `should_animate_widget` (MOT-3) rather than `should_animate` so off-screen widgets are also gated.

#### 2-H: `animation.py::PulseMixin._pulse_stop` — unregister

Add at the start of `_pulse_stop`, before stopping the timer:
```python
_app = getattr(self, "app", None)
_motion = getattr(_app, "motion", None)
if _motion is not None:
    from hermes_cli.tui.services.motion import Channel as _Ch
    _motion.unregister(_Ch.PULSE)
```

#### 2-I: `drawbraille_overlay.py::_start_anim` — gate + register

Add at the top of `_start_anim`, after the `if self._anim_handle is not None: return` guard:
```python
_motion = getattr(getattr(self, "app", None), "motion", None)
if _motion is not None:
    from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti
    if not _motion.should_animate(_Ch.DRAWBRAILLE, _Ti.AMBIENT):
        return
    _motion.register(_Ch.DRAWBRAILLE)
```

#### 2-J: `drawbraille_overlay.py::_stop_anim` — unregister

Add at the top of `_stop_anim`:
```python
_motion = getattr(getattr(self, "app", None), "motion", None)
if _motion is not None:
    from hermes_cli.tui.services.motion import Channel as _Ch
    _motion.unregister(_Ch.DRAWBRAILLE)
```

### Tests (MOT-2) — `tests/tui/test_mot_consumers.py`

- **`test_spinner_shimmer_suppressed_when_budget_full`**
  - Setup: mock `app.motion.should_animate(Channel.SHIMMER, Tier.EXPRESSIVE)` to return `False`.
  - Call `SpinnerService._tick_spinner(...)` with a non-empty frame.
  - Assert: `_update_plain_spinner_overlay` called (plain text path), shimmer path NOT taken.

- **`test_spinner_shimmer_allowed_when_budget_free`**
  - Setup: `should_animate` returns `True`.
  - Assert: shimmer path taken (no plain fallback call for shimmer).

- **`test_skeleton_pulse_skipped_when_budget_full`**
  - Setup: mock `app.motion.should_animate(Channel.PULSE, Tier.EXPRESSIVE)` → `False`.
  - Call `StreamingToolBlock._maybe_mount_skeleton(...)`.
  - Assert: `_skeleton_pulse_timer` is `None` after call.

- **`test_skeleton_pulse_registers_when_allowed`**
  - Setup: `should_animate` → `True`.
  - Assert: `app.motion.register(Channel.PULSE)` called.

- **`test_skeleton_pulse_unregisters_on_dismiss`**
  - Call `_dismiss_skeleton()` on a block where pulse was registered.
  - Assert: `app.motion.unregister(Channel.PULSE)` called.

- **`test_microcopy_shimmer_passes_reduced_motion_false_when_budget_free`**
  - Setup: `should_animate(SHIMMER, EXPRESSIVE)` → `True`.
  - Assert: `reduced_motion=False` passed to `microcopy_line`.

- **`test_microcopy_shimmer_passes_reduced_motion_true_when_budget_full`**
  - Setup: `should_animate(SHIMMER, EXPRESSIVE)` → `False`.
  - Assert: `reduced_motion=True` passed to `microcopy_line`.

- **`test_pulse_mixin_no_app_falls_through`**
  - Create a PulseMixin instance with no `app` attribute.
  - Call `_pulse_start()`.
  - Assert: no exception raised; `_pulse_timer` may or may not start (depends on fallback path) — the point is it does NOT crash.

- **`test_pulse_mixin_skips_start_when_budget_full`**
  - Create a mock PulseMixin instance with `app.motion.should_animate(PULSE, EXPRESSIVE)` → `False`.
  - Call `_pulse_start()`.
  - Assert: `_pulse_timer` remains `None`; `app.motion.register` NOT called.

- **`test_pulse_mixin_registers_on_start`**
  - `should_animate` → `True`.
  - Call `_pulse_start()`.
  - Assert: `app.motion.register(Channel.PULSE)` called.

- **`test_pulse_mixin_unregisters_on_stop`**
  - Call `_pulse_stop()`.
  - Assert: `app.motion.unregister(Channel.PULSE)` called.

- **`test_drawbraille_start_anim_skips_when_budget_full`**
  - `should_animate(DRAWBRAILLE, AMBIENT)` → `False`.
  - Call `_start_anim()`.
  - Assert: `_anim_handle` remains `None`.

- **`test_drawbraille_registers_on_start`**
  - `should_animate(DRAWBRAILLE, AMBIENT)` → `True`.
  - After `_start_anim()`: `app.motion.register(Channel.DRAWBRAILLE)` called.

- **`test_drawbraille_unregisters_on_stop`**
  - After `_stop_anim()`: `app.motion.unregister(Channel.DRAWBRAILLE)` called.

---

## MOT-3 — Off-screen visibility gate

### Problem

`PulseMixin` refreshes at 15Hz even when the widget is outside the visible terminal region (SKN-14). Off-screen widgets waste CPU and should not consume animation budget.

### Fix

Add `should_animate_widget(widget, ch, tier)` to `MotionService` in `services/motion.py`:

```python
def should_animate_widget(self, widget: object, ch: "Channel", tier: "Tier") -> bool:
    """Like should_animate but also gates on widget visibility.

    Returns False if widget.region.area == 0 (off-screen or zero-size).
    Falls back to should_animate(ch, tier) if region is unavailable.
    """
    try:
        region = getattr(widget, "region", None)
        if region is not None and getattr(region, "area", 1) == 0:
            return False
    except Exception:
        pass
    return self.should_animate(ch, tier)
```

Fix 2-G already incorporates this: it uses `should_animate_widget(self, Channel.PULSE, Tier.EXPRESSIVE)` instead of `should_animate`. No additional change to `_pulse_start` is needed after implementing both MOT-2 and MOT-3.

Drawbraille overlay is always full-screen when visible, so the widget gate is less critical there — leave `_start_anim` using `should_animate` (not `should_animate_widget`).

### Tests (MOT-3)

- **`test_should_animate_widget_blocks_when_region_area_zero`**
  - Mock widget with `region.area = 0`.
  - `svc.should_animate_widget(widget, Channel.PULSE, Tier.EXPRESSIVE)` → `False`.

- **`test_should_animate_widget_allows_when_region_area_positive`**
  - Mock widget with `region.area = 100`.
  - Result depends only on `should_animate(ch, tier)`.

- **`test_pulse_mixin_skips_when_widget_off_screen`**
  - `app.motion.should_animate_widget(widget, PULSE, EXPRESSIVE)` → `False` (mocked via `region.area=0`).
  - Call `_pulse_start()`.
  - Assert: `_pulse_timer` is `None`.

---

## MOT-4 — `reduced-motion` consolidation + IL-motion-1 gate

### Problem

Three sites call `has_class("reduced-motion")` or `is_reduced_motion()` directly instead of querying `MotionService`:

| File | Line | Issue |
|---|---|---|
| `widgets/thinking.py` | 537 | `self.app.has_class("reduced-motion")` |
| `overlays/interrupt.py` | 941 | `self.app.has_class("reduced-motion")` |
| `app.py` | 974, 979 | `add_class("reduced-motion")` without syncing `motion._reduced_motion` |

`MotionService._reduced_motion` is initialised to `False` in `__init__`. It is never updated when `app.add_class("reduced-motion")` is called at startup — so `should_animate` ignores the user's preference.

`ReducedMotionChanged` (in `messages.py`) is defined but never posted.

### Fix

#### 4-A: Add `set_reduced_motion` to `MotionService`

```python
def set_reduced_motion(self, enabled: bool) -> None:
    """Sync the reduced-motion flag. Call from app.py when the CSS class changes."""
    self._reduced_motion = enabled
```

#### 4-B: Sync `app.py` startup

`_svc_motion` is initialized in `HermesApp.__init__` (line 657), before `on_mount` runs, so it is guaranteed to be present when the `add_class("reduced-motion")` calls fire in `on_mount`.

After each `add_class("reduced-motion")` call (lines 974 and 979), add:
```python
self._svc_motion.set_reduced_motion(True)
self.post_message(ReducedMotionChanged(enabled=True))
```

`ReducedMotionChanged.__init__(self, enabled: bool)` accepts `enabled`. Its definition is in `messages.py:31-36`. Add import at the top of `app.py` (extend existing `messages` import line):
```python
from hermes_cli.tui.messages import …, ReducedMotionChanged
```

#### 4-C: `widgets/thinking.py:537` — replace direct CSS class check

Replace:
```python
if self.app.has_class("reduced-motion"):
    return ThinkingMode.LINE
```
With:
```python
_motion = getattr(getattr(self, "app", None), "motion", None)
if _motion is not None and not _motion.should_animate(
        _Ch.TTE, _Ti.AMBIENT):
    return ThinkingMode.LINE
```

Add lazy import at top of `_resolve_mode`:
```python
from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti
```

#### 4-D: `overlays/interrupt.py:941` — replace direct CSS class check

Replace:
```python
if getattr(self, "app", None) and self.app.has_class("reduced-motion"):
    return
```
With:
```python
_motion = getattr(getattr(self, "app", None), "motion", None)
if _motion is not None and not _motion.should_animate(
        _Ch.PULSE, _Ti.EXPRESSIVE):
    return
```

Add lazy import inside `_flash_replace_border`:
```python
from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti
```

#### 4-E: IL-motion-1 invariant gate

Add to `tests/tui/test_invariants.py` (alongside existing IL gates):

```python
# IL-motion-1: no consumer may call has_class("reduced-motion") outside exempt files.
# Exempt rationale:
#   services/motion.py  — authoritative home; manages _reduced_motion flag (does not call has_class itself)
#   app.py              — only calls add_class("reduced-motion") as authoritative setter;
#                         never calls has_class("reduced-motion") for consumer checks
#   services/commands.py — administrative toggle path (/anim motion on|off|toggle);
#                          reads current CSS class state to drive the toggle, not to gate animation

_MOTION_EXEMPT_FILES = {
    "services/motion.py",
    "app.py",
    "services/commands.py",
}

def _il_motion_1_violations() -> list[str]:
    import ast, pathlib
    root = pathlib.Path("hermes_cli/tui")
    violations = []
    for path in root.rglob("*.py"):
        rel = str(path.relative_to(root.parent.parent))
        if any(rel.endswith(ex) for ex in _MOTION_EXEMPT_FILES):
            continue
        try:
            tree = ast.parse(path.read_text())
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call)
                    and isinstance(getattr(node, "func", None), ast.Attribute)
                    and node.func.attr == "has_class"
                    and node.args
                    and isinstance(node.args[0], ast.Constant)
                    and node.args[0].value == "reduced-motion"):
                violations.append(f"{path}:{node.lineno}")
    return violations

class TestILMotion1:
    def test_il_motion_1_no_direct_reduced_motion_checks(self):
        violations = _il_motion_1_violations()
        assert violations == [], (
            "IL-motion-1: has_class('reduced-motion') outside exempt files:\n"
            + "\n".join(violations)
        )
```

### Tests (MOT-4)

- **`test_set_reduced_motion_updates_flag`**
  - `svc.set_reduced_motion(True)` → `svc._reduced_motion is True`.
  - `svc.should_animate(Channel.SHIMMER, Tier.EXPRESSIVE)` → `False`.
  - `svc.set_reduced_motion(False)` → `svc.should_animate(Channel.SHIMMER, Tier.EXPRESSIVE)` → `True` (budget free).

- **`test_il_motion_1_no_direct_reduced_motion_checks`** ← (defined above in gate)

---

## MOT-5 — `/anim status|budget|motion` subcommands

### Problem

Users cannot inspect the motion budget state or toggle `reduced-motion` via the command interface. `MotionService` has no `set_budget` method. The `/anim` CommandDef `args_hint` doesn't list `status`, `budget`, or `motion`.

### Fix

#### 5-A: Add `set_budget` to `MotionService`

```python
def set_budget(self, n: int) -> None:
    """Set the max concurrent non-ESSENTIAL channels. Clamps to [1, 10]."""
    self._budget = max(1, min(10, n))
```

#### 5-B: Add subcommand handlers in `services/commands.py::handle_anim_command`

After the existing `if not args: …` block (returns early for no-args), add three new `if sub == …` branches before the existing `if sub == "config":` branch:

```python
if sub == "status":
    motion = getattr(app, "motion", None)
    if motion is None:
        app._flash_hint("MotionService not available", 2.0)
        return
    rm_state = "on" if motion._reduced_motion else "off"
    active_names = ", ".join(str(ch) for ch in sorted(motion._active)) or "(none)"
    budget = motion._budget
    app._flash_hint(
        f"Motion: reduced={rm_state}  budget={budget}  active=[{active_names}]",
        4.0,
    )
    return

if sub == "budget":
    motion = getattr(app, "motion", None)
    if motion is None or len(args) < 2:
        app._flash_hint("Usage: /anim budget <1..10>", 2.0)
        return
    try:
        n = int(args[1])
    except ValueError:
        app._flash_hint("Usage: /anim budget <1..10>", 2.0)
        return
    motion.set_budget(n)
    app._flash_hint(f"Animation budget set to {motion._budget}", 1.5)
    return

if sub == "motion":
    target = args[1].lower() if len(args) > 1 else "toggle"
    if target not in ("on", "off", "toggle"):
        app._flash_hint("Usage: /anim motion [on|off|toggle]", 2.0)
        return
    current = app.has_class("reduced-motion")
    enable = (not current) if target == "toggle" else (target == "on")
    if enable:
        app.add_class("reduced-motion")
    else:
        app.remove_class("reduced-motion")
    motion = getattr(app, "motion", None)
    if motion is not None:
        motion.set_reduced_motion(enable)
    from hermes_cli.tui.messages import ReducedMotionChanged
    app.post_message(ReducedMotionChanged(enabled=enable))
    app._flash_hint(f"Reduced motion {'on' if enable else 'off'}", 1.5)
    return
```

#### 5-C: Update `commands.py` CommandDef for `/anim`

Extend the `subcommands` tuple and `args_hint` for the `"anim"` entry in `COMMAND_REGISTRY`:

```python
args_hint="[on|off|toggle|config|list|speed|ambient|color|gradient|hue|size|preset|sdf|status|budget|motion]",
subcommands=(
    …existing entries…
    ("status",  "Show active channels, budget, and reduced-motion state"),
    ("budget",  "Set max concurrent non-essential animation channels (1..10)"),
    ("motion",  "Toggle reduced-motion preference [on|off|toggle]"),
),
```

### Tests (MOT-5)

- **`test_set_budget_clamps_to_1`**
  - `svc.set_budget(0)` → `svc._budget == 1`.

- **`test_set_budget_clamps_to_10`**
  - `svc.set_budget(99)` → `svc._budget == 10`.

- **`test_anim_status_flashes_motion_state`**
  - Mock `app.motion._reduced_motion=True`, `_active={Channel.PULSE}`, `_budget=3`.
  - `Channel.PULSE` is a `StrEnum` — `str(Channel.PULSE)` → `'pulse'`.
  - Call `handle_anim_command("/anim status")`.
  - Assert: `app._flash_hint` called with a string containing `"reduced=on"` and `"active=[pulse]"` (sorted channel name, lowercase).

- **`test_anim_budget_sets_budget`**
  - Call `handle_anim_command("/anim budget 5")`.
  - Assert: `app.motion.set_budget(5)` called; flash contains `"5"`.

- **`test_anim_budget_rejects_non_integer`**
  - Call `handle_anim_command("/anim budget foo")`.
  - Assert: flash hint contains `"Usage"`.

- **`test_anim_motion_on_adds_class`**
  - `app.has_class("reduced-motion")` returns `False`.
  - Call `handle_anim_command("/anim motion on")`.
  - Assert: `app.add_class("reduced-motion")` called; `motion.set_reduced_motion(True)` called.

- **`test_anim_motion_off_removes_class`**
  - `app.has_class("reduced-motion")` returns `True`.
  - Call `handle_anim_command("/anim motion off")`.
  - Assert: `app.remove_class("reduced-motion")` called; `motion.set_reduced_motion(False)` called.

- **`test_anim_motion_toggle_flips_state`**
  - `app.has_class("reduced-motion")` returns `False`.
  - Call `handle_anim_command("/anim motion toggle")`.
  - Assert: `app.add_class("reduced-motion")` called.

- **`test_skeleton_pulse_unregisters_on_unmount`**
  - Register `Channel.PULSE` on `app.motion` via setup.
  - Call `StreamingToolBlock.on_unmount()`.
  - Assert: `app.motion.unregister(Channel.PULSE)` called (via belt-and-suspenders path).

### MOT-5 behavior table

| reduced-motion | budget (free/full) | `should_animate(EXPRESSIVE)` |
|---|---|---|
| off | free | `True` |
| off | full | `False` |
| on | free | `False` |
| on | full | `False` |

Tests cover all four rows via `test_motion_service_*` unit tests already in `test_motion_arbiter.py` (MOT-1 suite). The new `/anim motion on|off` command in MOT-5 exercises the reactive sync path; its tests above verify the class toggle and `set_reduced_motion` call, after which existing MOT-1 tests cover the `should_animate` gate behaviour.

---

## Out of scope

- `tte_runner.py` / `tte_widget.py` TTE gating — TTE is a one-shot animation per-startup; budget gating adds complexity without measurable visual benefit. Deferred.
- `_stream_effect.py` — after ARC2-8, this is a config reader only; crossfade carousel is inside `AnimOrchestrator` (owned by `DrawbrailleOverlay`, already covered by 2-I/2-J).
- Animation curve / lerp space (SPEC-SKN SKN-16).
- `renderers.py::on_reduced_motion_changed` dead-letter cleanup — message is now posted correctly after MOT-4-B; handler becomes live. No change needed.

---

## Implementation order

1. MOT-3: `MotionService.should_animate_widget` (no consumer changes — additive only).
2. MOT-4-A/B: `set_reduced_motion` + app.py sync (fixes `_reduced_motion` being always `False`; makes all `should_animate` calls accurate before consumers are wired).
3. MOT-2 (all sites): wire consumers. Run targeted tests after each sub-section.
4. MOT-4-C/D: remove `has_class("reduced-motion")` from thinking.py + interrupt.py.
5. MOT-5-A/B/C: `/anim` subcommands + `set_budget`.
6. MOT-4-E: add IL-motion-1 gate to `test_invariants.py`. Run gate.

---

## Risks

- **PulseMixin in tests without app**: `getattr(self, "app", None)` returns `None` — the guard is `if _motion is not None:` so no crash; tests that don't set up app continue to work.
- **Budget too low blocks legitimate animations**: default is 3; set_budget(1..10) allows user to adjust.
- **Skeleton unregister belt-and-suspenders**: unregister is called both in `_dismiss_skeleton` AND `on_unmount`; `unregister` uses `discard` semantics so double-calling is safe.
