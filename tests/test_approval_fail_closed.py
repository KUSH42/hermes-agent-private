"""Tests for APV-B: fail-closed approval callbacks.

Verifies that _write_approval_callback and _approval_callback return "deny"
(not "allow") on any unexpected exception in the approval pipeline.
"""
import inspect
import logging
import os
import re
import threading
from unittest.mock import MagicMock, patch

import cli as cli_module
from cli import HermesCLI


def _make_cli_stub():
    """Minimal HermesCLI stub sufficient for approval callback tests."""
    cli = HermesCLI.__new__(HermesCLI)
    cli._approval_state = None
    cli._approval_deadline = 0
    cli._approval_lock = threading.Lock()
    cli._write_session_allowlist = set()
    cli._invalidate = MagicMock()
    return cli


def _make_tui_stub():
    """Minimal TUI stub with call_from_thread and _flash_hint."""
    tui = MagicMock()
    tui.call_from_thread = MagicMock()
    tui._flash_hint = MagicMock()
    return tui


# ---------------------------------------------------------------------------
# APV-B-1: setattr failure must return "deny"
# ---------------------------------------------------------------------------

class TestApvB1SetattrFailure:
    """setattr failure inside _write_approval_callback must return deny, not allow."""

    def test_apv_b_1_setattr_exception_returns_deny(self):
        """call_from_thread raises → _write_approval_callback returns "deny"."""
        cli = _make_cli_stub()
        tui = _make_tui_stub()
        # First call (setattr approval_state) raises; second call (_flash_hint) succeeds.
        tui.call_from_thread.side_effect = [RuntimeError("boom"), None]

        with patch.object(cli_module, "_hermes_app", tui), \
             patch.object(cli_module, "_compute_write_diff", return_value=""), \
             patch("os.getenv", return_value=None), \
             patch.object(cli_module, "CLI_CONFIG", {}):
            result = cli._write_approval_callback("foo.txt", "content")

        assert result == "deny", f"Expected 'deny', got {result!r}"

    def test_apv_b_1_setattr_exception_logs_warning(self, caplog):
        """call_from_thread raises → warning log mentions path and 'DENY'."""
        cli = _make_cli_stub()
        tui = _make_tui_stub()
        tui.call_from_thread.side_effect = [RuntimeError("boom"), None]

        with caplog.at_level(logging.WARNING, logger="hermes_cli.write_approval"), \
             patch.object(cli_module, "_hermes_app", tui), \
             patch.object(cli_module, "_compute_write_diff", return_value=""), \
             patch("os.getenv", return_value=None), \
             patch.object(cli_module, "CLI_CONFIG", {}):
            cli._write_approval_callback("/some/path/bar.txt", "content")

        messages = " ".join(r.message for r in caplog.records)
        assert "bar.txt" in messages or "/some/path/bar.txt" in messages, (
            f"Expected path in log, got: {messages!r}"
        )
        assert "DENY" in messages, f"Expected 'DENY' in log, got: {messages!r}"

    def test_apv_b_1_command_setattr_exception_returns_deny(self):
        """call_from_thread raises in _approval_callback → returns "deny"."""
        cli = _make_cli_stub()
        tui = _make_tui_stub()
        tui.call_from_thread.side_effect = RuntimeError("setattr exploded")

        with patch.object(cli_module, "_hermes_app", tui), \
             patch.object(cli_module, "CLI_CONFIG", {}):
            result = cli._approval_callback("rm -rf /tmp/x", "Delete temp files")

        assert result == "deny", f"Expected 'deny', got {result!r}"


# ---------------------------------------------------------------------------
# APV-B-2: tui is None — deny by default, opt-in allow
# ---------------------------------------------------------------------------

class TestApvB2HeadlessDeny:
    """When tui is None (headless), callbacks must deny unless opt-in flag set."""

    def test_apv_b_2_headless_no_flag_denies(self, caplog):
        """tui=None + no env var → returns "deny" + warning logged."""
        cli = _make_cli_stub()

        env = {"HERMES_YOLO_MODE": None, "HERMES_HEADLESS_AUTO_APPROVE": None}

        def _fake_getenv(key, default=None):
            return env.get(key, default)

        with caplog.at_level(logging.WARNING, logger="cli"), \
             patch.object(cli_module, "_hermes_app", None), \
             patch("os.getenv", side_effect=_fake_getenv), \
             patch.object(cli_module, "CLI_CONFIG", {}):
            result = cli._write_approval_callback("secret.txt", "data")

        assert result == "deny", f"Expected 'deny', got {result!r}"
        warning_messages = " ".join(r.message for r in caplog.records if r.levelno >= logging.WARNING)
        assert warning_messages, "Expected at least one warning log for headless deny"

    def test_apv_b_2_headless_with_flag_allows(self):
        """tui=None + HERMES_HEADLESS_AUTO_APPROVE=1 → returns "allow"."""
        cli = _make_cli_stub()

        def _fake_getenv(key, default=None):
            if key == "HERMES_HEADLESS_AUTO_APPROVE":
                return "1"
            return None

        with patch.object(cli_module, "_hermes_app", None), \
             patch("os.getenv", side_effect=_fake_getenv), \
             patch.object(cli_module, "CLI_CONFIG", {}):
            result = cli._write_approval_callback("file.txt", "data")

        assert result == "allow", f"Expected 'allow', got {result!r}"


# ---------------------------------------------------------------------------
# APV-B-3: HERMES_YOLO_MODE must log
# ---------------------------------------------------------------------------

class TestApvB3YoloLogging:
    """HERMES_YOLO_MODE allows, but must leave a log warning."""

    def test_apv_b_3_yolo_mode_logs(self, caplog):
        """HERMES_YOLO_MODE=1 → allow returned + warning logged with path."""
        cli = _make_cli_stub()
        tui = _make_tui_stub()

        def _fake_getenv(key, default=None):
            if key == "HERMES_YOLO_MODE":
                return "1"
            return None

        with caplog.at_level(logging.WARNING), \
             patch.object(cli_module, "_hermes_app", tui), \
             patch("os.getenv", side_effect=_fake_getenv), \
             patch.object(cli_module, "CLI_CONFIG", {}):
            result = cli._write_approval_callback("/home/user/file.py", "data")

        assert result == "allow", f"Expected 'allow', got {result!r}"
        warning_messages = " ".join(
            r.message for r in caplog.records if r.levelno >= logging.WARNING
        )
        assert "file.py" in warning_messages or "/home/user/file.py" in warning_messages, (
            f"Expected path in yolo warning log, got: {warning_messages!r}"
        )


# ---------------------------------------------------------------------------
# APV-B-4: every return "allow" must have # apv-b: annotation
# ---------------------------------------------------------------------------

class TestApvB4NoSilentAllow:
    """Every return "allow" inside the two approval functions must have # apv-b:."""

    def _extract_function_source(self, func_name: str) -> str:
        """Return the source lines of a named method from HermesCLI."""
        source_lines, _ = inspect.getsourcelines(getattr(HermesCLI, func_name))
        return "".join(source_lines)

    def test_apv_b_4_no_silent_allow_paths_remain(self):
        """Every 'return \"allow\"' inside the two approval functions has # apv-b:."""
        write_src = self._extract_function_source("_write_approval_callback")
        command_src = self._extract_function_source("_approval_callback")

        violations = []
        for func_name, src in [
            ("_write_approval_callback", write_src),
            ("_approval_callback", command_src),
        ]:
            for lineno, line in enumerate(src.splitlines(), start=1):
                stripped = line.strip()
                if stripped.startswith("return") and '"allow"' in stripped:
                    if "# apv-b:" not in line:
                        violations.append(f"{func_name}:{lineno}: {stripped!r}")

        assert not violations, (
            "Found return \"allow\" without # apv-b: annotation:\n"
            + "\n".join(violations)
        )


# ---------------------------------------------------------------------------
# APV-B-5: fail-closed denial surfaces to user via _flash_hint
# ---------------------------------------------------------------------------

class TestApvB5FlashHint:
    """On setattr failure, _flash_hint is called with a deny message."""

    def test_apv_b_5_flash_hint_on_setattr_failure(self):
        """setattr raises → call_from_thread(_flash_hint, ...) is called."""
        cli = _make_cli_stub()
        tui = _make_tui_stub()

        calls = []

        def _fake_call_from_thread(fn, *args, **kwargs):
            calls.append((fn, args, kwargs))
            # First call is setattr(approval_state) — raise to trigger fail-closed
            if fn is setattr:
                raise RuntimeError("setattr boom")

        tui.call_from_thread.side_effect = _fake_call_from_thread

        with patch.object(cli_module, "_hermes_app", tui), \
             patch.object(cli_module, "_compute_write_diff", return_value=""), \
             patch("os.getenv", return_value=None), \
             patch.object(cli_module, "CLI_CONFIG", {}):
            result = cli._write_approval_callback("important.txt", "content")

        assert result == "deny"
        # The second call_from_thread should target _flash_hint
        flash_calls = [c for c in calls if c[0] is tui._flash_hint]
        assert flash_calls, (
            f"Expected call_from_thread(tui._flash_hint, ...) but calls were: {calls!r}"
        )

    def test_apv_b_5_flash_hint_failure_is_swallowed_with_log(self, caplog):
        """_flash_hint raises → still returns deny; debug logged."""
        cli = _make_cli_stub()
        tui = _make_tui_stub()

        def _fake_call_from_thread(fn, *args, **kwargs):
            if fn is setattr:
                raise RuntimeError("setattr boom")
            if fn is tui._flash_hint:
                raise RuntimeError("flash_hint boom")

        tui.call_from_thread.side_effect = _fake_call_from_thread

        with caplog.at_level(logging.DEBUG, logger="hermes_cli.write_approval"), \
             patch.object(cli_module, "_hermes_app", tui), \
             patch.object(cli_module, "_compute_write_diff", return_value=""), \
             patch("os.getenv", return_value=None), \
             patch.object(cli_module, "CLI_CONFIG", {}):
            result = cli._write_approval_callback("x.txt", "content")

        assert result == "deny", f"Expected 'deny', got {result!r}"
        debug_messages = " ".join(
            r.message for r in caplog.records if r.levelno == logging.DEBUG
        )
        assert debug_messages, "Expected debug log when flash_hint fails"

    def test_apv_b_5_flash_message_format(self):
        """Flash message contains 'denied' and 'log'."""
        cli = _make_cli_stub()
        tui = _make_tui_stub()

        captured_msg = []

        def _fake_call_from_thread(fn, *args, **kwargs):
            if fn is setattr:
                raise RuntimeError("boom")
            if fn is tui._flash_hint:
                captured_msg.append(args[0] if args else "")

        tui.call_from_thread.side_effect = _fake_call_from_thread

        with patch.object(cli_module, "_hermes_app", tui), \
             patch.object(cli_module, "_compute_write_diff", return_value=""), \
             patch("os.getenv", return_value=None), \
             patch.object(cli_module, "CLI_CONFIG", {}):
            cli._write_approval_callback("z.txt", "content")

        assert captured_msg, "Expected _flash_hint to be called with a message"
        msg = captured_msg[0]
        assert "denied" in msg.lower(), f"Expected 'denied' in flash message: {msg!r}"
        assert "log" in msg.lower(), f"Expected 'log' in flash message: {msg!r}"
