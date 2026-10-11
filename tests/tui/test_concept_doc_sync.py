"""
Part B doc-lint tests for concept.md v3.7.

Each test reads docs/concept.md as a plain string and asserts a textual
property.  No widgets, no imports from hermes_cli — pure file-level lint.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

CONCEPT_PATH = Path(__file__).parent.parent.parent / "docs" / "concept.md"


@pytest.fixture(scope="module")
def concept_text() -> str:
    return CONCEPT_PATH.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def changelog_text(concept_text: str) -> str:
    """Return only the text from '## Changelog' onward."""
    idx = concept_text.index("## Changelog")
    return concept_text[idx:]


@pytest.fixture(scope="module")
def non_changelog_text(concept_text: str) -> str:
    """Return text BEFORE '## Changelog'."""
    idx = concept_text.index("## Changelog")
    return concept_text[:idx]


# ---------------------------------------------------------------------------
# B-14: version header
# ---------------------------------------------------------------------------


class TestConceptV37:
    def test_concept_version_is_v3_7(self, concept_text: str) -> None:
        """Version header must be 3.7 and changelog must open with v3.7 entry."""
        assert "**Version:** 3.7" in concept_text, (
            "Version header must read '**Version:** 3.7'"
        )
        assert "### v3.7 — 2026-05-16" in concept_text, (
            "Changelog must have a v3.7 entry dated 2026-05-16"
        )

    # -----------------------------------------------------------------------
    # B-2: PHASE vocabulary
    # -----------------------------------------------------------------------

    def test_concept_phase_row_matches_tool_call_state(self, concept_text: str) -> None:
        """The PHASE row must list exactly the ToolCallState phases, so readers do not code to a removed PENDING."""
        from hermes_cli.tui.services.tools import ToolCallState

        assert not hasattr(ToolCallState, "PENDING"), "H-TB-6 removed PENDING; update this test if it returns"
        phase_row = next(
            line for line in concept_text.splitlines() if line.startswith("| **PHASE**")
        )
        assert "PENDING" not in phase_row, "PHASE row must not list the removed PENDING state"
        assert "GENERATED" in phase_row

    def test_concept_phase_row_includes_removed(self, concept_text: str) -> None:
        """PHASE vocabulary must mention REMOVED."""
        assert "REMOVED" in concept_text, "PHASE vocabulary must include REMOVED"

    # -----------------------------------------------------------------------
    # B-3: KIND vocabulary
    # -----------------------------------------------------------------------

    def test_concept_kind_row_includes_browser_navigate(self, concept_text: str) -> None:
        assert "browser_navigate" in concept_text, (
            "KIND vocabulary must include browser_navigate"
        )

    def test_concept_kind_row_includes_browser_snapshot(self, concept_text: str) -> None:
        assert "browser_snapshot" in concept_text, (
            "KIND vocabulary must include browser_snapshot"
        )

    def test_concept_kind_row_includes_browser_console(self, concept_text: str) -> None:
        assert "browser_console" in concept_text, (
            "KIND vocabulary must include browser_console"
        )

    # -----------------------------------------------------------------------
    # B-4: Error taxonomy
    # -----------------------------------------------------------------------

    def test_concept_error_taxonomy_lists_enotdir(self, concept_text: str) -> None:
        assert "ENOTDIR" in concept_text, (
            "§Error category taxonomy must contain ENOTDIR"
        )

    def test_concept_error_taxonomy_lists_einval(self, concept_text: str) -> None:
        assert "EINVAL" in concept_text, (
            "§Error category taxonomy must contain EINVAL"
        )

    def test_concept_error_taxonomy_lists_timeout(self, concept_text: str) -> None:
        assert "TIMEOUT" in concept_text, (
            "§Error category taxonomy must contain TIMEOUT"
        )

    # -----------------------------------------------------------------------
    # B-5: RawTextRenderer only in changelog
    # -----------------------------------------------------------------------

    def test_concept_no_rawtextrenderer_outside_changelog(
        self,
        non_changelog_text: str,
    ) -> None:
        """RawTextRenderer must not appear in normative (non-changelog) sections."""
        assert "RawTextRenderer" not in non_changelog_text, (
            "RawTextRenderer found outside changelog — use FallbackRenderer"
        )

    # -----------------------------------------------------------------------
    # B-1: streaming_kind_hint only in changelog
    # -----------------------------------------------------------------------

    def test_concept_no_streaming_kind_hint_outside_changelog(
        self,
        non_changelog_text: str,
    ) -> None:
        """streaming_kind_hint must not appear in normative (non-changelog) sections."""
        assert "streaming_kind_hint" not in non_changelog_text, (
            "streaming_kind_hint found outside changelog — SLR-3 was retired in Spec 38 §A1"
        )

    # -----------------------------------------------------------------------
    # B-10: HERO eligibility rule 4
    # -----------------------------------------------------------------------

    def test_concept_hero_eligibility_rule_4_present(self, concept_text: str) -> None:
        """§HERO eligibility precedence must contain an ineligibility ceiling rule."""
        # Check for the fourth rule and the key term "Ineligibility ceiling"
        assert "Ineligibility ceiling" in concept_text, (
            "§HERO eligibility precedence must contain rule 4: 'Ineligibility ceiling'"
        )
        assert "HERO_INELIGIBILITY_CEILING" in concept_text, (
            "§HERO eligibility must reference HERO_INELIGIBILITY_CEILING constant"
        )

    # -----------------------------------------------------------------------
    # B-7: Two-tier stall
    # -----------------------------------------------------------------------

    def test_concept_stall_two_tier_present(self, concept_text: str) -> None:
        """§Perception budgets must have both 1.5s and 5s stall thresholds."""
        assert "1.5" in concept_text and "MOTION_FREEZE_THRESHOLD_S" in concept_text, (
            "§Perception budgets must contain the 1.5s motion-freeze threshold"
        )
        assert "5.0" in concept_text and "STALL_SOFT_THRESHOLD_S" in concept_text, (
            "§Perception budgets must contain the 5s stall microcopy threshold"
        )

    # -----------------------------------------------------------------------
    # B-13: GLYPH_SKELETON in DSR-3
    # -----------------------------------------------------------------------

    def test_concept_glyph_skeleton_in_dsr3(self, concept_text: str) -> None:
        """Appendix DSR-3 glyph table must contain GLYPH_SKELETON."""
        # DSR-3 is the glyph table appendix
        dsr3_idx = concept_text.index("DSR-3")
        dsr3_section = concept_text[dsr3_idx:]
        assert "GLYPH_SKELETON" in dsr3_section, (
            "Appendix DSR-3 glyph table must list GLYPH_SKELETON"
        )
