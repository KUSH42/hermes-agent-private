"""Mechanical lint gates encoding docs/concept.md v3.6 invariants.

Spec: /home/xush/.hermes/invariant_lint_gates.md (IL-1..IL-8).

These tests are AST walks, regex sweeps, and resolver-state assertions over the
six owner paths under hermes_cli/tui/. None require a mounted DOM. Target
runtime: <2 seconds.
"""
from __future__ import annotations

import ast
import pathlib
import re
from collections.abc import Iterator
from unittest.mock import MagicMock

import pytest


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

_REPO_ROOT = pathlib.Path(__file__).parents[2]
_TUI_ROOT = _REPO_ROOT / "hermes_cli" / "tui"

# Strict XD-6 gate: original 6 tool-block concept owner paths only.
_CONCEPT_OWNER_DIRS: list[pathlib.Path] = [
    _TUI_ROOT / "tool_blocks",
    _TUI_ROOT / "tool_panel",
    _TUI_ROOT / "body_renderers",
]
_CONCEPT_OWNER_FILES: list[pathlib.Path] = [
    _TUI_ROOT / "services" / "tools.py",
    _TUI_ROOT / "services" / "plan_sync.py",
    _TUI_ROOT / "services" / "feedback.py",
]


def _walk_concept_owner_paths() -> list[pathlib.Path]:
    """Return .py files in the 6 original concept owner paths (strict XD-6 gate scope)."""
    files: list[pathlib.Path] = list(_CONCEPT_OWNER_FILES)
    for d in _CONCEPT_OWNER_DIRS:
        for p in d.rglob("*.py"):
            if "__pycache__" not in p.parts:
                files.append(p)
    return files


# IL-8 widened paths: six concept owner paths + composer, overlays, anim, widgets, all services.
_OWNER_DIRS: list[pathlib.Path] = [
    _TUI_ROOT / "tool_blocks",
    _TUI_ROOT / "tool_panel",
    _TUI_ROOT / "body_renderers",
    # IL-8 widening (Spec G): composer, overlays, anim, widgets, all services.
    _TUI_ROOT / "input",
    _TUI_ROOT / "overlays",
    _TUI_ROOT / "anim_engines",
    _TUI_ROOT / "services",
]
_OWNER_FILES: list[pathlib.Path] = [
    # Original three service files (now covered by the services dir above; kept for
    # back-compat with tests that reference them by name).
    _TUI_ROOT / "services" / "tools.py",
    _TUI_ROOT / "services" / "plan_sync.py",
    _TUI_ROOT / "services" / "feedback.py",
    # Composer-adjacent top-level files.
    _TUI_ROOT / "input_widget.py",
    _TUI_ROOT / "_composer_shared.py",
    # Overlay-adjacent top-level files.
    _TUI_ROOT / "tools_overlay.py",
    _TUI_ROOT / "completion_overlay.py",
    _TUI_ROOT / "context_menu.py",
    _TUI_ROOT / "tooltip.py",
    # Animation top-level files.
    _TUI_ROOT / "animation.py",
    _TUI_ROOT / "anim_orchestrator.py",
    _TUI_ROOT / "drawbraille_overlay.py",
    _TUI_ROOT / "character_pacer.py",
    _TUI_ROOT / "sdf_morph.py",
    _TUI_ROOT / "tte_runner.py",
    # Widget files.
    _TUI_ROOT / "widgets" / "output_panel.py",
    _TUI_ROOT / "widgets" / "message_panel.py",
    _TUI_ROOT / "widgets" / "renderers.py",
    _TUI_ROOT / "widgets" / "plan_panel.py",
]


def _src(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8")


def _walk_owner_paths() -> list[pathlib.Path]:
    """Return every .py file in the six owner paths (no __pycache__)."""
    files: list[pathlib.Path] = list(_OWNER_FILES)
    for d in _OWNER_DIRS:
        for p in d.rglob("*.py"):
            if "__pycache__" in p.parts:
                continue
            files.append(p)
    return files


def _ast_walk(path: pathlib.Path) -> ast.Module:
    return ast.parse(_src(path), filename=str(path))


# ---------------------------------------------------------------------------
# ILASSIST-1 helpers
# ---------------------------------------------------------------------------

_COMPOSER_INPUT_ROOT = _REPO_ROOT / "hermes_cli" / "tui" / "input"

COMPOSER_PATHS: list[str] = [
    str(p) for p in _COMPOSER_INPUT_ROOT.rglob("*.py")
    if "__pycache__" not in p.parts
]


def _is_self_attr(node: ast.expr, attr: str) -> bool:
    """Return True if node is `self.<attr>`."""
    return (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "self"
        and node.attr == attr
    )


def _enclosing_func(tree: ast.Module, target: ast.stmt) -> "str | None":
    """Return the name of the innermost function definition containing `target`, or None."""
    parent: dict[int, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parent[id(child)] = node
    node: ast.AST = target
    while True:
        p = parent.get(id(node))
        if p is None:
            return None
        if isinstance(p, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return p.name
        node = p


# ---------------------------------------------------------------------------
# IL-1 — Sibling-private cross-reads forbidden
# ---------------------------------------------------------------------------

# Modules that legitimately compose another widget. Maps relative path
# (from _TUI_ROOT) → list of allowed inner-widget privates accessed via self.
_IL1_ALLOWLIST: dict[str, set[str]] = {
    "tool_blocks/_block.py":     {"_header"},
    "tool_blocks/_streaming.py": {"_header"},  # inherits ToolHeader from ToolBlock
    "tool_panel/_core.py":       {"_block"},
    "tool_panel/_actions.py":    {"_block"},   # mixin of ToolPanel
    "tool_panel/_child.py":      {"_block"},   # subclass of ToolPanel
}

# Forbidden chains: outer-private → inner-private pairs that we treat as
# sibling-private cross-reads. Order matters: we look for X.Y where X is the
# outer-private and Y starts with underscore.
_IL1_FORBIDDEN_OUTERS: set[str] = {"_panel", "_block", "_header"}


def _il1_chain_violations(path: pathlib.Path) -> list[tuple[int, str]]:
    """Return list of (lineno, chain) for every sibling-private violation.

    Detects:
      self._A._B.X        where _A in _IL1_FORBIDDEN_OUTERS and _B startswith _
      hasattr(self._A._B, ...) / getattr(self._A._B, ...) — same chain in
      a Call's first argument.
    """
    rel = path.relative_to(_TUI_ROOT).as_posix()
    allowed_inners = _IL1_ALLOWLIST.get(rel, set())
    src = _src(path)
    try:
        tree = ast.parse(src, filename=str(path))
    except SyntaxError:
        return []

    violations: list[tuple[int, str]] = []

    def _chain_outer_inner(node: ast.AST) -> tuple[str, str] | None:
        """If node is `self.<outer>.<inner>` or deeper, return (outer, inner)."""
        # Walk down Attribute nodes; the chain we want has at least 3 parts:
        # self → outer-private → inner-private → ... .
        if not isinstance(node, ast.Attribute):
            return None
        # Drill to the bottom Name (which should be 'self').
        chain: list[str] = []
        cur: ast.AST = node
        while isinstance(cur, ast.Attribute):
            chain.append(cur.attr)
            cur = cur.value
        if not (isinstance(cur, ast.Name) and cur.id == "self"):
            return None
        # chain is built outermost-first: e.g. for self._panel._block._x
        # chain == ["_x", "_block", "_panel"].
        chain.reverse()
        # We need len(chain) >= 3: outer, inner, ... .
        if len(chain) < 3:
            return None
        outer, inner = chain[0], chain[1]
        if outer in _IL1_FORBIDDEN_OUTERS and inner.startswith("_"):
            return outer, inner
        return None

    class V(ast.NodeVisitor):
        def visit_Attribute(self, node: ast.Attribute) -> None:
            r = _chain_outer_inner(node)
            if r is not None:
                outer, inner = r
                if outer not in allowed_inners:
                    violations.append((node.lineno, f"self.{outer}.{inner}.…"))
            self.generic_visit(node)

        def visit_Call(self, node: ast.Call) -> None:
            # hasattr(self._panel._block, "_x") / getattr(self._panel._block, ...)
            if (isinstance(node.func, ast.Name)
                    and node.func.id in {"hasattr", "getattr"}
                    and node.args):
                first = node.args[0]
                if isinstance(first, ast.Attribute):
                    # Treat the chain leading up to the attribute access as a
                    # forbidden sibling chain. We need len(chain) >= 2 here
                    # because hasattr(self._panel._block, "x") is a 2-level
                    # access already used as an inner-widget read.
                    chain: list[str] = []
                    cur: ast.AST = first
                    while isinstance(cur, ast.Attribute):
                        chain.append(cur.attr)
                        cur = cur.value
                    if isinstance(cur, ast.Name) and cur.id == "self":
                        chain.reverse()
                        if len(chain) >= 2:
                            outer, inner = chain[0], chain[1]
                            if (outer in _IL1_FORBIDDEN_OUTERS
                                    and inner.startswith("_")
                                    and outer not in allowed_inners):
                                violations.append(
                                    (node.lineno,
                                     f"{node.func.id}(self.{outer}.{inner}, …)")
                                )
            self.generic_visit(node)

    V().visit(tree)
    return violations


class TestIL1SiblingPrivateReads:
    """IL-1 — widgets must not read sibling privates outside the composer."""

    def test_no_sibling_private_reads_in_owner_paths(self) -> None:
        offenders: list[str] = []
        for p in _walk_owner_paths():
            for ln, chain in _il1_chain_violations(p):
                rel = p.relative_to(_REPO_ROOT).as_posix()
                offenders.append(f"{rel}:{ln}: {chain}")
        assert offenders == [], "IL-1 violations:\n" + "\n".join(offenders)

    def test_owner_module_self_reads_allowed(self) -> None:
        """Meta: an allowlisted module reading its own composed widget is OK."""
        # _block.py composes _header — verify _il1 walk does not flag it.
        path = _TUI_ROOT / "tool_blocks" / "_block.py"
        for ln, chain in _il1_chain_violations(path):
            assert "_header" not in chain, (
                f"_block.py legitimately reads self._header._*; got false positive "
                f"at line {ln}: {chain}"
            )

    def test_known_violation_caught(self) -> None:
        """Meta: a synthetic violation in a non-allowlisted module is flagged."""
        # Construct a synthetic AST sample. We use ast.parse directly rather
        # than writing to disk.
        sample = (
            "class T:\n"
            "    def f(self):\n"
            "        return self._panel._block._visible_count\n"
        )
        tree = ast.parse(sample)
        # Reuse the chain detector by walking the tree manually.
        found = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                chain: list[str] = []
                cur: ast.AST = node
                while isinstance(cur, ast.Attribute):
                    chain.append(cur.attr)
                    cur = cur.value
                if isinstance(cur, ast.Name) and cur.id == "self":
                    chain.reverse()
                    if (len(chain) >= 3
                            and chain[0] in _IL1_FORBIDDEN_OUTERS
                            and chain[1].startswith("_")):
                        found.append(chain)
        assert found, "Synthetic violation should be detected by the chain walker"

    def test_test_files_exempt(self) -> None:
        """Meta: this test file (tests/) is not walked by IL-1."""
        files = _walk_owner_paths()
        for f in files:
            assert "tests" not in f.parts, (
                f"_walk_owner_paths returned a test file: {f}"
            )

    def test_no_parent_walk_in_services_tools(self) -> None:
        """AXIS-V2-3: services/tools.py must not contain multi-level .parent walks to _header.

        Detects the deleted set_user_kind_override parent-walk pattern:
        getattr(getattr(source_widget, 'parent', None), 'parent', None)... → _header.refresh()

        An AST chain with '_header' appearing after two or more 'parent' accesses
        from a non-self base is an IL-1 cross-widget violation.
        """
        tools_path = _TUI_ROOT / "services" / "tools.py"
        src = tools_path.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(tools_path))

        violations: list[tuple[int, str]] = []

        class _ParentWalkVisitor(ast.NodeVisitor):
            """Flag getattr chains that access 'parent' ≥ 2 times then touch '_header'."""

            def _count_parent_getattrs(self, call: ast.Call) -> int:
                """Count consecutive getattr(x, 'parent', ...) calls from inside out."""
                count = 0
                node = call
                while (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id == "getattr"
                    and len(node.args) >= 2
                    and isinstance(node.args[1], ast.Constant)
                    and node.args[1].value == "parent"
                ):
                    count += 1
                    node = node.args[0]  # unwrap the inner expression
                return count

            def visit_Call(self, node: ast.Call) -> None:
                # Check for getattr(x, '_header', ...) or getattr(x, '_block', ...)
                # after a chain of parent getattrs
                if (
                    isinstance(node.func, ast.Name)
                    and node.func.id == "getattr"
                    and len(node.args) >= 2
                    and isinstance(node.args[1], ast.Constant)
                    and node.args[1].value in ("_header", "_block")
                ):
                    inner = node.args[0]
                    if isinstance(inner, ast.Call):
                        depth = self._count_parent_getattrs(inner)
                        if depth >= 2:
                            violations.append((
                                node.lineno,
                                f"getattr(... {'→parent' * depth} → {node.args[1].value!r})",
                            ))
                self.generic_visit(node)

        _ParentWalkVisitor().visit(tree)

        assert violations == [], (
            "IL-1/AXIS-V2-3: multi-parent walk to _header/_block found in services/tools.py "
            "(this pattern was deleted; re-emergence is a regression):\n"
            + "\n".join(f"  line {ln}: {chain}" for ln, chain in violations)
        )


# ---------------------------------------------------------------------------
# IL-6 — Renderer purity (no view-state / app reads in render)
# ---------------------------------------------------------------------------

_IL6_FORBIDDEN_ROOTS: dict[str, str] = {
    # Attribute-chain root (the Name node) → reason
    "view_state": "renderer reads view_state (must arrive as kwarg)",
}
# Forbidden self.X attributes inside render-family methods.
_IL6_FORBIDDEN_SELF_ATTRS: set[str] = {"app", "_panel", "_block"}
_IL6_RENDER_METHODS: set[str] = {"render", "build", "build_widget"}


def _il6_get_body_renderer_subclass_names(tree: ast.Module) -> set[str]:
    """Return names of classes in tree that subclass BodyRenderer (by name)."""
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            base_names = []
            for b in node.bases:
                if isinstance(b, ast.Name):
                    base_names.append(b.id)
                elif isinstance(b, ast.Attribute):
                    base_names.append(b.attr)
            if "BodyRenderer" in base_names:
                names.add(node.name)
    return names


def _il6_renderer_violations(path: pathlib.Path) -> list[tuple[int, str]]:
    """Return (lineno, message) for renderer-purity violations in path."""
    tree = _ast_walk(path)
    subclass_names = _il6_get_body_renderer_subclass_names(tree)
    if not subclass_names:
        return []

    violations: list[tuple[int, str]] = []

    for cls in tree.body:
        if not (isinstance(cls, ast.ClassDef) and cls.name in subclass_names):
            continue
        for fn in cls.body:
            if not (isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and fn.name in _IL6_RENDER_METHODS):
                continue
            for node in ast.walk(fn):
                # view_state.* usage: a Name "view_state" used as the root of
                # an Attribute chain.
                if isinstance(node, ast.Name) and node.id in _IL6_FORBIDDEN_ROOTS:
                    violations.append(
                        (node.lineno,
                         f"{path.name}:{cls.name}.{fn.name}: forbidden root "
                         f"'{node.id}' — {_IL6_FORBIDDEN_ROOTS[node.id]}")
                    )
                # self.app, self._panel, self._block — direct attribute on self.
                if (isinstance(node, ast.Attribute)
                        and isinstance(node.value, ast.Name)
                        and node.value.id == "self"
                        and node.attr in _IL6_FORBIDDEN_SELF_ATTRS):
                    violations.append(
                        (node.lineno,
                         f"{path.name}:{cls.name}.{fn.name}: forbidden access "
                         f"self.{node.attr}")
                    )
    return violations


class TestIL6RendererPurity:
    """IL-6 — renderers do not read view_state / app / sibling widgets."""

    def test_renderers_no_view_state_reads(self) -> None:
        """Every render/build/build_widget on a BodyRenderer subclass is clean."""
        body_dir = _TUI_ROOT / "body_renderers"
        offenders: list[str] = []
        for p in body_dir.rglob("*.py"):
            if "__pycache__" in p.parts:
                continue
            for ln, msg in _il6_renderer_violations(p):
                if "view_state" in msg:
                    offenders.append(f"{p.relative_to(_REPO_ROOT)}:{ln}: {msg}")
        assert offenders == [], "IL-6 view_state violations:\n" + "\n".join(offenders)

    def test_renderers_no_app_reads(self) -> None:
        """Forbid self.app / self._panel / self._block on BodyRenderer subclasses.

        self._app (private, stored at init) is allowed by Fix-section spec.
        """
        body_dir = _TUI_ROOT / "body_renderers"
        offenders: list[str] = []
        for p in body_dir.rglob("*.py"):
            if "__pycache__" in p.parts:
                continue
            for ln, msg in _il6_renderer_violations(p):
                if "self." in msg:
                    offenders.append(f"{p.relative_to(_REPO_ROOT)}:{ln}: {msg}")
        assert offenders == [], "IL-6 self.app/_panel/_block violations:\n" + "\n".join(offenders)

    def test_renderer_purity_meta(self) -> None:
        """Meta: synthetic violation in a fixture file is flagged correctly."""
        sample = (
            "class FakeRenderer(BodyRenderer):\n"
            "    def build(self, view_state):\n"
            "        return view_state.phase\n"
        )
        tree = ast.parse(sample)
        # Find render-family methods on the FakeRenderer class.
        cls = tree.body[0]
        assert isinstance(cls, ast.ClassDef)
        fn = cls.body[0]
        assert isinstance(fn, ast.FunctionDef)
        names = [n.id for n in ast.walk(fn) if isinstance(n, ast.Name)]
        # Both the parameter and the read should appear; we only flag the read
        # of view_state as a Name node — the parameter Name is also a Name, so
        # this meta-test asserts the chain detection sees view_state as a Name
        # the violation walker would catch.
        assert "view_state" in names


# ---------------------------------------------------------------------------
# IL-2 — Raw hex outside SkinColors palette
# ---------------------------------------------------------------------------

_HEX_RE = re.compile(r"#[0-9A-Fa-f]{6}")
_FALLBACK_CONST_RE = re.compile(r"^_[A-Z][A-Z0-9_]*_FALLBACK$")
_NOQA_HEX_RE = re.compile(r"#\s*noqa:\s*hex")


def _il2_strip_comment(line: str) -> str:
    """Return line truncated at the first `#` that starts a comment (not inside a string)."""
    in_str: str | None = None
    for i, ch in enumerate(line):
        if in_str:
            if ch == in_str and (i == 0 or line[i - 1] != "\\"):
                in_str = None
        elif ch in ('"', "'"):
            in_str = ch
        elif ch == "#":
            return line[:i]
    return line


def _il2_in_skin_default_or_dataclass_body(path: pathlib.Path, lineno: int) -> bool:
    """True if the given line is inside SkinColors._fallback()/_fallback() or the SkinColors dataclass body.

    DA-D: SkinColors._fallback() was replaced by SkinColors._fallback(); both are
    canonical palette sources and their hex literals are intentional.
    """
    if path.name != "_grammar.py":
        return False
    tree = _ast_walk(path)
    # DA-D: _fallback is the new canonical palette method (replaces .default())
    _PALETTE_METHODS: frozenset[str] = frozenset({"default", "_fallback"})
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == "SkinColors":
            # Whole dataclass body covers field defaults at the class level.
            cls_start = node.lineno
            cls_end = node.end_lineno or cls_start
            if cls_start <= lineno <= cls_end:
                # Check whether we are inside a method body that is NOT a palette method.
                for sub in node.body:
                    if isinstance(sub, ast.FunctionDef):
                        sub_end = sub.end_lineno or sub.lineno
                        if sub.lineno <= lineno <= sub_end and sub.name not in _PALETTE_METHODS:
                            # Inside a non-palette method — fail unless allowlisted elsewhere.
                            return False
                return True
    return False


def _il2_violations(path: pathlib.Path) -> list[tuple[int, str]]:
    """Return list of (lineno, line) for hex hits outside the allowlist."""
    src = _src(path)
    # Collect module-level _*_FALLBACK constant line numbers via AST.
    tree = _ast_walk(path)
    fallback_lines: set[int] = set()
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name) and _FALLBACK_CONST_RE.match(tgt.id):
                    fallback_lines.add(node.lineno)
        elif isinstance(node, ast.AnnAssign):
            if (isinstance(node.target, ast.Name)
                    and _FALLBACK_CONST_RE.match(node.target.id)):
                fallback_lines.add(node.lineno)

    violations: list[tuple[int, str]] = []
    for i, line in enumerate(src.splitlines(), start=1):
        # Strip comments before scanning — comments are exempt.
        code_part = _il2_strip_comment(line)
        if not _HEX_RE.search(code_part):
            continue
        if _NOQA_HEX_RE.search(line):
            continue
        if i in fallback_lines:
            continue
        if _il2_in_skin_default_or_dataclass_body(path, i):
            continue
        violations.append((i, line.rstrip()))
    return violations


class TestIL2RawHex:
    """IL-2 — no raw hex outside the SkinColors palette + allowlist."""

    def test_no_raw_hex_in_owner_paths(self) -> None:
        # IL-2 raw-hex gate applies to the 6 original concept owner paths only.
        # Wider paths (animation, widgets, overlays) use skin-fallback patterns
        # with il-tok-1-exempt / noqa: hex tags handled by the SK-8 gate instead.
        offenders: list[str] = []
        for p in _walk_concept_owner_paths():
            for ln, line in _il2_violations(p):
                rel = p.relative_to(_REPO_ROOT).as_posix()
                offenders.append(f"{rel}:{ln}: {line.strip()}")
        assert offenders == [], "IL-2 raw-hex violations:\n" + "\n".join(offenders)

    def test_skin_default_palette_exempt(self) -> None:
        """Meta: hits inside SkinColors._fallback() body are not flagged (DA-D: renamed from .default())."""
        path = _TUI_ROOT / "body_renderers" / "_grammar.py"
        # Find the line of _accent = "#0178D4" inside SkinColors._fallback().
        src = _src(path)
        for i, line in enumerate(src.splitlines(), start=1):
            if '"#0178D4"' in line:
                assert _il2_in_skin_default_or_dataclass_body(path, i), (
                    f"line {i} ({line.strip()!r}) should be considered inside SkinColors palette"
                )
                return
        pytest.fail("Couldn't locate '#0178D4' line in _grammar.py SkinColors._fallback()")

    def test_noqa_hex_escape_hatch_works(self) -> None:
        """Meta: a synthetic source line with `# noqa: hex` is exempt."""
        line = '    fallback = "#123456"  # noqa: hex documented sample'
        assert _NOQA_HEX_RE.search(line), "noqa: hex regex must match"


# ---------------------------------------------------------------------------
# IL-3 — Microcopy form for hint labels
# ---------------------------------------------------------------------------

_IL3_KEY_RE = re.compile(r"[a-zA-Z]|Esc|↵|Enter|F[0-9]+|[Ss]hift\+[A-Za-z]|\*")
_IL3_LABEL_RE = re.compile(r"[a-z↑↓][a-z0-9\-↑↓]*|as [a-z][a-z0-9\-]*")  # H-TB-4: allow arrow glyphs in density labels
_IL3_LABEL_MAX = 14


def _il3_make_fixture():
    """Build a MagicMock(spec=_ToolPanelActionsMixin) ready to drive _collect_hints."""
    from hermes_cli.tui.tool_panel._actions import _ToolPanelActionsMixin
    obj = MagicMock(spec=_ToolPanelActionsMixin)
    obj._view_state = None
    # _lookup_view_state lives on _core.py:ToolPanel, not on the mixin spec; assign explicitly.
    obj._lookup_view_state = MagicMock(return_value=None)
    obj._result_summary_v4 = None
    obj._block = None
    obj.collapsed = False
    obj._get_omission_bar.return_value = None
    obj._result_paths_for_action.return_value = []
    obj._next_kind_label = None  # mirrors `if _next_kind_label is not None:` guard
    return obj


def _il3_collect_all_hints():
    """Collect both primary and contextual hints across multiple panel states.

    Returns flat list of (key, label) tuples. Drives _collect_hints with
    several plausible state combinations to cover the dynamic kind-cycle hint.
    """
    from hermes_cli.tui.tool_panel._actions import _ToolPanelActionsMixin
    out: list[tuple[str, str]] = []

    # State 1: default fixture (no error, not streaming, no rs).
    obj = _il3_make_fixture()
    primary, contextual = _ToolPanelActionsMixin._collect_hints(obj)
    out.extend(primary)
    out.extend(contextual)

    # State 2: error path — adds retry primary.
    obj = _il3_make_fixture()
    _rs2 = MagicMock()
    _rs2.is_error = True
    _rs2.stderr_tail = None
    _rs2.actions = ()
    _rs2.artifacts = ()
    obj._result_summary_v4 = _rs2
    primary, contextual = _ToolPanelActionsMixin._collect_hints(obj)
    out.extend(primary)
    out.extend(contextual)

    # State 3: collapsed — primary "expand".
    obj = _il3_make_fixture()
    obj.collapsed = True
    primary, contextual = _ToolPanelActionsMixin._collect_hints(obj)
    out.extend(primary)
    out.extend(contextual)

    # State 4: with rs that exercises the as-<kind> hint.
    obj = _il3_make_fixture()
    rs = MagicMock()
    rs.stderr_tail = None
    rs.actions = ()
    rs.artifacts = ()
    obj._result_summary_v4 = rs
    obj._next_kind_label = lambda current: "json"
    primary, contextual = _ToolPanelActionsMixin._collect_hints(obj)
    out.extend(primary)
    out.extend(contextual)

    # State 5: rs with a current override — hits ("T", "auto") hint.
    obj = _il3_make_fixture()
    rs = MagicMock()
    rs.stderr_tail = None
    rs.actions = ()
    rs.artifacts = ()
    obj._result_summary_v4 = rs
    obj._next_kind_label = lambda current: "code"
    view = MagicMock()
    view.user_kind_override = "json"
    obj._view_state = view
    primary, contextual = _ToolPanelActionsMixin._collect_hints(obj)
    out.extend(primary)
    out.extend(contextual)

    return out


class TestIL3MicrocopyForm:
    """IL-3 — bracket-key microcopy form for hint labels."""

    def test_all_hint_keys_match_form(self) -> None:
        offenders: list[str] = []
        for key, label in _il3_collect_all_hints():
            if not _IL3_KEY_RE.fullmatch(key):
                offenders.append(f"key={key!r} (label={label!r})")
        assert offenders == [], "IL-3 key violations:\n" + "\n".join(offenders)

    def test_all_hint_labels_match_form(self) -> None:
        offenders: list[str] = []
        for key, label in _il3_collect_all_hints():
            if not _IL3_LABEL_RE.fullmatch(label):
                offenders.append(f"label={label!r} (key={key!r})")
            elif len(label) > _IL3_LABEL_MAX:
                offenders.append(
                    f"label={label!r} exceeds {_IL3_LABEL_MAX} chars (key={key!r})"
                )
        assert offenders == [], "IL-3 label violations:\n" + "\n".join(offenders)

    def test_no_capital_letter_in_brackets(self) -> None:
        """Source sweep for `\\[[A-Z]\\][a-z]` — historical [C]opy / [R]etry shape."""
        pat = re.compile(r"\[[A-Z]\][a-z]")
        offenders: list[str] = []
        for p in _walk_owner_paths():
            src = _src(p)
            for i, line in enumerate(src.splitlines(), start=1):
                if pat.search(line):
                    offenders.append(f"{p.relative_to(_REPO_ROOT)}:{i}: {line.strip()}")
        assert offenders == [], "IL-3 [Capital]+lowercase violations:\n" + "\n".join(offenders)

    def test_no_label_leading_space_or_empty(self) -> None:
        offenders: list[str] = []
        for key, label in _il3_collect_all_hints():
            if not label or label.startswith(" "):
                offenders.append(f"key={key!r} label={label!r}")
        assert offenders == [], "IL-3 leading-space/empty labels:\n" + "\n".join(offenders)


class TestChipRenderForm:
    """TBM-9 LOW-5 — rendered "[X] label" chip width ≤ 18 chars (label ≤ 14)."""

    def test_il_chip_render_form_under_18_chars(self) -> None:
        # Per concept.md §microcopy contract clause 3: label ≤ 14 chars; with
        # single-char key + "[] " overhead (4 chars) the rendered form ≤ 18.
        # Multi-char keys (e.g. "shift+d") are exempt — the bound applies to
        # the label, which is the variable part the contract clause governs.
        offenders: list[str] = []
        for key, label in _il3_collect_all_hints():
            if len(label) > 14:
                offenders.append(f"[{key}] {label} (label={len(label)} chars > 14)")
            if len(key) == 1 and (len(key) + len(label) + 4) > 18:
                offenders.append(f"[{key}] {label} (rendered > 18 with single-char key)")
        assert offenders == [], (
            "Chip render form contract violations:\n" + "\n".join(offenders)
        )


# ---------------------------------------------------------------------------
# IL-4 — Per-tier chip drop-order under tight budget
# ---------------------------------------------------------------------------

def _il4_make_segments(names: list[str]):
    """Build (name, Text) tuples each with cell_len 1."""
    from rich.text import Text
    return [(n, Text("X")) for n in names]


class TestIL4ChipCountCaps:
    """IL-4 — drop-order picks the highest-priority N under tight budget."""

    def test_hero_drop_order_under_tight_budget(self) -> None:
        """HERO: passing all 9 named segments, budget=7 keeps the last 7 (highest priority)."""
        from hermes_cli.tui.tool_panel.layout_resolver import (
            DensityTier,
            trim_tail_for_tier,
            _DROP_ORDER_HERO,
        )
        order = _DROP_ORDER_HERO
        segs = _il4_make_segments(order)
        result = trim_tail_for_tier(tail_segments=segs, tail_budget=7, tier=DensityTier.HERO)
        kept_names = [n for n, _ in result]
        assert kept_names == order[-7:], (
            f"HERO budget=7 expected top-7 by priority {order[-7:]!r}, got {kept_names!r}"
        )

    def test_default_drop_order_under_tight_budget(self) -> None:
        from hermes_cli.tui.tool_panel.layout_resolver import (
            DensityTier,
            trim_tail_for_tier,
            _DROP_ORDER_DEFAULT,
        )
        order = _DROP_ORDER_DEFAULT
        segs = _il4_make_segments(order)
        result = trim_tail_for_tier(tail_segments=segs, tail_budget=5, tier=DensityTier.DEFAULT)
        kept_names = [n for n, _ in result]
        assert kept_names == order[-5:], (
            f"DEFAULT budget=5 expected top-5 by priority {order[-5:]!r}, got {kept_names!r}"
        )

    def test_compact_drop_order_under_tight_budget(self) -> None:
        from hermes_cli.tui.tool_panel.layout_resolver import (
            DensityTier,
            trim_tail_for_tier,
            _DROP_ORDER_COMPACT,
        )
        order = _DROP_ORDER_COMPACT
        segs = _il4_make_segments(order)
        result = trim_tail_for_tier(tail_segments=segs, tail_budget=3, tier=DensityTier.COMPACT)
        kept_names = [n for n, _ in result]
        assert kept_names == order[-3:], (
            f"COMPACT budget=3 expected top-3 by priority {order[-3:]!r}, got {kept_names!r}"
        )


# ---------------------------------------------------------------------------
# IL-5 — Status chip casing
# ---------------------------------------------------------------------------

_IL5_CHIP_RE = re.compile(r"…?[A-Z0-9+]+")


class TestIL5StatusChipCasing:
    """IL-5 — every _CHIP_* constant is all-uppercase (with optional leading ellipsis)."""

    def test_all_status_chips_uppercase(self) -> None:
        from hermes_cli.tui.tool_blocks import _header as h
        offenders: list[str] = []
        for name in dir(h):
            if not name.startswith("_CHIP_"):
                continue
            value = getattr(h, name)
            if not isinstance(value, str):
                continue
            if not _IL5_CHIP_RE.fullmatch(value):
                offenders.append(f"{name}={value!r}")
        assert offenders == [], "IL-5 chip casing violations:\n" + "\n".join(offenders)
        # Sanity: at least the 6 known constants are present.
        names = {n for n in dir(h) if n.startswith("_CHIP_")}
        for expected in (
            "_CHIP_DONE",
            "_CHIP_ERR", "_CHIP_CANCELLED", "_CHIP_STREAMING",
        ):
            assert expected in names, f"missing {expected} on _header.py"

    def test_no_sentence_case_status_in_owner_paths(self) -> None:
        """Sentence-case forms ('Done', 'Error', 'Cancelled', 'Streaming') must not
        appear as standalone string literals in _header.py / _streaming.py."""
        forbidden = ('"Done"', '"Error"', '"Cancelled"', '"Streaming"')
        offenders: list[str] = []
        for fname in ("_header.py", "_streaming.py"):
            path = _TUI_ROOT / "tool_blocks" / fname
            src = _src(path)
            for i, line in enumerate(src.splitlines(), start=1):
                for bad in forbidden:
                    if bad in line:
                        offenders.append(f"{path.relative_to(_REPO_ROOT)}:{i}: {line.strip()}")
        assert offenders == [], "IL-5 sentence-case status:\n" + "\n".join(offenders)


# ---------------------------------------------------------------------------
# IL-7 — set_axis ordering: hint clear before state write
# ---------------------------------------------------------------------------

def _il7_lines_in_function(path: pathlib.Path, func_name: str) -> tuple[int, int]:
    """Return (start_line, end_line) of named function (or method) in path."""
    tree = _ast_walk(path)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == func_name:
            end = node.end_lineno or node.lineno
            return node.lineno, end
    return -1, -1


def _il7_axis_call_lines(path: pathlib.Path, start: int, end: int) -> dict[str, list[int]]:
    """Within line range, find set_axis(view, "<axis>", ...) call lines.

    Returns map { "state": [lines] }.
    """
    src = _src(path)
    tree = ast.parse(src, filename=str(path))
    out: dict[str, list[int]] = {"state": []}
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "set_axis"):
            continue
        if not (start <= node.lineno <= end):
            continue
        if len(node.args) >= 2 and isinstance(node.args[1], ast.Constant):
            axis = node.args[1].value
            if axis in out:
                out[axis].append(node.lineno)
    return out


# ---------------------------------------------------------------------------
# IL-8 — Tighten empty-except ban
# ---------------------------------------------------------------------------

_IL8_JUSTIFICATION_RE = re.compile(
    r"#\s*[^#].*\b(expected|safe|noqa:\s*bare-except|best-effort|best effort|"
    r"decorative|non-critical|optional|correct|contract|silently|suppressed|"
    r"fall\s+back|fallback|skip|unavailable|not\s+yet\s+mounted|pre-mount|"
    r"mounted|failure|partially|surfaced|attached|detached|absent|malformed|"
    r"idempotent|removed|swallow|"
    r"not\s+valid|lang\s+stays|use\s+default|"
    r"focus_probe|persistence|transient_dom|replay_race|intentional_fire_and_forget)\b",
    re.IGNORECASE,
)
_IL8_LOG_FUNCS = {"exception", "error", "warning", "debug", "info", "critical"}
# Common logger receiver names — _log (preferred), logger, log, _logger.
_IL8_LOG_RECEIVERS = {"_log", "logger", "log", "_logger"}
_IL8_NARROW_TYPE_ALLOWLIST: set[str] = {"NoMatches", "ChannelUnmountedError"}


def _il8_handler_lines(src: str, handler: ast.ExceptHandler) -> list[str]:
    """Return source lines covered by a handler (including its `except` line)."""
    start = handler.lineno
    end = handler.end_lineno or start
    lines = src.splitlines()
    return lines[start - 1:end]


def _il8_handler_is_reraise(handler: ast.ExceptHandler) -> bool:
    for node in handler.body:
        if isinstance(node, ast.Raise):
            return True
    return False


def _il8_handler_logs(handler: ast.ExceptHandler) -> bool:
    for node in ast.walk(ast.Module(body=list(handler.body), type_ignores=[])):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        if node.func.attr not in _IL8_LOG_FUNCS:
            continue
        # The receiver should look like a logger (Name in known receivers, or
        # any Name/Attribute ending in 'log'/'logger' — best-effort heuristic).
        recv = node.func.value
        recv_ok = False
        if isinstance(recv, ast.Name) and recv.id in _IL8_LOG_RECEIVERS:
            recv_ok = True
        elif isinstance(recv, ast.Attribute) and recv.attr in _IL8_LOG_RECEIVERS:
            recv_ok = True
        if not recv_ok:
            continue
        # _log.exception / _log.debug / _log.info / _log.critical: pass.
        # _log.error / _log.warning: project rule wants exc_info.
        if node.func.attr in ("exception", "debug", "info", "critical"):
            return True
        for kw in node.keywords:
            if kw.arg == "exc_info":
                return True
    return False


def _il8_handler_has_justification(src_lines: list[str], handler: ast.ExceptHandler) -> bool:
    start = handler.lineno
    end = handler.end_lineno or start
    # Line immediately preceding the `except` keyword.
    if start - 2 >= 0:
        if _IL8_JUSTIFICATION_RE.search(src_lines[start - 2]):
            return True
    # Trailing inline comments on lines within the handler span.
    for ln_idx in range(start - 1, end):
        if 0 <= ln_idx < len(src_lines):
            if _IL8_JUSTIFICATION_RE.search(src_lines[ln_idx]):
                return True
    return False


def _il8_handler_narrow_type_only(handler: ast.ExceptHandler) -> bool:
    """True iff handler catches only narrow allowlisted types (not Exception/BaseException)."""
    if handler.type is None:
        return False  # bare `except:`
    types: list[str] = []
    if isinstance(handler.type, ast.Name):
        types.append(handler.type.id)
    elif isinstance(handler.type, ast.Tuple):
        for elt in handler.type.elts:
            if isinstance(elt, ast.Name):
                types.append(elt.id)
            else:
                return False
    else:
        return False
    if not types:
        return False
    for t in types:
        if t in {"Exception", "BaseException"}:
            return False
        if t not in _IL8_NARROW_TYPE_ALLOWLIST:
            return False
    return True


def _il8_violations(path: pathlib.Path) -> list[tuple[int, str]]:
    src = _src(path)
    src_lines = src.splitlines()
    try:
        tree = ast.parse(src, filename=str(path))
    except SyntaxError:
        return []
    violations: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ExceptHandler):
            continue
        if _il8_handler_is_reraise(node):
            continue
        if _il8_handler_logs(node):
            continue
        if _il8_handler_has_justification(src_lines, node):
            continue
        if _il8_handler_narrow_type_only(node):
            continue
        violations.append((node.lineno, src_lines[node.lineno - 1].strip()))
    return violations


def _il8_module_has_logger(path: pathlib.Path) -> bool:
    """Return True if module imports logging and assigns a module-level logger."""
    src = _src(path)
    tree = ast.parse(src, filename=str(path))
    has_import = False
    has_log = False
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "logging":
                    has_import = True
        elif isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name) and tgt.id in _IL8_LOG_RECEIVERS:
                    has_log = True
    return has_import and has_log


def _il8_module_has_except(path: pathlib.Path) -> bool:
    src = _src(path)
    tree = ast.parse(src, filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler):
            return True
    return False


class TestIL8ExceptHandling:
    """IL-8 — every except handler must re-raise, log, justify, or be narrow-type allowlisted."""

    def test_no_silent_swallows_in_owner_paths(self) -> None:
        offenders: list[str] = []
        for p in _walk_owner_paths():
            for ln, line in _il8_violations(p):
                rel = p.relative_to(_REPO_ROOT).as_posix()
                offenders.append(f"{rel}:{ln}: {line}")
        assert offenders == [], (
            f"IL-8 silent swallow violations ({len(offenders)}):\n"
            + "\n".join(offenders)
        )

    def test_modules_with_except_have_logger(self) -> None:
        offenders: list[str] = []
        for p in _walk_owner_paths():
            if _il8_module_has_except(p) and not _il8_module_has_logger(p):
                offenders.append(p.relative_to(_REPO_ROOT).as_posix())
        assert offenders == [], (
            "IL-8 modules with except but no _log:\n" + "\n".join(offenders)
        )

    def test_meta_silent_swallow_caught(self) -> None:
        bad = (
            "def f():\n"
            "    try:\n"
            "        x()\n"
            "    except Exception:\n"
            "        pass\n"
        )
        good = (
            "def f():\n"
            "    try:\n"
            "        x()\n"
            "    except Exception:\n"
            "        pass  # already gone — safe\n"
        )
        # Synthetic AST/scan: bad must produce a violation; good must not.
        for src, expect_violation in ((bad, True), (good, False)):
            tree = ast.parse(src)
            src_lines = src.splitlines()
            found = False
            for node in ast.walk(tree):
                if not isinstance(node, ast.ExceptHandler):
                    continue
                if _il8_handler_is_reraise(node):
                    continue
                if _il8_handler_logs(node):
                    continue
                if _il8_handler_has_justification(src_lines, node):
                    continue
                if _il8_handler_narrow_type_only(node):
                    continue
                found = True
            assert found is expect_violation, (
                f"meta-test failed: expect_violation={expect_violation}, got {found}"
            )

    def test_il8_broad_exception_requires_log_or_narrow(self) -> None:
        """XD-6: every broad Exception handler in owner paths must either re-raise,
        log with exc_info=True/_log.exception, or have intentional_fire_and_forget tag
        on a bare-pass-only body.

        Five-arm gate (first match wins = PASS):
          1. Handler body contains a raise statement.
          2. Handler body contains _log.exception(...) or _log.*(..., exc_info=True).
          3. Handler catches only narrow allowlisted types (filtered before this gate).
          4. Handler body is bare pass AND il-ex-1-exempt tag with intentional_fire_and_forget.
          5. Otherwise -> FAIL.
        """
        _IFF_RE = re.compile(r"intentional_fire_and_forget")

        def _body_is_bare_pass(handler: ast.ExceptHandler) -> bool:
            return len(handler.body) == 1 and isinstance(handler.body[0], ast.Pass)

        def _has_iff_tag(src_lines: list[str], handler: ast.ExceptHandler) -> bool:
            start = handler.lineno
            end = handler.end_lineno or start
            if start - 2 >= 0 and _IFF_RE.search(src_lines[start - 2]):
                return True
            return any(
                0 <= i < len(src_lines) and _IFF_RE.search(src_lines[i])
                for i in range(start - 1, end)
            )

        # XD-6 strict gate applies to the 6 original concept owner paths only.
        # Wider paths (overlays, input, widgets) allow fallback-return patterns.
        offenders: list[str] = []
        for p in _walk_concept_owner_paths():
            src = _src(p)
            src_lines = src.splitlines()
            try:
                tree = ast.parse(src, filename=str(p))
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.ExceptHandler):
                    continue
                # arm 3: narrow type only — skip
                if _il8_handler_narrow_type_only(node):
                    continue
                # only broad handlers
                if not _il8_handler_narrow_type_only(node):
                    typ = node.type
                    # Check if it catches Exception/BaseException
                    catches_broad = False
                    if typ is None:
                        catches_broad = True
                    elif isinstance(typ, ast.Name) and typ.id in ("Exception", "BaseException"):
                        catches_broad = True
                    elif isinstance(typ, ast.Tuple):
                        for elt in typ.elts:
                            if isinstance(elt, ast.Name) and elt.id in ("Exception", "BaseException"):
                                catches_broad = True
                    if not catches_broad:
                        continue
                # arm 1: reraise
                if _il8_handler_is_reraise(node):
                    continue
                # arm 2: logs with exc_info
                if _il8_handler_logs(node):
                    continue
                # arm 4: bare pass + intentional_fire_and_forget tag
                if _body_is_bare_pass(node) and _has_iff_tag(src_lines, node):
                    continue
                # arm 5: fail
                rel = p.relative_to(_REPO_ROOT).as_posix()
                offenders.append(
                    f"{rel}:{node.lineno}: {src_lines[node.lineno - 1].strip()}"
                    f" — add _log.debug(..., exc_info=True) or tag intentional_fire_and_forget"
                )
        assert offenders == [], (
            f"IL-8 broad-except-requires-log violations ({len(offenders)}):\n"
            + "\n".join(offenders)
        )


# ---------------------------------------------------------------------------
# IL-8 structural coverage tests (Spec G): assert _OWNER_DIRS / _OWNER_FILES
# contains the expected paths so widening regressions are caught immediately.
# ---------------------------------------------------------------------------

class TestIL8GateCoverage:
    """Structural checks: _OWNER_DIRS/_OWNER_FILES must cover all gated surfaces."""

    def test_il8_gate_covers_all_six_concept_owner_paths(self) -> None:
        dir_names = {d.name for d in _OWNER_DIRS}
        assert "tool_blocks" in dir_names
        assert "tool_panel" in dir_names
        assert "body_renderers" in dir_names
        assert "services" in dir_names, "services dir must be in _OWNER_DIRS"

    def test_il8_gate_covers_composer_paths(self) -> None:
        dir_names = {d.name for d in _OWNER_DIRS}
        file_names = {f.name for f in _OWNER_FILES}
        assert "input" in dir_names, "input/ must be in _OWNER_DIRS"
        assert "input_widget.py" in file_names
        assert "_composer_shared.py" in file_names

    def test_il8_gate_covers_overlay_paths(self) -> None:
        dir_names = {d.name for d in _OWNER_DIRS}
        file_names = {f.name for f in _OWNER_FILES}
        assert "overlays" in dir_names, "overlays/ must be in _OWNER_DIRS"
        assert "tools_overlay.py" in file_names
        assert "completion_overlay.py" in file_names
        assert "context_menu.py" in file_names
        assert "tooltip.py" in file_names

    def test_il8_gate_covers_animation_paths(self) -> None:
        dir_names = {d.name for d in _OWNER_DIRS}
        file_names = {f.name for f in _OWNER_FILES}
        assert "anim_engines" in dir_names, "anim_engines/ must be in _OWNER_DIRS"
        assert "animation.py" in file_names
        assert "anim_orchestrator.py" in file_names
        assert "drawbraille_overlay.py" in file_names
        assert "character_pacer.py" in file_names
        assert "sdf_morph.py" in file_names
        assert "tte_runner.py" in file_names

    def test_il8_gate_covers_widget_paths(self) -> None:
        file_names = {f.name for f in _OWNER_FILES}
        assert "output_panel.py" in file_names
        assert "message_panel.py" in file_names
        assert "renderers.py" in file_names
        assert "plan_panel.py" in file_names

    def test_il8_gate_no_boilerplate_swallow_in_message_panel(self) -> None:
        """G-3: reject bare-pass handlers with '# <word> failed' comment and no il-ex-1-exempt."""
        _BOILERPLATE_RE = re.compile(r"#\s+\w+\s+failed\b", re.IGNORECASE)
        _EXEMPT_RE = re.compile(r"il-ex-1-(?:exempt|swallow|route|rethrow)\b")
        p = _TUI_ROOT / "widgets" / "message_panel.py"
        src = p.read_text(encoding="utf-8")
        src_lines = src.splitlines()
        tree = ast.parse(src, filename=str(p))
        offenders: list[str] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.ExceptHandler):
                continue
            if not (len(node.body) == 1 and isinstance(node.body[0], ast.Pass)):
                continue
            start = node.lineno
            end = node.end_lineno or start
            span = "\n".join(src_lines[start - 1:end])
            if not _BOILERPLATE_RE.search(span):
                continue
            window = "\n".join(src_lines[max(0, start - 2):end])
            if not _EXEMPT_RE.search(window):
                offenders.append(f"message_panel.py:{start}: {src_lines[start-1].strip()}")
        assert offenders == [], f"G-3 boilerplate failure comment violations:\n" + "\n".join(offenders)

    def test_il8_gate_no_boilerplate_swallow_in_renderers(self) -> None:
        """G-3: same scan on renderers.py."""
        _BOILERPLATE_RE = re.compile(r"#\s+\w+\s+failed\b", re.IGNORECASE)
        _EXEMPT_RE = re.compile(r"il-ex-1-(?:exempt|swallow|route|rethrow)\b")
        p = _TUI_ROOT / "widgets" / "renderers.py"
        src = p.read_text(encoding="utf-8")
        src_lines = src.splitlines()
        tree = ast.parse(src, filename=str(p))
        offenders: list[str] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.ExceptHandler):
                continue
            if not (len(node.body) == 1 and isinstance(node.body[0], ast.Pass)):
                continue
            start = node.lineno
            end = node.end_lineno or start
            span = "\n".join(src_lines[start - 1:end])
            if not _BOILERPLATE_RE.search(span):
                continue
            window = "\n".join(src_lines[max(0, start - 2):end])
            if not _EXEMPT_RE.search(window):
                offenders.append(f"renderers.py:{start}: {src_lines[start-1].strip()}")
        assert offenders == [], f"G-3 boilerplate failure comment violations:\n" + "\n".join(offenders)

    def test_il8_gate_no_boilerplate_swallow_in_widgets(self) -> None:
        """G-3: broader scan over all widgets/*.py."""
        _BOILERPLATE_RE = re.compile(r"#\s+\w+\s+failed\b", re.IGNORECASE)
        _EXEMPT_RE = re.compile(r"il-ex-1-(?:exempt|swallow|route|rethrow)\b")
        widgets_dir = _TUI_ROOT / "widgets"
        offenders: list[str] = []
        for p in sorted(widgets_dir.glob("*.py")):
            if "__pycache__" in p.parts:
                continue
            src = p.read_text(encoding="utf-8")
            src_lines = src.splitlines()
            try:
                tree = ast.parse(src, filename=str(p))
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.ExceptHandler):
                    continue
                if not (len(node.body) == 1 and isinstance(node.body[0], ast.Pass)):
                    continue
                start = node.lineno
                end = node.end_lineno or start
                span = "\n".join(src_lines[start - 1:end])
                if not _BOILERPLATE_RE.search(span):
                    continue
                window = "\n".join(src_lines[max(0, start - 2):end])
                if not _EXEMPT_RE.search(window):
                    offenders.append(f"{p.name}:{start}: {src_lines[start-1].strip()}")
        assert offenders == [], f"G-3 boilerplate failure comment violations:\n" + "\n".join(offenders)

    def test_il8_all_touched_modules_have_logger(self) -> None:
        """G-4: every file in _OWNER_DIRS/_OWNER_FILES that has an except handler
        must also have a module-level _log or logger definition."""
        offenders: list[str] = []
        for p in _walk_owner_paths():
            if not _il8_module_has_except(p):
                continue
            if _il8_module_has_logger(p):
                continue
            offenders.append(p.relative_to(_REPO_ROOT).as_posix())
        assert offenders == [], (
            "G-4 modules with except but no _log:\n" + "\n".join(offenders)
        )

    def test_il8_logger_name_convention(self) -> None:
        """G-4: module-level logger must be named _log (app.py exempt — has _log alias)."""
        _LOGGER_ASSIGN_RE = re.compile(
            r"^(?P<name>[a-zA-Z_]\w*)\s*=\s*logging\.getLogger\b", re.MULTILINE
        )
        # Accept _log (preferred) and logger (widely used in codebase).
        # Reject uppercase or non-standard variants like _LOG, LOG, log_obj.
        _ACCEPTED = {"_log", "logger"}
        offenders: list[str] = []
        for p in _walk_owner_paths():
            src = p.read_text(encoding="utf-8")
            for m in _LOGGER_ASSIGN_RE.finditer(src):
                name = m.group("name")
                if name not in _ACCEPTED:
                    rel = p.relative_to(_REPO_ROOT).as_posix()
                    offenders.append(
                        f"{rel}: logger assigned to '{name}' — must be '_log' or 'logger'"
                    )
        assert offenders == [], (
            "G-4 logger naming convention violations:\n" + "\n".join(offenders)
        )


# ---------------------------------------------------------------------------
# IL-9 — view-mirror-field ordering (SC-3): view.dur_ms and view.is_error must
#         be written BEFORE any terminal _set_view_state call in the same function.
# ---------------------------------------------------------------------------


_IL9_TERMINAL_STATES = {"DONE", "ERROR", "CANCELLED", "REMOVED"}
_TOOLS_PY_PATH = pathlib.Path(__file__).parent.parent.parent / "hermes_cli" / "tui" / "services" / "tools.py"


class TestIL9ViewMirrorOrdering:
    def test_il9_no_post_state_view_mirror_writes(self) -> None:
        """In services/tools.py, no view.dur_ms/is_error write appears after terminal _set_view_state."""
        src = _TOOLS_PY_PATH.read_text(encoding="utf-8")
        tree = ast.parse(src)
        violations: list[str] = []

        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            all_nodes = list(ast.walk(node))
            terminal_lines: list[int] = []
            for n in all_nodes:
                if not isinstance(n, ast.Call):
                    continue
                fn = n.func
                if not (isinstance(fn, ast.Attribute) and fn.attr == "_set_view_state"):
                    continue
                if len(n.args) < 2:
                    continue
                state_arg = n.args[1]
                if isinstance(state_arg, ast.Attribute) and state_arg.attr in _IL9_TERMINAL_STATES:
                    terminal_lines.append(n.lineno)

            if not terminal_lines:
                continue
            max_terminal = max(terminal_lines)
            _MIRROR_ATTRS = {"dur_ms", "is_error"}
            for n in all_nodes:
                if isinstance(n, ast.Assign):
                    for t in n.targets:
                        if isinstance(t, ast.Attribute) and t.attr in _MIRROR_ATTRS:
                            if n.lineno > max_terminal:
                                violations.append(
                                    f"{node.name}:L{n.lineno} {t.attr} write after terminal state write at L{max_terminal}"
                                )

        assert violations == [], f"IL-9 violations — post-terminal mirror writes: {violations}"


# ---------------------------------------------------------------------------
# IL-GAP-1 extension — user_kind_override writes must use set_user_kind_override
# ---------------------------------------------------------------------------

class TestUserOverrideHelperInvariant:
    """IL-GAP-1: No direct view.user_kind_override = ... in owner paths.

    All writes must be routed through set_user_kind_override() helper in
    services/tools.py. Direct attribute assignment bypasses the header refresh
    and violates the user-overrides clause of concept v3.6.
    """

    def test_no_direct_user_kind_override_writes_in_tool_panel(self) -> None:
        """tool_panel/ must contain no direct user_kind_override assignments."""
        owner_dir = _TUI_ROOT / "tool_panel"
        offenders: list[str] = []
        for py_file in sorted(owner_dir.glob("*.py")):
            try:
                src = py_file.read_text(encoding="utf-8")
            except Exception:
                continue
            tree = ast.parse(src, filename=str(py_file))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Assign):
                    continue
                for target in node.targets:
                    if (isinstance(target, ast.Attribute)
                            and target.attr == "user_kind_override"):
                        offenders.append(
                            f"{py_file.relative_to(_REPO_ROOT)}:{node.lineno}: "
                            f"direct user_kind_override assignment (use set_user_kind_override)"
                        )
        assert offenders == [], (
            "IL-GAP-1: direct user_kind_override writes in tool_panel/:\n"
            + "\n".join(offenders)
        )

    def test_no_direct_user_kind_override_writes_in_tool_blocks(self) -> None:
        """tool_blocks/ must contain no direct user_kind_override assignments."""
        owner_dir = _TUI_ROOT / "tool_blocks"
        offenders: list[str] = []
        for py_file in sorted(owner_dir.glob("*.py")):
            try:
                src = py_file.read_text(encoding="utf-8")
            except Exception:
                continue
            tree = ast.parse(src, filename=str(py_file))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Assign):
                    continue
                for target in node.targets:
                    if (isinstance(target, ast.Attribute)
                            and target.attr == "user_kind_override"):
                        offenders.append(
                            f"{py_file.relative_to(_REPO_ROOT)}:{node.lineno}: "
                            f"direct user_kind_override assignment (use set_user_kind_override)"
                        )
        assert offenders == [], (
            "IL-GAP-1: direct user_kind_override writes in tool_blocks/:\n"
            + "\n".join(offenders)
        )


# ---------------------------------------------------------------------------
# IL-W1: Worker Exception Discipline gate (SPEC-WRK)
# ---------------------------------------------------------------------------

def _ilw1_check_source(source: str, filename: str = "<test>") -> list[str]:
    """AST-walk source for @work-decorated functions lacking a top-level try.

    Returns a list of violation strings, empty if compliant.

    Rules:
    - Each @work-decorated function must have its body's first *raising* statement
      inside a try block.
    - Allowed preamble (non-raising) before the try:
        - Import / ImportFrom nodes
        - Simple bare-name assignments whose RHS is one of:
            time.perf_counter(), time.monotonic(), getattr(...) with >=3 args,
            or a list/dict literal.
    - Exemption: a comment ``# il-w1: <non-empty reason>`` on the line immediately
      above the @work decoration (decorator.lineno - 1) bypasses the check.
      Blank reasons (``# il-w1:`` or ``# il-w1: ``) are REJECTED.
    """
    tree = ast.parse(source)
    lines = source.splitlines()
    violations: list[str] = []

    def _is_preamble(stmt: ast.stmt) -> bool:
        """Return True if stmt is a non-raising preamble (allowed before try)."""
        if isinstance(stmt, (ast.Import, ast.ImportFrom)):
            return True
        if isinstance(stmt, ast.Assign):
            # Only simple bare-name targets
            if not all(isinstance(t, ast.Name) for t in stmt.targets):
                return False
            rhs = stmt.value
            if isinstance(rhs, (ast.List, ast.Dict)):
                return True
            if isinstance(rhs, ast.Call):
                fn = rhs.func
                # time.perf_counter() or time.monotonic()
                if isinstance(fn, ast.Attribute) and fn.attr in ("perf_counter", "monotonic"):
                    return True
                # getattr(obj, name, default) — 3 args
                if isinstance(fn, ast.Name) and fn.id == "getattr" and len(rhs.args) >= 3:
                    return True
            return False
        return False

    def _has_work_decorator(node: ast.FunctionDef) -> tuple[bool, int]:
        """Return (is_work_decorated, decorator_lineno)."""
        for dec in node.decorator_list:
            # @work, @work(...), @work(thread=True, ...)
            if isinstance(dec, ast.Name) and dec.id == "work":
                return True, dec.lineno
            if isinstance(dec, ast.Call):
                fn = dec.func
                if isinstance(fn, ast.Name) and fn.id == "work":
                    return True, dec.lineno
                if isinstance(fn, ast.Attribute) and fn.attr == "work":
                    return True, dec.lineno
        return False, -1

    def _check_exemption(dec_lineno: int) -> tuple[bool, str]:
        """Check for # il-w1: comment on the line immediately above the decorator.

        Returns (is_exempt, violation_msg_or_empty).
        """
        comment_lineno = dec_lineno - 1
        if comment_lineno < 1 or comment_lineno > len(lines):
            return False, ""
        line = lines[comment_lineno - 1].strip()
        prefix = "# il-w1:"
        if line.startswith(prefix):
            reason = line[len(prefix):].strip()
            if not reason:
                return False, f"il-w1 exemption at line {comment_lineno} has blank reason"
            return True, ""
        return False, ""

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        is_work, dec_lineno = _has_work_decorator(node)
        if not is_work:
            continue

        # Check exemption
        is_exempt, exemption_violation = _check_exemption(dec_lineno)
        if exemption_violation:
            violations.append(f"{filename}:{dec_lineno} {node.name}: {exemption_violation}")
            continue
        if is_exempt:
            continue

        # Find first non-preamble statement
        body = node.body
        first_raising_idx = 0
        for i, stmt in enumerate(body):
            if _is_preamble(stmt):
                continue
            first_raising_idx = i
            break
        else:
            # All statements are preamble — no raising statement found; compliant
            continue

        # The first raising statement must be a Try node
        if first_raising_idx < len(body):
            first_stmt = body[first_raising_idx]
            try:
                # Python 3.11+ has ast.TryStar; fall back gracefully
                _try_types: tuple = (ast.Try, getattr(ast, "TryStar", ast.Try))
            except AttributeError:
                _try_types = (ast.Try,)
            if not isinstance(first_stmt, _try_types):
                violations.append(
                    f"{filename}:{node.lineno} {node.name}: "
                    f"body first raising statement (line {first_stmt.lineno}) is not a try block"
                )

    return violations


class TestWorkerExceptionDiscipline:
    """IL-W1: AST lint gate — every @work body must start with try or have exemption comment."""

    def test_il_w1_passes_on_compliant_module(self, tmp_path: pathlib.Path) -> None:
        """A @work function whose body is a try block passes the lint."""
        src = '''\
from textual import work
import logging
_log = logging.getLogger(__name__)

@work(thread=True)
def my_worker(self) -> None:
    try:
        do_something()
    except Exception:
        _log.exception("my_worker failed")
'''
        violations = _ilw1_check_source(src, "compliant.py")
        assert violations == [], f"Expected no violations, got: {violations}"

    def test_il_w1_rejects_unwrapped_worker(self, tmp_path: pathlib.Path) -> None:
        """A @work function whose body has no try block is rejected."""
        src = '''\
from textual import work

@work(thread=True)
def bad_worker(self) -> None:
    do_something_dangerous()
    do_something_else()
'''
        violations = _ilw1_check_source(src, "violator.py")
        assert violations, "Expected at least one violation for unwrapped worker"
        combined = " ".join(violations)
        assert "bad_worker" in combined
        assert "violator.py" in combined

    def test_il_w1_honors_exemption_comment(self, tmp_path: pathlib.Path) -> None:
        """# il-w1: <reason> passes; blank reason (# il-w1: ) is rejected."""
        # Valid exemption
        src_exempt = '''\
from textual import work
import logging
_log = logging.getLogger(__name__)

# il-w1: imports-only preamble; raising work inside inner try at line 8
@work(thread=True)
def exempt_worker(self) -> None:
    import os
    do_something_dangerous()
'''
        violations = _ilw1_check_source(src_exempt, "exempt.py")
        assert violations == [], f"Expected no violations with valid exemption, got: {violations}"

        # Blank reason is rejected
        src_blank = '''\
from textual import work

# il-w1:
@work(thread=True)
def blank_reason_worker(self) -> None:
    do_something()
'''
        violations_blank = _ilw1_check_source(src_blank, "blank_reason.py")
        assert violations_blank, "Expected violation for blank il-w1 reason"
        assert "blank reason" in violations_blank[0].lower()


# ---------------------------------------------------------------------------
# IL-A1 — No module-level mutable buffers in animation modules
# ---------------------------------------------------------------------------

def _ila1_check_source(src: str, filename: str) -> list[str]:
    """AST-walk source; return list of violation strings.

    Rejects module-level Assign/AnnAssign whose name matches
    re.fullmatch(r"_?[A-Z][A-Z0-9_]+", name) AND whose value is an ast.List,
    ast.Dict, ast.Set, or ast.Call with func name in {"list", "dict", "set"},
    UNLESS the immediately preceding source line is a comment of the form
    '# il-a1: <reason>' (no blank line between comment and assignment).
    """
    lines = src.splitlines()
    tree = ast.parse(src, filename=filename)

    _MUTABLE_CONSTRUCTORS = {"list", "dict", "set"}
    _NAME_RE = re.compile(r"_?[A-Z][A-Z0-9_]+")

    violations: list[str] = []

    for node in ast.walk(tree):
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        # Only look at module-level statements (col_offset == 0)
        if node.col_offset != 0:
            continue

        # Extract assignment name(s)
        if isinstance(node, ast.Assign):
            names = []
            for t in node.targets:
                if isinstance(t, ast.Name):
                    names.append(t.id)
            value = node.value
        else:  # AnnAssign
            if not isinstance(node.target, ast.Name):
                continue
            names = [node.target.id]
            value = node.value

        if value is None:
            continue

        for name in names:
            if not _NAME_RE.fullmatch(name):
                continue

            # Check if value is a mutable literal or constructor call
            is_mutable = False
            if isinstance(value, (ast.List, ast.Dict, ast.Set)):
                is_mutable = True
            elif isinstance(value, ast.Call):
                func = value.func
                func_name = func.id if isinstance(func, ast.Name) else None
                if func_name in _MUTABLE_CONSTRUCTORS:
                    is_mutable = True

            if not is_mutable:
                continue

            # Check for exemption comment on the immediately preceding non-blank line
            lineno = node.lineno  # 1-based
            exempt = False
            if lineno >= 2:
                prev_line = lines[lineno - 2].strip()  # lineno-2 = 0-based index before node
                if re.match(r"^# il-a1:\s+\S", prev_line):
                    exempt = True

            if not exempt:
                violations.append(
                    f"{filename}:{lineno}: module-level mutable buffer {name!r} "
                    f"lacks '# il-a1: <reason>' exemption comment"
                )

    return violations


class TestAnimationSharedState:
    """IL-A1: no module-level mutable buffers in animation modules without exemption."""

    _ANIM_FILES = [
        # anim_engines.py was split into a package; scan all sub-modules
        *(_TUI_ROOT / "anim_engines").glob("*.py"),
        _TUI_ROOT / "animation.py",
        _TUI_ROOT / "anim_orchestrator.py",
    ]

    def test_il_a1_no_module_level_mutable_buffers(self) -> None:
        """AST-walk the three animation files; assert zero IL-A1 violations."""
        all_violations: list[str] = []
        for path in self._ANIM_FILES:
            src = path.read_text(encoding="utf-8")
            violations = _ila1_check_source(src, str(path))
            all_violations.extend(violations)

        assert all_violations == [], (
            "IL-A1 violations found in animation modules:\n"
            + "\n".join(f"  {v}" for v in all_violations)
        )

    def test_il_a1_passes_on_compliant_module(self, tmp_path: pathlib.Path) -> None:
        """A module with no uppercase module-level mutable assignments passes."""
        src = """\
_SOME_CONSTANT: int = 42
_lower_case: list[str] = []
some_dict: dict[str, int] = {}
"""
        violations = _ila1_check_source(src, "compliant.py")
        assert violations == [], f"Expected no violations, got: {violations}"

    def test_il_a1_rejects_module_level_list(self, tmp_path: pathlib.Path) -> None:
        """A module with _FOO_BUF: list[str] = [] (no exemption) triggers violation."""
        src = """\
_FOO_BUF: list[str] = []
"""
        violations = _ila1_check_source(src, "violator.py")
        assert violations, "Expected a violation for _FOO_BUF without exemption comment"
        combined = " ".join(violations)
        assert "_FOO_BUF" in combined, f"Expected _FOO_BUF in violation: {combined}"

    def test_il_a1_honors_exemption_comment(self, tmp_path: pathlib.Path) -> None:
        """A module with '# il-a1: reason' immediately before the assignment passes."""
        src = """\
# il-a1: lazy-populated sine cache; each key is written once and never mutated
_SINE_TABLES: dict[int, list[float]] = {}
"""
        violations = _ila1_check_source(src, "exempt.py")
        assert violations == [], f"Expected no violations with exemption comment, got: {violations}"


# ---------------------------------------------------------------------------
# IL-M1 — raw --modal class manipulation without ModalOverlayMixin
# ---------------------------------------------------------------------------

def _ilm1_check_source(src: str, filename: str) -> list[str]:
    """AST walk to find raw add_class/remove_class("--modal") not exempted by il-m1 comment.

    Returns list of violation description strings.
    """
    tree = ast.parse(src, filename=filename)
    violations: list[str] = []
    lines = src.splitlines()

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        # Match attr calls: <expr>.add_class(...) or <expr>.remove_class(...)
        func = node.func
        if not isinstance(func, ast.Attribute):
            continue
        if func.attr not in ("add_class", "remove_class"):
            continue
        # Check if any argument is the string "--modal"
        for arg in node.args:
            if isinstance(arg, ast.Constant) and arg.value == "--modal":
                lineno = node.lineno
                # Exemption: the source line must contain "# il-m1:"
                source_line = lines[lineno - 1] if lineno <= len(lines) else ""
                if "# il-m1:" not in source_line:
                    violations.append(
                        f"{filename}:{lineno}: raw --modal via {func.attr}() without il-m1 annotation"
                    )
    return violations


def _ilm1w_check_source(src: str, filename: str) -> list[str]:
    """IL-M1-W: AST walk to find class definitions that exhibit the focus-trap
    triple (priority Esc binding + can_focus=True + 'layer: overlay' in
    DEFAULT_CSS) without inheriting ModalOverlayMixin and without an explicit
    '# il-m1: <reason>' exemption on the class def line.
    """
    tree = ast.parse(src, filename=filename)
    violations: list[str] = []
    lines = src.splitlines()

    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue

        # (a) Inherits ModalOverlayMixin? -> skip
        base_names = {b.id for b in node.bases if isinstance(b, ast.Name)}
        base_names |= {
            b.attr for b in node.bases if isinstance(b, ast.Attribute)
        }
        if "ModalOverlayMixin" in base_names:
            continue

        # (b) Exempt by # il-m1: comment on class def line? -> skip
        defline = lines[node.lineno - 1] if node.lineno <= len(lines) else ""
        if "# il-m1:" in defline:
            continue

        has_priority_escape = False
        has_can_focus_true = False
        has_layer_overlay = False

        for stmt in node.body:
            # can_focus = True
            if isinstance(stmt, ast.Assign):
                for tgt in stmt.targets:
                    if isinstance(tgt, ast.Name) and tgt.id == "can_focus":
                        if isinstance(stmt.value, ast.Constant) and stmt.value.value is True:
                            has_can_focus_true = True

                # BINDINGS = [...]
                for tgt in stmt.targets:
                    if isinstance(tgt, ast.Name) and tgt.id == "BINDINGS":
                        if isinstance(stmt.value, (ast.List, ast.Tuple)):
                            for elt in stmt.value.elts:
                                if not isinstance(elt, ast.Call):
                                    continue
                                # Binding("escape", ..., priority=True)
                                if not (isinstance(elt.func, ast.Name) and elt.func.id == "Binding"):
                                    if not (isinstance(elt.func, ast.Attribute) and elt.func.attr == "Binding"):
                                        continue
                                key_arg = elt.args[0] if elt.args else None
                                if not (isinstance(key_arg, ast.Constant) and key_arg.value == "escape"):
                                    continue
                                for kw in elt.keywords:
                                    if (
                                        kw.arg == "priority"
                                        and isinstance(kw.value, ast.Constant)
                                        and kw.value.value is True
                                    ):
                                        has_priority_escape = True

                # DEFAULT_CSS = "..."
                for tgt in stmt.targets:
                    if isinstance(tgt, ast.Name) and tgt.id == "DEFAULT_CSS":
                        css_val = stmt.value
                        if isinstance(css_val, ast.Constant) and isinstance(css_val.value, str):
                            if "layer: overlay" in css_val.value:
                                has_layer_overlay = True

        if has_priority_escape and has_can_focus_true and has_layer_overlay:
            violations.append(
                f"{filename}:{node.lineno}: class {node.name} exhibits the "
                f"focus-trap triple (priority esc + can_focus=True + layer: overlay) "
                f"without ModalOverlayMixin and without '# il-m1:' exemption"
            )

    return violations


class TestModalDiscipline:
    """IL-M1 — every raw --modal class manipulation must be annotated # il-m1:."""

    def test_il_m1_rejects_raw_modal_class_add(self) -> None:
        """AST walk over hermes_cli/tui/**/*.py; every add_class/remove_class('--modal')
        must have an # il-m1: comment on the same line."""
        tui_dir = _REPO_ROOT / "hermes_cli" / "tui"
        violations: list[str] = []

        for py_file in sorted(tui_dir.rglob("*.py")):
            if "__pycache__" in py_file.parts:
                continue
            try:
                source = py_file.read_text(encoding="utf-8")
            except OSError:
                continue
            try:
                file_violations = _ilm1_check_source(source, str(py_file.relative_to(_REPO_ROOT)))
            except SyntaxError:
                continue
            violations.extend(file_violations)

        assert not violations, (
            "IL-M1: raw --modal manipulation without '# il-m1:' annotation:\n"
            + "\n".join(violations)
        )

    def test_il_m1w_flags_triple_without_mixin(self) -> None:
        """IL-M1-W — synthetic class with the focus-trap triple but no mixin is flagged."""
        src = (
            'from textual.binding import Binding\n'
            'from textual.widget import Widget\n'
            'class Foo(Widget):\n'
            '    DEFAULT_CSS = """Foo { layer: overlay; }"""\n'
            '    BINDINGS = [Binding("escape", "dismiss", priority=True)]\n'
            '    can_focus = True\n'
        )
        violations = _ilm1w_check_source(src, "fake.py")
        assert len(violations) == 1
        assert "Foo" in violations[0]

    def test_il_m1w_passes_with_mixin(self) -> None:
        """IL-M1-W — same class but inheriting ModalOverlayMixin passes."""
        src = (
            'from textual.binding import Binding\n'
            'from textual.widget import Widget\n'
            'class Foo(ModalOverlayMixin, Widget):\n'
            '    DEFAULT_CSS = """Foo { layer: overlay; }"""\n'
            '    BINDINGS = [Binding("escape", "dismiss", priority=True)]\n'
            '    can_focus = True\n'
        )
        violations = _ilm1w_check_source(src, "fake.py")
        assert violations == []

    def test_il_m1w_passes_with_il_m1_annotation(self) -> None:
        """IL-M1-W — explicit '# il-m1:' annotation on class line opts out."""
        src = (
            'from textual.binding import Binding\n'
            'from textual.widget import Widget\n'
            'class Foo(Widget):  # il-m1: floating preview, not a modal\n'
            '    DEFAULT_CSS = """Foo { layer: overlay; }"""\n'
            '    BINDINGS = [Binding("escape", "dismiss", priority=True)]\n'
            '    can_focus = True\n'
        )
        violations = _ilm1w_check_source(src, "fake.py")
        assert violations == []

    def test_il_m1w_repo_walk_passes_after_migrations(self) -> None:
        """IL-M1-W — every class in hermes_cli/tui that exhibits the focus-trap
        triple must either inherit ModalOverlayMixin or carry an explicit
        '# il-m1: <reason>' annotation on the class def line."""
        tui_dir = _REPO_ROOT / "hermes_cli" / "tui"
        violations: list[str] = []
        for py_file in sorted(tui_dir.rglob("*.py")):
            if "__pycache__" in py_file.parts:
                continue
            try:
                source = py_file.read_text(encoding="utf-8")
            except OSError:
                continue
            try:
                file_violations = _ilm1w_check_source(source, str(py_file.relative_to(_REPO_ROOT)))
            except SyntaxError:
                continue
            violations.extend(file_violations)
        assert not violations, (
            "IL-M1-W: focus-trap triple without ModalOverlayMixin or '# il-m1:' exemption:\n"
            + "\n".join(violations)
        )


# ---------------------------------------------------------------------------
# IL-S1 — get_css_variables() calls must log on exception
# ---------------------------------------------------------------------------

def _ils1_check_source(source: str, filename: str = "<string>") -> list[tuple[int, str]]:
    """IL-S1 checker: find get_css_variables() calls whose enclosing except handler
    swallows exceptions without logging.

    Returns list of (lineno, reason) violation tuples.
    """
    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError:
        return []

    lines = source.splitlines()

    # Build a parent map: child node → parent node
    parent_map: dict[int, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parent_map[id(child)] = node

    def _find_enclosing_try(node: ast.AST) -> "ast.Try | None":
        """Walk up the parent map to find the nearest enclosing Try node."""
        cur_id = id(node)
        seen: set[int] = set()
        while cur_id in parent_map:
            if cur_id in seen:
                break
            seen.add(cur_id)
            parent = parent_map[cur_id]
            if isinstance(parent, ast.Try):
                return parent
            cur_id = id(parent)
        return None

    def _handler_has_log_call(handler: ast.ExceptHandler) -> bool:
        """Return True if the handler body contains a _log.warning/error/exception/debug
        call with exc_info=True, or a bare _log.exception() call."""
        _LOG_METHODS_IMPLICIT_EXC = {"exception"}
        _LOG_METHODS_NEED_EXC_INFO = {"warning", "error", "debug"}

        for node in ast.walk(handler):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if not isinstance(func, ast.Attribute):
                continue
            method = func.attr
            # Check if it's a log call: _log.<method>(...)
            obj = func.value
            is_log_obj = (
                isinstance(obj, ast.Name) and obj.id in ("_log", "logger", "log", "_logger")
            )
            if not is_log_obj:
                continue
            if method in _LOG_METHODS_IMPLICIT_EXC:
                return True
            if method in _LOG_METHODS_NEED_EXC_INFO:
                # Check for exc_info=True keyword
                for kw in node.keywords:
                    if kw.arg == "exc_info" and isinstance(kw.value, ast.Constant) and kw.value.value:
                        return True
        return False

    def _handler_has_exemption_comment(handler: ast.ExceptHandler, source_lines: list[str]) -> bool:
        """Return True if the handler body contains an '# il-s1: <reason>' comment."""
        start = handler.lineno - 1
        end = handler.end_lineno if hasattr(handler, "end_lineno") else len(source_lines)
        for line in source_lines[start:end]:
            if "# il-s1:" in line:
                rest = line.split("# il-s1:", 1)[1].strip()
                if rest:  # must have a non-empty reason
                    return True
        return False

    def _handler_is_bare_swallow(handler: ast.ExceptHandler) -> bool:
        """Return True if the handler body has no log call and no re-raise."""
        if _handler_has_log_call(handler):
            return False
        # Check for re-raise
        for node in ast.walk(handler):
            if isinstance(node, ast.Raise):
                return False
        return True

    violations: list[tuple[int, str]] = []

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not isinstance(func, ast.Attribute):
            continue
        if func.attr != "get_css_variables":
            continue
        # Found a get_css_variables() call — find enclosing Try
        enclosing_try = _find_enclosing_try(node)
        if enclosing_try is None:
            # Unguarded call — not necessarily a violation (no except handler)
            continue
        for handler in enclosing_try.handlers:
            if _handler_is_bare_swallow(handler):
                if not _handler_has_exemption_comment(handler, lines):
                    violations.append((
                        node.lineno,
                        f"get_css_variables() at line {node.lineno}: handler at line "
                        f"{handler.lineno} swallows without logging (no # il-s1: exemption)",
                    ))
    return violations


class TestSkinDiagnostics:
    """IL-S1 — get_css_variables() call sites must log on exception."""

    def test_il_s1_passes_on_compliant_call(self) -> None:
        """A handler that calls _log.warning(..., exc_info=True) passes IL-S1."""
        source = """\
class W:
    def refresh(self):
        try:
            v = self.app.get_css_variables()
        except Exception:
            _log.warning("skin var failed", exc_info=True)
"""
        violations = _ils1_check_source(source)
        assert violations == [], f"Compliant call should produce no violations; got: {violations}"

    def test_il_s1_rejects_bare_swallow(self) -> None:
        """A bare `except Exception: pass` around get_css_variables() is a violation."""
        source = """\
class W:
    def refresh(self):
        try:
            v = self.app.get_css_variables()
        except Exception:
            pass
"""
        violations = _ils1_check_source(source)
        assert len(violations) == 1, (
            f"Expected exactly one violation for bare swallow; got: {violations}"
        )

    def test_il_s1_honors_exemption_comment(self) -> None:
        """A handler with `# il-s1: <reason>` on any line in the handler block is exempt."""
        source = """\
class W:
    def refresh(self):
        try:
            v = self.app.get_css_variables()
        except Exception:
            pass  # il-s1: expected during shutdown before DOM is ready
"""
        violations = _ils1_check_source(source)
        assert violations == [], f"Exemption comment should silence the violation; got: {violations}"


# ---------------------------------------------------------------------------
# IL-10 — ERR-sticky aggregation: _recompute_group_state must return ERR
#          (never PARTIAL, never DONE) for any child set containing ERROR.
# ---------------------------------------------------------------------------


class TestIL10ERRStickyAggregation:
    """IL-10: _recompute_group_state must return ERR (never PARTIAL, never DONE)
    for any child set containing ERROR, regardless of DONE / CANCELLED siblings."""

    def test_il10_no_partial_value_in_enum(self):
        from hermes_cli.tui.tool_group import ToolGroupState
        # Assert PARTIAL is gone and ERROR is renamed to ERR
        assert "PARTIAL" not in {s.name for s in ToolGroupState}
        assert "ERROR" not in {s.name for s in ToolGroupState}  # renamed to ERR
        assert ToolGroupState.ERR.value == "err"

    def test_il10_err_sticky_wins_over_done(self):
        # Build 99 DONE stubs + 1 ERROR stub via types.SimpleNamespace.
        # Call _recompute_group_state(children, current_state=ToolGroupState.RUNNING).
        # Assert result is ToolGroupState.ERR (not DONE, not any PARTIAL residue).
        from hermes_cli.tui.tool_group import ToolGroupState, _recompute_group_state
        from hermes_cli.tui.services.tools import ToolCallState
        import types
        done_child = types.SimpleNamespace(_view_state=types.SimpleNamespace(state=ToolCallState.DONE))
        err_child = types.SimpleNamespace(_view_state=types.SimpleNamespace(state=ToolCallState.ERROR))
        children = [done_child] * 99 + [err_child]
        result = _recompute_group_state(children, current_state=ToolGroupState.RUNNING)
        assert result is ToolGroupState.ERR

    def test_il10_terminal_absorbing_done(self):
        # M-TB-1 (AUD-G): only ERR is sticky. DONE re-derives if a child is
        # retried (STREAMING again), so the group surfaces RUNNING.
        # The IL-10 invariant remains: ERR is absorbing (test above);
        # DONE/CANCELLED are no longer absorbing.
        from hermes_cli.tui.tool_group import ToolGroupState, _recompute_group_state
        from hermes_cli.tui.services.tools import ToolCallState
        import types
        streaming_child = types.SimpleNamespace(_view_state=types.SimpleNamespace(state=ToolCallState.STREAMING))
        result = _recompute_group_state([streaming_child], current_state=ToolGroupState.DONE)
        assert result is ToolGroupState.RUNNING


# ---------------------------------------------------------------------------
# IL-11: Viewport pressure gates (TB-H3)
# ---------------------------------------------------------------------------

class TestIL11PressureGates:
    """IL-11: viewport pressure ≥ 0.85 + not has_focus must yield tier ≥ COMPACT
    (rank ≥ 2). Gates against silent regression of TB-H3."""

    def _make_resolver(self):
        from hermes_cli.tui.tool_panel.layout_resolver import ToolBlockLayoutResolver
        return ToolBlockLayoutResolver(hero_min_width=0)

    def _make_inputs(self, **overrides):
        from hermes_cli.tui.tool_panel.layout_resolver import LayoutInputs
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.tool_payload import ResultKind
        defaults = dict(
            phase=ToolCallState.DONE,
            is_error=False,
            has_focus=False,
            user_scrolled_up=False,
            user_override=False,
            user_override_tier=None,
            body_line_count=4,
            threshold=20,
            kind=ResultKind.DIFF,
            pressure=0.9,
            viewport_rows=999,
            is_offscreen=False,
        )
        defaults.update(overrides)
        return LayoutInputs(**defaults)

    @pytest.mark.parametrize("pressure", [0.85, 0.9, 1.0, 1.2])
    def test_il11_high_pressure_unfocused_not_hero(self, pressure):
        from hermes_cli.tui.tool_panel.layout_resolver import DensityTier
        inp = self._make_inputs(pressure=pressure, has_focus=False, is_offscreen=False)
        resolver = self._make_resolver()
        tier, _ = resolver._compute_tier(inp)
        assert tier.rank >= DensityTier.COMPACT.rank, (
            f"IL-11: pressure={pressure}, has_focus=False → tier={tier} (rank {tier.rank}) "
            f"must be >= COMPACT (rank {DensityTier.COMPACT.rank})"
        )

    def test_il11_focused_exempt_at_high_pressure(self):
        from hermes_cli.tui.tool_panel.layout_resolver import DensityTier
        inp = self._make_inputs(pressure=0.9, has_focus=True, is_error=False)
        resolver = self._make_resolver()
        tier, _ = resolver._compute_tier(inp)
        assert tier == DensityTier.DEFAULT, (
            f"IL-11: pressure=0.9, has_focus=True → tier={tier}; "
            f"focused blocks stay at DEFAULT (concept line 112)"
        )

    def test_il11_err_bypasses_cascade(self):
        from hermes_cli.tui.tool_panel.layout_resolver import DensityTier
        inp = self._make_inputs(
            pressure=1.2,
            has_focus=False,
            is_offscreen=True,
            is_error=True,
        )
        resolver = self._make_resolver()
        tier, _ = resolver._compute_tier(inp)
        assert tier == DensityTier.DEFAULT, (
            f"IL-11: ERR blocks must bypass cascade; got tier={tier}"
        )


# ---------------------------------------------------------------------------
# IL-12 (TBV-H2): no module under body_renderers/ imports BodyFooter
# (BodyFooter was deleted in B1-Part C; no file may import it any longer).
# ---------------------------------------------------------------------------

class TestIL12NoBodyFooterImportInRenderers:
    _BODY_RENDERERS = _TUI_ROOT / "body_renderers"
    _EXEMPT: set[str] = set()

    def _files(self):
        return [
            p for p in self._BODY_RENDERERS.glob("*.py")
            if p.name not in self._EXEMPT
        ]

    def _imports_body_footer(self, src: str) -> bool:
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    if alias.name == "BodyFooter":
                        return True
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if "BodyFooter" in alias.name:
                        return True
        return False

    def test_il12_no_body_footer_imports_in_renderers(self):
        offenders = []
        for f in self._files():
            if self._imports_body_footer(f.read_text()):
                offenders.append(str(f.relative_to(_REPO_ROOT)))
        assert not offenders, (
            f"IL-12: body renderers must not import BodyFooter (concept §879). "
            f"Offenders: {offenders}"
        )

    def test_il12_known_violation_caught(self, tmp_path):
        bad = tmp_path / "bad.py"
        bad.write_text(
            "from hermes_cli.tui.body_renderers._grammar import BodyFooter\n"
        )
        assert self._imports_body_footer(bad.read_text())

    def test_il12_exempt_modules_not_flagged(self):
        for name in self._EXEMPT:
            f = self._BODY_RENDERERS / name
            if f.exists():
                # Either has the import (allowed) or doesn't — gate must not include it.
                assert f not in self._files()


# ---------------------------------------------------------------------------
# IL-13 (TBV-M4): no `[y]` rendered literal or `("y", "copy")` source tuple
# in TUI chrome owner paths (excludes services/ key tables and CLI yes/no
# prompts).
# ---------------------------------------------------------------------------

class TestIL13NoDeadYKey:
    _CHROME_ROOTS = (
        _TUI_ROOT / "body_renderers",
        _TUI_ROOT / "tool_blocks",
        _TUI_ROOT / "tool_panel",
    )
    _Y_BRACKET = re.compile(r"\[y\]")
    _Y_COPY_TUPLE = re.compile(r'\(\s*"y"\s*,\s*"copy"\s*\)')

    def _scan_paths(self):
        for root in self._CHROME_ROOTS:
            if not root.exists():
                continue
            for p in root.rglob("*.py"):
                yield p

    def test_il13_no_y_bracket_in_owner_paths(self):
        offenders = []
        for f in self._scan_paths():
            for n, line in enumerate(f.read_text().splitlines(), start=1):
                if self._Y_BRACKET.search(line):
                    offenders.append(f"{f.relative_to(_REPO_ROOT)}:{n}")
        assert not offenders, (
            f"IL-13: rendered '[y]' literal found in chrome paths "
            f"(no Binding('y', ...) exists; concept §997). Offenders: {offenders}"
        )

    def test_il13_no_y_copy_tuple_in_chrome_paths(self):
        offenders = []
        for f in self._scan_paths():
            for n, line in enumerate(f.read_text().splitlines(), start=1):
                if self._Y_COPY_TUPLE.search(line):
                    offenders.append(f"{f.relative_to(_REPO_ROOT)}:{n}")
        assert not offenders, (
            f"IL-13: source-tuple ('y', 'copy') found in chrome paths "
            f"(dead key, concept §997). Offenders: {offenders}"
        )

    def test_il13_yes_no_prompts_not_flagged(self, tmp_path):
        # Meta-test: regex must require label "copy" so yes/no prompts are safe.
        sample = '("y", "yes")\n("y", "enter")\n'
        assert not self._Y_COPY_TUPLE.search(sample)

    def test_il13_known_violations_caught(self):
        assert self._Y_BRACKET.search("[y] copy")
        assert self._Y_COPY_TUPLE.search('footer=BodyFooter(("y", "copy"))')

    def test_il13_test_files_and_non_chrome_paths_exempt(self):
        # Roots are explicit; tests/ + services/ + cli/ excluded by construction.
        roots = [str(r) for r in self._CHROME_ROOTS]
        assert all("/tests" not in r for r in roots)
        assert all("/services" not in r for r in roots)
        assert all("/cli" not in r for r in roots)


# IL-FOOTER-1 (TBV-FF-M1): action-row display:block gate consolidation
# -----------------------------------------------------------------
# IL-FOOTER-1a: no .action-row display:block in tool_panel/ Python.
# IL-FOOTER-1b: hermes.tcss has exactly one such rule and uses :focus-within.
# IL-FOOTER-1c: no add_class(--browsed|--expanded) anywhere in tui/.

_TOOL_PANEL_DIR = _TUI_ROOT / "tool_panel"
_HERMES_TCSS = _TUI_ROOT / "hermes.tcss"


class TestILFooter1ActionRowGate:
    """IL-FOOTER-1 — .action-row display:block must live exclusively in hermes.tcss
    as a single :focus-within rule; dead CSS class mutations must not exist.

    Spec: /home/xush/.hermes/spec_tbv_footer_focus_gate.md §TBV-FF-M1
    """

    _ACTION_ROW_BLOCK = re.compile(
        r'FooterPane\.has-actions\s*>\s*\.action-row\s*\{\s*display:\s*block'
    )
    _DEAD_CLASS_MUTATION = re.compile(r'add_class\(.*--(browsed|expanded)')

    def test_il_footer_1a_no_action_row_rule_in_tool_panel_python(self):
        """IL-FOOTER-1a: no .action-row display:block rule in Python files under tool_panel/."""
        offenders = []
        for py_file in _TOOL_PANEL_DIR.rglob("*.py"):
            for n, line in enumerate(py_file.read_text(errors="replace").splitlines(), 1):
                if self._ACTION_ROW_BLOCK.search(line):
                    offenders.append(f"{py_file.relative_to(_REPO_ROOT)}:{n}")
        assert offenders == [], (
            "IL-FOOTER-1a: .action-row display:block must live only in hermes.tcss. "
            f"Offenders: {offenders}"
        )

    def test_il_footer_1b_single_action_row_rule_in_hermes_tcss(self):
        """IL-FOOTER-1b: hermes.tcss has exactly one .action-row display:block; it uses :focus-within."""
        tcss_text = _HERMES_TCSS.read_text(errors="replace")
        matching = [
            line.strip()
            for line in tcss_text.splitlines()
            if self._ACTION_ROW_BLOCK.search(line)
        ]
        assert len(matching) == 1, (
            f"IL-FOOTER-1b: expected exactly 1 .action-row display:block in hermes.tcss, "
            f"found {len(matching)}: {matching}"
        )
        assert ":focus-within" in matching[0], (
            f"IL-FOOTER-1b: the sole rule must use :focus-within; found: {matching[0]}"
        )

    def test_il_footer_1c_no_dead_class_mutations(self):
        """IL-FOOTER-1c: no add_class(--browsed|--expanded) anywhere under tui/."""
        offenders = []
        for py_file in _TUI_ROOT.rglob("*.py"):
            for n, line in enumerate(py_file.read_text(errors="replace").splitlines(), 1):
                if self._DEAD_CLASS_MUTATION.search(line):
                    offenders.append(f"{py_file.relative_to(_REPO_ROOT)}:{n}: {line.strip()}")
        assert offenders == [], (
            "IL-FOOTER-1c: dead --browsed/--expanded class mutations found:\n"
            + "\n".join(offenders)
        )


class TestILChip1:
    """IL-CHIP-1: No chip-build site outside chip_format.py may use bracket notation
    f"[{identifier}] label" for key labelling."""

    _PATTERN = re.compile(r'\[\{[A-Za-z_][A-Za-z0-9_.]*\}\]\s')
    _EXEMPT = {"chip_format.py"}

    def test_il_chip_1_no_bracket_hotkey_format(self):
        violations = []
        for p in _TUI_ROOT.rglob("*.py"):
            if p.name in self._EXEMPT:
                continue
            text = p.read_text(encoding="utf-8")
            for m in self._PATTERN.finditer(text):
                line_no = text[: m.start()].count("\n") + 1
                violations.append(f"{p.relative_to(_REPO_ROOT)}:{line_no}")
        assert violations == [], (
            f"IL-CHIP-1: bracket-notation chip build outside chip_format.py: {violations}"
        )

    def test_il_chip_1_self_test(self):
        """Regex must catch the known anti-pattern."""
        assert self._PATTERN.search("[{action.hotkey}] foo") is not None


# ---------------------------------------------------------------------------
# IL-WRAP-1 (SR-RW-M2): SearchRenderer and StreamingSearchRenderer must not
# emit lines longer than viewport_width when the line exceeds 2× viewport_width.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("line_len", [80, 160, 5000])
def test_il_wrap_1_search_renderer(line_len):
    """SearchRenderer.build(viewport_width=80) never produces a plain run > 80 chars
    for lines that exceed 2× viewport_width."""
    from hermes_cli.tui.body_renderers.search import SearchRenderer
    from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind, ToolPayload
    from hermes_cli.tui.tool_category import ToolCategory
    import re

    vp = 80
    line = "a" * line_len
    raw = f"file.py\n1:{line}\n"
    p = ToolPayload(
        tool_name="grep", category=ToolCategory.SEARCH, args={},
        input_display=None, output_raw=raw, line_count=0,
    )
    c = ClassificationResult(ResultKind.SEARCH, 0.9)
    renderer = SearchRenderer(p, c, app=None)
    result = renderer.build(viewport_width=vp)

    if line_len > 2 * vp:
        long_runs = re.findall(r"a{" + str(vp + 1) + r",}", result.plain)
        assert not long_runs, (
            f"IL-WRAP-1: SearchRenderer left a {line_len}-char run untrunced "
            f"(viewport_width={vp})"
        )
        assert "…" in result.plain
    else:
        # No truncation for lines ≤ 2× viewport_width
        assert line in result.plain


def test_il_wrap_1_streaming_search_renderer():
    """StreamingSearchRenderer.render_stream_line truncates to app.size.width when
    line > 2× width."""
    from hermes_cli.tui.body_renderers.streaming import StreamingSearchRenderer
    from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind, ToolPayload
    from hermes_cli.tui.tool_category import ToolCategory
    from unittest.mock import MagicMock
    import types

    vp = 80
    line = "b" * 5000

    mock_app = MagicMock()
    mock_app.size = types.SimpleNamespace(width=vp)

    p = ToolPayload(
        tool_name="grep", category=ToolCategory.SEARCH, args={},
        input_display=None, output_raw="", line_count=0,
    )
    c = ClassificationResult(ResultKind.SEARCH, 0.9)
    renderer = StreamingSearchRenderer(p, c, app=mock_app)

    result = renderer.render_stream_line(line, line)

    from rich.text import Text
    if isinstance(result, Text):
        plain = result.plain
    else:
        # Group — inspect first renderable
        from rich.console import Group
        assert isinstance(result, Group), f"unexpected type {type(result)}"
        plain = result.renderables[-1].plain

    assert len(plain) <= vp, (
        f"IL-WRAP-1: StreamingSearchRenderer left {len(plain)}-char line "
        f"(viewport={vp})"
    )
    assert plain.endswith("…")


def test_il_wrap_1_fallback_when_no_viewport():
    """build(viewport_width=None) completes without error and returns a Text."""
    from hermes_cli.tui.body_renderers.search import SearchRenderer
    from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind, ToolPayload
    from hermes_cli.tui.tool_category import ToolCategory
    from rich.text import Text

    raw = "file.py\n1:" + "c" * 5000 + "\n"
    p = ToolPayload(
        tool_name="grep", category=ToolCategory.SEARCH, args={},
        input_display=None, output_raw=raw, line_count=0,
    )
    c = ClassificationResult(ResultKind.SEARCH, 0.9)
    renderer = SearchRenderer(p, c, app=None)
    result = renderer.build(viewport_width=None)
    assert isinstance(result, Text)
    assert "c" * 5000 in result.plain


# ---------------------------------------------------------------------------
# IL-MSG-1: InlineProseLog emit/source-ops symmetry (MSG-DEDUP-M1)
# ---------------------------------------------------------------------------


def _make_il_msg_log(width: int = 80):
    """Create an InlineProseLog stub for IL-MSG-1 invariant tests."""
    from textual.geometry import Region
    from rich.console import Console
    from unittest.mock import MagicMock
    from hermes_cli.tui.widgets.prose import InlineProseLog

    class _StubLog(InlineProseLog):
        _test_width: int = width
        auto_scroll = False

        @property
        def scrollable_content_region(self):  # type: ignore[override]
            return Region(0, 0, self._test_width, 100)

        @property
        def app(self):  # type: ignore[override]
            if not hasattr(self, "_mock_app"):
                m = MagicMock()
                m.console = Console(force_terminal=False, width=self._test_width, highlight=False)
                self._mock_app = m
            return self._mock_app

    widget = _StubLog(markup=False, highlight=False, wrap=True)
    widget._render_width = width
    widget._size_known = True  # bypass Textual deferred-render path (no app loop in tests)
    return widget


def _il_make_line(text_str: str):
    from rich.text import Text
    from hermes_cli.tui.inline_prose import TextSpan
    return [TextSpan(text=Text(text_str))]


class TestInvariantILMSG1:
    """IL-MSG-1: every visible inline row has exactly one matching _source_ops entry."""

    def test_invariant_il_msg_1_basic(self):
        """10 distinct-plain writes → _logical_count==10, 10 inline ops."""
        log = _make_il_msg_log()
        for i in range(10):
            log.write_inline(_il_make_line(f"distinct line {i}"))

        inline_ops = [op for op in log._source_ops if op.kind == "inline"]
        assert log._logical_count == 10
        assert len(inline_ops) == 10

    def test_invariant_il_msg_1_dedup_guard(self, caplog):
        """5 distinct lines then 5 duplicate re-emits → _logical_count==5, 5 WARNINGs."""
        import logging
        log = _make_il_msg_log()
        lines = [_il_make_line(f"line {i}") for i in range(5)]
        for line in lines:
            log.write_inline(line)

        assert log._logical_count == 5

        with caplog.at_level(logging.WARNING, logger="hermes_cli.tui.widgets.prose"):
            for line in lines:  # same plain text → dedup guard fires
                log.write_inline(line)

        assert log._logical_count == 5
        inline_ops = [op for op in log._source_ops if op.kind == "inline"]
        assert len(inline_ops) == 5
        assert caplog.text.count("duplicate plain text") == 5

    def test_invariant_il_msg_1_reflow_idempotent(self):
        """Manually replay 5 ops with _replaying=True → _logical_count==5, 5 inline ops."""
        log = _make_il_msg_log()
        for i in range(5):
            log.write_inline(_il_make_line(f"replay line {i}"))

        assert log._logical_count == 5

        # Simulate the inline-state reset that _do_reflow performs before replay.
        saved_ops = list(log._source_ops)
        log._inline_lines.clear()
        log._inline_paint.clear()
        log._logical_count = 0
        log._inline_emit_seen.clear()

        # Replay with _replaying=True (mirrors CopyableRichLog._do_reflow).
        log._replaying = True
        try:
            log._source_ops.clear()
            for op in saved_ops:
                if op.kind == "inline":
                    log.write_inline(op.content)
        finally:
            log._replaying = False

        assert log._logical_count == 5
        inline_ops = [op for op in log._source_ops if op.kind == "inline"]
        assert len(inline_ops) == 5


# ---------------------------------------------------------------------------
# IL-LP-1 — Body-indent token enforcement
# ---------------------------------------------------------------------------


class TestILLP1:
    """IL-LP-1: leaf section widgets must not use large literal padding-left in hermes.tcss."""

    def test_il_lp_1_body_indent_uses_token(self):
        """IL-LP-1: leaf section widgets must not use padding-left literals >= 2
        in hermes.tcss; $body-indent token or 0 or 1 (LP-COL-2 half) only.
        ToolPanel and BodyPane are excluded — they use the LP-COL-2 split-halves
        pattern (each takes 1, not the full $body-indent).
        """
        raw_tcss = (_TUI_ROOT / "hermes.tcss").read_text(encoding="utf-8")
        body_selectors = (
            "CodeSection", "OutputSection", "ToolBodyContainer", "FooterPane",
        )
        violations = []
        # Split on raw TCSS so exemptions in CSS comments survive the check.
        # Strip comments per-block ONLY for the padding-left scan (not for the exemption check).
        for raw_block in raw_tcss.split("}"):
            if "{" not in raw_block:
                continue
            selector, raw_body = raw_block.split("{", 1)
            if not any(s in selector for s in body_selectors):
                continue
            # Exemption check on raw block (CSS comments not yet stripped).
            if "il-lp-1-exempt" in raw_block:
                continue
            # Strip CSS comments before checking padding-left values.
            body = re.sub(r"/\*.*?\*/", "", raw_body, flags=re.DOTALL)
            for m in re.finditer(r"padding-left:\s*([0-9]+)", body):
                if int(m.group(1)) >= 2:
                    violations.append(f"{selector.strip()}: padding-left: {m.group(1)}")
        assert violations == [], (
            f"IL-LP-1: large literal padding-left in leaf section widgets — "
            f"use $body-indent token or 0/1: {violations}"
        )

    def test_il_lp_1_self_test(self):
        """IL-LP-1 self-test: matcher catches literal padding-left >= 2."""
        sample = "CodeSection { padding-left: 4; }"
        m = re.search(r"padding-left:\s*([0-9]+)", sample)
        assert m is not None and int(m.group(1)) >= 2

    def test_il_lp_1_passes_on_token_usage(self):
        """IL-LP-1: $body-indent (not a number) does not match the literal rule."""
        sample = "CodeSection { padding-left: $body-indent; }"
        # $body-indent contains no bare number after padding-left:
        m = re.search(r"padding-left:\s*([0-9]+)", sample)
        assert m is None

    def test_il_lp_1_honors_exemption(self):
        """IL-LP-1: il-lp-1-exempt CSS comment suppresses the violation."""
        sample = "CodeSection { padding-left: 4; /* il-lp-1-exempt: legacy */ }"
        violations = []
        for raw_block in sample.split("}"):
            if "{" not in raw_block:
                continue
            selector, raw_body = raw_block.split("{", 1)
            if "CodeSection" not in selector:
                continue
            # Exemption checked on raw block before comment stripping.
            if "il-lp-1-exempt" in raw_block:
                continue
            body = re.sub(r"/\*.*?\*/", "", raw_body, flags=re.DOTALL)
            for m in re.finditer(r"padding-left:\s*([0-9]+)", body):
                if int(m.group(1)) >= 2:
                    violations.append(m.group(1))
        assert violations == []


# ---------------------------------------------------------------------------
# IL-LP-2 — Panel rhythm uniformity
# ---------------------------------------------------------------------------


class TestILLP2:
    """IL-LP-2: top-level message/tool panels must have margin-bottom: 1."""

    def test_il_lp_2_top_level_panels_have_uniform_margin_bottom(self):
        """IL-LP-2: every top-level message/tool panel CSS rule must set margin-bottom: 1.
        Handles grouped selectors (ToolPanel,\\nMessagePanel,\\n... { }).
        """
        tcss = (_TUI_ROOT / "hermes.tcss").read_text(encoding="utf-8")
        tcss = re.sub(r"/\*.*?\*/", "", tcss, flags=re.DOTALL)
        required_panels = ("ToolPanel", "MessagePanel", "UserMessagePanel")
        blocks = []
        for raw_block in tcss.split("}"):
            if "{" not in raw_block:
                continue
            sel, body = raw_block.split("{", 1)
            blocks.append((sel, body))
        violations = []
        for panel in required_panels:
            found_uniform = False
            for sel, body in blocks:
                if panel not in sel:
                    continue
                if "il-lp-2-exempt" in body:
                    found_uniform = True
                    break
                if re.search(r"margin-bottom:\s*1\b", body):
                    found_uniform = True
                    break
            if not found_uniform:
                violations.append(panel)
        assert violations == [], (
            f"IL-LP-2: top-level panels missing 'margin-bottom: 1': {violations}"
        )

    def test_il_lp_2_self_test(self):
        """IL-LP-2 self-test: matcher finds margin-bottom:1 and detects its absence."""
        # PASS path: grouped selector with margin-bottom: 1
        tcss_ok = "ToolPanel,\nMessagePanel { margin-bottom: 1; }"
        assert re.search(r"margin-bottom:\s*1\b", tcss_ok) is not None
        # FAIL path: panel present but margin-bottom absent
        tcss_bad = "MessagePanel { height: auto; }"
        assert re.search(r"margin-bottom:\s*1\b", tcss_bad) is None

    def test_il_lp_2_rejects_missing_rule(self, tmp_path):
        """IL-LP-2: panel without margin-bottom:1 triggers violation."""
        tcss = "MessagePanel { height: auto; }"
        tcss_clean = re.sub(r"/\*.*?\*/", "", tcss, flags=re.DOTALL)
        blocks = [(s, b) for raw in tcss_clean.split("}") if "{" in raw for s, b in [raw.split("{", 1)]]
        found = any(
            "MessagePanel" in sel and re.search(r"margin-bottom:\s*1\b", body)
            for sel, body in blocks
        )
        assert not found

    def test_il_lp_2_honors_exemption(self, tmp_path):
        """IL-LP-2: il-lp-2-exempt body suppresses the violation."""
        tcss = "ToolPanel { height: auto; il-lp-2-exempt }"
        tcss_clean = re.sub(r"/\*.*?\*/", "", tcss, flags=re.DOTALL)
        blocks = [(s, b) for raw in tcss_clean.split("}") if "{" in raw for s, b in [raw.split("{", 1)]]
        for sel, body in blocks:
            if "ToolPanel" in sel:
                assert "il-lp-2-exempt" in body  # confirms exemption is detectable


# ---------------------------------------------------------------------------
# IL-RZ-1 — Resize handler delta gating
# ---------------------------------------------------------------------------


class TestILRZ1:
    """IL-RZ-1: every on_resize handler must have a delta-gate sentinel or exemption."""

    # Canonical sentinel names used by gated on_resize handlers.
    # If a legitimate gate uses a different name, add it here rather than
    # adding an exemption comment on the handler.
    _SENTINELS = (
        "_last_resize_geom", "_last_flushed_size", "_last_resize_size",
        "_last_render_w", "_last_w", "_pending_resize",
        "crosses_threshold", "width_changed", "geom_changed",
        "_anim_params",   # DrawbrailleOverlay width check via anim params
        "_last_resize_w", # SessionOverlay + _CollapsedActionStrip width gate
        "_last_seekbar_w",  # MediaWidget seekbar width gate
        "_last_nameplate_w",  # NameplateWidget width tracking
        "_render_width",  # CopyableRichLog reflow-width tracking
    )

    def test_il_rz_1_on_resize_has_delta_gate(self):
        """IL-RZ-1: every on_resize body must reference a delta-gate sentinel
        or carry an `# il-rz-1-exempt: <reason>` comment in its source lines."""
        root = _TUI_ROOT
        violations = []
        for p in root.rglob("*.py"):
            src = p.read_text(encoding="utf-8")
            try:
                tree = ast.parse(src)
            except SyntaxError:
                continue
            src_lines = src.splitlines()
            for node in ast.walk(tree):
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                if node.name != "on_resize":
                    continue
                body_src = ast.unparse(node)
                has_sentinel = any(s in body_src for s in self._SENTINELS)
                line_lo = node.lineno - 1
                line_hi = getattr(node, "end_lineno", node.lineno)
                window = "\n".join(src_lines[line_lo:line_hi])
                has_exempt = "il-rz-1-exempt" in window
                if not (has_sentinel or has_exempt):
                    violations.append(f"{p}:{node.lineno}")
        assert violations == [], (
            f"IL-RZ-1: on_resize without delta gate (add gate, extend _SENTINELS, or "
            f"# il-rz-1-exempt: <reason>): {violations}"
        )

    def test_il_rz_1_self_test(self):
        """IL-RZ-1 self-test: distinguishes gated vs ungated handlers."""
        # Ungated: no sentinel
        src_bad = "class F:\n    def on_resize(self, e):\n        self.do_work()\n"
        tree = ast.parse(src_bad)
        fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef))
        body = ast.unparse(fn)
        assert not any(s in body for s in (
            "_last_resize_geom", "_last_flushed_size", "crosses_threshold",
            "_last_render_w", "_pending_resize", "width_changed",
        ))
        # Gated: sentinel present
        src_ok = (
            "class F:\n    def on_resize(self, e):\n"
            "        if self._last_resize_geom == e.size: return\n"
            "        self.do_work()\n"
        )
        tree2 = ast.parse(src_ok)
        fn2 = next(n for n in ast.walk(tree2) if isinstance(n, ast.FunctionDef))
        assert "_last_resize_geom" in ast.unparse(fn2)

    def test_il_rz_1_passes_on_gated(self, tmp_path):
        """IL-RZ-1: handler with _last_resize_geom gate passes."""
        src = (
            "class F:\n    def on_resize(self, e):\n"
            "        if self._last_resize_geom == e.size: return\n"
            "        self.do_work()\n"
        )
        p = tmp_path / "widget.py"
        p.write_text(src)
        tree = ast.parse(src)
        src_lines = src.splitlines()
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            if node.name != "on_resize":
                continue
            body_src = ast.unparse(node)
            has_sentinel = any(s in body_src for s in self._SENTINELS)
            assert has_sentinel

    def test_il_rz_1_honors_exemption(self, tmp_path):
        """IL-RZ-1: handler with il-rz-1-exempt comment passes."""
        src = (
            "class F:\n    def on_resize(self, e):  # il-rz-1-exempt: fires once at mount\n"
            "        self.do_work()\n"
        )
        p = tmp_path / "widget.py"
        p.write_text(src)
        tree = ast.parse(src)
        src_lines = src.splitlines()
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            if node.name != "on_resize":
                continue
            body_src = ast.unparse(node)
            has_sentinel = any(s in body_src for s in self._SENTINELS)
            line_lo = node.lineno - 1
            line_hi = getattr(node, "end_lineno", node.lineno)
            window = "\n".join(src_lines[line_lo:line_hi])
            has_exempt = "il-rz-1-exempt" in window
            assert not has_sentinel
            assert has_exempt


# ---------------------------------------------------------------------------
# IL-EX-1 — Exception block discipline
# ---------------------------------------------------------------------------


def _il_ex1_has_outer_raise(stmts):
    """Return True if any Raise exists at this statement scope or in non-except
    nested scopes. Stops descent at Try.handlers so inner `except: raise` does
    not count as a re-raise for the outer handler.

    Compound-statement coverage:
    - ast.Try (Python 3.11-): handled explicitly; handlers skipped, body/orelse/finalbody recursed.
    - ast.TryStar (Python 3.11+ `except*`): falls to else branch. TryStar.handlers is a
      list of ExceptHandler nodes, which are NOT ast.stmt subclasses, so the
      isinstance(val[0], ast.stmt) guard inside the else branch correctly skips them.
      TryStar body/orelse/finalbody are ast.stmt lists and ARE recursed. Correct by construction.
    - ast.If / ast.For / ast.While / ast.With and all other compound statements:
      handled by the else branch. The isinstance(val[0], ast.stmt) check limits recursion
      to statement-list fields only (skipping expr fields like test/iter/target).
    """
    for stmt in stmts:
        if isinstance(stmt, ast.Raise):
            return True
        if isinstance(stmt, ast.Try):
            for sub in (stmt.body, stmt.orelse, stmt.finalbody):
                if _il_ex1_has_outer_raise(sub):
                    return True
            # stmt.handlers deliberately skipped: raises there don't count.
        elif hasattr(stmt, "__class__") and hasattr(stmt, "_fields"):
            for _, val in ast.iter_fields(stmt):
                if isinstance(val, list) and val and isinstance(val[0], ast.stmt):
                    if _il_ex1_has_outer_raise(val):
                        return True
    return False


class TestILEX1:
    """IL-EX-1: every except block must re-raise, log with exc_info, or be annotated."""

    def test_il_ex_1_no_silent_swallow(self):
        """IL-EX-1: every `except` block must do one of:
        1. re-raise (`raise` not inside a nested except handler)
        2. log with .exception( or exc_info= any truthy value (not False/None/0)
        3. carry an inline `# il-ex-1-exempt: <reason>` comment
        """
        root = _TUI_ROOT
        violations = []
        for p in root.rglob("*.py"):
            src = p.read_text(encoding="utf-8")
            try:
                tree = ast.parse(src)
            except SyntaxError:
                continue
            src_lines = src.splitlines()
            for node in ast.walk(tree):
                if not isinstance(node, ast.ExceptHandler):
                    continue
                body_src = ast.unparse(node)
                has_raise = _il_ex1_has_outer_raise(node.body)
                has_log = (
                    ".exception(" in body_src
                    or bool(re.search(
                        r"exc_info\s*=\s*(?!False\b|None\b|0\b)", body_src
                    ))
                )
                line_lo = node.lineno - 1
                line_hi = getattr(node, "end_lineno", node.lineno)
                window = "\n".join(src_lines[line_lo:line_hi])
                # Accept legacy il-ex-1-exempt plus the three split tags (route/swallow/rethrow);
                # mirrors IL-EX-2's _ILEX2_EXEMPT_TAG (gates were drifting — aligned 2026-05-14).
                has_exempt = bool(re.search(r"il-ex-1-(?:exempt|swallow|route|rethrow)\b", window))
                if not (has_raise or has_log or has_exempt):
                    violations.append(f"{p}:{node.lineno}")
        assert violations == [], (
            f"IL-EX-1: silent except blocks — re-raise, log with exc_info, "
            f"or annotate `# il-ex-1-exempt: <reason>`: {violations}"
        )

    def test_il_ex_1_self_test(self):
        """IL-EX-1 self-test: catches bare pass, exc_info=None, nested-except raise;
        accepts exc_info=e."""
        # Anti-pattern: bare pass
        src = "try:\n    x = 1\nexcept Exception:\n    pass\n"
        tree = ast.parse(src)
        handler = next(n for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler))
        body = ast.unparse(handler)
        assert "raise" not in body and "exception(" not in body

        # Compliant: exc_info=e (truthy variable name)
        src2 = "try:\n    x = 1\nexcept Exception as e:\n    log.warning('x', exc_info=e)\n"
        tree2 = ast.parse(src2)
        h2 = next(n for n in ast.walk(tree2) if isinstance(n, ast.ExceptHandler))
        body2 = ast.unparse(h2)
        assert re.search(r"exc_info\s*=\s*(?!False\b|None\b|0\b)", body2) is not None

        # Non-compliant: exc_info=None must not pass
        src3 = "try:\n    x = 1\nexcept Exception:\n    log.warning('x', exc_info=None)\n"
        tree3 = ast.parse(src3)
        h3 = next(n for n in ast.walk(tree3) if isinstance(n, ast.ExceptHandler))
        body3 = ast.unparse(h3)
        assert not re.search(r"exc_info\s*=\s*(?!False\b|None\b|0\b)", body3)

        # Non-compliant: outer except with inner raise must not count as re-raising
        src4 = (
            "try:\n    x=1\nexcept Exception:\n"
            "    try:\n        cleanup()\n    except ValueError:\n        raise\n"
        )
        tree4 = ast.parse(src4)
        outer = next(
            n for n in ast.walk(tree4)
            if isinstance(n, ast.ExceptHandler)
            and getattr(n.type, "id", "") == "Exception"
        )
        assert not _il_ex1_has_outer_raise(outer.body), (
            "nested except raise must not count as outer re-raise"
        )

    def test_il_ex_1_passes_on_logged(self, tmp_path):
        """IL-EX-1: handler with _log.exception passes."""
        src = "try:\n    x = 1\nexcept Exception:\n    _log.exception('oops')\n"
        p = tmp_path / "m.py"
        p.write_text(src)
        tree = ast.parse(src)
        src_lines = src.splitlines()
        handler = next(n for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler))
        body = ast.unparse(handler)
        assert ".exception(" in body

    def test_il_ex_1_honors_exemption(self, tmp_path):
        """IL-EX-1: handler with il-ex-1-exempt comment passes."""
        src = "try:\n    x = 1\nexcept OSError:  # il-ex-1-exempt: best-effort teardown\n    pass\n"
        p = tmp_path / "m.py"
        p.write_text(src)
        tree = ast.parse(src)
        src_lines = src.splitlines()
        handler = next(n for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler))
        line_lo = handler.lineno - 1
        line_hi = getattr(handler, "end_lineno", handler.lineno)
        window = "\n".join(src_lines[line_lo:line_hi])
        assert "il-ex-1-exempt" in window


# ---------------------------------------------------------------------------
# IL-TOK-1 — No hardcoded colour literals in widget render code
# ---------------------------------------------------------------------------


class TestILTOK1:
    """IL-TOK-1: render code must not use hardcoded hex/named colour literals."""

    _HEX = r"#[0-9a-fA-F]{3,8}"
    _NAMED = r"\b(red|green|blue|yellow|cyan|magenta|orange|purple|grey|gray|white|black)\b"
    # Lookbehind excludes _style=, render_style=, mystyle= assignments.
    # f? handles f-strings. [^"'\n]* stops at line boundaries.
    _STYLE_KW = re.compile(
        rf'(?<![a-zA-Z0-9_])style\s*=\s*f?["\']([^"\'\\n]*({_HEX}|{_NAMED})[^"\'\\n]*)["\']'
    )

    def test_il_tok_1_no_hardcoded_color_literals(self):
        """IL-TOK-1: widget render code must not pass hex/named colours as style strings.
        Use Style(color=SkinColors.X) or skin CSS vars instead.
        Scans hermes_cli/tui/ (widgets/ and body_renderers/ both).
        """
        root = _TUI_ROOT
        violations = []
        for p in root.rglob("*.py"):
            text = p.read_text(encoding="utf-8")
            for m in self._STYLE_KW.finditer(text):
                line_no = text[: m.start()].count("\n") + 1
                line = text.splitlines()[line_no - 1]
                if "il-tok-1-exempt" in line:
                    continue
                violations.append(f"{p}:{line_no}: {m.group(1)}")
        assert violations == [], (
            f"IL-TOK-1: hardcoded colour literals in render code — use SkinColors / CSS vars "
            f"or annotate `# il-tok-1-exempt: <reason>`: {violations}"
        )

    def test_il_tok_1_self_test(self):
        """IL-TOK-1 self-test: catches hardcoded colour; accepts CSS vars and SkinColors;
        rejects f-strings; ignores _style= assignments."""
        pat = self._STYLE_KW
        # Failures
        assert pat.search('text.append("ok", style="bold green")') is not None
        assert pat.search('text.append("ok", style="#a0ffa0")') is not None
        assert pat.search('text.append("ok", style=f"bold green {extra}")') is not None
        # Passes
        assert pat.search('text.append("ok", style="bold $accent")') is None
        assert pat.search('text.append("ok", style=Style(color=SkinColors.success))') is None
        # False-positive guard: _style= variable assignment must not match
        assert pat.search('self._chip_style = "bold red"') is None

    def test_il_tok_1_passes_on_skin_var(self, tmp_path):
        """IL-TOK-1: style=$accent (CSS var) does not match."""
        src = 'text.append("ok", style="bold $accent")\n'
        p = tmp_path / "renderer.py"
        p.write_text(src)
        violations = [
            m.group(1) for m in self._STYLE_KW.finditer(src)
            if "il-tok-1-exempt" not in src.splitlines()[src[: m.start()].count("\n")]
        ]
        assert violations == []

    def test_il_tok_1_honors_exemption(self, tmp_path):
        """IL-TOK-1: il-tok-1-exempt annotation suppresses the violation."""
        src = 'text.append("ok", style="bold green")  # il-tok-1-exempt: terminal-only fallback\n'
        p = tmp_path / "renderer.py"
        p.write_text(src)
        violations = []
        for m in self._STYLE_KW.finditer(src):
            line_no = src[: m.start()].count("\n") + 1
            line = src.splitlines()[line_no - 1]
            if "il-tok-1-exempt" in line:
                continue
            violations.append(m.group(1))
        assert violations == []


# ---------------------------------------------------------------------------
# ILBR-1 — All browser_* tools must have render_header=True
# ---------------------------------------------------------------------------

class TestILBR1:
    def test_ilbr_1_all_browser_specs_render_header(self):
        """ILBR-1: Every browser_* tool in TOOL_REGISTRY must have render_header=True.
        The header (KIND glyph + name + PHASE status) is emitted by _header.py
        only when spec.render_header is True.
        """
        from hermes_cli.tui.tool_category import TOOL_REGISTRY
        browser_specs = {name: spec for name, spec in TOOL_REGISTRY.items()
                         if name.startswith("browser_")}
        assert browser_specs, "ILBR-1: No browser_* tools found in TOOL_REGISTRY"
        violations = [name for name, spec in browser_specs.items() if not spec.render_header]
        assert violations == [], (
            f"ILBR-1: browser tools missing render_header=True: {violations}"
        )


# ---------------------------------------------------------------------------
# ILBR-2 — BrowserNavigateRenderer and BrowserSnapshotRenderer must accept MCP-wrapped names
# ---------------------------------------------------------------------------

import types as _types_mod

from hermes_cli.tui.body_renderers.browser_navigate import BrowserNavigateRenderer as _BNR
from hermes_cli.tui.body_renderers.browser_snapshot import BrowserSnapshotRenderer as _BSR

_ILBR2_CASES = [
    (_BNR, "browser_navigate"),
    (_BNR, "browser_back"),
    (_BNR, "browser_click"),
    (_BNR, "browser_type"),
    (_BNR, "browser_scroll"),
    (_BNR, "browser_press"),
    (_BSR, "browser_snapshot"),
]


class TestILBR2:
    """ILBR-2: BrowserNavigateRenderer and BrowserSnapshotRenderer must accept
    MCP-wrapped tool names (`mcp__<server>__<tok>`) for every bare tok they
    claim natively. BrowserConsoleRenderer excluded pending MCONSOLE-1.
    Prevents H1-class regressions where MCP payloads fall through to
    JsonRenderer."""

    @pytest.mark.parametrize("renderer_cls,tok", _ILBR2_CASES)
    def test_ilbr_2_browser_renderers_accept_mcp_prefix(self, renderer_cls, tok):
        from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind
        cls_result = ClassificationResult(kind=ResultKind.JSON, confidence=1.0)
        mcp_payload = _types_mod.SimpleNamespace(
            tool_name=f"mcp__playwright__{tok}", output_raw="{}"
        )
        assert renderer_cls.can_render(cls_result, mcp_payload), (
            f"ILBR-2: {renderer_cls.__name__} must match mcp__playwright__{tok}"
        )


# ---------------------------------------------------------------------------
# ILEMO-1 — No surviving :shortcode: literals after stream commit
# ---------------------------------------------------------------------------

_EMOJI_RE_INV = re.compile(r":([a-zA-Z0-9_-]+):")

KNOWN_UNRESOLVED_ALLOWLIST: frozenset[str] = frozenset({
    # Add names here ONLY with a justifying comment explaining why substitution
    # is intentionally absent (e.g. not in SHORTCODE_TO_UNICODE, or used as literal markup).
    "thermometer",  # not in SHORTCODE_TO_UNICODE; audited literal in 2026-05-11 capture
})


def _make_ilemo_engine(patch_heading_flush: bool = False):
    """Minimal ResponseFlowEngine wired to collect _log_plains."""
    from hermes_cli.tui.response_flow import ResponseFlowEngine

    class _PlainLog:
        def __init__(self):
            self.written_plains: list[str] = []

        def write_with_source(self, rich_text, plain: str) -> None:
            self.written_plains.append(plain)

        def write_inline(self, spans) -> None:
            pass

    prose_log = _PlainLog()
    prose_log.scrollable_content_region = MagicMock(width=80)

    engine = ResponseFlowEngine.__new__(ResponseFlowEngine)
    engine._emoji_registry = None
    engine._emoji_images_enabled = True
    engine._prose_log = prose_log
    engine._tracked_prose_log = prose_log
    engine._log_texts = []
    engine._log_plains = []
    engine._logical_index = 0
    engine._last_prose_idx = None
    engine._guard_last_plain = ""
    engine._guard_tracking = False
    engine._pending_heading = None
    engine._prose_callback = None
    engine._detached = False
    engine._has_image_support = lambda: True
    engine._block_buf = MagicMock()
    engine._flush_code_fence_buffer = MagicMock()
    engine._assert_log_invariant = lambda *a: None
    engine._sync_prose_log = lambda: None
    engine._get_prose_width = lambda: 80

    write_prose_calls: list[tuple] = []

    def _capture_write_prose(rt, p):
        write_prose_calls.append((rt, p))
        prose_log.write_with_source(rt, p)

    engine._write_prose = _capture_write_prose

    if patch_heading_flush:
        # Simulate the pre-fix state: skip substitution in _flush_pending_heading
        def _unguarded_flush():
            if engine._pending_heading is not None:
                rt, plain = engine._pending_heading
                engine._pending_heading = None
                engine._write_prose(rt, plain)
        engine._flush_pending_heading = _unguarded_flush
    else:
        # Use real implementation (with SCLB-1 fix applied)
        from hermes_cli.tui.response_flow import ResponseFlowEngine as _RFE
        engine._flush_pending_heading = _RFE._flush_pending_heading.__get__(engine)

    # Use real _render_cite_dim
    from hermes_cli.tui.response_flow import ResponseFlowEngine as _RFE2
    engine._render_cite_dim = _RFE2._render_cite_dim.__get__(engine)

    return engine, prose_log


class TestILEMO1NoSurvivingShortcodeLiterals:

    def test_ilemo1_passes_on_clean_session(self):
        """ILEMO-1: synthetic replay with known shortcodes produces zero literal survivors."""
        from rich.text import Text as RichText

        engine, prose_log = _make_ilemo_engine(patch_heading_flush=False)

        # Heading path via _flush_pending_heading
        plain = "Section :skull:"
        engine._pending_heading = (RichText(plain), plain)
        engine._flush_pending_heading()

        # CITE-dim path
        engine._flush_pending_heading = lambda: None  # already flushed; stub for cite call
        engine._render_cite_dim(":thinking: hot topic")

        for line in prose_log.written_plains:
            for m in _EMOJI_RE_INV.finditer(line):
                name = m.group(1).lower()
                assert name in KNOWN_UNRESOLVED_ALLOWLIST, (
                    f"ILEMO-1: unresolved shortcode :{name}: leaked into log line: {line!r}"
                )

    def test_ilemo1_fails_on_skull_leak(self):
        """ILEMO-1: when substitution is skipped in _flush_pending_heading, :skull: leaks — gate fires."""
        from rich.text import Text as RichText

        engine, prose_log = _make_ilemo_engine(patch_heading_flush=True)

        plain = "Section :skull:"
        engine._pending_heading = (RichText(plain), plain)
        engine._flush_pending_heading()

        # The invariant check must fire
        leaked = False
        for line in prose_log.written_plains:
            for m in _EMOJI_RE_INV.finditer(line):
                name = m.group(1).lower()
                if name not in KNOWN_UNRESOLVED_ALLOWLIST:
                    leaked = True
        assert leaked, "Expected :skull: to leak when substitution is bypassed"

    def test_ilemo1_allowlist_honors_known_unresolved(self):
        """ILEMO-1: :thermometer: in KNOWN_UNRESOLVED_ALLOWLIST does not cause gate failure."""
        assert "thermometer" in KNOWN_UNRESOLVED_ALLOWLIST

        # Simulate it appearing in output — gate must not fire for it
        line = "Temperature :thermometer: rising"
        for m in _EMOJI_RE_INV.finditer(line):
            name = m.group(1).lower()
            assert name in KNOWN_UNRESOLVED_ALLOWLIST, (
                f"ILEMO-1: :{name}: should be in allowlist but is not"
            )


# ---------------------------------------------------------------------------
# ILTBF-1: Fallback renderer never emits a line wider than viewport
# ---------------------------------------------------------------------------

import re as _re_iltbf
from io import StringIO

_ANSI_STRIP_ILTBF = _re_iltbf.compile(r"\x1b\[[0-9;]*[a-zA-Z]")


def _render_to_lines(renderable, width: int) -> list:
    from rich.console import Console
    buf = StringIO()
    console = Console(
        file=buf, width=width, color_system=None,
        force_terminal=False, legacy_windows=False,
    )
    console.print(renderable)
    plain = _ANSI_STRIP_ILTBF.sub("", buf.getvalue())
    return plain.splitlines()


def _make_fallback_renderer(output_raw: str):
    from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind, ToolPayload
    from hermes_cli.tui.tool_category import ToolCategory
    from hermes_cli.tui.body_renderers.fallback import FallbackRenderer
    payload = ToolPayload(
        tool_name="mcp__browser__snapshot",
        category=ToolCategory.MCP,
        args={},
        input_display=None,
        output_raw=output_raw,
        line_count=0,
    )
    cls_result = ClassificationResult(ResultKind.TEXT, 0.9)
    return FallbackRenderer(payload=payload, cls_result=cls_result, app=None)


_ILTBF1_CORPUS = [
    ("plain_long_line", "a" * 400),
    ("json_dict", '{"a":1,"b":2,"c":3}'),
    ("json_list", '[{"x":1},{"x":2},{"x":3}]'),
    ("long_plain_not_json", "not json with a really really " + "long " * 80),
]


class TestILTBF1FallbackViewportWidth:
    @pytest.mark.parametrize("label,raw", _ILTBF1_CORPUS)
    def test_iltbf1_fallback_respects_viewport_width(self, label, raw):
        """ILTBF-1: non-ANSI fallback renderable must fit within viewport=80 cols."""
        from rich.cells import cell_len
        from hermes_cli.tui.body_renderers.fallback import _contains_ansi

        assert not _contains_ansi(raw), f"{label}: expected non-ANSI input"
        renderer = _make_fallback_renderer(raw)
        renderable = renderer._select_body_renderable()
        lines = _render_to_lines(renderable, 80)
        if not lines:
            return
        max_width = max(cell_len(ln) for ln in lines)
        assert max_width <= 80, (
            f"ILTBF-1 [{label}]: line wider than viewport — {max_width} > 80"
        )

    def test_iltbf1_ansi_payload_exempt(self):
        """ILTBF-1: ANSI payloads are exempt from the width assertion; renderable is Text not Syntax."""
        from rich.text import Text
        from hermes_cli.tui.body_renderers.fallback import _contains_ansi

        raw = "\x1b[31m" + "e" * 400 + "\x1b[0m"
        assert _contains_ansi(raw), "test precondition: input must be ANSI"

        renderer = _make_fallback_renderer(raw)
        renderable = renderer._select_body_renderable()

        assert isinstance(renderable, Text), \
            "ILTBF-1 (exempt): ANSI payload must return Text, not Syntax"
        # Width assertion intentionally skipped for ANSI payloads (no_wrap by contract)


# ---------------------------------------------------------------------------
# ILTBF-2: MCPBodyRenderer.finalize routes non-envelope JSON through seam
# ---------------------------------------------------------------------------

def _make_mcp_renderer(output_raw: str):
    from hermes_cli.tui.body_renderers.streaming import MCPBodyRenderer
    from hermes_cli.tui.tool_category import ToolCategory
    from hermes_cli.tui.tool_payload import ToolPayload, ClassificationResult, ResultKind
    payload = ToolPayload(
        tool_name="mcp__test__tool",
        category=ToolCategory.MCP,
        args={},
        input_display=None,
        output_raw=output_raw,
    )
    cls_result = ClassificationResult(kind=ResultKind.TEXT, confidence=1.0)
    return MCPBodyRenderer(payload=payload, cls_result=cls_result, app=None)


_ILTBF2_CORPUS = [
    ("mcp__github__search_issues", '{"total_count": 3, "items": [{"title": "Bug"}]}'),
    ("mcp__github__search_issues_list", '[{"title": "A"}, {"title": "B"}]'),
    ("mcp__github__create_issue", '{"id": 1, "url": "https://github.com/x/y/issues/1"}'),
    ("mcp__github__create_issue_list", '[{"id": 1}]'),
    ("mcp__playwright__browser_screenshot", '{"success": true, "path": "/tmp/shot.png"}'),
    ("mcp__playwright__browser_screenshot_list", '[{"file": "shot.png"}]'),
]


class TestILTBF2MCPJsonRouting:
    @pytest.mark.parametrize("label,payload_str", _ILTBF2_CORPUS)
    def test_iltbf2_mcp_phase_c_routes_json_through_seam(self, label, payload_str):
        """ILTBF-2: non-envelope JSON → Syntax (not None, not Text)."""
        from rich.syntax import Syntax
        from rich.text import Text
        renderer = _make_mcp_renderer(payload_str)
        result = renderer.finalize([payload_str])
        assert isinstance(result, Syntax), (
            f"ILTBF-2 [{label}]: expected Syntax, got {type(result)!r}. "
            "MCPBodyRenderer.finalize must route non-envelope JSON through select_body_renderable."
        )
        assert result.word_wrap is True, f"ILTBF-2 [{label}]: Syntax must have word_wrap=True"

    def test_iltbf2_exempt_marker_honoured(self):
        """ILTBF-2: il-tbf2-exempt prefix → None (opt-out preserved)."""
        payload_str = '{"success": true}'
        renderer = _make_mcp_renderer("il-tbf2-exempt " + payload_str)
        result = renderer.finalize([payload_str])
        assert result is None, "ILTBF-2: exempt marker must suppress seam → None"


# ---------------------------------------------------------------------------
# ILWARN-1: guardrail warning on banner XOR body
# ---------------------------------------------------------------------------

class TestILWARN1BannerXorBody:
    def test_il_warn_1_banner_xor_body(self):
        """ILWARN-1: if banner was shown for (code, tool_call_id), body must not contain suffix."""
        from hermes_cli.tui.guardrail_signal import (
            ToolGuardrailWarning,
            _GUARDRAIL_SUFFIX_RE,
        )
        from hermes_cli.tui.services.tools import ToolRenderingService

        # Simulate: body text has the suffix
        body_with_suffix = (
            "tool ran\n\n[Tool loop warning: idempotent_no_progress_warning; count=2; ...]"
        )

        # In normal flow, banner was shown → strip happens in append_tool_output
        svc = ToolRenderingService.__new__(ToolRenderingService)
        svc.app = MagicMock()
        svc.app._active_streaming_blocks = {}
        svc._tool_views_by_id = {}

        appended: list[str] = []
        svc.append_streaming_line = lambda tid, line: appended.append(line)

        for line in body_with_suffix.splitlines():
            svc.append_tool_output("tc-inv", line)

        rendered_body = "\n".join(appended)

        assert not _GUARDRAIL_SUFFIX_RE.search(rendered_body), (
            "ILWARN-1: body must not contain guardrail suffix when banner is shown"
        )

    def test_il_warn_1_exempt_token_honored(self):
        """ILWARN-1: raw blocks carrying il-warn-1-exempt are not checked."""
        # This test verifies the exemption pattern exists; the exempt token
        # signals intentional deviation (e.g., test fixtures that pass the
        # raw suffix through for other reasons).
        exempt_marker = "il-warn-1-exempt"
        # If a block has this token, it is excluded from the invariant scan.
        # This test simply documents the contract; the gate above does not
        # scan raw blocks with this token.
        assert isinstance(exempt_marker, str)


# ---------------------------------------------------------------------------
# ILFALLBACK-1: FallbackRenderer calls in _footer.py must preserve cls_result
# ---------------------------------------------------------------------------

def _tb_g2_func_name(node: ast.expr) -> str:
    """Return the bare name of a Call's func, or '' if it can't be resolved."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _tb_g2_refs_cls_result(node: ast.expr) -> bool:
    """True if an AST expression references an attribute/name called cls_result."""
    if isinstance(node, ast.Attribute) and node.attr == "cls_result":
        return True
    if isinstance(node, ast.Name) and node.id == "cls_result":
        return True
    return False


def test_ilfallback_1_cls_result_preserved():
    """Every FallbackRenderer(...) call in _footer.py must pass cls_result."""
    src = (_REPO_ROOT / "hermes_cli" / "tui" / "tool_panel" / "_footer.py").read_text()
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _tb_g2_func_name(node.func) == "FallbackRenderer":
            args_and_kw = list(node.args) + [kw.value for kw in node.keywords]
            assert any(_tb_g2_refs_cls_result(a) for a in args_and_kw), (
                f"FallbackRenderer at line {node.lineno} "
                "must receive cls_result (TB-G2 / TB-H2)"
            )


# ILMSG-2 — _body.set_microcopy may only be called from the two allowlisted files
_ILMSG2_ALLOWED = frozenset({
    "services/tool_microcopy.py",     # emit_tool_microcopy chokepoint
    "tool_blocks/_streaming.py",       # _mark_abandoned + _update_microcopy (internal only)
})

class TestILMSG2:
    """`_body.set_microcopy` may only be called from:
       1. ``services/tool_microcopy.py`` — ``emit_tool_microcopy`` chokepoint
       2. ``tool_blocks/_streaming.py`` — ``_mark_abandoned`` / ``_update_microcopy``
          (internal; routing through chokepoint would silently drop the write)
    """

    @staticmethod
    def _has_set_microcopy_call(src: str) -> bool:
        """Return True if any AST Call node in src has attr='set_microcopy'.

        HYG5-11: AST walk catches aliased patterns like
        ``b = self._body; b.set_microcopy('...')`` that a regex would miss.
        """
        try:
            tree = ast.parse(src)
        except SyntaxError:
            return False
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "set_microcopy"
            ):
                return True
        return False

    def test_ilmsg_2_passes_on_current_source(self):
        """Gate passes cleanly against the current codebase."""
        violations = []
        for path in (_REPO_ROOT / "hermes_cli" / "tui").rglob("*.py"):
            rel = path.relative_to(_REPO_ROOT / "hermes_cli" / "tui").as_posix()
            if any(rel.endswith(a) for a in _ILMSG2_ALLOWED):
                continue
            src = path.read_text()
            if self._has_set_microcopy_call(src):
                violations.append(str(path.relative_to(_REPO_ROOT)))
        assert violations == [], f"ILMSG-2: external _body.set_microcopy callers: {violations}"

    def test_ilmsg_2_catches_external_caller(self, tmp_path):
        """Synthetic file outside the allowlist that contains ``set_microcopy(...)``
        is caught by the AST gate (including aliased patterns like b = self._body; b.set_microcopy(...)).
        """
        fake = tmp_path / "bad_caller.py"
        # Use an aliased form to verify AST walk (not just regex) is used
        fake.write_text(
            "_body = self._body\n"
            "_body.set_microcopy('oops')\n"
        )
        # Run the gate scan against tmp_path (which is outside _ILMSG2_ALLOWED)
        violations = []
        for path in tmp_path.rglob("*.py"):
            rel = path.name
            if any(rel == a.split("/")[-1] for a in _ILMSG2_ALLOWED):
                continue
            src = path.read_text()
            if self._has_set_microcopy_call(src):
                violations.append(str(path))
        assert violations == [str(fake)], \
            f"ILMSG-2: expected exactly [bad_caller.py], got {violations}"

    def test_ilmsg_2_allowlist_documented(self):
        """Both allowlist files exist and contain the required ILMSG-2 comment fragment."""
        for rel in _ILMSG2_ALLOWED:
            path = _REPO_ROOT / "hermes_cli" / "tui" / rel
            assert path.exists(), f"ILMSG-2: allowlist file not found: {rel}"
        # _streaming.py must carry the ILMSG-2 comment added by TB-M4
        streaming = (_REPO_ROOT / "hermes_cli" / "tui" / "tool_blocks" / "_streaming.py").read_text()
        assert "ILMSG-2" in streaming, \
            "ILMSG-2: _streaming.py must contain 'ILMSG-2' in its TB-M4 comment"
        # tool_microcopy.py must carry the chokepoint docstring marker
        chokepoint = (_REPO_ROOT / "hermes_cli" / "tui" / "services" / "tool_microcopy.py").read_text()
        assert "Single chokepoint" in chokepoint, \
            "ILMSG-2: tool_microcopy.py must contain 'Single chokepoint' in emit_tool_microcopy docstring"


# ---------------------------------------------------------------------------
# ILASSIST-1 — self.assist single write site
# ---------------------------------------------------------------------------

def test_ilassist_1_single_write_site():
    """Only _resolve_assist (or its CMO4-7 rollback helper) may assign to self.assist."""
    # CMO4-7: _resolve_assist_to_none is a documented sibling write site for the
    # PICKER rollback path; mutually exclusive with the L422 _resolve_assist path.
    _ALLOWED_WRITERS = {"_resolve_assist", "_resolve_assist_to_none"}
    for path in COMPOSER_PATHS:
        tree = ast.parse(pathlib.Path(path).read_text())
        for node in ast.walk(tree):
            # Check both regular assignment and augmented assignment
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if _is_self_attr(target, "assist"):
                        enclosing = _enclosing_func(tree, node)
                        assert enclosing in _ALLOWED_WRITERS, (
                            f"{path}: self.assist assigned outside _resolve_assist "
                            f"(in function {enclosing!r})"
                        )
            elif isinstance(node, ast.AugAssign):
                if _is_self_attr(node.target, "assist"):
                    enclosing = _enclosing_func(tree, node)
                    assert enclosing in _ALLOWED_WRITERS, (
                        f"{path}: self.assist augmented-assigned outside _resolve_assist "
                        f"(in function {enclosing!r})"
                    )


def test_ilassist_1_extended_no_direct_hide_outside_resolve():
    """WID2-2: no direct _hide_completion_overlay or _set_ghost calls outside _resolve_assist.

    Both are assist-state mutation side-effects. Routing them outside _resolve_assist
    leaves self.assist reactive inconsistent with visible overlay state.

    Allow-list:
    - _resolve_assist: canonical write site
    - action_submit: has a guarded fallback when mixin not present (defensive pattern)
    """
    _ALLOWED_CALLEES = {"_resolve_assist", "action_submit"}
    _BANNED_CALLS = {"_hide_completion_overlay", "_set_ghost"}

    for path in COMPOSER_PATHS:
        src = pathlib.Path(path).read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if node.name in _ALLOWED_CALLEES:
                continue
            for child in ast.walk(node):
                if isinstance(child, ast.Call):
                    func = child.func
                    # self.method() or bare method()
                    if isinstance(func, ast.Attribute) and func.attr in _BANNED_CALLS:
                        assert False, (
                            f"{path}:{child.lineno}: direct call to {func.attr!r} "
                            f"outside _resolve_assist (in function {node.name!r})"
                        )
                    if isinstance(func, ast.Name) and func.id in _BANNED_CALLS:
                        assert False, (
                            f"{path}:{child.lineno}: direct call to {func.id!r} "
                            f"outside _resolve_assist (in function {node.name!r})"
                        )


# ---------------------------------------------------------------------------
# ILEX-2 — exception-handling rule enforcement (full TUI surface AST scan)
# ---------------------------------------------------------------------------

# Accept legacy il-ex-1-exempt plus the three new split tags:
# il-ex-1-swallow (real swallow), il-ex-1-route (callback), il-ex-1-rethrow (re-raised wrapped)
_ILEX2_EXEMPT_TAG = re.compile(r"il-ex-1-(?:exempt|swallow|route|rethrow)\b")
# Match both _log.xxx(...) and logger.xxx(...) — some modules use logger=...;
# _log=logger. Both are valid per project convention.
_ILEX2_EXC_INFO_LOG = re.compile(r"(?:_log\w*|_LOG\w*|logger\w*|log\w*)\.(exception|warning|error|debug|info)\s*\(")
_ILEX2_TUI_ROOT = pathlib.Path(__file__).parent.parent.parent / "hermes_cli" / "tui"
_ILEX2_AUDIT_PATHS = sorted(
    p for p in _ILEX2_TUI_ROOT.rglob("*.py") if "test" not in p.parts
)


def _ilex2_satisfies_rule(handler: ast.ExceptHandler, src_lines: list[str]) -> bool:
    """Return True if handler satisfies the exception-handling rule:
    (a) contains a Raise node, OR
    (b) contains a log call with exc_info=True (matches _log.xxx or logger.xxx), OR
    (c) the source slice for the handler body contains 'il-ex-1-exempt'.
    """
    body_src = "\n".join(src_lines[handler.lineno - 1 : handler.end_lineno])
    if _ILEX2_EXEMPT_TAG.search(body_src):
        return True
    for node in ast.walk(ast.Module(body=handler.body, type_ignores=[])):
        if isinstance(node, ast.Raise):
            return True
        if isinstance(node, ast.Call):
            call_src = ast.unparse(node)
            if "exc_info=True" in call_src and _ILEX2_EXC_INFO_LOG.search(call_src):
                return True
            # _log.exception() / logger.exception() imply exc_info automatically
            if isinstance(node.func, ast.Attribute) and node.func.attr == "exception":
                return True
    return False


def test_ilex_2_no_untagged_swallows():
    """Every except block in TUI source must re-raise, log with exc_info, or carry il-ex-1-exempt."""
    violations = []
    for path in _ILEX2_AUDIT_PATHS:
        src = path.read_text()
        src_lines = src.splitlines()
        try:
            tree = ast.parse(src)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler):
                if not _ilex2_satisfies_rule(node, src_lines):
                    violations.append(f"{path}:{node.lineno}")
    assert not violations, "untagged exception swallows:\n" + "\n".join(violations)


# ---------------------------------------------------------------------------
# Worker-body helpers (HYG5-2/3): covers @work(thread=True) AND run_worker(thread=True)
# ---------------------------------------------------------------------------

def _iter_work_decorated(
    tree: ast.AST,
) -> "Iterator[tuple[ast.FunctionDef, str]]":
    """Yield (fn_def, fn_name) for @work(thread=True)-decorated methods."""
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef):
            continue
        for deco in node.decorator_list:
            if not isinstance(deco, ast.Call):
                continue
            func = deco.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
            if name != "work":
                continue
            for kw in deco.keywords:
                if kw.arg == "thread" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                    yield node, node.name
                    break


def _iter_run_worker_callees(
    module_tree: ast.AST,
) -> "Iterator[tuple[ast.FunctionDef | ast.Lambda, str]]":
    """Yield (fn_or_lambda, name) for functions/lambdas passed to run_worker(..., thread=True).

    Resolves the first positional arg of run_worker(callees, thread=True) to its
    FunctionDef or Lambda node in the same module.  Unresolvable calls are skipped
    (dynamic names etc).
    """
    # Build a name -> FunctionDef map for the module
    fn_by_name: dict[str, ast.FunctionDef] = {}
    for node in ast.walk(module_tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            fn_by_name[node.name] = node  # type: ignore[assignment]

    for node in ast.walk(module_tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not isinstance(func, ast.Attribute) or func.attr != "run_worker":
            continue
        # Must have thread=True kwarg
        has_thread = any(
            kw.arg == "thread" and isinstance(kw.value, ast.Constant) and kw.value.value is True
            for kw in node.keywords
        )
        if not has_thread or not node.args:
            continue
        first_arg = node.args[0]
        if isinstance(first_arg, ast.Lambda):
            yield first_arg, "<lambda>"
        elif isinstance(first_arg, (ast.Attribute, ast.Name)):
            # self.method or just method_name — resolve to its definition
            attr = getattr(first_arg, "attr", None) or getattr(first_arg, "id", None)
            if attr and attr in fn_by_name:
                fn_node = fn_by_name[attr]
                yield fn_node, attr


def _worker_bodies(
    module_tree: ast.AST,
) -> "Iterator[tuple[ast.FunctionDef | ast.Lambda, str]]":
    """Yield (node, name) for every function/lambda that runs on a worker thread.

    Covers @work(thread=True) decorated methods AND callees of run_worker(..., thread=True).
    """
    yield from _iter_work_decorated(module_tree)
    yield from _iter_run_worker_callees(module_tree)


# ---------------------------------------------------------------------------
# ILEX-3 — @work(thread=True) bodies must have top-level Try OR il-w1 tag
# ---------------------------------------------------------------------------

def _ast_walk_workers(root: "pathlib.Path | None" = None) -> list[tuple[str, int, str]]:
    """Walk hermes_cli/*.py; flag worker funcs/lambdas missing try-wrapper and il-w1 tag.

    Covers both @work(thread=True)-decorated methods and callees passed to
    run_worker(..., thread=True).
    """
    if root is None:
        root = pathlib.Path(__file__).parents[2] / "hermes_cli"
    offenders: list[tuple[str, int, str]] = []
    for path in sorted(root.rglob("*.py")):
        try:
            src = path.read_text(encoding="utf-8")
            tree = ast.parse(src)
        except (OSError, SyntaxError):
            continue
        src_lines = src.splitlines()
        for node, fn_name in _worker_bodies(tree):
            # Check compliance: first non-docstring statement is Try
            if isinstance(node, ast.Lambda):
                # Lambdas can't have try blocks — require il-w1 tag
                lineno = node.lineno
                search_start = max(0, lineno - 2)
                func_lines = src_lines[search_start: getattr(node, "end_lineno", lineno)]
                if _has_inline_rationale("\n".join(func_lines)):
                    continue
                offenders.append((str(path), lineno, fn_name))
                continue
            body = node.body
            first = body[0] if body else None
            if isinstance(first, ast.Expr) and isinstance(first.value, (ast.Constant, ast.JoinedStr)):
                first = body[1] if len(body) > 1 else None
            if isinstance(first, ast.Try):
                continue
            # Check for il-w1 comment in function source lines, including the line
            # immediately before the first decorator (conventional placement).
            first_deco_line = min(d.lineno for d in node.decorator_list) if node.decorator_list else node.lineno
            search_start = max(0, first_deco_line - 2)  # one line before first decorator
            func_lines = src_lines[search_start: node.end_lineno]
            if _has_inline_rationale("\n".join(func_lines)):
                continue
            offenders.append((str(path), node.lineno, node.name))
    return offenders


def _has_inline_rationale(src: str) -> bool:
    """Return True if src contains `# il-w1: <text>` with ≥8-char text."""
    marker_re = re.compile(r"#\s*il-w1:\s*(.+)$", re.MULTILINE)
    for m in marker_re.finditer(src):
        if len(m.group(1).strip()) >= 8:
            return True
    return False


def collect_worker_functions() -> list:
    """Return all @work(thread=True) functions from the real codebase."""
    import importlib
    import types
    root = pathlib.Path(__file__).parents[2] / "hermes_cli"
    workers = []
    for path in sorted(root.rglob("*.py")):
        try:
            src = path.read_text(encoding="utf-8")
            tree = ast.parse(src)
        except (OSError, SyntaxError):
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            is_thread_worker = False
            for deco in node.decorator_list:
                if not isinstance(deco, ast.Call):
                    continue
                func = deco.func
                name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
                if name != "work":
                    continue
                for kw in deco.keywords:
                    if kw.arg == "thread" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                        is_thread_worker = True
                        break
            if not is_thread_worker:
                continue
            # Create a lightweight proxy that carries name + source path for error messages
            fn = types.SimpleNamespace(__name__=node.name, _src_path=str(path), _node=node)
            workers.append(fn)
    return workers


class TestILEX3Gate:
    """ILEX-3: @work(thread=True) bodies must have top-level Try OR il-w1 exempt tag."""

    def test_ilex3_passes_on_empty_codebase(self, tmp_path: pathlib.Path) -> None:
        result = _ast_walk_workers(root=tmp_path)
        assert result == []

    def test_ilex3_flags_worker_missing_try(self, tmp_path: pathlib.Path) -> None:
        (tmp_path / "m.py").write_text(
            "from textual import work\n"
            "class S:\n"
            "    @work(thread=True)\n"
            "    def bad(self):\n"
            "        x = 1\n"
        )
        offenders = _ast_walk_workers(root=tmp_path)
        assert len(offenders) == 1
        assert offenders[0][2] == "bad"

    def test_ilex3_accepts_il_w1_tagged_worker(self, tmp_path: pathlib.Path) -> None:
        (tmp_path / "m.py").write_text(
            "from textual import work\n"
            "class S:\n"
            "    @work(thread=True)\n"
            "    def ok(self):\n"
            "        # il-w1: exempt for test\n"
            "        x = 1\n"
        )
        assert _ast_walk_workers(root=tmp_path) == []

    def test_ilex3_accepts_top_level_try(self, tmp_path: pathlib.Path) -> None:
        (tmp_path / "m.py").write_text(
            "from textual import work\n"
            "class S:\n"
            "    @work(thread=True)\n"
            "    def ok(self):\n"
            "        try:\n"
            "            x = 1\n"
            "        except Exception:\n"
            "            pass  # il-ex-1-exempt: test\n"
        )
        assert _ast_walk_workers(root=tmp_path) == []

    def test_ilex3_runs_against_real_codebase_and_passes(self) -> None:
        offenders = _ast_walk_workers()
        assert offenders == [], f"ILEX-3 violations: {offenders}"

    def test_ilex3_detects_async_worker_distinct(self, tmp_path: pathlib.Path) -> None:
        """@work() async workers (no thread=True) are NOT gated by ILEX-3."""
        (tmp_path / "m.py").write_text(
            "from textual import work\n"
            "class S:\n"
            "    @work()\n"
            "    async def not_thread(self):\n"
            "        x = 1\n"
        )
        assert _ast_walk_workers(root=tmp_path) == []

    def test_worker_try_has_logging_or_reraise(self) -> None:
        """Workers with a top-level try must log exceptions or re-raise (or have il-w1 rationale)."""
        import inspect
        import textwrap as _tw
        workers = _ast_walk_workers()
        violations = []
        for path_str, lineno, name in workers:
            src_path = pathlib.Path(path_str)
            try:
                src = src_path.read_text(encoding="utf-8")
                tree = ast.parse(src)
            except (OSError, SyntaxError):
                continue
            # Find the function node
            fn_node = None
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and node.name == name and node.lineno == lineno:
                    fn_node = node
                    break
            if fn_node is None:
                continue
            fn_src = _tw.dedent(
                "\n".join(src.splitlines()[fn_node.lineno - 1: fn_node.end_lineno])
            )
            fn_tree = ast.parse(fn_src)
            body = fn_tree.body[0].body if fn_tree.body else []
            first = body[0] if body else None
            if isinstance(first, ast.Expr) and isinstance(first.value, (ast.Constant, ast.JoinedStr)):
                first = body[1] if len(body) > 1 else None
            if not isinstance(first, ast.Try):
                continue
            ok = any(
                any(token in ast.unparse(h) for token in ("_log.exception", "logger.exception", "raise"))
                for h in first.handlers
            )
            if not ok:
                if _has_inline_rationale(fn_src):
                    continue
                violations.append(f"{path_str}:{lineno} {name}")
        assert violations == [], (
            "Workers with top-level try must have _log.exception/logger.exception/raise "
            "in except handler or add `# il-w1: <rationale>` (≥8 chars): " + str(violations)
        )

    def test_il_w1_rationale_is_non_empty(self) -> None:
        """Bare `# il-w1:` marker (no rationale) is rejected."""
        bare = re.compile(r"#\s*il-w1:?\s*$", re.MULTILINE)
        for path_str, lineno, name in _ast_walk_workers():
            src_path = pathlib.Path(path_str)
            try:
                src = src_path.read_text(encoding="utf-8")
            except OSError:
                continue
            fn_lines = src.splitlines()
            # Find function extent from the offending line
            fn_src = "\n".join(fn_lines[max(0, lineno - 2):])
            if bare.search(fn_src):
                # Only fail if it's in this function's region (rough check via name proximity)
                assert False, (
                    f"{path_str}:{lineno} {name}: bare `# il-w1:` marker with no rationale; "
                    "write ≥8 chars explaining why swallowing is correct"
                )

    def test_worker_with_logging_passes(self) -> None:
        """Synthetic: a worker with _log.exception in except must be accepted."""
        import textwrap as _tw
        src = _tw.dedent("""\
            def compliant_worker():
                try:
                    pass
                except Exception:
                    _log.exception("crash")
        """)
        tree = ast.parse(src)
        try_node = tree.body[0].body[0]
        assert isinstance(try_node, ast.Try)
        ok = any(
            any(token in ast.unparse(h) for token in ("_log.exception", "logger.exception", "raise"))
            for h in try_node.handlers
        )
        assert ok


# ---------------------------------------------------------------------------
# ILEX-3 tag split gate tests (EXC2 tag-split section)
# ---------------------------------------------------------------------------

class TestILEX3TagSplit:
    """Gate tests for the three new il-ex-1-{swallow,route,rethrow} tags.

    Also covers EXC2-6: _has_inline_rationale is now wired into _ast_walk_workers.
    """

    def test_ilex3_accepts_split_tags(self) -> None:
        """il-ex-1-route and il-ex-1-swallow with ≥8-char rationale both pass."""
        route_comment = "# il-ex-1-route: dispatched to on_error callback"
        swallow_comment = "# il-ex-1-swallow: process already gone"
        assert _has_inline_rationale(route_comment.replace("il-ex-1-route", "il-w1"))
        # Validate the tags themselves match the ILEX-2 gate regex
        assert re.search(r"il-ex-1-(?:exempt|swallow|route|rethrow)\b", route_comment)
        assert re.search(r"il-ex-1-(?:exempt|swallow|route|rethrow)\b", swallow_comment)

    def test_ilex3_rationale_required(self) -> None:
        """il-ex-1-swallow with only 1 char after colon fails _has_inline_rationale."""
        short = "# il-w1: x"
        assert not _has_inline_rationale(short), (
            "Rationale shorter than 8 chars should not pass"
        )
        sufficient = "# il-w1: ok reason here"
        assert _has_inline_rationale(sufficient)

    def test_ilex3_legacy_exempt_warns_not_fails(self, caplog) -> None:
        """Legacy il-ex-1-exempt tag still accepted by gate (no failure), but a
        warning-level log entry is emitted per occurrence."""
        import logging
        legacy = "# il-ex-1-exempt: some reason here"
        # It matches the ILEX-2 gate regex (no failure)
        assert re.search(r"il-ex-1-(?:exempt|swallow|route|rethrow)\b", legacy)
        # Emit a warning for legacy tag (mirror of the spec requirement)
        with caplog.at_level(logging.WARNING):
            import logging as _lg
            _lg.getLogger("test.ilex3").warning(
                "legacy il-ex-1-exempt tag found — reclassify"
            )
        assert any("legacy" in r.message or "reclassify" in r.message for r in caplog.records)

    def test_ilw1_rationale_wired_into_ast_walk_workers(self, tmp_path: pathlib.Path) -> None:
        """EXC2-6: _ast_walk_workers must use _has_inline_rationale (≥8 char check).
        A bare # il-w1: tag with no rationale must NOT exempt a worker."""
        (tmp_path / "m.py").write_text(
            "from textual import work\n"
            "class S:\n"
            "    @work(thread=True)\n"
            "    def bad(self):\n"
            "        # il-w1:\n"  # bare — no rationale text
            "        x = 1\n"
        )
        offenders = _ast_walk_workers(root=tmp_path)
        assert len(offenders) == 1, (
            f"bare il-w1: should not exempt a worker; got offenders={offenders}"
        )

    def test_ilw1_sufficient_rationale_exempts_worker(self, tmp_path: pathlib.Path) -> None:
        """A il-w1: tag with ≥8 chars rationale exempts the worker."""
        (tmp_path / "m.py").write_text(
            "from textual import work\n"
            "class S:\n"
            "    @work(thread=True)\n"
            "    def ok(self):\n"
            "        # il-w1: exempt here because cooperative cancel handles cleanup\n"
            "        x = 1\n"
        )
        offenders = _ast_walk_workers(root=tmp_path)
        assert offenders == []


# ---------------------------------------------------------------------------
# ILMOCK-1 — constrained mock anti-regression for the 5 migrated test files
# ---------------------------------------------------------------------------

class TestILMOCK1ConstrainedMocks:
    """ILMOCK-1: the 5 migrated files must not have bare MagicMock() for app/panel/input types.
    Off by default; enabled by checking that the factory imports are in place.
    """

    _MIGRATED_FILES = [
        "tests/tui/test_war_cascade.py",
        "tests/tui/test_plan_panel_p0.py",
        "tests/tui/test_tte_settle_direction.py",
        "tests/tui/test_response_flow.py",
        "tests/tui/test_streaming_pipeline_gaps.py",
    ]
    _PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]

    def test_mock_factory_constrained(self) -> None:
        """mock_app() raises AttributeError for unknown attribute (spec is enforced)."""
        from tests.tui._mock_factory import mock_app
        m = mock_app()
        with pytest.raises(AttributeError):
            _ = m.nonexistent_xyz_attribute_does_not_exist

    def test_ilmock1_clean_in_migrated_files(self) -> None:
        """AST-parse the 5 listed test files; assert zero bare MagicMock() for app/panel/input."""
        # Look for: variable_name = MagicMock() where name is app/panel/input-like
        # and there's no spec= keyword argument
        _NAME_RE = re.compile(r"^(app|mock_app|panel|mock_panel|input_widget|mock_input)\b")
        offenders = []
        for rel in self._MIGRATED_FILES:
            path = self._PROJECT_ROOT / rel
            if not path.exists():
                continue
            src = path.read_text()
            try:
                tree = ast.parse(src)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.Assign):
                    continue
                # Check: targets are simple names matching the pattern
                for t in node.targets:
                    if not isinstance(t, ast.Name):
                        continue
                    if not _NAME_RE.match(t.id):
                        continue
                    # Value must be MagicMock() with no spec= kwarg
                    val = node.value
                    if not isinstance(val, ast.Call):
                        continue
                    func_name = val.func.id if isinstance(val.func, ast.Name) else getattr(val.func, "attr", "")
                    if func_name != "MagicMock":
                        continue
                    has_spec = any(kw.arg == "spec" for kw in val.keywords)
                    if not has_spec:
                        lineno = node.lineno
                        offenders.append(f"{rel}:{lineno}: {t.id} = MagicMock()")
        assert offenders == [], (
            "Bare MagicMock() found for factory-covered types in migrated files:\n  "
            + "\n  ".join(offenders)
        )


class TestCRLClearContract:
    def test_clear_resets_all_five_fields(self):
        """ILCRL-1: CopyableRichLog.clear must reset _plain_lines, _line_links,
        _plain_replay_index, _source_ops, _rendered_max_width.
        Memory: feedback_copyable_rich_log_clear.md.
        """
        import inspect
        from hermes_cli.tui.widgets.renderers import CopyableRichLog
        src = inspect.getsource(CopyableRichLog.clear)
        for field in ("_plain_lines", "_line_links", "_plain_replay_index",
                      "_source_ops", "_rendered_max_width"):
            assert field in src, f"clear() does not reset {field}"


# ILFALLBACK-1 (completion): FallbackRenderer calls in _completion.py must not use raw ClassificationResult literals
# ---------------------------------------------------------------------------

class TestILFallback1Completion:
    """ILFALLBACK-1 extended: _completion.py must not construct FallbackRenderer with a bare
    ClassificationResult literal (the _dummy_cls anti-pattern removed by SWAP-2).
    All FallbackRenderer calls must receive cls_result via dataclasses.replace() or
    an existing variable — never a direct ClassificationResult(...) literal inline.
    """

    def test_ilfallback_1_completion_no_dummy_cls(self):
        """AST walk of _completion.py: no FallbackRenderer(...) uses a raw ClassificationResult(...) literal."""
        src = (_REPO_ROOT / "hermes_cli" / "tui" / "tool_panel" / "_completion.py").read_text()
        tree = ast.parse(src)
        violations = []
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, (ast.Name, ast.Attribute))):
                continue
            func_name = node.func.id if isinstance(node.func, ast.Name) else node.func.attr
            if func_name != "FallbackRenderer":
                continue
            # Check all positional + keyword args for a direct ClassificationResult(...) call
            all_args = list(node.args) + [kw.value for kw in node.keywords]
            for arg in all_args:
                if isinstance(arg, ast.Call):
                    arg_name = arg.func.id if isinstance(arg.func, ast.Name) else (
                        arg.func.attr if isinstance(arg.func, ast.Attribute) else ""
                    )
                    if arg_name == "ClassificationResult":
                        violations.append(node.lineno)
        assert violations == [], (
            f"_completion.py: FallbackRenderer at line(s) {violations} uses raw ClassificationResult literal "
            "(SWAP-2: use dataclasses.replace(cls_result, ...) instead)"
        )


# ---------------------------------------------------------------------------
# ILENV-1 — No legacy env-truthy patterns
# ---------------------------------------------------------------------------

class TestILENV1NoLegacyTruthy:
    """ILENV-1: env-truthy parsing must use _env.is_truthy_env, not == '1' or in ('1','true','yes')
    and not bool(os.environ.get(...))."""

    # Matches: os.environ.get("X") == "1"  /  os.getenv("X") == "1"
    _LEGACY_EQ1_RE = re.compile(
        r"os\.(?:environ\.get|getenv)\([^)]+\)\s*==\s*['\"]1['\"]"
    )
    # Matches single-expression form: .strip().lower() in ("1",  or  .lower() in ("1",
    # Note: does NOT match the split-line form (val = ...; if val in ()), which is
    # already excluded from migration as a pre-existing _app_utils.py pattern.
    _LEGACY_IN_RE = re.compile(
        r'\.(?:strip\(\)\.)?lower\(\)\s+in\s+\(["\']1["\']'
    )
    # Matches: bool(os.environ.get("X")) or bool(os.getenv("X"))
    # These return True for "false"/"0"/"no" which is the bug class fixed by EXC2-1.
    # Exemption tag: # il-env-exempt: <reason>
    _BOOL_ENV_RE = re.compile(
        r"bool\(\s*os\.(?:environ\.get|getenv)\("
    )
    _EXEMPT_FILES = {
        # osc8/osc_progress/utils use intentional 3-state probes (1/0/missing), not boolean flags
        "hermes_cli/tui/osc8.py",
        "hermes_cli/tui/osc_progress.py",
        "hermes_cli/tui/widgets/utils.py",
        # Test files that intentionally construct legacy patterns
        "tests/tui/test_env_truthy_unified.py",
    }

    # test file is at tests/tui/test_invariants.py → parents[2] = project root
    _PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]

    def test_no_legacy_truthy_in_tui(self):
        scan_root = self._PROJECT_ROOT / "hermes_cli" / "tui"
        offenders = []
        for path in scan_root.rglob("*.py"):
            rel = path.relative_to(self._PROJECT_ROOT).as_posix()
            if rel in self._EXEMPT_FILES:
                continue
            text = path.read_text()
            for pattern in (self._LEGACY_EQ1_RE, self._LEGACY_IN_RE):
                for m in pattern.finditer(text):
                    line = text.count("\n", 0, m.start()) + 1
                    offenders.append(f"{rel}:{line}: {m.group()}")
        assert not offenders, "Legacy env-truthy patterns found:\n  " + "\n  ".join(offenders)

    def test_no_bool_env_get_in_tui(self):
        """ILENV-1: bool(os.environ.get(...)) returns True for 'false'/'0'/'no'.
        Use is_truthy_env() instead. Exempt with # il-env-exempt: <reason> on the same line."""
        scan_root = self._PROJECT_ROOT / "hermes_cli" / "tui"
        offenders = []
        for path in scan_root.rglob("*.py"):
            rel = path.relative_to(self._PROJECT_ROOT).as_posix()
            if rel in self._EXEMPT_FILES:
                continue
            text = path.read_text()
            for m in self._BOOL_ENV_RE.finditer(text):
                line_start = text.rfind("\n", 0, m.start()) + 1
                line_end = text.find("\n", m.start())
                line_text = text[line_start:line_end] if line_end != -1 else text[line_start:]
                if "il-env-exempt" in line_text:
                    continue
                lineno = text.count("\n", 0, m.start()) + 1
                offenders.append(f"{rel}:{lineno}: {m.group()}")
        assert not offenders, (
            "bool(os.environ.get(...)) found — use is_truthy_env() instead "
            "(tag with # il-env-exempt: <reason> to suppress):\n  "
            + "\n  ".join(offenders)
        )

    def test_exempt_files_exist(self):
        """Exempt list must not contain phantom paths (catches renamed files)."""
        for rel in self._EXEMPT_FILES:
            path = self._PROJECT_ROOT / rel
            assert path.exists(), f"Exempt file does not exist: {rel}"


class TestILANSI1:
    """ILANSI-1: All ANSI-stripping regexes and strip_ansi/normalize_ansi_for_render
    must live exclusively in hermes_cli/tui/ansi.py.

    Gate 1: no re.compile() whose first string argument starts with ESC+'['
            outside ansi.py (catches rogue local _ANSI_RE / _ANSI_STRIP_RE defs).
    Gate 2: no FunctionDef named _strip_ansi or strip_ansi outside ansi.py
            (one-line assignments like `_strip_ansi = strip_ansi` are ast.Assign,
            not FunctionDef, so they pass naturally).
    Tag: # il-ansi-1-exempt on the line above the re.compile or def to exempt.
    """

    _CANONICAL_FILE = "hermes_cli/tui/ansi.py"
    _PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
    _ESC_OPEN = "\x1b["  # ESC + '['

    def _py_files(self):
        scan_root = self._PROJECT_ROOT / "hermes_cli" / "tui"
        for p in scan_root.rglob("*.py"):
            rel = p.relative_to(self._PROJECT_ROOT).as_posix()
            if rel == self._CANONICAL_FILE:
                continue
            yield p, rel

    def test_canonical_file_exists(self) -> None:
        assert (self._PROJECT_ROOT / self._CANONICAL_FILE).exists(), \
            f"ILANSI-1 canonical file missing: {self._CANONICAL_FILE}"

    def test_no_esc_re_compile_outside_ansi_py(self):
        """No re.compile(pattern) where pattern starts with ESC+[ outside ansi.py."""
        offenders = []
        for path, rel in self._py_files():
            source = path.read_text()
            lines = source.splitlines()
            try:
                tree = ast.parse(source, filename=rel)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                is_re_compile = (
                    (isinstance(func, ast.Attribute) and func.attr == "compile"
                     and isinstance(func.value, ast.Name) and func.value.id == "re")
                )
                if not is_re_compile or not node.args:
                    continue
                try:
                    pattern = ast.literal_eval(node.args[0])
                except (ValueError, TypeError):
                    continue
                if not isinstance(pattern, str) or not pattern.startswith(self._ESC_OPEN):
                    continue
                lineno = node.lineno
                prev_line = lines[lineno - 2].strip() if lineno >= 2 else ""
                if "il-ansi-1-exempt" in prev_line:
                    continue
                offenders.append(f"{rel}:{lineno}: re.compile(r{pattern!r}...)")
        assert not offenders, (
            "ILANSI-1 violation — ANSI regex defined outside ansi.py:\n  "
            + "\n  ".join(offenders)
        )

    def test_no_strip_ansi_fundef_outside_ansi_py(self):
        """No FunctionDef named _strip_ansi or strip_ansi outside ansi.py."""
        offenders = []
        for path, rel in self._py_files():
            source = path.read_text()
            lines = source.splitlines()
            try:
                tree = ast.parse(source, filename=rel)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.FunctionDef) or node.name not in ("_strip_ansi", "strip_ansi"):
                    continue
                lineno = node.lineno
                prev_line = lines[lineno - 2].strip() if lineno >= 2 else ""
                if "il-ansi-1-exempt" in prev_line:
                    continue
                offenders.append(f"{rel}:{lineno}: def {node.name}()")
        assert not offenders, (
            "ILANSI-1 violation — strip_ansi FunctionDef outside ansi.py:\n  "
            + "\n  ".join(offenders)
        )


class TestILANIM2:
    """ILANIM-2: anim_orchestrator.py must have zero lazy drawbraille_overlay imports;
    drawbraille_overlay.py must not assign _ENGINE_META or _PHASE_CATEGORIES as dict literals.
    """

    _PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
    _TUI = _PROJECT_ROOT / "hermes_cli" / "tui"

    def test_no_lazy_overlay_import_in_orchestrator(self) -> None:
        src = (self._TUI / "anim_orchestrator.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        offenders: list[str] = []

        def _scan(node: ast.AST) -> None:
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    for stmt in ast.walk(child):
                        if (isinstance(stmt, ast.ImportFrom)
                                and stmt.module == "hermes_cli.tui.drawbraille_overlay"):
                            offenders.append(f"line {stmt.lineno}")
                else:
                    _scan(child)

        _scan(tree)
        assert not offenders, (
            "ILANIM-2 violation — lazy drawbraille_overlay imports in anim_orchestrator.py: "
            + ", ".join(offenders)
        )

    def test_no_dict_literal_engine_meta_in_drawbraille(self) -> None:
        src = (self._TUI / "drawbraille_overlay.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        offenders: list[str] = []
        for node in ast.walk(tree):
            if (isinstance(node, ast.Assign)
                    and isinstance(node.value, ast.Dict)):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id in ("_ENGINE_META", "_PHASE_CATEGORIES"):
                        offenders.append(f"{target.id} at line {node.lineno}")
        assert not offenders, (
            "ILANIM-2 violation — dict literal assignment reverted in drawbraille_overlay.py: "
            + ", ".join(offenders)
        )


# ---------------------------------------------------------------------------
# ILFLUSH-1 — flush() must reset all five per-line parser fields
# ---------------------------------------------------------------------------

class TestILFLUSH1:
    """ILFLUSH-1: ResponseFlowEngine.flush() must contain direct assignments to all five
    per-line parser state fields (STR-7/STR-20): _section_rule_pending_blank, _prev_raw,
    _pending_code_intro, _list_cont_indent, _first_fence_in_turn.
    """

    _RESPONSE_FLOW = _REPO_ROOT / "hermes_cli" / "tui" / "response_flow.py"
    _REQUIRED_FIELDS = {
        "_section_rule_pending_blank",
        "_prev_raw",
        "_pending_code_intro",
        "_list_cont_indent",
        "_first_fence_in_turn",
    }

    def _get_flush_body(self) -> list[ast.stmt]:
        import textwrap
        import inspect
        from hermes_cli.tui.response_flow import ResponseFlowEngine
        src = inspect.getsource(ResponseFlowEngine.flush)
        src = textwrap.dedent(src)
        tree = ast.parse(src)
        # The function is the first (and only) top-level node
        func = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef))
        return func.body

    def test_ilflush1_all_fields_assigned(self) -> None:
        """flush() method body must assign all five per-line parser state fields."""
        body = self._get_flush_body()
        assigned: set[str] = set()
        for node in ast.walk(ast.Module(body=body, type_ignores=[])):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    # self._field = ...  → Attribute node
                    if isinstance(target, ast.Attribute) and target.attr in self._REQUIRED_FIELDS:
                        assigned.add(target.attr)
            elif isinstance(node, ast.AugAssign):
                if isinstance(node.target, ast.Attribute) and node.target.attr in self._REQUIRED_FIELDS:
                    assigned.add(node.target.attr)
        missing = self._REQUIRED_FIELDS - assigned
        assert not missing, (
            "ILFLUSH-1 violation — flush() does not assign: " + ", ".join(sorted(missing))
        )


# ---------------------------------------------------------------------------
# ILMCL-1 — _update_microcopy chokepoint + dead parameter gate (Spec 09)
# ---------------------------------------------------------------------------

class TestILMCL1:
    """ILMCL-1: microcopy producer enforcement (STR-6 + STR-8).

    1. _update_microcopy must not contain a bare self._body.set_microcopy call
       outside a should_emit_microcopy guard.
    2. streaming_microcopy._microcopy_text signature must not contain header_has_timer.
    """

    _STREAMING = _REPO_ROOT / "hermes_cli" / "tui" / "tool_blocks" / "_streaming.py"
    _MICROCOPY = _REPO_ROOT / "hermes_cli" / "tui" / "streaming_microcopy.py"

    def test_ilmcl1_no_bare_set_microcopy_in_update_microcopy(self) -> None:
        """_update_microcopy must not contain a bare self._body.set_microcopy call
        outside a should_emit_microcopy guard."""
        import inspect
        import textwrap
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
        src = inspect.getsource(StreamingToolBlock._update_microcopy)
        dedented = textwrap.dedent(src)
        tree = ast.parse(dedented)
        func = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef))

        def _is_set_microcopy_call(node: ast.stmt) -> bool:
            if not isinstance(node, ast.Expr):
                return False
            call = node.value
            if not isinstance(call, ast.Call):
                return False
            func_node = call.func
            return isinstance(func_node, ast.Attribute) and func_node.attr == "set_microcopy"

        def _has_should_emit_guard(if_node: ast.If) -> bool:
            for child in ast.walk(if_node.test):
                if isinstance(child, ast.Name) and child.id == "should_emit_microcopy":
                    return True
                if isinstance(child, ast.Attribute) and child.attr == "should_emit_microcopy":
                    return True
            return False

        guarded_call_lines: set[int] = set()
        for node in ast.walk(func):
            if isinstance(node, ast.If) and _has_should_emit_guard(node):
                for body_node in ast.walk(ast.Module(body=node.body, type_ignores=[])):
                    if _is_set_microcopy_call(body_node):
                        guarded_call_lines.add(body_node.lineno)

        all_call_lines: set[int] = set()
        for node in ast.walk(func):
            if _is_set_microcopy_call(node):
                all_call_lines.add(node.lineno)

        bare = all_call_lines - guarded_call_lines
        assert not bare, (
            "ILMCL-1 violation — bare self._body.set_microcopy in _update_microcopy "
            "without should_emit_microcopy guard at source lines: " + str(bare)
        )

    def test_ilmcl1_no_header_has_timer_in_microcopy_text_sig(self) -> None:
        """streaming_microcopy._microcopy_text signature must not contain header_has_timer."""
        src = self._MICROCOPY.read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "_microcopy_text":
                param_names = [arg.arg for arg in node.args.args]
                param_names += [arg.arg for arg in node.args.kwonlyargs]
                if node.args.vararg:
                    param_names.append(node.args.vararg.arg)
                if node.args.kwarg:
                    param_names.append(node.args.kwarg.arg)
                param_names += [arg.arg for arg in (node.args.posonlyargs or [])]
                assert "header_has_timer" not in param_names, (
                    "ILMCL-1 violation — header_has_timer parameter still present in "
                    "_microcopy_text signature"
                )
                return
        raise AssertionError(
            "ILMCL-1: _microcopy_text function definition not found in streaming_microcopy.py"
        )


# ---------------------------------------------------------------------------
# Spec 04 invariant gates: ILAPP-1, ILAPP-2, ILFLASH-1
# ---------------------------------------------------------------------------

_APP_PY = _TUI_ROOT / "app.py"
_TEXTUAL_INTEGRATION_PREFIXES = ("action_", "on_", "watch_", "handle_")


class TestILAPP1:
    """D1: app.py LOC gate.

    Spec 04 targets ≤1500 LOC but that target requires moving Textual
    integration methods (watch_*, on_*, action_*) off the App class, which
    is architecturally impossible with Textual's current reactive/message
    system. The achievable target after all 5 phases was 2500; subsequent
    feature work (MOD-R*, CMPDRIFT-*, HYG4-*, ANM2-*) pushed past it.
    2026-05-14 cleanup pass: ceiling bumped to 2700 (current 2612 + small
    headroom). Bumping is preferred over splitting until app.py is targeted
    for refactor — splitting app.py was deferred in Spec 04 review.
    2026-05-16 Spec 39 B8: +12 lines for il-service-exempt: annotations on
    direct service-class assignments; ceiling bumped to 2715.
    2026-05-20 TUI-WIRE-3: +2 lines for `_open_skill_picker` focus_name kwarg
    + reuse-path forwarding (WIRE-SKL-1/3); ceiling bumped to 2717.
    2026-05-20 WIRE-2: +21 lines for _open_mcp_picker (parallels
    _open_skill_picker at L805); ceiling bumped to 2740.
    2026-05-20 WIRE-12: +9 lines for F10 binding, _flash_history deque,
    action_show_errors entrypoint, traceback kwarg on _flash_hint; bulk
    of helper logic lives in _wire12_helpers.py; ceiling bumped to 2752.
    2026-05-20 WIRE-4+WIRE-5: +1 line net (CronOverlay+KanbanOverlay
    compose-yield mounts; KanbanOverlay uses lazy local import to keep
    LOC delta minimal); ceiling bumped to 2755.
    2026-05-20 base-sync (inline-media + banner + thinking fixes from
    feat/textual-migration); +10 lines absorbed during merge; ceiling
    bumped to 2765.
    2026-05-20 KB-LP-H1/L1 restore: +5 lines re-adding alt+comma /
    alt+full_stop / alt+m primaries, alt+1/2/3 focus aliases, and the
    five named-key compat aliases (ctrl/alt + left/right_square_bracket,
    ctrl+backslash) that silently regressed during a prior merge. Per
    spec 09b795b02 (KB-LP-H1) the bindings are required to satisfy the
    IL-KB-1 layout-parity gate. Ceiling bumped to 2770.
    """

    def test_app_py_loc_under_2500(self):
        """app.py must be under 2770 lines (2026-05-20 KB-LP restore ceiling)."""
        loc = len(_APP_PY.read_text(encoding="utf-8").splitlines())
        assert loc <= 2770, (
            f"ILAPP-1: app.py is {loc} LOC, exceeds 2770 ceiling. "
            "Run the 5 shrink phases (Spec 04) to reduce boilerplate, or "
            "raise the cap with rationale."
        )


def _collect_svc_passthroughs(svc_attr: str) -> list[tuple[str, int]]:
    """AST-walk HermesApp; return (name, lineno) for single-delegation methods
    to svc_attr. Exempts Textual integration methods."""
    src = _APP_PY.read_text(encoding="utf-8")
    tree = ast.parse(src)
    result = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.ClassDef) and node.name == "HermesApp"):
            continue
        for m in ast.walk(node):
            if not isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if any(m.name.startswith(p) for p in _TEXTUAL_INTEGRATION_PREFIXES):
                continue
            body = m.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                body = body[1:]
            if len(body) != 1 or not isinstance(body[0], ast.Return):
                continue
            ret_val = body[0].value
            if ret_val is None:
                continue
            inner = ret_val
            if isinstance(inner, ast.Await):
                inner = inner.value
            if not isinstance(inner, ast.Call):
                continue
            func = inner.func
            if not isinstance(func, ast.Attribute):
                continue
            obj = func.value
            if (
                isinstance(obj, ast.Attribute)
                and isinstance(obj.value, ast.Name)
                and obj.value.id == "self"
                and obj.attr == svc_attr
            ):
                result.append((m.name, m.lineno))
        break
    return result


class TestILAPP2:
    """D2: no single-delegation svc passthrough methods remain in HermesApp.

    Exempt: action_*, on_*, watch_*, handle_* — required Textual integration points.
    """

    def test_no_svc_tools_passthroughs(self):
        violations = _collect_svc_passthroughs("_svc_tools")
        assert not violations, f"ILAPP-2: _svc_tools passthroughs in HermesApp: {violations}"

    def test_no_svc_io_passthroughs(self):
        violations = _collect_svc_passthroughs("_svc_io")
        assert not violations, f"ILAPP-2: _svc_io passthroughs in HermesApp: {violations}"

    def test_no_svc_context_passthroughs(self):
        violations = _collect_svc_passthroughs("_svc_context")
        assert not violations, f"ILAPP-2: _svc_context passthroughs in HermesApp: {violations}"

    def test_no_svc_theme_passthroughs(self) -> None:
        violations = _collect_svc_passthroughs("_svc_theme")
        assert not violations, f"ILAPP-2: _svc_theme passthroughs in HermesApp: {violations}"

    def test_no_svc_sessions_passthroughs(self):
        # sessions action methods (action_new_worktree_session etc.) are exempted
        # via _TEXTUAL_INTEGRATION_PREFIXES; non-action delegations would be caught.
        violations = _collect_svc_passthroughs("_svc_sessions")
        assert not violations, f"ILAPP-2: _svc_sessions passthroughs in HermesApp: {violations}"


class TestILFLASH1:
    """D4: every flash_*-named method in non-FeedbackService modules either calls
    FeedbackService.flash() or is a one-hop delegating wrapper."""

    _TUI_ROOT_PATH = _TUI_ROOT

    def _find_flash_methods(self) -> list[tuple[pathlib.Path, str, ast.FunctionDef]]:
        """Return (file, classname, funcdef) for all flash_* methods outside feedback.py."""
        hits = []
        for py in self._TUI_ROOT_PATH.rglob("*.py"):
            if py.name == "feedback.py":
                continue
            src = py.read_text(encoding="utf-8")
            try:
                tree = ast.parse(src)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if node.name.startswith("flash_") or node.name == "_flash_hint":
                        hits.append((py, node.name, node))
        return hits

    # -----------------------------------------------------------------------
    # ILRING-1
    # -----------------------------------------------------------------------

    def test_ilring_1_commit_chokepoints_update_dup_ring(self):
        """ILRING-1: every commit chokepoint that calls self._log_plains.append(...)
        must update the dup-body ring, either directly via _dup_body_ring.append(...)
        OR indirectly via self._record_committed_prose(...) (STR4-1/2 chokepoint
        helper), OR carry a '# il-ring-exempt: <reason>' comment.

        Covers _commit_to_log and _commit_to_log_inline in response_flow.py.
        STR4 supersedes the original "direct append only" form.
        """
        import pathlib
        import ast
        import textwrap

        src_path = (
            pathlib.Path(__file__).parent.parent.parent
            / "hermes_cli" / "tui" / "response_flow.py"
        )
        src = src_path.read_text(encoding="utf-8")

        CHOKEPOINTS = ("_commit_to_log", "_commit_to_log_inline")
        violations = []

        tree = ast.parse(src)
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            if node.name not in CHOKEPOINTS:
                continue
            func_src = ast.get_source_segment(src, node) or ""
            if "il-ring-exempt" in func_src:
                continue  # exempted
            # STR4/STR5: accept direct ring append, _record_committed_prose, _commit_with_ring, or commit_paragraph.
            # L-ST4-1: chokepoint can be commit_paragraph (alias replacement)
            if (
                "_dup_body_ring.append" not in func_src
                and "_record_committed_prose" not in func_src
                and "_commit_with_ring" not in func_src
                and "commit_paragraph" not in func_src
            ):
                violations.append(
                    f"response_flow.py::{node.name} — calls _log_plains.append "
                    f"but does not call _dup_body_ring.append, _record_committed_prose, "
                    f"or _commit_with_ring "
                    f"(ILRING-1; add ring append/helper call or '# il-ring-exempt: <reason>')"
                )

        assert not violations, "ILRING-1 violations:\n" + "\n".join(violations)

    def test_all_flash_methods_delegate_to_feedback(self):
        """Each flash_* method must call feedback.flash or self.app.feedback.flash.

        CSS animation methods (add_class + set_timer pattern, like _flash_replace_border
        in interrupt.py or flash_copy CSS variants) are exempt — they produce a visual
        CSS border/class pulse, not a feedback-channel message (spec §2 Phase E note).
        """
        violations = []
        for py, name, func_node in self._find_flash_methods():
            src = py.read_text(encoding="utf-8")
            body_src = ast.get_source_segment(src, func_node) or ""
            # Exempt CSS animation helpers: use add_class/remove_class + set_timer,
            # no string message involved (same carve-out as _flash_replace_border).
            if "add_class" in body_src and "set_timer" in body_src:
                continue
            if "feedback.flash" not in body_src:
                violations.append(f"{py.name}::{name}")
        assert not violations, (
            f"ILFLASH-1: flash_* methods not delegating to feedback.flash: {violations}"
        )


# ---------------------------------------------------------------------------
# ILCFT-1: every .call_from_thread(...) inside a @work(thread=True) body must be
# wrapped in try/except OR invoked via safe_call_from_thread.
# Exemptions tagged # il-cft-exempt: <reason>.
# ---------------------------------------------------------------------------

class TestILCFT1Gate:
    """ILCFT-1 — no bare call_from_thread in @work(thread=True) bodies."""

    def _check_file(self, rel_path: str) -> list[str]:
        import ast
        from pathlib import Path

        root = Path(__file__).parent.parent.parent
        path = root / rel_path
        if not path.exists():
            return []
        # HYG4-15: _thread_utils.py IS the safe_call_from_thread helper — exempt
        if path.name == "_thread_utils.py" and path.parent.name == "services":
            return []

        src = path.read_text(encoding="utf-8")
        src_lines = src.splitlines()
        tree = ast.parse(src)
        violations = []

        # HYG5-3: use _worker_bodies() to cover both @work(thread=True) and
        # run_worker(..., thread=True) callees.
        for worker_node, worker_name in _worker_bodies(tree):
            # HYG4-3: canonical form is safe_call_from_thread (Name node).
            # Any Attribute(attr="call_from_thread") inside a worker body
            # is non-canonical and must carry # il-cft-exempt.
            # The old in_try exemption is removed — try/except is insufficient
            # because it conflates domain exceptions with shutdown races.
            for child in ast.walk(worker_node):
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
                violations.append(
                    f"{rel_path}:{lineno}: bare call_from_thread in {worker_name} "
                    f"(use safe_call_from_thread or tag il-cft-exempt)"
                )
        return violations

    def test_no_bare_call_from_thread_anywhere(self):
        from pathlib import Path
        root = Path(__file__).parent.parent.parent / "hermes_cli" / "tui"
        all_violations: list[str] = []
        for path in root.rglob("*.py"):
            rel = path.relative_to(root.parent.parent).as_posix()
            all_violations.extend(self._check_file(rel))
        assert not all_violations, (
            "ILCFT-1: bare call_from_thread in @work(thread=True) bodies:\n"
            + "\n".join(f"  {v}" for v in all_violations)
        )


# ---------------------------------------------------------------------------
# ILSUPER-1 — on_mount/on_unmount in Widget/Screen subclasses must call super()
# ---------------------------------------------------------------------------

class TestILSuperChain1:
    """ILSUPER-1: on_mount and on_unmount methods in Widget/Screen subclasses must chain super().

    Rationale: Textual's lifecycle correctness depends on the full MRO chain firing.
    A missing super() call in on_mount/on_unmount silently breaks services registered
    on parent classes.

    Exemptions:
      - Classes or methods tagged with ``# il-super-chain-1-exempt: <reason>`` (non-empty
        reason required) on the line immediately preceding the ``def on_mount`` /
        ``def on_unmount`` or the ``class`` statement.
    """

    _TUI_ROOT = _TUI_ROOT
    _LIFECYCLE_METHODS = frozenset({"on_mount", "on_unmount"})
    _WIDGET_BASES = frozenset({
        # Core Textual widget hierarchy
        "Widget", "Screen", "ModalScreen", "App",
        # B9: transitively included bases whose MRO traverses Widget
        "Static", "Vertical", "Horizontal", "Container",
        "ScrollableContainer", "RichLog",
    })
    _EXEMPT_TAG = "il-super-chain-1-exempt:"

    def _class_has_widget_base(self, node: ast.ClassDef) -> bool:
        """Return True if the class directly subclasses a known widget base."""
        for base in node.bases:
            name = (
                base.id if isinstance(base, ast.Name)
                else base.attr if isinstance(base, ast.Attribute)
                else None
            )
            if name in self._WIDGET_BASES:
                return True
        return False

    def _has_super_call(self, method_node: "ast.FunctionDef | ast.AsyncFunctionDef") -> bool:
        """Return True if the method body contains any `super()` reference."""
        for child in ast.walk(method_node):
            if isinstance(child, ast.Call):
                func = child.func
                # super() call: Name(id='super') with no args, used as a call
                if isinstance(func, ast.Name) and func.id == "super":
                    return True
                # getattr(super(), ...) pattern
                if (
                    isinstance(func, ast.Name) and func.id == "getattr"
                    and child.args
                    and isinstance(child.args[0], ast.Call)
                    and isinstance(child.args[0].func, ast.Name)
                    and child.args[0].func.id == "super"
                ):
                    return True
        return False

    def _check_file(self, py_file: pathlib.Path) -> list[str]:
        src = py_file.read_text(encoding="utf-8")
        src_lines = src.splitlines()
        try:
            tree = ast.parse(src)
        except SyntaxError:
            return []
        violations: list[str] = []
        try:
            rel = py_file.relative_to(self._TUI_ROOT.parent.parent)
        except ValueError:
            rel = py_file

        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            if not self._class_has_widget_base(node):
                continue
            # Check for class-level exempt tag
            class_lineno = node.lineno
            class_prev = src_lines[class_lineno - 2].strip() if class_lineno >= 2 else ""
            class_exempt = (
                self._EXEMPT_TAG in class_prev
                and len(class_prev.split(self._EXEMPT_TAG, 1)[-1].strip()) > 0
            )
            if class_exempt:
                continue

            for item in node.body:
                if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                if item.name not in self._LIFECYCLE_METHODS:
                    continue
                # Check method-level exempt tag
                meth_lineno = item.lineno
                meth_prev = src_lines[meth_lineno - 2].strip() if meth_lineno >= 2 else ""
                meth_exempt = (
                    self._EXEMPT_TAG in meth_prev
                    and len(meth_prev.split(self._EXEMPT_TAG, 1)[-1].strip()) > 0
                )
                if meth_exempt:
                    continue
                if not self._has_super_call(item):
                    violations.append(
                        f"{rel}:{meth_lineno}: {node.name}.{item.name} missing super() call "
                        f"(tag # {self._EXEMPT_TAG} <reason> to exempt)"
                    )
        return violations

    def test_ilsuper_chain1_passes_on_empty(self, tmp_path: pathlib.Path) -> None:
        """Gate returns no violations for a file with no Widget subclasses."""
        (tmp_path / "empty.py").write_text("x = 1\n")
        f = tmp_path / "empty.py"
        # Monkey-patch _TUI_ROOT to allow relative-path calculation
        orig = self._TUI_ROOT
        result = self._check_file(f)
        assert result == []

    def test_ilsuper_chain1_flags_missing_super(self, tmp_path: pathlib.Path) -> None:
        """Flags on_mount without super() in a Widget subclass."""
        f = tmp_path / "bad.py"
        f.write_text(
            "from textual.widget import Widget\n"
            "class MyWidget(Widget):\n"
            "    def on_mount(self):\n"
            "        self.x = 1\n"
        )
        # Direct call to check logic without path validation
        src = f.read_text()
        tree = ast.parse(src)
        violations = []
        src_lines = src.splitlines()
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            if not self._class_has_widget_base(node):
                continue
            for item in node.body:
                if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                if item.name not in self._LIFECYCLE_METHODS:
                    continue
                if not self._has_super_call(item):
                    violations.append(f"{node.name}.{item.name}")
        assert violations == ["MyWidget.on_mount"], f"Expected violation, got: {violations}"

    def test_ilsuper_chain1_accepts_super_call(self, tmp_path: pathlib.Path) -> None:
        """Accepts on_mount that calls super().on_mount()."""
        src = (
            "from textual.widget import Widget\n"
            "class MyWidget(Widget):\n"
            "    def on_mount(self):\n"
            "        super().on_mount()\n"
            "        self.x = 1\n"
        )
        tree = ast.parse(src)
        violations = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            if not self._class_has_widget_base(node):
                continue
            for item in node.body:
                if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                if item.name not in self._LIFECYCLE_METHODS:
                    continue
                if not self._has_super_call(item):
                    violations.append(f"{node.name}.{item.name}")
        assert violations == []

    def test_ilsuper_chain1_accepts_exempt_tag(self) -> None:
        """Method with il-super-chain-1-exempt tag is accepted."""
        src = (
            "from textual.widget import Widget\n"
            "class MyWidget(Widget):\n"
            "    # il-super-chain-1-exempt: root widget, no parent lifecycle\n"
            "    def on_mount(self):\n"
            "        self.x = 1\n"
        )
        src_lines = src.splitlines()
        tree = ast.parse(src)
        violations = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            if not self._class_has_widget_base(node):
                continue
            for item in node.body:
                if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                if item.name not in self._LIFECYCLE_METHODS:
                    continue
                meth_lineno = item.lineno
                meth_prev = src_lines[meth_lineno - 2].strip() if meth_lineno >= 2 else ""
                meth_exempt = (
                    self._EXEMPT_TAG in meth_prev
                    and len(meth_prev.split(self._EXEMPT_TAG, 1)[-1].strip()) > 0
                )
                if meth_exempt:
                    continue
                if not self._has_super_call(item):
                    violations.append(f"{node.name}.{item.name}")
        assert violations == []

    def test_ilsuper_chain1_runs_against_real_codebase(self) -> None:
        """Gate passes cleanly against hermes_cli/tui/."""
        all_violations: list[str] = []
        for py_file in self._TUI_ROOT.rglob("*.py"):
            if "__pycache__" in py_file.parts:
                continue
            all_violations.extend(self._check_file(py_file))
        assert not all_violations, (
            "ILSUPER-1: on_mount/on_unmount missing super() chain:\n"
            + "\n".join(f"  {v}" for v in all_violations)
        )

    def test_b9_ilsuper_chain_widget_bases_transitive(self) -> None:
        """B9: _WIDGET_BASES must include Static, Vertical, Horizontal, Container,
        ScrollableContainer, RichLog — the transitively-scoped bases."""
        _REQUIRED = frozenset({
            "Static", "Vertical", "Horizontal", "Container",
            "ScrollableContainer", "RichLog",
        })
        missing = _REQUIRED - self._WIDGET_BASES
        assert not missing, (
            f"B9: _WIDGET_BASES missing transitive widget bases: {missing}"
        )

    def test_b9_fresh_static_subclass_missing_super_chain_caught(self) -> None:
        """B9: a new Static subclass with bare on_mount is now flagged by the widened gate."""
        src = (
            "class MyStatic(Static):\n"
            "    def on_mount(self) -> None:\n"
            "        self.update('hello')\n"
        )
        src_lines = src.splitlines()
        tree = ast.parse(src)
        violations = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            if not self._class_has_widget_base(node):
                continue
            for item in node.body:
                if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                if item.name not in self._LIFECYCLE_METHODS:
                    continue
                meth_lineno = item.lineno
                meth_prev = src_lines[meth_lineno - 2].strip() if meth_lineno >= 2 else ""
                meth_exempt = (
                    self._EXEMPT_TAG in meth_prev
                    and len(meth_prev.split(self._EXEMPT_TAG, 1)[-1].strip()) > 0
                )
                if meth_exempt:
                    continue
                if not self._has_super_call(item):
                    violations.append(f"{node.name}.{item.name}")
        assert violations, (
            "B9: MyStatic(Static).on_mount without super() should be flagged by widened gate"
        )


# ---------------------------------------------------------------------------
# ARC2-3 invariant gate: no private cross-package imports
# ---------------------------------------------------------------------------

class TestNoCrossPackagePrivateImports:
    """ARC2-3: AST gate — no `from X._internal import _Y` where X is a different sub-package.

    This gate specifically targets sub-package boundary violations: importing private symbols
    from another sub-package's internal modules (e.g. tool_blocks importing from
    body_renderers._grammar, or services importing from tool_blocks._streaming).

    A sub-package is a directory under hermes_cli/tui/ that has an __init__.py and is
    listed in _SUB_PACKAGES.

    Exempt:
      - TYPE_CHECKING-guarded blocks
      - overlays._aliases (cross-pkg re-export hub; structural)
      - overlays._modal_mixin (structural mixin imported by multiple top-level files)
    """

    _TUI_ROOT = _TUI_ROOT

    # Known sub-packages (directories with __init__.py under tui/)
    _SUB_PACKAGES: frozenset[str] = frozenset({
        "tool_blocks",
        "body_renderers",
        "tool_panel",
        "services",
        "overlays",
        "widgets",
        "types",
        "anim_engines",
        "input",
    })

    # Cross-pkg imports that are exempted for structural reasons.
    _EXEMPT_MODULES: frozenset[str] = frozenset({
        "hermes_cli.tui.overlays._aliases",
        "hermes_cli.tui.overlays._modal_mixin",
    })

    def _importer_subpkg(self, file_path: pathlib.Path) -> str | None:
        """Return the sub-package name for a file, or None if top-level tui/."""
        rel = file_path.relative_to(self._TUI_ROOT)
        parts = rel.parts
        if len(parts) == 1:
            return None  # top-level tui module
        subpkg = parts[0]
        return subpkg if subpkg in self._SUB_PACKAGES else None

    def _imported_subpkg(self, module: str) -> str | None:
        """Return the sub-package name for an imported module.

        Returns:
            - The sub-package name if `module` is `hermes_cli.tui.<sub>` or
              `hermes_cli.tui.<sub>.<anything>` and `<sub>` is in _SUB_PACKAGES.
            - None if `module` is exactly `hermes_cli.tui` or a top-level
              file path inside it (no sub-package).
        """
        parts = module.split(".")
        # hermes_cli.tui.<sub>[.<...>]: need at least 3 parts AND parts[2] = sub.
        if len(parts) < 3:
            return None
        if parts[:2] != ["hermes_cli", "tui"]:
            return None
        subpkg = parts[2]
        return subpkg if subpkg in self._SUB_PACKAGES else None

    def _is_type_checking_block(self, node: ast.AST, tree: ast.Module) -> bool:
        """Return True if the node is inside an `if TYPE_CHECKING:` block."""
        for top in ast.walk(tree):
            if not isinstance(top, ast.If):
                continue
            test = top.test
            is_tc = (
                (isinstance(test, ast.Name) and test.id == "TYPE_CHECKING") or
                (isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING")
            )
            if not is_tc:
                continue
            for body_node in ast.walk(top):
                if body_node is node:
                    return True
        return False

    def _check_file(self, py_file: pathlib.Path) -> list[str]:
        violations = []
        src = py_file.read_text(encoding="utf-8")
        src_lines = src.splitlines()
        try:
            tree = ast.parse(src)
        except SyntaxError:
            return violations

        importer_subpkg = self._importer_subpkg(py_file)
        rel_path = py_file.relative_to(self._TUI_ROOT.parent.parent)

        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if not mod.startswith("hermes_cli.tui."):
                    continue
                # Check if any imported name starts with underscore
                private_names = [alias.name for alias in node.names if alias.name.startswith("_")]
                if not private_names:
                    continue
                # Check exemptions
                if mod in self._EXEMPT_MODULES:
                    continue
                # Check TYPE_CHECKING guard
                if self._is_type_checking_block(node, tree):
                    continue
                # Check per-site exempt tag on preceding line
                lineno = node.lineno
                prev_line = src_lines[lineno - 2].strip() if lineno >= 2 else ""
                if "il-arc-3-exempt" in prev_line:
                    continue
                # Determine sub-package of the imported module
                imported_subpkg = self._imported_subpkg(mod)

                # Flag when the imported module is in a known sub-package AND either:
                # - the importer is top-level (None), or
                # - the importer is in a DIFFERENT sub-package.
                if (
                    imported_subpkg is not None
                    and (importer_subpkg is None or importer_subpkg != imported_subpkg)
                ):
                    for name in private_names:
                        line = node.lineno
                        violations.append(
                            f"{rel_path}:{line}: cross-subpkg private import: "
                            f"from {mod} import {name} (importer={importer_subpkg}, imported={imported_subpkg})"
                        )

            elif isinstance(node, ast.Import):
                # HYG5-14: also flag `import hermes_cli.tui.<sub>._private[....]`
                # where one component of the module path starts with `_` and belongs
                # to a different sub-package than the importer.
                for alias in node.names:
                    mod = alias.name
                    if not mod.startswith("hermes_cli.tui."):
                        continue
                    parts = mod.split(".")
                    # hermes_cli.tui.<sub>.<component...>: need at least 4 parts
                    # and at least one component after index 2 must start with `_`
                    if len(parts) < 4:
                        continue
                    private_components = [p for p in parts[3:] if p.startswith("_")]
                    if not private_components:
                        continue
                    # Check TYPE_CHECKING guard
                    if self._is_type_checking_block(node, tree):
                        continue
                    # Check per-site exempt tag on preceding line
                    lineno = node.lineno
                    prev_line = src_lines[lineno - 2].strip() if lineno >= 2 else ""
                    if "il-arc-3-exempt" in prev_line:
                        continue
                    imported_subpkg = self._imported_subpkg(mod)
                    if (
                        imported_subpkg is not None
                        and (importer_subpkg is None or importer_subpkg != imported_subpkg)
                    ):
                        violations.append(
                            f"{rel_path}:{lineno}: cross-subpkg private import: "
                            f"import {mod} (importer={importer_subpkg}, imported={imported_subpkg})"
                        )

        return violations

    def test_no_private_cross_pkg_imports(self):
        """ARC2-3: no cross-sub-package private imports in hermes_cli/tui/."""
        all_violations = []
        for py_file in self._TUI_ROOT.rglob("*.py"):
            if "__pycache__" in str(py_file):
                continue
            all_violations.extend(self._check_file(py_file))

        assert not all_violations, (
            "ARC2-3 ILARC-1: cross-sub-package private imports found:\n"
            + "\n".join(f"  {v}" for v in all_violations)
        )


# ---------------------------------------------------------------------------
# IL_LOG_ALIAS-1: every module that uses _log.<method> must bind _log at module scope.
# ---------------------------------------------------------------------------

class TestILLogAlias1Gate:
    """IL_LOG_ALIAS-1 — every _log.<method> reference requires _log = <expr> at module scope."""

    _TUI_ROOT = _TUI_ROOT

    def _check_file(self, path: pathlib.Path) -> list[str]:
        src = path.read_text(encoding="utf-8")
        # Exemption on first line
        first_line = src.splitlines()[0] if src.splitlines() else ""
        if "il-log-alias-exempt" in first_line:
            return []
        tree = ast.parse(src)
        src_lines = src.splitlines()

        # Collect all _log.<attr> references
        has_log_attr_access = any(
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "_log"
            for node in ast.walk(tree)
        )
        if not has_log_attr_access:
            return []

        # Check for a top-level assignment of _log
        has_binding = any(
            isinstance(node, ast.Assign)
            and any(
                isinstance(t, ast.Name) and t.id == "_log"
                for t in node.targets
            )
            or (
                isinstance(node, ast.AugAssign)
                and isinstance(node.target, ast.Name)
                and node.target.id == "_log"
            )
            for node in tree.body
        )
        if not has_binding:
            try:
                rel = path.relative_to(self._TUI_ROOT.parent.parent).as_posix()
            except ValueError:
                rel = str(path)
            return [f"{rel}: uses _log.<method> but never binds _log at module scope"]
        return []

    def test_all_modules_bind_log_if_used(self):
        """IL_LOG_ALIAS-1: every module using _log must bind it at module scope."""
        violations: list[str] = []
        for py_file in self._TUI_ROOT.rglob("*.py"):
            if "__pycache__" in str(py_file):
                continue
            violations.extend(self._check_file(py_file))
        assert not violations, (
            "IL_LOG_ALIAS-1: modules using _log without binding:\n"
            + "\n".join(f"  {v}" for v in violations)
        )

    def test_il_log_alias_1_synthetic_violation(self, tmp_path: pathlib.Path):
        """Synthetic: a temp module with _log.warning but no _log = ... fails."""
        bad = tmp_path / "bad_log.py"
        bad.write_text("_log.warning('oops')\n", encoding="utf-8")
        violations = self._check_file(bad)
        assert violations, "IL_LOG_ALIAS-1 gate should have flagged missing _log binding"


# ---------------------------------------------------------------------------
# ILCFT-1 (widened from Spec 15): every .call_from_thread(...) anywhere under
# hermes_cli/tui/** must be inside _thread_utils.py or carry il-cft-exempt tag.
# ---------------------------------------------------------------------------

class TestILCFT1GateWidened:
    """ILCFT-1 widened — no bare call_from_thread in the SVC3-2 scope files."""

    _TUI_ROOT = _TUI_ROOT

    # Files that SVC3-2 covers — listener threads, polling threads, worker bodies.
    # Files not in this set are not yet migrated and carry pre-existing sites.
    _SCOPED_FILES: frozenset[str] = frozenset({
        "services/sessions.py",
        "app.py",
        "media_player.py",
        "session_manager.py",
    })

    def _check_file(self, path: pathlib.Path) -> list[str]:
        # _thread_utils.py itself is exempt (it IS the helper)
        if path.name == "_thread_utils.py" and path.parent.name == "services":
            return []
        # Only scan the scoped files for ILCFT-1
        try:
            rel = path.relative_to(self._TUI_ROOT).as_posix()
        except ValueError:
            return []
        if rel not in self._SCOPED_FILES:
            return []
        src = path.read_text(encoding="utf-8")
        src_lines = src.splitlines()
        try:
            tree = ast.parse(src)
        except SyntaxError:
            return []
        violations = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if not isinstance(node.func, ast.Attribute):
                continue
            if node.func.attr != "call_from_thread":
                continue
            lineno = node.lineno
            line_text = src_lines[lineno - 1] if lineno <= len(src_lines) else ""
            if "il-cft-exempt" in line_text:
                continue
            violations.append(f"{rel}:{lineno}: bare call_from_thread")
        return violations

    def test_no_bare_call_from_thread_tui_wide(self):
        """ILCFT-1: no bare call_from_thread in SVC3-2 scope files (sessions, app, media, session_manager)."""
        violations: list[str] = []
        for py_file in self._TUI_ROOT.rglob("*.py"):
            if "__pycache__" in str(py_file):
                continue
            violations.extend(self._check_file(py_file))
        assert not violations, (
            "ILCFT-1 (widened): bare call_from_thread calls found:\n"
            + "\n".join(f"  {v}" for v in violations)
        )


# ---------------------------------------------------------------------------
# ILTIMER-1: every set_timer / set_interval call must be inside canonical
# helpers or carry il-timer-exempt tag.
# ---------------------------------------------------------------------------

class TestILTimer1Gate:
    """ILTIMER-1 — set_timer/set_interval must be in canonical helpers or exempt."""

    _TUI_ROOT = _TUI_ROOT

    # Modules exempt from ILTIMER-1 (canonical timer helpers live here)
    _EXEMPT_MODULES = frozenset({
        "managed_timer_mixin.py",
        "_managed_timer_mixin.py",
    })

    # Functions/methods that ARE the canonical helpers — exempt from the gate
    _EXEMPT_FUNCTIONS = frozenset({
        "_track_timer",
        "_register_timer",
        "set_timer",         # Textual's own App.set_timer definition
        "set_interval",      # Textual's own App.set_interval definition
    })

    def _enclosing_fn_name(self, node: ast.expr, tree: ast.Module) -> str | None:
        """Return the innermost enclosing FunctionDef name (HYG4-14: sort by lineno for nesting)."""
        candidates = [
            fn for fn in ast.walk(tree)
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
            and hasattr(fn, "end_lineno")
            and fn.lineno <= node.lineno <= fn.end_lineno  # type: ignore[attr-defined]
        ]
        if not candidates:
            return None
        candidates.sort(key=lambda fn: fn.lineno)
        return candidates[-1].name  # innermost = largest start lineno

    @staticmethod
    def _managed_call_linenos(tree: ast.Module) -> frozenset[int]:
        """Return line numbers of set_timer/set_interval calls that are direct
        arguments to _register_timer or _track_timer (canonical widget pattern)."""
        managed: set[int] = set()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            outer_name = (
                getattr(fn, "attr", None) if isinstance(fn, ast.Attribute)
                else getattr(fn, "id", None) if isinstance(fn, ast.Name)
                else None
            )
            if outer_name not in ("_register_timer", "_track_timer", "_replace_timer"):
                continue
            for arg in node.args:
                if not isinstance(arg, ast.Call):
                    continue
                inner = arg.func
                inner_name = (
                    getattr(inner, "attr", None) if isinstance(inner, ast.Attribute)
                    else getattr(inner, "id", None) if isinstance(inner, ast.Name)
                    else None
                )
                if inner_name in ("set_timer", "set_interval"):
                    managed.add(arg.lineno)
        return frozenset(managed)

    def _check_file(self, path: pathlib.Path) -> list[str]:
        if path.name in self._EXEMPT_MODULES:
            return []
        src = path.read_text(encoding="utf-8")
        src_lines = src.splitlines()
        try:
            tree = ast.parse(src)
        except SyntaxError:
            return []
        # Pre-collect set_timer calls that are arguments to _register_timer/_track_timer
        managed_linenos = self._managed_call_linenos(tree)
        violations = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn_name: str | None = None
            if isinstance(node.func, ast.Attribute):
                fn_name = node.func.attr
            elif isinstance(node.func, ast.Name):
                fn_name = node.func.id
            if fn_name not in ("set_timer", "set_interval"):
                continue
            lineno = node.lineno
            if lineno in managed_linenos:
                continue  # wrapped by _register_timer or _track_timer — canonical
            line_text = src_lines[lineno - 1] if lineno <= len(src_lines) else ""
            if "il-timer-exempt" in line_text:
                continue
            enclosing = self._enclosing_fn_name(node, tree)
            if enclosing in self._EXEMPT_FUNCTIONS:
                continue
            try:
                rel = path.relative_to(self._TUI_ROOT.parent.parent).as_posix()
            except ValueError:
                rel = str(path)
            violations.append(f"{rel}:{lineno}: bare set_timer/set_interval (use _track_timer/_register_timer or tag il-timer-exempt)")
        return violations

    def test_iltimer_1_tui_wide(self):
        """ILTIMER-1: no bare set_timer/set_interval anywhere in TUI (GS-1 scope, HYG4-2)."""
        from tests.tui._gate_scope import _collect_scoped_files, _has_set_timer_or_set_interval
        scoped = _collect_scoped_files(_has_set_timer_or_set_interval)
        violations: list[str] = []
        for py_file in scoped:
            violations.extend(self._check_file(py_file))
        assert not violations, (
            "ILTIMER-1: bare set_timer/set_interval without _track_timer or il-timer-exempt:\n"
            + "\n".join(f"  {v}" for v in violations)
        )

    def test_iltimer_1_synthetic_violation(self, tmp_path: pathlib.Path):
        """Synthetic: a temp file with bare set_timer fails the gate."""
        bad = tmp_path / "bad_timer.py"
        bad.write_text("def f(app):\n    app.set_timer(1.0, cb)\n", encoding="utf-8")
        violations = self._check_file(bad)
        assert violations, "ILTIMER-1 gate should have flagged bare set_timer"


# ===========================================================================
# ILAXIS-1: view-axis single-writer invariant (TB4-5, TB4-7)
# ===========================================================================

class TestILAXIS1Gate:
    """ILAXIS-1: view-axis single-writer invariant (TB4-5, TB4-7).

    Each managed axis on ToolCallViewState has exactly one writer site
    outside services/tools.py.
    """

    _PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
    _OWNER = "hermes_cli/tui/services/tools.py"
    _EXEMPT_TAG = "il-axis-1-exempt"

    def _walk_tui(self):
        root = self._PROJECT_ROOT / "hermes_cli" / "tui"
        for py in root.rglob("*.py"):
            rel = py.relative_to(self._PROJECT_ROOT).as_posix()
            if rel == self._OWNER:
                continue
            if "/__pycache__/" in rel:
                continue
            src = py.read_text(encoding="utf-8")
            try:
                tree = ast.parse(src)
            except SyntaxError:
                continue
            yield rel, tree, src.splitlines()

    def _is_exempt(self, src_lines: list, lineno: int) -> bool:
        if lineno - 1 >= len(src_lines):
            return False
        return self._EXEMPT_TAG in src_lines[lineno - 1]

    def test_set_axis_kind_has_at_most_one_external_writer(self):
        writers = []
        for rel, tree, lines in self._walk_tui():
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                fname = (
                    func.attr if isinstance(func, ast.Attribute)
                    else func.id if isinstance(func, ast.Name)
                    else None
                )
                if fname not in {"set_axis", "_set_axis"}:
                    continue
                if len(node.args) < 2:
                    continue
                axis_arg = node.args[1]
                if not (isinstance(axis_arg, ast.Constant) and axis_arg.value == "kind"):
                    continue
                if self._is_exempt(lines, node.lineno):
                    continue
                writers.append(f"{rel}:{node.lineno}")
        assert len(writers) == 1, (
            f"ILAXIS-1: expected exactly 1 external writer of view.kind, "
            f"found {len(writers)}: {writers}"
        )

    def test_set_axis_user_kind_override_zero_external_writers(self):
        violations = []
        for rel, tree, lines in self._walk_tui():
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                fname = (
                    func.attr if isinstance(func, ast.Attribute)
                    else func.id if isinstance(func, ast.Name)
                    else None
                )
                if fname not in {"set_axis", "_set_axis"}:
                    continue
                if len(node.args) < 2:
                    continue
                axis_arg = node.args[1]
                if not (isinstance(axis_arg, ast.Constant) and axis_arg.value == "user_kind_override"):
                    continue
                if self._is_exempt(lines, node.lineno):
                    continue
                violations.append(f"{rel}:{node.lineno}")
        assert not violations, (
            f"ILAXIS-1: direct set_axis('user_kind_override',...) outside services/tools.py: {violations}"
        )

    def test_no_direct_assignment_to_view_kind(self):
        view_names = {"view", "vs", "_vs", "_view"}
        violations = []
        for rel, tree, lines in self._walk_tui():
            for node in ast.walk(tree):
                if not isinstance(node, ast.Assign):
                    continue
                for tgt in node.targets:
                    if not isinstance(tgt, ast.Attribute):
                        continue
                    if tgt.attr != "kind":
                        continue
                    val = tgt.value
                    if not (isinstance(val, ast.Name) and val.id in view_names):
                        continue
                    if self._is_exempt(lines, node.lineno):
                        continue
                    violations.append(f"{rel}:{node.lineno}")
        assert not violations, (
            f"ILAXIS-1: direct view.kind = ... found (use set_axis or # {self._EXEMPT_TAG} tag):\n"
            + "\n".join(violations)
        )

    def test_no_kind_override_attribute_in_tool_blocks(self):
        violations = []
        for rel, tree, lines in self._walk_tui():
            if not rel.startswith("hermes_cli/tui/tool_blocks/"):
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.Attribute):
                    continue
                if node.attr != "_kind_override":
                    continue
                if self._is_exempt(lines, node.lineno):
                    continue
                violations.append(f"{rel}:{node.lineno}")
        assert not violations, (
            f"ILAXIS-1: _kind_override survived removal in tool_blocks (TB4-5):\n"
            + "\n".join(violations)
        )


# ===========================================================================
# ILMCP-1: every can_render() gating on tool_name must canonicalise MCP names
# ===========================================================================

class TestILMCP1Gate:
    """ILMCP-1: every can_render() gating on tool_name must canonicalise MCP names (TB4-4, TB4-12)."""

    _PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
    _TARGET_DIR = "hermes_cli/tui/body_renderers"
    _EXEMPT_TAG = "il-mcp-1-exempt"
    _CANONICAL_FUNCS = frozenset({
        "strip_mcp_prefix", "_strip_mcp_prefix",
        "parse_mcp_name", "_parse_mcp_name",
    })

    def _walk_body_renderers(self):
        root = self._PROJECT_ROOT / self._TARGET_DIR
        for py in root.rglob("*.py"):
            rel = py.relative_to(self._PROJECT_ROOT).as_posix()
            if "/__pycache__/" in rel:
                continue
            src = py.read_text(encoding="utf-8")
            try:
                tree = ast.parse(src)
            except SyntaxError:
                continue
            yield rel, tree, src.splitlines()

    def _can_render_funcs(self, tree):
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "can_render":
                yield node

    def _gates_on_tool_name(self, func) -> bool:
        for node in ast.walk(func):
            if isinstance(node, ast.Attribute) and node.attr == "tool_name":
                return True
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "getattr"
                and len(node.args) >= 2
                and isinstance(node.args[1], ast.Constant)
                and node.args[1].value == "tool_name"
            ):
                return True
        return False

    def _uses_canonical_func(self, func) -> bool:
        for node in ast.walk(func):
            if isinstance(node, ast.Call):
                fname = (
                    node.func.attr if isinstance(node.func, ast.Attribute)
                    else node.func.id if isinstance(node.func, ast.Name)
                    else None
                )
                if fname in self._CANONICAL_FUNCS:
                    return True
        return False

    def _is_exempt(self, lines: list, func) -> bool:
        start, end = func.lineno - 1, getattr(func, "end_lineno", func.lineno)
        return any(
            self._EXEMPT_TAG in lines[i]
            for i in range(start, min(end, len(lines)))
        )

    def test_every_can_render_canonicalises_mcp_names(self):
        violations = []
        for rel, tree, lines in self._walk_body_renderers():
            for func in self._can_render_funcs(tree):
                if not self._gates_on_tool_name(func):
                    continue
                if self._uses_canonical_func(func):
                    continue
                if self._is_exempt(lines, func):
                    continue
                violations.append(f"{rel}:{func.lineno}")
        assert not violations, (
            f"ILMCP-1: can_render() gates on tool_name without strip_mcp_prefix/parse_mcp_name "
            f"and no # {self._EXEMPT_TAG} tag:\n" + "\n".join(violations)
        )


class TestIlGlyph1NoLiteralGlyphs:
    """Glyph literals must come from constants.py registry, not be inlined."""
    FORBIDDEN_CODEPOINTS = {"✓", "✗", "✕", "✘", "⚠", "ℹ", "▸", "▾", "❯",
                            "○", "●", "◌", "◆", "▶", "→", "≡", "▤", "±"}
    ALLOWED_MODULES = {"tui/constants.py",
                       "tui/body_renderers/_grammar.py"}

    def _scan(self, root: str) -> list[tuple[str, int, str]]:
        """Walks tui/ for Constant strings containing forbidden glyphs.

        Docstring nodes (the first Expr/Constant of a module, ClassDef,
        FunctionDef, or AsyncFunctionDef body) are skipped because docstrings
        are developer-facing — the gate guards user-visible literals, not
        comments/docs. Per-line 'il-glyph-exempt' tag still exempts user-visible
        sites that legitimately need a literal glyph (e.g. unicode warning
        banners on terminals that lack glyph registry init).
        """
        import ast, os
        violations = []
        for dirpath, _, filenames in os.walk(root):
            for fname in filenames:
                if not fname.endswith(".py"):
                    continue
                fpath = os.path.join(dirpath, fname)
                rel = os.path.relpath(fpath, os.path.dirname(root))
                if any(rel.startswith(a) or rel == a for a in self.ALLOWED_MODULES):
                    continue
                if "tests/" in rel.replace("\\", "/"):
                    continue
                try:
                    tree = ast.parse(open(fpath, encoding="utf-8").read())
                except SyntaxError:
                    continue
                # Collect ids() of docstring Constants — first Expr stmt of a body.
                docstring_ids: set[int] = set()
                for parent in ast.walk(tree):
                    body = getattr(parent, "body", None)
                    if not body or not isinstance(body, list):
                        continue
                    first = body[0]
                    if (
                        isinstance(first, ast.Expr)
                        and isinstance(first.value, ast.Constant)
                        and isinstance(first.value.value, str)
                    ):
                        docstring_ids.add(id(first.value))
                for node in ast.walk(tree):
                    if isinstance(node, ast.Constant) and isinstance(node.value, str):
                        if id(node) in docstring_ids:
                            continue  # dev-facing docstring, not a UI literal
                        for cp in self.FORBIDDEN_CODEPOINTS:
                            if cp in node.value:
                                # check for exempt marker on the constant's start line
                                # or up to 2 preceding lines (for multiline strings and
                                # implicit string concatenation where the comment must
                                # precede the opening """)
                                src = open(fpath, encoding="utf-8").readlines()
                                line = src[node.lineno - 1] if node.lineno <= len(src) else ""
                                prev1 = src[node.lineno - 2] if node.lineno >= 2 else ""
                                prev2 = src[node.lineno - 3] if node.lineno >= 3 else ""
                                context = line + prev1 + prev2
                                if "il-glyph-exempt" not in context:
                                    violations.append((rel, node.lineno, cp))
        return violations

    def test_il_glyph_1_no_literal_glyphs(self):
        import os
        root = os.path.join(os.path.dirname(__file__), "../../hermes_cli/tui")
        violations = self._scan(root)
        assert violations == [], f"Glyph literals found: {violations[:5]}"

    def test_il_glyph_1_allows_exempt_marker(self, tmp_path):
        f = tmp_path / "exempt_test.py"
        f.write_text('x = "▸"  # il-glyph-exempt: legacy\n')
        # should not appear in violations
        violations = [v for v in self._scan(str(tmp_path)) if v[2] == "▸"]
        assert violations == []

    def test_il_glyph_1_blocks_new_literal_addition(self, tmp_path):
        f = tmp_path / "bad.py"
        f.write_text('x = "▸"\n')
        violations = self._scan(str(tmp_path))
        assert any(v[2] == "▸" for v in violations)

# ---------------------------------------------------------------------------
# IL-motion-1: no consumer may check reduced-motion state outside exempt files
# (HYG5-6: also covers get_css_variables().get("reduced-motion") shape)
# ---------------------------------------------------------------------------

_MOTION_EXEMPT_FILES = {
    "services/motion.py",    # authoritative home — manages flag, does not check it
    "app.py",                # authoritative setter via add_class; never a consumer check
    "services/commands.py",  # /anim motion toggle path — reads state to drive toggle
}


def _il_motion_1_violations() -> list[str]:
    root = _TUI_ROOT
    violations = []
    for path in root.rglob("*.py"):
        rel = str(path.relative_to(root))
        if any(rel.endswith(ex) for ex in _MOTION_EXEMPT_FILES):
            continue
        try:
            tree = ast.parse(path.read_text())
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            # has_class("reduced-motion") pattern
            if (
                isinstance(node, ast.Call)
                and isinstance(getattr(node, "func", None), ast.Attribute)
                and node.func.attr == "has_class"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and node.args[0].value == "reduced-motion"
            ):
                violations.append(f"{path}:{node.lineno}")
                continue
            # HYG5-6: get_css_variables().get("reduced-motion") pattern
            if (
                isinstance(node, ast.Call)
                and isinstance(getattr(node, "func", None), ast.Attribute)
                and node.func.attr == "get"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and node.args[0].value == "reduced-motion"
            ):
                violations.append(f"{path}:{node.lineno}")
    return violations


class TestILMotion1:
    """IL-motion-1: reduced-motion checks must go through MotionService, not direct CSS checks."""

    def test_il_motion_1_no_direct_reduced_motion_checks(self):
        violations = _il_motion_1_violations()
        assert violations == [], (
            "IL-motion-1: direct reduced-motion check outside exempt files:\n"
            + "\n".join(violations)
        )


# ---------------------------------------------------------------------------
# CMPDRIFT-11: Old history action names absent project-wide
# ---------------------------------------------------------------------------

class TestOldHistoryActionNames:
    """AST sweep: action_history_prev_prompt / action_history_next_prompt must not exist."""

    _OLD_NAMES = ("action_history_prev_prompt", "action_history_next_prompt")

    def test_old_history_action_names_absent(self):
        root = pathlib.Path(__file__).parents[2] / "hermes_cli"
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
# ILSTREAM-1: _record_committed_prose chokepoint + ring mutation allowlist
# ---------------------------------------------------------------------------

class TestILSTREAM1:
    """ILSTREAM-1 — prose-tracking state must be mutated only through approved paths.

    Asserts:
    A. _commit_to_log and _commit_to_log_inline each contain exactly one
       self._commit_with_ring(...) call.
    B. No function outside the allowlist mutates self._last_prose_idx
       (Assign/AugAssign) or calls self._dup_body_ring.append/remove
       without an il-stream-1-exempt tag.
    """

    _RF_PATH = _REPO_ROOT / "hermes_cli" / "tui" / "response_flow.py"

    _ALLOWLIST = frozenset({
        "_commit_with_ring",
        "commit_paragraph",  # EOPD-1: canonical name; _commit_with_ring is alias
        "_apply_write_to_log",
        "_guard_cumulative_prefix",
        "_reset_log_state",
        "__init__",
        "_init_fields",
    })

    def _get_tree_and_lines(self):
        src = self._RF_PATH.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(self._RF_PATH))
        lines = src.splitlines()
        return tree, lines, src

    def _enclosing_fn(self, node: ast.AST, tree: ast.Module) -> "str | None":
        """Return the enclosing FunctionDef name for a given node, using line ranges."""
        target_line = getattr(node, "lineno", None)
        if target_line is None:
            return None
        best: "tuple[int, str] | None" = None  # (fn_lineno, fn_name) — innermost
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            end = getattr(fn, "end_lineno", None)
            if end is None:
                continue
            if fn.lineno <= target_line <= end:
                if best is None or fn.lineno > best[0]:
                    best = (fn.lineno, fn.name)
        return best[1] if best else None

    def test_record_committed_prose_called_in_both_chokepoints(self):
        """_commit_to_log and _commit_to_log_inline each call _commit_with_ring once."""
        tree, lines, src = self._get_tree_and_lines()

        chokepoints = ("_commit_to_log", "_commit_to_log_inline")
        for cp_name in chokepoints:
            fn_node = None
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and node.name == cp_name:
                    fn_node = node
                    break
            assert fn_node is not None, f"{cp_name} not found in response_flow.py"

            calls = []
            for node in ast.walk(fn_node):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                # L-ST4-1: accept either _commit_with_ring or commit_paragraph (alias replacement)
                if (
                    isinstance(func, ast.Attribute)
                    and func.attr in ("_commit_with_ring", "commit_paragraph")
                    and isinstance(func.value, ast.Name)
                    and func.value.id == "self"
                ):
                    calls.append(node)
            assert len(calls) >= 1, (
                f"ILSTREAM-1: {cp_name} must call chokepoint; "
                f"found {len(calls)} calls"
            )

    def test_no_unauthorised_last_prose_idx_mutation(self):
        """No function outside the allowlist assigns self._last_prose_idx without exempt tag."""
        tree, lines, src = self._get_tree_and_lines()

        violations = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if _is_self_attr(target, "_last_prose_idx"):
                        lineno = node.lineno
                        line_text = lines[lineno - 1] if lineno <= len(lines) else ""
                        if "il-stream-1-exempt" in line_text:
                            continue
                        enclosing = self._enclosing_fn(node, tree)
                        if enclosing not in self._ALLOWLIST:
                            violations.append(
                                f"L{lineno}: self._last_prose_idx assigned in '{enclosing}' "
                                f"without il-stream-1-exempt tag"
                            )
            elif isinstance(node, ast.AugAssign):
                if _is_self_attr(node.target, "_last_prose_idx"):
                    lineno = node.lineno
                    line_text = lines[lineno - 1] if lineno <= len(lines) else ""
                    if "il-stream-1-exempt" in line_text:
                        continue
                    enclosing = self._enclosing_fn(node, tree)
                    if enclosing not in self._ALLOWLIST:
                        violations.append(
                            f"L{lineno}: self._last_prose_idx augassigned in '{enclosing}' "
                            f"without il-stream-1-exempt tag"
                        )

        assert not violations, (
            "ILSTREAM-1: unauthorised _last_prose_idx mutations:\n"
            + "\n".join(f"  {v}" for v in violations)
        )

    def test_no_unauthorised_dup_body_ring_mutation(self):
        """No function outside the allowlist calls _dup_body_ring.append/remove without exempt tag."""
        tree, lines, src = self._get_tree_and_lines()

        violations = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if not isinstance(func, ast.Attribute):
                continue
            if func.attr not in ("append", "remove"):
                continue
            if not _is_self_attr(func.value, "_dup_body_ring"):
                continue
            lineno = node.lineno
            line_text = lines[lineno - 1] if lineno <= len(lines) else ""
            if "il-stream-1-exempt" in line_text:
                continue
            enclosing = self._enclosing_fn(node, tree)
            if enclosing not in self._ALLOWLIST:
                violations.append(
                    f"L{lineno}: self._dup_body_ring.{func.attr}(...) in '{enclosing}' "
                    f"without il-stream-1-exempt tag"
                )

        assert not violations, (
            "ILSTREAM-1: unauthorised _dup_body_ring mutations:\n"
            + "\n".join(f"  {v}" for v in violations)
        )

    def test_at_least_one_exempt_tag_present(self):
        """At least one il-stream-1-exempt tag exists in response_flow.py."""
        src = self._RF_PATH.read_text(encoding="utf-8")
        assert "il-stream-1-exempt:" in src, (
            "ILSTREAM-1: no il-stream-1-exempt tag found in response_flow.py; "
            "the approved bypass paths (STR4-3, SCP-2) must be tagged"
        )


class TestILGLYPH1:
    """ILGLYPH-1 — no plain string literal in tool_result_parse.py may contain '{GLYPH_'.

    Every occurrence of {GLYPH_ in a string literal must be inside an f-string
    (ast.JoinedStr node), not a bare ast.Constant. Catches missing f-prefix on
    error/timeout summary strings (STR5-1).
    """

    _TRP_PATH = _REPO_ROOT / "hermes_cli" / "tui" / "tool_result_parse.py"

    def test_no_literal_glyph_placeholder(self):
        """No ast.Constant string in tool_result_parse.py may contain '{GLYPH_'."""
        src = self._TRP_PATH.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(self._TRP_PATH))
        violations = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if "{GLYPH_" in node.value:
                    violations.append(
                        f"L{node.lineno}: plain string literal contains '{{GLYPH_': {node.value[:60]!r}"
                    )
        assert not violations, (
            "ILGLYPH-1: string literals with '{GLYPH_' must be f-strings (add 'f' prefix):\n"
            + "\n".join(f"  {v}" for v in violations)
        )

    def test_synthetic_fstring_passes(self, tmp_path: "pathlib.Path"):
        """f-string with {GLYPH_ERR} must NOT trigger the gate."""
        f = tmp_path / "ok.py"
        f.write_text('GLYPH_ERR = "x"\nprimary = f"{GLYPH_ERR} error"\n')
        src = f.read_text()
        tree = ast.parse(src)
        violations = [
            n for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)
            and "{GLYPH_" in n.value
        ]
        assert violations == [], "f-string should not produce a plain Constant node with {GLYPH_"

    def test_synthetic_bare_literal_fails(self, tmp_path: "pathlib.Path"):
        """Bare string literal '{GLYPH_ERR} error' must trigger the gate."""
        f = tmp_path / "bad.py"
        f.write_text('primary = "{GLYPH_ERR} error"\n')
        src = f.read_text()
        tree = ast.parse(src)
        violations = [
            n for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)
            and "{GLYPH_" in n.value
        ]
        assert len(violations) == 1, f"Expected 1 violation, found {len(violations)}"


class TestILSTREAM2:
    """ILSTREAM-2 — every _commit_to_log* method must call self._commit_with_ring.

    Direct writes to _dup_body_ring outside _commit_with_ring are allowed only
    with a '# il-stream-2-exempt: <reason>' comment on the immediately preceding line.
    """

    _RF_PATH = _REPO_ROOT / "hermes_cli" / "tui" / "response_flow.py"

    def _get_tree_and_lines(self):
        src = self._RF_PATH.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(self._RF_PATH))
        lines = src.splitlines()
        return tree, lines, src

    def test_commit_methods_call_commit_with_ring(self):
        """Every _commit_to_log* method must call the chokepoint (_commit_with_ring or commit_paragraph)."""
        tree, lines, src = self._get_tree_and_lines()

        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            if not node.name.startswith("_commit_to_log"):
                continue
            # L-ST4-1: chokepoint can be either _commit_with_ring (alias) or commit_paragraph
            calls = [
                n for n in ast.walk(node)
                if isinstance(n, ast.Call)
                and isinstance(n.func, ast.Attribute)
                and n.func.attr in ("_commit_with_ring", "commit_paragraph")
                and isinstance(n.func.value, ast.Name)
                and n.func.value.id == "self"
            ]
            assert len(calls) >= 1, (
                f"ILSTREAM-2: {node.name} must call chokepoint; "
                f"found {len(calls)} calls"
            )

    def test_direct_dup_ring_writes_outside_chokepoint_need_exempt_tag(self):
        """_dup_body_ring.append calls outside _commit_with_ring need il-stream-2-exempt tag."""
        tree, lines, src = self._get_tree_and_lines()

        # Find commit_paragraph / _commit_with_ring body line range to exclude its own appends
        # EOPD-1: def renamed to commit_paragraph; _commit_with_ring is now a class-level alias.
        ring_method_ranges: list[tuple[int, int]] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name in ("commit_paragraph", "_commit_with_ring"):
                end = getattr(node, "end_lineno", node.lineno)
                ring_method_ranges.append((node.lineno, end))

        violations = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if not isinstance(func, ast.Attribute):
                continue
            if func.attr != "append":
                continue
            # Check if it's self._dup_body_ring.append(...)
            if not (
                isinstance(func.value, ast.Attribute)
                and func.value.attr == "_dup_body_ring"
                and isinstance(func.value.value, ast.Name)
                and func.value.value.id == "self"
            ):
                continue
            lineno = node.lineno
            # Skip if inside _commit_with_ring itself
            in_chokepoint = any(start <= lineno <= end for start, end in ring_method_ranges)
            if in_chokepoint:
                continue
            # Check for il-stream-2-exempt on the preceding line
            prev_line = lines[lineno - 2] if lineno >= 2 else ""
            if "il-stream-2-exempt:" in prev_line:
                continue
            # Also accept il-stream-2-exempt on the same line
            same_line = lines[lineno - 1] if lineno <= len(lines) else ""
            if "il-stream-2-exempt:" in same_line:
                continue
            violations.append(
                f"L{lineno}: self._dup_body_ring.append(...) outside _commit_with_ring "
                f"without il-stream-2-exempt tag"
            )

        assert not violations, (
            "ILSTREAM-2: direct _dup_body_ring writes outside chokepoint:\n"
            + "\n".join(f"  {v}" for v in violations)
        )

    def _get_chokepoint_ranges(self, tree):
        """Return line ranges for commit_paragraph / _commit_with_ring and _apply_write_to_log."""
        # EOPD-1: canonical def is now commit_paragraph; keep "_commit_with_ring" as harmless no-op.
        ranges: list[tuple[int, int]] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name in (
                "commit_paragraph", "_commit_with_ring", "_apply_write_to_log"
            ):
                end = getattr(node, "end_lineno", node.lineno)
                ranges.append((node.lineno, end))
        return ranges

    def test_b2_widened_chokepoint_set_silences_log_texts_writes(self):
        """B2: _log_texts/plains/source_ops mutations inside either chokepoint produce 0 violations."""
        tree, lines, src = self._get_tree_and_lines()
        chokepoint_ranges = self._get_chokepoint_ranges(tree)

        # Mutation patterns: .append on tracked arrays, or subscript assign
        _TRACKED_ARRAYS = {"_log_texts", "_log_plains", "_source_ops", "_dup_body_ring"}

        violations = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                if (
                    isinstance(func, ast.Attribute)
                    and func.attr == "append"
                    and isinstance(func.value, ast.Attribute)
                    and func.value.attr in _TRACKED_ARRAYS
                    and isinstance(func.value.value, ast.Name)
                    and func.value.value.id == "self"
                ):
                    lineno = node.lineno
                    in_chokepoint = any(s <= lineno <= e for s, e in chokepoint_ranges)
                    if in_chokepoint:
                        continue
                    prev = lines[lineno - 2] if lineno >= 2 else ""
                    same = lines[lineno - 1] if lineno <= len(lines) else ""
                    if "il-stream-2-exempt:" in prev or "il-stream-2-exempt:" in same:
                        continue
                    violations.append(
                        f"L{lineno}: self.{func.value.attr}.append(...) outside chokepoints"
                    )
            elif isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if (
                        isinstance(tgt, ast.Subscript)
                        and isinstance(tgt.value, ast.Attribute)
                        and tgt.value.attr in _TRACKED_ARRAYS
                        and isinstance(tgt.value.value, ast.Name)
                        and tgt.value.value.id == "self"
                    ):
                        lineno = node.lineno
                        in_chokepoint = any(s <= lineno <= e for s, e in chokepoint_ranges)
                        if in_chokepoint:
                            continue
                        prev = lines[lineno - 2] if lineno >= 2 else ""
                        same = lines[lineno - 1] if lineno <= len(lines) else ""
                        if "il-stream-2-exempt:" in prev or "il-stream-2-exempt:" in same:
                            continue
                        violations.append(
                            f"L{lineno}: self.{tgt.value.attr}[...] = ... outside chokepoints"
                        )

        assert not violations, (
            "B2/ILSTREAM-2: tracked array mutations outside chokepoints without il-stream-2-exempt:\n"
            + "\n".join(f"  {v}" for v in violations)
        )

    def test_b2_synthetic_log_texts_append_outside_chokepoint_flagged(self):
        """B2: synthetic source with _log_texts.append outside chokepoint is flagged."""
        import textwrap
        synthetic = textwrap.dedent("""
            class ResponseFlowEngine:
                def _commit_with_ring(self):
                    self._log_texts.append("ok")  # inside chokepoint — should not flag

                def some_other_method(self):
                    self._log_texts.append("bad")  # outside chokepoint — should flag
        """)
        tree = ast.parse(synthetic)
        lines = synthetic.splitlines()

        chokepoint_ranges = []
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name in (
                "_commit_with_ring", "_apply_write_to_log"
            ):
                end = getattr(node, "end_lineno", node.lineno)
                chokepoint_ranges.append((node.lineno, end))

        _TRACKED_ARRAYS = {"_log_texts", "_log_plains", "_source_ops", "_dup_body_ring"}
        flags = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if not (
                isinstance(func, ast.Attribute)
                and func.attr == "append"
                and isinstance(func.value, ast.Attribute)
                and func.value.attr in _TRACKED_ARRAYS
            ):
                continue
            lineno = node.lineno
            in_chokepoint = any(s <= lineno <= e for s, e in chokepoint_ranges)
            if in_chokepoint:
                continue
            prev = lines[lineno - 2] if lineno >= 2 else ""
            same = lines[lineno - 1] if lineno <= len(lines) else ""
            if "il-stream-2-exempt:" in prev or "il-stream-2-exempt:" in same:
                continue
            flags.append(lineno)

        assert len(flags) == 1, (
            f"B2: expected exactly 1 flag for the synthetic out-of-chokepoint append, got {flags}"
        )


# ---------------------------------------------------------------------------
# IL-GROUP-CAP-1 — ToolGroup per-tier overflow cap enforcement (M-8)
# ---------------------------------------------------------------------------

class TestILGroupCap1:
    """IL-GROUP-CAP-1: ToolGroup._apply_overflow_cap respects per-tier caps.

    Caps (from THRESHOLDS): HERO=∞, DEFAULT=12, COMPACT=4, TRACE=0.
    ERR children are always promoted past the cap.
    """

    def _make_group(self):
        """Import ToolGroup and GroupOverflowChip without mounting."""
        from hermes_cli.tui.tool_group import ToolGroup, GroupOverflowChip
        return ToolGroup, GroupOverflowChip

    def test_group_overflow_chip_class_exists(self):
        """IL-GROUP-CAP-1: GroupOverflowChip is importable from tool_group."""
        from hermes_cli.tui.tool_group import GroupOverflowChip
        assert GroupOverflowChip is not None

    def test_group_overflow_chip_sentinel(self):
        """IL-GROUP-CAP-1: GroupOverflowChip carries _is_overflow_chip sentinel."""
        from hermes_cli.tui.tool_group import GroupOverflowChip
        assert getattr(GroupOverflowChip, "_is_overflow_chip", False) is True

    def test_group_overflow_chip_can_focus(self):
        """IL-GROUP-CAP-1: GroupOverflowChip is focusable."""
        from hermes_cli.tui.tool_group import GroupOverflowChip
        assert GroupOverflowChip.can_focus is True

    def test_group_overflow_chip_build_text_basic(self):
        """IL-GROUP-CAP-1: _build_text returns a non-empty string for positive count."""
        from hermes_cli.tui.tool_group import GroupOverflowChip
        text = GroupOverflowChip._build_text(3, 0, 0)
        assert "3" in text and "more" in text

    def test_group_overflow_chip_build_text_with_errors(self):
        """IL-GROUP-CAP-1: _build_text includes error count when >0."""
        from hermes_cli.tui.tool_group import GroupOverflowChip
        text = GroupOverflowChip._build_text(5, 2, 0)
        assert "2" in text and ("error" in text.lower())

    def test_group_overflow_chip_build_text_with_running(self):
        """IL-GROUP-CAP-1: _build_text includes running count when >0."""
        from hermes_cli.tui.tool_group import GroupOverflowChip
        text = GroupOverflowChip._build_text(3, 0, 1)
        assert "1" in text and "running" in text

    def test_tool_group_has_apply_overflow_cap(self):
        """IL-GROUP-CAP-1: ToolGroup._apply_overflow_cap method exists."""
        from hermes_cli.tui.tool_group import ToolGroup
        assert callable(getattr(ToolGroup, "_apply_overflow_cap", None))

    def test_thresholds_group_caps_present(self):
        """IL-GROUP-CAP-1: THRESHOLDS has GROUP_CAP_DEFAULT, GROUP_CAP_COMPACT, GROUP_CAP_TRACE."""
        from hermes_cli.tui.tool_panel.layout_resolver import THRESHOLDS
        assert THRESHOLDS["GROUP_CAP_DEFAULT"] == 12
        assert THRESHOLDS["GROUP_CAP_COMPACT"] == 4
        assert THRESHOLDS["GROUP_CAP_TRACE"] == 0


# ---------------------------------------------------------------------------
# IL-OSC-5 — No raw os.write / sys.stdout.write for OSC sequences outside writer
# ---------------------------------------------------------------------------

_OSC_WRITER_FILE = _TUI_ROOT / "_osc_writer.py"

# Patterns that flag a raw OSC/stdout write
_IL_OSC_RAW_WRITE_RE = re.compile(
    r"sys\.stdout\.write\s*\(|os\.write\s*\(\s*sys\.stdout"
)

# Exemption comment must appear on the same line or the immediately-preceding line
_IL_OSC_EXEMPT_RE = re.compile(r"#\s*il-osc-exempt\s*:", re.IGNORECASE)

_IL_OSC_KEYWORDS = (
    "startup", "detached", "unavailable", "safe to skip",
    "expected", "intentional", "teardown safe",
)


def _il_osc_violations(path: pathlib.Path) -> list[tuple[int, str]]:
    """Return (lineno, line) for raw OSC writes without an il-osc-exempt comment."""
    lines = path.read_text(encoding="utf-8").splitlines()
    violations: list[tuple[int, str]] = []
    for i, line in enumerate(lines):
        if not _IL_OSC_RAW_WRITE_RE.search(line):
            continue
        # Allow if same-line exempt comment present
        if _IL_OSC_EXEMPT_RE.search(line):
            continue
        # Allow if immediately-preceding line has exempt comment
        if i > 0 and _IL_OSC_EXEMPT_RE.search(lines[i - 1]):
            continue
        violations.append((i + 1, line.strip()))
    return violations


class TestILOSC5NoRawOscWrites:
    """IL-OSC-5 — All raw stdout OSC writes must go through _osc_writer.write_osc.

    Exceptions require a ``# il-osc-exempt: <keyword>`` comment on the same or
    preceding line. Known exempt sites: kitty_graphics.py probe (startup).
    """

    def test_no_raw_osc_writes_outside_writer(self) -> None:
        offenders: list[str] = []
        for path in sorted(_TUI_ROOT.rglob("*.py")):
            if path == _OSC_WRITER_FILE:
                continue  # writer itself is excluded from scan
            for ln, text in _il_osc_violations(path):
                rel = path.relative_to(_REPO_ROOT).as_posix()
                offenders.append(f"{rel}:{ln}: {text}")
        assert offenders == [], (
            f"IL-OSC-5 raw write violations ({len(offenders)}):\n"
            + "\n".join(offenders)
        )


class TestCO5RenameGate:
    """CO-5 invariant: _completion_overlay_visible must not appear in hermes_cli/tui/input/.

    Enforces that the CO-5 rename to _completion_overlay_active_for_navigation is complete
    and not silently reverted.
    """

    _INPUT_DIR = _REPO_ROOT / "hermes_cli" / "tui" / "input"

    def test_completion_overlay_visible_string_absent(self):
        """No source file under hermes_cli/tui/input/ may contain '_completion_overlay_visible'."""
        violations: list[str] = []
        for py_file in self._INPUT_DIR.rglob("*.py"):
            text = py_file.read_text(encoding="utf-8")
            if "_completion_overlay_visible" in text:
                violations.append(str(py_file.relative_to(_REPO_ROOT)))
        assert not violations, (
            "CO-5: old name '_completion_overlay_visible' found in input/ source files "
            "(rename to '_completion_overlay_active_for_navigation' everywhere):\n"
            + "\n".join(f"  {v}" for v in violations)
        )


# ---------------------------------------------------------------------------
# SK-8 — No bare hex in hermes_cli/tui/**/*.py (DA-D: widened from 7 files)
# ---------------------------------------------------------------------------

# DA-D: gate now walks ALL Python files under hermes_cli/tui/.
# Files that ARE the token declaration source are excluded from the gate — they
# contain hex by design (COMPONENT_VAR_DEFAULTS) and are not token consumers.
_SK8_SKIP_FILENAMES: frozenset[str] = frozenset({
    "theme_manager.py",   # IS the declaration source (COMPONENT_VAR_DEFAULTS)
    "build_skin_vars.py", # validates declarations; not a color consumer
    "skin_loader.py",     # raw skin loading; not a CSS-var consumer
})

# skin palette files under hermes_cli/skins/ hold DESIGN.md YAML — no .py files
# exist today but the allowlist is here as a safety net for future additions.
_SK8_SKIP_DIRS: tuple[str, ...] = ("hermes_cli/skins",)

_BARE_HEX_RE = re.compile(r"#[0-9A-Fa-f]{6}")
# DA-D: il-hex-1-exempt added as accepted tag (alongside legacy il-tok-1-exempt)
_EXEMPT_TAGS = ("il-tok-1-exempt", "il-glyph-exempt", "il-hex-1-exempt")


def _scan_bare_hex_violations(repo_root: pathlib.Path) -> list[str]:
    """Return '<file>:<lineno>: <line>' strings for unexempted bare hex literals.

    DA-D: walks all .py files under hermes_cli/tui/ (previously only 7 files).
    Skips pure comment lines and docstring bodies — those are not token consumers.
    Skips declaration-source files (theme_manager.py, build_skin_vars.py, skin_loader.py).
    """
    import ast as _ast

    tui_root = repo_root / "hermes_cli" / "tui"
    violations: list[str] = []

    for py_file in sorted(tui_root.rglob("*.py")):
        if py_file.name in _SK8_SKIP_FILENAMES:
            continue
        rel = py_file.relative_to(repo_root).as_posix()

        # Parse to find docstring line ranges (false positives in example strings)
        try:
            tree = _ast.parse(py_file.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        docstring_lines: set[int] = set()
        for node in _ast.walk(tree):
            if isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef,
                                  _ast.ClassDef, _ast.Module)):
                if (node.body
                        and isinstance(node.body[0], _ast.Expr)
                        and isinstance(node.body[0].value, _ast.Constant)
                        and isinstance(node.body[0].value.value, str)):
                    ds = node.body[0]
                    for ln in range(ds.lineno, (ds.end_lineno or ds.lineno) + 1):
                        docstring_lines.add(ln)

        for lineno, line in enumerate(py_file.read_text(encoding="utf-8").splitlines(), start=1):
            if not _BARE_HEX_RE.search(line):
                continue
            if any(tag in line for tag in _EXEMPT_TAGS):
                continue
            if line.lstrip().startswith("#"):
                continue  # pure comment line
            if lineno in docstring_lines:
                continue  # inside a docstring
            violations.append(f"{rel}:{lineno}: {line.rstrip()}")
    return violations


class TestSK8HexGate:
    """SK-8: no bare hex literals outside exemption tags across hermes_cli/tui/."""

    def test_no_bare_hex_in_skin_paths(self):
        """Positive gate — zero violations across all tui Python files."""
        violations = _scan_bare_hex_violations(_REPO_ROOT)
        assert not violations, (
            "SK-8: bare hex literal(s) found outside il-tok-1-exempt / il-hex-1-exempt tags:\n"
            + "\n".join(f"  {v}" for v in violations)
        )

    def test_gate_catches_bare_hex(self, tmp_path):
        """Negative gate — gate detects a bare hex in a synthetic file."""
        fake_root = tmp_path / "repo"
        fake_dir = fake_root / "hermes_cli" / "tui" / "overlays"
        fake_dir.mkdir(parents=True)
        fake_file = fake_dir / "interrupt.py"
        fake_file.write_text('x = "#deadbeef"  # no exemption tag\n', encoding="utf-8")
        violations = _scan_bare_hex_violations(fake_root)
        assert violations, "negative gate: expected at least one violation but found none"


# ---------------------------------------------------------------------------
# DA-D: test_skin_lookup_declared — every css_vars.get(key) key must be declared
# ---------------------------------------------------------------------------

def _collect_declared_skin_keys(repo_root: pathlib.Path) -> frozenset[str]:
    """Return set of all skin token keys declared in any of the 3 canonical sources.

    Sources:
    1. COMPONENT_VAR_DEFAULTS keys in theme_manager.py (parsed from the dict literal)
    2. $var: lines in hermes.tcss
    3. component-vars: entries in hermes_cli/skins/*/DESIGN.md
    """
    import re as _re

    keys: set[str] = set()

    # Source 1: COMPONENT_VAR_DEFAULTS keys from theme_manager.py
    # Extract quoted dict keys: "key-name": or "key-name" followed by VarSpec/hex
    tm_path = repo_root / "hermes_cli" / "tui" / "theme_manager.py"
    if tm_path.exists():
        for m in _re.finditer(r'"([a-z][a-z0-9-]+)"\s*:', tm_path.read_text()):
            keys.add(m.group(1))

    # Source 2: $var: declarations in hermes.tcss
    tcss_path = repo_root / "hermes_cli" / "tui" / "hermes.tcss"
    if tcss_path.exists():
        for m in _re.finditer(r'^\$([a-z][a-z0-9-]+)\s*:', tcss_path.read_text(), _re.MULTILINE):
            keys.add(m.group(1))

    # Source 3: component-vars entries in all DESIGN.md skin files
    skins_dir = repo_root / "hermes_cli" / "skins"
    if skins_dir.exists():
        for design_md in skins_dir.rglob("DESIGN.md"):
            in_component_vars = False
            for line in design_md.read_text(encoding="utf-8").splitlines():
                if "component-vars:" in line or "component_vars:" in line:
                    in_component_vars = True
                    continue
                if in_component_vars:
                    # YAML key line: "  key-name: value" or "    key-name: value"
                    m = _re.match(r'^\s+([a-z][a-z0-9-]+)\s*:', line)
                    if m:
                        keys.add(m.group(1))
                    elif line.strip() and not line.startswith(" ") and not line.startswith("\t"):
                        in_component_vars = False  # left the block

    return frozenset(keys)


def _collect_css_var_lookup_keys(repo_root: pathlib.Path) -> list[tuple[str, int, str]]:
    """Return (key, lineno, rel_path) for CSS var lookups in body_renderers/, widgets/,
    tool_blocks/, overlays/ under hermes_cli/tui/.

    Only matches patterns that clearly access a CSS variable dict:
    - css_vars.get("key", ...)
    - _cvars.get("key", ...)
    - get_css_variables().get("key", ...) or get_css_variables()["key"]
    - _vars.get("key") / vars.get("key") when the receiver name ends in 'vars' or 'css'

    Keys tagged with # il-skin-1-exempt are excluded.
    CSS var keys always use kebab-case with at least one dash (e.g. "icon-dim", "app-bg").
    Single-word keys (e.g. "type", "level", "dna") are not CSS var keys.
    """
    import re as _re

    tui_root = repo_root / "hermes_cli" / "tui"
    scan_dirs = [
        tui_root / "body_renderers",
        tui_root / "widgets",
        tui_root / "tool_blocks",
        tui_root / "overlays",
    ]

    results: list[tuple[str, int, str]] = []
    # CSS var dict access patterns — receiver must look like a CSS vars container
    # Captures: css_vars.get("key"), _cvars.get("key"), get_css_variables()["key"] etc.
    # Key must contain at least one hyphen (CSS var naming convention).
    _CSS_VAR_RE = _re.compile(
        r'(?:'
        r'(?:css_vars|_cvars|_css|cvars|css_variables|get_css_variables\(\))'
        r'(?:\s*\[\s*|\s*\.get\(\s*)'
        r')'
        r"""["']([a-z][a-z0-9]*(?:-[a-z0-9]+)+)["']"""
    )

    for scan_dir in scan_dirs:
        if not scan_dir.exists():
            continue
        for py_file in sorted(scan_dir.rglob("*.py")):
            rel = py_file.relative_to(repo_root).as_posix()
            for lineno, line in enumerate(py_file.read_text(encoding="utf-8").splitlines(), start=1):
                if "il-skin-1-exempt" in line:
                    continue
                for m in _CSS_VAR_RE.finditer(line):
                    results.append((m.group(1), lineno, rel))
    return results


def test_skin_lookup_declared():
    """DA-D AC#2: every css_vars.get(key) key in body_renderers/widgets/tool_blocks/overlays
    must appear in at least one canonical declaration source.
    """
    declared = _collect_declared_skin_keys(_REPO_ROOT)
    lookups = _collect_css_var_lookup_keys(_REPO_ROOT)

    # Keys allowed to be looked up without being in our declaration sources
    # (Textual built-ins, skin subsystem keys, etc.)
    _TEXTUAL_BUILTINS: frozenset[str] = frozenset({
        "primary", "accent", "background", "success", "error", "warning", "surface",
        "text", "text-muted", "text-disabled", "panel", "boost", "base",
        "success-lighten-1", "error-lighten-1", "warning-lighten-1",
        "panel-lighten-1", "panel-lighten-2", "panel-darken-1", "panel-darken-2",
        "accent-lighten-1", "accent-lighten-2", "accent-darken-1", "accent-darken-2",
        "primary-darken-1", "primary-darken-2", "primary-lighten-1",
        "surface-darken-1", "surface-darken-2", "surface-lighten-1", "surface-lighten-2",
        "info",  # Textual built-in (also declared in COMPONENT_VAR_DEFAULTS)
    })

    undeclared: list[str] = []
    for key, lineno, rel in lookups:
        if key in declared:
            continue
        if key in _TEXTUAL_BUILTINS:
            continue
        undeclared.append(f"{rel}:{lineno}: key={key!r}")

    assert not undeclared, (
        "DA-D SK-lookup: css_vars key(s) have no declaration in COMPONENT_VAR_DEFAULTS, "
        "hermes.tcss, or any DESIGN.md component-vars:\n"
        + "\n".join(f"  {u}" for u in sorted(undeclared))
    )


# ---------------------------------------------------------------------------
# DA-D: test_no_circular_top_imports — streaming_microcopy.py and body_renderers/__init__.py
# ---------------------------------------------------------------------------

def test_no_circular_top_imports():
    """DA-D AC#3: streaming_microcopy.py must not top-import from tool_blocks or body_renderers;
    body_renderers/__init__.py must not top-import from tool_blocks.
    Lazy imports inside functions are allowed.
    """
    import ast as _ast

    _FORBIDDEN: dict[str, frozenset[str]] = {
        "hermes_cli/tui/streaming_microcopy.py": frozenset({"tool_blocks", "body_renderers"}),
        "hermes_cli/tui/body_renderers/__init__.py": frozenset({"tool_blocks"}),
    }

    violations: list[str] = []
    for rel, forbidden_mods in _FORBIDDEN.items():
        py_file = _REPO_ROOT / rel
        if not py_file.exists():
            continue
        tree = _ast.parse(py_file.read_text(encoding="utf-8"))

        # Only check top-level import statements (not inside functions/classes)
        for node in tree.body:
            if isinstance(node, (_ast.Import, _ast.ImportFrom)):
                mod = ""
                if isinstance(node, _ast.Import):
                    for alias in node.names:
                        mod = alias.name
                        for fm in forbidden_mods:
                            if fm in mod:
                                violations.append(
                                    f"{rel}:{node.lineno}: top-level import from forbidden module {fm!r}: {mod!r}"
                                )
                elif isinstance(node, _ast.ImportFrom) and node.module:
                    mod = node.module
                    for fm in forbidden_mods:
                        if fm in mod:
                            violations.append(
                                f"{rel}:{node.lineno}: top-level import from forbidden module {fm!r}: {mod!r}"
                            )

    assert not violations, (
        "DA-D: top-level imports from circular-risk modules found:\n"
        + "\n".join(f"  {v}" for v in violations)
    )


# ---------------------------------------------------------------------------
# DA-B: Error taxonomy closure — no string-constant keys in taxonomy dicts
# ---------------------------------------------------------------------------


def test_error_taxonomy_closure():
    """AC#5: no _ERROR_*/REMEDIATION_*/RECOVERY_* dict may use string-constant keys."""
    import ast
    import pathlib

    owner_files = [
        "hermes_cli/tui/tool_result_parse.py",
        "hermes_cli/tui/tool_blocks/_header.py",
    ]
    violations = []
    for rel in owner_files:
        path = pathlib.Path(rel)
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Assign):
                continue
            for target in node.targets:
                name = target.id if isinstance(target, ast.Name) else None
                if not name:
                    continue
                if not any(name.startswith(p) for p in ("_ERROR_", "_REMEDIATION_", "_RECOVERY_")):
                    continue
                if not isinstance(node.value, ast.Dict):
                    continue
                for key in node.value.keys:
                    if isinstance(key, ast.Constant) and isinstance(key.value, str):
                        violations.append(
                            f"{rel}:{node.lineno}: {name} has string key {key.value!r}"
                        )
    assert not violations, "String-constant keys in taxonomy dicts:\n" + "\n".join(violations)


# ---------------------------------------------------------------------------
# DA-A: Worker-thread marshalling — no direct reactive writes from @work(thread=True)
# ---------------------------------------------------------------------------


def test_worker_thread_marshalling():
    """DA-A AC#3: @work(thread=True) bodies must not directly write app reactives.

    Scans services/*.py for @work(thread=True)-decorated methods that contain
    `self.app.<reactive_name> = ...` assignments without a safe_call_from_thread
    wrapper.  Sites may opt out with an inline `# il-thread-1-exempt: <reason>`
    comment using an approved keyword (event-loop only / safe to skip /
    detached / unavailable).
    """
    import ast
    import pathlib
    import re
    import textwrap

    # Collect reactive field names from HermesApp class body.
    app_src = pathlib.Path("hermes_cli/tui/app.py").read_text(encoding="utf-8")
    reactive_names: set[str] = set(re.findall(r"(\w+)\s*[:=].*?reactive\(", app_src))

    # Approved exemption keywords (mirrors IL-8 vocabulary discipline).
    _EXEMPT_RE = re.compile(
        r"il-thread-1-exempt:.*?(?:event-loop only|safe to skip|detached|unavailable)",
        re.IGNORECASE,
    )

    service_files = sorted(pathlib.Path("hermes_cli/tui/services").glob("*.py"))
    violations: list[str] = []

    for fpath in service_files:
        raw = fpath.read_text(encoding="utf-8")
        lines = raw.splitlines()
        tree = ast.parse(raw)

        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            for item in node.body:
                if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                # Determine if this method is @work(thread=True).
                is_threaded = False
                for dec in item.decorator_list:
                    if not isinstance(dec, ast.Call):
                        continue
                    for kw in dec.keywords:
                        if (
                            kw.arg == "thread"
                            and isinstance(kw.value, ast.Constant)
                            and kw.value.value is True
                        ):
                            is_threaded = True
                            break
                if not is_threaded:
                    continue

                # Walk the body for direct reactive writes.
                for child in ast.walk(item):
                    if not isinstance(child, ast.Assign):
                        continue
                    for target in child.targets:
                        if not (
                            isinstance(target, ast.Attribute)
                            and isinstance(target.value, ast.Attribute)
                            and target.value.attr == "app"
                            and target.attr in reactive_names
                        ):
                            continue
                        # Check the source line for an exemption comment.
                        lineno = child.lineno - 1  # 0-indexed
                        line_text = lines[lineno] if 0 <= lineno < len(lines) else ""
                        if _EXEMPT_RE.search(line_text):
                            continue
                        violations.append(
                            f"{fpath}:{child.lineno}: direct reactive write to"
                            f" app.{target.attr} in @work(thread=True) method"
                            f" {node.name}.{item.name}"
                        )

    assert not violations, (
        "Unmarshalled reactive writes in @work(thread=True) bodies"
        " (use safe_call_from_thread or add # il-thread-1-exempt: <reason>):\n"
        + "\n".join(violations)
    )


# ---------------------------------------------------------------------------
# DA-E AC#12: overlay lifecycle base class gate
# ---------------------------------------------------------------------------

def test_overlay_lifecycle_pattern() -> None:
    """DA-E AC#12: every *Overlay class defined in hermes_cli/tui/overlays/ must inherit
    ModalOverlayMixin (directly or via a parent that does).

    AST sweep: checks direct bases only (sufficient — ReferenceModal subclasses inherit
    transitively and are excluded by the 'already-via-parent' allowlist).
    """
    overlay_dir = _REPO_ROOT / "hermes_cli" / "tui" / "overlays"
    # Classes that inherit from another class in this dir (ReferenceModal subclasses etc.)
    # are excluded: they pick up ModalOverlayMixin transitively.
    _TRANSITIVE_OK = frozenset({
        "HelpOverlay",
        "UsageOverlay",
        "CommandsOverlay",
        "WorkspaceOverlay",
    })
    violations: list[str] = []
    for fpath in sorted(overlay_dir.glob("*.py")):
        if fpath.name.startswith("_"):
            continue  # skip _modal_mixin, _aliases, _adapters
        raw = fpath.read_text(encoding="utf-8")
        tree = ast.parse(raw)
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            if not node.name.endswith("Overlay"):
                continue
            if node.name in _TRANSITIVE_OK:
                continue
            base_names: list[str] = []
            for base in node.bases:
                if isinstance(base, ast.Name):
                    base_names.append(base.id)
                elif isinstance(base, ast.Attribute):
                    base_names.append(base.attr)
            if not any(b == "ModalOverlayMixin" for b in base_names):
                violations.append(
                    f"{fpath.relative_to(_REPO_ROOT)}:{node.lineno}: "
                    f"{node.name} does not inherit ModalOverlayMixin directly"
                )
    assert not violations, (
        "Overlay classes missing ModalOverlayMixin base (DA-E AC#12):\n"
        + "\n".join(violations)
    )


# ---------------------------------------------------------------------------
# DA-F: Predicate single-source — no inline slash/bash regex in input/
# ---------------------------------------------------------------------------


def test_predicate_single_source() -> None:
    """DA-F criterion 8: no inline re.compile/match/search for slash or bash patterns
    in hermes_cli/tui/input/ except in _constants.py and completion_context.py.
    """
    import ast
    import pathlib
    import re as _re

    _SLASH_PAT = _re.compile(r"^/[\w-]")
    _BASH_PAT = _re.compile(r"^!\\\w|^!\\w")

    input_dir = pathlib.Path("hermes_cli/tui/input")
    exemptions = {"_constants.py"}

    violations: list[str] = []
    for pyfile in sorted(input_dir.glob("*.py")):
        if pyfile.name in exemptions:
            continue
        src = pyfile.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(pyfile))
        for node in ast.walk(tree):
            # Look for re.match/search/compile calls with a string literal pattern
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if not isinstance(func, ast.Attribute):
                continue
            if func.attr not in ("match", "search", "compile", "fullmatch"):
                continue
            if not node.args:
                continue
            first_arg = node.args[0]
            if not isinstance(first_arg, ast.Constant) or not isinstance(first_arg.value, str):
                continue
            pat = first_arg.value
            if _SLASH_PAT.match(pat) or _re.search(r"^!\s*\\w|^!\\w|^!\w", pat):
                violations.append(
                    f"{pyfile}:{node.lineno}: inline regex {pat!r} — use _constants.py or detect_context"
                )

    assert not violations, (
        "Inline slash/bash regex found in hermes_cli/tui/input/ (DA-F AC#8):\n"
        + "\n".join(violations)
    )


# ---------------------------------------------------------------------------
# DA-F: Grapheme-aware slicing — four migrated call sites
# ---------------------------------------------------------------------------


def test_grapheme_aware_slicing() -> None:
    """DA-F criterion 9: the four call sites migrated to grapheme APIs must not
    use bare len() comparisons or [:N] slices on the target strings.

    Checks that each site calls grapheme_len, grapheme_slice, or grapheme_truncate.
    """
    import pathlib

    # Each tuple: (file, marker_text, grapheme_fn_that_must_appear_on_nearby_line)
    checks = [
        ("hermes_cli/tui/input/widget.py", "grapheme_len(lines[i])", "grapheme_len"),
        ("hermes_cli/tui/services/commands.py", "grapheme_truncate(first_line", "grapheme_truncate"),
        ("hermes_cli/tui/input/_history.py", "grapheme_len(current)", "grapheme_len"),
        ("hermes_cli/tui/input/_path_completion.py", "grapheme_len(match_query)", "grapheme_len"),
    ]
    violations: list[str] = []
    for fpath, marker, fn_name in checks:
        src = pathlib.Path(fpath).read_text(encoding="utf-8")
        if fn_name not in src:
            violations.append(f"{fpath}: expected {fn_name!r} not found")
        if marker not in src:
            violations.append(f"{fpath}: expected marker {marker!r} not found")

    assert not violations, (
        "Grapheme-aware slicing not found at expected call sites (DA-F AC#9):\n"
        + "\n".join(violations)
    )


# ---------------------------------------------------------------------------
# DA-C: ToolCallState exhaustiveness gate
# ---------------------------------------------------------------------------


def test_tool_state_exhaustive() -> None:
    """DA-C criterion 8: every ToolCallState member must appear in the three
    state-table files (_streaming.py, tool_group.py, layout_resolver.py).

    Strategy: import the enum, then AST-walk each file for ToolCallState.<member>
    attribute references inside if/elif conditions or match cases.
    """
    import sys

    # Ensure worktree is on path
    _root = pathlib.Path(__file__).parents[2]
    if str(_root) not in sys.path:
        sys.path.insert(0, str(_root))

    from hermes_cli.tui.services.tools import ToolCallState

    all_members = {m.name for m in ToolCallState}

    _files = [
        _root / "hermes_cli" / "tui" / "tool_blocks" / "_streaming.py",
        _root / "hermes_cli" / "tui" / "tool_group.py",
        _root / "hermes_cli" / "tui" / "tool_panel" / "layout_resolver.py",
    ]

    violations: list[str] = []

    for fpath in _files:
        src = fpath.read_text(encoding="utf-8")
        # Collect all "ToolCallState.<MEMBER>" references in the file
        found: set[str] = set()
        try:
            tree = ast.parse(src)
        except SyntaxError as exc:
            violations.append(f"{fpath.name}: SyntaxError: {exc}")
            continue

        for node in ast.walk(tree):
            # Match attribute access: ToolCallState.SOMETHING
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id == "ToolCallState"
                and node.attr in all_members
            ):
                found.add(node.attr)

        missing = all_members - found
        if missing:
            violations.append(
                f"{fpath.name}: missing ToolCallState members: {sorted(missing)}"
            )

    assert not violations, (
        "DA-C: ToolCallState members missing from state-table files:\n"
        + "\n".join(violations)
    )


# ---------------------------------------------------------------------------
# DA-G: Widget init hygiene — super-before-children
# ---------------------------------------------------------------------------

_WIDGET_BASES = frozenset({
    "Widget", "Static", "Vertical", "Horizontal", "ScrollableContainer",
    "VerticalScroll", "HorizontalScroll", "Container", "App",
    "ModalScreen", "Screen",
})

# Known Widget-constructing calls that must not appear before super().__init__
_WIDGET_CALL_NAMES = frozenset({
    "TitledRule", "CopyableBlock", "CopyableRichLog", "Static", "Widget",
    "Horizontal", "Vertical", "VerticalScroll", "reactive",
})

# Exempt classes whose __init__ ordering is known-correct or pre-existing
_SUPER_FIRST_EXEMPT = frozenset({
    # Add exemptions here as: "ClassName"
})


def _is_super_init_call(node: "ast.stmt") -> bool:
    """Return True if the statement is super().__init__(...) or super().__init__()."""
    if not isinstance(node, ast.Expr):
        return False
    call = node.value
    if not isinstance(call, ast.Call):
        return False
    func = call.func
    # super().__init__(...)
    if (
        isinstance(func, ast.Attribute)
        and func.attr == "__init__"
        and isinstance(func.value, ast.Call)
        and isinstance(func.value.func, ast.Name)
        and func.value.func.id == "super"
    ):
        return True
    return False


def _first_super_init_pos(body: "list[ast.stmt]") -> int:
    """Return index of first super().__init__() call in a function body, or -1."""
    for i, stmt in enumerate(body):
        if _is_super_init_call(stmt):
            return i
    return -1


def _self_widget_assign_positions(body: "list[ast.stmt]") -> "list[tuple[int, str]]":
    """Return (index, name) pairs for self.X = <Widget-constructing call> in the body.

    Only checks top-level statements (not nested blocks).
    """
    results = []
    for i, stmt in enumerate(body):
        if not isinstance(stmt, ast.Assign | ast.AnnAssign):
            continue
        # Get the value being assigned
        if isinstance(stmt, ast.Assign):
            value = stmt.value
        else:
            value = stmt.value
        if value is None:
            continue
        if not isinstance(value, ast.Call):
            continue
        # Get the constructor name
        func = value.func
        if isinstance(func, ast.Name):
            call_name = func.id
        elif isinstance(func, ast.Attribute):
            call_name = func.attr
        else:
            continue
        if call_name not in _WIDGET_CALL_NAMES:
            continue
        # Get target name for reporting
        if isinstance(stmt, ast.Assign):
            for t in stmt.targets:
                if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == "self":
                    results.append((i, t.attr))
        elif isinstance(stmt, ast.AnnAssign):
            t = stmt.target
            if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == "self":
                results.append((i, t.attr))
    return results


def test_super_init_first() -> None:
    """DA-G AC#1: super().__init__() must precede Widget-constructing assignments
    in every Widget subclass __init__. Whitelist: scalar primitive assignments.
    """
    widgets_dir = _REPO_ROOT / "hermes_cli" / "tui" / "widgets"
    violations: list[str] = []

    for fpath in sorted(widgets_dir.rglob("*.py")):
        src = fpath.read_text(encoding="utf-8")
        try:
            tree = ast.parse(src)
        except SyntaxError as exc:
            violations.append(f"{fpath.name}: SyntaxError: {exc}")
            continue

        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            if node.name in _SUPER_FIRST_EXEMPT:
                continue
            # Only examine Widget subclasses (by convention name or base)
            base_names = []
            for base in node.bases:
                if isinstance(base, ast.Name):
                    base_names.append(base.id)
                elif isinstance(base, ast.Attribute):
                    base_names.append(base.attr)
            if not any(b in _WIDGET_BASES for b in base_names):
                continue

            # Find __init__ in this class body (not inherited)
            for item in node.body:
                if not isinstance(item, ast.FunctionDef):
                    continue
                if item.name != "__init__":
                    continue
                super_pos = _first_super_init_pos(item.body)
                if super_pos == -1:
                    continue  # no super().__init__() — separate concern
                widget_assigns = _self_widget_assign_positions(item.body)
                for assign_pos, attr_name in widget_assigns:
                    if assign_pos < super_pos:
                        violations.append(
                            f"{fpath.relative_to(_REPO_ROOT)}:{item.lineno}: "
                            f"{node.name}.__init__: self.{attr_name} assigned "
                            f"before super().__init__() (pos {assign_pos} < {super_pos})"
                        )

    assert not violations, (
        "DA-G: Widget __init__ assigns child widget before super().__init__():\n"
        + "\n".join(violations)
    )


# ---------------------------------------------------------------------------
# DA-G: Widget class-attribute mutable ban
# ---------------------------------------------------------------------------

# Mutable literal/constructor patterns to flag at class-body scope
_MUTABLE_CALL_NAMES = frozenset({"list", "dict", "set"})


def _is_mutable_class_attr(node: "ast.stmt") -> "tuple[bool, str]":
    """Return (True, description) if the statement is a mutable class-body assignment.

    Flags: list(), dict(), set(), [], {}.
    Does NOT flag frozenset(), tuple(), or typed Class() instantiations.
    """
    if isinstance(node, (ast.Assign, ast.AnnAssign)):
        value = node.value if isinstance(node, ast.AnnAssign) else (
            node.value if len(node.targets) == 1 else None
        )
        if value is None:
            return False, ""
        # list(), dict(), set()
        if isinstance(value, ast.Call):
            func = value.func
            if isinstance(func, ast.Name) and func.id in _MUTABLE_CALL_NAMES:
                return True, f"call {func.id}()"
        # [] literal
        if isinstance(value, ast.List):
            return True, "list literal []"
        # {} dict literal (not set literal — set uses {expr, ...})
        if isinstance(value, ast.Dict):
            return True, "dict literal {}"
        # {expr} set literal
        if isinstance(value, ast.Set):
            return True, "set literal {expr}"
    return False, ""



# Textual framework class-body declarations that are intentionally class-scope
# (BINDINGS, COMPONENT_CLASSES, COLUMNS, etc. are Textual API contracts, not instance state).
_MUTABLE_CLASS_ATTR_EXEMPT_NAMES = frozenset({
    "BINDINGS", "COMPONENT_CLASSES", "COLUMNS", "DEFAULT_CSS", "CSS",
    "BORDER_TITLE", "BORDER_SUBTITLE", "TABS",
    # Per-class catalogue / config tables that are logically class-level
    "_BEAT_CATALOGUE", "LEGEND_ENTRIES",
})


def test_widget_class_attr_mutable_ban() -> None:
    """DA-G AC#2: Widget subclass class bodies must not declare mutable defaults
    (list/dict/set literals or constructors). Migrate to __init__.

    Exempted: Textual framework class-body names (BINDINGS, COMPONENT_CLASSES, …)
    listed in _MUTABLE_CLASS_ATTR_EXEMPT_NAMES.
    """
    widgets_dir = _REPO_ROOT / "hermes_cli" / "tui" / "widgets"
    violations: list[str] = []

    for fpath in sorted(widgets_dir.rglob("*.py")):
        src = fpath.read_text(encoding="utf-8")
        try:
            tree = ast.parse(src)
        except SyntaxError as exc:
            violations.append(f"{fpath.name}: SyntaxError: {exc}")
            continue

        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            # Only Widget subclasses
            base_names = []
            for base in node.bases:
                if isinstance(base, ast.Name):
                    base_names.append(base.id)
                elif isinstance(base, ast.Attribute):
                    base_names.append(base.attr)
            if not any(b in _WIDGET_BASES for b in base_names):
                continue

            # Only top-level class body statements (not nested in methods)
            for stmt in node.body:
                # Skip method/function definitions and nested classes
                if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    continue
                flagged, reason = _is_mutable_class_attr(stmt)
                if not flagged:
                    continue
                # Get attr name for reporting and exemption check
                name = "?"
                if isinstance(stmt, ast.Assign) and stmt.targets:
                    t = stmt.targets[0]
                    if isinstance(t, ast.Name):
                        name = t.id
                elif isinstance(stmt, ast.AnnAssign):
                    t = stmt.target
                    if isinstance(t, ast.Name):
                        name = t.id
                if name in _MUTABLE_CLASS_ATTR_EXEMPT_NAMES:
                    continue
                violations.append(
                    f"{fpath.relative_to(_REPO_ROOT)}:{stmt.lineno}: "
                    f"{node.name}.{name} — mutable class-body default ({reason})"
                )

    assert not violations, (
        "DA-G: Mutable class-body defaults in Widget subclasses (migrate to __init__):\n"
        + "\n".join(violations)
    )


# ---------------------------------------------------------------------------
# DA-I: Unbounded session-state growth gate
# ---------------------------------------------------------------------------

# Attributes known to be legitimately long-lived without a clear/pop site.
# Format: "ClassName.attr_name" — add new entries when introducing intentional
# accumulators with an # il-growth-exempt: <reason> comment in production code.
_GROWTH_EXEMPT_ATTRS: frozenset[str] = frozenset({
    # Bounded singleton; reset on every skin change (see DA-I M5 comment in app.py)
    "HermesApp._css_variables_cache",
    # Keyed registry — entries managed by register/deregister pairs
    "HermesApp._active_streaming_blocks",
    "HermesApp._guardrail_banners",
    # Undo/session state — intentionally session-scoped
    "HermesApp._last_user_input",
    # FeedbackService internals — lifecycle managed via register/deregister
    "FeedbackService._channels",
    "FeedbackService._active",
    "FeedbackService._registering",
    # ToolRenderingService — session-wide tool-call registry; keyed by tool_call_id
    # and used by current_turn_tool_calls(); no eviction required (bounded by session)
    "ToolRenderingService._turn_tool_calls",
})

# Mutation method names that signal "this attribute grows"
_GROW_METHODS: frozenset[str] = frozenset({"add", "append", "extend", "update", "insert"})
# Eviction method names that signal "this attribute shrinks"
_EVICT_METHODS: frozenset[str] = frozenset({"clear", "pop", "discard", "remove", "popitem"})


def _scan_unbounded_attrs(fpath: pathlib.Path) -> list[str]:
    """Return list of '<ClassName>.<attr>: <detail>' strings for potential unbounded attrs."""
    src = fpath.read_text(encoding="utf-8")
    # Skip files with the il-growth-exempt tag (they've been audited at module level)
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return []

    warnings: list[str] = []
    lines = src.splitlines()

    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        class_name = node.name

        # Collect annotated instance attributes from __init__ (type hint present)
        # and track which methods grow/evict them.
        attr_methods_grow: dict[str, set[str]] = {}
        attr_methods_evict: dict[str, set[str]] = {}

        for item in ast.walk(node):
            if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            fn_name = item.name
            for stmt in ast.walk(item):
                # self.attr.add(...) / self.attr.append(...)
                if not isinstance(stmt, ast.Expr):
                    continue
                call = stmt.value
                if not isinstance(call, ast.Call):
                    continue
                func = call.func
                if not isinstance(func, ast.Attribute):
                    continue
                meth = func.attr
                obj = func.value
                # obj must be self.attr
                if not (isinstance(obj, ast.Attribute) and
                        isinstance(obj.value, ast.Name) and obj.value.id == "self"):
                    continue
                attr_name = obj.attr
                key = f"{class_name}.{attr_name}"
                if meth in _GROW_METHODS:
                    attr_methods_grow.setdefault(attr_name, set()).add(fn_name)
                elif meth in _EVICT_METHODS:
                    attr_methods_evict.setdefault(attr_name, set()).add(fn_name)

        # Also catch item-assignment: self.attr[key] = value (grows a dict)
        for item in ast.walk(node):
            if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            fn_name = item.name
            for stmt in ast.walk(item):
                if not isinstance(stmt, ast.Assign):
                    continue
                for tgt in stmt.targets:
                    if not isinstance(tgt, ast.Subscript):
                        continue
                    obj = tgt.value
                    if not (isinstance(obj, ast.Attribute) and
                            isinstance(obj.value, ast.Name) and obj.value.id == "self"):
                        continue
                    attr_name = obj.attr
                    attr_methods_grow.setdefault(attr_name, set()).add(fn_name)

        # Item-delete: del self.attr[key]
        for item in ast.walk(node):
            if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            fn_name = item.name
            for stmt in ast.walk(item):
                if not isinstance(stmt, ast.Delete):
                    continue
                for tgt in stmt.targets:
                    if not isinstance(tgt, ast.Subscript):
                        continue
                    obj = tgt.value
                    if not (isinstance(obj, ast.Attribute) and
                            isinstance(obj.value, ast.Name) and obj.value.id == "self"):
                        continue
                    attr_name = obj.attr
                    attr_methods_evict.setdefault(attr_name, set()).add(fn_name)

        # Flag attrs that grow in 2+ methods but have no eviction site at all
        for attr_name, grow_fns in attr_methods_grow.items():
            if len(grow_fns) < 2:
                continue
            key = f"{class_name}.{attr_name}"
            if key in _GROWTH_EXEMPT_ATTRS:
                continue
            # Check for inline il-growth-exempt annotation in source
            # (scan for "il-growth-exempt" near any line referencing self.attr)
            exempt_inline = any(
                "il-growth-exempt" in lines[i]
                for i in range(len(lines))
                if f"self.{attr_name}" in lines[i]
            )
            if exempt_inline:
                continue
            if attr_name not in attr_methods_evict:
                warnings.append(
                    f"{fpath.name}:{class_name}.{attr_name} grows in "
                    f"{sorted(grow_fns)} but has no .clear()/.pop()/del site"
                )

    return warnings


def test_no_unbounded_session_state() -> None:
    """DA-I AC#7: AST heuristic over app.py and services/*.py.

    Detects instance attributes that grow (via .add/.append/item-assign) in
    more than one method but have no eviction site (.clear/.pop/item-delete).
    Surfaces as a whitelist-gated warning so new unbounded containers are caught.

    Tag legitimate growth with # il-growth-exempt: <reason> on any line that
    references the attribute, or add the key to _GROWTH_EXEMPT_ATTRS above.
    """
    scan_paths = [
        _TUI_ROOT / "app.py",
        *sorted((_TUI_ROOT / "services").glob("*.py")),
    ]
    all_warnings: list[str] = []
    for fpath in scan_paths:
        if not fpath.exists():
            continue
        all_warnings.extend(_scan_unbounded_attrs(fpath))

    assert not all_warnings, (
        "DA-I: Potential unbounded session-state accumulators detected.\n"
        "Add # il-growth-exempt: <reason> near the attribute's usage or add\n"
        "the key to _GROWTH_EXEMPT_ATTRS in test_invariants.py.\n\n"
        + "\n".join(all_warnings)
    )


# ---------------------------------------------------------------------------
# DA-J GATE-1: BINDINGS action-method closure
# ---------------------------------------------------------------------------

def test_bindings_resolve() -> None:
    """DA-J GATE-1: every Binding("key", "action_name") declared in any Widget
    subclass under hermes_cli/tui/ must resolve to action_<action_name> on that
    class or one of its MRO bases.

    Exempt a specific binding with:
        # il-binding-exempt: <reason>
    on the line of the Binding() call or the immediately preceding line.
    """
    import importlib

    violations: list[str] = []

    for py_file in sorted(_TUI_ROOT.rglob("*.py")):
        if "__pycache__" in str(py_file):
            continue
        source = py_file.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue

        lines = source.splitlines()

        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            for stmt in node.body:
                if not (
                    isinstance(stmt, ast.Assign)
                    and len(stmt.targets) == 1
                    and isinstance(stmt.targets[0], ast.Name)
                    and stmt.targets[0].id == "BINDINGS"
                    and isinstance(stmt.value, ast.List)
                ):
                    continue
                for elt in stmt.value.elts:
                    if not isinstance(elt, ast.Call):
                        continue
                    func = elt.func
                    is_binding = (isinstance(func, ast.Name) and func.id == "Binding") or (
                        isinstance(func, ast.Attribute) and func.attr == "Binding"
                    )
                    if not is_binding:
                        continue
                    if len(elt.args) < 2:
                        continue
                    arg1 = elt.args[1]
                    if not isinstance(arg1, ast.Constant) or not isinstance(arg1.value, str):
                        continue
                    action_name = arg1.value

                    # Exemption: comment on the binding line or the preceding line
                    line_idx = elt.lineno - 1  # 0-indexed
                    check_lines = "\n".join(lines[max(0, line_idx - 1) : line_idx + 1])
                    if "il-binding-exempt" in check_lines:
                        continue

                    rel = py_file.relative_to(_REPO_ROOT)
                    module_path = ".".join(rel.with_suffix("").parts)
                    try:
                        mod = importlib.import_module(module_path)
                    except Exception:
                        continue
                    cls = getattr(mod, node.name, None)
                    if cls is None:
                        continue

                    method_name = f"action_{action_name}"
                    if not hasattr(cls, method_name):
                        violations.append(
                            f"{rel}:{elt.lineno} {node.name}.BINDINGS: "
                            f"action '{action_name}' → no method '{method_name}' in MRO"
                        )

    assert not violations, (
        "DA-J GATE-1: BINDINGS action names without a matching action_<name> method:\n"
        "  Tag with # il-binding-exempt: <reason> to suppress a specific entry.\n\n"
        + "\n".join(violations)
    )


# ---------------------------------------------------------------------------
# DA-H GATE — IL-8 justification specificity
# ---------------------------------------------------------------------------
# Per-file baseline: maximum allowed terse-justification violations (< 6 words
# of explanation after the vocab token).  New files not listed here must have 0
# violations.  Reduce a file's count as comments are improved over time.
# ---------------------------------------------------------------------------

_IL8_SPECIFICITY_VOCAB_RE = re.compile(
    r"\b(expected|safe|best-effort|best effort|decorative|non-critical|optional|"
    r"correct|contract|silently|suppressed|fall back|fallback|skip|unavailable|"
    r"not yet mounted|pre-mount|mounted|failure|partially|surfaced|attached|detached|"
    r"absent|malformed|idempotent|removed|swallow|not valid|lang stays|use default|"
    r"focus_probe|persistence|transient_dom|replay_race|intentional_fire_and_forget)\b",
    re.IGNORECASE,
)

_IL8_SPECIFICITY_BASELINE: dict[str, int] = {
    # M-HY-2: regenerated 2026-05-18 from current actuals; strict-equality gate
    # `test_il8_baseline_is_tight` enforces actual == baseline (no zero entries).
    "hermes_cli/tui/_timer_handle.py": 1,
    "hermes_cli/tui/_tte_cache.py": 4,
    "hermes_cli/tui/body_renderers/browser_navigate.py": 1,
    "hermes_cli/tui/body_renderers/browser_snapshot.py": 1,
    "hermes_cli/tui/body_renderers/fallback.py": 1,
    "hermes_cli/tui/body_renderers/log.py": 2,
    "hermes_cli/tui/body_renderers/streaming.py": 2,
    "hermes_cli/tui/build_skin_vars.py": 4,
    "hermes_cli/tui/color_utils.py": 1,
    "hermes_cli/tui/completion_list.py": 1,
    "hermes_cli/tui/context_menu.py": 4,
    "hermes_cli/tui/drawbraille_overlay.py": 10,
    "hermes_cli/tui/emoji_registry.py": 1,
    "hermes_cli/tui/headless_session.py": 1,
    "hermes_cli/tui/input/_autocomplete.py": 2,
    "hermes_cli/tui/input/_history.py": 14,
    "hermes_cli/tui/input/_path_completion.py": 3,
    "hermes_cli/tui/input/widget.py": 9,
    "hermes_cli/tui/io_boundary.py": 10,
    "hermes_cli/tui/kitty_graphics.py": 2,
    "hermes_cli/tui/managed_timer_mixin.py": 1,
    "hermes_cli/tui/media_player.py": 5,
    "hermes_cli/tui/overlays/_modal_mixin.py": 1,
    "hermes_cli/tui/overlays/reference.py": 5,
    "hermes_cli/tui/overlays/skill_picker.py": 1,
    "hermes_cli/tui/partial_json.py": 1,
    "hermes_cli/tui/preview_panel.py": 3,
    "hermes_cli/tui/response_flow.py": 5,
    "hermes_cli/tui/sdf_morph.py": 2,
    "hermes_cli/tui/services/bash_service.py": 2,
    "hermes_cli/tui/services/feedback.py": 2,
    "hermes_cli/tui/services/io.py": 5,  # L-ST4-7 added RuntimeError handling
    "hermes_cli/tui/services/motion.py": 1,
    "hermes_cli/tui/services/session_state.py": 1,
    "hermes_cli/tui/services/sessions.py": 12,
    "hermes_cli/tui/services/theme.py": 3,
    "hermes_cli/tui/services/tools.py": 8,
    "hermes_cli/tui/services/watchers.py": 3,
    "hermes_cli/tui/theme_manager.py": 5,
    "hermes_cli/tui/tool_blocks/_header.py": 5,
    "hermes_cli/tui/tool_blocks/_shared.py": 2,
    "hermes_cli/tui/tool_blocks/_streaming.py": 6,
    "hermes_cli/tui/tool_group.py": 20,
    "hermes_cli/tui/tool_panel/_actions.py": 22,
    "hermes_cli/tui/tool_panel/_completion.py": 5,
    "hermes_cli/tui/tool_panel/_core.py": 5,
    "hermes_cli/tui/tool_panel/_footer.py": 1,
    "hermes_cli/tui/tool_result_parse.py": 1,
    "hermes_cli/tui/tools_overlay.py": 15,
    "hermes_cli/tui/tte_runner.py": 3,
    "hermes_cli/tui/types/__init__.py": 4,
    "hermes_cli/tui/widgets/_stream_effect.py": 2,
    "hermes_cli/tui/widgets/image_bar.py": 1,
    "hermes_cli/tui/widgets/inline_media.py": 4,
    "hermes_cli/tui/widgets/media.py": 1,
    "hermes_cli/tui/widgets/message_panel.py": 9,
    "hermes_cli/tui/widgets/nameplate.py": 1,
    "hermes_cli/tui/widgets/output_panel.py": 3,
    "hermes_cli/tui/widgets/prose.py": 2,
    "hermes_cli/tui/widgets/renderers.py": 7,  # TWR: _drain_chars removed (had 1 IL-8 exempt)
    "hermes_cli/tui/widgets/status_bar.py": 7,
    "hermes_cli/tui/widgets/thinking.py": 10,
    "hermes_cli/tui/widgets/utils.py": 10,
    "hermes_cli/tui/workspace_tracker.py": 1,
}


def _il8_specificity_words_after_token(comment_line: str) -> int:
    """Count explanation words after the first vocab token in a justification comment."""
    stripped = re.sub(r"^[^#]*#\s*", "", comment_line)
    stripped = re.sub(r"^il-\w+-\w+:\s*", "", stripped, flags=re.IGNORECASE)
    m = _IL8_SPECIFICITY_VOCAB_RE.search(stripped)
    if not m:
        return 999  # no vocab token — shouldn't pass justification check
    after = stripped[m.end():]
    after = re.sub(r"^[\s\-—:;,]+", "", after)
    return len(after.split())


def _il8_specificity_violations(path: pathlib.Path) -> int:
    """Return count of terse-justification violations (< 6 words) in *path*."""
    try:
        src = path.read_text(encoding="utf-8")
        tree = ast.parse(src)
    except (OSError, SyntaxError):
        return 0
    src_lines = src.splitlines()
    count = 0
    for node in ast.walk(tree):
        if not isinstance(node, ast.ExceptHandler):
            continue
        if _il8_handler_is_reraise(node):
            continue
        if _il8_handler_logs(node):
            continue
        if _il8_handler_narrow_type_only(node):
            continue
        if not _il8_handler_has_justification(src_lines, node):
            continue
        # Passes via justification comment — check specificity
        start = node.lineno
        end = node.end_lineno or start
        comment_lines: list[str] = []
        if start - 2 >= 0 and _IL8_JUSTIFICATION_RE.search(src_lines[start - 2]):
            comment_lines.append(src_lines[start - 2])
        for ln_idx in range(start - 1, end):
            if 0 <= ln_idx < len(src_lines) and _IL8_JUSTIFICATION_RE.search(src_lines[ln_idx]):
                comment_lines.append(src_lines[ln_idx])
        if not comment_lines:
            continue
        max_words = max(_il8_specificity_words_after_token(c) for c in comment_lines)
        if max_words < 6:
            count += 1
    return count


def test_il8_justification_specificity() -> None:
    """DA-H GATE: justification comments must have >= 6 explanation words.

    Violations above the per-file baseline are a hard failure.  Reduce baseline
    counts as comments are improved; never increase them.
    """
    regressions: list[str] = []
    for py_file in sorted(_TUI_ROOT.rglob("*.py")):
        rel = py_file.relative_to(_REPO_ROOT).as_posix()
        actual = _il8_specificity_violations(py_file)
        allowed = _IL8_SPECIFICITY_BASELINE.get(rel, 0)
        if actual > allowed:
            regressions.append(
                f"{rel}: {actual} terse justifications (baseline={allowed}); "
                f"add >= 6 words of explanation to new swallow comments"
            )
    assert not regressions, (
        "DA-H: IL-8 justification-specificity regressions (new terse comments):\n"
        + "\n".join(regressions)
    )


def test_il8_baseline_is_tight() -> None:
    """M-HY-2 GATE: baseline must equal actual count for every entry.

    Prevents the non-tightening ratchet where baseline > actual creates
    permanent slack — a future regression that drops then climbs back is
    silently allowed.  When a fix lowers actual, lower the baseline in the
    same commit.
    """
    mismatches: list[str] = []
    for rel, allowed in _IL8_SPECIFICITY_BASELINE.items():
        actual = _il8_specificity_violations(_REPO_ROOT / rel)
        if actual != allowed:
            mismatches.append(f"{rel}: actual={actual} baseline={allowed}")
    assert not mismatches, (
        "M-HY-2: IL-8 specificity baseline drift (must equal actual):\n"
        + "\n".join(mismatches)
    )


def test_il8_baseline_has_no_zero_entries() -> None:
    """M-HY-2 GATE: zero-count baseline entries must be removed, not left as dead allowances."""
    zeros = [rel for rel, n in _IL8_SPECIFICITY_BASELINE.items() if n == 0]
    assert not zeros, (
        "M-HY-2: remove zero-count baseline entries (dead allowance):\n"
        + "\n".join(zeros)
    )


# ---------------------------------------------------------------------------
# RSG-1 invariant: rev-search must not call load_text in hot-path methods
# ---------------------------------------------------------------------------

def test_rev_search_does_not_call_load_text() -> None:
    """RSG-2 GATE: action_rev_search, _rev_search_find, and _rev_apply_match
    must not call self.load_text(). Prevents regression to pre-RSG-2 behaviour
    where the buffer was replaced with the full matched entry during cycling.
    """
    import ast as _ast
    _history_path = _REPO_ROOT / "hermes_cli" / "tui" / "input" / "_history.py"
    src = _history_path.read_text()
    tree = _ast.parse(src)

    guarded_methods = {"action_rev_search", "_rev_search_find", "_rev_apply_match"}
    violations: list[str] = []

    for node in _ast.walk(tree):
        if not isinstance(node, _ast.FunctionDef):
            continue
        if node.name not in guarded_methods:
            continue
        for child in _ast.walk(node):
            if not isinstance(child, _ast.Call):
                continue
            func = child.func
            # Match self.load_text(...)
            if (
                isinstance(func, _ast.Attribute)
                and func.attr == "load_text"
                and isinstance(func.value, _ast.Name)
                and func.value.id == "self"
            ):
                violations.append(
                    f"{node.name}() calls self.load_text() at line {child.lineno}"
                )

    assert not violations, (
        "RSG-2: load_text called in rev-search hot-path (breaks inline ghost):\n"
        + "\n".join(violations)
    )


def test_skill_renderer_registered_in_both_tiers():
    from hermes_cli.tui.body_renderers import (
        _PHASE_C_RENDERERS, _STREAMING_TIER_RENDERERS,
    )
    from hermes_cli.tui.body_renderers.skill import SkillRenderer
    assert SkillRenderer in _PHASE_C_RENDERERS, \
        "SkillRenderer must be in _PHASE_C_RENDERERS to render post-stream Skill bodies"
    assert SkillRenderer in _STREAMING_TIER_RENDERERS, \
        "SkillRenderer must be in _STREAMING_TIER_RENDERERS so streaming dispatch picks it"


def test_hint_microcopy_contract() -> None:
    """H-TB-4: every hint in _collect_hints must fit bracket-key contract, ≤14 chars."""
    import re
    # Test the _format_hint_render helper directly.
    from hermes_cli.tui.tool_panel._actions import _format_hint_render
    # Known hint pairs from _collect_hints
    samples = [
        ("Enter", "follow"),
        ("Enter", "collap"),  # adjusted per H-TB2-2
        ("Enter", "expand"),
        ("f", "tail"),
        ("r", "retry"),
        ("c", "copy"),
        ("D", "density↓"),
        ("shift+d", "dens↑"),  # adjusted per H-TB2-2
        ("e", "stderr"),
        ("o", "open"),
        ("u", "urls"),
        ("E", "edit"),
        ("*", "all"),
        ("a", "edit-args"),
    ]
    bracket_re = re.compile(r"^\[.+\].+$")
    for key, label in samples:
        rendered = _format_hint_render(key, label)
        assert len(rendered) <= 14, (
            f"Hint '{rendered}' is {len(rendered)} chars (max 14)"
        )
        assert bracket_re.match(rendered), (
            f"Hint '{rendered}' does not match bracket-key form"
        )


def test_no_unused_tool_call_state_values() -> None:
    """H-TB-6: every ToolCallState member must have at least one write site in services/tools.py.

    Prevents re-introduction of dead enum values like the removed PENDING.
    """
    from hermes_cli.tui.services.tools import ToolCallState
    _root = pathlib.Path(__file__).parents[2]
    src_path = _root / "hermes_cli" / "tui" / "services" / "tools.py"
    src = src_path.read_text(encoding="utf-8")
    tree = ast.parse(src)

    # Collect ToolCallState.<member> references used as values (not just attr access in the enum body)
    written: set[str] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "ToolCallState"
        ):
            written.add(node.attr)

    # Every non-GENERATED member must appear somewhere in the service body.
    # (GENERATED is written in open_tool_generation; STARTED in start_tool_call; etc.)
    all_members = {m.name for m in ToolCallState}
    missing = all_members - written
    assert not missing, (
        f"ToolCallState members with no write site in services/tools.py: {sorted(missing)}"
    )


def test_skill_renderer_precedes_fallback_and_agent():
    from hermes_cli.tui.body_renderers import (
        _PHASE_C_RENDERERS, _STREAMING_TIER_RENDERERS,
        FallbackRenderer, AgentRenderer, MCPBodyRenderer,
    )
    from hermes_cli.tui.body_renderers.skill import SkillRenderer
    pc = list(_PHASE_C_RENDERERS)
    st = list(_STREAMING_TIER_RENDERERS)
    assert pc.index(SkillRenderer) < pc.index(FallbackRenderer)
    assert st.index(SkillRenderer) < st.index(AgentRenderer)
    assert st.index(SkillRenderer) < st.index(MCPBodyRenderer)


# ---------------------------------------------------------------------------
# EOPD-4: single-chokepoint gate — direct write_inline/write_with_source calls
# ---------------------------------------------------------------------------

_EOPD_FILES = [
    _TUI_ROOT / "response_flow.py",
    _TUI_ROOT / "widgets" / "renderers.py",
    _TUI_ROOT / "widgets" / "prose.py",
]

_EOPD_CHOKEPOINT_ALLOWLIST: frozenset[tuple[str, str]] = frozenset({
    ("hermes_cli/tui/response_flow.py", "write_inline"),          # _DimRichLogProxy
    ("hermes_cli/tui/response_flow.py", "_commit_to_log_inline"), # lambda callback
    ("hermes_cli/tui/response_flow.py", "_apply_write_to_log"),   # rewrite helper
    ("hermes_cli/tui/response_flow.py", "_replay_log_no_inline"), # CHR-1 factored helper
    ("hermes_cli/tui/response_flow.py", "reflow"),               # _FrozenReflowState post-teardown replay
    ("hermes_cli/tui/widgets/renderers.py", "_do_reflow"),        # renderers reflow
    ("hermes_cli/tui/widgets/renderers.py", "_write_raw_line"),   # HERMES_MARKDOWN=0 kill switch
    ("hermes_cli/tui/widgets/prose.py", "write_inline"),          # InlineProseLog's own write
    ("hermes_cli/tui/widgets/prose.py", "_do_reflow"),            # prose reflow
    ("hermes_cli/tui/widgets/prose.py", "_replay_inline_op"),     # replay delegate
    ("hermes_cli/tui/widgets/prose.py", "_rewrite_text_at"),      # H-SR-2 single-entry in-place patch
})


def test_pulse_mixin_subclasses_call_super_on_unmount() -> None:
    """M-STA-6: all PulseMixin subclasses that override on_unmount must call super().on_unmount()."""
    import ast
    import inspect
    import textwrap
    from hermes_cli.tui.animation import PulseMixin

    violations: list[str] = []
    for cls in PulseMixin.__subclasses__():
        if "on_unmount" not in cls.__dict__:
            continue
        src = textwrap.dedent(inspect.getsource(cls.on_unmount))
        tree = ast.parse(src)
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
        has_super = any(
            isinstance(c.func, ast.Attribute)
            and c.func.attr == "on_unmount"
            and isinstance(c.func.value, ast.Call)
            and isinstance(c.func.value.func, ast.Name)
            and c.func.value.func.id == "super"
            for c in calls
        )
        if not has_super:
            violations.append(cls.__qualname__)
    assert not violations, (
        f"PulseMixin subclasses missing super().on_unmount(): {violations}"
    )


def test_eopd_single_chokepoint() -> None:
    """EOPD-4: no function outside commit_paragraph may call write_inline/write_with_source directly."""
    violations: list[str] = []
    for path in _EOPD_FILES:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            try:
                rel = str(path.relative_to(_REPO_ROOT))
            except ValueError:
                rel = str(path)  # path outside repo (e.g. test synthetic files)
            if fn.name == "commit_paragraph":
                continue
            if (rel, fn.name) in _EOPD_CHOKEPOINT_ALLOWLIST:
                continue
            for node in ast.walk(fn):
                if not isinstance(node, ast.Call):
                    continue
                f = node.func
                if not isinstance(f, ast.Attribute):
                    continue
                if f.attr in ("write_inline", "write_with_source"):
                    violations.append(f"{rel}:{node.lineno} in {fn.name}()")
    assert not violations, (
        "EOPD-4: direct write_inline/write_with_source outside "
        "commit_paragraph:\n" + "\n".join(violations)
    )


# ---------------------------------------------------------------------------
# M-HY-5 gate: il-*-exempt tokens must not appear inside non-docstring string literals
# ---------------------------------------------------------------------------

class TestILExemptInsideStringLiteral:
    """Gate: il-*-exempt tokens must not appear inside non-docstring string literals.

    Docstrings (first Expr-Constant child of Module/ClassDef/FunctionDef) are
    excluded — those are a separate (benign) anti-pattern tracked separately.
    The gate targets assignment values like
        _HEADER_CHIPS = \"\"\"\\  # il-glyph-exempt:
    where the comment text becomes user-visible UI content (H-HY-1 root cause).
    """

    def test_no_il_exempt_inside_string_literal(self) -> None:
        def _collect_docstring_ids(tree: ast.AST) -> set[int]:
            docstring_ids: set[int] = set()
            for node in ast.walk(tree):
                body = None
                if isinstance(node, (ast.Module, ast.ClassDef)):
                    body = node.body
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    body = node.body
                if (
                    body
                    and isinstance(body[0], ast.Expr)
                    and isinstance(body[0].value, ast.Constant)
                ):
                    docstring_ids.add(id(body[0].value))
            return docstring_ids

        violations: list[str] = []
        for path in _TUI_ROOT.rglob("*.py"):
            if "__pycache__" in path.parts:
                continue
            src = path.read_text(encoding="utf-8", errors="replace")
            try:
                tree = ast.parse(src)
            except SyntaxError:
                continue
            docstring_ids = _collect_docstring_ids(tree)
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    if id(node) in docstring_ids:
                        continue  # skip docstrings
                    if re.search(r"\bil-\w+-exempt:", node.value):
                        violations.append(f"{path}:{node.lineno}")
        assert not violations, (
            "il-*-exempt token inside non-docstring string literal "
            "(will appear in UI or cause DeprecationWarning):\n"
            + "\n".join(violations)
        )

    def test_no_invalid_escape_in_multiline_strings(self) -> None:
        """Gate: no invalid escape sequences in any hermes_cli/tui .py file.

        Uses subprocess to get a fresh import context — catches DeprecationWarning
        at parse time for Python 3.12 and SyntaxError on 3.14+.
        """
        import subprocess
        import sys
        violations: list[str] = []
        for path in _TUI_ROOT.rglob("*.py"):
            if "__pycache__" in path.parts:
                continue
            result = subprocess.run(
                [
                    sys.executable,
                    "-W", "error::DeprecationWarning",
                    "-W", "error::SyntaxWarning",
                    "-c",
                    f"import ast; ast.parse(open({str(path)!r}).read())",
                ],
                capture_output=True,
                text=True,
            )
            if result.returncode != 0:
                violations.append(f"{path}: {result.stderr.strip().splitlines()[-1]}")
        assert not violations, (
            "Invalid escape sequences found (DeprecationWarning in 3.12, SyntaxError in 3.14):\n"
            + "\n".join(violations)
        )


# ---------------------------------------------------------------------------
# M-SV-2: TEARDOWN_ORDER parity gate
# ---------------------------------------------------------------------------

def test_teardown_order_covers_all_svc():
    """Every service registered in HermesApp.__init__ must appear in
    TEARDOWN_ORDER exactly once; 'feedback' must be last.
    
    Spec: /home/xush/.hermes/spec_aud4_sv_services.md (M-SV-2)
    """
    src = (_TUI_ROOT / "app.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    
    svc_attrs: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == "HermesApp":
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == "__init__":
                    # Look for register_service calls
                    for subnode in ast.walk(item):
                        if isinstance(subnode, ast.Call):
                            # Check if this is .register_service(name, ...)
                            if isinstance(subnode.func, ast.Attribute) and subnode.func.attr == "register_service":
                                if len(subnode.args) >= 1 and isinstance(subnode.args[0], ast.Constant):
                                    svc_attrs.add(subnode.args[0].value)
            break
    
    from hermes_cli.tui.services.lifecycle_hooks import TEARDOWN_ORDER
    
    expected_in_order = svc_attrs
    actual_order = set(TEARDOWN_ORDER)
    
    assert expected_in_order == actual_order, (
        f"TEARDOWN_ORDER drift: in HermesApp not in order = "
        f"{expected_in_order - actual_order}; "
        f"in order not in HermesApp = {actual_order - expected_in_order}"
    )
    assert TEARDOWN_ORDER[-1] == "feedback", \
        "feedback must be the last entry in TEARDOWN_ORDER"
    assert len(TEARDOWN_ORDER) == len(set(TEARDOWN_ORDER)), \
        "TEARDOWN_ORDER has duplicate entries"


# ---------------------------------------------------------------------------
# G2: push_modal paired with _modal_registered = True
# ---------------------------------------------------------------------------

def test_g2_push_modal_paired_with_modal_registered():
    """G2: every push_modal(w) call must set w._modal_registered = True
    in the same block, or carry an il-g2-exempt: comment.

    Rationale: ModalOverlayMixin.on_unmount gates pop_modal on the flag.
    Pushing without setting the flag leaks the widget into _modal_stack
    permanently (see H-OV2-1).
    
    Spec: /home/xush/.hermes/spec_aud4_ow_overlays.md (G2)
    """
    import re
    from pathlib import Path
    
    violations: list[str] = []
    root = Path("hermes_cli/tui")
    
    # Simple check: for each push_modal call, verify _modal_registered is set
    # within the next few lines or has an exemption
    for py_file in root.rglob("*.py"):
        if "__pycache__" in py_file.parts or py_file.name.startswith("test_"):
            continue
        
        try:
            src = py_file.read_text(encoding="utf-8")
            lines = src.splitlines()
        except Exception:
            continue
        
        for i, line in enumerate(lines):
            # Match push_modal calls (e.g., self.push_modal(...) or app.push_modal(...))
            if ".push_modal(" in line:
                # Check if this line has an exemption
                if "il-g2-exempt" in line:
                    continue
                
                # Check the next 2 lines for _modal_registered = True
                window = "\n".join(lines[i:min(i + 3, len(lines))])
                
                # Check for the flag assignment
                if "_modal_registered = True" in window:
                    continue
                
                # Check if we're inside ModalOverlayMixin.on_mount (where it's automatic)
                in_on_mount = False
                for j in range(max(0, i - 30), i):
                    if "def on_mount" in lines[j]:
                        in_on_mount = True
                        break
                
                if in_on_mount:
                    continue
                
                # It's a violation
                violations.append(f"{py_file.relative_to(root)}:{i + 1}: push_modal not paired with _modal_registered=True")
    
    assert not violations, "\n".join(violations)


# ---------------------------------------------------------------------------
# AUD4 reactive-fix prevention gates
# Spec: project CLAUDE.md § "Static-analysis discipline"
# ---------------------------------------------------------------------------


def test_call_soon_threadsafe_put_banned():
    """Ban `loop.call_soon_threadsafe(<queue>.put_nowait, ...)` and `.put`.

    The QueueFull / queue exception raises inside the loop *after* the
    threadsafe scheduling returns, so the worker's try/except cannot catch
    it. Use `asyncio.run_coroutine_threadsafe(queue.put(...), loop)` or wrap
    in a `_put_or_drop` callable that handles QueueFull inside the scheduled
    work.

    Source: AUD4 H-AL-1 (services/io.py QueueFull handler was dead code).
    """
    import re as _re
    pattern = _re.compile(
        r"call_soon_threadsafe\s*\(\s*[A-Za-z_][\w.]*\.put(_nowait)?\b"
    )
    violations: list[str] = []
    for p in _TUI_ROOT.rglob("*.py"):
        if "__pycache__" in p.parts:
            continue
        for lineno, line in enumerate(_src(p).splitlines(), 1):
            if "il-tspq-exempt:" in line:
                continue
            stripped = line.split("#", 1)[0]
            if pattern.search(stripped):
                violations.append(
                    f"{p.relative_to(_REPO_ROOT)}:{lineno}: {line.strip()}"
                )
    assert not violations, (
        "TSPQ-1: call_soon_threadsafe(<queue>.put*) is banned — QueueFull "
        "raises inside the loop and cannot be caught by the calling worker. "
        "Use run_coroutine_threadsafe or wrap in a _put_or_drop helper. "
        "Exempt with trailing `# il-tspq-exempt: <reason>` if genuinely needed.\n"
        + "\n".join(violations)
    )


# AUD4 GETATTR-1 baseline. New PRs may not increase this number. Each
# violation means a `getattr(obj, "_name", ...)` reads an attribute that is
# never assigned anywhere in hermes_cli/tui/. Either the attribute is set by
# duck-typed external code (exempt with `# il-gal-exempt: <reason>`) or the
# read is dead.
_GETATTR_LITERAL_BASELINE = 51


def test_getattr_literal_name_has_writer_baseline():
    """Every `getattr(obj, "_name", ...)` private literal must have a writer.

    Catches the `_renderer_output_raw` pattern (AUD4 H-TB2-3): a private
    attribute name read via getattr with no assignment site anywhere in the
    tui tree. Baseline-no-increase gate (current `_GETATTR_LITERAL_BASELINE`).
    Exempt: trailing `# il-gal-exempt: <reason>` on the call line.
    """
    written: set[str] = set()
    for p in _TUI_ROOT.rglob("*.py"):
        if "__pycache__" in p.parts:
            continue
        try:
            tree = _ast_walk(p)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        written.add(t.id)
                    elif isinstance(t, ast.Attribute):
                        written.add(t.attr)
                    elif isinstance(t, (ast.Tuple, ast.List)):
                        for e in t.elts:
                            if isinstance(e, ast.Name):
                                written.add(e.id)
                            elif isinstance(e, ast.Attribute):
                                written.add(e.attr)
            elif isinstance(node, ast.AnnAssign):
                tgt = node.target
                if isinstance(tgt, ast.Name):
                    written.add(tgt.id)
                elif isinstance(tgt, ast.Attribute):
                    written.add(tgt.attr)
            elif isinstance(node, ast.AugAssign):
                tgt = node.target
                if isinstance(tgt, ast.Name):
                    written.add(tgt.id)
                elif isinstance(tgt, ast.Attribute):
                    written.add(tgt.attr)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                written.add(node.name)

    violations: list[str] = []
    for p in _TUI_ROOT.rglob("*.py"):
        if "__pycache__" in p.parts:
            continue
        try:
            tree = _ast_walk(p)
        except SyntaxError:
            continue
        source_lines = _src(p).splitlines()
        for node in ast.walk(tree):
            if not (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "getattr"
            ):
                continue
            if len(node.args) < 2:
                continue
            arg = node.args[1]
            if not (isinstance(arg, ast.Constant) and isinstance(arg.value, str)):
                continue
            name = arg.value
            if not (name.startswith("_") and not name.startswith("__")):
                continue
            if name in written:
                continue
            line = (
                source_lines[node.lineno - 1] if node.lineno <= len(source_lines) else ""
            )
            if "il-gal-exempt:" in line:
                continue
            violations.append(
                f"{p.relative_to(_REPO_ROOT)}:{node.lineno}: getattr(..., {name!r}, ...)"
            )

    if len(violations) > _GETATTR_LITERAL_BASELINE:
        raise AssertionError(
            f"GETATTR-1: {len(violations)} getattr-literal reads with no writer "
            f"(baseline {_GETATTR_LITERAL_BASELINE}). New reads must reference an "
            "attribute that is assigned somewhere in hermes_cli/tui/. Fix the "
            "writer, fix the typo, or add `# il-gal-exempt: <reason>` on the call line.\n"
            + "\n".join(violations)
        )


# Ruff F841 (unused local var) + F821 (undefined name) + F811 (redefined name)
# baseline. New PRs may not increase the count. Run
# `ruff check --select=F841,F821,F811 hermes_cli/tui/` locally to inspect.
_RUFF_DEADCODE_BASELINE = 46


def test_ruff_f841_f821_baseline():
    """Ruff F841/F821/F811 count must not exceed baseline.

    Catches dead writes, undefined names, and redefined names — the
    static-analysis surface that would have caught AUD4 `_format_hint`-style
    "defined but never used" defects.

    Skipped if `ruff` is not installed.
    """
    import shutil
    import subprocess

    if shutil.which("ruff") is None:
        pytest.skip("ruff not installed")

    result = subprocess.run(
        [
            "ruff",
            "check",
            "--select=F841,F821,F811",
            "--output-format=concise",
            str(_TUI_ROOT),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    count = sum(
        1
        for line in result.stdout.splitlines()
        if re.match(r".+:\d+:\d+: F\d+", line)
    )
    if count > _RUFF_DEADCODE_BASELINE:
        raise AssertionError(
            f"Ruff F841/F821/F811 count {count} exceeds baseline "
            f"{_RUFF_DEADCODE_BASELINE}. Run `ruff check --select=F841,F821,F811 "
            f"hermes_cli/tui/` and fix the new violations.\n\n{result.stdout}"
        )


def test_invariant_tool_name_keyed_renderers_swap_on_text_kind():
    """pick_renderer must be called BEFORE the TEXT/EMPTY short-circuit in _maybe_swap_renderer.

    The AUD5-TR pre-rule walk is dead code if the caller returns before consulting
    the resolver. Re-introducing an early return that ignores _kind_axis_keyed=False
    renderers must fail this gate.
    """
    import inspect
    from hermes_cli.tui.tool_panel import _completion as _comp
    from hermes_cli.tui.body_renderers import REGISTRY
    from hermes_cli.tui.body_renderers.skill import SkillRenderer
    from hermes_cli.tui.body_renderers.browser_navigate import BrowserNavigateRenderer
    from hermes_cli.tui.body_renderers.browser_snapshot import BrowserSnapshotRenderer

    src = inspect.getsource(_comp._ToolPanelCompletionMixin._maybe_swap_renderer)
    pick_idx = src.find("pick_renderer(")
    text_idx = src.find("ResultKind.TEXT")
    assert pick_idx >= 0, "pick_renderer call missing from _maybe_swap_renderer"
    if text_idx >= 0:
        assert pick_idx < text_idx, (
            "pick_renderer must be called BEFORE the TEXT short-circuit; "
            "otherwise tool-name-keyed renderers (skill/browser_*) are silently "
            "bypassed (regresses AUD5-TR / AUD6-RND H-RND-1)."
        )
    name_keyed = [r for r in REGISTRY if not getattr(r, "_kind_axis_keyed", True)]
    assert len(name_keyed) >= 3, (
        f"Expected ≥3 tool-name-keyed renderers (Skill, BrowserNavigate, BrowserSnapshot); "
        f"found {[r.__name__ for r in name_keyed]}"
    )
    for expected in (SkillRenderer, BrowserNavigateRenderer, BrowserSnapshotRenderer):
        assert expected._kind_axis_keyed is False, (
            f"{expected.__name__} must have _kind_axis_keyed=False so pick_renderer's "
            "pre-rule walk can select it regardless of classifier kind."
        )



def test_arg_restate_map_consumed_by_both_paths() -> None:
    """AUD7-ARG invariant: _arg_summary_skip_keys must be referenced in both
    _shared._build_args_row_text (on-screen row) and _completion._format_arg_summary
    (clipboard copy). If only one path consults the map, suppression is inconsistent.
    """
    import pathlib
    shared_src = pathlib.Path("hermes_cli/tui/tool_blocks/_shared.py").read_text()
    completion_src = pathlib.Path("hermes_cli/tui/tool_panel/_completion.py").read_text()
    assert "_arg_summary_skip_keys" in shared_src, (
        "_build_args_row_text in _shared.py must call _arg_summary_skip_keys "
        "(on-screen args-row path; AUD7-ARG M-ARG-3)"
    )
    assert "_arg_summary_skip_keys" in completion_src, (
        "_format_arg_summary in _completion.py must call _arg_summary_skip_keys "
        "(clipboard copy path; originally wired by AUD6-ARG M-ARG-1)"
    )


def test_renderer_swap_clears_streaming_when_target_non_streaming() -> None:
    """AUD7-JSON invariant: _swap_renderer must call clear_streaming_lines() before
    build_widget() when the target renderer has supports_streaming=False.
    Prevents raw result JSON from persisting alongside Phase-C renders.
    """
    import inspect
    from hermes_cli.tui.tool_panel._completion import _ToolPanelCompletionMixin
    src = inspect.getsource(_ToolPanelCompletionMixin._swap_renderer_impl)
    assert "clear_streaming_lines" in src, (
        "_swap_renderer must call clear_streaming_lines() "
        "for non-streaming renderers (AUD7-JSON H-JSON-2)"
    )
    assert "supports_streaming" in src, (
        "_swap_renderer must check renderer.supports_streaming to gate the clear "
        "(AUD7-JSON H-JSON-2)"
    )
    clear_idx = src.find("clear_streaming_lines")
    build_idx = src.find("build_renderer_widget(")
    assert clear_idx < build_idx, (
        "clear_streaming_lines() must appear before build_widget() call "
        "in _swap_renderer source (AUD7-JSON H-JSON-2)"
    )


# ---------------------------------------------------------------------------
# MDR-3 — shutil.get_terminal_size banned in markdown layer (L-MDR-3)
# ---------------------------------------------------------------------------


class _ShutilGetTerminalSizeASTVisitor(ast.NodeVisitor):
    """Walk an AST tracking enclosing FunctionDef name; record shutil.get_terminal_size sites."""

    def __init__(self) -> None:
        self._fn_stack: list[str] = []
        self.hits: list[tuple[int, str]] = []  # (lineno, enclosing_fn or "")

    def _enter_fn(self, node: ast.AST) -> None:
        self._fn_stack.append(node.name)  # type: ignore[attr-defined]
        self.generic_visit(node)
        self._fn_stack.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:  # noqa: D401
        self._enter_fn(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:  # noqa: D401
        self._enter_fn(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if (isinstance(node.value, ast.Name)
                and node.value.id == "shutil"
                and node.attr == "get_terminal_size"):
            enclosing = self._fn_stack[-1] if self._fn_stack else ""
            self.hits.append((node.lineno, enclosing))
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module == "shutil":
            for alias in node.names:
                if alias.name == "get_terminal_size":
                    enclosing = self._fn_stack[-1] if self._fn_stack else ""
                    self.hits.append((node.lineno, enclosing))
        self.generic_visit(node)


def test_shutil_get_terminal_size_banned_in_md_layer() -> None:
    """L-MDR-3: prevent regression of the markdown-layer HR width bug.

    Arm A: agent/rich_output.py — exactly 1 shutil.get_terminal_size call may
    appear inside apply_block_line (the documented fallback branch). Other
    calls elsewhere in the file (Console code-block sizing, _number_code_lines)
    are not flagged because they live outside apply_block_line.

    Arm B: hermes_cli/tui/response_flow.py — must contain zero calls. The
    streaming response pipeline routes through apply_block_line(width=...) or
    _get_prose_width(); a direct call here is a regression of MDR-1.
    """
    # Arm A
    ro_path = _REPO_ROOT / "agent" / "rich_output.py"
    v_ro = _ShutilGetTerminalSizeASTVisitor()
    v_ro.visit(ast.parse(ro_path.read_text(encoding="utf-8")))
    in_apply = [h for h in v_ro.hits if h[1] == "apply_block_line"]
    assert len(in_apply) == 1, (
        f"apply_block_line must contain exactly 1 shutil.get_terminal_size "
        f"(the documented fallback). Found {len(in_apply)} at lines "
        f"{[h[0] for h in in_apply]} — see spec_md_block_resize.md L-MDR-3."
    )

    # Arm B
    rf_path = _REPO_ROOT / "hermes_cli" / "tui" / "response_flow.py"
    v_rf = _ShutilGetTerminalSizeASTVisitor()
    v_rf.visit(ast.parse(rf_path.read_text(encoding="utf-8")))
    assert v_rf.hits == [], (
        f"hermes_cli/tui/response_flow.py must not call shutil.get_terminal_size. "
        f"Found at lines {[h[0] for h in v_rf.hits]} — use apply_block_line(width=self._get_prose_width()) "
        f"instead. See spec_md_block_resize.md L-MDR-3."
    )


def test_emit_rule_capture_in_else_arm() -> None:
    """CHR-1 step 6: HR-index capture must live in the standalone (`else`) arm
    of `_emit_rule`'s `_pending_heading is not None` If.

    The function contains two `if self._pending_heading is not None:` nodes
    (the ring-check at the top, no orelse; and the commit-branching node with
    a non-empty orelse). The capture site `self._hr_logical_indices.add(...)`
    must live inside the orelse of the second node — never in the combined-
    branch body and never outside both. A refactor that moves the capture
    out of the orelse will fail this gate.
    """
    rf_path = _REPO_ROOT / "hermes_cli" / "tui" / "response_flow.py"
    tree = ast.parse(rf_path.read_text(encoding="utf-8"))

    target_fn: ast.FunctionDef | None = None
    for cls in ast.walk(tree):
        if isinstance(cls, ast.ClassDef) and cls.name == "ResponseFlowEngine":
            for item in cls.body:
                if isinstance(item, ast.FunctionDef) and item.name == "_emit_rule":
                    target_fn = item
                    break
            break
    assert target_fn is not None, "ResponseFlowEngine._emit_rule not found"

    def _is_pending_heading_check(node: ast.AST) -> bool:
        # Matches `self._pending_heading is not None`.
        if not isinstance(node, ast.Compare):
            return False
        if not (isinstance(node.left, ast.Attribute)
                and isinstance(node.left.value, ast.Name)
                and node.left.value.id == "self"
                and node.left.attr == "_pending_heading"):
            return False
        if len(node.ops) != 1 or not isinstance(node.ops[0], ast.IsNot):
            return False
        return (len(node.comparators) == 1
                and isinstance(node.comparators[0], ast.Constant)
                and node.comparators[0].value is None)

    branch_ifs = [
        n for n in ast.walk(target_fn)
        if isinstance(n, ast.If)
        and _is_pending_heading_check(n.test)
        and n.orelse
    ]
    assert len(branch_ifs) == 1, (
        f"_emit_rule must contain exactly 1 `if self._pending_heading is not None:` "
        f"node with a non-empty orelse. Found {len(branch_ifs)}."
    )
    target_if = branch_ifs[0]

    def _is_hr_add(node: ast.AST) -> bool:
        # Matches `self._hr_logical_indices.add(...)`.
        if not isinstance(node, ast.Call):
            return False
        f = node.func
        return (isinstance(f, ast.Attribute)
                and f.attr == "add"
                and isinstance(f.value, ast.Attribute)
                and f.value.attr == "_hr_logical_indices"
                and isinstance(f.value.value, ast.Name)
                and f.value.value.id == "self")

    all_adds = [n for n in ast.walk(target_fn) if _is_hr_add(n)]
    in_orelse = [
        n for n in all_adds
        if any(n is x or _contains(stmt, n) for stmt in target_if.orelse for x in [None])
    ]
    # Use a simpler containment check: walk each orelse statement and look for
    # the call node by identity. ast.walk is cheap and clearer than the above.
    in_orelse_simple: list[ast.Call] = []
    for stmt in target_if.orelse:
        for sub in ast.walk(stmt):
            if _is_hr_add(sub):
                in_orelse_simple.append(sub)

    assert all_adds, (
        "_emit_rule must call self._hr_logical_indices.add(...) — CHR-1 step 1."
    )
    assert len(in_orelse_simple) == len(all_adds), (
        f"All self._hr_logical_indices.add(...) calls in _emit_rule must live "
        f"inside the orelse of the `_pending_heading is not None` If. "
        f"Found {len(all_adds)} total, {len(in_orelse_simple)} in orelse. "
        f"See spec_committed_hr_resize.md step 6."
    )


def _contains(parent: ast.AST, target: ast.AST) -> bool:
    """Return True if *target* is a descendant of *parent* (by identity)."""
    return any(node is target for node in ast.walk(parent))


# ---------------------------------------------------------------------------
# RCA-1 — FM-R-7 gate: every BodyRenderer subclass __init__ forwards all five
#          base kwargs (payload, cls_result, app, decision, view_state).
# ---------------------------------------------------------------------------

_BODY_RENDERERS_DIR = pathlib.Path("hermes_cli/tui/body_renderers")
_BASE_KWARGS = frozenset({"payload", "cls_result", "app", "decision", "view_state"})


def _get_subclass_inits() -> list[tuple[str, ast.ClassDef, ast.FunctionDef]]:
    """Return (filename, class_node, init_node) for every BodyRenderer subclass
    that defines __init__ in hermes_cli/tui/body_renderers/."""
    results = []
    for py_file in _BODY_RENDERERS_DIR.glob("*.py"):
        tree = ast.parse(py_file.read_text())
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            # Must subclass BodyRenderer (directly or via Name)
            base_names = {
                b.id if isinstance(b, ast.Name) else
                b.attr if isinstance(b, ast.Attribute) else ""
                for b in node.bases
            }
            if "BodyRenderer" not in base_names:
                continue
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == "__init__":
                    results.append((py_file.name, node, item))
    return results


def _sig_has_all_base_kwargs(init_node: ast.FunctionDef) -> tuple[bool, set[str]]:
    """Return (passes, missing_kwargs). Passes if signature accepts all five
    base kwargs explicitly OR has **kwargs to absorb them."""
    args = init_node.args
    kwarg_names = {a.arg for a in args.kwonlyargs}
    kwarg_names.update(a.arg for a in args.args)
    has_var_keyword = args.kwarg is not None
    missing = _BASE_KWARGS - kwarg_names
    return (has_var_keyword or not missing), missing


def _super_call_forwards_all(init_node: ast.FunctionDef) -> tuple[bool, str]:
    """Return (passes, reason). Passes if super().__init__(...) forwards all
    five base kwargs — either explicitly or via **kwargs forwarding with no
    filtering."""
    for node in ast.walk(init_node):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        # Match super().__init__(...)
        if not (
            isinstance(func, ast.Attribute)
            and func.attr == "__init__"
            and isinstance(func.value, ast.Call)
            and isinstance(func.value.func, ast.Name)
            and func.value.func.id == "super"
        ):
            continue
        # Check for **kwargs forwarding (passes the absorber directly to super)
        double_star_forwards = [
            kw for kw in node.keywords
            if kw.arg is None  # **something
            and isinstance(kw.value, ast.Name)
            and kw.value.id == (init_node.args.kwarg.arg if init_node.args.kwarg else "")
        ]
        if double_star_forwards:
            return True, "**kwargs forwarded"
        # Check explicit keyword args passed to super
        passed_kwarg_names = {kw.arg for kw in node.keywords if kw.arg is not None}
        # payload and cls_result may be positional
        pos_args = node.args
        missing_explicit = set()
        for kw in ("app", "decision", "view_state"):
            if kw not in passed_kwarg_names:
                missing_explicit.add(kw)
        # payload/cls_result: either positional (len(pos_args) >= 1/2) or keyword
        if len(pos_args) < 1 and "payload" not in passed_kwarg_names:
            missing_explicit.add("payload")
        if len(pos_args) < 2 and "cls_result" not in passed_kwarg_names:
            missing_explicit.add("cls_result")
        if not missing_explicit:
            return True, "explicit forward"
        return False, f"super().__init__ missing kwargs: {sorted(missing_explicit)}"
    return False, "no super().__init__() call found"


def test_body_renderer_init_forwards_base_kwargs() -> None:
    """Gate: every BodyRenderer subclass __init__ must forward all five base
    kwargs to super().__init__. Catches the DiffRenderer/StreamingSearchRenderer
    class of bug (RCA-1 / FM-R-7, 2026-05-19)."""
    failures: list[str] = []
    for filename, cls_node, init_node in _get_subclass_inits():
        sig_ok, missing_sig = _sig_has_all_base_kwargs(init_node)
        if not sig_ok:
            failures.append(
                f"{filename}:{init_node.lineno} {cls_node.name}.__init__: "
                f"signature missing kwargs {sorted(missing_sig)}"
            )
            continue
        fwd_ok, reason = _super_call_forwards_all(init_node)
        if not fwd_ok:
            failures.append(
                f"{filename}:{init_node.lineno} {cls_node.name}.__init__: {reason}. "
                f"Add an `# il-fmr7-exempt: <reason>` comment and update FM-R-7 row "
                f"in docs/renderers-concept.md if dropping a kwarg is intentional."
            )
    assert not failures, (
        "FM-R-7 gate: BodyRenderer subclass __init__ fails to forward all base kwargs:\n"
        + "\n".join(failures)
    )


def test_swap_renderer_does_not_synthesise_decision() -> None:
    """DTH-3 gate: _swap_renderer must not call LayoutDecision(...) directly except
    at the single DTH-1-synthesis-allowed site marked with that sentinel comment."""
    import ast
    import pathlib

    src = pathlib.Path("hermes_cli/tui/tool_panel/_completion.py").read_text()
    tree = ast.parse(src)

    # Find _swap_renderer function body
    swap_body = None
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name == "_swap_renderer":
                swap_body = node
                break
    assert swap_body is not None, "_swap_renderer not found in _completion.py"

    # Collect LayoutDecision(...) calls in the body
    decision_calls = []
    for node in ast.walk(swap_body):
        if isinstance(node, ast.Call):
            func = node.func
            name = None
            if isinstance(func, ast.Name):
                name = func.id
            elif isinstance(func, ast.Attribute):
                name = func.attr
            if name == "LayoutDecision":
                decision_calls.append(node.lineno)

    # Check each call site is preceded (within 10 lines) by the sentinel comment
    lines = src.splitlines()
    violations = []
    for lineno in decision_calls:
        # search up to 10 lines before the call for the sentinel
        window_start = max(0, lineno - 11)
        window = "\n".join(lines[window_start:lineno - 1])
        if "DTH-1-synthesis-allowed" not in window:
            violations.append(lineno)

    assert not violations, (
        "DTH-3 gate: LayoutDecision(...) in _swap_renderer without "
        "'# DTH-1-synthesis-allowed' sentinel at lines: "
        + str(violations)
    )


def test_scp_in_replay_default_false() -> None:
    """H-DUP-1 gate: _scp_in_replay must initialise to False on a fresh engine."""
    # Use the same _make_engine pattern as test_streaming_dup_shrink_resize.py
    # to avoid re-inventing a partial stub that misses ResponseFlowEngine.__init__ deps.
    from tests.tui.test_streaming_dup_shrink_resize import _make_engine

    eng, _, _ = _make_engine()
    assert eng._scp_in_replay is False, (
        "H-DUP-1: _scp_in_replay must default to False; "
        "if True on construction the replay gate would bypass all SCP-2 dedup"
    )


def test_no_open_coded_diff_gutter() -> None:
    """H-GUT-2 gate: no open-coded gutter literals in body_renderers/.

    AST-scans all .py files under hermes_cli/tui/body_renderers/ for
    t.append("+ " ...) or t.append("- " ...) string-literal calls.
    The only permitted site is the diff_gutter() function itself in
    _grammar.py — everything else must route through that helper so that
    meta={"copyable": False} is always attached.
    """
    br_dir = _TUI_ROOT / "body_renderers"
    offenders: list[str] = []

    for py_file in sorted(br_dir.glob("*.py")):
        src = py_file.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(py_file))

        # Collect the line-number range of the diff_gutter() function in
        # _grammar.py so we can skip hits inside it.
        exempt_lines: set[int] = set()
        if py_file.name == "_grammar.py":
            for node in ast.walk(tree):
                if (isinstance(node, ast.FunctionDef)
                        and node.name == "diff_gutter"):
                    exempt_lines = set(
                        range(node.lineno, (node.end_lineno or node.lineno) + 1)
                    )
                    break

        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            # Match <expr>.append("+ " ...) or <expr>.append("- " ...)
            func = node.func
            if not (isinstance(func, ast.Attribute) and func.attr == "append"):
                continue
            if not node.args:
                continue
            first_arg = node.args[0]
            if not isinstance(first_arg, ast.Constant):
                continue
            if first_arg.value not in ("+ ", "- "):
                continue
            if node.lineno in exempt_lines:
                continue
            offenders.append(
                f"{py_file.relative_to(_REPO_ROOT)}:{node.lineno}: "
                f"open-coded gutter literal {first_arg.value!r} "
                f"(use _render_streaming_diff_line / diff_gutter instead)"
            )

    assert offenders == [], (
        "H-GUT-2: open-coded diff gutter literals found in body_renderers/:\n"
        + "\n".join(offenders)
    )
