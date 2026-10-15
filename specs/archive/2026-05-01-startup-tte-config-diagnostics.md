# Startup — TTE Config & Diagnostics Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-01
**Branch base:** `feat/textual-migration`
**Addresses:** STT-M1, STT-M4, STT-L3, STT-NIT-FPS
**Test file:** `tests/tui/test_startup_tte_config.py`
**Estimated tests:** 12

---

## Summary

Replaces the hardcoded TTE wall-time and frame-rate constants with config
keys, widens the producer-teardown error severity rules so normal
shutdowns no longer log WARNING, and adds an INFO-level diagnostic when
TTE is configured but the optional dependency is missing. Touches
`config.py`, `cli.py`, `tte_runner.py`. No behavioural change in the happy
path.

---

## STT-M1 — `MAX_WALL_S` and `MAX_FRAMES` belong in config

### Problem

`cli.py:4609-4610`:

```python
MAX_FRAMES = 3000
MAX_WALL_S = 30.0  # long effects (decrypt=15s, matrix=21s) must run to completion
```

Hardcoded. Future effects with longer natural runtimes get truncated, and
users on slow terminals cannot lower the cap to recover early.

### Fix

Add two keys to `display.startup_text_effect` in `config.py` defaults
(currently at line 836):

```yaml
display:
  startup_text_effect:
    enabled: true
    effect: matrix
    max_wall_s: 30.0   # NEW — hard cap on total TTE wall time
    max_frames: 3000   # NEW — hard cap on frames produced
    fps: 60            # NEW (also covers STT-NIT-FPS)
    params: {}
```

`HermesCLI._play_tte_in_output_panel` reads these from
`self._get_startup_text_effect_config()` (extend its return type from the
current `tuple[str, dict]` to the `_StartupTteConfig` dataclass below).

Define `_StartupTteConfig` at **module level** in `cli.py` (before the
`HermesCLI` class):

```python
@dataclass(frozen=True)
class _StartupTteConfig:
    effect_name: str
    params: dict
    max_wall_s: float
    max_frames: int
    fps: int
```

`_get_startup_text_effect_config` builds the config with explicit range
validation (clamp + WARNING) before constructing the dataclass:

```python
def _get_startup_text_effect_config(self) -> _StartupTteConfig | None:
    ...
    def _clamp(value, lo, hi, key):
        if not (lo <= value <= hi):
            logger.warning(
                "TTE config: %s=%r out of range [%s, %s]; clamping",
                key, value, lo, hi,
            )
            return max(lo, min(hi, value))
        return value

    raw_wall_s = float(effect_cfg.get("max_wall_s", 30.0))
    raw_frames = int(effect_cfg.get("max_frames", 3000))
    raw_fps = int(effect_cfg.get("fps", 60))
    return _StartupTteConfig(
        effect_name=effect_name,
        params=dict(params),
        max_wall_s=_clamp(raw_wall_s, 1.0, 600.0, "max_wall_s"),
        max_frames=_clamp(raw_frames, 100, 100_000, "max_frames"),
        fps=_clamp(raw_fps, 1, 240, "fps"),
    )
```

**Call-site update required:** `_play_startup_text_effect` at `cli.py:4397`
currently destructures the return value as a 2-tuple:

```python
effect_name, params = effect_cfg  # must become:
effect_name, params = effect_cfg.effect_name, effect_cfg.params
```

**`_play_tte_in_output_panel` signature change:** pass the full
`_StartupTteConfig` instead of separate `effect_name`/`params` arguments.
The internal `MAX_FRAMES`, `MAX_WALL_S`, and `_frame_interval` derive from
the config object:

```python
# Before:
def _play_tte_in_output_panel(
    self, effect_name: str, plain_hero: str, params: dict
) -> bool:
    ...
    MAX_FRAMES = 3000
    MAX_WALL_S = 30.0
    _frame_interval = 1.0 / 60

# After:
def _play_tte_in_output_panel(
    self, cfg: _StartupTteConfig, plain_hero: str
) -> bool:
    ...
    MAX_FRAMES = cfg.max_frames
    MAX_WALL_S = cfg.max_wall_s
    _frame_interval = 1.0 / max(1, cfg.fps)
    # (and pass cfg.effect_name / cfg.params where effect_name / params were used)
```

Update both call sites in `_play_startup_text_effect`:

```python
# TUI path — cli.py:4404
return self._play_tte_in_output_panel(effect_cfg, plain_hero)

# Non-TUI path — cli.py:4408 — still uses run_effect; forward fields directly:
rendered = run_effect(effect_cfg.effect_name, plain_hero, params=effect_cfg.params)
```

Validation:

| Key          | Type  | Range       | On invalid              |
|--------------|-------|-------------|-------------------------|
| `max_wall_s` | float | 1.0 – 600.0 | clamp + log WARNING     |
| `max_frames` | int   | 100 – 100000| clamp + log WARNING     |
| `fps`        | int   | 1 – 240     | clamp + log WARNING     |

### Tests (5)

- `test_default_max_wall_s_is_30s` — config without override returns 30.0.
- `test_max_wall_s_clamped_to_range` — config sets `max_wall_s: 9999`;
  resolver clamps to 600.0 and logs WARNING.
- `test_fps_clamped_below_one_to_one` — config sets `fps: 0`; resolver
  returns 1 and logs WARNING.
- `test_fps_clamped_above_max_to_240` — config sets `fps: 999`; resolver
  returns 240 and logs WARNING.
- `test_producer_loop_honours_configured_caps` — patch config to
  `max_wall_s: 0.5, max_frames: 5`; loop exits within 0.6s wall time and
  has yielded ≤ 5 frames.

---

## STT-NIT-FPS — `_frame_interval` derives from configured fps

### Problem

`cli.py:4658`:

```python
_frame_interval = 1.0 / 60      # sole frame pacer; TTE's internal frame_rate is disabled
```

Hardcoded 60 fps producer pacing is opaque to users on slow terminals
(60 fps × splice cost saturates the event loop on low-end hardware) and
opaque to high-refresh-rate terminals.

### Fix

```python
_frame_interval = 1.0 / max(1, _cfg.fps)
```

where `_cfg` is the resolved `_StartupTteConfig` from STT-M1.

### Tests (1)

- `test_frame_interval_uses_configured_fps` — construct a `_StartupTteConfig`
  with `fps=30` and assert that `1.0 / cfg.fps ≈ 0.0333` (i.e. the pacer
  formula `1.0 / max(1, cfg.fps)` is correct). The actual interval is
  computed inline in `_play_tte_in_output_panel` from `_cfg.fps`; the test
  verifies the formula, not the loop execution, so no mounted DOM is required.
  A complementary integration note: running the full producer requires
  `_hermes_app` + `STARTUP_BANNER_READY` and is out of scope for the unit
  test file.

---

## STT-M4 — Widen producer-teardown debug branch

### Problem

`HermesCLI._handle_tte_producer_exc` (cli.py:4564) only routes
`CancelledError` and the specific RuntimeError text `"Event loop is
closed"` to DEBUG. Other normal-teardown races escalate to WARNING:

- `RuntimeError("no running event loop")` raised by `call_from_thread`
  when the loop has stopped but is not yet closed.
- `RuntimeError("There is no current event loop in thread ...")`.
- Any exception raised after `app.is_running` flips False but the loop
  hasn't shut down — STT-L1's break-on-shutdown will reduce these but a
  race window remains.

Effect: Ctrl+C during startup TTE produces noisy WARNING logs even when
the teardown is normal and the user did nothing wrong.

### Fix

Treat a closed/stopped event loop as a structural teardown signal and
route all loop-related RuntimeErrors to DEBUG. Any other exception still
escalates to WARNING.

Define `_LOOP_TEARDOWN_RUNTIME_ERRORS` at **module level** in `cli.py`
(near `_StartupTteConfig`):

```python
# cli.py — module level
_LOOP_TEARDOWN_RUNTIME_ERRORS = (
    "Event loop is closed",
    "no running event loop",
    "no current event loop",
)

@staticmethod
def _handle_tte_producer_exc(exc: BaseException) -> None:
    if isinstance(exc, concurrent.futures.CancelledError):
        logger.debug("TTE frame producer cancelled at teardown", exc_info=True)
        return
    if isinstance(exc, RuntimeError):
        msg = str(exc)
        if any(token in msg for token in _LOOP_TEARDOWN_RUNTIME_ERRORS):
            logger.debug("TTE frame producer hit loop teardown: %s", msg, exc_info=True)
            return
    logger.warning("TTE frame error: %s", exc, exc_info=True)
```

### Behavior table

| Exception                                            | Severity |
|------------------------------------------------------|----------|
| `concurrent.futures.CancelledError`                  | DEBUG    |
| `RuntimeError("Event loop is closed")`               | DEBUG    |
| `RuntimeError("no running event loop")`              | DEBUG    |
| `RuntimeError("no current event loop in thread X")`  | DEBUG    |
| `RuntimeError("something else")`                     | WARNING  |
| Any other `Exception`                                | WARNING  |

### Tests (4)

- `test_cancelled_error_logs_debug` — call helper with
  `CancelledError()`; capture log; severity == DEBUG.
- `test_loop_teardown_runtime_errors_log_debug` — parametrize over the
  three teardown messages; all DEBUG.
- `test_unrelated_runtime_error_logs_warning` — pass
  `RuntimeError("disk full")`; severity == WARNING.
- `test_arbitrary_exception_logs_warning` — pass `ValueError("x")`;
  severity == WARNING.

---

## STT-L3 — Log when TTE is configured but unavailable

### Problem

`tte_runner.iter_frames` (tte_runner.py:129) silently returns on
`ImportError`:

```python
try:
    mod = importlib.import_module(spec[0])
    cls = getattr(mod, spec[1])
except ImportError:
    return
```

Caller observes empty generator → `rendered_any=False` →
`_set_tui_startup_banner_static` runs. From a user's perspective: they
configured `enabled: true, effect: matrix`, no animation plays, no log.
Indistinguishable from a config bug.

### Fix

Log INFO once per process when the TTE library is missing.

```python
# tte_runner.py — module scope
_TTE_MISSING_LOGGED = False

def iter_frames(effect_name, text, skin=None, params=None):
    global _TTE_MISSING_LOGGED
    spec = resolve_effect(effect_name)
    if spec is None:
        return
    try:
        mod = importlib.import_module(spec[0])
        cls = getattr(mod, spec[1])
    except ImportError:
        if not _TTE_MISSING_LOGGED:
            _log.info(
                "TTE animation requested (%s) but terminaltexteffects "
                "is not installed. Install with: pip install \"hermes-agent[fun]\"",
                effect_name,
            )
            _TTE_MISSING_LOGGED = True
        return
    ...
```

`run_effect` (tte_runner.py:275) already prints to stdout in the non-TUI
path; that path is fine. Only the TUI iter_frames path was silent.

**Scope note:** `getattr(mod, spec[1])` may also raise `AttributeError`
(class missing from module). This is outside the scope of STT-L3; leave it
for a follow-up if observed in the wild.

**Test isolation:** `_TTE_MISSING_LOGGED` is module-level state. Each test
that touches it must reset it via `monkeypatch.setattr`:

```python
monkeypatch.setattr(tte_runner, "_TTE_MISSING_LOGGED", False)
```

Apply this in a `@pytest.fixture(autouse=True)` scoped to
`TestTteMissingDiagnostics`, or as the first line of each test:

```python
import pytest
from hermes_cli.tui import tte_runner

class TestTteMissingDiagnostics:
    @pytest.fixture(autouse=True)
    def reset_tte_missing_flag(self, monkeypatch):
        monkeypatch.setattr(tte_runner, "_TTE_MISSING_LOGGED", False)
```

### Tests (2)

- `test_iter_frames_logs_info_when_tte_missing` — reset `_TTE_MISSING_LOGGED`
  via `monkeypatch`; patch `importlib.import_module` to raise `ImportError`;
  capture log; assert one INFO record matches expected message.
- `test_iter_frames_logs_only_once_per_process` — reset flag; call
  `iter_frames` twice with TTE missing; assert only one INFO record emitted.

---

## Implementation order

1. **STT-M1** + **STT-NIT-FPS** together — both require the same config
   plumbing. Land in one PR.
2. **STT-M4** — independent; small.
3. **STT-L3** — independent; small.

---

## Test file layout

```python
# tests/tui/test_startup_tte_config.py

class TestConfigResolution:        # 5 tests (STT-M1)
class TestFpsPacing:               # 1 test  (STT-NIT-FPS)
class TestProducerExceptionRouting:# 4 tests (STT-M4)
class TestTteMissingDiagnostics:   # 2 tests (STT-L3)
# Total: 12 tests
```

All tests use `_FakeInput` / `types.SimpleNamespace` / direct calls into
`HermesCLI._handle_tte_producer_exc` and
`hermes_cli.tui.tte_runner.iter_frames`. No mounted DOM required.
