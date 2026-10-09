"""Reading anchors identify source content rather than fractional scroll heights."""
from hermes_cli.tui.transcript.anchor import LogicalAnchor, resolve_anchor, row_offsets


def segment(sequence=0, source="synthetic-source", start=0, text="abcdefghij"):
    return dict(segment_seq=sequence, text=text, source_ranges=[dict(source_id=source, start_byte=start, end_byte=start + len(text.encode()))])


def test_page_replacement_preserves_reading_position():
    """Page order changes cannot change a saved source position or screen row."""
    anchor = LogicalAnchor("entry", "synthetic-source", 5, viewport_row=3)
    descriptor = {"entry_id": "entry"}
    assert resolve_anchor(anchor, descriptor, [segment()], 5) == (0, 1)
    assert resolve_anchor(anchor, descriptor, [segment(9, "other"), segment()], 5) == (0, 3)
    assert anchor.viewport_row == 3


def test_resize_rewrap_preserves_source_anchor():
    """Rewrapping and collapse preserve source identity without reopening hidden bodies."""
    anchor = LogicalAnchor("entry", "synthetic-source", 7, viewport_row=2)
    descriptor = {"entry_id": "entry"}
    assert resolve_anchor(anchor, descriptor, [segment()], 5) == (0, 1)
    assert resolve_anchor(anchor, descriptor, [segment()], 10) == (0, 0)
    assert resolve_anchor(anchor, descriptor, [segment(source="final-result")], 5) == (None, 0)
    assert resolve_anchor(anchor, descriptor, [segment()], 5, body_visible=False) == (None, 0)
    free = LogicalAnchor("entry", segment_key=3)
    assert resolve_anchor(free, descriptor, [segment(3)], 5) == (3, 0)
    assert resolve_anchor(free, descriptor, [segment(4)], 5) == (None, 0)


def test_history_reading_survives_live_append():
    """Appending later ranges cannot move an existing reading source anchor."""
    anchor = LogicalAnchor("entry", "synthetic-source", 5)
    before = resolve_anchor(anchor, {"entry_id": "entry"}, [segment()], 5)
    after = resolve_anchor(anchor, {"entry_id": "entry"}, [segment(), segment(1, start=10)], 5)
    assert before == after


def test_spacer_changes_cannot_attach_live_following():
    """Source identity does not depend on changing estimated spacer heights."""
    anchor = LogicalAnchor("entry", "synthetic-source", 5, viewport_row=2)
    for estimate in (1, 100, 10000):
        assert resolve_anchor(anchor, {"entry_id": "entry"}, [segment()], 5) == (0, 1)
        assert anchor.viewport_row == 2


def test_estimated_seek_loads_target_without_whole_session_read():
    """UTF-8 offsets and wide glyphs resolve from only the target segment."""
    text = "界🙂\txyz"
    offsets = row_offsets(text, 4)
    assert offsets[0] == 0
    assert all(text.encode()[:offset].decode("utf-8") is not None for offset in offsets)
    anchor = LogicalAnchor("entry", "synthetic-source", 1004)
    assert resolve_anchor(anchor, {"entry_id": "entry"}, [segment(start=1000, text=text)], 4)[0] == 0


def test_read_failure_preserves_range_for_retry():
    """Missing body data preserves the immutable logical anchor for a later retry."""
    anchor = LogicalAnchor("entry", "synthetic-source", 5, viewport_row=2)
    assert resolve_anchor(anchor, {"entry_id": "entry"}, [], 5) == (None, 0)
    assert resolve_anchor(anchor, {"entry_id": "entry"}, [segment()], 5) == (0, 1)
    assert anchor.source_byte_offset == 5


def test_transformed_prose_anchor_uses_accepted_raw_source_map(tmp_path):
    """Bold, color, and link bytes must not shift a reading anchor into removed markup."""
    from hermes_cli.tui.transcript.anchor import segment_position, source_offset_at
    from tests.tui.test_transcript_capture import make_capture, entries, finish
    db, service = make_capture(tmp_path)
    raw = "Before **bold界**.\nThen \x1b[31mred\x1b[0m.\nLink \x1b]8;;https://example.test\x1b\\link🙂\x1b]8;;\x1b\\.\n"
    found = set()
    try:
        service.begin_turn("synthetic question")
        service.write_assistant(raw)
        source_id = service._assistant_source
        service.flush_assistant()
        for descriptor in entries(service):
            if descriptor["kind"] != "prose":
                continue
            page = service.store.read_segments(descriptor["entry_id"], descriptor["current_revision"], None, service.store.policy.read_page_bytes)
            for accepted in page.records:
                encoded = accepted["text"].encode()
                for term in ("bold界", "red", "link🙂"):
                    projected = encoded.find(term.encode())
                    if projected < 0:
                        continue
                    found.add(term)
                    raw_offset = raw.encode().index(term.encode())
                    assert source_offset_at(accepted, projected, source_id) == raw_offset
                    for width in (5, 80):
                        expected_row = max(index for index, offset in enumerate(row_offsets(accepted["text"], width)) if offset <= projected)
                        assert segment_position(accepted, source_id, raw_offset, width) == expected_row
                        anchor = LogicalAnchor(descriptor["entry_id"], source_id, raw_offset)
                        assert resolve_anchor(anchor, descriptor, [accepted], width) == (accepted["segment_seq"], expected_row)
                    assert segment_position(accepted, "different-source", raw_offset, 5) is None
        assert found == {"bold界", "red", "link🙂"}
    finally:
        finish(db, service)


def test_legacy_transformed_source_without_map_anchors_the_entry_header():
    """Older unequal source spans must preserve the entry instead of inventing raw bytes."""
    from hermes_cli.tui.transcript.anchor import segment_position, source_offset_at
    legacy = segment(text="bold")
    legacy["source_ranges"][0]["end_byte"] = len("**bold**".encode())
    assert source_offset_at(legacy, 2) is None
    assert segment_position(legacy, "synthetic-source", 4, 5) is None
    anchor = LogicalAnchor("entry", "synthetic-source", 4, viewport_row=3)
    assert resolve_anchor(anchor, {"entry_id": "entry"}, [legacy], 5) == (None, 0)
    assert anchor.viewport_row == 3


def test_nearest_anchor_scans_each_projection_row_index_once():
    """Resolving a removed fence must not wrap the same source segment twice."""
    from unittest.mock import patch
    accepted = segment(start=8, text="readable")
    anchor = LogicalAnchor("entry", "synthetic-source", 0)
    with patch("hermes_cli.tui.transcript.anchor.row_offsets", wraps=row_offsets) as wrap:
        assert resolve_anchor(anchor, {"entry_id": "entry"}, [accepted], 4) == (0, 0)
        wrap.assert_called_once_with("readable", 4)
