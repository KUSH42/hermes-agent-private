"""Non-blocking clipboard service for image probe/extract operations.  # il-glyph-exempt: pre-DSR literal

PS-NB-1: ClipboardService skeleton with probe(), extract(), cancel_in_flight().

Two thin subclasses marshal callbacks back to the correct event-loop thread:
  - TextualClipboardService   → app.call_from_thread(on_done, result)
  - PromptToolkitClipboardService → loop.call_soon_threadsafe(on_done, result)
"""
from __future__ import annotations

import concurrent.futures as _cf
import logging
import threading
from pathlib import Path
from typing import Callable

_log = logging.getLogger(__name__)


class ClipboardService:
    """Background-thread clipboard probe/extract with single-fire callback guarantee.

    Worker threads run as daemons so they never block process exit.
    The ``fired_once`` guard ensures exactly one ``on_done`` call regardless
    of races between the worker completing and the timeout timer firing.
    Cancellation (via ``cancel_in_flight``) sets the cancel event so that
    a pending callback is silently dropped; the underlying subprocess still
    runs to completion (we cannot kill it), but the callback is suppressed.
    """

    def __init__(self) -> None:
        # M-AS-5: kept for back-compat introspection (e.g. cancel_in_flight join).
        # New probes run on _probe_executor below — _in_flight tracks the most
        # recent Future for the same is_alive-style check.
        self._in_flight: "_cf.Future | None" = None
        self._closed: bool = False
        self._cancel_evt: threading.Event = threading.Event()
        self._probe_timer: threading.Timer | None = None
        # THR2-6: guard reassignment of _cancel_evt so cancel_in_flight and _spawn
        # cannot race between the old event check and the new event assignment
        self._cancel_lock: threading.Lock = threading.Lock()
        # DA-I M4: single reusable executor — avoids spawning an OS thread per paste.
        # Used exclusively by read_text (per-call clipboard text reads).
        self._executor: _cf.ThreadPoolExecutor = _cf.ThreadPoolExecutor(max_workers=1)
        # M-AS-5: dedicated bounded executor for probe/extract operations so
        # raw daemon threads cannot accumulate under rapid paste. max_workers=1
        # is sufficient because _spawn calls cancel_in_flight first.
        self._probe_executor: _cf.ThreadPoolExecutor = _cf.ThreadPoolExecutor(max_workers=1)

    def probe(self, on_done: Callable[[bool], None], timeout: float = 8.0) -> None:
        """Check whether clipboard has an image. Dispatches on_done via _dispatch."""
        from hermes_cli.clipboard import has_clipboard_image
        self._spawn(lambda: has_clipboard_image(), on_done, timeout)

    def extract(self, dest: Path, on_done: Callable[[bool], None], timeout: float = 8.0) -> None:
        """Extract image to dest. Dispatches on_done with True on success, False otherwise."""
        from hermes_cli.clipboard import save_clipboard_image
        self._spawn(lambda: save_clipboard_image(dest), on_done, timeout)

    def read_text(self, callback: Callable[[str], None], timeout: float = 8.0) -> None:
        """Read OS clipboard text asynchronously and dispatch result to *callback*.

        SVC5-1: runs pyperclip.paste() in a thread executor; dispatches via
        safe_call_from_thread so the callback fires on the event-loop thread.
        Subclasses override _dispatch_text to marshal to the correct thread.
        DA-I M4: reuses self._executor (created in __init__) — no new OS thread per call.
        """
        if self._closed:
            _log.debug("ClipboardService.read_text: service closed; dropping call")
            return
        
        def _worker() -> None:
            text = ""
            try:
                import pyperclip
                text = pyperclip.paste() or ""
            except Exception:
                _log.debug("ClipboardService.read_text: pyperclip.paste failed", exc_info=True)
            self._dispatch_text(callback, text)

        try:
            self._executor.submit(_worker)
        except RuntimeError:  # H-SV-3: executor shut down; dropping call
            _log.debug("ClipboardService.read_text: executor shut down; dropping call", exc_info=True)
            return

    def close(self) -> None:
        """Shut down the reusable executors. Safe to call multiple times."""
        self._closed = True
        self._executor.shutdown(wait=False)
        # M-AS-5: shutdown probe executor alongside the read_text executor.
        self._probe_executor.shutdown(wait=False)

    def _dispatch_text(self, callback: Callable[[str], None], text: str) -> None:
        """Dispatch *text* to *callback* on the event-loop thread.

        Base implementation calls callback on the current (worker) thread.
        TextualClipboardService overrides to marshal via safe_call_from_thread.
        """
        try:
            callback(text)
        except Exception:
            _log.debug("ClipboardService._dispatch_text: callback failed", exc_info=True)

    def teardown(self) -> None:
        """SVC4-9 / SVC4-10: cancel in-flight probe/extract on service teardown."""
        self.cancel_in_flight()
        self.close()

    def cancel_in_flight(self) -> None:
        """Drop any pending callback from the current in-flight operation.

        The underlying subprocess is not killed — it runs to completion in
        the background — but the callback is never dispatched.
        """
        self._cancel_evt.set()
        if self._probe_timer is not None:
            self._probe_timer.cancel()
            self._probe_timer = None

    def _spawn(self, work: Callable[[], bool], on_done: Callable[[bool], None], timeout: float) -> None:
        self.cancel_in_flight()
        # M-AS-5: bounded executor replaces raw Thread spawn. The previous Future
        # (if still running) is left to complete on its own — its callback is
        # already suppressed by the new cancel_evt created below.
        old_fut = self._in_flight
        if old_fut is not None and not old_fut.done():
            _log.debug("ClipboardService: previous probe still running; proceeding")
            old_fut.cancel()
        # THR2-6: guard reassignment so cancel_in_flight cannot race with new evt creation
        with self._cancel_lock:
            self._cancel_evt = threading.Event()
            evt = self._cancel_evt
        # fired_once ensures exactly one on_done call regardless of race between
        # the worker completing and the timeout timer firing.
        fired_once = threading.Event()

        def _maybe_dispatch(result: bool) -> None:
            if not evt.is_set() and not fired_once.is_set():
                fired_once.set()
                if self._probe_timer is not None:
                    self._probe_timer.cancel()
                    self._probe_timer = None
                self._dispatch(on_done, result)

        def _run() -> None:
            try:
                result = work()
            except Exception:
                _log.exception("ClipboardService work failed")
                result = False
            _maybe_dispatch(result)

        # H-SV-3: check closed before submit
        if self._closed:
            _log.debug("ClipboardService._spawn: service closed; dropping call")
            return
        
        # M-AS-5: submit to bounded executor instead of raw daemon Thread.
        try:
            self._in_flight = self._probe_executor.submit(_run)
        except RuntimeError:  # H-SV-3: executor shut down; dropping call
            _log.debug("ClipboardService._spawn: executor shut down; dropping call", exc_info=True)
            return
        
        self._probe_timer = threading.Timer(timeout, lambda: _maybe_dispatch(False))
        self._probe_timer.daemon = True   # SVC4-9: don't block process exit
        self._probe_timer.start()

    def _dispatch(self, on_done: Callable[[bool], None], result: bool) -> None:
        # Base implementation calls on_done on the current (worker) thread.
        # Subclasses MUST override to marshal back to the event-loop thread:
        #   TextualClipboardService  → self._app.call_from_thread(on_done, result)
        #   PromptToolkitClipboardService → self._loop.call_soon_threadsafe(on_done, result)
        raise NotImplementedError("Subclasses must override _dispatch to marshal to event-loop thread")


class TextualClipboardService(ClipboardService):
    """ClipboardService that marshals callbacks back to a Textual app's event loop."""

    def __init__(self, app: "Any") -> None:
        super().__init__()
        self._app = app

    def _dispatch(self, on_done: Callable[[bool], None], result: bool) -> None:
        from hermes_cli.tui.services._thread_utils import safe_call_from_thread
        safe_call_from_thread(self._app, on_done, result)

    def _dispatch_text(self, callback: Callable[[str], None], text: str) -> None:
        from hermes_cli.tui.services._thread_utils import safe_call_from_thread
        safe_call_from_thread(self._app, callback, text)


class PromptToolkitClipboardService(ClipboardService):
    """ClipboardService for prompt_toolkit event loops.

    Lifecycle: caller must call .close() or .teardown() before process
    exit to cleanly shut down _probe_executor. In practice, daemon threads
    exit with the interpreter, but explicit shutdown avoids atexit delays.
    """

    def __init__(self, loop: "asyncio.AbstractEventLoop") -> None:
        super().__init__()
        self._loop = loop

    def _dispatch(self, on_done: Callable[[bool], None], result: bool) -> None:
        try:
            self._loop.call_soon_threadsafe(on_done, result)
        except Exception:
            # loop may be closed on shutdown — acceptable to drop the callback
            _log.debug("PromptToolkitClipboardService: call_soon_threadsafe failed (loop closed?)", exc_info=True)
