"""Tests for BrowseMinimap lifecycle — MMP-M4..M8.

Covers:
  - MMP-M4: property shims proxy _browse_anchors/_browse_cursor to BrowseService
  - MMP-M5: toggle serialised on _browse_minimap flag (no double-mount)
  - MMP-M6: unified _mount_minimap helper; mount_minimap_default deleted
  - MMP-M7: hint flashed when toggle blocked by disabled markers
  - MMP-M8: minimap keys in the keyboard reference
"""

from __future__ import annotations

import pytest
from tests.tui.test_transcript_rollout import ready
from unittest.mock import AsyncMock, MagicMock, patch, PropertyMock


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

@pytest.fixture
def archive_app_factory(tmp_path):
    """Use the real archive startup while retaining per-test browse settings."""
    from tests.tui.test_transcript_rollout import make_app
    from tests.tui.test_transcript_store import make_store
    db, store = make_store(tmp_path)

    def create(**kwargs):
        app = make_app(db, store.session_id)
        for key, value in kwargs.items():
            setattr(app, key, value)
        return app

    yield create
    db.close()


def _make_anchor(anchor_type, widget=None, label="Test", turn_id=1):
    from hermes_cli.tui.browse_types import BrowseAnchor
    w = widget or MagicMock()
    w.is_mounted = True
    return BrowseAnchor(anchor_type=anchor_type, widget=w, label=label, turn_id=turn_id)


# ---------------------------------------------------------------------------
# TestStateOwnership — MMP-M4
# ---------------------------------------------------------------------------

class TestStateOwnership:
    """BrowseService is the single owner of anchor state (MMP-M4)."""

    def test_service_exposes_anchors_and_cursor(self, archive_app_factory):
        """Renderers read anchors through the service, so its public views must track its fields."""
        from hermes_cli.tui.browse_types import BrowseAnchorType
        app = archive_app_factory()
        a1 = _make_anchor(BrowseAnchorType.TURN_START)
        app._svc_browse._browse_anchors = [a1]
        app._svc_browse._browse_cursor = 3
        assert app._svc_browse.browse_anchors == [a1]
        assert app._svc_browse.browse_cursor == 3

    def test_app_holds_no_duplicate_anchor_state(self, archive_app_factory):
        """A second copy on the app would go stale (MMP-M4 removed the write-through shims)."""
        app = archive_app_factory()
        assert not hasattr(app, "_browse_anchors")
        assert not hasattr(app, "_browse_cursor")


# ---------------------------------------------------------------------------
# TestToggleSerialization — MMP-M5
# ---------------------------------------------------------------------------

class TestToggleSerialization:
    """Toggle serialised on _browse_minimap flag (MMP-M5)."""

    @pytest.mark.asyncio
    async def test_toggle_double_press_no_double_mount(self, archive_app_factory):
        """Two rapid toggle calls result in unmounted state with no duplicate mounts."""
        from hermes_cli.tui.browse_minimap import BrowseMinimap
        from textual.css.query import NoMatches

        app = archive_app_factory(_browse_markers_enabled=True, _browse_minimap_default=False)
        async with app.run_test(size=(80, 24)) as pilot:
            await ready(app)
            await pilot.pause()
            app.browse_mode = True
            await pilot.pause()

            # First toggle: mount
            await app.action_toggle_minimap()
            await pilot.pause()
            assert app._browse_minimap is True

            # Second toggle: unmount (no pause between — rapid double press)
            await app.action_toggle_minimap()
            await pilot.pause()
            assert app._browse_minimap is False

            # No BrowseMinimap should remain in DOM
            try:
                app.query_one(BrowseMinimap)
                found = True
            except NoMatches:
                found = False
            assert not found

    @pytest.mark.asyncio
    async def test_toggle_mount_failure_reverts_flag(self, archive_app_factory):
        """If mount raises, _browse_minimap stays False."""
        app = archive_app_factory(_browse_markers_enabled=True, _browse_minimap_default=False)
        async with app.run_test(size=(80, 24)) as pilot:
            await ready(app)
            await pilot.pause()
            app.browse_mode = True
            await pilot.pause()

            # Patch _mount_minimap to simulate failure
            with patch.object(
                app._svc_browse,
                "_mount_minimap",
                new_callable=AsyncMock,
                return_value=False,
            ) as mock_mount:
                await app.action_toggle_minimap()
                await pilot.pause()
                mock_mount.assert_awaited_once()
            # Flag should reflect the failed-mount outcome (False returned)
            assert app._browse_minimap is False

    @pytest.mark.asyncio
    async def test_toggle_unmount_when_query_fails(self, archive_app_factory):
        """Flag True but no widget in DOM: toggle clears flag without raising."""
        app = archive_app_factory(_browse_markers_enabled=True)
        async with app.run_test(size=(80, 24)) as pilot:
            await ready(app)
            await pilot.pause()
            app.browse_mode = True
            await pilot.pause()

            # Force flag to True without actually mounting
            app._browse_minimap = True
            # Now toggle: should detect NoMatches and clear flag cleanly
            await app.action_toggle_minimap()
            await pilot.pause()
            assert app._browse_minimap is False


# ---------------------------------------------------------------------------
# TestUnifiedMountPath — MMP-M6
# ---------------------------------------------------------------------------

class TestUnifiedMountPath:
    """Unified _mount_minimap helper; mount_minimap_default deleted (MMP-M6)."""

    @pytest.mark.asyncio
    async def test_default_mount_uses_unified_path(self, archive_app_factory):
        """minimap_default=True enters browse mode and mounts via _mount_minimap."""
        from hermes_cli.tui.browse_minimap import BrowseMinimap

        app = archive_app_factory(_browse_markers_enabled=True, _browse_minimap_default=True)
        async with app.run_test(size=(80, 24)) as pilot:
            await ready(app)
            await pilot.pause()
            app.browse_mode = True
            await pilot.pause(0.2)
            assert app._browse_minimap is True
            # Exactly one BrowseMinimap
            mms = list(app.query(BrowseMinimap))
            assert len(mms) == 1

    @pytest.mark.asyncio
    async def test_default_mount_failure_resets_flag(self, archive_app_factory):
        """If _mount_minimap fails during auto-mount, _browse_minimap stays False."""
        app = archive_app_factory(_browse_markers_enabled=True, _browse_minimap_default=True)
        async with app.run_test(size=(80, 24)) as pilot:
            await ready(app)
            await pilot.pause()

            # Patch before browse mode triggers the call
            with patch.object(
                app._svc_browse,
                "_mount_minimap",
                new_callable=AsyncMock,
                return_value=False,
            ):
                app.browse_mode = True
                await pilot.pause(0.2)
            # Flag must be False because mock returned False
            assert app._browse_minimap is False

    @pytest.mark.asyncio
    async def test_default_mount_skipped_when_markers_disabled(self, archive_app_factory):
        """Markers off blocks the toggle, so auto-mount must not show a minimap the user cannot toggle."""
        from hermes_cli.tui.browse_minimap import BrowseMinimap

        app = archive_app_factory(_browse_markers_enabled=False, _browse_minimap_default=True)
        async with app.run_test(size=(80, 24)) as pilot:
            await ready(app)
            await pilot.pause()
            app.browse_mode = True
            await pilot.pause(0.2)
            assert app._browse_minimap is False
            assert len(list(app.query(BrowseMinimap))) == 0

    def test_mount_minimap_default_symbol_removed(self):
        """mount_minimap_default no longer exists on BrowseService (MMP-M6 deletion)."""
        from hermes_cli.tui.services.browse import BrowseService
        assert getattr(BrowseService, "mount_minimap_default", None) is None


# ---------------------------------------------------------------------------
# TestBlockedToggleHint — MMP-M7
# ---------------------------------------------------------------------------

class TestBlockedToggleHint:
    """Flash hint when toggle blocked by disabled markers (MMP-M7)."""

    @pytest.mark.asyncio
    async def test_blocked_toggle_flashes_hint(self, archive_app_factory):
        """_flash_hint called with expected message when markers disabled."""
        app = archive_app_factory(_browse_markers_enabled=False)
        async with app.run_test(size=(80, 24)) as pilot:
            await ready(app)
            await pilot.pause()
            app.browse_mode = True
            await pilot.pause()

            flash_calls: list = []
            original = app._flash_hint

            def _capture(msg, *args, **kwargs):
                flash_calls.append(msg)
                return original(msg, *args, **kwargs)

            with patch.object(app, "_flash_hint", side_effect=_capture):
                await app.action_toggle_minimap()
                await pilot.pause()

            assert any(
                "Anchor markers disabled" in m for m in flash_calls
            ), f"Expected hint not found in: {flash_calls}"

    @pytest.mark.asyncio
    async def test_blocked_toggle_does_not_mount(self, archive_app_factory):
        """No BrowseMinimap mounts when markers are disabled."""
        from hermes_cli.tui.browse_minimap import BrowseMinimap
        from textual.css.query import NoMatches

        app = archive_app_factory(_browse_markers_enabled=False, _browse_minimap_default=False)
        async with app.run_test(size=(80, 24)) as pilot:
            await ready(app)
            await pilot.pause()
            app.browse_mode = True
            await pilot.pause()
            await app.action_toggle_minimap()
            await pilot.pause()

            try:
                app.query_one(BrowseMinimap)
                found = True
            except NoMatches:
                found = False
            assert not found
            assert app._browse_minimap is False

    @pytest.mark.asyncio
    async def test_unblocked_toggle_no_hint(self, archive_app_factory):
        """_flash_hint is NOT called when markers are enabled and toggle proceeds."""
        app = archive_app_factory(_browse_markers_enabled=True)
        async with app.run_test(size=(80, 24)) as pilot:
            await ready(app)
            await pilot.pause()
            app.browse_mode = True
            await pilot.pause()

            flash_calls: list = []

            def _capture(msg, *args, **kwargs):
                flash_calls.append(msg)

            with patch.object(app, "_flash_hint", side_effect=_capture):
                await app.action_toggle_minimap()
                await pilot.pause()

            marker_hints = [m for m in flash_calls if "Anchor markers disabled" in m]
            assert not marker_hints, f"Unexpected hint fired: {marker_hints}"


# ---------------------------------------------------------------------------
# TestHelpOverlay — MMP-M8 (browse keys in the keyboard reference)
# ---------------------------------------------------------------------------

class TestHelpOverlay:
    """MMP-M8: users can find minimap keys in the existing keyboard reference."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("width", [60, 100])
    async def test_browse_help_overlay_exists_or_documented(self, width):
        """Browse help must list both minimap keys at narrow and wide widths."""
        from textual.app import App
        from textual.widgets import Static
        from rich.text import Text
        from hermes_cli.tui.widgets.overlays import KeymapOverlay

        class Host(App):
            def compose(self):
                yield KeymapOverlay()

        async with Host().run_test(size=(width, 40)) as pilot:
            overlay = pilot.app.query_one(KeymapOverlay)
            overlay.show_overlay()
            await pilot.pause()
            content = overlay.query_one("#keymap-content", Static).content
            text = Text.from_markup(str(content)).plain
            assert "Browse mode (Ctrl+B)" in text
            assert "Toggle minimap" in text
            assert "\\" in text and "|" in text
