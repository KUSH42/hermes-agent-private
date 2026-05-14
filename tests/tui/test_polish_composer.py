"""Tests for polish/composer fixes (COMP-AUDIT-M1..M12, L1).

Items covered:
  M1  — _compute_mode() runs before _update_autocomplete in on_text_area_changed
  M2  — _completion_overlay_slash_only reads state, not DOM
  M3  — subcommand overlay sets slash_only=False (Up navigates, not dismisses)
  M4  — context_menu dismiss_overlay is idempotent via --visible guard
  M5  — tooltip offset assigned before mount to prevent DOM leak on error
  M8  — PICKER rollback calls _dismiss_skill_picker defensively
  M9  — assist=OVERLAY deferred until first path-search batch
  M10 — path resolution uses .absolute() not .resolve()
  M11 — history rollback on OSError disk-write failure
  M12 — SlashCandidate accept preserves text suffix after cursor
  L1  — ZWJ/ZWNJ survive _sanitize_input_text
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch, PropertyMock

import pytest

from hermes_cli.tui.input._assist import AssistKind
from hermes_cli.tui.input._constants import _sanitize_input_text
from hermes_cli.tui.completion_context import CompletionContext, CompletionTrigger
from hermes_cli.tui.input._path_completion import _PathCompletionMixin
from hermes_cli.tui.path_search import PathCandidate, SlashCandidate, PathSearchProvider


# ---------------------------------------------------------------------------
# M1 — _compute_mode order
# ---------------------------------------------------------------------------

def test_m1_compute_mode_before_update_autocomplete():
    """_mode is already set to correct value when _update_autocomplete is called."""
    import ast, textwrap, pathlib, inspect
    src_path = pathlib.Path(__file__).parents[2] / "hermes_cli/tui/input/widget.py"
    src = src_path.read_text()
    # Find on_text_area_changed and verify _compute_mode assignment comes before
    # _update_autocomplete call within the same method.
    tree = ast.parse(textwrap.dedent(src))

    target_method = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "on_text_area_changed":
            target_method = node
            break
    assert target_method is not None, "on_text_area_changed not found"

    # Find line numbers for key statements
    compute_mode_line = None
    update_autocomplete_line = None
    for child in ast.walk(target_method):
        if isinstance(child, ast.Assign):
            for t in child.targets:
                if isinstance(t, ast.Attribute) and t.attr == "_mode":
                    compute_mode_line = child.lineno
        if isinstance(child, ast.Call):
            func = child.func
            if isinstance(func, ast.Attribute) and func.attr == "_update_autocomplete":
                update_autocomplete_line = child.lineno

    assert compute_mode_line is not None, "_mode assignment not found"
    assert update_autocomplete_line is not None, "_update_autocomplete call not found"
    assert compute_mode_line < update_autocomplete_line, (
        f"_compute_mode ({compute_mode_line}) must precede "
        f"_update_autocomplete ({update_autocomplete_line})"
    )


# ---------------------------------------------------------------------------
# M2/M3 harness — _PathCompletionMixin state-based slash_only
# ---------------------------------------------------------------------------

class _OverlayMixin(_PathCompletionMixin):
    """Minimal host for overlay-visibility tests."""

    def __init__(self) -> None:
        self._raw_candidates: list = []
        self._path_debounce_timer = None
        self._path_search_token: int = 0
        self._current_batch_key: str = ""
        self._current_search_cwd = None
        self._current_trigger = CompletionTrigger(CompletionContext.PATH_REF, "", 0)
        self.assist = AssistKind.NONE
        self._overlay_commands_only: bool = False
        self._path_overlay_pending: bool = False
        self.screen = MagicMock()
        self._clist_mock = MagicMock()
        self._clist_mock.items = ()
        self._clist_mock.current_query = ""
        from textual.css.query import NoMatches
        self._overlay_mock = MagicMock()
        self._overlay_mock.has_class = lambda cls: False

        def _query_one(widget_type, *a, **kw):
            from hermes_cli.tui.completion_overlay import CompletionOverlay
            from hermes_cli.tui.completion_list import VirtualCompletionList
            if widget_type is CompletionOverlay:
                return self._overlay_mock
            return self._clist_mock
        self.screen.query_one.side_effect = _query_one
        self.app = MagicMock()

    def set_timer(self, delay, callback, **kw):
        return MagicMock()

    def _set_searching(self, value):
        pass

    def _push_to_list(self, candidates):
        pass

    def _resolve_assist(self, kind, *a, **kw):
        self.assist = kind


def test_m2_slash_only_reads_state_not_dom():
    """_completion_overlay_slash_only uses _overlay_commands_only state variable."""
    host = _OverlayMixin()
    # With assist=OVERLAY and commands_only=True → slash_only is True
    host.assist = AssistKind.OVERLAY
    host._overlay_commands_only = True
    assert host._completion_overlay_slash_only() is True

    # Commands only False → slash_only is False even with OVERLAY
    host._overlay_commands_only = False
    assert host._completion_overlay_slash_only() is False

    # Not in OVERLAY state → slash_only is always False regardless of flag
    host.assist = AssistKind.NONE
    host._overlay_commands_only = True
    assert host._completion_overlay_slash_only() is False


def test_m3_subcommand_does_not_set_commands_only():
    """_show_subcommand_completions sets slash_only=False so Up navigates."""
    from hermes_cli.tui.input._history import _HistoryMixin, _apply_assist_for_tests
    from hermes_cli.tui.path_search import SlashCandidate

    host = _OverlayMixin()
    host._slash_subcommands = {"/caveman": ["tui", "repo"]}
    host._slash_subcommand_descriptions = {}

    # Attach _HistoryMixin methods manually (they're mixed into HermesInput)
    import types
    from hermes_cli.tui.input._history import _HistoryMixin
    host._show_subcommand_completions = types.MethodType(
        _HistoryMixin._show_subcommand_completions, host
    )
    host._apply_assist = types.MethodType(
        lambda self, kind: _apply_assist_for_tests(self, kind), host
    )
    host._push_to_list = MagicMock()
    host._set_overlay_mode_calls: list = []
    original_set_overlay_mode = host._set_overlay_mode
    def track_set_overlay_mode(*, slash_only: bool) -> None:
        host._set_overlay_mode_calls.append(slash_only)
        host._overlay_commands_only = slash_only
    host._set_overlay_mode = track_set_overlay_mode  # type: ignore[method-assign]

    host._show_subcommand_completions("caveman", "")

    # Must have been called with slash_only=False for subcommand completions
    assert host._set_overlay_mode_calls, "_set_overlay_mode was not called"
    assert host._set_overlay_mode_calls[-1] is False, (
        "subcommand completions should set slash_only=False; got "
        f"{host._set_overlay_mode_calls[-1]}"
    )


def test_m3_slash_completions_set_commands_only():
    """_show_slash_completions (via _autocomplete) sets slash_only=True."""
    # Verify via direct _set_overlay_mode call in _autocomplete.py
    from hermes_cli.tui.input._autocomplete import _AutocompleteMixin
    import types

    host = _OverlayMixin()
    host._current_trigger = CompletionTrigger(CompletionContext.SLASH_COMMAND, "", 1)
    host._slash_commands = ["review", "tui"]
    host._skills = []
    host._suppress_autocomplete_once = False

    captured_slash_only: list = []
    def track_set_overlay_mode(*, slash_only: bool) -> None:
        captured_slash_only.append(slash_only)
        host._overlay_commands_only = slash_only
    host._set_overlay_mode = track_set_overlay_mode  # type: ignore[method-assign]
    host._push_to_list = MagicMock()

    # _show_slash_completions is defined on _AutocompleteMixin
    _show_slash_completions = _AutocompleteMixin._show_slash_completions
    _show_slash_completions(host, fragment="")  # type: ignore[arg-type]

    if captured_slash_only:
        # If overlay was shown (non-empty candidates), it must have been commands-only
        assert captured_slash_only[-1] is True


# ---------------------------------------------------------------------------
# M4 — ContextMenu dismiss_overlay idempotency
# ---------------------------------------------------------------------------

def test_m4_context_menu_dismiss_idempotent():
    """dismiss_overlay is a no-op when --visible is not set."""
    from hermes_cli.tui.context_menu import ContextMenu

    # Use an AST check: verify has_class("--visible") guard precedes remove_class
    import ast, pathlib
    src_path = pathlib.Path(__file__).parents[2] / "hermes_cli/tui/context_menu.py"
    src = src_path.read_text()
    tree = ast.parse(src)

    dismiss_fn = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "dismiss_overlay":
            dismiss_fn = node
            break
    assert dismiss_fn is not None, "dismiss_overlay not found"

    # Skip docstring (Expr node); find first executable statement
    body = dismiss_fn.body
    first_stmt = body[0]
    if isinstance(first_stmt, ast.Expr) and isinstance(first_stmt.value, ast.Constant):
        # docstring — skip to next statement
        body = body[1:]
        first_stmt = body[0] if body else None
    assert first_stmt is not None, "dismiss_overlay body is empty after docstring"
    assert isinstance(first_stmt, ast.If), (
        "dismiss_overlay must start with an if-guard, "
        f"got {type(first_stmt).__name__}"
    )
    test = first_stmt.test
    # The guard is: not self.has_class("--visible")  or has_class variant
    # We just need to see has_class referenced in the first if-statement
    guard_src = ast.unparse(first_stmt.test)
    assert "has_class" in guard_src, (
        f"First if-guard must reference has_class; got: {guard_src!r}"
    )
    # Verify the guard short-circuits (body has `return`)
    assert any(isinstance(n, ast.Return) for n in ast.walk(first_stmt)), (
        "Guard if-block must contain a return statement"
    )


# ---------------------------------------------------------------------------
# M5 — tooltip offset before mount
# ---------------------------------------------------------------------------

def test_m5_tooltip_offset_assigned_before_mount():
    """Tooltip widget has offset set before mount() is called."""
    import ast, textwrap, pathlib
    src_path = pathlib.Path(__file__).parents[2] / "hermes_cli/tui/tooltip.py"
    src = src_path.read_text()
    tree = ast.parse(src)

    show_fn = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "_show_tooltip":
            show_fn = node
            break
    assert show_fn is not None

    # Find line numbers of offset assignment and mount call
    offset_line = None
    mount_line = None
    for child in ast.walk(show_fn):
        if isinstance(child, ast.Assign):
            for t in child.targets:
                if (isinstance(t, ast.Attribute) and t.attr == "offset"
                        and isinstance(t.value, ast.Attribute) and t.value.attr == "styles"):
                    offset_line = child.lineno
        if isinstance(child, ast.Call):
            func = child.func
            if isinstance(func, ast.Attribute) and func.attr == "mount":
                mount_line = child.lineno

    assert offset_line is not None, "t.styles.offset assignment not found"
    assert mount_line is not None, "screen.mount call not found"
    assert offset_line < mount_line, (
        f"offset assignment (line {offset_line}) must precede mount (line {mount_line})"
    )


# ---------------------------------------------------------------------------
# M8 — PICKER rollback calls _dismiss_skill_picker
# ---------------------------------------------------------------------------

def test_m8_picker_rollback_calls_dismiss():
    """_resolve_assist PICKER rollback calls _dismiss_skill_picker before NONE."""
    from hermes_cli.tui.input._assist import AssistKind
    from hermes_cli.tui.input.widget import HermesInput

    import ast, textwrap, pathlib
    src_path = pathlib.Path(__file__).parents[2] / "hermes_cli/tui/input/widget.py"
    src = src_path.read_text()
    tree = ast.parse(src)

    resolve_fn = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "_resolve_assist":
            resolve_fn = node
            break
    assert resolve_fn is not None, "_resolve_assist not found"

    # Find the `if not opened:` block and look for _dismiss_skill_picker call within it
    found_dismiss_in_rollback = False
    for node in ast.walk(resolve_fn):
        if isinstance(node, ast.If):
            # Look for `not opened` test
            test = node.test
            if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
                operand = test.operand
                if isinstance(operand, ast.Name) and operand.id == "opened":
                    # Check body for _dismiss_skill_picker call
                    for child in ast.walk(ast.Module(body=node.body, type_ignores=[])):
                        if isinstance(child, ast.Call):
                            func = child.func
                            if isinstance(func, ast.Attribute) and func.attr == "_dismiss_skill_picker":
                                found_dismiss_in_rollback = True
                                break
    assert found_dismiss_in_rollback, (
        "_dismiss_skill_picker must be called in the 'if not opened' rollback branch"
    )


# ---------------------------------------------------------------------------
# M9 — assist=OVERLAY deferred until first batch
# ---------------------------------------------------------------------------

class _DeferOverlayMixin(_PathCompletionMixin):
    """Harness for M9 deferred assist transition test."""

    def __init__(self) -> None:
        self._raw_candidates: list = []
        self._path_debounce_timer = None
        self._path_search_token: int = 0
        self._current_batch_key: str = "test_key"
        self._current_search_cwd = None
        self._path_overlay_pending: bool = False
        self._overlay_commands_only: bool = False
        self._current_trigger = CompletionTrigger(CompletionContext.PATH_REF, "src", 1)
        self.assist = AssistKind.NONE
        self.screen = MagicMock()
        self._clist_mock = MagicMock()
        self._clist_mock.items = ()
        self._clist_mock.current_query = ""
        self.screen.query_one.return_value = self._clist_mock
        self.app = MagicMock()
        self._resolve_assist_calls: list = []

    def set_timer(self, delay, callback, **kw):
        return MagicMock()

    def _set_overlay_mode(self, *, slash_only: bool) -> None:
        self._overlay_commands_only = slash_only

    def _set_searching(self, value: bool) -> None:
        pass

    def _push_to_list(self, candidates: list) -> None:
        pass

    def _resolve_assist(self, kind, *a, **kw) -> None:
        self._resolve_assist_calls.append(kind)
        self.assist = kind

    def _resolve_path_search_request(self, cwd=None):
        from hermes_cli.tui.input._path_completion import _PathSearchRequest
        return _PathSearchRequest("src", "src", Path("/proj"), "")


def test_m9_assist_overlay_not_set_before_first_batch():
    """_show_path_completions does NOT immediately call _resolve_assist(OVERLAY)."""
    host = _DeferOverlayMixin()
    host._show_path_completions("src")

    # assist must remain NONE until a batch arrives
    overlay_calls = [c for c in host._resolve_assist_calls if c is AssistKind.OVERLAY]
    assert not overlay_calls, (
        "_resolve_assist(OVERLAY) must not be called before first batch; "
        f"got calls: {host._resolve_assist_calls}"
    )
    assert host._path_overlay_pending is True


def test_m9_assist_overlay_set_on_first_batch():
    """First path-search batch promotes assist=OVERLAY."""
    from hermes_cli.tui.path_search import PathCandidate, PathSearchProvider

    host = _DeferOverlayMixin()
    host._show_path_completions("src")
    assert host._path_overlay_pending is True

    # Simulate a batch message arriving
    batch_msg = MagicMock(spec=PathSearchProvider.Batch)
    batch_msg.query = "test_key"
    batch_msg.batch = [PathCandidate(display="src/main.py", insert_text="src/main.py")]
    batch_msg.final = False

    # fuzzy_rank is imported inline in on_path_search_provider_batch;
    # patch via hermes_cli.tui.fuzzy.fuzzy_rank so the local import picks it up
    with patch("hermes_cli.tui.fuzzy.fuzzy_rank", return_value=batch_msg.batch):
        host.on_path_search_provider_batch(batch_msg)

    overlay_calls = [c for c in host._resolve_assist_calls if c is AssistKind.OVERLAY]
    assert overlay_calls, "_resolve_assist(OVERLAY) should be called on first batch"
    assert host._path_overlay_pending is False


def test_m9_pending_cleared_on_hide():
    """_hide_completion_overlay resets _path_overlay_pending."""
    host = _DeferOverlayMixin()
    host._path_overlay_pending = True
    host._hide_completion_overlay()
    assert host._path_overlay_pending is False


# ---------------------------------------------------------------------------
# M10 — .absolute() instead of .resolve()
# ---------------------------------------------------------------------------

def test_m10_path_resolution_uses_absolute_not_resolve():
    """_resolve_path_search_request uses .absolute() not .resolve()."""
    import ast, pathlib, textwrap
    src_path = pathlib.Path(__file__).parents[2] / "hermes_cli/tui/input/_path_completion.py"
    src = src_path.read_text()

    # Confirm .resolve(strict=False) is not used in the dir_part computation
    assert "resolve(strict=False)" not in src, (
        "resolve(strict=False) must not appear in _path_completion.py; "
        "use .absolute() to avoid symlink escape"
    )

    # Confirm .absolute() is used
    assert ".absolute()" in src, ".absolute() must be used for path base computation"


# ---------------------------------------------------------------------------
# M11 — history rollback on OSError
# ---------------------------------------------------------------------------

def test_m11_history_rollback_on_oserror():
    """In-memory history is rolled back when disk write fails."""
    from hermes_cli.tui.input._history import _HistoryMixin
    import types

    class _HistHost:
        _history: list = []
        _write_fail_warned: bool = False
        def _on_history_write_error(self, exc): pass
        def feedback(self): pass

    host = _HistHost()
    host._history = ["old_entry"]
    host._save_to_history = types.MethodType(_HistoryMixin._save_to_history, host)  # type: ignore[arg-type]

    with patch("hermes_cli.tui.input._history.os.replace", side_effect=OSError("disk full")):
        with patch("hermes_cli.tui.input._history._HISTORY_FILE") as mock_hf:
            mock_hf.parent.mkdir = MagicMock()
            mock_hf.parent.__truediv__ = MagicMock()
            host._save_to_history("new_entry")

    # In-memory state must be unchanged (rolled back)
    assert host._history == ["old_entry"], (
        f"History should roll back to ['old_entry'] on OSError; got {host._history}"
    )


def test_m11_history_rollback_restores_promoted_entry():
    """Promoted (deduped) entry is restored to original position on disk failure."""
    from hermes_cli.tui.input._history import _HistoryMixin
    import types

    class _HistHost:
        _history: list = []
        _write_fail_warned: bool = False
        def _on_history_write_error(self, exc): pass

    host = _HistHost()
    host._history = ["a", "b", "c"]
    host._save_to_history = types.MethodType(_HistoryMixin._save_to_history, host)  # type: ignore[arg-type]

    with patch("hermes_cli.tui.input._history.os.replace", side_effect=OSError("disk full")):
        with patch("hermes_cli.tui.input._history._HISTORY_FILE") as mock_hf:
            mock_hf.parent.mkdir = MagicMock()
            host._save_to_history("b")  # "b" is already in history at index 1

    # "b" must be restored to its original position
    assert host._history == ["a", "b", "c"], (
        f"Promoted entry 'b' should be restored to original position; got {host._history}"
    )


# ---------------------------------------------------------------------------
# M12 — SlashCandidate accept preserves suffix
# ---------------------------------------------------------------------------

class _AcceptHost:
    """Minimal host for action_accept_autocomplete tests."""

    def __init__(self, value: str, cursor_pos: int, assist: AssistKind = AssistKind.OVERLAY) -> None:
        self.value = value
        self.cursor_position = cursor_pos
        self.assist = assist
        self._last_set_value: str | None = None
        self._last_cursor: int | None = None
        self._resolve_assist_calls: list = []
        self._current_trigger = CompletionTrigger(CompletionContext.SLASH_COMMAND, "", 1)
        self.screen = MagicMock()
        self._clist_mock = MagicMock()
        self._clist_mock.items = ()
        self._clist_mock.highlighted = 0
        self.screen.query_one.return_value = self._clist_mock

    def _completion_overlay_visible(self):
        return self.assist is AssistKind.OVERLAY

    def _resolve_assist(self, kind, *a, **kw):
        self._resolve_assist_calls.append(kind)

    def action_cursor_right(self):
        pass


def test_m12_accept_slash_preserves_suffix():
    """Accepting a slash completion preserves text after the cursor."""
    from hermes_cli.tui.input._autocomplete import _AutocompleteMixin
    import types

    host = _AcceptHost("/rev suffix_after_cursor", cursor_pos=4, assist=AssistKind.OVERLAY)
    host._current_trigger = CompletionTrigger(CompletionContext.SLASH_COMMAND, "rev", 1)

    candidate = SlashCandidate(display="review", command="/review", description="")
    host._clist_mock.items = (candidate,)
    host._clist_mock.highlighted = 0

    new_value_captured: list = []
    new_cursor_captured: list = []

    def set_value(v): new_value_captured.append(v)
    def set_cursor(c): new_cursor_captured.append(c)

    # Patch property assignment
    host.__class__ = type("_AcceptHostDyn", (_AcceptHost,), {})
    type(host).value = property(fget=lambda s: s._val, fset=lambda s, v: (setattr(s, "_val", v), new_value_captured.append(v)))
    type(host).cursor_position = property(fget=lambda s: s._cur, fset=lambda s, c: (setattr(s, "_cur", c), new_cursor_captured.append(c)))
    host._val = "/rev suffix_after_cursor"
    host._cur = 4

    _action_accept = _AutocompleteMixin.action_accept_autocomplete
    _action_accept(host)  # type: ignore[arg-type]

    assert new_value_captured, "value was not set"
    result = new_value_captured[-1]
    # After accepting "/review", the suffix " suffix_after_cursor" should be preserved
    assert result == "/review suffix_after_cursor", (
        f"Expected '/review suffix_after_cursor', got {result!r}"
    )


def test_m12_accept_slash_no_suffix_adds_space():
    """Accepting a slash completion with cursor at end adds trailing space."""
    from hermes_cli.tui.input._autocomplete import _AutocompleteMixin

    host = _AcceptHost("/rev", cursor_pos=4, assist=AssistKind.OVERLAY)
    host._current_trigger = CompletionTrigger(CompletionContext.SLASH_COMMAND, "rev", 1)

    candidate = SlashCandidate(display="review", command="/review", description="")
    host._clist_mock.items = (candidate,)
    host._clist_mock.highlighted = 0

    new_value_captured: list = []
    host.__class__ = type("_AcceptHostDyn2", (_AcceptHost,), {})
    type(host).value = property(fget=lambda s: s._val, fset=lambda s, v: (setattr(s, "_val", v), new_value_captured.append(v)))
    type(host).cursor_position = property(fget=lambda s: s._cur, fset=lambda s, c: setattr(s, "_cur", c))
    host._val = "/rev"
    host._cur = 4

    _AutocompleteMixin.action_accept_autocomplete(host)  # type: ignore[arg-type]

    assert new_value_captured
    result = new_value_captured[-1]
    assert result == "/review ", f"Expected '/review ' (trailing space), got {result!r}"


# ---------------------------------------------------------------------------
# L1 — ZWJ/ZWNJ survive sanitize
# ---------------------------------------------------------------------------

def test_l1_zwj_survives_sanitize():
    """ZWJ (U+200D) is preserved by _sanitize_input_text."""
    zwj = "‍"
    text = f"👨{zwj}💻"  # man technologist compound emoji
    result = _sanitize_input_text(text)
    assert zwj in result, f"ZWJ must survive sanitization; got {result!r}"


def test_l1_zwnj_survives_sanitize():
    """ZWNJ (U+200C) is preserved by _sanitize_input_text."""
    zwnj = "‌"
    text = f"text{zwnj}more"
    result = _sanitize_input_text(text)
    assert zwnj in result, f"ZWNJ must survive sanitization; got {result!r}"


def test_l1_other_cf_still_stripped():
    """Other Cf characters (e.g. U+200B zero-width space) are still stripped."""
    zwsp = "​"  # zero-width space — Cf but not ZWJ/ZWNJ
    text = f"hello{zwsp}world"
    result = _sanitize_input_text(text)
    assert zwsp not in result, f"U+200B should be stripped; got {result!r}"


def test_l1_control_chars_still_stripped():
    """Non-whitelisted control characters are still stripped."""
    result = _sanitize_input_text("hello\x01world")
    assert "\x01" not in result


def test_l1_newline_preserved():
    """Newline (\\n) is preserved through sanitization."""
    result = _sanitize_input_text("line1\nline2")
    assert result == "line1\nline2"
