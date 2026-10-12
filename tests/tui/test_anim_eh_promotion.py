"""Animation EH promotion tests — ANIM-M2, ANIM-M3, ANIM-M5, ANIM-M6.

Spec: /home/xush/.hermes/2026-05-12-animation-eh-promotion-spec.md
"""
from __future__ import annotations

import ast
import inspect
import logging
import textwrap
import threading
from unittest.mock import MagicMock, patch

import pytest


# ── ANIM-M2 — TTEWidget swallows at debug ─────────────────────────────────────

class TestTTEWidgetSeverity:

    def _get_run_animation_source(self):
        from hermes_cli.tui.widgets.tte_widget import TTEWidget
        raw = inspect.getsource(TTEWidget._run_animation)
        return textwrap.dedent(raw)

    def test_tte_widget_run_animation_crash_logs_warning(self):
        """The except block for animation errors must call _log.warning, not _log.debug."""
        src = self._get_run_animation_source()
        tree = ast.parse(src)

        debug_animation_error_calls = []
        warning_animation_error_calls = []

        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                if not isinstance(func, ast.Attribute):
                    continue
                msg_args = [
                    a.value for a in node.args
                    if isinstance(a, ast.Constant) and "animation error" in str(a.value).lower()
                ]
                if func.attr == "debug" and msg_args:
                    debug_animation_error_calls.extend(msg_args)
                if func.attr == "warning" and msg_args:
                    warning_animation_error_calls.extend(msg_args)

        assert debug_animation_error_calls == [], \
            f"Found debug() call for 'animation error' — must be warning: {debug_animation_error_calls}"
        assert len(warning_animation_error_calls) == 1, \
            f"Expected 1 warning() call for 'animation error'; got: {warning_animation_error_calls}"

    def test_tte_widget_done_event_still_set_on_crash(self):
        """_run_animation must have a finally block that calls done_event.set()."""
        src = self._get_run_animation_source()
        tree = ast.parse(src)

        finally_nodes = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Try) and node.finalbody:
                finally_nodes.append(node.finalbody)

        assert finally_nodes, "No finally block found in _run_animation"

        set_calls_found = False
        for body in finally_nodes:
            for stmt in body:
                for sub in ast.walk(stmt):
                    if isinstance(sub, ast.Call):
                        func = sub.func
                        if isinstance(func, ast.Attribute) and func.attr == "set":
                            set_calls_found = True

        assert set_calls_found, \
            "finally block in _run_animation must contain a .set() call (done_event.set())"


# ── ANIM-M3 — tte_runner skin/gradient severity ───────────────────────────────

class TestTteRunnerSkinSeverity:

    def _parse_function(self, fn):
        raw = inspect.getsource(fn)
        return ast.parse(textwrap.dedent(raw))

    def _find_log_calls(self, tree, attr, keyword):
        """Return messages of _log.<attr>(...) calls whose first arg contains keyword."""
        results = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                if not isinstance(func, ast.Attribute):
                    continue
                if func.attr != attr:
                    continue
                for arg in node.args:
                    if isinstance(arg, ast.Constant) and keyword in str(arg.value).lower():
                        results.append(arg.value)
        return results

    def test_iter_frames_gradient_apply_failure_logs_warning(self):
        """iter_frames: skin/gradient except must use warning, not debug."""
        import hermes_cli.tui.tte_runner as _mod
        tree = self._parse_function(_mod.iter_frames)

        debug_calls = self._find_log_calls(tree, "debug", "skin")
        warning_calls = self._find_log_calls(tree, "warning", "skin")

        assert debug_calls == [], \
            f"iter_frames must not call _log.debug for skin failure; found: {debug_calls}"
        assert warning_calls, \
            "iter_frames must call _log.warning for skin/gradient failure"

    def test_run_effect_skin_apply_failure_logs_warning(self):
        """run_effect: skin/gradient except must use warning, not debug."""
        import hermes_cli.tui.tte_runner as _mod
        tree = self._parse_function(_mod.run_effect)

        debug_skin_calls = self._find_log_calls(tree, "debug", "skin")
        warning_skin_calls = self._find_log_calls(tree, "warning", "skin")

        assert debug_skin_calls == [], \
            f"run_effect must not call _log.debug for skin failure; found: {debug_skin_calls}"
        assert warning_skin_calls, \
            "run_effect must call _log.warning for skin/gradient failure"


# ── ANIM-M5 — banner daemon thread leaves _refresh_started set on crash ────────

class TestBannerCacheCrashReset:

    def _clear_flag(self):
        from hermes_cli.tui import _banner_data_cache as _mod
        _mod._refresh_started.clear()

    def test_do_refresh_resets_flag_on_crash(self):
        """If save_banner_data raises, _refresh_started must be cleared afterward."""
        from hermes_cli.tui import _banner_data_cache as _mod

        _mod._refresh_started.set()
        assert _mod._refresh_started.is_set()

        with patch.dict("sys.modules", {
            "model_tools": MagicMock(check_tool_availability=MagicMock(return_value=(None, []))),
            "tools.mcp_tool": MagicMock(get_mcp_status=MagicMock(return_value=[])),
            "hermes_cli.banner": MagicMock(get_available_skills=MagicMock(return_value={})),
        }), patch.object(_mod, "save_banner_data", side_effect=OSError("disk full")):
            _mod._do_refresh()

        assert not _mod._refresh_started.is_set(), \
            "_refresh_started must be cleared after save_banner_data crash"

    def test_do_refresh_keeps_flag_on_success(self):
        """If save_banner_data succeeds, _refresh_started must remain set."""
        from hermes_cli.tui import _banner_data_cache as _mod

        _mod._refresh_started.set()

        with patch.dict("sys.modules", {
            "model_tools": MagicMock(check_tool_availability=MagicMock(return_value=(None, []))),
            "tools.mcp_tool": MagicMock(get_mcp_status=MagicMock(return_value=[])),
            "hermes_cli.banner": MagicMock(get_available_skills=MagicMock(return_value={})),
        }), \
             patch.object(_mod, "save_banner_data", return_value=None), \
             patch.object(_mod, "gc_banner_data_cache", return_value=None):
            _mod._do_refresh()

        assert _mod._refresh_started.is_set(), \
            "_refresh_started must remain set after successful _do_refresh"

    def test_schedule_refresh_after_crash_can_retry(self):
        """schedule_refresh must be re-entrant after a _do_refresh crash clears the flag."""
        from hermes_cli.tui import _banner_data_cache as _mod

        # Reset to clean state
        _mod._refresh_started.clear()

        call_count = {"n": 0}

        def _save_fail_first(*_a, **_kw):
            call_count["n"] += 1
            if call_count["n"] == 1:
                raise OSError("simulated crash")

        with patch.dict("sys.modules", {
            "model_tools": MagicMock(check_tool_availability=MagicMock(return_value=(None, []))),
            "tools.mcp_tool": MagicMock(get_mcp_status=MagicMock(return_value=[])),
            "hermes_cli.banner": MagicMock(get_available_skills=MagicMock(return_value={})),
        }), \
             patch.object(_mod, "save_banner_data", side_effect=_save_fail_first), \
             patch.object(_mod, "gc_banner_data_cache", return_value=None):

            # First schedule: sets event, spawns thread that crashes
            _mod.schedule_refresh()
            assert _mod._refresh_started.is_set(), "event should be set right after schedule_refresh"

            # Join the first thread
            for t in threading.enumerate():
                if t.name == "hermes-banner-data-refresh":
                    t.join(timeout=5)

            # After crash, flag must be cleared
            assert not _mod._refresh_started.is_set(), \
                "flag must be cleared after _do_refresh crash"

            # Second schedule must work (not a no-op)
            _mod.schedule_refresh()
            assert _mod._refresh_started.is_set(), \
                "second schedule_refresh must set the event"

            # Join the second thread — it should succeed (save_fail_first only fails once)
            for t in threading.enumerate():
                if t.name == "hermes-banner-data-refresh":
                    t.join(timeout=5)

        # Restore clean state for other tests
        _mod._refresh_started.clear()


# ── ANIM-M6 — CharacterPacer silent no-op when app is None ───────────────────

class TestCharacterPacerWarning:

    def test_character_pacer_no_app_logs_warning_once(self, caplog):
        """feed() with no app must warn exactly once regardless of call count."""
        from hermes_cli.tui.character_pacer import CharacterPacer

        revealed = []
        pacer = CharacterPacer(cps=20, on_reveal=revealed.append)

        with caplog.at_level(logging.WARNING, logger="hermes_cli.tui.character_pacer"):
            pacer.feed("a")
            pacer.feed("b")
            pacer.feed("c")

        warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warnings) == 1, \
            f"Expected exactly 1 warning, got {len(warnings)}: {[r.getMessage() for r in warnings]}"
        msg = warnings[0].getMessage().lower()
        assert "no app" in msg or "pacing disabled" in msg, \
            f"Warning message unexpected: {warnings[0].getMessage()!r}"

    def test_character_pacer_no_app_still_buffers(self):
        """Buffer must accumulate and flush() must drain it even when app is None."""
        from hermes_cli.tui.character_pacer import CharacterPacer

        flushed = []
        pacer = CharacterPacer(cps=20, on_reveal=flushed.append)

        pacer.feed("x")
        pacer.feed("x")
        pacer.feed("x")

        assert len(pacer._buf) == 3, f"Expected 3 chars in buffer, got {len(pacer._buf)}"

        pacer.flush()
        assert len(pacer._buf) == 0, "Buffer must be empty after flush()"
        assert "".join(flushed) == "xxx", f"Flushed content mismatch: {flushed}"
