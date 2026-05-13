"""Tests for ARC-3 (anim engine registry) and ARC-11 (DensityTier top-level import)."""
from __future__ import annotations

import ast
import textwrap
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_TUI = Path(__file__).parent.parent.parent / "hermes_cli" / "tui"


def _ast_for(rel: str) -> ast.Module:
    src = (_TUI / rel).read_text(encoding="utf-8")
    return ast.parse(textwrap.dedent(src))


def _lazy_imports_from(tree: ast.Module, module_suffix: str) -> list[ast.ImportFrom]:
    """Return ImportFrom nodes inside FunctionDef/AsyncFunctionDef bodies."""
    results = []

    def _walk(node: ast.AST) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for stmt in ast.walk(child):
                    if isinstance(stmt, ast.ImportFrom) and stmt.module and stmt.module.endswith(module_suffix):
                        results.append(stmt)
            else:
                _walk(child)

    _walk(tree)
    return results


# ---------------------------------------------------------------------------
# TestEngineRegistry — ARC-3
# ---------------------------------------------------------------------------

class TestEngineRegistry:

    def test_engine_meta_importable(self) -> None:
        from hermes_cli.tui.anim_engines.registry import ENGINE_META
        assert isinstance(ENGINE_META, dict)
        assert "dna" in ENGINE_META
        assert ENGINE_META["dna"]["category"] == "Classic"

    def test_phase_categories_importable(self) -> None:
        from hermes_cli.tui.anim_engines.registry import PHASE_CATEGORIES
        assert isinstance(PHASE_CATEGORIES, dict)
        assert "thinking" in PHASE_CATEGORIES
        assert PHASE_CATEGORIES["thinking"] == ["Organic"]

    def test_drawbraille_aliases_registry(self) -> None:
        import hermes_cli.tui.drawbraille_overlay as overlay_mod
        import hermes_cli.tui.anim_engines.registry as registry_mod
        assert overlay_mod._ENGINE_META is registry_mod.ENGINE_META
        assert overlay_mod._PHASE_CATEGORIES is registry_mod.PHASE_CATEGORIES

    def test_orchestrator_no_lazy_overlay_import(self) -> None:
        tree = _ast_for("anim_orchestrator.py")

        def _collect_lazy(node: ast.AST) -> list[ast.ImportFrom]:
            found = []
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    for stmt in ast.walk(child):
                        if (isinstance(stmt, ast.ImportFrom)
                                and stmt.module == "hermes_cli.tui.drawbraille_overlay"):
                            found.append(stmt)
                else:
                    found.extend(_collect_lazy(child))
            return found

        lazy = _collect_lazy(tree)
        assert lazy == [], (
            f"Found {len(lazy)} lazy import(s) of drawbraille_overlay inside function bodies: "
            + ", ".join(f"line {n.lineno}" for n in lazy)
        )

    def test_engines_key_set_stable(self) -> None:
        from hermes_cli.tui.anim_engines import ENGINES
        from hermes_cli.tui.anim_engines.registry import ENGINE_META
        meta_keys = set(ENGINE_META.keys()) - {"sdf_morph"}
        engine_keys = set(ENGINES.keys())
        assert meta_keys == engine_keys, (
            f"Key mismatch — only in META: {meta_keys - engine_keys}, "
            f"only in ENGINES: {engine_keys - meta_keys}"
        )


# ---------------------------------------------------------------------------
# TestDensityTierImport — ARC-11
# ---------------------------------------------------------------------------

_ARC11_FILES = [
    "write_file_block.py",
    "tool_panel/_child.py",
    "execute_code_block.py",
    "tool_panel/_footer.py",
    "tool_panel/_completion.py",
    "tool_panel/_actions.py",
    "body_renderers/_grammar.py",
    "body_renderers/base.py",
    "body_renderers/__init__.py",
    "body_renderers/_frame.py",
    "tool_blocks/_header.py",
]


class TestDensityTierImport:

    def test_density_tier_top_level_in_all_owners(self) -> None:
        issues: list[str] = []
        for rel in _ARC11_FILES:
            tree = _ast_for(rel)

            # 1. No DensityTier import inside function bodies
            lazy = _lazy_imports_from(tree, "density")
            dt_lazy = [
                n for n in lazy
                if any(alias.name == "DensityTier" for alias in n.names)
            ]
            if dt_lazy:
                issues.append(
                    f"{rel}: DensityTier still lazy-imported at lines "
                    + ", ".join(str(n.lineno) for n in dt_lazy)
                )

            # 2. No DensityTier inside TYPE_CHECKING block
            for node in ast.walk(tree):
                if (isinstance(node, ast.If)
                        and isinstance(node.test, ast.Name)
                        and node.test.id == "TYPE_CHECKING"):
                    for stmt in ast.walk(node):
                        if (isinstance(stmt, ast.ImportFrom)
                                and stmt.module
                                and "density" in stmt.module
                                and any(a.name == "DensityTier" for a in stmt.names)):
                            issues.append(
                                f"{rel}: DensityTier inside TYPE_CHECKING block at line {stmt.lineno}"
                            )

        assert not issues, "Lazy DensityTier imports remain:\n" + "\n".join(issues)

    def test_density_tier_re_export_identity(self) -> None:
        from hermes_cli.tui.tool_panel.density import DensityTier as DT1
        from hermes_cli.tui.tool_panel.layout_resolver import DensityTier as DT2
        assert DT1 is DT2
