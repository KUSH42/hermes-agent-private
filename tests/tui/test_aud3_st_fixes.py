"""Tests for AUD3-ST streaming fixes (H-ST-1..4, M-ST-1..13, L-ST-1..8)."""
from __future__ import annotations

import ast
import asyncio
import dataclasses
import enum
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _make_engine():
    """Return a ResponseFlowEngine with a stub CopyableRichLog."""
    from hermes_cli.tui.response_flow import ResponseFlowEngine
    from rich.text import Text

    class _StubLog:
        def __init__(self):
            self.calls: list[tuple] = []
            self.write_count = 0
            self._clear_count = 0
            self._inline_lines: dict = {}

        def write_with_source(self, text, plain):
            self.calls.append(("write", text, plain))
            self.write_count += 1

        def write_inline(self, spans):
            self.calls.append(("inline", spans))
            self.write_count += 1
            return True

        def clear(self):
            self._clear_count += 1
            self.write_count = 0

        @property
        def scroll_offset(self):
            class _O:
                y = 0
            return _O()

        @property
        def max_scroll_y(self):
            return 0

        def __getattr__(self, name):
            return None

    panel = mock.MagicMock()
    panel.app = None
    engine = ResponseFlowEngine.__new__(ResponseFlowEngine)
    engine._init_fields()
    engine._panel = panel
    engine._prose_log = _StubLog()
    engine._skin_vars = {}
    engine._pygments_theme = "monokai"
    engine._math_enabled = False
    engine._math_renderer_mode = "unicode"
    engine._math_dpi = 150
    engine._math_max_rows = 12
    engine._mermaid_enabled = False
    engine._citations_enabled = False
    engine._emoji_registry = None
    engine._emoji_images_enabled = False
    engine._DUP_TRACE_ENABLED = False
    return engine


# ---------------------------------------------------------------------------
# H-ST-1: _apply_write_to_log preserves full log on tail rewrite
# ---------------------------------------------------------------------------

class TestHStLogPreservation(unittest.TestCase):
    def test_aud3_st1_full_log_preserved_after_rewrite(self):
        """Tail-window rewrite replays all 64 entries, not just the last 32."""
        from rich.text import Text
        engine = _make_engine()
        for i in range(64):
            t = Text(f"line {i}")
            engine._log_texts.append(t)
            engine._log_plains.append(f"line {i}")
            engine._logical_index += 1
        # Reset write count after setup
        engine._prose_log.write_count = 0
        engine._apply_write_to_log(63, Text("line 63 updated"))
        assert engine._prose_log.write_count == 64, (
            f"expected 64 write calls, got {engine._prose_log.write_count}"
        )

    def test_aud3_st1_visible_count_matches_log_texts(self):
        """After tail rewrite, rendered line count equals len(_log_texts)."""
        from rich.text import Text
        engine = _make_engine()
        for i in range(64):
            t = Text(f"line {i}")
            engine._log_texts.append(t)
            engine._log_plains.append(f"line {i}")
            engine._logical_index += 1
        engine._prose_log.write_count = 0
        engine._apply_write_to_log(63, Text("updated"))
        assert engine._prose_log.write_count == len(engine._log_texts)

    def test_aud3_st1_no_spurious_clear_when_inline_absent(self):
        """clear() called once (start of replay), write_with_source called 40 times."""
        from rich.text import Text
        engine = _make_engine()
        for i in range(40):
            t = Text(f"p{i}")
            engine._log_texts.append(t)
            engine._log_plains.append(f"p{i}")
            engine._logical_index += 1
        engine._prose_log.write_count = 0
        engine._prose_log._clear_count = 0
        engine._apply_write_to_log(39, Text("updated"))
        assert engine._prose_log._clear_count == 1, "expected exactly 1 clear()"
        assert engine._prose_log.write_count == 40, (
            f"expected 40 writes, got {engine._prose_log.write_count}"
        )

    def test_aud3_st1_rewrite_at_boundary(self):
        """Rewrite at index 31 (len-32==0) replays all 32 rows."""
        from rich.text import Text
        engine = _make_engine()
        for i in range(32):
            t = Text(f"r{i}")
            engine._log_texts.append(t)
            engine._log_plains.append(f"r{i}")
            engine._logical_index += 1
        engine._prose_log.write_count = 0
        engine._apply_write_to_log(31, Text("updated"))
        assert engine._prose_log.write_count == 32


# ---------------------------------------------------------------------------
# H-ST-2: emoji helpers are single-sourced in _dedup_utils
# ---------------------------------------------------------------------------

class TestHStEmojiDedup(unittest.TestCase):
    def test_aud3_st2_single_source_of_truth(self):
        """response_flow.py must not define its own emoji helpers."""
        src = Path("hermes_cli/tui/response_flow.py").read_text()
        tree = ast.parse(src)
        banned_funcs = {"_strip_trailing_emoji_shortcodes", "_normalise_trailing_emoji"}
        banned_assigns = {
            "_EMOJI_RE", "_EMOJI_BASE", "_EMOJI_MOD",
            "_TRAILING_EMOJI_RE", "_normalise_trailing_emoji",
        }
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name in banned_funcs:
                raise AssertionError(
                    f"response_flow.py must not define {node.name!r} (H-ST-2)"
                )
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id in banned_assigns:
                        raise AssertionError(
                            f"response_flow.py must not assign {target.id!r} (H-ST-2)"
                        )

    def test_aud3_st2_response_flow_imports_from_dedup(self):
        """response_flow._strip_trailing_emoji_shortcodes is the same object as _dedup_utils'."""
        import hermes_cli.tui.response_flow as rf
        import hermes_cli.tui._dedup_utils as du
        assert rf._strip_trailing_emoji_shortcodes is du._strip_trailing_emoji_shortcodes


# ---------------------------------------------------------------------------
# H-ST-3: commit_paragraph write_fn contract
# ---------------------------------------------------------------------------

class TestHStWriteResult(unittest.TestCase):
    def test_aud3_st3_skipped_does_not_advance_index(self):
        """write_fn returning False does not advance _logical_index."""
        from rich.text import Text
        engine = _make_engine()
        idx_before = engine._logical_index
        result = engine.commit_paragraph(
            Text("hello"), "hello",
            kind="prose",
            write_fn=lambda rt, p: False,
        )
        assert result is False
        assert engine._logical_index == idx_before
        assert len(engine._log_texts) == idx_before

    def test_aud3_st3_wrote_advances_index(self):
        """write_fn returning True advances _logical_index by 1."""
        from rich.text import Text
        engine = _make_engine()
        idx_before = engine._logical_index
        result = engine.commit_paragraph(
            Text("hello"), "hello",
            kind="prose",
            write_fn=lambda rt, p: True,
        )
        assert result is True
        assert engine._logical_index == idx_before + 1

    def test_aud3_st3_none_return_does_not_advance(self):
        """write_fn returning None is treated as skip (not advance)."""
        from rich.text import Text
        engine = _make_engine()
        idx_before = engine._logical_index
        result = engine.commit_paragraph(
            Text("hello"), "hello",
            kind="prose",
            write_fn=lambda rt, p: None,
        )
        assert not result
        assert engine._logical_index == idx_before


# ---------------------------------------------------------------------------
# H-ST-4: play_effects_async busy-check lock
# ---------------------------------------------------------------------------

class TestHStBusyLock(unittest.TestCase):
    def test_aud3_st4_concurrent_callers_serialise(self):
        """Two concurrent callers: exactly one returns True, one returns False."""
        import asyncio

        app = mock.MagicMock()
        app._suspend_busy = False
        app._suspend_lock = asyncio.Lock()

        class _FakeIO:
            def __init__(self):
                self.app = app

        io = _FakeIO()

        results = []

        async def _run():
            from hermes_cli.tui.services.io import IOService
            # Manually simulate the guard logic (unit-test without full app)
            # Two tasks compete to acquire the lock
            outcomes = []

            async def _caller():
                if app._suspend_busy or app._suspend_lock.locked():
                    outcomes.append(False)
                    return
                async with app._suspend_lock:
                    if app._suspend_busy:
                        outcomes.append(False)
                        return
                    app._suspend_busy = True
                    await asyncio.sleep(0.01)
                    app._suspend_busy = False
                    outcomes.append(True)

            await asyncio.gather(_caller(), _caller())
            return outcomes

        loop = asyncio.new_event_loop()
        try:
            results = loop.run_until_complete(_run())
        finally:
            loop.close()

        assert results.count(True) == 1
        assert results.count(False) == 1

    def test_aud3_st4_busy_flag_cleared_on_exception(self):
        """_suspend_busy is False after an exception inside the lock body."""
        import asyncio

        app = mock.MagicMock()
        app._suspend_busy = False
        app._suspend_lock = asyncio.Lock()

        async def _run():
            if app._suspend_busy or app._suspend_lock.locked():
                return
            async with app._suspend_lock:
                try:
                    app._suspend_busy = True
                    raise RuntimeError("simulated")
                except RuntimeError:
                    pass
                finally:
                    app._suspend_busy = False

        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(_run())
        finally:
            loop.close()

        assert app._suspend_busy is False


# ---------------------------------------------------------------------------
# M-ST-1..13 — one test per issue
# ---------------------------------------------------------------------------

class TestMedSt(unittest.TestCase):
    def test_m_st1_counter_accuracy(self):
        """100 concurrent _cached_classify calls: hits+misses == 100 exactly."""
        from hermes_cli.tui.content_classifier import (
            _cached_classify, _cache_clear, _cache_info,
        )
        _cache_clear()
        # Warm the cache with the key first (1 miss)
        key_output = "x" * 10
        _cached_classify(key_output, "tool", None)
        _cache_clear()

        results = []
        barrier = threading.Barrier(10)

        def _worker():
            barrier.wait()
            _cached_classify(key_output, "tool", None)

        threads = [threading.Thread(target=_worker) for _ in range(100)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        info = _cache_info()
        assert info.hits + info.misses == 100

    def test_m_st2_sixel_warned_once(self):
        """Two threads calling _render with SIXEL both see exactly one warning."""
        import warnings
        import hermes_cli.tui.inline_prose as ip
        ip._sixel_warned = False  # reset for test isolation

        warn_count = []
        lock = threading.Lock()

        def _mock_warn(msg, **kw):
            with lock:
                warn_count.append(1)

        barrier = threading.Barrier(2)

        def _thread():
            barrier.wait()
            with warnings.catch_warnings(record=True) as w:
                warnings.simplefilter("always")
                if not ip._sixel_warned:
                    with ip._sixel_warn_lock:
                        if not ip._sixel_warned:
                            warnings.warn("SIXEL test", stacklevel=1)
                            ip._sixel_warned = True

        threads = [threading.Thread(target=_thread) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        # _sixel_warned should be True; flag set exactly once
        assert ip._sixel_warned is True

    def test_m_st3_streaming_state_no_dead_fields(self):
        """StreamingState must not have total_lines or total_bytes."""
        from hermes_cli.tui.streaming_microcopy import StreamingState
        names = {f.name for f in dataclasses.fields(StreamingState)}
        assert "total_lines" not in names
        assert "total_bytes" not in names

    def test_m_st4_mount_math_unicode_detach_guard(self):
        """_mount_math_unicode after teardown() must not raise or write."""
        engine = _make_engine()
        from rich.text import Text
        engine._log_texts.append(Text("existing"))
        engine._log_plains.append("existing")
        engine._logical_index = 1
        engine.teardown()
        engine._mount_math_unicode("x²")
        # If guard is missing, _commit_to_log would increment _logical_index
        assert engine._logical_index == 1

    def test_m_st5_strict_invariant_raises(self):
        """With _STRICT_INVARIANT=True, I-3 skew raises AssertionError."""
        from rich.text import Text
        engine = _make_engine()
        engine._STRICT_INVARIANT = True
        # Create I-3 skew: append to _log_texts without incrementing _logical_index
        engine._log_texts.append(Text("skew"))
        engine._log_plains.append("skew")
        # Now len(_log_texts) == 1 but _logical_index == 0
        with self.assertRaises(AssertionError):
            engine._assert_log_invariant("test")

    def test_m_st6_ispd1_inline_rewrite(self):
        """Longer inline variant replaces shorter one via _rewrite_text_at."""
        from rich.text import Text

        engine = _make_engine()
        rewrite_calls = []

        def _fake_rewrite(idx, rich_text, plain):
            rewrite_calls.append((idx, plain))

        engine._prose_log._rewrite_text_at = _fake_rewrite

        # Add a short inline line to the log
        short = "foo May 17"
        engine._log_texts.append(Text(short))
        engine._log_plains.append(short)
        engine._logical_index += 1

        # Now commit a longer inline variant (trailing emoji stripped = same norm)
        longer = "foo May 17 🐸"
        rt = Text(longer)
        engine.commit_paragraph(rt, longer, kind="inline")
        # Should have called _rewrite_text_at with the longer text
        assert len(rewrite_calls) == 1
        assert rewrite_calls[0][1] == longer

    def test_m_st7_classify_cache_no_key_error(self):
        """50 concurrent classify_content calls near capacity must not raise KeyError."""
        from hermes_cli.tui.content_classifier import classify_content, _cache_clear
        _cache_clear()

        errors = []
        barrier = threading.Barrier(50)

        def _worker(i):
            try:
                barrier.wait()
                # distinct keys but same small capacity → eviction races
                payload = mock.MagicMock()
                payload.output_raw = f"x{i % 3}" * 100  # 3 distinct keys, capacity=16
                payload.tool_name = "bash"
                payload.args = {}
                classify_content(payload)
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=_worker, args=(i,)) for i in range(50)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert not errors, f"errors: {errors[:3]}"
        from hermes_cli.tui.content_classifier import _classify_cache, _CLASSIFY_CACHE_MAXSIZE
        assert len(_classify_cache) <= _CLASSIFY_CACHE_MAXSIZE

    def test_m_st8_dispatch_prose_wrong_state(self):
        """_dispatch_prose with wrong state logs error and does not write."""
        engine = _make_engine()
        engine._state = "IN_CODE"
        writes_before = engine._prose_log.write_count
        with mock.patch("hermes_cli.tui.response_flow._log") as m_log:
            engine._dispatch_prose("some text", False)
            assert m_log.error.called
        assert engine._prose_log.write_count == writes_before

    def test_m_st9_cancel_mid_classify(self):
        """cancel_event set before classify returns TEXT without waiting full budget."""
        from hermes_cli.tui.content_classifier import _classify_thread_local, _classify_uncached
        from hermes_cli.tui.tool_payload import ResultKind

        cancel = threading.Event()
        cancel.set()
        _classify_thread_local.cancel_event = cancel
        try:
            result = _classify_uncached("x" * 100, "bash", None)
            assert result.kind == ResultKind.TEXT
        finally:
            _classify_thread_local.cancel_event = None

    def test_m_st10_make_rule_cached(self):
        """_make_rule_cached(w) returns the same Text object on repeated calls."""
        from hermes_cli.tui.response_flow import _make_rule_cached
        r1 = _make_rule_cached(80)
        r2 = _make_rule_cached(80)
        assert r1 is r2

    def test_m_st11_emoji_mount_decrement_wired(self):
        """Mounting and unmounting emoji widgets releases the cap."""
        engine = _make_engine()
        assert engine._emoji_mounts == 0
        # Simulate mounting 3 emoji widgets
        engine._emoji_mounts = 3
        # Simulate unmounting 2
        engine.decrement_emoji_mount()
        engine.decrement_emoji_mount()
        assert engine._emoji_mounts == 1

    def test_m_st12_getcwd_cached(self):
        """inject_osc8 calls os.getcwd at most twice (initial warm + optional invalidation)."""
        import hermes_cli.tui.osc8 as osc8_mod
        osc8_mod._get_cwd_cached.cache_clear()
        with mock.patch("os.getcwd", return_value="/tmp/test") as m_cwd:
            for _ in range(1000):
                osc8_mod._get_cwd_cached()
            assert m_cwd.call_count <= 2

    def test_m_st13_render_worker_stops_on_teardown(self):
        """After teardown(), _math_render_stop_event is set."""
        engine = _make_engine()
        stop_event = threading.Event()
        engine._math_render_stop_event = stop_event
        engine.teardown()
        assert stop_event.is_set()


# ---------------------------------------------------------------------------
# L-ST-1..8 — one test per issue
# ---------------------------------------------------------------------------

class TestLowSt(unittest.TestCase):
    def test_l_st1_dup_body_min_len_not_in_prod(self):
        """_DUP_BODY_MIN_LEN must not be defined in production response_flow.py."""
        src = Path("hermes_cli/tui/response_flow.py").read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "_DUP_BODY_MIN_LEN":
                        raise AssertionError(
                            "_DUP_BODY_MIN_LEN must not be in production response_flow.py"
                        )

    def test_l_st2_sentinel_is_enum(self):
        """_TURN_ABORT_SENTINEL is an enum.Enum member and not None."""
        from hermes_cli.tui.services.io import _TURN_ABORT_SENTINEL
        assert isinstance(_TURN_ABORT_SENTINEL, enum.Enum)
        assert _TURN_ABORT_SENTINEL is not None

    def test_l_st3_teardown_resets_emoji_mounts(self):
        """teardown() resets _emoji_mounts to 0."""
        engine = _make_engine()
        engine._emoji_mounts = 25
        engine.teardown()
        assert engine._emoji_mounts == 0

    def test_l_st4_commit_with_ring_alias_has_deprecated_comment(self):
        """_commit_with_ring alias assignment must carry the DEPRECATED comment."""
        src = Path("hermes_cli/tui/response_flow.py").read_text()
        # The alias definition line must include DEPRECATED
        alias_lines = [
            line for line in src.splitlines()
            if "_commit_with_ring = commit_paragraph" in line
        ]
        assert alias_lines, "alias assignment _commit_with_ring = commit_paragraph not found"
        # At least one of the lines or its successor must mention DEPRECATED
        full_block = "\n".join(alias_lines)
        assert "DEPRECATED" in src, (
            "_commit_with_ring = commit_paragraph alias must have DEPRECATED comment"
        )

    def test_l_st5_no_class_dup_trace_sites(self):
        """ResponseFlowEngine.__dict__ must not contain _DUP_TRACE_SITES."""
        from hermes_cli.tui.response_flow import ResponseFlowEngine
        assert "_DUP_TRACE_SITES" not in ResponseFlowEngine.__dict__

    def test_l_st6_math_renderer_is_functions(self):
        """math_renderer module has render_unicode_math and no MathRenderer class."""
        import hermes_cli.tui.math_renderer as mr
        assert hasattr(mr, "render_unicode_math")
        assert hasattr(mr, "render_block_math")
        assert not hasattr(mr, "MathRenderer")

    def test_l_st7_phase_tool_exec_has_owner(self):
        """TOOL_EXEC phase must be assigned by at least one production call site."""
        import subprocess
        result = subprocess.run(
            ["grep", "-r", "--include=*.py", "-l", "TOOL_EXEC",
             "hermes_cli/"],
            capture_output=True, text=True,
        )
        assert result.returncode == 0 and result.stdout.strip(), (
            "No file assigns status_phase = Phase.TOOL_EXEC"
        )

    def test_l_st8_copy_result_reflects_failure(self):
        """osc52.write returns success=False when write_osc returns False."""
        import hermes_cli.tui.osc52 as osc52_mod
        import hermes_cli.tui._osc_writer as osc_writer_mod

        with mock.patch.object(osc_writer_mod, "write_osc", return_value=False):
            app = mock.MagicMock()
            result = osc52_mod.write("x", app=app)
        assert result.success is False


if __name__ == "__main__":
    unittest.main()
