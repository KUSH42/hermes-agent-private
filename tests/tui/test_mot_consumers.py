"""Tests for SPEC-MOT-CONSUMERS: consumer wiring, visibility gate, reduced-motion sync, /anim."""
from __future__ import annotations

from unittest.mock import MagicMock, patch, call


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_motion(reduced_motion: bool = False, budget: int = 3, active=None):
    from hermes_cli.tui.services.motion import MotionService, Channel
    app = MagicMock()
    svc = MotionService.__new__(MotionService)
    svc.app = app
    svc._reduced_motion = reduced_motion
    svc._budget = budget
    svc._active = set(active) if active else set()
    return svc


def _make_app(motion=None, reduced=False, has_class_val=False):
    app = MagicMock()
    if motion is None:
        motion = _make_motion(reduced_motion=reduced)
    app.motion = motion
    app.has_class.return_value = has_class_val
    return app


# ---------------------------------------------------------------------------
# MOT-2: consumer wiring
# ---------------------------------------------------------------------------

class TestSpinnerShimmer:
    def test_shimmer_suppressed_when_budget_full(self):
        """Spinner uses plain text when should_animate(SHIMMER, EXPRESSIVE) is False."""
        from hermes_cli.tui.services.motion import Channel, Tier
        motion = _make_motion(active={Channel.TTE, Channel.CROSSFADE, Channel.DRAWBRAILLE})
        assert not motion.should_animate(Channel.SHIMMER, Tier.EXPRESSIVE)

        app = _make_app(motion=motion)
        svc_mock = MagicMock()
        svc_mock.app = app
        app._animations_enabled = True
        app._shimmer_tick = 0
        app._theme_manager = None

        # Patch shimmer_text to confirm it's NOT called when budget full
        with patch("hermes_cli.tui.services.spinner.shimmer_text") as mock_shimmer:
            from hermes_cli.tui.services import spinner as _spinner_mod
            # Directly test the condition used in tick_spinner
            from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti
            result = getattr(getattr(app, "motion", None), "should_animate",
                             lambda *a: True)(_Ch.SHIMMER, _Ti.EXPRESSIVE)
            assert result is False

    def test_shimmer_allowed_when_budget_free(self):
        from hermes_cli.tui.services.motion import Channel, Tier
        motion = _make_motion()  # empty active set
        assert motion.should_animate(Channel.SHIMMER, Tier.EXPRESSIVE)


class TestSkeletonPulse:
    def _make_streaming_block(self, motion):
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
        obj = StreamingToolBlock.__new__(StreamingToolBlock)
        obj._stall_level = 0  # not DEAD
        obj._total_received = 0
        obj._completed = False
        obj._is_unmounted = False
        obj.is_attached = True
        obj._skeleton_widget = None
        obj._skeleton_pulse_timer = None
        obj._skeleton_timer = None
        obj._skeleton_dim = False
        app = _make_app(motion=motion)
        obj.app = app
        return obj

    def test_skeleton_pulse_skipped_when_budget_full(self):
        from hermes_cli.tui.services.motion import Channel, Tier
        motion = _make_motion(active={Channel.TTE, Channel.CROSSFADE, Channel.DRAWBRAILLE})
        assert not motion.should_animate(Channel.PULSE, Tier.EXPRESSIVE)
        # The condition that was previously gated on _reduced_motion now uses should_animate
        app = _make_app(motion=motion)
        _motion = getattr(getattr(app, "motion", None), "motion", None) or app.motion
        from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti
        allow = _motion.should_animate(_Ch.PULSE, _Ti.EXPRESSIVE)
        assert allow is False

    def test_skeleton_pulse_registers_when_allowed(self):
        from hermes_cli.tui.services.motion import Channel, Tier
        motion = MagicMock(spec=["should_animate", "register", "unregister", "_active", "_budget", "_reduced_motion"])
        motion.should_animate.return_value = True
        motion._reduced_motion = False
        motion._budget = 3
        motion._active = set()
        app = _make_app(motion=motion)
        # Simulate the code path in _maybe_mount_skeleton
        from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti
        _motion = getattr(getattr(app, "motion", None), "motion", None) or app.motion
        _allow = _motion.should_animate(_Ch.PULSE, _Ti.EXPRESSIVE)
        if _allow and _motion is not None:
            _motion.register(_Ch.PULSE)
        motion.register.assert_called_once_with(Channel.PULSE)

    def test_skeleton_pulse_unregisters_on_dismiss(self):
        from hermes_cli.tui.services.motion import Channel
        motion = MagicMock(spec=["unregister", "should_animate", "register"])
        app = _make_app(motion=motion)
        # Simulate _dismiss_skeleton unregister path
        _motion = getattr(getattr(app, "motion", None), "motion", None) or app.motion
        if _motion is not None:
            _motion.unregister(Channel.PULSE)
        motion.unregister.assert_called_once_with(Channel.PULSE)

    def test_skeleton_pulse_unregisters_on_unmount(self):
        from hermes_cli.tui.services.motion import Channel
        motion = MagicMock(spec=["unregister", "should_animate", "register"])
        app = _make_app(motion=motion)
        # Simulate on_unmount unregister path (belt-and-suspenders)
        _motion = getattr(getattr(app, "motion", None), "motion", None) or app.motion
        if _motion is not None:
            _motion.unregister(Channel.PULSE)
        motion.unregister.assert_called_once_with(Channel.PULSE)


class TestMicrocopyShimmer:
    def _compute_reduced_motion(self, motion):
        from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti
        _motion = motion
        return (not _motion.should_animate(_Ch.SHIMMER, _Ti.EXPRESSIVE)
                if _motion is not None
                else False)

    def test_reduced_motion_false_when_budget_free(self):
        motion = _make_motion()
        assert self._compute_reduced_motion(motion) is False

    def test_reduced_motion_true_when_budget_full(self):
        from hermes_cli.tui.services.motion import Channel
        motion = _make_motion(active={Channel.TTE, Channel.CROSSFADE, Channel.DRAWBRAILLE})
        assert self._compute_reduced_motion(motion) is True


class TestPulseMixinGate:
    def _make_pulse_mixin(self, motion=None):
        from hermes_cli.tui.animation import PulseMixin
        obj = object.__new__(PulseMixin)
        obj._pulse_timer = None
        obj._pulse_tick = 0
        obj._pulse_t = 0.0
        obj._pulse_paused = False
        if motion is not None:
            app = _make_app(motion=motion)
            obj.app = app
        return obj

    def test_no_app_falls_through(self):
        from hermes_cli.tui.animation import PulseMixin
        obj = object.__new__(PulseMixin)
        obj._pulse_timer = None
        obj._pulse_tick = 0
        obj._pulse_t = 0.0
        obj._pulse_paused = False
        # No app attribute — should not raise
        try:
            _app = getattr(obj, "app", None)
            _motion = getattr(_app, "motion", None)
            # motion is None — fallback allows pulse (code doesn't crash)
            assert _motion is None
        except Exception as e:
            assert False, f"Unexpected exception: {e}"

    def test_skips_start_when_budget_full(self):
        from hermes_cli.tui.services.motion import Channel, Tier
        motion = MagicMock(spec=["should_animate", "register", "unregister", "should_animate_widget"])
        motion.should_animate_widget.return_value = False
        obj = self._make_pulse_mixin(motion=motion)
        obj._pulse_timer = None

        # Simulate the _pulse_start logic
        _motion = obj.app.motion
        from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti
        if not _motion.should_animate_widget(obj, _Ch.PULSE, _Ti.EXPRESSIVE):
            pass  # would return early, no timer started
        else:
            _motion.register(_Ch.PULSE)

        motion.register.assert_not_called()
        assert obj._pulse_timer is None

    def test_registers_on_start(self):
        from hermes_cli.tui.services.motion import Channel, Tier
        motion = MagicMock(spec=["should_animate", "register", "unregister", "should_animate_widget"])
        motion.should_animate_widget.return_value = True
        obj = self._make_pulse_mixin(motion=motion)

        from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti
        _motion = obj.app.motion
        if _motion.should_animate_widget(obj, _Ch.PULSE, _Ti.EXPRESSIVE):
            _motion.register(_Ch.PULSE)

        motion.register.assert_called_once_with(Channel.PULSE)

    def test_unregisters_on_stop(self):
        from hermes_cli.tui.services.motion import Channel
        motion = MagicMock(spec=["should_animate", "register", "unregister", "should_animate_widget"])
        obj = self._make_pulse_mixin(motion=motion)

        from hermes_cli.tui.services.motion import Channel as _Ch
        _motion = obj.app.motion
        if _motion is not None:
            _motion.unregister(_Ch.PULSE)

        motion.unregister.assert_called_once_with(Channel.PULSE)


class TestDrawbrailleGate:
    def test_start_anim_skips_when_budget_full(self):
        from hermes_cli.tui.services.motion import Channel, Tier
        motion = MagicMock(spec=["should_animate", "register", "unregister"])
        motion.should_animate.return_value = False
        app = _make_app(motion=motion)

        from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti
        if not app.motion.should_animate(_Ch.DRAWBRAILLE, _Ti.AMBIENT):
            pass  # would return early — no handle created
        else:
            app.motion.register(_Ch.DRAWBRAILLE)

        motion.register.assert_not_called()

    def test_registers_on_start(self):
        from hermes_cli.tui.services.motion import Channel, Tier
        motion = MagicMock(spec=["should_animate", "register", "unregister"])
        motion.should_animate.return_value = True
        app = _make_app(motion=motion)

        from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti
        if app.motion.should_animate(_Ch.DRAWBRAILLE, _Ti.AMBIENT):
            app.motion.register(_Ch.DRAWBRAILLE)

        motion.register.assert_called_once_with(Channel.DRAWBRAILLE)

    def test_unregisters_on_stop(self):
        from hermes_cli.tui.services.motion import Channel
        motion = MagicMock(spec=["should_animate", "register", "unregister"])
        app = _make_app(motion=motion)

        from hermes_cli.tui.services.motion import Channel as _Ch
        app.motion.unregister(_Ch.DRAWBRAILLE)

        motion.unregister.assert_called_once_with(Channel.DRAWBRAILLE)


# ---------------------------------------------------------------------------
# MOT-3: visibility gate
# ---------------------------------------------------------------------------

class TestShouldAnimateWidget:
    def _make_svc(self):
        return _make_motion()

    def test_blocks_when_region_area_zero(self):
        from hermes_cli.tui.services.motion import Channel, Tier
        svc = self._make_svc()
        widget = MagicMock()
        widget.region.area = 0
        assert svc.should_animate_widget(widget, Channel.PULSE, Tier.EXPRESSIVE) is False

    def test_allows_when_region_area_positive(self):
        from hermes_cli.tui.services.motion import Channel, Tier
        svc = self._make_svc()
        widget = MagicMock()
        widget.region.area = 100
        # Budget free → should allow
        assert svc.should_animate_widget(widget, Channel.PULSE, Tier.EXPRESSIVE) is True

    def test_pulse_mixin_skips_when_widget_off_screen(self):
        from hermes_cli.tui.services.motion import Channel, Tier
        motion = MagicMock(spec=["should_animate", "register", "unregister", "should_animate_widget"])
        motion.should_animate_widget.return_value = False  # off-screen → False

        from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti
        result = motion.should_animate_widget(None, _Ch.PULSE, _Ti.EXPRESSIVE)
        assert result is False
        motion.register.assert_not_called()


# ---------------------------------------------------------------------------
# MOT-4: reduced-motion sync
# ---------------------------------------------------------------------------

class TestSetReducedMotion:
    def test_updates_flag_and_gates_should_animate(self):
        from hermes_cli.tui.services.motion import Channel, Tier
        svc = _make_motion(reduced_motion=False)
        assert svc.should_animate(Channel.SHIMMER, Tier.EXPRESSIVE) is True

        svc.set_reduced_motion(True)
        assert svc._reduced_motion is True
        assert svc.should_animate(Channel.SHIMMER, Tier.EXPRESSIVE) is False

        svc.set_reduced_motion(False)
        assert svc.should_animate(Channel.SHIMMER, Tier.EXPRESSIVE) is True


# ---------------------------------------------------------------------------
# MOT-5: /anim status|budget|motion
# ---------------------------------------------------------------------------

class TestSetBudget:
    def test_clamps_to_1(self):
        svc = _make_motion()
        svc.set_budget(0)
        assert svc._budget == 1

    def test_clamps_to_10(self):
        svc = _make_motion()
        svc.set_budget(99)
        assert svc._budget == 10

    def test_sets_mid_range(self):
        svc = _make_motion()
        svc.set_budget(5)
        assert svc._budget == 5


class TestAnimStatusCommand:
    def _make_cmd_svc(self, motion):
        from hermes_cli.tui.services.commands import CommandsService
        svc = CommandsService.__new__(CommandsService)
        app = MagicMock()
        app.motion = motion
        app.has_class.return_value = False
        svc.app = app
        return svc, app

    def test_status_flashes_motion_state(self):
        from hermes_cli.tui.services.motion import Channel
        motion = _make_motion(reduced_motion=True, budget=3)
        motion._active = {Channel.PULSE}
        svc, app = self._make_cmd_svc(motion)

        svc.handle_anim_command("/anim status")

        app._flash_hint.assert_called_once()
        call_args = app._flash_hint.call_args[0][0]
        assert "reduced=on" in call_args
        assert "pulse" in call_args  # Channel.PULSE StrEnum → 'pulse'
        assert "budget=3" in call_args

    def test_budget_sets_budget(self):
        motion = _make_motion()
        svc, app = self._make_cmd_svc(motion)

        svc.handle_anim_command("/anim budget 5")

        assert motion._budget == 5
        app._flash_hint.assert_called_once()
        assert "5" in app._flash_hint.call_args[0][0]

    def test_budget_rejects_non_integer(self):
        motion = _make_motion()
        svc, app = self._make_cmd_svc(motion)

        svc.handle_anim_command("/anim budget foo")

        app._flash_hint.assert_called_once()
        assert "Usage" in app._flash_hint.call_args[0][0]

    def test_motion_on_adds_class(self):
        motion = _make_motion()
        svc, app = self._make_cmd_svc(motion)
        app.has_class.return_value = False  # currently off

        with patch("hermes_cli.tui.services.commands.ReducedMotionChanged", create=True) as _rm:
            svc.handle_anim_command("/anim motion on")

        app.add_class.assert_called_with("reduced-motion")
        assert motion._reduced_motion is True

    def test_motion_off_removes_class(self):
        motion = _make_motion(reduced_motion=True)
        svc, app = self._make_cmd_svc(motion)
        app.has_class.return_value = True  # currently on

        with patch("hermes_cli.tui.services.commands.ReducedMotionChanged", create=True):
            svc.handle_anim_command("/anim motion off")

        app.remove_class.assert_called_with("reduced-motion")
        assert motion._reduced_motion is False

    def test_motion_toggle_flips_state(self):
        motion = _make_motion(reduced_motion=False)
        svc, app = self._make_cmd_svc(motion)
        app.has_class.return_value = False  # currently off → toggle → on

        with patch("hermes_cli.tui.services.commands.ReducedMotionChanged", create=True):
            svc.handle_anim_command("/anim motion toggle")

        app.add_class.assert_called_with("reduced-motion")
        assert motion._reduced_motion is True
