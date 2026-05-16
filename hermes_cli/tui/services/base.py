"""Base class for all HermesApp behavior services."""
from __future__ import annotations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from hermes_cli.tui.app import HermesApp


class AppService:
    """Base class for HermesApp-backed behavior services.

    Subclass and accept `app` as the first/only positional argument::

        class MyService(AppService):
            def __init__(self, app: "HermesApp") -> None:
                super().__init__(app)

    Services are plain Python objects; no Textual reactives here.
    Init order on HermesApp is documented and load-bearing (see services/__init__.py).

    Exception: `FeedbackService` (services/feedback.py) accepts a
    `Scheduler` first for legacy reasons. Do not copy that pattern;
    its asymmetry is tracked but not yet reconciled.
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

        Lifecycle convention: each service exposes either ``shutdown()`` or
        ``teardown()``, not both. The app-level shutdown loop (on_unmount)
        calls ``teardown()`` on every ``_svc_*`` attribute. Services that
        expose ``shutdown()`` (e.g. FeedbackService) must NOT also expose a
        ``teardown()`` alias — the duplicate method is dead code.
        """
        return None
