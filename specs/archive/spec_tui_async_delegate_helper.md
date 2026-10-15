# TUI — Shared `_async_delegate` Helper Extraction

**Status:** APPROVED
**Date:** 2026-05-20
**Branch base:** `feat/textual-migration` (HEAD `34707de65`)
**Addresses:** ADEL-1 (helper extraction), ADEL-2 (kanban migration), ADEL-3 (curator migration)
**Test file:** `tests/tui/test_async_delegate_helper.py` (new)
**Estimated tests:** 13

---

## Summary

Extract the duplicated worker-pattern shared by `delegate_kanban_async` (`hermes_cli/tui/overlays/kanban.py:456`) and `delegate_curator_async` (`hermes_cli/tui/overlays/curator.py:312`) into a single `_async_delegate(...)` helper at `hermes_cli/tui/services/_async_delegate.py`. Both call-sites were authored independently (WIRE-5 + WIRE-6) and acknowledged the dup at the time as "future cleanup"; this is that cleanup.

## Problem

Both helpers share **~80% identical body**: worker scaffolding, `TimeoutExpired` / `FileNotFoundError` / catch-all branches, `safe_call_from_thread` flash dispatch, `run_worker` outer-try with start-failure flash. They diverge only in:

1. **Kind label** — `"kanban"` vs `"curator"` (used in flash prefixes + worker `group=`).
2. **Bridge call** — `_kanban_bridge.delegate_sync(args, board)` vs `_curator_bridge.delegate_sync(args)`. (Different signatures.)
3. **rc!=0 special-case** — kanban has an "is archived" branch; curator does not.
4. **Overlay-refresh callback** — `_refresh_list_if_open(app, overlay)` (2-arg) vs `_refresh_overlay_if_open(overlay)` (1-arg).

Concrete dup = ~50 lines × 2 files. Maintenance burden: any worker-discipline fix (e.g. ILEX-3 lambda walker, `is_cancelled` checks, group-exclusive policy) must be applied twice and risks drift.

## Fix

### ADEL-1 — New helper module `hermes_cli/tui/services/_async_delegate.py`

```python
"""Shared async subprocess-delegate helper for overlay-paired CLI commands."""
from __future__ import annotations
import logging
import subprocess
from typing import Any, Callable, Protocol

from ._thread_utils import safe_call_from_thread as _scft
from .feedback import WARN as _WARN

_log = logging.getLogger(__name__)


class _BridgeDelegateFn(Protocol):
    def __call__(self, args: list[str]) -> tuple[int, str, str]: ...


def _async_delegate(
    app: Any,
    *,
    kind: str,                              # "kanban" / "curator" — used for flash + group
    args: list[str],
    delegate_sync: _BridgeDelegateFn,       # closure over board / extra ctx as needed
    refresh_cb: Callable[[], None] | None = None,  # called on app loop after completion
    special_case_rc_nonzero: Callable[[str], str | None] | None = None,
    # ^ given stderr, return None to use default error flash OR a custom flash message
) -> None:
    """Spawn a worker that runs ``delegate_sync(args)`` and flashes the result.

    `refresh_cb` is invoked on the app loop (via safe_call_from_thread) when
    the subprocess completes; the caller is responsible for guarding overlay
    visibility / inflight state AND for catching its own exceptions inside the
    callback. The helper does NOT wrap `refresh_cb` in try/except — exceptions
    raised by `refresh_cb` land on the app loop, not the worker thread.
    """
    sub_label = args[0] if args else "?"

    def _do() -> None:
        # il-w1: thread worker; top-level try wraps full body incl. delegate_sync
        try:
            try:
                rc, _stdout, stderr = delegate_sync(args)
            except subprocess.TimeoutExpired:
                _log.info("%s delegate timed out: %r", kind, args, exc_info=True)
                _scft(app, app._flash_hint, f"{kind} {sub_label}: timeout", 2.5, level=_WARN)
                return
            except FileNotFoundError:
                _log.info("%s delegate: hermes console script not found", kind, exc_info=True)
                _scft(app, app._flash_hint, f"{kind}: hermes CLI not on PATH", 3.0, level=_WARN)
                return
            if rc == 0:
                _scft(app, app._flash_hint, f"{kind} {sub_label}: ok", 2.0)
            else:
                custom = special_case_rc_nonzero(stderr) if special_case_rc_nonzero else None
                if custom is not None:
                    _scft(app, app._flash_hint, custom, 2.5, level=_WARN)
                else:
                    first_err = (stderr.splitlines()[0] if stderr else "").strip() or "see logs"
                    _scft(
                        app, app._flash_hint,
                        f"{kind} {sub_label} failed (rc={rc}): {first_err}",
                        3.0, level=_WARN,
                    )
            if refresh_cb is not None:
                _scft(app, refresh_cb)
        except Exception:  # il-ex-1-exempt: worker catch-all so subprocess delegate never dies silently and leaves the user without feedback
            _log.exception("_async_delegate[%s]: unexpected failure", kind)

    try:
        app.run_worker(_do, thread=True, group=f"{kind}-delegate")
    except Exception:  # il-ex-1-exempt: run_worker startup failure during app teardown is expected race; degrade to flash so caller doesn't crash
        _log.warning("_async_delegate[%s]: run_worker failed", kind, exc_info=True)
        app._flash_hint(f"{kind} delegate could not start", 2.0, level=_WARN)
```

### ADEL-2 — Migrate kanban

`hermes_cli/tui/overlays/kanban.py:456-511` → thin wrapper:

```python
def delegate_kanban_async(
    app: Any,
    args: list[str],
    *,
    overlay: "KanbanOverlay | None" = None,
) -> None:
    """Shell to ``hermes kanban <args...>`` via shared _async_delegate."""
    from hermes_cli.tui.services._async_delegate import _async_delegate

    board = overlay._board_slug if overlay else None

    def _archived_special_case(stderr: str) -> str | None:
        sub_label = args[0] if args else "?"
        return f"kanban {sub_label}: task is archived" if "is archived" in (stderr or "") else None

    _async_delegate(
        app,
        kind="kanban",
        args=args,
        delegate_sync=lambda a: _kanban_bridge.delegate_sync(a, board),
        refresh_cb=(lambda: _refresh_list_if_open(app, overlay)) if overlay else None,
        special_case_rc_nonzero=_archived_special_case,
    )
```

### ADEL-3 — Migrate curator

`hermes_cli/tui/overlays/curator.py:312-354` → thin wrapper:

```python
def delegate_curator_async(app: Any, args: List[str], *, overlay: "CuratorOverlay | None" = None) -> None:
    """Shell to ``hermes curator <args...>`` via shared _async_delegate."""
    from hermes_cli.tui.services._async_delegate import _async_delegate

    _async_delegate(
        app,
        kind="curator",
        args=args,
        delegate_sync=_curator_bridge.delegate_sync,
        refresh_cb=(lambda: _refresh_overlay_if_open(overlay)) if overlay else None,
        # No rc!=0 special-case for curator.
    )
```

## Acceptance criteria

### Behavior preservation (13 tests in `tests/tui/test_async_delegate_helper.py`)

**Helper-only tests (9):**

1. `test_helper_success_flashes_ok` — `delegate_sync` returns `(0, "", "")`; assert `_flash_hint(f"{kind} {sub}: ok", 2.0)` called with no WARN level.
2. `test_helper_nonzero_default_flashes_rc` — `(2, "", "boom\nmore")` → flash `"{kind} {sub} failed (rc=2): boom"` at WARN.
3. `test_helper_nonzero_empty_stderr_uses_see_logs` — `(2, "", "")` → flash contains `"see logs"`.
4. `test_helper_timeout_flashes_timeout` — `delegate_sync` raises `TimeoutExpired`; flash contains `"timeout"` at WARN. **Encodes WHY (operator forensics):** assert the captured log record's `args` tuple contains both `kind` (e.g. `"kanban"`) and the `args` list passed in — a regression dropping the `%r, args` interp would still pass the flash check, but this assertion would fail.
5. `test_helper_filenotfound_flashes_path_hint` — `delegate_sync` raises `FileNotFoundError`; flash contains `"hermes CLI not on PATH"` at WARN. Assert log record's `args` tuple contains `kind` (same forensics rationale as test 4).
6. `test_helper_special_case_wins_over_default_rc_flash` — `special_case_rc_nonzero` returns a string; default rc!=0 flash is NOT called.
7. `test_helper_special_case_returns_none_falls_through` — `special_case_rc_nonzero` returns `None` for the given stderr; default rc!=0 flash IS called.
8. `test_helper_run_worker_start_failure_flashes_hint` — `app.run_worker` raises; outer-try flash fires; `_log.warning` with `exc_info=True`.
9. `test_helper_does_not_invoke_refresh_cb_inline` — `refresh_cb` is a `MagicMock` that raises `RuntimeError("boom")` when called. With a successful `(0,"","")` delegate, the worker completes without exception (outer catch-all log NOT triggered) and `refresh_cb` itself is NEVER called by the helper directly — only handed to `_scft`. **Encodes WHY (contract pin):** `refresh_cb` runs on the app loop, not the worker thread, so the worker's outer try/except cannot guard it — caller owns guarding. Asserts: `_scft.call_args_list[-1].args[1] is refresh_cb` (helper hands it off); `refresh_cb.call_count == 0` (not invoked in-line); outer `_log.exception` was NOT called.

**Regression-pin assertions for kwarg discipline (cross-cutting; not a separate test):** the kwarg-vs-positional discipline from DD-4 is asserted *inside* tests 1 (absence: no `level` in args/kwargs), 2, 3, 4, 5, 8 (presence: `"level" in call_args.kwargs and call_args.kwargs["level"] == _WARN`). Prevents drift back to the broken positional form.

**Kanban migration tests (2) — preserve archived-task path:**

10. `test_kanban_archived_stderr_routes_to_special_case` — call `delegate_kanban_async` with mock bridge returning `(2, "", "task is archived")`; assert flash equals `"kanban <sub>: task is archived"` (not the generic rc!=0 form).
11. `test_kanban_non_archived_stderr_uses_default` — `(2, "", "permission denied")` → generic rc!=0 flash.

**Curator migration tests (2):**

12. `test_curator_helper_schedules_refresh_cb_when_overlay_passed` — `delegate_curator_async(app, args, overlay=overlay)` with successful `(0,"","")` delegate → helper schedules the wrapped `refresh_cb` via `_scft(app, refresh_cb)`. Scope: helper-side responsibility only (whether the closure ultimately decides to refresh, based on `_fetch_inflight`/visibility, is the callback's own concern, not the helper's).
13. `test_curator_no_overlay_skips_refresh` — `delegate_curator_async(app, args, overlay=None)` → `refresh_cb` never scheduled. Asserts via `_scft.call_args_list`: no entry has `refresh_cb` as `args[1]`.

### Invariants must remain green

- `ILEX-3` (worker `body[0]` is `Try`, not import): `_do` worker body starts with the outer `try:` — preserved.
- `il-w1`: the gate is decorator-scoped (`@work`), so `app.run_worker(...)` is out-of-scope for the gate. Inline `# il-w1: thread worker; ...` comment retained on the worker's outer-`try` body (matches existing `kanban.py:478` / `curator.py:323` pattern) for human reviewers.
- `IL-EX-1` justification ≥ 6 words after vocab token: two `except Exception:` blocks in the helper carry justifications; both meet the count.
- `ILAPP-1` cap (currently 2765): unchanged — no app.py edits.

## Out of scope

- New consumers (no other overlays gain delegate paths).
- Changing kanban's archived-task detection logic (still `"is archived" in stderr`).
- Refactoring the bridge modules themselves (`_kanban_bridge`, `_curator_bridge`).
- Adding `@work(exclusive=True)` / `group` cancellation policy — both call-sites currently rely on `group=f"{kind}-delegate"` non-exclusive parallelism; deferred.
- Surfacing exit code or stderr line count in tests for refresh_cb interaction beyond visibility — overlay-state-machine tests live elsewhere.

## Design decisions (resolved)

1. **`refresh_cb` is no-arg.** `Callable[[], None]`. Curator's `_refresh_overlay_if_open(overlay)` and kanban's `_refresh_list_if_open(app, overlay)` are wrapped in closure-lambdas at the call site. Keeps helper signature narrow; matches how WIRE-5/6 already compose them.

2. **Timeout/FNF log at `info`, not `warning`.** Both existing call-sites use `_log.info(..., exc_info=True)` for these expected-degradation paths. Helper preserves `info`.

3. **Helper module location: `services/`.** Both consumers are in `overlays/`, but the helper has no overlay coupling — it's a generic worker pattern. `services/` matches sibling utilities (`_thread_utils.py`, `_slash_parse.py`).

4. **Implicit fix: `sub_label = args[0] if args else "?"`.** Curator's existing helper (`curator.py:319,323`) uses unguarded `args[0]` and would `IndexError` on empty `args`. The shared helper adopts kanban's guarded fallback (`"?"`) for both kinds. Marked as a secondary silent improvement, not a behavior contract change.

5. **`level=_WARN` passed as kwarg, not positional — SILENT BUG FIX.** `_flash_hint(*, level=0, ...)` is keyword-only (`app.py:2626-2635`). Pre-existing positional `_WARN` calls at `kanban.py:482,486` and `curator.py:328,332` would raise `TypeError: _flash_hint() takes ... positional arguments but ... were given` if ever executed. They survive in practice because (a) `_scft` forwards via `app.call_from_thread(fn, *args, **kwargs)` which queues on the event loop, and (b) the WARN paths (timeout / FNF) are rare in tests + interactive use, so the TypeError is logged by Textual's worker harness without user visibility. `safe_call_from_thread` (`services/_thread_utils.py:19`) accepts `**kwargs`, so `level=_WARN` flows through correctly. The helper migration fixes this; tests assert kwarg form (see tests 2-5, 8) to lock it in.

## Risk

LOW. Behavior-preserving extraction with full migration in the same change. Test count (13) covers both helper-only paths and both per-overlay migrations. No invariant gate widening. No new dispatch branches. Touches 3 files: 1 new module, 2 thin-wrapper rewrites.
