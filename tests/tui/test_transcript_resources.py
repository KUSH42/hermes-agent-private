"""Bound parser state and retained content while preserving immutable source."""
from __future__ import annotations

from dataclasses import dataclass, replace
import logging
import asyncio
import gc
import json
import math
import os
from pathlib import Path
import platform
import resource
import shutil
import subprocess
import sys
import time
import tracemalloc

import pytest

from hermes_cli.tui.transcript.policy import POLICY, TranscriptPolicy, encoded_size, operation_size, WARM_NAVIGATION_P95_MS, COLD_NAVIGATION_P95_MS
from hermes_cli.tui.transcript.resources import CapacityError, ResidentLedger
from tests.tui.test_transcript_capture import make_capture, drain, entries, finish
from tests.tui.test_transcript_store import batch, make_store


def test_config_policy_import_keeps_cli_startup_free_of_tui_cycles():
    """Fresh CLI startup must load configuration before the TUI application."""
    script = (
        "import sys; import hermes_cli.config as config; "
        "assert 'hermes_cli.tui.app' not in sys.modules; "
        "from hermes_cli.tui.transcript.policy import POLICY; "
        "assert config.DEFAULT_CONFIG['display']['output_history'] == POLICY.config_defaults(); "
        "from hermes_cli.tui import HermesApp; "
        "from hermes_cli.tui.app import HermesApp as DirectApp; "
        "assert HermesApp is DirectApp; "
        "import hermes_cli.tui.services as services; "
        "assert all(getattr(services, name) is not None for name in services.__all__)"
    )
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True,
                            cwd=Path(__file__).resolve().parents[2], timeout=30)
    assert result.returncode == 0, result.stderr


def test_streamed_argument_json_preserves_the_canonical_archive_format():
    """Large arguments must not require a second full JSON string in the UI."""
    from hermes_cli.tui.transcript.policy import canonical_json, canonical_json_slices
    value = {"synthetic": '\\"\n\t界🙂' * 10000, "list": [None, True, 1.25, {"x": "y"}]}
    parts = list(canonical_json_slices(value, POLICY.source_chunk_bytes))
    assert "".join(parts) == canonical_json(value)
    assert max(len(part.encode("utf-8")) for part in parts) <= POLICY.source_chunk_bytes


@pytest.mark.parametrize("limit", [4, 5, 7, 32])
def test_streamed_json_keeps_small_chunks_complete_and_canonical(limit):
    """Escapes and scalar keywords must fit even the smallest source policy."""
    from hermes_cli.tui.transcript.policy import canonical_json, canonical_json_slices
    value = {"synthetic": "\x00界🙂\t\n", "items": [False, True, None, 123456789, 1.25]}
    chunks = list(canonical_json_slices(value, limit))
    assert max(len(chunk.encode("utf-8")) for chunk in chunks) <= limit
    assert "".join(chunks) == canonical_json(value)


def test_bounded_json_size_stops_before_materializing_large_metadata(monkeypatch):
    """Metadata admission must not allocate a second complete argument string."""
    from hermes_cli.tui.transcript import policy
    original = policy.canonical_json
    value = {"synthetic": "界🙂\x00" * POLICY.descriptor_metadata_bytes}
    seen = []

    def check(part):
        assert part is not value
        if isinstance(part, str):
            assert len(part.encode("utf-8")) <= POLICY.descriptor_metadata_bytes
        seen.append(type(part))
        return original(part)

    monkeypatch.setattr(policy, "canonical_json", check)
    assert policy.encoded_size_up_to(value, POLICY.descriptor_metadata_bytes) == POLICY.descriptor_metadata_bytes + 1
    assert seen
    small = {"synthetic": "界🙂"}
    assert policy.encoded_size_up_to(small, POLICY.descriptor_metadata_bytes) == len(original(small).encode("utf-8"))


def test_metadata_only_revision_keeps_complete_copy_after_collapse(tmp_path):
    """Display overrides must preserve immutable bodies and their source ranges."""
    db, store = make_store(tmp_path)
    body = "x" * (POLICY.source_chunk_bytes // 2)
    try:
        store.append_batch("synthetic-capture", 1, batch(body))
        for revision, collapsed in ((2, True), (3, False)):
            store.append_batch("synthetic-capture", revision, [dict(
                record="revision", entry_id="entry", revision=revision,
                sealed=True, inherit=True, metadata={"user_collapse_override": collapsed}, segments=[])])
            page = store.read_segments("entry", revision, None, POLICY.read_page_bytes)
            assert page.records[0]["text"] == body
            assert page.records[0]["segment_id"] == "segment"
            assert page.records[0]["source_ranges"] == [dict(source_id="source", start_byte=0, end_byte=len(body))]
        with db._lock:
            assert db._conn.execute("SELECT COUNT(*) FROM ui_segments").fetchone()[0] == 1
            assert db._conn.execute("SELECT COUNT(*) FROM ui_ranges WHERE revision=3").fetchone()[0] == 1
    finally:
        db.close()


def test_frozen_source_endpoint_excludes_later_argument_appends(tmp_path):
    """Retry reads must use the frozen source endpoint across later admissions."""
    db, store = make_store(tmp_path)
    original = "synthetic argument"
    try:
        store.append_batch("synthetic-capture", 1, batch(original))
        endpoint = store.source_extent("source")
        store.append_batch("synthetic-capture", 2, [dict(record="chunk", source_id="source",
                          chunk_seq=1, start_byte=endpoint, text=" appended")])
        page = store.read_source_bounded("source", 0, POLICY.read_page_bytes, end_byte=endpoint)
        assert "".join(record["text"] for record in page.records) == original
        assert page.cursor == endpoint and not page.has_more
        assert store.source_extent("source") > endpoint
        assert store.source_extent("unknown-source") is None
    finally:
        db.close()


def test_large_tool_arguments_remain_source_backed_during_capture(tmp_path, monkeypatch):
    """Complete argument capture must borrow input instead of retaining a JSON copy."""
    from hermes_cli.tui.transcript import policy
    db, service = make_capture(tmp_path)
    value = {"synthetic": "x" * (POLICY.source_chunk_bytes * 8)}
    original = policy.canonical_json

    def check(part):
        assert part is not value
        if isinstance(part, str):
            assert len(part.encode("utf-8")) <= POLICY.source_chunk_bytes
        return original(part)

    monkeypatch.setattr(policy, "canonical_json", check)
    try:
        service.tool_start("synthetic-call", None, "synthetic_tool", value)
        drain(service)
        entry = service._entries[service._tool_entries[("synthetic-call", None)]]
        source = entry["metadata"]["arguments_source_id"]
        assert "args" not in entry["metadata"]
        assert len(original(entry["metadata"]).encode()) < POLICY.descriptor_metadata_bytes
        endpoint = service.store.source_extent(source)
        expected = len(value["synthetic"]) + len('{"synthetic":""}')
        assert endpoint == expected
        cursor = total = 0
        while cursor < endpoint:
            page = service.store.read_source_bounded(source, cursor, POLICY.read_page_bytes, end_byte=endpoint)
            assert sum(encoded_size(record) for record in page.records) <= POLICY.read_page_bytes
            total += sum(len(record["text"].encode()) for record in page.records)
            assert page.cursor > cursor
            cursor = page.cursor
        assert total == expected
    finally:
        finish(db, service)


def test_bold_link_and_ansi_prose_maps_visible_bytes_to_original_source(tmp_path):
    """Wrapped styled text must retain raw offsets after formatting bytes disappear."""
    from hermes_cli.tui.transcript.policy import SOURCE_BYTE_MAP
    db, service = make_capture(tmp_path)
    raw = "Before **bold界**.\nThen \x1b[31mred\x1b[0m.\nLink \x1b]8;;https://example.test\x1b\\link🙂\x1b]8;;\x1b\\.\n"
    try:
        service.begin_turn("synthetic question")
        service.write_assistant(raw)
        source = service._assistant_source
        service.flush_assistant()
        projection = []
        for descriptor in entries(service):
            if descriptor["kind"] != "prose":
                continue
            page = service.store.read_segments(descriptor["entry_id"], descriptor["current_revision"],
                                               None, POLICY.read_page_bytes)
            for segment in page.records:
                text = segment["text"]
                mapping = segment["continuation"][SOURCE_BYTE_MAP]
                assert segment["source_ranges"][0]["source_id"] == source
                for start, end, raw_start in mapping:
                    assert text.encode()[start:end] == raw.encode()[raw_start:raw_start + end - start]
                assert sum(end - start for start, end, _raw_start in mapping) == len(text.encode())
                projection.append(text)
        assert "".join(projection) == "Before bold界.Then red.Link link🙂."
    finally:
        finish(db, service)


def test_inserted_display_symbols_keep_formatting_and_raw_source(tmp_path):
    """Inserted display symbols must not drop formatting to plain text; raw source stays exact."""
    from hermes_cli.tui.transcript.parser import map_projection_to_source
    # Bullets must keep prose formatting: the inserted glyph becomes a gap, not a plain-text fallback.
    assert map_projection_to_source("• synthetic", "- synthetic\n", 0,
                                    POLICY.descriptor_metadata_bytes) == [[3, 13, 1]]
    assert map_projection_to_source("ab", "a**b", 0, 1) is None
    db, service = make_capture(tmp_path)
    raw = "$$\n\\alpha + \\beta\n$$\n"
    try:
        service.begin_turn("synthetic question")
        service.write_assistant(raw)
        service.flush_assistant()
        segments = []
        for descriptor in entries(service):
            if descriptor["kind"] != "prose":
                continue
            segments.extend(service.store.read_segments(descriptor["entry_id"],
                descriptor["current_revision"], None, POLICY.read_page_bytes).records)
        # Rendered math keeps its formatting; the raw source stays archived unchanged below.
        assert "".join(segment["text"] for segment in segments) == "α + β"
        source = segments[0]["source_ranges"][0]["source_id"]
        page = service.store.read_source_bounded(source, 0, POLICY.read_page_bytes)
        assert "".join(record["text"] for record in page.records) == raw
    finally:
        finish(db, service)


@dataclass(frozen=True)
class HistoryWorkloadFixture:
    """The deterministic source owner for Spec B benchmark construction."""

    workload: str
    turns: int = 10_000
    user_bytes: int = 256
    assistant_bytes: int = 4_096
    tool_bytes: int = 2_048
    reasoning_bytes: int = 1_024
    large_bytes: int = 32 * 1024 * 1024
    bash_lines: int = 100
    bash_line_bytes: int = 4_096
    earlier_turn: int = 100
    later_turn: int = 9_900
    later_source_byte: int = 16_777_216

    def ascii_text(self, label, size):
        return (label * ((size + len(label) - 1) // len(label)))[:size]

    def mixed_turn(self, index):
        phase = ("DONE", "ERR", "CANCEL")[index % 3]
        result = self.ascii_text("synthetic-tool ", self.tool_bytes)
        return dict(user=self.ascii_text("synthetic-user ", self.user_bytes),
                    assistant=self.ascii_text("synthetic-assistant ", self.assistant_bytes),
                    tool=result, phase=phase, stderr=result[:256] if phase == "ERR" else "",
                    reasoning=self.ascii_text("synthetic-reasoning ", self.reasoning_bytes)
                    if index % 10 == 0 else "")

    def large_chunks(self):
        if self.workload == "large-tool":
            remaining = self.large_bytes
            while remaining:
                size = min(remaining, POLICY.source_chunk_bytes)
                yield self.ascii_text("synthetic-tool ", size)
                remaining -= size
            return
        opening = "```text\n"
        yield opening
        remaining = self.large_bytes - len(opening.encode("utf-8"))
        unit = "界\t🙂"
        unit_bytes = len(unit.encode("utf-8"))
        while remaining >= unit_bytes:
            count = min(remaining // unit_bytes, POLICY.source_chunk_bytes // unit_bytes)
            yield unit * count
            remaining -= count * unit_bytes
        if remaining:
            yield "x" * remaining

    def bash_after_movement(self, movement):
        if 1 <= movement <= self.bash_lines * 2 and movement % 2 == 0:
            return self.ascii_text("synthetic-bash ", self.bash_line_bytes - 1) + "\n"
        return None


def build_history_workload(workload):
    if workload not in ("mixed-session", "large-tool", "large-assistant", "active-bash"):
        raise ValueError("Unknown history workload")
    return HistoryWorkloadFixture(workload)


@pytest.mark.parametrize("values", [
    {"page_entries": 0}, {"page_entries": True}, {"source_chunk_bytes": 1},
    {"unload_viewports": POLICY.overscan_viewports},
    {"writer_queue_bytes": POLICY.writer_batch_bytes - 1},
    {"resident_payload_bytes": POLICY.read_page_bytes}, {"unknown": 1},
])
def test_policy_validation_prevents_unbounded_configuration(values, caplog):
    """Invalid limits must restore the complete policy and warn without values."""
    with caplog.at_level(logging.WARNING):
        assert TranscriptPolicy.from_config(values) == POLICY
    assert len(caplog.records) == 1
    assert all(key in caplog.records[0].message for key in values)


def test_identity_preflight_rejects_limits_that_cannot_encode_content():
    """A four-byte point must fit its complete operation and read record."""
    POLICY.validate_identities("synthetic-session", "synthetic-capture",
                              entry_id="synthetic-entry", source_id="synthetic-source")
    tiny = replace(POLICY, writer_batch_bytes=4)
    with pytest.raises(ValueError, match="mandatory archive operation"):
        tiny.validate_identities("synthetic-session", "synthetic-capture",
                                 entry_id="synthetic-entry", source_id="synthetic-source")
    with pytest.raises(ValueError, match="mandatory descriptor"):
        replace(POLICY, descriptor_metadata_bytes=4).validate_identities(
            "synthetic-session", "synthetic-capture", entry_id="entry", source_id="source")


def test_projection_workspace_retains_capacity_while_buffers_are_empty():
    """Readers must not borrow capacity reserved for active projection sources."""
    ledger = ResidentLedger(POLICY)
    workspace = ledger.reserve("projection", POLICY.projection_workspace_bytes(2))
    with pytest.raises(CapacityError):
        ledger.reserve("reader", ledger.available_bytes + 1)
    workspace.resize(POLICY.projection_workspace_bytes(1))
    assert ledger.payload_bytes == POLICY.projection_workspace_bytes(1)
    workspace.release()
    assert ledger.payload_bytes == 0


def test_resource_accounting_includes_caches_and_worker_results():
    """Every owner shares the same capacity before retained copies are allocated."""
    ledger = ResidentLedger(POLICY)
    owners = [ledger.reserve(owner, POLICY.read_page_bytes, metadata=1)
              for owner in ("parser", "reader", "renderer", "cache", "copy", "search")]
    assert ledger.payload_bytes == len(owners) * POLICY.read_page_bytes
    assert ledger.metadata == len(owners)
    owners[1].transfer("mounted-body")
    assert ledger.payload_bytes == len(owners) * POLICY.read_page_bytes
    for owner in owners:
        owner.release()
    assert ledger.payload_bytes == ledger.metadata == 0


def test_open_fence_keeps_source_without_unbounded_parser_state(tmp_path):
    """An unfinished fence must preserve source while lexical state stays bounded."""
    db, service = make_capture(tmp_path)
    try:
        service.begin_turn("synthetic question")
        service.write_assistant("```text\n")
        for _ in range(64):
            service.write_assistant("界\t🙂" * 512)
            parser = service._parsers[service._assistant_source]
            assert parser._continuation_size() <= POLICY.descriptor_metadata_bytes
        source = service._assistant_source
        service.flush_assistant()
        drain(service)
        cursor = total = 0
        while True:
            page = service.store.read_source_bounded(source, cursor, POLICY.read_page_bytes)
            assert sum(encoded_size(record) for record in page.records) <= POLICY.read_page_bytes
            total += sum(len(record["text"].encode("utf-8")) for record in page.records)
            cursor = page.cursor
            if not page.has_more:
                break
        assert total == len("```text\n".encode()) + 64 * 512 * len("界\t🙂".encode())
    finally:
        finish(db, service)


def test_long_unicode_row_preserves_copy_offsets(tmp_path):
    """Distant raw slices must retain UTF-8 byte positions across tabs and ANSI."""
    db, service = make_capture(tmp_path)
    text = ("界\t🙂\x1b[31mred\x1b[0m" * 2_000)
    try:
        service.begin_turn("synthetic question")
        service.write_assistant(text)
        source = service._assistant_source
        service.flush_assistant()
        result = []
        for entry in entries(service):
            if entry["kind"] == "user":
                continue
            page = service.store.read_segments(entry["entry_id"], entry["current_revision"],
                                               None, POLICY.read_page_bytes)
            for segment in page.records:
                for reference in segment["source_ranges"]:
                    assert reference["source_id"] == source
                    assert text.encode()[reference["start_byte"]:reference["end_byte"]].decode("utf-8")
                result.append(segment["text"])
        assert "".join(result) == text
    finally:
        finish(db, service)


def test_replay_arrays_do_not_retain_every_completed_paragraph(tmp_path):
    """The archive replaces full engine replay without changing small corrections."""
    db, service = make_capture(tmp_path)
    try:
        service.begin_turn("synthetic question")
        for index in range(200):
            service.write_assistant(f"synthetic paragraph {index}\n\n")
            parser = service._parsers[service._assistant_source]
            assert len(parser._log_plains) <= 2
            assert len(parser.keys) <= 2
        service.flush_assistant()
        assert len(entries(service)) >= 200
    finally:
        finish(db, service)


def test_frozen_copy_plan_preserves_revision_and_bounds_metadata(tmp_path):
    """A copy must use its initial revision after later corrections publish."""
    db, store = make_store(tmp_path)
    try:
        store.append_batch("synthetic-capture", 1, batch("synthetic-original"))
        plan = store.freeze_copy_plan(None, POLICY.metadata_cache_entries, POLICY.read_page_bytes)
        store.append_batch("synthetic-capture", 2,
                           batch("synthetic-change", segment="second", revision=True))
        assert plan[0]["revision"] == 1
        assert plan[0]["content_bytes"] == len("synthetic-original".encode())
        assert store.read_segments("entry", plan[0]["revision"], None,
                                   POLICY.read_page_bytes).records[0]["text"] == "synthetic-original"
        with pytest.raises(CapacityError):
            store.freeze_copy_plan(None, POLICY.metadata_cache_entries, 1)
    finally:
        db.close()


def test_complete_descriptor_envelope_cannot_exceed_metadata_capacity(tmp_path):
    """Identity and geometry bytes must fit even when metadata alone fits."""
    db, store = make_store(tmp_path)
    try:
        records = batch()
        metadata = {"synthetic": ""}
        metadata["synthetic"] = "x" * (POLICY.descriptor_metadata_bytes - encoded_size(metadata))
        assert encoded_size(metadata) == POLICY.descriptor_metadata_bytes
        records[-1]["metadata"] = metadata
        with pytest.raises(ValueError, match="descriptor exceeds"):
            store.append_batch("synthetic-capture", 1, records)
        assert store.lookup_entry(store.session_id, "entry") is None
    finally:
        db.close()


def test_complete_continuation_envelope_cannot_exceed_metadata_capacity(tmp_path):
    """Range and identity bytes must be charged before continuation admission."""
    db, store = make_store(tmp_path)
    try:
        records = batch()
        continuation = {"synthetic": ""}
        continuation["synthetic"] = "x" * (POLICY.descriptor_metadata_bytes
                                             - encoded_size(continuation) - encoded_size([]))
        records[-1]["segments"][0]["continuation"] = continuation
        with pytest.raises(ValueError, match="continuation record exceeds"):
            store.append_batch("synthetic-capture", 1, records)
        assert store.lookup_entry(store.session_id, "entry") is None
    finally:
        db.close()


def test_operation_envelope_cannot_bypass_writer_capacity(tmp_path):
    """Session, capture, and counter bytes belong to admitted operation bytes."""
    db, store = make_store(tmp_path)
    try:
        records = batch()
        store.policy = replace(POLICY, writer_batch_bytes=encoded_size(records))
        assert operation_size(store.session_id, "synthetic-capture", 1, records) > store.policy.writer_batch_bytes
        with pytest.raises(ValueError, match="batch exceeds"):
            store.append_batch("synthetic-capture", 1, records)
    finally:
        db.close()


def test_workload_fixture_defines_exact_sources_and_emission_schedule():
    """Benchmark evidence must use identical data and producer barriers each run."""
    fixture = build_history_workload("mixed-session")
    turn = fixture.mixed_turn(10)
    assert tuple(len(turn[key].encode()) for key in ("user", "assistant", "tool", "reasoning")) == (
        fixture.user_bytes, fixture.assistant_bytes, fixture.tool_bytes, fixture.reasoning_bytes)
    for workload in ("large-tool", "large-assistant"):
        fixture = build_history_workload(workload)
        assert sum(len(chunk.encode()) for chunk in fixture.large_chunks()) == fixture.large_bytes
    fixture = build_history_workload("active-bash")
    emitted = [fixture.bash_after_movement(index) for index in range(1, 201)]
    assert sum(line is not None for line in emitted) == fixture.bash_lines
    assert all(len(line.encode()) == fixture.bash_line_bytes for line in emitted if line is not None)


def populate_history_workload(store, fixture):
    """Build immutable synthetic history through the storage transaction owner."""
    capture = "synthetic-capture"
    pending, pending_bytes, operation = [], 2, 0
    record_budget = store.policy.writer_batch_bytes - operation_size(store.session_id, capture, 2**63 - 1, []) + 2

    def submit(record):
        nonlocal pending, pending_bytes, operation
        size = encoded_size(record) + 1
        if pending and pending_bytes + size > record_budget:
            operation += 1
            store.append_batch(capture, operation, pending)
            pending, pending_bytes = [], 2
        if size + 2 > record_budget:
            raise ValueError("Fixture record exceeds operation capacity")
        pending.append(record)
        pending_bytes += size

    def entry(entry_id, kind, text, metadata=None):
        source = entry_id + "-source"
        records = batch(text, entry_id, source, entry_id + "-segment")
        records[0]["kind"] = kind
        records[-1]["metadata"] = metadata or {}
        for record in records:
            submit(record)

    if fixture.workload in ("mixed-session", "active-bash"):
        for index in range(1, fixture.turns + 1):
            turn = fixture.mixed_turn(index)
            entry(f"turn-{index}-user", "user", turn["user"])
            entry(f"turn-{index}-assistant", "prose", turn["assistant"])
            entry(f"turn-{index}-tool", "tool", turn["tool"], dict(
                phase=turn["phase"], kind="text", confidence=1,
                tool_name="synthetic_tool", stderr_evidence=turn["stderr"]))
            if turn["reasoning"]:
                entry(f"turn-{index}-reasoning", "reasoning", turn["reasoning"],
                      dict(channel="reasoning"))
        targets = ((f"turn-{fixture.earlier_turn}-user", f"turn-{fixture.earlier_turn}-user-source", 0),
                   (f"turn-{fixture.later_turn}-user", f"turn-{fixture.later_turn}-user-source", 0))
    else:
        entry_id, source_id = "large-entry", "large-source"
        kind = "tool" if fixture.workload == "large-tool" else "code"
        metadata = dict(kind="text", confidence=1, phase="DONE", paged_output=True,
                        projection_kind=kind)
        submit(dict(record="entry", entry_id=entry_id, kind=kind))
        submit(dict(record="source", source_id=source_id, source_type=kind,
                    recovery_entry_id=entry_id, display_selection="display"))
        # One staged revision owns all immutable fixture segments. Fixture input
        # is producer-owned and released before tracemalloc starts measuring UI.
        submit(dict(record="stage_revision", entry_id=entry_id, revision=1,
                    sealed=True, metadata=metadata, ranges=[]))
        offset, segment_seq = 0, 0
        for chunk_seq, chunk in enumerate(fixture.large_chunks()):
            submit(dict(record="chunk", source_id=source_id, chunk_seq=chunk_seq,
                        start_byte=offset, text=chunk))
            size = len(chunk.encode("utf-8"))
            if not (kind == "code" and chunk_seq == 0):
                reference = dict(source_id=source_id, start_byte=offset, end_byte=offset + size)
                submit(dict(record="stage_segment", entry_id=entry_id, revision=1,
                            segments=[dict(segment_id=f"large-segment-{segment_seq}",
                                           segment_seq=segment_seq, text=chunk, annotations=[],
                                           continuation=dict(formatting_fallback="plain-text"),
                                           source_ranges=[reference], logical_rows=1)]))
                segment_seq += 1
            offset += size
        submit(dict(record="publish_revision", entry_id=entry_id, revision=1,
                    truncate_segments=segment_seq, segments=[]))
        submit(dict(record="projected", source_id=source_id, entry_id=entry_id, end_byte=offset))
        targets = ((entry_id, source_id, 0), (entry_id, source_id, fixture.later_source_byte))
    if pending:
        operation += 1
        store.append_batch(capture, operation, pending)
    store.close_capture(capture, "complete")
    return targets


@pytest.fixture(scope="session")
def history_benchmark_archives(tmp_path_factory):
    """Build each archive once; each benchmark receives its own database copy."""
    archives = {}

    def get(workload):
        if workload not in archives:
            root = tmp_path_factory.mktemp("history-benchmark-" + workload)
            fixture = build_history_workload(workload)
            db, store = make_store(root)
            targets = populate_history_workload(store, fixture)
            db.close()
            archives[workload] = (root / "state.db", fixture, targets)
        return archives[workload]
    return get


async def _painted_history_frame(app):
    """End timing after the refresh callback for the restored target anchor."""
    painted = asyncio.Event()
    app.call_after_refresh(painted.set)
    app.refresh()
    await asyncio.wait_for(painted.wait(), timeout=10)


def _retained_ui_snapshot():
    # Fixture input is released before tracing starts. Include every subsequent
    # allocation site, including library caches and worker results. Diagnostic
    # sample arrays stay included, so the plateau check is conservative.
    snapshot = tracemalloc.take_snapshot()
    return snapshot, sum(statistic.size for statistic in snapshot.statistics("filename"))


def _benchmark_cpu_model():
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.exists():
        for line in cpuinfo.read_text(encoding="utf-8").splitlines():
            if line.startswith("model name"):
                return line.partition(":")[2].strip()
    return platform.processor()


def _nearest_rank_p95(samples):
    return sorted(samples)[math.ceil(len(samples) * 0.95) - 1]


@pytest.mark.slow
@pytest.mark.timeout(600)
@pytest.mark.skipif(os.environ.get("HERMES_HISTORY_BENCHMARK") != "1",
                    reason="Opt-in local latency and retained-allocation acceptance")
@pytest.mark.parametrize("measurement", ["timing", "memory"])
@pytest.mark.parametrize("workload", ["mixed-session", "large-tool", "large-assistant", "active-bash"])
@pytest.mark.parametrize("terminal_size", [(80, 24), (160, 48)])
@pytest.mark.parametrize("preparation", ["warm", "cold"])
@pytest.mark.asyncio
async def test_history_workloads_meet_local_latency_targets(
        tmp_path, history_benchmark_archives, workload, terminal_size, preparation, measurement):
    """Proposed limits require painted-frame evidence and a retained-memory plateau.

    THQ-D11: tracemalloc makes paints about four times slower, so the timing
    run asserts latency untraced and the memory run asserts the plateau traced.
    """
    from hermes_state import SessionDB
    from hermes_cli.tui.services.transcript import ArchiveWriter
    from hermes_cli.tui.transcript.store import TranscriptStore
    from tests.tui.test_transcript_window import WindowApp, setup_window
    import textual
    from hermes_cli.tui.gc_policy import freeze_startup_heap, release_startup_heap

    archive, fixture, targets = await asyncio.to_thread(history_benchmark_archives, workload)
    shutil.copyfile(archive, tmp_path / "state.db")
    db = SessionDB(tmp_path / "state.db")
    store = TranscriptStore(db, "synthetic-session", POLICY)
    resolved = []
    for entry_id, source_id, offset in targets:
        descriptor = store.lookup_entry(store.session_id, entry_id)
        # The opening fence is display grammar. Its raw byte zero resolves to
        # the first accepted code-body segment without loading the source prefix.
        segment = store.locate_segment(entry_id, descriptor["current_revision"], source_id, offset)
        assert segment is not None
        resolved.append(dict(entry_id=entry_id, source_id=source_id,
                             source_offset=offset, revision=descriptor["current_revision"], segment=segment))
    class ProductionCssWindowApp(WindowApp):
        def get_css_variables(self):
            # A copy of the memo in HermesApp.get_css_variables (hermes_cli/tui/app.py), which owns it.
            # A plain App regenerates the design for each code row, which production does not pay.
            cached = getattr(self, "_benchmark_css_variables", None)
            if cached is None or cached[0] != self.theme:
                cached = self._benchmark_css_variables = (self.theme, super().get_css_variables())
            return cached[1]

        def on_mount(self):
            # The same call as HermesApp.on_mount (hermes_cli/tui/app.py), which owns it (THQ-D13).
            self.call_after_refresh(freeze_startup_heap)

        def on_unmount(self):
            release_startup_heap()

    app, producer, workspace = ProductionCssWindowApp(), None, None
    samples, cycle_retained, accounting = [[], []], [], []
    from hermes_cli.tui.animation import FRAME_POLICY
    frame_period = 1 / FRAME_POLICY.hz
    frame_gaps, measuring, ticker = [[], []], None, None

    async def frame_ticker():
        # THQ-D6: a small animation asks for a frame on each FRAME_POLICY tick.
        animated, deadline = app.query_one("#live"), time.monotonic()
        while True:
            deadline += frame_period
            await asyncio.sleep(max(0.0, deadline - time.monotonic()))
            if time.monotonic() > deadline + frame_period:
                deadline = time.monotonic()  # A blocked loop does not owe the missed ticks.
            animated.refresh()

    def record_paints(screen):
        # The frame gap is the time between two compositor paints during one timed movement.
        original, last = screen._compositor_refresh, [None]
        def painted():
            now = time.monotonic()
            if measuring is None:
                last[0] = None
            else:
                if last[0] is not None:
                    frame_gaps[measuring].append((now - last[0]) * 1000)
                last[0] = now
            return original()
        screen._compositor_refresh = painted
    first_snapshot_path = tmp_path / "cycle-one.tracemalloc"
    allocation_growth = []
    benchmark_error = None
    traced = measurement == "memory"
    if traced:
        tracemalloc.start()
    try:
        async with app.run_test(size=terminal_size):
            window, service = await setup_window(app, store)
            if workload == "active-bash":
                await asyncio.to_thread(store.open_capture, "synthetic-bash-capture")
                producer = ArchiveWriter(store, "synthetic-bash-capture")
                workspace = service.ledger.reserve("benchmark-bash-workspace", POLICY.projection_workspace_bytes(1), widgets=1)
                opening_receipt = producer.submit([dict(record="entry", entry_id="bash-entry", kind="bash"),
                                 dict(record="source", source_id="bash-source", source_type="bash",
                                      recovery_entry_id="bash-entry", display_selection="display")])
                await asyncio.to_thread(opening_receipt.result, 10)
            for target in resolved:
                assert await window.seek(target["entry_id"], source_id=target["source_id"],
                                         byte_offset=target["source_offset"])
                await _painted_history_frame(app)
            first = resolved[0]
            assert await window.seek(first["entry_id"], source_id=first["source_id"], byte_offset=first["source_offset"])
            await _painted_history_frame(app)
            initial_anchor = dict(vars(window.anchor)) if window.anchor is not None else None
            bash_seq = 0
            record_paints(app.screen)
            ticker = asyncio.create_task(frame_ticker())
            for movement in range(1, 201):
                target = resolved[movement % 2]
                if preparation == "cold":
                    await window.evict_caches()
                measuring = (movement - 1) // 100
                started = time.monotonic()
                await window.scroll_to_locator(target)
                assert window.last_navigation_event == ("scroll", None)
                await _painted_history_frame(app)
                elapsed = (time.monotonic() - started) * 1000
                measuring = None
                view = window.views.get(target["entry_id"])
                assert view is not None and view.is_mounted
                assert any(segment["segment_seq"] == target["segment"] for segment in view.segments)
                target_body = next(widget for widget in view.walk_children()
                                   if getattr(widget, "_history_segment", {}).get("segment_seq") == target["segment"])
                assert target_body.region.overlaps(window.panel.content_region)
                assert window.anchor.entry_id == target["entry_id"]
                samples[(movement - 1) // 100].append(elapsed)
                emission = fixture.bash_after_movement(movement) if producer is not None else None
                if emission is not None:
                    start_byte = bash_seq * fixture.bash_line_bytes
                    bash_seq += 1
                    revision = bash_seq
                    reference = dict(source_id="bash-source", start_byte=start_byte,
                                     end_byte=start_byte + fixture.bash_line_bytes)
                    receipt = producer.submit([
                        dict(record="chunk", source_id="bash-source", chunk_seq=bash_seq - 1,
                             start_byte=start_byte, text=emission),
                        dict(record="stage_revision", entry_id="bash-entry", revision=revision,
                             sealed=False, inherit=True, metadata={}, ranges=[reference]),
                        dict(record="stage_segment", entry_id="bash-entry", revision=revision,
                             segments=[dict(segment_id=f"bash-segment-{bash_seq}", segment_seq=bash_seq - 1,
                                            text=emission, logical_rows=1, source_ranges=[reference])]),
                        dict(record="publish_revision", entry_id="bash-entry", revision=revision, segments=[]),
                        dict(record="projected", source_id="bash-source", entry_id="bash-entry",
                             end_byte=reference["end_byte"]),
                    ])
                    await asyncio.to_thread(receipt.result, 10)
                    window.schedule()
                    await window.task
                    await _painted_history_frame(app)
                ledger = service.ledger
                widget_count = sum(1 for view in window.views.values() for _widget in view.walk_children()) + len(window.views) + 4
                assert widget_count <= ledger.widgets
                assert ledger.widgets <= store.policy.mounted_widget_limit
                assert ledger.payload_bytes <= store.policy.resident_payload_bytes
                assert ledger.metadata <= store.policy.metadata_cache_entries
                queue_bytes = producer.pending_bytes if producer is not None else 0
                assert queue_bytes <= store.policy.writer_queue_bytes
                accounting.append(dict(payload=ledger.payload_bytes, widgets=ledger.widgets,
                                       metadata=ledger.metadata, queue=queue_bytes))
                if movement in (100, 200):
                    gc.collect()
                if traced and movement in (100, 200):
                    snapshot, retained = _retained_ui_snapshot()
                    cycle_retained.append(retained)
                    if movement == 100:
                        snapshot.dump(str(first_snapshot_path))
                    else:
                        first_snapshot = tracemalloc.Snapshot.load(str(first_snapshot_path))
                        allocation_growth = [dict(traceback=str(item.traceback),
                                                  size_diff=item.size_diff, count_diff=item.count_diff,
                                                  size=item.size, count=item.count)
                                             for item in snapshot.compare_to(first_snapshot, "lineno")[:20]]
                        del first_snapshot
                    del snapshot
            assert all(len(cycle) == 100 for cycle in samples)
            if producer is not None:
                assert bash_seq == fixture.bash_lines
                assert await asyncio.to_thread(producer.finish, time.monotonic() + 10)
                producer = None
                workspace.release()
                workspace = None
            window.close()
            for task in (window.task, getattr(window, '_slot_worker_task', None),
                         window._geometry_writer_task):
                if task is not None:
                    try:
                        await task
                    except asyncio.CancelledError:
                        # Close cancels reconciliation; its worker acknowledgment releases the charge.
                        pass
            assert service.ledger.payload_bytes == 0
    except BaseException as error:
        benchmark_error = type(error).__name__
        raise
    finally:
        if ticker is not None:
            ticker.cancel()
        if producer is not None:
            await asyncio.to_thread(producer.finish, time.monotonic() + 10)
        if workspace is not None:
            workspace.release()
        traced_current, traced_peak = tracemalloc.get_traced_memory() if traced else (None, None)
        if traced:
            tracemalloc.stop()
        db.close()
        results_root = Path(os.environ.get("HERMES_HISTORY_BENCHMARK_RESULTS", str(tmp_path)))
        results_root.mkdir(parents=True, exist_ok=True)
        result = dict(workload=workload, fixture=vars(fixture), mode="windowed",
                      terminal_size=terminal_size, preparation=preparation, targets=resolved,
                      event_contract="Scrollbar frozen range cursor",
                      measurement=measurement,
                      acceptance_complete=(len(samples[1]) == 100 and benchmark_error is None
                                           and (all(_nearest_rank_p95(cycle) <= (WARM_NAVIGATION_P95_MS if preparation == "warm" else COLD_NAVIGATION_P95_MS)
                                                    for cycle in samples) if not traced
                                                else len(cycle_retained) == 2
                                                and cycle_retained[1] - cycle_retained[0]
                                                <= store.policy.resident_payload_bytes * 0.05 + 1024 * 1024)),
                      initial_anchor=locals().get("initial_anchor"), samples_ms=samples,
                      p95_ms=[_nearest_rank_p95(cycle) if cycle else None for cycle in samples],
                      frame_period_ms=frame_period * 1000,
                      frame_gap_max_ms=[max(cycle) if cycle else None for cycle in frame_gaps],
                      frame_gap_p99_ms=[sorted(cycle)[math.ceil(len(cycle) * 0.99) - 1] if cycle else None
                                        for cycle in frame_gaps],
                      dropped_frames=[sum(gap > frame_period * 1500 for gap in cycle) for cycle in frame_gaps],
                      cycle_retained_bytes=cycle_retained, allocation_growth_top20=allocation_growth, traced_current=traced_current,
                      traced_peak=traced_peak, accounting=accounting,
                      rss_peak_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024,
                      allocation_scope="All allocation sites after fixture producer input is released; includes Textual, Rich, workers, DB adapter, and benchmark sample arrays conservatively; no unexplained growth subtraction",
                      python=sys.version, textual=textual.__version__, machine=platform.machine(),
                      cpu=_benchmark_cpu_model(), logical_cpus=os.cpu_count(),
                      physical_memory_bytes=os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES"),
                      revision=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                      working_tree_clean=not subprocess.check_output(["git", "status", "--porcelain"], text=True).strip(),
                      error=benchmark_error)
        name = f"{workload}-{terminal_size[0]}x{terminal_size[1]}-{preparation}-{measurement}.json"
        (results_root / name).write_text(json.dumps(result, indent=2), encoding="utf-8")
    if traced:
        growth_limit = store.policy.resident_payload_bytes * 0.05 + 1024 * 1024
        assert cycle_retained[1] - cycle_retained[0] <= growth_limit
    else:
        latency_limit = WARM_NAVIGATION_P95_MS if preparation == "warm" else COLD_NAVIGATION_P95_MS
        assert all(_nearest_rank_p95(cycle) <= latency_limit for cycle in samples)


def test_regression_bullet_list_keeps_formatting_without_plain_fallback(tmp_path):
    """A bullet list must not show 'Formatting fallback · plain text': users lose all prose styling."""
    db, service = make_capture(tmp_path)
    try:
        service.begin_turn("synthetic question")
        service.write_assistant("# Title\n\n**Bold** and `code`\n\n- one\n- two\n")
        service.flush_assistant()
        segments = []
        for descriptor in entries(service):
            if descriptor["kind"] != "prose":
                continue
            segments.extend(service.store.read_segments(descriptor["entry_id"],
                descriptor["current_revision"], None, POLICY.read_page_bytes).records)
        assert segments
        assert not any(s["continuation"].get("formatting_fallback") for s in segments)
        assert "• one" in "".join(s["text"] for s in segments)
    finally:
        finish(db, service)


def test_regression_plain_fallback_joins_stream_tokens_into_few_segments(tmp_path):
    """Token-sized fallback segments render one per row with a repeated label: the answer becomes unreadable."""
    db, service = make_capture(tmp_path)
    try:
        text = "".join(f"tok{i}, " for i in range(800))
        service.begin_turn("synthetic question")
        for start in range(0, len(text), 5):
            service.write_assistant(text[start:start + 5])
        service.flush_assistant()
        segments = []
        for descriptor in entries(service):
            if descriptor["kind"] != "prose":
                continue
            segments.extend(service.store.read_segments(descriptor["entry_id"],
                descriptor["current_revision"], None, POLICY.read_page_bytes).records)
        assert any(s["continuation"].get("formatting_fallback") for s in segments)
        assert len(segments) < len(text) // 200
        assert "".join(s["text"] for s in segments) == text
    finally:
        finish(db, service)


def test_regression_long_line_fallback_ends_at_newline_and_keeps_later_formatting(tmp_path):
    """One over-long line must not strip formatting from the rest of the answer."""
    db, service = make_capture(tmp_path)
    try:
        long_line = "".join(f"tok{i}, " for i in range(800)) + "\n"
        text = f"{long_line}\n**Bold** after\n\n- one\n- two\n"
        service.begin_turn("synthetic question")
        for start in range(0, len(text), 5):
            service.write_assistant(text[start:start + 5])
        service.flush_assistant()
        segments = []
        for descriptor in entries(service):
            if descriptor["kind"] != "prose":
                continue
            segments.extend(service.store.read_segments(descriptor["entry_id"],
                descriptor["current_revision"], None, POLICY.read_page_bytes).records)
        fallback = [s for s in segments if s["continuation"].get("formatting_fallback")]
        plain = [s for s in segments if not s["continuation"].get("formatting_fallback")]
        assert "".join(s["text"] for s in fallback).startswith("tok0, ")
        assert any("Bold" in s["text"] for s in plain)
        assert any("• one" in s["text"] for s in plain)
    finally:
        finish(db, service)
