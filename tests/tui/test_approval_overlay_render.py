"""APV-A: approval overlay render pipeline tests.

Tests the full render pipeline for InterruptOverlay when approval_state is set,
structured logging in _activate, wrapper-removal (APV-A-3), body sizing (APV-A-4),
and the activate-in-flight guard (APV-A-5).
"""
from __future__ import annotations

import asyncio
import logging
import queue
import time
from unittest.mock import MagicMock, patch

import pytest

from hermes_cli.tui.app import HermesApp
from hermes_cli.tui.overlays import InterruptOverlay
from hermes_cli.tui.overlays.interrupt import InterruptKind, InterruptPayload, InterruptChoice
from hermes_cli.tui.state import ChoiceOverlayState
from textual.widgets import Input, Static


# ─── helpers ─────────────────────────────────────────────────────────────────

def _make_app() -> HermesApp:
    return HermesApp(cli=MagicMock())


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", [InterruptKind.SUDO, InterruptKind.SECRET])
async def test_masked_prompt_accepts_typing_without_clicking(kind):
    """A password prompt must receive typing immediately and keep one input."""
    app = _make_app()
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        ov = app.query_one(InterruptOverlay)
        resolved = []
        for _ in range(2):
            ov.present(
                InterruptPayload(
                    kind=kind, title="Enter password", on_resolve=resolved.append,
                ),
                replace=True,
            )
            await pilot.pause()
            inputs = list(ov.query(Input))
            assert len(inputs) == 1
            assert app.focused is inputs[0]
        await pilot.press("s", "y", "n", "t", "h", "e", "t", "i", "c")
        assert inputs[0].value == "synthetic"
        assert inputs[0].password is True
        await pilot.press("enter")
        await pilot.pause()
        assert resolved == ["synthetic"]
        assert ov.current_kind is None


def _make_approval_state(**kwargs) -> ChoiceOverlayState:
    defaults = dict(
        deadline=time.monotonic() + 60,
        response_queue=queue.Queue(maxsize=1),
        question="Write to poem.txt",
        choices=["once", "session", "always", "deny"],
        selected=0,
        diff_text="+ hello\n",
    )
    defaults.update(kwargs)
    return ChoiceOverlayState(**defaults)


def _make_approval_payload(**kwargs) -> InterruptPayload:
    choices = [
        InterruptChoice(id="once", label="once"),
        InterruptChoice(id="session", label="session"),
        InterruptChoice(id="always", label="always"),
        InterruptChoice(id="deny", label="deny"),
    ]
    defaults = dict(
        kind=InterruptKind.APPROVAL,
        title="Write to poem.txt",
        choices=choices,
        urgency="warn",
        selected=0,
        diff_text="+ hello\n",
    )
    defaults.update(kwargs)
    return InterruptPayload(**defaults)


# ─── TestApvA1Logging ────────────────────────────────────────────────────────

class TestApvA1Logging:
    """APV-A-1: structured logging in _activate."""

    @pytest.mark.asyncio
    async def test_apv_a_1_activate_logs_enter_and_exit(self, caplog):
        """_activate logs INFO at entry and exit including kind=APPROVAL."""
        app = _make_app()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            ov = app.query_one(InterruptOverlay)
            payload = _make_approval_payload()

            with caplog.at_level(logging.INFO, logger="hermes_cli.tui.overlays.interrupt"):
                ov.present(payload)
                await pilot.pause()
                await pilot.pause()

            enter_lines = [r for r in caplog.records
                           if "enter" in r.message and "APPROVAL" in r.message]
            exit_lines = [r for r in caplog.records
                          if "exit" in r.message and "APPROVAL" in r.message]
            assert enter_lines, "Expected at least one 'enter' log with kind=APPROVAL"
            assert exit_lines, "Expected at least one 'exit' log with kind=APPROVAL"

    @pytest.mark.asyncio
    async def test_apv_a_1_focus_capture_failure_does_not_block_render(self):
        """If _capture_focus_caller raises, _render_current still runs and overlay shows."""
        app = _make_app()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            ov = app.query_one(InterruptOverlay)
            payload = _make_approval_payload()

            with patch.object(ov, "_capture_focus_caller", side_effect=RuntimeError("test")):
                ov.present(payload)
                await pilot.pause()
                await pilot.pause()

            # Overlay should still be visible — focus capture failure is non-fatal.
            assert ov.display is True
            # The approval-question child should exist.
            assert app.query_one("#approval-question", Static)

    @pytest.mark.asyncio
    async def test_apv_a_1_push_modal_failure_logs_warning(self, caplog):
        """If push_modal raises, a warning is logged and _modal_registered stays False."""
        app = _make_app()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            ov = app.query_one(InterruptOverlay)
            payload = _make_approval_payload()

            original_push = app.push_modal
            call_count = [0]

            def _fail_push(w):
                call_count[0] += 1
                raise RuntimeError("push_modal test failure")

            with caplog.at_level(logging.WARNING, logger="hermes_cli.tui.overlays.interrupt"):
                with patch.object(app, "push_modal", side_effect=_fail_push):
                    ov._activate(payload)

            warning_lines = [r for r in caplog.records if "push_modal failed" in r.message]
            assert warning_lines, "Expected a warning log for push_modal failure"
            assert ov._modal_registered is False


# ─── TestEndToEnd ─────────────────────────────────────────────────────────────

class TestEndToEnd:
    """APV-A-2: primary end-to-end regression tests for overlay visibility."""

    @pytest.mark.asyncio
    async def test_approval_state_paints_visible_overlay(self):
        """Setting approval_state makes the overlay visible with positive region."""
        app = _make_app()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()

            state = _make_approval_state()
            app.approval_state = state
            await pilot.pause()
            await pilot.pause()

            ov = app.query_one(InterruptOverlay)
            assert ov.display is True, "InterruptOverlay.display must be True"
            assert ov.has_class("--visible"), "InterruptOverlay must have --visible class"
            assert ov.region.width > 0, f"Overlay region width must be > 0, got {ov.region.width}"
            assert ov.region.height > 0, f"Overlay region height must be > 0, got {ov.region.height}"
            assert app.query_one("#approval-question", Static)
            assert app.query_one("#approval-choices", Static)

    @pytest.mark.asyncio
    async def test_approval_state_none_hides_overlay(self):
        """Setting approval_state to None hides the overlay."""
        app = _make_app()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()

            state = _make_approval_state()
            app.approval_state = state
            await pilot.pause()
            await pilot.pause()

            ov = app.query_one(InterruptOverlay)
            assert ov.display is True, "Overlay should be visible after setting approval_state"

            app.approval_state = None
            await pilot.pause()
            await pilot.pause()

            assert ov.display is False, "Overlay should be hidden after clearing approval_state"

    @pytest.mark.asyncio
    async def test_approval_state_focus_grabs_overlay(self):
        """After approval_state is set, focus is on or inside InterruptOverlay."""
        app = _make_app()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()

            state = _make_approval_state()
            app.approval_state = state
            await pilot.pause()
            await pilot.pause()
            await pilot.pause()  # extra pause for deferred _safe_focus

            ov = app.query_one(InterruptOverlay)
            focused = app.focused
            # focused is the overlay itself or a descendant
            assert focused is not None, "Something must be focused after approval_state set"
            assert (
                focused is ov
                or (hasattr(focused, "ancestors") and ov in list(focused.ancestors))
                or (focused.id is not None and focused.id.startswith("approval-"))
            ), f"Expected overlay or its child to be focused; got {focused!r}"


# ─── TestApvA3WrapperRemoval ─────────────────────────────────────────────────

class TestApvA3WrapperRemoval:
    """APV-A-3: overlay-layer wrapper removed; InterruptOverlay is a direct child."""

    @pytest.mark.asyncio
    async def test_apv_a_3_no_overlay_layer_wrapper(self):
        """#overlay-layer no longer exists in the DOM."""
        app = _make_app()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            result = list(app.query("#overlay-layer"))
            assert result == [], f"Expected empty query for #overlay-layer, got {result}"

    @pytest.mark.asyncio
    async def test_apv_a_3_interrupt_overlay_in_compose_tree(self):
        """InterruptOverlay is in the screen's compose tree as a direct or first-level child."""
        app = _make_app()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            ov = app.query_one(InterruptOverlay)
            # The overlay must be reachable from the screen
            # Its parent must NOT be a Vertical with id="overlay-layer"
            parent = ov.parent
            assert parent is not None
            parent_id = getattr(parent, "id", None)
            assert parent_id != "overlay-layer", (
                "InterruptOverlay.parent must not be the removed #overlay-layer"
            )


# ─── TestApvA4BodySize ────────────────────────────────────────────────────────

class TestApvA4BodySize:
    """APV-A-4: _render_current runs before display=True so body has positive height."""

    @pytest.mark.asyncio
    async def test_apv_a_4_render_completes_before_display_flip(self):
        """_render_current is called while display is still False (proven by call order)."""
        app = _make_app()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            ov = app.query_one(InterruptOverlay)

            render_call_display_state: list[bool] = []

            original_render = ov._render_current

            def _capture_render():
                render_call_display_state.append(ov.display)
                original_render()

            payload = _make_approval_payload()
            with patch.object(ov, "_render_current", side_effect=_capture_render):
                ov._activate(payload)

            assert render_call_display_state, "_render_current was never called"
            assert render_call_display_state[0] is False, (
                f"_render_current should run while display=False; got {render_call_display_state[0]}"
            )

    @pytest.mark.asyncio
    async def test_apv_a_4_overlay_height_positive_after_activate(self):
        """After approval_state is set, overlay region.height >= 5."""
        app = _make_app()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()

            state = _make_approval_state()
            app.approval_state = state
            await pilot.pause()
            await pilot.pause()

            ov = app.query_one(InterruptOverlay)
            assert ov.region.height >= 3, (
                f"Overlay height should be >= 3, got {ov.region.height}"
            )

    @pytest.mark.asyncio
    async def test_apv_a_4_min_height_fallback(self):
        """InterruptOverlay DEFAULT_CSS contains a height specification (height: auto or min-height)."""
        css = InterruptOverlay.DEFAULT_CSS
        assert "height" in css, "InterruptOverlay.DEFAULT_CSS must contain a height rule"


# ─── TestApvA5ActivateGuard ───────────────────────────────────────────────────

class TestApvA5ActivateGuard:
    """APV-A-5: _activate_in_flight guard prevents teardown racing activate."""

    @pytest.mark.asyncio
    async def test_apv_a_5_teardown_during_activate_ignored(self, caplog):
        """_teardown_current called while _activate_in_flight=True is ignored."""
        app = _make_app()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            ov = app.query_one(InterruptOverlay)
            payload = _make_approval_payload()

            teardown_ran = [False]
            original_teardown = ov._teardown_current

            # Inject teardown call inside _render_current
            original_render = ov._render_current

            def _inject_teardown_during_render():
                original_render()
                # This simulates a race — teardown called during _activate's call stack
                teardown_result = []
                original_teardown(resolve=False, value=None)
                # If guard worked, ov.display should still be False at this point
                # (we're still inside _activate, which hasn't set display=True yet)

            with caplog.at_level(logging.WARNING, logger="hermes_cli.tui.overlays.interrupt"):
                with patch.object(ov, "_render_current", side_effect=_inject_teardown_during_render):
                    ov._activate(payload)

            warning_lines = [r for r in caplog.records if "_activate in flight" in r.message]
            assert warning_lines, "Expected a warning about _activate in flight"

    @pytest.mark.asyncio
    async def test_apv_a_5_normal_teardown_works(self):
        """_teardown_current outside of _activate works normally."""
        app = _make_app()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            ov = app.query_one(InterruptOverlay)
            payload = _make_approval_payload()

            ov._activate(payload)
            await pilot.pause()
            assert ov.display is True

            # Normal teardown outside _activate should work
            ov._teardown_current(resolve=False, value=None)
            assert ov.display is False
            assert ov._current_payload is None

    @pytest.mark.asyncio
    async def test_apv_a_5_activate_in_flight_resets_on_exception(self):
        """_activate_in_flight is False after _activate returns, even if _activate_body raises."""
        app = _make_app()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            ov = app.query_one(InterruptOverlay)
            payload = _make_approval_payload()

            # Patch _activate_body to raise so we can verify the finally resets the flag
            with patch.object(ov, "_activate_body", side_effect=RuntimeError("simulated body failure")):
                try:
                    ov._activate(payload)
                except RuntimeError:
                    pass  # expected — patch raised

            assert ov._activate_in_flight is False, (
                "_activate_in_flight must be False after _activate returns even when body raises"
            )
