"""Tests for spec_streaming_dup_shrink_resize — H-DUP-1.

Verifies that a narrow→wider (or wider→narrower) resize during streaming does
NOT duplicate prose by resetting the SCP-2 cumulative-prefix guard before
calling _replay_log_no_inline(), and by short-circuiting _guard_cumulative_prefix
while the replay flag is set.

Fix: `_scp_in_replay` flag set/cleared around _replay_log_no_inline in
reflow_hrs_for_width; _guard_cumulative_prefix returns verbatim when True.
"""
from __future__ import annotations

import threading
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from rich.text import Text

from hermes_cli.tui.response_flow import ResponseFlowEngine


# ---------------------------------------------------------------------------
# Shared stubs (same pattern as test_committed_hr_resize.py)
# ---------------------------------------------------------------------------


class _FakeProseLog:
    """Minimal InlineProseLog stand-in."""

    def __init__(self, *, width: int = 120) -> None:
        self.writes: list[tuple] = []
        self.clear_count = 0
        self._inline_lines: dict = {}
        self.scrollable_content_region = SimpleNamespace(width=width)
        self.app = SimpleNamespace(size=SimpleNamespace(width=width + 6))
        self._response_engine = None
        self.scroll_offset = SimpleNamespace(y=0)
        self.max_scroll_y = 0

    def write_with_source(self, t, p, *args, **kwargs) -> None:
        self.writes.append((t, p))

    def write(self, content, *args, **kwargs) -> None:
        self.writes.append(("write", content))

    def write_inline(self, spans) -> None:
        self.writes.append(("inline", spans))

    def clear(self):
        self.clear_count += 1
        self.writes.clear()
        return self

    def set_streaming(self, on: bool) -> None:
        pass


class _FakePanel:
    def __init__(self, log: _FakeProseLog) -> None:
        self._next_log = log
        self.app = MagicMock()
        self.app._thread_id = threading.get_ident()
        self.app.call_from_thread = MagicMock(
            side_effect=lambda fn, *a, **kw: fn(*a, **kw)
        )
        self.show_response_rule = MagicMock()

    def current_prose_log(self) -> _FakeProseLog:
        return self._next_log


def _make_engine(width: int = 120) -> tuple[ResponseFlowEngine, _FakeProseLog, _FakePanel]:
    log = _FakeProseLog(width=width)
    panel = _FakePanel(log)
    eng = ResponseFlowEngine(panel=panel)
    eng._prose_log = log
    eng._tracked_prose_log = log
    log._response_engine = eng
    return eng, log, panel


def _seed_log(eng: ResponseFlowEngine, log: _FakeProseLog, plains: list[str]) -> None:
    """Seed engine parallel arrays and fake log so reflow_hrs_for_width has data."""
    for p in plains:
        t = Text(p)
        eng._log_texts.append(t)
        eng._log_plains.append(p)
        eng._logical_index += 1
        log.writes.append((t, p))


# ---------------------------------------------------------------------------
# TestShrinkResizeNoDup — core regression (3 tests)
# ---------------------------------------------------------------------------


class TestShrinkResizeNoDup:
    def test_shrink_resize_does_not_duplicate_prose(self) -> None:
        """After resize+replay, log entry count must not grow."""
        eng, log, _ = _make_engine(width=120)
        # Seed: HR at index 1
        _seed_log(eng, log, ["first paragraph", "---", "second paragraph"])
        eng._hr_logical_indices.add(1)

        # Resize to narrower width so HR re-derives
        log.scrollable_content_region = SimpleNamespace(width=80)
        log.app = SimpleNamespace(size=SimpleNamespace(width=86))
        eng.reflow_hrs_for_width(80)

        # Parallel arrays must still have exactly 3 entries
        assert len(eng._log_plains) == 3

    def test_widen_resize_does_not_duplicate_prose(self) -> None:
        """FM-7 regression: widening should also not duplicate prose."""
        eng, log, _ = _make_engine(width=80)
        _seed_log(eng, log, ["para line", "---", "another line"])
        eng._hr_logical_indices.add(1)

        log.scrollable_content_region = SimpleNamespace(width=120)
        log.app = SimpleNamespace(size=SimpleNamespace(width=126))
        eng.reflow_hrs_for_width(120)

        assert len(eng._log_plains) == 3

    def test_shrink_resize_preserves_trailing_wide_grapheme(self) -> None:
        """Emoji at line end must survive a shrink resize."""
        eng, log, _ = _make_engine(width=120)
        emoji_line = "there u go bbg \U0001f30c"
        _seed_log(eng, log, [emoji_line, "---"])
        eng._hr_logical_indices.add(1)

        log.scrollable_content_region = SimpleNamespace(width=80)
        log.app = SimpleNamespace(size=SimpleNamespace(width=86))
        eng.reflow_hrs_for_width(80)

        # The emoji line must still be present and intact
        assert any("\U0001f30c" in p for p in eng._log_plains)


# ---------------------------------------------------------------------------
# TestReplayFlagLifecycle — flag set/clear/reset (4 tests)
# ---------------------------------------------------------------------------


class TestReplayFlagLifecycle:
    def test_replay_flag_default_false(self) -> None:
        eng, _, _ = _make_engine()
        assert eng._scp_in_replay is False

    def test_replay_flag_set_during_replay_log_call(self) -> None:
        """_scp_in_replay must be True when _replay_log_no_inline is executing."""
        eng, log, _ = _make_engine(width=120)
        _seed_log(eng, log, ["text", "---"])
        eng._hr_logical_indices.add(1)

        log.scrollable_content_region = SimpleNamespace(width=80)
        log.app = SimpleNamespace(size=SimpleNamespace(width=86))

        captured: list[bool] = []

        original_replay = eng._replay_log_no_inline

        def _capturing_replay():
            captured.append(eng._scp_in_replay)
            original_replay()

        eng._replay_log_no_inline = _capturing_replay  # type: ignore[method-assign]
        eng.reflow_hrs_for_width(80)

        assert captured == [True], f"expected [True], got {captured}"

    def test_replay_flag_cleared_after_reflow(self) -> None:
        """After normal return, _scp_in_replay must be False."""
        eng, log, _ = _make_engine(width=120)
        _seed_log(eng, log, ["text", "---"])
        eng._hr_logical_indices.add(1)

        log.scrollable_content_region = SimpleNamespace(width=80)
        log.app = SimpleNamespace(size=SimpleNamespace(width=86))
        eng.reflow_hrs_for_width(80)

        assert eng._scp_in_replay is False

    def test_replay_flag_cleared_on_exception(self) -> None:
        """_scp_in_replay must be False even when _replay_log_no_inline raises."""
        eng, log, _ = _make_engine(width=120)
        _seed_log(eng, log, ["text", "---"])
        eng._hr_logical_indices.add(1)

        log.scrollable_content_region = SimpleNamespace(width=80)
        log.app = SimpleNamespace(size=SimpleNamespace(width=86))

        def _boom():
            raise RuntimeError("simulated replay failure")

        eng._replay_log_no_inline = _boom  # type: ignore[method-assign]

        with pytest.raises(RuntimeError, match="simulated replay failure"):
            eng.reflow_hrs_for_width(80)

        assert eng._scp_in_replay is False


# ---------------------------------------------------------------------------
# TestGuardBehaviourInReplay — SCP-2 bypass logic (2 tests)
# ---------------------------------------------------------------------------


class TestGuardBehaviourInReplay:
    def test_guard_returns_plain_in_replay_regardless_of_tracker(self) -> None:
        """When _scp_in_replay=True, guard passes through verbatim without updating state."""
        eng, _, _ = _make_engine()
        eng._guard_last_plain = "old baseline xyz"
        eng._guard_tracking = True
        eng._scp_in_replay = True

        result = eng._guard_cumulative_prefix("abc")

        assert result == "abc"
        # State must NOT be updated
        assert eng._guard_last_plain == "old baseline xyz"
        assert eng._guard_tracking is True

    def test_guard_cumulative_prefix_active_when_not_replay(self) -> None:
        """Normal guard logic still runs when _scp_in_replay=False."""
        eng, _, _ = _make_engine()
        eng._guard_last_plain = "abcdef"
        eng._guard_tracking = True
        eng._scp_in_replay = False

        # backward slide while tracking → should be dropped (None)
        result = eng._guard_cumulative_prefix("abc")
        assert result is None


# ---------------------------------------------------------------------------
# TestEdgeCases — boundary conditions (3 tests)
# ---------------------------------------------------------------------------


class TestEdgeCases:
    def test_resize_with_empty_log_is_noop(self) -> None:
        """reflow_hrs_for_width with no HR indices and empty log: no exceptions."""
        eng, log, _ = _make_engine(width=120)
        # No data, no hr indices
        log.scrollable_content_region = SimpleNamespace(width=80)
        log.app = SimpleNamespace(size=SimpleNamespace(width=86))
        eng.reflow_hrs_for_width(80)  # must not raise

        assert eng._scp_in_replay is False
        assert eng._log_plains == []

    def test_consecutive_resizes_do_not_accumulate(self) -> None:
        """Three reflow calls must not grow log_plains."""
        eng, log, _ = _make_engine(width=120)
        _seed_log(eng, log, ["line A", "---", "line B"])
        eng._hr_logical_indices.add(1)

        for w in (80, 100, 90):
            log.scrollable_content_region = SimpleNamespace(width=w)
            log.app = SimpleNamespace(size=SimpleNamespace(width=w + 6))
            eng.reflow_hrs_for_width(w)

        assert len(eng._log_plains) == 3

    def test_tracker_reset_before_replay(self) -> None:
        """_guard_last_plain and _guard_tracking must be None/False at replay start."""
        eng, log, _ = _make_engine(width=120)
        _seed_log(eng, log, ["text", "---"])
        eng._hr_logical_indices.add(1)

        # Pre-arm the tracker with stale state
        eng._guard_last_plain = "stale accumulated prefix string"
        eng._guard_tracking = True

        log.scrollable_content_region = SimpleNamespace(width=80)
        log.app = SimpleNamespace(size=SimpleNamespace(width=86))

        captured_last: list = []
        captured_tracking: list = []
        original_replay = eng._replay_log_no_inline

        def _capturing_replay():
            captured_last.append(eng._guard_last_plain)
            captured_tracking.append(eng._guard_tracking)
            original_replay()

        eng._replay_log_no_inline = _capturing_replay  # type: ignore[method-assign]
        eng.reflow_hrs_for_width(80)

        assert captured_last == [None], f"expected [None], got {captured_last}"
        assert captured_tracking == [False], f"expected [False], got {captured_tracking}"


# ---------------------------------------------------------------------------
# TestRegression — screenshot repro + HR cross-check (2 tests)
# ---------------------------------------------------------------------------


class TestRegression:
    def test_truncated_emoji_repro_from_screenshot(self) -> None:
        """Exact symptom from 2026-05-19 audit screenshot.

        Two-line paragraph ending in 🌌; shrink resize must not produce a
        second committed entry missing the emoji.
        """
        eng, log, _ = _make_engine(width=120)
        line1 = "there u go bbg — a masterpiece of pure unhinged artistry \U0001f30c"
        line2 = "enjoy the chaos, bestie"
        _seed_log(eng, log, [line1, "---", line2])
        eng._hr_logical_indices.add(1)

        # Pre-arm guard as if streaming reached line1
        eng._guard_last_plain = line1
        eng._guard_tracking = True

        log.scrollable_content_region = SimpleNamespace(width=80)
        log.app = SimpleNamespace(size=SimpleNamespace(width=86))
        eng.reflow_hrs_for_width(80)

        # Only 3 entries: the two prose lines + "---" HR
        assert len(eng._log_plains) == 3
        # The emoji line must still be present
        assert line1 in eng._log_plains

    def test_resize_after_committed_hr_preserves_hr_derivation(self) -> None:
        """CHR-1 cross-check: HR re-derives to new width correctly after H-DUP-1 fix."""
        eng, log, _ = _make_engine(width=120)
        # Commit HR-width text at 120
        hr_text = Text("─" * 114, style="dim")  # 120 - 6 cap
        eng._log_texts.extend([Text("before"), hr_text, Text("after")])
        eng._log_plains.extend(["before", "---", "after"])
        eng._logical_index = 3
        eng._hr_logical_indices.add(1)

        # Resize to 80: HR should be re-derived to ~74 chars (80-6)
        log.scrollable_content_region = SimpleNamespace(width=80)
        log.app = SimpleNamespace(size=SimpleNamespace(width=86))
        eng.reflow_hrs_for_width(80)

        # HR entry in _log_texts must have been rewritten (different from original)
        new_hr = eng._log_texts[1]
        new_plain = getattr(new_hr, "plain", str(new_hr))
        assert new_plain != "─" * 114, "HR was not re-derived to new width"
        # Still exactly 3 entries
        assert len(eng._log_plains) == 3
