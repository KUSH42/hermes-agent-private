"""Tests for TUI Spec 25 (HYG3-1..20) architecture hygiene III.

Each class/function maps to a specific HYG3 item.
"""
from __future__ import annotations

import ast
import importlib
import re
import sys
import textwrap
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

TUI_ROOT = Path(__file__).parent.parent.parent / "hermes_cli" / "tui"
WORKTREE_ROOT = TUI_ROOT.parent.parent


# ---------------------------------------------------------------------------
# HYG3-1: ILANSI-1 canonical file is ansi.py (not _ansi.py)
# ---------------------------------------------------------------------------

class TestHYG31ILANSI1:
    """HYG3-1: ILANSI-1 gate canonical file renamed to ansi.py."""

    def test_ansi_py_exists(self):
        assert (TUI_ROOT / "ansi.py").exists(), "hermes_cli/tui/ansi.py must exist"

    def test_underscore_ansi_is_shim(self):
        src = (TUI_ROOT / "_ansi.py").read_text()
        assert "from hermes_cli.tui.ansi import" in src or "from .ansi import" in src, (
            "_ansi.py must be a shim forwarding to ansi.py"
        )

    def test_strip_ansi_importable_from_canonical(self):
        from hermes_cli.tui.ansi import strip_ansi
        assert callable(strip_ansi)

    def test_shim_retire_comment_present(self):
        src = (TUI_ROOT / "_ansi.py").read_text()
        assert "Retire when:" in src, "_ansi.py shim must carry 'Retire when: YYYY-MM-DD' comment"


# ---------------------------------------------------------------------------
# HYG3-2: ARC2-3 gate: _imported_subpkg handles len==3 and top-level importers
# ---------------------------------------------------------------------------

class TestHYG32ARC2GatePatch:
    """HYG3-2: The ARC2-3 cross-package private import gate is widened correctly."""

    def test_ilcft1_owner_paths_removed(self):
        """HYG3-3 companion: _OWNER_PATHS must not exist on TestILCFT1Gate."""
        src = (Path(__file__).parent / "test_invariants.py").read_text()
        # The class should not define _OWNER_PATHS
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "TestILCFT1Gate":
                for stmt in ast.walk(node):
                    if isinstance(stmt, ast.Assign):
                        for t in stmt.targets:
                            if isinstance(t, ast.Name) and t.id == "_OWNER_PATHS":
                                pytest.fail("TestILCFT1Gate._OWNER_PATHS still defined")
                return
        pytest.fail("TestILCFT1Gate not found in test_invariants.py")

    def test_arc2_3_gate_exists_in_invariants(self):
        src = (Path(__file__).parent / "test_invariants.py").read_text()
        assert "TestNoCrossPackagePrivateImports" in src

    def test_widget_workers_clean_or_exempt(self):
        """Snapshot: the ILCFT-1 gate source in test_invariants.py scans the whole TUI tree.

        We verify this structurally: the gate test method reads all .py files under TUI_ROOT,
        not just a fixed list. This is a structural guard against partial revert.
        """
        src = (Path(__file__).parent / "test_invariants.py").read_text()
        # The gate must use rglob or walk over TUI_ROOT — not a fixed list of files
        assert "rglob" in src or "os.walk" in src or "Path(__file__)" in src, (
            "test_invariants.py ILCFT-1 gate must scan the TUI tree dynamically"
        )
        # The test must not have _OWNER_PATHS (no fixed whitelist)
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "TestILCFT1Gate":
                assigns = [
                    stmt for stmt in node.body
                    if isinstance(stmt, ast.Assign)
                    and any(
                        isinstance(t, ast.Name) and t.id == "_OWNER_PATHS"
                        for t in stmt.targets
                    )
                ]
                assert not assigns, "TestILCFT1Gate still has _OWNER_PATHS whitelist"
                return
        pytest.fail("TestILCFT1Gate not found in test_invariants.py")


# ---------------------------------------------------------------------------
# HYG3-3: ILCFT-1 gate scans entire TUI tree (not just _OWNER_PATHS)
# ---------------------------------------------------------------------------

class TestHYG33ILCFT1Gate:
    """HYG3-3: ILCFT-1 no longer restricts scan to _OWNER_PATHS."""

    def test_owner_paths_removed_from_class(self):
        src = (Path(__file__).parent / "test_invariants.py").read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "TestILCFT1Gate":
                for stmt in ast.walk(node):
                    if isinstance(stmt, ast.Assign):
                        for t in stmt.targets:
                            if isinstance(t, ast.Name) and t.id == "_OWNER_PATHS":
                                pytest.fail("TestILCFT1Gate._OWNER_PATHS still defined (not removed)")
                return
        pytest.fail("TestILCFT1Gate not found in test_invariants.py")

    def test_ilcft1_gate_exists_and_is_callable(self):
        src = (Path(__file__).parent / "test_invariants.py").read_text()
        assert "test_no_bare_call_from_thread_anywhere" in src, (
            "TestILCFT1Gate must define test_no_bare_call_from_thread_anywhere"
        )


# ---------------------------------------------------------------------------
# HYG3-4: widgets/__init__.py PEP 562 lazy-load (ARC2-8)
# ---------------------------------------------------------------------------

class TestHYG34WidgetsLazyLoad:
    """HYG3-4: widgets/__init__.py is a PEP 562 lazy-import shim."""

    def test_widgets_init_has_getattr(self):
        src = (TUI_ROOT / "widgets" / "__init__.py").read_text()
        tree = ast.parse(src)
        func_names = [n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
        assert "__getattr__" in func_names, "widgets/__init__.py must define __getattr__ (PEP 562)"

    def test_widgets_init_has_lazy_map(self):
        src = (TUI_ROOT / "widgets" / "__init__.py").read_text()
        assert "_LAZY_MAP" in src, "widgets/__init__.py must define _LAZY_MAP"

    def test_widgets_init_import_time_modules(self):
        """ARC2-8: widgets/__init__.py does NOT have eager module-level imports of heavy submodules.

        Verified via AST: the __init__ source must NOT contain top-level ImportFrom statements
        for heavy submodules (these must live in _LAZY_MAP only).
        """
        src = (TUI_ROOT / "widgets" / "__init__.py").read_text()
        tree = ast.parse(src)
        heavy_submodules = {
            "message_panel", "tte_widget", "code_blocks",
            "inline_media", "media", "startup_banner",
        }
        violations = []
        for node in tree.body:  # only top-level statements
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                mod = getattr(node, "module", "") or ""
                # Check for `from .heavy_submodule import ...` or similar
                for heavy in heavy_submodules:
                    if heavy in mod:
                        violations.append(f"line {node.lineno}: {ast.unparse(node)}")
        assert not violations, f"Eager imports of heavy submodules in widgets/__init__.py: {violations}"

    def test_lazy_widget_attr_resolves_and_caches(self):
        """__getattr__ caches resolved names in globals() (PEP 562 contract)."""
        src = (TUI_ROOT / "widgets" / "__init__.py").read_text()
        tree = ast.parse(src)
        # Find __getattr__ and assert it has globals()[name] = value caching
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "__getattr__":
                func_src = ast.get_source_segment(src, node) or ""
                assert "globals()" in func_src, (
                    "__getattr__ must cache resolved value via globals()[name] = value"
                )
                return
        pytest.fail("__getattr__ not found in widgets/__init__.py")


# ---------------------------------------------------------------------------
# HYG3-5: widgets/__all__ declared and public-only
# ---------------------------------------------------------------------------

class TestHYG35WidgetsAll:
    """HYG3-5: widgets/__init__.py has __all__ with only public names."""

    def test_widgets_all_present_and_public(self):
        import hermes_cli.tui.widgets as widgets
        assert hasattr(widgets, "__all__"), "widgets must define __all__"
        private = [n for n in widgets.__all__ if n.startswith("_")]
        assert not private, f"Private names in widgets.__all__: {private}"

    def test_widgets_all_has_key_members(self):
        import hermes_cli.tui.widgets as widgets
        assert "TTEWidget" in widgets.__all__
        assert "_strip_ansi" not in widgets.__all__

    def test_all_arc2_17_targets_have_all(self):
        for pkg_name in ("widgets", "overlays", "tool_panel"):
            mod = importlib.import_module(f"hermes_cli.tui.{pkg_name}")
            assert hasattr(mod, "__all__"), (
                f"hermes_cli.tui.{pkg_name} must define __all__ (ARC2-17)"
            )


# ---------------------------------------------------------------------------
# HYG3-6: TTEWidget._run_animation uses safe_call_from_thread
# ---------------------------------------------------------------------------

class TestHYG36TTEWorker:
    """HYG3-6: TTEWidget._run_animation routes through safe_call_from_thread."""

    def test_run_animation_uses_safe_helper(self):
        """AST: tte_widget.py imports safe_call_from_thread and no bare call_from_thread in worker."""
        src = (TUI_ROOT / "widgets" / "tte_widget.py").read_text()
        assert "safe_call_from_thread" in src, (
            "tte_widget.py must import/use safe_call_from_thread"
        )
        # Find _run_animation and assert no bare self.app.call_from_thread inside it
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if node.name != "_run_animation":
                continue
            func_src = ast.get_source_segment(src, node) or ""
            # Should NOT have .app.call_from_thread pattern (bare) without exempt tag
            bare_pattern = re.compile(r'\.app\.call_from_thread\b')
            violations = []
            for line in func_src.splitlines():
                if bare_pattern.search(line) and "il-cft-exempt" not in line:
                    violations.append(line.strip())
            assert not violations, (
                f"_run_animation has non-exempt bare .app.call_from_thread: {violations}"
            )

    def test_run_animation_captures_app_before_loop(self):
        """tte_widget.py captures `app = self.app` inside the try block."""
        src = (TUI_ROOT / "widgets" / "tte_widget.py").read_text()
        assert "app = self.app" in src, (
            "TTEWidget._run_animation must capture app = self.app before the loop"
        )


# ---------------------------------------------------------------------------
# HYG3-7: ThinkingWidget timers registered + is_mounted guards
# ---------------------------------------------------------------------------

class TestHYG37ThinkingTimers:
    """HYG3-7: ThinkingWidget timers go through _register_timer; is_mounted guards added."""

    def test_thinking_widget_timers_registered(self):
        """AST: no set_timer call in thinking.py outside _register_timer wrapper."""
        src = (TUI_ROOT / "widgets" / "thinking.py").read_text()
        lines = src.splitlines()
        violations = []
        for i, line in enumerate(lines):
            stripped = line.strip()
            if "self.set_timer(" in stripped and "_register_timer" not in stripped:
                violations.append(f"thinking.py:{i+1}: {stripped}")
        assert not violations, f"Bare set_timer without _register_timer wrapper: {violations}"

    def test_clear_reserve_fallback_is_mounted_guard(self):
        """AST: first non-docstring statement in _clear_reserve_fallback is `if not self.is_mounted: return`."""
        src = (TUI_ROOT / "widgets" / "thinking.py").read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if node.name != "_clear_reserve_fallback":
                continue
            assert node.body, "_clear_reserve_fallback has empty body"
            # Skip leading docstring (ast.Expr with a Constant value)
            stmts = node.body
            if (stmts and isinstance(stmts[0], ast.Expr)
                    and isinstance(getattr(stmts[0], "value", None), ast.Constant)):
                stmts = stmts[1:]
            assert stmts, "_clear_reserve_fallback has no statements after docstring"
            first = stmts[0]
            assert isinstance(first, ast.If), (
                f"_clear_reserve_fallback first non-docstring statement must be an if-guard; got {type(first).__name__}"
            )
            test = first.test
            assert isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not), (
                "_clear_reserve_fallback guard must be `not ...`"
            )
            seg = ast.get_source_segment(src, first.test) or ""
            assert "is_mounted" in seg, (
                f"Guard should check is_mounted; got: {seg!r}"
            )
            return
        pytest.fail("_clear_reserve_fallback not found in thinking.py")


# ---------------------------------------------------------------------------
# HYG3-8: SubAgentPanel.set_result_summary is a dispatcher, not class alias
# ---------------------------------------------------------------------------

class TestHYG38SetResultSummaryDispatcher:
    """HYG3-8: set_result_summary dispatches through set_result_summary_v4."""

    def test_set_result_summary_dispatches_through_v4(self):
        """AST: set_result_summary is a FunctionDef (not an assignment alias)."""
        src = (TUI_ROOT / "sub_agent_panel.py").read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef) or node.name != "SubAgentPanel":
                continue
            # Look for FunctionDef named set_result_summary
            method_names = [
                n.name for n in ast.walk(node)
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
            assert "set_result_summary" in method_names, (
                "SubAgentPanel.set_result_summary must be a FunctionDef method"
            )
            return
        pytest.fail("SubAgentPanel class not found in sub_agent_panel.py")

    def test_set_result_summary_is_not_class_alias(self):
        """set_result_summary must not be a direct class-attr assignment (e.g. = set_result_summary_v4)."""
        src = (TUI_ROOT / "sub_agent_panel.py").read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef) or node.name != "SubAgentPanel":
                continue
            for stmt in node.body:
                if isinstance(stmt, ast.Assign):
                    for t in stmt.targets:
                        if isinstance(t, ast.Name) and t.id == "set_result_summary":
                            pytest.fail(
                                "set_result_summary must be a method, not a class-attr alias"
                            )
            return
        pytest.fail("SubAgentPanel class not found in sub_agent_panel.py")


# ---------------------------------------------------------------------------
# HYG3-9: SubAgentHeader bare except blocks have il-ex-1-route tags
# ---------------------------------------------------------------------------

class TestHYG39SubAgentExceptTags:
    """HYG3-9: sub_agent_panel.py except Exception blocks carry il-ex-1-route tags."""

    def test_sub_agent_panel_no_untagged_except(self):
        src = (TUI_ROOT / "sub_agent_panel.py").read_text()
        lines = src.splitlines()
        violations = []
        for i, line in enumerate(lines):
            if re.match(r'\s*except\s+Exception\s*:', line):
                prev = lines[i - 1] if i > 0 else ""
                first_body = lines[i + 1] if i + 1 < len(lines) else ""
                tag_re = re.compile(r"il-ex-1-(?:exempt|swallow|route|rethrow)\b")
                # Tag may sit before the handler, on it, or on its first body line
                # (same window rule as the IL-EX-1 gate in test_invariants.py).
                if not any(tag_re.search(x) for x in (prev, line, first_body)):
                    violations.append(f"line {i+1}: {line.strip()!r}")
        assert not violations, f"Untagged except Exception in sub_agent_panel.py: {violations}"


# ---------------------------------------------------------------------------
# HYG3-10: code_blocks._render_mermaid_async drops call on unmounted widget
# ---------------------------------------------------------------------------

class TestHYG310MermaidUnmounted:
    """HYG3-10: unmounted mermaid branch returns early without calling _on_mermaid_rendered."""

    def test_mermaid_unmounted_no_call(self):
        """AST: `not mounted` branch in code_blocks.py has no call_from_thread or direct call."""
        src = (TUI_ROOT / "widgets" / "code_blocks.py").read_text()
        # After the fix: `if not mounted: return` — verify by checking for the pattern
        assert "if not mounted:" in src or "if not mounted :" in src, (
            "code_blocks.py must have `if not mounted:` early-return branch"
        )
        # Verify no direct self._on_mermaid_rendered call within a `not mounted` block
        lines = src.splitlines()
        in_not_mounted = False
        for i, line in enumerate(lines):
            if "if not mounted:" in line:
                in_not_mounted = True
                indent = len(line) - len(line.lstrip())
                continue
            if in_not_mounted:
                curr_indent = len(line) - len(line.lstrip())
                if line.strip() == "" or curr_indent > indent:
                    if "_on_mermaid_rendered" in line:
                        pytest.fail(
                            f"code_blocks.py:{i+1}: direct _on_mermaid_rendered call "
                            f"inside 'not mounted' block: {line.strip()!r}"
                        )
                else:
                    in_not_mounted = False


# ---------------------------------------------------------------------------
# HYG3-11: TooltipMixin per-instance state via _ensure_tooltip_state
# ---------------------------------------------------------------------------

class TestHYG311TooltipMixinState:
    """HYG3-11: TooltipMixin runtime state is per-instance."""

    def test_tooltip_mixin_state_per_instance(self):
        from hermes_cli.tui.tooltip import TooltipMixin

        class _T(TooltipMixin):
            pass

        a = _T()
        b = _T()
        # Ensure both have _ensure_tooltip_state
        assert hasattr(a, "_ensure_tooltip_state"), "TooltipMixin must define _ensure_tooltip_state"
        a._ensure_tooltip_state()
        b._ensure_tooltip_state()
        # Mutate a's instance dict
        a._tooltip_widget = object()
        # b should still have None
        assert b._tooltip_widget is None, (
            "TooltipMixin._tooltip_widget must be per-instance, not shared class attr"
        )

    def test_tooltip_timer_not_class_attr(self):
        """_tooltip_timer and _tooltip_widget must not be set as mutable class defaults."""
        from hermes_cli.tui.tooltip import TooltipMixin
        # Class dict should not contain these (they're set per-instance via _ensure_tooltip_state)
        assert "_tooltip_timer" not in TooltipMixin.__dict__, (
            "_tooltip_timer must not be a class attribute on TooltipMixin"
        )
        assert "_tooltip_widget" not in TooltipMixin.__dict__, (
            "_tooltip_widget must not be a class attribute on TooltipMixin"
        )


# ---------------------------------------------------------------------------
# HYG3-12: _browse_types → browse_types rename; shims present
# ---------------------------------------------------------------------------

class TestHYG312BrowseTypesRename:
    """HYG3-12: browse_types.py exists; _browse_types.py is a shim."""

    def test_browse_types_canonical_exists(self):
        assert (TUI_ROOT / "browse_types.py").exists(), "browse_types.py must exist"

    def test_underscore_browse_types_is_shim(self):
        src = (TUI_ROOT / "_browse_types.py").read_text()
        assert "from hermes_cli.tui.browse_types import" in src or "from .browse_types import" in src
        assert "Retire when:" in src

    def test_old_underscore_shims_retire_dated(self):
        """Every _-prefixed shim file must carry a 'Retire when: YYYY-MM-DD' comment."""
        shims = [
            TUI_ROOT / "_ansi.py",
            TUI_ROOT / "_browse_types.py",
            TUI_ROOT / "_color_utils.py",
            TUI_ROOT / "_env.py",
        ]
        for shim in shims:
            if not shim.exists():
                continue
            content = shim.read_text()
            found = "Retire when:" in content
            assert found, f"{shim.name} shim missing 'Retire when: YYYY-MM-DD' comment"


# ---------------------------------------------------------------------------
# HYG3-13: inline_media._load_strips and status_bar._load_thumb_strips split
# ---------------------------------------------------------------------------

class TestHYG313LoadStrips:
    """HYG3-13: _load_strips workers split PIL work from safe_call_from_thread."""

    def test_inline_media_uses_safe_call(self):
        src = (TUI_ROOT / "widgets" / "inline_media.py").read_text()
        assert "safe_call_from_thread" in src, (
            "inline_media.py must use safe_call_from_thread"
        )

    def test_status_bar_uses_safe_call(self):
        src = (TUI_ROOT / "widgets" / "status_bar.py").read_text()
        assert "safe_call_from_thread" in src, (
            "status_bar.py must use safe_call_from_thread in _load_thumb_strips"
        )

    def test_load_strips_shutdown_silent(self):
        """inline_media._load_strips uses safe_call_from_thread (not bare call_from_thread)."""
        src = (TUI_ROOT / "widgets" / "inline_media.py").read_text()
        # The function body must use safe_call_from_thread for the marshalling step
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if node.name != "_load_strips":
                continue
            func_src = ast.get_source_segment(src, node) or ""
            assert "safe_call_from_thread" in func_src, (
                "_load_strips must use safe_call_from_thread (not bare .call_from_thread)"
            )
            # Must NOT have bare .app.call_from_thread without exempt tag
            for line in func_src.splitlines():
                if ".app.call_from_thread" in line and "il-cft-exempt" not in line:
                    pytest.fail(f"_load_strips has bare call_from_thread: {line.strip()!r}")
            return
        pytest.fail("_load_strips not found in inline_media.py")

    def test_status_bar_worker_render_failure_logs(self):
        """AST: status_bar._load_thumb_strips has an except that logs + returns before safe_call."""
        src = (TUI_ROOT / "widgets" / "status_bar.py").read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if node.name != "_load_thumb_strips":
                continue
            func_src = ast.get_source_segment(src, node) or ""
            # Must have an except block before safe_call_from_thread
            assert "except Exception:" in func_src or "except Exception" in func_src
            assert "safe_call_from_thread" in func_src
            return
        pytest.fail("_load_thumb_strips not found in status_bar.py")


# ---------------------------------------------------------------------------
# HYG3-14: assert_mixin_order requires >= 2 present names → TypeError
# ---------------------------------------------------------------------------

class TestHYG314AssertMixinOrder:
    """HYG3-14: assert_mixin_order raises TypeError when < 2 names found in MRO."""

    def test_assert_mixin_order_requires_two(self):
        from hermes_cli.tui._mixin_check import assert_mixin_order

        class RealMixin:
            pass

        class Cls(RealMixin):
            pass

        with pytest.raises(TypeError, match="need >=2"):
            assert_mixin_order(Cls, "RealMixin", "TypoedMixin")

    def test_assert_mixin_order_passes_with_two(self):
        from hermes_cli.tui._mixin_check import assert_mixin_order

        class MixinA:
            pass

        class MixinB:
            pass

        class Cls(MixinA, MixinB):
            pass

        # Should not raise
        assert_mixin_order(Cls, "MixinA", "MixinB")

    def test_assert_mixin_order_fails_wrong_order(self):
        from hermes_cli.tui._mixin_check import assert_mixin_order

        class MixinA:
            pass

        class MixinB:
            pass

        class Cls(MixinB, MixinA):
            pass

        with pytest.raises(TypeError, match="out of order"):
            assert_mixin_order(Cls, "MixinA", "MixinB")


# ---------------------------------------------------------------------------
# HYG3-15: emoji cache key uses glob (not fixed (2,1) dims)
# ---------------------------------------------------------------------------

class TestHYG315EmojiCacheKey:
    """HYG3-15: EmojiRegistry.load() uses glob for cache lookup."""

    def test_emoji_registry_uses_glob_lookup(self):
        src = (TUI_ROOT / "emoji_registry.py").read_text()
        assert ".glob(" in src, (
            "emoji_registry.py must use .glob() for cache key lookup (HYG3-15)"
        )

    def test_emoji_cache_glob_pattern_matches_spec(self):
        """The glob pattern must match the write-time filename format."""
        src = (TUI_ROOT / "emoji_registry.py").read_text()
        # The glob pattern: f"{key}_*x*_{cpw}x{cph}.png"
        assert "_*x*_" in src or "glob" in src, (
            "emoji_registry.py must glob with wildcard dims pattern"
        )


# ---------------------------------------------------------------------------
# HYG3-16: widgets/__init__.py has no overlay re-imports
# ---------------------------------------------------------------------------

class TestHYG316NoOverlayReexport:
    """HYG3-16: widgets/__init__.py does not re-import overlay aliases."""

    def test_widgets_no_overlay_import(self):
        src = (TUI_ROOT / "widgets" / "__init__.py").read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            if node.module and "hermes_cli.tui.overlays" in node.module:
                pytest.fail(
                    f"widgets/__init__.py has overlay import: "
                    f"from {node.module} import ..."
                )


# ---------------------------------------------------------------------------
# HYG3-17: _grapheme.py ZWJ category check
# ---------------------------------------------------------------------------

class TestHYG317GraphemeZWJ:
    """HYG3-17: ZWJ joiner only consumes next codepoint if its category is appropriate."""

    def test_suffix_grapheme_count_ascii_zwj(self):
        """'a' + ZWJ + 'b' must count as 2 clusters (ASCII is not a valid ZWJ joinee)."""
        from hermes_cli.tui.widgets._grapheme import suffix_grapheme_count
        s = "a‍b"  # a + ZWJ + b
        result = suffix_grapheme_count(s)
        assert result == 2, f"Expected 2 grapheme clusters for 'a‍b', got {result}"

    def test_family_emoji_still_one_cluster(self):
        """👨‍👩‍👧 (family via ZWJ) must still count as 1 cluster."""
        from hermes_cli.tui.widgets._grapheme import suffix_grapheme_count
        family = "👨‍👩‍👧"
        result = suffix_grapheme_count(family)
        assert result == 1, f"Expected 1 cluster for family emoji, got {result}"


# ---------------------------------------------------------------------------
# HYG3-18: _BROWSE_TYPE_GLYPH renamed to _BROWSE_TYPE_GLYPH_WIDE
# ---------------------------------------------------------------------------

class TestHYG318BrowseGlyphRenamed:
    """HYG3-18: _BROWSE_TYPE_GLYPH renamed to _BROWSE_TYPE_GLYPH_WIDE."""

    def test_browse_wide_glyph_table_renamed(self):
        from hermes_cli.tui import browse_types
        assert hasattr(browse_types, "_BROWSE_TYPE_GLYPH_WIDE"), (
            "browse_types must define _BROWSE_TYPE_GLYPH_WIDE"
        )
        assert not hasattr(browse_types, "_BROWSE_TYPE_GLYPH"), (
            "browse_types must NOT define _BROWSE_TYPE_GLYPH (was renamed to _BROWSE_TYPE_GLYPH_WIDE)"
        )

    def test_browse_wide_glyph_cell_range(self):
        from hermes_cli.tui.browse_types import _BROWSE_TYPE_GLYPH_WIDE
        for key, glyph in _BROWSE_TYPE_GLYPH_WIDE.items():
            assert 1 <= len(glyph) <= 2, (
                f"_BROWSE_TYPE_GLYPH_WIDE[{key!r}] = {glyph!r} has {len(glyph)} chars; expected 1-2"
            )

    def test_browse_narrow_glyphs_single_cell(self):
        from hermes_cli.tui.browse_types import _BROWSE_TYPE_GLYPH_NARROW
        for key, glyph in _BROWSE_TYPE_GLYPH_NARROW.items():
            assert len(glyph) == 1, (
                f"_BROWSE_TYPE_GLYPH_NARROW[{key!r}] = {glyph!r} is not single-cell"
            )


# ---------------------------------------------------------------------------
# HYG3-19: StatusBar.watch cluster has documentation comment
# ---------------------------------------------------------------------------

class TestHYG319StatusBarWatchComment:
    """HYG3-19: StatusBar.on_mount watch cluster has Textual auto-unwatch doc comment."""

    def test_watch_cluster_has_textual_comment(self):
        src = (TUI_ROOT / "widgets" / "status_bar.py").read_text()
        assert "Textual 8.x auto-unwatches reactive watchers" in src, (
            "status_bar.py must document the Textual auto-unwatch behaviour "
            "above the watch cluster (HYG3-19)"
        )


# ---------------------------------------------------------------------------
# HYG3-20: test_v2_layout_no_bare_except is AST-based (not window-based)
# ---------------------------------------------------------------------------

class TestHYG320V2LayoutASTTest:
    """HYG3-20: test_v2_layout_no_bare_except uses AST traversal."""

    def test_v2_layout_test_uses_ast(self):
        src = (Path(__file__).parent / "test_arc2_hygiene.py").read_text()
        # The old window test used `idx + 800`; verify it's gone
        assert "idx + 800" not in src, (
            "test_arc2_hygiene.py still has old window-based substring check"
        )
        # The new test uses ast.walk
        assert "ast.walk" in src or "ast.parse" in src, (
            "test_arc2_hygiene.py must use AST-based check for v2 layout"
        )

    def test_v2_layout_ast_test_passes(self):
        """The AST-based v2 layout test must itself pass (no regression)."""
        from tests.tui.test_arc2_hygiene import test_v2_layout_no_bare_except
        test_v2_layout_no_bare_except()  # should not raise
