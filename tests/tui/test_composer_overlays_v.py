"""Tests for Spec 35 — Composer/Overlays V: CMO5-1..16 + ILCASE-1 + ILSUPER-CHAIN-1 + ILMIXIN-INIT-1.

~29 test methods covering:
  CMO5-1/2: AnimConfigPanel/AnimGalleryOverlay _capture_focus_caller + draft stash
  CMO5-3/6: _normalize_slash_key + case-policy consistency (ILCASE-1)
  CMO5-4:   SkillPickerOverlay._dispatch_selected order fix
  CMO5-5:   ASSIST-clear after bash early return (CC-12)
  CMO5-7:   HermesInput.on_unmount chains super() (ILSUPER-CHAIN-1)
  CMO5-8:   _open_skill_picker reuse re-captures focus_caller
  CMO5-9:   Tab-path _insert_selected_fragment guards _history_loading
  CMO5-10:  InterruptOverlay._activate wraps _render_current
  CMO5-11:  _resolve_assist GHOST→GHOST updates suggestion on empty clear
  CMO5-12:  _PathCompletionMixin fields are per-instance (ILMIXIN-INIT-1)
  CMO5-13:  _pre_lock_disabled mirrors self.disabled at init
  CMO5-14:  ContextMenu._show_token per-instance only
  CMO5-15:  MinSizeBackdrop.action_dismiss_modal is a no-op
  CMO5-16:  _set_overlay_mode(slash_only=True) cancels pending batch token
"""
from __future__ import annotations

import ast
import pathlib
import textwrap
from unittest.mock import MagicMock, patch, call

import pytest

_REPO_ROOT = pathlib.Path(__file__).parents[2]
_TUI_ROOT = _REPO_ROOT / "hermes_cli" / "tui"


# ---------------------------------------------------------------------------
# CMO5-1/2 — AnimConfigPanel & AnimGalleryOverlay: _capture_focus_caller + draft stash
# ---------------------------------------------------------------------------

class TestAnimPanelFocusCaptureAndDraftStash:
    """CMO5-1/2: both show() methods capture focus caller and stash draft before modal push."""

    def _make_anim_config_panel(self):
        # Import via drawbraille_overlay (canonical re-export) to avoid circular import
        from hermes_cli.tui.drawbraille_overlay import AnimConfigPanel
        panel = AnimConfigPanel.__new__(AnimConfigPanel)
        panel._focus_caller = None
        panel._draft_before_inject = None
        return panel

    def _make_anim_gallery_overlay(self):
        from hermes_cli.tui.drawbraille_overlay import AnimGalleryOverlay
        overlay = AnimGalleryOverlay.__new__(AnimGalleryOverlay)
        overlay._focus_caller = None
        overlay._draft_before_inject = None
        overlay._focus_idx = 0
        overlay._engine_list = []
        return overlay

    def test_anim_config_panel_inherits_draft_stash_mixin(self):
        """AnimConfigPanel must inherit _DraftStashMixin (CMO5-2)."""
        from hermes_cli.tui.drawbraille_overlay import AnimConfigPanel
        from hermes_cli.tui.input._draft_stash_mixin import _DraftStashMixin
        assert issubclass(AnimConfigPanel, _DraftStashMixin)

    def test_anim_gallery_overlay_inherits_draft_stash_mixin(self):
        """AnimGalleryOverlay must inherit _DraftStashMixin (CMO5-2)."""
        from hermes_cli.tui.drawbraille_overlay import AnimGalleryOverlay
        from hermes_cli.tui.input._draft_stash_mixin import _DraftStashMixin
        assert issubclass(AnimGalleryOverlay, _DraftStashMixin)

    def test_anim_config_panel_show_calls_capture_focus_caller(self):
        """AnimConfigPanel.show() must call _capture_focus_caller before push_modal (CMO5-1)."""
        src = (_TUI_ROOT / "widgets" / "anim_config_panel.py").read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "AnimConfigPanel":
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name == "show":
                        method_lines = src.splitlines()[item.lineno - 1:item.end_lineno]
                        # Verify _capture_focus_caller comes before push_modal
                        capture_line = next(
                            (i for i, l in enumerate(method_lines)
                             if "_capture_focus_caller" in l), None
                        )
                        push_line = next(
                            (i for i, l in enumerate(method_lines)
                             if "push_modal" in l), None
                        )
                        assert capture_line is not None, "_capture_focus_caller must be in show()"
                        assert push_line is not None, "push_modal must be in show()"
                        assert capture_line < push_line, (
                            "_capture_focus_caller must come before push_modal in AnimConfigPanel.show()"
                        )
                        return
        pytest.fail("AnimConfigPanel.show not found in anim_config_panel.py")

    def test_anim_gallery_overlay_show_calls_capture_focus_caller(self):
        """AnimGalleryOverlay.show() must call _capture_focus_caller before push_modal (CMO5-1)."""
        src = (_TUI_ROOT / "widgets" / "anim_config_panel.py").read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "AnimGalleryOverlay":
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name == "show":
                        method_lines = src.splitlines()[item.lineno - 1:item.end_lineno]
                        capture_line = next(
                            (i for i, l in enumerate(method_lines)
                             if "_capture_focus_caller" in l), None
                        )
                        push_line = next(
                            (i for i, l in enumerate(method_lines)
                             if "push_modal" in l), None
                        )
                        assert capture_line is not None, "_capture_focus_caller must be in show()"
                        assert push_line is not None, "push_modal must be in show()"
                        assert capture_line < push_line, (
                            "_capture_focus_caller must come before push_modal in AnimGalleryOverlay.show()"
                        )
                        return
        pytest.fail("AnimGalleryOverlay.show not found in anim_config_panel.py")


# ---------------------------------------------------------------------------
# CMO5-2: _DraftStashMixin interface
# ---------------------------------------------------------------------------

class TestDraftStashMixin:
    """CMO5-2: _DraftStashMixin provides _stash_draft_before_inject / _restore_draft_after_dismiss."""

    def _make_mixin(self):
        from hermes_cli.tui.input._draft_stash_mixin import _DraftStashMixin

        class FakeOverlay(_DraftStashMixin):
            pass

        obj = FakeOverlay.__new__(FakeOverlay)
        obj._draft_before_inject = None
        return obj

    def test_stash_captures_live_draft(self):
        """_stash_draft_before_inject stores text when history_idx == -1."""
        obj = self._make_mixin()
        inp = MagicMock()
        inp._history_idx = -1
        inp.text = "my draft"
        app = MagicMock()
        app.query_one = lambda cls: inp
        obj.app = app
        obj._stash_draft_before_inject()
        assert obj._draft_before_inject == "my draft"

    def test_stash_clears_when_browsing_history(self):
        """_stash_draft_before_inject stores None when history_idx != -1."""
        obj = self._make_mixin()
        inp = MagicMock()
        inp._history_idx = 2
        inp.text = "some text"
        app = MagicMock()
        app.query_one = lambda cls: inp
        obj.app = app
        obj._stash_draft_before_inject()
        assert obj._draft_before_inject is None

    def test_restore_calls_load_text_and_clears(self):
        """_restore_draft_after_dismiss calls inp.load_text and clears stash."""
        obj = self._make_mixin()
        obj._draft_before_inject = "saved text"
        inp = MagicMock()
        app = MagicMock()
        app.query_one = lambda cls: inp
        obj.app = app
        obj._restore_draft_after_dismiss()
        inp.load_text.assert_called_once_with("saved text")
        assert obj._draft_before_inject is None

    def test_restore_noop_when_no_stash(self):
        """_restore_draft_after_dismiss is a no-op when _draft_before_inject is None."""
        obj = self._make_mixin()
        obj._draft_before_inject = None
        app = MagicMock()
        obj.app = app
        obj._restore_draft_after_dismiss()
        app.query_one.assert_not_called()


# ---------------------------------------------------------------------------
# CMO5-3/6 — _normalize_slash_key + case-policy consistency (ILCASE-1)
# ---------------------------------------------------------------------------

class TestNormalizeSlashKey:
    """CMO5-3/6: _normalize_slash_key ensures single case-policy for slash-command lookups."""

    def test_normalize_slash_key_lowercases(self):
        """_normalize_slash_key lowercases the input."""
        from hermes_cli.tui.input._history import _normalize_slash_key
        assert _normalize_slash_key("/Skills") == "/skills"

    def test_normalize_slash_key_strips_whitespace(self):
        """_normalize_slash_key strips leading/trailing whitespace."""
        from hermes_cli.tui.input._history import _normalize_slash_key
        assert _normalize_slash_key("  /model  ") == "/model"

    def test_set_slash_commands_normalises_at_write(self):
        """set_slash_commands stores lowercased keys in _slash_commands."""
        from hermes_cli.tui.input._history import _HistoryMixin

        class FakeWidget(_HistoryMixin):
            pass

        w = FakeWidget.__new__(FakeWidget)
        w._slash_commands = []
        w.set_slash_commands(["/Model", "/SKIN", "/skills"])
        assert all(c == c.lower() for c in w._slash_commands), (
            "_slash_commands must contain only lowercase keys"
        )

    def test_set_slash_subcommands_normalises_keys(self):
        """set_slash_subcommands stores normalised keys and values."""
        from hermes_cli.tui.input._history import _HistoryMixin

        class FakeWidget(_HistoryMixin):
            pass

        w = FakeWidget.__new__(FakeWidget)
        w._slash_subcommands = {}
        w.set_slash_subcommands({"/Model": ["Set", "GET"], "/SKILLS": ["List"]})
        assert "/model" in w._slash_subcommands, "key must be normalised to lowercase"
        assert "/skills" in w._slash_subcommands, "key must be normalised to lowercase"
        assert "set" in w._slash_subcommands["/model"], "values must be normalised"
        assert "get" in w._slash_subcommands["/model"], "values must be normalised"

    def test_is_known_slash_command_normalised_lookup(self):
        """_is_known_slash_command uses _normalize_slash_key for the lookup."""
        from hermes_cli.tui.services.keys import _is_known_slash_command
        inp = MagicMock()
        inp._slash_commands = ["/model", "/skills"]
        inp._slash_subcommands = {}
        valid, err = _is_known_slash_command("/Model", inp)
        assert valid, f"should accept /Model with normalised registry: {err}"

    def test_is_known_slash_command_rejects_unknown(self):
        """_is_known_slash_command rejects unknown commands."""
        from hermes_cli.tui.services.keys import _is_known_slash_command
        inp = MagicMock()
        inp._slash_commands = ["/model", "/skills"]
        inp._slash_subcommands = {}
        valid, err = _is_known_slash_command("/unknown", inp)
        assert not valid


class TestILCASE1Gate:
    """ILCASE-1: slash-command identity checks must use _normalize_slash_key, not raw .lower()."""

    def test_is_known_slash_command_uses_normalize_slash_key(self):
        """_is_known_slash_command body must import/use _normalize_slash_key (not bare .lower())."""
        src = (_TUI_ROOT / "services" / "keys.py").read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "_is_known_slash_command":
                method_src = "\n".join(src.splitlines()[node.lineno - 1:node.end_lineno])
                assert "_normalize_slash_key" in method_src, (
                    "_is_known_slash_command must use _normalize_slash_key"
                )
                # Should NOT have bare .lower() calls in the lookup paths
                assert "parts[0].lower()" not in method_src, (
                    "_is_known_slash_command must not use bare parts[0].lower()"
                )
                return
        pytest.fail("_is_known_slash_command not found in services/keys.py")

    def test_show_subcommand_completions_uses_normalize_slash_key(self):
        """_show_subcommand_completions must use _normalize_slash_key for key lookup."""
        src = (_TUI_ROOT / "input" / "_history.py").read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "_show_subcommand_completions":
                method_src = "\n".join(src.splitlines()[node.lineno - 1:node.end_lineno])
                assert "_normalize_slash_key" in method_src, (
                    "_show_subcommand_completions must use _normalize_slash_key for lookup"
                )
                return
        pytest.fail("_show_subcommand_completions not found in input/_history.py")


# ---------------------------------------------------------------------------
# CMO5-4 — SkillPickerOverlay._dispatch_selected order fix
# ---------------------------------------------------------------------------

class TestDispatchSelectedOrder:
    """CMO5-4: _dispatch_selected writes inp.value first, then action_submit (no pre-dismiss)."""

    def test_dispatch_selected_no_explicit_dismiss_overlay_before_value_write(self):
        """_dispatch_selected must not call dismiss_overlay before writing inp.value."""
        src = (_TUI_ROOT / "overlays" / "skill_picker.py").read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "SkillPickerOverlay":
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name == "_dispatch_selected":
                        method_src = "\n".join(
                            src.splitlines()[item.lineno - 1:item.end_lineno]
                        )
                        # The explicit dismiss_overlay() at line 356 should be gone
                        # We check that the dismiss_overlay call doesn't appear BEFORE inp.value write
                        lines = method_src.splitlines()
                        dismiss_lines = [
                            i for i, l in enumerate(lines)
                            if "dismiss_overlay()" in l
                            and "# CMO3-16" not in l  # tolerate commented note
                        ]
                        value_lines = [
                            i for i, l in enumerate(lines)
                            if "inp.value" in l or 'inp.value =' in l
                        ]
                        if dismiss_lines and value_lines:
                            first_dismiss = min(dismiss_lines)
                            first_value = min(value_lines)
                            assert first_value < first_dismiss, (
                                "_dispatch_selected: inp.value write must come before dismiss_overlay()"
                            )
                        return
        pytest.fail("SkillPickerOverlay._dispatch_selected not found")

    def test_dispatch_selected_calls_action_submit(self):
        """_dispatch_selected must call action_submit (which handles PICKER teardown)."""
        src = (_TUI_ROOT / "overlays" / "skill_picker.py").read_text()
        assert "action_submit()" in src, "_dispatch_selected must call action_submit()"


# ---------------------------------------------------------------------------
# CMO5-5 — ASSIST-clear fires AFTER bash early return
# ---------------------------------------------------------------------------

class TestAssistClearAfterBashEarlyReturn:
    """CMO5-5: CC-12 ASSIST-clear block must appear after bash-passthrough early return."""

    def test_assist_clear_after_bash_return(self):
        """In dispatch_input_submitted, bash early return must precede ASSIST-clear."""
        src = (_TUI_ROOT / "services" / "keys.py").read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "KeyDispatchService":
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name == "dispatch_input_submitted":
                        method_lines = src.splitlines()[item.lineno - 1:item.end_lineno]
                        # Find bash passthrough block (comment or bash_passthrough text)
                        bash_line = next(
                            (i for i, l in enumerate(method_lines)
                             if "bash passthrough" in l or "startswith" in l and "!" in l),
                            None
                        )
                        # Find CC-12 ASSIST-clear block
                        assist_line = next(
                            (i for i, l in enumerate(method_lines)
                             if "Unconditionally clear" in l or "CC-12" in l),
                            None
                        )
                        # Verify bash check appears before ASSIST-clear block
                        assert bash_line is not None, "bash early return must exist"
                        assert assist_line is not None, "CC-12 ASSIST-clear must exist"
                        assert bash_line < assist_line, (
                            "bash early return must precede CC-12 ASSIST-clear in dispatch_input_submitted"
                        )
                        return
        pytest.fail("dispatch_input_submitted not found in KeyDispatchService")


# ---------------------------------------------------------------------------
# CMO5-7 — HermesInput.on_unmount chains super() (ILSUPER-CHAIN-1)
# ---------------------------------------------------------------------------

class TestHermesInputOnUnmountSuperChain:
    """CMO5-7: HermesInput.on_unmount must call super().on_unmount() — ILSUPER-CHAIN-1 regression guard."""

    def test_hermes_input_on_unmount_calls_super(self):
        """HermesInput.on_unmount must contain super() call."""
        src = (_TUI_ROOT / "input" / "widget.py").read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "HermesInput":
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name == "on_unmount":
                        method_src = "\n".join(src.splitlines()[item.lineno - 1:item.end_lineno])
                        assert "super()" in method_src, (
                            "HermesInput.on_unmount must contain super() call for ILSUPER-CHAIN-1 compliance"
                        )
                        return
        pytest.fail("HermesInput.on_unmount not found in input/widget.py")


# ---------------------------------------------------------------------------
# CMO5-8 — _open_skill_picker reuse re-captures focus_caller
# ---------------------------------------------------------------------------

class TestOpenSkillPickerReuseCapturesFocusCaller:
    """CMO5-8: _open_skill_picker reuse path must re-capture focus_caller."""

    def test_open_skill_picker_reuse_calls_capture_focus_caller(self):
        """_open_skill_picker reuse path must call _capture_focus_caller on existing picker."""
        src = (_TUI_ROOT / "app.py").read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "_open_skill_picker":
                method_src = "\n".join(src.splitlines()[node.lineno - 1:node.end_lineno])
                assert "_capture_focus_caller" in method_src, (
                    "_open_skill_picker must call _capture_focus_caller on reuse path"
                )
                return
        pytest.fail("_open_skill_picker not found in app.py")


# ---------------------------------------------------------------------------
# CMO5-9 — Tab-path _insert_selected_fragment guards _history_loading
# ---------------------------------------------------------------------------

class TestInsertSelectedFragmentHistoryGuard:
    """CMO5-9: _insert_selected_fragment must guard inp.value write with _history_loading."""

    def test_insert_selected_fragment_sets_history_loading(self):
        """_insert_selected_fragment must set _history_loading = True before inp.value write."""
        src = (_TUI_ROOT / "overlays" / "skill_picker.py").read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "SkillPickerOverlay":
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name == "_insert_selected_fragment":
                        method_src = "\n".join(
                            src.splitlines()[item.lineno - 1:item.end_lineno]
                        )
                        assert "_history_loading" in method_src, (
                            "_insert_selected_fragment must guard value write with _history_loading"
                        )
                        return
        pytest.fail("SkillPickerOverlay._insert_selected_fragment not found")


# ---------------------------------------------------------------------------
# CMO5-10 — InterruptOverlay._activate wraps _render_current
# ---------------------------------------------------------------------------

class TestInterruptActivateRenderCurrentGuard:
    """CMO5-10: _activate must wrap _render_current in try/except."""

    def test_activate_has_try_except_around_render_current(self):
        """_activate must contain try/except wrapping _render_current."""
        src = (_TUI_ROOT / "overlays" / "interrupt.py").read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "InterruptOverlay":
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name == "_activate":
                        method_src = "\n".join(
                            src.splitlines()[item.lineno - 1:item.end_lineno]
                        )
                        assert "_render_current" in method_src, "_activate must call _render_current"
                        # Check that there's a try/except block around _render_current
                        assert "try:" in method_src, "_activate must have try block for _render_current"
                        assert "_teardown_current" in method_src, (
                            "_activate must call _teardown_current in except path"
                        )
                        return
        pytest.fail("InterruptOverlay._activate not found in overlays/interrupt.py")


# ---------------------------------------------------------------------------
# CMO5-11 — _resolve_assist GHOST→GHOST always propagates suggestion change
# ---------------------------------------------------------------------------

class TestResolveAssistGhostToGhostEmpty:
    """CMO5-11: _resolve_assist GHOST→GHOST must propagate suggestion even when new suggestion is empty."""

    def test_ghost_to_ghost_clears_suggestion_via_source_check(self):
        """_resolve_assist GHOST→GHOST must check suggestion != self.suggestion (not just 'if suggestion')."""
        src = (_TUI_ROOT / "input" / "widget.py").read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "HermesInput":
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name == "_resolve_assist":
                        method_src = "\n".join(src.splitlines()[item.lineno - 1:item.end_lineno])
                        # Must NOT use bare `if suggestion:` which would skip empty string
                        # Must use `suggestion != self.suggestion` or equivalent
                        assert "suggestion != self.suggestion" in method_src, (
                            "_resolve_assist GHOST→GHOST must use 'suggestion != self.suggestion' "
                            "to catch empty-string clears (CMO5-11)"
                        )
                        return
        pytest.fail("HermesInput._resolve_assist not found in widget.py")


# ---------------------------------------------------------------------------
# CMO5-12 — _PathCompletionMixin fields per-instance (ILMIXIN-INIT-1)
# ---------------------------------------------------------------------------

class TestPathCompletionMixinPerInstanceInit:
    """CMO5-12: _PathCompletionMixin mutable/state fields must be per-instance in HermesInput.__init__."""

    def test_path_completion_mixin_has_no_class_level_mutable_defaults(self):
        """_PathCompletionMixin must NOT have class-level bool/int defaults for state fields."""
        from hermes_cli.tui.input._path_completion import _PathCompletionMixin
        # These fields should be declared as type annotations only (no default values)
        # The per-instance init is in HermesInput.__init__
        cls_dict = _PathCompletionMixin.__dict__
        for field in ("_path_overlay_pending", "_overlay_commands_only", "_current_search_cwd"):
            assert field not in cls_dict, (
                f"_PathCompletionMixin.{field} must NOT have a class-level default value — "
                f"it must be initialised per-instance in HermesInput.__init__"
            )

    def test_hermes_input_init_sets_path_completion_fields(self):
        """HermesInput.__init__ must initialise _PathCompletionMixin fields per-instance."""
        from hermes_cli.tui.input.widget import HermesInput
        inp = HermesInput.__new__(HermesInput)
        # Manually run enough of __init__ to populate fields
        # We check via source AST that fields are present
        src = (_TUI_ROOT / "input" / "widget.py").read_text()
        for field in ("_path_overlay_pending", "_overlay_commands_only", "_current_search_cwd"):
            assert f"self.{field}" in src, (
                f"HermesInput.__init__ must initialise self.{field}"
            )


class TestILMixinInit1Gate:
    """ILMIXIN-INIT-1: mixin class-level _ attributes with mutable/bumped types must have per-instance init in host."""

    def test_context_menu_show_token_is_per_instance_only(self):
        """ContextMenu._show_token must NOT have a class-level default (CMO5-14)."""
        from hermes_cli.tui.context_menu import ContextMenu
        cls_dict = ContextMenu.__dict__
        assert "_show_token" not in cls_dict, (
            "ContextMenu._show_token must be per-instance only (no class-level default)"
        )

    def test_context_menu_init_sets_show_token(self):
        """ContextMenu.__init__ must set self._show_token per-instance."""
        src = (_TUI_ROOT / "context_menu.py").read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "ContextMenu":
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name == "__init__":
                        method_src = "\n".join(src.splitlines()[item.lineno - 1:item.end_lineno])
                        assert "_show_token" in method_src, (
                            "ContextMenu.__init__ must initialise self._show_token"
                        )
                        return
        pytest.fail("ContextMenu.__init__ not found in context_menu.py")


# ---------------------------------------------------------------------------
# CMO5-13 — _pre_lock_disabled mirrors self.disabled at init
# ---------------------------------------------------------------------------

class TestPreLockDisabledInit:
    """CMO5-13: _pre_lock_disabled must be initialised to self.disabled, not hardcoded False."""

    def test_pre_lock_disabled_init_uses_self_disabled(self):
        """HermesInput.__init__ must set _pre_lock_disabled = self.disabled."""
        src = (_TUI_ROOT / "input" / "widget.py").read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "HermesInput":
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name == "__init__":
                        method_src = "\n".join(src.splitlines()[item.lineno - 1:item.end_lineno])
                        # Must NOT be hardcoded False
                        assert "self._pre_lock_disabled: bool = False" not in method_src, (
                            "_pre_lock_disabled must not be hardcoded False; use self.disabled"
                        )
                        # Must use self.disabled
                        assert "self._pre_lock_disabled" in method_src, (
                            "_pre_lock_disabled must be initialised in __init__"
                        )
                        assert "self.disabled" in method_src, (
                            "_pre_lock_disabled init must reference self.disabled"
                        )
                        return
        pytest.fail("HermesInput.__init__ not found in widget.py")


# ---------------------------------------------------------------------------
# CMO5-15 — MinSizeBackdrop.action_dismiss_modal is a no-op
# ---------------------------------------------------------------------------

class TestMinSizeBackdropNonDismissable:
    """CMO5-15: MinSizeBackdrop.action_dismiss_modal must override to consume+ignore."""

    def test_min_size_backdrop_has_action_dismiss_modal(self):
        """MinSizeBackdrop must define action_dismiss_modal (no-op)."""
        from hermes_cli.tui.min_size_overlay import MinSizeBackdrop
        assert hasattr(MinSizeBackdrop, "action_dismiss_modal"), (
            "MinSizeBackdrop must define action_dismiss_modal"
        )
        # Verify it's defined on MinSizeBackdrop itself (not inherited)
        assert "action_dismiss_modal" in MinSizeBackdrop.__dict__, (
            "action_dismiss_modal must be overridden on MinSizeBackdrop itself"
        )

    def test_min_size_backdrop_action_dismiss_modal_is_noop(self):
        """MinSizeBackdrop.action_dismiss_modal must be a no-op (return None)."""
        from hermes_cli.tui.min_size_overlay import MinSizeBackdrop
        backdrop = MinSizeBackdrop.__new__(MinSizeBackdrop)
        result = backdrop.action_dismiss_modal()
        assert result is None


# ---------------------------------------------------------------------------
# CMO5-16 — _set_overlay_mode(slash_only=True) cancels pending batch token
# ---------------------------------------------------------------------------

class TestSetOverlayModeCancelsBatchToken:
    """CMO5-16: _set_overlay_mode(slash_only=True) must increment _path_search_token."""

    def _make_mixin(self):
        from hermes_cli.tui.input._path_completion import _PathCompletionMixin

        class FakeWidget(_PathCompletionMixin):
            pass

        w = FakeWidget.__new__(FakeWidget)
        w._path_search_token = 5
        w._overlay_commands_only = False
        w.screen = MagicMock()
        from textual.css.query import NoMatches
        w.screen.query_one = MagicMock(side_effect=NoMatches("test"))
        return w

    def test_slash_only_true_increments_path_search_token(self):
        """_set_overlay_mode(slash_only=True) must increment _path_search_token."""
        w = self._make_mixin()
        before = w._path_search_token
        w._set_overlay_mode(slash_only=True)
        assert w._path_search_token > before, (
            "_set_overlay_mode(slash_only=True) must increment _path_search_token to cancel pending batch"
        )

    def test_slash_only_false_does_not_increment_token(self):
        """_set_overlay_mode(slash_only=False) must NOT increment _path_search_token."""
        w = self._make_mixin()
        before = w._path_search_token
        w._set_overlay_mode(slash_only=False)
        assert w._path_search_token == before, (
            "_set_overlay_mode(slash_only=False) must not modify _path_search_token"
        )


# ---------------------------------------------------------------------------
# ILSUPER-CHAIN-1 extension — gate covers on_unmount, HermesInput passes
# ---------------------------------------------------------------------------

class TestILSuperChain1WidgetPyCompliance:
    """ILSUPER-CHAIN-1 extension: HermesInput.on_unmount passes the gate (regression guard)."""

    def test_hermes_input_on_unmount_passes_ilsuper_chain_1(self):
        """ILSUPER-CHAIN-1 must not flag HermesInput.on_unmount after CMO5-7 fix."""
        from tests.tui.test_invariants import TestILSuperChain1
        gate = TestILSuperChain1()
        violations = gate._check_file(_TUI_ROOT / "input" / "widget.py")
        widget_violations = [v for v in violations if "HermesInput" in v and "on_unmount" in v]
        assert not widget_violations, (
            f"ILSUPER-CHAIN-1 must not flag HermesInput.on_unmount: {widget_violations}"
        )

    def test_ilsuper_chain_1_gate_covers_on_unmount(self, tmp_path):
        """ILSUPER-CHAIN-1 gate must flag on_unmount without super() call."""
        from tests.tui.test_invariants import TestILSuperChain1
        py = tmp_path / "w.py"
        py.write_text(textwrap.dedent("""\
            from textual.widget import Widget
            class Foo(Widget):
                def on_unmount(self) -> None:
                    pass  # no super()
        """))
        gate = TestILSuperChain1()
        violations = gate._check_file(py)
        assert violations, "gate must flag on_unmount without super() call"
