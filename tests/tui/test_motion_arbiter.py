"""Tests for MotionService (MOT-1) — budget gate and reduced-motion policy."""
from unittest.mock import MagicMock
import pytest

from hermes_cli.tui.services.motion import MotionService, Channel, Tier


def _make_svc(**kwargs) -> MotionService:
    """Create a MotionService with a mock app and optional overrides."""
    mock_app = MagicMock()
    svc = MotionService(mock_app)
    for k, v in kwargs.items():
        setattr(svc, k, v)
    return svc


class TestMotionService:
    def test_motion_service_essential_always_allowed(self):
        """ESSENTIAL channels bypass both reduced-motion and budget checks."""
        svc = _make_svc(_reduced_motion=True)
        # Fill budget
        svc._active = {Channel.TTE, Channel.CROSSFADE, Channel.DRAWBRAILLE}
        assert svc.should_animate(Channel.SPINNER, Tier.ESSENTIAL) is True

    def test_motion_service_budget_caps_expressive(self):
        """len(_active) >= _budget blocks non-ESSENTIAL channels."""
        svc = _make_svc(_reduced_motion=False)
        svc._active = {Channel.TTE, Channel.CROSSFADE, Channel.DRAWBRAILLE}
        assert svc.should_animate(Channel.SHIMMER, Tier.EXPRESSIVE) is False
        # But ESSENTIAL still passes
        assert svc.should_animate(Channel.SPINNER, Tier.ESSENTIAL) is True

    def test_motion_service_reduced_motion_blocks_above_essential(self):
        """reduced_motion blocks EXPRESSIVE and AMBIENT but not ESSENTIAL."""
        svc = _make_svc(_reduced_motion=True)
        svc._active = set()  # budget free
        assert svc.should_animate(Channel.SHIMMER, Tier.EXPRESSIVE) is False
        assert svc.should_animate(Channel.TTE, Tier.AMBIENT) is False
        assert svc.should_animate(Channel.SPINNER, Tier.ESSENTIAL) is True

    def test_motion_service_register_unregister(self):
        """register adds; unregister removes; both are safe/idempotent."""
        svc = _make_svc()
        svc.register(Channel.TTE)
        assert Channel.TTE in svc._active
        svc.unregister(Channel.TTE)
        assert Channel.TTE not in svc._active
        # unregister on never-registered channel does not raise
        svc.unregister(Channel.TTE)
        # double register leaves count == 1
        svc.register(Channel.TTE)
        svc.register(Channel.TTE)
        assert len(svc._active) == 1
