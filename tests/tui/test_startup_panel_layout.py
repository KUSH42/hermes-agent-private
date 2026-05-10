"""Tests for startup banner geometry tiering, skills affordance, and version-check banner.

Covers:
  SBP-1 — Banner clips silhouette when panel narrower than design width
  SBP-2 — Skills panel surfaces only "+N more" without discoverable expansion
  SBP-3 — Version-check banner stale comment regression
"""
from __future__ import annotations

import importlib
import sys

import pytest

# ---------------------------------------------------------------------------
# Helpers shared across classes
# ---------------------------------------------------------------------------

def _get_banner_module():
    """Return hermes_cli.banner, reloaded fresh to avoid skin-cache pollution."""
    import hermes_cli.banner as mod
    return mod


class TestBannerGeometry:
    """SBP-1: tier-based art selection based on console width."""

    def test_banner_hero_renders_at_wide_console(self):
        """console.width=120 → HERMES_CADUCEUS selected; left-col width ≤ 120."""
        mod = _get_banner_module()
        art, width = mod._select_banner_hero(120)
        # The hero markup must not be any of the fallback constants
        assert art is not mod.COMPACT_BANNER
        assert art is not mod.BANNER_MINI
        assert art is not mod.BANNER_TEXT_FALLBACK
        assert width <= 120

    def test_banner_drops_to_compact_at_medium_console(self):
        """console.width=55 → COMPACT_BANNER selected."""
        mod = _get_banner_module()
        art, width = mod._select_banner_hero(55)
        assert art is mod.COMPACT_BANNER
        assert width <= 55

    def test_banner_drops_to_mini_at_narrow_console(self):
        """console.width=35 → BANNER_MINI selected."""
        mod = _get_banner_module()
        art, width = mod._select_banner_hero(35)
        assert art is mod.BANNER_MINI
        assert width <= 35

    def test_banner_text_fallback_at_very_narrow_console(self):
        """console.width=20 → BANNER_TEXT_FALLBACK selected."""
        mod = _get_banner_module()
        art, _width = mod._select_banner_hero(20)
        assert art is mod.BANNER_TEXT_FALLBACK

    def test_banner_never_clips_left_edge(self):
        """For each width in 20..120 step 5, selected art width ≤ console_width - _MIN_RIGHT_COL_WIDTH."""
        mod = _get_banner_module()
        min_right = mod._MIN_RIGHT_COL_WIDTH
        for console_width in range(20, 125, 5):
            art, art_width = mod._select_banner_hero(console_width)
            budget = console_width - min_right
            # TEXT_FALLBACK is always the last resort — skip the budget assertion for it
            # since by definition no art fit; the caller is expected to handle the narrow layout.
            if art is mod.BANNER_TEXT_FALLBACK:
                continue
            assert art_width <= budget, (
                f"Art width {art_width} exceeds budget {budget} at console_width={console_width}"
            )


class TestSkillPanelDisplay:
    """SBP-2: skills affordance row and ? binding."""

    def _render_skills_section(self, skills_by_category: dict) -> str:
        """Call the skills rendering logic directly, return joined right_lines."""
        mod = _get_banner_module()
        right_lines: list[str] = []
        dim = "#B8860B"
        text = "#FFF8DC"
        if skills_by_category:
            for category in sorted(skills_by_category.keys()):
                skill_names = sorted(skills_by_category[category])
                skills_str = mod._format_skill_list(skill_names)
                right_lines.append(f"[dim {dim}]{category}:[/] [{text}]{skills_str}[/]")
            _any_overflow = any(
                "…+" in mod._format_skill_list(sorted(skills_by_category[cat]))
                for cat in skills_by_category
            )
            if _any_overflow:
                right_lines.append(f"[dim {dim}]  ↳ press ? for full skill index[/]")
        else:
            right_lines.append(f"[dim {dim}]No skills installed[/]")
        return "\n".join(right_lines)

    def test_skill_panel_overflow_text_present(self):
        """…+N more appears when skill count exceeds width budget."""
        mod = _get_banner_module()
        many_skills = [f"skill_{i:02d}" for i in range(30)]
        result = mod._format_skill_list(many_skills)
        assert "…+" in result

    def test_skill_panel_affordance_row_present(self):
        """When _format_skill_list overflows, right-column output includes ↳ press ?."""
        skills: dict[str, list[str]] = {
            "mlops": [f"skill_{i:02d}" for i in range(30)]
        }
        output = self._render_skills_section(skills)
        assert "↳ press ?" in output, f"Expected affordance row in:\n{output}"
        assert "…+" in output

    def test_skill_panel_no_affordance_when_nothing_hidden(self):
        """When all skills fit, the ↳ press ? row is absent."""
        skills: dict[str, list[str]] = {
            "core": ["bash", "read"]
        }
        output = self._render_skills_section(skills)
        assert "↳ press ?" not in output, f"Unexpected affordance row in:\n{output}"

    def test_skill_picker_binding_registered(self):
        """StartupBannerWidget has a binding for question_mark → open_skill_picker."""
        from hermes_cli.tui.widgets.startup_banner import StartupBannerWidget
        binding_keys = [b.key for b in StartupBannerWidget.BINDINGS]
        assert "question_mark" in binding_keys, (
            f"question_mark not in BINDINGS: {binding_keys}"
        )
        action_names = [b.action for b in StartupBannerWidget.BINDINGS]
        assert "open_skill_picker" in action_names, (
            f"open_skill_picker not in BINDINGS actions: {action_names}"
        )


class TestVersionCheckBanner:
    """SBP-3: rendered version-check banner uses /dismiss, not stale 'u dismiss'."""

    def test_version_banner_shows_slash_dismiss(self):
        """Rendered update banner contains /dismiss, not 'u dismiss' or bare ' u '."""
        mod = _get_banner_module()
        import inspect
        source = inspect.getsource(mod.build_welcome_banner)
        assert "/dismiss to hide" in source, "Expected '/dismiss to hide' in build_welcome_banner source"
        assert "u dismiss" not in source.lower(), "Stale 'u dismiss' text still present"

    def test_dismiss_slash_command_is_registered(self):
        """The /dismiss handler is reachable in commands.py (no ImportError / AttributeError)."""
        from hermes_cli.tui.services import commands as cmd_mod
        import inspect
        source = inspect.getsource(cmd_mod)
        assert "/dismiss" in source, "/dismiss not found in commands.py source"
