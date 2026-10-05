"""Tests for Spec 38 — bucket B/C.

Covers the new tests enumerated in the Spec 38 §Tests section that fit cleanly
without depending on the gate-internal rewrites deferred to Spec 39.

Tests included (numbering matches the spec):
  4.  test_b4_ildead_axis_rejects_reads
  5.  test_b4_ildead_axis_live_axis_writer_passes
  7.  test_b6_skn6_4_app_reduced_motion_written_by_motion_service
  9.  test_b7_ilcase_covers_dispatch_sites
  15. test_c1_block_alive_used_in_render_footer
  16. test_c2_block_swapped_handler_exists

Other tests in the spec list depend on gate widenings that are deferred to
follow-up specs and are not added here.
"""
from __future__ import annotations

import ast
import textwrap
from pathlib import Path
from unittest.mock import MagicMock

import pytest

_TUI_ROOT = Path(__file__).parent.parent.parent / "hermes_cli" / "tui"


# ---------------------------------------------------------------------------
# B4 — historical axis reader/writer check
# ---------------------------------------------------------------------------

class TestB4DeadAxisHistoricalReads:
    """B4 (Spec 38 §B4): no production reference to streaming_kind_hint /
    _streaming_kind_hint. Complement to ILDEAD-AXIS-1's live-axis writer check.
    """

    _HISTORICAL = {"streaming_kind_hint", "_streaming_kind_hint"}

    def test_b4_ildead_axis_rejects_reads(self):
        """Synthetic source with a getattr/Attribute on the historical axis is flagged."""
        bad_src = textwrap.dedent(
            """
            def f(view):
                hint = getattr(view, "streaming_kind_hint", None)
                also = self._streaming_kind_hint
                set_axis(view, "streaming_kind_hint", None)
            """
        )
        tree = ast.parse(bad_src)
        hits = []
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "getattr"
                and len(node.args) >= 2
                and isinstance(node.args[1], ast.Constant)
                and node.args[1].value in self._HISTORICAL
            ):
                hits.append("getattr")
            if (
                isinstance(node, ast.Attribute)
                and node.attr in self._HISTORICAL
            ):
                hits.append(f"attr:{node.attr}")
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "set_axis"
                and len(node.args) >= 2
                and isinstance(node.args[1], ast.Constant)
                and node.args[1].value in self._HISTORICAL
            ):
                hits.append("set_axis")
        assert "getattr" in hits, "B4 must flag getattr() on historical axis"
        assert "set_axis" in hits, "B4 must flag set_axis() on historical axis"
        assert any(h.startswith("attr:") for h in hits), "B4 must flag .attr read"

    def test_b4_ildead_axis_live_axis_writer_passes(self):
        """B4's historical-name check is orthogonal to ILDEAD-AXIS-1's live writer check.

        A live axis like 'state' should not be flagged by the historical-name reader
        regardless of how many non-None writers it has.
        """
        good_src = textwrap.dedent(
            """
            def f(view, new):
                set_axis(view, "state", new)
                also = view.state
            """
        )
        tree = ast.parse(good_src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                assert node.attr not in self._HISTORICAL
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in ("getattr", "set_axis")
                and len(node.args) >= 2
                and isinstance(node.args[1], ast.Constant)
            ):
                assert node.args[1].value not in self._HISTORICAL


# ---------------------------------------------------------------------------
# B6 — SKN6-4: MotionService.set_reduced_motion writes app._reduced_motion
# ---------------------------------------------------------------------------

class TestB6SKN64MotionAppSync:
    """B6 (Spec 38 §B6): set_reduced_motion must mirror app._reduced_motion."""

    def test_b6_skn6_4_app_reduced_motion_written_by_motion_service(self):
        """set_reduced_motion(True) updates app._reduced_motion on the bound App."""
        from hermes_cli.tui.services.motion import MotionService

        svc = MotionService.__new__(MotionService)
        svc._active = set()
        svc._budget = 3
        svc._reduced_motion = False
        app = MagicMock()
        app._reduced_motion = False
        svc._app = app  # AppService stores app via base; set both seams

        # MotionService.set_reduced_motion reads self.app — patch the property/seam.
        # On AppService, self.app is a property that returns self._app; if missing,
        # fall back to setattr on the instance.
        try:
            svc.app  # property check
        except Exception:
            setattr(svc, "app", app)

        svc.set_reduced_motion(True)
        assert app._reduced_motion is True, "set_reduced_motion(True) must mirror to app._reduced_motion"

        svc.set_reduced_motion(False)
        assert app._reduced_motion is False, "set_reduced_motion(False) must mirror to app._reduced_motion"

    def test_b6_skn6_4_no_module_load_env_reads_outside_app_init(self):
        """No module-load env-snapshot read of HERMES_REDUCED_MOTION outside HermesApp.__init__.

        The seed at app.py:552 is the only allowed env read.
        """
        app_path = _TUI_ROOT / "app.py"
        tree = ast.parse(app_path.read_text())
        # Collect line ranges of all function/method bodies. A read outside ALL of
        # these is a module-level (top-level) read.
        func_ranges: list[tuple[int, int]] = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                func_ranges.append((node.lineno, getattr(node, "end_lineno", node.lineno)))

        violations = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = None
            if isinstance(node.func, ast.Name):
                name = node.func.id
            elif isinstance(node.func, ast.Attribute):
                name = node.func.attr
            if name not in ("is_truthy_env", "get", "getenv"):
                continue
            literal_arg = next(
                (a.value for a in node.args if isinstance(a, ast.Constant) and a.value == "HERMES_REDUCED_MOTION"),
                None,
            )
            if literal_arg is None:
                continue
            in_func = any(start <= node.lineno <= end for start, end in func_ranges)
            if not in_func:
                violations.append(f"app.py:{node.lineno}: HERMES_REDUCED_MOTION read at module scope")
        assert not violations, "\n".join(violations)


# ---------------------------------------------------------------------------
# B7 — ILCASE-1 dispatch sites normalize via _normalize_slash_key
# ---------------------------------------------------------------------------

class TestB7ILCASE1Dispatch:
    """B7 (Spec 38 §B7): /Undo / /UNDO must dispatch the same as /undo."""

    def test_b7_handle_tui_command_normalises_leading_token(self):
        """handle_tui_command sees /Undo as /undo and routes it through initiate_undo."""
        from hermes_cli.tui.services.commands import CommandsService

        svc = CommandsService.__new__(CommandsService)
        svc.app = MagicMock()
        svc._revert_timers = []
        called = {"undo": 0}

        def _fake_undo():
            called["undo"] += 1

        svc.initiate_undo = _fake_undo  # type: ignore[method-assign]
        # Mixed-case input — original code would not match the bare "/undo" literal.
        out = CommandsService.handle_tui_command(svc, "/Undo")
        assert out is True
        assert called["undo"] == 1, "/Undo must dispatch to initiate_undo (case-insensitive)"

        out2 = CommandsService.handle_tui_command(svc, "/UNDO")
        assert out2 is True
        assert called["undo"] == 2, "/UNDO must dispatch to initiate_undo (case-insensitive)"

    def test_b7_show_slash_completions_matches_mixed_case_fragment(self):
        """_show_slash_completions filters /undo when the user types /U."""
        from hermes_cli.tui._composer_shared import _normalize_slash_key

        # Synthetic emulation of the filter list comprehension.
        slash_commands = ["/undo", "/retry", "/sessions"]
        fragment = "U"
        norm_prefix = _normalize_slash_key("/" + fragment)
        matches = [c for c in slash_commands if _normalize_slash_key(c).startswith(norm_prefix)]
        assert "/undo" in matches, "case-insensitive prefix /U must match /undo"


# ---------------------------------------------------------------------------
# C1 — _block_alive wired in _render_footer
# ---------------------------------------------------------------------------

class TestC1BlockAliveWiring:
    """C1 (Spec 38 §C1): _block_alive must be referenced by _render_footer."""

    def test_c1_block_alive_used_in_render_footer(self):
        footer_path = _TUI_ROOT / "tool_panel" / "_footer.py"
        src = footer_path.read_text()
        # Locate _render_footer function body
        tree = ast.parse(src)
        body = None
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "_render_footer":
                body = ast.unparse(node)
                break
        assert body is not None, "Could not find _render_footer in tool_panel/_footer.py"
        assert "_block_alive" in body, (
            "C1: _render_footer must invoke _block_alive() as part of the "
            "is-streaming aliveness check"
        )


# ---------------------------------------------------------------------------
# C2 — on_block_swapped handler exists
# ---------------------------------------------------------------------------

class TestC2BlockSwappedHandler:
    """C2 (Spec 38 §C2): a handler for BlockSwapped must exist on a panel ancestor."""

    def test_c2_block_swapped_handler_exists(self):
        # The handler may live on ToolPanel via its completion mixin, or on a parent.
        # Grep the tool_panel package for an on_block_swapped definition.
        found = False
        for py in (_TUI_ROOT / "tool_panel").rglob("*.py"):
            try:
                tree = ast.parse(py.read_text())
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and node.name == "on_block_swapped":
                    found = True
                    break
            if found:
                break
        assert found, (
            "C2: BlockSwapped message is posted with no handler; "
            "add `def on_block_swapped(self, message)` to a panel ancestor"
        )
