"""MOD-R2 + MOD-R4: _open_skill_picker and SkillPickerOverlay.dismiss tests.

TestOpenSkillPicker    (3) — MOD-R2: mounts when absent, set_filter when present, False on failure
TestSkillPickerDismiss (2) — MOD-R4: pop_modal once via mixin, single focus restore
"""
from __future__ import annotations

from unittest.mock import MagicMock, PropertyMock, patch


def _make_mock_widget(mounted: bool = True, name: str = "widget"):
    w = MagicMock()
    w.is_mounted = mounted
    w.__class__.__name__ = name
    return w


def _make_app(modal_stack=None):
    app = MagicMock()
    app._modal_stack = [] if modal_stack is None else modal_stack

    def push_modal(overlay):
        if overlay not in app._modal_stack:
            app._modal_stack.append(overlay)

    def pop_modal(overlay):
        try:
            app._modal_stack.remove(overlay)
        except ValueError:
            pass

    app.push_modal.side_effect = push_modal
    app.pop_modal.side_effect = pop_modal
    return app


# ---------------------------------------------------------------------------
# MOD-R2: _open_skill_picker
# ---------------------------------------------------------------------------

class TestOpenSkillPicker:

    def _make_hermesapp_stub(self):
        from hermes_cli.tui.app import HermesApp
        return HermesApp.__new__(HermesApp)

    def test_open_skill_picker_mounts_when_absent(self):
        """When no SkillPickerOverlay is mounted, mount() is called and True returned."""
        from hermes_cli.tui.app import HermesApp
        from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay

        app = MagicMock(spec=HermesApp)
        # No blocking modal at top
        app.top_modal.return_value = None

        # query() returns empty DOMQuery (len == 0)
        empty_query = MagicMock()
        empty_query.__len__ = lambda self: 0
        app.query.return_value = empty_query

        mounted = []
        app.mount.side_effect = lambda w: mounted.append(w)

        result = HermesApp._open_skill_picker(app, seed_filter="myfilter", trigger_source="test")

        assert result is True
        assert len(mounted) == 1
        assert isinstance(mounted[0], SkillPickerOverlay)

    def test_open_skill_picker_set_filter_when_present(self):
        """When a SkillPickerOverlay is already mounted, set_filter is called instead of mount."""
        from hermes_cli.tui.app import HermesApp

        app = MagicMock(spec=HermesApp)
        app.top_modal.return_value = None

        existing_picker = MagicMock()
        non_empty_query = MagicMock()
        non_empty_query.__len__ = lambda self: 1
        non_empty_query.first.return_value = existing_picker
        app.query.return_value = non_empty_query

        result = HermesApp._open_skill_picker(app, seed_filter="abc", trigger_source="test")

        assert result is True
        existing_picker.set_filter.assert_called_once_with("abc")
        app.mount.assert_not_called()

    def test_open_skill_picker_returns_false_on_mount_failure(self):
        """When mount raises, return value is False."""
        from hermes_cli.tui.app import HermesApp

        app = MagicMock(spec=HermesApp)
        app.top_modal.return_value = None

        empty_query = MagicMock()
        empty_query.__len__ = lambda self: 0
        app.query.return_value = empty_query

        app.mount.side_effect = Exception("mount exploded")

        result = HermesApp._open_skill_picker(app, seed_filter="", trigger_source="test")

        assert result is False


# ---------------------------------------------------------------------------
# MOD-R4: SkillPickerOverlay.dismiss
# ---------------------------------------------------------------------------

class TestSkillPickerDismiss:

    def _make_overlay(self):
        from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay
        overlay = SkillPickerOverlay.__new__(SkillPickerOverlay)
        overlay._focus_caller = None
        return overlay

    def test_skill_picker_dismiss_pops_modal_once(self):
        """dismiss() calls pop_modal exactly once (via on_unmount), not twice."""
        from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay

        overlay = self._make_overlay()

        app = _make_app(modal_stack=[overlay])
        app.focused = None
        pop_calls = []

        original_side_effect = app.pop_modal.side_effect

        def counting_pop(w):
            pop_calls.append(w)
            original_side_effect(w)

        app.pop_modal.side_effect = counting_pop

        klass = type(overlay)
        with patch.object(klass, "app", new_callable=PropertyMock, return_value=app):
            # Simulate dismiss() → remove() → on_unmount() chain
            # (on_unmount calls pop_modal exactly once)
            overlay.remove_class = lambda *a: None
            overlay.add_class = lambda *a: None
            overlay._focus_caller = None

            # Call on_unmount directly (simulates remove() firing the hook)
            overlay.on_unmount()

        assert len(pop_calls) == 1, (
            f"pop_modal must be called exactly once, got {len(pop_calls)}"
        )

    def test_skill_picker_dismiss_restores_focus_via_mixin(self):
        """on_unmount restores focus to _focus_caller exactly once (mixin path only)."""
        from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay

        overlay = self._make_overlay()

        caller = _make_mock_widget(name="caller", mounted=True)
        overlay._focus_caller = caller

        app = _make_app(modal_stack=[overlay])
        app.focused = None

        klass = type(overlay)
        with patch.object(klass, "app", new_callable=PropertyMock, return_value=app):
            overlay.remove_class = lambda *a: None
            overlay.add_class = lambda *a: None
            overlay.on_unmount()

        # focus() called exactly once — from mixin on_unmount, not from a duplicate dismiss path
        assert caller.focus.call_count == 1, (
            f"focus() must be called exactly once, got {caller.focus.call_count}"
        )
