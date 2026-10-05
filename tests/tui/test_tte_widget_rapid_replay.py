"""Tests for LIFE-V2-9: TTEWidget rapid-replay race fix.

TTE-1: done_event passed as explicit arg to _run_animation to prevent
shared-state race between play() and stop().
"""
from __future__ import annotations

import threading
import types
from unittest.mock import MagicMock, patch


class TestTTEWidgetRapidReplay:
    """LIFE-V2-9: done_event is explicit parameter, not captured from self._done_event."""

    def test_run_animation_signature_has_done_event_param(self):
        """LIFE-V2-9: _run_animation accepts done_event as explicit parameter."""
        import inspect
        from hermes_cli.tui.widgets.tte_widget import TTEWidget

        sig = inspect.signature(TTEWidget._run_animation)
        assert "done_event" in sig.parameters, (
            "_run_animation must have done_event as an explicit parameter"
        )

    def test_play_passes_done_event_to_run_animation(self):
        """LIFE-V2-9: play() passes done_event explicitly to _run_animation."""
        from hermes_cli.tui.widgets.tte_widget import TTEWidget

        run_animation_calls = []
        done_event = threading.Event()

        stub = types.SimpleNamespace(
            _done_event=None,
        )

        def fake_stop():
            pass

        def fake_add_class(cls):
            pass

        def fake_run_animation(effect_name, text, params, done_event_arg):
            run_animation_calls.append(done_event_arg)

        stub.stop = fake_stop
        stub.add_class = fake_add_class
        stub._run_animation = fake_run_animation

        TTEWidget.play(stub, "effect", "text", None, done_event)

        assert len(run_animation_calls) == 1
        assert run_animation_calls[0] is done_event, (
            "done_event must be passed explicitly to _run_animation"
        )

    def test_stop_before_play_does_not_clobber_new_event(self):
        """LIFE-V2-9: play(done_event=e2) sets _done_event=e2 after stop clears old one."""
        from hermes_cli.tui.widgets.tte_widget import TTEWidget

        e1 = threading.Event()
        e2 = threading.Event()

        stub = types.SimpleNamespace(
            _done_event=e1,
        )

        def fake_stop():
            # Simulate stop() setting and clearing the old event
            if stub._done_event is not None:
                stub._done_event.set()
                stub._done_event = None

        def fake_add_class(cls):
            pass

        def fake_run_animation(effect_name, text, params, done_event_arg):
            pass

        stub.stop = fake_stop
        stub.add_class = fake_add_class
        stub._run_animation = fake_run_animation

        TTEWidget.play(stub, "effect2", "text2", None, e2)

        assert stub._done_event is e2, (
            "_done_event must be set to e2 after play(done_event=e2)"
        )
        assert e1.is_set(), "e1 must have been set (fired) by stop()"

    def test_rapid_replay_done_event_not_captured_from_self(self):
        """LIFE-V2-9: _run_animation does not assign done_event from self._done_event."""
        import ast
        import inspect
        import textwrap
        from hermes_cli.tui.widgets.tte_widget import TTEWidget

        src = textwrap.dedent(inspect.getsource(TTEWidget._run_animation))
        # Check there's no `self._done_event` assignment in _run_animation body
        assert "self._done_event" not in src, (
            "_run_animation must not read self._done_event; done_event is now a parameter"
        )
