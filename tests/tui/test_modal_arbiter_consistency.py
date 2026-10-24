# tests/tui/test_modal_arbiter_consistency.py
"""Spec 11 — Modal arbiter consistency + single Esc pipeline.

L1: dismiss_top_modal() with no modal returns False.
L2: dismiss_top_modal() with overlay on top calls dismiss_overlay() and pops stack.
L3: KeymapOverlay.show calls self.focus() (regression WID-3).
L4: _dismiss_floating_panels calls dismiss_overlay() on KeymapOverlay (regression WID-2).
L5: push_modal collapses active completion overlay (WID-5).
L6: MinSizeBackdrop in stack → has_focus_capturing_modal() returns False (WID-7).
L7: InterruptOverlay._teardown_current focus restored even when pop_modal raises (WID-11).
L8: Queue cap eviction calls on_resolve("__cancel__") on dropped payload (WID-15).
L9: services/keys.py Esc handler uses dismiss_top_modal(); no overlay tuple present (WID-10).
"""
from __future__ import annotations

import re
import types
from unittest.mock import MagicMock, patch, call

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_app_stub(**kwargs) -> types.SimpleNamespace:
    """Minimal namespace exercising HermesApp modal-arbiter methods."""
    defaults = dict(_modal_stack=[])
    defaults.update(kwargs)
    stub = types.SimpleNamespace(**defaults)
    from hermes_cli.tui import app as app_mod
    stub.push_modal = lambda ov: app_mod.HermesApp.push_modal(stub, ov)
    stub.pop_modal = lambda ov: app_mod.HermesApp.pop_modal(stub, ov)
    stub.top_modal = lambda: app_mod.HermesApp.top_modal(stub)
    stub.is_modal_active = lambda: app_mod.HermesApp.is_modal_active(stub)
    stub.dismiss_top_modal = lambda: app_mod.HermesApp.dismiss_top_modal(stub)
    stub.has_focus_capturing_modal = lambda: app_mod.HermesApp.has_focus_capturing_modal(stub)
    return stub


def _make_overlay_stub(name: str = "ov") -> MagicMock:
    ov = MagicMock()
    ov.__repr__ = lambda s: f"<{name}>"
    # add_class / remove_class are no-ops for arbiter-only tests
    ov.add_class = MagicMock()
    ov.remove_class = MagicMock()
    return ov


# ---------------------------------------------------------------------------
# TestDismissTopModal
# ---------------------------------------------------------------------------

class TestDismissTopModal:
    """L1, L2."""

    def test_l1_empty_stack_returns_false(self):
        """L1: dismiss_top_modal with empty stack returns False."""
        stub = _make_app_stub()
        with patch("hermes_cli.tui.app.logger"):
            result = stub.dismiss_top_modal()
        assert result is False

    def test_l2_calls_dismiss_overlay_and_returns_true(self):
        """L2: dismiss_top_modal calls top overlay's dismiss_overlay() and returns True."""
        ov = _make_overlay_stub("TestOv")
        stub = _make_app_stub(_modal_stack=[ov])

        with patch("hermes_cli.tui.app.logger"):
            result = stub.dismiss_top_modal()

        ov.dismiss_overlay.assert_called_once_with()
        assert result is True

    def test_l2_dismiss_overlay_raises_returns_false(self):
        """L2 edge: if dismiss_overlay raises, dismiss_top_modal returns False and logs."""
        ov = _make_overlay_stub("BrokenOv")
        ov.dismiss_overlay.side_effect = RuntimeError("broken")
        stub = _make_app_stub(_modal_stack=[ov])

        with patch("hermes_cli.tui.app.logger") as mock_log:
            result = stub.dismiss_top_modal()

        assert result is False
        # WID2-18: promote to warning (was debug); pop_modal fallback also logs warning
        assert mock_log.warning.called or mock_log.debug.called, (
            "dismiss_top_modal must log when dismiss_overlay raises"
        )
        log_call = mock_log.warning.call_args or mock_log.debug.call_args
        assert log_call is not None
        assert "dismiss_top_modal" in log_call[0][0]


# ---------------------------------------------------------------------------
# TestKeymapOverlayEsc
# ---------------------------------------------------------------------------

class TestKeymapOverlayEsc:
    """L3: KeymapOverlay.show calls self.focus() after add_class (WID-3 regression)."""

    def test_l3_show_calls_focus(self):
        """L3: KeymapOverlay.show() must call self.focus() so BINDINGS fire."""
        from hermes_cli.tui.widgets.overlays import KeymapOverlay
        import inspect
        src = inspect.getsource(KeymapOverlay.show)
        # self.focus() must appear in show() body
        assert "self.focus()" in src, "KeymapOverlay.show must call self.focus()"


# ---------------------------------------------------------------------------
# TestDismissFloatingPanels
# ---------------------------------------------------------------------------

class TestDismissFloatingPanels:
    """L4: _dismiss_floating_panels uses dismiss_overlay() not remove_class (WID-2 regression)."""

    def test_l4_calls_dismiss_overlay_not_remove_class(self):
        """L4: _dismiss_floating_panels calls ko.dismiss_overlay() for KeymapOverlay."""
        import inspect, textwrap
        from hermes_cli.tui.app import HermesApp
        src = textwrap.dedent(inspect.getsource(HermesApp._dismiss_floating_panels))
        # Must call dismiss_overlay, not bare remove_class("--visible")
        assert "dismiss_overlay" in src, "_dismiss_floating_panels must call dismiss_overlay()"
        # The old pattern (bare remove_class on ko) must not exist
        assert 'ko.remove_class("--visible")' not in src, (
            "_dismiss_floating_panels must not bare-remove_class KeymapOverlay"
        )


# ---------------------------------------------------------------------------
# TestCompletionCollapse
# ---------------------------------------------------------------------------

class TestCompletionCollapse:
    """L5: push_modal collapses active completion overlay (WID-5)."""

    def test_l5_push_modal_contains_resolve_assist_call(self):
        """L5: push_modal source contains _resolve_assist(AssistKind.NONE) call."""
        import inspect, ast, textwrap
        from hermes_cli.tui.app import HermesApp
        src = textwrap.dedent(inspect.getsource(HermesApp.push_modal))
        assert "_resolve_assist" in src, "push_modal must call _resolve_assist to collapse completion"
        assert "AssistKind.NONE" in src, "push_modal must pass AssistKind.NONE to _resolve_assist"

    def test_l5_push_modal_collapse_is_guarded_by_assist_check(self):
        """L5: _resolve_assist is only called when assist is not NONE."""
        import inspect, textwrap
        from hermes_cli.tui.app import HermesApp
        src = textwrap.dedent(inspect.getsource(HermesApp.push_modal))
        # The collapse must be conditional on inp.assist being non-NONE
        assert "inp.assist is not AssistKind.NONE" in src, (
            "push_modal must guard _resolve_assist with 'inp.assist is not AssistKind.NONE'"
        )


# ---------------------------------------------------------------------------
# TestMinSizeBackdrop
# ---------------------------------------------------------------------------

class TestMinSizeBackdrop:
    """L6: MinSizeBackdrop on stack → has_focus_capturing_modal() False (WID-7)."""

    def test_l6_backdrop_not_focus_capturing(self):
        """L6: has_focus_capturing_modal returns False when only MinSizeBackdrop on stack."""
        from hermes_cli.tui.min_size_overlay import MinSizeBackdrop

        # Create a real MinSizeBackdrop (no mount needed)
        backdrop = MinSizeBackdrop.__new__(MinSizeBackdrop)

        stub = _make_app_stub(_modal_stack=[backdrop])
        result = stub.has_focus_capturing_modal()
        assert result is False, "MinSizeBackdrop must not be considered focus-capturing"

    def test_l6_regular_modal_is_focus_capturing(self):
        """L6 contrast: a non-exempted overlay on the stack → has_focus_capturing_modal True."""
        ov = _make_overlay_stub("RegularModal")
        stub = _make_app_stub(_modal_stack=[ov])
        result = stub.has_focus_capturing_modal()
        assert result is True


# ---------------------------------------------------------------------------
# TestInterruptFocusFinally
# ---------------------------------------------------------------------------

class TestInterruptFocusFinally:
    """L7: focus restoration runs even when pop_modal raises (WID-11 try/finally)."""

    def test_l7_teardown_has_try_finally_structure(self):
        """L7: _teardown_current uses try/except + finally so focus restore is unconditional."""
        import inspect, ast, textwrap
        from hermes_cli.tui.overlays.interrupt import InterruptOverlay
        src = textwrap.dedent(inspect.getsource(InterruptOverlay._teardown_current))
        tree = ast.parse(src)

        # Find any Try node that has a finally body with a focus() call
        found_try_finally_with_focus = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Try) and node.finalbody:
                # Look for focus() in finalbody
                for fin_node in ast.walk(ast.Module(body=node.finalbody, type_ignores=[])):
                    if (
                        isinstance(fin_node, ast.Call)
                        and isinstance(getattr(fin_node, "func", None), ast.Attribute)
                        and fin_node.func.attr == "focus"
                    ):
                        found_try_finally_with_focus = True
                        break
            if found_try_finally_with_focus:
                break

        assert found_try_finally_with_focus, (
            "InterruptOverlay._teardown_current must have a try/finally block "
            "with focus() in the finally clause"
        )

    def test_l7_pop_modal_in_try_before_finally(self):
        """L7: pop_modal call is inside the try block (not before it)."""
        import inspect, ast, textwrap
        from hermes_cli.tui.overlays.interrupt import InterruptOverlay
        src = textwrap.dedent(inspect.getsource(InterruptOverlay._teardown_current))
        tree = ast.parse(src)

        for node in ast.walk(tree):
            if isinstance(node, ast.Try) and node.finalbody:
                # Check that pop_modal is in the try body
                for try_node in ast.walk(ast.Module(body=node.body, type_ignores=[])):
                    if (
                        isinstance(try_node, ast.Call)
                        and isinstance(getattr(try_node, "func", None), ast.Attribute)
                        and try_node.func.attr == "pop_modal"
                    ):
                        return  # found
        pytest.fail("pop_modal not found inside a try-block with finally in _teardown_current")


# ---------------------------------------------------------------------------
# TestQueueCapEviction
# ---------------------------------------------------------------------------

class TestQueueCapEviction:
    """L8: Queue-cap eviction calls on_resolve("__cancel__") on dropped payload (WID-15)."""

    def _make_payload(self, *, on_resolve=None):
        p = MagicMock()
        p.on_resolve = on_resolve
        p.kind = "TEST"
        return p

    def _make_interrupt_stub(self, queue):
        from hermes_cli.tui.overlays.interrupt import _MAX_QUEUE_DEPTH
        # _current_payload must be non-None so present() goes to the queue path
        current = MagicMock()
        current.kind = "CURRENT"
        stub = types.SimpleNamespace(
            _queue=queue,
            _current_payload=current,
            display=False,
            _focus_caller=None,
        )
        stub.call_after_refresh = MagicMock(side_effect=Exception("not available"))
        stub._activate = MagicMock()
        return stub, _MAX_QUEUE_DEPTH

    def test_l8_on_resolve_called_for_dropped_payload(self):
        """L8: Oldest payload's on_resolve("__cancel__") is called when queue cap hit."""
        on_resolve = MagicMock()
        dropped_payload = self._make_payload(on_resolve=on_resolve)

        from hermes_cli.tui.overlays.interrupt import _MAX_QUEUE_DEPTH
        existing_queue = [dropped_payload] + [
            self._make_payload() for _ in range(_MAX_QUEUE_DEPTH - 1)
        ]
        stub, max_depth = self._make_interrupt_stub(list(existing_queue))
        # Ensure queue is at max depth
        assert len(stub._queue) == _MAX_QUEUE_DEPTH

        new_payload = self._make_payload()

        with patch("hermes_cli.tui.overlays.interrupt._log") as mock_log:
            from hermes_cli.tui.overlays.interrupt import InterruptOverlay
            InterruptOverlay.present(stub, new_payload)

        on_resolve.assert_called_once_with("__cancel__")
        mock_log.warning.assert_called_once()
        assert "queue cap hit" in mock_log.warning.call_args[0][0].lower()

    def test_l8_no_crash_when_on_resolve_is_none(self):
        """L8: Dropped payload with on_resolve=None does not crash."""
        dropped_payload = self._make_payload(on_resolve=None)

        from hermes_cli.tui.overlays.interrupt import _MAX_QUEUE_DEPTH
        existing_queue = [dropped_payload] + [
            self._make_payload() for _ in range(_MAX_QUEUE_DEPTH - 1)
        ]
        stub, _ = self._make_interrupt_stub(list(existing_queue))

        new_payload = self._make_payload()

        with patch("hermes_cli.tui.overlays.interrupt._log"):
            from hermes_cli.tui.overlays.interrupt import InterruptOverlay
            InterruptOverlay.present(stub, new_payload)
        # Must not raise


# ---------------------------------------------------------------------------
# TestKeysTupleGone
# ---------------------------------------------------------------------------

class TestKeysTupleGone:
    """L9: keys.py Esc handler uses dismiss_top_modal(); no hardcoded overlay tuple (WID-10)."""

    def _get_on_key_source(self) -> str:
        import inspect, textwrap
        from hermes_cli.tui.services.keys import KeyDispatchService
        return textwrap.dedent(inspect.getsource(KeyDispatchService.dispatch_key))

    def test_l9_dismiss_top_modal_present(self):
        """L9: dispatch_key contains a call to self.app.dismiss_top_modal()."""
        src = self._get_on_key_source()
        assert "dismiss_top_modal" in src, (
            "services/keys.py dispatch_key must call self.app.dismiss_top_modal()"
        )

    def test_l9_no_overlay_tuple_in_escape_handler(self):
        """L9: the old for-loop tuple of overlay classes is gone from the escape block."""
        src = self._get_on_key_source()
        # These class names must not appear inside the for-loop tuple anymore
        for name in ("HelpOverlay", "UsageOverlay", "KeymapOverlay"):
            # Allow them in comments/imports, but not as a tuple element in a for-loop
            # Simple check: no 'for _cls in (...HelpOverlay...' pattern
            assert not re.search(
                rf"for\s+\w+\s+in\s+\([^)]*{name}", src
            ), f"{name} found inside a for-loop tuple in dispatch_key (should be removed)"


# ---------------------------------------------------------------------------
# TestILMODAL1 — invariant gate
# ---------------------------------------------------------------------------

class TestILMODAL1:
    """ILMODAL-1 invariant gate from spec §5."""

    def test_ilmodal1_keys_escape_uses_dismiss_top_modal(self):
        """ILMODAL-1a: keys.py Esc handler contains dismiss_top_modal call."""
        import inspect, textwrap
        from hermes_cli.tui.services.keys import KeyDispatchService
        src = textwrap.dedent(inspect.getsource(KeyDispatchService.dispatch_key))
        assert "self.app.dismiss_top_modal()" in src

    def test_ilmodal1_no_overlay_names_in_for_loop(self):
        """ILMODAL-1b: 'HelpOverlay'/'UsageOverlay'/'KeymapOverlay' not in for-loop tuple."""
        import inspect, textwrap
        from hermes_cli.tui.services.keys import KeyDispatchService
        src = textwrap.dedent(inspect.getsource(KeyDispatchService.dispatch_key))
        for name in ("HelpOverlay", "UsageOverlay", "KeymapOverlay"):
            assert not re.search(rf"for\s+\w+\s+in\s+\([^)]*{name}", src), (
                f"{name} found inside for-loop tuple — should be removed"
            )

    def test_ilmodal1_all_modal_mixin_show_methods_call_focus(self):
        """ILMODAL-1c: ModalOverlayMixin subclasses with show/show_overlay/open_search call .focus()."""
        import inspect, ast, textwrap

        # Map of class → method name → required .focus() call
        from hermes_cli.tui.widgets.overlays import KeymapOverlay, HistorySearchOverlay
        from hermes_cli.tui.overlays.reference import ReferenceModal
        from hermes_cli.tui.overlays.config import ConfigOverlay

        checks = [
            (KeymapOverlay, "show"),
            (ReferenceModal, "show_overlay"),
            (ConfigOverlay, "show_overlay"),
            (HistorySearchOverlay, "open_search"),
        ]

        for cls, method_name in checks:
            method = getattr(cls, method_name)
            src = textwrap.dedent(inspect.getsource(method))
            try:
                tree = ast.parse(src)
            except IndentationError:
                src = textwrap.dedent(src)
                tree = ast.parse(src)

            has_focus = any(
                isinstance(node, ast.Call)
                and isinstance(getattr(node, "func", None), ast.Attribute)
                and node.func.attr == "focus"
                for node in ast.walk(tree)
            )
            assert has_focus, (
                f"{cls.__name__}.{method_name} must contain a .focus() call"
            )
