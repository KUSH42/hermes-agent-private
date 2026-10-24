# Failure Counter Reset on Success (SPEC-FCR)

**Status:** IMPLEMENTED
**Date:** 2026-05-13
**Branch base:** `feat/textual-migration`
**Addresses:** FCR-1, EH-CFP-1 (CharacterPacer pass-through)
**Priority:** P1
**Test files:** new `tests/tui/test_failure_counter_reset.py`, extend `tests/tui/test_character_pacer.py`
**Estimated tests:** 7

---

## Summary

Three subsystems track failures as a monotonic counter that disables the subsystem at a threshold and never resets on success:

| Subsystem | Counter | Threshold | Module |
|---|---|---|---|
| Drawbraille overlay | `_engine_failure_count` | 3 cumulative | `drawbraille_overlay.py:546,1079` |
| Animation clock | `_subscriber_failures` (per `sub_id`) | 5 cumulative | `animation.py:228` |
| Character pacer | `_reveal_failure_count` | 3 cumulative | `character_pacer.py:131-136` |

A subsystem that briefly hiccups three times anywhere across a multi-hour session is permanently disabled. Hours of correct frames don't clear three flakes. The user sees the surface go dark with no diagnostic. Independently, `CharacterPacer` warns once when `self._app is None`, then `feed()` keeps growing `self._buf` for the lifetime of the pacer (test harness OOM).

This spec adds the success-resets-counter pattern across all three sites and switches `CharacterPacer` to pass-through when `self._app is None`.

---

## FCR-1 — Drawbraille engine failure counter resets on success

### Problem

`hermes_cli/tui/drawbraille_overlay.py:1075-1090` (inside the method that calls `engine.next_frame`):

```python
try:
    with measure("drawbraille_frame"):
        frame_str = engine.next_frame(params)
except Exception:
    self._engine_failure_count += 1
    _log.exception(
        "drawbraille engine %s next_frame failed (count=%d)",
        type(engine).__name__, self._engine_failure_count,
    )
    if self._engine_failure_count >= 3 and not self._failsafe_disable:
        _log.error(
            "drawbraille: disabling overlay after 3 consecutive engine failures (engine=%s)",
            type(engine).__name__,
        )
        self._failsafe_disable = True
    return
params.t += params.dt
```

`_failsafe_disable` is a `bool` field (declared at line 547). Success path does not zero `_engine_failure_count`.

### Fix

Add `self._engine_failure_count = 0` immediately after the try/except block, on the success path (before `params.t += params.dt`):

```python
try:
    with measure("drawbraille_frame"):
        frame_str = engine.next_frame(params)
except Exception:
    self._engine_failure_count += 1
    _log.exception(
        "drawbraille engine %s next_frame failed (count=%d)",
        type(engine).__name__, self._engine_failure_count,
    )
    if self._engine_failure_count >= 3 and not self._failsafe_disable:
        _log.error(
            "drawbraille: disabling overlay after 3 consecutive engine failures (engine=%s)",
            type(engine).__name__,
        )
        self._failsafe_disable = True
    return
self._engine_failure_count = 0  # success: reset cumulative count
params.t += params.dt
```

No other change. `_failsafe_disable` is a bool field, not a method — do not call it.

### Behavior table

| Sequence | `_engine_failure_count` after | `_failsafe_disable` |
|---|---|---|
| 2 failures, 1 success | 0 | False |
| 3 consecutive failures | 3 | True |
| 2 failures, 1 success, 2 failures | 2 | False |
| 5 failures spread across 100 successes | 0 (reset each time) | False |

### Tests (2)

- `TestEngineFailureCounterReset::test_success_resets_counter` — after 2 injected exceptions followed by one success, `_engine_failure_count` equals 0 and `_failsafe_disable` is False
- `TestEngineFailureCounterReset::test_three_consecutive_failures_disables` — after 3 consecutive exceptions with no intervening success, `_failsafe_disable` is True

---

## FCR-2 — AnimationClock subscriber failure counter resets on success

### Problem

`hermes_cli/tui/animation.py:221-237`. The `_subscribers` dict maps `sub_id` (int) to `(divisor, callback)`. The `_subscriber_failures` dict maps `sub_id` (int) to failure count. Success path does not reset the count:

```python
for sub_id, (divisor, callback) in list(self._subscribers.items()):
    if self._tick % divisor != 0:
        continue
    _s0 = _t.perf_counter()
    try:
        callback()
    except Exception:
        n = self._subscriber_failures.get(sub_id, 0) + 1
        self._subscriber_failures[sub_id] = n
        name = self._sub_names.get(sub_id, repr(callback))
        _log.exception("AnimationClock: subscriber #%d %s raised (count=%d)", sub_id, name, n)
        if n >= 5:
            _log.error("AnimationClock: unsubscribing #%d %s after 5 failures", sub_id, name)
            self._subscribers.pop(sub_id, None)
            self._sub_names.pop(sub_id, None)
            self._subscriber_failures.pop(sub_id, None)
        continue
    _s_ms = (_t.perf_counter() - _s0) * 1000
```

### Fix

Add `self._subscriber_failures.pop(sub_id, None)` on the success path, immediately before `_s_ms = ...`:

```python
for sub_id, (divisor, callback) in list(self._subscribers.items()):
    if self._tick % divisor != 0:
        continue
    _s0 = _t.perf_counter()
    try:
        callback()
    except Exception:
        n = self._subscriber_failures.get(sub_id, 0) + 1
        self._subscriber_failures[sub_id] = n
        name = self._sub_names.get(sub_id, repr(callback))
        _log.exception("AnimationClock: subscriber #%d %s raised (count=%d)", sub_id, name, n)
        if n >= 5:
            _log.error("AnimationClock: unsubscribing #%d %s after 5 failures", sub_id, name)
            self._subscribers.pop(sub_id, None)
            self._sub_names.pop(sub_id, None)
            self._subscriber_failures.pop(sub_id, None)
        continue
    self._subscriber_failures.pop(sub_id, None)  # success: clear accumulated failures
    _s_ms = (_t.perf_counter() - _s0) * 1000
```

Using `.pop(sub_id, None)` instead of `= 0` keeps the dict free of dead keys for callbacks that never fail. All keys in `_subscriber_failures` are `sub_id` integers — do not use `callback` as the key.

### Behavior table

| Sequence for one `sub_id` | `_subscriber_failures[sub_id]` after | Still subscribed |
|---|---|---|
| 4 failures, 1 success | key absent (popped) | Yes |
| 5 consecutive failures | key absent (popped at unsubscribe) | No |
| 4 failures, 1 success, 4 failures | 4 | Yes |
| 100 alternating fail/success | key absent after each success tick | Yes |

### Tests (2)

- `TestSubscriberFailureCounterReset::test_success_resets_per_callback_counter` — after 4 injected exceptions followed by one success tick for `sub_id=1`, `_subscriber_failures` does not contain `sub_id=1` and the subscriber is still registered
- `TestSubscriberFailureCounterReset::test_five_consecutive_unsubscribes` — after 5 consecutive exceptions for `sub_id=1` with no success ticks, the subscriber is removed from `_subscribers`

---

## FCR-3 — CharacterPacer reveal failure counter resets on success

### Problem

`hermes_cli/tui/character_pacer.py:128-137`:

```python
if batch:
    try:
        self._on_reveal("".join(batch))
    except Exception:
        self._reveal_failure_count += 1
        _log.exception("CharacterPacer._tick: on_reveal raised (failure %d)", self._reveal_failure_count)
        if self._reveal_failure_count >= 3:
            _log.error("CharacterPacer: stopping after 3 consecutive on_reveal failures")
            self.stop()
    self._next_emit_at += len(batch) * interval
```

Success path does not zero `_reveal_failure_count`.

### Fix

Add `self._reveal_failure_count = 0` on the try-success path, before `self._next_emit_at` advance:

```python
if batch:
    try:
        self._on_reveal("".join(batch))
        self._reveal_failure_count = 0  # success: reset cumulative count
    except Exception:
        self._reveal_failure_count += 1
        _log.exception("CharacterPacer._tick: on_reveal raised (failure %d)", self._reveal_failure_count)
        if self._reveal_failure_count >= 3:
            _log.error("CharacterPacer: stopping after 3 consecutive on_reveal failures")
            self.stop()
    self._next_emit_at += len(batch) * interval
```

The `self._next_emit_at` line stays outside the try/except — it must advance regardless of success or failure.

### Behavior table

| Sequence | `_reveal_failure_count` after | `stop()` called |
|---|---|---|
| 2 failures, 1 success | 0 | No |
| 3 consecutive failures | 3 | Yes |
| 2 failures, 1 success, 2 failures | 2 | No |

### Tests (1)

- `TestPacerRevealFailureCounterReset::test_success_resets_counter` — after 2 injected `_on_reveal` exceptions followed by one success `_tick`, `_reveal_failure_count` equals 0 and `stop()` has not been called

---

## FCR-4 — CharacterPacer pass-through when `self._app is None`

### Problem

`character_pacer.py:45-58` `feed()` method. When `cps > 0` and `self._app is None`, `feed()` appends each character to `self._buf` and calls `_start_timer()`, which warns once and returns without starting a timer. The buffer grows without bound and is never drained. OOM in long-running test harness usage.

```python
def feed(self, chars: str) -> None:
    """Accept new characters. Pass-through if cps=0."""
    if not chars:
        return
    if self._cps == 0:
        self._on_reveal(chars)
        return
    was_empty = not self._buf
    for ch in chars:
        self._buf.append(ch)
    if was_empty and self._timer is None:
        self._next_emit_at = self._clock()
        self._start_timer()
```

### Fix

Insert an `_app is None` guard at the top of `feed()`, before the `cps == 0` check. When `_app is None`, call `_on_reveal` directly with the full input and return immediately without buffering. The `_warned_no_app` field is already initialized to `False` in `__init__` — do not add it again.

```python
def feed(self, chars: str) -> None:
    """Accept new characters. Pass-through if cps=0."""
    if not chars:
        return
    if self._app is None:
        # No app to schedule a timer against; pass through directly.
        # Matches the cps=0 fast-path semantics: caller receives chars immediately.
        if not self._warned_no_app:
            _log.warning("CharacterPacer: no app provided — pacing disabled, passing through directly")
            self._warned_no_app = True
        self._on_reveal(chars)
        return
    if self._cps == 0:
        self._on_reveal(chars)
        return
    was_empty = not self._buf
    for ch in chars:
        self._buf.append(ch)
    if was_empty and self._timer is None:
        self._next_emit_at = self._clock()
        self._start_timer()
```

The `_app is None` branch must come before the `_cps == 0` branch so that a pacer constructed with `cps=0` and `app=None` takes the no-app path (warns once, not twice), and so the buffer is never touched in the no-app case regardless of cps value.

### Behavior table

| `_app` | `cps` | `feed("abc")` result | `_buf` after |
|---|---|---|---|
| None | 0 | `_on_reveal("abc")` called, warning logged once | empty |
| None | 60 | `_on_reveal("abc")` called, warning logged once | empty |
| None | 60 | second call: `_on_reveal("abc")`, no new warning | empty |
| `<app>` | 0 | `_on_reveal("abc")` called (cps path) | empty |
| `<app>` | 60 | chars buffered, timer started | 3 chars |

### Tests (2)

- `TestNoAppPassthrough::test_feed_passes_through_when_no_app` — construct `CharacterPacer(cps=60, on_reveal=collector, app=None)`; call `feed("hello")`; assert `collector` received `"hello"` exactly once; assert `_buf` is empty
- `TestNoAppPassthrough::test_buf_stays_empty_under_no_app_feed_storm` — call `feed("x")` 10000 times on a no-app pacer; assert `len(_buf) == 0` and `_on_reveal` was called 10000 times; assert `_warned_no_app` is True (warning logged exactly once)

---

## Implementation order

1. **FCR-1** first — self-contained boolean field; no cross-file dependencies
2. **FCR-2** second — self-contained dict key change; no cross-file dependencies
3. **FCR-3** third — self-contained try/except change in `_tick`
4. **FCR-4** last — modifies `feed()` which is the public API; requires care not to disturb the existing `cps=0` path or the `_warned_no_app` initialization in `__init__`

---

## Success criteria

1. Inject 3 transient engine exceptions spread across 1000 successful `engine.next_frame` calls → `_failsafe_disable` remains False; overlay survives.
2. Inject 5 transient subscriber exceptions spread across 1000 successful `callback()` ticks → subscriber remains in `_subscribers`; never unsubscribed.
3. `CharacterPacer(cps=60, on_reveal=collector, app=None).feed("x" * 10000)` produces zero buffering: `len(_buf) == 0` after all feeds, `collector` received 10000 calls each with `"x"`, `_warned_no_app == True`.
4. All 7 targeted tests pass (see test file layout below).

---

## Rejected alternatives

- **Use a sliding-window failure tracker (5-in-60s).** More complex; less predictable; the current "any 3 in a session" is the bug, not "3 in 60s would be fine".
- **Disable counters entirely.** Loses the legitimate "stop hammering a broken engine" safeguard for legitimate runaway failures.
- **For FCR-4: reset `_warned_no_app` on each `feed()` storm.** Would produce unbounded log spam. One warning per pacer lifetime is correct.

---

## Test file layout

```python
# tests/tui/test_failure_counter_reset.py   (new file)

class TestEngineFailureCounterReset:  # 2 tests
    def test_success_resets_counter(self): ...
    def test_three_consecutive_failures_disables(self): ...

class TestSubscriberFailureCounterReset:  # 2 tests
    def test_success_resets_per_callback_counter(self): ...
    def test_five_consecutive_unsubscribes(self): ...

class TestPacerRevealFailureCounterReset:  # 1 test
    def test_success_resets_counter(self): ...
```

```python
# tests/tui/test_character_pacer.py   (extend existing file — append new class)

class TestNoAppPassthrough:  # 2 tests
    def test_feed_passes_through_when_no_app(self): ...
    def test_buf_stays_empty_under_no_app_feed_storm(self): ...
```

```
Total: 7 tests (5 in test_failure_counter_reset.py, 2 appended to test_character_pacer.py)
All tests use direct instantiation + injected mocks. No full app runs.
DrawbailleOverlay tests: mock engine.next_frame to raise on demand; call the
  method under test directly (bypass widget lifecycle).
AnimationClock tests: call tick() directly with a callback stub that raises on demand.
CharacterPacer tests: inject a collector callable as on_reveal; app=None.
```
