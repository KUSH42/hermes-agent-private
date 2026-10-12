"""Tests for ARC2-1..20 architecture hygiene (Spec 14).

Each test validates a specific ARC2 item.
"""
from __future__ import annotations

import ast
import importlib
import textwrap
from pathlib import Path

import pytest

TUI_ROOT = Path(__file__).parent.parent.parent / "hermes_cli" / "tui"


# ---------------------------------------------------------------------------
# ARC2-1: plan_panel_stub importable + doesn't blow up silently
# ---------------------------------------------------------------------------

def test_plan_panel_stub_importable():
    """ARC2-1: plan_panel_stub.py exists and PlanPanelStub is a Widget subclass."""
    from hermes_cli.tui.widgets import plan_panel_stub
    assert hasattr(plan_panel_stub, "PlanPanelStub")
    from textual.widget import Widget
    assert issubclass(plan_panel_stub.PlanPanelStub, Widget)


def test_v2_layout_no_bare_except():
    """ARC2-1: app.py v2 layout try/except around plan_panel_stub import logs or re-raises.

    HYG3-20: replaced window-based substring search with AST traversal so that a
    bare ``except: pass`` handler adjacent to unrelated ``_log.`` calls cannot fool it.
    Verified by locally inserting ``except: pass`` and confirming this test fails.
    """
    src = (TUI_ROOT / "app.py").read_text()
    tree = ast.parse(src)
    found_try = False
    for node in ast.walk(tree):
        if not isinstance(node, ast.Try):
            continue
        # Only examine the Try that imports plan_panel_stub
        if not any(
            isinstance(s, ast.ImportFrom)
            and s.module is not None
            and "plan_panel_stub" in s.module
            for s in ast.walk(node)
        ):
            continue
        found_try = True
        for h in node.handlers:
            assert h.body, "bare except with no body"
            handler_mod = ast.Module(body=h.body, type_ignores=[])
            has_log = any(
                isinstance(call, ast.Call)
                and isinstance(call.func, ast.Attribute)
                and isinstance(call.func.value, ast.Name)
                and call.func.value.id == "_log"
                for call in ast.walk(handler_mod)
            )
            has_raise = any(
                isinstance(s, ast.Raise)
                for s in ast.walk(handler_mod)
            )
            assert has_log or has_raise, (
                f"v2 layout except handler at line {h.lineno} has neither _log call nor raise"
            )
    assert found_try, "No Try node containing plan_panel_stub import found in app.py"


# ---------------------------------------------------------------------------
# ARC2-2: _clear_thinking_reserve single definition
# ---------------------------------------------------------------------------

def test_clear_thinking_reserve_single_definition():
    """ARC2-2: output_panel owns _clear_thinking_reserve; widgets/__init__ has no local shadow.

    widgets no longer re-exports private names, so the owner module is the only valid import path.
    """
    from hermes_cli.tui.widgets import output_panel
    assert callable(output_panel._clear_thinking_reserve)

    # AST check: no FunctionDef named _clear_thinking_reserve in widgets/__init__.py
    src = (TUI_ROOT / "widgets" / "__init__.py").read_text()
    tree = ast.parse(src)
    func_names = [n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
    assert "_clear_thinking_reserve" not in func_names, (
        "Local FunctionDef _clear_thinking_reserve found in widgets/__init__.py — duplicate shadow"
    )


# ---------------------------------------------------------------------------
# ARC2-3: public cross-pkg names importable from owning package
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("module,name", [
    ("hermes_cli.tui.tool_blocks", "format_duration_v4"),
    ("hermes_cli.tui.tool_blocks", "DIFF_ARROW_RE"),
    ("hermes_cli.tui.tool_blocks", "DIFF_HEADER_RE"),
    ("hermes_cli.tui.tool_blocks", "StreamingToolBlock"),
    ("hermes_cli.tui.body_renderers", "SkinColors"),
    ("hermes_cli.tui.body_renderers", "BodyFrame"),
    ("hermes_cli.tui.body_renderers", "GLYPH_NO_DATA"),
    ("hermes_cli.tui.body_renderers", "GLYPH_ERROR"),
    ("hermes_cli.tui.body_renderers", "GLYPH_META_SEP"),
    ("hermes_cli.tui.body_renderers", "GLYPH_WARNING"),
    ("hermes_cli.tui.body_renderers", "glyph"),
    ("hermes_cli.tui.body_renderers", "build_rule"),
    ("hermes_cli.tui.body_renderers", "build_path_header"),
])
def test_all_public_names_resolved(module, name):
    """ARC2-3: each promoted name is importable from the owning package's public path."""
    mod = importlib.import_module(module)
    assert hasattr(mod, name), f"{module}.{name} not found"


# ---------------------------------------------------------------------------
# ARC2-4: overlays __all__ trimmed
# ---------------------------------------------------------------------------

def test_overlays_all_names_have_no_dead_cfg_exports():
    """ARC2-4: dead cfg helpers removed from overlays.__all__."""
    import hermes_cli.tui.overlays as ov
    dead = {"FIXTURE_CODE", "_cfg_set_nested", "_cfg_get_hermes_home",
            "_cfg_read_raw_config", "_cfg_save_config", "_SessionRow"}
    exported = set(ov.__all__)
    leaked = dead & exported
    assert not leaked, f"Dead names still in overlays.__all__: {leaked}"


def test_session_resumed_banner_public():
    """ARC2-4: SessionResumedBanner is exported as a public name."""
    from hermes_cli.tui.overlays import SessionResumedBanner
    from textual.widget import Widget
    assert issubclass(SessionResumedBanner, Widget)


# ---------------------------------------------------------------------------
# ARC2-5: tool_panel __all__ exact
# ---------------------------------------------------------------------------

def test_tool_panel_all_exact():
    """ARC2-5: tool_panel.__all__ is exactly the 6 public names."""
    import hermes_cli.tui.tool_panel as tp
    expected = {"ToolPanel", "FooterPane", "BodyPane", "ChildPanel", "DensityTier"}
    # TB3-9: DiffAffordance removed from __all__ (dead code deleted).
    assert set(tp.__all__) == expected, f"Got: {set(tp.__all__)}"


# ---------------------------------------------------------------------------
# ARC2-6: LifecycleService registered; app_hooks module as backward-compat
# ---------------------------------------------------------------------------

def test_lifecycle_service_registered():
    """ARC2-6: LifecycleService importable from services; holds AgentLifecycleHooks."""
    from hermes_cli.tui.services.lifecycle_hooks import LifecycleService, AgentLifecycleHooks
    from hermes_cli.tui.services.base import AppService
    assert issubclass(LifecycleService, AppService)
    # LifecycleService must have the lc_* methods that were in AppHooksService
    assert hasattr(LifecycleService, "lc_reset_turn_state")
    assert hasattr(LifecycleService, "lc_clear_spinner_label")


def test_app_hooks_backward_compat():
    """ARC2-6: AppHooksService is now an alias to LifecycleService."""
    from hermes_cli.tui.services import AppHooksService, LifecycleService
    assert AppHooksService is LifecycleService


# ---------------------------------------------------------------------------
# ARC2-7: child_panel shim deleted
# ---------------------------------------------------------------------------

def test_child_panel_shim_removed():
    """ARC2-7: child_panel.py no longer exists at top-level tui/."""
    child_panel_path = TUI_ROOT / "child_panel.py"
    assert not child_panel_path.exists(), "child_panel.py shim should be deleted"


def test_child_panel_importable_from_tool_panel():
    """ARC2-7: ChildPanel is still importable from tool_panel."""
    from hermes_cli.tui.tool_panel import ChildPanel
    from textual.widget import Widget
    assert issubclass(ChildPanel, Widget)


# ---------------------------------------------------------------------------
# ARC2-8: ImageBar in own module
# ---------------------------------------------------------------------------

def test_image_bar_in_own_module():
    """ARC2-8: ImageBar defined in widgets/image_bar.py, not inline in __init__."""
    image_bar_path = TUI_ROOT / "widgets" / "image_bar.py"
    assert image_bar_path.exists(), "widgets/image_bar.py must exist"
    # Verify it defines ImageBar
    src = image_bar_path.read_text()
    tree = ast.parse(src)
    class_names = [n.name for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
    assert "ImageBar" in class_names


def test_image_bar_not_inline_in_widgets_init():
    """ARC2-8: ImageBar class body NOT inline in widgets/__init__.py."""
    src = (TUI_ROOT / "widgets" / "__init__.py").read_text()
    tree = ast.parse(src)
    class_names = [n.name for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
    assert "ImageBar" not in class_names, (
        "ImageBar class should not be defined inline in widgets/__init__.py"
    )


def test_stream_effect_cfg_in_own_module():
    """ARC2-8: _stream_effect_cfg defined in widgets/_stream_effect.py."""
    se_path = TUI_ROOT / "widgets" / "_stream_effect.py"
    assert se_path.exists(), "widgets/_stream_effect.py must exist"


# ---------------------------------------------------------------------------
# ARC2-9 (superseded by L-TB-8): ResultKind.BINARY is part of the KIND axis
# ---------------------------------------------------------------------------

def test_result_kind_binary_present():
    """L-TB-8: docs/concept.md lists `binary` in the KIND axis, so ResultKind must define it."""
    from hermes_cli.tui.tool_payload import ResultKind
    assert ResultKind.BINARY.value == "binary"


def test_content_classifier_routes_binary():
    """L-TB-8: non-printable payloads must classify as BINARY so BinaryRenderer is chosen, not a text renderer."""
    src = (TUI_ROOT / "content_classifier.py").read_text()
    assert "ResultKind.BINARY" in src


# ---------------------------------------------------------------------------
# ARC2-10: types/skill_candidate.py deleted
# ---------------------------------------------------------------------------

def test_skill_candidate_module_deleted():
    """ARC2-10: types/skill_candidate.py no longer exists."""
    sc_path = TUI_ROOT / "types" / "skill_candidate.py"
    assert not sc_path.exists(), "types/skill_candidate.py should be deleted"


def test_skill_candidate_importable_from_types():
    """ARC2-10: SkillCandidate still importable from hermes_cli.tui.types."""
    from hermes_cli.tui.types import SkillCandidate
    assert hasattr(SkillCandidate, "from_skill_info")


# ---------------------------------------------------------------------------
# ARC2-11: no __import__ hack in _actions.py
# ---------------------------------------------------------------------------

def test_no_dunder_import_hack():
    """ARC2-11: _actions.py does not use __import__() for ResultKind."""
    src = (TUI_ROOT / "tool_panel" / "_actions.py").read_text()
    assert "__import__" not in src, "_actions.py must not use __import__() hack"


# ---------------------------------------------------------------------------
# ARC2-13: public aliases for renamed private functions
# ---------------------------------------------------------------------------

def test_public_strip_ansi_only():
    """ARC2-13/ARC2-16: ansi.py (canonical) exposes strip_ansi (public), not _strip_ansi."""
    from hermes_cli.tui.ansi import strip_ansi
    assert callable(strip_ansi)
    # The canonical function in ansi.py must be strip_ansi (public)
    src = (TUI_ROOT / "ansi.py").read_text()
    tree = ast.parse(src)
    func_names = [n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
    assert "strip_ansi" in func_names
    # _ansi.py shim must still export strip_ansi for backward compat
    from hermes_cli.tui._ansi import strip_ansi as _ansi_strip
    assert _ansi_strip is strip_ansi


def test_public_get_renderer():
    """ARC2-13: kitty_graphics.get_renderer is a public alias."""
    from hermes_cli.tui.kitty_graphics import get_renderer, _get_renderer
    assert callable(get_renderer)
    assert get_renderer is _get_renderer  # backward-compat alias


def test_public_format_elapsed_compact():
    """ARC2-13: widgets.utils exposes format_elapsed_compact (public alias)."""
    from hermes_cli.tui.widgets.utils import format_elapsed_compact, _format_elapsed_compact
    assert callable(format_elapsed_compact)
    assert format_elapsed_compact is _format_elapsed_compact


# ---------------------------------------------------------------------------
# ARC2-15: overlays._aliases import not in widgets/__init__.py
# ---------------------------------------------------------------------------

def test_overlays_aliases_not_direct_in_widgets_init():
    """ARC2-15: widgets/__init__.py does not have a `from overlays._aliases import` statement."""
    src = (TUI_ROOT / "widgets" / "__init__.py").read_text()
    # Parse and check: no ImportFrom node has module=overlays._aliases
    tree = ast.parse(src)
    direct_imports = [
        n for n in ast.walk(tree)
        if isinstance(n, ast.ImportFrom)
        and (n.module or "").endswith("overlays._aliases")
    ]
    assert not direct_imports, (
        "widgets/__init__.py must not directly import from overlays._aliases"
    )


# ---------------------------------------------------------------------------
# ARC2-18: shim files have # Retire when: comments
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("shim_path", [
    "widgets/plan_panel_stub.py",
    "widgets/context_panel_stub.py",
    "widgets/split_target_stub.py",
])
def test_shims_have_retirement_comment(shim_path):
    """ARC2-18: shim files have a # Retire when: comment in the first 3 lines."""
    path = TUI_ROOT / shim_path
    assert path.exists(), f"{shim_path} does not exist"
    lines = path.read_text().splitlines()[:5]
    assert any("Retire when" in line for line in lines), (
        f"{shim_path} missing '# Retire when:' comment in first 5 lines"
    )


# ---------------------------------------------------------------------------
# ARC2-19: headless_session.py has updated docstring
# ---------------------------------------------------------------------------

def test_headless_session_active():
    """ARC2-19: headless_session.py has a meaningful module docstring."""
    src = (TUI_ROOT / "headless_session.py").read_text()
    # Should not still say "Phase B stub" or be a one-liner
    assert len(src.split("\n")[0]) > 30 or '"""' in src[:200], "Module docstring too short"
    # Must mention its role
    assert "headless" in src.lower() or "HeadlessSession" in src[:500]


# ---------------------------------------------------------------------------
# ARC2-14: inline imports in app.py below threshold
# ---------------------------------------------------------------------------

# Ratchet: lower this when imports are promoted to module level; never raise it without a reason.
# Raised 59 -> 65 on 2026-10-11: the 6 added imports are lazy to avoid import cycles with services/.
_APP_INLINE_IMPORT_LIMIT = 65


def test_app_py_inline_imports_audited():
    """ARC2-14: inline 'from hermes_cli' imports in app.py function bodies stay at or below the ratchet."""
    import ast as _ast
    src = (TUI_ROOT / "app.py").read_text()
    tree = _ast.parse(src)
    count = 0
    for node in _ast.walk(tree):
        if isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef)):
            for child in _ast.walk(node):
                if isinstance(child, _ast.ImportFrom):
                    if (child.module or "").startswith("hermes_cli"):
                        count += 1
    assert count <= _APP_INLINE_IMPORT_LIMIT, (
        f"ARC2-14: {count} inline 'from hermes_cli' imports found inside function "
        f"bodies in app.py (limit: {_APP_INLINE_IMPORT_LIMIT}). Promote documented ones to module level."
    )


# ---------------------------------------------------------------------------
# ARC2-16: underscore-prefixed module files renamed
# ---------------------------------------------------------------------------

def test_underscore_module_filenames_renamed():
    """ARC2-16: _ansi/_app_constants/_app_utils are shims; unprefixed names are canonical."""
    import importlib

    # New canonical names must be importable
    for mod in ("hermes_cli.tui.ansi", "hermes_cli.tui.app_constants", "hermes_cli.tui.app_utils"):
        m = importlib.import_module(mod)
        assert m is not None, f"{mod} not importable"

    # Canonical modules must expose the expected public symbols
    import hermes_cli.tui.ansi as ansi_mod
    assert hasattr(ansi_mod, "strip_ansi")
    assert hasattr(ansi_mod, "_ANSI_RE")

    import hermes_cli.tui.app_constants as ac_mod
    assert hasattr(ac_mod, "KNOWN_SLASH_COMMANDS")
    assert hasattr(ac_mod, "get_known_skills")

    import hermes_cli.tui.app_utils as au_mod
    assert hasattr(au_mod, "_log_lag")
    # _CPYTHON_FAST_PATH was removed (see test_aud2_st_streaming_tools); the module must stay free of it
    assert not hasattr(au_mod, "_CPYTHON_FAST_PATH")

    # _ansi shim still present — re-exports from canonical ansi module
    import hermes_cli.tui._ansi as _ansi_mod
    assert _ansi_mod.strip_ansi is ansi_mod.strip_ansi

    # _ansi.py shim must contain the "Retire when" comment
    src = (TUI_ROOT / "_ansi.py").read_text()
    assert "Retire when" in src, "_ansi.py shim missing 'Retire when' comment"

    # _app_constants and _app_utils shims have been retired (A-8)
    assert not (TUI_ROOT / "_app_constants.py").exists(), "_app_constants.py shim should be deleted"
    assert not (TUI_ROOT / "_app_utils.py").exists(), "_app_utils.py shim should be deleted"
    assert not (TUI_ROOT / "_env.py").exists(), "_env.py shim should be deleted"


# ---------------------------------------------------------------------------
# ARC2-17: no private names in __all__ exports
# ---------------------------------------------------------------------------

def test_no_private_names_in_all_exports():
    """ARC2-17: __all__ in widgets/overlays/tool_panel has no underscore-prefixed names."""
    import hermes_cli.tui.widgets as widgets_mod
    import hermes_cli.tui.overlays as overlays_mod
    import hermes_cli.tui.tool_panel as tool_panel_mod

    for mod_name, mod in [
        ("widgets", widgets_mod),
        ("overlays", overlays_mod),
        ("tool_panel", tool_panel_mod),
    ]:
        _REQUIRED_ALL_PACKAGES = {"widgets", "overlays", "tool_panel"}
        if not hasattr(mod, "__all__"):
            if mod_name in _REQUIRED_ALL_PACKAGES:
                pytest.fail(
                    f"ARC2-17: {mod_name}.__all__ is required but missing. "
                    f"Add a top-level __all__ listing only public names."
                )
            continue
        bad = [n for n in mod.__all__ if n.startswith("_")]
        assert not bad, (
            f"ARC2-17: {mod_name}.__all__ contains private names: {bad!r}. "
            "Remove or rename them."
        )


def test_underscore_shims_retire_date_in_future():
    """HYG5-8 / HYG4-16: underscore shims with il-retired-shim header must have a future retire date."""
    import re
    import datetime
    from pathlib import Path
    TUI_ROOT = Path(__file__).parent.parent.parent / "hermes_cli" / "tui"
    shim_pattern = re.compile(r"Retire when:\s*(\d{4}-\d{2}-\d{2})")
    retired_marker = re.compile(r"il-retired-shim")
    today = datetime.date.today()
    overdue = []
    missing_date = []
    for shim in TUI_ROOT.glob("_*.py"):
        src = shim.read_text(encoding="utf-8")
        # HYG5-8: if file declares itself a retired shim, it must have a retire date
        header = "\n".join(src.splitlines()[:10])
        if retired_marker.search(header):
            m = shim_pattern.search(src)
            if not m:
                missing_date.append(f"{shim.name}: il-retired-shim header but no 'Retire when: YYYY-MM-DD' line")
                continue
            retire = datetime.date.fromisoformat(m.group(1))
            if retire < today:
                overdue.append(f"{shim.name}: retire date {retire} has passed — retire it or extend the date")
        else:
            # Existing HYG4-16 check: if no retired-shim marker, still check if there's a retire date
            m = shim_pattern.search(src)
            if m:
                retire = datetime.date.fromisoformat(m.group(1))
                if retire < today:
                    overdue.append(f"{shim.name}: retire date {retire} has passed — retire it or extend the date")
    failures = missing_date + overdue
    assert not failures, "\n".join(failures)
