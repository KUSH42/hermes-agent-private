"""TTEWidget — non-blocking Terminal Text Effects inside Textual."""
from __future__ import annotations

import logging
import time
import threading
from dataclasses import dataclass, field
from typing import Any

from rich.text import Text
from textual.app import ComposeResult
from textual.css.query import NoMatches
from textual.widget import Widget
from textual.widgets import Static

_log = logging.getLogger(__name__)


@dataclass
class _Playback:
    identity: int
    done_event: Any = None
    stop: threading.Event = field(default_factory=threading.Event)
    producer_exited: threading.Event = field(default_factory=threading.Event)
    completed: bool = False


class _NoLinksStatic(Static):
    """Static subclass with auto_links disabled.

    TTEWidget rewrites frames at up to 15Hz; auto_links detection on each
    write triggers GC pressure / spurious repaints. Disabling it here
    mirrors the same fix applied to StartupBannerWidget.
    """

    auto_links = False


class TTEWidget(Widget):
    """Renders a Terminal Text Effects animation inside Textual."""

    DEFAULT_CSS = """
    TTEWidget {
        height: auto;
        min-height: 0;
        display: none;
    }
    TTEWidget.active {
        display: block;
    }
    """

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._done_event: "Any | None" = None
        self._serial = 0
        self._playback: _Playback | None = None
        self._frame_lock = threading.Lock()
        self._latest_frame: tuple[_Playback, Text] | None = None
        self._drain_identity: int | None = None

    def compose(self) -> ComposeResult:
        yield _NoLinksStatic("", id="tte-frame")

    def play(
        self,
        effect_name: str,
        text: str,
        params: dict[str, object] | None = None,
        done_event: "Any | None" = None,
    ) -> None:
        """Start a TTE animation. Non-blocking."""
        self.stop()
        self._serial += 1
        playback = _Playback(self._serial, done_event)
        with self._frame_lock:
            self._playback = playback
        self._done_event = done_event
        self.add_class("active")
        self._run_animation(effect_name, text, params, done_event, playback)

    def _complete_playback(self, playback: _Playback) -> None:
        with self._frame_lock:
            if playback.completed:
                return
            playback.completed = True
        if playback.done_event is not None:
            playback.done_event.set()

    def stop(self) -> None:
        """Retire playback before hiding its frame; do not wait for its thread."""
        with self._frame_lock:
            playback, self._playback = self._playback, None
            self._latest_frame = None
            if playback is not None:
                playback.stop.set()
        if playback is not None:
            self._complete_playback(playback)
        self._done_event = None
        self.remove_class("active")
        try:
            self.query_one("#tte-frame", Static).update("")
        except NoMatches:  # il-ex-1-exempt: expected missing frame before mount or during widget removal
            # The frame can be absent before mount or during removal.
            pass

    def on_unmount(self) -> None:
        self.stop()
        parent_fn = getattr(super(), "on_unmount", None)
        if callable(parent_fn):
            parent_fn()

    def _run_animation(
        self,
        effect_name: str,
        text: str,
        params: dict[str, object] | None = None,
        done_event: "Any | None" = None,
        playback: _Playback | None = None,
    ) -> None:
        """Start a producer whose exit is independent of Textual worker cancellation."""
        try:
            threading.Thread(
                target=self._produce_frames,
                args=(effect_name, text, params, done_event, playback),
                daemon=True,
                name=f"tte-{playback.identity}",
            ).start()
        except Exception:
            _log.exception("TTEWidget producer start failed")
            if playback is not None:
                self._complete_playback(playback)
                playback.producer_exited.set()
                self._finish_playback(playback)

    def _produce_frames(
        self, effect_name: str, text: str, params=None, done_event=None,
        playback: _Playback | None = None,
    ) -> None:
        """Generate frames for one captured playback, including its cleanup."""
        app = None
        iterator = None
        marshal = None
        try:
            if playback is None:
                return
            app = self.app
            from hermes_cli.tui.services._thread_utils import safe_call_from_thread
            marshal = safe_call_from_thread
            from hermes_cli.tui.tte_runner import iter_frames
            from textual import constants as _tc

            interval = 1.0 / _tc.MAX_FPS
            next_t = time.monotonic()
            iterator = iter(iter_frames(effect_name, text, params=params))
            while not playback.stop.is_set():
                try:
                    frame = next(iterator)
                except StopIteration:  # il-ex-1-exempt: expected iterator exhaustion completes playback without an error
                    break
                if playback.stop.is_set():
                    break
                if not self.is_mounted:
                    break
                rich_text = Text.from_ansi(frame)
                if playback.stop.is_set():
                    break
                with self._frame_lock:
                    if self._playback is not playback or playback.stop.is_set():
                        break
                    self._latest_frame = (playback, rich_text)
                    queue = self._drain_identity is None
                    if queue:
                        self._drain_identity = playback.identity
                if queue:
                    marshal(app, self._drain_frame, playback)
                next_t += interval
                if playback.stop.wait(max(0, next_t - time.monotonic())):
                    break
        except Exception:
            _log.warning("TTEWidget animation error", exc_info=True)
        finally:
            try:
                if iterator is not None and hasattr(iterator, "close"):
                    iterator.close()
            except Exception:
                _log.warning("TTEWidget iterator cleanup failed", exc_info=True)
            finally:
                if playback is not None:
                    self._complete_playback(playback)
                    try:
                        if marshal is not None:
                            marshal(app, self._finish_playback, playback)
                    except Exception:
                        _log.exception("TTEWidget UI cleanup failed")
                    finally:
                        playback.producer_exited.set()

    def _finish_playback(self, playback: _Playback) -> None:
        if self._playback is playback and self.is_mounted:
            self.remove_class("active")

    def _drain_frame(self, playback: _Playback) -> None:
        """Consume one tagged frame; keep at most one UI drain queued."""
        with self._frame_lock:
            if self._drain_identity != playback.identity:
                return
            self._drain_identity = None
            latest = self._latest_frame
            if latest is not None and latest[0] is playback:
                self._latest_frame = None
        if latest is None:
            return
        owner, rich_text = latest
        if owner is not playback:
            with self._frame_lock:
                if self._drain_identity is not None:
                    return
                self._drain_identity = owner.identity
            self.call_later(self._drain_frame, owner)
            return
        if self._playback is playback and not playback.stop.is_set() and self.is_mounted:
            self._update_frame(rich_text)

    def _update_frame(self, rich_text: Text) -> None:
        try:
            self.query_one("#tte-frame", Static).update(rich_text)
        except NoMatches:  # il-ex-1-exempt: expected missing frame before mount or during widget removal
            # Removal can detach the child before the parent unmounts.
            pass
