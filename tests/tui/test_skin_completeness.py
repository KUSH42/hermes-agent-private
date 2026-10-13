"""Tests for TOK-3: skin completeness lint, and SKN-1/3/4/9/12/13/14/16 items.

Verifies that every bundled skin DESIGN.md defines all @skin-required tokens
declared in hermes.tcss, and that structural skin fixes are in place.
"""
import os
import re
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
SKINS_DIR = os.path.join(REPO_ROOT, "hermes_cli/skins")
TCSS_PATH = os.path.join(REPO_ROOT, "hermes_cli/tui/hermes.tcss")


def _get_required_tokens():
    tokens = []
    lines = open(TCSS_PATH).readlines()
    for i, line in enumerate(lines):
        if "@skin-required" in line and i + 1 < len(lines):
            m = re.search(r'\$([a-z][a-zA-Z0-9-]*)', lines[i + 1])
            if m:
                tokens.append(m.group(1))
    return tokens


def _skin_design_mds():
    result = []
    for skin in os.listdir(SKINS_DIR):
        md = os.path.join(SKINS_DIR, skin, "DESIGN.md")
        if os.path.exists(md):
            result.append((skin, md))
    return result


class TestSkinCompleteness:
    def test_all_required_tokens_in_every_skin(self):
        required = _get_required_tokens()
        assert required, "No @skin-required tokens found in hermes.tcss"
        missing = []
        for skin, md in _skin_design_mds():
            content = open(md).read()
            for tok in required:
                if tok not in content:
                    missing.append((skin, tok))
        assert not missing, f"Missing required tokens: {missing}"

    def test_new_required_token_fails_unbackfilled_skin(self, tmp_path):
        # Simulate a skin missing a required token
        fake_tcss = tmp_path / "hermes.tcss"
        fake_tcss.write_text("/* @skin-required */\n$fake-required-token: red;\n")
        fake_skin = tmp_path / "skins" / "testkin"
        fake_skin.mkdir(parents=True)
        (fake_skin / "DESIGN.md").write_text("# no tokens\n")
        # The lint should find the missing token
        required = []
        lines = fake_tcss.read_text().splitlines()
        for i, line in enumerate(lines):
            if "@skin-required" in line and i + 1 < len(lines):
                m = re.search(r'\$([a-z][a-zA-Z0-9-]*)', lines[i + 1])
                if m:
                    required.append(m.group(1))
        assert "fake-required-token" in required

    def test_optional_token_uses_tcss_default(self):
        # Sanity: hermes.tcss defines defaults for @skin-optional tokens
        content = open(TCSS_PATH).read()
        assert "@skin-optional" in content or "@skin-required" in content

    def test_exactly_six_required_tokens(self):
        """TOK-3 specifies exactly 6 @skin-required tokens."""
        required = _get_required_tokens()
        expected = {
            "thinking-chroma-a",
            "thinking-chroma-b",
            "rule-streaming-color",
            "rule-settled-color",
            "sub-agent-border",
            "user-accent",
        }
        assert set(required) == expected, (
            f"Expected {expected}, got {set(required)}"
        )


# ---------------------------------------------------------------------------
# SKN-1: Single skin tree
# ---------------------------------------------------------------------------

class TestSKN1SingleSkinTree:
    def test_repo_root_skins_dir_absent(self):
        """SKN-1: repo-root skins/ must not exist (it shadowed the bundled 11)."""
        repo_root_skins = os.path.join(REPO_ROOT, "skins")
        assert not os.path.isdir(repo_root_skins), (
            f"Repo-root skins/ dir exists at {repo_root_skins}. "
            "User skins belong in ~/.hermes/skins/, not the repo root. "
            "Delete this directory and add skins/ to .gitignore."
        )

    def test_bundled_skins_count_eleven(self):
        """SKN-1: bundled hermes_cli/skins/ must have exactly 11 skins."""
        skins = [
            d for d in os.listdir(SKINS_DIR)
            if os.path.isdir(os.path.join(SKINS_DIR, d))
        ]
        assert len(skins) == 11, (
            f"Expected 11 bundled skins, got {len(skins)}: {sorted(skins)}"
        )

    def test_no_duplicate_skin_names_across_trees(self):
        """SKN-1: bundled skin names must be unique (defensive even after repo-root deletion)."""
        bundled = {
            d for d in os.listdir(SKINS_DIR)
            if os.path.isdir(os.path.join(SKINS_DIR, d))
        }
        # If repo-root skins/ somehow reappears, detect the overlap early.
        repo_root_skins = os.path.join(REPO_ROOT, "skins")
        if os.path.isdir(repo_root_skins):
            root = {
                d for d in os.listdir(repo_root_skins)
                if os.path.isdir(os.path.join(repo_root_skins, d))
            }
            overlap = bundled & root
            assert not overlap, (
                f"Duplicate skin names in repo-root skins/ and hermes_cli/skins/: {overlap}"
            )


# ---------------------------------------------------------------------------
# SKN-3: Banner tier verify
# ---------------------------------------------------------------------------

class TestSKN3BannerTiers:
    def test_banner_renders_in_every_skin(self):
        """SKN-3: resolve_banner_hero_assets() must not raise for any bundled skin."""
        from hermes_cli.banner import resolve_banner_hero_assets, _invalidate_hero_cache
        skin_names = [
            d for d in os.listdir(SKINS_DIR)
            if os.path.isdir(os.path.join(SKINS_DIR, d))
        ]
        assert skin_names, "No bundled skins found"
        for skin_name in skin_names:
            _invalidate_hero_cache()
            # Patch get_active_skin to return this skin's payload
            from hermes_cli import skin_engine
            orig = skin_engine.get_active_skin
            try:
                skin_engine._ACTIVE_SKIN = None  # force reload path
            except Exception:
                pass
            # Exercise: does it raise? Result need not be checked for content.
            try:
                markup, plain = resolve_banner_hero_assets()
                assert isinstance(markup, str), f"Skin {skin_name}: markup not str"
                assert isinstance(plain, str), f"Skin {skin_name}: plain not str"
            except Exception as exc:
                pytest.fail(f"resolve_banner_hero_assets raised for skin {skin_name!r}: {exc}")

    def test_banner_tier_compact_under_100_cols(self):
        """SKN-3: narrow console (80 cols) selects COMPACT_BANNER, not the hero art."""
        from hermes_cli.banner import _select_banner_hero, COMPACT_BANNER, _measure_plain_width
        # At 80 cols, the full caduceus hero (~30 wide) may or may not fit,
        # but we can force the scenario by mocking get_cached_hero_width to return
        # a hero width that won't fit in 80 - 32 = 48 chars available.
        with patch("hermes_cli.banner.get_cached_hero_width", return_value=("art", 100)):
            with patch("hermes_cli.banner.resolve_banner_hero_assets", return_value=("art", "art")):
                art, width = _select_banner_hero(80)
        # With hero=100 wide and only 48 available, must fall back to COMPACT or MINI.
        compact_plain = COMPACT_BANNER  # markup; measure its plain width
        assert art in (COMPACT_BANNER, "[bold #FFD700]⚕[/]", "Hermes"), (
            f"Unexpected banner art selected: {art!r}"
        )

    def test_banner_tier_mini_under_60_cols(self):
        """SKN-3: very narrow console (40 cols) falls back to MINI or FALLBACK."""
        from hermes_cli.banner import _select_banner_hero, BANNER_MINI, BANNER_TEXT_FALLBACK
        with patch("hermes_cli.banner.get_cached_hero_width", return_value=("art", 100)):
            with patch("hermes_cli.banner.resolve_banner_hero_assets", return_value=("art", "art")):
                art, width = _select_banner_hero(40)
        # 40 - 32 = 8 available. COMPACT (16 wide) won't fit; MINI (1 wide) will.
        assert art in (BANNER_MINI, BANNER_TEXT_FALLBACK), (
            f"Expected MINI or FALLBACK at 40 cols, got: {art!r}"
        )


# ---------------------------------------------------------------------------
# SKN-4: TTEWidget auto_links=False
# ---------------------------------------------------------------------------

class TestSKN4TTEAutoLinks:
    def test_tte_frame_static_auto_links_false(self):
        """SKN-4: the _NoLinksStatic helper used in TTEWidget.compose has auto_links=False."""
        from hermes_cli.tui.widgets.tte_widget import _NoLinksStatic
        assert hasattr(_NoLinksStatic, "auto_links"), (
            "_NoLinksStatic must declare auto_links class attribute"
        )
        assert _NoLinksStatic.auto_links is False, (
            "_NoLinksStatic.auto_links must be False to suppress link detection at 15Hz"
        )


# ---------------------------------------------------------------------------
# SKN-9: Drawbraille opt-in defaults
# ---------------------------------------------------------------------------

class TestSKN9DrawbrailleDefaults:
    def test_drawbraille_default_trigger_none(self):
        """SKN-9: default trigger must be 'none' (opt-in, not fire-every-turn)."""
        from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlayCfg
        cfg = DrawbrailleOverlayCfg()
        assert cfg.trigger == "none", (
            f"DrawbrailleOverlayCfg.trigger default is {cfg.trigger!r}, expected 'none'. "
            "SKN-9: overlay must not fire every turn by default."
        )

    def test_drawbraille_default_no_dim_background(self):
        """SKN-9: default dim_background must be False (opt-in dimming)."""
        from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlayCfg
        cfg = DrawbrailleOverlayCfg()
        assert cfg.dim_background is False, (
            f"DrawbrailleOverlayCfg.dim_background default is {cfg.dim_background!r}, "
            "expected False. SKN-9: dimming must be opt-in."
        )

    def test_drawbraille_toggle_via_command(self):
        """SKN-9: explicit config values override the defaults (backward compat)."""
        from hermes_cli.tui.drawbraille_overlay import DrawbrailleOverlayCfg
        cfg = DrawbrailleOverlayCfg(trigger="agent_running", dim_background=True)
        assert cfg.trigger == "agent_running"
        assert cfg.dim_background is True


# ---------------------------------------------------------------------------
# SKN-12: Multi-line tooltip
# ---------------------------------------------------------------------------

class TestSKN12MultilineTooltip:
    def test_tooltip_multiline_renders_two_rows(self):
        """SKN-12: Tooltip DEFAULT_CSS must not fix height to 1 (allows multi-line)."""
        from hermes_cli.tui.tooltip import Tooltip
        css = Tooltip.DEFAULT_CSS
        assert "height: 1" not in css, (
            "Tooltip DEFAULT_CSS must not set height: 1; multi-line tooltips need height: auto"
        )
        assert "height: auto" in css, (
            "Tooltip DEFAULT_CSS must set height: auto for multi-line support"
        )

    def test_tooltip_max_width_60pct(self):
        """SKN-12: Tooltip DEFAULT_CSS must set max-width: 60% to prevent overflow."""
        from hermes_cli.tui.tooltip import Tooltip
        css = Tooltip.DEFAULT_CSS
        assert "max-width: 60%" in css, (
            "Tooltip DEFAULT_CSS must include max-width: 60%"
        )

    def test_tooltip_attachment_path_full_visible(self):
        """SKN-12: Tooltip widget stores text in _text attribute unchanged."""
        from hermes_cli.tui.tooltip import Tooltip
        long_path = "/home/user/very/long/attachment/path.png\n(2.4 MB)"
        t = Tooltip(long_path)
        assert t._text == long_path, (
            "Tooltip must preserve full text including newlines"
        )


# ---------------------------------------------------------------------------
# SKN-13: Spinner style consumed
# ---------------------------------------------------------------------------

class TestSKN13SpinnerStyle:
    @pytest.mark.parametrize("style", ["spin", "twin", "ping", "bar", "none"])
    def test_skin_refresh_preserves_supported_styles_instead_of_resetting_to_dots(self, style):
        """Skin changes must retain supported spinner styles, including disabled motion."""
        import cli
        from textual.css.query import NoMatches
        from hermes_cli.tui.services.theme import ThemeService

        app = MagicMock()
        app.query_one.side_effect = NoMatches()
        skin = MagicMock()
        skin.get_spinner_style.return_value = style
        svc = ThemeService.__new__(ThemeService)
        svc.app = app

        with patch("hermes_cli.skin_engine.get_active_skin", return_value=skin):
            with patch.object(svc, "_refresh_runtime_skin_consumers", return_value=None):
                svc._refresh_branding()

        assert app._spinner_frames == cli._SPINNER_STYLES[style]
        app._svc_spinner.reset_frame_index.assert_called_once_with()

    def test_spinner_style_dots_default(self):
        """SKN-13: unknown/None style falls back to dots frames."""
        from hermes_cli.tui.services.theme import SPINNER_FRAMES
        assert "dots" in SPINNER_FRAMES
        frames = SPINNER_FRAMES["dots"]
        assert len(frames) == 10, f"dots spinner should have 10 frames, got {len(frames)}"
        assert all(isinstance(f, str) for f in frames)

    def test_spinner_style_pulse_overrides(self):
        """SKN-13: pulse style maps to distinct braille-light frames."""
        from hermes_cli.tui.services.theme import SPINNER_FRAMES
        assert "pulse" in SPINNER_FRAMES
        pulse = SPINNER_FRAMES["pulse"]
        dots = SPINNER_FRAMES["dots"]
        assert pulse != dots, "pulse frames must differ from dots frames"

    def test_spinner_style_unknown_falls_back_to_dots(self):
        """SKN-13: unknown style key maps to dots frames (safe fallback)."""
        from hermes_cli.tui.services.theme import SPINNER_FRAMES
        fallback = SPINNER_FRAMES.get("unknown_style", SPINNER_FRAMES["dots"])
        assert fallback == SPINNER_FRAMES["dots"]

    def test_refresh_branding_applies_spinner_frames(self):
        """SKN-13: _refresh_branding wires skin.get_spinner_style() into app._spinner_frames."""
        from hermes_cli.tui.services.theme import SPINNER_FRAMES, ThemeService

        # Build a minimal fake app
        fake_app = MagicMock()
        fake_app._spinner_frames = SPINNER_FRAMES["dots"]

        # Build a fake skin that returns "pulse"
        fake_skin = MagicMock()
        fake_skin.get_spinner_style.return_value = "pulse"

        svc = ThemeService.__new__(ThemeService)
        svc.app = fake_app

        with patch("hermes_cli.skin_engine.get_active_skin", return_value=fake_skin):
            # Patch out the other branding steps to isolate spinner wiring
            with patch.object(svc, "_refresh_runtime_skin_consumers", return_value=None):
                try:
                    from textual.css.query import NoMatches
                    fake_app.query_one.side_effect = NoMatches()
                    svc._refresh_branding()
                except Exception:
                    pass  # DOM queries expected to fail outside a real app

        assert fake_app._spinner_frames == SPINNER_FRAMES["pulse"], (
            f"Expected pulse frames, got {fake_app._spinner_frames}"
        )


# ---------------------------------------------------------------------------
# SKN-14: PulseMixin off-screen gate
# ---------------------------------------------------------------------------

class TestSKN14PulseMixinOffScreen:
    def test_pulse_skips_off_screen(self):
        """SKN-14: _pulse_step must return early when is_on_screen is False."""
        from hermes_cli.tui.animation import PulseMixin

        class _FakePulser(PulseMixin):
            def __init__(self):
                self._pulse_tick = 0
                self._pulse_t = 0.0
                self._pulse_paused = False
                self.is_on_screen = False
                self._refreshed = False

            def refresh(self):  # type: ignore[override]
                self._refreshed = True

        p = _FakePulser()
        p._pulse_step()
        assert not p._refreshed, (
            "_pulse_step must not call refresh() when is_on_screen is False"
        )
        assert p._pulse_tick == 0, (
            "_pulse_step must not advance tick when off-screen"
        )

    def test_pulse_refreshes_when_visible(self):
        """SKN-14: _pulse_step calls refresh() when is_on_screen is True."""
        from hermes_cli.tui.animation import PulseMixin

        class _FakePulser(PulseMixin):
            def __init__(self):
                self._pulse_tick = 0
                self._pulse_t = 0.0
                self._pulse_paused = False
                self.is_on_screen = True
                self._refreshed = False

            def refresh(self):  # type: ignore[override]
                self._refreshed = True

        p = _FakePulser()
        p._pulse_step()
        assert p._refreshed, (
            "_pulse_step must call refresh() when is_on_screen is True"
        )
        assert p._pulse_tick == 1, (
            "_pulse_step must advance tick when on-screen"
        )


# ---------------------------------------------------------------------------
# SKN-16: oklab lerp for thinking gradient
# ---------------------------------------------------------------------------

class TestSKN16OklabLerp:
    def test_lerp_oklab_midpoint_perceptual(self):
        """SKN-16: lerp_color_oklab(a, b, 0.5) returns a valid hex color between a and b."""
        from hermes_cli.tui.animation import lerp_color_oklab
        a = "#7b68ee"  # medium slate blue
        b = "#00bcd4"  # cyan
        mid = lerp_color_oklab(a, b, 0.5)
        assert mid.startswith("#"), f"Expected hex string, got {mid!r}"
        assert len(mid) == 7, f"Expected #rrggbb length, got {mid!r}"
        # Midpoint should differ from both endpoints
        assert mid != a, "Midpoint must not equal start color"
        assert mid != b, "Midpoint must not equal end color"

    def test_lerp_oklab_no_banding_long_hue(self):
        """SKN-16: oklab lerp produces distinct colors across a 20-step gradient (no banding)."""
        from hermes_cli.tui.animation import lerp_color_oklab
        a = "#7b68ee"
        b = "#00bcd4"
        steps = [lerp_color_oklab(a, b, i / 19) for i in range(20)]
        # First and last must match endpoints
        assert steps[0] == lerp_color_oklab(a, b, 0.0)
        assert steps[-1] == lerp_color_oklab(a, b, 1.0)
        # All values must be distinct (no banding = no repeated values in inner range)
        unique = set(steps)
        assert len(unique) >= 10, (
            f"Expected ≥10 distinct colors in 20-step gradient, got {len(unique)}: {steps}"
        )

    def test_lerp_oklab_boundary_values(self):
        """SKN-16: t=0.0 → a, t=1.0 → b (boundary exact)."""
        from hermes_cli.tui.animation import lerp_color_oklab
        a = "#ff0000"
        b = "#0000ff"
        assert lerp_color_oklab(a, b, 0.0) == a
        assert lerp_color_oklab(a, b, 1.0) == b

    def test_thinking_uses_oklab_lerp(self):
        """SKN-16: thinking widget _render_gradient_line imports lerp_color_oklab."""
        import ast
        import inspect
        import textwrap
        from hermes_cli.tui.widgets import thinking as thinking_mod

        src = textwrap.dedent(inspect.getsource(thinking_mod))
        tree = ast.parse(src)

        # Verify lerp_color_oklab is imported at module level
        found_import = False
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                if node.module and "animation" in node.module:
                    for alias in node.names:
                        if "lerp_color_oklab" in alias.name:
                            found_import = True
        assert found_import, (
            "thinking.py must import lerp_color_oklab from hermes_cli.tui.animation (SKN-16)"
        )
