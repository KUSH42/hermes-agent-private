"""Tests for BTH spec: browser tool header completeness (BTH-1/2/3)."""
from __future__ import annotations

import re
import types
from pathlib import Path

import pytest

from hermes_cli.tui.tool_category import ToolSpec, ToolCategory, TOOL_REGISTRY


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _payload(tool_name: str, output_raw: str = "") -> types.SimpleNamespace:
    return types.SimpleNamespace(tool_name=tool_name, output_raw=output_raw)


# ---------------------------------------------------------------------------
# TestBrowserHeaderRender — BTH-1
# Each renderer's spec must carry render_header=True so _header.py emits
# the KIND glyph + name + PHASE status line.
# ---------------------------------------------------------------------------

class TestBrowserHeaderRender:
    def test_br_navigate_renderer_emits_header(self):
        """BTH-1: browser_navigate spec has render_header=True."""
        from hermes_cli.tui.tool_category import spec_for
        spec = spec_for("browser_navigate")
        assert spec.render_header is True, (
            "browser_navigate ToolSpec must have render_header=True so _header.py "
            "emits the WEB-category glyph + tool name + PHASE status"
        )

    def test_br_console_renderer_emits_header(self):
        """BTH-1: browser_console spec has render_header=True."""
        from hermes_cli.tui.tool_category import spec_for
        spec = spec_for("browser_console")
        assert spec.render_header is True, (
            "browser_console ToolSpec must have render_header=True"
        )

    def test_br_snapshot_renderer_emits_header(self):
        """BTH-1: browser_snapshot spec has render_header=True."""
        from hermes_cli.tui.tool_category import spec_for
        spec = spec_for("browser_snapshot")
        assert spec.render_header is True, (
            "browser_snapshot ToolSpec must have render_header=True"
        )


# ---------------------------------------------------------------------------
# TestILBR1Gate — BTH-2
# Self-tests of the ILBR-1 gate predicate logic.
# ---------------------------------------------------------------------------

class TestILBR1Gate:
    def _browser_violations(self, registry: dict) -> list[str]:
        """Return names of browser_* tools in registry that have render_header=False."""
        browser_specs = {name: spec for name, spec in registry.items()
                         if name.startswith("browser_")}
        return [name for name, spec in browser_specs.items() if not spec.render_header]

    def test_ilbr_1_gate_catches_false_spec(self):
        """ILBR-1 gate flags a browser_* spec with render_header=False."""
        bad_spec = ToolSpec(
            name="browser_x",
            category=ToolCategory.WEB,
            primary_arg=None,
            primary_result="done",
            streaming=False,
            render_header=False,
        )
        fake_registry = {"browser_x": bad_spec}
        violations = self._browser_violations(fake_registry)
        assert violations == ["browser_x"], (
            "ILBR-1 gate must flag browser_x when render_header=False"
        )

    def test_ilbr_1_gate_passes_true_spec(self):
        """ILBR-1 gate does not flag a browser_* spec with render_header=True."""
        good_spec = ToolSpec(
            name="browser_y",
            category=ToolCategory.WEB,
            primary_arg=None,
            primary_result="done",
            streaming=False,
            render_header=True,
        )
        fake_registry = {"browser_y": good_spec}
        violations = self._browser_violations(fake_registry)
        assert violations == [], (
            "ILBR-1 gate must not flag browser_y when render_header=True"
        )

    def test_ilbr_1_covers_minimum_browser_tools(self):
        """ILBR-1: TOOL_REGISTRY must contain at least 9 browser_* tools (all seed specs)."""
        browser_specs = {name: spec for name, spec in TOOL_REGISTRY.items()
                         if name.startswith("browser_")}
        assert len(browser_specs) >= 9, (
            f"ILBR-1 expects ≥9 browser_* tools in TOOL_REGISTRY, found {len(browser_specs)}: "
            f"{sorted(browser_specs)}"
        )


# ---------------------------------------------------------------------------
# TestRenderHeaderDefault — BTH-3
# Validate the render_header field contract and silent-override convention.
# ---------------------------------------------------------------------------

class TestRenderHeaderDefault:
    def test_toolspec_render_header_default_true(self):
        """BTH-3: ToolSpec.render_header defaults to True when not specified."""
        spec = ToolSpec(
            name="x",
            category=ToolCategory.WEB,
            primary_arg=None,
            primary_result="none",
        )
        assert spec.render_header is True

    def test_no_silent_render_header_false_overrides(self):
        """BTH-3: any render_header=False in _SEED_SPECS must have an adjacent # header: comment."""
        src_path = Path(__file__).parent.parent.parent / "hermes_cli" / "tui" / "tool_category.py"
        lines = src_path.read_text(encoding="utf-8").splitlines()

        violations = []
        for i, line in enumerate(lines):
            if "render_header=False" not in line:
                continue
            # Check adjacent lines (prev or next) for a # header: comment
            prev_line = lines[i - 1] if i > 0 else ""
            next_line = lines[i + 1] if i < len(lines) - 1 else ""
            context = line + prev_line + next_line
            if "# header:" not in context:
                violations.append(f"line {i + 1}: {line.strip()}")

        assert violations == [], (
            "BTH-3: render_header=False without adjacent '# header:' comment — "
            "document why the standard header is suppressed:\n" + "\n".join(violations)
        )
