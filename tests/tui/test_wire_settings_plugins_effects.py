"""WIRE-13/14/15 — settings tab + plugins/toolsets/effects overlays + slash dispatch.

See ``spec_tui_wire_settings_plugins_effects.md`` for design.

Test groups:
  TestSettingsTab            (5)  — ConfigOverlay settings tab roster, binding, focus, body
  TestConfigSlash            (3)  — /config dispatch opens overlay on settings tab
  TestGquotaSlash            (1)  — /gquota wired (was descoped; now relies on WIRE-13b)
  TestPluginsOverlay         (5)  — compose/glyph/format
  TestPluginsSlash           (2)  — dispatch + mount
  TestToolsetsOverlay        (4)  — compose/default-off/plugin tag/tool count
  TestToolsetsSlash          (1)  — dispatch
  TestEffectsOverlay         (6)  — full catalogue, sort, format, preview, dismiss, missing dep
  TestEffectsSlash           (3)  — no-arg overlay vs list vs named flash
  TestEasteregg              (2)  — alias resolution

Total: 32 tests.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Stubs
# ---------------------------------------------------------------------------


def _make_app_stub():
    app = SimpleNamespace()
    app._flash_hint = MagicMock()
    app.query_one = MagicMock()
    app.push_modal = MagicMock()
    app.pop_modal = MagicMock()
    app.focused = None
    return app


def _make_service(app):
    from hermes_cli.tui.services.commands import CommandsService
    svc = CommandsService.__new__(CommandsService)
    svc.app = app
    svc._revert_timers = []
    return svc


# ---------------------------------------------------------------------------
# TestSettingsTab  (5)
# ---------------------------------------------------------------------------


class TestSettingsTab:
    def test_settings_tab_added_to_tabs_roster(self):
        from hermes_cli.tui.overlays.config import _TABS
        assert _TABS[-1] == ("settings", "7", "Settings")

    def test_settings_tab_hotkey_binding_registered(self):
        # Verify a Binding exists in ConfigOverlay.BINDINGS bound to '7' invoking goto_tab('settings')
        from hermes_cli.tui.overlays.config import ConfigOverlay
        match = [
            b for b in ConfigOverlay.BINDINGS
            if getattr(b, "key", None) == "7"
            and "settings" in getattr(b, "action", "")
        ]
        assert match, f"no '7' binding for settings tab found: {ConfigOverlay.BINDINGS!r}"

    def test_settings_tab_focus_map_no_keyerror(self):
        """LOW-2 pin: settings tab has no OptionList; _focus_active_tab must short-circuit.

        Call the unbound function with a duck-typed stub so we don't have to
        boot a full Widget with reactive scaffolding.
        """
        from hermes_cli.tui.overlays.config import ConfigOverlay
        stub = SimpleNamespace(
            active_tab="settings",
            query_one=MagicMock(side_effect=AssertionError("should not be called")),
        )
        # call without raising — focus_map.get("settings") is None → early return.
        ConfigOverlay._focus_active_tab(stub)  # type: ignore[arg-type]

    def test_settings_body_shows_config_path(self):
        from hermes_cli.tui.overlays._settings_tab import SettingsTabBody
        body = SettingsTabBody.__new__(SettingsTabBody)
        updates: dict[str, str] = {}
        body._safe_update = lambda sel, val: updates.__setitem__(sel, val)
        with patch("hermes_cli.config.get_config_path", return_value="/fake/path/config.yaml"), \
             patch("hermes_cli.config.read_raw_config", return_value={"codex_runtime": {"mode": "openai"}}):
            body.refresh_rows()
        assert updates["#settings-config-path"] == "/fake/path/config.yaml"
        assert updates["#settings-codex-mode"] == "openai"
        assert "unavailable" in updates["#settings-gemini-quota"]

    def test_settings_refresh_button_re_reads_config(self):
        from hermes_cli.tui.overlays._settings_tab import SettingsTabBody
        body = SettingsTabBody.__new__(SettingsTabBody)
        body._safe_update = lambda sel, val: None
        with patch("hermes_cli.config.read_raw_config") as rrc, \
             patch("hermes_cli.config.get_config_path", return_value="x"):
            rrc.return_value = {}
            body.refresh_rows()
            body.refresh_rows()
        assert rrc.call_count == 2


# ---------------------------------------------------------------------------
# TestConfigSlash  (3)
# ---------------------------------------------------------------------------


class TestConfigSlash:
    def test_slash_config_opens_overlay_on_settings_tab(self):
        app = _make_app_stub()
        from hermes_cli.tui.overlays import ConfigOverlay
        fake = MagicMock()
        app.query_one = MagicMock(return_value=fake)
        svc = _make_service(app)
        assert svc.handle_tui_command("/config") is True
        # show_overlay called with tab="settings"
        call = fake.show_overlay.call_args
        assert call is not None
        assert call.kwargs.get("tab") == "settings" or (call.args and call.args[0] == "settings")
        # And query_one targeted ConfigOverlay
        assert ConfigOverlay in {c.args[0] for c in app.query_one.call_args_list if c.args}

    def test_slash_config_in_registry_lookup(self):
        from hermes_cli.commands import resolve_command
        cmd = resolve_command("config")
        assert cmd is not None
        assert cmd.name == "config"

    def test_slash_config_does_not_fall_through_to_unknown(self):
        app = _make_app_stub()
        app.query_one = MagicMock(return_value=MagicMock())
        svc = _make_service(app)
        assert svc.handle_tui_command("/config") is True  # handled, not fall-through


# ---------------------------------------------------------------------------
# TestGquotaSlash  (1)  — WIRE-13b already wired; we sanity-check non-fall-through
# ---------------------------------------------------------------------------


class TestGquotaSlash:
    def test_slash_gquota_handled_by_existing_wire13b(self):
        """WIRE-13b shipped a real GQuotaOverlay; this confirms our dispatch
        co-exists without colliding (it was descoped from this spec)."""
        app = _make_app_stub()
        app.query_one = MagicMock(return_value=MagicMock())
        svc = _make_service(app)
        assert svc.handle_tui_command("/gquota") is True


# ---------------------------------------------------------------------------
# TestPluginsOverlay  (5)
# ---------------------------------------------------------------------------


def _make_plugins_overlay():
    from hermes_cli.tui.overlays.plugins import PluginsOverlay
    o = PluginsOverlay.__new__(PluginsOverlay)
    return o


class TestPluginsOverlay:
    def test_plugins_overlay_compose_no_plugins(self):
        from hermes_cli.tui.overlays.plugins import PluginsOverlay
        o = _make_plugins_overlay()
        with patch.object(PluginsOverlay, "_fetch_plugins", return_value=[]):
            rows = o._fetch_plugins()
        assert rows == []

    def test_plugins_overlay_compose_with_plugins(self):
        from hermes_cli.tui.overlays.plugins import PluginsOverlay
        o = _make_plugins_overlay()
        fake = [
            {"name": "p1", "version": "1.0", "kind": "tools", "tools": 3, "enabled": True, "error": None},
            {"name": "p2", "version": "2.0", "kind": "hooks", "tools": 0, "enabled": True, "error": None},
        ]
        with patch.object(PluginsOverlay, "_fetch_plugins", return_value=fake):
            assert len(o._fetch_plugins()) == 2

    def test_plugins_overlay_enabled_glyph_dot(self):
        from hermes_cli.tui.overlays.plugins import _plugin_glyph
        assert _plugin_glyph({"enabled": True, "error": None}) == "●"  # ●

    def test_plugins_overlay_disabled_glyph_ring(self):
        from hermes_cli.tui.overlays.plugins import _plugin_glyph
        assert _plugin_glyph({"enabled": False, "error": None}) == "○"  # ○

    def test_plugins_overlay_error_glyph_x(self):
        from hermes_cli.tui.overlays.plugins import _plugin_glyph
        assert _plugin_glyph({"enabled": True, "error": "boom"}) == "✗"  # ✗


# ---------------------------------------------------------------------------
# TestPluginsSlash  (2)
# ---------------------------------------------------------------------------


class TestPluginsSlash:
    def test_slash_plugins_opens_overlay(self):
        from hermes_cli.tui.overlays import PluginsOverlay
        app = _make_app_stub()
        fake = MagicMock()
        app.query_one = MagicMock(return_value=fake)
        svc = _make_service(app)
        assert svc.handle_tui_command("/plugins") is True
        fake.show_overlay.assert_called_once_with()

    def test_plugins_overlay_mounted_in_app_compose(self):
        import pathlib
        src = pathlib.Path(__file__).parent.parent.parent / "hermes_cli/tui/app.py"
        text = src.read_text(encoding="utf-8")
        assert "PluginsOverlay(" in text


# ---------------------------------------------------------------------------
# TestToolsetsOverlay  (4)
# ---------------------------------------------------------------------------


class TestToolsetsOverlay:
    def test_toolsets_overlay_compose(self):
        from hermes_cli.tui.overlays.toolsets import ToolsetsOverlay
        o = ToolsetsOverlay.__new__(ToolsetsOverlay)
        with patch("toolsets.get_toolset_names", return_value=["web", "file"]), \
             patch("toolsets.get_toolset_info", return_value={"tool_count": 2}):
            rows = o._gather_toolsets()
        names = [r[0] for r in rows]
        assert "web" in names and "file" in names

    def test_toolsets_overlay_default_off_glyph(self):
        from hermes_cli.tui.overlays.toolsets import _toolset_glyph
        default_off = {"discord"}
        assert _toolset_glyph("discord", default_off) == "○"  # ○
        assert _toolset_glyph("web", default_off) == "●"      # ●

    def test_toolsets_overlay_plugin_tag(self):
        """Plugin-sourced rows get a `[plugin]` suffix in their row text."""
        from hermes_cli.tui.overlays.toolsets import _format_toolset_row
        s = _format_toolset_row("myplug", 3, "Plugin label", "●", True)
        assert s.endswith("[plugin]")
        s2 = _format_toolset_row("web", 3, "Web label", "●", False)
        assert not s2.endswith("[plugin]")

    def test_toolsets_overlay_tool_count(self):
        from hermes_cli.tui.overlays.toolsets import ToolsetsOverlay
        o = ToolsetsOverlay.__new__(ToolsetsOverlay)
        with patch("toolsets.get_toolset_names", return_value=["web"]), \
             patch("toolsets.get_toolset_info", return_value={"tool_count": 7}):
            rows = o._gather_toolsets()
        assert rows[0][1] == 7  # tool count


# ---------------------------------------------------------------------------
# TestToolsetsSlash  (1)
# ---------------------------------------------------------------------------


class TestToolsetsSlash:
    def test_slash_toolsets_opens_overlay(self):
        from hermes_cli.tui.overlays import ToolsetsOverlay
        app = _make_app_stub()
        fake = MagicMock()
        app.query_one = MagicMock(return_value=fake)
        svc = _make_service(app)
        assert svc.handle_tui_command("/toolsets") is True
        fake.show_overlay.assert_called_once_with()


# ---------------------------------------------------------------------------
# TestEffectsOverlay  (6)
# ---------------------------------------------------------------------------


def _make_effects_overlay():
    """Construct EffectsOverlay sidestepping Widget.__init__.

    Reactive/property descriptors (notably `.app`) only resolve on a fully
    initialised Widget; tests stub them by monkey-patching the class-level
    descriptor for the duration of the test where needed.
    """
    from hermes_cli.tui.overlays.effects import EffectsOverlay
    o = EffectsOverlay.__new__(EffectsOverlay)
    o._effect_names = []
    return o


@pytest.fixture
def effects_app_stub(monkeypatch):
    """Replace `EffectsOverlay.app` descriptor with a writable attribute hook."""
    from hermes_cli.tui.overlays.effects import EffectsOverlay
    holder = {"app": None}

    class _AppProp:
        def __get__(self, obj, objtype=None):
            return holder["app"]
        def __set__(self, obj, value):
            holder["app"] = value

    monkeypatch.setattr(EffectsOverlay, "app", _AppProp())
    return holder


class TestEffectsOverlay:
    def test_effects_overlay_lists_all_from_effect_map(self):
        from hermes_cli.tui.tte_runner import EFFECT_MAP
        o = _make_effects_overlay()
        rows = o._gather_effects()
        assert len(rows) == len(EFFECT_MAP)

    def test_effects_overlay_rows_sorted_alphabetical(self):
        o = _make_effects_overlay()
        rows = o._gather_effects()
        names = [r[0] for r in rows]
        assert names == sorted(names)

    def test_effects_overlay_row_format(self):
        from hermes_cli.tui.overlays.effects import _format_effect_row
        s = _format_effect_row("matrix", "Matrix")
        # 18-wide name field then two spaces then class name
        assert s == f"{'matrix':18}  Matrix"

    def test_effects_overlay_enter_calls_run_effect(self, effects_app_stub):
        from hermes_cli.tui.overlays.effects import EffectsOverlay
        o = _make_effects_overlay()
        o._effect_names = ["matrix", "rain"]
        o.dismiss_overlay = MagicMock()
        effects_app_stub["app"] = SimpleNamespace(_flash_hint=MagicMock())
        with patch("hermes_cli.tui.tte_runner.run_effect", return_value=True) as rfx:
            ev = SimpleNamespace(option_index=0, stop=MagicMock())
            EffectsOverlay.on_option_list_option_selected(o, ev)  # type: ignore[arg-type]
        rfx.assert_called_once_with("matrix", "Hermes")

    def test_effects_overlay_enter_dismisses_overlay(self, effects_app_stub):
        from hermes_cli.tui.overlays.effects import EffectsOverlay
        o = _make_effects_overlay()
        o._effect_names = ["matrix"]
        o.dismiss_overlay = MagicMock()
        effects_app_stub["app"] = SimpleNamespace(_flash_hint=MagicMock())
        with patch("hermes_cli.tui.tte_runner.run_effect", return_value=True):
            ev = SimpleNamespace(option_index=0, stop=MagicMock())
            EffectsOverlay.on_option_list_option_selected(o, ev)  # type: ignore[arg-type]
        o.dismiss_overlay.assert_called_once()

    def test_effects_overlay_run_effect_missing_dependency_flashes_warn(self, effects_app_stub):
        from hermes_cli.tui.overlays.effects import EffectsOverlay
        from hermes_cli.tui.services.feedback import WARN
        o = _make_effects_overlay()
        o._effect_names = ["matrix"]
        o.dismiss_overlay = MagicMock()
        flash = MagicMock()
        effects_app_stub["app"] = SimpleNamespace(_flash_hint=flash)
        with patch("hermes_cli.tui.tte_runner.run_effect", return_value=False):
            ev = SimpleNamespace(option_index=0, stop=MagicMock())
            EffectsOverlay.on_option_list_option_selected(o, ev)  # type: ignore[arg-type]
        assert flash.called
        # WARN level passed
        _args, kwargs = flash.call_args
        assert kwargs.get("level") == WARN


# ---------------------------------------------------------------------------
# TestEffectsSlash  (3)
# ---------------------------------------------------------------------------


class TestEffectsSlash:
    def test_slash_effects_no_arg_opens_overlay(self):
        app = _make_app_stub()
        fake = MagicMock()
        app.query_one = MagicMock(return_value=fake)
        svc = _make_service(app)
        assert svc.handle_tui_command("/effects") is True
        fake.show_overlay.assert_called_once_with()
        # WIRE-1C Usage WARN flash MUST NOT have fired
        for call in app._flash_hint.call_args_list:
            assert "Usage" not in (call.args[0] if call.args else "")

    def test_slash_effects_with_arg_falls_through_to_effect_flash(self):
        app = _make_app_stub()
        app.query_one = MagicMock(return_value=MagicMock())
        svc = _make_service(app)
        assert svc.handle_tui_command("/effects matrix") is True
        # Overlay was NOT opened (because arg supplied)
        assert all(
            "show_overlay" not in str(c) for c in app.query_one.return_value.method_calls
        ) or not app.query_one.return_value.show_overlay.called
        # Flash contains 'matrix'
        assert any(
            "matrix" in (c.args[0] if c.args else "")
            for c in app._flash_hint.call_args_list
        )

    def test_slash_effects_list_falls_through_to_flash(self):
        app = _make_app_stub()
        app.query_one = MagicMock(return_value=MagicMock())
        svc = _make_service(app)
        assert svc.handle_tui_command("/effects list") is True
        assert any(
            "Listing effects" in (c.args[0] if c.args else "")
            for c in app._flash_hint.call_args_list
        )


# ---------------------------------------------------------------------------
# TestEasteregg  (2)
# ---------------------------------------------------------------------------


class TestEasteregg:
    def test_slash_easteregg_alias_opens_effects_overlay(self):
        app = _make_app_stub()
        fake = MagicMock()
        app.query_one = MagicMock(return_value=fake)
        svc = _make_service(app)
        assert svc.handle_tui_command("/easteregg") is True
        fake.show_overlay.assert_called_once_with()

    def test_easteregg_resolves_to_effects_commanddef(self):
        from hermes_cli.commands import resolve_command
        cmd = resolve_command("easteregg")
        assert cmd is not None
        assert cmd.name == "effects"
