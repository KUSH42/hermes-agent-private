# Global Motion Arbiter (SPEC-MOT)

**Status:** IMPLEMENTED
**Date:** 2026-05-14
**Branch base:** `feat/textual-migration`
**Addresses:** DS-6 (primary), and reinforces STR-14 (image-bar reduced-motion), SKN-14 (off-screen pulse), SKN-9 (drawbraille opt-in)
**Test file:** `tests/tui/test_motion_arbiter.py`
**Estimated tests:** ~14
**Concept doc:** None — adds new module + service contract.

---

## Wave 1 scope: MOT-1 only

**This wave implements MOT-1 only** (new `MotionService` skeleton — service class, wiring, and tests). MOT-2 through MOT-5 are **deferred to future waves** and are included below as planning notes only. Do not implement MOT-2..5 in this wave.

---

## Summary

Six animation channels run on six independent clocks: spinner, microcopy shimmer, blink cursor, TTE, crossfade, pulse mixins, drawbraille overlay. `reduced_motion` is consulted per call-site (✓) but there is no shared throttle when multiple channels are simultaneously active. During a thinking turn the user may see TTE + spinner + shimmer + cursor blink + drawbraille all running at once. `AnimOrchestrator` (in `hermes_cli/tui/anim_orchestrator.py`) exists but its scope is narrowed to drawbraille engines only.

This spec adds a `MotionService` (policy layer) alongside `AnimOrchestrator` (drawbraille tactic). `MotionService` provides a single `should_animate(channel, tier)` query, a concurrent-channel budget, and observable state that consumers will consult before scheduling timers. Reduces visual noise without forcing reduced-motion globally.

**MOT-1 does not rename, move, or modify `AnimOrchestrator`.** It is additive only.

---

## MOT-1 — `MotionService` API

### Problem

No central place to query "is animating allowed for channel X right now?". Each consumer checks `reduced_motion` independently; nobody sees the aggregate.

### Fix

New module `hermes_cli/tui/services/motion.py`. `MotionService` follows the `AppService` pattern used by all other services in `hermes_cli/tui/services/` — it is a plain class extending `AppService`, not a dataclass:

```python
from __future__ import annotations
import logging
from enum import StrEnum, IntEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from hermes_cli.tui.app import HermesApp

_log = logging.getLogger(__name__)


class Channel(StrEnum):
    SPINNER = "spinner"
    SHIMMER = "shimmer"
    CURSOR = "cursor"
    TTE = "tte"
    CROSSFADE = "crossfade"
    PULSE = "pulse"
    DRAWBRAILLE = "drawbraille"


class Tier(IntEnum):
    ESSENTIAL = 0   # spinner during run — always allowed
    EXPRESSIVE = 1  # shimmer, cursor — allowed when budget available
    AMBIENT = 2     # TTE, crossfade — first-suppressed under budget


class MotionService(AppService):
    """Policy layer for animation budget and reduced-motion gating.

    Does NOT manage AnimOrchestrator (drawbraille tactic); that remains
    a separate concern in anim_orchestrator.py.
    """

    def __init__(self, app: "HermesApp") -> None:
        super().__init__(app)
        self._active: set[Channel] = set()
        self._budget: int = 3        # max concurrent expressive+ambient channels
        self._reduced_motion: bool = False  # mirrors HermesApp.has_class("reduced-motion")

    def should_animate(self, ch: Channel, tier: Tier) -> bool:
        """Return True if channel ch is allowed to animate right now.

        Caller protocol:
          1. Call should_animate(ch, tier) before scheduling any animation.
          2. If True, call register(ch) immediately before the animation starts.
          3. Call unregister(ch) when the animation stops (use try/finally).

        Budget check uses the current _active count (pre-registration), so
        should_animate must be called before register to get an accurate answer.
        Double-registration is idempotent (set semantics) but should_animate
        will still reflect the pre-existing entry in _active.
        """
        if self._reduced_motion and tier > Tier.ESSENTIAL:
            return False
        if tier == Tier.ESSENTIAL:
            return True
        if len(self._active) >= self._budget:
            return False
        return True

    def register(self, ch: Channel) -> None:
        """Mark channel ch as actively animating.

        Adds ch to _active. Idempotent — calling register for an already-active
        channel does not raise and does not inflate the count (set semantics).
        ESSENTIAL channels may be registered even when budget is full; the budget
        limit is enforced only in should_animate, not here.
        """
        self._active.add(ch)

    def unregister(self, ch: Channel) -> None:
        """Mark channel ch as no longer animating.

        Removes ch from _active. Safe to call even if ch was never registered
        (discard semantics — no KeyError).
        """
        self._active.discard(ch)

    def teardown(self) -> None:
        """Clear active set on shutdown."""
        self._active.clear()
```

**Wiring in `HermesApp.__init__`** (`hermes_cli/tui/app.py`, near line 653 where other services are instantiated):

```python
self._svc_motion = MotionService(self)
self.motion = self._svc_motion
```

Add `MotionService` to the teardown loop in `on_unmount` by appending `"_svc_motion"` to the tuple at line ~1133.

Export from `hermes_cli/tui/services/__init__.py` alongside existing service exports:

```python
from .motion import MotionService, Channel, Tier
```

Add `"MotionService"`, `"Channel"`, `"Tier"` to `__all__`.

**`AnimOrchestrator` is not modified in MOT-1.** It remains in `hermes_cli/tui/anim_orchestrator.py` and continues to own drawbraille engine lifecycle. In future waves (MOT-2+), consumers will call `app.motion.should_animate(...)` before scheduling, but that wiring is out of scope here.

### Tests

All four tests live in `tests/tui/test_motion_arbiter.py`. No app fixture required — `MotionService` is a plain Python object; pass a `MagicMock(spec=HermesApp)` as the app argument.

- **`test_motion_service_essential_always_allowed`**
  - Input: `_reduced_motion=True`, `_active` filled to budget (3 channels).
  - Assert: `should_animate(Channel.SPINNER, Tier.ESSENTIAL)` returns `True`.
  - Rationale: ESSENTIAL channels bypass both reduced-motion and budget checks.

- **`test_motion_service_budget_caps_expressive`**
  - Input: `_reduced_motion=False`, `_active` = `{Channel.TTE, Channel.CROSSFADE, Channel.DRAWBRAILLE}` (3 channels = budget).
  - Assert: `should_animate(Channel.SHIMMER, Tier.EXPRESSIVE)` returns `False`.
  - Rationale: `len(_active) >= _budget` (3 >= 3) blocks non-ESSENTIAL channels.
  - Contrast: `should_animate(Channel.SPINNER, Tier.ESSENTIAL)` still returns `True` in same state.

- **`test_motion_service_reduced_motion_blocks_above_essential`**
  - Input: `_reduced_motion=True`, `_active` = `set()` (budget free).
  - Assert: `should_animate(Channel.SHIMMER, Tier.EXPRESSIVE)` returns `False`.
  - Assert: `should_animate(Channel.TTE, Tier.AMBIENT)` returns `False`.
  - Assert: `should_animate(Channel.SPINNER, Tier.ESSENTIAL)` returns `True`.

- **`test_motion_service_register_unregister`**
  - Assert: after `register(Channel.TTE)`, `Channel.TTE in svc._active` is `True`.
  - Assert: after `unregister(Channel.TTE)`, `Channel.TTE in svc._active` is `False`.
  - Assert: `unregister` on a never-registered channel does not raise.
  - Assert: double `register(Channel.TTE)` leaves `len(_active) == 1` (set idempotency).

---

## MOT-2 — Consumers route through `should_animate` (DEFERRED)

> **Deferred — not in Wave 1 scope.**

### Problem (planning note)

Six consumers (spinner, shimmer, cursor, TTE, crossfade, pulse) each have their own `_animations_enabled` check.

### Planned fix

Each consumer at scheduling time calls `self.app.motion.should_animate(Channel.X, Tier.Y)`. If `False`, skip the tick or render the static fallback.

Sites to update:
- `services/spinner.py` — `Tier.ESSENTIAL` while a tool is running, else suppressed
- `streaming_microcopy.py` shimmer — `Tier.EXPRESSIVE`
- `widgets/renderers.py` blink cursor — `Tier.EXPRESSIVE`
- `tte_runner.py` / `widgets/tte_widget.py` — `Tier.AMBIENT`
- `widgets/_stream_effect.py` (crossfade carousel) — `Tier.AMBIENT`
- `animation.py::PulseMixin` — `Tier.EXPRESSIVE`
- `drawbraille_overlay.py` — `Tier.AMBIENT`

`register`/`unregister` on start/end of each animation.

### Planned tests

- `test_spinner_runs_when_other_animations_running`
- `test_ambient_suppressed_when_budget_full`
- `test_expressive_skipped_under_reduced_motion`

---

## MOT-3 — Off-screen / clipped gate (DEFERRED)

> **Deferred — not in Wave 1 scope.**

### Problem (planning note)

`PulseMixin` refreshes at 15Hz regardless of visibility (SKN-14).

### Planned fix

`should_animate` also checks `widget.region.area > 0` and `widget.region.intersects(widget.screen.region)` when called from a widget context (overload via `should_animate_widget(widget, ch, tier)`).

### Planned tests

- `test_off_screen_widget_not_animated`
- `test_visible_widget_animated`

---

## MOT-4 — `reduced-motion` global class is the single switch (DEFERRED)

> **Deferred — not in Wave 1 scope.**

### Problem (planning note)

Multiple paths consult `app.has_class("reduced-motion")` directly; some don't (e.g. STR-14: `widgets/image_bar.py:60-84`).

### Planned fix

`MotionService` mirrors `HermesApp.reduced-motion` reactively. Consumers consult `motion.should_animate(...)` exclusively. Direct `has_class("reduced-motion")` checks deleted.

Add `il-motion-1` gate: no consumer in `hermes_cli/tui/` may call `has_class("reduced-motion")` outside `services/motion.py`.

### Planned tests

- `test_il_motion_1_no_direct_reduced_motion_checks`
- `test_motion_service_reactive_to_class_toggle`
- `test_image_bar_consults_motion_service`

---

## MOT-5 — `/anim` command surfaces budget (DEFERRED)

> **Deferred — not in Wave 1 scope.**

### Problem (planning note)

User has no visibility into which animations are active and which were budget-suppressed.

### Planned fix

`/anim` command (or `/anim status`) prints:

```
Motion service:
  reduced-motion: off
  budget: 3 concurrent
  active: spinner (essential), shimmer (expressive)
  suppressed: tte (ambient — budget full)
```

`/anim off` toggles `reduced-motion`; `/anim budget N` sets concurrent cap.

### Planned tests

- `test_anim_status_lists_active`
- `test_anim_off_sets_reduced_motion`
- `test_anim_budget_command`

---

## Out of scope

- Animation curve / lerp space (SPEC-SKN SKN-16).
- TTE module-level mutable state (already addressed in Wave I).

## Rollout

Wave 1 (this spec): MOT-1 only — new `MotionService` module, wiring in `HermesApp.__init__`, 4 tests. Additive, zero consumer changes.
Wave 2 (future): MOT-2 (consumer migration) — touches 7 files.
Wave 3 (future): MOT-3 + MOT-4 (off-screen gate + reduced-motion consolidation) + MOT-5 (UX surface).

## Risks

- Misclassified tier accidentally suppressing important feedback. Mitigation: tests verify ESSENTIAL channels (spinner during run) always animate.
- Budget too low causes feature regressions in normal usage. Mitigation: default 3 channels; user-configurable via `/anim budget`.
