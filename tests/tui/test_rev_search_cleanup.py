"""RSR spec tests: rev-search cleanup (RSR-1 through RSR-5).

9 tests across 5 classes. All use _FakeInput — no Textual app or pilot required.
"""
from __future__ import annotations

import inspect
import textwrap
from unittest.mock import MagicMock, patch

import pytest

from hermes_cli.tui.input._history import _HistoryMixin
from hermes_cli.tui.input._assist import AssistKind
from hermes_cli.tui.input._mode import InputMode


# ---------------------------------------------------------------------------
# Shared fake widget
# ---------------------------------------------------------------------------

class _FakeInput(_HistoryMixin):
    """Minimal host for _HistoryMixin covering RSR cleanup state."""

    def __init__(self, history: list[str] | None = None, text: str = "") -> None:
        self._history: list[str] = history or []
        self._history_idx: int = -1
        self._history_loading: bool = False
        self._rev_mode: bool = False
        self._rev_saved_value: str = ""
        self._rev_match_idx: int = -1
        self._rev_total_matches: int = 0
        self._rev_query: str = ""
        self.assist: AssistKind = AssistKind.NONE
        self.suggestion: str = ""
        self.suggestion_prefix: str = ""
        self._draft_stash: str | None = None
        self.disabled: bool = False
        self._mode = InputMode.NORMAL
        self._classes: set[str] = set()
        self._text: str = text
        self._cursor_pos: int = len(text)
        self._loaded_texts: list[str] = []

        fb = MagicMock()
        app = MagicMock()
        app.feedback = fb
        self.app = app

    @property
    def text(self) -> str:
        return self._text

    @property
    def cursor_location(self) -> tuple[int, int]:
        lines = self._text.split("\n")
        return (len(lines) - 1, len(lines[-1]))

    def load_text(self, text: str) -> None:
        self._loaded_texts.append(text)
        self._text = text
        self._cursor_pos = len(text)

    def add_class(self, cls: str) -> None:
        self._classes.add(cls)

    def remove_class(self, cls: str) -> None:
        self._classes.discard(cls)

    def _resolve_assist(self, kind: AssistKind, suggestion: str = "") -> None:
        self.assist = kind

    def _refresh_placeholder(self) -> None:
        pass

    def _compute_mode(self) -> InputMode:
        return InputMode.REV_SEARCH if self._rev_mode else InputMode.NORMAL


# ---------------------------------------------------------------------------
# TestRSR1PlaceholderOrdering — 3 tests
# ---------------------------------------------------------------------------

class TestRSR1PlaceholderOrdering:
    """RSR-1: counters reset before reactive write so watch sees clean state."""

    def test_no_stale_count_on_query_change(self):
        """Counters are reset before _rev_search_find is called (not stale from prior search)."""
        w = _FakeInput(history=["git status", "git log", "git diff"], text="git")
        w._rev_mode = True
        w._rev_query = "old"
        w._rev_match_idx = 1  # stale from previous search
        w._rev_total_matches = 3  # stale count

        captured: list[tuple[int, int]] = []
        original_find = w._rev_search_find

        def capturing_find(query=None, direction=-1):
            # Capture state at _rev_search_find entry — after reactive write, before search
            captured.append((w._rev_match_idx, w._rev_total_matches))
            return original_find(query=query, direction=direction)

        w._rev_search_find = capturing_find
        w._text = "git"
        w.update_suggestion()

        assert len(captured) >= 1
        first_idx, first_total = captured[0]
        # RSR-1: counters reset before reactive write (and therefore before _rev_search_find)
        assert first_total == 0, f"expected 0 when _rev_search_find entered, got {first_total}"
        assert first_idx >= len(w._history), f"expected sentinel >= len(history), got {first_idx}"

    def test_correct_count_after_search_completes(self):
        """After full update_suggestion() cycle, _rev_total_matches reflects real count."""
        history = ["git status", "git log", "git diff", "ls"]
        w = _FakeInput(history=history, text="git")
        w._rev_mode = True
        w._rev_query = "old"
        w._rev_match_idx = 0
        w._rev_total_matches = 99  # stale

        w.update_suggestion()

        # _rev_search_find computes matches for "git" — 3 entries match
        assert w._rev_total_matches == 3

    def test_reset_order_precedes_reactive_write(self):
        """Source gate: counter resets appear before _rev_query assignment in update_suggestion."""
        from hermes_cli.tui.input._history import _HistoryMixin
        src = textwrap.dedent(inspect.getsource(_HistoryMixin.update_suggestion))
        # Find positions within the _rev_mode branch
        idx_reset = src.find("self._rev_match_idx = len(self._history)")
        total_reset = src.find("self._rev_total_matches = 0")
        reactive_write = src.find("self._rev_query = self.text")
        assert idx_reset != -1, "_rev_match_idx reset not found"
        assert total_reset != -1, "_rev_total_matches reset not found"
        assert reactive_write != -1, "_rev_query assignment not found"
        assert idx_reset < reactive_write, "counter reset must precede reactive write"
        assert total_reset < reactive_write, "total reset must precede reactive write"


# ---------------------------------------------------------------------------
# TestRSR2RevIdxRemoved — 2 tests
# ---------------------------------------------------------------------------

class TestRSR2RevIdxRemoved:
    """RSR-2: _rev_idx dead field deleted from all write sites."""

    def test_rev_idx_absent_from_widget_init(self):
        """Source gate: _rev_idx not assigned in HermesInput.__init__."""
        from hermes_cli.tui.input.widget import HermesInput
        src = textwrap.dedent(inspect.getsource(HermesInput.__init__))
        assert "_rev_idx" not in src, "_rev_idx should be removed from HermesInput.__init__"

    def test_rev_idx_not_written_by_mixin(self):
        """Source gate: _rev_idx not assigned in action_rev_search or _exit_rev_mode."""
        from hermes_cli.tui.input._history import _HistoryMixin
        entry_src = textwrap.dedent(inspect.getsource(_HistoryMixin.action_rev_search))
        exit_src = textwrap.dedent(inspect.getsource(_HistoryMixin._exit_rev_mode))
        assert "_rev_idx" not in entry_src, "_rev_idx write found in action_rev_search"
        assert "_rev_idx" not in exit_src, "_rev_idx write found in _exit_rev_mode"


# ---------------------------------------------------------------------------
# TestRSR3MatchPositionsLocal — 1 test
# ---------------------------------------------------------------------------

class TestRSR3MatchPositionsLocal:
    """RSR-3: _rev_match_positions stored as local, not instance attr."""

    def test_rev_match_positions_not_on_instance(self):
        """_rev_apply_match must not set self._rev_match_positions."""
        history = ["git status", "git log", "git commit"]
        w = _FakeInput(history=history, text="git")
        w._rev_mode = True
        w._rev_query = "git"
        w._rev_match_idx = 2

        w._rev_apply_match()

        assert not hasattr(w, "_rev_match_positions"), (
            "_rev_match_positions should be a local variable, not stored on self"
        )


# ---------------------------------------------------------------------------
# TestRSR4FieldsInitialized — 2 tests
# ---------------------------------------------------------------------------

class TestRSR4FieldsInitialized:
    """RSR-4: rev-search counter fields declared in HermesInput.__init__."""

    def test_rev_search_fields_in_widget_init_source(self):
        """Source gate: __init__ assigns _rev_saved_value, _rev_match_idx, _rev_total_matches."""
        from hermes_cli.tui.input.widget import HermesInput
        src = textwrap.dedent(inspect.getsource(HermesInput.__init__))
        assert "self._rev_saved_value" in src, "_rev_saved_value missing from __init__"
        assert "self._rev_match_idx" in src, "_rev_match_idx missing from __init__"
        assert "self._rev_total_matches" in src, "_rev_total_matches missing from __init__"

    def test_rev_search_getattr_guards_removed(self):
        """Source gate: _exit_rev_mode uses direct attribute access, no getattr guards."""
        from hermes_cli.tui.input._history import _HistoryMixin
        src = textwrap.dedent(inspect.getsource(_HistoryMixin._exit_rev_mode))
        assert 'getattr(self, "_rev_match_idx"' not in src, (
            "getattr guard for _rev_match_idx should be removed from _exit_rev_mode"
        )
        assert 'getattr(self, "_rev_saved_value"' not in src, (
            "getattr guard for _rev_saved_value should be removed from _exit_rev_mode"
        )


# ---------------------------------------------------------------------------
# TestRSR5NoDoubleRefresh — 1 test
# ---------------------------------------------------------------------------

class TestRSR5NoDoubleRefresh:
    """RSR-5: watch__rev_query no longer calls _refresh_placeholder."""

    def test_refresh_placeholder_called_once_per_query_change(self):
        """update_suggestion() triggers exactly one _refresh_placeholder call (via _rev_search_find)."""
        history = ["git status", "git log"]
        w = _FakeInput(history=history, text="git")
        w._rev_mode = True
        w._rev_query = "old"

        mock_refresh = MagicMock()
        w._refresh_placeholder = mock_refresh

        w.update_suggestion()

        assert mock_refresh.call_count == 1, (
            f"expected 1 call to _refresh_placeholder, got {mock_refresh.call_count}; "
            "watch body should be a no-op (RSR-5)"
        )
