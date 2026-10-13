"""Source-aware archive targets and bounded navigation feedback."""

from __future__ import annotations

from .resources import HISTORY_UNAVAILABLE_TEXT

from dataclasses import dataclass, replace
import logging

from textual.widgets import Button, Static

from .policy import encoded_size

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ArchiveLocator:
    source_session_id: str
    entry_id: str
    source_id: str | None = None
    source_byte_offset: int = 0
    segment_key: int | None = None
    revision: int | None = None

    def with_revision(self, revision):
        return replace(self, revision=revision)


@dataclass(frozen=True)
class RevealResult:
    status: str
    reason: str | None = None

    def __bool__(self):
        return self.status == "revealed"


class RevealRetry(Button):
    def __init__(self, service, locator, focus, charge):
        super().__init__(HISTORY_UNAVAILABLE_TEXT, id="history-reveal-retry")
        self.service, self.locator, self.reveal_focus, self.charge = (
            service,
            locator,
            focus,
            charge,
        )
        self.generation = service.generation

    @classmethod
    async def install(cls, service, locator, focus):
        panel = service.app._output_panel
        for control in panel.query(cls):
            await control.remove()
        charge = service.ledger.reserve(
            "reveal-retry", encoded_size(vars(locator)), widgets=1, metadata=1
        )
        try:
            await panel.mount(
                cls(service, locator, focus, charge), before=panel._live_anchor()
            )
        except BaseException:
            charge.release()
            raise

    async def on_button_pressed(self, event):
        event.stop()
        if self.generation != self.service.generation:
            await self.remove()
            return
        service, locator, focus = self.service, self.locator, self.reveal_focus
        await self.remove()
        await service.reveal(locator, focus)

    # il-super-chain-1-exempt: Textual base has no unmount hook; this hook releases archive resources.
    def on_unmount(self):
        self.locator = None
        self.charge.release()


class HistoryBoundary(Static):
    def __init__(self, text, charge, **kwargs):
        super().__init__(text, markup=False, **kwargs)
        self.charge = charge

    # il-super-chain-1-exempt: Textual base has no unmount hook; this hook releases archive resources.
    def on_unmount(self):
        self.charge.release()
