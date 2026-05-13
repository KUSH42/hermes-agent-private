"""Base class for all HermesApp behavior services."""
from __future__ import annotations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from hermes_cli.tui.app import HermesApp


class AppService:
    """
    Base class for HermesApp-backed behavior services.
    Services are plain Python objects; no Textual reactives here.
    Init order on HermesApp is documented and load-bearing (see services/__init__.py).
    """

    def __init__(self, app: "HermesApp") -> None:
        self.app = app

    def teardown(self) -> None:
        """SVC-M1: optional shutdown hook.

        Subclasses should override to cancel timers, terminate workers,
        join threads, or clear caches. Called from HermesApp.on_unmount
        for each registered service. Default is a no-op so subclasses
        without resources to release don't need to implement it.

        Must be safe to call multiple times.
        """
        return None
