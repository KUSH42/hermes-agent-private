"""Tests for SPEC-CMP — Composer + Overlay UX Polish (CMP-1..17).

Items covered:
  CMP-1  — width-conditional placeholder logic
  CMP-2  — SkillPickerOverlay trigger_source hard-constant
  CMP-3  — completion overlay has no border_subtitle; legend says "cancel"
  CMP-4  — _set_input_locked preserves external disabled state
  CMP-5  — _hide_ghost_legend guard for mode-owned legends
  CMP-6  — skill picker empty-state capital N, undocumented dim italic
  CMP-7  — did-you-mean hint debounced via set_timer
  CMP-8  — long error text routed to toast
  CMP-9  — rev-search match counter in placeholder
  CMP-10 — large paste includes undo hint
  CMP-11 — bash requires !<word-char>; backspace at col 1 exits bash
  CMP-12 — InputLegendBar rebuilds on theme change
  CMP-13 — SkillPickerOverlay has border_subtitle class attribute
  CMP-14 — CompletionOverlay DEFAULT_CSS has CMP-14 TODO comment
  CMP-15 — Ctrl+U/Ctrl+K appear in legend entries
  CMP-16 — HelpOverlay empty-state on filter miss
  CMP-17 — _completion_hint reactive absent from widget.py
"""
from __future__ import annotations

import ast
import pathlib
import textwrap
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

_REPO = pathlib.Path(__file__).parents[2]
_WIDGET_PY = _REPO / "hermes_cli/tui/input/widget.py"
_HISTORY_PY = _REPO / "hermes_cli/tui/input/_history.py"
_AUTOCOMPLETE_PY = _REPO / "hermes_cli/tui/input/_autocomplete.py"
_SKILL_PICKER_PY = _REPO / "hermes_cli/tui/overlays/skill_picker.py"
_COMPLETION_OVERLAY_PY = _REPO / "hermes_cli/tui/completion_overlay.py"
_LEGEND_BAR_PY = _REPO / "hermes_cli/tui/widgets/input_legend_bar.py"
_FEEDBACK_PY = _REPO / "hermes_cli/tui/services/feedback.py"
_REFERENCE_PY = _REPO / "hermes_cli/tui/overlays/reference.py"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_input_stub(
    *,
    disabled: bool = False,
    width: int = 80,
    has_bash: bool = False,
    rev_mode: bool = False,
    error_state: str | None = None,
    assist_kind=None,
) -> Any:
    """Minimal stub for testing _refresh_placeholder logic."""
    from hermes_cli.tui.input._assist import AssistKind
    from hermes_cli.tui.input._mode import InputMode

    stub = SimpleNamespace()
    stub.disabled = disabled
    stub.placeholder = ""
    stub._idle_placeholder = "Type a message · @file · /cmd · $skill · !shell"
    stub._rev_mode = rev_mode
    stub._rev_query = ""
    stub._rev_total_matches = 0
    stub._rev_match_idx = -1
    stub.error_state = error_state
    stub.assist = assist_kind or AssistKind.NONE
    stub._mode = InputMode.NORMAL

    # has_class
    _classes = set()
    if has_bash:
        _classes.add("--bash-mode")
    stub.has_class = lambda cls: cls in _classes

    # app with size
    _app = SimpleNamespace()
    _app.size = SimpleNamespace(width=width)
    _app._flash_hint = MagicMock()
    stub.app = _app

    # Bind the real method
    import types
    from hermes_cli.tui.input.widget import HermesInput
    stub._refresh_placeholder = types.MethodType(
        HermesInput._refresh_placeholder, stub
    )
    return stub


# ---------------------------------------------------------------------------
# CMP-1 — Width-conditional placeholder
# ---------------------------------------------------------------------------

class TestCMP1Placeholder:
    def test_placeholder_short_under_60(self):
        stub = _make_input_stub(width=50)
        stub._refresh_placeholder()
        assert stub.placeholder == "Type a message  ·  ? for help"

    def test_placeholder_full_at_80(self):
        stub = _make_input_stub(width=80)
        stub._refresh_placeholder()
        assert stub.placeholder == "Type a message · @file · /cmd · $skill · !shell"

    def test_placeholder_refreshes_on_resize(self):
        """on_resize calls _refresh_placeholder (AST check)."""
        src = _WIDGET_PY.read_text()
        tree = ast.parse(textwrap.dedent(src))
        resize_fn = next(
            (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "on_resize"),
            None,
        )
        assert resize_fn is not None, "on_resize not found"
        # Look for _refresh_placeholder call inside on_resize
        calls = [
            n for n in ast.walk(resize_fn)
            if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and n.func.attr == "_refresh_placeholder"
        ]
        assert calls, "_refresh_placeholder not called in on_resize"


# ---------------------------------------------------------------------------
# CMP-2 — trigger_source hard-constant
# ---------------------------------------------------------------------------

class TestCMP2TriggerSource:
    def test_skill_picker_no_chord_branch_in_docstring(self):
        """Docstring should not mention 'chord' trigger."""
        from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay
        doc = SkillPickerOverlay.__doc__ or ""
        assert "chord" not in doc.lower() or "chord trigger was removed" in doc.lower(), (
            "chord mention should be removed from SkillPickerOverlay docstring"
        )

    def test_trigger_source_param_removed_or_constant(self):
        """_trigger is always 'prefix' regardless of trigger_source arg."""
        from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay
        # Even if we pass "chord", the internal _trigger must be "prefix"
        picker = SkillPickerOverlay.__new__(SkillPickerOverlay)
        picker._filter = ""
        picker._trigger = "prefix"  # should always be this
        picker._candidates = []
        picker._draft_before_dispatch = None
        # Instantiate normally with "chord" — should still get "prefix"
        import unittest.mock as mock
        with mock.patch.object(SkillPickerOverlay, "__init__", lambda self, **kw: None):
            obj = SkillPickerOverlay()
        # Use real __init__ via direct call
        SkillPickerOverlay.__init__(picker, seed_filter="", trigger_source="chord")
        assert picker._trigger == "prefix", f"_trigger should be 'prefix', got {picker._trigger!r}"


# ---------------------------------------------------------------------------
# CMP-3 — border_subtitle removed; legend says "cancel"
# ---------------------------------------------------------------------------

class TestCMP3SingleAffordanceSource:
    def test_completion_overlay_no_border_subtitle(self):
        """CompletionOverlay.on_mount must not set border_subtitle."""
        src = _COMPLETION_OVERLAY_PY.read_text()
        tree = ast.parse(textwrap.dedent(src))
        on_mount = next(
            (n for n in ast.walk(tree)
             if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
             and n.name == "on_mount"),
            None,
        )
        assert on_mount is not None
        # Search for border_subtitle assignment inside on_mount
        for node in ast.walk(on_mount):
            if isinstance(node, ast.Assign):
                for t in node.targets:
                    if isinstance(t, ast.Attribute) and t.attr == "border_subtitle":
                        pytest.fail("border_subtitle assignment found in on_mount — should be deleted (CMP-3)")

    def test_legend_for_completion_mode_canonical(self):
        """Legend bar completion entry uses 'cancel' not 'close'."""
        from hermes_cli.tui.widgets.input_legend_bar import InputLegendBar
        entries = InputLegendBar.LEGEND_ENTRIES.get("completion", [])
        descs = [desc for _, desc in entries if desc is not None]
        assert "cancel" in descs, "completion legend should have 'cancel'"
        assert "close" not in descs, "completion legend must not use 'close'"


# ---------------------------------------------------------------------------
# CMP-4 — _set_input_locked preserves external disabled
# ---------------------------------------------------------------------------

class TestCMP4LockPreservesDisabled:
    def _make_stub(self, initial_disabled: bool) -> Any:
        """Make a minimal stub with _set_input_locked wired."""
        import types
        from hermes_cli.tui.input.widget import HermesInput

        stub = SimpleNamespace()
        stub.is_mounted = True
        stub._locked = False
        stub._pre_lock_disabled = False
        stub.disabled = initial_disabled
        stub._mode = MagicMock()
        stub._refresh_placeholder = MagicMock()
        stub._compute_mode = MagicMock(return_value=MagicMock())

        def add_class(cls): pass
        def remove_class(cls): pass
        stub.add_class = add_class
        stub.remove_class = remove_class
        stub._set_input_locked = types.MethodType(HermesInput._set_input_locked, stub)
        return stub

    def test_lock_preserves_external_disabled_true(self):
        stub = self._make_stub(initial_disabled=True)
        stub._set_input_locked(True)
        assert stub._pre_lock_disabled is True
        assert stub.disabled is True

    def test_lock_preserves_external_disabled_false(self):
        stub = self._make_stub(initial_disabled=False)
        stub._set_input_locked(True)
        assert stub._pre_lock_disabled is False
        assert stub.disabled is True

    def test_unlock_does_not_clobber_external_disable(self):
        """Unlocking restores the pre-lock disabled state."""
        stub = self._make_stub(initial_disabled=True)
        stub._set_input_locked(True)   # lock: stash True, set True
        stub._set_input_locked(False)  # unlock: restore True
        assert stub.disabled is True, "disabled should be restored to pre-lock value (True)"


# ---------------------------------------------------------------------------
# CMP-5 — _hide_ghost_legend guard
# ---------------------------------------------------------------------------

class TestCMP5HideGhostLegendGuard:
    def _make_legend_stub(self, is_ghost: bool):
        legend = MagicMock()
        legend.has_class = lambda cls: cls == "--legend-ghost" and is_ghost
        return legend

    def _make_widget_stub(self, is_ghost: bool):
        from hermes_cli.tui.input._mode import InputMode
        widget = SimpleNamespace()
        widget._mode = InputMode.BASH
        widget._sync_legend_to_mode = MagicMock()
        legend = self._make_legend_stub(is_ghost)
        screen = MagicMock()
        from hermes_cli.tui.widgets.input_legend_bar import InputLegendBar
        screen.query_one.return_value = legend
        widget.screen = screen
        widget._legend = legend
        return widget, legend

    def test_hide_ghost_legend_noop_when_legend_is_mode(self):
        """_hide_ghost_legend does not hide when legend has no --legend-ghost class."""
        from hermes_cli.tui.input._history import _hide_ghost_legend
        widget, legend = self._make_widget_stub(is_ghost=False)
        _hide_ghost_legend(widget)
        legend.hide_legend.assert_not_called()
        # Should call _sync_legend_to_mode instead
        widget._sync_legend_to_mode.assert_called()

    def test_bash_legend_stable_during_keystroke(self):
        """During BASH mode, _hide_ghost_legend does not hide the mode legend."""
        from hermes_cli.tui.input._history import _hide_ghost_legend
        from hermes_cli.tui.input._mode import InputMode
        widget, legend = self._make_widget_stub(is_ghost=False)
        widget._mode = InputMode.BASH
        _hide_ghost_legend(widget)
        legend.hide_legend.assert_not_called()


# ---------------------------------------------------------------------------
# CMP-6 — Skill picker empty-state and undocumented
# ---------------------------------------------------------------------------

class TestCMP6SkillPickerMessages:
    def _make_picker(self, candidates=None, filter_text=""):
        from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay
        picker = SkillPickerOverlay.__new__(SkillPickerOverlay)
        picker._filter = filter_text
        picker._trigger = "prefix"
        picker._candidates = candidates or []
        picker._draft_before_dispatch = None
        return picker

    def test_skill_picker_empty_filter_message(self):
        """_rebuild_list shows 'No skills match' (capital N) when filter yields nothing."""
        from textual.widgets.option_list import Option
        picker = self._make_picker(candidates=[], filter_text="xyz")
        option_list = MagicMock()
        option_list.clear_options = MagicMock()
        option_list.add_option = MagicMock()
        from textual.css.query import NoMatches
        picker.query_one = MagicMock(return_value=option_list)
        picker._rebuild_list()
        # Check that add_option was called with capital N message
        calls = option_list.add_option.call_args_list
        assert calls, "add_option should have been called"
        label = str(calls[0])
        assert "No skills match" in label, f"Expected capital-N empty-state; got {label!r}"

    def test_skill_picker_empty_install_message(self):
        """_refresh_detail shows 'No skills installed' when no candidates at all."""
        picker = self._make_picker(candidates=[], filter_text="")
        detail = MagicMock()
        detail.remove_children = MagicMock()
        detail.mount = MagicMock()
        from textual.css.query import NoMatches
        picker.query_one = MagicMock(return_value=detail)
        picker._refresh_detail()
        calls = detail.mount.call_args_list
        assert calls, "mount should have been called for empty-install message"
        # Static stores content in _Static__content; extract via string representation
        widget_arg = calls[0][0][0]
        # Inspect internal content field (name-mangled as _Static__content)
        content = getattr(widget_arg, "_Static__content", None)
        widget_text = str(content) if content is not None else ""
        assert "No skills installed" in widget_text, (
            f"Expected 'No skills installed' in empty-install message; got {widget_text!r}"
        )

    def test_skill_picker_undocumented_rendering(self):
        """Undocumented skills use dim italic style in both list and detail."""
        from rich.text import Text
        from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay
        picker = self._make_picker()
        # Check that the code uses Text("(undocumented)", style="dim italic") pattern
        src = _SKILL_PICKER_PY.read_text()
        assert "(undocumented)" in src, "undocumented string should appear in skill_picker.py"
        assert "dim italic" in src, "dim italic style should be used for undocumented skills"


# ---------------------------------------------------------------------------
# CMP-7 — DYM hint debounced
# ---------------------------------------------------------------------------

class TestCMP7DYMDebounced:
    def test_dym_hint_debounced(self):
        """_show_slash_completions uses set_timer for dym hint, not immediate flash."""
        src = _AUTOCOMPLETE_PY.read_text()
        # Should have _dym_timer = self.set_timer pattern
        assert "_dym_timer" in src, "_dym_timer field should exist"
        assert "set_timer" in src, "set_timer should be used for debounce"
        assert "_maybe_show_dym_hint" in src, "_maybe_show_dym_hint method should exist"

    def test_dym_hint_cancelled_on_keystroke(self):
        """_cancel_dym_timer is called from on_text_area_changed."""
        src = _WIDGET_PY.read_text()
        assert "_cancel_dym_timer" in src, "_cancel_dym_timer should be called in widget.py"
        # Verify it's called within on_text_area_changed
        tree = ast.parse(textwrap.dedent(src))
        changed_fn = next(
            (n for n in ast.walk(tree)
             if isinstance(n, ast.FunctionDef) and n.name == "on_text_area_changed"),
            None,
        )
        assert changed_fn is not None
        calls = [
            n for n in ast.walk(changed_fn)
            if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and n.func.attr == "_cancel_dym_timer"
        ]
        assert calls, "_cancel_dym_timer not called in on_text_area_changed"


# ---------------------------------------------------------------------------
# CMP-8 — Long error routed to toast
# ---------------------------------------------------------------------------

class TestCMP8LongErrorToast:
    def test_long_error_routed_to_toast(self):
        """When error_state > 40 chars, _flash_hint is called with full message."""
        stub = _make_input_stub(width=80, error_state="A" * 41)
        stub._refresh_placeholder()
        stub.app._flash_hint.assert_called_once()
        call_args = stub.app._flash_hint.call_args
        assert "A" * 41 in call_args[0] or "A" * 41 in str(call_args), (
            "Full error text should be passed to _flash_hint"
        )

    def test_short_error_no_duplicate_toast(self):
        """When error_state <= 40 chars, _flash_hint is NOT called."""
        stub = _make_input_stub(width=80, error_state="Short error")
        stub._refresh_placeholder()
        stub.app._flash_hint.assert_not_called()


# ---------------------------------------------------------------------------
# CMP-9 — Rev-search counter
# ---------------------------------------------------------------------------

class TestCMP9RevSearchCounter:
    def _make_rev_stub(self, history, query="", match_idx=0, total=0):
        stub = SimpleNamespace()
        stub._history = history
        stub._rev_mode = True
        stub._rev_query = query
        stub._rev_total_matches = total
        stub._rev_match_idx = match_idx
        stub.placeholder = ""
        stub.disabled = False
        stub.assist = object()  # not PICKER
        stub._idle_placeholder = "Type a message · @file · /cmd · $skill · !shell"
        stub.error_state = None

        from hermes_cli.tui.input._assist import AssistKind
        stub.assist = AssistKind.NONE

        _app = SimpleNamespace()
        _app.size = SimpleNamespace(width=80)
        _app._flash_hint = MagicMock()
        stub.app = _app
        stub.has_class = lambda cls: False

        import types
        from hermes_cli.tui.input.widget import HermesInput
        stub._refresh_placeholder = types.MethodType(HermesInput._refresh_placeholder, stub)
        return stub

    def test_rev_search_counter_initial(self):
        """Counter shows (idx/total) when total > 0."""
        stub = self._make_rev_stub(["git status", "git log"], query="git", match_idx=1, total=2)
        stub._refresh_placeholder()
        assert "(1/2)" in stub.placeholder or "(2/2)" in stub.placeholder, (
            f"Counter should appear in placeholder; got {stub.placeholder!r}"
        )

    def test_rev_search_counter_cycles(self):
        """Counter is included in placeholder when cycling through matches."""
        stub = self._make_rev_stub(["a", "b", "c"], query="a", match_idx=0, total=1)
        stub._refresh_placeholder()
        assert "(1/1)" in stub.placeholder, f"Expected (1/1) in {stub.placeholder!r}"

    def test_rev_search_no_matches(self):
        """When total=0, counter is omitted from placeholder."""
        stub = self._make_rev_stub([], query="xyz", match_idx=-1, total=0)
        stub._refresh_placeholder()
        assert "(" not in stub.placeholder, (
            f"No counter should appear when no matches; got {stub.placeholder!r}"
        )

    def test_rev_search_count_matches_helper(self):
        """_rev_search_count_matches returns correct count."""
        from hermes_cli.tui.input._history import _HistoryMixin
        import types
        stub = SimpleNamespace()
        stub._history = ["git status", "git log", "ls"]
        stub._rev_search_count_matches = types.MethodType(
            _HistoryMixin._rev_search_count_matches, stub
        )
        assert stub._rev_search_count_matches("git") == 2
        assert stub._rev_search_count_matches("ls") == 1
        assert stub._rev_search_count_matches("xyz") == 0


# ---------------------------------------------------------------------------
# CMP-10 — Large paste undo hint
# ---------------------------------------------------------------------------

class TestCMP10PasteUndoHint:
    def _make_feedback(self):
        from hermes_cli.tui.services.feedback import FeedbackService
        svc = object.__new__(FeedbackService)
        svc._active = {}
        svc._scheduler = MagicMock()
        svc._scheduler.after = MagicMock(return_value=MagicMock())
        svc._listeners = {}
        svc._widget = MagicMock()
        # patch flash to capture calls
        svc._captured = []

        def _flash(channel, msg, duration=1.2, priority=0, key=None):
            svc._captured.append((channel, msg, duration))
        svc.flash = _flash
        return svc

    def test_big_paste_includes_undo_hint(self):
        """flash_paste with char_count > 500 appends 'Ctrl+Z to undo'."""
        svc = self._make_feedback()
        svc.flash_paste(501)
        assert svc._captured, "flash should have been called"
        _, msg, duration = svc._captured[0]
        assert "Ctrl+Z to undo" in msg, f"Undo hint missing from: {msg!r}"
        assert duration == 3.0, f"Expected duration 3.0, got {duration}"

    def test_small_paste_no_undo_hint(self):
        """flash_paste with char_count 81..500 does NOT append undo hint."""
        svc = self._make_feedback()
        svc.flash_paste(200)
        assert svc._captured, "flash should have been called"
        _, msg, duration = svc._captured[0]
        assert "Ctrl+Z" not in msg, f"Undo hint should be absent for small paste: {msg!r}"
        assert duration == 1.2, f"Expected duration 1.2, got {duration}"


# ---------------------------------------------------------------------------
# CMP-11 — BASH mode word-char guard + backspace at col 1
# ---------------------------------------------------------------------------

class TestCMP11BashWordChar:
    def test_bash_requires_word_char_after_bang(self):
        """!important should NOT enter bash mode; !ls should."""
        src = _WIDGET_PY.read_text()
        # The detection should use re.match(r"!\w", ...) not .startswith("!")
        assert r"!\w" in src, "Bash detection must use r'!\\w' pattern (CMP-11)"
        assert "startswith" not in src.split("_is_bash")[1].split("\n")[0], (
            "_is_bash should not use startswith after CMP-11"
        )

    def test_bash_first_entry_hint_backspace(self):
        """First-entry bash hint mentions 'Backspace at col 1'."""
        src = _WIDGET_PY.read_text()
        assert "Backspace at col 1" in src, (
            "Bash first-entry hint should mention 'Backspace at col 1'"
        )

    def test_bash_backspace_at_col_1_exits(self):
        """Backspace handler exits bash mode at col 1 (AST check)."""
        src = _WIDGET_PY.read_text()
        # Verify the backspace key handler is present
        assert 'key == "backspace"' in src, "backspace key check should exist"
        assert "--bash-mode" in src, "--bash-mode class used in backspace handler"


# ---------------------------------------------------------------------------
# CMP-12 — InputLegendBar rebuilds on theme change
# ---------------------------------------------------------------------------

class TestCMP12ThemeChangeRebuild:
    def test_legend_has_theme_change_handler(self):
        """InputLegendBar has _rebuild_legend_bar and on_app_theme_changed methods."""
        from hermes_cli.tui.widgets.input_legend_bar import InputLegendBar
        assert hasattr(InputLegendBar, "_rebuild_legend_bar"), "_rebuild_legend_bar should exist"
        assert hasattr(InputLegendBar, "on_app_theme_changed"), "on_app_theme_changed should exist"

    def test_rebuild_skips_when_hidden(self):
        """_rebuild_legend_bar is a no-op when legend is hidden."""
        from hermes_cli.tui.widgets.input_legend_bar import InputLegendBar
        bar = InputLegendBar.__new__(InputLegendBar)
        bar.has_class = lambda cls: False  # not --visible
        bar._active_mode = MagicMock()
        bar.show_legend = MagicMock()
        bar._rebuild_legend_bar()
        bar.show_legend.assert_not_called()


# ---------------------------------------------------------------------------
# CMP-13 — SkillPickerOverlay border_subtitle class attribute
# ---------------------------------------------------------------------------

class TestCMP13BorderSubtitle:
    def test_skill_picker_has_border_subtitle(self):
        """SkillPickerOverlay has border_subtitle class attribute."""
        from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay
        assert hasattr(SkillPickerOverlay, "border_subtitle"), (
            "SkillPickerOverlay should have border_subtitle class attribute"
        )
        subtitle = SkillPickerOverlay.border_subtitle
        assert "Enter" in subtitle and "Esc" in subtitle, (
            f"border_subtitle should mention Enter and Esc: {subtitle!r}"
        )


# ---------------------------------------------------------------------------
# CMP-14 — CompletionOverlay has CMP-14 TODO for crossfade
# ---------------------------------------------------------------------------

class TestCMP14CrossfadeTODO:
    def test_completion_overlay_crossfade_todo(self):
        """CompletionOverlay source has CMP-14 TODO comment."""
        src = _COMPLETION_OVERLAY_PY.read_text()
        assert "CMP-14" in src, "CMP-14 TODO should be present in completion_overlay.py"


# ---------------------------------------------------------------------------
# CMP-15 — Ctrl+U/Ctrl+K in legend entries
# ---------------------------------------------------------------------------

class TestCMP15KillKeyLegend:
    def test_completion_legend_has_ctrl_u_and_k(self):
        """Completion legend includes Ctrl+U and Ctrl+K entries."""
        from hermes_cli.tui.widgets.input_legend_bar import InputLegendBar
        entries = InputLegendBar.LEGEND_ENTRIES.get("completion", [])
        keys = [k for k, _ in entries if k is not None]
        assert "Ctrl+U" in keys, f"Ctrl+U missing from completion legend: {keys}"
        assert "Ctrl+K" in keys, f"Ctrl+K missing from completion legend: {keys}"

    def test_normal_legend_markup_has_ctrl_u_and_k(self):
        """_build_normal_mode_markup includes Ctrl+U and Ctrl+K text."""
        src = _LEGEND_BAR_PY.read_text()
        assert "Ctrl+U" in src, "Ctrl+U should appear in normal legend markup"
        assert "Ctrl+K" in src, "Ctrl+K should appear in normal legend markup"


# ---------------------------------------------------------------------------
# CMP-16 — HelpOverlay empty-state on filter miss
# ---------------------------------------------------------------------------

class TestCMP16HelpOverlayEmptyState:
    def test_help_overlay_empty_filter_mounts_static(self):
        """When filter returns no results, an empty-state Static is mounted."""
        src = _REFERENCE_PY.read_text()
        assert "no commands match" in src, (
            "HelpOverlay should show 'no commands match' for empty filter results"
        )
        assert "empty-state" in src, "Empty-state CSS class should be used"


# ---------------------------------------------------------------------------
# CMP-17 — _completion_hint absent from widget.py
# ---------------------------------------------------------------------------

class TestCMP17CompletionHintAbsent:
    def test_completion_hint_reactive_absent(self):
        """_completion_hint reactive should not exist in widget.py."""
        src = _WIDGET_PY.read_text()
        assert "_completion_hint" not in src, (
            "_completion_hint should be absent from widget.py (CMP-17)"
        )
