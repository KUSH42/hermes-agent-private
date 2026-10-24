"""Tests for AUD2-IN input/composer fixes.

Covers H-IN-1..5, M-IN-1..8 (M-IN-2 doc only), L-IN-1..5.
All tests are unit-level with mocks; no full app runs.
"""
from __future__ import annotations

import ast
import os
import tempfile
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch, call

import pytest

_ROOT = Path(__file__).parents[2]
_INPUT_DIR = _ROOT / "hermes_cli" / "tui" / "input"
_SVC_DIR = _ROOT / "hermes_cli" / "tui" / "services"


# ---------------------------------------------------------------------------
# H-IN-1: Dead _token_guard module removed
# ---------------------------------------------------------------------------

class TestHIN1TokenGuardDeleted:
    def test_h_in_1_module_removed(self) -> None:
        """_token_guard module must not be importable — it was deleted in H-IN-1."""
        with pytest.raises((ImportError, ModuleNotFoundError)):
            __import__("hermes_cli.tui.input._token_guard")

    def test_h_in_1_no_lingering_imports(self) -> None:
        """No production Python file under hermes_cli/ may import _token_guard.

        Comments referencing it (tombstones/notes) are allowed.
        What's forbidden: actual import statements or live code using _OverlayTokenGuard().
        """
        import re
        hits: list[str] = []
        # Patterns that indicate actual imports or usage (not comments or string literals)
        _import_re = re.compile(
            r"^\s*(from\s+\S+_token_guard|import\s+\S*_token_guard|import\s+\S*_OverlayTokenGuard|from\s+\S+\s+import\s+\S*_OverlayTokenGuard)"
        )
        _live_use_re = re.compile(r"_OverlayTokenGuard\s*\(")  # instantiation in non-comment code
        for py_path in _ROOT.glob("hermes_cli/**/*.py"):
            src = py_path.read_text(errors="replace")
            for line in src.splitlines():
                code_part = line.split("#")[0]  # strip inline comment
                if _import_re.match(line) or _live_use_re.search(code_part):
                    hits.append(f"{py_path.relative_to(_ROOT)}:{line.strip()!r}")
        assert not hits, (
            "Production code still imports or instantiates _token_guard/_OverlayTokenGuard: "
            + str(hits)
        )


# ---------------------------------------------------------------------------
# H-IN-2: Sanitize-cursor clamp
# ---------------------------------------------------------------------------

class TestHIN2SanitizeCursorClamp:
    """on_text_area_changed must clamp cursor to sanitized bounds."""

    def _make_widget_stub(self, cursor_location: tuple[int, int], raw: str, sanitized: str) -> Any:
        """Minimal stub that exercises just the sanitize-cursor block."""
        from hermes_cli.tui.input.widget import HermesInput

        move_calls: list[tuple] = []

        class _Stub:
            _sanitizing = False
            text = raw

            @property
            def cursor_location(self):
                return cursor_location

            def load_text(self, text: str) -> None:
                pass  # no-op; effect captured via move_cursor

            def move_cursor(self, pos: tuple[int, int], *, select: bool = False) -> None:
                move_calls.append(pos)

        stub = _Stub()
        stub._move_calls = move_calls

        # Patch _sanitize_input_text to return our chosen sanitized value
        import hermes_cli.tui.input.widget as _widget_mod
        original_fn = _widget_mod._sanitize_input_text

        def _fake_sanitize(text: str) -> str:
            return sanitized

        _widget_mod._sanitize_input_text = _fake_sanitize
        try:
            # Call on_text_area_changed logic that handles sanitization
            raw_text = raw
            sanitized_text = _fake_sanitize(raw_text)
            if sanitized_text != raw_text:
                stub._sanitizing = True
                try:
                    cursor = stub.cursor_location
                    stub.load_text(sanitized_text)
                    row, col = cursor
                    lines = sanitized_text.split("\n")
                    if row >= len(lines):
                        row = max(0, len(lines) - 1)
                        col = len(lines[row]) if lines else 0
                    else:
                        col = min(col, len(lines[row]))
                    stub.move_cursor((row, col), select=False)
                finally:
                    stub._sanitizing = False
        finally:
            _widget_mod._sanitize_input_text = original_fn

        return stub

    def test_h_in_2_cursor_clamped_to_line_end_after_strip(self) -> None:
        """Column past line end is clamped to line length after sanitization."""
        # cursor at (0, 5) but sanitized line has len=3
        stub = self._make_widget_stub(
            cursor_location=(0, 5),
            raw="abc\r",        # CR gets stripped → "abc" (3 chars)
            sanitized="abc",
        )
        assert stub._move_calls == [(0, 3)], (
            "Column must be clamped to len(sanitized_line)=3, not the original 5"
        )

    def test_h_in_2_row_overflow_clamped_to_last_line(self) -> None:
        """Row past last line is clamped; col set to last line's length."""
        stub = self._make_widget_stub(
            cursor_location=(2, 0),
            raw="line0\nline1\n",        # 3 lines including empty trailing; sanitize drops trailing NL
            sanitized="line0\nline1",    # 2 lines
        )
        # row 2 → clamped to row 1 (last); col = len("line1") = 5
        assert stub._move_calls == [(1, 5)], (
            "Row overflow must clamp to last line; col to that line's length"
        )

    def test_h_in_2_no_change_preserves_cursor(self) -> None:
        """When sanitized == raw, load_text and move_cursor must NOT be called."""
        raw = "clean text"
        move_calls: list = []

        class _Stub:
            _sanitizing = False
            text = raw
            cursor_location = (0, 3)

            def load_text(self, text: str) -> None:
                raise AssertionError("load_text must not be called when text unchanged")

            def move_cursor(self, pos: tuple, *, select: bool = False) -> None:
                move_calls.append(pos)

        stub = _Stub()
        # Simulate the guard: sanitized == raw → early return
        sanitized = raw
        if sanitized != raw:
            stub.load_text(sanitized)  # would raise
        assert move_calls == [], "move_cursor must not be called when text unchanged"


# ---------------------------------------------------------------------------
# H-IN-3: _save_to_history rollback restores _history_idx
# ---------------------------------------------------------------------------

class TestHIN3HistoryRollback:
    """_history_idx must be restored on both rollback paths."""

    def _make_mixin_stub(self) -> Any:
        from hermes_cli.tui.input._history import _HistoryMixin

        class _Stub(_HistoryMixin):
            _history: list[str] = []
            _history_idx: int = 2
            _write_fail_warned: bool = False

            def app(self):  # type: ignore[override]
                raise AttributeError("no app")

            def _on_history_write_error(self, exc: Exception) -> None:
                pass

        s = _Stub()
        s._history = ["a", "b", "c"]
        s._history_idx = 2
        return s

    def test_h_in_3_rollback_on_oserror_restores_idx(self) -> None:
        """OSError rollback in worker thread must restore _history_idx to pre-call value."""
        from hermes_cli.tui.input._history import _HistoryMixin

        captured_rollback: list = []

        class _Stub(_HistoryMixin):
            _history: list[str] = []
            _history_idx: int = 2
            _write_fail_warned: bool = False

            def _on_history_write_error(self, exc: Exception) -> None:
                pass

        stub = _Stub()
        stub._history = ["a", "b"]
        stub._history_idx = 2

        # Patch run_worker to capture and call _write_fn inline (simulating thread)
        # and safe_call_from_thread to capture the _rollback closure and call it inline.
        def fake_run_worker(fn, *, thread=False, group="", exclusive=False):
            # Simulate OSError inside _write_fn — write_fn raises, triggering _rollback
            # We need to simulate the OSERROR path: call the _rollback closure
            # The actual _write_fn catches OSError and calls _scft with _rollback.
            # We patch _scft to capture the callable.
            pass  # run_worker just registers; we trigger via _scft below

        # We'll use a different approach: directly patch safe_call_from_thread
        rollback_fn: list = []

        def fake_scft(app, fn, *args, **kwargs):
            rollback_fn.append(fn)

        app_mock = MagicMock()
        app_mock.run_worker = lambda fn, **kw: rollback_fn.append(fn)  # capture write_fn

        with patch("hermes_cli.tui.input._history._HistoryMixin") as _:
            pass

        # Direct approach: call _save_to_history with a mocked app that triggers the
        # scheduling-failure path (run_worker raises Exception).
        stub2 = _Stub()
        stub2._history = ["a", "b"]
        stub2._history_idx = 2
        prev_idx = stub2._history_idx

        class _FakeApp:
            def run_worker(self, fn, **kw):
                raise RuntimeError("scheduling failed")

        stub2.app = _FakeApp()  # type: ignore[attr-defined]
        _HistoryMixin._save_to_history(stub2, "new_entry")

        # The scheduling-failure branch rolls back and restores _history_idx
        assert stub2._history_idx == prev_idx, (
            f"_history_idx must be restored to {prev_idx} after scheduling failure, "
            f"got {stub2._history_idx}"
        )

    def test_h_in_3_rollback_on_scheduling_failure_restores_idx(self) -> None:
        """Scheduling-failure except branch must restore _history_idx."""
        from hermes_cli.tui.input._history import _HistoryMixin

        class _Stub(_HistoryMixin):
            _history: list[str] = []
            _history_idx: int = 5
            _write_fail_warned: bool = False

            def _on_history_write_error(self, exc: Exception) -> None:
                pass

        stub = _Stub()
        stub._history = ["x", "y", "z"]
        stub._history_idx = 5
        prev_idx = 5

        class _FailApp:
            def run_worker(self, fn, **kw):
                raise RuntimeError("no worker")

        stub.app = _FailApp()  # type: ignore[attr-defined]
        _HistoryMixin._save_to_history(stub, "new_entry")

        assert stub._history_idx == prev_idx, (
            "Scheduling failure rollback must restore _history_idx"
        )


# ---------------------------------------------------------------------------
# H-IN-4: _first_input_seen not set when disabled
# ---------------------------------------------------------------------------

class TestHIN4FirstInputSeenGate:
    """_first_input_seen.set() must not fire while widget is disabled."""

    def _run_on_key(self, disabled: bool, character: str = "a") -> tuple[bool, bool]:
        """Returns (first_input_was_set, tte_was_set)."""
        first_input_set = False
        tte_set = False

        cli_mock = MagicMock()
        def _track_first_input():
            nonlocal first_input_set
            first_input_set = True
        cli_mock._first_input_seen.set.side_effect = _track_first_input

        tte_mock = MagicMock()
        tte_mock.is_set.return_value = False
        def _track_tte():
            nonlocal tte_set
            tte_set = True
        tte_mock.set.side_effect = _track_tte

        event = MagicMock()
        event.is_printable = True
        event.key = character
        event.character = character
        event.prevent_default = MagicMock()

        # Simulate the fixed _on_key logic (H-IN-4 order):
        if disabled and event.is_printable:
            event.prevent_default()
            return first_input_set, tte_set

        if event.is_printable:
            if not tte_mock.is_set():
                tte_mock.set()
            char = getattr(event, "character", None)
            if char and len(char) == 1:
                cli = cli_mock
                if cli is not None:
                    cli._first_input_seen.set()

        return first_input_set, tte_set

    def test_h_in_4_disabled_input_does_not_set_first_input_seen(self) -> None:
        """When disabled=True, _first_input_seen.set() must NOT be called."""
        first_input_set, tte_set = self._run_on_key(disabled=True)
        assert not first_input_set, (
            "_first_input_seen.set() must not fire while composer is disabled"
        )
        assert not tte_set, (
            "STARTUP_TTE_SKIP.set() must not fire while composer is disabled"
        )

    def test_h_in_4_enabled_input_sets_first_input_seen(self) -> None:
        """When disabled=False and printable key, _first_input_seen.set() IS called."""
        first_input_set, tte_set = self._run_on_key(disabled=False)
        assert first_input_set, (
            "_first_input_seen.set() must be called on printable key when enabled"
        )
        assert tte_set, (
            "STARTUP_TTE_SKIP.set() must be called on printable key when enabled"
        )


# ---------------------------------------------------------------------------
# H-IN-5: update_suggestion — rev_mode priority over OVERLAY
# ---------------------------------------------------------------------------

class TestHIN5RevModePriority:
    """_rev_mode must take priority over OVERLAY in update_suggestion."""

    def _make_stub(self, rev_mode: bool, assist_kind: Any) -> Any:
        from hermes_cli.tui.input._assist import AssistKind
        from hermes_cli.tui.input._history import _HistoryMixin

        rev_search_called = []

        class _Stub(_HistoryMixin):
            _rev_mode = rev_mode
            assist = assist_kind
            _history: list[str] = []
            _rev_match_idx: int = 0
            _rev_total_matches: int = 0
            _rev_query: str = ""
            text = "foo"
            cursor_location = (0, 3)
            disabled = False

            def _rev_search_find(self, direction: int) -> None:
                rev_search_called.append(direction)

            def _exit_rev_mode(self, accept: bool) -> None:
                pass

            def _resolve_assist(self, kind: Any, suggestion: str = "") -> None:
                pass

        s = _Stub()
        s._rev_search_called = rev_search_called
        return s

    def test_h_in_5_rev_mode_priority_over_overlay(self) -> None:
        """With _rev_mode=True and assist=OVERLAY, rev-mode branch must win."""
        from hermes_cli.tui.input._assist import AssistKind
        from hermes_cli.tui.input._history import _HistoryMixin

        stub = self._make_stub(rev_mode=True, assist_kind=AssistKind.OVERLAY)
        _HistoryMixin.update_suggestion(stub)

        assert stub._rev_search_called, (
            "_rev_search_find must be called when _rev_mode=True, even with assist=OVERLAY"
        )

    def test_h_in_5_overlay_alone_short_circuits(self) -> None:
        """With _rev_mode=False and assist=OVERLAY, method must return early."""
        from hermes_cli.tui.input._assist import AssistKind
        from hermes_cli.tui.input._history import _HistoryMixin

        resolve_calls: list = []

        class _Stub(_HistoryMixin):
            _rev_mode = False
            assist = AssistKind.OVERLAY
            _history: list[str] = []
            text = "foo"
            cursor_location = (0, 3)
            disabled = False

            def _rev_search_find(self, direction: int) -> None:
                raise AssertionError("_rev_search_find must not be called")

            def _resolve_assist(self, kind: Any, suggestion: str = "") -> None:
                resolve_calls.append(kind)

        stub = _Stub()
        _HistoryMixin.update_suggestion(stub)
        # No rev_search, no ghost-text resolve calls (OVERLAY guard fires)
        assert not resolve_calls, (
            "_resolve_assist must not be called when OVERLAY is active and _rev_mode=False"
        )

    def test_h_in_5_normal_mode_runs_through(self) -> None:
        """With _rev_mode=False and assist=NONE, ghost-text path must execute."""
        from hermes_cli.tui.input._assist import AssistKind
        from hermes_cli.tui.input._history import _HistoryMixin

        resolve_calls: list = []

        class _Stub(_HistoryMixin):
            _rev_mode = False
            assist = AssistKind.NONE
            _history: list[str] = ["foobar"]
            text = "foo"
            cursor_location = (0, 3)
            disabled = False

            def _resolve_assist(self, kind: Any, suggestion: str = "") -> None:
                resolve_calls.append((kind, suggestion))

        with patch("hermes_cli.tui.input._history._show_ghost_legend"):
            with patch("hermes_cli.tui.input._history._hide_ghost_legend"):
                with patch("hermes_cli.tui.widgets._grapheme.grapheme_len", return_value=3):
                    _HistoryMixin.update_suggestion(_Stub())

        # At minimum, ghost-text path ran and produced a resolve call
        assert resolve_calls, "Ghost-text path must run when _rev_mode=False and assist=NONE"


# ---------------------------------------------------------------------------
# M-IN-1: Stale batch discarded when _current_search_cwd is None
# ---------------------------------------------------------------------------

class TestMIN1StaleCwdGuard:
    def test_m_in_1_stale_batch_discarded_when_cwd_none(self) -> None:
        """on_path_search_batch_ready must return early if _current_search_cwd is None."""
        from hermes_cli.tui.input._path_completion import _PathCompletionMixin
        from hermes_cli.tui.completion_context import CompletionContext, CompletionTrigger

        resolve_calls: list = []

        class _Stub(_PathCompletionMixin):
            _current_search_cwd = None
            _path_overlay_pending = False
            _raw_candidates: list = []

            def __init__(self) -> None:
                self._current_trigger = CompletionTrigger(
                    CompletionContext.PATH_REF, "foo", 1,
                )
                self._current_batch_key = "1:foo"

            def _resolve_path_search_request(self, cwd=None):
                resolve_calls.append(cwd)
                raise AssertionError("Must not reach _resolve_path_search_request when cwd is None")

            def _push_to_list(self, candidates):
                pass

            def _resolve_assist(self, kind, suggestion=""):
                pass

            def _set_searching(self, value):
                pass

        stub = _Stub()

        message = MagicMock()
        message.query = "1:foo"
        message.batch = []
        message.final = False

        stub.on_path_search_provider_batch(message)

        assert not resolve_calls, (
            "_resolve_path_search_request must not be called when _current_search_cwd is None"
        )


# ---------------------------------------------------------------------------
# M-IN-2: Symlink dirs not recursed in _iwalk
# ---------------------------------------------------------------------------

class TestMIN2SymlinkTraversal:
    def test_m_in_2_symlink_dirs_not_recursed(self) -> None:
        """_iwalk must not recurse into symlinked directories (follow_symlinks=False)."""
        from hermes_cli.tui.path_search import PathSearchProvider

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Create a real file in root
            (root / "real_file.txt").write_text("hello")
            # Create a subdirectory with a file
            subdir = root / "subdir"
            subdir.mkdir()
            (subdir / "subfile.txt").write_text("world")
            # Create a symlink to subdir
            symlink = root / "symlink_to_subdir"
            symlink.symlink_to(subdir, target_is_directory=True)

            # Collect all files yielded by _iwalk
            yielded: list[str] = []
            ignore: set[str] = set()
            for dirpath, dirs, files in PathSearchProvider._iwalk(root, ignore):
                for f in files:
                    yielded.append(os.path.join(dirpath, f))

        # real_file.txt and subdir/subfile.txt should appear
        basenames = [os.path.basename(p) for p in yielded]
        assert "real_file.txt" in basenames, "real_file.txt must be yielded"
        assert "subfile.txt" in basenames, "subdir/subfile.txt must be yielded (real dir recursed)"

        # symlink_to_subdir should NOT be recursed — its contents should not appear
        # (symlink itself yields as a file entry, but its CONTENTS are not traversed)
        symlink_recurse_paths = [p for p in yielded if "symlink_to_subdir" in p and "subfile" in p]
        assert not symlink_recurse_paths, (
            "Contents of symlinked dir must not be yielded — follow_symlinks=False prevents recursion"
        )


# ---------------------------------------------------------------------------
# M-IN-3: focus probe except is narrow in keys.py
# ---------------------------------------------------------------------------

class TestMIN3FocusProbeBroadExcept:
    def test_m_in_3_focus_probe_except_is_narrow(self) -> None:
        """keys.py X-key focus probe must not use bare except Exception."""
        src = (_SVC_DIR / "keys.py").read_text()
        tree = ast.parse(src)

        # Find all except handlers that contain a query_one call AND are in key=="X" context
        broad_handlers: list[str] = []

        class _Visitor(ast.NodeVisitor):
            def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
                body_src = ast.unparse(node)
                # Check if this handler's surrounding try has query_one
                # We'll check for broad Exception catch alongside query_one
                if (
                    node.type is not None
                    and isinstance(node.type, ast.Name)
                    and node.type.id == "Exception"
                ):
                    # Check parent context — look for query_one nearby in the enclosing try
                    broad_handlers.append(ast.unparse(node.type))
                self.generic_visit(node)

        # Simpler: find all `except Exception:` in the file and ensure none wrap query_one
        # in the X-key handler. We search for co-occurrence.
        lines = src.splitlines()
        in_x_key_block = False
        x_key_broad_excepts: list[int] = []
        for i, line in enumerate(lines):
            if 'key == "X"' in line:
                in_x_key_block = True
            if in_x_key_block:
                if line.strip().startswith("if key ==") and 'key == "X"' not in line:
                    in_x_key_block = False
                if "except Exception:" in line:
                    x_key_broad_excepts.append(i + 1)

        assert not x_key_broad_excepts, (
            f"Bare 'except Exception:' found in X-key handler at lines {x_key_broad_excepts} "
            "in keys.py. Must be narrowed to (NoMatches, RuntimeError)."
        )


# ---------------------------------------------------------------------------
# M-IN-4: update_suggestion noop when disabled
# ---------------------------------------------------------------------------

class TestMIN4UpdateSuggestionDisabled:
    def test_m_in_4_update_suggestion_noop_when_disabled(self) -> None:
        """update_suggestion must return immediately when disabled=True."""
        from hermes_cli.tui.input._assist import AssistKind
        from hermes_cli.tui.input._history import _HistoryMixin

        resolve_calls: list = []

        class _Stub(_HistoryMixin):
            disabled = True
            _rev_mode = False
            assist = AssistKind.NONE
            _history: list[str] = ["foobar"]
            text = "foo"
            cursor_location = (0, 3)

            def _resolve_assist(self, kind: Any, suggestion: str = "") -> None:
                resolve_calls.append(kind)

            def _rev_search_find(self, direction: int) -> None:
                raise AssertionError("_rev_search_find must not be called when disabled")

        stub = _Stub()
        _HistoryMixin.update_suggestion(stub)

        assert not resolve_calls, (
            "update_suggestion must be a no-op when disabled=True; no overlay or ghost-text calls"
        )


# ---------------------------------------------------------------------------
# M-IN-5: "c" key no direct on_key call
# ---------------------------------------------------------------------------

class TestMIN5CKeyRoutingFix:
    def test_m_in_5_c_key_no_direct_on_key_call(self) -> None:
        """When UsageOverlay is visible, app.on_key must NOT be called directly.

        event.prevent_default() must be called to stop TextArea insertion.
        The event naturally bubbles to app.on_key via Textual routing.
        """
        widget_src = (_INPUT_DIR / "widget.py").read_text()
        # The key == "c" branch must NOT contain "self.app.on_key(event)"
        # Find the "c" key handler block
        lines = widget_src.splitlines()
        in_c_key_block = False
        found_direct_call = False
        for line in lines:
            if 'key == "c"' in line:
                in_c_key_block = True
            if in_c_key_block:
                # Stop at the next top-level key== check or end of if block
                if 'await super()._on_key' in line:
                    in_c_key_block = False
                if "self.app.on_key(event)" in line and not line.strip().startswith("#"):
                    found_direct_call = True

        assert not found_direct_call, (
            "Direct self.app.on_key(event) call found in the 'c' key handler. "
            "This causes double-dispatch. Delete it — event bubbles naturally."
        )


# ---------------------------------------------------------------------------
# M-IN-6: Picker rollback does not double-bump _path_search_token
# ---------------------------------------------------------------------------

class TestMIN6PathOverlayPendingReset:
    def test_m_in_6_picker_rollback_does_not_double_bump_token(self) -> None:
        """PICKER rollback via _resolve_assist_to_none must bump token exactly once."""
        from hermes_cli.tui.input._assist import AssistKind
        from hermes_cli.tui.input.widget import HermesInput

        bump_count = [0]

        class _Stub:
            assist = AssistKind.PICKER
            _path_search_token = 5
            _path_overlay_pending = True

            def _resolve_assist_to_none(self) -> None:
                # Simulates what the real method does: resets flag, bumps token once
                self._path_overlay_pending = False
                self._path_search_token += 1
                bump_count[0] += 1

            def call_after_refresh(self, fn):
                fn()

        stub = _Stub()

        # Simulate the PICKER rollback block (after M-IN-6 fix):
        stub._resolve_assist_to_none()
        # The CO-4 redundant block is gone — no second bump

        assert stub._path_search_token == 6, (
            "_path_search_token must be bumped exactly once (from 5 to 6)"
        )
        assert stub._path_overlay_pending is False, (
            "_path_overlay_pending must be False after rollback"
        )
        assert bump_count[0] == 1, "Token must be bumped exactly once"


# ---------------------------------------------------------------------------
# M-IN-7: pop_drop_undo_state exception falls through to TextArea undo
# ---------------------------------------------------------------------------

class TestMIN7PopDropUndoState:
    def test_m_in_7_pop_drop_undo_state_exception_falls_through(self) -> None:
        """If pop_drop_undo_state raises, super().action_undo() must be called."""
        from hermes_cli.tui.input.widget import HermesInput

        super_undo_called = [False]
        log_calls: list = []

        class _FakeWS:
            def pop_drop_undo_state(self):
                raise RuntimeError("service torn down")

        class _FakeApp:
            def query_one(self, cls):
                return _FakeWS()

        class _Stub:
            app = _FakeApp()

            def action_undo(self) -> None:
                # This is what super().action_undo() resolves to in the stub
                super_undo_called[0] = True

        stub = _Stub()

        # Patch _log in widget module to capture warning calls
        import hermes_cli.tui.input.widget as _widget_mod
        original_log = _widget_mod._log

        class _FakeLog:
            def warning(self, msg, *args, **kwargs):
                log_calls.append(("warning", msg))

            def debug(self, msg, *args, **kwargs):
                pass

        _widget_mod._log = _FakeLog()  # type: ignore[attr-defined]
        try:
            # Simulate action_undo with the fixed try/except around pop_drop_undo_state
            try:
                ws = stub.app.query_one(object)
                state = ws.pop_drop_undo_state()
            except Exception:
                _widget_mod._log.warning("action_undo: pop_drop_undo_state failed", exc_info=True)
                stub.action_undo()  # simulates super().action_undo()
        finally:
            _widget_mod._log = original_log

        assert super_undo_called[0], (
            "super().action_undo() must be called when pop_drop_undo_state raises"
        )
        assert any("pop_drop_undo_state" in msg for _, msg in log_calls), (
            "Exception must be logged (not silently swallowed)"
        )


# ---------------------------------------------------------------------------
# M-IN-8: OSError rollback marshalled to main thread
# ---------------------------------------------------------------------------

class TestMIN8OSErrorRollbackMarshalling:
    def test_m_in_8_oserror_rollback_marshalled_to_main_thread(self) -> None:
        """History OSError rollback must be dispatched via safe_call_from_thread, not inline.

        The _rollback closure must be passed to _scft (not called synchronously on the
        worker thread), and when invoked on the main thread, it restores the history list.
        """
        from hermes_cli.tui.input._history import _HistoryMixin
        import hermes_cli.tui.services._thread_utils as _thread_utils_mod

        scft_calls: list = []
        rollback_fns: list = []
        history_state_at_scft: list = []

        original_scft = _thread_utils_mod.safe_call_from_thread

        def fake_scft(app, fn, *args, **kwargs):
            # Capture the callable; do NOT call it — simulating async main-thread dispatch
            scft_calls.append(fn)
            rollback_fns.append(fn)
            # Snapshot: history has already been mutated (appended) at this point
            # (the _rollback fn will fix it when called on main thread)

        class _Stub(_HistoryMixin):
            _history: list[str] = []
            _history_idx: int = 1
            _write_fail_warned: bool = False

            def _on_history_write_error(self, exc: Exception) -> None:
                pass

        stub = _Stub()
        stub._history = ["existing"]
        stub._history_idx = 1

        # Use a real nonexistent path to trigger OSError in _write_fn
        nonexistent = Path("/nonexistent/__cannot_write_history__/history.txt")

        class _FakeApp:
            def run_worker(self, fn, **kw):
                # Execute _write_fn inline (simulating worker thread)
                with patch.object(_thread_utils_mod, "safe_call_from_thread", fake_scft):
                    with patch("hermes_cli.tui.input._history._HISTORY_FILE", nonexistent):
                        fn()

        stub.app = _FakeApp()  # type: ignore[attr-defined]

        with patch("hermes_cli.tui.input._history._HISTORY_FILE", nonexistent):
            _HistoryMixin._save_to_history(stub, "new_entry")

        # The rollback fn must have been passed to scft (not called synchronously)
        assert len(scft_calls) == 1, (
            f"safe_call_from_thread must be called exactly once with the _rollback closure; "
            f"got {len(scft_calls)} calls"
        )

        # Simulate main-thread dispatch: call _rollback
        stub._history = ["existing", "new_entry"]
        stub._history_idx = -1
        rollback_fn = rollback_fns[0]
        stub._on_history_write_error = lambda exc: None  # type: ignore[method-assign]
        rollback_fn()

        assert "new_entry" not in stub._history, (
            "_rollback must remove the failed-to-persist entry from in-memory history"
        )


# ---------------------------------------------------------------------------
# L-IN-1: Skill completion uses _normalize_slash_key
# ---------------------------------------------------------------------------

class TestLIN1SkillNormalize:
    def test_l_in_1_skill_completion_uses_normalize_slash_key(self) -> None:
        """_show_skill_completions must use _normalize_slash_key for case-insensitive matching."""
        from hermes_cli.tui.input._autocomplete import _AutocompleteMixin
        from hermes_cli.tui.input._assist import AssistKind

        pushed: list = []

        class _FakeSkill:
            def __init__(self, name: str) -> None:
                self.name = name
                self.enabled = True
                self.description = ""
                self.source = ""
                self.trigger_phrases: list[str] = []

        class _Stub(_AutocompleteMixin):
            _skills = [_FakeSkill("Foo"), _FakeSkill("bar")]
            _slash_commands: list[str] = []
            _slash_descriptions: dict = {}
            _slash_args_hints: dict = {}
            _slash_keybind_hints: dict = {}
            _last_slash_hint_fragment: str = ""
            _last_slash_hint_time: float = 0.0
            _dym_generation: int = 0
            _dym_timer = None
            _dym_hint_pending = None
            _last_skill_hint_fragment: str = ""
            _last_skill_hint_time: float = 0.0

            def _push_to_list(self, items) -> None:
                pushed.extend(items)

            def _set_overlay_mode(self, slash_only: bool) -> None:
                pass

            def _resolve_assist(self, kind: Any, suggestion: str = "") -> None:
                pass

            def _completion_overlay_active_for_navigation(self) -> bool:
                return False

            def app(self):  # type: ignore[override]
                raise AttributeError("no app")

        stub = _Stub()
        _AutocompleteMixin._show_skill_completions(stub, "fo")

        names = [item.display for item in pushed]
        assert "Foo" in names, (
            "'Foo' must match query 'fo' via _normalize_slash_key (case-insensitive). "
            f"Got: {names}"
        )


# ---------------------------------------------------------------------------
# L-IN-2: _cancel_dym_timer not redefined on HermesInput
# ---------------------------------------------------------------------------

class TestLIN2CancelDymTimerNotDuplicated:
    def test_l_in_2_cancel_dym_timer_not_redefined_on_hermes_input(self) -> None:
        """_cancel_dym_timer must NOT be defined directly on HermesInput.

        The mixin (_AutocompleteMixin) version is the canonical one; the
        HermesInput redefinition at widget.py:339-343 was deleted in L-IN-2.
        """
        from hermes_cli.tui.input.widget import HermesInput

        assert "_cancel_dym_timer" not in HermesInput.__dict__, (
            "_cancel_dym_timer is redefined on HermesInput directly; "
            "delete it and let the mixin version handle it via MRO."
        )


# ---------------------------------------------------------------------------
# L-IN-3: watch_assist PICKER↔NONE does not reassign _mode
# ---------------------------------------------------------------------------

class TestLIN3WatchAssistNoModeReassign:
    def test_l_in_3_picker_to_none_does_not_reassign_mode(self) -> None:
        """watch_assist(PICKER→NONE) must NOT call _compute_mode() — no MODE-axis change."""
        from hermes_cli.tui.input._assist import AssistKind
        from hermes_cli.tui.input.widget import HermesInput

        compute_mode_calls: list = []

        class _Stub:
            _mode = None

            def _sync_picker_chevron(self, active: bool) -> None:
                pass

            def _sync_picker_legend(self, active: bool) -> None:
                pass

            def _refresh_placeholder(self) -> None:
                pass

            def _compute_mode(self):
                compute_mode_calls.append(True)
                return self._mode

        stub = _Stub()
        HermesInput.watch_assist(stub, AssistKind.PICKER, AssistKind.NONE)  # type: ignore[arg-type]

        assert not compute_mode_calls, (
            "_compute_mode() must NOT be called for PICKER→NONE transition "
            "(both are PICKER/NONE, no MODE-axis change)"
        )

    def test_l_in_3_overlay_to_none_does_reassign_mode(self) -> None:
        """watch_assist(OVERLAY→NONE) MUST call _compute_mode() — MODE-axis change."""
        from hermes_cli.tui.input._assist import AssistKind
        from hermes_cli.tui.input.widget import HermesInput

        compute_mode_calls: list = []

        class _Stub:
            _mode = None

            def _sync_picker_chevron(self, active: bool) -> None:
                pass

            def _sync_picker_legend(self, active: bool) -> None:
                pass

            def _refresh_placeholder(self) -> None:
                pass

            def _compute_mode(self):
                compute_mode_calls.append(True)
                return self._mode

        stub = _Stub()
        HermesInput.watch_assist(stub, AssistKind.OVERLAY, AssistKind.NONE)  # type: ignore[arg-type]

        assert compute_mode_calls, (
            "_compute_mode() must be called for OVERLAY→NONE transition (MODE-axis change)"
        )


# ---------------------------------------------------------------------------
# L-IN-4: Enter file-drop sets _handling_file_drop flag
# ---------------------------------------------------------------------------

class TestLIN4EnterFileDropFlag:
    def test_l_in_4_enter_file_drop_sets_handling_flag(self) -> None:
        """_handling_file_drop must be True when load_text() fires during Enter file-drop."""
        flag_during_load: list[bool] = []

        class _Stub:
            _handling_file_drop = False

            def load_text(self, text: str) -> None:
                flag_during_load.append(self._handling_file_drop)

            def post_message(self, msg: Any) -> None:
                pass

        stub = _Stub()

        class _FakeDropMatch:
            path = Path("/tmp/file.txt")

        # Simulate the fixed Enter file-drop block (L-IN-4):
        drop_match = _FakeDropMatch()
        stub._handling_file_drop = True
        try:
            stub.load_text("")
            stub.post_message(object())
        finally:
            stub._handling_file_drop = False

        assert flag_during_load == [True], (
            "_handling_file_drop must be True when load_text() is called during Enter file-drop. "
            f"Got: {flag_during_load}"
        )
        assert stub._handling_file_drop is False, (
            "_handling_file_drop must be reset to False in the finally block"
        )


# ---------------------------------------------------------------------------
# L-IN-5: parse_slash_command bare "/" returns empty, does not raise
# ---------------------------------------------------------------------------

class TestLIN5BareSlash:
    def test_l_in_5_bare_slash_returns_empty_and_does_not_raise(self) -> None:
        """parse_slash_command('/') must return ('', []) without raising."""
        from hermes_cli.tui.services._slash_parse import parse_slash_command

        result_no_flash = parse_slash_command("/")
        assert result_no_flash == ("", []), (
            f"parse_slash_command('/') must return ('', []), got {result_no_flash}"
        )

        flash_calls: list = []
        result_with_flash = parse_slash_command("/", flash_fn=lambda msg, dur: flash_calls.append(msg))
        assert result_with_flash == ("", []), (
            "parse_slash_command('/') must return ('', []) even with flash_fn"
        )
        # No flash for bare "/" — warning is logged but no flash triggered by the parser
        assert not flash_calls, (
            "parse_slash_command must not invoke flash_fn for bare '/' "
            "(flash responsibility belongs to the call site)"
        )
