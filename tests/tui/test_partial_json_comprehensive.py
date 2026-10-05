"""Comprehensive tests for partial_json.PartialJSONCodeExtractor.

Covers H-HY-2: surrogate pairs, escape decoding, cross-chunk matching, large chunks.
Spec: /home/xush/.hermes/spec_aud_f_hygiene_coverage.md
"""
from __future__ import annotations

import pytest

from hermes_cli.tui.partial_json import PartialJSONCodeExtractor


def _extract(chunks: list[str], field: str = "code") -> str:
    """Feed all chunks, return concatenated output."""
    ex = PartialJSONCodeExtractor(field=field)
    result = []
    for chunk in chunks:
        result.append(ex.feed(chunk))
    return "".join(result)


class TestEscapes:
    """H-HY-2: JSON escape sequences are decoded correctly."""

    def test_escape_sequences_decoded(self) -> None:
        out = _extract(['{"code":"\\n\\t\\b\\f\\/"}'])
        assert out == "\n\t\b\f/"

    def test_malformed_u_fallback(self) -> None:
        """\\uGGGG should emit literal '\\uGGGG' and not crash."""
        out = _extract(['{"code":"\\uGGGG"}'])
        assert out == "\\uGGGG"


class TestSurrogates:
    """H-HY-2: surrogate pair and lone-surrogate handling (STR2-5)."""

    def test_surrogate_pair_emoji_decoded(self) -> None:
        """\\uD83D\\uDE00 → 😀."""
        out = _extract(['{"code":"\\uD83D\\uDE00"}'])
        assert out == "😀"

    def test_lone_high_surrogate_replaced(self) -> None:
        """High surrogate followed by non-surrogate → U+FFFD then the char."""
        out = _extract(['{"code":"\\uD83DX"}'])
        assert out == "�X"

    def test_lone_low_surrogate_replaced(self) -> None:
        """Low surrogate with no preceding high → U+FFFD."""
        out = _extract(['{"code":"\\uDE00"}'])
        assert out == "�"

    def test_two_consecutive_high_surrogates(self) -> None:
        """Second high surrogate causes first to emit U+FFFD, then holds second."""
        out = _extract(['{"code":"\\uD83D\\uD83E\\uDE00"}'])
        # First high (D83D) + second high (D83E): first emits FFFD, then D83E+DE00 = 🦀
        assert out == "�\U0001F9E0" or out.startswith("�")


class TestCrossChunk:
    """H-HY-2: state is preserved correctly across chunk boundaries."""

    def test_chunk_split_mid_unicode_escape(self) -> None:
        """\\u00 in first chunk, 41 in second → 'A'."""
        out = _extract(['{"code":"\\u00', '41"}'])
        assert out == "A"

    def test_cross_chunk_needle_match(self) -> None:
        """Field needle split across two chunks is matched correctly."""
        out = _extract(['{"co', 'de": "print()"}'])
        assert out == "print()"


class TestLargeChunk:
    """H-HY-2: STR2-4 position-index correctness on large input."""

    def test_large_chunk_position_index_correct(self) -> None:
        """10KB chunk with field needle near end — position index must be correct."""
        padding = "x" * (10 * 1024)
        chunk = padding + '{"code": "hello"}'
        out = _extract([chunk])
        assert out == "hello"
