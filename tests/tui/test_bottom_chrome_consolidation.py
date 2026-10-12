"""Tests for bottom chrome row consolidation (BD-2).

BD-2: SessionBar hidden; session indicator folded into StatusBar; S key opens sessions.

Note: BD-1 (#nameplate-hint-row wrapper) was never implemented; AssistantNameplate and
HintBar are bare siblings in compose(). The CSS wrapper rules have been removed (SKN-5).
"""
import inspect
import textwrap
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_tcss() -> str:
    import pathlib
    p = pathlib.Path(__file__).parent.parent.parent / "hermes_cli" / "tui" / "hermes.tcss"
    return p.read_text()


# ---------------------------------------------------------------------------
# TestSessionInlineIndicator — BD-2
# ---------------------------------------------------------------------------

class TestSessionInlineIndicator:

    def _make_service(self, records=None, active_id="sess-1"):
        """Build a SessionsService stub with mock app."""
        from hermes_cli.tui.services.sessions import SessionsService
        svc = object.__new__(SessionsService)
        records = records or []
        app = SimpleNamespace(
            _session_records_cache=records,
            _session_active_id=active_id,
            session_label="",
            session_count=len(records),
            _session_mgr=None,
            _sessions_enabled_override=True,
        )
        svc.app = app
        return svc, app

    def test_session_label_empty_when_single_session(self):
        """session_label is empty when only 1 session."""
        svc, app = self._make_service(
            records=[SimpleNamespace(id="sess-1", title="main")],
            active_id="sess-1",
        )
        svc._update_session_label()
        assert app.session_label == "", f"Expected '' but got {app.session_label!r}"

    def test_session_label_set_when_multiple(self):
        """session_label is '[2/3]' when active=2, count=3."""
        records = [
            SimpleNamespace(id="s1", title="first"),
            SimpleNamespace(id="s2", title="second"),
            SimpleNamespace(id="s3", title="third"),
        ]
        svc, app = self._make_service(records=records, active_id="s2")
        svc._update_session_label()
        assert app.session_label == "[2/3]", (
            f"Expected '[2/3]' but got {app.session_label!r}"
        )

    def test_session_indicator_in_statusbar_render(self):
        """When session_label='[1/2]' and session_count=2, StatusBar render includes '[1/2]'."""
        from hermes_cli.tui.widgets.status_bar import StatusBar
        bar = object.__new__(StatusBar)
        app = SimpleNamespace(
            session_label="[1/2]",
            session_count=2,
            status_model="claude-sonnet",
            status_streaming=False,
            status_phase="idle",
            status_error="",
            agent_running=False,
            command_running=False,
            status_voice_mode="",
            status_active_file="",
            status_active_file_offscreen=False,
            plan_panel_collapsed=True,
            turn_cost_usd=0.0,
            turn_tokens_in=0,
            turn_tokens_out=0,
            status_context_tokens=0,
            status_context_max=0,
            status_compaction_progress=0.0,
            status_compaction_enabled=False,
            status_verbose=False,
            yolo_mode=False,
            compact=False,
            browse_mode=False,
            cli=None,
            feedback=None,
            get_css_variables=lambda: {},
            has_class=lambda *a: False,
        )
        from unittest.mock import PropertyMock
        # Patch app, size, and content_size so render() can run without DOM
        with patch.object(type(bar), "app", new_callable=PropertyMock, return_value=app):
            with patch.object(type(bar), "size", new_callable=PropertyMock,
                              return_value=SimpleNamespace(width=80, height=1)):
                with patch.object(type(bar), "content_size", new_callable=PropertyMock,
                                  return_value=SimpleNamespace(width=80)):
                    result = bar.render()
        rendered = str(result) if hasattr(result, "__str__") else ""
        # StatusBar render returns a Rich Text or str; get plain text
        try:
            plain = result.plain
        except AttributeError:
            plain = str(result)
        assert "[1/2]" in plain, f"StatusBar render must include '[1/2]', got: {plain!r}"

    def test_session_bar_css_hidden(self):
        """SessionBar CSS has display: none !important so it is always hidden."""
        tcss = _get_tcss()
        # Find the actual CSS rule (not a comment line)
        rule_found = False
        for line in tcss.splitlines():
            stripped = line.strip()
            if stripped.startswith("SessionBar") and "{" in stripped:
                assert "display: none" in stripped, (
                    f"SessionBar rule must have 'display: none', got: {stripped!r}"
                )
                assert "!important" in stripped, (
                    f"SessionBar display: none must use !important, got: {stripped!r}"
                )
                rule_found = True
                break
        assert rule_found, "SessionBar { display: none !important; } rule not found in hermes.tcss"

    def test_session_shortcuts_open_sessions_overlay(self):
        """Session overlay bindings exist in HermesApp BINDINGS."""
        from hermes_cli.tui.app import HermesApp
        bindings = HermesApp.BINDINGS
        session_bindings = [b for b in bindings if getattr(b, "action", None) == "open_sessions"]
        keys = {getattr(b, "key", "") for b in session_bindings}
        assert "ctrl+j" in keys
        assert "ctrl+shift+h" in keys

    def test_total_bottom_chrome_height_reduced_session_case(self):
        """With BD-2, SessionBar is hidden unconditionally; no extra row when sessions > 1."""
        tcss = _get_tcss()
        # The !important rule on SessionBar means --sessions-enabled cannot reveal it
        rule_found = False
        for line in tcss.splitlines():
            stripped = line.strip()
            if stripped.startswith("SessionBar") and "{" in stripped and "!important" in stripped:
                rule_found = True
                break
        assert rule_found, (
            "SessionBar must use display: none !important to prevent --sessions-enabled from adding a row"
        )
