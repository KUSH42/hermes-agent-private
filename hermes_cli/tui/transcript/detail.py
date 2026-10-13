"""Inspect one cold immutable entry with one resident projection page."""

from __future__ import annotations

from hermes_cli.tui.web_result_model import WEB_TOOL_NAMES

from .resources import HISTORY_UNAVAILABLE_TEXT

import asyncio
import logging

from textual.screen import ModalScreen
from textual.binding import Binding
from textual.containers import Vertical, Horizontal
from textual.widgets import Static, Button

from .copy import _worker
from .store import TranscriptStore

_log = logging.getLogger(__name__)


class HistoryDetailDialog(ModalScreen):
    BINDINGS = [Binding("escape", "close", "Close", priority=True)]
    DEFAULT_CSS = """
    HistoryDetailDialog { align: center middle; }
    HistoryDetailDialog > Vertical { width: 90%; height: 85%; padding: 1; border: solid $accent; background: $surface; }
    #history-detail-body { height: 1fr; overflow: auto; }
    HistoryDetailDialog Horizontal { height: auto; }
    """

    def __init__(self, service, locator):
        self.charge = service.ledger.reserve(
            "history-detail", service.policy.read_page_bytes * 3, widgets=9, metadata=2
        )
        try:
            super().__init__()
        except BaseException:
            self.charge.release()
            raise
        self.service, self.locator = service, locator
        self.generation = service.generation
        self.cursor = self.next_cursor = None
        self._read_task = None
        self._body = None

    def compose(self):
        with Vertical():
            yield Static("Output detail")
            self._body = Static("", id="history-detail-body", markup=False)
            yield self._body
            with Horizontal():
                yield Button("First page", id="history-detail-first")
                yield Button("Next page", id="history-detail-next")
                yield Button("Copy", id="history-detail-copy")
                yield Button("Close", id="history-detail-close")

    # il-super-chain-1-exempt: Textual base has no mount hook; this hook owns archive resources.
    def on_mount(self):
        self._read_task = asyncio.create_task(self.load_page())

    async def load_page(self):
        operation = self.service.begin_history_operation()
        try:
            store = self.service.store
            descriptor = await _worker(
                store.lookup_entry,
                store.session_id,
                self.locator.entry_id,
                source_session_id=self.locator.source_session_id,
                revision=self.locator.revision,
            )
            if self.generation != self.service.generation or not self.is_mounted:
                return
            if descriptor is None:
                self.query_one("#history-detail-body", Static).update(
                    "History target unavailable"
                )
                return
            self.locator = self.locator.with_revision(descriptor["current_revision"])
            source_store = TranscriptStore(
                store.db, self.locator.source_session_id, store.policy
            )
            page = await _worker(
                source_store.read_segments,
                self.locator.entry_id,
                self.locator.revision,
                self.cursor,
                self.service.policy.read_page_bytes,
            )
            if self.generation != self.service.generation or not self.is_mounted:
                return
            if page.status != "ok":
                raise RuntimeError("Detail page unavailable")
            text = "".join(item["text"] for item in page.records)
            if descriptor["metadata"].get("tool_name") in WEB_TOOL_NAMES:
                from rich.text import Text
                from ..web_result_model import literal_web_text
                text = Text(literal_web_text(text))
            self.query_one("#history-detail-body", Static).update(text)
            self.next_cursor = page.cursor if page.has_more else None
            self.query_one("#history-detail-next", Button).disabled = not page.has_more
        except asyncio.CancelledError:
            raise
        except Exception:
            _log.exception("Archive detail read failed")
            if self.generation == self.service.generation and self.is_mounted:
                self.query_one("#history-detail-body", Static).update(
                    HISTORY_UNAVAILABLE_TEXT
                )
                self.query_one("#history-detail-first", Button).label = "Retry"
        finally:
            self.service.end_history_operation(operation)

    async def on_button_pressed(self, event):
        event.stop()
        if event.button.id == "history-detail-close":
            self.action_close()
        elif event.button.id == "history-detail-copy":
            from .copy import copy_archive

            self.app.run_worker(
                copy_archive(
                    self.app, self.service, self.generation, (self.locator.entry_id,)
                ),
                group="history-copy",
                exclusive=True,
            )
        else:
            if self._read_task is not None and not self._read_task.done():
                return
            self.cursor = (
                self.next_cursor if event.button.id == "history-detail-next" else None
            )
            self._read_task = asyncio.create_task(self.load_page())

    def action_close(self):
        self.dismiss()

    # il-super-chain-1-exempt: Textual base has no unmount hook; this hook releases archive resources.
    async def on_unmount(self):
        if self._read_task is not None and not self._read_task.done():
            self._read_task.cancel()
            try:
                await self._read_task
            except asyncio.CancelledError:
                # Closing the detail dialog discards its bounded decoded page.
                _log.debug("Detail read canceled", exc_info=True)
        if self._body is not None:
            self._body.update("")
            self._body._styles_cache.clear()
            self._body = None
        self.locator = self.cursor = self.next_cursor = None
        if self.charge is not None:
            self.charge.release()
