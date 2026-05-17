"""Tests for App/Services lifecycle and dead-code cleanup (spec 2026-05-16).

Covers A-1 through A-8: browse anchor ownership, dead emoji branch, feedback
lifecycle, narrow exception clauses, workspace service, lifecycle hooks wiring,
feedback app injection, and shim retirement.
"""
from __future__ import annotations

import inspect
import pathlib
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# TestA1_BrowseAnchorOwner
# ---------------------------------------------------------------------------

class TestA1_BrowseAnchorOwner:
    """A-1: HermesApp must NOT declare _browse_anchors/_browse_cursor; BrowseService owns them."""

    def test_hermes_app_no_browse_anchor_attrs(self) -> None:
        """_browse_anchors and _browse_cursor must NOT be initialised in HermesApp.__init__."""
        src = pathlib.Path(__file__).parents[2] / "hermes_cli" / "tui" / "app.py"
        text = src.read_text()
        # Neither attribute should be assigned at the self._ level in __init__
        init_src = _extract_method_source(text, "__init__")
        assert "self._browse_anchors" not in init_src, (
            "HermesApp.__init__ still declares self._browse_anchors — should be BrowseService-only"
        )
        assert "self._browse_cursor" not in init_src, (
            "HermesApp.__init__ still declares self._browse_cursor — should be BrowseService-only"
        )

    def test_browse_service_has_reset_for_session_resume(self) -> None:
        """BrowseService.reset_for_session_resume() must reset _browse_anchors and _browse_cursor."""
        from hermes_cli.tui.services.browse import BrowseService

        app = MagicMock()
        svc = BrowseService.__new__(BrowseService)
        svc.app = app
        svc._browse_anchors = [object()]  # pre-populate with stale data
        svc._browse_cursor = 5

        svc.reset_for_session_resume()

        assert svc._browse_anchors == []
        assert svc._browse_cursor == 0


# ---------------------------------------------------------------------------
# TestA2_ResolveUserEmoji
# ---------------------------------------------------------------------------

class TestA2_ResolveUserEmoji:
    """A-2: Dead branch after early return in _resolve_user_emoji must be deleted."""

    def test_resolve_user_emoji_no_dead_imports(self) -> None:
        """_resolve_user_emoji body must not contain unreachable import statements."""
        src = pathlib.Path(__file__).parents[2] / "hermes_cli" / "tui" / "app.py"
        text = src.read_text()
        method_src = _extract_method_source(text, "_resolve_user_emoji")
        # The early return is the last statement — no import lines should follow
        lines_after_return = _lines_after_return(method_src)
        import_lines = [l for l in lines_after_return if l.strip().startswith("from ") or l.strip().startswith("import ")]
        assert import_lines == [], (
            f"_resolve_user_emoji has unreachable import lines after 'return': {import_lines}"
        )


# ---------------------------------------------------------------------------
# TestA3_FeedbackLifecycle
# ---------------------------------------------------------------------------

class TestA3_FeedbackLifecycle:
    """A-3: FeedbackService must expose exactly one of {shutdown, teardown}."""

    def test_feedback_service_has_one_lifecycle_method(self) -> None:
        from hermes_cli.tui.services.feedback import FeedbackService

        has_shutdown = "shutdown" in FeedbackService.__dict__
        has_teardown = "teardown" in FeedbackService.__dict__

        # Exactly one must be defined (teardown was the redundant alias; deleted in A-3)
        assert has_shutdown, "FeedbackService must define shutdown()"
        assert not has_teardown, (
            "FeedbackService.teardown() is a dead alias for shutdown() — must be deleted (A-3)"
        )


# ---------------------------------------------------------------------------
# TestA4_KeysNarrowExcept
# ---------------------------------------------------------------------------

class TestA4_KeysNarrowExcept:
    """A-4: KeyDispatchService must not use the broad (NoMatches, Exception) tuple."""

    def test_keys_service_narrow_exception(self) -> None:
        from hermes_cli.tui.services.keys import KeyDispatchService

        src = inspect.getsource(KeyDispatchService)
        assert "(NoMatches, Exception)" not in src, (
            "KeyDispatchService still uses 'except (NoMatches, Exception)' — must be narrowed to 'except NoMatches'"
        )


# ---------------------------------------------------------------------------
# TestA5_WorkspaceService
# ---------------------------------------------------------------------------

class TestA5_WorkspaceService:
    """A-5: WorkspaceService exists and provides the expected forwarder surface."""

    def test_workspace_service_exists(self) -> None:
        """WorkspaceService must be importable from services.workspace."""
        from hermes_cli.tui.services.workspace import WorkspaceService  # noqa: F401

    def test_workspace_service_has_expected_methods(self) -> None:
        """WorkspaceService must expose the documented forwarding methods."""
        from hermes_cli.tui.services.workspace import WorkspaceService

        expected = {"init_tracker", "run_git_poll", "analyze_complexity",
                    "sync_polling_state", "refresh_overlay"}
        missing = expected - set(dir(WorkspaceService))
        assert not missing, f"WorkspaceService missing methods: {missing}"

    def test_app_workspace_methods_raise_not_implemented(self) -> None:
        """WorkspaceService forwarders must raise NotImplementedError (WS-2b: deprecated shim).

        After the WS-1/WS-2 migration the shim methods no longer forward to app —
        they raise loudly so accidental callers are caught immediately.
        """
        from hermes_cli.tui.services.workspace import WorkspaceService

        app = MagicMock()
        svc = WorkspaceService(app)

        with pytest.raises(NotImplementedError):
            svc.init_tracker()

        with pytest.raises(NotImplementedError):
            svc.sync_polling_state()

        with pytest.raises(NotImplementedError):
            svc.refresh_overlay()


# ---------------------------------------------------------------------------
# TestA6_HooksViaServices
# ---------------------------------------------------------------------------

class TestA6_HooksViaServices:
    """A-6: Each service registers its own lifecycle hooks via wire_hooks()."""

    def test_lifecycle_hooks_wired_via_service(self) -> None:
        """Services with wire_hooks() must register at least one hook when called."""
        from hermes_cli.tui.services.io import IOService
        from hermes_cli.tui.services.tools import ToolRenderingService
        from hermes_cli.tui.services.sessions import SessionsService
        from hermes_cli.tui.services.lifecycle_hooks import LifecycleService
        from hermes_cli.tui.services.feedback import FeedbackService

        services_with_hooks = [IOService, ToolRenderingService, SessionsService, LifecycleService]
        for svc_cls in services_with_hooks:
            assert hasattr(svc_cls, "wire_hooks"), (
                f"{svc_cls.__name__} must define wire_hooks() for A-6"
            )

        # FeedbackService also gets wire_hooks
        assert hasattr(FeedbackService, "wire_hooks"), (
            "FeedbackService must define wire_hooks() for A-6"
        )

    def test_app_has_no_inline_hook_registrations(self) -> None:
        """_register_lifecycle_hooks must be ≤ 15 lines (A-6: loop-based wiring)."""
        from hermes_cli.tui.app import HermesApp

        src = inspect.getsource(HermesApp._register_lifecycle_hooks)
        lines = [l for l in src.splitlines() if l.strip() and not l.strip().startswith("#")]
        assert len(lines) <= 15, (
            f"_register_lifecycle_hooks is {len(lines)} non-comment lines — expected ≤15 after A-6 refactor"
        )


# ---------------------------------------------------------------------------
# TestA7_FeedbackAppInjection
# ---------------------------------------------------------------------------

class TestA7_FeedbackAppInjection:
    """A-7: FeedbackService.__init__ must accept and store an app parameter."""

    def test_feedback_service_app_injected(self) -> None:
        from hermes_cli.tui.services.feedback import FeedbackService

        class _FakeScheduler:
            def set_timer(self, delay, callback):
                return MagicMock()

        mock_app = MagicMock()
        svc = FeedbackService(_FakeScheduler(), app=mock_app)

        assert svc.app is mock_app, (
            "FeedbackService.app must store the injected app reference"
        )


# ---------------------------------------------------------------------------
# TestA8_NoCompatShims
# ---------------------------------------------------------------------------

class TestA8_NoCompatShims:
    """A-8: Retired compat shim files must no longer exist."""

    def test_no_underscore_shim_files(self) -> None:
        tui_root = pathlib.Path(__file__).parents[2] / "hermes_cli" / "tui"

        for fname in ("_env.py", "_app_utils.py", "_app_constants.py"):
            path = tui_root / fname
            assert not path.exists(), (
                f"{fname} still exists — compat shim must be deleted (A-8)"
            )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _extract_method_source(class_source: str, method_name: str) -> str:
    """Extract the source lines of a method from a class source file text.

    Returns the raw text from 'def <method_name>' through the next 'def ' at
    the same or lower indent level (not included). Raises AssertionError if not found.
    """
    lines = class_source.splitlines()
    start = None
    indent = None
    result: list[str] = []

    for i, line in enumerate(lines):
        stripped = line.lstrip()
        if start is None:
            if stripped.startswith(f"def {method_name}("):
                start = i
                indent = len(line) - len(stripped)
                result.append(line)
        else:
            current_indent = len(line) - len(line.lstrip()) if line.strip() else indent + 1
            if line.strip() and current_indent <= indent and stripped.startswith("def "):
                break
            result.append(line)

    assert start is not None, f"Method {method_name!r} not found in source"
    return "\n".join(result)


def _lines_after_return(method_src: str) -> list[str]:
    """Return lines that appear after the first bare 'return' statement in a method."""
    lines = method_src.splitlines()
    found = False
    after: list[str] = []
    for line in lines:
        if found:
            after.append(line)
        elif line.strip() == "return":
            found = True
    return after
