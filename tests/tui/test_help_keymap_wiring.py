"""Tests for spec_tui_wire_help_keymap_reconcile.md (TUI-WIRE-9 / WIRE-10).

13 tests across:
  - TestWire9HelpCanonical (8)
  - TestWire10ToolPanelHelp  (5)
"""
from __future__ import annotations

import types
from unittest.mock import MagicMock, patch

import pytest
from textual.binding import Binding
from textual.css.query import NoMatches


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _bindings_for(cls) -> list[Binding]:
    """Return BINDINGS list from a Textual widget class as a flat list of Binding."""
    out: list[Binding] = []
    for b in cls.BINDINGS:
        if isinstance(b, Binding):
            out.append(b)
        elif isinstance(b, tuple):
            out.append(Binding(*b))
    return out


def _has_binding(cls, key: str, action: str) -> bool:
    for b in _bindings_for(cls):
        if b.key == key and b.action == action:
            return True
    return False


def _find_binding(cls, key: str, action: str) -> Binding | None:
    for b in _bindings_for(cls):
        if b.key == key and b.action == action:
            return b
    return None


# ---------------------------------------------------------------------------
# TestWire9HelpCanonical (8)
# ---------------------------------------------------------------------------


class TestWire9HelpCanonical:

    def test_help_canonical_overlay(self) -> None:
        """action_show_help opens HelpOverlay, not KeymapOverlay."""
        from hermes_cli.tui.app import HermesApp
        from hermes_cli.tui.overlays import HelpOverlay
        from hermes_cli.tui.widgets.overlays import KeymapOverlay

        help_ov = MagicMock(spec=HelpOverlay)
        help_ov.has_class = MagicMock(return_value=False)
        keymap_ov = MagicMock(spec=KeymapOverlay)

        def fake_query_one(cls):
            if cls is HelpOverlay:
                return help_ov
            if cls is KeymapOverlay:
                return keymap_ov
            raise NoMatches

        app = MagicMock(spec=HermesApp)
        app.query_one = fake_query_one
        HermesApp.action_show_help(app)

        help_ov.show_overlay.assert_called_once()
        keymap_ov.show.assert_not_called()
        keymap_ov.show_overlay.assert_not_called()

    def test_help_canonical_overlay_second_press_dismisses(self) -> None:
        """Second F1 press dismisses HelpOverlay."""
        from hermes_cli.tui.app import HermesApp
        from hermes_cli.tui.overlays import HelpOverlay

        help_ov = MagicMock(spec=HelpOverlay)
        help_ov.has_class = MagicMock(return_value=True)  # already visible

        app = MagicMock(spec=HermesApp)
        app.query_one = MagicMock(return_value=help_ov)
        HermesApp.action_show_help(app)

        help_ov.dismiss_overlay.assert_called_once()
        help_ov.show_overlay.assert_not_called()

    def test_slash_help_opens_help_overlay(self) -> None:
        """/help opens HelpOverlay; does not open KeymapOverlay."""
        from hermes_cli.tui.overlays import HelpOverlay
        from hermes_cli.tui.services.commands import CommandsService
        from hermes_cli.tui.widgets.overlays import KeymapOverlay

        help_ov = MagicMock(spec=HelpOverlay)
        help_ov.has_class = MagicMock(return_value=False)
        keymap_ov = MagicMock(spec=KeymapOverlay)

        app = MagicMock()
        app.ctx.dismiss_all_info_overlays = MagicMock()

        def fake_query_one(cls):
            if cls is HelpOverlay:
                return help_ov
            if cls is KeymapOverlay:
                return keymap_ov
            raise NoMatches

        app.query_one = fake_query_one
        svc = CommandsService.__new__(CommandsService)
        svc._app = app  # type: ignore[attr-defined]
        svc.app = app  # type: ignore[attr-defined]

        handled = CommandsService.handle_tui_command(svc, "/help")
        assert handled is True
        help_ov.show_overlay.assert_called_once()
        keymap_ov.show.assert_not_called()
        keymap_ov.show_overlay.assert_not_called()

    def test_keymap_reachable_from_help(self) -> None:
        """action_show_keymap dismisses HelpOverlay and opens KeymapOverlay.
        Also pin bindings: ctrl+k for show_keymap (priority=True), f1 for dismiss (priority=True).
        """
        from hermes_cli.tui.overlays.reference import HelpOverlay
        from hermes_cli.tui.widgets.overlays import KeymapOverlay

        # binding pins
        b_ck = _find_binding(HelpOverlay, "ctrl+k", "show_keymap")
        assert b_ck is not None, "HelpOverlay must bind ctrl+k -> show_keymap"
        assert b_ck.priority is True, "ctrl+k must be priority=True"
        assert not _has_binding(HelpOverlay, "k", "show_keymap")
        assert not _has_binding(HelpOverlay, "f2", "show_keymap")
        assert not _has_binding(HelpOverlay, "f3", "show_keymap")

        b_f1 = _find_binding(HelpOverlay, "f1", "dismiss")
        assert b_f1 is not None, "HelpOverlay must bind f1 -> dismiss"
        assert b_f1.priority is True, "f1 dismiss must be priority=True"

        # action invocation
        keymap_ov = MagicMock(spec=KeymapOverlay)
        help_ov = HelpOverlay.__new__(HelpOverlay)
        help_ov.dismiss_overlay = MagicMock()  # type: ignore[method-assign]
        fake_app = MagicMock()
        fake_app.query_one = MagicMock(return_value=keymap_ov)
        with patch.object(HelpOverlay, "app", new_callable=lambda: property(lambda s: fake_app)):
            HelpOverlay.action_show_keymap(help_ov)
        help_ov.dismiss_overlay.assert_called_once()
        keymap_ov.show_overlay.assert_called_once()

    def test_help_overlay_advertises_keymap_in_title(self) -> None:
        from hermes_cli.tui.overlays.reference import HelpOverlay
        assert HelpOverlay._modal_title == "Commands  ·  [Ctrl+K] Keymap"

    def test_double_slash_help_preserves_filter(self) -> None:
        """Second /help while HelpOverlay --visible is a no-op; filter state preserved."""
        from hermes_cli.tui.overlays import HelpOverlay
        from hermes_cli.tui.services.commands import CommandsService

        help_ov = MagicMock(spec=HelpOverlay)
        help_ov.has_class = MagicMock(return_value=True)  # already visible
        app = MagicMock()
        app.ctx.dismiss_all_info_overlays = MagicMock()
        app.query_one = MagicMock(return_value=help_ov)
        svc = CommandsService.__new__(CommandsService)
        svc._app = app  # type: ignore[attr-defined]
        svc.app = app  # type: ignore[attr-defined]

        handled = CommandsService.handle_tui_command(svc, "/help")
        assert handled is True
        app.ctx.dismiss_all_info_overlays.assert_not_called()
        help_ov.show_overlay.assert_not_called()
        help_ov.dismiss_overlay.assert_not_called()

    def test_dismiss_floating_panels_dismisses_help_overlay(self) -> None:
        """_dismiss_floating_panels dismisses HelpOverlay when --visible."""
        from hermes_cli.tui.app import HermesApp
        from hermes_cli.tui.overlays import HelpOverlay
        from hermes_cli.tui.widgets.overlays import HistorySearchOverlay, KeymapOverlay

        help_ov = MagicMock(spec=HelpOverlay)
        help_ov.has_class = MagicMock(return_value=True)
        keymap_ov = MagicMock(spec=KeymapOverlay)
        keymap_ov.has_class = MagicMock(return_value=False)
        hist_ov = MagicMock(spec=HistorySearchOverlay)
        hist_ov.has_class = MagicMock(return_value=False)

        def fake_query_one(cls):
            if cls is HelpOverlay:
                return help_ov
            if cls is KeymapOverlay:
                return keymap_ov
            if cls is HistorySearchOverlay:
                return hist_ov
            raise NoMatches

        app = MagicMock(spec=HermesApp)
        app.query_one = fake_query_one
        HermesApp._dismiss_floating_panels(app)
        help_ov.dismiss_overlay.assert_called_once()

    def test_keymap_overlay_rows_reflect_new_bindings(self) -> None:
        """Both _KM_SECTIONS_WIDE and _KM_SECTIONS_NARROW reflect new bindings."""
        from hermes_cli.tui.widgets.overlays import _KM_SECTIONS_NARROW, _KM_SECTIONS_WIDE

        for sections in (_KM_SECTIONS_WIDE, _KM_SECTIONS_NARROW):
            # Flatten rows
            all_rows: list[tuple] = []
            tool_panel_rows: list[tuple] = []
            overlay_section_rows: list[tuple] = []
            for title, rows in sections:
                all_rows.extend(rows)
                if "Tool Panel" in title:
                    tool_panel_rows.extend(rows)
                if "Overlays" in title:
                    overlay_section_rows.extend(rows)

            # (a) Panel help in Tool Panel
            assert ("Panel help", "?") in tool_panel_rows, f"missing Panel help in {sections is _KM_SECTIONS_WIDE and 'wide' or 'narrow'}"
            # (b) Context menu with Ctrl+Space in Tool Panel
            assert ("Context menu", "Ctrl+Space") in tool_panel_rows
            # (c) Help -> F1 in Overlays section
            assert ("Help", "F1") in overlay_section_rows
            # (d) Keymap -> Ctrl+K in Overlays section
            assert ("Keymap", "Ctrl+K") in overlay_section_rows
            # (e) No row contains both '?' and 'F1' as adjacent hotkeys
            for row in all_rows:
                hotkeys = row[1:]
                assert not ("?" in hotkeys and "F1" in hotkeys), (
                    f"stale combined row found: {row}"
                )
            # (f) stale standalone ("Context menu", "?") absent
            assert ("Context menu", "?") not in all_rows


# ---------------------------------------------------------------------------
# TestWire10ToolPanelHelp (5)
# ---------------------------------------------------------------------------


class TestWire10ToolPanelHelp:

    def test_tool_panel_help_question_binding(self) -> None:
        from hermes_cli.tui.tool_panel._core import ToolPanel
        assert _has_binding(ToolPanel, "question_mark", "show_help")
        assert not _has_binding(ToolPanel, "f1", "show_help")

    def test_tool_panel_help_no_dead_mount(self) -> None:
        """(a) BINDINGS has exactly one question_mark/show_help entry; (b) action_show_help invokes show_overlay."""
        from hermes_cli.tui.overlays import ToolPanelHelpOverlay
        from hermes_cli.tui.tool_panel._actions import _ToolPanelActionsMixin
        from hermes_cli.tui.tool_panel._core import ToolPanel

        matches = [b for b in _bindings_for(ToolPanel) if b.key == "question_mark" and b.action == "show_help"]
        assert len(matches) == 1, f"expected exactly 1 question_mark/show_help binding, got {len(matches)}"

        # mock overlay; call action through mixin
        overlay = MagicMock(spec=ToolPanelHelpOverlay)
        overlay.has_class = MagicMock(return_value=False)
        with patch.object(ToolPanelHelpOverlay, "show_overlay", MagicMock()) as mock_show:
            fake_self = MagicMock()
            fake_self.app.query_one = MagicMock(return_value=overlay)
            _ToolPanelActionsMixin.action_show_help(fake_self)
        overlay.show_overlay.assert_called_once()

    def test_tool_panel_context_menu_rebinding(self) -> None:
        from hermes_cli.tui.tool_panel._core import ToolPanel
        ctx_bindings = [b for b in _bindings_for(ToolPanel) if b.action == "show_context_menu"]
        assert len(ctx_bindings) >= 1
        for b in ctx_bindings:
            assert b.key != "question_mark", "context menu must not be on `?`"
        # chosen key not bound to a different action
        for b in ctx_bindings:
            other = [x for x in _bindings_for(ToolPanel) if x.key == b.key and x.action != "show_context_menu"]
            assert other == [], f"key {b.key!r} bound to multiple actions: {other}"

    def test_tool_panel_action_show_help_uses_show_overlay(self) -> None:
        """action_show_help calls show_overlay()/dismiss_overlay(), not raw add_class("--visible")."""
        from hermes_cli.tui.overlays import ToolPanelHelpOverlay
        from hermes_cli.tui.tool_panel._actions import _ToolPanelActionsMixin

        overlay = MagicMock(spec=ToolPanelHelpOverlay)
        overlay.has_class = MagicMock(return_value=False)
        fake_self = MagicMock()
        fake_self.app.query_one = MagicMock(return_value=overlay)
        _ToolPanelActionsMixin.action_show_help(fake_self)
        overlay.show_overlay.assert_called_once()
        overlay.add_class.assert_not_called()

        # toggle case
        overlay2 = MagicMock(spec=ToolPanelHelpOverlay)
        overlay2.has_class = MagicMock(return_value=True)
        fake_self2 = MagicMock()
        fake_self2.app.query_one = MagicMock(return_value=overlay2)
        _ToolPanelActionsMixin.action_show_help(fake_self2)
        overlay2.dismiss_overlay.assert_called_once()
        overlay2.remove_class.assert_not_called()

    def test_keys_flash_text_mentions_question_mark(self) -> None:
        """services/keys.py flash text on unknown slash includes both F1 and ?."""
        from hermes_cli.tui.services import keys as keys_mod

        captured: list[str] = []

        fake_app = MagicMock()
        fake_app._flash_hint = MagicMock(side_effect=lambda msg, *a, **kw: captured.append(msg))
        fake_app._svc_commands.handle_tui_command = MagicMock(return_value=False)
        fake_app.agent_running = False
        fake_app._svc_bash.is_running = False
        fake_app.cli = MagicMock()
        fake_app.cli._postamble_pending = False
        fake_inp = MagicMock()
        fake_app.query_one = MagicMock(return_value=fake_inp)

        event = types.SimpleNamespace(value="/nonexistent")

        with patch.object(keys_mod, "_is_known_slash_command", return_value=(False, "unknown command")), \
             patch.object(keys_mod, "_get_known_skills", return_value=set()):
            svc = keys_mod.KeyDispatchService.__new__(keys_mod.KeyDispatchService)
            svc.app = fake_app  # type: ignore[attr-defined]
            try:
                keys_mod.KeyDispatchService.dispatch_input_submitted(svc, event)
            except Exception:
                pass

        assert captured, "expected _flash_hint to be invoked"
        msg = captured[0]
        assert "F1" in msg and "?" in msg, f"flash text missing F1/?: {msg!r}"
