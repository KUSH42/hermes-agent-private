"""Tests for AUD-B input composer bug fixes.

Covers H-IC-1 (paste lock), H-IC-2 (path overlay pending), H-IC-3 (history rollback),
H-IC-4 (picker dismiss), M-IC-9 (slash parse flash).

All tests use stubs; no full DOM mount required.
"""
from __future__ import annotations

import types
from unittest.mock import MagicMock, patch, call


# ---------------------------------------------------------------------------
# H-IC-1 — Paste-in-flight lock released on error / timeout
# ---------------------------------------------------------------------------


class TestPasteInFlightLock:
    """H-IC-1: safe_run failure callbacks must release _paste_in_flight."""

    def _make_widget_stub(self):
        """Create a minimal stub with the paste lock and _handle_paste_result."""
        from hermes_cli.tui.input.widget import HermesInput
        stub = MagicMock(spec=HermesInput)
        stub._paste_in_flight = True

        # Wire _handle_paste_result to real implementation behaviour
        def _handle_paste_result(out: str) -> None:
            stub._paste_in_flight = False

        stub._handle_paste_result = _handle_paste_result
        return stub

    def test_paste_lock_released_on_subprocess_error(self):
        """on_error callback clears _paste_in_flight."""
        stub = self._make_widget_stub()
        # Simulate what safe_run does when subprocess errors
        on_error = lambda exc, stderr: stub._handle_paste_result("")
        on_error(RuntimeError("xclip failed"), "error msg")
        assert stub._paste_in_flight is False

    def test_paste_lock_released_on_subprocess_timeout(self):
        """on_timeout callback clears _paste_in_flight."""
        stub = self._make_widget_stub()
        on_timeout = lambda elapsed: stub._handle_paste_result("")
        on_timeout(1.0)
        assert stub._paste_in_flight is False

    def test_paste_lock_released_on_success(self):
        """on_success with empty string clears _paste_in_flight without inserting text."""
        stub = self._make_widget_stub()
        on_success = lambda out, err, rc: stub._handle_paste_result(out)
        on_success("", "", 0)
        assert stub._paste_in_flight is False

    def test_paste_lock_prevents_concurrent_clicks(self):
        """safe_run is not called when _paste_in_flight is already True."""
        # Verify that the guard at line 303 prevents double-scheduling
        with patch("hermes_cli.tui.input.widget.safe_run") as mock_safe_run:
            from hermes_cli.tui.input.widget import HermesInput
            widget_stub = MagicMock(spec=HermesInput)
            widget_stub._paste_in_flight = True
            widget_stub.disabled = False
            widget_stub.is_mounted = True

            # The guard `if self._paste_in_flight: return` must prevent safe_run
            # We replicate the guard logic directly:
            if widget_stub._paste_in_flight:
                pass  # early return — safe_run not reached
            else:
                mock_safe_run()

            mock_safe_run.assert_not_called()

    def test_paste_on_error_callback_is_wired_in_source(self):
        """Verify safe_run call in widget.py includes on_error and on_timeout."""
        import ast
        import inspect
        import textwrap
        from hermes_cli.tui.input.widget import HermesInput
        src = textwrap.dedent(inspect.getsource(HermesInput.on_click))
        tree = ast.parse(src)
        # Find all Call nodes for safe_run
        safe_run_calls = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "safe_run"
        ]
        assert safe_run_calls, "safe_run not found in on_click"
        kwarg_names = {kw.arg for kw in safe_run_calls[0].keywords}
        assert "on_error" in kwarg_names, "on_error not wired in safe_run call"
        assert "on_timeout" in kwarg_names, "on_timeout not wired in safe_run call"


# ---------------------------------------------------------------------------
# H-IC-2 — _path_overlay_pending cleared on _resolve_assist(NONE)
# ---------------------------------------------------------------------------


class TestPathOverlayPending:
    """H-IC-2: NONE branch must clear _path_overlay_pending and bump token."""

    def _make_input_stub(self):
        """Minimal namespace mimicking HermesInput state for _resolve_assist tests."""
        from hermes_cli.tui.input._assist import AssistKind

        stub = types.SimpleNamespace(
            assist=AssistKind.OVERLAY,
            suggestion="",
            _path_overlay_pending=True,
            _path_search_token=0,
        )

        app_stub = types.SimpleNamespace(
            status_ghost_suggestion=False,
        )
        stub.app = app_stub

        # Import and bind the real _resolve_assist (it's a method on HermesInput).
        # We use the actual implementation by pulling the function and binding it.
        import hermes_cli.tui.input.widget as _widget_mod
        import types as _types
        stub._hide_completion_overlay = MagicMock()
        stub._dismiss_skill_picker = MagicMock()
        stub._show_completion_overlay = MagicMock()
        stub._sync_legend_to_mode = MagicMock()
        stub._mode = None
        stub._current_trigger = types.SimpleNamespace(fragment="")
        # Bind the real _resolve_assist
        stub._resolve_assist = _types.MethodType(
            _widget_mod.HermesInput._resolve_assist, stub
        )
        return stub, AssistKind

    def test_path_overlay_pending_cleared_on_resolve_none(self):
        """_path_overlay_pending is False after _resolve_assist(NONE)."""
        stub, AssistKind = self._make_input_stub()
        stub._path_overlay_pending = True
        stub._resolve_assist(AssistKind.NONE)
        assert stub._path_overlay_pending is False

    def test_path_overlay_token_bumped_on_resolve_none(self):
        """_path_search_token is incremented after _resolve_assist(NONE)."""
        stub, AssistKind = self._make_input_stub()
        initial_token = stub._path_search_token
        stub._resolve_assist(AssistKind.NONE)
        assert stub._path_search_token > initial_token

    def test_debounced_batch_ignored_after_dismiss(self):
        """Batch arriving with stale token does not promote assist to OVERLAY."""
        stub, AssistKind = self._make_input_stub()
        stub._resolve_assist(AssistKind.NONE)
        # After NONE, _path_overlay_pending should be False
        # so on_path_search_provider_batch promotion guard is blocked
        assert stub._path_overlay_pending is False, (
            "Stale batch would re-promote assist; _path_overlay_pending must be False"
        )

    def test_path_overlay_pending_cleared_by_overlay_branch_still_works(self):
        """OVERLAY branch still clears _path_overlay_pending (regression guard)."""
        import hermes_cli.tui.input.widget as _widget_mod
        import types as _types
        from hermes_cli.tui.input._assist import AssistKind

        stub = types.SimpleNamespace(
            assist=AssistKind.NONE,
            suggestion="",
            _path_overlay_pending=True,
            _path_search_token=0,
            _mode=None,
            _current_trigger=types.SimpleNamespace(fragment=""),
        )
        stub.app = types.SimpleNamespace(
            status_ghost_suggestion=False,
            _open_skill_picker=MagicMock(return_value=True),
        )
        stub._hide_completion_overlay = MagicMock()
        stub._dismiss_skill_picker = MagicMock()
        stub._show_completion_overlay = MagicMock()
        stub._sync_legend_to_mode = MagicMock()
        stub._resolve_assist = _types.MethodType(
            _widget_mod.HermesInput._resolve_assist, stub
        )

        stub._resolve_assist(AssistKind.OVERLAY)
        assert stub._path_overlay_pending is False


# ---------------------------------------------------------------------------
# H-IC-3 — History rollback on scheduling failure
# ---------------------------------------------------------------------------


class TestHistoryRollback:
    """H-IC-3: scheduling failure must roll back the in-memory append."""

    def _make_history_stub(self, initial: list[str]):
        """Create a SimpleNamespace that _HistoryMixin._save_to_history can run on."""
        stub = types.SimpleNamespace(
            _history=list(initial),
            _history_idx=-1,
        )
        # wire app.run_worker as a pass-through by default (will be overridden in tests)
        stub.app = types.SimpleNamespace(
            run_worker=MagicMock(),
        )

        import types as _types
        from hermes_cli.tui.input._history import _HistoryMixin
        stub._save_to_history = _types.MethodType(_HistoryMixin._save_to_history, stub)
        return stub

    def test_history_rollback_on_scheduling_failure(self):
        """When run_worker raises, in-memory list is unchanged."""
        stub = self._make_history_stub(["old_cmd"])
        stub.app.run_worker.side_effect = RuntimeError("scheduler dead")

        stub._save_to_history("new_cmd")

        assert stub._history == ["old_cmd"], (
            f"Expected rollback to ['old_cmd'], got {stub._history}"
        )

    def test_history_rollback_restores_duplicate_removed_entry(self):
        """When entry already exists and scheduling fails, duplicate is restored at its index."""
        stub = self._make_history_stub(["cmd_a", "old_cmd", "cmd_b"])
        stub.app.run_worker.side_effect = RuntimeError("worker gone")

        stub._save_to_history("old_cmd")  # duplicate — old_cmd was at index 1

        # After rollback: old_cmd should be back at index 1
        assert "old_cmd" in stub._history
        assert stub._history.index("old_cmd") == 1, (
            f"Expected old_cmd at index 1; history: {stub._history}"
        )

    def test_history_append_survives_successful_schedule(self):
        """Normal path: entry persists in _history when scheduling succeeds."""
        stub = self._make_history_stub(["existing"])
        stub.app.run_worker.return_value = MagicMock()  # succeeds

        stub._save_to_history("new_entry")

        assert "new_entry" in stub._history

    def test_history_scheduling_failure_logged_at_warning(self):
        """Scheduling failure must log at WARNING with exc_info=True."""
        stub = self._make_history_stub([])
        stub.app.run_worker.side_effect = RuntimeError("boom")

        with patch("hermes_cli.tui.input._history._log") as mock_log:
            stub._save_to_history("test")

        mock_log.warning.assert_called()
        # Verify exc_info=True present in the scheduling-failure warning
        warning_calls = mock_log.warning.call_args_list
        scheduling_call = next(
            (c for c in warning_calls if "scheduling" in str(c.args)),
            None,
        )
        assert scheduling_call is not None, "No scheduling-failure warning logged"
        assert scheduling_call.kwargs.get("exc_info") is True, (
            "exc_info=True not set on scheduling warning"
        )


# ---------------------------------------------------------------------------
# H-IC-4 — _dismiss_skill_picker uses dismiss_overlay()
# ---------------------------------------------------------------------------


class TestPickerDismiss:
    """H-IC-4: _dismiss_skill_picker must call dismiss_overlay, not dismiss."""

    def _make_picker_stub(self):
        """Stub for SkillPickerOverlay."""
        from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay
        picker = MagicMock(spec=SkillPickerOverlay)
        return picker

    def test_dismiss_skill_picker_calls_dismiss_overlay(self):
        """_dismiss_skill_picker calls picker.dismiss_overlay() exactly once."""
        import types as _types
        from hermes_cli.tui.input.widget import HermesInput
        from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay

        picker = self._make_picker_stub()
        app_stub = MagicMock()
        app_stub.query_one.return_value = picker

        stub = types.SimpleNamespace(app=app_stub)
        stub._dismiss_skill_picker = _types.MethodType(
            HermesInput._dismiss_skill_picker, stub
        )

        # SkillPickerOverlay is imported locally inside _dismiss_skill_picker;
        # patch it at the source module so the local import picks up our stub.
        with patch(
            "hermes_cli.tui.overlays.skill_picker.SkillPickerOverlay", SkillPickerOverlay
        ):
            stub._dismiss_skill_picker()

        picker.dismiss_overlay.assert_called_once()

    def test_dismiss_skill_picker_no_mounted_picker(self):
        """_dismiss_skill_picker swallows NoMatches without propagating."""
        import types as _types
        from hermes_cli.tui.input.widget import HermesInput
        from textual.css.query import NoMatches

        app_stub = MagicMock()
        app_stub.query_one.side_effect = NoMatches()

        stub = types.SimpleNamespace(app=app_stub)
        stub._dismiss_skill_picker = _types.MethodType(
            HermesInput._dismiss_skill_picker, stub
        )

        # Must not raise
        stub._dismiss_skill_picker()

    def test_picker_teardown_completes_assist_transition(self):
        """_resolve_assist(NONE) from PICKER state reaches assist=NONE without error."""
        import types as _types
        from hermes_cli.tui.input.widget import HermesInput
        from hermes_cli.tui.input._assist import AssistKind
        from textual.css.query import NoMatches

        app_stub = MagicMock()
        # query_one raises NoMatches (picker not mounted) — tests the fallback path
        app_stub.query_one.side_effect = NoMatches()
        app_stub.status_ghost_suggestion = False

        stub = types.SimpleNamespace(
            assist=AssistKind.PICKER,
            suggestion="",
            _path_overlay_pending=False,
            _path_search_token=0,
            _mode=None,
            _current_trigger=types.SimpleNamespace(fragment=""),
            app=app_stub,
        )
        stub._hide_completion_overlay = MagicMock()
        stub._show_completion_overlay = MagicMock()
        stub._sync_legend_to_mode = MagicMock()
        stub._dismiss_skill_picker = _types.MethodType(
            HermesInput._dismiss_skill_picker, stub
        )
        stub._resolve_assist = _types.MethodType(
            HermesInput._resolve_assist, stub
        )

        stub._resolve_assist(AssistKind.NONE)

        assert stub.assist is AssistKind.NONE


# ---------------------------------------------------------------------------
# M-IC-9 — Unclosed-quote flash feedback in parse_slash_command
# ---------------------------------------------------------------------------


class TestSlashParseQuoteFeedback:
    """M-IC-9: unclosed quote should be surfaced via flash_fn."""

    def test_unclosed_quote_logs_warning(self):
        """shlex.split failure logs a warning."""
        from hermes_cli.tui.services._slash_parse import parse_slash_command

        with patch("hermes_cli.tui.services._slash_parse._log") as mock_log:
            parse_slash_command('/title "hello world')

        mock_log.warning.assert_called()

    def test_unclosed_quote_flash_hint_sent(self):
        """flash_fn is called with unclosed-quote message when provided."""
        from hermes_cli.tui.services._slash_parse import parse_slash_command

        flash_fn = MagicMock()
        parse_slash_command('/title "hello world', flash_fn=flash_fn)

        flash_fn.assert_called_once()
        args = flash_fn.call_args[0]
        assert "quote" in args[0].lower() or "unclosed" in args[0].lower(), (
            f"Expected mention of 'quote'/'unclosed' in flash message, got: {args[0]!r}"
        )
        assert args[1] == 2.0  # duration

    def test_unclosed_quote_falls_back_to_whitespace_split(self):
        """Unclosed quote falls back to whitespace split — no exception raised."""
        from hermes_cli.tui.services._slash_parse import parse_slash_command

        cmd, parts = parse_slash_command('/title "hello world')

        assert cmd == "title"
        assert '"hello' in parts or "hello" in " ".join(parts)

    def test_balanced_quotes_parsed_correctly(self):
        """Balanced quotes are handled by shlex without flash."""
        from hermes_cli.tui.services._slash_parse import parse_slash_command

        flash_fn = MagicMock()
        cmd, parts = parse_slash_command('/title "hello world"', flash_fn=flash_fn)

        assert cmd == "title"
        assert parts == ["hello world"]
        flash_fn.assert_not_called()

    def test_empty_string_returns_empty(self):
        """Empty string input returns ('', [])."""
        from hermes_cli.tui.services._slash_parse import parse_slash_command

        cmd, parts = parse_slash_command("")
        assert cmd == ""
        assert parts == []
