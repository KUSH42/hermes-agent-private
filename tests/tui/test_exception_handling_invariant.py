"""TAUD-15 — Exception-handling rule enforcement tests.

Tests for COMP-16, WID-11, SKIN-9, CORE-5, CORE-10, ANIM-5, and ILEX-2.
All tests are AST scans, source-level regex checks, or targeted mocks.
No full app runs required; no mounted DOM.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

_REPO_ROOT = Path(__file__).parents[2]
_TUI_ROOT = _REPO_ROOT / "hermes_cli" / "tui"

# ---------------------------------------------------------------------------
# Shared AST helper (mirrors the ILEX-2 gate)
# ---------------------------------------------------------------------------

_EXEMPT_TAG = re.compile(r"il-ex-1-exempt\b")
_EXC_INFO_LOG = re.compile(r"(?:_log|logger)\.(exception|warning|error|debug|info)\s*\(")


def _satisfies_rule(handler: ast.ExceptHandler, src_lines: list[str]) -> bool:
    """Return True if handler satisfies the exception-handling rule:
    (a) contains a Raise node, OR
    (b) contains a log call with exc_info=True (matches _log.xxx or logger.xxx), OR
    (c) the source slice for the handler body contains 'il-ex-1-exempt'.
    """
    body_src = "\n".join(src_lines[handler.lineno - 1 : handler.end_lineno])
    if _EXEMPT_TAG.search(body_src):
        return True
    for node in ast.walk(ast.Module(body=handler.body, type_ignores=[])):
        if isinstance(node, ast.Raise):
            return True
        if isinstance(node, ast.Call):
            call_src = ast.unparse(node)
            if "exc_info=True" in call_src and _EXC_INFO_LOG.search(call_src):
                return True
            # _log.exception() / logger.exception() imply exc_info automatically
            if isinstance(node.func, ast.Attribute) and node.func.attr == "exception":
                return True
    return False


def _scan_violations(path: Path) -> list[str]:
    src = path.read_text()
    src_lines = src.splitlines()
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return []
    violations = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler):
            if not _satisfies_rule(node, src_lines):
                violations.append(f"{path}:{node.lineno}")
    return violations


# ---------------------------------------------------------------------------
# TestCOMP16CommandsPyClean — services/commands.py must have zero violations
# ---------------------------------------------------------------------------

class TestCOMP16CommandsPyClean:
    _PATH = _TUI_ROOT / "services" / "commands.py"

    def test_commands_py_clean(self):
        """AST scan over services/commands.py must find zero violations."""
        violations = _scan_violations(self._PATH)
        assert not violations, (
            "services/commands.py has untagged exception swallows:\n"
            + "\n".join(violations)
        )

    def test_commands_py_user_visible_sites_warn(self):
        """User-visible command dispatch sites must use _log.warning (not _log.debug) with exc_info."""
        src = self._PATH.read_text()
        # The candidate user-visible handler at handle_layout_command (save_config failure)
        # must use _log.warning — not _log.debug — because a config-write failure is user-visible.
        assert "_log.warning(" in src, (
            "services/commands.py: expected at least one _log.warning call for user-visible dispatch"
        )
        # Verify the save_config site uses warning
        assert 'handle_layout_command: save_config failed' in src
        # The line above that message must be _log.warning
        lines = src.splitlines()
        for i, line in enumerate(lines):
            if "handle_layout_command: save_config failed" in line:
                context = "\n".join(lines[max(0, i - 2):i + 1])
                assert "_log.warning" in context, (
                    f"handle_layout_command save_config except at line {i+1} must use _log.warning"
                )
                break


# ---------------------------------------------------------------------------
# TestWID11PaneManagerClean — pane_manager.py must have zero violations
# ---------------------------------------------------------------------------

class TestWID11PaneManagerClean:
    _PATH = _TUI_ROOT / "pane_manager.py"

    def test_pane_manager_clean(self):
        """AST scan over pane_manager.py must find zero violations."""
        violations = _scan_violations(self._PATH)
        assert not violations, (
            "pane_manager.py has untagged exception swallows:\n"
            + "\n".join(violations)
        )


# ---------------------------------------------------------------------------
# TestSKIN9ThemeWarnings — _do_refresh_runtime_skin_consumers must use WARNING
# ---------------------------------------------------------------------------

class TestSKIN9ThemeWarnings:
    _PATH = _TUI_ROOT / "services" / "theme.py"

    def test_theme_refresh_warnings_promoted(self):
        """All seven _do_refresh_runtime_skin_consumers except-handler bodies must use
        logger.warning (not logger.debug) with exc_info=True."""
        src = self._PATH.read_text()
        tree = ast.parse(src)
        src_lines = src.splitlines()

        # Find _do_refresh_runtime_skin_consumers function node
        target_func = None
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name == "_do_refresh_runtime_skin_consumers":
                    target_func = node
                    break
        assert target_func is not None, "_do_refresh_runtime_skin_consumers not found in theme.py"

        # Collect all ExceptHandler nodes within that function
        handlers = [
            n for n in ast.walk(target_func)
            if isinstance(n, ast.ExceptHandler)
        ]
        # Filter to those that have a log call (not just NoMatches pass-through)
        logging_handlers = []
        for h in handlers:
            body_src = "\n".join(src_lines[h.lineno - 1 : h.end_lineno])
            # Only check handlers that have a logger call (not NoMatches exempt-tagged ones)
            if "logger." in body_src and "exc_info=True" in body_src:
                logging_handlers.append((h.lineno, body_src))

        assert len(logging_handlers) == 7, (
            f"Expected 7 logging except-handlers in _do_refresh_runtime_skin_consumers, "
            f"found {len(logging_handlers)}"
        )
        for lineno, body_src in logging_handlers:
            assert "logger.warning(" in body_src, (
                f"theme.py:{lineno}: expected logger.warning (not logger.debug) with exc_info=True"
            )
            assert "logger.debug(" not in body_src, (
                f"theme.py:{lineno}: found logger.debug — must be logger.warning for theme refresh failures"
            )


# ---------------------------------------------------------------------------
# TestCORE5StallTextDedup — _stall_text must be called only once per microcopy_line
# ---------------------------------------------------------------------------

class TestCORE5StallTextDedup:

    def test_stall_text_not_called_redundantly(self):
        """_stall_text should be called exactly once per microcopy_line invocation (pre-computed stall)."""
        from hermes_cli.tui.streaming_microcopy import microcopy_line, StreamingState, StallLevel

        call_count = 0
        original_stall_text_result = None

        def counting_stall_text(stall_level, colors=None):
            nonlocal call_count, original_stall_text_result
            call_count += 1
            # Return None for NONE, a Text for others
            from rich.text import Text
            if stall_level == StallLevel.NONE:
                return None
            t = Text(" stalled")
            original_stall_text_result = t
            return t

        spec = MagicMock()
        from hermes_cli.tui.tool_category import ToolCategory
        spec.category = ToolCategory.AGENT  # AGENT branch previously used walrus
        spec.primary_result = None
        spec.provenance = None
        spec.name = "agent"
        state = StreamingState(
            lines_received=0,
            bytes_received=0,
            elapsed_s=1.0,
        )

        with patch(
            "hermes_cli.tui.streaming_microcopy._stall_text",
            side_effect=counting_stall_text,
        ):
            microcopy_line(
                spec,
                state,
                reduced_motion=True,
                stall_level=StallLevel.SOFT,
            )

        assert call_count == 1, (
            f"_stall_text called {call_count} times; expected exactly 1 "
            f"(CORE-5: pre-computed stall replaces redundant walrus calls)"
        )


# ---------------------------------------------------------------------------
# TestCORE10MicrocopyFallback — unknown category triggers _log.warning
# ---------------------------------------------------------------------------

class TestCORE10MicrocopyFallback:

    def test_microcopy_fallback_warns_on_unknown_category(self):
        """microcopy_line with unrecognised category must emit _log.warning."""
        from hermes_cli.tui.streaming_microcopy import microcopy_line, StreamingState, StallLevel

        sentinel_category = object()  # not in ToolCategory enum

        spec = MagicMock()
        spec.category = sentinel_category
        spec.name = "sentinel_tool"
        spec.primary_result = None
        spec.provenance = None
        state = StreamingState(
            lines_received=0,
            bytes_received=0,
            elapsed_s=0.5,
        )

        with patch("hermes_cli.tui.streaming_microcopy._log") as mock_log:
            result = microcopy_line(spec, state, stall_level=StallLevel.NONE)

        mock_log.warning.assert_called_once()
        call_args = mock_log.warning.call_args
        # First arg is format string; subsequent args are the values
        assert sentinel_category in call_args.args or sentinel_category in str(call_args)
        assert "sentinel_tool" in str(call_args)

        from rich.text import Text
        assert isinstance(result, Text)


# ---------------------------------------------------------------------------
# TestANIM5FrameRateCoerce — tte_runner _frame_rate coercion safety
# ---------------------------------------------------------------------------

class TestANIM5FrameRateCoerce:
    """Test the _frame_rate coercion path inside iter_frames.

    iter_frames is a generator — the _frame_rate coercion runs during iteration,
    before the effect loop. We test it by patching _apply_effect_params (to avoid
    real TTE imports) and resolve_effect (to inject our mock effect class).
    """

    def _make_mock_effect_cls(self, frame_rate_val, tc):
        """Return a mock effect class whose instances have terminal_config=tc."""
        effect_instance = MagicMock()
        effect_instance.__iter__ = MagicMock(return_value=iter([]))
        effect_instance.terminal_config = tc
        effect_instance.effect_config = None

        effect_cls = MagicMock(return_value=effect_instance)
        return effect_cls

    def test_tte_runner_frame_rate_invalid_string_warns(self):
        """Invalid _frame_rate string must trigger _log.warning and default to 0."""
        import importlib
        from hermes_cli.tui import tte_runner

        params = {"_frame_rate": "bad"}
        tc = MagicMock()
        effect_cls = self._make_mock_effect_cls("bad", tc)

        # Patch resolve_effect to return a fake (module, class) spec
        # Patch importlib.import_module to return a module with our effect_cls
        fake_mod = MagicMock()
        fake_mod.FakeEffect = effect_cls

        with patch.object(tte_runner, "_log") as mock_log, \
             patch.object(tte_runner, "resolve_effect", return_value=("fake_mod", "FakeEffect")), \
             patch("hermes_cli.tui.tte_runner._apply_effect_params", return_value=False), \
             patch("importlib.import_module", return_value=fake_mod):
            list(tte_runner.iter_frames("matrix", "hello", skin=MagicMock(), params=params))

        mock_log.warning.assert_called()
        warning_call = str(mock_log.warning.call_args)
        assert "bad" in warning_call or "_frame_rate" in warning_call

    def test_tte_runner_frame_rate_valid_int_passes(self):
        """Valid integer _frame_rate must NOT trigger _log.warning."""
        from hermes_cli.tui import tte_runner

        params = {"_frame_rate": 30}
        tc = MagicMock()
        effect_cls = self._make_mock_effect_cls(30, tc)

        fake_mod = MagicMock()
        fake_mod.FakeEffect = effect_cls

        with patch.object(tte_runner, "_log") as mock_log, \
             patch.object(tte_runner, "resolve_effect", return_value=("fake_mod", "FakeEffect")), \
             patch("hermes_cli.tui.tte_runner._apply_effect_params", return_value=False), \
             patch("importlib.import_module", return_value=fake_mod):
            list(tte_runner.iter_frames("matrix", "hello", skin=MagicMock(), params=params))

        mock_log.warning.assert_not_called()


# ---------------------------------------------------------------------------
# TestILEX2Gate — _satisfies_rule unit tests and full TUI surface scan
# ---------------------------------------------------------------------------

_TUI_AUDIT_PATHS = sorted(
    p for p in _TUI_ROOT.rglob("*.py") if "test" not in p.parts
)


class TestILEX2Gate:

    def _parse_snippet(self, code: str):
        tree = ast.parse(code)
        src_lines = code.splitlines()
        handlers = [n for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler)]
        assert handlers, "snippet has no except handler"
        return handlers[0], src_lines

    def test_ilex_2_catches_bare_swallow(self):
        """_satisfies_rule returns False for a bare except: pass."""
        snippet = "try:\n    pass\nexcept Exception:\n    pass"
        handler, lines = self._parse_snippet(snippet)
        assert _satisfies_rule(handler, lines) is False

    def test_ilex_2_accepts_reraise(self):
        """_satisfies_rule returns True when the handler re-raises."""
        snippet = "try:\n    pass\nexcept Exception:\n    raise"
        handler, lines = self._parse_snippet(snippet)
        assert _satisfies_rule(handler, lines) is True

    def test_ilex_2_accepts_log_exception(self):
        """_satisfies_rule returns True for _log.exception('x')."""
        snippet = "try:\n    pass\nexcept Exception:\n    _log.exception('x')"
        handler, lines = self._parse_snippet(snippet)
        assert _satisfies_rule(handler, lines) is True

    def test_ilex_2_accepts_log_with_exc_info(self):
        """_satisfies_rule returns True for _log.debug('x', exc_info=True)."""
        snippet = "try:\n    pass\nexcept Exception:\n    _log.debug('x', exc_info=True)"
        handler, lines = self._parse_snippet(snippet)
        assert _satisfies_rule(handler, lines) is True

    def test_ilex_2_accepts_exempt_tag(self):
        """_satisfies_rule returns True when the except body carries il-ex-1-exempt."""
        snippet = (
            "try:\n    pass\n"
            "except Exception:  # il-ex-1-exempt: best-effort lookup\n"
            "    pass"
        )
        handler, lines = self._parse_snippet(snippet)
        assert _satisfies_rule(handler, lines) is True

    def test_ilex_2_no_untagged_swallows(self):
        """Every except block in TUI source must re-raise, log with exc_info, or carry il-ex-1-exempt."""
        violations = []
        for path in _TUI_AUDIT_PATHS:
            src = path.read_text()
            src_lines = src.splitlines()
            try:
                tree = ast.parse(src)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.ExceptHandler):
                    if not _satisfies_rule(node, src_lines):
                        violations.append(f"{path}:{node.lineno}")
        assert not violations, "untagged exception swallows:\n" + "\n".join(violations)
