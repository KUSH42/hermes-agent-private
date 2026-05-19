"""Repro test for streaming-duplication regression at wide terminal widths.

Reproduces the symptom seen at 192-col terminal: paragraphs from a long
assistant response committed once, then later re-appear as partial duplicates
at different offsets, e.g. starting mid-sentence (matching the screenshot's
'"politically targeted." It\\'s part of a deal to drop an IRS lawsuit.').

Source: /home/xush/.hermes/sessions/session_20260518_230940_ec2f50.json
(assistant response after "TOP STORIES").

The test feeds the lines through `ResponseFlowEngine.process_line` configured
with a prose width of 186 (matches the 192-col terminal minus chrome) and
asserts that `engine._log_plains` contains each substantive source paragraph
exactly once.

Pinned failure mode (proposed FM-7 — "SCP-2 tail-commit bypasses EOPD-3"):
  When the producer emits cumulative paragraph snapshots (a short paragraph
  then an extended version of the same paragraph), `_write_prose` runs
  `_guard_cumulative_prefix` *before* `commit_paragraph`. SCP-2 shrinks
  `plain` to the tail delta (`tail = plain[len(last):]`). `commit_paragraph`
  then sees only the tail, not the full prefix-extending string — the
  EOPD-3 ratchet in `commit_paragraph` cannot fire because the tail does
  not `startswith` the prior committed paragraph. The tail commits as its
  own log entry, visible to the user as a duplicate paragraph that starts
  mid-sentence.

  At narrow widths the wrap output merges the short paragraph onto two
  visual lines and the tail looks like a third continuation line; at
  192-col the short paragraph fits on one line and the tail appears as
  a distinct paragraph below — making the regression visible.

Asserted invariants (concept I-2 — exactly-once):
  1. No two committed paragraphs share a `_ring_norm` value.
  2. No paragraph is a strict prefix of another committed paragraph in the log
     (FM-4 "prefix-extension leak" via the wide-width path must not leak).
  3. Each source paragraph appears at most once in `_log_plains`.
  4. (Targeted, FM-7) For the cumulative-prefix Trump DOJ paragraph, the
     log holds exactly ONE entry that contains both "politically targeted"
     and "drop an IRS lawsuit"; the tail-only entry must not exist on its
     own.

Expected to FAIL on HEAD 712632ad3.
"""
from __future__ import annotations

import threading
from unittest.mock import MagicMock

import pytest
from rich.text import Text


# ---------------------------------------------------------------------------
# Stub prose log that records calls AND advertises a wide width to the engine's
# _get_prose_width() helper.
# ---------------------------------------------------------------------------

class _WideProseLogStub:
    """Prose log stub whose `_resolve_log_width()` cascade yields 186."""

    def __init__(self, width: int = 186) -> None:
        self.calls: list[tuple] = []
        self._content_width = width
        self.scroll_offset = MagicMock(y=0)
        self.max_scroll_y = 0

    # _resolve_log_width() probes scrollable_content_region.width first.
    @property
    def scrollable_content_region(self):
        from textual.geometry import Region
        return Region(0, 0, self._content_width, 100)

    @property
    def size(self):
        from textual.geometry import Size
        return Size(self._content_width, 100)

    def write_with_source(self, styled, plain, *a, **kw) -> None:
        self.calls.append(("wws", plain))

    def write(self, content, *a, **kw) -> None:
        self.calls.append(("write",))

    def write_inline(self, spans) -> None:
        self.calls.append(("inline",))
        return True

    def clear(self) -> None:
        self.calls.append(("clear",))

    @property
    def lines(self):
        return []


def _make_engine_wide(width: int = 186):
    """Return a ResponseFlowEngine wired to a _WideProseLogStub."""
    from hermes_cli.tui.response_flow import ResponseFlowEngine
    stub = _WideProseLogStub(width=width)
    panel = MagicMock()
    panel.app._thread_id = threading.get_ident()
    panel.app.call_from_thread = MagicMock(side_effect=lambda fn, *a, **kw: fn(*a, **kw))
    # Make panel.current_prose_log() return our stub so _sync_prose_log() does
    # not silently swap in a fresh MagicMock (which would defeat _get_prose_width).
    panel.current_prose_log = MagicMock(return_value=stub)
    # _sync_prose_log falls back to panel.response_log when type(panel) lacks
    # current_prose_log (true for plain MagicMock); wire it to the stub too.
    panel.response_log = stub
    eng = ResponseFlowEngine.__new__(ResponseFlowEngine)
    eng._init_fields()
    eng._panel = panel
    eng._prose_log = stub
    eng._tracked_prose_log = stub
    eng._skin_vars = {}
    eng._pygments_theme = "monokai"
    eng._math_enabled = False
    eng._math_renderer_mode = "unicode"
    eng._math_dpi = 150
    eng._math_max_rows = 12
    eng._mermaid_enabled = False
    eng._citations_enabled = False
    eng._emoji_registry = None
    eng._emoji_images_enabled = False
    eng._DUP_TRACE_ENABLED = False
    return eng, stub


# ---------------------------------------------------------------------------
# Source: 10-line excerpt of the assistant response from the affected session.
# Each entry is one input line as the producer streamed it (`\n`-delimited).
# Blank lines represent paragraph separators (kept as in the source).
# ---------------------------------------------------------------------------

_SOURCE_LINES: list[str] = [
    "**MAY 18, 2026 — AP NEWS RUNDOWN** :BreakingNews:",
    "",
    ":sotrue: **TOP STORIES** (the ones the normies are freaking out about)",
    "",
    ":bangbang: **San Diego Mosque Shooting** — 2 suspects are dead according to a police source. Live updates still rolling in, happened like 18 mins ago.",
    "",
    ":dollar: **Trump DOJ Drops a Cool $1.7B** — Justice Dept announced a fund to compensate Trump allies who claim they were \"politically targeted.\" It's part of a deal to drop an IRS lawsuit.",
    "",
    ":monktard: **Supreme Court Native American Voting Rights** — SCOTUS punted a big voting rights case back to the lower court instead of actually deciding anything.",
    "",
    ":coffin: **Congo Ebola Outbreak** — Rare type of Ebola, 110+ dead, they're scrambling to open more treatment centers. grim.",
    "",
    "**ELECTION SEASON** (primaries everywhere, nobody cares but the news won't shut up about it)",
    "",
    "- :soypointRight: Oregon primaries, Idaho primaries, Kentucky primaries all happening",
    "- Georgia GOP can't figure out who to run against Jon Ossoff, absolute clown car situation :clownpepe:",
    "- South Carolina redistricting — Republicans trying to gerrymander their way to a clean sweep of House seats, no cap",
]


# ---------------------------------------------------------------------------
# Helpers for the assertion phase.
# ---------------------------------------------------------------------------

def _substantive_committed(log_plains: list[str]) -> list[str]:
    """Drop blanks/HR/separator entries that legitimately appear once each."""
    out = []
    for p in log_plains:
        s = p.strip()
        if not s:
            continue
        if set(s) <= {"-", "—", "─"}:
            continue
        out.append(p)
    return out


# ---------------------------------------------------------------------------
# Test
# ---------------------------------------------------------------------------

class TestWideWidthStreamingDup:
    def test_wide_width_no_duplicate_paragraphs(self):
        """Concept I-2: each source paragraph committed exactly once at width=186."""
        eng, stub = _make_engine_wide(width=186)

        # Confirm the engine actually sees the wide width through _get_prose_width.
        assert eng._get_prose_width() == 186, (
            f"_get_prose_width must report stub's 186; got {eng._get_prose_width()}"
        )

        for line in _SOURCE_LINES:
            eng.process_line(line)
        eng.flush()

        substantive = _substantive_committed(eng._log_plains)

        # --- Invariant 1: no two committed paragraphs share a _ring_norm. ---
        from hermes_cli.tui.response_flow import _ring_norm
        norms = [_ring_norm(p) for p in substantive]
        seen: dict[str, int] = {}
        dup_pairs: list[tuple[int, int, str]] = []
        for i, n in enumerate(norms):
            if n in seen:
                dup_pairs.append((seen[n], i, substantive[i][:60]))
            else:
                seen[n] = i
        assert not dup_pairs, (
            f"FM-3/FM-4 leak: {len(dup_pairs)} ring-norm collisions in committed log "
            f"at width=186. First few: {dup_pairs[:3]}\n"
            f"Full committed log:\n" + "\n".join(f"  [{i}] {p!r}" for i, p in enumerate(substantive))
        )

        # --- Invariant 2: no committed entry is a strict prefix of a later entry. ---
        prefix_leaks: list[tuple[int, int]] = []
        for i in range(len(substantive)):
            for j in range(i + 1, len(substantive)):
                a, b = substantive[i].strip(), substantive[j].strip()
                if a and b and a != b and (b.startswith(a) or a.startswith(b)):
                    prefix_leaks.append((i, j))
        assert not prefix_leaks, (
            f"FM-4 prefix-extension leak at width=186: pairs={prefix_leaks[:3]}\n"
            f"Full committed log:\n" + "\n".join(f"  [{i}] {p!r}" for i, p in enumerate(substantive))
        )

        # --- Invariant 3: each source paragraph appears at most once. ---
        # Match by a stable substring of each source paragraph that survives
        # markdown rendering (the bolded title or the leading shortcode).
        markers = [
            "San Diego Mosque",
            "Trump DOJ Drops",
            "Supreme Court Native",
            "Congo Ebola Outbreak",
            "ELECTION SEASON",
            "Oregon primaries",
            "Georgia GOP",
            "South Carolina redistricting",
        ]
        for marker in markers:
            matches = [i for i, p in enumerate(substantive) if marker in p]
            assert len(matches) <= 1, (
                f"Paragraph containing {marker!r} committed {len(matches)} times "
                f"(indices {matches}). Concept I-2 violated.\n"
                f"Matching entries: " + "\n".join(f"  [{i}] {substantive[i]!r}" for i in matches)
            )

    def test_cumulative_prefix_tail_does_not_commit_as_orphan(self):
        """FM-7: SCP-2 must not emit a tail-only delta as an orphan log row.

        When the producer emits cumulative snapshots:
          1. ':dollar: Trump DOJ ... politically targeted."'
          2. ':dollar: Trump DOJ ... politically targeted." It\\'s part of a deal...'

        The current code runs _guard_cumulative_prefix BEFORE commit_paragraph,
        shrinking step-2's `plain` to the tail delta (' It\\'s part of a deal...').
        commit_paragraph then receives the tail, the EOPD-3 ratchet cannot fire
        (tail does not startswith prev_plain), and the tail commits as its own
        log entry — visible to the user as a duplicate that starts mid-sentence.

        Expected behaviour (I-2 exactly-once): the second snapshot must update
        the existing log entry in place (via the ratchet rewrite path), not
        append a new entry containing only the delta.
        """
        eng, stub = _make_engine_wide(width=186)
        short = (
            ':dollar: **Trump DOJ Drops a Cool $1.7B** — Justice Dept announced '
            'a fund to compensate Trump allies who claim they were '
            '"politically targeted."'
        )
        extended = short + " It's part of a deal to drop an IRS lawsuit."
        eng.process_line(short)
        eng.process_line(extended)
        eng.flush()

        substantive = _substantive_committed(eng._log_plains)

        # FM-7 assertion: there must be exactly ONE entry that holds the full
        # extended paragraph, and NO entry that is only the tail delta.
        full_matches = [
            i for i, p in enumerate(substantive)
            if "politically targeted" in p and "drop an IRS lawsuit" in p
        ]
        tail_only = [
            i for i, p in enumerate(substantive)
            if "drop an IRS lawsuit" in p and "Trump DOJ" not in p
        ]

        assert len(full_matches) == 1 and not tail_only, (
            "FM-7 reproduced: SCP-2 tail-commit bypassed EOPD-3 ratchet.\n"
            f"full_matches={full_matches}, tail_only={tail_only}\n"
            "Committed log:\n"
            + "\n".join(f"  [{i}] {p!r}" for i, p in enumerate(substantive))
        )


# ---------------------------------------------------------------------------
# FM-7 fix coverage — spec_streaming_dup_wide_width.md §H-SD-1 / §H-SD-2.
# Tests drive `_write_prose` directly to isolate the SCP-2 → commit_paragraph
# chokepoint; full-parser entry paths (e.g. _write_prose_inline_emojis) are
# out of scope per the spec.
# ---------------------------------------------------------------------------


def _wp(eng, plain: str) -> None:
    """Drive _write_prose with a Text(plain) rich-text."""
    eng._write_prose(Text(plain), plain)


class TestFM7CumulativePrefixViaWriteProse:
    """H-SD-1: SCP-2 forward-extension returns full plain, ratchet collapses."""

    def test_cumulative_prefix_collapses_via_ratchet(self):
        eng, _ = _make_engine_wide()
        _wp(eng, "alpha bravo charlie delta echo foxtrot golf hotel")
        _wp(eng, "alpha bravo charlie delta echo foxtrot golf hotel india juliet")
        substantive = _substantive_committed(eng._log_plains)
        assert len(substantive) == 1
        assert "india juliet" in substantive[0]
        assert substantive[0].startswith("alpha bravo")

    def test_cumulative_prefix_preserves_independent_lines(self):
        eng, _ = _make_engine_wide()
        _wp(eng, "alpha bravo charlie delta echo foxtrot golf hotel")
        _wp(eng, "kilo lima mike november oscar papa quebec romeo")
        substantive = _substantive_committed(eng._log_plains)
        assert len(substantive) == 2

    def test_cumulative_prefix_idempotent_re_emit_dropped(self):
        eng, _ = _make_engine_wide()
        s = "alpha bravo charlie delta echo foxtrot golf hotel india juliet"
        _wp(eng, s)
        # Forward extension to enter tracking mode, then idempotent re-emit.
        s2 = s + " kilo"
        _wp(eng, s2)
        _wp(eng, s2)  # exact repeat while tracking → drop
        substantive = _substantive_committed(eng._log_plains)
        assert len(substantive) == 1
        assert substantive[0].endswith("kilo")

    def test_cumulative_prefix_tail_delta_never_orphans(self):
        eng, _ = _make_engine_wide()
        _wp(eng, "alpha bravo charlie delta echo foxtrot golf hotel")
        _wp(eng, "alpha bravo charlie delta echo foxtrot golf hotel india juliet")
        # No committed non-blank entry may start with whitespace (orphan tail).
        for p in eng._log_plains:
            if p.strip():
                assert not p.startswith(" "), f"orphan tail committed: {p!r}"

    def test_cumulative_prefix_ring_state_after_ratchet(self):
        from hermes_cli.tui.response_flow import _ring_norm
        eng, _ = _make_engine_wide()
        short = "alpha bravo charlie delta echo foxtrot golf hotel"
        full = short + " india juliet"
        _wp(eng, short)
        _wp(eng, full)
        # Ring rotated: new norm present, old norm absent.
        assert _ring_norm(full) in eng._dup_body_ring
        assert _ring_norm(short) not in eng._dup_body_ring

    def test_three_step_cumulative_collapses_to_one_entry(self):
        eng, _ = _make_engine_wide()
        a = "alpha bravo charlie delta echo foxtrot golf hotel"
        b = a + " india juliet"
        c = b + " kilo lima"
        _wp(eng, a)
        _wp(eng, b)
        _wp(eng, c)
        substantive = _substantive_committed(eng._log_plains)
        assert len(substantive) == 1
        assert substantive[0].endswith("kilo lima")

    def test_prose_callback_receives_full_plain_not_tail(self):
        eng, _ = _make_engine_wide()
        received: list[str] = []
        eng._prose_callback = received.append
        a = "alpha bravo charlie delta echo foxtrot golf hotel"
        b = a + " india juliet"
        _wp(eng, a)
        _wp(eng, b)
        # Callback fires with FULL plain on the extension, not the tail.
        assert received == [a, b]

    def test_extension_with_image_tail_falls_through_to_append(self):
        """Out-of-scope edge case: prev_has_image → EOPD-3 skips → full
        duplicate row is committed (post-fix behaviour, pinned here)."""
        from pathlib import Path
        from hermes_cli.tui.inline_prose import ImageSpan
        eng, _ = _make_engine_wide()
        a = "alpha bravo charlie delta echo foxtrot golf hotel"
        _wp(eng, a)
        # Inject ImageSpan into tail Text so EOPD-3 gate (prev_has_image) trips.
        spans = list(getattr(eng._log_texts[-1], "_spans", []))
        spans.append(ImageSpan(image_path=Path("/dev/null"), cell_width=1))
        eng._log_texts[-1]._spans = spans
        b = a + " india juliet"
        _wp(eng, b)
        substantive = _substantive_committed(eng._log_plains)
        # Full duplicate committed (not orphan tail). Documents the gate.
        assert len(substantive) == 2
        assert substantive[1] == b


class TestFM7Regression:
    """H-SD-2: invariant regression tests against the SCP-2 ratchet path."""

    def test_regression_h_sd_1_cumulative_through_write_prose(self):
        eng, _ = _make_engine_wide()
        a = "alpha bravo charlie delta echo foxtrot golf hotel"
        b = a + " india juliet kilo lima mike november"
        _wp(eng, a)
        _wp(eng, b)
        substantive = _substantive_committed(eng._log_plains)
        assert len(substantive) == 1 and substantive[0] == b

    def test_regression_h_sd_1_tail_no_orphan_under_renderer_width_186(self):
        eng, _ = _make_engine_wide(width=186)
        short = (
            ':dollar: **Trump DOJ Drops a Cool $1.7B** — Justice Dept announced '
            'a fund to compensate Trump allies who claim they were '
            '"politically targeted."'
        )
        extended = short + " It's part of a deal to drop an IRS lawsuit."
        _wp(eng, short)
        _wp(eng, extended)
        for p in eng._log_plains:
            if p.strip():
                assert not p.startswith(" "), f"orphan at w=186: {p!r}"
        substantive = _substantive_committed(eng._log_plains)
        assert any("drop an IRS lawsuit" in p and "Trump DOJ" in p for p in substantive)

    def test_regression_h_sd_1_scp2_baseline_unchanged_when_no_extension(self):
        eng, _ = _make_engine_wide()
        _wp(eng, "alpha bravo charlie delta echo foxtrot golf hotel")
        _wp(eng, "kilo lima mike november oscar papa quebec romeo")
        _wp(eng, "sierra tango uniform victor whiskey xray yankee zulu")
        substantive = _substantive_committed(eng._log_plains)
        assert len(substantive) == 3
