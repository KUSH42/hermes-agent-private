"""Gate-scope auto-discovery helper for ILTIMER-1, ILCFT-1, ILGUARD-1
and any future v4 invariant gate (GS-1, Spec 31 HYG4-2/3/4).

Single source of truth: walk hermes_cli/tui/**.py, filter by a predicate.
New gates MUST use _collect_scoped_files(predicate) instead of hand-curated
_OWNER_PATHS / _SCOPED_FILES / services_dir.glob(...) literals.
"""
from __future__ import annotations

import ast
from collections.abc import Callable
from pathlib import Path

_TUI_ROOT = Path(__file__).parent.parent.parent / "hermes_cli" / "tui"


def _has_set_timer_or_set_interval(tree: ast.Module) -> bool:
    """True iff tree contains a Call to set_timer or set_interval."""
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        attr_or_name = (
            getattr(fn, "attr", None) if isinstance(fn, ast.Attribute)
            else getattr(fn, "id", None) if isinstance(fn, ast.Name)
            else None
        )
        if attr_or_name in {"set_timer", "set_interval"}:
            return True
    return False


def _has_call_from_thread(tree: ast.Module) -> bool:
    """True iff tree contains an Attribute Call with attr == 'call_from_thread'."""
    return any(
        isinstance(n, ast.Call)
        and isinstance(n.func, ast.Attribute)
        and n.func.attr == "call_from_thread"
        for n in ast.walk(tree)
    )


def _has_timer_callbacks(tree: ast.Module) -> bool:
    """True iff tree passes a bound method (self._x) as callback to set_timer/set_interval/call_after_refresh/call_later."""
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        name = (
            getattr(fn, "attr", None) if isinstance(fn, ast.Attribute)
            else getattr(fn, "id", None) if isinstance(fn, ast.Name)
            else None
        )
        if name not in {"set_timer", "set_interval", "call_after_refresh", "call_later"}:
            continue
        # set_timer/set_interval: callback is 2nd positional arg (index 1)
        # call_after_refresh/call_later: callback is 1st positional arg (index 0)
        cb_index = 0 if name in {"call_after_refresh", "call_later"} else 1
        if len(node.args) <= cb_index:
            continue
        cb = node.args[cb_index]
        if (
            isinstance(cb, ast.Attribute)
            and isinstance(cb.value, ast.Name)
            and cb.value.id == "self"
        ):
            return True
        # HYG5-13: lambda callback with bound self.<method> capture
        if isinstance(cb, ast.Lambda):
            for ln in ast.walk(cb):
                if (
                    isinstance(ln, ast.Attribute)
                    and isinstance(ln.value, ast.Name)
                    and ln.value.id == "self"
                ):
                    return True
    return False


def _collect_scoped_files(
    predicate: Callable[[ast.Module], bool],
    *,
    root: Path | None = None,
) -> list[Path]:
    """Return sorted list of TUI .py files whose AST matches *predicate*.

    Args:
        predicate: receives the parsed ast.Module; return True to include.
        root: override TUI root (test isolation via tmp_path).

    Returns:
        Sorted list of Path objects (deterministic for snapshot tests).
    """
    root = root or _TUI_ROOT
    out: list[Path] = []
    for py in root.rglob("*.py"):
        if "__pycache__" in py.parts:
            continue
        try:
            tree = ast.parse(py.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        if predicate(tree):
            out.append(py)
    return sorted(out)
