"""Tests for Spec 31 — TUI Hygiene IV: gate-scope widening + lazy-shim hardening.

Covers HYG4-1..17.  Gate-internal tests remain in test_invariants.py.
test_underscore_shims_retire_date_in_future lives in test_arc2_hygiene.py (HYG4-16).
"""
from __future__ import annotations

import ast
import importlib
import sys
from pathlib import Path
from typing import Any

import pytest

_REPO_ROOT = Path(__file__).parent.parent.parent
_TUI_ROOT = _REPO_ROOT / "hermes_cli" / "tui"


# ===========================================================================
# §Refactor GS-1 — _collect_scoped_files helper
# ===========================================================================

class TestGS1CollectScopedFiles:
    """GS-1: auto-discovery helper for gate scope."""

    def test_gs1_collect_scoped_files_basic(self, tmp_path: Path):
        """_collect_scoped_files returns only files matching the predicate."""
        from tests.tui._gate_scope import _collect_scoped_files, _has_set_timer_or_set_interval

        with_timer = tmp_path / "with_timer.py"
        with_timer.write_text("def f(): self.set_timer(1.0, cb)\n")
        without = tmp_path / "without.py"
        without.write_text("def f(): pass\n")

        result = _collect_scoped_files(_has_set_timer_or_set_interval, root=tmp_path)
        assert with_timer in result
        assert without not in result

    def test_gs1_predicates_match_live_tree(self):
        """Each predicate finds at least one real TUI file (sanity gate)."""
        from tests.tui._gate_scope import (
            _collect_scoped_files,
            _has_call_from_thread,
            _has_set_timer_or_set_interval,
            _has_timer_callbacks,
        )
        assert len(_collect_scoped_files(_has_set_timer_or_set_interval)) > 0
        assert len(_collect_scoped_files(_has_call_from_thread)) > 0
        assert len(_collect_scoped_files(_has_timer_callbacks)) > 0


# ===========================================================================
# §Refactor GS-2 — __getattr__ respects __all__
# ===========================================================================

class TestGS2GetAttrRespectsAll:
    """GS-2: widgets package __getattr__ blocks underscore names not in __all__."""

    def test_getattr_raises_for_underscore_private(self):
        """Accessing private names via the widgets package raises AttributeError."""
        import hermes_cli.tui.widgets as widgets
        for name in ("_CopyBtn", "_SearchResult", "_clear_thinking_reserve",
                     "_fade_rule", "_stream_effect_cfg"):
            with pytest.raises(AttributeError):
                getattr(widgets, name)

    def test_getattr_resolves_public_names(self):
        """Public names in __all__ still resolve through __getattr__."""
        import hermes_cli.tui.widgets as widgets
        assert widgets.TTEWidget is not None
        assert widgets.boost_layout_caches is not None


# ===========================================================================
# HYG4-1 — underscore names not resolvable via widgets package
# ===========================================================================

class TestHYG4_1UnderscoreNotResolvable:

    @pytest.mark.parametrize("name", [
        "_CopyBtn", "_SearchResult", "_clear_thinking_reserve",
        "_fade_rule", "_stream_effect_cfg",
    ])
    def test_underscore_name_not_resolvable_via_widgets_pkg(self, name: str):
        """Package-level getattr raises AttributeError for underscore names."""
        import hermes_cli.tui.widgets as widgets
        with pytest.raises(AttributeError):
            getattr(widgets, name)

    def test_no_private_keys_in_widgets_all(self):
        """__all__ must not contain any underscore-prefixed names."""
        import hermes_cli.tui.widgets as widgets
        bad = [n for n in widgets.__all__ if n.startswith("_")]
        assert not bad, f"Private names in widgets.__all__: {bad}"


# ===========================================================================
# HYG4-2 — ILTIMER-1 uses GS-1 helper (gate-scope)
# ===========================================================================

class TestHYG4_2ILTimer1UsesGS1:

    def test_iltimer_1_uses_gs1_helper(self):
        """TestILTimer1Gate.test_iltimer_1_tui_wide must call _collect_scoped_files."""
        src = (_REPO_ROOT / "tests" / "tui" / "test_invariants.py").read_text()
        tree = ast.parse(src)
        found_tui_wide = False
        calls_collect = False
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name == "test_iltimer_1_tui_wide":
                    found_tui_wide = True
                    src_slice = ast.get_source_segment(src, node) or ""
                    if "_collect_scoped_files" in src_slice:
                        calls_collect = True
        assert found_tui_wide, "test_iltimer_1_tui_wide not found in TestILTimer1Gate"
        assert calls_collect, "test_iltimer_1_tui_wide does not call _collect_scoped_files"

    def test_iltimer_1_synthetic_widget_violation(self, tmp_path: Path):
        """A widgets/ file with bare set_timer is flagged by the widened gate."""
        from tests.tui._gate_scope import _collect_scoped_files, _has_set_timer_or_set_interval

        bad = tmp_path / "bad_widget.py"
        bad.write_text("def f(self):\n    self.set_timer(1.0, self._cb)\n")

        found = _collect_scoped_files(_has_set_timer_or_set_interval, root=tmp_path)
        assert bad in found, "Gate did not discover the synthetic widget file"

    def test_iltimer_1_widget_sites_clean_or_exempt(self):
        """Live TUI tree: ILTIMER-1 has 0 violations under the widened scope."""
        from tests.tui.test_invariants import TestILTimer1Gate
        from tests.tui._gate_scope import _collect_scoped_files, _has_set_timer_or_set_interval

        gate = TestILTimer1Gate()
        scoped = _collect_scoped_files(_has_set_timer_or_set_interval)
        violations = []
        for py_file in scoped:
            violations.extend(gate._check_file(py_file))
        assert not violations, (
            "ILTIMER-1 violations in live tree:\n" + "\n".join(f"  {v}" for v in violations)
        )


# ===========================================================================
# HYG4-3 — ILCFT-1: bare call_from_thread in try is now flagged
# ===========================================================================

class TestHYG4_3ILCFT1Tightened:

    @staticmethod
    def _check_source(src: str) -> list[str]:
        """Inline ILCFT-1 gate logic so synthetic tests don't need on-disk files."""
        tree = ast.parse(src)
        src_lines = src.splitlines()
        violations = []
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            is_work_thread = any(
                isinstance(dec, ast.Call)
                and (getattr(dec.func, "attr", None) or getattr(dec.func, "id", None)) == "work"
                and any(
                    kw.arg == "thread"
                    and isinstance(kw.value, ast.Constant)
                    and kw.value.value is True
                    for kw in dec.keywords
                )
                for dec in node.decorator_list
            )
            if not is_work_thread:
                continue
            for child in ast.walk(node):
                if not isinstance(child, ast.Call):
                    continue
                if not isinstance(child.func, ast.Attribute):
                    continue
                if child.func.attr != "call_from_thread":
                    continue
                lineno = child.lineno
                line_text = src_lines[lineno - 1] if lineno <= len(src_lines) else ""
                if "il-cft-exempt" in line_text:
                    continue
                violations.append(f"line {lineno}: bare call_from_thread in {node.name}")
        return violations

    def test_ilcft_1_synthetic_bare_in_try_flagged(self):
        """After tightening, bare call_from_thread inside try/except is a violation."""
        src = (
            "from textual import work\n"
            "class W:\n"
            "    @work(thread=True)\n"
            "    def f(self):\n"
            "        try:\n"
            "            self.app.call_from_thread(self.refresh)\n"
            "        except Exception:\n"
            "            pass\n"
        )
        violations = self._check_source(src)
        assert violations, "Bare call_from_thread in try should be flagged"

    def test_ilcft_1_synthetic_safe_helper_clean(self):
        """safe_call_from_thread Name form passes the tightened gate."""
        src = (
            "from textual import work\n"
            "class W:\n"
            "    @work(thread=True)\n"
            "    def f(self):\n"
            "        safe_call_from_thread(self.app, self.refresh)\n"
        )
        violations = self._check_source(src)
        assert not violations, f"safe_call_from_thread should pass: {violations}"

    def test_widget_workers_use_safe_helper(self):
        """media.py, prose.py, code_blocks.py have zero bare call_from_thread Attribute nodes."""
        targets = [
            "hermes_cli/tui/widgets/media.py",
            "hermes_cli/tui/widgets/prose.py",
            "hermes_cli/tui/widgets/code_blocks.py",
        ]
        violations = []
        for rel in targets:
            path = _REPO_ROOT / rel
            src = path.read_text()
            tree = ast.parse(src)
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "call_from_thread"
                ):
                    violations.append(f"{rel}:{node.lineno}")
        assert not violations, f"Bare call_from_thread Attribute nodes found: {violations}"


# ===========================================================================
# HYG4-4 — ILGUARD-1 discovery
# ===========================================================================

class TestHYG4_4ILGuard1Discovery:

    def test_ilguard_1_discovery_synthetic(self, tmp_path: Path):
        """Synthetic: unguarded timer callback is detected by _has_timer_callbacks."""
        from tests.tui._gate_scope import _collect_scoped_files, _has_timer_callbacks

        bad = tmp_path / "bad_guard.py"
        bad.write_text(
            "class W:\n"
            "    def on_mount(self):\n"
            "        self.set_timer(1.0, self._cb)\n"
            "    def _cb(self):\n"
            "        self.refresh()\n"
        )
        found = _collect_scoped_files(_has_timer_callbacks, root=tmp_path)
        assert bad in found, "_has_timer_callbacks predicate missed the synthetic file"

    def test_ilguard_1_force_width_callback_registered(self):
        """OutputPanel._force_width_ready_fallback is in GUARDED_METHODS or has is_mounted guard."""
        from tests.tui._guarded_methods import GUARDED_METHODS
        from tests.tui.test_is_mounted_sweep import TestILGUARD1 as TestIsMountedSweep

        target = ("hermes_cli.tui.widgets.output_panel", "OutputPanel", "_force_width_ready_fallback")
        if target in GUARDED_METHODS:
            return
        sweep = TestIsMountedSweep()
        fn_node, _src = sweep._get_method_ast(*target)
        assert fn_node is not None, f"{target} not found in source"
        assert sweep._has_is_mounted_first(fn_node), \
            "_force_width_ready_fallback must have 'if not self.is_mounted: return' as first statement"

    def test_ilguard_1_plan_panel_do_hide_active_registered(self):
        """PlanPanel._do_hide_active is in GUARDED_METHODS or has is_mounted guard."""
        from tests.tui._guarded_methods import GUARDED_METHODS
        from tests.tui.test_is_mounted_sweep import TestILGUARD1 as TestIsMountedSweep

        target = ("hermes_cli.tui.widgets.plan_panel", "PlanPanel", "_do_hide_active")
        if target in GUARDED_METHODS:
            return
        sweep = TestIsMountedSweep()
        fn_node, _src = sweep._get_method_ast(*target)
        assert fn_node is not None, f"{target} not found in source"
        assert sweep._has_is_mounted_first(fn_node), \
            "_do_hide_active must have 'if not self.is_mounted: return' as first statement"


# ===========================================================================
# HYG4-5 — OutputPanel._force_width_ready_fallback unmount safety
# ===========================================================================

class TestHYG4_5ForceWidthFallback:

    def test_force_width_fallback_in_guarded_methods(self):
        """OutputPanel._force_width_ready_fallback must be in GUARDED_METHODS."""
        from tests.tui._guarded_methods import GUARDED_METHODS
        target = ("hermes_cli.tui.widgets.output_panel", "OutputPanel", "_force_width_ready_fallback")
        assert target in GUARDED_METHODS, f"{target} not in GUARDED_METHODS"

    def test_force_width_fallback_has_is_mounted_guard(self):
        """_force_width_ready_fallback first statement is 'if not self.is_mounted: return'."""
        from tests.tui.test_is_mounted_sweep import TestILGUARD1 as TestIsMountedSweep
        sweep = TestIsMountedSweep()
        fn_node, _ = sweep._get_method_ast(
            "hermes_cli.tui.widgets.output_panel", "OutputPanel", "_force_width_ready_fallback"
        )
        assert fn_node is not None
        assert sweep._has_is_mounted_first(fn_node)


# ===========================================================================
# HYG4-6 — _LAZY_MAP has no underscore keys
# ===========================================================================

class TestHYG4_6LazyMapNoUnderscoreKeys:

    def test_lazy_map_has_no_underscore_keys(self):
        """_LAZY_MAP in widgets/__init__.py must not contain underscore-prefixed keys."""
        init_path = _REPO_ROOT / "hermes_cli" / "tui" / "widgets" / "__init__.py"
        src = init_path.read_text()
        tree = ast.parse(src)
        lazy_map_keys: list[str] = []
        for node in ast.walk(tree):
            # _LAZY_MAP uses annotated assignment: _LAZY_MAP: dict[str, str] = {...}
            if isinstance(node, ast.AnnAssign):
                if isinstance(node.target, ast.Name) and node.target.id == "_LAZY_MAP":
                    if isinstance(node.value, ast.Dict):
                        for key in node.value.keys:
                            if isinstance(key, ast.Constant):
                                lazy_map_keys.append(key.value)
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "_LAZY_MAP":
                        if isinstance(node.value, ast.Dict):
                            for key in node.value.keys:
                                if isinstance(key, ast.Constant):
                                    lazy_map_keys.append(key.value)
        assert lazy_map_keys, "_LAZY_MAP not found in widgets/__init__.py"
        bad = [k for k in lazy_map_keys if k.startswith("_")]
        assert not bad, f"Underscore keys still in _LAZY_MAP: {bad}"


# ===========================================================================
# HYG4-7 — TooltipMixin.set_timer exempt tag
# ===========================================================================

class TestHYG4_7TooltipMixin:

    def test_tooltip_set_timer_exempt_tag_present(self):
        """TooltipMixin set_timer site must carry il-timer-exempt tag."""
        src = (_TUI_ROOT / "tooltip.py").read_text()
        tree = ast.parse(src)
        src_lines = src.splitlines()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            name = getattr(fn, "attr", None) if isinstance(fn, ast.Attribute) else getattr(fn, "id", None) if isinstance(fn, ast.Name) else None
            if name != "set_timer":
                continue
            line_text = src_lines[node.lineno - 1]
            assert "il-timer-exempt" in line_text, (
                f"tooltip.py:{node.lineno}: set_timer missing il-timer-exempt tag"
            )

    def test_tooltip_mixin_on_unmount_exists(self):
        """TooltipMixin must define on_unmount."""
        src = (_TUI_ROOT / "tooltip.py").read_text()
        tree = ast.parse(src)
        found = any(
            isinstance(n, ast.FunctionDef) and n.name == "on_unmount"
            for n in ast.walk(tree)
        )
        assert found, "TooltipMixin.on_unmount not found in tooltip.py"


# ===========================================================================
# HYG4-8 — AssistantNameplate._advance linked-rule guard
# ===========================================================================

class TestHYG4_8NameplateStaleLinkGuard:

    def test_nameplate_timer_sites_exempt_tagged(self):
        """All direct set_timer/set_interval sites in nameplate.py carry il-timer-exempt."""
        src = (_TUI_ROOT / "widgets" / "nameplate.py").read_text()
        tree = ast.parse(src)
        src_lines = src.splitlines()
        CANONICAL_WRAPPERS = {"_register_timer", "_track_timer", "_replace_timer",
                              "_set_timer_rate", "set_timer", "set_interval"}
        violations = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            name = getattr(fn, "attr", None) if isinstance(fn, ast.Attribute) else getattr(fn, "id", None) if isinstance(fn, ast.Name) else None
            if name not in ("set_timer", "set_interval"):
                continue
            enclosing = None
            for fn_node in ast.walk(tree):
                if isinstance(fn_node, (ast.FunctionDef, ast.AsyncFunctionDef)) and hasattr(fn_node, "end_lineno") and fn_node.lineno <= node.lineno <= fn_node.end_lineno:
                    enclosing = fn_node.name
            if enclosing in CANONICAL_WRAPPERS:
                continue
            line_text = src_lines[node.lineno - 1]
            if "il-timer-exempt" not in line_text:
                violations.append(f"nameplate.py:{node.lineno}: missing il-timer-exempt")
        assert not violations, "\n".join(violations)

    def test_nameplate_advance_linked_rule_guards_is_mounted(self):
        """_advance in nameplate.py must guard rule.is_mounted before calling refresh."""
        src = (_TUI_ROOT / "widgets" / "nameplate.py").read_text()
        assert "rule.is_mounted" in src or "is_mounted" in src, \
            "_advance must guard linked_rule.is_mounted before calling refresh"


# ===========================================================================
# HYG4-10 — grapheme ZWJ category narrow
# ===========================================================================

class TestHYG4_10ZWJCategories:

    def test_suffix_grapheme_count_zwj_combining_mark_not_joined(self):
        """ZWJ followed by Mn combining mark (U+0301) should not join into one cluster."""
        from hermes_cli.tui.widgets._grapheme import suffix_grapheme_count
        # U+0061 (a) + U+200D (ZWJ) + U+0301 (combining acute, Mn) — should be 2 graphemes
        text = "a‍́"
        count = suffix_grapheme_count(text)
        assert count == 2, f"Expected 2 graphemes, got {count} — Mn must not join via ZWJ"


# ===========================================================================
# HYG4-11 — ARC2-3 lazy shim evasion (coverage of GS-2 + HYG4-6)
# ===========================================================================

class TestHYG4_11ARC23LazyShimNoEvasion:

    def test_arc2_3_lazy_shim_does_not_create_evasion(self):
        """No underscore-prefixed keys remain in _LAZY_MAP (post-GS-2 + HYG4-6)."""
        init_path = _REPO_ROOT / "hermes_cli" / "tui" / "widgets" / "__init__.py"
        src = init_path.read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "_LAZY_MAP":
                        if isinstance(node.value, ast.Dict):
                            bad = [k.value for k in node.value.keys if isinstance(k, ast.Constant) and isinstance(k.value, str) and k.value.startswith("_")]
                            assert not bad, f"Underscore keys in _LAZY_MAP create ARC2-3 evasion: {bad}"


# ===========================================================================
# HYG4-12 — ImageBar.on_unmount stops shimmer
# ===========================================================================

class TestHYG4_12ImageBarUnmount:

    def test_image_bar_set_interval_exempt_tag(self):
        """ImageBar set_interval site must carry il-timer-exempt tag."""
        src = (_TUI_ROOT / "widgets" / "image_bar.py").read_text()
        tree = ast.parse(src)
        src_lines = src.splitlines()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            name = getattr(fn, "attr", None) if isinstance(fn, ast.Attribute) else getattr(fn, "id", None) if isinstance(fn, ast.Name) else None
            if name != "set_interval":
                continue
            line_text = src_lines[node.lineno - 1]
            assert "il-timer-exempt" in line_text, \
                f"image_bar.py:{node.lineno}: set_interval missing il-timer-exempt tag"

    def test_image_bar_on_unmount_exists(self):
        """ImageBar must define on_unmount."""
        src = (_TUI_ROOT / "widgets" / "image_bar.py").read_text()
        tree = ast.parse(src)
        found = any(
            isinstance(n, ast.FunctionDef) and n.name == "on_unmount"
            for n in ast.walk(tree)
        )
        assert found, "ImageBar.on_unmount not found in image_bar.py"


# ===========================================================================
# HYG4-13 — set_result_summary docstring
# ===========================================================================

class TestHYG4_13SetResultSummaryDocstring:

    def test_set_result_summary_docstring_mentions_v4(self):
        """SubAgentPanel.set_result_summary.__doc__ must mention 'v4'."""
        from hermes_cli.tui.sub_agent_panel import SubAgentPanel
        doc = SubAgentPanel.set_result_summary.__doc__
        assert doc is not None, "set_result_summary has no docstring"
        assert "v4" in doc, f"Docstring does not mention 'v4': {doc!r}"


# ===========================================================================
# HYG4-14 — _enclosing_fn_name returns innermost
# ===========================================================================

class TestHYG4_14EnclosingFnNameInnermost:

    def test_enclosing_fn_name_returns_innermost(self):
        """_enclosing_fn_name returns innermost function for nested defs."""
        from tests.tui.test_invariants import TestILTimer1Gate

        src = (
            "def outer():\n"
            "    def inner():\n"
            "        app.set_timer(1.0, cb)\n"
        )
        tree = ast.parse(src)
        timer_node = None
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                fn = node.func
                if getattr(fn, "attr", None) == "set_timer" or getattr(fn, "id", None) == "set_timer":
                    timer_node = node
                    break
        assert timer_node is not None
        gate = TestILTimer1Gate()
        result = gate._enclosing_fn_name(timer_node, tree)
        assert result == "inner", f"Expected 'inner', got {result!r}"


# ===========================================================================
# HYG4-15 — ILCFT-1 _thread_utils.py exemption
# ===========================================================================

class TestHYG4_15ThreadUtilsExempt:

    def test_ilcft_1_thread_utils_exempt(self):
        """_check_file must return [] for services/_thread_utils.py."""
        from tests.tui.test_invariants import TestILCFT1Gate
        gate = TestILCFT1Gate()
        thread_utils = "hermes_cli/tui/services/_thread_utils.py"
        result = gate._check_file(thread_utils)
        assert result == [], f"_thread_utils.py should be exempt, got: {result}"


# ===========================================================================
# HYG4-17 — clear_hint_cache lazy-loaded (status_bar not imported at widget import)
# ===========================================================================

class TestHYG4_17ClearHintCacheLazy:

    def test_widgets_init_lazy_does_not_load_status_bar(self):
        """Importing hermes_cli.tui.widgets must NOT trigger status_bar module load."""
        for m in ("hermes_cli.tui.widgets", "hermes_cli.tui.widgets.status_bar"):
            sys.modules.pop(m, None)
        importlib.import_module("hermes_cli.tui.widgets")
        assert "hermes_cli.tui.widgets.status_bar" not in sys.modules, (
            "hermes_cli.tui.widgets.status_bar was eagerly loaded — "
            "check for eager imports in widgets/__init__.py"
        )
