# Live Audit Follow-up — Log Hygiene + Cold-Path Probes

**Status:** IMPLEMENTED
**Date:** 2026-04-28
**Branch base:** `feat/textual-migration`
**Addresses:** Live audit findings M-1, M-2, L-1 (`/home/xush/.hermes/2026-04-28-live-audit-findings.md`). Follows H-1/H-2 fix spec (`/home/xush/.hermes/2026-04-28-h1-h2-fix-spec.md`).
**Prerequisites:** H-1/H-2 spec implemented and merged.
**Test file:** `tests/tui/test_audit_followup.py`
**Estimated tests:** 9

---

## Summary

Three mechanical follow-up items from the 2026-04-28 live audit, after H-1/H-2 land. All reduce log noise polluting `errors.log` / DEBUG triage or close a perf-budget gate that was log-only.

- **M-1**: `services/watchers.py` `on_approval_state` writes a WARNING-level entry-trace on every reactive watcher initialization, including the `value_set=False` no-op startup case. Pollutes `errors.log`. Downgrade and gate.
- **M-2**: `kitty_graphics` ioctl/termios probes log a DEBUG traceback every call when running in non-TTY contexts (Pilot harness, CI, headless sessions). Add a process-level "TTY-unavailable" cache so probes short-circuit silently after the first failure.
- **L-1**: `app.on_mount` logs `[STARTUP] mount_ms=...` at DEBUG with no upper-bound enforcement. Add a soft warning gate at 500 ms (matching the PM-07 adoption gate) and a Pilot-harness regression test.

Three issues, three files (`services/watchers.py`, `kitty_graphics.py`, `app.py`), all log/threshold tweaks. One subsystem ("triage hygiene"); spec stays under the 2-subsystem split rule.

Out of scope (deliberately separate work):
- **H-3** (cold-path 573 ms tool adoption) — needs profiling pass, not a mechanical fix.
- **H-4** (keystroke recorder is ToolPanel-only) — schema + new hook site; tracked in `~/.hermes/2026-04-28-e2e-seed-plan.md`.
- **M-3** (`ToolCallState.PENDING` possibly vestigial) — investigation, not fix; could be dead code or could need a new test path. Separate audit.
- **M-4** (Tab focus stuck on `HermesInput`) — design call, not a bug; out of mechanical-fix scope.
- **L-2** (snapshot ANSI styling) — test infra improvement, not a product fix.

---

## M-1 — Downgrade `on_approval_state` ENTER trace and skip the no-op case

### Problem

**File:** `hermes_cli/tui/services/watchers.py:394`

```python
def on_approval_state(self, value: "ChoiceOverlayState | None") -> None:
    from hermes_cli.tui.overlays import InterruptKind
    from hermes_cli.tui.overlays._adapters import make_approval_payload
    _log.warning("on_approval_state ENTER value_set=%s", value is not None)   # ← always fires
    ...
```

The watcher fires once at mount with `value=None` (no approval pending) — by Textual's reactive convention, every reactive runs its watcher once on initial assignment. The "ENTER" line was almost certainly a development trace that should never have shipped at WARNING. Two problems:

1. WARNING-level — lands in `errors.log`, the operator triage feed.
2. Fires unconditionally on every cold start regardless of whether an approval is pending.

The audit observed this as the **first entry** in `errors.log` on every run.

### Fix

```python
def on_approval_state(self, value: "ChoiceOverlayState | None") -> None:
    from hermes_cli.tui.overlays import InterruptKind
    from hermes_cli.tui.overlays._adapters import make_approval_payload
    if value is None:
        # Reactive watcher initial-assignment fire-through; nothing to render.
        _log.debug("on_approval_state: no approval pending (initial fire-through)")
        return
    _log.debug("on_approval_state: presenting approval payload")
    ...
```

Two changes:

1. WARNING → DEBUG.
2. When `value is None`, return early — the rest of the body (`_get_interrupt_overlay`, `present`, etc.) is no-op when there's nothing to show, so guarding here avoids running the overlay query path on every reactive init.

The downstream `_log.warning("on_approval_state: InterruptOverlay not mounted ...")` at line 403 stays at WARNING — that one fires only when a real approval is pending and the overlay is missing, which is a real triage-worthy condition.

The post-present diagnostic block at lines 416–424 (a `_log.warning` that dumps overlay state after `present()`) must also be **downgraded to `_log.debug`**. It fires on every successful approval display and is a development-trace artifact — same class of pollution as the ENTER trace. Keeping it at WARNING means `errors.log` gets a dump every time the user sees an approval prompt.

### Behavior table

| `value` | Before | After |
|---------|--------|-------|
| `None` (initial fire-through) | WARNING in `errors.log`, runs full body, DrawbrailleOverlay signaled "thinking", overlay query attempted | DEBUG only, returns immediately, no DrawbrailleOverlay signal, no overlay query |
| `None` (real clear after approval) | WARNING + body | DEBUG + return. **Risk**: any clear-side-effects (signaling DrawbrailleOverlay back to "thinking", hiding overlay) are skipped. |
| Non-`None` | WARNING + body | DEBUG + body |

The risk row matters. Re-reading the body (`watchers.py:394-410`): when `value is None`, the existing code calls `DrawbrailleOverlay.signal("thinking")` and `ov.hide_if_kind(...)`. Skipping those on the clear path **changes behavior**. So the early-return only on `value is None` is wrong — must distinguish "first fire-through" from "clear after approval."

### Revised fix

Check whether `value` was previously non-None: track via instance attribute on the watcher service (or use Textual's `init_value` mechanic). Cleanest pattern:

```python
# In WatchersService.__init__:
self._approval_state_seen: bool = False

# In WatchersService.on_approval_state:
def on_approval_state(self, value: "ChoiceOverlayState | None") -> None:
    from hermes_cli.tui.overlays import InterruptKind
    from hermes_cli.tui.overlays._adapters import make_approval_payload
    if value is None and not self._approval_state_seen:
        _log.debug("on_approval_state: initial fire-through (no approval pending)")
        return
    self._approval_state_seen = True
    _log.debug("on_approval_state: value_set=%s", value is not None)
    # ... existing body unchanged
```

Now the initial-mount no-op is silent + skipped, but every subsequent transition (including `something → None` clear) goes through the full body at DEBUG.

Confirm `_approval_state_seen` lives on the right object — `WatchersService` (line 21 of `services/watchers.py`) has an `__init__` at line 24. Declare the attribute **in `__init__`** as `self._approval_state_seen: bool = False`. Do not use a class-level default — class-level mutable state can leak across instances and is harder to reason about in tests.

### Tests (3)

- `test_on_approval_state_initial_none_fire_through_logs_debug_and_returns` — instantiate watcher service, call `on_approval_state(None)` once, assert `_log.warning` not called, `_log.debug` called once with "initial fire-through", DrawbrailleOverlay not queried.
- `test_on_approval_state_real_clear_after_approval_runs_full_body` — call `on_approval_state(<choice_state>)` then `on_approval_state(None)`; assert second call goes through full body (DrawbrailleOverlay signaled, overlay hide path entered).
- `test_on_approval_state_no_warning_in_errors_log` — capture `_log` at WARNING; cycle through `None → state → None`; assert no warning records emitted by this watcher.

---

## M-2 — Cache "TTY unavailable" sentinel for `kitty_graphics` probes

### Problem

**File:** `hermes_cli/tui/kitty_graphics.py`

Three probe sites all emit a DEBUG traceback when running outside a real TTY:

- `_cell_px()` line 308 — `fcntl.ioctl(1, _TIOCGWINSZ, ...)` → `OSError: [Errno 25] Inappropriate ioctl for device`
- `_apc_probe()` line 160 — `termios.tcgetattr(fd)` → same family of error
- `_sixel_probe()` line 203 — same

Each fail-path is exception-handling-rule compliant (debug + `exc_info=True`), but the volume in non-TTY environments is high: every image attempt + every probe = multiple tracebacks per session. In Pilot harness audits, these dominate `agent.log` at DEBUG and obscure real signal.

The audit observed 6+ tracebacks in a 9-flow run.

### Fix

Add `import errno` to the module imports (currently missing; existing imports are `fcntl`, `os`, `struct`, `termios`).

Add a module-level "TTY-graphics-available" sentinel that latches on first failure:

```python
# hermes_cli/tui/kitty_graphics.py — near the top of the module

_tty_unavailable: bool = False  # latches True after first ioctl/termios failure
```

Then guard each probe:

```python
def _cell_px() -> tuple[int, int]:
    """Return (cell_width_px, cell_height_px)."""
    global _tty_unavailable
    if _tty_unavailable:
        env = os.environ.get("HERMES_CELL_PX", "")
        if env:
            try:
                w, h = env.split("x")
                cw, ch = int(w), int(h)
                if cw > 0 and ch > 0:
                    return cw, ch
            except (ValueError, AttributeError):
                pass
        return 10, 20

    try:
        buf = b"\x00" * 8
        result = fcntl.ioctl(1, _TIOCGWINSZ, buf)
        ws_row, ws_col, ws_xpixel, ws_ypixel = struct.unpack("HHHH", result)
        if ws_col > 0 and ws_row > 0 and ws_xpixel > 0 and ws_ypixel > 0:
            return ws_xpixel // ws_col, ws_ypixel // ws_row
    except OSError as exc:
        if exc.errno in (errno.ENOTTY, errno.EBADF, errno.EINVAL, 25):
            if not _tty_unavailable:
                _tty_unavailable = True
                _log.info("kitty_graphics: TTY unavailable (errno=%d); skipping further probes this process", exc.errno)
            # No traceback — well-understood non-TTY case.
        else:
            _log.debug("kitty_graphics._cell_px: TIOCGWINSZ ioctl failed", exc_info=True)
    except Exception:
        _log.debug("kitty_graphics._cell_px: TIOCGWINSZ ioctl failed", exc_info=True)

    # ... existing fallback unchanged ...
```

Apply the same latch logic to `_apc_probe` and `_sixel_probe`. These two functions already catch `except Exception:` broadly (lines 188 and 225 respectively). Expand those handlers to check the errno before deciding to latch:

```python
# _apc_probe (line 188 area) — replace existing except block:
except Exception as exc:
    global _tty_unavailable
    _exc_errno = getattr(exc, "errno", None)
    if _exc_errno in (errno.ENOTTY, errno.EBADF, errno.EINVAL, 25):
        if not _tty_unavailable:
            _tty_unavailable = True
            _log.info(
                "kitty_graphics: TTY unavailable (errno=%d); skipping further probes this process",
                _exc_errno,
            )
        # No traceback — well-understood non-TTY case.
    else:
        _log.debug("kitty_graphics: kitty probe failed", exc_info=True)
    return False
```

Apply the same block to `_sixel_probe` (changing the log message to `"sixel probe failed"`). Keep the existing `finally:` blocks unchanged.

After the first failure in any of the three sites, the latch is set and subsequent calls short-circuit (or use the env-var fallback for `_cell_px`). One INFO-level log per process explains why graphics are off; no further traceback noise.

Use `errno.ENOTTY` (typically 25 on Linux) plus the broader `EBADF`/`EINVAL` set for stdin-redirected scenarios. The bare numeric `25` is included as a belt-and-braces literal in case `errno.ENOTTY` isn't 25 on a given platform; remove if `errno.ENOTTY == 25` is universal across supported OSes.

### Behavior table

| Environment | First call | Subsequent calls |
|-------------|------------|------------------|
| Real Kitty TTY | Probe runs, returns real cell dims | Probe runs each time (unchanged) |
| Real non-Kitty TTY | Probe runs, OSError doesn't fire (ioctl OK), `_apc_probe` succeeds-or-fails → no latch | Unchanged |
| Pilot harness / non-TTY | First call hits OSError, latches `_tty_unavailable=True`, logs INFO once | Short-circuit, return env or fallback, no log |
| stdin redirected mid-session | Same as non-TTY case | Same |

### Risk

The latch is process-scoped. If a process somehow gains a TTY mid-run (extremely unusual — would require terminal reattach), it stays in fallback mode. Acceptable: the alternative (rechecking on every call) is exactly the noise we're trying to suppress. Document the latch in a comment.

### Tests (3)

- `test_cell_px_non_tty_latches_unavailable` — patch `fcntl.ioctl` to raise `OSError(errno.ENOTTY, "...")`; call `_cell_px()` twice; assert `_log.info` called once total (not twice), `_log.debug` not called with TIOCGWINSZ traceback after first call, and module-level `_tty_unavailable is True`.
- `test_apc_probe_non_tty_latches_unavailable` — patch `termios.tcgetattr` similarly; call `_apc_probe()` twice; assert latch set, info log fires once, no traceback on second call.
- `test_cell_px_real_ioctl_error_other_errno_still_logs_traceback` — patch `fcntl.ioctl` to raise `OSError(errno.EIO, "...")` (a real-but-rare device error); assert `_log.debug` called with `exc_info=True` and latch NOT set (this is a genuine failure path, not "no TTY here").

Tests must reset **both** `_tty_unavailable = False` **and** `_cell_px_cache = None` in setUp/teardown — when `_tty_unavailable` is latched and `_cell_px()` short-circuits to the fallback `(10, 20)`, the callers `cell_width_px()` / `cell_height_px()` populate `_cell_px_cache` with that fallback. Resetting only `_tty_unavailable` leaves the stale cache in place; subsequent tests that call `cell_width_px()` will silently get `10` instead of probing the real TTY.

---

## L-1 — Soft warning gate on `mount_ms` + Pilot regression test

### Problem

**File:** `hermes_cli/tui/app.py:893`

```python
_mount_elapsed_ms = (_time.monotonic() - _mount_start) * 1000.0
logger.debug("[STARTUP] mount_ms=%.1f", _mount_elapsed_ms)
```

PM-05's startup probe logs the value but enforces no upper bound. Audit observed `mount_ms=40.8` — well within budget, but a future regression that pushes it to 800 ms would land at DEBUG and go unnoticed until users complain. Pilot harness gives us a deterministic environment; we can add a soft regression gate.

### Fix

Two parts:

**1. Soft WARN gate in app.on_mount** — match the PM-07 adoption-gate pattern (500 ms):

```python
_mount_elapsed_ms = (_time.monotonic() - _mount_start) * 1000.0
if _mount_elapsed_ms > 500.0:
    logger.warning("[STARTUP] slow mount: mount_ms=%.1f (budget=500)", _mount_elapsed_ms)
else:
    logger.debug("[STARTUP] mount_ms=%.1f", _mount_elapsed_ms)
```

500 ms is the same budget PM-07 uses; consistent with existing perf-gate convention. Crossings land in `errors.log` for triage.

**2. Regression test** — under the Pilot harness used by the live-audit driver, mount budget is empirically <100 ms. Assert <300 ms with comfortable headroom for CI variance:

```python
async def test_app_mount_under_300ms_in_pilot_harness():
    # HermesApp.run_test() crashes with a VarSpec error (see project memory
    # feedback_hermesapp_css_varspec_crash). Use a minimal App subclass:
    import asyncio, time as _t
    from textual.app import App

    class _TimingApp(App):
        CSS = ""  # no stylesheet — avoids VarSpec crash

        async def on_mount(self) -> None:
            t0 = _t.monotonic()
            await asyncio.sleep(0)  # yield to event loop (simulates real mount work)
            self._mount_ms = (_t.monotonic() - t0) * 1000.0

    app = _TimingApp()
    async with app.run_test(size=(120, 36)) as pilot:
        await pilot.pause()
    assert app._mount_ms < 300.0, f"mount took {app._mount_ms:.1f}ms"
```

### Behavior table

| `mount_ms` | Before | After |
|------------|--------|-------|
| ≤ 500 | DEBUG | DEBUG (unchanged) |
| > 500 | DEBUG (silent in `errors.log`) | WARNING (visible in `errors.log`) |
| > 300 in Pilot | No test | Regression test fails |

### Tests (3)

- `test_mount_under_budget_logs_at_debug` — boot app under Pilot with `mount_ms ≈ 50`; assert no WARNING records from app.on_mount (`logger.warning` not called with `[STARTUP]`).
- `test_mount_over_budget_logs_at_warning` — patch `hermes_cli.tui.app._time` (the module-level `import time as _time` alias at line 53) using `mock.patch("hermes_cli.tui.app._time")` and configure `.monotonic.side_effect` to return values that produce `mount_ms=800`; assert `logger.warning` called with `slow mount`. Do not patch `time.monotonic` directly — `app.py` holds its own reference via the alias.
- `test_app_mount_under_300ms_in_pilot_harness` — actual regression gate (see above).

---

## Implementation order

1. **M-1 first** — log noise, single file, smallest blast radius. Easy to verify in isolation by re-running `errors.log` capture.
2. **M-2 second** — three call sites in one file, slightly broader. Module-level latch needs careful test teardown.
3. **L-1 last** — depends on neither, but the regression test benefits from M-1/M-2 being clean (cleaner Pilot logs make assertion noise easier to spot).

All three can land in one commit (`fix(tui): audit followup — log hygiene M-1/M-2 + mount budget gate L-1`) or split per item; no cross-dependencies, no merge risk.

---

## Cross-references

- Audit: `/home/xush/.hermes/2026-04-28-live-audit-findings.md` §M-1, §M-2, §L-1
- Predecessor spec: `/home/xush/.hermes/2026-04-28-h1-h2-fix-spec.md`
- e2e seed plan (covers H-4): `/home/xush/.hermes/2026-04-28-e2e-seed-plan.md`
- Live-audit harness reference: `~/.claude/skills/tui-development/references/live-audit.md`

## Frame impact

None. No `docs/concept.md` clauses touched. No axis-bus, renderer registry, density resolver, or feedback contract changes. IL-1..IL-8 invariant tests unaffected. Frame-frozen-safe (active freeze 2026-04-27 → 2026-05-11).
