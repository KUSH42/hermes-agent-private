# Streaming Pipeline — Reduced-Motion Gate Spec

**Status:** APPROVED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** H7, L8 from `docs/audit_streaming_typewriter_2026-04-25.md`
**Test file:** `tests/tui/test_reduced_motion_gate.py`
**Estimated tests:** 7

---

## Summary

Reduced-motion is honored per-widget (`WriteFileBlock`, `ThinkingWidget`) but not in
`LiveLineWidget` (cursor blink keeps firing). Worse, `app.py` reads the env var and the
config file independently with no synchronization, so widgets that mount during config
load can see the stale env value. This spec promotes reduced-motion to a single resolved
state, exposes it via `app.is_reduced_motion()`, and routes the existing per-widget checks
through it.

---

## H7 — LiveLineWidget cursor blink ignores reduced-motion

### Problem

`hermes_cli/tui/widgets/renderers.py` `LiveLineWidget.on_mount` (lines 345–360) sets
`_blink_enabled` from `_cursor_blink_enabled()` without consulting reduced-motion.
The blink timer is created lazily in `feed()` (lines 461–472) gated on `_blink_enabled`,
so overriding `_blink_enabled` in `on_mount` is sufficient to suppress the timer.
`reduced-motion` CSS class on the app is never checked.

### Fix

In `on_mount`, after the existing `_blink_enabled` assignment, add the reduced-motion gate:

```python
def on_mount(self) -> None:
    ...
    self._blink_enabled: bool = _cursor_blink_enabled()
    # Suppress blink entirely when app requests reduced motion.
    if self._blink_enabled and getattr(self.app, "is_reduced_motion", lambda: False)():
        self._blink_enabled = False
```

Also handle runtime toggle: add a `on_reduced_motion_changed` handler that stops the
active blink timer if motion is being disabled:

```python
def on_reduced_motion_changed(self, message: ReducedMotionChanged) -> None:
    if message.enabled:
        # Reduced motion turned on — kill any running blink timer.
        self._blink_enabled = False
        if getattr(self, "_blink_timer", None) is not None:
            self._blink_timer.stop()
            self._blink_timer = None
    else:
        # Reduced motion turned off — restore blink setting from config.
        self._blink_enabled = _cursor_blink_enabled()
```

`ReducedMotionChanged` is defined in `hermes_cli/tui/messages.py`:

```python
class ReducedMotionChanged(Message):
    """Posted on app when the reduced-motion state changes at runtime."""
    def __init__(self, enabled: bool) -> None:
        super().__init__()
        self.enabled = enabled
```

### Tests (4)

- `test_blink_timer_not_created_when_reduced_motion` — app with `reduced-motion` class
  (`is_reduced_motion()` returns True); mount LiveLineWidget; call `feed("x")`;
  assert `widget._blink_timer is None`.
- `test_blink_timer_created_when_motion_allowed` — happy path; `is_reduced_motion()`
  returns False; call `feed("x")`; assert `widget._blink_timer is not None`.
- `test_blink_timer_stops_on_runtime_toggle_to_reduced_motion` — start with motion
  allowed; manually set `widget._blink_timer = mock_timer`; emit
  `ReducedMotionChanged(enabled=True)`; assert `mock_timer.stop()` called and
  `widget._blink_timer is None`.
- `test_blink_re_enabled_on_runtime_toggle_to_motion_allowed` — start reduced-motion;
  emit `ReducedMotionChanged(enabled=False)`; assert `widget._blink_enabled is True`.

---

## L8 — Reduced-motion config double-read

### Problem

`hermes_cli/tui/app.py`:
- Line 512: `self._reduced_motion = bool(_os.environ.get("HERMES_REDUCED_MOTION"))` —
  **bug**: `bool(os.environ.get(...))` is True for *any* non-empty string, including
  `"0"` and `"false"`.
- Lines 780–786: `add_class("reduced-motion")` is called twice — once from env var (line
  780) and once from config file (line 785) — inside a method that runs after `__init__`.
  Widgets mounting between `__init__` and this method see the stale env-only value.
  The config-read try/except at line 787 is a bare `except Exception: pass`, violating
  project exception rules.

### Fix

Resolve once. Establish precedence: **config > env > default(False)**. Resolution happens
in `__init__`, replacing both the line-512 init and the lines-780–786 double-read:

```python
def __init__(self, ...):
    ...
    self._reduced_motion = self._resolve_reduced_motion()
    if self._reduced_motion:
        self.add_class("reduced-motion")

def _resolve_reduced_motion(self) -> bool:
    import os as _os
    try:
        from hermes_cli.config import read_raw_config
        cfg = read_raw_config().get("tui", {}).get("reduced_motion")
        if cfg is not None:
            return bool(cfg)
    except Exception:
        logger.warning("_resolve_reduced_motion: failed to read config", exc_info=True)
    env = _os.environ.get("HERMES_REDUCED_MOTION")
    if env is not None:
        return env.lower() in ("1", "true", "yes")
    return False

def is_reduced_motion(self) -> bool:
    return self._reduced_motion
```

Remove the duplicate env + config reads (lines 780–788) from `HermesApp.on_mount`.
Remove the bare `except Exception: pass` — it is replaced by the logged exception in
`_resolve_reduced_motion`.

Runtime toggle (e.g., from a settings panel) calls `set_reduced_motion(value)`, which
updates the flag, the class, and posts `ReducedMotionChanged(value)`:

```python
def set_reduced_motion(self, enabled: bool) -> None:
    self._reduced_motion = enabled
    if enabled:
        self.add_class("reduced-motion")
    else:
        self.remove_class("reduced-motion")
    self.post_message(ReducedMotionChanged(enabled))
```

Import `ReducedMotionChanged` from `hermes_cli.tui.messages`.

### Tests (3)

- `test_resolve_precedence_config_wins` — monkeypatch `read_raw_config` to return
  `{"tui": {"reduced_motion": True}}`; set env `HERMES_REDUCED_MOTION=0`;
  assert `_resolve_reduced_motion()` returns `True`.
- `test_resolve_precedence_env_used_when_no_config` — monkeypatch `read_raw_config`
  to return `{}`; set env `HERMES_REDUCED_MOTION=true`;
  assert `_resolve_reduced_motion()` returns `True`.
- `test_set_reduced_motion_posts_message` — construct app; call
  `set_reduced_motion(True)`; assert `ReducedMotionChanged.enabled == True` was posted,
  `"reduced-motion"` in `app.classes`.

---

## Implementation order

1. **L8 first** — add `ReducedMotionChanged` to `messages.py`; add `_resolve_reduced_motion`,
   `is_reduced_motion`, `set_reduced_motion` to `app.py`; remove double-read.
2. **H7 second** — add `on_mount` gate and `on_reduced_motion_changed` handler to
   `LiveLineWidget`; import `ReducedMotionChanged` in `renderers.py`.

Both small. Land in two consecutive commits.

---

## Test file layout

```python
# tests/tui/test_reduced_motion_gate.py

class TestL8ResolverAndAPI: ...        # 3 tests
class TestH7LiveLineGate: ...          # 4 tests
# Total: 7 tests
```

Resolver tests use `monkeypatch` for env + a monkeypatched `read_raw_config`. Widget
tests mock `app.is_reduced_motion` on a minimal app stub passed to the widget.
