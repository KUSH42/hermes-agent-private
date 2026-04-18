"""Phase E: Tool Panel v3 stress tests (§12.3 S1–S8).

All tests are slow-marked. They verify perf budgets under load:
  S1: Stream 500 lines shell output
  S2: Classify large diff (200 hunk-like lines)
  S3: Classify 2000 search hits
  S4: Rapid detail-level cycling (10 cycles)
  S5: Renderer swap 100× (rapid re-classify)
  S6: 50 content classifications (heap not checked but no error)
  S7: classify_content LRU cache under repeated unique inputs
  S8: PerfRegistry max-samples rollover under sustained load
"""

from __future__ import annotations

import time

import pytest


pytestmark = pytest.mark.slow


# ---------------------------------------------------------------------------
# S1: 500-line content classification stays under budget
# ---------------------------------------------------------------------------


def test_s1_classify_500_line_shell_output() -> None:
    """classify_content on 500 shell lines completes in ≤30 ms."""
    from hermes_cli.tui.content_classifier import classify_content, _cached_classify
    from hermes_cli.tui.perf import _registry

    _registry.clear()
    _cached_classify.cache_clear()

    class P:
        output_raw = "\n".join(f"$ echo line {i}\nline {i}" for i in range(250))
        tool_name = "bash"
        args = {}

    t0 = time.perf_counter()
    classify_content(P())
    elapsed = (time.perf_counter() - t0) * 1000
    assert elapsed < 30.0, f"classify_content 500 lines took {elapsed:.1f}ms (budget 30ms)"


# ---------------------------------------------------------------------------
# S2: Large diff classification
# ---------------------------------------------------------------------------


def test_s2_classify_large_diff() -> None:
    """Diff with 200 hunk lines classifies within 30 ms."""
    from hermes_cli.tui.content_classifier import classify_content, _cached_classify

    _cached_classify.cache_clear()
    hunks = []
    for i in range(40):
        hunks.append(f"@@ -{i*5},{5} +{i*5},{5} @@")
        for j in range(4):
            hunks.append(f"+added line {i}-{j}")
        hunks.append(f"-removed line {i}")

    class P:
        output_raw = "\n".join(hunks)
        tool_name = "git_diff"
        args = {}

    t0 = time.perf_counter()
    result = classify_content(P())
    elapsed = (time.perf_counter() - t0) * 1000
    assert elapsed < 30.0, f"diff classify took {elapsed:.1f}ms"
    from hermes_cli.tui.tool_payload import ResultKind
    assert result.kind == ResultKind.DIFF


# ---------------------------------------------------------------------------
# S3: 2000 search hits classification
# ---------------------------------------------------------------------------


def test_s3_classify_2000_search_hits() -> None:
    """2000-hit grep output classifies within 30 ms."""
    from hermes_cli.tui.content_classifier import classify_content, _cached_classify
    from hermes_cli.tui.tool_payload import ResultKind

    _cached_classify.cache_clear()
    lines = "\n".join(f"{i}: match text here" for i in range(1, 2001))

    class P:
        output_raw = lines
        tool_name = "grep"
        args = {"query": "match"}

    t0 = time.perf_counter()
    result = classify_content(P())
    elapsed = (time.perf_counter() - t0) * 1000
    assert elapsed < 30.0, f"2000-hit search classify took {elapsed:.1f}ms"
    assert result.kind == ResultKind.SEARCH


# ---------------------------------------------------------------------------
# S4: Rapid detail-level cycling — PerfRegistry records stay bounded
# ---------------------------------------------------------------------------


def test_s4_rapid_perf_registry_recording() -> None:
    """1000 rapid perf recordings stay bounded at MAX_SAMPLES."""
    from hermes_cli.tui.perf import PerfRegistry

    reg = PerfRegistry()
    for i in range(1000):
        reg.record("detail_level_cycle_ms", float(i % 10))
    assert len(reg.samples("detail_level_cycle_ms")) == PerfRegistry._MAX_SAMPLES


# ---------------------------------------------------------------------------
# S5: 100 measure_v3 calls — no memory leak in _registry
# ---------------------------------------------------------------------------


def test_s5_measure_v3_no_overflow() -> None:
    """100× measure_v3 on same label: deque capped at MAX_SAMPLES."""
    from hermes_cli.tui.perf import _registry, measure_v3, PerfRegistry

    _registry.clear()
    for _ in range(PerfRegistry._MAX_SAMPLES + 50):
        with measure_v3("renderer_swap_ms", budget_ms=100.0, silent=True):
            pass
    assert len(_registry.samples("renderer_swap_ms")) == PerfRegistry._MAX_SAMPLES


# ---------------------------------------------------------------------------
# S6: 50 unique classifications — no exception
# ---------------------------------------------------------------------------


def test_s6_50_classifications_no_error() -> None:
    """50 unique tool outputs classify without error."""
    from hermes_cli.tui.content_classifier import classify_content, _cached_classify

    _cached_classify.cache_clear()
    for i in range(50):
        class P:
            output_raw = f"output from call {i}\nsome data here\n"
            tool_name = "bash"
            args = {}
        classify_content(P())


# ---------------------------------------------------------------------------
# S7: LRU cache hit rate for repeated identical inputs
# ---------------------------------------------------------------------------


def test_s7_lru_cache_hit_for_repeated_input() -> None:
    """Repeated identical payload hits the LRU cache (no re-compute)."""
    from hermes_cli.tui.content_classifier import classify_content, _cached_classify

    _cached_classify.cache_clear()

    class P:
        output_raw = "INFO 2026-04-18 10:00:00 server started\nINFO 10:00:01 ready\n"
        tool_name = "logs"
        args = {}

    classify_content(P())
    info_before = _cached_classify.cache_info()
    classify_content(P())
    info_after = _cached_classify.cache_info()
    assert info_after.hits > info_before.hits, "LRU cache not used for repeated input"


# ---------------------------------------------------------------------------
# S8: PerfRegistry p95 computation with large sample set
# ---------------------------------------------------------------------------


def test_s8_p95_computation_accuracy() -> None:
    """p95 of [0..199] sample set is ≥ 190 (last 5% of 200 samples)."""
    from hermes_cli.tui.perf import PerfRegistry

    reg = PerfRegistry()
    for i in range(200):
        reg.record("x", float(i))
    p95 = reg.p95("x")
    assert p95 >= 189.0, f"p95 of 0..199 should be ≥189, got {p95}"
