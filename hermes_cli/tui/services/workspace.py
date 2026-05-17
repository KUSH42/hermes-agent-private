"""WorkspaceService — thin service wrapper for workspace tracker logic (A-5).

DEPRECATED SHIM: All state and logic has been extracted to WatchersService
(via the WS-1/WS-2 migration spec, 2026-05-16). This class remains registered
as _svc_workspace for backward compatibility but its forwarding methods are
inoperative after the migration — the app-level methods they delegate to no
longer exist. Remove this class once confirmed no external callers remain.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from .base import AppService

if TYPE_CHECKING:
    from hermes_cli.tui.app import HermesApp

import logging

_log = logging.getLogger(__name__)


class WorkspaceService(AppService):
    """Deprecated forwarder shim — use app._svc_watchers for all workspace operations.

    **STATUS:** DEPRECATED SHIM. State and logic migrated to WatchersService
    (WS-1/WS-2, 2026-05-16). All methods raise NotImplementedError to fail
    loudly if accidentally called.
    """

    def __init__(self, app: "HermesApp") -> None:
        super().__init__(app)

    # --- deprecated forwarders (raise loudly if called) ---

    def init_tracker(self) -> None:
        raise NotImplementedError("WorkspaceService is a deprecated shim; use app._svc_watchers")

    def run_git_poll(self) -> None:
        raise NotImplementedError("WorkspaceService is a deprecated shim; use app._svc_watchers")

    def analyze_complexity(self, path: str) -> None:
        raise NotImplementedError("WorkspaceService is a deprecated shim; use app._svc_watchers")

    @property
    def polling_desired(self) -> bool:
        raise NotImplementedError("WorkspaceService is a deprecated shim; use app._svc_watchers")

    def sync_polling_state(self) -> None:
        raise NotImplementedError("WorkspaceService is a deprecated shim; use app._svc_watchers")

    def refresh_overlay(self) -> None:
        raise NotImplementedError("WorkspaceService is a deprecated shim; use app._svc_watchers")
