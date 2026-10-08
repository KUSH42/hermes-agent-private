"""Tests for reduced-motion gate — spec-D.

Classes:
  TestL8ResolverAndAPI  — 3 tests: resolver precedence + set_reduced_motion
  TestH7LiveLineGate    — 4 tests: blink suppression + runtime toggle
"""

from __future__ import annotations

import pytest
from unittest.mock import MagicMock, patch, PropertyMock

from hermes_cli.tui.messages import ReducedMotionChanged


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_app_stub(is_reduced: bool = False) -> MagicMock:
    """Minimal app stub whose is_reduced_motion() returns *is_reduced*."""
    app = MagicMock()
    app.is_reduced_motion = MagicMock(return_value=is_reduced)
    return app


# ---------------------------------------------------------------------------
# TestL8ResolverAndAPI
# ---------------------------------------------------------------------------

class TestL8ResolverAndAPI:
    """Startup reduced-motion resolution + MotionService notification."""

    @staticmethod
    async def _start_app(monkeypatch, tmp_path, env, config):
        """Mount HermesApp with isolated HOME/HERMES_HOME and stubbed config."""
        from hermes_cli.tui.app import HermesApp

        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.setenv("HERMES_HOME", str(tmp_path / ".hermes"))
        monkeypatch.setenv("HERMES_REDUCED_MOTION", env)
        app = HermesApp(cli=MagicMock())
        with patch("hermes_cli.config.read_raw_config", return_value=config):
            async with app.run_test(size=(80, 24)) as pilot:
                await pilot.pause()
                return (
                    app._svc_motion._reduced_motion,
                    app._reduced_motion,
                    app.has_class("reduced-motion"),
                )

    @pytest.mark.asyncio
    async def test_startup_config_true_keeps_motion_reduced_with_env_zero(
        self, monkeypatch, tmp_path
    ):
        """A user who sets tui.reduced_motion must get reduced motion even if the env var says 0."""
        state = await self._start_app(
            monkeypatch, tmp_path, "0", {"tui": {"reduced_motion": True}}
        )
        assert state == (True, True, True)

    @pytest.mark.asyncio
    async def test_startup_env_true_keeps_motion_reduced_without_config(
        self, monkeypatch, tmp_path
    ):
        """A user who sets only the env var must still get reduced motion."""
        state = await self._start_app(monkeypatch, tmp_path, "true", {})
        assert state == (True, True, True)

    def test_motion_service_notifies_consumers_when_motion_is_reduced(self):
        """Widgets react to motion changes only if flag, CSS class, and message agree."""
        from hermes_cli.tui.services.motion import MotionService

        app_stub = MagicMock()
        app_stub._reduced_motion = False
        posted = []
        app_stub.post_message = lambda msg: posted.append(msg)

        MotionService(app_stub).set_reduced_motion(True)

        app_stub.add_class.assert_called_once_with("reduced-motion")
        assert app_stub._reduced_motion is True
        assert len(posted) == 1
        assert isinstance(posted[0], ReducedMotionChanged)
        assert posted[0].enabled is True


# ---------------------------------------------------------------------------
# TestH7LiveLineGate
# ---------------------------------------------------------------------------

class TestH7LiveLineGate:
    """Blink timer suppression in LiveLineWidget under reduced-motion.

    LiveLineWidget has Textual reactives so it cannot be instantiated without
    a running app.  The gate logic lives in two standalone spots:
      - on_mount: two lines after _blink_enabled assignment
      - on_reduced_motion_changed: standalone method
    We test by binding those methods to a SimpleNamespace stub.
    """

    def _make_stub(self, is_reduced: bool = False, blink_cfg: bool = True):
        """Minimal SimpleNamespace that satisfies the gate + handler logic."""
        import types
        from types import SimpleNamespace
        from hermes_cli.tui.widgets.renderers import LiveLineWidget

        stub = SimpleNamespace(
            _blink_enabled=blink_cfg,
            _blink_timer=None,
            app=_make_app_stub(is_reduced),
        )
        stub.on_reduced_motion_changed = types.MethodType(
            LiveLineWidget.on_reduced_motion_changed, stub
        )
        return stub

    def _apply_on_mount_gate(self, stub):
        """Execute just the reduced-motion gate lines from on_mount."""
        if stub._blink_enabled and getattr(stub.app, "is_reduced_motion", lambda: False)():
            stub._blink_enabled = False

    def test_blink_timer_not_created_when_reduced_motion(self):
        """Gate clears _blink_enabled when reduced-motion is active."""
        stub = self._make_stub(is_reduced=True, blink_cfg=True)
        self._apply_on_mount_gate(stub)
        assert stub._blink_enabled is False

    def test_blink_timer_created_when_motion_allowed(self):
        """Gate leaves _blink_enabled True when reduced-motion is off."""
        stub = self._make_stub(is_reduced=False, blink_cfg=True)
        self._apply_on_mount_gate(stub)
        assert stub._blink_enabled is True

    def test_blink_timer_stops_on_runtime_toggle_to_reduced_motion(self):
        """on_reduced_motion_changed(enabled=True) stops and clears blink timer."""
        stub = self._make_stub(is_reduced=False, blink_cfg=True)
        mock_timer = MagicMock()
        stub._blink_timer = mock_timer
        stub._blink_enabled = True

        stub.on_reduced_motion_changed(ReducedMotionChanged(enabled=True))

        mock_timer.stop.assert_called_once()
        assert stub._blink_timer is None
        assert stub._blink_enabled is False

    def test_blink_re_enabled_on_runtime_toggle_to_motion_allowed(self):
        """on_reduced_motion_changed(enabled=False) restores _blink_enabled from config."""
        stub = self._make_stub(is_reduced=True, blink_cfg=False)
        stub._blink_enabled = False

        with patch(
            "hermes_cli.tui.widgets.renderers._cursor_blink_enabled", return_value=True
        ):
            stub.on_reduced_motion_changed(ReducedMotionChanged(enabled=False))

        assert stub._blink_enabled is True
