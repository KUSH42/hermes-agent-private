# Spec TDB-A: Critical Crashes & Dead Code
**Status:** IMPLEMENTED  
**Refs:** tui_audit_report.md §H-CA-1, H-CA-2, H-CA-9, M-CA-6, M-CA-10, M-CA-9

---

## Problem

Five distinct defects that either permanently break functionality or silently ignore configuration:

1. **H-CA-1** V2 layout resize is permanently broken — `_flush_resize` calls `self._pane_manager.on_resize(w, h)` but `PaneManager` has no such method; the method is `update_for_size`. Every resize while in v2 layout raises `AttributeError` that propagates up the timer callback.

2. **H-CA-2** Drop-count metric is silently dead — `services/io.py:221` references `app._queue_probe.record_drop()` but `_queue_probe` is a module-level singleton in `hermes_cli.tui.perf`, not an attribute of `HermesApp`. The call is wrapped in `try/except AttributeError`, so it never crashes — the metric simply never increments. Same file already imports `_queue_probe` at line 184.

3. **H-CA-9** Compact-threshold config is silently ignored — `services/watchers.py:354` reads `getattr(self.app, "config", {})` which always returns `{}`. `HermesApp` has no `.config` attribute; the real config lives at `self.app.cli._cfg`.

4. **M-CA-6** `WorkspaceService` is a dead stub registered in `TEARDOWN_ORDER` — every public method raises `NotImplementedError`. Any accidental caller crashes; the service adds teardown overhead for nothing.

5. **M-CA-10** `BrowseService.mount_minimap_default` sync alias bypasses the async mount path and has no `@deprecated` marker, making it a silent footgun for future callers.

---

## Success Criteria

- `_flush_resize` calls the correct `PaneManager` method; v2 layout resizes without exception.
- `record_drop()` increments the correct module-level counter; no `AttributeError` on head-drop path.
- Compact-threshold config is read from the real config location; `_warn_threshold` / `_crit_threshold` reflect user settings.
- `WorkspaceService` removed from `app.py` registration and `TEARDOWN_ORDER`.
- `mount_minimap_default` marked `@deprecated` or removed.
- All targeted tests green; no regressions in `test_invariants.py`.

---

## Issues Catalogue

### A-1 (HIGH) — Wrong method name: pane_manager.on_resize
**File:** `hermes_cli/tui/app.py:1136`  
**Problem:** `self._pane_manager.on_resize(w, h)` — method does not exist. `PaneManager.update_for_size(w, h)` is the correct name.  
**Fix:** Change to `changed = self._pane_manager.update_for_size(w, h)`. The return semantics are identical (truthy on layout change).  
**Test:** See A-1 row in Tests Required table.

### A-2 (HIGH) — Wrong attribute for queue probe (silent dead metric)
**File:** `hermes_cli/tui/services/io.py:221`  
**Problem:** `app._queue_probe.record_drop()` raises `AttributeError` every invocation, but the call is wrapped in `try/except AttributeError: pass` (lines 220-223), so the metric silently never increments. The correct symbol is the module-level `_queue_probe` from `hermes_cli.tui.perf`; the same module is already imported at io.py:184.  
**Fix:** Match the pattern at io.py:184 — drop the `app.` prefix and the try/except wrapper:
```python
# Before (lines 219-223):
try:
    app._queue_probe.record_drop()
except AttributeError:  # il-ex-1-swallow: queue probe optional
    pass
# After:
from hermes_cli.tui.perf import _queue_probe
_queue_probe.record_drop()
```
**Test:** `test_io_drop_count_incremented` in `tests/tui/test_io_service.py` — patch `hermes_cli.tui.perf._queue_probe.record_drop`, trigger the head-drop branch of `_send_flush`, assert mock called exactly once.

### A-3 (HIGH) — Compact thresholds read from non-existent app.config
**File:** `hermes_cli/tui/services/watchers.py:354-360`  
**Problem:**
```python
_warn = float(
    getattr(self.app, "config", {}).get("display", {}).get("compact_warn_threshold", 0.85)
)
_crit = float(
    getattr(self.app, "config", {}).get("display", {}).get("compact_badge_threshold", 0.95)
)
```
`HermesApp.config` does not exist. Result: always falls back to defaults `0.85`/`0.95` regardless of user configuration. Canonical config keys are `compact_warn_threshold` and `compact_badge_threshold` (verified against `widgets/status_bar.py:898-899` which reads the same keys correctly via `_display_cfg`).  
**Fix:** Read from the real config location used by `status_bar.py` — `self.app.cli._cfg`:
```python
_cli = getattr(self.app, "cli", None)
_cfg = getattr(_cli, "_cfg", None) or {}
_display = _cfg.get("display", {}) if isinstance(_cfg, dict) else {}
_warn = float(_display.get("compact_warn_threshold", 0.85))
_crit = float(_display.get("compact_badge_threshold", 0.95))
```
Keep variable names `_warn` / `_crit` to minimise diff.  
**Test:** `test_compact_threshold_from_config` in `tests/tui/test_watchers.py` — construct a watcher with `app.cli._cfg = {"display": {"compact_warn_threshold": 0.70, "compact_badge_threshold": 0.80}}`; call the watcher branch with `value=0.75`; assert `_compact_warn_flashed` becomes True (proves 0.70 was honoured, not the 0.85 default).  
**Caller audit:** `tests/tui/test_audit1_error_prominence.py:359-360` directly sets `app.config = {...}` to drive the same defaulting branch. After the fix that test will pass against the old code path (which is gone). **Update that test** to set `app.cli._cfg` instead, keeping the same assertion.

### A-4 (MED) — Dead WorkspaceService shim
**File:** `hermes_cli/tui/services/workspace.py`, `hermes_cli/tui/app.py:665-667`, `hermes_cli/tui/services/lifecycle_hooks.py:75`  
**Problem:** `WorkspaceService` declares 6 methods (`init_tracker`, `run_git_poll`, `analyze_complexity`, `polling_desired`, `sync_polling_state`, `__init__`) — all forwarders raise `NotImplementedError` after the WS-1/WS-2 migration (2026-05-16) moved state to `WatchersService`. The shim is still registered at `app._svc_workspace` (app.py:666-667) and listed in `TEARDOWN_ORDER` (lifecycle_hooks.py:75). Any accidental caller crashes loudly; the registration adds dead teardown overhead.  
**Fix:**
1. Delete `hermes_cli/tui/services/workspace.py`.
2. Remove the import + registration block at `hermes_cli/tui/app.py:665-667`:
   ```python
   # A-5: WorkspaceService skeleton — delegates to app-level methods for now
   from hermes_cli.tui.services.workspace import WorkspaceService
   self.register_service("_svc_workspace",  WorkspaceService(self))
   ```
3. Remove `"_svc_workspace",` from `TEARDOWN_ORDER` in `hermes_cli/tui/services/lifecycle_hooks.py:75`.
4. `services/__init__.py` does **not** re-export `WorkspaceService` (verified), so no edit needed there.
5. Final grep confirmation: `grep -rn "WorkspaceService\|_svc_workspace" hermes_cli/ tests/` returns zero hits.  
**Test:** Invariant gate `test_no_workspace_service_import` — see Tests Required table below.

### A-5 (MED) — BrowseService.mount_minimap_default instance-alias footgun
**File:** `hermes_cli/tui/services/browse.py:36`, `hermes_cli/tui/services/browse.py:108-117`  
**Problem:** Line 36 binds an **instance attribute** alias:
```python
self.mount_minimap_default = self._mount_minimap_default_compat
```
This bypasses the async mount path and is invisible to class-level introspection. The existing invariant `test_mount_minimap_default_symbol_removed` (tests/tui/test_browse_minimap_lifecycle.py:213) only checks `getattr(BrowseService, "mount_minimap_default", None) is None` — passes today despite the instance alias existing on every constructed `BrowseService`. The audit flags this as a silent footgun.

**Caller audit (production):** `grep -rn "mount_minimap_default" hermes_cli/` returns only the alias definition + the private `_mount_minimap_default_compat` method body. No production caller invokes it.

**Caller audit (tests):**
- `tests/tui/test_app_composer_med_spec.py:38-41` sets `svc.mount_minimap_default = svc._mount_minimap_default_compat` itself before asserting callability — self-contained; deleting the production alias does not break this test.
- `tests/tui/services/test_eh_a_services.py:400` `test_mount_minimap_default_logs_error` — verify it calls `_mount_minimap_default_compat` directly (not the deleted alias). If it calls the alias, update to use the private method.

**Fix:**
1. Delete line 36 (`self.mount_minimap_default = self._mount_minimap_default_compat`) from `BrowseService.__init__`.
2. Keep `_mount_minimap_default_compat` (lines 108-117) — it is the documented private fallback.
3. Update `test_eh_a_services.py:400` if it routes through the deleted alias.

**Test:** Strengthen the existing invariant — `test_mount_minimap_default_symbol_removed` should also check the **instance** has no such attribute:
```python
from hermes_cli.tui.services.browse import BrowseService
app = MagicMock()
svc = BrowseService.__new__(BrowseService)  # skip __init__ side effects
BrowseService.__init__(svc, app)
assert getattr(BrowseService, "mount_minimap_default", None) is None
assert "mount_minimap_default" not in svc.__dict__
```

---

## Implementation Order

1. A-1 (one-line fix, highest user impact — resize broken)
2. A-2 (one-line fix, metric correctness)
3. A-3 (three-line fix, config correctness)
4. A-4 (delete + grep cleanup)
5. A-5 (annotate or delete)

---

## Tests Required

| ID | Test name | File | Assertions |
|---|---|---|---|
| A-1 | `test_v2_layout_resize_no_exception` | `tests/tui/test_app.py` | Call `_flush_resize(w=120, h=40)` on a constructed app with `_pane_manager.enabled = True`; assert no `AttributeError` raised; assert `_pane_manager.update_for_size` was called with `(120, 40)`. |
| A-2 | `test_io_drop_count_incremented` | `tests/tui/test_io_service.py` | Patch `hermes_cli.tui.perf._queue_probe.record_drop`; trigger the head-drop branch of `IOService._send_flush` (fill queue + force sentinel insertion); assert mock called exactly once. |
| A-3 | `test_compact_threshold_from_config` | `tests/tui/test_watchers.py` | Construct `WatchersService` with `app.cli._cfg = {"display": {"compact_warn_threshold": 0.70, "compact_badge_threshold": 0.80}}`; drive the rule-progress watcher with `value=0.75`; assert `_compact_warn_flashed` is True (proves 0.70 read, not default 0.85). |
| A-3 | (update) `tests/tui/test_audit1_error_prominence.py:359-360` | existing | Replace `app.config = {...}` with `app.cli._cfg = {...}`; assertion unchanged. |
| A-4 | `test_no_workspace_service_import` | `tests/tui/test_invariants.py` | `import hermes_cli.tui.services.workspace` raises `ModuleNotFoundError`; `_svc_workspace` not in `TEARDOWN_ORDER`; `grep` over `hermes_cli/` finds no `WorkspaceService` reference. |
| A-5 | strengthen `test_mount_minimap_default_symbol_removed` | `tests/tui/test_browse_minimap_lifecycle.py:213` | After `BrowseService.__init__`, neither class nor instance has `mount_minimap_default` attribute. |
