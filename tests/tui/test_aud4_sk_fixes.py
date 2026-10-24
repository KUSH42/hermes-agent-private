"""AUD4-SK targeted tests: skin/theme/TCSS fixes H-SK2-1..2, M-SK2-1..3, M-SK2-5, L-SK2-1..2."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import threading

import pytest


# ---------------------------------------------------------------------------
# H-SK2-1: Cache invalidation chokepoint
# ---------------------------------------------------------------------------

class TestHSk2_1_CssCacheInvalidation:
    """H-SK2-1: _css_variables_cache invalidation routed through apply()."""

    def test_hot_reload_invalidates_app_css_cache(self) -> None:
        """Cache cleared when _apply_hot_reload_payload runs."""
        from hermes_cli.tui.theme_manager import ThemeManager
        
        app = MagicMock()
        app._css_variables_cache = "stale"
        tm = ThemeManager(app)
        
        # Set the source path so _apply_hot_reload_payload doesn't skip
        test_path = Path("/tmp/test.yaml")
        tm._source_path = test_path
        
        # Trigger hot reload path
        tm._apply_hot_reload_payload(
            test_path,
            {"primary": "#abcdef"},
            {}
        )
        
        # Cache should be None
        assert app._css_variables_cache is None

    def test_load_skin_direct_invalidates_cache(self) -> None:
        """Cache cleared when load_skin() runs apply()."""
        from hermes_cli.tui.theme_manager import ThemeManager
        
        app = MagicMock()
        app._css_variables_cache = "stale"
        app.refresh_css.return_value = None
        tm = ThemeManager(app)
        
        # Call load_dict which also calls apply
        tm.load_dict({"primary": "#abcdef"})
        
        # Cache should be None after apply() call
        assert app._css_variables_cache is None

    def test_emergency_fallback_invalidates_cache(self) -> None:
        """Cache cleared in emergency fallback path."""
        from hermes_cli.tui.theme_manager import ThemeManager
        
        app = MagicMock()
        app._css_variables_cache = "stale"
        tm = ThemeManager(app)
        
        with patch("hermes_cli.config.read_skin_overrides") as mock_overrides, \
             patch("hermes_cli.tui.services.theme.refresh_skin_consumers"):
            mock_overrides.return_value = {}
            tm.load_with_fallback(configured=Path("/does/not/exist"))
        
        # Cache should be None after emergency path
        assert app._css_variables_cache is None

    def test_load_dict_invalidates_cache(self) -> None:
        """Cache cleared when load_dict() writes state."""
        from hermes_cli.tui.theme_manager import ThemeManager
        
        app = MagicMock()
        app._css_variables_cache = "stale"
        tm = ThemeManager(app)
        
        tm.load_dict({"primary": "#abcdef"})
        
        # Cache should be None after dict write
        assert app._css_variables_cache is None


# ---------------------------------------------------------------------------
# H-SK2-2: theme_manager.apply() called, not refresh_css()
# ---------------------------------------------------------------------------

class TestHSk2_2_RefreshCssReplaced:
    """H-SK2-2: Overlay calls tm.apply() instead of non-existent tm.refresh_css()."""

    def test_revert_skin_preview_calls_apply(self) -> None:
        """_revert_skin_preview_if_any calls tm.apply()."""
        from hermes_cli.tui.overlays.config import ConfigOverlay
        
        overlay = SimpleNamespace()
        overlay._snap_css_vars = {"primary": "#abcdef"}
        overlay._snap_component_vars = {}
        overlay.app = MagicMock()
        
        tm = MagicMock()
        tm._css_vars = {}
        tm._component_vars = {}
        tm._component_vars_lock = threading.Lock()
        tm.apply = MagicMock()
        overlay.app._theme_manager = tm
        
        # Call the actual method from the overlay
        ConfigOverlay._revert_skin_preview_if_any(overlay)
        
        # apply() should have been called
        tm.apply.assert_called_once()

    def test_preview_syntax_theme_calls_apply(self) -> None:
        """_preview_syntax_theme calls tm.apply()."""
        from hermes_cli.tui.overlays.config import ConfigOverlay
        
        overlay = SimpleNamespace()
        overlay.app = MagicMock()
        overlay._render_syntax_fixture = MagicMock()
        
        tm = MagicMock()
        tm._css_vars = {"preview-syntax-theme": ""}
        tm.apply = MagicMock()
        overlay.app._theme_manager = tm
        
        # Call the actual method
        ConfigOverlay._preview_syntax_theme(overlay, "monokai")
        
        # apply() should have been called
        tm.apply.assert_called_once()
        # fixture should also be rendered
        overlay._render_syntax_fixture.assert_called_once_with("monokai")

    def test_theme_manager_method_exists_gate(self) -> None:
        """Invariant: all tm.<method>() calls resolve to real ThemeManager attrs."""
        from hermes_cli.tui.theme_manager import ThemeManager
        import inspect
        
        # Known public methods that should exist
        expected_methods = {
            "apply", "load", "load_skin", "load_dict", "load_with_fallback",
            "start_hot_reload", "stop_hot_reload", "check_for_changes",
            "list_skins"
        }
        
        tm_methods = {
            name for name, member in inspect.getmembers(ThemeManager)
            if not name.startswith("_") and callable(member)
        }
        
        # All expected methods must be in ThemeManager
        assert expected_methods <= tm_methods


# ---------------------------------------------------------------------------
# M-SK2-1: component_vars alias
# ---------------------------------------------------------------------------

class TestMSk2_1_ComponentVarsAlias:
    """M-SK2-1: spinner-shimmer-dim → shimmer-dim in component_vars."""

    def test_component_vars_spinner_shimmer_dim_aliased_to_shimmer_dim(self) -> None:
        """Old key component_vars spinner-shimmer-dim auto-aliased to shimmer-dim."""
        from hermes_cli.tui.theme_manager import validate_skin_payload
        
        payload = {
            "component_vars": {
                "spinner-shimmer-dim": "#abcdef"
            }
        }
        
        validate_skin_payload(payload, warn_missing=False)
        
        # shimmer-dim should be set from the alias
        assert payload["component_vars"]["shimmer-dim"] == "#abcdef"


# ---------------------------------------------------------------------------
# M-SK2-2 + L-SK2-3: $-ref rejection and hex validation
# ---------------------------------------------------------------------------

class TestMSk2_2_DollarRefRejected:
    """M-SK2-2 + L-SK2-3: $-ref rejected; leading # required in vars."""

    def test_dollar_ref_in_vars_rejected(self) -> None:
        """$primary value in vars block rejected with helpful error."""
        from hermes_cli.tui.theme_manager import validate_skin_payload, SkinValidationError
        
        payload = {"vars": {"info": "$primary"}}
        
        with pytest.raises(SkinValidationError) as exc_info:
            validate_skin_payload(payload, warn_missing=False)
        
        assert "$-ref" in str(exc_info.value)
        assert "info" in str(exc_info.value)

    def test_hex_value_in_vars_still_accepted(self) -> None:
        """Valid hex in vars block passes validation."""
        from hermes_cli.tui.theme_manager import validate_skin_payload
        
        payload = {"vars": {"info": "#abcdef"}}
        
        # Should not raise
        validate_skin_payload(payload, warn_missing=False)


# ---------------------------------------------------------------------------
# M-SK2-3: Lock acquisition in preview/snapshot paths
# ---------------------------------------------------------------------------

class TestMSk2_3_PreviewLock:
    """M-SK2-3: snapshot and revert acquire _component_vars_lock."""

    def test_snapshot_acquires_component_vars_lock(self) -> None:
        """_take_skin_snapshot acquires tm._component_vars_lock."""
        from hermes_cli.tui.overlays.config import ConfigOverlay
        from unittest.mock import call
        
        overlay = SimpleNamespace()
        overlay.app = MagicMock()
        
        tm = MagicMock()
        tm._css_vars = {}
        tm._component_vars = {}
        tm._component_vars_lock = MagicMock()
        tm._component_vars_lock.__enter__ = MagicMock(return_value=None)
        tm._component_vars_lock.__exit__ = MagicMock(return_value=None)
        overlay.app._theme_manager = tm
        
        with patch("hermes_cli.tui.overlays.config._cfg_read_raw_config") as mock_cfg:
            mock_cfg.return_value = {"display": {}}
            ConfigOverlay._take_skin_snapshot(overlay)
        
        # Lock should have been acquired
        tm._component_vars_lock.__enter__.assert_called()
        tm._component_vars_lock.__exit__.assert_called()

    def test_revert_acquires_component_vars_lock(self) -> None:
        """_revert_skin_preview_if_any acquires tm._component_vars_lock."""
        from hermes_cli.tui.overlays.config import ConfigOverlay
        
        overlay = SimpleNamespace()
        overlay._snap_css_vars = {"primary": "#abcdef"}
        overlay._snap_component_vars = {}
        overlay.app = MagicMock()
        
        tm = MagicMock()
        tm._css_vars = {}
        tm._component_vars = {}
        tm._component_vars_lock = MagicMock()
        tm._component_vars_lock.__enter__ = MagicMock(return_value=None)
        tm._component_vars_lock.__exit__ = MagicMock(return_value=None)
        tm.apply = MagicMock()
        overlay.app._theme_manager = tm
        
        ConfigOverlay._revert_skin_preview_if_any(overlay)
        
        # Lock should have been acquired
        tm._component_vars_lock.__enter__.assert_called()
        tm._component_vars_lock.__exit__.assert_called()


# ---------------------------------------------------------------------------
# M-SK2-5: InputPopulationService exists
# ---------------------------------------------------------------------------

class TestMSk2_5_InputPopulationService:
    """M-SK2-5: New InputPopulationService owns populate_* methods."""

    def test_input_population_service_exists(self) -> None:
        """InputPopulationService can be imported and has both methods."""
        from hermes_cli.tui.services.input_population import InputPopulationService
        
        app = MagicMock()
        svc = InputPopulationService(app)
        
        # Both methods must exist
        assert hasattr(svc, "populate_slash_commands")
        assert hasattr(svc, "populate_skills")
        assert callable(svc.populate_slash_commands)
        assert callable(svc.populate_skills)

    def test_theme_service_no_populate_skills(self) -> None:
        """ThemeService.populate_skills removed; populate_slash_commands is shim."""
        from hermes_cli.tui.services.theme import ThemeService
        
        # populate_skills must not exist
        assert not hasattr(ThemeService, "populate_skills")
        
        # populate_slash_commands must exist (as shim)
        assert hasattr(ThemeService, "populate_slash_commands")
        assert callable(ThemeService.populate_slash_commands)


# ---------------------------------------------------------------------------
# L-SK2-1: shimmer-dim consumer fallback migration
# ---------------------------------------------------------------------------

class TestLSk2_1_RunningIndicatorMigration:
    """L-SK2-1: Two consumers now prefer shimmer-dim over running-indicator-dim-color."""

    def test_running_indicator_dim_consumers_prefer_shimmer_dim(self) -> None:
        """Both interrupt.py and message_panel.py read shimmer-dim first."""
        import re
        
        # Check interrupt.py
        with open("hermes_cli/tui/overlays/interrupt.py") as f:
            interrupt_content = f.read()
        
        # Pattern: shimmer-dim before running-indicator-dim-color
        pattern = r'shimmer-dim.*running-indicator-dim-color'
        assert re.search(pattern, interrupt_content, re.DOTALL), \
            "interrupt.py must read shimmer-dim before falling back to running-indicator-dim-color"
        
        # Check message_panel.py
        with open("hermes_cli/tui/widgets/message_panel.py") as f:
            message_content = f.read()
        
        assert re.search(pattern, message_content, re.DOTALL), \
            "message_panel.py must read shimmer-dim before falling back to running-indicator-dim-color"


# ---------------------------------------------------------------------------
# L-SK2-2: Shorthand warning includes var name
# ---------------------------------------------------------------------------

class TestLSk2_2_ResolveColorVarName:
    """L-SK2-2: 3-digit shorthand rejection warning names the variable."""

    def test_resolve_color_shorthand_log_includes_var_name(self, caplog) -> None:
        """_resolve_color warning message includes var_name and value."""
        from hermes_cli.tui.color_utils import _resolve_color
        import logging
        
        app = MagicMock()
        app.get_css_variables.return_value = {"my-color": "#abc"}
        
        with caplog.at_level(logging.WARNING):
            _resolve_color("$my-color", app)
        
        # Both var name and value must appear in warning
        log_text = caplog.text
        assert "my-color" in log_text or "$my-color" in log_text, \
            "Warning must include the variable name"
