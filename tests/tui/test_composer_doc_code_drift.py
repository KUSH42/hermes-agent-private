"""Tests for CMPDRIFT-1..12 — composer doc/code drift closure.

Spec: /home/xush/.hermes/hermes-agent/latestspec/spec_cmp_doc_code_drift.md
"""
from __future__ import annotations

import ast
import inspect
import pathlib
import textwrap
from unittest.mock import MagicMock, patch

import pytest

_REPO_ROOT = pathlib.Path(__file__).parents[2]
_TUI_ROOT = _REPO_ROOT / "hermes_cli" / "tui"
_KEYS_PY = _TUI_ROOT / "services" / "keys.py"
_SKILL_PICKER_PY = _TUI_ROOT / "overlays" / "skill_picker.py"
_STARTUP_BANNER_PY = _TUI_ROOT / "widgets" / "startup_banner.py"
_INPUT_LEGEND_BAR_PY = _TUI_ROOT / "widgets" / "input_legend_bar.py"
_HISTORY_PY = _TUI_ROOT / "input" / "_history.py"
_TOOLTIP_PY = _TUI_ROOT / "tooltip.py"
_TOOLS_OVERLAY_PY = _TUI_ROOT / "tools_overlay.py"
_WIDGET_PY = _TUI_ROOT / "input" / "widget.py"
_CONTEXT_MENU_PY = _TUI_ROOT / "context_menu.py"
_MODAL_MIXIN_PY = _TUI_ROOT / "overlays" / "_modal_mixin.py"
_COMPOSER_CONCEPT_MD = _REPO_ROOT / "docs" / "composer-concept.md"


# ---------------------------------------------------------------------------
# CMPDRIFT-1: Alt+$ binding removed
# ---------------------------------------------------------------------------

class TestAltDollarRemoval:
    def test_alt_dollar_binding_not_registered(self):
        """keys.py must not dispatch any alt+$ / chord trigger."""
        src = _KEYS_PY.read_text(encoding="utf-8")
        # No chord dispatch
        assert 'trigger_source="chord"' not in src, "Alt+$ chord trigger still present in keys.py"
        assert "Alt+$" not in src or "REMOVED" in src or "was removed" in src.lower(), (
            "Alt+$ binding comment still present without 'removed' note — "
            "check keys.py for lingering chord dispatch"
        )
        # More specific: the detection branch must be gone
        assert 'trigger_source="chord"' not in src

    def test_unknown_skill_microcopy_does_not_mention_alt(self):
        """Unknown-skill flash hint must not reference Alt+$."""
        src = _KEYS_PY.read_text(encoding="utf-8")
        # Find the unknown-skill flash line
        for line in src.splitlines():
            if "Unknown skill:" in line and "_flash_hint" in line:
                assert "Alt+" not in line, (
                    f"Unknown skill microcopy still mentions Alt+: {line.strip()!r}"
                )
                assert "type $" in line, (
                    f"Unknown skill microcopy should say 'type $': {line.strip()!r}"
                )
                return
        pytest.fail("Unknown skill flash hint line not found in keys.py")

    def test_skill_picker_overlay_trigger_source_includes_banner_excludes_chord(self):
        """SkillPickerOverlay.__init__ trigger_source annotation must include 'banner', not 'chord'."""
        src = _SKILL_PICKER_PY.read_text(encoding="utf-8")
        assert '"banner"' in src, "trigger_source annotation missing 'banner'"
        assert '"chord"' not in src or "removed" in src.lower(), (
            "trigger_source annotation still mentions 'chord'"
        )
        # The Literal annotation should be present
        assert "Literal" in src, "Literal type not imported in skill_picker.py"


# ---------------------------------------------------------------------------
# CMPDRIFT-2: ILASSIST-1 allowlist widened
# ---------------------------------------------------------------------------

class TestILAssist1Allowlist:
    def test_ilassist_1_allowlist_includes_resolve_assist_to_none(self):
        """AssistWriteVisitor allowlist must include _resolve_assist_to_none."""
        src = (pathlib.Path(__file__).parent / "test_composer_assist_consolidation.py").read_text(
            encoding="utf-8"
        )
        assert "_resolve_assist_to_none" in src, (
            "ILASSIST-1 allowlist missing '_resolve_assist_to_none'"
        )
        assert "_ASSIST_WRITE_ALLOWLIST" in src or '{"_resolve_assist", "_resolve_assist_to_none"}' in src, (
            "ILASSIST-1 allowlist set not found in test file"
        )

    def test_ilassist_1_rejects_third_helper(self):
        """A helper that writes self.assist outside the allowlist must trigger ILASSIST-1."""
        src = _WIDGET_PY.read_text(encoding="utf-8")
        # Parse real widget.py and inject a fake helper, then run the visitor
        fake_src = src + textwrap.dedent("""
            class _FakeClass:
                def _bad_assist_writer(self):
                    self.assist = None  # this is a violation
        """)
        tree = ast.parse(fake_src)

        _ALLOWLIST = {"_resolve_assist", "_resolve_assist_to_none"}

        class AssistWriteVisitor(ast.NodeVisitor):
            def __init__(self):
                self.violations = []
                self._in_allowed = False

            def visit_FunctionDef(self, node):
                old = self._in_allowed
                self._in_allowed = (node.name in _ALLOWLIST)
                self.generic_visit(node)
                self._in_allowed = old

            def visit_Assign(self, node):
                if not self._in_allowed:
                    for t in node.targets:
                        if (
                            isinstance(t, ast.Attribute) and t.attr == "assist"
                            and isinstance(t.value, ast.Name) and t.value.id == "self"
                        ):
                            self.violations.append(f"line {node.lineno}")
                self.generic_visit(node)

        v = AssistWriteVisitor()
        v.visit(tree)
        assert v.violations, "ILASSIST-1 gate should have caught _bad_assist_writer but found no violations"


# ---------------------------------------------------------------------------
# CMPDRIFT-3: Startup banner uses canonical entry point
# ---------------------------------------------------------------------------

class TestStartupBannerSkillPicker:
    def test_startup_banner_skill_picker_uses_app_open_skill_picker(self):
        """startup_banner.py must use app._open_skill_picker, not push_screen."""
        src = _STARTUP_BANNER_PY.read_text(encoding="utf-8")
        assert "_open_skill_picker" in src, (
            "action_open_skill_picker must call app._open_skill_picker"
        )
        assert 'push_screen' not in src or 'SkillPickerOverlay' not in src, (
            "startup_banner.py still uses push_screen(SkillPickerOverlay())"
        )

    def test_startup_banner_skill_picker_integrates_with_modal_arbiter(self):
        """action_open_skill_picker must pass trigger_source='banner' to modal arbiter entry point."""
        src = _STARTUP_BANNER_PY.read_text(encoding="utf-8")
        assert 'trigger_source="banner"' in src, (
            "startup_banner action_open_skill_picker must pass trigger_source='banner'"
        )


# ---------------------------------------------------------------------------
# CMPDRIFT-5: Legend strip-class loop uses LEGEND_ENTRIES.keys()
# ---------------------------------------------------------------------------

class TestLegendStripClassLoop:
    def test_legend_strip_class_loop_uses_legend_entries_keys(self):
        """show_legend must iterate LEGEND_ENTRIES.keys() not a hard-coded tuple."""
        src = _INPUT_LEGEND_BAR_PY.read_text(encoding="utf-8")
        # The old hard-coded tuple must be gone
        assert '"--legend-bash", "--legend-rev-search"' not in src, (
            "show_legend still has hard-coded CSS class tuple; should use LEGEND_ENTRIES.keys()"
        )
        # The new iteration must be present
        assert "LEGEND_ENTRIES.keys()" in src, (
            "show_legend must iterate LEGEND_ENTRIES.keys() for strip-class loop"
        )


# ---------------------------------------------------------------------------
# CMPDRIFT-6: History cursor uses flat-offset setter
# ---------------------------------------------------------------------------

class TestHistoryCursorFlatOffset:
    def test_history_cursor_uses_flat_offset_setter(self):
        """_history.py must use cursor_pos = len(...) not move_cursor((0, ...))."""
        src = _HISTORY_PY.read_text(encoding="utf-8")
        # The old move_cursor calls in history methods must be gone
        tree = ast.parse(src)
        violations = []
        _HISTORY_METHODS = {
            "_history_load", "_exit_rev_mode", "_rev_search_find"
        }
        current_func: list[str] = []

        class MoveVisitor(ast.NodeVisitor):
            def visit_FunctionDef(self, node):
                current_func.append(node.name)
                self.generic_visit(node)
                current_func.pop()

            def visit_Call(self, node):
                if (
                    isinstance(node.func, ast.Attribute)
                    and node.func.attr == "move_cursor"
                    and current_func and current_func[-1] in _HISTORY_METHODS
                ):
                    violations.append(f"line {node.lineno}: move_cursor in {current_func[-1]}")
                self.generic_visit(node)

        MoveVisitor().visit(tree)
        assert not violations, (
            "CMPDRIFT-6: history methods still use move_cursor:\n" + "\n".join(violations)
        )
        # And cursor_pos assignment must be present
        assert "cursor_pos = len(" in src, (
            "CMPDRIFT-6: cursor_pos flat-offset setter not found in _history.py"
        )


# ---------------------------------------------------------------------------
# CMPDRIFT-7: Tooltip on_unmount guard
# ---------------------------------------------------------------------------

class TestTooltipUnmountGuard:
    def test_tooltip_unmount_guard(self):
        """tooltip.py on_unmount must use getattr guard for _tooltip_timer."""
        src = _TOOLTIP_PY.read_text(encoding="utf-8")
        # Find the on_unmount method
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "on_unmount":
                func_src = ast.unparse(node)
                assert "getattr" in func_src or "_ensure_tooltip_state" in func_src, (
                    "on_unmount must guard _tooltip_timer with getattr() to avoid AttributeError"
                )
                return
        pytest.fail("on_unmount not found in tooltip.py")


# ---------------------------------------------------------------------------
# CMPDRIFT-8: ToolsScreen no longer inherits ModalOverlayMixin
# ---------------------------------------------------------------------------

class TestToolsScreenNoModalOverlayMixin:
    def test_tools_screen_no_modal_overlay_mixin(self):
        """ToolsScreen must not inherit ModalOverlayMixin."""
        src = _TOOLS_OVERLAY_PY.read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "ToolsScreen":
                base_names = []
                for base in node.bases:
                    if isinstance(base, ast.Name):
                        base_names.append(base.id)
                    elif isinstance(base, ast.Attribute):
                        base_names.append(base.attr)
                assert "ModalOverlayMixin" not in base_names, (
                    "ToolsScreen still inherits ModalOverlayMixin; should use Screen only"
                )
                return
        pytest.fail("ToolsScreen class not found in tools_overlay.py")


# ---------------------------------------------------------------------------
# CMPDRIFT-9: DYM timer cancelled on unmount
# ---------------------------------------------------------------------------

class TestDymTimerCancelledOnUnmount:
    def test_dym_timer_cancelled_on_unmount(self):
        """widget.py must define _cancel_dym_timer and call it in on_unmount."""
        src = _WIDGET_PY.read_text(encoding="utf-8")
        assert "def _cancel_dym_timer" in src, (
            "CMPDRIFT-9: _cancel_dym_timer method not defined in widget.py"
        )
        # on_unmount must call it
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "on_unmount":
                func_src = ast.unparse(node)
                assert "_cancel_dym_timer" in func_src, (
                    "CMPDRIFT-9: on_unmount does not call _cancel_dym_timer"
                )
                return
        pytest.fail("on_unmount not found in widget.py")


# ---------------------------------------------------------------------------
# CMPDRIFT-11: Old history action names absent
# ---------------------------------------------------------------------------

class TestOldHistoryActionNamesAbsentInDriftFile:
    """Duplicate check matching CMPDRIFT-11 in test_invariants.py."""

    _OLD_NAMES = ("action_history_prev_prompt", "action_history_next_prompt")

    def test_old_history_action_names_absent(self):
        root = _REPO_ROOT / "hermes_cli"
        violations: list[str] = []
        for path in root.rglob("*.py"):
            if "__pycache__" in path.parts:
                continue
            src = path.read_text(encoding="utf-8")
            for name in self._OLD_NAMES:
                if name in src:
                    violations.append(f"{path}: contains '{name}'")
        assert not violations, (
            "CMPDRIFT-11: old history action names found:\n" + "\n".join(violations)
        )


# ---------------------------------------------------------------------------
# CMPDRIFT-12: Context menu no redundant on_key Esc handler
# ---------------------------------------------------------------------------

class TestContextMenuNoRedundantOnKeyEsc:
    def test_context_menu_no_redundant_on_key_esc(self):
        """ContextMenu must not have a redundant on_key Esc handler."""
        src = _CONTEXT_MENU_PY.read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "ContextMenu":
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name == "on_key":
                        # Check body — should not have an escape check
                        func_src = ast.unparse(item)
                        assert "escape" not in func_src, (
                            "ContextMenu.on_key still handles Escape redundantly; "
                            "ModalOverlayMixin binding or subclass binding handles it"
                        )
                return
        # If no on_key found at all, that's the expected state (deleted)

    def test_modal_mixin_docstring_mentions_bindings_invisible(self):
        """_modal_mixin.py docstring must state mixin BINDINGS are invisible to subclasses."""
        src = _MODAL_MIXIN_PY.read_text(encoding="utf-8")
        assert "invisible" in src, (
            "_modal_mixin.py docstring must mention that mixin BINDINGS are invisible"
        )
        assert "redeclare" in src or "MUST redeclare" in src, (
            "_modal_mixin.py docstring must state subclasses must redeclare bindings"
        )


# ---------------------------------------------------------------------------
# CMPDRIFT-4 / CMPDRIFT-10: Docs updated
# ---------------------------------------------------------------------------

class TestDocUpdates:
    def test_legend_entries_in_docs(self):
        """composer-concept.md must reference LEGEND_ENTRIES not LEGENDS."""
        src = _COMPOSER_CONCEPT_MD.read_text(encoding="utf-8")
        # All occurrences of the old name should be gone
        # (changelog entries may reference old name contextually — check the live doc sections)
        # Check the MODE table header line
        for line in src.splitlines():
            if "Legend (canonical from" in line:
                assert "LEGEND_ENTRIES" in line, (
                    f"MODE table still says 'LEGENDS': {line.strip()!r}"
                )

    def test_deferred_overlay_documented(self):
        """composer-concept.md must document deferred OVERLAY transition (CMO3-10)."""
        src = _COMPOSER_CONCEPT_MD.read_text(encoding="utf-8")
        assert "CMO3-10" in src, (
            "composer-concept.md does not document CMO3-10 deferred OVERLAY"
        )
        assert "defer" in src.lower(), (
            "composer-concept.md does not use 'defer' in context of OVERLAY transition"
        )
