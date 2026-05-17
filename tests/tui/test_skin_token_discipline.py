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
        assert _HEX_RE.match(sc.tool_header_gutter)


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
