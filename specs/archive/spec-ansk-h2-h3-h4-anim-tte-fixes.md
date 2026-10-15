# Anim/TTE Fixes — ANSK-H2 + ANSK-H3 + ANSK-H4

**Status:** IMPLEMENTED
**Date:** 2026-05-03
**Branch base:** `feat/textual-migration`
**Addresses:** ANSK-H2, ANSK-H3, ANSK-H4, ANSK-M7 (`audit_2026-05-03_anim_skin_tte.md`)
**Test file:** `tests/tui/test_ansk_h2_h3_h4_anim_tte_fixes.py`
**Estimated tests:** 11

---

## Summary

Three HIGH findings in the anim/TTE subsystem:

- **ANSK-H2** — `TTEWidget._run_animation` reads `self._done_event` in its
  `finally` block instead of a local capture. A rapid-fire `play()`→`play()`
  call can have the first worker's `finally` clobber the second worker's
  `_done_event`, leaking the event or stranding callers that wait on it.
- **ANSK-H3** — `ThinkingWidget._load_config` has a bare `except Exception: pass`
  with only a behavioural comment. A YAML parse error or schema mutation runs
  the widget with silent all-default config — zero diagnostic for the user.
- **ANSK-H4 + M7** — `tte_runner._apply_effect_params` is annotated `-> None`
  but returns `bool`; two early-return paths return `None`, making
  `has_colors_override` falsy by accident when the config is absent. The same
  function (and `run_effect`) uses `print()` inside the inline-TUI worker path,
  corrupting the live frame buffer.

All three are isolated to `tte_widget.py`, `thinking.py`, and `tte_runner.py`.
No new state, no API surface changes.

---

## Issues

### ANSK-H2 — `_run_animation` reads `self._done_event` in `finally` instead of a local

**Site:** `hermes_cli/tui/widgets/tte_widget.py:65–94`

**Problem:** The worker's `finally` block reads `self._done_event` at teardown
time rather than the value that was current at worker entry. The race:

1. Worker A starts. `self._done_event` = event-A.
2. `play()` is called again while A is mid-teardown.
3. `play()` calls `self.stop()` → `stop()` sets event-A, sets `self._done_event = None`.
4. `play()` assigns `self._done_event = event-B`.
5. Worker B starts.
6. Worker A's `finally` runs: reads `self._done_event` = event-B, calls `event-B.set()` and `self._done_event = None`.
7. Worker B's `finally` runs: `self._done_event` is now `None` — event-B never signalled again.
   Caller waiting on event-B is stranded if it hasn't already been woken.

**Fix — capture `done_event` as a local at worker entry:**

```python
@work(thread=True, exclusive=True)
def _run_animation(
    self,
    effect_name: str,
    text: str,
    params: dict[str, object] | None = None,
) -> None:
    """Background worker — generates TTE frames and pushes to UI."""
    done_event = self._done_event  # capture once; avoids racing with play()/stop()
    try:
        from hermes_cli.tui.tte_runner import iter_frames
        from textual import constants as _tc

        _frame_interval = 1.0 / _tc.MAX_FPS
        _next_t = time.monotonic()
        for frame in iter_frames(effect_name, text, params=params):
            if not self.is_mounted:
                return
            rich_text = Text.from_ansi(frame)
            self.app.call_from_thread(self._update_frame, rich_text)
            _next_t += _frame_interval
            _sleep = _next_t - time.monotonic()
            if _sleep > 0:
                time.sleep(_sleep)
    except Exception:
        _log.debug("TTEWidget animation error", exc_info=True)
    finally:
        if self.is_mounted:
            self.app.call_from_thread(self.remove_class, "active")
        if done_event is not None:
            done_event.set()
```

Note: `self._done_event = None` is removed from the `finally` block — the
instance field is managed by `stop()` and `play()`, not by the worker. The
worker only needs to signal the local event it was given at start.

**Behavior table:**

| Scenario | Before | After |
|---|---|---|
| Normal single play → done | `self._done_event.set()` in finally — correct | `done_event.set()` from local capture — same result |
| `play()` called twice rapidly | Worker A's finally may set and null event-B; worker B stranded | Each worker signals its own captured event; no cross-contamination |
| `stop()` called mid-worker | `stop()` sets and nulls `self._done_event`; worker finally reads `None`, skips — safe | Same: worker finally uses local, `stop()` already set it — `done_event.set()` is idempotent |

**Tests (`TestANSKH2`):**
- `test_run_animation_done_event_set_on_completion` — mock `iter_frames` to
  yield one frame; verify `done_event.set()` is called after worker completes.
- `test_run_animation_done_event_not_clobbered_by_stop` — set up stub where
  `stop()` is called mid-worker (simulate by having iter_frames call
  `widget.stop()` during iteration); assert the original caller's event was
  set exactly once.
- `test_run_animation_done_event_none_is_safe` — pass `done_event=None` to
  `play()` (i.e. `self._done_event` is None); worker runs and finishes without
  raising.

---

### ANSK-H3 — `ThinkingWidget._load_config` bare `except Exception: pass`

**Site:** `hermes_cli/tui/widgets/thinking.py:505-507`

**Problem:**
```python
except Exception:
    pass  # use defaults
```

Project rule (`.claude/CLAUDE.md`): every `except` block must re-raise, log
with `exc_info=True`, or have a comment explaining *why* the swallow is
correct. "use defaults" is a behavioural description, not a justification. A
YAML parse error or schema change silently drops all user config — the widget
runs on hardcoded defaults with no diagnostic.

**Fix — replace with a warning log:**

```python
except Exception:
    _log.warning(
        "ThinkingWidget._load_config: config read failed, using defaults",
        exc_info=True,
    )
```

The swallow itself is correct (defaults work, widget is not broken), but the
user and developer need visibility. `_log.warning` with `exc_info=True`
satisfies the project rule.

**Behavior table:**

| Scenario | Before | After |
|---|---|---|
| Config file valid | No exception — no change | No change |
| Config file has YAML parse error | Silent; all-default config | Warning logged with full traceback; all-default config |
| `read_raw_config` import fails | Silent; all-default config | Warning logged; all-default config |

**Tests (`TestANSKH3`):**
- `test_load_config_logs_warning_on_exception` — patch `read_raw_config` to
  raise `ValueError("bad yaml")`; call `_load_config()`; assert
  `_log.warning` was called with `exc_info=True`; assert widget still holds
  default values.
- `test_load_config_succeeds_normally` — patch `read_raw_config` to return a
  valid config dict; call `_load_config()`; assert `_cfg_mode` is set from
  config, no exception.
- `test_load_config_noop_when_already_loaded` — set `_cfg_loaded = True`;
  call `_load_config()`; assert `read_raw_config` never called.

---

### ANSK-H4 + M7 — `_apply_effect_params` wrong return type + `print()` in worker path

**Site:** `hermes_cli/tui/tte_runner.py:222–256`

**Problem A — wrong return type:**

Signature is `-> None` but the function returns `has_colors_override: bool`
on the normal path (line 256). Two early returns yield implicit `None`:
- `if not params: return` (line 227) → caller gets `None`, `not None == True`,
  skin gradient is skipped when params is empty/falsy
- `if cfg is None: return` (line 231-233) → same issue

The caller at line 151 branches on the return value:
```python
if color_cls is not None and cfg and hasattr(cfg, "final_gradient_stops") and not has_colors_override:
```
When `has_colors_override` is `None`, `not None == True`, so the skin
gradient is never applied when params is absent. This is likely the intended
behavior in practice (no params = no override), but it's fragile and should
be explicit.

**Problem B — `print()` in inline TUI worker path (ANSK-M7):**

`_apply_effect_params` is called from both:
1. `run_effect()` — CLI path, Textual suspended, `print()` is safe
2. `iter_frames()` → `TTEWidget._run_animation` — inline TUI worker, Textual
   **not** suspended, `print()` writes to raw stdout and corrupts the live
   frame buffer

**Fix A — change `-> None` to `-> bool`, fix early returns:**

```python
def _apply_effect_params(
    effect_name: str,
    effect: object,
    color_cls: type | None,
    params: dict[str, object] | None,
) -> bool:
    """Validate and apply supported config params to an instantiated effect.

    Returns True if a ``final_gradient_stops`` override was applied (skin
    gradient should be skipped); False otherwise.
    """
    if not params:
        return False
    cfg = getattr(effect, "effect_config", None)
    if cfg is None:
        _log.warning("tte_runner: effect %r does not expose configurable params", effect_name)
        return False
    ...
    return has_colors_override
```

**Fix B — replace `print()` with `_log.warning()` in `_apply_effect_params`:**

All four `print()` calls in `_apply_effect_params` (lines 233, 242, 245, 252)
must become `_log.warning(...)`. The `print()` calls in `run_effect` at lines
~317–319 are in the CLI path where Textual is suspended and are safe to keep.

**Behavior table:**

| Scenario | Before | After |
|---|---|---|
| `params=None` or `params={}` → no override | Returns `None` (implicit); `not None == True` → skin gradient applied | Returns `False` explicitly; same result — annotation is now honest |
| `cfg is None` → effect not configurable | Returns `None` (implicit); `not None == True` → skin gradient applied; no diagnostic | Returns `False` explicitly; `_log.warning` emitted — same gradient behavior, now diagnosable |
| `final_gradient_stops` key in params | Returns `True`; skin gradient skipped; `print()` to stdout | Returns `True`; skin gradient skipped; `_log.warning` — no TUI corruption |
| Unknown param key in inline worker | `print()` to stdout → corrupts TUI frame | `_log.warning(...)` → clean |

Note: `not None` and `not False` are both `True` in Python, so the early-return
`None` paths do not cause incorrect gradient behavior today — this is a type
annotation correctness fix plus the `print()` elimination.

**Tests (`TestANSKH4`):**
- `test_apply_effect_params_no_params_returns_false` — call with `params=None`;
  assert return value is `False` (not `None`).
- `test_apply_effect_params_no_cfg_returns_false_and_logs` — mock effect with
  no `effect_config`; assert returns `False`, `_log.warning` called.
- `test_apply_effect_params_colors_override_returns_true` — pass
  `params={"final_gradient_stops": [...]}` with a mock cfg; assert returns
  `True`.
- `test_apply_effect_params_no_print_in_worker_path` — patch `builtins.print`
  to raise; call `_apply_effect_params` with an unknown key; assert no
  exception (i.e., `print` was not called).
- `test_has_colors_override_false_allows_skin_gradient` — integration: call
  `iter_frames` (or mock it) with `params=None`; verify the skin gradient
  assignment branch is reached.

---

## Implementation order

1. **ANSK-H4 + M7** (`tte_runner.py`) — independent, fixes the `-> bool`
   annotation and eliminates `print()` calls. No dependency on other changes.
2. **ANSK-H2** (`tte_widget.py`) — one-line local capture; independent.
3. **ANSK-H3** (`thinking.py`) — one-line log replacement; independent.

All three are independent — order matters only for test legibility.

---

## Acceptance criteria

- [ ] `_apply_effect_params` annotated `-> bool`; both early returns yield
  `False`; no `print()` calls remain in the function body
- [ ] `_run_animation` captures `done_event = self._done_event` before the
  `try` block; `finally` uses local `done_event`, not `self._done_event`
- [ ] `_load_config` `except Exception` block calls `_log.warning(..., exc_info=True)`
- [ ] All 11 new tests pass
- [ ] `pytest tests/tui/test_ansk_h2_h3_h4_anim_tte_fixes.py` passes
- [ ] No regressions: `pytest tests/tui/test_startup_tte_config_diagnostics.py tests/tui/test_thinking_widget.py` (if they exist)
