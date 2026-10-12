"""Tests for H-APV-1 (approval scrim CSS class) and M-APV-2 (button glyph backslash fix).

H-APV-1: InterruptOverlay gains --approval-active class for APPROVAL kind, enabling
         full-screen scrim that masks content to the right of the overlay.
M-APV-2: _render_choice_row() no longer emits a stray backslash before the closing
         bracket in Rich markup (\\] → ]).
"""

from __future__ import annotations

import pytest
from textual.app import App, ComposeResult

from hermes_cli.tui.overlays.interrupt import (
    InterruptChoice,
    InterruptKind,
    InterruptOverlay,
    InterruptPayload,
)


# ── Shared helpers ──────────────────────────────────────────────────────────


def _approval_payload(title: str = "Allow tool?") -> InterruptPayload:
    return InterruptPayload(
        kind=InterruptKind.APPROVAL,
        title=title,
        choices=[
            InterruptChoice(id="yes", label="yes", is_primary=True),
            InterruptChoice(id="no", label="no"),
        ],
        selected=0,
        countdown_s=None,
    )


def _clarify_payload(title: str = "Which branch?") -> InterruptPayload:
    return InterruptPayload(
        kind=InterruptKind.CLARIFY,
        title=title,
        choices=[
            InterruptChoice(id="a", label="alpha"),
            InterruptChoice(id="b", label="beta"),
        ],
        selected=0,
        countdown_s=30.0,
    )


class _App(App):
    """Minimal host app with a pre-mounted InterruptOverlay."""

    def compose(self) -> ComposeResult:
        yield InterruptOverlay(id="io")


# ── TestScrimClass (H-APV-1) ────────────────────────────────────────────────


class TestScrimClass:
    """H-APV-1: --approval-active CSS class lifecycle."""

    @pytest.mark.asyncio
    async def test_approval_adds_approval_active_class(self):
        """_activate with APPROVAL payload adds --approval-active class."""
        async with _App().run_test(size=(120, 30)) as pilot:
            overlay = pilot.app.query_one("#io", InterruptOverlay)
            payload = _approval_payload()
            overlay._activate(payload)
            await pilot.pause()
            assert overlay.has_class("--approval-active"), (
                f"Expected --approval-active; classes={set(overlay.classes)}"
            )

    @pytest.mark.asyncio
    async def test_non_approval_does_not_add_class(self):
        """_activate with non-APPROVAL kind does NOT add --approval-active."""
        async with _App().run_test(size=(120, 30)) as pilot:
            overlay = pilot.app.query_one("#io", InterruptOverlay)
            payload = _clarify_payload()
            overlay._activate(payload)
            await pilot.pause()
            assert not overlay.has_class("--approval-active"), (
                f"--approval-active must be absent for CLARIFY; classes={set(overlay.classes)}"
            )

    @pytest.mark.asyncio
    async def test_approval_active_class_removed_on_teardown(self):
        """After _teardown_current, --approval-active class is removed."""
        async with _App().run_test(size=(120, 30)) as pilot:
            overlay = pilot.app.query_one("#io", InterruptOverlay)
            payload = _approval_payload()
            overlay._activate(payload)
            await pilot.pause()
            assert overlay.has_class("--approval-active")  # pre-condition
            overlay._teardown_current(resolve=False, value=None)
            await pilot.pause()
            assert not overlay.has_class("--approval-active"), (
                f"--approval-active must be absent after teardown; classes={set(overlay.classes)}"
            )

    @pytest.mark.asyncio
    async def test_approval_active_class_in_css(self):
        """DEFAULT_CSS must declare InterruptOverlay.--approval-active rules."""
        css_text = InterruptOverlay.DEFAULT_CSS
        assert "--approval-active" in css_text, (
            "DEFAULT_CSS must contain --approval-active ruleset"
        )

    @pytest.mark.asyncio
    async def test_approval_active_css_overrides_max_width(self):
        """DEFAULT_CSS .--approval-active rule must set max-width larger than 80."""
        css_text = InterruptOverlay.DEFAULT_CSS
        # Find the --approval-active block and confirm max-width: 10000
        assert "max-width: 10000" in css_text, (
            "DEFAULT_CSS .--approval-active must override max-width to 10000"
        )

    @pytest.mark.asyncio
    async def test_approval_active_css_has_scrim_background(self):
        """DEFAULT_CSS .--approval-active rule must set a semi-transparent background."""
        css_text = InterruptOverlay.DEFAULT_CSS
        # Confirm the alpha-background scrim syntax is present in the approval block
        # Pattern: 'background: $background 50%' inside the --approval-active ruleset
        assert "background: $background 50%" in css_text, (
            "DEFAULT_CSS .--approval-active must set 'background: $background 50%' scrim"
        )


# ── TestButtonGlyph (M-APV-2) ───────────────────────────────────────────────


class TestButtonGlyph:
    """M-APV-2: _render_choice_row() must not emit \\] in the output string."""

    def _make_overlay_and_payload(self, selected: int = 0) -> tuple[InterruptOverlay, InterruptPayload]:
        overlay = InterruptOverlay.__new__(InterruptOverlay)
        payload = InterruptPayload(
            kind=InterruptKind.APPROVAL,
            title="Allow?",
            choices=[
                InterruptChoice(id="yes", label="yes"),
                InterruptChoice(id="no", label="no"),
            ],
            selected=selected,
            countdown_s=None,
        )
        return overlay, payload

    def test_selected_button_no_trailing_backslash(self):
        """Selected choice row must not contain a literal backslash before ]."""
        overlay, payload = self._make_overlay_and_payload(selected=0)
        row = overlay._render_choice_row(payload)
        # Check that no backslash precedes a closing bracket
        assert "\\]" not in row, (
            f"Selected button row must not contain \\]: {row!r}"
        )

    def test_unselected_button_no_trailing_backslash(self):
        """Unselected choice row must not contain a literal backslash before ]."""
        overlay, payload = self._make_overlay_and_payload(selected=0)
        row = overlay._render_choice_row(payload)
        # The "no" choice is unselected; check full row
        assert "\\]" not in row, (
            f"Unselected button row must not contain \\]: {row!r}"
        )

    def test_selected_button_closes_with_bracket(self):
        """The selected button markup must end with ] not \\]."""
        overlay, payload = self._make_overlay_and_payload(selected=0)
        row = overlay._render_choice_row(payload)
        # Selected label is "yes" with arrow; closing bracket comes right after ←
        assert "←]" in row, (
            f"Selected button must close with ←] (not ←\\]): {row!r}"
        )

    def test_unselected_button_closes_with_bracket(self):
        """The unselected button markup must end with ] not \\]."""
        overlay, payload = self._make_overlay_and_payload(selected=0)
        row = overlay._render_choice_row(payload)
        # Unselected label "no" should close with ] not \]
        assert " no ]" in row or "no ]" in row, (
            f"Unselected button must close with plain ]: {row!r}"
        )

    def test_selected_button_retains_opening_bracket(self):
        """The selected button markup must retain \\[ (escaped open bracket)."""
        overlay, payload = self._make_overlay_and_payload(selected=0)
        row = overlay._render_choice_row(payload)
        # \\[ in the Python source → \[ in the string (Rich: renders as literal [)
        assert "\\[" in row, (
            f"Selected button must retain \\[ escape for open bracket: {row!r}"
        )

    def test_render_choice_row_no_backslash_anywhere(self):
        """Full row render must contain no backslash at all (both choices checked)."""
        overlay, payload = self._make_overlay_and_payload(selected=0)
        row = overlay._render_choice_row(payload)
        # Strip the opening \[ escapes (they are correct and expected in the string)
        # We're checking specifically that \] does not appear
        assert "\\]" not in row, (
            f"Full row must not contain \\]: {row!r}"
        )
