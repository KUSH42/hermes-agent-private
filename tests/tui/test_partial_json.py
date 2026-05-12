"""Tests for PartialJSONCodeExtractor, including the reset() method (CRL-4).

All tests use direct instantiation — no Textual app or mocking needed.
"""
from __future__ import annotations


class TestReset:
    def test_reset_clears_buffer(self):
        """After feed() populates _buf and _state, reset() returns extractor to initial state."""
        from hermes_cli.tui.partial_json import PartialJSONCodeExtractor

        extractor = PartialJSONCodeExtractor(field="code")
        # Feed partial JSON that puts us past "seek" but not into in_string yet.
        extractor.feed('{"code"')
        # _buf may vary but _state should have advanced past "seek"
        assert extractor._state != "done"  # sanity

        extractor.reset()

        assert extractor._buf == ""
        assert extractor._state == "seek"

    def test_reset_mid_string_state(self):
        """Feed partial JSON until _state=='in_string', then reset zeroes all 4 fields."""
        from hermes_cli.tui.partial_json import PartialJSONCodeExtractor

        extractor = PartialJSONCodeExtractor(field="code")
        # Drive the state machine into in_string by feeding the opening of the field value.
        extractor.feed('{"code": "hello')
        assert extractor._state == "in_string", (
            f"Expected in_string after partial feed, got {extractor._state!r}"
        )

        extractor.reset()

        assert extractor._buf == "", "_buf must be empty after reset"
        assert extractor._state == "seek", "_state must be 'seek' after reset"
        assert extractor._escape_next is False, "_escape_next must be False after reset"
        assert extractor._unicode_buf == "", "_unicode_buf must be empty after reset"

    def test_post_reset_decodes_fresh_json(self):
        """After reaching state='done', reset() allows extraction of a second field value."""
        from hermes_cli.tui.partial_json import PartialJSONCodeExtractor

        extractor = PartialJSONCodeExtractor(field="code")
        # Feed a complete JSON chunk; extractor reaches state="done".
        result1 = extractor.feed('{"code": "first"}')
        assert result1 == "first"
        assert extractor._state == "done"

        extractor.reset()

        # Feed a fresh JSON chunk after reset; must decode correctly.
        result2 = extractor.feed('{"code": "second"}')
        assert result2 == "second", (
            f"Expected 'second' after reset+re-feed, got {result2!r}"
        )
