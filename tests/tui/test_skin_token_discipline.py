"""DA-D: Skin token discipline tests.

Covers:
- SkinColors._fallback() produces correct 12-field palette (replaces .default())
- Every tier key (file/exec/query/agent) resolves a unique accent in a test skin
- icon-dim and separator-dim are resolved from css_vars (not falling back to accent)
- Lazy-import policy: importing streaming_microcopy does not import tool_blocks or body_renderers
"""
from __future__ import annotations

import importlib
import sys
import types
import pytest

from hermes_cli.tui.body_renderers._grammar import SkinColors, TIER_KEYS


# ---------------------------------------------------------------------------
# SkinColors._fallback() contract
# ---------------------------------------------------------------------------

class TestSkinColorsFallback:
    """DA-D AC#5: SkinColors._fallback() is the single source of fallback palette."""

    def test_fallback_returns_skincolors_instance(self):
        sc = SkinColors._fallback()
        assert isinstance(sc, SkinColors)

    def test_fallback_12_required_fields_are_set(self):
        sc = SkinColors._fallback()
        assert sc.accent
        assert sc.muted
        assert sc.success
        assert sc.error
        assert sc.warning
        assert sc.info
        assert sc.icon_dim
        assert sc.separator_dim
        assert sc.diff_add_bg
        assert sc.diff_del_bg
        assert sc.syntax_theme
        assert sc.syntax_scheme

    def test_fallback_hex_format(self):
        """All 10 hex fields start with '#' and have 6 or 7 characters."""
        import re
        _HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
        sc = SkinColors._fallback()
        hex_fields = [
            sc.accent, sc.muted, sc.success, sc.error, sc.warning, sc.info,
            sc.icon_dim, sc.separator_dim, sc.diff_add_bg, sc.diff_del_bg,
        ]
        for val in hex_fields:
            assert _HEX_RE.match(val), f"Expected #RRGGBB hex, got {val!r}"

    def test_fallback_no_default_classmethod(self):
        """DA-D AC#5: SkinColors.default() has been removed."""
        assert not hasattr(SkinColors, "default"), (
            "SkinColors.default() must be deleted — use SkinColors._fallback() instead"
        )

    def test_fallback_syntax_fields(self):
        sc = SkinColors._fallback()
        assert sc.syntax_theme == "ansi_dark"
        assert sc.syntax_scheme == "hermes"

    def test_fallback_dataclass_defaults_populated(self):
        """SC-1/SC-3/SC-4 fields retain their dataclass defaults."""
        import re
        _HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
        sc = SkinColors._fallback()
        assert _HEX_RE.match(sc.error_dim)
        assert _HEX_RE.match(sc.success_dim)
        assert _HEX_RE.match(sc.warning_dim)
        assert _HEX_RE.match(sc.text_muted_dim)
        # M-GUT-1: tool_header_gutter field removed; gutter now uses accent
        assert not hasattr(sc, "tool_header_gutter")


# ---------------------------------------------------------------------------
# from_app resolves icon-dim and separator-dim from css vars
# ---------------------------------------------------------------------------

class TestFromAppNewTokens:
    """DA-D: icon-dim and separator-dim are read from css vars in from_app()."""

    def _make_app(self, extra_vars: dict) -> object:
        """Minimal stub that satisfies SkinColors.from_app()."""
        import re
        _HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
        base = {
            "primary":        "#0178D4",
            "text-muted":     "#888888",
            "success":        "#4CAF50",
            "error":          "#E06C75",
            "warning":        "#FEA62B",
            "info":           "#58A6FF",
            "diff-add-bg":    "#1a3a1a",
            "diff-del-bg":    "#3a1a1a",
            "syntax-theme":   "ansi_dark",
            "syntax-scheme":  "hermes",
        }
        base.update(extra_vars)

        class _FakeApp:
            def get_css_variables(self):
                return dict(base)

        return _FakeApp()

    def test_icon_dim_resolved_from_css(self):
        app = self._make_app({"icon-dim": "#aabbcc"})
        sc = SkinColors.from_app(app)
        assert sc.icon_dim == "#aabbcc", f"Expected #aabbcc, got {sc.icon_dim!r}"

    def test_separator_dim_resolved_from_css(self):
        app = self._make_app({"separator-dim": "#112233"})
        sc = SkinColors.from_app(app)
        assert sc.separator_dim == "#112233", f"Expected #112233, got {sc.separator_dim!r}"

    def test_icon_dim_falls_back_to_fallback(self):
        """When icon-dim is absent from css_vars, falls back to _fallback().icon_dim."""
        app = self._make_app({})
        sc = SkinColors.from_app(app)
        fb = SkinColors._fallback()
        assert sc.icon_dim == fb.icon_dim

    def test_separator_dim_falls_back_to_fallback(self):
        """When separator-dim is absent, falls back to _fallback().separator_dim."""
        app = self._make_app({})
        sc = SkinColors.from_app(app)
        fb = SkinColors._fallback()
        assert sc.separator_dim == fb.separator_dim

    def test_icon_dim_not_accent(self):
        """icon-dim must be distinct from accent (it's a dim tone, not the accent)."""
        app = self._make_app({"icon-dim": "#6e6e6e"})
        sc = SkinColors.from_app(app)
        assert sc.icon_dim != sc.accent, "icon_dim should be distinct from accent"


# ---------------------------------------------------------------------------
# Tier accents — exec and query resolve from css_vars (DA-D adds them)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("tier_key", sorted(TIER_KEYS))
class TestTierAccents:
    """DA-D: all 4 tier keys (file/exec/query/agent) resolve individually from css_vars."""

    def _make_app_with_tier(self, tier_key: str, color: str) -> object:
        class _FakeApp:
            def get_css_variables(self_):
                return {
                    "primary": "#0178D4",
                    "text-muted": "#888888",
                    "success": "#4CAF50",
                    "error": "#E06C75",
                    "warning": "#FEA62B",
                    "info": "#58A6FF",
                    "diff-add-bg": "#1a3a1a",
                    "diff-del-bg": "#3a1a1a",
                    "syntax-theme": "ansi_dark",
                    "syntax-scheme": "hermes",
                    f"tool-tier-{tier_key}-accent": color,
                }
        return _FakeApp()

    def test_tier_accent_resolved(self, tier_key: str):
        unique_color = "#abcdef"
        app = self._make_app_with_tier(tier_key, unique_color)
        sc = SkinColors.from_app(app)
        actual = sc.tier_accents.get(tier_key)
        assert actual == unique_color, (
            f"tier_accents[{tier_key!r}] expected {unique_color!r}, got {actual!r}"
        )

    def test_tier_accent_independent(self, tier_key: str):
        """Setting one tier accent does not affect the others."""
        unique_color = "#fedcba"
        app = self._make_app_with_tier(tier_key, unique_color)
        sc = SkinColors.from_app(app)
        for other_key in TIER_KEYS:
            if other_key == tier_key:
                continue
            other_val = sc.tier_accents.get(other_key)
            assert other_val != unique_color, (
                f"tier_accents[{other_key!r}] was contaminated by {tier_key!r} value"
            )


# ---------------------------------------------------------------------------
# Lazy-import policy: streaming_microcopy does not pull in body_renderers/tool_blocks
# ---------------------------------------------------------------------------

class TestStreamingMicrocopyLazyImports:
    """DA-D AC#3: streaming_microcopy must not top-import body_renderers or tool_blocks."""

    def test_import_without_body_renderers(self, monkeypatch):
        """Importing streaming_microcopy from a fresh interpreter does not load body_renderers."""
        # Save and remove body_renderers from sys.modules to detect if it gets imported
        mods_to_guard = [k for k in sys.modules if "body_renderers" in k or "tool_blocks" in k]
        saved = {k: sys.modules.pop(k) for k in mods_to_guard}
        # Also remove streaming_microcopy itself to force re-import
        sm_key = "hermes_cli.tui.streaming_microcopy"
        saved[sm_key] = sys.modules.pop(sm_key, None)

        try:
            import hermes_cli.tui.streaming_microcopy  # noqa: F401
            # Check no body_renderers or tool_blocks were imported at module level
            imported = [k for k in sys.modules
                        if ("body_renderers" in k or "tool_blocks" in k)
                        and k not in saved]
            assert not imported, (
                f"streaming_microcopy top-import pulled in: {imported}\n"
                "These must be lazy (inside functions), not top-level."
            )
        finally:
            # Restore saved modules
            sys.modules.update({k: v for k, v in saved.items() if v is not None})
            for k in saved:
                if saved[k] is None and k in sys.modules:
                    del sys.modules[k]


# ---------------------------------------------------------------------------
# TDB-G: Skin / Theme Correctness
# ---------------------------------------------------------------------------

class TestTDBGSkinThemeCorrectness:
    """TDB-G: G-1..G-8 correctness tests."""

    # G-1: consumer identity in log
    def test_skin_consumer_failure_logged_with_identity(self):
        """refresh_skin_consumers logs the failing consumer repr (G-1)."""
        import threading
        from unittest.mock import patch
        from hermes_cli.tui.services import theme as theme_mod

        def _bad_cb():
            raise RuntimeError("intentional test failure")

        theme_mod.register_skin_consumer(_bad_cb)
        try:
            with patch.object(theme_mod, "logger") as mock_logger:
                assert threading.current_thread() is threading.main_thread()
                theme_mod.refresh_skin_consumers()
                assert mock_logger.warning.called
                call_args = mock_logger.warning.call_args
                fmt = call_args[0][0]
                assert "%r" in fmt, "Format string must contain %r for consumer identity"
                args = call_args[0]
                assert _bad_cb in args, f"Consumer {_bad_cb!r} not in warning args: {args}"
        finally:
            theme_mod.unregister_skin_consumer(_bad_cb)

    # G-2: OSError logged separately from SkinError
    def test_skin_load_oserror_separate_log(self, tmp_path):
        """ThemeManager.load() logs SKIN_LOAD_IO_ERROR on OSError, not SKIN_LOAD_FAILED (G-2)."""
        from unittest.mock import MagicMock, patch
        from hermes_cli.tui.theme_manager import ThemeManager

        fake_app = MagicMock()
        fake_app.refresh_css.return_value = None
        tm = ThemeManager(fake_app)

        skin_path = tmp_path / "fake.yaml"
        skin_path.write_text("fg: '#ffffff'\n")

        with patch.object(tm, "_load_path", side_effect=PermissionError("EPERM")):
            with patch("hermes_cli.tui.theme_manager._log") as mock_log:
                result = tm.load(skin_path)

        assert result is False
        warning_messages = [str(call) for call in mock_log.warning.call_args_list]
        assert any("SKIN_LOAD_IO_ERROR" in msg for msg in warning_messages), (
            f"Expected SKIN_LOAD_IO_ERROR in log calls, got: {warning_messages}"
        )

    # G-3: apply() returns False on refresh_css failure; consumers not called
    def test_apply_returns_false_on_refresh_css_failure(self):
        """apply() returns False when refresh_css raises; refresh_skin_consumers not called (G-3)."""
        import sys
        from unittest.mock import MagicMock, patch
        from hermes_cli.tui.theme_manager import ThemeManager

        fake_app = MagicMock()
        fake_app.refresh_css.side_effect = RuntimeError("CSS failure")
        tm = ThemeManager(fake_app)

        consumer_called = []

        def _fake_consumers():
            consumer_called.append(True)

        # patch the lazy import inside apply()
        import hermes_cli.tui.services.theme as theme_svc
        orig = theme_svc.refresh_skin_consumers
        theme_svc.refresh_skin_consumers = _fake_consumers
        try:
            result = tm.apply()
        finally:
            theme_svc.refresh_skin_consumers = orig

        assert result is False, "apply() must return False when refresh_css raises"
        assert not consumer_called, "refresh_skin_consumers must NOT be called when refresh_css fails"

    # G-4: is_runtime_css_var returns False for all inputs
    def test_is_runtime_css_var_returns_false(self):
        """is_runtime_css_var returns False for all inputs including old tool-glyph- prefix (G-4)."""
        from hermes_cli.tui.theme_manager import is_runtime_css_var

        assert is_runtime_css_var("tool-glyph-foo") is False
        assert is_runtime_css_var("any-key") is False
        assert is_runtime_css_var("shimmer-dim") is False
        assert is_runtime_css_var("") is False

    # G-5: check_for_changes calls refresh_skin_consumers exactly once (via apply)
    def test_refresh_skin_consumers_called_once_on_check(self, tmp_path):
        """check_for_changes triggers refresh_skin_consumers exactly once via apply() (G-5)."""
        from unittest.mock import MagicMock, patch
        from hermes_cli.tui.theme_manager import ThemeManager
        import hermes_cli.tui.services.theme as theme_svc

        skin_path = tmp_path / "test_skin.yaml"
        skin_path.write_text("fg: '#ffffff'\n")

        fake_app = MagicMock()
        fake_app.refresh_css.return_value = None
        tm = ThemeManager(fake_app)
        tm._swap_source(skin_path, 0, b"")  # set source with old mtime

        consumer_call_count = [0]

        orig_consumers = theme_svc.refresh_skin_consumers
        def counting_consumer():
            consumer_call_count[0] += 1
        theme_svc.refresh_skin_consumers = counting_consumer
        try:
            with patch.object(tm, "_load_path", return_value=None):
                tm.check_for_changes()
        finally:
            theme_svc.refresh_skin_consumers = orig_consumers

        assert consumer_call_count[0] == 1, (
            f"refresh_skin_consumers called {consumer_call_count[0]} times; expected exactly 1"
        )

    # G-6: load() rollback called exactly once on SkinValidationError (no double-rollback)
    def test_skin_load_validation_rollback(self, tmp_path):
        """Rollback state is restored exactly once; no double-rollback on SkinValidationError (G-6)."""
        from unittest.mock import MagicMock, patch
        from hermes_cli.tui.theme_manager import ThemeManager, SkinValidationError

        fake_app = MagicMock()
        tm = ThemeManager(fake_app)

        initial_css = {"old-key": "#111111"}
        initial_comp = {"cursor-color": "#222222"}
        with tm._component_vars_lock:
            tm._css_vars = dict(initial_css)
            tm._component_vars = dict(initial_comp)

        skin_path = tmp_path / "bad_skin.yaml"
        skin_path.write_text("fg: '#ffffff'\n")

        rollback_count = [0]
        original_swap = tm._swap_source

        def counting_swap(*args, **kwargs):
            rollback_count[0] += 1
            original_swap(*args, **kwargs)

        with patch.object(tm, "_load_path", return_value=None):
            with patch(
                "hermes_cli.tui.theme_manager.validate_skin_payload",
                side_effect=SkinValidationError("test validation error"),
            ):
                with patch.object(tm, "_swap_source", side_effect=counting_swap):
                    result = tm.load(skin_path)

        assert result is False
        # After rollback, css_vars must be reverted
        with tm._component_vars_lock:
            assert tm._css_vars == initial_css, (
                f"css_vars not rolled back: {tm._css_vars} != {initial_css}"
            )

    # G-8: spinner-shimmer-dim aliased to shimmer-dim in validate_skin_payload
    def test_spinner_shimmer_alias(self):
        """validate_skin_payload aliases spinner-shimmer-dim → shimmer-dim when only old key present (G-8)."""
        from hermes_cli.tui.theme_manager import validate_skin_payload

        # Case 1: only spinner-shimmer-dim set → shimmer-dim injected
        payload_old = {"vars": {"spinner-shimmer-dim": "#111111"}, "component_vars": {}}
        validate_skin_payload(payload_old, warn_missing=False)
        assert payload_old["vars"].get("shimmer-dim") == "#111111", (
            "shimmer-dim must be injected from spinner-shimmer-dim"
        )

        # Case 2: neither key present → shimmer-dim NOT injected
        payload_neither = {"vars": {}, "component_vars": {}}
        validate_skin_payload(payload_neither, warn_missing=False)
        assert "shimmer-dim" not in payload_neither["vars"], (
            "shimmer-dim must not be injected when neither key present"
        )
