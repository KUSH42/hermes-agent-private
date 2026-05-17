"""Tests for XD-1 through XD-5 exception discipline pass.

Spec: /home/xush/.hermes/2026-05-16-exception-discipline-pass-spec.md
"""
from __future__ import annotations

import ast
import logging
import pathlib
import re
import textwrap
from unittest.mock import MagicMock, patch

import pytest

_REPO_ROOT = pathlib.Path(__file__).parents[2]


# ---------------------------------------------------------------------------
# XD-1 — lifecycle_hooks.py: _log.debug on all bare-pass swallow sites
# ---------------------------------------------------------------------------


class TestXD1Lifecycle:
    def test_lc_clear_streaming_blocks_logs_on_failure(self) -> None:
        """lc_clear_streaming_blocks must call _log.debug(..., exc_info=True) on exception."""
        from hermes_cli.tui.services import lifecycle_hooks

        # lc_clear_streaming_blocks lives on LifecycleService, not AgentLifecycleHooks.
        app = MagicMock()
        # Make query_one raise so the except branch fires.
        app.query_one.side_effect = RuntimeError("test")
        # Also stub _active_streaming_blocks.clear so the pre-try code doesn't fail.
        app._active_streaming_blocks = MagicMock()

        fake_svc = type("_FakeSvc", (), {"app": app})()

        with patch.object(lifecycle_hooks, "_log") as mock_log:
            lifecycle_hooks.LifecycleService.lc_clear_streaming_blocks(fake_svc)
            mock_log.debug.assert_called_once_with(
                "lc_clear_streaming_blocks: failed", exc_info=True
            )


# ---------------------------------------------------------------------------
# XD-2 — keys.py: logs on focus-probe and overlay-position-persist failures
# ---------------------------------------------------------------------------


class TestXD2Keys:
    def test_overlay_position_persist_failure_logs(self) -> None:
        """dispatch_key overlay-position branch must log on exception."""
        from hermes_cli.tui.services import keys as keys_mod

        # Verify the source contains _log.debug for both sites
        src = (
            _REPO_ROOT / "hermes_cli" / "tui" / "services" / "keys.py"
        ).read_text()
        assert "dispatch_key: overlay position persist failed" in src, (
            "keys.py: missing log for overlay position persist"
        )
        assert "dispatch_key: focus probe failed" in src, (
            "keys.py: missing log for focus probe failure"
        )
        # Both must use exc_info=True
        tree = ast.parse(src)
        log_calls_with_exc_info = set()
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "debug"
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "_log"
            ):
                for kw in node.keywords:
                    if kw.arg == "exc_info":
                        if node.args:
                            if isinstance(node.args[0], ast.Constant):
                                log_calls_with_exc_info.add(node.args[0].value)
        assert "dispatch_key: overlay position persist failed" in log_calls_with_exc_info
        assert "dispatch_key: focus probe failed" in log_calls_with_exc_info


# ---------------------------------------------------------------------------
# XD-3 — plan_panel.py: AST gate — no bare except Exception: pass
# ---------------------------------------------------------------------------

_PLAN_PANEL_PATH = _REPO_ROOT / "hermes_cli" / "tui" / "widgets" / "plan_panel.py"

# Justification regex (mirrors test_invariants._IL8_JUSTIFICATION_RE)
_IL8_JUSTIFICATION_RE = re.compile(
    r"#\s*[^#].*\b(expected|safe|noqa:\s*bare-except|best-effort|best effort|"
    r"decorative|non-critical|optional|correct|contract|silently|suppressed|"
    r"fall\s+back|fallback|skip|unavailable|not\s+yet\s+mounted|pre-mount|"
    r"mounted|failure|partially|surfaced|attached|detached|absent|malformed|"
    r"idempotent|removed|"
    r"not\s+valid|lang\s+stays|use\s+default|"
    r"focus_probe|persistence|transient_dom|replay_race|intentional_fire_and_forget)\b",
    re.IGNORECASE,
)
_IL8_LOG_FUNCS = {"exception", "error", "warning", "debug", "info", "critical"}
_IL8_LOG_RECEIVERS = {"_log", "logger", "log", "_logger"}
_IFF_RE = re.compile(r"intentional_fire_and_forget")


def _catches_exception(handler: ast.ExceptHandler) -> bool:
    typ = handler.type
    if typ is None:
        return True
    if isinstance(typ, ast.Name) and typ.id in ("Exception", "BaseException"):
        return True
    if isinstance(typ, ast.Tuple):
        for elt in typ.elts:
            if isinstance(elt, ast.Name) and elt.id in ("Exception", "BaseException"):
                return True
    return False


def _handler_reraises(handler: ast.ExceptHandler) -> bool:
    return any(isinstance(n, ast.Raise) for n in handler.body)


def _handler_logs_exc_info(handler: ast.ExceptHandler) -> bool:
    for node in ast.walk(ast.Module(body=list(handler.body), type_ignores=[])):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        if node.func.attr not in _IL8_LOG_FUNCS:
            continue
        recv = node.func.value
        recv_ok = (isinstance(recv, ast.Name) and recv.id in _IL8_LOG_RECEIVERS) or (
            isinstance(recv, ast.Attribute) and recv.attr in _IL8_LOG_RECEIVERS
        )
        if not recv_ok:
            continue
        if node.func.attr == "exception":
            return True
        for kw in node.keywords:
            if kw.arg == "exc_info":
                return True
    return False


def _has_iff_justification(src_lines: list[str], handler: ast.ExceptHandler) -> bool:
    """True if intentional_fire_and_forget token is present in the handler span."""
    start = handler.lineno
    end = handler.end_lineno or start
    if start - 2 >= 0 and _IFF_RE.search(src_lines[start - 2]):
        return True
    return any(
        0 <= i < len(src_lines) and _IFF_RE.search(src_lines[i])
        for i in range(start - 1, end)
    )


class TestXD3PlanPanel:
    def test_plan_panel_no_bare_except_exception_pass(self) -> None:
        """plan_panel.py: every except Exception handler must log, reraise, or use
        intentional_fire_and_forget on a bare-pass body. No other patterns allowed."""
        src = _PLAN_PANEL_PATH.read_text()
        src_lines = src.splitlines()
        tree = ast.parse(src, filename=str(_PLAN_PANEL_PATH))

        failures: list[str] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.ExceptHandler):
                continue
            if not _catches_exception(node):
                continue
            # arm a: reraise
            if _handler_reraises(node):
                continue
            # arm b: logs with exc_info
            if _handler_logs_exc_info(node):
                continue
            # arm c/d: bare pass with intentional_fire_and_forget
            bare = len(node.body) == 1 and isinstance(node.body[0], ast.Pass)
            if bare and _has_iff_justification(src_lines, node):
                continue
            failures.append(
                f"plan_panel.py:{node.lineno}: bare Exception swallow — add log or narrow type"
            )

        assert failures == [], "\n".join(failures)


# ---------------------------------------------------------------------------
# XD-4 — input/widget.py: AST gate — no silent except Exception
# ---------------------------------------------------------------------------

_WIDGET_PATH = _REPO_ROOT / "hermes_cli" / "tui" / "input" / "widget.py"


def _has_any_justification(src_lines: list[str], handler: ast.ExceptHandler) -> bool:
    start = handler.lineno
    end = handler.end_lineno or start
    if start - 2 >= 0 and _IL8_JUSTIFICATION_RE.search(src_lines[start - 2]):
        return True
    return any(
        0 <= i < len(src_lines) and _IL8_JUSTIFICATION_RE.search(src_lines[i])
        for i in range(start - 1, end)
    )


class TestXD4Composer:
    def test_composer_widget_no_silent_except_exception_pass(self) -> None:
        """widget.py: every except Exception handler must log with exc_info, reraise,
        or have a valid _IL8_JUSTIFICATION_RE exempt comment (any reason token)."""
        src = _WIDGET_PATH.read_text()
        src_lines = src.splitlines()
        tree = ast.parse(src, filename=str(_WIDGET_PATH))

        failures: list[str] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.ExceptHandler):
                continue
            if not _catches_exception(node):
                continue
            # arm a: reraise
            if _handler_reraises(node):
                continue
            # arm b: logs with exc_info
            if _handler_logs_exc_info(node):
                continue
            # arm c: any valid exempt comment (any _IL8_JUSTIFICATION_RE match)
            if _has_any_justification(src_lines, node):
                continue
            failures.append(
                f"widget.py:{node.lineno}: broad Exception handler has no log and no exempt "
                f"comment — add exc_info=True or narrow type"
            )

        assert failures == [], "\n".join(failures)


# ---------------------------------------------------------------------------
# XD-5 — IL-8 reason vocabulary tests
# ---------------------------------------------------------------------------


class TestXD5Vocab:
    def _get_justification_re(self) -> re.Pattern:  # type: ignore[type-arg]
        """Import _IL8_JUSTIFICATION_RE from test_invariants."""
        import importlib.util, sys

        inv_path = str(
            _REPO_ROOT / "tests" / "tui" / "test_invariants.py"
        )
        spec = importlib.util.spec_from_file_location("test_invariants_mod", inv_path)
        assert spec is not None
        mod = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(mod)  # type: ignore[attr-defined]
        return mod._IL8_JUSTIFICATION_RE

    def test_il8_justification_regex_accepts_new_vocab(self) -> None:
        pat = self._get_justification_re()
        new_terms = [
            "# il-ex-1-exempt: focus_probe",
            "# il-ex-1-exempt: persistence",
            "# il-ex-1-exempt: transient_dom",
            "# il-ex-1-exempt: replay_race",
            "# il-ex-1-exempt: intentional_fire_and_forget",
        ]
        for term in new_terms:
            assert pat.search(term), f"regex should match '{term}'"

    def test_il8_justification_regex_rejects_meaningless_word(self) -> None:
        pat = self._get_justification_re()
        # Meaningless
        assert not pat.search("# il-ex-1-exempt: todo"), (
            "regex must NOT match 'todo'"
        )
        # Hyphenated forms must NOT match (underscore is canonical)
        assert not pat.search("# il-ex-1-exempt: focus-probe"), (
            "regex must NOT match hyphenated 'focus-probe'"
        )
        assert not pat.search("# il-ex-1-exempt: intentional-fire-and-forget"), (
            "regex must NOT match hyphenated 'intentional-fire-and-forget'"
        )
