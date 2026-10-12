"""ILBIND-1: Every BINDINGS action on a DOMNode widget must resolve to a callable
`action_<name>` method in the DOM-visible MRO (i.e. on a DOMNode subclass in the MRO).

Exemptions:
- Classes with a `# il-bind-1-exempt: <reason>` comment adjacent to BINDINGS
- ChildPanel (inherits ToolPanel BINDINGS; same resolution path)

Background: TB3-3 was a class of bug — StreamingToolBlock declared `t`/`T` bindings
with no `action_cycle_kind` / `action_kind_revert` on the class. The TB3-3 fix adds
those methods. This gate ensures the class of bug cannot recur.
"""

from __future__ import annotations

import ast
import importlib
import inspect
import pkgutil
import textwrap
from pathlib import Path
from typing import Iterator


_TUI_ROOT = Path(__file__).parent.parent.parent / "hermes_cli" / "tui"

# Classes that intentionally forward bindings to parent without defining action_* locally.
# Format: "module.ClassName"
_BIND_EXEMPTIONS: frozenset[str] = frozenset({
    # ChildPanel inherits ToolPanel BINDINGS; ToolPanel defines all action_* methods.
    "hermes_cli.tui.tool_panel._child.ChildPanel",
})


def _iter_tui_modules() -> Iterator[str]:
    """Yield fully-qualified module names under hermes_cli.tui."""
    for finder, name, ispkg in pkgutil.walk_packages(
        [str(_TUI_ROOT)], prefix="hermes_cli.tui."
    ):
        yield name


def _has_inline_exemption(cls: type) -> bool:
    """Return True if the class source has `# il-bind-1-exempt` near BINDINGS."""
    try:
        src = textwrap.dedent(inspect.getsource(cls))
        tree = ast.parse(src)
    except Exception:
        return False
    # Look for a comment-string assignment or inline comment adjacent to BINDINGS.
    # Simple heuristic: check the raw source for the marker.
    return "il-bind-1-exempt" in src


def _dom_node_base_classes(cls: type) -> list[type]:
    """Return the subset of cls's MRO that are DOMNode subclasses."""
    try:
        from textual.dom import DOMNode
    except ImportError:
        return []
    return [c for c in cls.__mro__ if c is not object and issubclass(c, DOMNode)]


def _resolves_via_mro(cls: type, method_name: str) -> bool:
    """Return True if method_name is callable on cls (full Python MRO search).

    Textual dispatches actions via normal attribute lookup — mixin classes
    (not DOMNode subclasses) that define action_* methods are perfectly valid.
    We therefore search the full MRO, not just DOMNode-derived classes.
    """
    for c in cls.__mro__:
        if c is object:
            continue
        if method_name in c.__dict__:
            return True
    return False


def _parse_action_name(raw: str) -> str | None:
    """Return the bare action name from a raw BINDINGS action string, or None to skip.

    Handles:
    - Namespace-qualified actions: ``app.focus_next`` → skip (resolved on app/screen, not cls)
    - Parameterised actions: ``goto_tab('model')`` → ``goto_tab``
    - Plain actions: ``copy_body`` → ``copy_body``
    """
    # Strip parameters: "goto_tab('model')" → "goto_tab"
    paren = raw.find("(")
    if paren != -1:
        raw = raw[:paren]
    raw = raw.strip()

    # Namespace-qualified (e.g. "app.focus_next", "screen.copy_text") — the
    # action is dispatched to a different node; skip resolution on this class.
    if "." in raw:
        return None

    return raw if raw else None


def _all_widget_classes() -> Iterator[type]:
    """Yield all classes in hermes_cli.tui that are DOMNode subclasses."""
    try:
        from textual.dom import DOMNode
    except ImportError:
        return

    for mod_name in _iter_tui_modules():
        try:
            mod = importlib.import_module(mod_name)
        except Exception:
            continue
        for attr_name in dir(mod):
            try:
                obj = getattr(mod, attr_name)
            except Exception:
                continue
            if (
                isinstance(obj, type)
                and issubclass(obj, DOMNode)
                and obj.__module__ == mod_name  # defined here, not just re-exported
            ):
                yield obj


def test_il_bind_1_every_binding_has_action() -> None:
    """ILBIND-1: every BINDINGS action resolves to action_<name> via Python MRO."""
    failures: list[str] = []

    for cls in _all_widget_classes():
        fqn = f"{cls.__module__}.{cls.__name__}"
        if fqn in _BIND_EXEMPTIONS:
            continue
        if _has_inline_exemption(cls):
            continue

        bindings = getattr(cls, "BINDINGS", None) or []
        for b in bindings:
            # Textual Binding: positional (key, action, description) or keyword.
            try:
                if hasattr(b, "action"):
                    action = b.action
                elif isinstance(b, (list, tuple)) and len(b) >= 2:
                    action = b[1]
                else:
                    continue
            except Exception:
                continue

            bare = _parse_action_name(action)
            if bare is None:
                # Namespace-qualified — dispatches to another node, not cls.
                continue
            method_name = f"action_{bare}"
            if not _resolves_via_mro(cls, method_name):
                failures.append(
                    f"{fqn}: BINDINGS({action!r}) → no {method_name} in MRO"
                )

    assert not failures, (
        f"ILBIND-1: {len(failures)} binding(s) with unresolvable action:\n"
        + "\n".join(f"  {f}" for f in failures)
    )
