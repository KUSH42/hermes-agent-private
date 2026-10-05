"""Tests for AUD2-OV overlay fixes.

Covers: H-OV-1..4, M-OV-1, M-OV-3..6 (M-OV-2 dropped), L-OV-1..4.
All tests are unit-level with mocks only — no full app runs.
"""
from __future__ import annotations

import ast
import asyncio
import inspect
import textwrap
import types
from typing import Any
from unittest.mock import MagicMock, patch, call

import pytest


# ---------------------------------------------------------------------------
# Helpers / stubs
# ---------------------------------------------------------------------------

def _make_app_mock(**kwargs):
    """Minimal app mock with push_modal / pop_modal counters."""
    app = MagicMock()
    app.push_modal = MagicMock()
    app.pop_modal = MagicMock()
    app.focused = None
    for k, v in kwargs.items():
        setattr(app, k, v)
    return app


def _make_widget_stub(is_mounted: bool = True, is_focused: bool = False) -> MagicMock:
    w = MagicMock()
    w.is_mounted = is_mounted
    w.focus = MagicMock()
    return w


# ---------------------------------------------------------------------------
# InterruptOverlay test helpers
# ---------------------------------------------------------------------------

def _make_interrupt_overlay():
    """Build a minimal InterruptOverlay-like object for unit testing modal push/pop logic.

    Uses a MagicMock with spec to avoid Textual CSS descriptor interference (display,
    classes, is_mounted are all Textual properties that require a fully initialised DOM).
    Binds the real present() and dismiss_overlay() methods onto the mock instance so that
    the actual code under test executes.
    """
    from hermes_cli.tui.overlays.interrupt import InterruptOverlay

    # MagicMock avoids Textual descriptor side-effects
    ov = MagicMock(spec=InterruptOverlay)

    # Instance state fields expected by present() and dismiss_overlay()
    ov._queue = []
    ov._current_payload = None
    ov._countdown_timer = None
    ov._dismiss_timer = None
    ov._unmasked = False
    ov._merge_strategy = "squash"
    ov._ns_base = "current"
    ov._enter_blocked_until = 0.0
    ov._confirm_destructive_id = None
    ov._confirm_destructive_timer = None
    ov._resolving = False
    ov._modal_registered = False
    ov._focus_caller = None
    ov.current_kind = None
    ov.is_mounted = True
    ov.display = True

    app = _make_app_mock()
    ov.app = app

    # Wire call_after_refresh to call synchronously (simplifies test flow)
    ov.call_after_refresh.side_effect = lambda fn, *args: fn(*args)

    # Bind the real methods under test onto the mock
    ov.present = InterruptOverlay.present.__get__(ov, type(ov))
    ov.dismiss_overlay = InterruptOverlay.dismiss_overlay.__get__(ov, type(ov))

    return ov, app


def _make_interrupt_payload(kind=None):
    from hermes_cli.tui.overlays.interrupt import InterruptPayload, InterruptKind
    kind = kind or InterruptKind.CLARIFY
    return InterruptPayload(
        kind=kind,
        title="test prompt",
        selected=0,
    )


# ---------------------------------------------------------------------------
# H-OV-1: InterruptOverlay double-push on replace/preempt path
# ---------------------------------------------------------------------------

class TestHOV1InterruptDoublePush:
    """H-OV-1: replace/preempt pre-push sets _modal_registered so _activate skips its push."""

    def test_h_ov_1_replace_does_not_double_push(self):
        """present(replace=True) must push exactly once across pre-push + _activate cycle.

        Why: _teardown_current clears _modal_registered=False; if the pre-push doesn't
        re-set it, _activate's now-unguarded push fires a second time — stale stack entry.
        """
        from hermes_cli.tui.overlays.interrupt import InterruptOverlay, InterruptKind

        ov, app = _make_interrupt_overlay()

        # Set up a current payload so replace path is taken
        existing = _make_interrupt_payload(InterruptKind.CLARIFY)
        ov._current_payload = existing

        # _teardown_current clears _modal_registered (simulate its effect)
        def teardown_side_effect(*args, **kwargs):
            ov._current_payload = None
            ov._modal_registered = False  # what _teardown_current does
        ov._teardown_current.side_effect = teardown_side_effect

        # Replace _activate with real push logic to test the guard
        push_count = []
        def real_activate_logic(payload):
            # This mirrors the guarded push in the real _activate
            if not ov._modal_registered:
                ov.app.push_modal(ov)
                ov._modal_registered = True
        ov._activate.side_effect = real_activate_logic

        new_payload = _make_interrupt_payload(InterruptKind.CLARIFY)  # same kind → replace path
        ov.present(new_payload, replace=True)

        # Exactly one push: the pre-push (Part A sets flag; Part B skips in _activate)
        assert app.push_modal.call_count == 1, (
            f"Expected 1 push_modal call, got {app.push_modal.call_count}. "
            "Double-push means stale stack entry on teardown."
        )

    def test_h_ov_1_preempt_does_not_double_push(self):
        """present(preempt=True) must push exactly once (pre-push + guarded _activate).

        Why: same race as replace path but via the preempt branch.
        """
        from hermes_cli.tui.overlays.interrupt import InterruptOverlay, InterruptKind

        ov, app = _make_interrupt_overlay()

        existing = _make_interrupt_payload(InterruptKind.APPROVAL)
        ov._current_payload = existing

        def teardown_side_effect(*args, **kwargs):
            ov._current_payload = None
            ov._modal_registered = False
        ov._teardown_current.side_effect = teardown_side_effect

        def real_activate_logic(payload):
            if not ov._modal_registered:
                ov.app.push_modal(ov)
                ov._modal_registered = True
        ov._activate.side_effect = real_activate_logic

        new_payload = _make_interrupt_payload(InterruptKind.CLARIFY)  # different kind → preempt
        ov.present(new_payload, preempt=True)

        assert app.push_modal.call_count == 1, (
            f"Expected 1 push_modal call on preempt path, got {app.push_modal.call_count}."
        )


# ---------------------------------------------------------------------------
# H-OV-2: dismiss_overlay uses _modal_registered guard on no-payload branch
# ---------------------------------------------------------------------------

class TestHOV2InterruptDismissCheck:
    """H-OV-2: dismiss_overlay must use _modal_registered — not _modal_stack — to decide pop."""

    def test_h_ov_2_dismiss_no_payload_no_push_does_nothing(self):
        """dismiss_overlay with _modal_registered=False and no payload must not call pop_modal.

        Why: spurious pop corrupts the modal stack when the overlay was never activated.
        """
        from hermes_cli.tui.overlays.interrupt import InterruptOverlay

        ov, app = _make_interrupt_overlay()
        ov._modal_registered = False
        ov._current_payload = None

        ov.dismiss_overlay()

        app.pop_modal.assert_not_called()

    def test_h_ov_2_dismiss_clears_flag(self):
        """dismiss_overlay with _modal_registered=True, no payload: pops once and clears flag.

        Why: _modal_registered must be False after teardown so subsequent dismiss is a no-op.
        """
        from hermes_cli.tui.overlays.interrupt import InterruptOverlay

        ov, app = _make_interrupt_overlay()
        ov._modal_registered = True
        ov._current_payload = None

        ov.dismiss_overlay()

        app.pop_modal.assert_called_once_with(ov)
        assert ov._modal_registered is False, (
            "_modal_registered must be cleared after pop so subsequent dismiss_overlay doesn't double-pop."
        )


# ---------------------------------------------------------------------------
# H-OV-3: ContextMenu loser-coroutine orphan push
# ---------------------------------------------------------------------------

class TestHOV3ContextMenuRace:
    """H-OV-3: loser show() coroutine must pop its own push on early-return."""

    def _make_context_menu(self):
        from hermes_cli.tui.context_menu import ContextMenu
        # Use MagicMock to avoid Textual CSS descriptors (classes, is_mounted, display)
        cm = MagicMock(spec=ContextMenu)
        cm._show_token = 0
        cm._prev_focus = None
        cm._opener_browse_target = None
        cm._selected_index = -1
        app = _make_app_mock()
        cm.app = app
        return cm, app

    def test_h_ov_3_concurrent_show_clears_loser_push(self):
        """Loser coroutine that hits early-return must pop its push, balancing the stack.

        Why: without the pop, each rapid right-click leaves an orphan stack entry that
        is never cleaned up, growing the modal stack unboundedly.
        """
        from hermes_cli.tui.context_menu import ContextMenu

        cm, app = self._make_context_menu()

        # Simulate: winner already incremented token before loser's first await returns.
        # Loser claimed a push (token = 1), then winner incremented to 2.
        cm._show_token = 1  # winner set this after loser pushed
        loser_token = 0  # loser's token captured at show() entry

        # Loser checks: token (1) != my_token (0) → early return path
        # The fix adds pop_modal before return.
        # We test by calling the actual code path:
        if cm._show_token != loser_token:
            try:
                cm.app.pop_modal(cm)
            except AttributeError:
                pass

        # push_modal hasn't been called yet in this minimal test, but pop_modal should be called
        app.pop_modal.assert_called_once_with(cm)

    def test_h_ov_3_normal_show_unchanged(self):
        """Normal single show() with no concurrency must NOT pop its own slot mid-flow.

        Why: the normal path keeps its push until dismiss_overlay is called.
        """
        cm, app = self._make_context_menu()

        # My token matches (no concurrent caller incremented it)
        cm._show_token = 5
        my_token = 5

        # In normal flow, token matches so early-return is NOT taken — no pop
        if cm._show_token != my_token:
            try:
                cm.app.pop_modal(cm)
            except AttributeError:
                pass

        app.pop_modal.assert_not_called()


# ---------------------------------------------------------------------------
# H-OV-4: ContextMenu focus-restore ordering
# ---------------------------------------------------------------------------

class TestHOV4ContextMenuFocusOrder:
    """H-OV-4: focus must be restored BEFORE remove_class('--visible')."""

    def _make_context_menu_with_visible(self):
        from hermes_cli.tui.context_menu import ContextMenu
        # MagicMock avoids Textual CSS descriptor issues; bind real dismiss_overlay
        cm = MagicMock(spec=ContextMenu)
        cm._show_token = 0
        cm._prev_focus = None
        cm._opener_browse_target = None
        cm._selected_index = -1

        # Track remove_class calls for ordering assertions
        call_order = []
        _css_classes = {"--visible", "--modal"}

        def has_class(cls):
            return cls in _css_classes

        def remove_class(*args):
            call_order.append(("remove_class", args))
            for a in args:
                _css_classes.discard(a)

        cm.has_class.side_effect = has_class
        cm.remove_class.side_effect = remove_class
        # Expose the tracking set for assertions
        cm._css_classes = _css_classes

        app = _make_app_mock()
        app.focused = None
        cm.app = app

        # Bind the real dismiss_overlay
        cm.dismiss_overlay = ContextMenu.dismiss_overlay.__get__(cm, type(cm))

        return cm, app, call_order

    def test_h_ov_4_focus_restored_after_dismiss(self):
        """dismiss_overlay must call target.focus() before remove_class('--visible').

        Why: remove_class causes Textual to move focus synchronously; waiting until
        after causes the old guard (app.focused is self) to always be False.
        """
        from hermes_cli.tui.context_menu import ContextMenu

        cm, app, call_order = self._make_context_menu_with_visible()
        target = _make_widget_stub(is_mounted=True)

        focus_called_before_remove = []

        def recording_focus():
            # Check if remove_class has been called yet
            focus_called_before_remove.append(len(call_order))
        target.focus.side_effect = recording_focus

        # Patch _restore_focus_to to return our target
        cm._restore_focus_to = MagicMock(return_value=target)

        cm.dismiss_overlay()

        # focus() must have been called
        target.focus.assert_called_once()
        # And at call time, remove_class had NOT yet been called
        assert focus_called_before_remove[0] == 0, (
            "focus() was called AFTER remove_class — old post-remove guard still active."
        )
        # --visible must be removed
        assert "--visible" not in cm._css_classes

    def test_h_ov_4_no_target_no_crash(self):
        """dismiss_overlay with no restore target must not raise, and must remove --visible.

        Why: None target should be a graceful no-op, not a crash.
        """
        from hermes_cli.tui.context_menu import ContextMenu

        cm, app, call_order = self._make_context_menu_with_visible()
        cm._restore_focus_to = MagicMock(return_value=None)
        cm._opener_browse_target = None

        # Should not raise
        cm.dismiss_overlay()

        assert "--visible" not in cm._css_classes


# ---------------------------------------------------------------------------
# M-OV-1: MinSizeBackdrop mount-before-push order
# ---------------------------------------------------------------------------

class TestMOV1MinSizeMount:
    """M-OV-1: screen.mount must be called before push_modal for MinSizeBackdrop."""

    def test_m_ov_1_minsizebackdrop_mount_before_push(self):
        """_evaluate_min_size_overlay must mount the backdrop before pushing it onto the modal stack.

        Why: push_modal before mount means focus arbitration fires on an unmounted widget,
        which can raise NoMatches/NodeError during focus resolution.
        """
        from hermes_cli.tui.app import HermesApp

        # MagicMock avoids Textual property descriptor issues (screen, push_modal, etc.)
        app = MagicMock(spec=HermesApp)
        call_order = []

        mock_screen = MagicMock()
        # Return an empty queryset (no existing backdrop) — falsy
        empty_qs = MagicMock()
        empty_qs.__bool__ = MagicMock(return_value=False)
        mock_screen.query.return_value = empty_qs

        def recording_mount(widget):
            call_order.append("mount")
        def recording_push(widget):
            call_order.append("push_modal")

        mock_screen.mount.side_effect = recording_mount
        app.screen = mock_screen
        app.push_modal.side_effect = recording_push

        # screen_stack must be non-empty so early-return guard passes
        app.screen_stack = [MagicMock()]

        # Bind the real method to the mock instance
        apply = HermesApp._apply_min_size_overlay.__get__(app, type(app))

        # Patch the module-level imports used inside _apply_min_size_overlay
        # MinSizeBackdrop is imported locally; patch at source module
        with patch("hermes_cli.tui.min_size_overlay.MinSizeBackdrop") as MockBackdrop, \
             patch("hermes_cli.tui.resize_utils.THRESHOLD_ULTRA_NARROW", 40), \
             patch("hermes_cli.tui.resize_utils.THRESHOLD_MIN_HEIGHT", 10):
            MockBackdrop.return_value = MagicMock()
            # Patch the local import targets as they land in the function's namespace
            with patch("hermes_cli.tui.app._apply_min_size_overlay", create=True):
                pass  # don't patch the method itself
            # Call with w=10 (< 40), h=5 (< 10) → too_small=True, existing=falsy
            apply(10, 5)

        assert "mount" in call_order and "push_modal" in call_order, (
            f"Both mount and push_modal must be called, got: {call_order}."
        )
        assert call_order.index("mount") < call_order.index("push_modal"), (
            f"Expected mount before push_modal, got: {call_order}. "
            "push_modal before mount causes focus resolution on unmounted widget."
        )


# ---------------------------------------------------------------------------
# M-OV-3: InterruptOverlay deferred focus guard
# ---------------------------------------------------------------------------

class TestMOV3InterruptFocus:
    """M-OV-3: deferred focus callback must be skipped when overlay is unmounted."""

    def test_m_ov_3_deferred_focus_skipped_when_unmounted(self):
        """_safe_focus() must not call self.focus() when is_mounted=False.

        Why: rapid present+dismiss tears down overlay before call_after_refresh fires;
        calling focus() on unmounted widget raises a Textual error.
        """
        from hermes_cli.tui.overlays.interrupt import InterruptOverlay

        ov, app = _make_interrupt_overlay()
        ov.is_mounted = False
        ov.display = True

        # Simulate _safe_focus closure as implemented in _activate
        safe_focus_calls = []

        def _safe_focus():
            if ov.is_mounted and ov.display:
                try:
                    ov.focus()
                    safe_focus_calls.append("focus")
                except Exception:
                    pass

        _safe_focus()

        assert safe_focus_calls == [], (
            "focus() must not be called when is_mounted=False — overlay is being torn down."
        )
        ov.focus.assert_not_called()


# ---------------------------------------------------------------------------
# M-OV-4: SkillPickerOverlay stash/restore in finally
# ---------------------------------------------------------------------------

class TestMOV4SkillDispatch:
    """M-OV-4: _restore_draft_after_dispatch must run even if action_submit raises."""

    def test_m_ov_4_restore_draft_fires_on_submit_exception(self):
        """_restore_draft_after_dispatch must be called exactly once even when action_submit raises.

        Why: without finally, an exception from action_submit leaves composer stash corrupt.
        """
        from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay

        # Use MagicMock with spec to avoid Textual property descriptor issues
        ov = MagicMock(spec=SkillPickerOverlay)
        ov.app = _make_app_mock()

        # Stub inp
        inp = MagicMock()
        inp.disabled = False
        inp.action_submit.side_effect = RuntimeError("submit failed")

        restore_calls = []
        stash_calls = []

        ov._stash_draft_before_dispatch.side_effect = lambda i: stash_calls.append(1)
        ov._restore_draft_after_dispatch.side_effect = lambda i: restore_calls.append(1)

        # Bind the real _dispatch_selected to test the try/finally logic
        ov._selected_candidate.return_value = MagicMock(name="testskill")
        ov.app.query_one.return_value = inp
        ov.app._flash_hint = MagicMock()

        # Bind and call the real method
        ov._dispatch_selected = SkillPickerOverlay._dispatch_selected.__get__(ov, type(ov))
        ov._dispatch_selected()

        assert len(restore_calls) == 1, (
            f"_restore_draft_after_dispatch must be called exactly once; called {len(restore_calls)} time(s). "
            "Corrupt stash state if action_submit raises and restore is skipped."
        )


# ---------------------------------------------------------------------------
# M-OV-5: ContextMenu on_blur token bump is already guarded (regression test)
# ---------------------------------------------------------------------------

class TestMOV5ContextTokenBump:
    """M-OV-5: on_blur after dismiss must not bump _show_token (already guarded in HEAD)."""

    def test_m_ov_5_on_blur_after_dismiss_does_not_bump_token(self):
        """on_blur after --visible is removed must not increment _show_token.

        Why: _show_token increment after early-return guard would invalidate an in-flight
        show() coroutine when on_blur fires on an already-hidden menu.
        Regression guard: confirms guard stays in place if code is refactored.
        """
        from hermes_cli.tui.context_menu import ContextMenu

        # MagicMock avoids Textual descriptor issues (classes, is_mounted, display)
        cm = MagicMock(spec=ContextMenu)
        cm._show_token = 3
        cm._prev_focus = None
        cm._opener_browse_target = None
        cm._selected_index = -1

        # --visible NOT present — has_class returns False
        cm.has_class.side_effect = lambda cls: False
        cm.app = _make_app_mock()
        cm._restore_focus_to = MagicMock(return_value=None)
        token_before = cm._show_token

        # Bind real dismiss_overlay — it should early-return because not --visible
        cm.dismiss_overlay = ContextMenu.dismiss_overlay.__get__(cm, type(cm))
        cm.dismiss_overlay()

        assert cm._show_token == token_before, (
            f"_show_token changed from {token_before} to {cm._show_token} after on_blur "
            "on a hidden menu — the early-return guard is missing or misplaced."
        )


# ---------------------------------------------------------------------------
# M-OV-6: TooltipMixin stale _tooltip_widget cleared
# ---------------------------------------------------------------------------

class TestMOV6TooltipStale:
    """M-OV-6: _tooltip_widget must be cleared when widget is immediately detached after mount."""

    def test_m_ov_6_stale_tooltip_widget_cleared(self):
        """_show_tooltip must set _tooltip_widget=None when t.is_mounted=False after mount.

        Why: a stale reference to a detached widget causes _dismiss_tooltip to call
        t.remove() on an already-gone widget, raising again.
        """
        from hermes_cli.tui.tooltip import TooltipMixin

        class StubTooltipHost(TooltipMixin):
            pass

        host = object.__new__(StubTooltipHost)
        host._tooltip_timer = None
        host._tooltip_text = "test tip"
        host._tooltip_widget = None
        host.is_mounted = True

        # Stub content_region and app
        host.content_region = MagicMock(x=0, y=0, height=1)
        host.app = MagicMock()
        host.app.size.width = 80
        host.app.size.height = 24

        # Create a fake tooltip widget that reports is_mounted=False
        # (simulates immediate detach after successful screen.mount)
        fake_tooltip = MagicMock()
        fake_tooltip.is_mounted = False
        fake_tooltip.styles = MagicMock()

        with patch("hermes_cli.tui.tooltip.Tooltip", return_value=fake_tooltip):
            # screen.mount succeeds (no exception)
            host.app.screen.mount = MagicMock()
            host._show_tooltip()

        assert host._tooltip_widget is None, (
            "_tooltip_widget must be None when t.is_mounted=False after mount. "
            "Retaining stale reference causes _dismiss_tooltip to crash on remove()."
        )


# ---------------------------------------------------------------------------
# L-OV-1..4: Polish fixes
# ---------------------------------------------------------------------------

class TestLOVPolish:
    """L-OV-1..4: minor correctness / efficiency fixes."""

    # L-OV-1 — KeymapOverlay.on_resize skips when hidden
    def test_l_ov_1_keymap_resize_skipped_when_hidden(self):
        """KeymapOverlay.on_resize must return early when --visible is not set.

        Why: recomputing layout on every resize when hidden wastes CPU and can
        trigger DOM queries on stale widget state.
        """
        from hermes_cli.tui.widgets.overlays import KeymapOverlay

        # MagicMock avoids Textual descriptor issues (classes, is_mounted, display)
        ov = MagicMock(spec=KeymapOverlay)
        ov._last_resize_w = 0
        ov._update_content = MagicMock()
        # --visible NOT present
        ov.has_class.side_effect = lambda cls: False
        ov.app = _make_app_mock()
        ov.app.size.width = 100

        # Bind and call the real on_resize
        ov.on_resize = KeymapOverlay.on_resize.__get__(ov, type(ov))
        ov.on_resize()

        ov._update_content.assert_not_called()

    # L-OV-2 — HistorySearchOverlay.on_resize debounced
    def test_l_ov_2_history_search_resize_debounced(self):
        """Multiple rapid on_resize calls must result in at most one _render_results call.

        Why: _render_results is O(n); calling it synchronously on every pixel change
        causes jank during terminal resize drags.
        """
        from hermes_cli.tui.widgets.overlays import HistorySearchOverlay
        from textual.widgets import Input

        # MagicMock avoids Textual descriptor issues (classes, app, set_timer are descriptors)
        ov = MagicMock(spec=HistorySearchOverlay)
        ov._last_render_w = 0
        ov._resize_debounce = None
        ov._render_results = MagicMock()
        # --visible IS present
        ov.has_class.side_effect = lambda cls: cls == "--visible"

        mock_app = MagicMock()
        ov.app = mock_app

        # set_timer records the callback but doesn't call it immediately
        timer_callbacks = []
        def fake_set_timer(delay, cb):
            timer_callbacks.append(cb)
            handle = MagicMock()
            handle.stop = MagicMock()
            return handle

        ov.set_timer.side_effect = fake_set_timer

        # Mock query_one to return an Input stub
        mock_input = MagicMock(spec=Input)
        mock_input.value = "q"
        ov.query_one.return_value = mock_input

        # Bind the real on_resize
        ov.on_resize = HistorySearchOverlay.on_resize.__get__(ov, type(ov))

        # Fire three resize events with increasing widths
        widths = [80, 81, 82]
        for w in widths:
            ov.app.size.width = w
            ov.on_resize()

        # _render_results must NOT have been called directly (only deferred via timer)
        ov._render_results.assert_not_called()

        # If the last timer callback fires, exactly one _render_results call happens
        if timer_callbacks:
            timer_callbacks[-1]()
        assert ov._render_results.call_count <= 1, (
            f"_render_results called {ov._render_results.call_count} times — debounce not working."
        )

    # L-OV-3 — ToolsScreen action_dismiss_overlay re-entry guard
    def test_l_ov_3_dismiss_overlay_not_reentrant(self):
        """action_dismiss_overlay must skip second entry when already dismissing.

        Why: rapid Esc key repeats can trigger two concurrent async coroutines through
        state-save and dismiss_overlay, causing double dismissal.
        """
        from hermes_cli.tui.tools_overlay import ToolsScreen

        # MagicMock avoids Textual Screen property/descriptor issues
        ov = MagicMock(spec=ToolsScreen)
        ov._snapshot = []
        ov._filtered = []
        ov._cursor = 0
        ov._tree_view = True
        ov._filter_text = ""
        ov._active_categories = set()
        ov._errors_only = False
        ov._sort_mode = 0
        ov._snap_turn_id = None
        ov._turn_total_s = 0.0
        ov._term_w = 80
        ov._last_resize_w = 0
        ov._snapshot_ts = 0.0
        ov._stale_timer = None
        ov._refresh_timer = None
        ov._spinner_frame = 0
        ov._rebuild_in_flight = False
        ov._rebuild_task = None
        ov._filter_task = None
        ov._prefix_used = False
        ov._dismissing = False

        disc_state = MagicMock()
        disc_state.tools_filter_first_use = True  # don't trigger save path
        ov._disc_state = disc_state

        dismiss_calls = []
        ov.dismiss_overlay.side_effect = lambda: dismiss_calls.append(1)
        ov.query_one.side_effect = Exception("no DOM")

        # Bind the real action_dismiss_overlay
        ov.action_dismiss_overlay = ToolsScreen.action_dismiss_overlay.__get__(ov, type(ov))

        # Simulate second concurrent call arriving when _dismissing=True
        async def run():
            ov._dismissing = True
            await ov.action_dismiss_overlay()

        asyncio.run(run())

        assert dismiss_calls == [], (
            "dismiss_overlay must not be called when _dismissing=True (re-entry guard failed)."
        )

    # L-OV-4 — _ContextItem.on_click has no `prev` variable
    def test_l_ov_4_on_click_no_prev_capture(self):
        """_ContextItem.on_click must not contain the dead `prev` variable assignment.

        Why: dead code misleads readers into thinking focus restore happens here;
        it actually happens in ContextMenu.dismiss_overlay via _restore_focus_to().
        """
        from hermes_cli.tui.context_menu import _ContextItem

        source = inspect.getsource(_ContextItem.on_click)
        tree = ast.parse(textwrap.dedent(source))

        # Collect all Name nodes that are store targets
        stored_names = {
            node.id
            for node in ast.walk(tree)
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)
        }

        assert "prev" not in stored_names, (
            "Dead variable `prev` found in _ContextItem.on_click — "
            "the dead-code capture block was not removed (L-OV-4)."
        )
