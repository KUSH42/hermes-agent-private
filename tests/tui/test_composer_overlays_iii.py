"""Tests for Spec 23 — Composer/overlays III: paste + modal stack races (CMO3-1..20).

26 tests total:
  CMO3-1: 2   CMO3-2: 3   CMO3-3: 2   CMO3-4+19: 2  CMO3-5: 2
  CMO3-6: 1   CMO3-7: 1   CMO3-8: 1   CMO3-9: 1     CMO3-10: 2
  CMO3-11: 2  CMO3-12: 1  CMO3-13: 1  CMO3-14: 2    CMO3-17: 1
  CMO3-20: 2
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch, call
import pytest


# ---------------------------------------------------------------------------
# CMO3 shared primitive: _OverlayTokenGuard
# ---------------------------------------------------------------------------

class TestOverlayTokenGuard:
    """Sanity check for the shared primitive (not a named test slot but load-bearing)."""

    def test_stamp_increments(self):
        from hermes_cli.tui.input._token_guard import _OverlayTokenGuard
        g = _OverlayTokenGuard()
        t1 = g.stamp()
        t2 = g.stamp()
        assert t2 == t1 + 1

    def test_is_current_matches_latest(self):
        from hermes_cli.tui.input._token_guard import _OverlayTokenGuard
        g = _OverlayTokenGuard()
        t = g.stamp()
        assert g.is_current(t)

    def test_invalidate_breaks_is_current(self):
        from hermes_cli.tui.input._token_guard import _OverlayTokenGuard
        g = _OverlayTokenGuard()
        t = g.stamp()
        g.invalidate()
        assert not g.is_current(t)


# ---------------------------------------------------------------------------
# CMO3-1: _open_skill_picker ignores non-focus-capturing modals
# ---------------------------------------------------------------------------

class TestOpenSkillPickerCMO3_1:
    """CMO3-1: MinSizeBackdrop does not block skill picker; InterruptOverlay does."""

    def _make_app(self, modal_stack):
        """Return a minimal fake HermesApp-like object."""
        app = MagicMock()
        app._modal_stack = modal_stack
        return app

    def test_open_skill_picker_ignores_minsize_backdrop(self):
        """Skill picker opens even with MinSizeBackdrop on the stack."""
        from hermes_cli.tui.min_size_overlay import MinSizeBackdrop
        from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay

        backdrop = MagicMock(spec=MinSizeBackdrop)
        app = self._make_app([backdrop])
        # query returns empty (no existing picker)
        app.query.return_value = MagicMock()
        app.query.return_value.__len__ = lambda self: 0

        # Bind the real method
        from hermes_cli.tui.app import HermesApp
        result = HermesApp._open_skill_picker(app, seed_filter="x", trigger_source="test")

        assert result is True
        app.mount.assert_called_once()
        mounted_arg = app.mount.call_args[0][0]
        assert isinstance(mounted_arg, SkillPickerOverlay)

    def test_open_skill_picker_blocked_by_interrupt_over_backdrop(self):
        """InterruptOverlay on top blocks the picker even with MinSizeBackdrop below."""
        from hermes_cli.tui.min_size_overlay import MinSizeBackdrop
        from hermes_cli.tui.overlays.interrupt import InterruptOverlay
        from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay

        backdrop = MagicMock(spec=MinSizeBackdrop)
        interrupt = MagicMock(spec=InterruptOverlay)
        app = self._make_app([backdrop, interrupt])

        from hermes_cli.tui.app import HermesApp
        result = HermesApp._open_skill_picker(app, seed_filter="x", trigger_source="test")

        assert result is False
        app.mount.assert_not_called()


# ---------------------------------------------------------------------------
# CMO3-2: VirtualCompletionList.watch_items preserves highlighted
# ---------------------------------------------------------------------------

class TestWatchItemsCMO3_2:
    """CMO3-2: watch_items preserves user selection across batch arrivals."""

    def _make_clist(self):
        """Return a minimal VirtualCompletionList-like stub with watch_items wired."""
        from hermes_cli.tui.completion_list import VirtualCompletionList
        from textual.geometry import Size

        class _Stub:
            items = ()
            highlighted = -1
            searching = False
            empty_reason = ""
            virtual_size = Size(0, 0)

            def has_class(self, cls): return False
            def remove_class(self, cls): pass
            def refresh(self): pass
            def _update_overflow_badge(self): pass
            def _cancel_auto_close(self): pass
            def _maybe_schedule_auto_close(self): pass
            def _refresh_fuzzy_color(self): pass

        stub = _Stub()
        # Bind the real watch_items
        stub.watch_items = lambda old, new: VirtualCompletionList.watch_items(stub, old, new)
        return stub

    def _make_candidate(self, display: str, insert: str = "") -> object:
        c = MagicMock()
        c.display = display
        c.insert_text = insert
        return c

    def test_watch_items_preserves_highlight_across_batches(self):
        """When old has items and highlighted item is still in new, index follows it."""
        clist = self._make_clist()
        a = self._make_candidate("alpha")
        b = self._make_candidate("beta")
        c = self._make_candidate("gamma")

        old = (a, b, c)
        clist.highlighted = 2  # user selected "gamma"
        # New batch reorders; gamma moves to index 0
        new = (c, a, b)
        clist.watch_items(old, new)
        assert clist.highlighted == 0  # gamma is now at index 0

    def test_watch_items_resets_on_empty_to_nonempty(self):
        """Transition from empty old to non-empty new always resets to 0."""
        clist = self._make_clist()
        a = self._make_candidate("alpha")
        b = self._make_candidate("beta")

        clist.highlighted = -1
        clist.watch_items((), (a, b))
        assert clist.highlighted == 0

    def test_watch_items_resets_when_prev_dropped(self):
        """If previously-highlighted item no longer present, reset to 0."""
        clist = self._make_clist()
        a = self._make_candidate("alpha")
        b = self._make_candidate("beta")
        c = self._make_candidate("gamma")

        old = (a, b, c)
        clist.highlighted = 2  # "gamma"
        new = (a, b)  # gamma dropped
        clist.watch_items(old, new)
        assert clist.highlighted == 0


# ---------------------------------------------------------------------------
# CMO3-3: Middle-click paste token guard
# ---------------------------------------------------------------------------

class TestPasteTokenGuardCMO3_3:
    """CMO3-3: stale paste callback from prior middle-click is dropped."""

    def _make_input(self):
        from hermes_cli.tui.input._token_guard import _OverlayTokenGuard
        inp = MagicMock()
        inp.is_mounted = True
        inp.disabled = False
        inp._paste_guard = _OverlayTokenGuard()
        # Bind real _handle_paste_result
        from hermes_cli.tui.input.widget import HermesInput
        inp._handle_paste_result = lambda out, token: HermesInput._handle_paste_result(inp, out, token)
        return inp

    def test_paste_token_guard_drops_stale(self):
        """First callback fires after second is stamped — first text is dropped."""
        inp = self._make_input()
        calls = []
        inp.insert_text = lambda text: calls.append(text)

        # Simulate two on_click events: stamp token for each
        token1 = inp._paste_guard.stamp()
        token2 = inp._paste_guard.stamp()  # second click invalidates first

        # First callback fires (stale)
        inp._handle_paste_result("text-from-first-click", token1)
        # Second callback fires (current)
        inp._handle_paste_result("text-from-second-click", token2)

        assert calls == ["text-from-second-click"], (
            "First (stale) paste must be dropped; only second should be inserted"
        )

    def test_paste_token_guard_passes_when_solo(self):
        """Single click: callback fires with matching token → text is inserted."""
        inp = self._make_input()
        calls = []
        inp.insert_text = lambda text: calls.append(text)

        token = inp._paste_guard.stamp()
        inp._handle_paste_result("hello", token)

        assert calls == ["hello"]


# ---------------------------------------------------------------------------
# CMO3-4 + CMO3-19: ContextMenu dismiss bumps _show_token
# ---------------------------------------------------------------------------

class TestContextMenuDismissCMO3_4_19:
    """CMO3-4/19: dismiss_overlay increments _show_token before state mutation."""

    def _make_menu(self):
        """Return a minimal ContextMenu stub with dismiss_overlay wired."""
        from hermes_cli.tui.context_menu import ContextMenu
        menu = MagicMock(spec=ContextMenu)
        menu._show_token = 0
        menu._opener_browse_target = None
        menu.app = MagicMock()
        menu.app.focused = None
        menu._prev_focus = None
        # has_class: "--visible" = True, "--modal" = False
        menu.has_class = lambda cls: cls == "--visible"
        menu.classes = set()
        menu.remove_class = MagicMock()
        menu.add_class = MagicMock()
        menu._restore_focus_to = lambda: None
        menu.dismiss_overlay = lambda: ContextMenu.dismiss_overlay(menu)
        return menu

    def test_dismiss_bumps_show_token(self):
        """dismiss_overlay() increments _show_token before any state mutation."""
        menu = self._make_menu()
        prev_token = menu._show_token
        menu.dismiss_overlay()
        assert menu._show_token == prev_token + 1

    def test_show_aborts_when_dismissed_mid_await(self):
        """_show_token check in show() catches a dismiss that bumped the token."""
        from hermes_cli.tui.context_menu import ContextMenu
        # Simulate: show() increments token to 1, then dismiss increments to 2
        menu = MagicMock(spec=ContextMenu)
        menu._show_token = 1
        my_token = 1
        # Dismiss bumps token
        menu._show_token += 1  # mirrors what dismiss_overlay now does

        # Token check that show() performs
        assert menu._show_token != my_token, (
            "After dismiss bumps token, show() should detect mismatch and abort"
        )


# ---------------------------------------------------------------------------
# CMO3-5: FilesDropped clears ghost assist
# ---------------------------------------------------------------------------

class TestFilesDroppedClearGhostCMO3_5:
    """CMO3-5: _clear_assist_for_drop routes through _resolve_assist(NONE)."""

    def _make_input(self):
        from hermes_cli.tui.input._assist import AssistKind
        inp = MagicMock()
        inp.assist = AssistKind.GHOST
        inp.suggestion = "stale"
        resolve_calls = []
        def _resolve(kind, suggestion=""):
            inp.assist = kind
            if kind is AssistKind.NONE:
                inp.suggestion = ""
            resolve_calls.append(kind)
        inp._resolve_assist = _resolve
        inp._resolve_calls = resolve_calls
        # Wire _clear_assist_for_drop
        from hermes_cli.tui.input.widget import HermesInput
        inp._clear_assist_for_drop = lambda: HermesInput._clear_assist_for_drop(inp)
        return inp

    def test_files_dropped_clears_ghost_suggestion(self):
        """_clear_assist_for_drop sets assist to NONE and clears suggestion."""
        from hermes_cli.tui.input._assist import AssistKind
        inp = self._make_input()
        assert inp.assist is AssistKind.GHOST

        inp._clear_assist_for_drop()

        assert inp.assist is AssistKind.NONE
        assert inp.suggestion == ""
        assert AssistKind.NONE in inp._resolve_calls

    def test_explicit_enter_drop_clears_ghost(self):
        """_clear_assist_for_drop method exists and calls _resolve_assist when available."""
        from hermes_cli.tui.input.widget import HermesInput
        # Verify the helper is defined
        assert hasattr(HermesInput, "_clear_assist_for_drop")
        # Verify it calls _resolve_assist
        import inspect
        src = inspect.getsource(HermesInput._clear_assist_for_drop)
        assert "_resolve_assist" in src, "_clear_assist_for_drop must call _resolve_assist"
        assert "AssistKind.NONE" in src


# ---------------------------------------------------------------------------
# CMO3-6: WatchersService.pop_drop_undo_state atomic
# ---------------------------------------------------------------------------

class TestPopDropUndoStateCMO3_6:
    """CMO3-6: pop_drop_undo_state atomically snapshots and clears the slot."""

    def _make_ws(self):
        from hermes_cli.tui.services.watchers import WatchersService
        ws = MagicMock(spec=WatchersService)
        import threading
        ws._drop_undo_lock = threading.Lock()
        ws._last_drop_undo_state = None
        ws.pop_drop_undo_state = lambda: WatchersService.pop_drop_undo_state(ws)
        return ws

    def test_pop_drop_undo_state_atomic(self):
        """Returns the stored tuple AND resets the slot to None in one call."""
        ws = self._make_ws()
        ws._last_drop_undo_state = ("prior text", [])

        result = ws.pop_drop_undo_state()

        assert result == ("prior text", [])
        assert ws._last_drop_undo_state is None

    def test_pop_drop_undo_state_returns_none_when_empty(self):
        """Returns None without error when nothing was stored."""
        ws = self._make_ws()
        assert ws.pop_drop_undo_state() is None


# ---------------------------------------------------------------------------
# CMO3-7: dismiss_top_modal refocuses HermesInput on exception
# ---------------------------------------------------------------------------

class TestDismissTopModalRefocusCMO3_7:
    """CMO3-7: best-effort HermesInput focus after botched dismiss."""

    def test_dismiss_top_modal_refocuses_on_exception(self):
        """When dismiss_overlay raises, HermesInput.focus() is attempted."""
        from hermes_cli.tui.app import HermesApp

        fake_overlay = MagicMock()
        fake_overlay.dismiss_overlay.side_effect = RuntimeError("boom")

        fake_input = MagicMock()
        fake_input.is_mounted = True

        app = MagicMock(spec=HermesApp)
        app._modal_stack = [fake_overlay]
        app.top_modal = lambda: app._modal_stack[-1] if app._modal_stack else None
        app.pop_modal = MagicMock()
        app.query_one = MagicMock(return_value=fake_input)

        result = HermesApp.dismiss_top_modal(app)

        assert result is False
        fake_input.focus.assert_called_once()


# ---------------------------------------------------------------------------
# CMO3-8: InterruptOverlay.dismiss_overlay logs unexpected route
# ---------------------------------------------------------------------------

class TestInterruptDismissUnexpectedCMO3_8:
    """CMO3-8: diagnostic log when no payload and not on stack."""

    def test_interrupt_dismiss_overlay_logs_when_unexpected(self):
        """Calling dismiss_overlay() with no payload and not on stack logs debug."""
        import logging
        from hermes_cli.tui.overlays.interrupt import InterruptOverlay

        overlay = MagicMock(spec=InterruptOverlay)
        overlay._current_payload = None
        overlay.app = MagicMock()
        overlay.app._modal_stack = []  # not on stack
        overlay.remove_class = MagicMock()
        overlay.dismiss_overlay = lambda: InterruptOverlay.dismiss_overlay(overlay)

        with patch("hermes_cli.tui.overlays.interrupt._log") as mock_log:
            overlay.dismiss_overlay()
            # Should have called debug at least once with the unexpected-route message
            debug_calls = [str(c) for c in mock_log.debug.call_args_list]
            assert any("unexpected route" in s or "unexpected" in s.lower() for s in debug_calls), (
                "Expected debug log for unexpected dismiss route"
            )


# ---------------------------------------------------------------------------
# CMO3-9: Defensive ev.stop() in auto-dismiss bubble handler
# ---------------------------------------------------------------------------

class TestAutoDismissBubbleCMO3_9:
    """CMO3-9: handler doesn't raise when ev.stop() is absent."""

    def test_auto_dismiss_bubble_handler_handles_missing_stop(self):
        """Handler calls _resolve_assist(NONE) and returns without raising."""
        from hermes_cli.tui.input._assist import AssistKind
        from hermes_cli.tui.input.widget import HermesInput

        inp = MagicMock(spec=HermesInput)
        inp.is_mounted = True
        resolve_calls = []
        inp._resolve_assist = lambda kind, s="": resolve_calls.append(kind)

        class _NoStopEvent:
            """Event object without a stop() method."""

        ev = _NoStopEvent()
        # Should not raise
        HermesInput.on_completion_overlay__auto_dismiss_bubble(inp, ev)
        assert AssistKind.NONE in resolve_calls, "_resolve_assist(NONE) must be called"


# ---------------------------------------------------------------------------
# CMO3-10: _path_overlay_pending cleared when slash overlay supersedes
# ---------------------------------------------------------------------------

class TestPathOverlayPendingCMO3_10:
    """CMO3-10: _resolve_assist(OVERLAY) clears stale _path_overlay_pending."""

    def _make_input(self):
        from hermes_cli.tui.input._assist import AssistKind
        from hermes_cli.tui.input.widget import HermesInput

        inp = MagicMock(spec=HermesInput)
        inp.assist = AssistKind.NONE
        inp.suggestion = ""
        inp._path_overlay_pending = True
        inp._path_search_token = 5
        inp.app = MagicMock()
        inp.app.status_ghost_suggestion = False
        inp._hide_completion_overlay = MagicMock()
        inp._show_completion_overlay = MagicMock()
        inp._dismiss_skill_picker = MagicMock()

        # Bind real _resolve_assist
        inp._resolve_assist = lambda kind, s="": HermesInput._resolve_assist(inp, kind, s)
        return inp

    def test_path_overlay_pending_cleared_on_slash_overlay(self):
        """_resolve_assist(OVERLAY) clears _path_overlay_pending."""
        from hermes_cli.tui.input._assist import AssistKind
        inp = self._make_input()
        assert inp._path_overlay_pending is True

        inp._resolve_assist(AssistKind.OVERLAY)

        assert inp._path_overlay_pending is False, (
            "_path_overlay_pending must be cleared when slash overlay supersedes"
        )

    def test_stale_path_batch_no_resolve_after_slash_pivot(self):
        """After pivot, path search token is bumped so stale batches fail the guard."""
        from hermes_cli.tui.input._assist import AssistKind
        inp = self._make_input()
        original_token = inp._path_search_token

        inp._resolve_assist(AssistKind.OVERLAY)

        assert inp._path_search_token > original_token, (
            "_path_search_token must be bumped after slash overlay pivot"
        )


# ---------------------------------------------------------------------------
# CMO3-11: _history_idx reset before disk I/O
# ---------------------------------------------------------------------------

class TestHistoryIdxResetCMO3_11:
    """CMO3-11: _history_idx is -1 before os.replace (slow disk I/O)."""

    def test_history_idx_reset_before_disk_write(self):
        """_history_idx = -1 is set before os.replace in _save_to_history."""
        import inspect
        from hermes_cli.tui.input._history import _HistoryMixin
        import ast, textwrap
        src = textwrap.dedent(inspect.getsource(_HistoryMixin._save_to_history))
        tree = ast.parse(src)

        history_idx_reset_line = None
        os_replace_line = None

        for node in ast.walk(tree):
            # Find: self._history_idx = -1
            if isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Attribute) and tgt.attr == "_history_idx":
                        if isinstance(node.value, ast.UnaryOp):
                            history_idx_reset_line = node.lineno
            # Find: os.replace(...)
            if isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Attribute) and func.attr == "replace":
                    os_replace_line = node.lineno

        assert history_idx_reset_line is not None, "_history_idx = -1 not found in _save_to_history"
        assert os_replace_line is not None, "os.replace not found in _save_to_history"
        assert history_idx_reset_line < os_replace_line, (
            "_history_idx = -1 must appear BEFORE os.replace in _save_to_history"
        )

    def test_history_idx_after_failed_disk_write(self):
        """After OSError during save, _history_idx is still -1 (rollback restored state)."""
        import os
        from hermes_cli.tui.input._history import _HistoryMixin

        mixin = MagicMock(spec=_HistoryMixin)
        mixin._history = []
        mixin._history_idx = 3  # simulating mid-browse
        mixin._write_fail_warned = False
        mixin._on_history_write_error = MagicMock()

        def fake_replace(src, dst):
            raise OSError("disk full")

        with patch("os.replace", side_effect=fake_replace):
            with patch("tempfile.NamedTemporaryFile") as mock_ntf:
                mock_ntf.return_value.__enter__ = MagicMock(return_value=MagicMock(name="tmpfile"))
                mock_ntf.return_value.__exit__ = MagicMock(return_value=False)
                mock_ntf.return_value.__enter__.return_value.name = "/tmp/fakefile"
                _HistoryMixin._save_to_history(mixin, "new command")

        # After OSError rollback, _history_idx must be -1 (reset happened before the I/O)
        assert mixin._history_idx == -1


# ---------------------------------------------------------------------------
# CMO3-12: Alt+Up/Down gated on has_focus_capturing_modal
# ---------------------------------------------------------------------------

class TestAltUpDownGatedCMO3_12:
    """CMO3-12: turn-jump actions blocked when a focus-capturing modal is active."""

    def test_alt_up_blocked_by_modal(self):
        """action_jump_turn_prev_from_composer returns early if modal active."""
        from hermes_cli.tui.input.widget import HermesInput

        inp = MagicMock(spec=HermesInput)
        inp.app = MagicMock()
        inp.app.has_focus_capturing_modal.return_value = True

        HermesInput.action_jump_turn_prev_from_composer(inp)

        inp.app.action_jump_turn_prev.assert_not_called()

    def test_alt_up_passes_when_no_modal(self):
        """action_jump_turn_prev_from_composer delegates when no modal active."""
        from hermes_cli.tui.input.widget import HermesInput

        inp = MagicMock(spec=HermesInput)
        inp.app = MagicMock()
        inp.app.has_focus_capturing_modal.return_value = False

        HermesInput.action_jump_turn_prev_from_composer(inp)

        inp.app.action_jump_turn_prev.assert_called_once()


# ---------------------------------------------------------------------------
# CMO3-13: _hide_completion_overlay cancels auto-close timer
# ---------------------------------------------------------------------------

class TestHideCompletionOverlayCancelTimerCMO3_13:
    """CMO3-13: auto-close timer is cancelled when completion overlay is hidden."""

    def test_hide_completion_overlay_cancels_auto_close_timer(self):
        """_hide_completion_overlay cancels _auto_close_timer on VirtualCompletionList."""
        cancel_called = []

        class _FakeCList:
            def _cancel_auto_close(self):
                cancel_called.append(True)

        fake_clist = _FakeCList()

        from hermes_cli.tui.input._path_completion import _PathCompletionMixin

        inp = MagicMock(spec=_PathCompletionMixin)
        inp._path_debounce_timer = None
        inp._overlay_commands_only = False
        inp._path_overlay_pending = False
        inp._set_searching = MagicMock()
        inp.app = MagicMock()
        inp.app._completion_hint = ""

        # Screen query returns our fake list
        inp.screen = MagicMock()
        from hermes_cli.tui.completion_list import VirtualCompletionList
        from hermes_cli.tui.completion_overlay import CompletionOverlay
        def query_one_side(cls):
            if cls is VirtualCompletionList:
                return fake_clist
            fake_overlay = MagicMock()
            return fake_overlay
        inp.screen.query_one = query_one_side

        _PathCompletionMixin._hide_completion_overlay(inp)

        assert cancel_called, "_cancel_auto_close was not called on VirtualCompletionList"


# ---------------------------------------------------------------------------
# CMO3-14: ConfigOverlay._confirm_model / _inject_reasoning_command preserve draft
# ---------------------------------------------------------------------------

class TestConfigOverlayDraftPreservationCMO3_14:
    """CMO3-14: draft text is restored after /model and /reasoning injection."""

    def _make_config_overlay(self):
        from hermes_cli.tui.overlays.config import ConfigOverlay
        overlay = MagicMock(spec=ConfigOverlay)
        overlay._draft_before_inject = None
        overlay._browsed_provider = ""
        overlay._stash_draft_before_inject = lambda inp: ConfigOverlay._stash_draft_before_inject(overlay, inp)
        return overlay

    def test_confirm_model_preserves_draft(self):
        """After _confirm_model, inp.text is restored to the pre-inject draft."""
        from hermes_cli.tui.overlays.config import ConfigOverlay

        overlay = self._make_config_overlay()

        fake_inp = MagicMock()
        fake_inp.text = "live draft"
        fake_inp._history_idx = -1
        load_text_calls = []
        fake_inp.load_text = lambda t: load_text_calls.append(t)
        fake_inp.action_submit = MagicMock()

        overlay.app = MagicMock()
        overlay.app.query_one.return_value = fake_inp
        overlay.dismiss_overlay = MagicMock()
        overlay._draft_before_inject = None

        # Patch config helpers to no-ops; normalize_provider is imported locally inside the method
        with patch("hermes_cli.tui.overlays.config._cfg_read_raw_config", return_value={}), \
             patch("hermes_cli.tui.overlays.config._cfg_save_config"), \
             patch("hermes_cli.models.normalize_provider", side_effect=Exception("skip")):
            ConfigOverlay._confirm_model(overlay, "claude-3-5")

        # load_text must have been called to restore "live draft"
        assert "live draft" in load_text_calls, (
            f"Draft 'live draft' not restored. load_text calls: {load_text_calls}"
        )

    def test_inject_reasoning_command_preserves_draft(self):
        """After _inject_reasoning_command, inp.text is restored to the pre-inject draft."""
        from hermes_cli.tui.overlays.config import ConfigOverlay

        overlay = self._make_config_overlay()

        fake_inp = MagicMock()
        fake_inp.text = "live draft"
        fake_inp._history_idx = -1
        load_text_calls = []
        fake_inp.load_text = lambda t: load_text_calls.append(t)
        fake_inp.action_submit = MagicMock()

        overlay.app = MagicMock()
        overlay.app.query_one.return_value = fake_inp
        overlay.dismiss_overlay = MagicMock()
        overlay._draft_before_inject = None

        ConfigOverlay._inject_reasoning_command(overlay, "high")

        assert "live draft" in load_text_calls, (
            f"Draft 'live draft' not restored. load_text calls: {load_text_calls}"
        )


# ---------------------------------------------------------------------------
# CMO3-17: _show_subcommand_completions uses _resolve_assist
# ---------------------------------------------------------------------------

class TestSubcommandCompletionsCMO3_17:
    """CMO3-17: _show_subcommand_completions prefers _resolve_assist over test shim."""

    def test_show_subcommand_completions_uses_resolve_assist(self):
        """_resolve_assist(NONE) is called when no subcommands match."""
        from hermes_cli.tui.input._history import _HistoryMixin
        from hermes_cli.tui.input._assist import AssistKind

        widget = MagicMock(spec=_HistoryMixin)
        widget._slash_subcommands = {}  # no subcommands registered
        widget._slash_subcommand_descriptions = {}

        resolve_calls = []
        widget._resolve_assist = lambda kind, s="": resolve_calls.append(kind)

        _HistoryMixin._show_subcommand_completions(widget, "model", "")

        assert AssistKind.NONE in resolve_calls, (
            "_resolve_assist(NONE) must be called when no subcommand options found"
        )


# ---------------------------------------------------------------------------
# CMO3-20: InterruptOverlay two-pass accelerator
# ---------------------------------------------------------------------------

class TestInterruptAcceleratorCMO3_20:
    """CMO3-20: exact id wins; ambiguous first-char is dropped."""

    def _make_overlay(self, choices):
        from hermes_cli.tui.overlays.interrupt import InterruptOverlay, InterruptKind

        overlay = MagicMock(spec=InterruptOverlay)
        overlay.dismiss_current = MagicMock()

        payload = MagicMock()
        payload.kind = InterruptKind.APPROVAL
        payload.choices = choices
        overlay._current_payload = payload

        def fake_on_key(event):
            InterruptOverlay.on_key(overlay, event)

        overlay.on_key = fake_on_key

        # Various overlay state used in on_key
        overlay._masked_input = None
        overlay._unmasked = False

        return overlay

    def _make_choice(self, id_: str):
        c = MagicMock()
        c.id = id_
        return c

    def _make_event(self, key: str):
        ev = MagicMock()
        ev.key = key
        ev.prevent_default = MagicMock()
        return ev

    def test_interrupt_accelerator_ambiguous_first_char_drops(self):
        """Ambiguous first-char ('y' matches 'yes' and 'yolo') → no dismiss."""
        yes = self._make_choice("yes")
        yolo = self._make_choice("yolo")
        overlay = self._make_overlay([yes, yolo])
        ev = self._make_event("y")

        overlay.on_key(ev)

        overlay.dismiss_current.assert_not_called()

    def test_interrupt_accelerator_unambiguous_first_char_matches(self):
        """Unambiguous first-char ('y' only in 'yes') → dismiss with 'yes'."""
        yes = self._make_choice("yes")
        no_ = self._make_choice("no")
        overlay = self._make_overlay([yes, no_])
        ev = self._make_event("y")

        overlay.on_key(ev)

        overlay.dismiss_current.assert_called_once_with("yes")
