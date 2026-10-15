# Worker Exception Discipline v2 + Gate Hardening (SPEC-EXC-V2)

**Status:** IMPLEMENTED
**Date:** 2026-05-13
**Branch base:** `feat/textual-migration`
**Addresses:** EX-H1 (ILEX-3 hardening), SVC-H2, SVC-H1 (try/finally for `_running`), WORKER-OUTER-NO-WRAP, STR-MICROCOPY-INTERNAL-BYPASS, STR-MATH-WORKER-NOLOG, SK-M1, APP-M2, SVC-M4, COMP-AUDIT-M6
**Priority:** P1
**Test files:** `tests/tui/test_invariants.py` (ILEX-3 strengthen), `tests/tui/test_worker_exception_discipline.py` (extend), new `tests/tui/test_sessions_resume_logs_crash.py`, new `tests/tui/test_bash_service_running_flag_recovery.py`, new `tests/tui/test_io_service_queue_overflow.py`
**Estimated tests:** 16

---

## Summary

Three layered problems with one root cause.

1. **ILEX-3 is a stop-sign painted on a wall.** It accepts any first-statement `ast.Try` as compliant without inspecting except handlers. A worker shaped `try: ... except Exception: pass # il-ex-1-exempt` passes the gate while silently eating crashes. `services/sessions.py:472` `resume_session` has a bare outer `except Exception: pass` that swallows user-initiated session restore failures with no log or toast.
2. **Specific workers still leak.** `BashService._exec_sync` cleanup races — `_running` is reset only via `call_from_thread(_finalize)`, which is dropped if the app tears down mid-exec. `_render_in_worker` outer body (imports + `call_from_thread`) is outside the existing try. The math `_render_worker` closure in `response_flow.py:1947` already logs internally but the late `call_from_thread` paths after the inner try block are unguarded. `IOService.write_output` logs the first drop per burst but emits no per-turn summary, so a turn with many dropped chunks leaves no aggregated signal in the log.
3. **`emit_tool_microcopy` chokepoint has an exempt bypass at the hot path** (`tool_blocks/_streaming.py:710`) — future suppression rules added to the chokepoint silently skip the tick path that produces ~99% of microcopy traffic.

This spec hardens the gate, fixes the specific violators, and extracts a shared suppression predicate so MCL-1 holds.

---

## EXC-1 — Strengthen ILEX-3 gate

### Problem

`tests/tui/test_invariants.py` (around `TestILEX3Gate`) contains:
```python
def test_worker_first_statement_is_try(self):
    for fn in workers:   # workers = collect_worker_functions()
        ast_tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
        first = ast_tree.body[0].body[0]
        self.assertIsInstance(first, ast.Try)
```

`workers` is the list returned by `collect_worker_functions()` (defined in the same file), which walks `hermes_cli/tui/` for `@work(thread=True)` decorated callables.

The test accepts any `Try` node. It does not inspect except handlers. A handler containing `except Exception: pass` passes, defeating the policy.

### Fix

Replace `test_worker_first_statement_is_try` with two new methods. Keep `collect_worker_functions()` unchanged.

Both new tests call `collect_worker_functions()` to get the real `workers` list. Synthetic-function tests inject a fake callable into a local list — they do **not** mutate the real `workers` list.

```python
def test_worker_try_has_logging_or_reraise(self):
    """Every @work(thread=True) outer handler must log or re-raise.

    Exemption: function source contains `# il-w1: <rationale>` where
    rationale is at least 8 characters.
    """
    workers = collect_worker_functions()
    for fn in workers:
        src = textwrap.dedent(inspect.getsource(fn))
        tree = ast.parse(src)
        try_node = tree.body[0].body[0]
        self.assertIsInstance(try_node, ast.Try, f"{fn.__name__}: no top-level try")
        ok = any(
            any(token in ast.unparse(h) for token in ("_log.exception", "logger.exception", "raise"))
            for h in try_node.handlers
        )
        if not ok:
            if _has_inline_rationale(src):
                continue
            self.fail(
                f"{fn.__name__}: outer except handler does not call _log.exception / "
                "logger.exception or re-raise; add one or add `# il-w1: <rationale>` "
                "(≥8 chars) near the decorator"
            )

def test_il_w1_rationale_is_non_empty(self):
    """Bare `# il-w1:` or `# il-w1` with fewer than 8 chars fails."""
    bare = re.compile(r"#\s*il-w1:?\s*$", re.MULTILINE)
    workers = collect_worker_functions()
    for fn in workers:
        src = textwrap.dedent(inspect.getsource(fn))
        if bare.search(src):
            self.fail(
                f"{fn.__name__}: bare `# il-w1:` marker with no rationale; "
                "write ≥8 chars explaining why swallowing is correct"
            )
```

Add the following module-level helper (not a method, to avoid having an unused `fn` parameter and to make it callable from both test methods):

```python
def _has_inline_rationale(src: str) -> bool:
    """Return True if src contains `# il-w1: <text>` with ≥8-char text."""
    marker_re = re.compile(r"#\s*il-w1:\s*(.+)$", re.MULTILINE)
    for m in marker_re.finditer(src):
        if len(m.group(1).strip()) >= 8:
            return True
    return False
```

Audit all existing `# il-w1` markers in `hermes_cli/tui/`:

- `tool_panel/_footer.py`: `_render_in_worker` has `# il-w1: imports + pure clamp call before try; renderer.build_widget failure logged at line 327` — 8+ chars, passes.
- `services/sessions.py:476`: `resume_session` has `# il-w1: cli bind precedes try; exception coverage complete` — passes the rationale check but the outer `except Exception: pass` still violates the logging rule and is addressed in EXC-2.
- Any `# il-w1` without ≥8-char rationale must be updated before EXC-1 tests will pass.

### Tests (3)

Synthetic-function tests construct a minimal fake callable and pass it in a local list — they do not call `collect_worker_functions()`.

- `TestILEX3Gate::test_worker_try_has_logging_or_reraise` — iterates the real `workers` list; confirms no production worker is currently non-compliant (all either log or have valid `il-w1`)
- `TestILEX3Gate::test_worker_with_logging_passes` — injects a synthetic function with `except Exception: _log.exception(...)` into a one-element list; asserts it passes `_has_inline_rationale` check and would not be flagged
- `TestILEX3Gate::test_il_w1_rationale_is_non_empty` — iterates the real `workers` list; confirms no production worker has a bare `# il-w1:` marker

---

## EXC-2 — `resume_session` logs its crash

### Problem

`services/sessions.py:472-493`:
```python
@work(thread=True)
def resume_session(self, session_id: str) -> None:
    # il-w1: cli bind precedes try; exception coverage complete
    cli = self.app.cli
    try:
        ...
    except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
        pass
```

The `il-w1` rationale claims "exception coverage complete" but the outer `except Exception: pass` swallows every crash with no log and no user feedback. A user-initiated `/resume` that fails silently is the worst outcome. The `il-ex-1-exempt` comment is factually wrong.

### Fix

Remove the `il-ex-1-exempt` comment. Replace the bare `pass` with logging and a best-effort toast:

```python
    except Exception:
        _log.exception("resume_session worker crashed")
        try:
            self.app.call_from_thread(
                self.app.action_show_toast, "Resume failed — see logs", "error"
            )
        except Exception:
            _log.debug("resume_session: toast dispatch failed", exc_info=True)
```

Also update the `il-w1` rationale to:
`# il-w1: cli bind precedes try; outer crash logged + toasted — see below`

### Behavior table

| Condition | Expected |
|-----------|----------|
| `_handle_resume_command` raises | `_log.exception` called; toast dispatched; no re-raise |
| `call_from_thread(action_show_toast)` raises during teardown | `_log.debug` called; swallowed |
| Happy path | No change |

### Tests (1)

- `test_sessions_resume_logs_crash::test_exception_logs_and_toasts` — patches `_handle_resume_command` to raise, asserts `_log.exception` called once and `call_from_thread` called with toast args

---

## EXC-3 — `BashService._running` reset on worker thread via try/finally

### Problem

`services/bash_service.py:61-123`: `_exec_sync` sets no guard itself. `run()` (line 41) sets `self._running = True` before calling `_exec_sync`. `_running` is only reset inside `_finalize` (line 119), which runs on the event loop via `call_from_thread`. If `call_from_thread` raises (app teardown — `RuntimeError: no running event loop`) or if the `Popen` call raises before reaching the `call_from_thread` invocation, `_running` stays `True` forever. The next `run()` invocation returns early via the `is_running` guard (line 35-36) and silently drops the command.

### Fix

Add a `try/finally` to `_exec_sync`. The structure is **two nested try blocks**: the inner try guards the `Popen` + readline loop (and already exists), the outer try/finally owns `_running` and `_finalize` dispatch.

```python
def _exec_sync(self, cmd: str, block: "BashOutputBlock") -> None:
    exit_code = -1
    elapsed = 0.0
    _extracted_cwd: str | None = None
    try:
        # INNER try — guards Popen + readline (existing logic unchanged).
        try:
            self._proc = subprocess.Popen(...)
            # ... readline loop, CWD extraction, elapsed timing ...
        except FileNotFoundError:
            self.app.call_from_thread(block.push_line, "[error] sh not found")
        except Exception as exc:
            _log.debug("BashService._exec_sync: unexpected error: %s", exc, exc_info=True)
            self.app.call_from_thread(block.push_line, f"[error] {exc}")
        finally:
            # Guard process cleanup inside the inner finally.
            if self._proc is not None and self._proc.poll() is None:
                try:
                    self._proc.terminate()
                    self._proc.wait(timeout=2)
                except Exception:
                    _log.warning("bash_service: process did not terminate cleanly", exc_info=True)
    finally:
        # OUTER finally — unconditionally clears _running on the worker thread.
        # This fires even if the inner Popen raises before call_from_thread.
        self._running = False
        try:
            self.app.call_from_thread(self._finalize, block, exit_code, elapsed, _extracted_cwd)
        except Exception:
            _log.exception("bash_service: _finalize dispatch failed; UI state may be stale")
```

In `_finalize`: remove the line `self._running = False`. The field is now exclusively owned by the worker thread via the outer `finally`. Removing it from `_finalize` eliminates a race where the event loop could set `_running=False` after a new `run()` had already set it to `True`.

### Behavior table

| Condition | Expected |
|-----------|----------|
| `Popen` raises `FileNotFoundError` | Inner except handles it; outer finally clears `_running`; `_finalize` dispatched with `exit_code=-1` |
| `call_from_thread(_finalize)` raises `RuntimeError` (app teardown) | `_running` already `False` from outer finally; `_log.exception` called; no uncaught exception |
| Happy path | Inner try completes; outer finally clears `_running` (same value `_finalize` would have set); `_finalize` dispatched normally; `_finalize` no longer touches `_running` |

### Tests (2)

- `test_bash_service_running_flag_recovery::test_exec_failure_resets_running` — patches `Popen` to raise, asserts `_running is False` after `_exec_sync` returns
- `test_bash_service_running_flag_recovery::test_call_from_thread_failure_resets_running` — patches `call_from_thread` to raise `RuntimeError`, asserts `_running is False` and `_log.exception` called

---

## EXC-4 — `_render_in_worker` and math `_render_worker` outer body wrapped

### Problem

**`tool_panel/_footer.py:351-362`** (`_render_in_worker`):

The function has an `il-w1` exemption for the pre-try imports and clamp call, which is correct because those calls are pure and cannot raise in production. However, the line `self.app.call_from_thread(self._swap_in_real_widget, widget)` (the final call after the try block) is outside any handler. If `call_from_thread` raises (app teardown), the exception propagates uncaught to the Textual worker runner, which logs it to its own sink — not to `_log`. Additionally `self._slow_worker_active = False` inside the try block (line 361) will not execute if the except branch in the existing handler is taken and `_swap_in_real_widget` raises.

**`response_flow.py:1947-1967`** (math `_render_worker` closure):

`_app2 = getattr(self._panel, "app", None)` succeeds but the second `call_from_thread` path (line 1963: `_app2.call_from_thread(self._mount_math_image, ...)`) is after the inner try block and is unguarded. If it raises, the exception is swallowed by `run_worker`'s internal handler with no `_log` call.

### Fix

**`_render_in_worker`**: Wrap the post-try `call_from_thread` call and ensure `_slow_worker_active` is reset in `finally`:

```python
# il-w1: imports + pure clamp call before try; renderer.build_widget failure logged at line 327
@work(thread=True, exclusive=True, group="slow-render")
def _render_in_worker(self, tier: "object") -> None:
    from hermes_cli.tui.tool_panel.layout_resolver import _clamp_for_tier
    renderer = self._renderer
    clamp = _clamp_for_tier(tier)  # type: ignore[arg-type]
    widget = None
    try:
        widget = renderer.build_widget(density=tier, clamp_rows=clamp)
    except Exception:
        _log.exception("worker render raised; falling back")
        from hermes_cli.tui.body_renderers.fallback import FallbackRenderer
        widget = FallbackRenderer(renderer.payload, renderer.cls_result).build_widget(
            density=tier, clamp_rows=clamp
        )
    finally:
        self._slow_worker_active = False
    # widget is always set here (fallback is always available)
    try:
        self.app.call_from_thread(self._swap_in_real_widget, widget)
    except Exception:
        _log.exception("_render_in_worker: call_from_thread failed")
```

Note: `_slow_worker_active = False` moves from inside the try block to the `finally`. Safety argument: `_swap_in_real_widget` (on the event loop) begins with `if not self._slow_worker_active: return` — this guard fires when `_slow_kill` has already timed out and reset the flag. Moving the reset to `finally` preserves this guard: the flag is `False` before `call_from_thread` is dispatched, so if `_slow_kill` won the race, `_swap_in_real_widget` correctly short-circuits. This is the same ordering as before — the only change is that the reset now happens even when the `except` branch is taken.

**`_render_worker` (math)**:

```python
def _render_worker() -> None:
    _app2 = getattr(self._panel, "app", None)
    if _app2 is None:
        return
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
    try:
        if path is None:
            unicode_repr = _get_math_renderer().render_unicode(latex_copy)
            _app2.call_from_thread(self._mount_math_unicode, unicode_repr)
        else:
            _app2.call_from_thread(self._mount_math_image, path, max_rows, latex_copy)
    except Exception:
        _log.exception("math _render_worker: call_from_thread failed")
```

### Tests (2)

- `test_render_in_worker_outer_wrap::test_call_from_thread_raises_is_logged` — patches `call_from_thread` to raise `RuntimeError`, asserts `_log.exception` called and `_slow_worker_active` is `False`
- `test_math_worker_outer_wrap::test_call_from_thread_runtime_error_logged` — invokes `_render_worker` directly with `call_from_thread` patched to raise, asserts `_log.exception` called

---

## EXC-5 — Theme watcher daemon recovers on non-OSError

### Problem

`theme_manager.py:720-749` (`_watch_loop`): The current loop structure catches `OSError` from `_is_changed` at one inner site but the outer loop body has an `except Exception` that only fires for errors in `load_skin_full`, not for errors in `_is_changed` that are not `OSError` (e.g. `UnicodeDecodeError` from a corrupted file, `MemoryError` from a huge file). If such an exception escapes the loop body without being caught, the `while` loop exits, the thread dies, and hot-reload silently stops working.

Specifically: `_is_changed` calls `path.read_bytes()` and `hashlib.sha256(...)`. A `UnicodeDecodeError` cannot occur there (bytes are bytes), but `MemoryError`, `OSError` subclasses not caught by the inner handler, or a third-party hook could terminate the loop. The structural gap is: a bare exception propagating out of the `while` body terminates the thread with no diagnostic.

Additionally `start_hot_reload` (line 645) does not check `thread.is_alive()` before returning — so if the thread has silently died, a second call to `start_hot_reload` restarts it. This restart path exists but is not exercised by any test.

### Fix

Add an outer guard that logs and continues rather than terminating the thread:

```python
def _watch_loop(self) -> None:
    while not self._watcher_stop.wait(self._watcher_interval_s):
        path = self._source_path
        if path is None:
            continue
        try:
            if not self._is_changed(path):
                continue
        except OSError:  # il-ex-1-exempt: swallow
            continue
        except Exception:
            _log.exception("theme watcher: _is_changed raised unexpectedly; continuing")
            continue
        try:
            css_vars, component_vars = load_skin_full(path)
        except Exception:
            _log.warning("[THEME] hot-reload failed in watcher", exc_info=True)
            continue
        try:
            self._app.call_from_thread(
                self._apply_hot_reload_payload,
                path,
                css_vars,
                component_vars,
            )
        except RuntimeError:  # il-ex-1-exempt: swallow
            return
```

`start_hot_reload` already restarts a dead thread (the `if thread is not None and thread.is_alive(): return` guard means a dead thread falls through to start a new one). No change to `start_hot_reload` needed; a test verifies the existing restart path.

### Tests (2)

- `test_theme_watcher_recovers_on_unexpected_error` — patches `_is_changed` to raise `MemoryError` on first call, then return `False`; asserts the loop does not exit and `_log.exception` called
- `test_start_hot_reload_restarts_dead_thread` — creates a `SkinThemeManager` with a dead (not-alive) `_watcher_thread`; calls `start_hot_reload`; asserts a new live thread is started

---

## EXC-6 — Startup worker wraps body via `@work(thread=True, group="startup")`

### Problem

`app.py:890-899`: startup uses a raw `threading.Thread`. The body already has a `try/except Exception: logger.exception(...)` wrapper, so crashes are not silent. The style issue is inconsistency — raw threads are not supervised by Textual's worker registry, so they cannot be cancelled on app exit and do not appear in `app.workers`.

### Fix

Replace the raw `threading.Thread` with a `@work(thread=True, group="startup")` method. The exception handling is identical to the current try/except.

```python
@work(thread=True, group="startup")
def _run_startup(self) -> None:
    if self._startup_fn is None:
        return
    try:
        self._startup_fn()
    except Exception:
        logger.exception("_startup_fn crashed")
```

Remove the inline `_startup_thread_target` closure and `threading.Thread(...)` call from `on_mount`. Replace with `self._run_startup()`.

This change is style-only with respect to exception discipline — the semantics of when `_startup_fn` crashes do not change. The win is that the worker is visible to `app.workers` and cancelled cleanly on app exit.

### Tests (1)

- `test_startup_uses_textual_worker_registry` — asserts that `HermesApp._run_startup` is decorated with `@work(thread=True)` by inspecting `_run_startup.__wrapped__` or equivalent Textual worker marker; inspects the source of `HermesApp.on_mount` via `ast.parse(inspect.getsource(...))` and asserts no `threading.Thread(` call exists with a target referencing the startup closure (i.e., no `_startup_thread_target` variable appears)

---

## EXC-7 — `IOService.write_output` chunk drops are logged once per drop burst

### Problem

`services/io.py` — the `asyncio.QueueFull` drop in `write_output` (the chunk-dispatch path) already logs once per burst via `logger.warning` (when `not app.status_output_dropped`) and sets `status_output_dropped = True`. This existing path is correct.

The gap is that no per-turn summary is emitted at turn end. A turn with 200 silently dropped chunks looks the same as a clean turn in the logs — only the first-drop warning appears, and it may be pages back in the log by the time the user investigates.

### Fix

**Step 1**: Add a per-turn drop counter on `HermesApp` as a plain instance attribute (not a reactive — no UI binding needed):

```python
# In HermesApp.__init__ (after existing attribute setup):
self._io_dropped_chunks_this_turn: int = 0
```

**Step 2**: In `IOService.write_output`, increment the counter inside the existing `except asyncio.QueueFull` block. The existing logging and `status_output_dropped` logic is unchanged; only add one line:

```python
except asyncio.QueueFull:
    from hermes_cli.tui.perf import _queue_probe
    _queue_probe.record_drop()
    if not app.status_output_dropped:
        logger.warning(
            "IOService.write_output: output queue full (maxsize=%d); "
            "chunks will be dropped until consumer catches up",
            app._output_queue.maxsize,
        )
        app.status_output_dropped = True
    app._io_dropped_chunks_this_turn += 1  # <-- add this line only
```

**Step 3**: Expand `_lc_clear_output_dropped` in `app.py` (the `on_turn_end_any` hook registered at line 1655 — `app.py:~1700`) to emit the summary and reset:

```python
def _lc_clear_output_dropped(self, **_: object) -> None:
    if self._io_dropped_chunks_this_turn > 0:
        logger.warning(
            "turn ended with %d chunk(s) dropped by output queue overflow",
            self._io_dropped_chunks_this_turn,
        )
        self._io_dropped_chunks_this_turn = 0
    self.status_output_dropped = False
```

Do not mount a UI footnote — footnote mounting requires an active panel reference that `_lc_clear_output_dropped` does not hold.

### Behavior table

| Condition | Expected |
|-----------|----------|
| First `QueueFull` in a turn | `status_output_dropped=True`; `logger.warning` called; counter incremented to 1 |
| Second `QueueFull` same turn | counter incremented to 2; no duplicate per-drop warning |
| Turn end with N>0 drops | `logger.warning` with count N; counter reset to 0; `status_output_dropped=False` |
| Turn end with 0 drops | no extra log; `status_output_dropped=False` |

### Tests (2)

- `test_io_service_queue_overflow::test_first_drop_logs_warning` — patches `app._output_queue.put_nowait` to raise `asyncio.QueueFull`; asserts `logger.warning` called exactly once for the per-drop log and `app._io_dropped_chunks_this_turn == 1`
- `test_io_service_queue_overflow::test_turn_end_logs_drop_count_and_resets` — constructs a stub app with `_io_dropped_chunks_this_turn = 3`; calls `_lc_clear_output_dropped()`; asserts `logger.warning` called with "3 chunk(s)" and `_io_dropped_chunks_this_turn == 0`

---

## EXC-8 — Extract `should_emit_microcopy` predicate

### Problem

`tool_blocks/_streaming.py:710` calls `self._body.set_microcopy(text)` directly, bypassing `emit_tool_microcopy`. ILMSG-2 exempts the file from the single-chokepoint rule. Future suppression rules added to `emit_tool_microcopy` (in `services/tool_microcopy.py`) will silently not apply to this hot path, which produces ~99% of microcopy traffic.

The fix is to extract the suppression logic into a shared predicate function so both call sites consult the same rules.

### Fix

**Guardrail banner state lookup**: Guardrail banners are tracked on `HermesApp._guardrail_banners` (a `dict[tuple[str, str], TurnWarningBanner]` keyed by `(code, tool_call_id)`). There is no `_guardrail_banner_active` attribute on `StreamingToolBlock`. The predicate must check whether any guardrail banner is active for the given `tool_call_id` by querying the app.

In `services/tool_microcopy.py`, add above `emit_tool_microcopy`:

```python
def _guardrail_active_for(app: "App", tool_call_id: str) -> bool:
    """Return True if any guardrail banner is currently mounted for this tool call."""
    banners: dict = getattr(app, "_guardrail_banners", {})
    return any(tid == tool_call_id for (_code, tid) in banners)


def should_emit_microcopy(text: str, *, guardrail_banner_active: bool) -> bool:
    """Shared predicate. Consulted by emit_tool_microcopy AND _streaming.py hot path.

    Parameters
    ----------
    text:
        The candidate microcopy string.
    guardrail_banner_active:
        True when a guardrail warning banner is currently shown for the owning
        tool call. When active, suppress all microcopy to avoid overlapping signals.
    """
    if guardrail_banner_active:
        return False
    return True
```

Note: The predicate does NOT check scroll state — the `↓ scrolled` badge is produced by `W-11` (`output_panel.py`) and is not a microcopy producer. See MCL-1.A step 0 conclusion in `tool_microcopy.py`.

Update `emit_tool_microcopy` to call the predicate using the app-level lookup:

```python
def emit_tool_microcopy(
    app: "App", *, tool_call_id: str, text: str, channel: str = "footer"
) -> None:
    block = _find_tool_block(app, tool_call_id)
    if block is None:
        _log.debug("tool microcopy dropped: block %s not found", tool_call_id)
        return
    if block._completed or block._broken or block._abandoned:
        _log.debug(
            "tool microcopy dropped: block %s closed (completed=%s broken=%s abandoned=%s)",
            tool_call_id, block._completed, block._broken, block._abandoned,
        )
        return
    if not should_emit_microcopy(text, guardrail_banner_active=_guardrail_active_for(app, tool_call_id)):
        return
    if channel == "footer":
        block.set_microcopy(text)
    else:
        _log.debug("tool microcopy dropped: unknown channel %r for block %s", channel, tool_call_id)
```

In `tool_blocks/_streaming.py`, import `should_emit_microcopy` and `_guardrail_active_for` (lazy import to avoid circularity) and guard the hot path:

```python
# line ~710, inside _update_microcopy:
if text:
    from hermes_cli.tui.services.tool_microcopy import should_emit_microcopy, _guardrail_active_for
    guardrail_active = _guardrail_active_for(self.app, self._tool_call_id)
    if should_emit_microcopy(text, guardrail_banner_active=guardrail_active):
        self._body.set_microcopy(text)
        self._microcopy_shown = True
```

`self._tool_call_id` already exists on `StreamingToolBlock` (it is the key used by `_find_tool_block`). `self.app` is the Textual app reference, accessible via the widget's app property.

Update the producer-audit comment at the top of `services/tool_microcopy.py`: add `_streaming.py:_update_microcopy` as a known producer that consults `should_emit_microcopy` directly.

### Behavior table

| Condition | `_guardrail_active_for` returns | `should_emit_microcopy` returns | Result |
|-----------|----------------------------------|----------------------------------|--------|
| No guardrail banner for this tool call | `False` | `True` | microcopy shown |
| Guardrail banner exists for this `tool_call_id` | `True` | `False` | microcopy suppressed at both call sites |

### Tests (2)

- `test_microcopy_routing::test_streaming_tick_respects_guardrail_suppression` — builds a stub app with `_guardrail_banners = {("code", "tcid"): sentinel}`; calls `_update_microcopy` on a block with `_tool_call_id="tcid"`; asserts `set_microcopy` not called
- `test_microcopy_routing::test_emit_and_internal_use_same_predicate` — calls `should_emit_microcopy` directly with `guardrail_banner_active=True` and `False`; asserts returns `False` and `True` respectively

---

## EXC-9 — `VirtualCompletionList.watch_highlighted` guarded against missing reactive

### Problem

`completion_list.py:364-380` (`watch_highlighted`): writes `self.app.highlighted_candidate = ...` without guarding against a missing reactive. In the test harness, `app` is a `SimpleNamespace` or stub without `highlighted_candidate`; the assignment raises `AttributeError`. The method also calls `self.scroll_to_region(...)` and `self.refresh()` before the app write — if those succeed and the app write raises, the scroll state has already changed but the candidate update was not delivered.

### Fix

```python
def watch_highlighted(self, idx: int) -> None:
    if not self.is_mounted:
        return
    if idx < 0:
        try:
            self.app.highlighted_candidate = None
        except Exception:
            _log.debug("watch_highlighted: app reactive unavailable (idx<0)", exc_info=True)
        return
    self.scroll_to_region(
        Region(0, idx, max(self.size.width, 1), 1),
        animate=False,
    )
    self.refresh()
    candidate = self.items[idx] if 0 <= idx < len(self.items) else None
    try:
        self.app.highlighted_candidate = candidate
    except Exception:
        _log.debug("watch_highlighted: app reactive unavailable", exc_info=True)
```

This replaces the entire body of `watch_highlighted` — the `idx < 0` path, the `scroll_to_region` call, and the `highlighted_candidate` assignment. The existing logic is preserved; only the `app.highlighted_candidate` write is wrapped in try/except, and the `is_mounted` guard is added at the top.

The `is_mounted` guard is first because Textual calls reactive watchers before `on_mount` completes in some edge cases (widget constructed and reactive set before DOM attach). The try/except wraps only the `app.highlighted_candidate` assignment, not `scroll_to_region` or `refresh`, to preserve scroll correctness even when the reactive is absent.

### Tests (1)

- `test_completion_list::test_watch_highlighted_no_app_reactive` — constructs `VirtualCompletionList` with a stub app that has no `highlighted_candidate` attribute; calls `watch_highlighted(0)` with one item in `self.items`; asserts `AttributeError` is not raised and `_log.debug` was called

---

## Implementation order

1. **EXC-1** — Gate hardening first. This defines the new compliance bar all other fixes must meet.
2. **EXC-2** — Fix `resume_session` so it passes the new gate. Also updates the `il-w1` rationale, so EXC-1 tests don't flag it as a bare marker.
3. **EXC-3** — `BashService` is independent; no ordering constraint.
4. **EXC-4** — `_render_in_worker` and `_render_worker` are independent; no constraint relative to EXC-3.
5. **EXC-5** — Theme watcher is independent.
6. **EXC-6** — Startup worker style change; independent.
7. **EXC-7** — `IOService` drop counter; turn-end hook is `_lc_clear_output_dropped` (`app.py:~1700`, registered via `on_turn_end_any` at line 1655).
8. **EXC-8** — Microcopy predicate; the import is lazy so no circular-import risk; independent.
9. **EXC-9** — Completion list guard; independent.

---

## Test file layout

```python
# tests/tui/test_invariants.py  (extend existing TestILEX3Gate)
class TestILEX3Gate:
    def test_worker_try_has_logging_or_reraise(self): ...
    # real workers list — confirms all production workers comply
    def test_worker_with_logging_passes(self): ...
    # synthetic fn injected into a local one-element list — confirms compliant fn is not flagged
    def test_il_w1_rationale_is_non_empty(self): ...
    # real workers list — confirms no bare `# il-w1:` marker exists in production
# +3 tests

# tests/tui/test_sessions_resume_logs_crash.py
class TestResumeSessionCrash:
    def test_exception_logs_and_toasts(self): ...           # 1 test
# +1 test

# tests/tui/test_bash_service_running_flag_recovery.py
class TestBashServiceFlagRecovery:
    def test_exec_failure_resets_running(self): ...         # 1 test
    def test_call_from_thread_failure_resets_running(self): ...  # 1 test
# +2 tests

# tests/tui/test_worker_exception_discipline.py  (extend)
class TestRenderInWorkerOuterWrap:
    def test_call_from_thread_raises_is_logged(self): ...   # 1 test
class TestMathWorkerOuterWrap:
    def test_call_from_thread_runtime_error_logged(self): ...  # 1 test
class TestThemeWatcherRecovery:
    def test_theme_watcher_recovers_on_unexpected_error(self): ...  # 1 test
    def test_start_hot_reload_restarts_dead_thread(self): ...       # 1 test
class TestStartupWorkerRegistry:
    def test_startup_uses_textual_worker_registry(self): ...  # 1 test
class TestMicrocopySuppression:
    def test_streaming_tick_respects_guardrail_suppression(self): ...  # 1 test
    def test_emit_and_internal_use_same_predicate(self): ...           # 1 test
# +7 tests

# tests/tui/test_io_service_queue_overflow.py
class TestIOServiceQueueOverflow:
    def test_first_drop_logs_warning(self): ...                  # 1 test
    def test_turn_end_logs_drop_count_and_resets(self): ...      # 1 test
# +2 tests

# tests/tui/test_completion_list.py  (extend)
class TestWatchHighlightedGuard:
    def test_watch_highlighted_no_app_reactive(self): ...   # 1 test
# +1 test

# Total: 16 tests
```

All tests use `types.SimpleNamespace` / targeted mocks / `unittest.mock.patch`. No full app runs unless a widget requires a mounted DOM.

---

## Success criteria

1. ILEX-3 gate (`test_worker_try_has_logging_or_reraise`) catches `except Exception: pass` shapes; existing `il-w1` exempts have ≥8-char rationale confirmed by `test_il_w1_rationale_is_non_empty`.
2. All 16 targeted tests pass with no skips.
3. Manual repro: kill bash mid-exec (SIGKILL to sh subprocess) → `_running` flag reads `False` within the next worker-thread poll cycle; next `run()` invocation executes normally.
4. Manual repro: introduce a `MemoryError` in `_is_changed` by monkeypatching → `_watch_loop` logs once and continues; does not exit.
5. Bursty stream that overflows the output queue → `logger.warning` emitted once at burst start and once at turn end with drop count; `status_output_dropped` resets to `False` on turn end.

## Rejected alternatives

- **Replace `@work` with explicit asyncio.gather supervised loops.** Bigger refactor; doesn't address the policy-vs-enforcement gap.
- **Single-flag `IL_STRICT=1` env that promotes warnings to crashes.** Defers the problem; doesn't fix it.
- **Mount a UI footnote for dropped chunks.** Requires active panel reference at the QueueFull site; panel is not available from `IOService`; deferred.
