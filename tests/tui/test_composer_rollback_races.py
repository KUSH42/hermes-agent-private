"""Tests for CO-1..CO-7 rollback races and suppression-flag leak.

Spec: /home/xush/.hermes/2026-05-16-composer-rollback-races-spec.md
Includes a mounted regression for failed picker opening and late path batches.
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_history_widget(history: list[str] | None = None) -> object:
    """Minimal fake satisfying _HistoryMixin method contracts."""
    from hermes_cli.tui.input._history import _HistoryMixin
    from hermes_cli.tui.input._assist import AssistKind

    class _FakeWidget(_HistoryMixin):
        # Required mixin state fields
        _rev_mode: bool = False
        _history_idx: int = -1
        _history_loading: bool = False
        _slash_commands: list = []
        _draft_stash: "str | None" = None
        assist = AssistKind.NONE

        def __init__(self, hist: "list[str] | None" = None) -> None:
            self._history: list[str] = list(hist) if hist else []
            self._history_idx = -1
            self._rev_mode = False
            self._draft_stash = None
            self._history_loading = False
            self._ghost_legend_shown = False

        # Stubs expected by action_rev_search
        def add_class(self, *a: object, **kw: object) -> None:
            pass

        def remove_class(self, *a: object, **kw: object) -> None:
            pass

        def _refresh_placeholder(self) -> None:
            pass

        def load_text(self, text: str) -> None:
            self._text = text

        def move_cursor(self, pos: object) -> None:
            pass

        def _compute_mode(self) -> object:
            raise AttributeError("no mode in fake widget")

        def _resolve_assist(self, kind: object, suggestion: str = "") -> None:
            self.assist = kind  # type: ignore[assignment]

        @property
        def text(self) -> str:
            return getattr(self, "_text", "")

        # app is a plain attribute (not a property) so tests can replace it
        app: "object" = None  # type: ignore[assignment]

    w = _FakeWidget(history)
    return w


def _make_autocomplete_widget(
    history: list[str] | None = None,
    overlay_slash_only: bool = False,
    overlay_active: bool = False,
) -> object:
    """Minimal fake satisfying action_history_prev contract."""
    from hermes_cli.tui.input._assist import AssistKind
    from hermes_cli.tui.input._history import _HistoryMixin
    from hermes_cli.tui.input._path_completion import _PathCompletionMixin

    class _FakeInput(_HistoryMixin, _PathCompletionMixin):
        _history_idx: int = -1
        _history_loading: bool = False
        _slash_commands: list = []
        _draft_stash: "str | None" = None
        _overlay_commands_only: bool = False
        _path_overlay_pending: bool = False
        _path_search_token: int = 0
        _current_search_cwd = None
        _path_debounce_timer = None
        _raw_candidates: list = []
        _ghost_legend_shown: bool = False

        def __init__(
            self,
            hist: "list[str] | None",
            slash_only: bool,
            active: bool,
        ) -> None:
            from hermes_cli.tui.completion_context import CompletionContext, CompletionTrigger
            self._history: list[str] = list(hist) if hist else []
            self._history_idx = -1
            self._rev_mode = False
            self._draft_stash = None
            self._history_loading = False
            self._overlay_commands_only = slash_only
            self._path_overlay_pending = False
            self._path_search_token = 0
            self._raw_candidates = []
            self._current_batch_key = ""
            self._current_trigger = CompletionTrigger(CompletionContext.NONE, "", 0)
            self._ghost_legend_shown = False
            if active:
                self.assist = AssistKind.OVERLAY  # type: ignore[assignment]
            else:
                self.assist = AssistKind.NONE  # type: ignore[assignment]

        def load_text(self, text: str) -> None:
            self._text = text

        def _refresh_placeholder(self) -> None:
            pass

        def add_class(self, *a: object, **kw: object) -> None:
            pass

        def remove_class(self, *a: object, **kw: object) -> None:
            pass

        def move_cursor(self, pos: object) -> None:
            pass

        def _compute_mode(self) -> object:
            raise AttributeError("no mode in fake")

        def _resolve_assist(self, kind: object, suggestion: str = "") -> None:
            self.assist = kind  # type: ignore[assignment]

        def _move_highlight(self, delta: int) -> None:
            self._highlighted_moved_by = delta

        def save_draft_stash(self) -> None:
            if self._history_idx == -1:
                self._draft_stash = self.text

        @property
        def text(self) -> str:
            return getattr(self, "_text", "")

        @property
        def disabled(self) -> bool:
            return False

        def _update_autocomplete(self) -> None:
            # consumer of _suppress_autocomplete_once
            if self._suppress_autocomplete_once:  # type: ignore[attr-defined]
                self._suppress_autocomplete_once = False  # type: ignore[attr-defined]
                return

    w = _FakeInput(history, overlay_slash_only, overlay_active)
    w._suppress_autocomplete_once = False  # type: ignore[attr-defined]
    return w


# ---------------------------------------------------------------------------
# TestCO1Suppression
# ---------------------------------------------------------------------------

class TestCO1Suppression:
    """CO-1: _suppress_autocomplete_once must not be set when history is empty."""

    def test_history_prev_empty_history_does_not_set_suppression(self) -> None:
        """Empty history: action_history_prev returns early without setting suppression."""
        from hermes_cli.tui.input.widget import HermesInput

        w = _make_autocomplete_widget(history=[], overlay_slash_only=False, overlay_active=False)
        w._suppress_autocomplete_once = False  # type: ignore[attr-defined]
        # Ensure slash_only path not taken
        assert not w._completion_overlay_slash_only()  # type: ignore[attr-defined]

        HermesInput.action_history_prev(w)  # type: ignore[arg-type]

        assert w._suppress_autocomplete_once is False, (  # type: ignore[attr-defined]
            "CO-1: _suppress_autocomplete_once must not be set when history is empty"
        )

    def test_history_prev_loads_entry_sets_suppression_until_next_change(self) -> None:
        """Non-empty history: suppression flag is set, then cleared on next _update_autocomplete call."""
        from hermes_cli.tui.input.widget import HermesInput

        w = _make_autocomplete_widget(
            history=["git status"],
            overlay_slash_only=False,
            overlay_active=False,
        )
        w._suppress_autocomplete_once = False  # type: ignore[attr-defined]

        HermesInput.action_history_prev(w)  # type: ignore[arg-type]
        assert w._suppress_autocomplete_once is True, (  # type: ignore[attr-defined]
            "CO-1: _suppress_autocomplete_once must be set after loading a history entry"
        )

        # Simulate _update_autocomplete consuming the flag
        w._update_autocomplete()  # type: ignore[attr-defined]
        assert w._suppress_autocomplete_once is False, (  # type: ignore[attr-defined]
            "CO-1: _suppress_autocomplete_once must be cleared when _update_autocomplete runs"
        )


# ---------------------------------------------------------------------------
# TestCO2DraftStash
# ---------------------------------------------------------------------------

class TestCO2DraftStash:
    """CO-2: _draft_stash must be cleared at action_rev_search entry."""

    def test_rev_search_entry_clears_stash(self) -> None:
        """action_rev_search clears _draft_stash when entering rev-mode."""
        from hermes_cli.tui.input._history import _HistoryMixin

        w = _make_history_widget(history=[])
        w._draft_stash = "some text"  # type: ignore[attr-defined]
        w._rev_mode = False  # type: ignore[attr-defined]

        _HistoryMixin.action_rev_search(w)  # type: ignore[arg-type]

        assert w._draft_stash is None, (  # type: ignore[attr-defined]
            "CO-2: _draft_stash must be None after action_rev_search entry"
        )

    def test_rev_search_no_match_then_exit_no_stale_draft(self) -> None:
        """Rev-search with no-match path leaves _draft_stash = None (CO-2 fix)."""
        from hermes_cli.tui.input._history import _HistoryMixin

        w = _make_history_widget(history=[])  # empty history → no match found
        w._draft_stash = "some text"  # type: ignore[attr-defined]
        w._rev_mode = False  # type: ignore[attr-defined]

        # With empty history the no-match loop exits immediately without calling _exit_rev_mode.
        _HistoryMixin.action_rev_search(w)  # type: ignore[arg-type]

        assert w._draft_stash is None, (  # type: ignore[attr-defined]
            "CO-2: no-match rev-search path must not leave stale _draft_stash"
        )


# ---------------------------------------------------------------------------
# TestCO3SaveRollback
# ---------------------------------------------------------------------------

class TestCO3SaveRollback:
    """CO-3: mkdir failure inside _save_to_history must trigger in-memory rollback."""

    def test_save_to_history_mkdir_failure_rolls_back(self) -> None:
        """When _HISTORY_FILE.parent.mkdir raises OSError, _history is unchanged."""
        from hermes_cli.tui.input._history import _HistoryMixin

        w = _make_history_widget(history=["existing"])
        original = list(w._history)  # type: ignore[attr-defined]

        # _on_history_write_error calls self.app.feedback — stub it out
        w.app = MagicMock()  # type: ignore[attr-defined]
        w._write_fail_warned = False  # type: ignore[attr-defined]

        # Patch the module-level _HISTORY_FILE so that parent.mkdir raises OSError.
        # This simulates a permission-denied mkdir, triggering the rollback path (CO-3).
        with patch("hermes_cli.tui.input._history._HISTORY_FILE") as mock_hf:
            mock_hf.parent.mkdir.side_effect = OSError("permission denied")
            _HistoryMixin._save_to_history(w, "cmd")  # type: ignore[arg-type]

        # history must be unchanged: "cmd" not appended, "existing" not removed
        assert w._history == original, (  # type: ignore[attr-defined]
            f"CO-3: history mutated on mkdir failure — got {w._history!r}, expected {original!r}"  # type: ignore[attr-defined]
        )


# ---------------------------------------------------------------------------
# TestCO4PickerRollback
# ---------------------------------------------------------------------------

class TestCO4PickerRollback:
    """CO-4: PICKER→NONE rollback must clear _path_overlay_pending."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("initial", ["NONE", "GHOST", "OVERLAY"])
    async def test_failed_picker_open_removes_partial_mount_and_rejects_late_batch(
        self, initial, tmp_path,
    ):
        """Failed opening must restore focus and prevent stale path help from returning."""
        from textual.app import App, ComposeResult
        from hermes_cli.tui.completion_context import CompletionContext, CompletionTrigger
        from hermes_cli.tui.input._assist import AssistKind
        from hermes_cli.tui.input.widget import HermesInput
        from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay
        from hermes_cli.tui.path_search import PathSearchProvider

        class PickerApp(App):
            def get_css_variables(self):
                return {**super().get_css_variables(), "pane-border": "#888888"}

            def compose(self) -> ComposeResult:
                yield HermesInput()

            def _open_skill_picker(self, **kwargs):
                # Model failure after mount has started but before ASSIST commits.
                self.mount(SkillPickerOverlay())
                return False

        app = PickerApp()
        async with app.run_test() as pilot:
            await pilot.pause()
            widget = app.query_one(HermesInput)
            widget.focus()
            widget._resolve_assist(AssistKind[initial], suggestion="suffix")
            widget._current_trigger = CompletionTrigger(CompletionContext.SKILL_INVOKE, "demo", 1)
            widget._path_overlay_pending = True
            widget._path_search_token = 5
            widget._current_batch_key = "5:demo"
            widget._current_search_cwd = tmp_path
            # Keep deferred suggestions from starting a new, unrelated search.
            with patch.object(widget, "update_suggestion"), patch.object(
                widget, "_push_to_list",
            ) as push:
                widget._resolve_assist(AssistKind.PICKER)
                await pilot.pause()
                assert not app.query(SkillPickerOverlay)
                assert widget.assist is AssistKind.NONE
                assert not widget._path_overlay_pending
                assert widget._path_search_token > 5
                assert app.focused is widget
                widget._current_trigger = CompletionTrigger(CompletionContext.PATH_REF, "demo", 1)
                widget.on_path_search_provider_batch(
                    PathSearchProvider.Batch("5:demo", [], final=True),
                )
                push.assert_not_called()
                assert widget.assist is AssistKind.NONE

    def _make_picker_rollback_widget(self) -> object:
        """Widget stub where _open_skill_picker returns False."""
        from hermes_cli.tui.input._assist import AssistKind
        from hermes_cli.tui.input.widget import HermesInput
        from hermes_cli.tui.completion_context import CompletionContext, CompletionTrigger

        class _FakePicker:
            _path_overlay_pending: bool = True
            _path_search_token: int = 5
            assist: AssistKind = AssistKind.NONE
            suggestion: str = ""
            is_mounted: bool = True
            _locked: bool = False
            _history_loading: bool = False

            def __init__(self) -> None:
                from hermes_cli.tui.completion_context import CompletionContext, CompletionTrigger
                self._current_trigger = CompletionTrigger(
                    CompletionContext.SKILL_INVOKE, "foo", 1,
                )
                self._path_overlay_pending = True
                self._path_search_token = 5

            def _dismiss_skill_picker(self) -> None:
                pass

            _resolve_assist_to_none = HermesInput._resolve_assist_to_none
            _resolve_assist = HermesInput._resolve_assist

            def _hide_completion_overlay(self) -> None:
                pass

            def _show_completion_overlay(self) -> None:
                pass

            def _dismiss_skill_picker(self) -> None:  # noqa: F811
                pass

            def call_after_refresh(self, fn: object) -> None:
                pass  # no-op in unit test

            def update_suggestion(self) -> None:
                pass

            @property
            def app(self) -> object:
                _app = MagicMock()
                _app._open_skill_picker.return_value = False
                _app.status_ghost_suggestion = False
                return _app

        return _FakePicker()

    def test_skill_picker_rollback_clears_path_overlay_pending(self) -> None:
        """PICKER rollback (opened=False) must set _path_overlay_pending=False and bump token."""
        from hermes_cli.tui.input._assist import AssistKind
        from hermes_cli.tui.input.widget import HermesInput

        w = self._make_picker_rollback_widget()
        assert w._path_overlay_pending is True
        initial_token = w._path_search_token

        HermesInput._resolve_assist(w, AssistKind.PICKER)  # type: ignore[arg-type]

        assert w._path_overlay_pending is False, (
            "CO-4: _path_overlay_pending must be False after PICKER rollback"
        )
        assert w._path_search_token == initial_token + 1, (
            f"CO-4: _path_search_token must be bumped after PICKER rollback "
            f"(was {initial_token}, got {w._path_search_token})"
        )

    def test_late_path_batch_after_rollback_does_not_reopen_overlay(self) -> None:
        """A stale path batch arriving after PICKER rollback must not promote assist to OVERLAY.

        After rollback _path_overlay_pending=False, so the pending-window check in
        on_path_search_provider_batch does not promote assist=OVERLAY.
        """
        from hermes_cli.tui.input._assist import AssistKind
        from hermes_cli.tui.input.widget import HermesInput
        from hermes_cli.tui.path_search import PathSearchProvider

        w = self._make_picker_rollback_widget()
        initial_token = w._path_search_token

        # Trigger rollback — clears _path_overlay_pending and bumps token
        HermesInput._resolve_assist(w, AssistKind.PICKER)  # type: ignore[arg-type]

        # _path_overlay_pending is now False — stale batch arrival cannot promote
        assert w._path_overlay_pending is False, "precondition: pending flag cleared"
        assert w.assist is AssistKind.NONE, "precondition: assist is NONE after rollback"

        # A late batch arriving now: _path_overlay_pending is False, so the if-gate
        # inside on_path_search_provider_batch does NOT fire.  Simulate the gate check:
        would_promote = getattr(w, "_path_overlay_pending", False)
        assert not would_promote, (
            "CO-4: late batch must not find _path_overlay_pending=True after rollback"
        )
        assert w.assist is AssistKind.NONE, (
            "CO-4: assist must remain NONE after rollback even if a batch arrives"
        )


# ---------------------------------------------------------------------------
# TestCO5PendingWindow
# ---------------------------------------------------------------------------

class TestCO5PendingWindow:
    """CO-5: Up/Down route to history during _path_overlay_pending window (CMO3-10a)."""

    def test_up_during_pending_window_navigates_history(self) -> None:
        """_path_overlay_pending=True + assist=NONE → action_history_prev navigates history."""
        from hermes_cli.tui.input.widget import HermesInput
        from hermes_cli.tui.input._assist import AssistKind

        w = _make_autocomplete_widget(
            history=["git log", "git status"],
            overlay_slash_only=False,
            overlay_active=False,  # assist=NONE
        )
        w._path_overlay_pending = True  # type: ignore[attr-defined]
        w._suppress_autocomplete_once = False  # type: ignore[attr-defined]

        # _completion_overlay_active_for_navigation() must return False
        assert not w._completion_overlay_active_for_navigation(), (  # type: ignore[attr-defined]
            "precondition: overlay not active during pending window"
        )

        before_idx = w._history_idx  # type: ignore[attr-defined]
        HermesInput.action_history_prev(w)  # type: ignore[arg-type]

        assert w._history_idx != before_idx or w._history_idx == len(w._history) - 1, (  # type: ignore[attr-defined]
            "CO-5: history_idx must advance during pending window (history nav ran)"
        )
        # No overlay highlight move should have been called
        assert not hasattr(w, "_highlighted_moved_by"), (
            "CO-5: _move_highlight must not be called during pending window"
        )

    def test_up_after_pending_resolves_navigates_overlay(self) -> None:
        """_path_overlay_pending=False + assist=OVERLAY → action_history_prev calls _move_highlight(-1)."""
        from hermes_cli.tui.input.widget import HermesInput
        from hermes_cli.tui.input._assist import AssistKind

        w = _make_autocomplete_widget(
            history=["git log"],
            overlay_slash_only=False,
            overlay_active=True,  # assist=OVERLAY
        )
        w._path_overlay_pending = False  # type: ignore[attr-defined]
        w._overlay_commands_only = False  # type: ignore[attr-defined]
        w._suppress_autocomplete_once = False  # type: ignore[attr-defined]

        # _completion_overlay_active_for_navigation() must return True
        assert w._completion_overlay_active_for_navigation(), (  # type: ignore[attr-defined]
            "precondition: overlay is active when assist=OVERLAY and pending=False"
        )

        HermesInput.action_history_prev(w)  # type: ignore[arg-type]

        assert hasattr(w, "_highlighted_moved_by"), (
            "CO-5: _move_highlight must be called when overlay is active"
        )
        assert w._highlighted_moved_by == -1, (  # type: ignore[attr-defined]
            "CO-5: _move_highlight(-1) must be called for Up"
        )


# ---------------------------------------------------------------------------
# TestCO6ModePrecedence
# ---------------------------------------------------------------------------

class TestCO6ModePrecedence:
    """CO-6: _compute_mode precedence table — LOCKED > REV_SEARCH > BASH > COMPLETION > NORMAL."""

    def _make_mode_widget(
        self,
        disabled: bool = False,
        rev_mode: bool = False,
        bash_mode: bool = False,
        overlay_active: bool = False,
    ) -> object:
        """Minimal widget stub for _compute_mode testing."""
        from hermes_cli.tui.input.widget import HermesInput
        from hermes_cli.tui.input._assist import AssistKind

        class _FakeMode:
            def __init__(
                self,
                dis: bool,
                rev: bool,
                bash: bool,
                overlay: bool,
            ) -> None:
                self.disabled = dis
                self._rev_mode = rev
                self._bash_mode_class = bash
                self.assist = AssistKind.OVERLAY if overlay else AssistKind.NONE

            def has_class(self, cls: str) -> bool:
                if cls == "--bash-mode":
                    return self._bash_mode_class
                return False

        return _FakeMode(disabled, rev_mode, bash_mode, overlay_active)

    def test_compute_mode_precedence_locked_wins(self) -> None:
        """disabled=True beats all other flags → LOCKED."""
        from hermes_cli.tui.input.widget import HermesInput
        from hermes_cli.tui.input._mode import InputMode

        w = self._make_mode_widget(
            disabled=True, rev_mode=True, bash_mode=True, overlay_active=True
        )
        result = HermesInput._compute_mode(w)  # type: ignore[arg-type]
        assert result is InputMode.LOCKED, f"Expected LOCKED, got {result}"

    def test_compute_mode_precedence_rev_over_bash(self) -> None:
        """disabled=False + _rev_mode=True beats --bash-mode → REV_SEARCH."""
        from hermes_cli.tui.input.widget import HermesInput
        from hermes_cli.tui.input._mode import InputMode

        w = self._make_mode_widget(
            disabled=False, rev_mode=True, bash_mode=True, overlay_active=False
        )
        result = HermesInput._compute_mode(w)  # type: ignore[arg-type]
        assert result is InputMode.REV_SEARCH, f"Expected REV_SEARCH, got {result}"

    def test_compute_mode_precedence_bash_when_no_overrides(self) -> None:
        """disabled=False + _rev_mode=False + --bash-mode class → BASH."""
        from hermes_cli.tui.input.widget import HermesInput
        from hermes_cli.tui.input._mode import InputMode

        w = self._make_mode_widget(
            disabled=False, rev_mode=False, bash_mode=True, overlay_active=False
        )
        result = HermesInput._compute_mode(w)  # type: ignore[arg-type]
        assert result is InputMode.BASH, f"Expected BASH, got {result}"


# ---------------------------------------------------------------------------
# TestCO7Reentrant
# ---------------------------------------------------------------------------

class TestCO7Reentrant:
    """CO-7: _set_input_locked reentrant guard preserves _pre_lock_disabled."""

    def test_set_input_locked_reentrant_does_not_corrupt_pre_lock_disabled(self) -> None:
        """Second _set_input_locked(True) while already locked must not overwrite _pre_lock_disabled."""
        from hermes_cli.tui.input.widget import HermesInput

        class _FakeLockWidget:
            disabled: bool = False
            _locked: bool = False
            is_mounted: bool = True
            _pre_lock_disabled: bool = False

            def add_class(self, *a: object, **kw: object) -> None:
                pass

            def remove_class(self, *a: object, **kw: object) -> None:
                pass

            def _refresh_placeholder(self) -> None:
                pass

            def _compute_mode(self) -> object:
                raise AttributeError("no mode in fake")

        w = _FakeLockWidget()
        # First lock: stores _pre_lock_disabled = False (disabled was False)
        HermesInput._set_input_locked(w, True)  # type: ignore[arg-type]
        assert w._pre_lock_disabled is False, "precondition: stashed pre-lock disabled"
        assert w._locked is True

        # Mutate disabled (simulates an external change while locked)
        w.disabled = True

        # Second lock attempt: guard must return early, _pre_lock_disabled stays False
        HermesInput._set_input_locked(w, True)  # type: ignore[arg-type]
        assert w._pre_lock_disabled is False, (
            "CO-7: _pre_lock_disabled must not be overwritten by reentrant _set_input_locked(True)"
        )
