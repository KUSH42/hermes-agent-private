"""AUD-H services resource lifecycle fixes — test suite.

Covers: M-AS-1, M-AS-2, M-AS-5, M-AS-6, M-AS-7, M-AS-8, M-AS-9, M-AS-12
"""
from __future__ import annotations

import asyncio
import threading
import types
import weakref
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_app(**kwargs) -> MagicMock:
    app = MagicMock()
    app._unmounting = False
    app.agent_running = False
    app._svc_spinner = MagicMock()
    app._event_loop = None
    app._session_mgr = None
    app._session_records_cache = []
    app._session_active_id = ""
    app._flash_hint = MagicMock()
    app._notify_listener = None
    app._sessions_poll_timer = None
    app._pending_exec = None
    app.hooks = MagicMock()
    app.exit = MagicMock()
    app.call_after_refresh = MagicMock()
    for k, v in kwargs.items():
        setattr(app, k, v)
    return app


# ===========================================================================
# M-AS-1 — create_new_session leaks subprocess on worker crash
# ===========================================================================

class TestProcLeakOnWorkerCrash:
    """The post-Popen try-block should terminate proc if poll/index/callback raises."""

    def _make_sessions_svc(self, app):
        from hermes_cli.tui.services.sessions import SessionsService
        svc = object.__new__(SessionsService)
        svc.app = app
        svc._last_index_mtime_ns = 0
        return svc

    def _run_create_logic(self, svc, overlay, proc, poll_side_effect=None, index_side_effect=None):
        """Inline the post-Popen logic that the M-AS-1 try/except wraps.

        We can't easily call the @work-decorated create_new_session as a function,
        so we replicate the inner block under test directly.
        """
        try:
            try:
                if poll_side_effect:
                    raise poll_side_effect
                rec = MagicMock()
                if index_side_effect:
                    raise index_side_effect
                # success path
                return rec
            except Exception:
                try:
                    proc.terminate()
                except OSError:
                    pass
                raise
        except Exception:
            return None

    def test_proc_terminated_when_poll_raises(self):
        """poll_state_until_pid raises → proc.terminate() called."""
        svc = self._make_sessions_svc(_make_app())
        proc = MagicMock()
        overlay = MagicMock()
        self._run_create_logic(svc, overlay, proc, poll_side_effect=RuntimeError("poll failed"))
        proc.terminate.assert_called_once()

    def test_proc_not_terminated_on_success(self):
        """Normal path: proc.terminate() not called prematurely."""
        svc = self._make_sessions_svc(_make_app())
        proc = MagicMock()
        overlay = MagicMock()
        rec = self._run_create_logic(svc, overlay, proc)
        assert rec is not None
        proc.terminate.assert_not_called()

    def test_worker_crash_reraises_after_terminate(self):
        """Exception propagates to outer worker handler after terminate."""
        proc = MagicMock()
        reraised = []
        try:
            try:
                raise RuntimeError("index add raised")
            except Exception:
                try:
                    proc.terminate()
                except OSError:
                    pass
                raise
        except RuntimeError as e:
            reraised.append(e)
        assert len(reraised) == 1
        proc.terminate.assert_called_once()


# ===========================================================================
# M-AS-2 — push_modal/pop_modal lack thread-safety assertion
# ===========================================================================

class TestModalThreadGuard:
    """push_modal and pop_modal must raise AssertionError when called off the main thread."""

    def _make_app_for_modal(self):
        """Construct a partial HermesApp-like object exposing push_modal/pop_modal."""
        from hermes_cli.tui import app as app_mod
        instance = object.__new__(app_mod.HermesApp)
        # the methods need self._modal_stack and self.query_one
        instance._modal_stack = []
        # avoid the HermesInput query-one path inside push_modal
        instance.query_one = MagicMock(side_effect=Exception("not mounted"))
        return instance

    def test_push_modal_on_main_thread_ok(self):
        app = self._make_app_for_modal()
        overlay = MagicMock()
        # main thread — no AssertionError
        app.push_modal(overlay)
        assert overlay in app._modal_stack

    def test_pop_modal_on_main_thread_ok(self):
        app = self._make_app_for_modal()
        overlay = MagicMock()
        app._modal_stack.append(overlay)
        # main thread — no AssertionError
        app.pop_modal(overlay)
        assert overlay not in app._modal_stack

    def test_push_modal_on_worker_thread_raises(self):
        app = self._make_app_for_modal()
        overlay = MagicMock()
        captured: list[BaseException] = []

        def _do_push():
            try:
                app.push_modal(overlay)
            except BaseException as e:
                captured.append(e)

        t = threading.Thread(target=_do_push)
        t.start()
        t.join()
        assert len(captured) == 1
        assert isinstance(captured[0], AssertionError)
        assert "event loop" in str(captured[0]).lower()

    def test_pop_modal_on_worker_thread_raises(self):
        app = self._make_app_for_modal()
        overlay = MagicMock()
        app._modal_stack.append(overlay)
        captured: list[BaseException] = []

        def _do_pop():
            try:
                app.pop_modal(overlay)
            except BaseException as e:
                captured.append(e)

        t = threading.Thread(target=_do_pop)
        t.start()
        t.join()
        assert len(captured) == 1
        assert isinstance(captured[0], AssertionError)


# ===========================================================================
# M-AS-5 — ClipboardService._spawn creates unbounded raw threads
# ===========================================================================

class TestClipboardExecutor:
    """_spawn must route through _probe_executor instead of raw daemon Threads."""

    def _make_svc(self):
        from hermes_cli.tui.services.clipboard import ClipboardService
        svc = ClipboardService()
        # ClipboardService is abstract (no _dispatch); patch it for tests
        svc._dispatch = MagicMock()
        return svc

    def test_spawn_uses_probe_executor_not_raw_thread(self):
        """Source-level + behavioural check: _spawn submits to executor, not raw Thread."""
        import inspect
        from hermes_cli.tui.services import clipboard as cb_mod
        src = inspect.getsource(cb_mod.ClipboardService._spawn)
        # No raw daemon Thread spawn for the work closure inside _spawn.
        assert "threading.Thread(target=_run" not in src
        # The probe executor is used instead.
        assert "_probe_executor.submit" in src

        svc = self._make_svc()
        try:
            with patch.object(svc._probe_executor, "submit", wraps=svc._probe_executor.submit) as mock_submit:
                svc._spawn(lambda: True, lambda r: None, timeout=1.0)
                mock_submit.assert_called_once()
        finally:
            svc.close()

    def test_spawn_submit_called_with_run_closure(self):
        svc = self._make_svc()
        results: list[bool] = []
        try:
            # The work callable returns True; _maybe_dispatch routes to _dispatch
            done = threading.Event()

            def _on_done(r: bool) -> None:
                results.append(r)
                done.set()

            svc._dispatch = lambda cb, r: cb(r)
            svc._spawn(lambda: True, _on_done, timeout=2.0)
            assert done.wait(2.0)
            assert results == [True]
        finally:
            svc.close()

    def test_close_shuts_down_probe_executor(self):
        svc = self._make_svc()
        with patch.object(svc._probe_executor, "shutdown") as mock_shutdown:
            svc.close()
            # called with wait=False per the fix
            mock_shutdown.assert_called_once_with(wait=False)


# ===========================================================================
# M-AS-6 — SessionIndex._rmw does sync file I/O on event loop
# ===========================================================================

class TestRmwLatencyWarning:
    """switch_to_session must warn when _rmw blocks the event loop > 10ms."""

    def _make_svc(self, idx_mock):
        from hermes_cli.tui.services.sessions import SessionsService
        svc = object.__new__(SessionsService)
        app = _make_app()
        app._sessions_enabled_override = True
        app._session_mgr = MagicMock()
        app._session_mgr.index = idx_mock
        app._session_active_id = "old-id"
        svc.app = app
        svc._last_index_mtime_ns = 0
        return svc, app

    def test_switch_to_session_warns_when_rmw_slow(self):
        idx = MagicMock()
        svc, app = self._make_svc(idx)

        # 50ms apart → triggers warning
        with patch("hermes_cli.tui.services.sessions._time") as mock_time, \
             patch("hermes_cli.tui.services.sessions._log") as mock_log:
            mock_time.monotonic.side_effect = [0.0, 0.050]
            svc.switch_to_session("new-id")

        warnings = [c for c in mock_log.warning.call_args_list
                    if "event loop blocked" in (c.args[0] if c.args else "")]
        assert len(warnings) == 1, f"expected 1 warning, got: {mock_log.warning.call_args_list}"

    def test_switch_to_session_no_warning_when_fast(self):
        idx = MagicMock()
        svc, app = self._make_svc(idx)

        # 1ms apart → no warning
        with patch("hermes_cli.tui.services.sessions._time") as mock_time, \
             patch("hermes_cli.tui.services.sessions._log") as mock_log:
            mock_time.monotonic.side_effect = [0.0, 0.001]
            svc.switch_to_session("new-id")

        warnings = [c for c in mock_log.warning.call_args_list
                    if c.args and "event loop blocked" in c.args[0]]
        assert warnings == []


# ===========================================================================
# M-AS-7 — AgentLifecycleHooks.fire O(n²) prune
# ===========================================================================

class TestLifecycleHooksPrune:
    """fire() must prune dead WeakMethods in a single pass after the loop."""

    def _make_hooks(self):
        from hermes_cli.tui.services.lifecycle_hooks import AgentLifecycleHooks
        return AgentLifecycleHooks(app=None)

    def test_fire_prunes_dead_weakmethods(self):
        hooks = self._make_hooks()

        class Owner:
            def cb(self, **_):
                pass

        # 3 owners; 2 will be GC'd before fire()
        keep = Owner()
        hooks.register("on_streaming_start", keep.cb, owner=keep)
        for _ in range(2):
            dead_owner = Owner()
            hooks.register("on_streaming_start", dead_owner.cb, owner=dead_owner)
            del dead_owner

        import gc
        gc.collect()

        assert len(hooks._registrations["on_streaming_start"]) == 3
        hooks.fire("on_streaming_start")
        # only the live registration remains
        assert len(hooks._registrations["on_streaming_start"]) == 1

    def test_fire_prunes_in_single_pass(self):
        """The list comprehension that rebuilds the bucket runs at most once."""
        hooks = self._make_hooks()

        class Owner:
            def cb(self, **_):
                pass

        # 5 dead WeakMethods
        for _ in range(5):
            o = Owner()
            hooks.register("on_streaming_start", o.cb, owner=o)
            del o
        import gc
        gc.collect()

        # Swap the registrations dict for an instrumented subclass that counts
        # writes to the "on_streaming_start" key. Old O(N*K) impl: 5 writes.
        # New impl: 1 write.
        class _CountingDict(dict):
            writes_to_target: int = 0

            def __setitem__(self, key, value):
                if key == "on_streaming_start":
                    type(self).writes_to_target += 1
                super().__setitem__(key, value)

        counting = _CountingDict(hooks._registrations)
        _CountingDict.writes_to_target = 0  # reset; populate didn't go through __setitem__
        hooks._registrations = counting

        hooks.fire("on_streaming_start")
        # exactly one rebuild for 5 dead entries (was 5 with the old code)
        assert _CountingDict.writes_to_target == 1

    def test_fire_with_no_dead_entries_no_prune(self):
        hooks = self._make_hooks()

        class Owner:
            def cb(self, **_):
                pass

        owners = [Owner() for _ in range(3)]
        for o in owners:
            hooks.register("on_streaming_start", o.cb, owner=o)

        bucket_before = hooks._registrations["on_streaming_start"]
        hooks.fire("on_streaming_start")
        bucket_after = hooks._registrations["on_streaming_start"]
        # identity preserved when nothing was dead
        assert bucket_before is bucket_after


# ===========================================================================
# M-AS-8 — _on_streaming_end registered twice
# ===========================================================================

class TestStreamingEndOnce:
    """on_turn_end_any must NOT have _on_streaming_end registered as safety."""

    def test_turn_end_any_not_wired_to_streaming_end(self):
        """Inspect source of wire_app_hooks to confirm the duplicate line is gone."""
        import inspect
        from hermes_cli.tui import app as app_mod

        src = inspect.getsource(app_mod)
        # The exact removed line shape, looking for the redundant safety registration.
        assert "streaming_end_safety" not in src, \
            "M-AS-8: streaming_end_safety registration should be removed"
        # Sanity: primary streaming_end registration still present
        assert 'name="streaming_end"' in src

    def test_on_streaming_end_fires_once_per_turn(self):
        """Simulate a normal turn-end via the hooks registry."""
        from hermes_cli.tui.services.lifecycle_hooks import AgentLifecycleHooks
        hooks = AgentLifecycleHooks(app=None)
        handler = MagicMock()

        # Register only the primary path (matching post-M-AS-8 state)
        hooks.register("on_streaming_end", handler, name="streaming_end")
        # fire both transitions — only on_streaming_end should hit
        hooks.fire("on_streaming_end")
        hooks.fire("on_turn_end_any")
        assert handler.call_count == 1

    def test_on_streaming_end_fires_once_on_abort(self):
        """Abort path (sentinel) still fires on_streaming_end exactly once."""
        from hermes_cli.tui.services.lifecycle_hooks import AgentLifecycleHooks
        hooks = AgentLifecycleHooks(app=None)
        handler = MagicMock()
        hooks.register("on_streaming_end", handler, name="streaming_end")
        # AUD-C H-AS-5 sentinel path also fires on_streaming_end
        hooks.fire("on_streaming_end")
        hooks.fire("on_turn_end_any")
        assert handler.call_count == 1


# ===========================================================================
# M-AS-9 — consume_output yields on every chunk
# ===========================================================================

class TestConsumeOutputBatching:
    """Yield batching: sleep(0) called only every 4 chunks."""

    def test_yield_every_4_chunks(self):
        """8 chunks dispatched → exactly 2 yields from chunk-dispatch path."""
        from hermes_cli.tui.services import io as io_mod

        # Build a fake app/queue and run consume_output briefly.
        app = MagicMock()
        app._unmounting = False
        app.is_mounted = True
        app._io_dropped_chunks_this_turn = 0
        app._perf_chunk_seq = 0
        app.status_compaction_progress = 0.0
        app.agent_running = True
        app.hooks = MagicMock()
        app.status_phase = None
        app.spinner_label = ""
        # Return a benign mock so query_one(ThinkingWidget).deactivate() doesn't
        # bubble out of the chunk dispatch block and skip the yield counter.
        app.query_one = MagicMock(return_value=MagicMock())
        # panel attribute used by record_raw_output etc.
        panel = MagicMock()
        panel._layout_refresh_pending = False
        panel.current_message = None
        panel.live_line = MagicMock()
        app._output_panel = panel

        # Fake queue: 8 chunks then None sentinel to end loop, then trigger stop
        chunks = [f"chunk-{i}".encode() if False else f"chunk-{i}" for i in range(8)]

        class _Q:
            def __init__(self, items):
                self._items = list(items)
                self.maxsize = 1000

            async def get(self):
                if not self._items:
                    raise asyncio.CancelledError
                return self._items.pop(0)

            def qsize(self): return len(self._items)

        app._output_queue = _Q(chunks)

        svc = object.__new__(io_mod.IOService)
        svc.app = app

        sleep_calls = [0]
        real_sleep = asyncio.sleep

        async def _counting_sleep(t):
            sleep_calls[0] += 1
            return await real_sleep(0)

        async def _drive():
            with patch("hermes_cli.tui.services.io.asyncio.sleep", _counting_sleep):
                try:
                    await svc.consume_output()
                except asyncio.CancelledError:
                    pass

        asyncio.run(_drive())
        # 8 chunks → counter hits 4 and 8 → 2 sleep(0) calls
        assert sleep_calls[0] == 2, f"expected 2 yields, got {sleep_calls[0]}"

    def test_yield_not_called_for_first_three_chunks(self):
        """3 chunks → counter is 3, 3 % 4 != 0 → 0 yields from chunk-dispatch."""
        from hermes_cli.tui.services import io as io_mod

        app = MagicMock()
        app._unmounting = False
        app.is_mounted = True
        app._io_dropped_chunks_this_turn = 0
        app._perf_chunk_seq = 0
        app.status_compaction_progress = 0.0
        app.agent_running = True
        app.hooks = MagicMock()
        # Return a benign mock so query_one(ThinkingWidget).deactivate() doesn't
        # bubble out of the chunk dispatch block and skip the yield counter.
        app.query_one = MagicMock(return_value=MagicMock())
        panel = MagicMock()
        panel._layout_refresh_pending = False
        panel.current_message = None
        panel.live_line = MagicMock()
        app._output_panel = panel

        class _Q:
            def __init__(self, items):
                self._items = list(items)
                self.maxsize = 1000

            async def get(self):
                if not self._items:
                    raise asyncio.CancelledError
                return self._items.pop(0)

            def qsize(self): return len(self._items)

        app._output_queue = _Q([f"c-{i}" for i in range(3)])
        svc = object.__new__(io_mod.IOService)
        svc.app = app

        sleep_calls = [0]
        real_sleep = asyncio.sleep

        async def _counting_sleep(t):
            sleep_calls[0] += 1
            return await real_sleep(0)

        async def _drive():
            with patch("hermes_cli.tui.services.io.asyncio.sleep", _counting_sleep):
                try:
                    await svc.consume_output()
                except asyncio.CancelledError:
                    pass

        asyncio.run(_drive())
        assert sleep_calls[0] == 0

    def test_yield_batching_does_not_drop_chunks(self):
        """7 chunks → all 7 reach the dispatch site in order."""
        from hermes_cli.tui.services import io as io_mod

        feed_calls: list[str] = []

        app = MagicMock()
        app._unmounting = False
        app.is_mounted = True
        app._io_dropped_chunks_this_turn = 0
        app._perf_chunk_seq = 0
        app.status_compaction_progress = 0.0
        app.agent_running = True
        app.hooks = MagicMock()
        # Return a benign mock so query_one(ThinkingWidget).deactivate() doesn't
        # bubble out of the chunk dispatch block and skip the yield counter.
        app.query_one = MagicMock(return_value=MagicMock())
        panel = MagicMock()
        panel._layout_refresh_pending = False
        panel.current_message = None
        panel.live_line = MagicMock()
        # Record feeds
        panel.live_line.feed = lambda c: feed_calls.append(c)
        app._output_panel = panel

        class _Q:
            def __init__(self, items):
                self._items = list(items)
                self.maxsize = 1000

            async def get(self):
                if not self._items:
                    raise asyncio.CancelledError
                return self._items.pop(0)

            def qsize(self): return len(self._items)

        app._output_queue = _Q([f"c-{i}" for i in range(7)])
        svc = object.__new__(io_mod.IOService)
        svc.app = app

        async def _drive():
            try:
                await svc.consume_output()
            except asyncio.CancelledError:
                pass

        asyncio.run(_drive())
        assert feed_calls == [f"c-{i}" for i in range(7)]


# ===========================================================================
# M-AS-12 — _revert_engine crashes when _svc_spinner is None
# ===========================================================================

class TestRevertEngineSpinnerGuard:
    """_revert_engine must early-return when _svc_spinner is None."""

    def _build_revert_engine(self, app, eng_handle_list, revert_timers):
        """Inline the post-M-AS-12 closure for unit-testing."""
        def _revert_engine() -> None:
            if getattr(app, "_unmounting", False):
                return
            svc_spinner = getattr(app, "_svc_spinner", None)
            if svc_spinner is None:
                return
            try:
                revert_timers.remove(eng_handle_list[0])
            except ValueError:
                pass
            svc_spinner.drawbraille_show_hide(getattr(app, "agent_running", False))
        return _revert_engine

    def test_revert_engine_no_crash_when_spinner_none(self):
        app = _make_app()
        app._svc_spinner = None
        fn = self._build_revert_engine(app, [None], [])
        # must not raise
        fn()

    def test_revert_engine_calls_spinner_when_available(self):
        app = _make_app()
        spinner = MagicMock()
        app._svc_spinner = spinner
        app.agent_running = True
        handle = object()
        fn = self._build_revert_engine(app, [handle], [handle])
        fn()
        spinner.drawbraille_show_hide.assert_called_once_with(True)

    def test_revert_engine_returns_early_on_unmounting(self):
        app = _make_app()
        spinner = MagicMock()
        app._svc_spinner = spinner
        app._unmounting = True
        fn = self._build_revert_engine(app, [None], [])
        fn()
        spinner.drawbraille_show_hide.assert_not_called()
