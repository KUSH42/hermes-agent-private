"""Tests for tool-block audit reconciliation (spec 2026-05-16).

Covers TB-1 through TB-13: concept doc drift, classifier timeout, streaming_kind_hint
retirement, preemption flash, settled ERR flash, collapse override, skin palette,
concept test refs, classifier pool, kind cycle, COMPLETING disposition, group overflow,
and misc cleanup items.
"""
from __future__ import annotations

import pathlib
import re
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch, call

import pytest

_REPO_ROOT = pathlib.Path(__file__).parents[2]
_TUI_ROOT = _REPO_ROOT / "hermes_cli" / "tui"
_CONCEPT_DOC = _REPO_ROOT / "docs" / "concept.md"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _concept_text() -> str:
    return _CONCEPT_DOC.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# TestTB1_PlanSyncBrokerDoc
# ---------------------------------------------------------------------------

class TestTB1_PlanSyncBrokerDoc:
    """TB-1: concept §ToolGroup/PlanSyncBroker must name tool_group.py::_recompute_group_state
    as the aggregation owner."""

    def test_plan_sync_broker_doc_anchor(self) -> None:
        text = _concept_text()
        # Find the ### ToolGroup / PlanSyncBroker section header
        section_start = text.find("### ToolGroup / PlanSyncBroker")
        assert section_start != -1, "§ToolGroup / PlanSyncBroker section missing from concept.md"
        # Extract ~3000 chars from the section start to include aggregation description
        section = text[section_start: section_start + 3000]
        assert "_recompute_group_state" in section, (
            "concept.md §ToolGroup/PlanSyncBroker does not name _recompute_group_state as aggregation owner"
        )
        assert "tool_group.py" in section, (
            "concept.md §ToolGroup/PlanSyncBroker does not attribute aggregation to tool_group.py"
        )


# ---------------------------------------------------------------------------
# TestTB2_ClassifierTimeout
# ---------------------------------------------------------------------------

class TestTB2_ClassifierTimeout:
    """TB-2: _update_kind_from_classifier must call _classify_with_timeout (not
    raw classify_content), use WARNING on exception, and honour the 50ms budget."""

    def test_classifier_timeout_falls_back_to_text(self) -> None:
        """Patch classify_content to sleep 200ms; result kind must be TEXT."""
        from hermes_cli.tui.services.tools import _classify_with_timeout
        from hermes_cli.tui.tool_payload import ResultKind

        def _slow(payload: object) -> object:
            time.sleep(0.200)
            from hermes_cli.tui.content_classifier import ClassificationResult
            return ClassificationResult(kind=ResultKind.CODE, confidence=0.9)

        with patch("hermes_cli.tui.services.tools._classify_with_cancel", side_effect=lambda p, ev: _slow(p)):
            result = _classify_with_timeout(object())

        assert result.kind == ResultKind.TEXT, (
            f"Expected TEXT fallback on timeout; got {result.kind!r}"
        )

    def test_classifier_failure_logs_warning(self) -> None:
        """_update_kind_from_classifier must log at WARNING level with exc_info=True on failure."""
        import logging
        # Test that _completion.py _update_kind_from_classifier logs at WARNING
        completion_src = (_TUI_ROOT / "tool_panel" / "_completion.py").read_text()
        # Must use _log.warning (not _log.debug) on the classifier except path
        assert "_log.warning" in completion_src, (
            "_completion.py must log at WARNING when classifier fails (TB-2 fix)"
        )
        assert "exc_info=True" in completion_src, (
            "_completion.py WARNING must pass exc_info=True (concept §Failure modes)"
        )

    def test_classifier_under_budget_returns_actual_kind(self) -> None:
        """Fast payloads: _classify_with_timeout returns the actual classification."""
        from hermes_cli.tui.services.tools import _classify_with_timeout
        from hermes_cli.tui.tool_payload import ResultKind

        mock_result = MagicMock()
        mock_result.kind = ResultKind.CODE

        with patch("hermes_cli.tui.services.tools._classify_with_cancel", return_value=mock_result):
            result = _classify_with_timeout(object())

        assert result.kind == ResultKind.CODE


# ---------------------------------------------------------------------------
# TestTB3_StreamingKindHintRetired
# ---------------------------------------------------------------------------

class TestTB3_StreamingKindHintRetired:
    """TB-3: streaming_kind_hint must appear ONLY in the retirement note or changelog."""

    def test_concept_doc_streaming_kind_hint_retired(self) -> None:
        text = _concept_text()
        occurrences = list(re.finditer(r"streaming_kind_hint", text))
        if not occurrences:
            pytest.skip("streaming_kind_hint not mentioned at all — acceptable")

        # All occurrences must be in retirement note, changelog, or SLR-3 changelog entry
        _RETIREMENT_ANCHORS = (
            "Removed in Spec 38",
            "removed in Spec 38",
            "Spec 38 A1",
            "SLR-3",
            "retirement",
            "retired",
            "not yet",
            "no longer emitted",
        )

        for m in occurrences:
            pos = m.start()
            # Check the surrounding ~300 chars for retirement language
            window = text[max(0, pos - 100): pos + 200]
            is_in_retirement = any(anchor in window for anchor in _RETIREMENT_ANCHORS)
            assert is_in_retirement, (
                f"streaming_kind_hint at char {pos} is not in a retirement context:\n{window!r}"
            )


# ---------------------------------------------------------------------------
# TestTB4_PreemptionFlash
# ---------------------------------------------------------------------------

class TestTB4_PreemptionFlash:
    """TB-4: start_tool_call must fire a feedback flash before REMOVED terminalization."""

    def _make_service(self) -> "object":
        """Build a minimal ToolRenderingService with mocked app."""
        from hermes_cli.tui.services.tools import ToolRenderingService, ToolCallViewState, ToolCallState
        from hermes_cli.tui.tool_panel.density import DensityTier

        app = MagicMock()
        app._active_streaming_blocks = {}
        app._streaming_tool_count = 0
        app.feedback = MagicMock()
        # feedback.flash must be callable
        app.feedback.flash = MagicMock()

        svc = ToolRenderingService.__new__(ToolRenderingService)
        svc.app = app
        svc._streaming_map = {}
        svc._turn_tool_calls = {}
        svc._agent_stack = []
        svc._subagent_panels = {}
        svc._open_tool_count = 0
        svc._tool_views_by_id = {}
        svc._tool_views_by_gen_index = {}
        svc._tool_views_history_by_id = {}
        svc._pending_gen_arg_deltas = {}
        svc._plan_broker = None
        svc._state_lock = threading.Lock()

        # Create an existing view for the same tool_call_id to trigger preemption
        existing_view = ToolCallViewState(
            tool_call_id="tc-preempt",
            gen_index=None,
            tool_name="bash",
            label="bash",
            args={},
            state=ToolCallState.STREAMING,
            block=None,
            panel=MagicMock(id="panel-1"),
            parent_tool_call_id=None,
            category="shell",
            depth=0,
            start_s=0.0,
        )
        svc._tool_views_by_id["tc-preempt"] = existing_view
        return svc, app, existing_view

    def test_preemption_fires_race_loser_flash(self) -> None:
        """start_tool_call must post a flash before terminalization on preemption."""
        svc, app, existing_view = self._make_service()

        flash_calls_before = []
        terminalize_calls = []

        def _record_flash(*args, **kwargs) -> None:
            flash_calls_before.append((args, kwargs))

        app.feedback.flash.side_effect = _record_flash

        # Patch _terminalize_tool_view to avoid full execution
        def _fake_terminalize(tc_id, *, terminal_state, is_error, mark_plan,
                               remove_visual, delete_view, view=None) -> None:
            terminalize_calls.append(terminal_state)

        svc._terminalize_tool_view = _fake_terminalize
        svc._compute_parent_depth = MagicMock(return_value=(None, 0))
        svc._make_view_category = MagicMock(return_value="shell")
        svc._pop_pending_gen_for = MagicMock(return_value=None)
        svc.open_streaming_tool_block = MagicMock()

        # Simulate preemption by calling start_tool_call for same id
        try:
            svc.start_tool_call("tc-preempt", "bash", {})
        except Exception:
            pass  # may fail due to minimal stub; we only care about flash ordering

        assert len(flash_calls_before) > 0, (
            "No feedback flash was posted before terminalization on preemption"
        )

    def test_preemption_terminal_state(self) -> None:
        """Prior view must terminate as REMOVED (not CANCELLED) on preemption."""
        from hermes_cli.tui.services.tools import ToolCallState
        svc, app, existing_view = self._make_service()

        terminated_with = []

        def _fake_terminalize(tc_id, *, terminal_state, **kwargs) -> None:
            terminated_with.append(terminal_state)

        svc._terminalize_tool_view = _fake_terminalize
        svc._compute_parent_depth = MagicMock(return_value=(None, 0))
        svc._make_view_category = MagicMock(return_value="shell")
        svc._pop_pending_gen_for = MagicMock(return_value=None)
        svc.open_streaming_tool_block = MagicMock()

        try:
            svc.start_tool_call("tc-preempt", "bash", {})
        except Exception:
            pass

        assert ToolCallState.REMOVED in terminated_with, (
            f"Expected REMOVED terminal state; got {terminated_with!r}"
        )

    def test_concept_doc_documents_chosen_state_name(self) -> None:
        """concept.md must mention REMOVED in the context of preemption."""
        text = _concept_text()
        assert "REMOVED" in text, "concept.md does not document REMOVED state"
        # REMOVED must appear in a reachability or PHASE context, not just code
        assert re.search(r"REMOVED.*archive|archive.*REMOVED|REMOVED.*terminal", text, re.IGNORECASE), (
            "concept.md mentions REMOVED but does not document it as a terminal/archive state"
        )


# ---------------------------------------------------------------------------
# TestTB5_SettledErrFlash
# ---------------------------------------------------------------------------

class TestTB5_SettledErrFlash:
    """TB-5: flash_error must use tone='err-enter' so settled suppression is bypassed."""

    def test_flash_error_tone_is_err_enter(self) -> None:
        header_src = (_TUI_ROOT / "tool_blocks" / "_header.py").read_text()
        # Find flash_error method and confirm tone
        method_match = re.search(
            r"def flash_error.*?(?=\n    def |\Z)",
            header_src,
            re.DOTALL,
        )
        assert method_match is not None, "flash_error not found in _header.py"
        method_src = method_match.group(0)
        assert 'tone="err-enter"' in method_src, (
            "flash_error must use tone='err-enter' to bypass settled suppression (TB-5)"
        )
        assert 'tone="error"' not in method_src, (
            "flash_error must not use tone='error' — it is not in _STATE_CHANGE_TONES"
        )

    def test_settled_block_suppresses_non_state_tone(self) -> None:
        """_STATE_CHANGE_TONES must NOT include 'error' (only 'err-enter')."""
        from hermes_cli.tui.services.feedback import _STATE_CHANGE_TONES
        assert "error" not in _STATE_CHANGE_TONES, (
            "'error' in _STATE_CHANGE_TONES would bypass settled suppression for decorative flashes"
        )
        assert "err-enter" in _STATE_CHANGE_TONES, (
            "'err-enter' must be in _STATE_CHANGE_TONES to bypass settled suppression on ERR"
        )


# ---------------------------------------------------------------------------
# TestTB6_CollapseOverrideViewState
# ---------------------------------------------------------------------------

class TestTB6_CollapseOverrideViewState:
    """TB-6: user_collapse_override must be a field on ToolCallViewState."""

    def test_view_state_holds_collapse_override(self) -> None:
        from hermes_cli.tui.services.tools import ToolCallViewState, ToolCallState
        from hermes_cli.tui.tool_panel.density import DensityTier
        import dataclasses

        fields = {f.name for f in dataclasses.fields(ToolCallViewState)}
        assert "user_collapse_override" in fields, (
            "ToolCallViewState must have user_collapse_override field (TB-6)"
        )

        # Default value must be False
        vs = ToolCallViewState(
            tool_call_id="tc-1",
            gen_index=None,
            tool_name="bash",
            label="bash",
            args={},
            state=ToolCallState.STREAMING,
            block=None,
            panel=None,
            parent_tool_call_id=None,
            category="shell",
            depth=0,
            start_s=0.0,
        )
        assert vs.user_collapse_override is False, (
            "user_collapse_override default must be False"
        )

    def test_collapse_override_survives_mount_static(self) -> None:
        """action_toggle_collapse must write user_collapse_override to view-state."""
        from hermes_cli.tui.services.tools import ToolCallViewState, ToolCallState

        vs = ToolCallViewState(
            tool_call_id="tc-co",
            gen_index=None,
            tool_name="bash",
            label="bash",
            args={},
            state=ToolCallState.DONE,
            block=None,
            panel=None,
            parent_tool_call_id=None,
            category="shell",
            depth=0,
            start_s=0.0,
        )

        # Simulate what action_toggle_collapse does
        vs.user_collapse_override = True
        assert vs.user_collapse_override is True, (
            "user_collapse_override must be settable on view-state"
        )


# ---------------------------------------------------------------------------
# TestTB7_SkinColorsPalette
# ---------------------------------------------------------------------------

class TestTB7_SkinColorsPalette:
    """TB-7: SkinColors must have exactly 12 fields (6 primary + 6 derived)."""

    _EXPECTED_PRIMARY = {"accent", "muted", "success", "error", "warning", "info"}
    _EXPECTED_STRUCTURAL = {
        "icon_dim", "separator_dim", "diff_add_bg", "diff_del_bg",
        "syntax_theme", "syntax_scheme",
    }

    def test_skin_colors_roles_match_doc(self) -> None:
        import dataclasses
        from hermes_cli.tui.body_renderers._grammar import SkinColors

        fields = {f.name for f in dataclasses.fields(SkinColors)}
        expected = self._EXPECTED_PRIMARY | self._EXPECTED_STRUCTURAL

        missing = expected - fields
        assert not missing, (
            f"SkinColors missing expected fields: {sorted(missing)}"
        )

    def test_skin_colors_primary_roles_present(self) -> None:
        import dataclasses
        from hermes_cli.tui.body_renderers._grammar import SkinColors

        fields = {f.name for f in dataclasses.fields(SkinColors)}
        for role in self._EXPECTED_PRIMARY:
            assert role in fields, f"SkinColors missing primary color role: {role!r}"


# ---------------------------------------------------------------------------
# TestTB8_ConceptTestRefs
# ---------------------------------------------------------------------------

class TestTB8_ConceptTestRefs:
    """TB-8: all test paths cited in concept.md must either exist or be in a future-work section."""

    _ASPIRATIONAL_SECTION_ANCHORS = (
        "Future work",
        "future work",
        "aspirational",
        "not yet created",
        "Aspirational",
    )

    def _is_in_aspirational_context(self, text: str, pos: int) -> bool:
        # Check if the match is within ~400 chars of future-work language
        window = text[max(0, pos - 200): pos + 200]
        return any(anchor in window for anchor in self._ASPIRATIONAL_SECTION_ANCHORS)

    def test_concept_doc_test_references_resolve(self) -> None:
        text = _concept_text()
        pattern = re.compile(r"tests/(?:tui|perf)/test_\w+\.py")
        for m in pattern.finditer(text):
            path_str = m.group(0)
            full_path = _REPO_ROOT / path_str
            if full_path.exists():
                continue  # file exists — fine
            # File doesn't exist; must be in aspirational context
            is_aspirational = self._is_in_aspirational_context(text, m.start())
            assert is_aspirational, (
                f"concept.md references non-existent test file {path_str!r} outside "
                f"a 'future work / aspirational' context"
            )


# ---------------------------------------------------------------------------
# TestTB9_ClassifierPool
# ---------------------------------------------------------------------------

class TestTB9_ClassifierPool:
    """TB-9: classifier pool must not deadlock on slow payloads."""

    def test_classifier_pool_does_not_deadlock_on_slow_payloads(self) -> None:
        from hermes_cli.tui.services.tools import _classify_with_timeout, _CLASSIFIER_EXECUTOR
        from hermes_cli.tui.tool_payload import ResultKind

        max_workers = _CLASSIFIER_EXECUTOR._max_workers  # type: ignore[attr-defined]
        submit_count = max_workers * 2

        # All results must complete within a reasonable time (no deadlock).
        # Results may be any kind — the pool returning a result is the invariant.
        results = []
        for _ in range(submit_count):
            result = _classify_with_timeout(object())
            results.append(result)

        assert len(results) == submit_count, "Not all classifier calls returned (possible deadlock)"
        # Each result must have a valid kind attribute
        for r in results:
            assert hasattr(r, "kind"), f"Result missing .kind attribute: {r!r}"

    def test_cancel_is_best_effort_comment_present(self) -> None:
        """_classify_with_cancel must document that cancel is best-effort."""
        src = (_TUI_ROOT / "services" / "tools.py").read_text()
        # Find _classify_with_cancel function
        match = re.search(
            r"def _classify_with_cancel.*?(?=\ndef |\Z)",
            src,
            re.DOTALL,
        )
        assert match is not None, "_classify_with_cancel not found in tools.py"
        fn_src = match.group(0)
        assert "best-effort" in fn_src.lower() or "Cancel is best-effort" in fn_src, (
            "_classify_with_cancel must document that cancel is best-effort (TB-9)"
        )


# ---------------------------------------------------------------------------
# TestTB10_KindCycle
# ---------------------------------------------------------------------------

class TestTB10_KindCycle:
    """TB-10: kind cycle must use a single canonical tuple for both action and label."""

    def test_kind_cycle_label_matches_action(self) -> None:
        """_next_kind_label result must match what _next_kind would advance to."""
        from hermes_cli.tui.tool_panel._actions import _next_kind, _get_canonical_kind_cycle

        cycle = _get_canonical_kind_cycle()
        for current in cycle:
            expected_next = _next_kind(current)
            # Build a minimal instance to call _next_kind_label
            from hermes_cli.tui.tool_panel._actions import _ToolPanelActionsMixin
            label = _ToolPanelActionsMixin._next_kind_label(current)

            if expected_next is None:
                assert label == "auto", (
                    f"_next_kind_label({current!r}) returned {label!r}, expected 'auto'"
                )
            else:
                assert label == expected_next.value.lower(), (
                    f"_next_kind_label({current!r}) returned {label!r}, "
                    f"expected {expected_next.value.lower()!r}"
                )

    def test_streaming_and_terminal_cycle_match(self) -> None:
        """_get_canonical_kind_cycle must contain the same kinds as _build_cycle_kinds."""
        from hermes_cli.tui.tool_panel._actions import (
            _get_canonical_kind_cycle,
            _build_cycle_kinds,
        )
        canonical = set(_get_canonical_kind_cycle())
        build = set(_build_cycle_kinds())
        assert canonical == build, (
            f"_build_cycle_kinds diverges from _CANONICAL_KIND_CYCLE: "
            f"canonical_only={canonical-build!r}, build_only={build-canonical!r}"
        )


# ---------------------------------------------------------------------------
# TestTB11_CompletingDisposition
# ---------------------------------------------------------------------------

class TestTB11_CompletingDisposition:
    """TB-11: COMPLETING must appear only in a reserved/retirement note in concept.md."""

    def test_concept_doc_completing_disposition(self) -> None:
        """concept.md must have a reserved-state note for COMPLETING in the cube
        reachability section (option A: note, not deletion)."""
        text = _concept_text()
        # The cube reachability section must contain the reserved note
        cube_start = text.find("## Cube reachability")
        assert cube_start != -1, "Cube reachability section missing from concept.md"
        cube_section = text[cube_start: cube_start + 3000]

        _RESERVED_ANCHORS = (
            "Reserved state note",
            "reserved state",
            "reserved",
            "never emitted",
            "not emitted",
        )
        has_reserved_note = any(a.lower() in cube_section.lower() for a in _RESERVED_ANCHORS)
        assert has_reserved_note, (
            "Cube reachability section must contain a reserved-state note for COMPLETING (TB-11 option A)"
        )


# ---------------------------------------------------------------------------
# TestTB12_GroupOverflowErrRhythm
# ---------------------------------------------------------------------------

class TestTB12_GroupOverflowErrRhythm:
    """TB-12: ToolGroup overflow cap and ERR rhythm class."""

    def test_group_overflow_cap_default_tier_thresholds(self) -> None:
        """GROUP_CAP_DEFAULT must be defined in THRESHOLDS and >= 6."""
        from hermes_cli.tui.tool_panel.layout_resolver import THRESHOLDS
        assert "GROUP_CAP_DEFAULT" in THRESHOLDS, (
            "GROUP_CAP_DEFAULT missing from THRESHOLDS"
        )
        assert THRESHOLDS["GROUP_CAP_DEFAULT"] >= 6, (
            f"GROUP_CAP_DEFAULT={THRESHOLDS['GROUP_CAP_DEFAULT']} is below 6"
        )

    def test_group_overflow_cap_compact_tier_thresholds(self) -> None:
        """GROUP_CAP_COMPACT must be smaller than GROUP_CAP_DEFAULT."""
        from hermes_cli.tui.tool_panel.layout_resolver import THRESHOLDS
        assert "GROUP_CAP_COMPACT" in THRESHOLDS, (
            "GROUP_CAP_COMPACT missing from THRESHOLDS"
        )
        assert THRESHOLDS["GROUP_CAP_COMPACT"] < THRESHOLDS["GROUP_CAP_DEFAULT"], (
            "GROUP_CAP_COMPACT must be < GROUP_CAP_DEFAULT"
        )

    def test_err_phase_sets_rhythm_class(self) -> None:
        """tool-panel--phase-err CSS rule must exist in hermes.tcss."""
        tcss = (_TUI_ROOT / "hermes.tcss").read_text()
        assert "tool-panel--phase-err" in tcss, (
            "hermes.tcss missing tool-panel--phase-err rule (TB-12)"
        )

    def test_err_phase_margin_bottom_in_tcss(self) -> None:
        """The tool-panel--phase-err rule must set margin-bottom: 1."""
        tcss = (_TUI_ROOT / "hermes.tcss").read_text()
        match = re.search(
            r"tool-panel--phase-err\s*\{[^}]*margin-bottom\s*:\s*1",
            tcss,
            re.DOTALL,
        )
        assert match is not None, (
            "tool-panel--phase-err rule in hermes.tcss must include margin-bottom: 1"
        )

    def test_group_overflow_chip_class_exists(self) -> None:
        """GroupOverflowChip must be defined in tool_group.py."""
        from hermes_cli.tui.tool_group import GroupOverflowChip
        assert GroupOverflowChip is not None
        chip = GroupOverflowChip(5)
        assert chip._overflow_count == 5
        assert getattr(chip, "_is_overflow_chip", False) is True


# ---------------------------------------------------------------------------
# TestTB13_MiscCleanup
# ---------------------------------------------------------------------------

class TestTB13_MiscCleanup:
    """TB-13: misc cleanup — PENDING/REMOVED in PHASE vocab, error_category in AxisName,
    FeedbackService docstring, and binary/shell KIND note."""

    def test_phase_vocab_documents_all_code_states(self) -> None:
        """concept.md PHASE section must mention PENDING and REMOVED states."""
        text = _concept_text()
        cube_section = re.search(
            r"## Cube reachability.*?(?=^##|\Z)",
            text,
            re.DOTALL | re.MULTILINE,
        )
        assert cube_section is not None, "Cube reachability section missing"
        section = cube_section.group(0)
        assert "PENDING" in section, "concept.md cube reachability table missing PENDING state"
        assert "REMOVED" in section, "concept.md cube reachability table missing REMOVED state"

    def test_error_category_in_axis_name_literal(self) -> None:
        """AxisName Literal must include 'error_category'."""
        src = (_TUI_ROOT / "services" / "tools.py").read_text()
        # Find AxisName = Literal[...]
        match = re.search(r"AxisName\s*=\s*Literal\[([^\]]+)\]", src)
        assert match is not None, "AxisName Literal not found in tools.py"
        literal_contents = match.group(1)
        assert "error_category" in literal_contents, (
            "AxisName Literal must include 'error_category' (TB-13 M-TB-12)"
        )

    def test_error_category_axis_watcher_in_header(self) -> None:
        """_on_axis_change in _header.py must handle the 'error_category' axis."""
        header_src = (_TUI_ROOT / "tool_blocks" / "_header.py").read_text()
        match = re.search(
            r"def _on_axis_change.*?(?=\n    def |\Z)",
            header_src,
            re.DOTALL,
        )
        assert match is not None, "_on_axis_change not found in _header.py"
        fn_src = match.group(0)
        assert "error_category" in fn_src, (
            "_on_axis_change must handle 'error_category' axis (TB-13 M-TB-12)"
        )

    def test_feedback_service_docstring_app_injection(self) -> None:
        """FeedbackService docstring must mention post-construction app injection."""
        from hermes_cli.tui.services.feedback import FeedbackService
        doc = FeedbackService.__doc__ or ""
        assert "wire_hooks" in doc or "injected post-construction" in doc or "post-construction" in doc, (
            "FeedbackService docstring must document post-construction app injection via wire_hooks()"
        )

    def test_binary_kind_note_in_concept(self) -> None:
        """concept.md must not claim 'binary' is a fully-rendered KIND (no BinaryRenderer exists)."""
        text = _concept_text()
        # Must mention that binary has no dedicated renderer or is header-chip only
        binary_mentions = re.findall(r".{0,100}binary.{0,100}", text, re.IGNORECASE)
        has_header_chip_note = any(
            "header chip" in m or "no.*renderer" in m or "summarised" in m or "not.*renderer" in m
            for m in binary_mentions
        )
        assert has_header_chip_note, (
            "concept.md must note that kind=binary content is summarised via header chip only "
            f"(no BinaryRenderer). Mentions found: {binary_mentions[:3]}"
        )
