"""GQuotaOverlay — /gquota Google Code Assist quota display (WIRE-13b).

Mirrors the CLI behaviour at `cli.py:9265 _handle_gquota_command`.
Worker fetch off the event loop (blocking urllib + possible OAuth refresh).
Permanent widget; lifecycle parallels SessionOverlay (_legacy.py:86).
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Literal

from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.css.query import NoMatches
from textual.widget import Widget
from textual.widgets import Static

from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin
from hermes_cli.tui.services.feedback import WARN as _WARN

if TYPE_CHECKING:
    pass

_log = logging.getLogger(__name__)

_BAR_WIDTH = 20
_BAR_FILLED = "▓"
_BAR_EMPTY = "░"
_EMPTY_COPY = "No quota buckets reported (account may be on legacy/unmetered tier)"
_DISMISS_HINT = "[dim]Esc close[/dim]"


class GQuotaOverlay(ModalOverlayMixin, Widget):
    """Read-only Google Code Assist quota overlay. Open with /gquota."""

    _push_modal_on_mount: bool = False  # permanent widget; lifecycle in open_overlay/dismiss_overlay

    DEFAULT_CSS = """
    GQuotaOverlay {
        display: none;
        layer: overlay;
        dock: top;
        height: auto;
        max-height: 60%;
        min-height: 5;
        width: 1fr;
        max-width: 80;
        margin: 1 2;
        padding: 0 1;
        background: $surface;
        border: tall $primary 15%;
        border-title-align: left;
        border-title-color: $accent;
    }
    GQuotaOverlay.--visible { display: block; }
    GQuotaOverlay #gquota-scroll { height: auto; max-height: 50%; overflow-y: auto; }
    GQuotaOverlay #gquota-footer { height: 1; padding: 0 1; color: $text-muted; }
    """

    BINDINGS = [
        Binding("escape", "dismiss", priority=True),
    ]

    def __init__(self, **kwargs: object) -> None:
        super().__init__(**kwargs)
        self._fetch_inflight: bool = False  # MED-2: re-entrancy guard

    def compose(self) -> ComposeResult:
        yield Static("", id="gquota-header")
        yield Vertical(id="gquota-scroll")
        yield Static(_DISMISS_HINT, id="gquota-footer")

    def on_mount(self) -> None:
        # Permanent widget: skip ModalOverlayMixin.on_mount() per SessionOverlay pattern
        # (_legacy.py:150-157). Still walk past mixin so future Widget.on_mount hooks fire.
        parent_on_mount = getattr(super(ModalOverlayMixin, self), "on_mount", None)
        if callable(parent_on_mount):
            parent_on_mount()

    def on_unmount(self) -> None:
        # _modal_registered guard in ModalOverlayMixin prevents double-pop.
        super().on_unmount()

    # ------------------------------------------------------------------ API

    def action_dismiss(self) -> None:
        self.dismiss_overlay()

    def dismiss_overlay(self) -> None:
        """Permanent-widget dismiss: hide without removing from DOM."""
        target = self._restore_focus_to()
        self.remove_class("--visible", "--modal")  # il-m1: owned by dismiss_overlay (permanent widget override)
        if self._modal_registered:
            self._modal_registered = False
            try:
                self.app.pop_modal(self)
            except AttributeError:  # il-ex-1-exempt: pop_modal absent in tests/stub apps — graceful degrade
                _log.debug("GQuotaOverlay.dismiss_overlay: app has no pop_modal")
        if target is not None:
            try:
                if target.is_mounted:
                    target.focus()
            except Exception:
                _log.debug("GQuotaOverlay.dismiss_overlay: focus restore failed", exc_info=True)

    def open_overlay(self) -> None:
        """Show overlay and dispatch quota fetch in worker thread.

        MED-2: if a fetch is already inflight, just re-show the overlay; the
        existing worker will populate when it completes. Do NOT spawn a 2nd worker.
        """
        if self._fetch_inflight:
            # Just (re)show — worker will marshal results when done.
            self._show_overlay_chrome("Fetching…")
            return
        self._fetch_inflight = True
        self._show_overlay_chrome("Fetching…")
        self._fetch_quota_worker()

    def _show_overlay_chrome(self, placeholder: str) -> None:
        """Show overlay, push modal once, render a placeholder."""
        self.border_title = "Gemini Code Assist quota"
        self._capture_focus_caller()
        if not self._modal_registered:
            try:
                self.app.push_modal(self)
                self._modal_registered = True
            except AttributeError:  # il-ex-1-exempt: push_modal absent in tests/stub apps — graceful degrade
                _log.debug("GQuotaOverlay.open_overlay: app has no push_modal")
        self.add_class("--modal", "--visible")  # il-m1: owned by _show_overlay_chrome (permanent widget override)
        try:
            scroll = self.query_one("#gquota-scroll", Vertical)
            scroll.remove_children()
            scroll.mount(Static(f"[dim]{placeholder}[/dim]", id="gquota-placeholder"))
        except NoMatches:  # il-ex-1-exempt: pre-mount race — overlay not composed yet
            _log.debug("GQuotaOverlay._show_overlay_chrome: #gquota-scroll missing")
        try:
            self.query_one("#gquota-header", Static).update("")
        except NoMatches:  # il-ex-1-exempt: pre-mount race
            pass
        try:
            self.focus()
        except Exception:
            _log.debug("GQuotaOverlay._show_overlay_chrome: focus failed", exc_info=True)

    # ------------------------------------------------------------- worker

    # il-w1: thread worker; top-level try wraps full body incl. imports + marshalling
    @work(thread=True)
    def _fetch_quota_worker(self) -> None:
        """Off-event-loop quota fetch. MED-1: top-level try/except is mandatory."""
        try:
            from hermes_cli.tui.services._thread_utils import safe_call_from_thread as _scft
            from agent.google_oauth import (
                get_valid_access_token,
                load_credentials,
                GoogleOAuthError,
            )
            from agent.google_code_assist import retrieve_user_quota, CodeAssistError
            try:
                access_token = get_valid_access_token()
            except GoogleOAuthError as exc:
                _log.info("GQuotaOverlay: OAuth token unavailable", exc_info=True)
                _scft(self.app, self._render_error, "auth", exc)
                return
            creds = load_credentials()
            project_id = (creds.project_id if creds else "") or ""
            try:
                buckets = retrieve_user_quota(access_token, project_id=project_id)
            except CodeAssistError as exc:
                _log.info("GQuotaOverlay: Code Assist quota lookup failed", exc_info=True)
                _scft(self.app, self._render_error, "api", exc)
                return
            _scft(self.app, self._render_buckets, buckets, project_id)
        except Exception as exc:  # MED-1: catch-all so worker never dies silently
            _log.exception("GQuotaOverlay._fetch_quota_worker: unexpected failure")
            try:
                from hermes_cli.tui.services._thread_utils import safe_call_from_thread as _scft
                _scft(self.app, self._render_error, "unknown", exc)
            except Exception:
                _log.exception("GQuotaOverlay._fetch_quota_worker: error-marshal also failed")

    # --------------------------------------------------------- render path

    def _render_buckets(self, buckets: list, project_id: str) -> None:
        """Event-loop only: render quota rows."""
        # MED-3: dismiss-mid-worker guard
        if not self.has_class("--visible"):
            self._fetch_inflight = False
            return
        self._fetch_inflight = False

        try:
            scroll = self.query_one("#gquota-scroll", Vertical)
        except NoMatches:  # il-ex-1-exempt: pre-mount race
            return
        scroll.remove_children()

        header_text = (
            f"[bold]Gemini Code Assist quota[/bold]  "
            f"(project: {project_id or '(auto / free-tier)'})"
        )
        try:
            self.query_one("#gquota-header", Static).update(header_text)
        except NoMatches:  # il-ex-1-exempt: pre-mount race
            pass

        if not buckets:
            scroll.mount(Static(_EMPTY_COPY))
            return

        # Sort stable: (model_id, token_type) — mirrors cli.py:9295
        sorted_buckets = sorted(buckets, key=lambda b: (b.model_id, b.token_type))
        rows: list[Static] = []
        for b in sorted_buckets:
            pct = max(0.0, min(1.0, b.remaining_fraction))
            filled = int(round(pct * _BAR_WIDTH))
            bar = _BAR_FILLED * filled + _BAR_EMPTY * (_BAR_WIDTH - filled)
            pct_str = f"{int(pct * 100):3d}%"
            header = b.model_id
            if b.token_type:
                header += f" [{b.token_type}]"
            rows.append(Static(f"    {header:40s}  {bar}  {pct_str}"))
        scroll.mount(*rows)

    def _render_error(
        self,
        kind: Literal["auth", "api", "unknown"],
        exc: Exception,
    ) -> None:
        """Event-loop only: close overlay and flash actionable hint."""
        # MED-3: dismiss-mid-worker guard
        if not self.has_class("--visible"):
            self._fetch_inflight = False
            return
        self._fetch_inflight = False

        # Close overlay before flashing.
        self.dismiss_overlay()

        if kind == "auth":
            msg = f"{exc} — Sign in via /model → Google Gemini (OAuth)"  # il-glyph-exempt: user-facing OAuth hint copy
            self.app._flash_hint(msg, 3.0, level=_WARN)
        elif kind == "api":
            self.app._flash_hint(f"Quota lookup failed: {exc}", 3.0, level=_WARN)
        else:
            self.app._flash_hint(f"Quota lookup failed: {exc}", 3.0, level=_WARN)
