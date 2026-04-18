"""Phase E: §8.1 perf budget tests — PerfRegistry, measure_v3, counter wiring.

Uses slow marker for tests that require real timing.
"""

from __future__ import annotations

import time

import pytest

from hermes_cli.tui.perf import (
    TOOL_PANEL_V3_COUNTERS,
    PerfRegistry,
    _registry,
    measure_v3,
)


# ---------------------------------------------------------------------------
# PerfRegistry unit tests
# ---------------------------------------------------------------------------


class TestPerfRegistry:
    def setup_method(self) -> None:
        self.reg = PerfRegistry()

    def test_record_and_samples(self) -> None:
        self.reg.record("foo", 1.0)
        self.reg.record("foo", 2.0)
        assert self.reg.samples("foo") == [1.0, 2.0]

    def test_empty_label_returns_zero_stats(self) -> None:
        s = self.reg.stats("nonexistent")
        assert s["p50"] == 0.0
        assert s["p95"] == 0.0
        assert s["max"] == 0.0
        assert s["count"] == 0

    def test_p50_single_sample(self) -> None:
        self.reg.record("x", 5.0)
        assert self.reg.p50("x") == 5.0

    def test_p95_small_sample_returns_max(self) -> None:
        for v in range(10):
            self.reg.record("x", float(v))
        assert self.reg.p95("x") == max(range(10))

    def test_max_tracked_correctly(self) -> None:
        for v in [1.0, 5.0, 3.0, 10.0, 2.0]:
            self.reg.record("x", v)
        assert self.reg.stats("x")["max"] == 10.0

    def test_clear_single_label(self) -> None:
        self.reg.record("a", 1.0)
        self.reg.record("b", 2.0)
        self.reg.clear("a")
        assert self.reg.samples("a") == []
        assert self.reg.samples("b") == [2.0]

    def test_clear_all(self) -> None:
        self.reg.record("a", 1.0)
        self.reg.record("b", 2.0)
        self.reg.clear()
        assert self.reg.samples("a") == []
        assert self.reg.samples("b") == []

    def test_all_labels(self) -> None:
        self.reg.record("z", 1.0)
        self.reg.record("a", 2.0)
        assert self.reg.all_labels() == ["a", "z"]

    def test_maxlen_respected(self) -> None:
        for i in range(250):
            self.reg.record("x", float(i))
        assert len(self.reg.samples("x")) == PerfRegistry._MAX_SAMPLES


# ---------------------------------------------------------------------------
# TOOL_PANEL_V3_COUNTERS presence
# ---------------------------------------------------------------------------


def test_v3_counters_list_complete() -> None:
    expected = [
        "tool_panel_v3_mount_ms",
        "output_renderer_attach_ms",
        "content_classify_ms",
        "content_classify_worker_ms",
        "renderer_swap_ms",
        "detail_level_cycle_ms",
        "renderer_swap_count",
    ]
    for name in expected:
        assert name in TOOL_PANEL_V3_COUNTERS, f"{name!r} missing from TOOL_PANEL_V3_COUNTERS"


# ---------------------------------------------------------------------------
# measure_v3() records into _registry
# ---------------------------------------------------------------------------


class TestMeasureV3:
    def setup_method(self) -> None:
        _registry.clear()

    def test_records_elapsed(self) -> None:
        with measure_v3("tool_panel_v3_mount_ms", budget_ms=100.0, silent=True):
            pass
        assert len(_registry.samples("tool_panel_v3_mount_ms")) == 1
        assert _registry.samples("tool_panel_v3_mount_ms")[0] >= 0.0

    def test_over_budget_flag_set(self) -> None:
        with measure_v3("test_label", budget_ms=0.00001, silent=True) as r:
            time.sleep(0.001)
        assert r.over_budget is True
        assert "test_label" in _registry.all_labels()

    def test_multiple_calls_accumulate(self) -> None:
        for _ in range(5):
            with measure_v3("x", budget_ms=100.0, silent=True):
                pass
        assert len(_registry.samples("x")) == 5


# ---------------------------------------------------------------------------
# Perf wiring: classify_content records into registry
# ---------------------------------------------------------------------------


@pytest.mark.slow
def test_classify_content_records_perf() -> None:
    """classify_content() populates content_classify_ms in _registry."""
    from hermes_cli.tui.content_classifier import classify_content, _cached_classify
    from hermes_cli.tui.perf import _registry

    _registry.clear()
    _cached_classify.cache_clear()

    class FakePayload:
        output_raw = "hello world\nfoo\nbar\n"
        tool_name = "bash"
        args = {}

    classify_content(FakePayload())
    assert len(_registry.samples("content_classify_ms")) >= 1


@pytest.mark.slow
def test_classify_content_worker_label_for_long_output() -> None:
    """>200 line output uses content_classify_worker_ms label."""
    from hermes_cli.tui.content_classifier import classify_content, _cached_classify
    from hermes_cli.tui.perf import _registry

    _registry.clear()
    _cached_classify.cache_clear()

    class FakePayload:
        output_raw = "\n".join(f"line {i}" for i in range(210))
        tool_name = "bash"
        args = {}

    classify_content(FakePayload())
    assert len(_registry.samples("content_classify_worker_ms")) >= 1
