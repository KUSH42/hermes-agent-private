"""Lazy immutable action snapshots for bounded copy and streaming export."""

from __future__ import annotations

from dataclasses import dataclass, replace
from contextlib import aclosing

from .copy import _worker
from .store import TranscriptStore
from .navigation import ArchiveLocator
from .anchor import projection_offset_at


def selected_projection(segment, item, snapshot):
    """Map source endpoints through the archive's canonical byte-map owner."""
    text = segment["text"]
    begin, end = 0, len(text.encode("utf-8"))
    for endpoint, is_start in ((snapshot.start, True), (snapshot.end, False)):
        if endpoint is None or (endpoint.source_session_id, endpoint.entry_id) != (
            item["source_session_id"],
            item["entry_id"],
        ):
            continue
        ranges = [
            reference
            for reference in segment.get("source_ranges", ())
            if reference["source_id"] == endpoint.source_id
        ]
        if not ranges:
            raise RuntimeError("Selection projection source missing")
        low, high = (
            min(r["start_byte"] for r in ranges),
            max(r["end_byte"] for r in ranges),
        )
        offset = endpoint.source_byte_offset
        if (is_start and offset >= high) or (not is_start and offset <= low):
            return ""
        if (is_start and offset <= low) or (not is_start and offset >= high):
            continue
        projected = projection_offset_at(segment, endpoint.source_id, offset)
        if projected is None:
            raise RuntimeError("Selection projection endpoint unavailable")
        if is_start:
            begin = projected
        else:
            end = projected
    return text.encode("utf-8")[begin:end].decode("utf-8")


@dataclass(frozen=True)
class ReasoningSourceTarget:
    root_id: str
    source_session_id: str
    reference_id: str
    read_token: tuple
    source_id: str | None = None
    cutoff: int | None = None
    extent: int | None = None


@dataclass(frozen=True)
class CopySnapshot:
    session_id: str
    cutoff: int
    generation: int
    entries: tuple[str, ...] | None = None
    turn_id: str | None = None
    code_only: bool = False
    prose_only: bool = False
    source_copy: bool = False
    start: ArchiveLocator | None = None
    end: ArchiveLocator | None = None
    incomplete: bool = False
    incomplete_accepted: bool = False
    raw: bool = False
    reasoning_source: ReasoningSourceTarget | None = None

    @classmethod
    def freeze(
        cls,
        service,
        entries=None,
        *,
        turn_id=None,
        code_only=False,
        source_copy=False,
        start=None,
        end=None,
        raw=False,
        reasoning_source=None,
    ):
        store = service.store
        if reasoning_source is not None:
            if entries is not None or turn_id is not None or code_only or source_copy or start is not None or end is not None or raw:
                raise ValueError("Reasoning source requires an exclusive copy target")
            if not isinstance(reasoning_source, ReasoningSourceTarget):
                reasoning_source = ReasoningSourceTarget(*reasoning_source)
            if reasoning_source.read_token[0] != store.session_id:
                raise ValueError("Reasoning target belongs to another viewing session")
        if (start is None) != (end is None):
            raise ValueError("Selection requires two logical endpoints")
        if start is not None and (start.source_id is None or end.source_id is None):
            raise ValueError("Selection endpoints require source identity")
        return cls(
            store.session_id,
            reasoning_source.read_token[2] if reasoning_source else store.db.transcript_cutoff(store.session_id),
            service.generation,
            entries,
            turn_id,
            code_only,
            turn_id is not None and not source_copy,
            source_copy,
            start,
            end,
            store.db.transcript_has_gap(store.session_id),
            False,
            raw,
            reasoning_source,
        )

    def valid(self, service):
        return (
            not service.closed
            and self.generation == service.generation
            and self.session_id == service.store.session_id
        )


async def resolve_snapshot(service, snapshot):
    """Freeze a complete source before clipboard admission or an export offer."""
    target = snapshot.reasoning_source
    if target is None or target.source_id is not None:
        return snapshot
    charge = service.ledger.reserve("reasoning-copy-target", service.store.policy.read_page_bytes, metadata=2)
    try:
        resolved = await _worker(service.store.reasoning_target, target.root_id,
            target.source_session_id, target.reference_id, target.read_token)
        if resolved is None:
            raise RuntimeError("Reasoning source unavailable")
        return replace(snapshot, reasoning_source=ReasoningSourceTarget(**resolved))
    finally:
        charge.release()

async def snapshot_plan(service, snapshot):
    """Keep one descriptor page, including ancestry checks, resident at a time."""
    store, policy, ledger = (
        service.store,
        service.policy if hasattr(service, "policy") else service.store.policy,
        service.ledger,
    )
    cursor = None
    charge = ledger.reserve(
        "snapshot-plan", policy.read_page_bytes, metadata=policy.page_entries
    )
    try:
        if snapshot.reasoning_source is not None:
            snapshot = await resolve_snapshot(service, snapshot)
            target = snapshot.reasoning_source
            if snapshot.valid(service):
                yield dict(entry_id=target.root_id, source_session_id=target.source_session_id,
                    revision=None, last_segment_seq=-1, content_bytes=target.extent,
                    sources=[dict(source_id=target.source_id, end_byte=target.extent)])
            return
        start_seq, end_seq = None, None
        for entry_id in snapshot.entries or ():
            if (
                await _worker(
                    store.db.transcript_view_lookup,
                    snapshot.session_id,
                    entry_id,
                    None,
                    None,
                    snapshot.cutoff,
                )
                is None
            ):
                raise RuntimeError("Archive snapshot target missing")
        if snapshot.start is not None:
            boundaries = []
            for locator in (snapshot.start, snapshot.end):
                descriptor = await _worker(
                    store.db.transcript_view_lookup,
                    snapshot.session_id,
                    locator.entry_id,
                    locator.source_session_id,
                    locator.revision,
                    snapshot.cutoff,
                )
                if descriptor is None:
                    raise RuntimeError("Selection snapshot endpoint missing")
                boundaries.append(descriptor["entry_seq"])
            start_seq, end_seq = boundaries
            if (start_seq, snapshot.start.source_byte_offset) > (
                end_seq,
                snapshot.end.source_byte_offset,
            ):
                raise ValueError("Selection endpoints must be ordered")
        lineage_cursor = None
        while True:
            lineage = await _worker(
                store.db.transcript_lineage_page,
                snapshot.session_id,
                lineage_cursor,
                policy.page_entries,
            )
            if any(item["missing"] or item["cycle"] for item in lineage["records"]):
                raise RuntimeError("Archive ancestry unavailable")
            if not lineage["has_more"]:
                break
            lineage_cursor = lineage["cursor"]
        while snapshot.valid(service):
            result = await _worker(
                store.db.transcript_copy_page,
                snapshot.session_id,
                snapshot.cutoff,
                cursor,
                policy.page_entries,
                policy.read_page_bytes,
                snapshot.entries,
                snapshot.turn_id,
                snapshot.code_only,
                snapshot.prose_only,
                snapshot.source_copy,
                snapshot.raw,
            )
            if not snapshot.valid(service):
                return
            if result["status"] != "ok":
                raise RuntimeError("Archive snapshot unavailable")
            for item in result["records"]:
                if start_seq is not None:
                    descriptor = await _worker(
                        store.db.transcript_view_lookup,
                        snapshot.session_id,
                        item["entry_id"],
                        item["source_session_id"],
                        item["revision"],
                        snapshot.cutoff,
                    )
                    if descriptor is None:
                        raise RuntimeError("Selection snapshot entry missing")
                    if not start_seq <= descriptor["entry_seq"] <= end_seq:
                        continue
                yield item
            if not result["has_more"]:
                break
            if result["cursor"] == cursor:
                raise RuntimeError("Archive snapshot made no progress")
            cursor = result["cursor"]
            result = None
    finally:
        charge.release()


async def snapshot_text(service, snapshot):
    """Read frozen high-water ranges; no complete-source materialization."""
    policy = service.store.policy
    first = True
    async with aclosing(snapshot_plan(service, snapshot)) as plan:
        async for item in plan:
            if not first:
                yield "\n"
            first = False
            store = (
                service.store
                if item["source_session_id"] == service.store.session_id
                else TranscriptStore(
                    service.store.db, item["source_session_id"], policy
                )
            )
            charge = service.ledger.reserve("snapshot-source", policy.read_page_bytes)
            try:
                if item["sources"]:
                    for source in item["sources"]:
                        offset, end_byte = 0, source["end_byte"]
                        for endpoint, is_start in (
                            (snapshot.start, True),
                            (snapshot.end, False),
                        ):
                            if endpoint is not None and (
                                item["source_session_id"],
                                item["entry_id"],
                            ) == (endpoint.source_session_id, endpoint.entry_id):
                                if source["source_id"] != endpoint.source_id:
                                    raise RuntimeError(
                                        "Selection source identity changed"
                                    )
                                if endpoint.source_byte_offset > end_byte:
                                    raise RuntimeError(
                                        "Selection source endpoint missing"
                                    )
                                if is_start:
                                    offset = endpoint.source_byte_offset
                                else:
                                    end_byte = endpoint.source_byte_offset
                        while offset < end_byte and snapshot.valid(service):
                            page = await _worker(
                                store.read_source_bounded,
                                source["source_id"],
                                offset,
                                policy.read_page_bytes,
                                end_byte=end_byte,
                            )
                            if (
                                page.status != "ok"
                                or not page.records
                                or page.cursor <= offset
                            ):
                                raise RuntimeError("Archive snapshot source missing")
                            for record in page.records:
                                yield record["text"]
                            offset = page.cursor
                            page = None
                else:
                    cursor = None
                    while snapshot.valid(service):
                        page = await _worker(
                            store.read_segments,
                            item["entry_id"],
                            item["revision"],
                            cursor,
                            policy.read_page_bytes,
                        )
                        if page.status != "ok":
                            raise RuntimeError("Archive snapshot projection missing")
                        if item["last_segment_seq"] >= 0 and not page.records:
                            raise RuntimeError(
                                "Archive snapshot projection disappeared"
                            )
                        for segment in page.records:
                            if segment["segment_seq"] <= item["last_segment_seq"]:
                                yield selected_projection(segment, item, snapshot)
                        if not page.has_more or (
                            page.records
                            and page.records[-1]["segment_seq"]
                            >= item["last_segment_seq"]
                        ):
                            break
                        cursor = page.cursor
                        page = None
            finally:
                charge.release()
