# TUI Spec 10 — Mixin `super()` chaining + MRO assertion

**Date:** 2026-05-13
**Status:** IMPLEMENTED (2026-05-13)
**Parent audit:** `/home/xush/.hermes/2026-05-13-tui-deep-audit.md` (WID-1, ARC-18)
**Severity:** HIGH (WID-1); LOW (ARC-18)

---

## 1. Problem

### WID-1 — `ToolHeader` skips `PulseMixin.on_unmount` (timer leak)

`tool_blocks/_header.py:102` declares `ToolHeader(TooltipMixin, PulseMixin, Widget)`.

MRO is: `ToolHeader → TooltipMixin → PulseMixin → Widget`.

When `ToolHeader` is unmounted, Textual calls `on_unmount` via MRO dispatch starting at `TooltipMixin`. `TooltipMixin.on_unmount` (tooltip.py:106-114) does NOT call `super().on_unmount()`, so `PulseMixin.on_unmount` (animation.py:338-340) is **never reached**. `PulseMixin._pulse_stop()` never runs.

Result: every dismissed `ToolHeader` leaks its `set_interval` pulse timer **and** its `AnimationClock.subscribe()` handle. Both keep calling `self.refresh()` on the detached widget until the process exits.

`PulseMixin.on_unmount` (animation.py:338) also does NOT call `super().on_unmount()`, so if any future class is placed between `PulseMixin` and `Widget` in the MRO, it will also be silently skipped.

The fix is to add `super().on_unmount()` to both mixins' `on_unmount` bodies.

### ARC-18 — Mixin MRO position not enforced at class-definition time

`ToolPanel(_ToolPanelKindMixin, _ToolPanelActionsMixin, _ToolPanelCompletionMixin, Widget)` (tool_panel/_core.py:133) and `HermesInput(_HistoryMixin, _AutocompleteMixin, _PathCompletionMixin, TextArea)` (input/widget.py:82) each compose three mixins.

Mixins don't declare their expected relative order, so a developer reordering the bases in either class silently changes dispatch priority with no early error. Per `feedback_mixin_mro_conflict.md`, this pattern has caused prior bugs.

---

## 2. Pre-implementation mixin audit

Before adding `super()` calls, the full mixin audit (as found in production code) is:

| Mixin | File | `on_unmount` | Calls `super()`? | Action |
|---|---|---|---|---|
| `TooltipMixin` | tooltip.py:106 | yes | **no** | add `super().on_unmount()` |
| `PulseMixin` | animation.py:338 | yes | **no** | add `super().on_unmount()` |
| `ManagedTimerMixin` | managed_timer_mixin.py:63 | yes | yes (via `getattr`) | already correct — no change |
| `ModalOverlayMixin` | overlays/_modal_mixin.py:94 | yes | **no** | add `super().on_unmount()` |
| `_HistoryMixin` | input/_history.py | no | — | no change needed |
| `_AutocompleteMixin` | input/_autocomplete.py | no | — | no change needed |
| `_PathCompletionMixin` | input/_path_completion.py | no | — | no change needed |
| `_ToolPanelKindMixin` | tool_panel/_actions.py:903 | no | — | no change needed |
| `_ToolPanelActionsMixin` | tool_panel/_actions.py:113 | no | — | no change needed |
| `_ToolPanelCompletionMixin` | tool_panel/_completion.py:21 | no | — | no change needed |

`on_mount` audit (mixins with `on_mount` defined):

| Mixin | File | `on_mount` | Calls `super()`? | Action |
|---|---|---|---|---|
| `ModalOverlayMixin` | overlays/_modal_mixin.py:77 | yes | **no** | add `super().on_mount()` |
| `PulseMixin` | animation.py:270 (docstring example only, no real `on_mount`) | n/a | — | no change |
| `ManagedTimerMixin` | managed_timer_mixin.py | no | — | no change |
| `TooltipMixin` | tooltip.py | no | — | no change |

`on_show` / `on_hide`: no mixin in `hermes_cli/tui/**` defines either. No action required.

---

## 3. Fix

### WID-1 — Add `super()` chain in three mixin lifecycle methods

**tooltip.py:106-114** — append `super().on_unmount()` after `_dismiss_tooltip()`:

```python
# tooltip.py
def on_unmount(self) -> None:
    """Clean up tooltip when host widget is removed from DOM."""
    if self._tooltip_timer is not None:
        try:
            self._tooltip_timer.stop()
        except Exception:
            _log.debug("tooltip timer stop on unmount", exc_info=True)
        self._tooltip_timer = None
    self._dismiss_tooltip()
    super().on_unmount()  # ← chain to next in MRO (PulseMixin or Widget)
```

**animation.py:338-340** — append `super().on_unmount()` after `_pulse_stop()`:

```python
# animation.py
def on_unmount(self) -> None:
    """Safety net: stop pulse on widget removal regardless of subclass cleanup."""
    self._pulse_stop()
    super().on_unmount()  # ← chain to next in MRO (Widget)
```

**overlays/_modal_mixin.py:94-107** — append `super().on_unmount()` at the end of the existing body:

```python
# overlays/_modal_mixin.py
def on_unmount(self) -> None:
    """Restore focus, remove CSS class, deregister from stack."""
    target = self._restore_focus_to()
    self.remove_class("--modal")
    try:
        self.app.pop_modal(self)
    except AttributeError:
        _log.debug("ModalOverlayMixin.on_unmount: app has no pop_modal")
    if target is not None:
        try:
            if target.is_mounted:
                target.focus()
        except Exception:
            _log.debug("ModalOverlayMixin.on_unmount: focus() on target failed", exc_info=True)
    super().on_unmount()  # ← chain to next in MRO
```

**overlays/_modal_mixin.py:77** — append `super().on_mount()` at the end of `on_mount`:

```python
# overlays/_modal_mixin.py
def on_mount(self) -> None:
    if not self._push_modal_on_mount:
        super().on_mount()  # still chain even when skipping push
        return
    self._capture_focus_caller()
    try:
        self.app.push_modal(self)
    except AttributeError:
        _log.debug("ModalOverlayMixin.on_mount: app has no push_modal (HermesApp not yet patched)")
    self.add_class("--modal")
    super().on_mount()  # ← chain to next in MRO
```

**Why `ModalOverlayMixin` is included here:** Although `ModalOverlayMixin` is not part of the primary WID-1 bug path (`ToolHeader`), the ILMIXIN-1 invariant gate (Section 6) sweeps all `*Mixin` classes. Fixing all three at once avoids gate failures on the first PR.

### ARC-18 — `_mixin_check.py` module + order assertion

Create `hermes_cli/tui/_mixin_check.py`. This module has **no imports from the TUI package** — it is a pure stdlib utility, so there is no circular import risk.

Call `assert_mixin_order` **immediately after** the class body of the host class (module level), not inside the class body and not inside `__init_subclass__`. The class object does not yet exist during the class body, and `__init_subclass__` would fire on subclasses rather than on the host class itself.

```python
# hermes_cli/tui/_mixin_check.py
"""assert_mixin_order — enforce mixin relative ordering after class creation.

Usage (place immediately after the class statement, at module level):

    from hermes_cli.tui._mixin_check import assert_mixin_order

    class ToolPanel(_ToolPanelKindMixin, _ToolPanelActionsMixin,
                    _ToolPanelCompletionMixin, Widget):
        ...

    assert_mixin_order(
        ToolPanel,
        "_ToolPanelKindMixin",
        "_ToolPanelActionsMixin",
        "_ToolPanelCompletionMixin",
    )
"""
from __future__ import annotations


def assert_mixin_order(cls: type, *expected_names: str) -> None:
    """Assert that *expected_names* appear in this relative order in *cls.__mro__*.

    Args:
        cls: The concrete class whose MRO to inspect.
        *expected_names: Mixin class names that must appear in this relative
            order in cls.__mro__. Names absent from the MRO are silently
            skipped (tolerates optional mixins). At least two present names
            are required for a meaningful ordering check.

    Raises:
        TypeError: if the relative order of any found mixin pair does not
            match the declared order. Uses TypeError (not AssertionError) so
            python -O cannot silence it.

    Example:
        assert_mixin_order(
            ToolPanel,
            "_ToolPanelKindMixin",
            "_ToolPanelActionsMixin",
            "_ToolPanelCompletionMixin",
        )
    """
    mro_names = [c.__name__ for c in cls.__mro__]
    positions = {name: mro_names.index(name) for name in expected_names if name in mro_names}
    # ordered_found: the subset of expected_names that appear in the MRO,
    # sorted by their actual MRO position.
    ordered_found = sorted(positions, key=lambda n: positions[n])
    # expected_found: the same names in the declared order (preserving gaps
    # caused by names absent from the MRO).
    expected_found = [n for n in expected_names if n in positions]
    if ordered_found != expected_found:
        raise TypeError(
            f"{cls.__name__} mixin MRO out of order. "
            f"Expected order: {list(expected_names)}; "
            f"found: {ordered_found} at MRO positions {positions}."
        )
```

**Apply to `tool_panel/_core.py`** — add after `class ToolPanel(...)` body ends (module level):

```python
# tool_panel/_core.py — after class ToolPanel definition
from hermes_cli.tui._mixin_check import assert_mixin_order
assert_mixin_order(
    ToolPanel,
    "_ToolPanelKindMixin",
    "_ToolPanelActionsMixin",
    "_ToolPanelCompletionMixin",
)
```

**Apply to `input/widget.py`** — add after `class HermesInput(...)` body ends (module level):

```python
# input/widget.py — after class HermesInput definition
from hermes_cli.tui._mixin_check import assert_mixin_order
assert_mixin_order(
    HermesInput,
    "_HistoryMixin",
    "_AutocompleteMixin",
    "_PathCompletionMixin",
)
```

---

## 4. Scope

### In scope
- `tooltip.py:106-114` — add `super().on_unmount()`.
- `animation.py:338-340` — add `super().on_unmount()`.
- `overlays/_modal_mixin.py:77` — add `super().on_mount()`.
- `overlays/_modal_mixin.py:94` — add `super().on_unmount()`.
- New module `hermes_cli/tui/_mixin_check.py` — `assert_mixin_order(cls, *names)`.
- `tool_panel/_core.py` — call `assert_mixin_order(ToolPanel, ...)` after class body.
- `input/widget.py` — call `assert_mixin_order(HermesInput, ...)` after class body.
- `tests/tui/test_mixin_lifecycle_chaining.py` — new test file (K1–K5).
- `tests/tui/test_invariants.py` — ILMIXIN-1 invariant gate (K4 encoded here).

### Out of scope
- `ManagedTimerMixin.on_unmount` — already chains via `getattr(super(), "on_unmount", None)`.
- `HermesInput.on_unmount` (widget.py:252) — not a mixin class; concrete widget cleanup only.
- Any changes to `ToolHeader` itself — the bug is in `TooltipMixin`; `ToolHeader` requires no edits.
- `on_show` / `on_hide` — no mixin in `hermes_cli/tui/` defines either.

---

## 5. Implementation order

1. Create `hermes_cli/tui/_mixin_check.py` (no imports from the TUI package; no circular import risk).
2. Fix `tooltip.py` (`super().on_unmount()`).
3. Fix `animation.py` (`super().on_unmount()`).
4. Fix `overlays/_modal_mixin.py` (`super().on_mount()` + `super().on_unmount()`).
5. Add `assert_mixin_order` calls at module level in `tool_panel/_core.py` and `input/widget.py` (after the respective class definitions). Import `_mixin_check` locally at the call site to avoid adding a top-level import that could affect module loading order.
6. Write `test_mixin_lifecycle_chaining.py` (K1–K5).
7. Add ILMIXIN-1 gate to `test_invariants.py`.

Steps 2–4 must precede step 7 (gate must pass immediately after addition).

---

## 6. Tests

All tests go in `tests/tui/test_mixin_lifecycle_chaining.py` unless noted.

**K1 — `_pulse_stop` is called on ToolHeader unmount.**
Construct a stub `ToolHeader` in a minimal Textual app via `run_test`. Call `_pulse_start()` after mount so `_pulse_timer` is non-None. Unmount the widget. Assert `_pulse_timer is None` (set to `None` by `_pulse_stop`). This confirms the chain `TooltipMixin.on_unmount → super() → PulseMixin.on_unmount → _pulse_stop()` executes.

**K2 — No stale AnimationClock callback after ToolHeader unmount.**
In a `run_test` context, replace `app._anim_clock` with a `MagicMock`. `_pulse_start()` calls `clock.subscribe(1, self._pulse_step)` and stores the return value as `self._pulse_timer`. Configure the mock so `clock.subscribe.return_value` is a `MagicMock` with a `.stop()` method. After mounting, call `_pulse_start()` so `_pulse_timer` is set to the mock subscription. Unmount the widget. Assert `_pulse_timer` is `None` (set by `_pulse_stop`) AND that `clock.subscribe.return_value.stop` was called once. Both assertions are required: the first confirms `_pulse_stop` ran; the second confirms the subscription handle was stopped, not just discarded.

**K3 — Both mixin cleanup methods fire on unmount (unit test, no app).**
Use a fake base instead of real `Widget` — real `Widget.__init__` requires the Textual framework and cannot be instantiated without an app:
```python
class FakeWidget:
    def on_unmount(self) -> None:
        pass  # chain terminator

class Stub(TooltipMixin, PulseMixin, FakeWidget):
    pass
```
Create a `Stub()` instance directly (no app, no `run_test`). Before calling `on_unmount()`: (a) set `instance._tooltip_timer = None` to satisfy the timer-stop guard in `TooltipMixin.on_unmount`, and (b) replace `instance._dismiss_tooltip` and `instance._pulse_stop` with `Mock()` objects. Then call `instance.on_unmount()`. Assert `instance._dismiss_tooltip` was called exactly once and `instance._pulse_stop` was called exactly once. Patching both methods before the call is required — patching after would not observe the call. This test verifies the super chain without requiring a full Textual app.

**K4 — ILMIXIN-1 invariant gate** (encoded in `tests/tui/test_invariants.py` as `TestILMIXIN1`).
AST sweep: for every `*.py` file under `hermes_cli/tui/`, for every class whose name ends in `Mixin` and that defines `def on_unmount` or `def on_mount`:
- The last statement of the function body, OR the last statement inside any `finally` block, must be a `super().<method>()` call.
- Tag `# il-mixin-1-exempt` on the `def` line is allowed with a comment explaining why the chain is intentionally terminal (e.g., a mixin that explicitly must stop the chain — document the caller that relies on this).
- `ManagedTimerMixin.on_unmount` uses `getattr(super(), "on_unmount", None); if callable(parent_fn): parent_fn()` which is functionally equivalent. Tag it `# il-mixin-1-exempt: uses getattr pattern for optional-super compatibility` and exclude from the AST check.

**K5 — `assert_mixin_order` raises `TypeError` on wrong order.**
```python
from hermes_cli.tui._mixin_check import assert_mixin_order

class A: pass
class B: pass
class C: pass

class Good(A, B, C): pass
class Bad(B, A, C): pass

assert_mixin_order(Good, "A", "B", "C")  # must not raise

with pytest.raises(TypeError, match="mixin MRO out of order"):
    assert_mixin_order(Bad, "A", "B", "C")
```
Also verify that missing names are skipped (no `TypeError` if a name is absent from the MRO).

---

## 7. Invariant gate

`TestILMIXIN1` (encoded in `test_invariants.py`):

For every class in `hermes_cli/tui/**/*.py` whose name ends in `Mixin` and that defines `def on_unmount` or `def on_mount`:

- The AST checker must find a `super().<method>()` call as either:
  a. The last statement of the function body, or
  b. The last statement inside a `finally` block within the function body.
- Exemption tag: `# il-mixin-1-exempt` on the `def` line (must include a comment explaining why).
- Pre-tagged exemptions at time of spec writing:
  - `ManagedTimerMixin.on_unmount` — uses `getattr(super(), ...)` optional-super pattern.

---

## 8. Risks

**Chain termination break:** if any pre-existing mixin defined `on_unmount` *without* `super()` and a concrete subclass relied on the chain stopping there, adding `super()` changes behaviour. The audit in Section 2 found no such case (all mixins that previously called `super()` were already doing so; the broken ones are purely additive fixes). Verify after each mixin fix that existing targeted tests still pass before proceeding to the next file.

**`ModalOverlayMixin.on_mount` early-return path:** The `if not self._push_modal_on_mount: return` branch previously never called `super()`. The fix adds `super().on_mount()` to that branch too. Verify that permanent overlays (those with `_push_modal_on_mount=False`) do not break — `Widget.on_mount` is a no-op in Textual 8.x, so calling it is safe.

---

## 9. Acceptance

- All 5 tests (K1–K5) pass.
- ILMIXIN-1 passes on the whole `hermes_cli/tui/` tree.
- `assert_mixin_order` fires at import of `tool_panel/_core.py` and `input/widget.py`; import succeeds (correct order declared).
- Manual verification: create 10 `ToolHeader` instances in a test app, call `_pulse_start()` on each, dismiss all — `len(app._anim_clock._subscribers)` (a private dict on `AnimationClock`) does not grow after dismissal. This attribute is internal; if the name changes, use `len([s for s in gc.get_referrers(app._anim_clock) if callable(s)])` as a fallback probe. The intent is confirming no subscriber references are retained.
