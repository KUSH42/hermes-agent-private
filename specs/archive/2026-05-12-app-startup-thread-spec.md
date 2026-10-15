# App startup — bare Thread exception sink spec

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** LIFE-H2
**Test file:** `tests/tui/test_app_startup_thread.py`
**Estimated tests:** 3

---

## Summary

`app.py:799` spawns a bare `threading.Thread(target=self._startup_fn, daemon=True)`. Unlike `@work(thread=True)` workers (which TAUD-1 hardened with top-level try/except), bare threads have no exception capture. Exceptions die in `Thread._bootstrap_inner` and are written to stderr — hidden under Textual's alt-screen mode. Project rule: fail loud.

---

## LIFE-H2 — Bare daemon thread silently swallows startup failures

### Problem

`hermes_cli/tui/app.py:799` (approximate):
```python
threading.Thread(target=self._startup_fn, daemon=True).start()
```

`_startup_fn` runs arbitrary startup logic (session DB migrations, workspace tracker init, etc.). If it raises, the user sees a partially-initialised app with no log trace.

### Fix

Wrap target:
```python
def _startup_thread_target() -> None:
    try:
        self._startup_fn()
    except Exception:
        logger.exception("_startup_fn crashed")

threading.Thread(target=_startup_thread_target, daemon=True, name="hermes-startup").start()
```

Match the TAUD-1 pattern in `app.py:1028/1077/1114` (`logger.exception(...)` — `app.py` uses `logger = logging.getLogger(__name__)` at line 173, not `_log`). Name the thread for debugger/profiler readability.

### Behavior table

| `_startup_fn` outcome | Before | After |
|---|---|---|
| Normal completion | Silent OK | Silent OK |
| Raises Exception | Stderr (hidden) | `logger.exception(...)` |
| Raises BaseException (e.g. SystemExit) | Stderr | Falls through (intentional — let it crash if it's fatal) |

### Tests (3)

- `test_startup_thread_logs_exception_on_failure` — monkey-patch `_startup_fn` to raise `RuntimeError`; spawn thread; join; assert `logger.exception` called once with `"_startup_fn crashed"` (mock target: `hermes_cli.tui.app.logger`).
- `test_startup_thread_normal_completion_silent` — normal `_startup_fn`; no warning/exception logged.
- `test_startup_thread_named` — assert spawned thread `.name == "hermes-startup"`.

---

## Implementation order

Single-file, single-callsite. Implement in one commit.

---

## Test file layout

```python
# tests/tui/test_app_startup_thread.py

class TestStartupThreadExceptionSink:  # 3 tests
    ...
# Total: 3 tests
```

Use a stub `HermesApp` that exposes `_startup_fn` as an instance attribute so the test can patch it.
