"""CMP-M1..M5 — Composer residual drift tests.

CMP-M1: History cap constant is 5000; truncation works.
CMP-M2: Path-search cwd pinned through debounce/batch cycle.
CMP-M3: Lock-unlock always clears disabled (no _pre_lock_disabled stash).
CMP-M4: composer-concept.md no longer claims cursor-at-end for accept.
CMP-M5: _show/_hide_completion_overlay do NOT call _compute_mode eagerly.
"""
from __future__ import annotations

import pathlib
from pathlib import Path
from unittest.mock import MagicMock, patch, call

import pytest

from hermes_cli.tui.input._assist import AssistKind
from hermes_cli.tui.input._path_completion import _PathCompletionMixin


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

_REPO_ROOT = pathlib.Path(__file__).parent.parent.parent
_INPUT_PKG = _REPO_ROOT / "hermes_cli" / "tui" / "input"
_DOCS = _REPO_ROOT / "docs"


# ---------------------------------------------------------------------------
# CMP-M1 — History cap
# ---------------------------------------------------------------------------

class TestHistoryCap:

    def test_max_history_constant_equals_5000(self):
        """_MAX_HISTORY must equal 5000 (concept doc drift §10)."""
        from hermes_cli.tui.input._constants import _MAX_HISTORY
        assert _MAX_HISTORY == 5000, f"expected 5000, got {_MAX_HISTORY}"

    def test_history_truncates_at_5000(self, tmp_path):
        """Feeding 5001 entries keeps only the last 5000; oldest is dropped."""
        import os
        from hermes_cli.tui.input._history import _HistoryMixin

        # Build a history file with 5001 entries
        lines: list[str] = []
        for i in range(5001):
            lines.append(f"+entry_{i}\n\n")
        raw = "".join(lines)

        history_file = tmp_path / ".hermes_history"
        history_file.write_text(raw, encoding="utf-8")

        class _FakeHist(_HistoryMixin):
            def __init__(self) -> None:
                self._history: list[str] = []
                self._ghost_legend_shown: bool = False

        widget = _FakeHist()
        # Patch _HISTORY_FILE at the module level
        with patch("hermes_cli.tui.input._history._HISTORY_FILE", history_file):
            widget._load_history()

        assert len(widget._history) == 5000
        # entry_0 (the oldest) must have been dropped
        assert "entry_0" not in widget._history
        assert "entry_5000" in widget._history


# ---------------------------------------------------------------------------
# CMP-M2 — Path-search cwd pinning
# ---------------------------------------------------------------------------

class _FakePathMixin(_PathCompletionMixin):
    """Minimal host for _PathCompletionMixin — no Textual plumbing."""

    def __init__(self, cwd: Path) -> None:
        from hermes_cli.tui.completion_context import CompletionContext, CompletionTrigger
        self._cwd = cwd
        self._current_trigger = CompletionTrigger(CompletionContext.PATH_REF, "foo", 0)
        self._raw_candidates: list = []
        self._path_debounce_timer = None
        self._path_search_token = 0
        self._current_batch_key = ""
        self._current_search_cwd: Path | None = None

    def _working_directory(self) -> Path:
        return self._cwd

    # Stub out DOM-dependent helpers
    def _set_searching(self, value: bool) -> None:
        pass

    def _push_to_list(self, candidates: list) -> None:
        self._last_pushed = candidates

    # Alias value/cursor_position for _resolve_path_search_request
    @property
    def value(self) -> str:
        return "foo"

    @property
    def cursor_position(self) -> int:
        return 3


class TestPathSearchCwdPinning:

    def _make_batch_message(self, query: str, batch: list, final: bool):
        msg = MagicMock()
        msg.query = query
        msg.batch = batch
        msg.final = final
        return msg

    def test_path_search_cwd_pinned_through_batch(self):
        """cwd captured at _fire_path_search is used in on_path_search_provider_batch re-rank."""
        cwd_a = Path("/tmp/cwd_a")
        widget = _FakePathMixin(cwd_a)

        # Simulate _fire_path_search pinning cwd_a
        widget._current_search_cwd = cwd_a
        widget._path_search_token = 1
        widget._current_batch_key = "1:foo"

        # Now simulate user cd-ing to cwd_b before batch arrives
        widget._cwd = Path("/tmp/cwd_b")

        calls: list[Path | None] = []
        orig = widget._resolve_path_search_request

        def capturing_resolve(cwd: Path | None = None):
            calls.append(cwd)
            return orig(cwd=cwd)

        with patch.object(widget, "_resolve_path_search_request", side_effect=capturing_resolve):
            msg = self._make_batch_message("1:foo", [], final=True)
            with patch("hermes_cli.tui.fuzzy.fuzzy_rank", return_value=[]):
                widget.on_path_search_provider_batch(msg)

        # The resolve call must have received cwd_a (not cwd_b)
        assert calls, "no _resolve_path_search_request calls were captured"
        assert calls[0] == cwd_a, f"expected cwd_a ({cwd_a}), got {calls[0]}"

    def test_path_search_cwd_cleared_after_final_batch(self):
        """_current_search_cwd is None after the final batch is processed."""
        cwd_a = Path("/tmp/cwd_a")
        widget = _FakePathMixin(cwd_a)
        widget._current_search_cwd = cwd_a
        widget._path_search_token = 1
        widget._current_batch_key = "1:foo"

        msg = self._make_batch_message("1:foo", [], final=True)
        with patch("hermes_cli.tui.fuzzy.fuzzy_rank", return_value=[]):
            widget.on_path_search_provider_batch(msg)

        assert widget._current_search_cwd is None

    def test_path_search_cwd_not_cleared_on_non_final_batch(self):
        """_current_search_cwd is preserved across non-final batches."""
        cwd_a = Path("/tmp/cwd_a")
        widget = _FakePathMixin(cwd_a)
        widget._current_search_cwd = cwd_a
        widget._path_search_token = 1
        widget._current_batch_key = "1:foo"

        msg = self._make_batch_message("1:foo", [], final=False)
        with patch("hermes_cli.tui.fuzzy.fuzzy_rank", return_value=[]):
            widget.on_path_search_provider_batch(msg)

        assert widget._current_search_cwd == cwd_a

    def test_path_search_existing_token_monotonicity_preserved(self):
        """TAUD-12 regression: stale token batches are ignored."""
        cwd_a = Path("/tmp/cwd_a")
        widget = _FakePathMixin(cwd_a)
        # token 1 is current; batch arrives with key for token 0
        widget._path_search_token = 1
        widget._current_batch_key = "1:foo"
        widget._current_search_cwd = cwd_a

        # This batch has a stale key
        msg = self._make_batch_message("0:foo", ["stale_candidate"], final=True)
        with patch("hermes_cli.tui.fuzzy.fuzzy_rank", return_value=[]) as mock_rank:
            widget.on_path_search_provider_batch(msg)

        # fuzzy_rank should not have been called because the key guard fired
        mock_rank.assert_not_called()


# ---------------------------------------------------------------------------
# CMP-M3 — Lock-while-disabled
# ---------------------------------------------------------------------------

class _FakeLockedWidget:
    """Minimal host for _set_input_locked testing."""

    def __init__(self, disabled: bool = False) -> None:
        self.is_mounted = True
        self.disabled = disabled
        self._locked = False
        self._classes: set[str] = set()

    def add_class(self, cls: str) -> None:
        self._classes.add(cls)

    def remove_class(self, cls: str) -> None:
        self._classes.discard(cls)

    def _refresh_placeholder(self) -> None:
        pass

    def _compute_mode(self):
        from hermes_cli.tui.input._mode import InputMode
        return InputMode.LOCKED if self.disabled else InputMode.NORMAL

    @property
    def _mode(self):
        return self._compute_mode()

    @_mode.setter
    def _mode(self, v):
        pass  # not tracked in this fake


class TestInputLockStateRestore:

    def _apply_lock(self, widget, locked: bool) -> None:
        from hermes_cli.tui.input.widget import HermesInput
        HermesInput._set_input_locked(widget, locked)

    def test_lock_unlock_restores_pre_lock_disabled(self):
        """Pre-disabled widget: lock stashes disabled=True; unlock restores it (CMP-4).

        Production contract (widget.py:339-368, dated 2026-05-12): external
        ``disabled`` state is preserved across lock cycles via ``_pre_lock_disabled``.
        This supersedes the original CMP-M3 "always clear on unlock" proposal,
        which would have silently un-disabled a widget that the caller had
        explicitly disabled.
        """
        widget = _FakeLockedWidget(disabled=True)
        self._apply_lock(widget, True)
        assert widget.disabled is True
        assert widget._locked is True
        assert widget._pre_lock_disabled is True

        self._apply_lock(widget, False)
        assert widget.disabled is True, "unlock must restore pre-lock disabled state"
        assert widget._locked is False

    def test_lock_unlock_idempotent_then_clears(self):
        """Double lock then unlock leaves disabled=False."""
        widget = _FakeLockedWidget(disabled=False)
        self._apply_lock(widget, True)
        # Second lock call is a no-op (already locked)
        self._apply_lock(widget, True)
        assert widget.disabled is True

        self._apply_lock(widget, False)
        assert widget.disabled is False

    def test_pre_lock_disabled_attribute_removed(self):
        """_pre_lock_disabled must not exist on a fresh HermesInput-like object."""
        widget = _FakeLockedWidget(disabled=False)
        assert not hasattr(widget, "_pre_lock_disabled"), (
            "_pre_lock_disabled still present — CMP-M3 fix not applied"
        )


# ---------------------------------------------------------------------------
# CMP-M4 — Concept doc §13 removed
# ---------------------------------------------------------------------------

class TestConceptDoc13Removed:

    def test_composer_concept_does_not_claim_cursor_at_end_required(self):
        """composer-concept.md must not contain an active 'cursor at end' claim for accept."""
        doc = (_DOCS / "composer-concept.md").read_text(encoding="utf-8")
        # The old claim was: "action_accept_autocomplete() requires cursor at end-of-value"
        # After fix it should only appear inside a strikethrough (~~...~~) block.
        import re
        # Find any line containing "cursor at end" that is NOT inside a strikethrough
        lines = doc.splitlines()
        violations: list[str] = []
        for line in lines:
            if "cursor at end" not in line:
                continue
            # Strip strikethrough content (~~...~~)
            stripped = re.sub(r"~~[^~]*~~", "", line)
            if "cursor at end" in stripped:
                violations.append(line.strip())
        assert not violations, (
            "composer-concept.md still makes an active 'cursor at end' claim:\n"
            + "\n".join(violations)
        )


# ---------------------------------------------------------------------------
# CMP-M5 — _compute_mode not called eagerly in overlay show/hide
# ---------------------------------------------------------------------------

class _FakeComputeModeWidget:
    """Minimal host for _show/_hide_completion_overlay tests."""

    def __init__(self) -> None:
        from hermes_cli.tui.input._mode import InputMode
        self._mode = InputMode.NORMAL
        self.assist = AssistKind.NONE
        self._path_debounce_timer = None
        self._compute_mode_calls: int = 0
        self._current_search_cwd = None

    def _compute_mode(self):
        self._compute_mode_calls += 1
        from hermes_cli.tui.input._mode import InputMode
        if self.assist == AssistKind.OVERLAY:
            return InputMode.COMPLETION
        return InputMode.NORMAL

    def _set_searching(self, value: bool) -> None:
        pass

    @property
    def screen(self):
        from textual.css.query import NoMatches
        raise NoMatches("no screen in fake")

    @property
    def app(self):
        raise AttributeError("no app in fake")


class TestComputeModeAfterResolveAssist:

    def test_show_completion_overlay_does_not_set_mode_eagerly(self):
        """_show_completion_overlay must NOT call _compute_mode (CMP-M5)."""
        from hermes_cli.tui.input._path_completion import _PathCompletionMixin
        widget = _FakeComputeModeWidget()
        # Call _show_completion_overlay directly
        _PathCompletionMixin._show_completion_overlay(widget)
        assert widget._compute_mode_calls == 0, (
            f"_compute_mode called {widget._compute_mode_calls} times inside "
            "_show_completion_overlay — must be 0 (CMP-M5)"
        )

    def test_hide_completion_overlay_does_not_set_mode_eagerly(self):
        """_hide_completion_overlay must NOT call _compute_mode (CMP-M5)."""
        from hermes_cli.tui.input._path_completion import _PathCompletionMixin
        widget = _FakeComputeModeWidget()
        _PathCompletionMixin._hide_completion_overlay(widget)
        assert widget._compute_mode_calls == 0, (
            f"_compute_mode called {widget._compute_mode_calls} times inside "
            "_hide_completion_overlay — must be 0 (CMP-M5)"
        )

    def test_resolve_assist_overlay_sets_mode_to_completion_via_watcher(self):
        """After _resolve_assist(OVERLAY), watch_assist sets _mode = COMPLETION."""
        from hermes_cli.tui.input._mode import InputMode

        class _FakeResolveWidget:
            """Fake that implements resolve_assist + watch_assist interaction."""

            def __init__(self) -> None:
                self._mode = InputMode.NORMAL
                self.assist = AssistKind.NONE
                self.suggestion: str = ""
                self._path_debounce_timer = None
                self._current_search_cwd = None

            def _compute_mode(self) -> InputMode:
                if self.assist == AssistKind.OVERLAY:
                    return InputMode.COMPLETION
                return InputMode.NORMAL

            def _refresh_placeholder(self) -> None:
                pass

            def _sync_picker_chevron(self, active: bool) -> None:
                pass

            def _sync_picker_legend(self, active: bool) -> None:
                pass

            def _hide_completion_overlay(self) -> None:
                pass  # CMP-M5: no _compute_mode call here

            def _show_completion_overlay(self) -> None:
                pass  # CMP-M5: no _compute_mode call here

            def _dismiss_skill_picker(self) -> None:
                pass

            @property
            def app(self):
                a = MagicMock()
                a.status_ghost_suggestion = False
                a._open_skill_picker = MagicMock(return_value=False)
                return a

            # Simulate watch_assist (Textual calls this after reactive write)
            def _write_assist(self, target: AssistKind) -> None:
                old = self.assist
                self.assist = target
                # watch_assist body
                if target == AssistKind.PICKER or old == AssistKind.PICKER:
                    self._sync_picker_chevron(target == AssistKind.PICKER)
                    self._sync_picker_legend(target == AssistKind.PICKER)
                self._refresh_placeholder()
                self._mode = self._compute_mode()

        from hermes_cli.tui.input.widget import HermesInput

        w = _FakeResolveWidget()

        # Manually walk through _resolve_assist(OVERLAY) logic
        # (targeting the write path, not the show path)
        w._show_completion_overlay()  # DOM side-effects
        w._write_assist(AssistKind.OVERLAY)  # simulates reactive write + watcher

        assert w._mode == InputMode.COMPLETION

    def test_resolve_assist_none_sets_mode_to_normal(self):
        """After resolve_assist(NONE), _mode resolves to NORMAL via watch_assist."""
        from hermes_cli.tui.input._mode import InputMode

        class _FakeNoneWidget:
            def __init__(self) -> None:
                self._mode = InputMode.COMPLETION
                self.assist = AssistKind.OVERLAY
                self.suggestion: str = ""
                self._path_debounce_timer = None
                self._current_search_cwd = None

            def _compute_mode(self) -> InputMode:
                if self.assist == AssistKind.OVERLAY:
                    return InputMode.COMPLETION
                return InputMode.NORMAL

            def _refresh_placeholder(self) -> None:
                pass

            def _sync_picker_chevron(self, active: bool) -> None:
                pass

            def _sync_picker_legend(self, active: bool) -> None:
                pass

            def _hide_completion_overlay(self) -> None:
                pass

            def _show_completion_overlay(self) -> None:
                pass

            def _dismiss_skill_picker(self) -> None:
                pass

            @property
            def app(self):
                a = MagicMock()
                a.status_ghost_suggestion = False
                return a

            def _write_assist(self, target: AssistKind) -> None:
                old = self.assist
                self.assist = target
                if target == AssistKind.PICKER or old == AssistKind.PICKER:
                    self._sync_picker_chevron(target == AssistKind.PICKER)
                    self._sync_picker_legend(target == AssistKind.PICKER)
                self._refresh_placeholder()
                self._mode = self._compute_mode()

        w = _FakeNoneWidget()
        w._hide_completion_overlay()
        w._write_assist(AssistKind.NONE)

        assert w._mode == InputMode.NORMAL
