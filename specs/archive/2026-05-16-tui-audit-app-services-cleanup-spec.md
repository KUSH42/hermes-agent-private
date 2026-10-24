# App / Services — Lifecycle + Dead-Code Cleanup Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-16
**Branch base:** `feat/textual-migration`
**Addresses:** TUI deep audit 2026-05-16 — H-A-1, H-A-2 + M-A-1..M-A-5
**Test file:** `tests/tui/test_app_services_cleanup.py`
**Estimated tests:** 12

---

## Summary

Remove the stale `_browse_anchors`/`_browse_cursor` copies on `HermesApp` (BrowseService is the sole owner), delete the dead branch in `_resolve_user_emoji`, retire the redundant `FeedbackService.teardown`, clean up `except (NoMatches, Exception)` dead clauses, and extract the workspace tracker out of `app.py`. The workspace extraction is the largest piece and can be deferred to its own follow-up spec if test count exceeds budget.

---

## A-1 — Stale `_browse_anchors`/`_browse_cursor` on HermesApp

### Problem

`hermes_cli/tui/app.py:515-516` (`__init__`) and `:2384-2385` (`handle_session_resume`) re-initialise `self._browse_anchors = []` and `self._browse_cursor = 0`. `BrowseService` (`services/browse.py:36-37, 169-170, 266, 269, 321`) is the documented owner per `feedback_browse_service_anchor_owner.md` (MMP-M4). Reading these app-level attrs returns stale data.

### Fix

1. Delete lines 515-516 and 2384-2385 in `app.py`.
2. Add a `BrowseService.reset_for_session_resume()` method:

```python
def reset_for_session_resume(self) -> None:
    self._browse_anchors = []
    self._browse_cursor = 0
```

3. Replace the deleted lines in `handle_session_resume` with `self._svc_browse.reset_for_session_resume()`.

### Tests (2)

- `test_hermes_app_no_browse_anchor_attrs` — assert `_browse_anchors` and `_browse_cursor` are NOT declared on `HermesApp`.
- `test_session_resume_resets_browse_service` — call `handle_session_resume` on a mocked app, assert `BrowseService._browse_anchors == []` and `_browse_cursor == 0`.

---

## A-2 — Dead branch in `_resolve_user_emoji`

### Problem

`hermes_cli/tui/app.py:1688-1716`. Line 1688 is an early return (deliberate "keep raw `:name:` text" decision). Lines 1689-1716 (28 lines) are unreachable.

### Fix

Delete lines 1689-1716. If the deleted code is needed later, restore from git history (commit b... see `git blame app.py 1690`).

### Tests (1)

- `test_resolve_user_emoji_returns_raw` — call with `:smile:` input, assert returned text contains the literal `:smile:` (not an `InlineImage` widget).

---

## A-3 — Redundant `FeedbackService.teardown`

### Problem

`services/feedback.py:626-643` defines both `shutdown()` and `teardown()`. `app.py:1348-1356` `shutdown_services` loop uses `if hasattr(svc, "shutdown"): svc.shutdown() elif hasattr(svc, "teardown"): svc.teardown()`. With both methods present, `teardown` is never reached by the loop.

### Fix

Pick one:

**(A)** Delete `FeedbackService.teardown` (since `shutdown` is what the loop calls).
**(B)** Standardise on `teardown` across services; delete `shutdown`.

Recommend (A) — `shutdown` is the conventional name; `LifecycleService` uses `teardown` only because `AgentLifecycleHooks` is a separate object.

Document the convention in `services/base.py` (or wherever service base lives): "Each service exposes either `shutdown()` or `teardown()`, not both. App-level loop tries `shutdown` first."

### Tests (1)

- `test_feedback_service_has_one_lifecycle_method` — assert `FeedbackService` defines exactly one of `{shutdown, teardown}`.

---

## A-4 — `except (NoMatches, Exception)` dead clauses

### Problem

`services/keys.py:105, 678` — `except (NoMatches, Exception)`. `NoMatches` is an `Exception` subclass; the tuple is functionally `except Exception`. The narrower name is misleading.

### Fix

Decide intent. If only `NoMatches` is expected: `except NoMatches`. If all exceptions are expected: `except Exception as exc: _log.exception(...)`.

Audit both call sites; pick the right one. Default assumption: `NoMatches` was the original intent (best-effort DOM query); switch to `except NoMatches:` with a one-line comment explaining why swallow is correct.

### Tests (1)

- `test_keys_service_narrow_exception` — `inspect.getsource(KeyDispatchService)` does not contain `(NoMatches, Exception)`.

---

## A-5 — Workspace tracker extraction (M-A-3)

### Problem

`app.py:1276-1542` (~270 lines) carries the workspace tracker: `_init_workspace_tracker`, `_run_git_poll`, `_analyze_complexity`, `on_workspace_updated`, `_workspace_polling_desired`, `_sync_workspace_polling_state`, `_refresh_workspace_overlay`. Three `@work(thread=True)` bodies. The comment at line 1278 acknowledges deferred extraction.

### Fix

Create `hermes_cli/tui/services/workspace.py` with:

```python
class WorkspaceService(AppService):
    def __init__(self, app: "HermesApp") -> None: ...
    def init_tracker(self) -> None: ...     # was _init_workspace_tracker
    @work(thread=True)
    def run_git_poll(self) -> None: ...      # was _run_git_poll
    @work(thread=True)
    def analyze_complexity(self) -> None: ... # was _analyze_complexity
    def on_workspace_updated(self, msg) -> None: ... # delegates from app
    @property
    def polling_desired(self) -> bool: ...
    def sync_polling_state(self) -> None: ...
    def refresh_overlay(self) -> None: ...
```

Wire in `HermesApp.__init__`:

```python
self._svc_workspace = WorkspaceService(self)
```

Replace app-level methods with forwarders to `_svc_workspace`. Keep the reactive watchers on HermesApp (they have to be) but delegate work.

### Tests (3)

- `test_workspace_service_exists` — import smoke test.
- `test_workspace_polling_through_service` — patch git, assert `WorkspaceService.run_git_poll` produces expected state.
- `test_app_workspace_methods_delegate` — assert `HermesApp.on_workspace_updated` calls into the service.

**If test count blows the budget, split A-5 into a separate follow-up spec.**

---

## A-6 — Lifecycle hook registration bootstrap (M-A-4)

### Problem

`app.py:1923-1958` `_register_lifecycle_hooks` hardcodes 30+ hook registrations across services. Each new hook touches app.py.

### Fix

Reverse the wiring. Each service registers its own hooks in `__init__` or in a `wire_hooks(hooks: AgentLifecycleHooks)` method called by `LifecycleService` after all services are constructed:

```python
class FeedbackService:
    def wire_hooks(self, hooks: AgentLifecycleHooks) -> None:
        hooks.register("turn_warning_banner_dismiss", self.lc_dismiss_turn_warning_banner)
        # ...
```

`app._register_lifecycle_hooks` shrinks to:

```python
for svc in self._all_services():
    if hasattr(svc, "wire_hooks"):
        svc.wire_hooks(self.lifecycle.hooks)
```

### Tests (2)

- `test_lifecycle_hooks_wired_via_service` — boot app, assert each service's hooks are registered.
- `test_app_has_no_inline_hook_registrations` — `inspect.getsource(HermesApp._register_lifecycle_hooks)` ≤ 10 lines.

---

## A-7 — `FeedbackService.app` injection (cross-ref M-TB-11)

### Problem

`services/feedback.py:609-620` `lc_dismiss_turn_warning_banner` reads `self.app` but `FeedbackService.__init__` does not declare an `app` parameter.

### Fix

Add `app` to `__init__` and store it on `self.app`:

```python
def __init__(self, app: "HermesApp") -> None:
    self.app = app
    # ...
```

Update construction site in `HermesApp.__init__`.

### Tests (1)

- `test_feedback_service_app_injected` — construct service with mock app; access `self.app` returns the mock.

---

## A-8 — Compat shim retirement (L1)

### Problem

`hermes_cli/tui/_env.py`, `_app_utils.py`, `_app_constants.py` are 2–15 line shims still imported by `app.py:27, 184` and ~8 other files. Headers say "Retire when…" — that day has come.

### Fix

Sweep all importers to use the canonical paths (`hermes_cli.tui.env`, `app_utils`, `app_constants`). Delete the three shim files.

### Tests (1)

- `test_no_underscore_shim_files` — assert `_env.py`, `_app_utils.py`, `_app_constants.py` do not exist.

---

## Files Changed

| File | Change |
|---|---|
| `hermes_cli/tui/app.py` | A-1: delete stale `_browse_anchors`/`_browse_cursor` attrs + `handle_session_resume` re-init; add service delegation call |
| `hermes_cli/tui/app.py` | A-2: delete dead branch after early `return` in `_resolve_user_emoji` |
| `hermes_cli/tui/services/feedback.py` | A-3: delete `teardown` method |
| `hermes_cli/tui/services/base.py` | A-3: document service lifecycle convention (prefer `shutdown`; `teardown` only if no `shutdown`) |
| `hermes_cli/tui/services/browse.py` | A-1: add `reset_for_session_resume()` method |
| `hermes_cli/tui/services/keys.py` | A-4: narrow `except (NoMatches, Exception)` to `except NoMatches` at two sites |
| `hermes_cli/tui/services/feedback.py` | A-7: add `app` parameter to `__init__`; store as `self.app` |
| `hermes_cli/tui/app.py` | A-7: pass `app=self` when constructing `FeedbackService` |
| `hermes_cli/tui/services/workspace.py` | A-5: new `WorkspaceService` class |
| `hermes_cli/tui/app.py` | A-5: wire `_svc_workspace`; replace inline methods with forwarders |
| `hermes_cli/tui/app.py` | A-6: reduce `_register_lifecycle_hooks` to a loop over `svc.wire_hooks()` |
| `hermes_cli/tui/services/*.py` | A-6: add `wire_hooks()` to each service that registers hooks |
| `hermes_cli/tui/_env.py` | A-8: delete shim file |
| `hermes_cli/tui/_app_utils.py` | A-8: delete shim file |
| `hermes_cli/tui/_app_constants.py` | A-8: delete shim file |
| (various importers) | A-8: update imports to canonical paths |
| `tests/tui/test_app_services_cleanup.py` | new test file (12 tests) |

---

## Implementation order

1. **A-1, A-2** — small bug fixes; high signal, low risk.
2. **A-3, A-4, A-7** — service-internal tidy-ups.
3. **A-8** — shim retirement; one cross-file sweep.
4. **A-6** — lifecycle wiring inversion; medium risk.
5. **A-5** — workspace extraction; largest piece. If above already approaches 35 tests, defer to a follow-up.

---

## Test file layout

```python
# tests/tui/test_app_services_cleanup.py
class TestA1_BrowseAnchorOwner: ...     # 2
class TestA2_ResolveUserEmoji: ...      # 1
class TestA3_FeedbackLifecycle: ...     # 1
class TestA4_KeysNarrowExcept: ...      # 1
class TestA5_WorkspaceService: ...      # 3
class TestA6_HooksViaServices: ...      # 2
class TestA7_FeedbackAppInjection: ...  # 1
class TestA8_NoCompatShims: ...         # 1
# Total: 12 tests
```
