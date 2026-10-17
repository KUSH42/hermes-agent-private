"""Output consumer, TTE runner, effects service extracted from _app_io.py."""
from __future__ import annotations

import asyncio
import concurrent.futures
import enum
from functools import partial
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING

from textual.css.query import NoMatches

from hermes_cli.tui.app_utils import _run_effect_sync
from hermes_cli.tui.perf import measure

if TYPE_CHECKING:
    from hermes_cli.tui.app import HermesApp
    from hermes_cli.tui.services.lifecycle_hooks import AgentLifecycleHooks
    from hermes_cli.tui.widgets import OutputPanel

import logging as _logging
import os as _os_mod

logger = _logging.getLogger(__name__)
_log = logger  # canonical alias per project convention

from .base import AppService
from ._thread_utils import safe_call_from_thread

# H-AS-5: distinct from None (normal flush sentinel) so the consumer can reset
# its closure-local _first_chunk_in_turn without triggering on_streaming_end
# for a turn that never started streaming.
# L-ST-2: typed as enum.Enum member so static analysers can narrow queue type.
class _Sentinel(enum.Enum):
    TURN_ABORT = "_TURN_ABORT_SENTINEL"


_TURN_ABORT_SENTINEL = _Sentinel.TURN_ABORT


class IOService(AppService):
    """
    Output consumer, TTE runner, effects.
    Migrated from _AppIOMixin in _app_io.py.

    Methods:
      consume_output        — async body of the @work _consume_output worker
      write_output          — thread-safe enqueue text
      flush_output          — thread-safe flush sentinel
      play_effects_async    — suspend Textual and run TTE animation (async)
      play_effects_blocking — run TTE and block caller
      play_tte_main         — inner helper: find TTEWidget and call play()
      play_tte              — thread-safe TTE dispatch
      play_tte_blocking     — play TTE and wait for completion
      stop_tte_main         — inner helper: stop TTEWidget
      stop_tte              — thread-safe TTE stop
      get_working_directory — workspace root for path completion
    """

    def __init__(self, app: "HermesApp") -> None:
        super().__init__(app)
        self._effects_closed = False
        self._effect_task: asyncio.Task | None = None
        self._effect_stop: threading.Event | None = None
        self._effect_exited: threading.Event | None = None

    # --- Output consumer body (called by @work wrapper on App mixin) ---

    async def consume_output(self) -> None:
        """Async body for the output queue consumer worker.

        Imported from _AppIOMixin._consume_output.  The @work decorator lives on
        the App mixin adapter; this method contains the pure logic.
        """
        # SVC5-7: bail out early if app is unmounting or no longer mounted
        app = self.app
        if getattr(app, "_unmounting", False) or not getattr(app, "is_mounted", True):
            return
        from hermes_cli.tui.widgets import OutputPanel, ThinkingWidget
        _first_chunk_in_turn: bool = True
        _chunk_yield_counter: int = 0          # M-AS-9: batch yields to reduce per-chunk overhead under burst
        delivery = None
        while True:
            try:
                transcript = getattr(app, "_svc_transcript", None)
                generation = transcript.generation if transcript is not None else None
                session_id = getattr(app.cli, "session_id", None)
                if transcript is not None and transcript.enabled is True and transcript.ready and transcript.capture_started:
                    chunk = await transcript.next_display()
                else:
                    chunk = await app._output_queue.get()
                    from .transcript import _DISPLAY_WAKE
                    if chunk is _DISPLAY_WAKE:
                        continue
                from .stream_ingress import LiveOutput
                if isinstance(chunk, LiveOutput):
                    delivery = chunk
                    chunk = delivery.text
                def dispatch():
                    nonlocal _first_chunk_in_turn
                    if chunk is _TURN_ABORT_SENTINEL:
                        # H-AS-5: agent aborted without sending the normal None sentinel.
                        # Reset _first_chunk_in_turn so the next turn fires on_streaming_start.
                        was_streaming = not _first_chunk_in_turn
                        _first_chunk_in_turn = True
                        if was_streaming:
                            app.hooks.fire("on_streaming_end")
                        return
                    if chunk is None:
                        was_streaming = not _first_chunk_in_turn
                        _first_chunk_in_turn = True
                        # SVC4-4: reset dropped-chunk counter on turn-end sentinel.
                        app._io_dropped_chunks_this_turn = 0
                        if was_streaming:
                            # D2: if compaction progress is stuck > 0 when stream ends, signal done
                            if getattr(app, "status_compaction_progress", 0.0) > 0.0:
                                app.status_compaction_progress = 0.0
                            app.hooks.fire("on_streaming_end")
                            # A1: revert to REASONING (or IDLE if turn already ended)
                            from hermes_cli.tui.agent_phase import Phase as _Phase
                            if getattr(app, "agent_running", False):
                                app.status_phase = _Phase.REASONING
                            else:
                                app.status_phase = _Phase.IDLE
                        try:
                            panel = app._output_panel
                            panel.flush_live()
                            panel.scroll_end_if_pinned()
                        except Exception:
                            logger.warning("io.consume: end-of-turn flush_live failed", exc_info=True)
                        return
                    if _first_chunk_in_turn:
                        # SVC4-4: if chunks were dropped this turn, treat this as continuation.
                        if app._io_dropped_chunks_this_turn > 0:
                            _first_chunk_in_turn = False
                            app._io_dropped_chunks_this_turn = 0
                        else:
                            _first_chunk_in_turn = False
                            # A1: mark STREAMING phase on first token
                            from hermes_cli.tui.agent_phase import Phase as _Phase
                            app.status_phase = _Phase.STREAMING
                            app.spinner_label = ""           # LIVE-2: drop stale tool label at stream start
                            app.hooks.fire("on_streaming_start")
                        try:
                            app.query_one(ThinkingWidget).deactivate()
                        except NoMatches:  # il-ex-1-exempt: swallow
                            pass
                        # D-4: clear layout-reserve row on first stream chunk
                        try:
                            app.query_one(ThinkingWidget).clear_reserve()
                        except NoMatches:  # il-ex-1-exempt: swallow
                            pass
                    _seq = getattr(app, "_perf_chunk_seq", 0) + 1
                    app._perf_chunk_seq = _seq
                    _dispatch_start = time.monotonic()
                    logger.debug("[STREAM-SEQ] seq=%d size=%d queued=%d",
                                 _seq, len(chunk), app._output_queue.qsize())
                    with measure("io.consume_chunk", budget_ms=8.0, silent=True):
                        try:
                            panel = app._output_panel
                            if transcript is not None and transcript.enabled is True:
                                controller = getattr(panel, "history_window", None)
                                if controller is not None:
                                    controller.schedule()
                            else:
                                panel.record_raw_output(chunk)
                                panel.live_line.feed(chunk)
                                try:
                                    msg = panel.current_message
                                    if msg is not None:
                                        msg.record_raw(chunk)
                                        engine = getattr(msg, "_response_engine", None)
                                        if engine is not None:
                                            with measure("io.engine_feed", budget_ms=4.0, silent=True):
                                                engine.feed(chunk)
                                except Exception:
                                    # Suppress per-chunk record_raw / engine.feed failures so the stream stays alive;
                                    # log full traceback so the failure is recoverable from the log.
                                    logger.warning(
                                        "io.consume: per-chunk msg.record_raw / engine.feed failed: chunk_len=%d head=%r",
                                        len(chunk), chunk[:80], exc_info=True,
                                    )
                            clock = getattr(app, '_anim_clock', None)
                            if clock is not None:
                                clock.mark_dirty(panel, layout=True)
                            elif not getattr(panel, '_layout_refresh_pending', False):
                                panel._layout_refresh_pending = True
                                def _do_layout_refresh(_p: "OutputPanel" = panel) -> None:
                                    _p._layout_refresh_pending = False
                                    with measure('io.panel_refresh', budget_ms=6.0, silent=True):
                                        _p.refresh(layout=True)
                                app.call_after_refresh(_do_layout_refresh)
                            panel.scroll_end_if_pinned()
                        except NoMatches:  # il-ex-1-exempt: swallow
                            # NoMatches expected during teardown; panel may unmount mid-chunk
                            pass
                    logger.debug("[STREAM-DISPATCH] seq=%d elapsed_ms=%.3f queued=%d",
                                 _seq, (time.monotonic() - _dispatch_start) * 1000,
                                 app._output_queue.qsize())
                clock = getattr(app, '_anim_clock', None)
                if clock is not None:
                    await clock.apply_projection(dispatch, valid=lambda: (
                        not getattr(app, '_unmounting', False)
                        and (transcript is None or transcript.generation == generation)
                        and getattr(app.cli, 'session_id', None) == session_id))
                else:
                    dispatch()
                _chunk_yield_counter += 1
                if _chunk_yield_counter % 4 == 0:
                    await asyncio.sleep(0)
            except (SystemExit, KeyboardInterrupt, asyncio.CancelledError):
                raise
            except Exception:
                logger.exception("consume_output: chunk dispatch failed; attempting engine recovery")
                try:
                    panel = app._output_panel
                    msg = panel.current_message
                    if msg is not None:
                        engine = getattr(msg, "_response_engine", None)
                        if engine is not None:
                            engine.flush()
                except Exception:
                    # Recovery best-effort; next turn starts fresh via flush sentinel
                    logger.exception("consume_output: engine.flush during recovery also failed")
                continue
            finally:
                if delivery is not None:
                    delivery.release()
                    delivery = None

    # --- Thread-safe output writing ---

    def apply_stream_output(self, text, release):
        """Event-loop only: retain delivery accounting until the consumer finishes."""
        from .stream_ingress import LiveOutput
        self.app._output_queue.put_nowait(LiveOutput(text, release))

    def write_output(self, text: str) -> None:
        """Thread-safe: enqueue text for the output consumer."""
        app = self.app
        if app._event_loop is None:
            return

        ingress = getattr(app, '_stream_ingress', None)
        transcript = getattr(app, "_svc_transcript", None)
        if ingress is not None and (not transcript.enabled or transcript.capture_started):
            ingress.submit_required(ingress.event('assistant', (text,)))
            return
        if transcript is not None and transcript.enabled is True and transcript.ready and transcript.capture_started:
            from .transcript import CaptureStopped
            try:
                if threading.current_thread() is threading.main_thread():
                    transcript.defer(transcript.write_assistant, text)
                else:
                    transcript.write_assistant(text)
            except CaptureStopped:
                # Explicit cancellation stops admission. The committed prefix survives.
                _log.debug("Assistant history admission stopped", exc_info=True)
            return

        if ingress is not None and transcript is not None and transcript.enabled is True:
            # No display path exists before archive capture; StorageFailure owns recovery.
            _log.warning("Output dropped before archive capture started: %d bytes",
                         len(text.encode("utf-8", errors="replace")))
            return

        _submitted_at = time.monotonic()

        def _put_or_drop() -> None:
            """Runs on the event loop thread. put_nowait + drop accounting."""
            try:
                app._output_queue.put_nowait(text)
                if app._io_dropped_event.is_set():
                    app.status_output_dropped = False
                qsize = app._output_queue.qsize()
                logger.debug("[STREAM-ENQUEUE] size=%d scheduled_ms=%.3f queued=%d",
                             len(text), (time.monotonic() - _submitted_at) * 1000, qsize)
                maxsize = app._output_queue.maxsize
                if not app._io_pressure_event.is_set() and qsize >= maxsize * 3 // 4:
                    app.status_output_pressure = True
                elif app._io_pressure_event.is_set() and qsize < maxsize // 2:
                    app.status_output_pressure = False
            except asyncio.QueueFull:  # il-ex-1-exempt: queue overflow — intentional swallow; accounted in subsequent block
                from hermes_cli.tui.perf import _queue_probe
                _queue_probe.record_drop()
                if not app.status_output_dropped:
                    logger.warning(
                        "IOService.write_output: output queue full (maxsize=%d); "
                        "chunks will be dropped until consumer catches up",
                        app._output_queue.maxsize,
                    )
                app.status_output_dropped = True
                with app._io_dropped_lock:
                    app._io_dropped_chunks_this_turn += 1

        try:
            app._event_loop.call_soon_threadsafe(_put_or_drop)
        except RuntimeError:  # il-ex-1-exempt: loop closed during shutdown — intentional swallow; event loop already exiting
            pass

    def flush_output(self) -> None:
        """Thread-safe: send flush sentinel; retries once if queue is transiently full."""
        app = self.app
        if app._event_loop is None:
            return

        ingress = getattr(app, '_stream_ingress', None)
        if ingress is not None:
            ingress.submit_required(ingress.event('flush'))
            return
        transcript = getattr(app, "_svc_transcript", None)
        if transcript is not None and transcript.enabled is True and transcript.ready and transcript.capture_started:
            if threading.current_thread() is threading.main_thread():
                transcript.defer(transcript.flush_assistant)
            else:
                transcript.wait_ui()
                transcript.flush_assistant()
            return

        async def _send_flush() -> None:
            # SVC4-4: up to 10 × 5ms retry (50ms total worst-case) on the event loop before head-drop.
            # This is acceptable for end-of-turn flush; do NOT call mid-stream.
            sent = False
            for _attempt in range(10):
                try:
                    app._output_queue.put_nowait(None)
                    sent = True
                    break
                except asyncio.QueueFull:  # il-ex-1-exempt: fallback — retry on next iteration below
                    await asyncio.sleep(0.005)
            if not sent:
                # Drop one queued chunk from the head to make room for the sentinel —
                # turn-end correctness > preserving the oldest queued text chunk.
                try:
                    dropped = app._output_queue.get_nowait()
                    app._output_queue.put_nowait(None)
                    # SVC4-4: count this drop — same accounting as normal-full path.
                    from hermes_cli.tui.perf import _queue_probe
                    _queue_probe.record_drop()
                    app._io_dropped_chunks_this_turn += 1
                    _log.warning(
                        "IOService._send_flush: dropped 1 chunk (size=%d) to make room for sentinel",
                        len(dropped) if dropped else 0,
                    )
                except asyncio.QueueEmpty:  # il-ex-1-swallow: race between full+empty; logged, sentinel dropped
                    _log.warning(
                        "IOService._send_flush: queue full but empty on retry; sentinel dropped"
                    )

        try:
            asyncio.run_coroutine_threadsafe(_send_flush(), app._event_loop)
        except RuntimeError:  # il-ex-1-exempt: swallow
            pass

    def _handle_turn_abort(self) -> None:
        """H-AS-5: called when agent_running→False without a normal flush sentinel.

        Enqueues _TURN_ABORT_SENTINEL so the consumer can reset its closure-local
        _first_chunk_in_turn back to True.  _first_chunk_in_turn is unreachable
        from outside the consumer coroutine — the sentinel is the only correct path.
        """
        app = self.app
        if app._event_loop is None:
            return
        ingress = getattr(app, '_stream_ingress', None)
        if ingress is not None:
            ingress.submit_required(ingress.event('flush'))
            return
        transcript = getattr(app, "_svc_transcript", None)
        if transcript is not None and transcript.enabled is True and transcript.ready:
            if threading.current_thread() is threading.main_thread():
                transcript.defer(transcript.flush_assistant)
            else:
                transcript.wait_ui()
                transcript.flush_assistant()
            return
        # H-ST-3: marshal via call_soon_threadsafe — _handle_turn_abort is called from a
        # worker thread (agent_running watcher); put_nowait is not thread-safe on asyncio.Queue.
        try:
            app._event_loop.call_soon_threadsafe(
                app._output_queue.put_nowait, _TURN_ABORT_SENTINEL
            )
        except asyncio.QueueFull:  # il-ex-1-exempt: swallow
            _log.warning("IOService._handle_turn_abort: queue full, abort sentinel dropped")
        except RuntimeError:  # il-ex-1-exempt: closed event loop during teardown; no consumer to reset
            _log.debug("IOService._handle_turn_abort: event loop closed; abort sentinel dropped")

    # --- TTE effects (suspend-based, not TTEWidget) ---

    async def play_effects_async(
        self,
        effect_name: str,
        text: str,
        params: "dict[str, object] | None" = None,
    ) -> bool:
        """Suspend Textual, run TTE animation, then resume.

        Returns True if the effect played successfully, False if busy or failed.
        """
        app = self.app
        if self._effects_closed or app._suspend_busy or app._suspend_lock.locked():
            return False
        async with app._suspend_lock:
            if self._effects_closed or app._suspend_busy:
                return False
            app._suspend_busy = True
            self._effect_task = asyncio.current_task()
            stop = self._effect_stop = threading.Event()
            exited = self._effect_exited = threading.Event()
            cancelled = None
            rendered = False
            try:
                with app.suspend():
                    # Catch inside suspend: Textual resumes only on normal exit.
                    try:
                        future = asyncio.get_running_loop().run_in_executor(
                            None, partial(_run_effect_sync, effect_name, text, params,
                                          stop_token=stop, producer_exited=exited),
                        )
                        while True:
                            try:
                                rendered = await asyncio.shield(future)
                                break
                            except asyncio.CancelledError as exc:  # il-ex-1-exempt: expected caller cancellation waits for complete terminal ownership restoration
                                # Cancellation retires writes, then waits for restoration.
                                cancelled = exc
                                stop.set()
                    except Exception:
                        _log.exception("play_effects_async: effect %r failed", effect_name)
            except Exception:
                _log.exception("play_effects_async: suspend failed for %r", effect_name)
            finally:
                app._suspend_busy = False
                self._effect_stop = None
                self._effect_exited = None
                self._effect_task = None
            if cancelled is not None:
                raise cancelled
            return bool(rendered)

    async def drain_effects(self) -> None:
        """Close admission and retain the driver until active playback restores it."""
        self._effects_closed = True
        if self._effect_stop is not None:
            self._effect_stop.set()
        task = self._effect_task
        cancelled = None
        if task is not None:
            while not task.done():
                try:
                    await asyncio.shield(task)
                except asyncio.CancelledError as exc:  # il-ex-1-exempt: expected caller cancellation waits for complete terminal ownership restoration
                    # The playback can report cancellation after releasing ownership.
                    if not task.done():
                        cancelled = exc
                except Exception:
                    _log.exception("drain_effects: playback cleanup failed")
                    break
        if cancelled is not None:
            raise cancelled

    def play_effects_blocking(
        self,
        effect_name: str,
        text: str,
        params: "dict[str, object] | None" = None,
        timeout: float = 30.0,
    ) -> bool:
        """Run a TTE animation and block caller until it completes."""
        app = self.app
        if app._event_loop is None:
            return False
        future = asyncio.run_coroutine_threadsafe(
            self.play_effects_async(effect_name, text, params),
            app._event_loop,
        )
        try:
            return bool(future.result(timeout=timeout))
        except concurrent.futures.TimeoutError:
            _log.warning("play_effects_blocking: timed out waiting for effects future", exc_info=True)
            future.cancel()
            return False
        except Exception:
            _log.warning("play_effects_blocking: future failed", exc_info=True)
            return False

    # --- Inline TTEWidget helpers ---

    def play_tte_main(
        self,
        effect_name: str,
        text: str,
        params: "dict[str, object] | None" = None,
        done_event: "threading.Event | None" = None,
    ) -> bool:
        from hermes_cli.tui.widgets import TTEWidget
        try:
            widget = self.app.query_one("#tte-effect", TTEWidget)
            widget.play(effect_name, text, params=params, done_event=done_event)
            return True
        except NoMatches:  # il-ex-1-exempt: swallow
            if done_event is not None:
                done_event.set()
            return False

    def play_tte(
        self,
        effect_name: str,
        text: str,
        params: "dict[str, object] | None" = None,
        done_event: "threading.Event | None" = None,
    ) -> bool:
        """Play a TTE animation inline in TUI."""
        app = self.app
        if app._event_loop is not None and threading.current_thread() is not threading.main_thread():
            from hermes_cli.tui.services._thread_utils import safe_call_from_thread as _scft
            _scft(app, self.play_tte_main, effect_name, text, params, done_event)
            return True
        return self.play_tte_main(effect_name, text, params, done_event)

    def play_tte_blocking(
        self,
        effect_name: str,
        text: str,
        params: "dict[str, object] | None" = None,
        timeout_s: float = 15.0,
    ) -> bool:
        """Play a TTE animation inline and wait for completion."""
        done_event = threading.Event()
        started = self.play_tte(effect_name, text, params=params, done_event=done_event)
        if not started:
            return False
        done_event.wait(timeout_s)
        return True

    def stop_tte_main(self) -> None:
        from hermes_cli.tui.widgets import TTEWidget
        try:
            widget = self.app.query_one("#tte-effect", TTEWidget)
            widget.stop()
        except NoMatches:  # il-ex-1-exempt: swallow
            pass

    def stop_tte(self) -> None:
        """Stop any running inline TTE animation."""
        app = self.app
        if app._event_loop is not None and threading.current_thread() is not threading.main_thread():
            from hermes_cli.tui.services._thread_utils import safe_call_from_thread as _scft
            _scft(app, self.stop_tte_main)
            return
        self.stop_tte_main()

    def get_working_directory(self) -> Path:
        """Return TUI workspace root used for path completion and file-drop links."""
        app = self.app
        candidate = getattr(app.cli, "terminal_cwd", None)
        if not isinstance(candidate, (str, bytes, Path)) or not str(candidate).strip():
            candidate = None
        candidate = candidate or _os_mod.environ.get("TERMINAL_CWD") or _os_mod.getcwd()
        try:
            return Path(candidate).expanduser().resolve()
        except (OSError, RuntimeError):  # OSError: permission/missing; RuntimeError: symlink loop
            logger.debug("get_working_directory: path resolve failed for candidate=%r", candidate, exc_info=True)
            return Path(_os_mod.getcwd()).resolve()

    # --- lifecycle hooks ---

    def wire_hooks(self, hooks: "AgentLifecycleHooks") -> None:
        """A-6: register this service's lifecycle hooks with the shared hooks registry."""
        app = self.app
        hooks.register("on_turn_start", self.lc_osc_progress_start, owner=app, priority=10, name="osc_progress_start")
        hooks.register("on_turn_end_any", self.lc_osc_progress_end, owner=app, priority=10, name="osc_progress_end")
        hooks.register("on_interrupt", self.lc_osc_progress_end, owner=app, priority=10, name="osc_progress_end_interrupt")

    def lc_osc_progress_start(self, **_: object) -> None:
        self.app._osc_progress_update(True)

    def lc_osc_progress_end(self, **_: object) -> None:
        self.app._osc_progress_update(False)
