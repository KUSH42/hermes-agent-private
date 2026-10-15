# Audit — app.py + services layer

**Date:** 2026-05-16
**Scope:** `hermes_cli/tui/app.py` (2657 lines) + `hermes_cli/tui/services/*.py` (excluding `tools.py`, `plan_sync.py`, `feedback.py` per scope)
**Method:** Static walk of every `except` block, `@work(thread=True)` body, "see log" user-facing message, logger presence, service contract (`teardown`/`shutdown`/`wire_hooks`), `call_from_thread` callsite, and BrowseService anchor ownership invariant.

---

## Verdict

**0 HIGH / 1 MED / 4 LOW.** The app + services layer is in excellent shape. The recent `A-1..A-8` cleanup (commit history confirms 2026-05-16) closed the structural defects (BrowseService anchor ownership, FeedbackService.app injection, wire_hooks contract, AppHooksService retirement intent). Remaining items are cosmetic / dead-code cleanups; none risk silent failure or thread-safety violation.

The four global rules from CLAUDE.md are upheld throughout:

1. **Bare `except Exception: pass`** — none found unannotated. Every `except` either re-raises, logs (`_log.exception` / `_log.warning(..., exc_info=True)` / `_log.debug(..., exc_info=True)`), or carries an `il-ex-1-exempt:` / `il-ex-1-swallow:` justification comment matching `_IL8_JUSTIFICATION_RE`.
2. **`@work(thread=True)` bodies** — every one of the 10 worker bodies inspected (8 in `sessions.py`, 2 in `app.py` git-poll + complexity, plus startup + bash + emoji-reload) wraps its top-level logic in `try/except Exception:` + `_log.exception(...)`.
3. **"See log for details" user-facing messages** — 3 callsites; all 3 paired with `_log.exception(...)` or equivalent (`sessions.py:551–553`, `watchers.py:306–308`). One borderline case in `theme.py:481/525` flagged as LOW.
4. **Modules that swallow without `_log`** — every service module that swallows declares `_log` / `logger`. The 4 modules without a logger (`base.py`, `chip_format.py`, `error_taxonomy.py`, `tool_tips.py`) contain no `except` blocks.

`call_from_thread` is routed through `safe_call_from_thread(app, fn, *args)` (`_thread_utils.py`) at every worker→loop boundary; no `self.call_from_thread` (the wrong-receiver pattern from `feedback_textual_worker_thread_apis.md`) was found.

BrowseService owns `_browse_anchors` / `_browse_cursor` exclusively (`browse.py:36–37`); `app.py` reads through `self._svc_browse._browse_anchors` (line 1767). The MMP-M4 invariant from `feedback_browse_service_anchor_owner.md` holds.

---

## Issues

### MED-1 — Redundant `__getattr__` + instance alias for `mount_minimap_default`

- **File:** `hermes_cli/tui/services/browse.py:28–31, 40`
- **Problem:** `BrowseService` defines both a `__getattr__` fallback that returns `_mount_minimap_default_compat` *and* assigns `self.mount_minimap_default = self._mount_minimap_default_compat` in `__init__`. The instance attribute always wins, so the `__getattr__` branch is dead code — it can never fire. Two backward-compat aliases for one symbol is a maintenance hazard; future readers will assume `__getattr__` covers callsites the instance assignment misses.
- **Fix:** Delete the `__getattr__` method (lines 28–31). The instance alias in `__init__` is sufficient. Confirm via test that no caller does `BrowseService.mount_minimap_default` (class-level access — `__getattr__` on an instance does not cover this anyway, so the dead branch protects nothing).

### LOW-1 — `AppHooksService` backward-compat shim still exported

- **File:** `hermes_cli/tui/services/__init__.py:3–5, 20`
- **Problem:** `AppHooksService = LifecycleService` is still exported, with a comment indicating it's for "out-of-tree code". Per memory `project_app_services_cleanup_a1_a8.md`, A-8 retired the shim. Repo-internal `grep` shows zero in-tree consumers; the export only matters for external callers.
- **Fix:** If A-8 intended full retirement, delete lines 3–5 and remove `"AppHooksService"` from `__all__`. If a deprecation window is intentional, add `import warnings; warnings.warn(...)` on access so the symbol announces its retirement.

### LOW-2 — `WorkspaceService` is a forwarder, not an owner

- **File:** `hermes_cli/tui/services/workspace.py` (entire file)
- **Problem:** The service exposes 6 methods (`init_tracker`, `run_git_poll`, `analyze_complexity`, `polling_desired`, `sync_polling_state`, `refresh_overlay`) that each delegate to `self.app._init_workspace_tracker()` etc. The docstring acknowledges the deferral ("full extraction is deferred to a follow-up spec"). State lives on `HermesApp` (`_workspace_tracker`, `_git_poller`, `_git_poll_h`), violating service-encapsulation principle and creating two ownership boundaries.
- **Fix:** Either (a) schedule the follow-up spec to migrate state into the service, or (b) demote `WorkspaceService` to a typed namespace doc page and remove the indirection. Current shape provides no encapsulation benefit and adds an indirection layer for every caller.

### LOW-3 — `theme.py` "copy failed — see log" message paired with `_log.debug` only

- **File:** `hermes_cli/tui/services/theme.py:481–483, 524–525`
- **Problem:** When `app.copy_to_clipboard(text)` raises, the service logs at `_log.debug(...)` then aggregates an unsuccessful `CopyResult` that flows into `_dispatch_copy_feedback`. If no channel succeeds, the user sees `"copy failed — see log"` (status bar). But the only log entry is at DEBUG level — invisible by default unless verbose logging is enabled. The "see log" contract from CLAUDE.md ("If you write it, the `except` block above it must call `_log.exception(...)`") is broken.
- **Fix:** Promote the log severity at `theme.py:482` to `_log.warning("textual copy_to_clipboard failed", exc_info=True)`. Same treatment for any future channel-level swallow whose failure can reach `_dispatch_copy_feedback` with no surviving success.

### LOW-4 — `FeedbackService.__init__` signature inconsistent with `AppService`

- **File:** `hermes_cli/tui/services/feedback.py:302`
- **Problem:** `FeedbackService.__init__(self, scheduler: Scheduler, app: Any = None)` — positional `scheduler` first, optional `app`. All other services extend `AppService` with `__init__(self, app: "HermesApp")`. The asymmetry forces special-case construction at the registration site and weakens the registry contract (the shutdown loop relies on `hasattr(svc, "shutdown")` rather than a typed base).
- **Fix:** Either bring `FeedbackService` under `AppService` (move scheduler to a second positional or kwarg, with `app` first), or document the deviation in `base.py` so future services don't get the wrong instinct from the asymmetry. Note: scope guidance excluded `feedback.py` from this audit, so this is reported as observed structural drift, not a fix-required item.

---

## Counts

| Severity | Count |
|----------|-------|
| HIGH     | 0     |
| MED      | 1     |
| LOW      | 4     |

## Files audited

- `hermes_cli/tui/app.py` (2657 lines, 100 `except` blocks — all annotated or logged)
- `hermes_cli/tui/services/base.py`
- `hermes_cli/tui/services/bash_service.py`
- `hermes_cli/tui/services/browse.py` (anchor ownership verified)
- `hermes_cli/tui/services/chip_format.py`
- `hermes_cli/tui/services/clipboard.py`
- `hermes_cli/tui/services/commands.py`
- `hermes_cli/tui/services/context_menu.py`
- `hermes_cli/tui/services/error_taxonomy.py`
- `hermes_cli/tui/services/io.py`
- `hermes_cli/tui/services/keys.py`
- `hermes_cli/tui/services/lifecycle_hooks.py`
- `hermes_cli/tui/services/motion.py`
- `hermes_cli/tui/services/sessions.py`
- `hermes_cli/tui/services/session_state.py`
- `hermes_cli/tui/services/spinner.py`
- `hermes_cli/tui/services/theme.py`
- `hermes_cli/tui/services/_thread_utils.py`
- `hermes_cli/tui/services/tool_microcopy.py`
- `hermes_cli/tui/services/tool_tips.py`
- `hermes_cli/tui/services/watchers.py`
- `hermes_cli/tui/services/workspace.py`
- `hermes_cli/tui/services/__init__.py`
