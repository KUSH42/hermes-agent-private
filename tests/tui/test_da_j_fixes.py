"""DA-J targeted tests: L5 (ghost legend flag ordering) + GATE-1 synthetic binding check."""
from __future__ import annotations

from unittest.mock import MagicMock


class _FakeWidget:
    """Minimal stand-in that _show_ghost_legend can attach attributes to."""
    pass


class TestGhostLegendFlag:
    def test_flag_not_set_when_query_fails(self) -> None:
        """L5: flag must remain False if show_legend() raises."""
        from hermes_cli.tui.input._history import _show_ghost_legend

        widget = _FakeWidget()
        screen = MagicMock()
        widget.screen = screen  # type: ignore[attr-defined]
        screen.query_one.side_effect = Exception("NoMatches: InputLegendBar")

        _show_ghost_legend(widget)

        assert not getattr(widget, "_ghost_legend_shown", False)

    def test_flag_set_when_legend_shown(self) -> None:
        """L5: flag must be True after show_legend() succeeds."""
        from hermes_cli.tui.input._history import _show_ghost_legend

        widget = _FakeWidget()
        screen = MagicMock()
        widget.screen = screen  # type: ignore[attr-defined]

        _show_ghost_legend(widget)

        assert getattr(widget, "_ghost_legend_shown", False) is True
        screen.query_one.return_value.show_legend.assert_called_once_with("ghost")

    def test_already_shown_is_noop(self) -> None:
        """Guard: second call must not query again."""
        from hermes_cli.tui.input._history import _show_ghost_legend

        widget = _FakeWidget()
        widget._ghost_legend_shown = True  # type: ignore[attr-defined]
        screen = MagicMock()
        widget.screen = screen  # type: ignore[attr-defined]

        _show_ghost_legend(widget)

        screen.query_one.assert_not_called()


class TestBindingsGate:
    def test_synthetic_misspelled_action_fails(self) -> None:
        """GATE-1: a class with a BINDINGS action that has no matching method must be caught."""
        from textual.binding import Binding

        class _BadWidget:
            BINDINGS = [Binding("x", "missing_action", "Missing")]

        violations = [
            b.action
            for b in _BadWidget.BINDINGS
            if not hasattr(_BadWidget, f"action_{b.action}")
        ]
        assert violations == ["missing_action"]

    def test_synthetic_correct_action_passes(self) -> None:
        """GATE-1: a class with a correctly wired BINDINGS action must not be flagged."""
        from textual.binding import Binding

        class _GoodWidget:
            BINDINGS = [Binding("x", "do_thing", "Do thing")]

            def action_do_thing(self) -> None:
                pass

        violations = [
            b.action
            for b in _GoodWidget.BINDINGS
            if not hasattr(_GoodWidget, f"action_{b.action}")
        ]
        assert violations == []

    def test_inherited_action_passes(self) -> None:
        """GATE-1: action inherited from a base class must not be flagged."""
        from textual.binding import Binding

        class _Base:
            def action_dismiss(self) -> None:
                pass

        class _Child(_Base):
            BINDINGS = [Binding("escape", "dismiss", "Dismiss")]

        violations = [
            b.action
            for b in _Child.BINDINGS
            if not hasattr(_Child, f"action_{b.action}")
        ]
        assert violations == []
