"""Tests for RCA-1..6 — Renderers Concept Audit Fixes.

Spec: /home/xush/.hermes/spec_renderers_concept_audit_fixes.md (APPROVED, 2026-05-19)
"""
from __future__ import annotations

import ast
import pathlib
import re
import warnings
from unittest.mock import MagicMock

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_BODY_RENDERERS_DIR = pathlib.Path("hermes_cli/tui/body_renderers")
_BASE_KWARGS = frozenset({"payload", "cls_result", "app", "decision", "view_state"})


def _make_view_state():
    return MagicMock(name="ToolCallViewState")


def _make_decision():
    return MagicMock(name="LayoutDecision")


# ---------------------------------------------------------------------------
# RCA-1a — StreamingSearchRenderer forwards view_state and decision
# ---------------------------------------------------------------------------

def test_streaming_search_renderer_forwards_view_state():
    from hermes_cli.tui.body_renderers.streaming import StreamingSearchRenderer
    vs = _make_view_state()
    r = StreamingSearchRenderer(view_state=vs)
    assert r._view_state is vs


def test_streaming_search_renderer_forwards_decision():
    from hermes_cli.tui.body_renderers.streaming import StreamingSearchRenderer
    dec = _make_decision()
    r = StreamingSearchRenderer(decision=dec)
    assert r._decision is dec


# ---------------------------------------------------------------------------
# RCA-1b — DiffRenderer forwards view_state and decision
# ---------------------------------------------------------------------------

def test_diff_renderer_forwards_view_state():
    from hermes_cli.tui.body_renderers.diff import DiffRenderer
    vs = _make_view_state()
    r = DiffRenderer(MagicMock(), MagicMock(), view_state=vs)
    assert r._view_state is vs


def test_diff_renderer_forwards_decision():
    from hermes_cli.tui.body_renderers.diff import DiffRenderer
    dec = _make_decision()
    r = DiffRenderer(MagicMock(), MagicMock(), decision=dec)
    assert r._decision is dec


# ---------------------------------------------------------------------------
# RCA-1c — AST gate: synthetic cases the invariant gate must catch/pass
# ---------------------------------------------------------------------------

def _run_gate_on_source(source: str) -> list[str]:
    """Run the FM-R-7 gate logic against the given source snippet.
    Returns list of failure messages (empty = pass)."""
    from tests.tui.test_invariants import (
        _sig_has_all_base_kwargs,
        _super_call_forwards_all,
    )
    tree = ast.parse(source)
    failures = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        base_names = {
            b.id if isinstance(b, ast.Name) else ""
            for b in node.bases
        }
        if "BodyRenderer" not in base_names:
            continue
        for item in node.body:
            if isinstance(item, ast.FunctionDef) and item.name == "__init__":
                sig_ok, missing_sig = _sig_has_all_base_kwargs(item)
                if not sig_ok:
                    failures.append(f"sig missing: {sorted(missing_sig)}")
                    continue
                fwd_ok, reason = _super_call_forwards_all(item)
                if not fwd_ok:
                    failures.append(f"forward fail: {reason}")
    return failures


def test_ast_gate_catches_synthetic_drop():
    """Subclass that drops view_state must fail the gate."""
    source = """
class BadRenderer(BodyRenderer):
    def __init__(self, payload=None, cls_result=None, *, app=None, decision=None) -> None:
        super().__init__(payload, cls_result, app=app, decision=decision)
"""
    failures = _run_gate_on_source(source)
    assert failures, "Gate should have caught missing view_state"


def test_ast_gate_catches_kwargs_absorb_without_forward():
    """DiffRenderer anti-pattern: absorbs **kwargs but only forwards explicit kwargs."""
    source = """
class BadRenderer(BodyRenderer):
    def __init__(self, payload=None, cls_result=None, *, app=None, decision=None, **kwargs) -> None:
        super().__init__(payload, cls_result, app=app, decision=decision)
"""
    failures = _run_gate_on_source(source)
    assert failures, "Gate should have caught **kwargs absorbed but view_state not forwarded"


def test_ast_gate_accepts_explicit_forward():
    """All five explicitly forwarded — must pass."""
    source = """
class GoodRenderer(BodyRenderer):
    def __init__(self, payload=None, cls_result=None, *, app=None, decision=None, view_state=None) -> None:
        super().__init__(payload, cls_result, app=app, decision=decision, view_state=view_state)
"""
    failures = _run_gate_on_source(source)
    assert not failures, f"Should pass: {failures}"


def test_ast_gate_accepts_kwargs_passthrough():
    """**kwargs forwarded directly to super — must pass."""
    source = """
class GoodRenderer(BodyRenderer):
    def __init__(self, payload=None, cls_result=None, **kwargs) -> None:
        super().__init__(payload, cls_result, **kwargs)
"""
    failures = _run_gate_on_source(source)
    assert not failures, f"Should pass: {failures}"


# ---------------------------------------------------------------------------
# RCA-3 — stale comment in base.py removed
# ---------------------------------------------------------------------------

def test_base_supports_streaming_comment_current():
    base_text = (_BODY_RENDERERS_DIR / "base.py").read_text()
    assert "only ShellOutputRenderer = True" not in base_text, (
        "Stale comment 'only ShellOutputRenderer = True' still present in base.py"
    )


# ---------------------------------------------------------------------------
# RCA-5 — every class in REGISTRY is in __all__
# ---------------------------------------------------------------------------

def test_all_registry_renderers_in_dunder_all():
    from hermes_cli.tui import body_renderers
    missing = [
        cls.__name__
        for cls in body_renderers.REGISTRY
        if cls.__name__ not in body_renderers.__all__
    ]
    assert not missing, (
        f"Classes in REGISTRY but not in __all__: {missing}. "
        "Add them to __all__ in hermes_cli/tui/body_renderers/__init__.py."
    )


# ---------------------------------------------------------------------------
# RCA-6 — citation gate for docs/renderers-concept.md
# ---------------------------------------------------------------------------

_CONCEPT_DOC = pathlib.Path("docs/renderers-concept.md")
_MODULE_ROOTS = [
    pathlib.Path("hermes_cli/tui/body_renderers"),
    pathlib.Path("hermes_cli/tui/tool_panel"),
    pathlib.Path("hermes_cli/tui/tool_blocks"),
    pathlib.Path("hermes_cli/tui/services"),
]
_CITATION_RE = re.compile(r"`([a-z_][a-z0-9_/]*\.py):(\d+)(?:-(\d+))?`")
_BACKTICK_ID_RE = re.compile(r"`([A-Za-z_][A-Za-z0-9_]+)`")


def _resolve_src_path(filename: str) -> pathlib.Path | None:
    """Resolve a citation filename to an absolute path.

    Handles both bare filenames (`_completion.py`) and path-prefixed ones
    (`body_renderers/__init__.py`). Resolution order:
    1. hermes_cli/tui/<filename> — handles explicitly-prefixed paths like
       `body_renderers/__init__.py` (only used when filename contains a slash)
    2. Each MODULE_ROOT / <basename> — handles bare filenames like `__init__.py`

    Bare `__init__.py` resolves to body_renderers/__init__.py first (most
    commonly cited in this doc) rather than hermes_cli/tui/__init__.py.
    """
    if "/" in filename:
        # Explicitly-prefixed path: resolve under hermes_cli/tui/
        p = pathlib.Path("hermes_cli/tui") / filename
        if p.exists():
            return p
    # Bare or unresolved: search each module root by basename
    basename = pathlib.Path(filename).name
    for root in _MODULE_ROOTS:
        p = root / basename
        if p.exists():
            return p
    return None


def _anchors_near_citation(doc: str, pos: int) -> list[str]:
    """Extract backtick-quoted identifiers within 200 chars before the citation.

    Uses a character window rather than sentence-based extraction to avoid
    false positives from table rows and fenced code blocks in the doc.
    """
    context = doc[max(0, pos - 200) : pos]
    anchors = _BACKTICK_ID_RE.findall(context)
    # Keep only meaningful identifiers (length >= 4, not a bare filename stem)
    return [a for a in anchors if len(a) >= 4]


def test_renderers_concept_citations():
    """Gate: every file:line citation in docs/renderers-concept.md either:
    (a) has a nearby backtick identifier that appears within ±15 lines of the
        cited code (tight match — citation is accurate), OR
    (b) has an identifier that exists somewhere in the file, but not near the
        cited lines (emits a warning — possible context reference, not a failure), OR
    (c) no anchors at all near the citation (emits a warning — skip).

    Only fails when a backtick-quoted identifier near the citation does NOT
    appear anywhere in the cited file (identifier deleted/renamed) or the
    cited file does not exist.

    Path resolution: tries hermes_cli/tui/<filename> first, then each of
    body_renderers/, tool_panel/, tool_blocks/, services/ by basename.
    """
    doc = _CONCEPT_DOC.read_text()
    failures = []

    for m in _CITATION_RE.finditer(doc):
        filename = m.group(1)
        start = int(m.group(2))
        end = int(m.group(3) or m.group(2))

        src_path = _resolve_src_path(filename)
        if src_path is None:
            failures.append(f"Citation file not found: `{filename}:{start}`")
            continue

        src_lines = src_path.read_text().splitlines()

        # Check line is within bounds
        if start > len(src_lines):
            failures.append(
                f"Citation `{filename}:{start}` — line {start} beyond file end "
                f"({len(src_lines)} lines)"
            )
            continue

        # ±15 line window, extended to range end+5
        window_start = max(0, start - 16)
        window_end = end + 6
        window_lines = src_lines[window_start:window_end]
        window = "\n".join(window_lines)
        full_src = src_path.read_text()

        anchors = _anchors_near_citation(doc, m.start())
        # Filter out the citation filename stem to avoid trivial matches
        stem = pathlib.Path(filename).stem
        anchors = [a for a in anchors if a != stem]

        if not anchors:
            warnings.warn(
                f"No backtick anchor near `{filename}:{start}` — skipped",
                stacklevel=2,
            )
            continue

        if any(a in window for a in anchors):
            continue  # tight match — citation is accurate

        # Not in window — check if anchor exists anywhere in the file
        if any(a in full_src for a in anchors):
            warnings.warn(
                f"Citation `{filename}:{start}` — anchor found in file but not near "
                f"cited lines (context reference). Anchors: {anchors[:3]!r}",
                stacklevel=2,
            )
            continue  # context reference — skip, don't fail

        # Anchor not found anywhere in file = real drift failure
        failures.append(
            f"Citation `{filename}:{start}` — none of {anchors[:3]!r} found "
            f"anywhere in {filename}.\n"
            f"  Context before citation: {doc[max(0, m.start()-100):m.start()]!r}\n"
            f"  Source window ({filename} lines {window_start+1}-{window_end}):\n"
            + "\n".join(f"    {window_start+i+1}: {l}" for i, l in enumerate(window_lines))
        )

    assert not failures, (
        f"renderers-concept.md has {len(failures)} stale citation(s):\n\n"
        + "\n\n".join(failures)
    )


def test_citation_gate_catches_synthetic_drift(tmp_path):
    """Citation to a file where the anchor identifier doesn't exist at all
    must fail the gate (identifier deleted/renamed)."""
    # Source file where "my_symbol" doesn't appear anywhere
    fake_src = tmp_path / "fake.py"
    fake_src.write_text("x = 1\n" * 30)

    # Inline version of the gate logic that uses tmp_path for file resolution
    # Note: anchor must be BEFORE the citation (gate uses 200-char context before match)
    fake_doc = "The `my_symbol` value — see `fake.py:5` for usage."
    failures = []
    for m in _CITATION_RE.finditer(fake_doc):
        filename = m.group(1)
        start = int(m.group(2))
        end = int(m.group(3) or m.group(2))
        src_path = tmp_path / filename
        if not src_path.exists():
            failures.append(f"not found: {filename}")
            continue
        src_lines = src_path.read_text().splitlines()
        window = "\n".join(src_lines[max(0, start - 16) : end + 6])
        full_src = src_path.read_text()
        anchors_raw = _BACKTICK_ID_RE.findall(fake_doc[max(0, m.start()-200):m.start()])
        anchors = [a for a in anchors_raw if len(a) >= 4 and a != filename.replace(".py", "")]
        if not anchors:
            continue
        if not any(a in window for a in anchors) and not any(a in full_src for a in anchors):
            failures.append(f"drift: {filename}:{start}")

    assert failures, "Gate should have detected the synthetic citation drift"


def test_citation_gate_handles_line_range():
    """`:300-310` range citations parse correctly (start=300, end=310)."""
    doc = "see `__init__.py:300-310` for the loop."
    matches = list(_CITATION_RE.finditer(doc))
    assert len(matches) == 1
    m = matches[0]
    assert m.group(1) == "__init__.py"
    assert int(m.group(2)) == 300
    assert int(m.group(3)) == 310
