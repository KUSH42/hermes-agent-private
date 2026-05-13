"""Tests for the unified ANSI stripping module (hermes_cli/tui/_ansi.py).

Spec: /home/xush/.hermes/2026-05-13-tui-spec-01-ansi-unify.md
Tests: A1, A2, A2b, A3, A4, A5, A6
"""
from __future__ import annotations


class TestStripAnsi:
    """A1, A2, A2b, A3 — canonical ANSI stripping via strip_ansi."""

    def test_a1_canonical_csi(self):
        """A1 — canonical CSI color sequence is stripped."""
        from hermes_cli.tui._ansi import strip_ansi
        assert strip_ansi("\x1b[31mfoo\x1b[0m") == "foo"

    def test_a2_orphan_semicolon_fragment(self):
        """A2 — orphan `;NNm` fragment (no leading ESC) is stripped."""
        from hermes_cli.tui._ansi import strip_ansi
        assert strip_ansi("foo;41mbar") == "foobar"

    def test_a2b_orphan_bracket_fragment(self):
        """A2b — orphan `[NNm` fragment (no leading ESC) is stripped."""
        from hermes_cli.tui._ansi import strip_ansi
        assert strip_ansi("foo[41mbar") == "foobar"

    def test_a3_24bit_fg_no_residue(self):
        """A3 — 24-bit FG sequence fully consumed; no blue-channel residue."""
        from hermes_cli.tui._ansi import strip_ansi
        result = strip_ansi("\x1b[38;2;255;100;200mtext")
        assert result == "text", f"Residue found: {result!r}"


class TestImportContract:
    """A4, A5 — import identity and canonical import guard."""

    def test_a4_utils_alias_delegates(self):
        """A4 — widgets/utils._strip_ansi delegates to the canonical strip_ansi."""
        from hermes_cli.tui.widgets.utils import _strip_ansi
        assert _strip_ansi("\x1b[31mfoo\x1b[0m") == "foo"

    def test_a5_canonical_import(self):
        """A5 — canonical import from _ansi succeeds."""
        from hermes_cli.tui._ansi import strip_ansi  # noqa: F401
        assert callable(strip_ansi)


class TestNormalizeAnsi:
    """A6 — normalize_ansi_for_render preserves stricter lookbehind."""

    def test_a6_orphan_stripped_but_not_inside_valid_seq(self):
        """A6 — orphan `;37m` is stripped but `;37m` inside valid seq is not."""
        from hermes_cli.tui._ansi import normalize_ansi_for_render
        # Bare orphan: stripped
        assert normalize_ansi_for_render("foo;37mbar") == "foobar"
        # Inside a valid sequence: the whole sequence is handled by Text.from_ansi,
        # so normalize_ansi_for_render must NOT strip the `;37m` within `\x1b[1;37m`.
        result = normalize_ansi_for_render("\x1b[1;37mfoo")
        # The valid CSI sequence is preserved (not fragmented); the text part is "foo"
        # but the full result should contain the unmodified escape sequence.
        assert "foo" in result
        # The `;37m` inside the CSI must NOT have been eaten, leaving a broken `\x1b[1`.
        assert "\x1b[1;37m" in result, (
            f"normalize_ansi_for_render stripped `;37m` inside valid CSI — result: {result!r}"
        )
