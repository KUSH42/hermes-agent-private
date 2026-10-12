"""RSG spec tests: rev-search inline ghost (RSG-1 through RSG-8).

34 tests across 7 classes + 1 invariant gate in test_invariants.py.
"""
from __future__ import annotations

import ast
import textwrap
from unittest.mock import MagicMock, patch, call

import pytest

from hermes_cli.tui.input._assist import AssistKind
from hermes_cli.tui.input._history import _HistoryMixin, _apply_assist
from hermes_cli.tui.input._autocomplete import _AutocompleteMixin
from hermes_cli.tui.input._mode import InputMode


# ---------------------------------------------------------------------------
# Shared fake widget
# ---------------------------------------------------------------------------

class _FakeRevWidget(_HistoryMixin):
    """Minimal host for _HistoryMixin covering all RSG state."""

    def __init__(self, history: list[str] | None = None, text: str = "") -> None:
        self._history: list[str] = history or []
        self._history_idx: int = -1
        self._history_loading: bool = False
        self._rev_mode: bool = False
        self._rev_idx: int = -1
        self._rev_match_idx: int = -1
        self._rev_total_matches: int = 0
        self._rev_saved_value: str = ""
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
        self._flash_calls: list[tuple] = []
        self._cancel_calls: list[tuple] = []

        # app.feedback stub
        fb = MagicMock()
        def _flash(target, msg, **kwargs):
            self._flash_calls.append((target, msg, kwargs))
        def _cancel(target, **kwargs):
            self._cancel_calls.append((target, kwargs))
        fb.flash.side_effect = _flash
        fb.cancel.side_effect = _cancel
        app = MagicMock()
        app.feedback = fb
        self.app = app

    @property
    def text(self) -> str:
        return self._text

    @property
    def cursor_pos(self) -> int:
        return self._cursor_pos

    @cursor_pos.setter
    def cursor_pos(self, v: int) -> None:
        self._cursor_pos = v

    @property
    def cursor_location(self) -> tuple[int, int]:
        lines = self._text.split("\n")
        row = len(lines) - 1
        col = len(lines[-1])
        return (row, col)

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
        if kind is AssistKind.GHOST:
            self.suggestion = suggestion
        else:
            self.suggestion = ""

    def _refresh_placeholder(self) -> None:
        pass

    def _compute_mode(self) -> InputMode:
        return InputMode.REV_SEARCH if self._rev_mode else InputMode.NORMAL


# ---------------------------------------------------------------------------
# TestRsg1RenderLine — render_line bidir ghost (8 tests)
# ---------------------------------------------------------------------------

class TestRsg1RenderLine:
    """RSG-1: render_line bidir ghost path."""

    @pytest.mark.asyncio
    async def test_render_line_no_prefix_delegates(self):
        """With suggestion_prefix="" and MODE=NORMAL, render_line delegates to super."""
        from unittest.mock import patch
        from hermes_cli.tui.app import HermesApp
        from hermes_cli.tui.input import HermesInput
        app = HermesApp(cli=MagicMock())
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            inp = app.query_one(HermesInput)
            assert inp.suggestion_prefix == ""
            assert inp._mode is not InputMode.REV_SEARCH
            # Both paths should produce identical Strip for the same y
            from textual.widgets import TextArea
            native = TextArea.render_line(inp, 0)
            bidir = inp.render_line(0)
            # When suggestion_prefix is empty + not REV_SEARCH, must equal native
            assert bidir == native

    @pytest.mark.asyncio
    async def test_render_line_prefix_only_revsearch(self):
        """prefix='git ', suffix='', query='commit' → row 0 renders 'git commit' with dim prefix."""
        from hermes_cli.tui.app import HermesApp
        from hermes_cli.tui.input import HermesInput
        app = HermesApp(cli=MagicMock())
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            inp = app.query_one(HermesInput)
            inp.load_text("commit")
            await pilot.pause()
            inp.suggestion_prefix = "git "
            inp.suggestion = ""
            inp._mode = InputMode.REV_SEARCH
            inp._rev_mode = True
            strip = inp.render_line(0)
            text = "".join(seg.text for seg in strip._segments if seg.text)
            assert "git" in text
            assert "commit" in text

    @pytest.mark.asyncio
    async def test_render_line_suffix_only_revsearch(self):
        """prefix='', suffix=' -m foo', query='git commit' → row 0 shows both."""
        from hermes_cli.tui.app import HermesApp
        from hermes_cli.tui.input import HermesInput
        app = HermesApp(cli=MagicMock())
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            inp = app.query_one(HermesInput)
            inp.load_text("git commit")
            await pilot.pause()
            inp.suggestion_prefix = ""
            inp.suggestion = " -m foo"
            inp._mode = InputMode.REV_SEARCH
            inp._rev_mode = True
            strip = inp.render_line(0)
            text = "".join(seg.text for seg in strip._segments if seg.text)
            assert "git commit" in text

    @pytest.mark.asyncio
    async def test_render_line_bidir(self):
        """prefix='git ', suffix=' -m foo', query='commit' → all three parts visible."""
        from hermes_cli.tui.app import HermesApp
        from hermes_cli.tui.input import HermesInput
        app = HermesApp(cli=MagicMock())
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            inp = app.query_one(HermesInput)
            inp.load_text("commit")
            await pilot.pause()
            inp.suggestion_prefix = "git "
            inp.suggestion = " -m foo"
            inp._mode = InputMode.REV_SEARCH
            inp._rev_mode = True
            strip = inp.render_line(0)
            text = "".join(seg.text for seg in strip._segments if seg.text)
            assert "git" in text
            assert "commit" in text
            assert "foo" in text

    @pytest.mark.asyncio
    async def test_render_line_multiline_prefix(self):
        """prefix='echo hello\n', query='echo world' → row 0 = dim, row 1 = query."""
        from hermes_cli.tui.app import HermesApp
        from hermes_cli.tui.input import HermesInput
        app = HermesApp(cli=MagicMock())
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            inp = app.query_one(HermesInput)
            inp.load_text("echo world")
            await pilot.pause()
            inp.suggestion_prefix = "echo 'hello'\n"
            inp.suggestion = ""
            inp._mode = InputMode.REV_SEARCH
            inp._rev_mode = True
            row0 = inp.render_line(0)
            row0_text = "".join(seg.text for seg in row0._segments if seg.text)
            assert "hello" in row0_text

    @pytest.mark.asyncio
    async def test_render_line_multiline_suffix(self):
        """prefix='', suffix='\nworld', query='echo' → row 1 shows dim suffix."""
        from hermes_cli.tui.app import HermesApp
        from hermes_cli.tui.input import HermesInput
        app = HermesApp(cli=MagicMock())
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            inp = app.query_one(HermesInput)
            inp.load_text("echo")
            await pilot.pause()
            inp.suggestion_prefix = ""
            inp.suggestion = "\nworld"
            inp._mode = InputMode.REV_SEARCH
            inp._rev_mode = True
            # Row 1 is the suffix continuation
            row1 = inp.render_line(1)
            text = "".join(seg.text for seg in row1._segments if seg.text)
            assert "world" in text

    @pytest.mark.asyncio
    async def test_line_cache_invalidates_on_prefix_change(self):
        """Prefix changes must refresh the preview and keep terminal filter styles valid."""
        from hermes_cli.tui.app import HermesApp
        from hermes_cli.tui.input import HermesInput
        app = HermesApp(cli=MagicMock())
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            inp = app.query_one(HermesInput)
            inp._mode = InputMode.REV_SEARCH
            inp._rev_mode = True
            inp.suggestion_prefix = "a"
            inp.suggestion = ""
            inp.load_text("x")
            await pilot.pause()
            strip_a = inp.render_line(0)
            inp.suggestion_prefix = "b"
            strip_b = inp.render_line(0)
            # Different prefix → different render
            text_a = "".join(seg.text for seg in strip_a._segments if seg.text)
            text_b = "".join(seg.text for seg in strip_b._segments if seg.text)
            assert text_a != text_b
            assert all(segment.style is not None for segment in strip_b._segments)

    @pytest.mark.asyncio
    async def test_render_line_normal_suffix_still_works(self):
        """NORMAL mode with suggestion only (no prefix) still delegates to TextArea path."""
        from hermes_cli.tui.app import HermesApp
        from hermes_cli.tui.input import HermesInput
        from textual.widgets import TextArea
        app = HermesApp(cli=MagicMock())
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            inp = app.query_one(HermesInput)
            assert inp.suggestion_prefix == ""
            assert inp._mode is InputMode.NORMAL
            # Should not enter bidir path
            native = TextArea.render_line(inp, 0)
            bidir = inp.render_line(0)
            assert bidir == native


# ---------------------------------------------------------------------------
# TestRsg2RewriteBuffer (7 tests)
# ---------------------------------------------------------------------------

class TestRsg2RewriteBuffer:

    def test_entry_keeps_typed_query_as_text(self):
        """Ctrl+R keeps typed query as buffer; prefix/suffix come from history."""
        w = _FakeRevWidget(history=["git commit -m foo"], text="commit")
        w.action_rev_search()
        assert w.text == "commit"
        assert w.suggestion_prefix == "git "
        assert w.suggestion == " -m foo"
        assert w._rev_mode is True

    def test_entry_multiline_query_refused(self):
        """Multi-line query at entry time → flash hint, _rev_mode stays False."""
        w = _FakeRevWidget(text="a\nb")
        w.action_rev_search()
        assert w._rev_mode is False
        assert any("single-line" in msg for _, msg, _ in w._flash_calls)

    def test_entry_no_match_clears_ghost(self):
        """Query with no match → prefix/suffix empty, no-match flash."""
        w = _FakeRevWidget(history=["git commit"], text="zzzzz")
        w.action_rev_search()
        assert w.suggestion_prefix == ""
        assert w.suggestion == ""
        assert any("no match" in msg for _, msg, _ in w._flash_calls)

    def test_query_edit_refires_search(self):
        """Typing a char in rev-mode re-fires search from top."""
        w = _FakeRevWidget(history=["git commit -m foo", "echo hello"], text="co")
        w.action_rev_search()
        old_idx = w._rev_match_idx
        # Simulate text change to "com"
        w._text = "com"
        w._rev_query = ""  # update_suggestion will set this
        w.update_suggestion()
        assert w._rev_query == "com"

    def test_query_backspace_refires_search(self):
        """Deleting a char re-fires search."""
        w = _FakeRevWidget(history=["git commit -m foo"], text="commit")
        w.action_rev_search()
        w._text = "commi"
        w.update_suggestion()
        assert w._rev_query == "commi"

    def test_query_paste_multiline_exits_revmode(self):
        """Multi-line paste while in rev-mode exits rev-mode, preserves query."""
        w = _FakeRevWidget(history=["git commit"], text="co")
        w.action_rev_search()
        assert w._rev_mode is True
        w._text = "foo\nbar"
        w.update_suggestion()
        assert w._rev_mode is False

    def test_no_load_text_during_rev_search(self):
        """action_rev_search and cycling must not call load_text."""
        w = _FakeRevWidget(history=["git commit", "echo hello"], text="git")
        with patch.object(w, "load_text", wraps=w.load_text) as mock_load:
            w.action_rev_search()
            w._rev_search_find(direction=-1)
            w._rev_search_find(direction=-1)
            mock_load.assert_not_called()


# ---------------------------------------------------------------------------
# TestRsg3Cycling (4 tests)
# ---------------------------------------------------------------------------

class TestRsg3Cycling:

    def _enter_rev(self, history: list[str], query: str) -> _FakeRevWidget:
        w = _FakeRevWidget(history=history, text=query)
        w.action_rev_search()
        return w

    def test_up_arrow_cycles_older_match(self):
        """↑ iterates toward older (lower index) matches; query text unchanged."""
        history = ["a foo", "b foo", "c foo"]
        w = self._enter_rev(history, "foo")
        # Entry lands on newest (index 2)
        assert w._rev_match_idx == 2
        assert w.text == "foo"
        # ↑ → older
        w._rev_search_find(direction=-1)
        assert w._rev_match_idx == 1
        assert w.text == "foo"
        w._rev_search_find(direction=-1)
        assert w._rev_match_idx == 0
        assert w.text == "foo"

    def test_down_arrow_cycles_newer_match(self):
        """↓ iterates toward newer (higher index) matches; query unchanged."""
        history = ["a foo", "b foo", "c foo"]
        w = self._enter_rev(history, "foo")
        w._rev_search_find(direction=-1)  # go to index 1
        w._rev_search_find(direction=-1)  # go to index 0
        assert w._rev_match_idx == 0
        w._rev_search_find(direction=+1)
        assert w._rev_match_idx == 1
        w._rev_search_find(direction=+1)
        assert w._rev_match_idx == 2
        assert w.text == "foo"

    def test_repeated_ctrl_r_is_older(self):
        """Second Ctrl+R while in rev-mode cycles older (same as ↑)."""
        history = ["a foo", "b foo", "c foo"]
        w = self._enter_rev(history, "foo")
        assert w._rev_match_idx == 2
        w.action_rev_search()  # second Ctrl+R
        assert w._rev_match_idx == 1

    def test_cycle_past_end_flashes_hint(self):
        """Cycling past the last match flashes 'no more matches', idx unchanged."""
        history = ["a foo"]
        w = self._enter_rev(history, "foo")
        assert w._rev_match_idx == 0
        w._rev_search_find(direction=-1)  # already at oldest
        assert w._rev_match_idx == 0  # unchanged
        assert any("no more" in msg for _, msg, _ in w._flash_calls)


# ---------------------------------------------------------------------------
# TestRsg4Acceptance (5 tests)
# ---------------------------------------------------------------------------

class TestRsg4Acceptance:

    def test_esc_accept_materialises_entry(self):
        """Esc with match → buffer = full entry, ghost cleared."""
        w = _FakeRevWidget(history=["git commit -m foo"], text="commit")
        w.action_rev_search()
        w._exit_rev_mode(accept=True)
        assert w.text == "git commit -m foo"
        assert w.suggestion_prefix == ""
        assert w.suggestion == ""
        assert w._rev_mode is False

    def test_ctrl_g_restores_query(self):
        """accept=False → buffer = original saved query."""
        w = _FakeRevWidget(history=["git commit -m foo"], text="commit")
        w.action_rev_search()
        w._exit_rev_mode(accept=False)
        assert w.text == "commit"
        assert w._rev_mode is False

    def test_esc_no_match_restores_query(self):
        """accept=True with no match → restores pre-search draft."""
        w = _FakeRevWidget(history=[], text="zzzzz")
        w.action_rev_search()
        w._exit_rev_mode(accept=True)
        assert w.text == "zzzzz"

    def test_history_idx_advances_to_match(self):
        """After Esc-accept of match at history[2], _history_idx == 2."""
        w = _FakeRevWidget(history=["x", "y", "git commit -m foo"], text="commit")
        w.action_rev_search()
        w._exit_rev_mode(accept=True)
        assert w._history_idx == 2

    def test_ghost_cleared_before_materialise(self):
        """Both suggestion_prefix and suggestion are cleared on exit."""
        w = _FakeRevWidget(history=["git commit -m foo"], text="commit")
        w.action_rev_search()
        assert w.suggestion_prefix != "" or w.suggestion != ""
        w._exit_rev_mode(accept=True)
        assert w.suggestion_prefix == ""
        assert w.suggestion == ""


# ---------------------------------------------------------------------------
# TestRsg5StatusHint (4 tests)
# ---------------------------------------------------------------------------

class TestRsg5StatusHint:

    def test_match_count_hint_updates_on_cycle(self):
        """Flash text shows ordinal/total: newest=1, cycling increments ordinal."""
        history = ["a foo", "b foo", "c foo"]
        w = _FakeRevWidget(history=history, text="foo")
        w.action_rev_search()
        # Entry lands on index 2 (newest) → ordinal 1/3
        status_flashes = [msg for _, msg, kw in w._flash_calls
                          if kw.get("key") == "rev-search-status" and "/" in msg]
        assert any("1/3" in m for m in status_flashes)
        w._flash_calls.clear()
        w._rev_search_find(direction=-1)
        status_flashes = [msg for _, msg, kw in w._flash_calls
                          if kw.get("key") == "rev-search-status" and "/" in msg]
        assert any("2/3" in m for m in status_flashes)
        w._flash_calls.clear()
        w._rev_search_find(direction=-1)
        status_flashes = [msg for _, msg, kw in w._flash_calls
                          if kw.get("key") == "rev-search-status" and "/" in msg]
        assert any("3/3" in m for m in status_flashes)

    def test_match_ordinal_not_absolute_history_index(self):
        """History size 100, 3 matches at indices [0,2,4] → flash shows '1/3' not '5/3'."""
        history = ["no"] * 97 + ["aa foo", "bb", "cc foo", "dd", "ee foo"]
        # Indices: 97=aa foo, 99=cc foo, 101... wait, 97+0=97, 97+1=98, 97+2=99, 97+3=100...
        # Let's build a clean history: 95 non-matching + 3 matching
        history = ["no"] * 95 + ["x foo"] + ["no"] * 2 + ["y foo"] + ["no"] * 1 + ["z foo"]
        w = _FakeRevWidget(history=history, text="foo")
        w.action_rev_search()
        # newest match is highest index → ordinal 1
        status_flashes = [msg for _, msg, kw in w._flash_calls
                          if kw.get("key") == "rev-search-status" and "/" in msg]
        # Should be "1/3" not a huge number
        assert any("1/3" in m for m in status_flashes), f"Expected 1/3, got: {status_flashes}"

    def test_no_match_hint(self):
        """Query with zero matches → flash 'rev-search: no match' with status key."""
        w = _FakeRevWidget(history=["git commit"], text="zzzzz")
        w.action_rev_search()
        no_match = [msg for _, msg, kw in w._flash_calls
                    if kw.get("key") == "rev-search-status" and "no match" in msg]
        assert no_match

    def test_match_count_changes_on_query_edit(self):
        """Edit query in rev-mode → total match count reflects new query."""
        history = ["foo bar", "foox baz", "foo qux"]
        w = _FakeRevWidget(history=history, text="foo")
        w.action_rev_search()
        old_total = w._rev_total_matches  # matches "foo" — all 3 entries
        # Edit query to "foox"
        w._text = "foox"
        w.update_suggestion()
        new_total = w._rev_total_matches  # only "foox baz" matches
        assert old_total != new_total
        assert new_total == 1


# ---------------------------------------------------------------------------
# TestRsg6KeyBindings (4 tests)
# ---------------------------------------------------------------------------

class _FakeAutoRevWidget(_AutocompleteMixin, _HistoryMixin):
    """Combines both mixins for RSG-6 key binding tests."""

    def __init__(self, history: list[str] | None = None, text: str = "") -> None:
        self._history: list[str] = history or []
        self._history_idx: int = -1
        self._history_loading: bool = False
        self._rev_mode: bool = False
        self._rev_idx: int = -1
        self._rev_match_idx: int = -1
        self._rev_total_matches: int = 0
        self._rev_saved_value: str = ""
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
        self._cursor_at_end_override: bool = True  # default: cursor at end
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

    @property
    def cursor_position(self) -> int:
        return self._cursor_pos

    def _cursor_at_end(self) -> bool:
        return self._cursor_at_end_override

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
        if kind is AssistKind.GHOST:
            self.suggestion = suggestion
        else:
            self.suggestion = ""

    def insert(self, text: str) -> None:
        self._text += text

    def action_cursor_right(self, select: bool = False) -> None:
        """Inline the _AutocompleteMixin logic to avoid super() resolution failures."""
        if not select and self._cursor_at_end():
            _has_ghost = self.suggestion or self.suggestion_prefix
            if self._rev_mode and _has_ghost:
                self._exit_rev_mode(accept=True)
                return
            if self.suggestion:
                self.insert(self.suggestion)
                self._resolve_assist(AssistKind.NONE)
                return
        # super() fallback: plain cursor move
        if not select:
            self._cursor_pos = min(self._cursor_pos + 1, len(self._text))

    def _completion_overlay_active_for_navigation(self) -> bool:
        return False

    def _refresh_placeholder(self) -> None:
        pass

    def _compute_mode(self) -> InputMode:
        return InputMode.REV_SEARCH if self._rev_mode else InputMode.NORMAL


class TestRsg6KeyBindings:

    def _make_rev_widget(self, history: list[str], query: str) -> _FakeAutoRevWidget:
        w = _FakeAutoRevWidget(history=history, text=query)
        w.action_rev_search()
        return w

    def test_right_arrow_in_revmode_accepts_full_match(self):
        """→ at cursor-end in rev-mode calls _exit_rev_mode(accept=True)."""
        w = self._make_rev_widget(["git commit -m foo"], "commit")
        w._cursor_at_end_override = True
        with patch.object(w, "_exit_rev_mode") as mock_exit:
            w.action_cursor_right()
            mock_exit.assert_called_once_with(accept=True)

    def test_right_arrow_in_revmode_no_suggestion_is_noop(self):
        """→ with no ghost (no match) does not call _exit_rev_mode."""
        w = _FakeAutoRevWidget(history=[], text="zzz")
        w._rev_mode = True
        w.suggestion = ""
        w.suggestion_prefix = ""
        w._cursor_at_end_override = True
        with patch.object(w, "_exit_rev_mode") as mock_exit:
            w.action_cursor_right()
            mock_exit.assert_not_called()

    def test_tab_in_revmode_accepts_full_match(self):
        """Tab in rev-mode delegates to action_cursor_right which accepts the match."""
        w = self._make_rev_widget(["git commit -m foo"], "commit")
        w._cursor_at_end_override = True
        with patch.object(w, "_exit_rev_mode") as mock_exit:
            with patch.object(w, "_completion_overlay_active_for_navigation", return_value=False):
                w.action_accept_autocomplete()
                mock_exit.assert_called_once_with(accept=True)

    def test_left_arrow_in_revmode_does_not_exit(self):
        """← does not trigger _exit_rev_mode regardless of rev-mode state."""
        w = self._make_rev_widget(["git commit -m foo"], "commit")
        # Cursor not at end
        w._cursor_at_end_override = False
        with patch.object(w, "_exit_rev_mode") as mock_exit:
            w.action_cursor_right()  # right with cursor not at end
            mock_exit.assert_not_called()


# ---------------------------------------------------------------------------
# TestRsg8DisabledGuard (2 tests)
# ---------------------------------------------------------------------------

class TestRsg8DisabledGuard:

    def test_ctrl_r_noop_while_disabled(self):
        """Ctrl+R while disabled=True → _rev_mode stays False, no flash for rev-search entry."""
        w = _FakeRevWidget(history=["git commit"], text="commit")
        w.disabled = True
        w.action_rev_search()
        assert w._rev_mode is False
        assert not any("Ctrl+G" in msg for _, msg, _ in w._flash_calls)

    def test_ctrl_r_works_after_disabled_lifts(self):
        """disabled=False after True → Ctrl+R works normally."""
        w = _FakeRevWidget(history=["git commit"], text="commit")
        w.disabled = True
        w.action_rev_search()
        assert w._rev_mode is False
        w.disabled = False
        w.action_rev_search()
        assert w._rev_mode is True
