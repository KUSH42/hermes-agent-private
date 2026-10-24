# Workers — Exception Discipline Sweep + Invariant Gate (SPEC-WRK)

**Status:** IMPLEMENTED
**Date:** 2026-05-02
**Branch base:** `feat/textual-migration`
**Addresses:** APP-H1, APP-H2, APP-H3, APP-H4, SVC-H1, SVC-H2, STREAM-MATH-WORKER, PACER-TICK-NO-EXC, ANIM-CLOCK-TICK-SWALLOW, ANIM-TICK-RENDER-NOLOG, CD-8 (worker pool leak)
**Test file:** `tests/tui/test_worker_exception_discipline.py` + extension to `tests/tui/test_invariants.py`
**Estimated tests:** 29 (26 from WRK-1..WRK-9 + 3 IL-W1 = 29). WRK-10a..WRK-10p add no per-site tests — the IL-W1 gate is their regression test.

> **Line refs valid as of commit `9b61a2793`** (branch `feat/textual-migration`, 2026-05-03). Re-check if rebasing.

> **Split waiver:** This spec touches 7 modules but is policy-cohesive — every change implements the same project-rule clause ("`@work` bodies wrap in try/except + log"). Splitting would duplicate the IL-W1 invariant test and the project-rule citation across 4+ specs. Accepted as a single spec on cohesion grounds; no risky phase needs independent rollback (each WRK-N is independently revertable at the function level).

---

## Summary

Project rule: every `@work(thread=True)` body and every async `@work` loop must wrap top-level logic in try/except logging via `_log.exception(...)`. The 2026-05-02 audit found **at least 7 violators** across `services/io.py`, `app.py`, `services/tools.py`, `response_flow.py`, `character_pacer.py`, `animation.py`, `drawbraille_overlay.py`. A silent worker death today produces "output stops forever" or "BashService.\_running stuck True" with zero diagnostic. This spec fixes the seven violators and adds an `IL-W1` invariant test that lints any new `@work` decoration for the wrapper pattern, closing the policy-vs-enforcement gap.

---

## WRK-1 — `consume_output` async worker has no top-level try/except

### Problem

`hermes_cli/tui/services/io.py:50-133` runs `while True: chunk = await app._output_queue.get(); app.hooks.fire(...); ...` without an outer try/except. Uncaught exception from `app.hooks.fire(...)` or panel mutations kills the worker silently — output stream stops for the rest of the session, no log entry.

> Reviewer-corrected line range (M1): the function spans lines 50-133 (not 50-90); the bare `except Exception: pass` flush-sentinel branch is at **lines 79-80** (not 75-80). Inner `NoMatches: pass` at **lines 131-132** is a best-effort DOM query — needs an explanatory comment per project rule (added below).

### Logger symbol

`services/io.py` already imports `logger` (the file uses `logger.debug(...)` etc.). Use `logger.exception(...)` and `logger.warning(...)` consistently in this section — do **not** introduce `_log` aliasing here.

### Fix

This wrap is **additional** — it adds a per-iteration outer try/except *around* the existing dispatch logic. It does not replace the existing inner try/excepts (NoMatches guards, per-chunk record_raw guard, etc.); those stay as-is.

```python
try:
    chunk = await app._output_queue.get()
    # ... existing dispatch ...
except (SystemExit, KeyboardInterrupt, asyncio.CancelledError):
    raise
except Exception:
    logger.exception("consume_output: chunk dispatch failed; continuing")
    continue
```

The bare `except Exception: pass` at lines 79-80 (flush sentinel branch, APP-H2) becomes `logger.warning("io.consume: end-of-turn flush_live failed", exc_info=True)`.

The inner `except NoMatches: pass` at lines 131-132 gains a comment: `# NoMatches expected during teardown; panel may unmount mid-chunk`. No behaviour change.

**Outer-except semantics (M5):** `_first_chunk_in_turn` is per-turn state owned by the engine; on outer-except (mid-turn worker failure) we explicitly do NOT reset it — the next `chunk` resumes the same turn. If a future fix routes a "turn boundary" sentinel through this loop, that branch must reset the flag itself. Documenting the inconsistency here so a reviewer doesn't flag it as a bug.

### Tests (4)

- `test_consume_output_continues_after_dispatch_exception` — inject panel that raises on append; assert next chunk still dispatched.
- `test_consume_output_logs_exception` — assert `logger.exception` called once with "consume_output" in message.
- `test_consume_output_propagates_cancelled_error` — `asyncio.CancelledError` re-raised, not swallowed.
- `test_flush_sentinel_failure_logs_warning` — flush_live raises; assert `logger.warning` with `exc_info` truthy; loop continues.

---

## WRK-2 — `_start_bash_worker` thread leaks `_running=True`

### Problem

`hermes_cli/tui/app.py:1056-1061`:

```python
@work(thread=True)
def _start_bash_worker(self, cmd, block):
    self._svc_bash._exec_sync(cmd, block)  # no try/except
```

If `_exec_sync` raises before its inner finally clears `_running`, `BashService._running` stays `True` forever — every subsequent bash command short-circuits silently.

### Fix

> Logger symbol (M2): `app.py` uses `logger` (defined `logger = logging.getLogger(__name__)` at line 149). Use `logger.exception(...)` — **not** `_log.exception(...)` — for every fix in `app.py` (WRK-2, WRK-3, WRK-9). Do not introduce a `_log = logger` alias.

```python
@work(thread=True)
def _start_bash_worker(self, cmd, block):
    try:
        self._svc_bash._exec_sync(cmd, block)
    except Exception:
        logger.exception("_start_bash_worker: exec failed")
    finally:
        self._svc_bash._running = False
```

### Tests (3)

- `test_bash_worker_clears_running_on_exception` — `_exec_sync` raises; assert `BashService._running is False` after worker completes.
- `test_bash_worker_logs_on_exception` — assert `logger.exception` called (per WRK-2 logger-symbol callout: `app.py` uses `logger`, not `_log`).
- `test_bash_worker_clears_running_on_success` — happy path still clears.

---

## WRK-3 — `_run_git_poll` worker leaks `_git_poll_in_flight=True`

### Problem

`hermes_cli/tui/app.py:1129-1138`. `poller.poll()` raises (subprocess timeout, OSError) → worker dies → `_git_poll_in_flight` is only cleared in `on_workspace_updated`, which is never posted → all future polls become no-ops.

> Reviewer note (resolved): an earlier draft posted `WorkspaceUpdated(None)` from the except branch. That would crash `on_workspace_updated` at `app.py:1196` (`tracker.apply_snapshot(event.snapshot)` runs unconditionally, would raise `AttributeError` on `None`), and the actual call site (`app.py:1138`) takes a `poll_elapsed_ms` kwarg the draft dropped. The fix below uses a tiny app-thread helper instead — no fake snapshot, no signature drift.

### Fix

Add a one-line helper on the app that runs on the event loop:

```python
def _clear_git_poll_inflight(self) -> None:
    """App-thread: clear in-flight flag and re-trigger if a poll was queued."""
    self._git_poll_in_flight = False
    if self._git_poll_retrigger:
        self._git_poll_retrigger = False
        self._trigger_git_poll()
```

Then wrap the worker:

```python
@work(thread=True, group="git-poll")
def _run_git_poll(self) -> None:
    import time as _t
    poller = getattr(self, "_git_poller", None)
    if poller is None:
        return
    _t0 = _t.perf_counter()
    try:
        snapshot = poller.poll()
    except Exception:
        logger.exception("_run_git_poll: poller.poll() failed")
        self.call_from_thread(self._clear_git_poll_inflight)
        return
    elapsed_ms = (_t.perf_counter() - _t0) * 1000.0
    self.post_message(WorkspaceUpdated(snapshot, poll_elapsed_ms=elapsed_ms))
```

Rationale: `WorkspaceUpdated` requires a real `GitSnapshot` (apply_snapshot has no None branch); fabricating an empty one would mask a real failure as "clean repo". Routing the in-flight reset through `call_from_thread` is correct and preserves the retrigger-coalescing semantics of `_trigger_git_poll`.

### Tests (3)

- `test_git_poll_clears_inflight_on_exception` — poll raises; assert `call_from_thread(_clear_git_poll_inflight)` invoked; after invocation, `_git_poll_in_flight is False`.
- `test_git_poll_logs_on_exception` — `logger.exception` called once with `"_run_git_poll"` in message.
- `test_git_poll_retrigger_fires_after_failure_clear` — set `_git_poll_retrigger=True`, poll raises, assert `_trigger_git_poll` runs after clear.

---

## WRK-4 — `_flush_math_block` `_render_worker` has no exception path

### Problem

`hermes_cli/tui/response_flow.py:1379-1391`. `run_worker(_render_worker, thread=True)` runs Pillow/matplotlib without try/except. Renderer crash → invisible to event loop → user sees nothing happen, no log, no fallback.

### Fix

Wrap the existing body in try/except, reusing the same unicode fallback the success path already uses (`render_unicode` → `_mount_math_unicode`). No new helpers — `_safe_callback`/`_on_render_done`/`_on_render_failed` do not exist in `response_flow.py`; the actual contract is `_app2.call_from_thread(self._mount_math_unicode | self._mount_math_image, ...)`.

> **Deliberate behaviour change (M3):** the rewritten worker hoists the `_app2 = getattr(self._panel, "app", None)` check **before** the `render_block` call (today the worker calls `render_block` first, then the call_from_thread dispatch is the only consumer of `_app2`). After this change: if the panel is torn down mid-call (panel.app becomes None between dispatch and entry), the worker now early-returns and skips rendering altogether, instead of rendering and failing on dispatch. This is intentional — rendering a math block whose panel has gone away is wasted work — but call it out in the changelog so a reviewer doesn't flag it as a regression.

```python
def _render_worker() -> None:
    _app2 = getattr(self._panel, "app", None)
    if _app2 is None:
        return  # panel disappeared mid-render; drop result
    try:
        path = _get_math_renderer().render_block(latex_copy, dpi=dpi)
    except Exception:
        _log.exception("math render_block failed; falling back to unicode")
        try:
            unicode_repr = _get_math_renderer().render_unicode(latex_copy)
            _app2.call_from_thread(self._mount_math_unicode, unicode_repr)
        except Exception:
            _log.exception("math fallback render_unicode also failed; dropping block")
        return
    if path is None:
        unicode_repr = _get_math_renderer().render_unicode(latex_copy)
        _app2.call_from_thread(self._mount_math_unicode, unicode_repr)
    else:
        _app2.call_from_thread(self._mount_math_image, path, max_rows, latex_copy)
```

The secondary try guards against a degenerate case where unicode rendering itself raises (matplotlib import error during fallback) — log and bail rather than re-raise into a worker that has no caller.

### Tests (2)

- `test_math_render_worker_logs_on_exception` — `render_block` raises; `_log.exception` called once with `"render_block failed"` in message; `call_from_thread(_mount_math_unicode, ...)` dispatched.
- `test_math_render_worker_double_failure_logs_and_bails` — both `render_block` and `render_unicode` raise; two `_log.exception` calls; no `call_from_thread` dispatched.

---

## WRK-5 — `CharacterPacer._tick` propagates `on_reveal` exception, killing timer

### Problem

`hermes_cli/tui/character_pacer.py:84-122`. `self._on_reveal("".join(batch))` — if `on_reveal` raises, exception propagates to Textual's `set_interval` and may stop the timer permanently with no log.

### Fix

**Step 0 — add a module logger.** `character_pacer.py` currently has no logger at all (verified at file head: imports are `collections`, `time`, `typing.Callable` only). Add at the top of the module:

```python
import logging
_log = logging.getLogger(__name__)
```

Without this the project rule ("every module that can raise must import logging") is violated, and the new `_log.exception` calls below would NameError.

**Step 1 — wrap `_on_reveal` call in `_tick`** (verified 2026-05-03: `self._on_reveal("".join(batch))` at line 118 of `character_pacer.py`):

```python
try:
    self._on_reveal("".join(batch))
except Exception:
    self._reveal_failure_count += 1
    _log.exception("CharacterPacer._tick: on_reveal raised (failure %d)", self._reveal_failure_count)
    if self._reveal_failure_count >= 3:
        _log.error("CharacterPacer: stopping after 3 consecutive on_reveal failures")
        self.stop()
```

(Add `self._reveal_failure_count: int = 0` to `__init__`.)

**Step 2 (LOW, optional) — `_stop_timer` swallow narrowing.** The bare `except Exception: pass` is at **lines 75-76** of `character_pacer.py` (try-block spans lines 73-76; the `self._timer = None` at line 77 sits outside the try, inside the enclosing `if`). The bare swallow already has the explanatory comment `# timer already stopped or collected — safe to ignore`, which satisfies the project rule's third clause ("explicit comment explaining why swallowing is correct"). Reviewer M4 is correct that this is technically compliant. We still narrow the exception class for hygiene — `timer.stop()` realistically raises `RuntimeError` only after Textual shutdown, and `AttributeError` if `self._timer` was clobbered to a non-Timer:

```python
def _stop_timer(self) -> None:
    if self._timer is not None:
        try:
            self._timer.stop()
        except (RuntimeError, AttributeError):
            _log.debug("CharacterPacer._stop_timer: timer.stop raised", exc_info=True)
        self._timer = None
```

### Tests (4)

- `test_pacer_logs_on_reveal_exception` — on_reveal raises; tick continues; `_log.exception` called.
- `test_pacer_stops_after_three_failures` — three consecutive failures → `_timer.stop` called, `_log.error` emitted.
- `test_pacer_timer_stop_runtime_error_logged` (rewrite of "narrow_swallow") — patch `timer.stop` to raise `RuntimeError("Textual shutdown")`; assert `_log.debug` called with `exc_info` truthy and `self._timer` set to `None`.
- `test_pacer_timer_stop_attribute_error_logged` — patch `_timer` to a sentinel without `stop`; assert `AttributeError` is caught and logged at DEBUG.

---

## WRK-6 — `AnimationClock` tick callback unbounded; bad subscriber kills 15Hz bus

### Problem

`hermes_cli/tui/animation.py:206-221`. The 15Hz tick iterates `self._subscribers.items()` (already a `dict[int, tuple[int, Callable]]` — `sub_id → (divisor, callback)`) and calls `callback()` with no try/except. One buggy subscriber takes down all subscribers.

### Fix

Do **not** repurpose `_subscribers` — its value tuple `(divisor, callback)` is load-bearing for the divisor-scheduled tick gate (`if self._tick % divisor == 0`). Add a parallel failure-count map keyed by `sub_id`:

```python
# in __init__:
self._subscriber_failures: dict[int, int] = {}
```

Then in `tick()`:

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
    if _s_ms > slowest_ms:
        slowest_ms = _s_ms
        slowest_id = sub_id
```

`unsubscribe(sub_id)` must also clear `_subscriber_failures.pop(sub_id, None)` to avoid a slow leak across re-subscriptions.

### Tests (4)

- `test_clock_isolates_subscriber_exception` — one raises; others still tick.
- `test_clock_unsubscribes_after_five_failures` — five raises → callback removed.
- `test_clock_logs_each_subscriber_failure` — `_log.exception` called per failure.
- `test_clock_unsubscribe_clears_failure_count` (L3) — subscriber accrues N<5 failures; explicit `unsubscribe(sub_id)` called; assert `_subscriber_failures` no longer contains `sub_id` (otherwise re-subscribing the same sub_id would inherit a stale failure count and unsubscribe early).

---

## WRK-7 — `drawbraille_overlay._tick` doesn't catch `engine.next_frame`

### Problem

`hermes_cli/tui/drawbraille_overlay.py:1048-1050`:

```python
with measure("drawbraille_frame"):
    frame_str = engine.next_frame(params)
```

`next_frame` raises → tick crashes → if engine has bad state, every subsequent tick crashes.

### Fix

Engine selection in `drawbraille_overlay.py` flows through `self._orchestrator.get_engine(params, cfg, ...)` — there is no `_switch_engine` method, and synthesizing one would require the orchestrator's full param/cfg context that the tick path doesn't own. Instead, set a fail-safe flag and bail; the next tick will skip rendering, so a broken engine cannot wedge the 15Hz bus or spam logs.

```python
# add to __init__ (or class default):
self._engine_failure_count: int = 0
self._failsafe_disable: bool = False
```

In `_tick` (around line 1048):

```python
if self._failsafe_disable:
    return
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
```

The one-shot `_log.error` (gated on `not self._failsafe_disable`) prevents log spam — once disabled, subsequent ticks early-return without logging. Manual recovery (e.g. `/anim` overlay reset) clears `_failsafe_disable` and `_engine_failure_count` together.

### Tests (2)

- `test_drawbraille_tick_logs_engine_exception` — first failure logs `_log.exception` with engine class name.
- `test_drawbraille_failsafe_disable_after_three_failures` — three failures sets `_failsafe_disable=True`, fourth call early-returns without invoking `engine.next_frame`, no additional `_log.error` emitted on subsequent ticks.

---

## WRK-8 — `_classify_with_timeout` leaks worker threads on TimeoutError (CD-8)

### Problem

`hermes_cli/tui/services/tools.py:35-48`. On `TimeoutError`, the executor thread keeps running until classify returns. ReDoS in `classify_content` saturates the 2-worker pool.

### Fix

- Bump `max_workers=4` (classifications are bursty during plan fan-out — observed up to 6 concurrent classify calls during a single TodoWrite expansion in the 2026-05-02 audit traces, against the current 2-worker pool).
- Track in-flight futures in a class attribute; on timeout, attempt `future.cancel()` (best-effort) and increment a `_pool_starvation_count` counter.
- Surface counter via `/tools` overlay diagnostics tab.

> **Observability note (L2):** the `_pool_starvation_count` metric must be readable from the `/tools` overlay using a stable, constant key string (e.g. `"classify_pool_starvation"` — define as a module-level `_POOL_STARVATION_METRIC_KEY` constant). The regression test (`test_classify_timeout_increments_starvation_counter`) asserts on this constant, not on the literal string, so renaming the metric remains a one-line change.

> Perf cite: `concurrent.futures.ThreadPoolExecutor.submit` blocks at most when `max_workers` are busy AND a new task is queued — but the relevant observation here is that timed-out tasks continue running on their thread, so under sustained ReDoS one thread can stay pegged for >50ms × N tasks. With 2 workers this saturates after 2 bad regexes; with 4 it absorbs the burst. Empirical confirmation via the `_pool_starvation_count` counter exposed in `/tools` is the acceptance criterion — no synthetic benchmark required. Empirical only; `_pool_starvation_count` is the verification surface, no SLO promised.

### Tests (2)

- `test_classify_timeout_increments_starvation_counter`
- `test_classify_pool_size_is_4`

---

## WRK-9 — `_consume_output` / `_play_effects` delegate adapters

### Problem

`hermes_cli/tui/app.py:2314-2317` and `app.py:2335-2343` are async `@work` decorations whose body is a single `await self._svc_io.<method>(...)` line. They have no try/except. Per IL-W1's literal AST check (top-level statement must be `Try`), they would be flagged as violators.

These are **delegate adapters** — the only purpose is to schedule the inner service method as a Textual worker. The real exception discipline lives in the delegate body (`IOService.consume_output` is fixed by WRK-1; `play_effects_async` already has its own outer try in `services/io.py`).

### Fix

Two equally acceptable options; choose **B** for uniformity with the rest of the spec:

**Option A — exemption comment.** Per IL-W1's `# il-w1: <reason>` exemption rule:

```python
@work(exclusive=True)  # il-w1: delegate adapter; body=single-await to IOService.consume_output (wrapped in WRK-1)
async def _consume_output(self) -> None:
    await self._svc_io.consume_output()

@work  # il-w1: delegate adapter; body=single-await to IOService.play_effects_async (already wrapped)
async def _play_effects(self, effect_name: str, text: str, params=None) -> None:
    await self._svc_io.play_effects_async(effect_name, text, params)
```

**Option B (chosen) — wrap explicitly.** Adds a tiny try/except so IL-W1 stays a literal-AST check with no exemption logic to implement first.

> **M4 correction — `_consume_output` must re-raise.** `_consume_output` is invoked exactly once at startup (`app.py:807`: `self._consume_output()  # starts the @work consumer`). If the adapter's outer `except Exception` swallows the failure, the consumer worker exits cleanly and the output queue is **never drained again for the rest of the session** — every subsequent token disappears silently with no restart path. The adapter must therefore log **and re-raise**, so Textual marks the worker as failed and surfaces the failure (visible in the worker manager / logs). `_play_effects` is fire-and-forget per call (re-invoked on every effect playback), so a swallow there is recoverable — but use the same re-raise pattern for symmetry and so future callers can rely on worker-failed semantics.

```python
@work(exclusive=True)
async def _consume_output(self) -> None:
    try:
        await self._svc_io.consume_output()
    except (SystemExit, KeyboardInterrupt, asyncio.CancelledError):
        raise
    except Exception:
        logger.exception("_consume_output adapter: IOService.consume_output raised")
        raise  # surface to Textual worker manager — consumer is invoked once at startup; swallowing kills output for the session

@work
async def _play_effects(self, effect_name: str, text: str, params=None) -> None:
    try:
        await self._svc_io.play_effects_async(effect_name, text, params)
    except (SystemExit, KeyboardInterrupt, asyncio.CancelledError):
        raise
    except Exception:
        logger.exception("_play_effects adapter: play_effects_async raised")
        raise  # symmetry with _consume_output; per-call, recoverable on next playback
```

Rationale for B: the consume_output WRK-1 wrap is per-iteration; if the loop itself fails to start (e.g. `_output_queue` not yet created during teardown), only the adapter wrap catches it. For `_play_effects` the inner method swallows TTE-rendering errors, but a programmer error before the await (param unpacking) escapes uncaught.

### Tests (2)

- `test_consume_output_adapter_logs_and_reraises` — patch `IOService.consume_output` to raise; assert `logger.exception` called with adapter message **and** the original exception propagates out of the adapter (so Textual marks the worker failed). Use `pytest.raises` against the awaited coroutine.
- `test_play_effects_adapter_logs_and_reraises` — same shape against `play_effects_async`; assert log + re-raise.

---

## IL-W1 — Invariant gate: every `@work` decoration must wrap body in try/except

### Problem

The project rule (`.claude/CLAUDE.md` "Exception handling" section) is enforced ad hoc. New code keeps adding bare `@work` workers.

### Lint rule shape

AST-walk every `.py` under `hermes_cli/tui/` looking for functions decorated with `@work(...)` (any args). For each such function, the **body's first statement** must be a `Try` node — modulo a small allow-list of leading "preamble" statements that don't raise on their own (`Import`, `ImportFrom`, plain bare-name assignments like `worker = get_current_worker()`, and assignments whose RHS is a `Call` to `time.perf_counter`/`time.monotonic`/`getattr` with a default).

> The reviewer (H1) demonstrated that requiring **literal** `body[0] == Try` is too strict — at least 8 currently-correct or already-covered worker bodies open with imports / one-line assignments / cancellation early-returns. The lint must encode the project rule's intent ("all raising statements are inside a try with logging"), not the syntactic shape "first statement is Try". Two ways to satisfy:
>
> (a) **Wrap-up.** The function's `Try` block must enclose every potentially-raising statement. The fix is mechanical: hoist the existing inner try one level up to enclose the leading assignments / imports.
> (b) **Exemption.** Add a `# il-w1: <reason>` comment on the line **immediately above** the `@work` decoration. The IL-W1 AST walker reads the source line by `decorator.lineno - 1` regardless of multi-line decorator span; the comment must precede the `@` token's line (use `decorator.lineno - 1`, NOT `decorator.end_lineno - 1` — `end_lineno` would break detection on multi-line decorators by reading the line above the decorator's last argument). The walker checks for the lexical comment prefix. The reason text is required and gets surfaced in the lint failure if the file later gains an unwrapped worker.

The walker raises with the offending `file:line` and either "missing top-level try" or "exemption comment requires a non-empty reason after `il-w1:`".

### Per-site disposition (H1)

Every `@work` decoration in `hermes_cli/tui/` must land in **exactly one** of the following buckets after this spec lands. Sites already handled by WRK-1..WRK-9 above are listed for completeness.

**Already wrapped by earlier WRK-N sub-clauses** (no further action):

- `services/io.py` `consume_output` — WRK-1
- `app.py:1056` `_start_bash_worker` — WRK-2
- `app.py:1129` `_run_git_poll` — WRK-3
- `response_flow.py:~1379` `_render_worker` (`_flush_math_block`) — WRK-4
- `app.py:2314` `_consume_output` adapter — WRK-9
- `app.py:2335` `_play_effects` adapter — WRK-9

**Wrap-up (move existing inner try upward)** — these have a try inside the body but it does not enclose the leading preamble statements:

- **WRK-10a** `app.py:1077` `_init_workspace_tracker` — body opens with `import os as _os; import subprocess as _sp` before the try. Imports cannot raise here in practice, but the project rule is "wrap top-level logic". Fix: leave imports at the top of the file (move both to module-level imports of `os` / `subprocess` if not already imported), or use the exemption (see WRK-10a-EXEMPT below). Pick exemption — the imports are stdlib, idempotent, and already covered by the existing inner try for `git rev-parse`. Add `# il-w1: stdlib imports + git-rev-parse failure already logged inside (line 1090)` above `@work(thread=True)`.
- **WRK-10b** `widgets/renderers.py:535` `_drain_chars` — body opens with `delay = self._tw_delay; burst = self._tw_burst` before `try:`. Fix: hoist the try to enclose those two assignments (they are attribute reads on `self` and could AttributeError if `__init__` failed weirdly, though unlikely). Wrap the whole `delay = ...; burst = ...; while ...` in:
  ```python
  try:
      delay = self._tw_delay
      burst = self._tw_burst
      while self.is_mounted:
          ...
  finally:
      self._animating = False
  ```
  The existing `try/finally` (verified 2026-05-03: `try:` at line 544, `finally:` at line 574, finally-body ends line 575) already exists for `_animating` cleanup; the change is to extend its `try:` upward to start at the function entry. No new logger needed — `_drain_chars` is a steady-state drain whose only failure mode (queue cancellation) is already routed through `asyncio.TimeoutError` / `asyncio.QueueEmpty`. Add an outer `except Exception: _log.exception("_drain_chars: drainer crashed")` *inside* the existing try/finally — placed before the `finally:` block, not wrapping the try/finally itself — to catch any AttributeError-on-startup case while preserving the `_animating = False` cleanup.
- **WRK-10c** `tool_panel/_footer.py:319` `_render_in_worker` — body opens with two `from ... import ...` statements + a `clamp = _clamp_for_tier(tier)` call before the try at line 324. `_clamp_for_tier` is pure-arithmetic so cannot raise; the imports are idempotent and `_clamp_for_tier` is total over `DensityTier` (implementer must re-verify `_clamp_for_tier` is total over `DensityTier` at WRK-10c implementation time — if a new tier value is added without a matching clamp branch, this exemption rationale breaks). The existing inner try already logs and falls back. Fix: **exemption**. Add `# il-w1: imports + pure clamp call before try; renderer.build_widget failure logged at line 327` above `@work(thread=True, exclusive=True, group="slow-render")`.
- **WRK-10d** `path_search.py:106` `_walk` — body opens with `t_start = time.perf_counter()` (cannot raise) and a long sequence of pure assignments before any nested try. The cooperative cancellation is the design contract; an unhandled exception would leak the perf timer but not the worker. Fix: **wrap-up**. Add an outer `try: ... except Exception: _log.exception("path_search._walk: scan crashed", exc_info=True); return` enclosing the whole function body. **Hard prerequisite:** `path_search.py` does NOT import logging — add `import logging; _log = logging.getLogger(__name__)` at module top as a prerequisite step for WRK-10d. Without this prerequisite, the `_log.exception` call would NameError. (Verified 2026-05-03: file has only `_log_first_batch` perf helper, no `import logging`, no `_log`.)

**Exempt** — the in-body try-with-logging already covers all raising statements; add `# il-w1:` comment with documented rationale:

- **WRK-10a-EXEMPT** `app.py:1077` `_init_workspace_tracker` — see WRK-10a above. Comment: `# il-w1: stdlib imports + git rev-parse failure logged inside (line 1090)`.
- **WRK-10e** `app.py:1161` `_analyze_complexity` — body has no try/except at all. `analyze_complexity(path)` is the only raising call; `tracker.set_complexity` and `_refresh_workspace_overlay` are pure. Reviewer is right that this needs a fix, **not** an exemption. Reclassify: **wrap-up**. Add:
  ```python
  @work(thread=True, group="complexity")
  def _analyze_complexity(self, path: str) -> None:
      tracker = getattr(self, "_workspace_tracker", None)
      if tracker is None:
          return
      try:
          warning = analyze_complexity(path)
      except Exception:
          logger.exception("_analyze_complexity: analyze_complexity(%r) failed", path)
          return
      self.call_from_thread(tracker.set_complexity, path, warning)
      self.call_from_thread(self._refresh_workspace_overlay)
  ```
- **WRK-10f** `preview_panel.py:157` `_load_preview` — body opens with `worker = get_current_worker(); if worker.is_cancelled: return` then a `try:` at line 164 that already logs (`OSError`) and the existing `except OSError as e:` posts a user-visible PlainReady message. Fix: **exemption**. Comment: `# il-w1: cancellation early-return is non-raising; OSError handled at line 204`.
- **WRK-10g** `widgets/prose.py:216` `_prerender_halfblock` — body is a plain `for span in spans:` loop, no try. `self._image_cache.get_strips(...)` and `self.app.call_from_thread(self.refresh)` can both raise (PIL decoder errors, app-gone teardown). Reviewer is right this needs a fix, not exemption. Reclassify: **wrap-up**:
  ```python
  @work(thread=True, exclusive=False)
  def _prerender_halfblock(self, mode: "Any", wid: int, spans: "list") -> None:
      from hermes_cli.tui.inline_prose import ImageSpan
      try:
          for span in spans:
              if isinstance(span, ImageSpan):
                  self._image_cache.get_strips(span, mode, wid)
          self.app.call_from_thread(self.refresh)
      except Exception:
          _log.exception("_prerender_halfblock: PIL resize or refresh failed")
  ```
  Verify `widgets/prose.py` has `_log = logging.getLogger(__name__)` — if not, add it (project rule).
- **WRK-10h** `emoji_registry.py:296` `EmojiWidget.on_mount` — body opens with `frames: list = []; delays: list[float] = []` (cannot raise — list literals) then `try:` at line 300 that already calls `_log.exception` for the GIF decode path. Fix: **exemption**. Comment: `# il-w1: empty-list assignments are non-raising; GIF decode failure logged at line 310`.

**Already compliant** (body's first statement is a `Try` or compliant preamble + Try):

- `overlays/_legacy.py:135` `_load_sessions` — first stmt is `try:` enclosing DB read with `_log.warning`.
- `widgets/__init__.py:770` `_run_animation` — first stmt is `try:` (TTE frame loop with logging).
- `widgets/inline_media.py:130` `_prepare_tgp_async` — first stmt is `try:` with `_log.debug` swallow.

**Needs verification before this spec implements** (not yet wrapped, **add WRK-10i..WRK-10p**):

- **WRK-10i** `widgets/media.py:159` `_prepare` — verify body shape; if no top-level try, wrap-up with `_log.exception("media._prepare crashed")`.
- **WRK-10j** `widgets/inline_media.py:263` `_load_strips` — body has plain calls, no try. Wrap-up with `_log.exception("inline_media._load_strips: image load failed")`.
- **WRK-10k..WRK-10p** `services/sessions.py:236, 304, 322, 340, 372, 422, 449, 471` — eight `@work(thread=True)` decorations. Each must be audited at implementation time:
  - **k** `create_new_session` — already has try/except for `validate_socket_path`; needs outer try-with-`logger.exception` for the worktree/spawn flow.
  - **l** `kill_session_prompt` — already has `_log.warning` on inner try; verify outer wrap or exemption.
  - **m** `do_kill_session` — no try; wrap-up with `_log.exception`.
  - **n** `open_merge_overlay` — has inner try; verify shape.
  - **o** `run_merge` — has inner try; verify shape.
  - **p** `reopen_orphan_session` / `delete_orphan_session` / `resume_session` — mixed; one (`delete_orphan_session`) already logs `_log.warning`; remaining two need wrap-up.

  Disposition is **wrap-up** for any session worker without an outer try, **exemption** for any whose inner try-with-logging already covers the only raising statement (verify per-site at implementation). Each gets its own `WRK-10k..WRK-10p` sub-clause in the implementation PR description; they share the same fix template:
  ```python
  @work(thread=True)
  def NAME(self, ...) -> None:
      try:
          ... existing body ...
      except Exception:
          _log.exception("sessions.NAME: failed")
  ```
  Verify `services/sessions.py` already has `_log = logging.getLogger(__name__)` (it does — sessions.py was hardened in the 2026-04-24 logging sweep).

### IL-W1 implementation order

The lint gate must land **after** every wrap-up / exemption above. If IL-W1 lands first it will fail across the 8+ violators and block merges. Order:

1. WRK-1..WRK-9 (existing high-priority wraps) land first.
2. WRK-10a..WRK-10p (the bulk wrap / exemption sweep) land next.
3. IL-W1 lint test lands last.

### Tests (3)

- `test_il_w1_passes_on_compliant_module` — synthetic compliant code passes.
- `test_il_w1_rejects_unwrapped_worker` — synthetic violator fails with `file:line` in message; failure message contains the function name.
- `test_il_w1_honors_exemption_comment` — `# il-w1: <reason>` comment on the line immediately above `@work` is respected; comment without a non-empty reason (`# il-w1:` or `# il-w1: `) is **rejected** with a "reason required" message.

---

## Implementation order

1. **WRK-1** first — biggest user-visible blast radius (silent stream death).
2. **WRK-2 + WRK-3** — App-level workers; small surface; high signal. (WRK-3 depends on adding `_clear_git_poll_inflight` helper.)
3. **WRK-4 + WRK-5 + WRK-7** — local rendering paths. (WRK-5 must add `_log` import in step 0 before any `_log.exception` call lands.)
4. **WRK-6** — clock subscriber isolation; parallel `_subscriber_failures` map; touches `unsubscribe()`.
5. **WRK-9** — delegate adapters wrap (also hardens IL-W1 against false negatives once it lands).
6. **WRK-8** — perf-class fix, lower urgency.
7. **WRK-10a..WRK-10p** — bulk wrap / exemption sweep across the remaining `@work` sites enumerated in the IL-W1 per-site disposition table. Each sub-clause is independently revertable; group commits by file (`app.py`, `widgets/prose.py`, `widgets/media.py`, `widgets/inline_media.py`, `tool_panel/_footer.py`, `path_search.py`, `preview_panel.py`, `emoji_registry.py`, `services/sessions.py`).
8. **IL-W1** last — once all violators land, the gate has no false positives to suppress.

---

## Test file layout

```python
# tests/tui/test_worker_exception_discipline.py

class TestConsumeOutput: ...        # 4
class TestBashWorker: ...           # 3
class TestGitPollWorker: ...        # 3
class TestMathRenderWorker: ...     # 2
class TestCharacterPacer: ...       # 4
class TestAnimationClock: ...       # 4 (incl. unsubscribe-clears-failure-count L3)
class TestDrawbrailleEngine: ...    # 2
class TestClassifyTimeout: ...      # 2
class TestDelegateAdapters: ...     # 2  (WRK-9)
# Total: 26

# tests/tui/test_invariants.py (extension)
class TestWorkerExceptionDiscipline: ...  # 3
# Total: 3

# Grand total: 29
```

All worker tests use injected fakes (`FakeBashService`, `FakeGitPoller`, `_FakePacer`) — no full-app mounts.
