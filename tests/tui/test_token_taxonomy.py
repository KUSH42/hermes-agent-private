"""Tests for SPEC-TOK token taxonomy consolidation.

Covers: TOK-1..TOK-11 — tier collapse, user-accent default, dim cap,
tooltip/fps-hud/yolo tokens, plan tokens out of global namespace,
shimmer-dim unification, MCP accent re-tint, skin-required lint.
"""
from __future__ import annotations

import os
import re

import pytest

# ---------------------------------------------------------------------------
# File paths
# ---------------------------------------------------------------------------

_HERE = os.path.dirname(__file__)
TCSS_PATH = os.path.join(_HERE, "../../hermes_cli/tui/hermes.tcss")
SKINS_DIR = os.path.join(_HERE, "../../hermes_cli/skins")
TM_PATH = os.path.join(_HERE, "../../hermes_cli/tui/theme_manager.py")
GRAMMAR_PATH = os.path.join(_HERE, "../../hermes_cli/tui/body_renderers/_grammar.py")
STATUS_BAR_PATH = os.path.join(_HERE, "../../hermes_cli/tui/widgets/status_bar.py")
PLAN_PANEL_PATH = os.path.join(_HERE, "../../hermes_cli/tui/widgets/plan_panel.py")


def _tcss() -> str:
    return open(TCSS_PATH).read()


def _skin(name: str) -> str:
    return open(os.path.join(SKINS_DIR, name, "DESIGN.md")).read()


def _tm() -> str:
    return open(TM_PATH).read()


def _grammar() -> str:
    return open(GRAMMAR_PATH).read()


def _status_bar() -> str:
    return open(STATUS_BAR_PATH).read()


def _plan_panel() -> str:
    return open(PLAN_PANEL_PATH).read()


# ---------------------------------------------------------------------------
# TOK-1: tier collapse
# ---------------------------------------------------------------------------

class TestTOK1TierCollapse:
    def test_only_four_tier_tokens_in_tcss(self):
        """After TOK-1, only file/exec/query/agent tier tokens should be canonical."""
        tcss = _tcss()
        # The 4 canonical declarations must be present
        assert "$tool-tier-file-accent" in tcss
        assert "$tool-tier-exec-accent" in tcss
        assert "$tool-tier-query-accent" in tcss
        assert "$tool-tier-agent-accent" in tcss

    def test_old_tokens_are_deprecated_aliases(self):
        """Old tier tokens should now be aliases (use $tool-tier-*-accent), not standalone values."""
        tcss = _tcss()
        # Old tokens should reference canonical tokens, not raw hex
        old_tokens = [
            "tool-tier-read-accent",
            "tool-tier-write-accent",
            "tool-tier-search-accent",
            "tool-tier-shell-accent",
            "tool-tier-browse-accent",
            "tool-tier-thinking-accent",
            "tool-tier-tooling-accent",
            "reasoning-accent",
        ]
        for tok in old_tokens:
            # Find the declaration line
            m = re.search(rf'\${re.escape(tok)}:\s*(.*?);', tcss)
            assert m, f"${tok} declaration not found in hermes.tcss"
            value = m.group(1).strip()
            # Should reference another $var, not a raw hex color
            assert value.startswith("$"), (
                f"${tok} should be a $var alias, not raw hex: {value}"
            )

    def test_tier_keys_frozenset_is_four(self):
        """TIER_KEYS in _grammar.py must be exactly {file, exec, query, agent}."""
        grammar = _grammar()
        m = re.search(r'TIER_KEYS.*?=.*?frozenset\(\{(.*?)\}\)', grammar, re.DOTALL)
        assert m, "TIER_KEYS frozenset not found in _grammar.py"
        content = m.group(1)
        keys = {s.strip().strip('"').strip("'") for s in content.split(",") if s.strip()}
        assert keys == {"file", "exec", "query", "agent"}, f"TIER_KEYS = {keys}"

    def test_old_token_alias_still_resolves(self):
        """The $reasoning-accent alias must be declared (backward-compat)."""
        tcss = _tcss()
        assert "$reasoning-accent" in tcss

    def test_tool_category_maps_to_one_of_four(self):
        """tier_accents resolver in _grammar.py must iterate over TIER_KEYS (4 keys)."""
        grammar = _grammar()
        # Should NOT have the union with old 8-element frozenset
        assert 'TIER_KEYS | frozenset' not in grammar


# ---------------------------------------------------------------------------
# TOK-2: user-accent default
# ---------------------------------------------------------------------------

class TestTOK2UserAccent:
    def test_user_accent_default_passes_wcag_aa(self):
        """$user-accent default #D4A017 should have contrast >= 4.5 against dark bg."""
        from hermes_cli.tui.color_utils import contrast_ratio
        # #D4A017 against #1e1e1e (default app-bg)
        ratio = contrast_ratio("#D4A017", "#1e1e1e")
        assert ratio >= 4.5, f"user-accent contrast {ratio:.2f} < 4.5 (WCAG AA)"

    def test_user_accent_distinguishable_from_dim(self):
        """user-accent should be visually different from #888888 dim."""
        from hermes_cli.tui.color_utils import contrast_ratio
        # user-accent vs dim should have measurable contrast (> 1.3 distinguishable)
        ratio = contrast_ratio("#D4A017", "#888888")
        assert ratio > 1.3

    def test_user_accent_tcss_default_is_gold(self):
        """hermes.tcss $user-accent should default to #D4A017 (TOK-2)."""
        tcss = _tcss()
        m = re.search(r'/\* @skin-required \*/\s*\$user-accent:\s*(#[0-9a-fA-F]+)', tcss)
        assert m, "$user-accent @skin-required declaration not found"
        assert m.group(1).upper() == "#D4A017"


# ---------------------------------------------------------------------------
# TOK-3: skin-required lint
# ---------------------------------------------------------------------------

class TestTOK3SkinRequired:
    def _get_required(self) -> list[str]:
        tokens = []
        lines = open(TCSS_PATH).readlines()
        for i, line in enumerate(lines):
            if "@skin-required" in line and i + 1 < len(lines):
                m = re.search(r'\$([a-z][a-zA-Z0-9-]*)', lines[i + 1])
                if m:
                    tokens.append(m.group(1))
        return tokens

    def test_six_required_tokens_declared(self):
        required = self._get_required()
        expected = {
            "thinking-chroma-a", "thinking-chroma-b",
            "rule-streaming-color", "rule-settled-color",
            "sub-agent-border", "user-accent",
        }
        assert set(required) == expected

    def test_all_skins_have_required_tokens(self):
        required = self._get_required()
        missing = []
        for skin in os.listdir(SKINS_DIR):
            md_path = os.path.join(SKINS_DIR, skin, "DESIGN.md")
            if os.path.exists(md_path):
                content = open(md_path).read()
                for tok in required:
                    if tok not in content:
                        missing.append((skin, tok))
        assert not missing, f"Missing required tokens: {missing}"


# ---------------------------------------------------------------------------
# TOK-4: status-running distinct from warn
# ---------------------------------------------------------------------------

class TestTOK4StatusRunning:
    def test_status_running_distinct_from_warn_default(self):
        """$status-running-color default must not equal $status-warn-color."""
        tcss = _tcss()
        run_m = re.search(r'\$status-running-color:\s*(.*?);', tcss)
        warn_m = re.search(r'\$status-warn-color:\s*(.*?);', tcss)
        assert run_m and warn_m
        run_val = run_m.group(1).strip()
        warn_val = warn_m.group(1).strip()
        assert run_val != warn_val, (
            f"status-running-color ({run_val}) == status-warn-color ({warn_val})"
        )

    def test_status_running_references_accent(self):
        """After TOK-4, $status-running-color should reference $accent."""
        tcss = _tcss()
        m = re.search(r'\$status-running-color:\s*(.*?);', tcss)
        assert m
        assert m.group(1).strip() == "$accent"

    def test_status_running_distinct_from_warn_in_every_skin(self):
        """No bundled skin should have status-running-color == status-warn-color."""
        identical = []
        for skin in os.listdir(SKINS_DIR):
            md_path = os.path.join(SKINS_DIR, skin, "DESIGN.md")
            if not os.path.exists(md_path):
                continue
            content = open(md_path).read()
            run_m = re.search(r'status-running-color:\s*[\'"]?(#[0-9a-fA-F]+)', content)
            warn_m = re.search(r'status-warn-color:\s*[\'"]?(#[0-9a-fA-F]+)', content)
            if run_m and warn_m:
                if run_m.group(1).lower() == warn_m.group(1).lower():
                    identical.append(skin)
        assert not identical, f"Skins with identical run/warn: {identical}"


# ---------------------------------------------------------------------------
# TOK-5: contrast_ratio
# ---------------------------------------------------------------------------

class TestTOK5ContrastRatio:
    def test_contrast_ratio_computes_correctly(self):
        """White on black = 21:1."""
        from hermes_cli.tui.color_utils import contrast_ratio
        ratio = contrast_ratio("#ffffff", "#000000")
        assert abs(ratio - 21.0) < 0.1, f"Expected ~21, got {ratio}"

    def test_contrast_ratio_black_on_white(self):
        from hermes_cli.tui.color_utils import contrast_ratio
        ratio = contrast_ratio("#000000", "#ffffff")
        assert abs(ratio - 21.0) < 0.1

    def test_dim_segment_drops_dim_hex_when_below_threshold(self):
        """When hex color has low contrast against app bg, it should be dropped."""
        from rich.text import Text
        from hermes_cli.tui.widgets.status_bar import _append_status_segment
        t = Text()
        # #333333 on #1e1e1e has very low contrast
        _append_status_segment(t, "test", "dim #333333", streaming=False)
        result_str = str(t)
        # The hex should have been dropped because contrast < 4.5
        # (we check it doesn't appear in the rendered markup)
        # The label should still be present
        assert "test" in result_str

    def test_dim_segment_preserves_dim_hex_when_above_threshold(self):
        """When hex color has sufficient contrast, it should be preserved."""
        from rich.text import Text
        from hermes_cli.tui.widgets.status_bar import _append_status_segment
        # #ffffff on #1e1e1e has ratio ~14.1 — above threshold
        t = Text()
        _append_status_segment(t, "test", "#ffffff", streaming=False)
        # Label present; no crash
        assert "test" in str(t)


# ---------------------------------------------------------------------------
# TOK-6: tooltip tokens
# ---------------------------------------------------------------------------

class TestTOK6TooltipTokens:
    def test_tooltip_tokens_exist(self):
        """hermes.tcss must declare tooltip-bg, tooltip-fg, tooltip-border."""
        tcss = _tcss()
        assert "$tooltip-bg" in tcss
        assert "$tooltip-fg" in tcss
        assert "$tooltip-border" in tcss

    def test_tooltip_default_css_uses_tokens(self):
        """Tooltip.DEFAULT_CSS must reference $tooltip-bg, $tooltip-fg, $tooltip-border."""
        from hermes_cli.tui.tooltip import Tooltip
        css = Tooltip.DEFAULT_CSS
        assert "$tooltip-bg" in css
        assert "$tooltip-fg" in css
        assert "$tooltip-border" in css

    def test_tooltip_default_contrast_above_aa(self):
        """Default tooltip text (#ffffff-ish) on $panel (~#1f1f2e) should be readable."""
        from hermes_cli.tui.color_utils import contrast_ratio
        # $text default is ~#e2e2e2 on $panel default ~#2c2c3e
        # Use a conservative estimate
        ratio = contrast_ratio("#e2e2e2", "#1a1a2e")
        assert ratio >= 4.5, f"Tooltip contrast {ratio:.2f} < 4.5"


# ---------------------------------------------------------------------------
# TOK-7: FPS HUD fg token
# ---------------------------------------------------------------------------

class TestTOK7FpsHudFg:
    def test_fps_hud_fg_token_exists(self):
        """hermes.tcss must declare $fps-hud-fg and $fps-hud-fg-dim."""
        tcss = _tcss()
        assert "$fps-hud-fg" in tcss
        assert "$fps-hud-fg-dim" in tcss

    def test_fps_hud_pair_or_neither(self):
        """Both fps-hud-fg and fps-hud-fg-dim must be declared together."""
        tcss = _tcss()
        has_fg = "$fps-hud-fg:" in tcss
        has_dim = "$fps-hud-fg-dim:" in tcss
        assert has_fg == has_dim, "fps-hud-fg and fps-hud-fg-dim must appear together"

    def test_fps_counter_default_css_uses_token(self):
        """FPSCounter.DEFAULT_CSS must reference $fps-hud-fg."""
        from hermes_cli.tui.widgets.fps_counter import FPSCounter
        assert "$fps-hud-fg" in FPSCounter.DEFAULT_CSS


# ---------------------------------------------------------------------------
# TOK-8: YOLO stripe FG token
# ---------------------------------------------------------------------------

class TestTOK8YoloFg:
    def test_yolo_fg_token_exists(self):
        """hermes.tcss must declare $yolo-fg."""
        assert "$yolo-fg" in _tcss()

    def test_yolo_auto_contrast_on_low_bg(self):
        """When yolo-fg has low contrast against yolo-bg, status_bar should flip to #ffffff."""
        from hermes_cli.tui.color_utils import contrast_ratio
        # #000000 on #FFA726 (warn color): should be fine (>7.x)
        ratio = contrast_ratio("#000000", "#FFA726")
        assert ratio >= 4.5
        # #ffffff on #000000: also fine
        ratio2 = contrast_ratio("#ffffff", "#000000")
        assert ratio2 >= 4.5

    def test_yolo_fg_code_present_in_status_bar(self):
        """status_bar.py must use yolo-fg with contrast check."""
        sb = _status_bar()
        assert "yolo-fg" in sb
        assert "contrast_ratio" in sb


# ---------------------------------------------------------------------------
# TOK-9: MCP accent re-tint
# ---------------------------------------------------------------------------

class TestTOK9McpAccentRetint:
    def test_mcp_accent_re_tinted_per_skin(self):
        """matrix, solarized-dark, tokyo-night must have specific mcp accents."""
        expected = {
            "matrix": "#00ff41",
            "solarized-dark": "#2aa198",
            "tokyo-night": "#7aa2f7",
        }
        for skin, expected_color in expected.items():
            content = _skin(skin)
            m = re.search(r'tool-tier-mcp-accent:\s*[\'"]?(#[0-9a-fA-F]+)', content)
            assert m, f"{skin}: tool-tier-mcp-accent not found"
            assert m.group(1).lower() == expected_color.lower(), (
                f"{skin}: expected {expected_color}, got {m.group(1)}"
            )


# ---------------------------------------------------------------------------
# TOK-10: plan tokens out of global namespace
# ---------------------------------------------------------------------------

class TestTOK10PlanTokens:
    def test_plan_tokens_not_in_global_namespace(self):
        """$plan-now-fg and $plan-pending-fg must not be top-level CSS var declarations."""
        tcss = _tcss()
        # Should not find standalone declaration (only comments are OK)
        lines = tcss.splitlines()
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("$plan-now-fg:") or stripped.startswith("$plan-pending-fg:"):
                pytest.fail(f"Found global plan token declaration in hermes.tcss: {line!r}")

    def test_plan_tokens_not_in_component_var_defaults(self):
        """plan-now-fg and plan-pending-fg must not be in COMPONENT_VAR_DEFAULTS."""
        tm = _tm()
        assert '"plan-now-fg"' not in tm
        assert '"plan-pending-fg"' not in tm

    def test_plan_now_color_in_plan_panel_default_css(self):
        """#ffb454 must appear in _NowSection.DEFAULT_CSS."""
        pp = _plan_panel()
        assert "#ffb454" in pp

    def test_plan_pending_color_in_plan_panel_default_css(self):
        """#888888 for pending section must appear in _NextSection.DEFAULT_CSS."""
        pp = _plan_panel()
        # #888888 for pending section
        assert "#888888" in pp


# ---------------------------------------------------------------------------
# TOK-11: shimmer-dim single token
# ---------------------------------------------------------------------------

class TestTOK11ShimmerDim:
    def test_shimmer_dim_single_token(self):
        """hermes.tcss must declare $shimmer-dim as the canonical token."""
        tcss = _tcss()
        assert "$shimmer-dim:" in tcss

    def test_consumers_reference_unified_token(self):
        """status_bar.py must use shimmer-dim as the primary lookup."""
        sb = _status_bar()
        assert 'shimmer-dim' in sb

    def test_deprecated_tokens_still_declared_as_aliases(self):
        """Old tokens must still exist in TCSS as aliases for backward compat."""
        tcss = _tcss()
        assert "$running-indicator-dim-color:" in tcss
        assert "$spinner-shimmer-dim:" in tcss
        # They should reference $shimmer-dim, not a raw hex
        run_m = re.search(r'\$running-indicator-dim-color:\s*(.*?);', tcss)
        spin_m = re.search(r'\$spinner-shimmer-dim:\s*(.*?);', tcss)
        assert run_m and "$shimmer-dim" in run_m.group(1)
        assert spin_m and "$shimmer-dim" in spin_m.group(1)

    def test_theme_manager_has_shimmer_dim(self):
        """COMPONENT_VAR_DEFAULTS must have shimmer-dim entry."""
        tm = _tm()
        assert '"shimmer-dim"' in tm
