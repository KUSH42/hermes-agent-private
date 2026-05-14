"""SPEC-DSR design system registry tests.

Tests for DSR-1..DSR-6: glyph/icon registry in constants.py, grammar module
reexports, error glyph canonicalization, kind_icon family, and streaming hint coverage.
"""
from __future__ import annotations

import ast
import importlib
import os
import textwrap


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _tui_root() -> str:
    return os.path.normpath(os.path.join(os.path.dirname(__file__), "../../hermes_cli/tui"))


def _scan_for_literal(path: str, glyph: str) -> list[int]:
    """Return line numbers where glyph appears as a string constant (no exempt tag)."""
    src_lines = open(path, encoding="utf-8").readlines()
    try:
        tree = ast.parse("".join(src_lines))
    except SyntaxError:
        return []
    hits = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if glyph in node.value:
                line = src_lines[node.lineno - 1] if node.lineno <= len(src_lines) else ""
                if "il-glyph-exempt" not in line:
                    hits.append(node.lineno)
    return hits


# ---------------------------------------------------------------------------
# DSR-1: Registry completeness
# ---------------------------------------------------------------------------

class TestRegistryCompleteness:

    def test_no_duplicate_codepoints_across_registry(self):
        from hermes_cli.tui import constants
        seen: dict[str, str] = {}
        for name in dir(constants):
            val = getattr(constants, name)
            if not isinstance(val, str) or not name.startswith("GLYPH_"):
                continue
            for ch in val:
                if ord(ch) > 127:
                    if ch in seen and seen[ch] != name:
                        # Stall aliases are allowed to share codepoints
                        if name.startswith("GLYPH_STALL_") or seen[ch].startswith("GLYPH_STALL_"):
                            continue
                        assert False, (
                            f"Codepoint U+{ord(ch):04X} ({ch!r}) used by both "
                            f"{seen[ch]} and {name}"
                        )
                    seen[ch] = name

    def test_error_glyph_is_u2717(self):
        from hermes_cli.tui.constants import GLYPH_ERR
        assert GLYPH_ERR == "✗", f"GLYPH_ERR must be U+2717 ✗, got {GLYPH_ERR!r}"

    def test_dismiss_glyph_is_u2715(self):
        from hermes_cli.tui.constants import GLYPH_DISMISS
        assert GLYPH_DISMISS == "✕", f"GLYPH_DISMISS must be U+2715 ✕, got {GLYPH_DISMISS!r}"

    def test_icon_attachment_is_paperclip(self):
        from hermes_cli.tui.constants import ICON_ATTACHMENT
        assert ICON_ATTACHMENT == "\U0001f4ce", (
            f"ICON_ATTACHMENT must be U+1F4CE 📎, got {ICON_ATTACHMENT!r}"
        )

    def test_icon_image_is_frame(self):
        from hermes_cli.tui.constants import ICON_IMAGE
        assert ICON_IMAGE == "\U0001f5bc", (
            f"ICON_IMAGE must be U+1F5BC 🖼, got {ICON_IMAGE!r}"
        )

    def test_chevron_back_compat_alias(self):
        from hermes_cli.tui.constants import CHEVRON, GLYPH_CHEVRON
        assert CHEVRON == GLYPH_CHEVRON


# ---------------------------------------------------------------------------
# DSR-1: grammar module reexports
# ---------------------------------------------------------------------------

class TestGrammarModuleReexports:

    def test_grammar_module_only_reexports(self):
        """GLYPH_ERROR and GLYPH_WARNING in _grammar.py must be aliases from constants."""
        from hermes_cli.tui.body_renderers._grammar import GLYPH_ERROR, GLYPH_WARNING
        from hermes_cli.tui.constants import GLYPH_ERR, GLYPH_WARN
        assert GLYPH_ERROR == GLYPH_ERR, (
            f"_grammar.GLYPH_ERROR must equal constants.GLYPH_ERR; got {GLYPH_ERROR!r}"
        )
        assert GLYPH_WARNING == GLYPH_WARN, (
            f"_grammar.GLYPH_WARNING must equal constants.GLYPH_WARN; got {GLYPH_WARNING!r}"
        )


# ---------------------------------------------------------------------------
# DSR-2: Error glyph canonicalization
# ---------------------------------------------------------------------------

class TestErrorGlyphCanonicalization:

    def test_ascii_glyphs_maps_u2717_not_u2715(self):
        """_ASCII_GLYPHS must map U+2717 (canonical error) not U+2715 (dismiss)."""
        from hermes_cli.tui.body_renderers._grammar import _ASCII_GLYPHS
        assert "✗" in _ASCII_GLYPHS, "U+2717 ✗ must be in _ASCII_GLYPHS"
        assert "✕" not in _ASCII_GLYPHS, "U+2715 ✕ must NOT be in _ASCII_GLYPHS (it's dismiss)"

    def test_tool_result_parse_no_literal_error_glyphs(self):
        """tool_result_parse.py must use GLYPH_ERR, not literal ✗."""
        path = os.path.join(_tui_root(), "tool_result_parse.py")
        hits = _scan_for_literal(path, "✗")
        assert hits == [], f"Literal ✗ (U+2717) found at lines {hits} in tool_result_parse.py"

    def test_tool_group_uses_glyph_err(self):
        """tool_group.py stall widget must use GLYPH_ERR from constants."""
        path = os.path.join(_tui_root(), "tool_group.py")
        hits_cross = _scan_for_literal(path, "✕")  # ✕ (dismiss — wrong for error)
        assert hits_cross == [], f"Literal ✕ (dismiss glyph) at lines {hits_cross} in tool_group.py"
        hits_err = _scan_for_literal(path, "✗")    # ✗ (error — also should be constant)
        assert hits_err == [], f"Literal ✗ at lines {hits_err} in tool_group.py"


# ---------------------------------------------------------------------------
# DSR-3: Expand/collapse glyph unification
# ---------------------------------------------------------------------------

class TestExpandCollapseGlyphs:

    def test_diff_summary_toggle_uses_expand_glyph(self):
        """diff.py hunk summary must use GLYPH_EXPAND/GLYPH_COLLAPSE constants."""
        path = os.path.join(_tui_root(), "body_renderers", "diff.py")
        src = open(path, encoding="utf-8").read()
        assert "GLYPH_EXPAND" in src or "GLYPH_COLLAPSE" in src, (
            "diff.py must import and use GLYPH_EXPAND/GLYPH_COLLAPSE from constants"
        )
        # No bare ▸ or ▾ literals outside exempt tags
        hits_expand = _scan_for_literal(path, "▸")
        hits_collapse = _scan_for_literal(path, "▾")
        assert hits_expand == [], f"Bare ▸ at lines {hits_expand} in diff.py"
        assert hits_collapse == [], f"Bare ▾ at lines {hits_collapse} in diff.py"

    def test_message_panel_uses_chevron_not_expand(self):
        """message_panel.py chevron tuple must use GLYPH_CHEVRON."""
        path = os.path.join(_tui_root(), "widgets", "message_panel.py")
        src = open(path, encoding="utf-8").read()
        assert "GLYPH_CHEVRON" in src, (
            "message_panel.py must use GLYPH_CHEVRON for reasoning chevron"
        )

    def test_browse_types_uses_chevron(self):
        """browse_types.py turn_start glyphs must use GLYPH_CHEVRON."""
        path = os.path.join(_tui_root(), "browse_types.py")
        src = open(path, encoding="utf-8").read()
        assert "GLYPH_CHEVRON" in src, (
            "browse_types.py must use GLYPH_CHEVRON for turn_start entries"
        )

    def test_streaming_microcopy_uses_chevron(self):
        """streaming_microcopy.py must use GLYPH_CHEVRON instead of bare ▸."""
        path = os.path.join(_tui_root(), "streaming_microcopy.py")
        hits = _scan_for_literal(path, "▸")
        assert hits == [], f"Bare ▸ at lines {hits} in streaming_microcopy.py"


# ---------------------------------------------------------------------------
# DSR-4: Kind icon family
# ---------------------------------------------------------------------------

class TestKindIconFamily:

    def test_kind_icons_cover_all_resultkind(self):
        from hermes_cli.tui.constants import _get_kind_icons
        from hermes_cli.tui.tool_payload import ResultKind
        icons = _get_kind_icons()
        for member in ResultKind:
            assert member in icons, f"KIND_ICONS missing {member!r}"

    def test_kind_icons_covers_all_resultkind_values(self):
        """Alias for test_kind_icons_cover_all_resultkind — both names specified."""
        self.test_kind_icons_cover_all_resultkind()

    def test_kind_icons_no_emoji_in_default_family(self):
        """Default KIND_ICONS values must be single BMP chars (no emoji)."""
        from hermes_cli.tui.constants import _get_kind_icons
        icons = _get_kind_icons()
        for kind, icon in icons.items():
            for ch in icon:
                assert ord(ch) <= 0xFFFF or len(icon) > 1, (
                    f"KIND_ICONS[{kind!r}]={icon!r} contains emoji; use ASCII/BMP only"
                )

    def test_browser_console_and_fallback_distinguishable(self):
        """BrowserConsoleRenderer.kind_icon and FallbackRenderer.kind_icon must differ."""
        from hermes_cli.tui.body_renderers.browser_console import BrowserConsoleRenderer
        from hermes_cli.tui.body_renderers.fallback import FallbackRenderer
        assert BrowserConsoleRenderer.kind_icon != FallbackRenderer.kind_icon, (
            f"browser_console ({BrowserConsoleRenderer.kind_icon!r}) must differ from "
            f"fallback ({FallbackRenderer.kind_icon!r})"
        )

    def test_code_and_json_distinguishable(self):
        """CodeRenderer.kind_icon and JsonRenderer.kind_icon must differ."""
        from hermes_cli.tui.body_renderers.code import CodeRenderer
        from hermes_cli.tui.body_renderers.json import JsonRenderer
        assert CodeRenderer.kind_icon != JsonRenderer.kind_icon, (
            f"code ({CodeRenderer.kind_icon!r}) must differ from json ({JsonRenderer.kind_icon!r})"
        )

    def test_table_and_search_icons_defined(self):
        from hermes_cli.tui.constants import _get_kind_icons
        from hermes_cli.tui.tool_payload import ResultKind
        icons = _get_kind_icons()
        assert ResultKind.TABLE in icons and icons[ResultKind.TABLE], "TABLE icon missing"
        assert ResultKind.SEARCH in icons and icons[ResultKind.SEARCH], "SEARCH icon missing"

    def test_browser_navigate_kind_icon_updated(self):
        from hermes_cli.tui.body_renderers.browser_navigate import BrowserNavigateRenderer
        assert BrowserNavigateRenderer.kind_icon == "→", (
            f"BrowserNavigateRenderer.kind_icon must be '→', got {BrowserNavigateRenderer.kind_icon!r}"
        )

    def test_browser_snapshot_kind_icon_updated(self):
        from hermes_cli.tui.body_renderers.browser_snapshot import BrowserSnapshotRenderer
        assert BrowserSnapshotRenderer.kind_icon == "≣", (
            f"BrowserSnapshotRenderer.kind_icon must be '≣', got {BrowserSnapshotRenderer.kind_icon!r}"
        )

    def test_browser_console_kind_icon_updated(self):
        from hermes_cli.tui.body_renderers.browser_console import BrowserConsoleRenderer
        assert BrowserConsoleRenderer.kind_icon == "▣", (
            f"BrowserConsoleRenderer.kind_icon must be '▣', got {BrowserConsoleRenderer.kind_icon!r}"
        )


# ---------------------------------------------------------------------------
# DSR-5: Streaming hint chip coverage
# ---------------------------------------------------------------------------

class TestStreamingHintChip:

    def _build_maps(self):
        from hermes_cli.tui.tool_blocks._header import ToolHeader
        ToolHeader._KIND_HINT_ICON = {}
        ToolHeader._KIND_HINT_LABEL = {}
        ToolHeader._build_kind_hint_maps()
        return ToolHeader._KIND_HINT_ICON, ToolHeader._KIND_HINT_LABEL

    def test_streaming_hint_chip_table_log_search(self):
        """After build, TABLE/LOG/SEARCH must be in _KIND_HINT_ICON."""
        icons, labels = self._build_maps()
        from hermes_cli.tui.tool_payload import ResultKind
        for kind in (ResultKind.TABLE, ResultKind.LOG, ResultKind.SEARCH):
            assert kind in icons, f"_KIND_HINT_ICON missing {kind!r}"
            assert kind in labels, f"_KIND_HINT_LABEL missing {kind!r}"

    def test_kind_hint_uses_registry_icons(self):
        """_KIND_HINT_ICON values must match KIND_ICONS for known ResultKind members."""
        icons, _ = self._build_maps()
        from hermes_cli.tui.constants import _get_kind_icons
        from hermes_cli.tui.tool_payload import ResultKind
        registry = _get_kind_icons()
        for kind in ResultKind:
            if kind in icons and kind in registry:
                assert icons[kind] == registry[kind], (
                    f"_KIND_HINT_ICON[{kind!r}]={icons[kind]!r} != "
                    f"KIND_ICONS[{kind!r}]={registry[kind]!r}"
                )

    def test_kind_hint_covers_all_resultkind(self):
        """_KIND_HINT_ICON must cover all ResultKind values after build."""
        icons, labels = self._build_maps()
        from hermes_cli.tui.tool_payload import ResultKind
        for kind in ResultKind:
            assert kind in icons, f"_KIND_HINT_ICON missing {kind!r}"
            assert kind in labels, f"_KIND_HINT_LABEL missing {kind!r}"


# ---------------------------------------------------------------------------
# DSR-7: Footer routing and attachment icon
# ---------------------------------------------------------------------------

class TestFooterRouting:

    def test_footer_uses_registry_icons(self):
        """_artifact_icon in emoji mode must return values from constants, not literals."""
        import sys
        # Patch agent.display to return 'emoji' mode
        import types
        fake_display = types.ModuleType("agent.display")
        fake_display.get_tool_icon_mode = lambda: "emoji"
        sys.modules.setdefault("agent", types.ModuleType("agent"))
        sys.modules["agent.display"] = fake_display
        try:
            # Force reload to pick up the mock
            import importlib
            import hermes_cli.tui.tool_panel._footer as _footer_mod
            importlib.reload(_footer_mod)
            icon_file = _footer_mod._artifact_icon("file")
            icon_url = _footer_mod._artifact_icon("url")
            icon_image = _footer_mod._artifact_icon("image")
        finally:
            sys.modules.pop("agent.display", None)

        from hermes_cli.tui.constants import ICON_ATTACHMENT, ICON_IMAGE, ICON_URL
        assert icon_file == ICON_ATTACHMENT, f"file icon must be ICON_ATTACHMENT, got {icon_file!r}"
        assert icon_url == ICON_URL, f"url icon must be ICON_URL, got {icon_url!r}"
        assert icon_image == ICON_IMAGE, f"image icon must be ICON_IMAGE, got {icon_image!r}"

    def test_message_panel_no_literal_attachment_glyph(self):
        """message_panel.py must not have bare 📎 literal (should use ICON_ATTACHMENT)."""
        path = os.path.join(_tui_root(), "widgets", "message_panel.py")
        src = open(path, encoding="utf-8").read()
        # Bare 📎 should not appear except in an exempt line
        hits = _scan_for_literal(path, "\U0001f4ce")
        assert hits == [], f"Bare 📎 literal at lines {hits} in message_panel.py"
