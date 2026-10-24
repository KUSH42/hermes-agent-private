# Service lifecycle-hooks logging + bash worker outer guard Spec

**Status:** DRAFT
**Date:** 2026-05-16
**Branch base:** `feat/textual-migration`
**Addresses:** Services audit M1; plus L3 (PlanSyncBroker tick), L5 (SessionsTab mount race)
**Test file:** `tests/tui/test_services_logging_bash_worker.py`
**Estimated tests:** 6

---

## Summary

Three small but real defects in the services layer: `BashService._exec_sync` (the @work body) lacks an outermost try/except violating CLAUDE.md's worker-must-log rule; `PlanSyncBroker.tick` raises `KeyError` on unbound parent which can surface as an unlogged worker crash; `_SessionsTab.refresh_sessions` uses sync mount-after-remove (race fixed in sibling `SessionBar` via `call_after_refresh`).

---

## SV-1 — `BashService._exec_sync` outermost guard

### Problem
`hermes_cli/tui/services/bash_service.py:95-157`. Body has `try/finally self._running = False` and an inner try for Popen+loop. `safe_call_from_thread(..., self._finalize, ...)` on line 155 propagating a non-RuntimeError exception is invisible. Same for kwargs prep above the inner try.

### Fix
```python
def _exec_sync(self, cmd: str) -> None:
    try:
        try:
            # ... existing body ...
        except Exception:
            _log.exception("BashService._exec_sync crashed")
            raise
    finally:
        self._running = False
```

### Tests
- `test_exec_sync_outer_exception_logged` — force `_finalize` to raise; assert `_log.exception` called.
- `test_exec_sync_clears_running_flag_on_crash`

---

## SV-2 — `PlanSyncBroker.tick` graceful KeyError

### Problem
`hermes_cli/tui/services/plan_sync.py:104-107`. `KeyError` on unbound parent → hard crash in worker → unlogged event loop death.

### Fix
Replace `raise KeyError(...)` with `_log.warning("plan_sync tick: parent not bound", parent_id=...)` and `return previous_state`.

### Tests
- `test_tick_unbound_parent_warns_and_returns`
- `test_tick_bound_parent_returns_state` (regression)

---

## SV-3 — `_SessionsTab.refresh_sessions` defer mount

### Problem
`hermes_cli/tui/session_widgets.py:198-212`. `lst.remove_children()` then immediate `lst.mount(*rows)`. Per `reference_textual_impl_gotchas.md` `remove_children` is async; `SessionBar._rebuild` (lines 100-105) uses `call_after_refresh(lambda: inner.mount(*_w))`. `_SessionsTab` doesn't.

### Fix
Wrap mount in `self.app.call_after_refresh(lambda: lst.mount(*rows))`.

### Tests
- `test_sessions_tab_defers_mount_after_remove`

---

## SV-4 — Init order doc

### Problem
`app.py:644-666`. `_svc_lifecycle` registered at 654; `_svc_watchers`/`_svc_motion` at 664/666. If any hook fires between, AttributeError. No test ensures the invariant; comment is implicit.

### Fix
Add comment block at `app.py:654` documenting: "lifecycle service registered first for hook *registration*; firing requires _svc_watchers/_svc_motion which come later. Verify in on_mount, not __init__."

No code change beyond comment.

### Tests
- None (comment-only).

---

## Implementation order
1. SV-1 (highest value, isolated)
2. SV-2 (small)
3. SV-3 (small)
4. SV-4 (comment)

## Test file layout
```python
# tests/tui/test_services_logging_bash_worker.py
class TestSV1Bash: ... # 2
class TestSV2PlanSync: ... # 2
class TestSV3SessionsTab: ... # 1
# Total: 5; +1 regression = 6
```

## Out of scope (separate spec)
- `error_taxonomy.py` adding OOM/ENOSPC/RO-FS — concept v3.7 freeze blocks new taxonomy clauses until 2026-05-11.
