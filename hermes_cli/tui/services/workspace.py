"""WorkspaceService — thin service wrapper for workspace tracker logic (A-5).

Full extraction from app.py is deferred (see spec A-5 note). This class
provides a typed home for workspace operations so callers can import and
reference WorkspaceService without touching app.py internals directly.

The actual workspace state (_workspace_tracker, _git_poller, _git_poll_h, etc.)
remains on HermesApp for now; this service delegates to app attributes.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from .base import AppService

if TYPE_CHECKING:
    from hermes_cli.tui.app import HermesApp

import logging

_log = logging.getLogger(__name__)


class WorkspaceService(AppService):
    """Service facade for workspace tracker operations.

    **STATUS:** Forwarder only — state lives on `HermesApp` (`_workspace_tracker`,
    `_git_poller`, `_git_poll_h`). Full extraction tracked as
    `project_workspace_service_extraction.md` follow-up spec. Do not
    add state to this class until the extraction lands.

    A-5 (minimal skeleton): delegates all operations to app-level attributes.
    Full extraction — moving _init_workspace_tracker, _run_git_poll,
    _analyze_complexity, on_workspace_updated, etc. into this class — is
    deferred to a follow-up spec because the @work(thread=True) decorators,
    cross-thread state, and perf alarm initialisation are tightly coupled to
    app.py lifecycle. Moving them without a full test harness risks silent bugs.
    """

    def __init__(self, app: "HermesApp") -> None:
        super().__init__(app)

    # --- forwarding surface (delegates to app-level implementations) ---

    def init_tracker(self) -> None:
        """Initialise workspace tracker in background thread. Forwards to app."""
        self.app._init_workspace_tracker()

    def run_git_poll(self) -> None:
        """Trigger a git status poll. Forwards to app."""
        self.app._run_git_poll()

    def analyze_complexity(self, path: str) -> None:
        """Kick off complexity analysis for *path*. Forwards to app."""
        self.app._analyze_complexity(path)

    @property
    def polling_desired(self) -> bool:
        """Whether git polling should be active. Forwards to app."""
        return self.app._workspace_polling_desired()

    def sync_polling_state(self) -> None:
        """Enable or disable the polling interval timer. Forwards to app."""
        self.app._sync_workspace_polling_state()

    def refresh_overlay(self) -> None:
        """Refresh WorkspaceOverlay content if visible. Forwards to app."""
        self.app._refresh_workspace_overlay()
