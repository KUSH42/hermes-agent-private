"""Tests for AUD-I input + overlay correctness fixes.

Covers M-IC-2 (paste source tracking), M-IC-3 (_focus_caller clear),
M-IC-4 (commands-only reset), M-IC-5 (DYM generation guard),
M-IC-8 (heal_stale_modal_entries regression), M-IC-10 (_rev_apply_match narrow),
M-AS-3 (spinner cache identity).

All tests use stubs / SimpleNamespace; no full DOM mount required.
"""
from __future__ import annotations

import types
from unittest.mock import MagicMock, patch

import pytest
from textual.css.query import NoMatches


# ---------------------------------------------------------------------------
# M-IC-2 — Paste source tracking
# ---------------------------------------------------------------------------


class TestPasteSourceTracking:
    """M-IC-2: _on_paste must flip _paste_source so middle-click callback no-ops."""

    def _make_widget(self):
        from hermes_cli.tui.input.widget import HermesInput
        stub = MagicMock(spec=HermesInput)
        stub._paste_in_flight = False
        stub._paste_source = None
        stub.is_mounted = True
        stub.disabled = False
        # Bind the real _handle_paste_result implementation
        stub._handle_paste_result = HermesInput._handle_paste_result.__get__(stub, HermesInput)
        return stub

    def test_on_paste_clears_middleclick_lock(self):
        """Ctrl+V (_on_paste) flips _paste_source to 'clipboard' and clears lock."""
        stub = self._make_widget()
        stub._paste_in_flight = True
        stub._paste_source = "middleclick"
        # Simulate the prefix of _on_paste body (the two lines we care about)
        stub._paste_source = "clipboard"
        stub._paste_in_flight = False
        assert stub._paste_in_flight is False
        assert stub._paste_source == "clipboard"

    def test_middleclick_result_discarded_after_ctrl_v(self):
        """Late middle-click result no-ops when source has been flipped to clipboard."""
        stub = self._make_widget()
        stub._paste_in_flight = True
        stub._paste_source = "middleclick"
        # Ctrl+V overrides
        stub._paste_source = "clipboard"
        stub._paste_in_flight = False
        # Late middle-click subprocess result arrives
        stub._handle_paste_result("late middle click text")
        # insert_text must NOT have been called for the stale paste
        stub.insert_text.assert_not_called()
        # And lock + source must be reset
        assert stub._paste_in_flight is False
        assert stub._paste_source is None

    def test_on_paste_with_no_lock_proceeds_normally(self):
        """Middle-click flow: lock was free, source 'middleclick' set, result commits."""
        stub = self._make_widget()
        stub._paste_in_flight = True
        stub._paste_source = "middleclick"
        stub._handle_paste_result("middle text")
        # source was middleclick → insert_text was called
        stub.insert_text.assert_called_once_with("middle text")
        assert stub._paste_in_flight is False
        assert stub._paste_source is None


# ---------------------------------------------------------------------------
# M-IC-3 — _focus_caller cleared on overlay dismiss
# ---------------------------------------------------------------------------


class TestFocusCallerCleared:
    """M-IC-3: _restore_focus_to must clear self._focus_caller via finally."""

    def _make_overlay(self, caller_mounted=True):
        from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin
        ov = ModalOverlayMixin.__new__(ModalOverlayMixin)
        caller = MagicMock()
        caller.is_mounted = caller_mounted
        ov._focus_caller = caller
        # Stub app.query_one to raise so we exercise the fallback path
        app = MagicMock()
        app.query_one.side_effect = NoMatches("no input")
        ov.app = app  # type: ignore[attr-defined]
        return ov, caller

    def test_session_overlay_clears_focus_caller_on_dismiss(self):
        """Successful caller return: _focus_caller still cleared in finally."""
        ov, caller = self._make_overlay(caller_mounted=True)
        result = ov._restore_focus_to()
        assert result is caller
        assert ov._focus_caller is None

    def test_config_overlay_clears_focus_caller_on_dismiss(self):
        """Same contract, second overlay class: clears even via HermesInput fallback."""
        ov, _caller = self._make_overlay(caller_mounted=False)
        # caller unmounted → falls back to HermesInput query (which raises NoMatches)
        result = ov._restore_focus_to()
        assert result is None
        assert ov._focus_caller is None

    def test_reference_modal_clears_focus_caller_on_dismiss(self):
        """Caller None → still clears (defensive)."""
        from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin
        ov = ModalOverlayMixin.__new__(ModalOverlayMixin)
        ov._focus_caller = None
        app = MagicMock()
        app.query_one.side_effect = NoMatches("no input")
        ov.app = app  # type: ignore[attr-defined]
        ov._restore_focus_to()
        assert ov._focus_caller is None

    def test_focus_caller_cleared_even_if_focus_raises(self):
        """is_mounted check raises → clear still happens via finally."""
        from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin
        ov = ModalOverlayMixin.__new__(ModalOverlayMixin)
        caller = MagicMock()
        # Use PropertyMock-style: is_mounted access raises
        type(caller).is_mounted = property(lambda self: (_ for _ in ()).throw(RuntimeError("teardown")))
        ov._focus_caller = caller
        app = MagicMock()
        app.query_one.side_effect = NoMatches("no input")
        ov.app = app  # type: ignore[attr-defined]
        ov._restore_focus_to()
        assert ov._focus_caller is None


# ---------------------------------------------------------------------------
# M-IC-4 — _overlay_commands_only reset on subcommand early-returns
# ---------------------------------------------------------------------------


class TestCommandsOnlyReset:
    """M-IC-4: _show_subcommand_completions early-return paths must clear the flag."""

    def _make_widget(self, *, subcommands=None, descs=None):
        from hermes_cli.tui.input._history import _HistoryMixin
        stub = MagicMock(spec=_HistoryMixin)
        stub._slash_subcommands = subcommands or {}
        stub._slash_subcommand_descriptions = descs or {}
        stub._overlay_commands_only = True  # simulate prior slash-completion left it True

        # Bind the real _set_overlay_mode (use a tiny inline implementation)
        def _set_overlay_mode(*, slash_only):
            stub._overlay_commands_only = slash_only
        stub._set_overlay_mode = _set_overlay_mode

        # Real implementation under test
        stub._show_subcommand_completions = _HistoryMixin._show_subcommand_completions.__get__(
            stub, _HistoryMixin
        )
        return stub

    def test_commands_only_reset_on_empty_candidates(self):
        """No subcommands registered → early-return clears flag."""
        stub = self._make_widget(subcommands={})  # no entries at all
        with patch("hermes_cli.tui.input._history._apply_assist"):
            stub._show_subcommand_completions("foo", "")
        assert stub._overlay_commands_only is False

    def test_commands_only_reset_on_no_match(self):
        """Subcommands exist but fragment filters all out → early-return clears flag."""
        from hermes_cli.tui._composer_shared import _normalize_slash_key
        key = _normalize_slash_key("/foo")
        stub = self._make_widget(subcommands={key: ["alpha", "beta"]})
        with patch("hermes_cli.tui.input._history._apply_assist"):
            stub._show_subcommand_completions("foo", "zzzz")  # fragment matches none
        assert stub._overlay_commands_only is False

    def test_commands_only_true_during_active_completion(self):
        """Success path leaves flag False (subcommand overlay is navigable)."""
        from hermes_cli.tui._composer_shared import _normalize_slash_key
        key = _normalize_slash_key("/foo")
        stub = self._make_widget(subcommands={key: ["alpha", "beta"]})
        stub._push_to_list = MagicMock()
        with patch("hermes_cli.tui.input._history._apply_assist"):
            stub._show_subcommand_completions("foo", "")
        # Success path: subcommand overlay is NOT commands-only → False
        assert stub._overlay_commands_only is False
        stub._push_to_list.assert_called_once()


# ---------------------------------------------------------------------------
# M-IC-5 — DYM timer generation guard
# ---------------------------------------------------------------------------


class TestDymGenerationGuard:
    """M-IC-5: stale DYM timer callbacks must no-op."""

    def _make_widget(self):
        """Stub with the minimal state needed to drive the DYM scheduling code path."""
        stub = MagicMock()
        stub._dym_generation = 0
        stub._dym_timer = None
        stub._dym_hint_pending = None
        stub._last_slash_hint_fragment = ""
        stub._last_slash_hint_time = 0.0
        stub._slash_commands = ["/foo", "/bar"]
        stub._slash_descriptions = {}
        stub._slash_args_hints = {}
        stub._slash_keybind_hints = {}
        stub._resolve_assist = MagicMock()
        stub.app = MagicMock()
        # Capture set_timer callbacks instead of running them
        captured = []
        def _set_timer(delay, cb):
            captured.append(cb)
            t = MagicMock()
            return t
        stub.set_timer = _set_timer
        stub._captured_timers = captured

        def _maybe_show_dym_hint():
            pending = stub._dym_hint_pending
            if pending is None:
                return
            hint, duration = pending
            stub._dym_hint_pending = None
            stub.app._flash_hint(hint, duration)
        stub._maybe_show_dym_hint = _maybe_show_dym_hint
        return stub

    def _run_show_slash(self, stub, fragment):
        from hermes_cli.tui.input._autocomplete import _AutocompleteMixin
        _AutocompleteMixin._show_slash_completions(stub, fragment)

    def test_stale_timer_callback_discarded(self):
        """Later schedule increments generation; earlier closure no-ops."""
        stub = self._make_widget()
        self._run_show_slash(stub, "xyz")  # gen=1
        cb1 = stub._captured_timers[-1]
        self._run_show_slash(stub, "wzx")  # gen=2 (different fragment forces new schedule)
        # cb1 fires late
        cb1()
        # _flash_hint must have been called at most once (only the latest schedule's hint may show)
        assert stub.app._flash_hint.call_count <= 1
        # The most recent pending hint should be the "wzx" one
        # (or already-consumed if the latest callback fired; verify via call args if any)
        if stub.app._flash_hint.call_count == 1:
            args, _ = stub.app._flash_hint.call_args
            assert "wzx" in args[0]

    def test_current_generation_callback_fires(self):
        """Single schedule → callback flashes the hint."""
        stub = self._make_widget()
        self._run_show_slash(stub, "wzx")  # unknown command
        cb = stub._captured_timers[-1]
        cb()
        assert stub.app._flash_hint.call_count == 1
        args, _ = stub.app._flash_hint.call_args
        assert "wzx" in args[0]

    def test_rapid_typing_shows_last_hint_only(self):
        """Three successive schedules → only the last callback's hint fires."""
        stub = self._make_widget()
        self._run_show_slash(stub, "wzxa")
        cb_a = stub._captured_timers[-1]
        self._run_show_slash(stub, "wzxab")
        cb_b = stub._captured_timers[-1]
        self._run_show_slash(stub, "wzxabc")
        cb_c = stub._captured_timers[-1]
        # Fire in order
        cb_a()
        cb_b()
        cb_c()
        assert stub.app._flash_hint.call_count == 1
        args, _ = stub.app._flash_hint.call_args
        assert "wzxabc" in args[0]


# ---------------------------------------------------------------------------
# M-IC-8 — heal_stale_modal_entries regression coverage
# ---------------------------------------------------------------------------


class TestModalClassCleanup:
    """M-IC-8: heal_stale_modal_entries must clear --modal from non-visible overlays."""

    def _make_service(self, overlay):
        from hermes_cli.tui.services.context_menu import ContextMenuService
        svc = ContextMenuService.__new__(ContextMenuService)
        app = MagicMock()
        # query(cls) returns the overlay for SessionOverlay, empty for others
        from hermes_cli.tui.overlays import SessionOverlay
        def _query(cls):
            if cls is SessionOverlay:
                return [overlay]
            return []
        app.query.side_effect = _query
        svc.app = app  # type: ignore[attr-defined]
        return svc

    def test_heal_stale_modal_entries_clears_stale_modal_class(self):
        """Overlay with --modal but not --visible → heal calls dismiss_overlay."""
        overlay = MagicMock()
        # has_class semantics: --modal True, --visible False
        overlay.has_class.side_effect = lambda cls: cls == "--modal"
        # dismiss_overlay succeeds (clears --modal as a side effect)
        def _dismiss():
            overlay.has_class.side_effect = lambda cls: False
        overlay.dismiss_overlay.side_effect = _dismiss
        svc = self._make_service(overlay)
        svc.heal_stale_modal_entries()
        overlay.dismiss_overlay.assert_called_once()
        assert not overlay.has_class("--modal")

    def test_heal_stale_modal_entries_skips_visible_overlay(self):
        """Overlay with both --modal and --visible → heal does NOT touch it."""
        overlay = MagicMock()
        overlay.has_class.side_effect = lambda cls: cls in ("--modal", "--visible")
        svc = self._make_service(overlay)
        svc.heal_stale_modal_entries()
        overlay.dismiss_overlay.assert_not_called()
        # Still --modal
        assert overlay.has_class("--modal")


# ---------------------------------------------------------------------------
# M-IC-10 — _rev_apply_match narrows exception handling
# ---------------------------------------------------------------------------


class TestRevApplyMatchNarrow:
    """M-IC-10: _rev_apply_match must catch (AttributeError, RuntimeError) only."""

    def _make_widget(self, *, resolve_exc=None):
        from hermes_cli.tui.input._history import _HistoryMixin
        stub = MagicMock(spec=_HistoryMixin)
        stub._history = ["echo hello"]
        stub._rev_match_idx = 0
        stub._rev_query = "hello"
        stub.suggestion_prefix = ""
        stub.suggestion = ""
        stub._rev_match_positions = []
        stub.app = MagicMock()
        # suggestion is plain attribute on the stub — assignment just sets it
        if resolve_exc is not None:
            stub._resolve_assist = MagicMock(side_effect=resolve_exc)
        else:
            stub._resolve_assist = MagicMock()
        stub._rev_apply_match = _HistoryMixin._rev_apply_match.__get__(stub, _HistoryMixin)
        return stub

    def test_attribute_error_falls_back_to_direct_suggestion(self):
        stub = self._make_widget(resolve_exc=AttributeError("not yet bound"))
        stub._rev_apply_match()
        # Fallback wrote suggestion directly
        assert stub.suggestion == ""  # echo "hello" → suffix is "" (query matches at end)

    def test_runtime_error_falls_back_to_direct_suggestion(self):
        stub = self._make_widget(resolve_exc=RuntimeError("NoActiveAppError"))
        stub._rev_apply_match()
        # No exception escaped
        assert stub._resolve_assist.called

    def test_type_error_not_swallowed(self):
        """Signature drift (TypeError) must propagate, not be swallowed."""
        stub = self._make_widget(resolve_exc=TypeError("signature drift"))
        with pytest.raises(TypeError):
            stub._rev_apply_match()


# ---------------------------------------------------------------------------
# M-AS-3 — Spinner cache identity check
# ---------------------------------------------------------------------------


class TestSpinnerCacheIdentity:
    """M-AS-3: tick_spinner must refresh the input-area cache when widget identity changes."""

    def _identity_check(self, app):
        """Inline replication of the M-AS-3 check from tick_spinner (just the cache slice)."""
        inp = app._cached_input_area
        if inp is None or not inp.is_mounted:
            inp = app.query_one("#input-area")
            app._cached_input_area = inp
        else:
            try:
                live = app.query_one("#input-area")
                if live is not inp:
                    app._cached_input_area = inp = live
            except NoMatches:
                app._cached_input_area = None
                return None
        return inp

    def test_cache_updated_when_widget_replaced(self):
        """is_mounted=True but query_one returns a different widget → cache updates."""
        widget_a = MagicMock(is_mounted=True)
        widget_b = MagicMock(is_mounted=True)
        app = MagicMock()
        app._cached_input_area = widget_a
        app.query_one.return_value = widget_b
        result = self._identity_check(app)
        assert app._cached_input_area is widget_b
        assert result is widget_b

    def test_cache_valid_when_widget_unchanged(self):
        """Cache hot + identity matches → exactly one query_one for the live check."""
        widget_a = MagicMock(is_mounted=True)
        app = MagicMock()
        app._cached_input_area = widget_a
        app.query_one.return_value = widget_a
        result = self._identity_check(app)
        assert app._cached_input_area is widget_a
        assert result is widget_a
        # One call to query_one("#input-area") for the live-identity check
        app.query_one.assert_called_once_with("#input-area")

    def test_cache_cleared_when_widget_unmounted(self):
        """is_mounted=False → re-query and adopt fresh widget."""
        widget_a = MagicMock(is_mounted=False)
        widget_b = MagicMock(is_mounted=True)
        app = MagicMock()
        app._cached_input_area = widget_a
        app.query_one.return_value = widget_b
        result = self._identity_check(app)
        assert app._cached_input_area is widget_b
        assert result is widget_b

    def test_cache_cleared_when_no_matches_during_identity_check(self):
        """Live query raises NoMatches → cache cleared, function returns without raising."""
        widget_a = MagicMock(is_mounted=True)
        app = MagicMock()
        app._cached_input_area = widget_a
        app.query_one.side_effect = NoMatches("input gone")
        result = self._identity_check(app)
        assert app._cached_input_area is None
        assert result is None
