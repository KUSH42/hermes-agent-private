"""TB-2: error_category axis wiring — classify_error result reaches ToolCallViewState."""
from __future__ import annotations

from unittest.mock import MagicMock

from hermes_cli.tui.services.error_taxonomy import ErrorCategory, classify_error
from hermes_cli.tui.services.tools import (
    ToolCallState,
    ToolCallViewState,
    add_axis_watcher,
    set_axis,
)


def _make_view() -> ToolCallViewState:
    return ToolCallViewState(
        tool_call_id="test-id",
        gen_index=0,
        tool_name="bash",
        label="bash",
        args={},
        state=ToolCallState.ERROR,
        block=None,
        panel=None,
        parent_tool_call_id=None,
        category="code",
        depth=0,
        start_s=0.0,
    )


class TestClassifyErrorPropagation:
    """classify_error + set_axis produces the correct error_category on the view."""

    def test_error_category_set_on_enoent(self) -> None:
        view = _make_view()
        cat = classify_error("command not found", 127)
        set_axis(view, "error_category", cat)
        assert view.error_category == ErrorCategory.ENOENT

    def test_error_category_set_on_enotdir(self) -> None:
        view = _make_view()
        cat = classify_error("not a directory: /tmp/foo", 1)
        set_axis(view, "error_category", cat)
        assert view.error_category == ErrorCategory.ENOTDIR

    def test_error_category_set_on_einval(self) -> None:
        view = _make_view()
        cat = classify_error("invalid argument: --bad-flag", 1)
        set_axis(view, "error_category", cat)
        assert view.error_category == ErrorCategory.EINVAL

    def test_error_category_set_on_timeout(self) -> None:
        view = _make_view()
        cat = classify_error("timed out after 30s", 1)
        set_axis(view, "error_category", cat)
        assert view.error_category == ErrorCategory.TIMEOUT

    def test_error_category_set_on_eacces(self) -> None:
        view = _make_view()
        cat = classify_error("permission denied: /etc/secret", 1)
        set_axis(view, "error_category", cat)
        assert view.error_category == ErrorCategory.EACCES

    def test_error_category_unset_on_success(self) -> None:
        """Success path never calls set_axis — error_category stays None."""
        view = _make_view()
        assert view.error_category is None


class TestERHeaderChipRendering:
    """_error_category_text returns the correct chip string for each category."""

    def _header_with(self, cat: ErrorCategory):
        from hermes_cli.tui.tool_blocks._header import ToolHeader
        vs = _make_view()
        object.__setattr__(vs, "error_category", cat)  # bypass strict guard in tests
        panel = MagicMock()
        panel._view_state = vs
        header = object.__new__(ToolHeader)
        header._panel = panel
        return header

    def test_error_category_chip_renders_taxonomy_bucket(self) -> None:
        assert self._header_with(ErrorCategory.ENOENT)._error_category_text() == "ENOENT"

    def test_error_category_chip_unknown_renders_error_sentinel(self) -> None:
        assert self._header_with(ErrorCategory.UNKNOWN)._error_category_text() == "error"


class TestAxisBusFanout:
    """set_axis fan-out fires registered watchers; classify_error falls back to UNKNOWN on clean exit."""

    def test_axis_bus_watcher_fires_on_error_category_change(self) -> None:
        view = _make_view()
        watcher = MagicMock()
        add_axis_watcher(view, watcher)
        set_axis(view, "error_category", ErrorCategory.ENOENT)
        watcher.assert_called_once_with(view, "error_category", None, ErrorCategory.ENOENT)

    def test_error_category_none_when_not_error(self) -> None:
        """classify_error on clean exit (no stderr, no non-zero exit) returns UNKNOWN sentinel."""
        assert classify_error(None, None) == ErrorCategory.UNKNOWN
        assert classify_error("", 0) == ErrorCategory.UNKNOWN
