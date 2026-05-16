"""Tests for composer polish spec (CO-1..CO-8).

Covers:
- CO-1: _apply_assist rename + two-tier fallback collapse
- CO-2: no runtime annotation on _dym_hint_pending keystroke path
- CO-3: stale batch dropped before _resolve_path_search_request called
- CO-4: paste race guard
- CO-5: update_suggestion noop during PICKER
- CO-6: no watch_* method calls load_text
- CO-7: composer-concept drift §6 and §8 closed
- CO-8: _refresh_placeholder safe pre-mount; _set_input_locked logs pre-mount

All imports from hermes_cli.tui are deferred into test methods to avoid the
circular-import at collection time (hermes_cli.tui.__init__ triggers a
partially-initialised-module chain at module-import time).
"""
from __future__ import annotations

import ast
import textwrap
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

_INPUT_DIR = Path(__file__).parents[2] / "hermes_cli" / "tui" / "input"
_DOCS_DIR = Path(__file__).parents[2] / "docs"


# ---------------------------------------------------------------------------
# CO-1: _apply_assist callable in production and tests
# ---------------------------------------------------------------------------

class TestCO1_ApplyAssistRename:
    def test_apply_assist_requires_resolver_and_delegates(self) -> None:
        """_apply_assist raises AttributeError on bare widget; delegates via _resolve_assist."""
        from hermes_cli.tui.input._assist import AssistKind
        from hermes_cli.tui.input._history import _apply_assist

        # Production path: widget with _resolve_assist
        resolver_calls: list = []

        class _FakeWidget:
            suggestion = ""
            def _resolve_assist(self, kind: AssistKind, suggestion: str = "") -> None:
                resolver_calls.append((kind, suggestion))

        w = _FakeWidget()
        _apply_assist(w, AssistKind.GHOST, "hello")
        assert resolver_calls == [(AssistKind.GHOST, "hello")]

        # New contract: bare widget without _resolve_assist must raise AttributeError.
        class _BareWidget:
            suggestion = ""

        b = _BareWidget()
        import pytest
        with pytest.raises(AttributeError, match="_apply_assist requires widget._resolve_assist"):
            _apply_assist(b, AssistKind.GHOST, "world")


# ---------------------------------------------------------------------------
# CO-2: No runtime annotation on _dym_hint_pending on the keystroke path
# ---------------------------------------------------------------------------

class TestCO2_NoRuntimeAnnotation:
    def test_no_runtime_annotations_on_keystroke_path(self) -> None:
        """_autocomplete.py must not have `self._dym_hint_pending:` annotation in source."""
        autocomplete_src = (_INPUT_DIR / "_autocomplete.py").read_text()
        # A runtime annotation looks like `self._dym_hint_pending: tuple[...]`
        assert "self._dym_hint_pending:" not in autocomplete_src, (
            "Runtime annotation `self._dym_hint_pending:` found in _autocomplete.py — "
            "remove it; the field is declared in HermesInput.__init__ instead."
        )


# ---------------------------------------------------------------------------
# CO-3: Stale batch dropped before _resolve_path_search_request is called
# ---------------------------------------------------------------------------

class TestCO3_StaleBatchReorder:
    def test_stale_batch_dropped_before_resolve(self) -> None:
        """A batch with a stale query key must not trigger _resolve_path_search_request."""
        from hermes_cli.tui.input._path_completion import _PathCompletionMixin
        from hermes_cli.tui.completion_context import CompletionContext, CompletionTrigger
        from hermes_cli.tui.path_search import PathSearchProvider

        # Build a minimal mixin-instance (not mounted; unit-test style).
        class _FakeMixin(_PathCompletionMixin):
            _current_search_cwd = None
            _path_overlay_pending = False
            _raw_candidates: list = []

            def __init__(self) -> None:
                self._current_trigger = CompletionTrigger(
                    CompletionContext.PATH_REF, "foo", 1,
                )
                self._current_batch_key = "2:foo"  # current key is "2:foo"

            def _resolve_path_search_request(self, cwd=None):  # type: ignore[override]
                raise AssertionError(
                    "_resolve_path_search_request must not be called for stale batch"
                )

            def _push_to_list(self, candidates):  # type: ignore[override]
                pass

            def _resolve_assist(self, kind, suggestion=""):  # type: ignore[override]
                pass

            def _set_searching(self, value):  # type: ignore[override]
                pass

        fm = _FakeMixin()

        # Deliver a stale batch (key "1:foo" ≠ current "2:foo")
        stale_batch = MagicMock(spec=PathSearchProvider.Batch)
        stale_batch.query = "1:foo"
        stale_batch.batch = []
        stale_batch.final = False

        # Must NOT raise AssertionError
        fm.on_path_search_provider_batch(stale_batch)


# ---------------------------------------------------------------------------
# CO-4: Paste race guard
# ---------------------------------------------------------------------------

class TestCO4_PasteRace:
    def test_paste_guard_stamp_and_invalidate(self) -> None:
        """_OverlayTokenGuard API: stamp, invalidate, is_current."""
        from hermes_cli.tui.input._token_guard import _OverlayTokenGuard

        g = _OverlayTokenGuard()
        t1 = g.stamp()
        assert g.is_current(t1)
        g.invalidate()
        assert not g.is_current(t1)
        t2 = g.stamp()
        assert g.is_current(t2)
        assert not g.is_current(t1)

    def test_concurrent_paste_inserts_once(self) -> None:
        """Middle-click stamp invalidates a concurrent terminal-paste stamp.

        Simulates: _on_paste fires (stamps guard → token A), then on_click (middle)
        fires (invalidate + stamp → token B).  _handle_paste_result with token A is
        then rejected; only on_click's delivery path proceeds.
        """
        from hermes_cli.tui.input._token_guard import _OverlayTokenGuard

        g = _OverlayTokenGuard()

        # Simulate _on_paste stamping
        paste_token = g.stamp()
        assert g.is_current(paste_token)

        # Simulate middle-click: invalidate then stamp
        g.invalidate()
        click_token = g.stamp()

        # paste delivery should now be rejected
        assert not g.is_current(paste_token), (
            "_on_paste token should be stale after middle-click invalidate+stamp"
        )
        # click delivery is still valid
        assert g.is_current(click_token), (
            "middle-click token should still be current"
        )


# ---------------------------------------------------------------------------
# CO-5: update_suggestion noop during PICKER
# ---------------------------------------------------------------------------

class TestCO5_UpdateSuggestionPickerGuard:
    def test_update_suggestion_noop_during_picker(self) -> None:
        """update_suggestion must not call _resolve_assist when assist == PICKER."""
        from hermes_cli.tui.input._assist import AssistKind
        from hermes_cli.tui.input._history import _HistoryMixin

        resolver_calls: list = []

        class _FakeWidget(_HistoryMixin):
            assist = AssistKind.PICKER
            _rev_mode = False
            _history: list[str] = []
            text = "git"
            cursor_location = (0, 3)
            suggestion = "suggestion-placeholder"

            def _resolve_assist(self, kind: AssistKind, suggestion: str = "") -> None:
                resolver_calls.append(kind)

        w = _FakeWidget()
        w.update_suggestion()

        assert not resolver_calls, (
            "update_suggestion must be a noop when assist == PICKER; "
            f"got resolver calls: {resolver_calls}"
        )
        # suggestion unchanged — picker not torn down
        assert w.suggestion == "suggestion-placeholder"


# ---------------------------------------------------------------------------
# CO-6: No watch_* method calls load_text
# ---------------------------------------------------------------------------

class TestCO6_NoWatcherLoadText:
    def test_no_watcher_calls_load_text(self) -> None:
        """AST scan: no HermesInput watch_* method body calls load_text without guard."""
        widget_src = (_INPUT_DIR / "widget.py").read_text()
        tree = ast.parse(textwrap.dedent(widget_src))

        # Find HermesInput class body
        hermes_input_class = next(
            n for n in ast.walk(tree)
            if isinstance(n, ast.ClassDef) and n.name == "HermesInput"
        )
        watchers_with_load_text: list[str] = []
        for node in ast.walk(hermes_input_class):
            if not isinstance(node, ast.FunctionDef):
                continue
            if not node.name.startswith("watch_"):
                continue
            body_src = ast.unparse(node)
            if "load_text" in body_src:
                # Allowed only if guarded by _handling_file_drop
                if "_handling_file_drop" not in body_src:
                    watchers_with_load_text.append(node.name)

        assert not watchers_with_load_text, (
            f"watch_* methods calling load_text without _handling_file_drop guard: "
            f"{watchers_with_load_text}. Add `if self._handling_file_drop: return` guard."
        )


# ---------------------------------------------------------------------------
# CO-7: Composer concept drift §6 and §8 closed
# ---------------------------------------------------------------------------

class TestCO7_ConceptDocDriftClosed:
    def _doc(self) -> str:
        return (_DOCS_DIR / "composer-concept.md").read_text()

    def test_composer_concept_drift_8_closed(self) -> None:
        """Drift §8 BASH/SLASH suppression must be marked CLOSED; no bare 'coincidental' open-issue text."""
        doc = self._doc()
        # Restrict check to the Known Drift / Gotchas section and KIND table
        # (not the changelog — changelog entries are historical and may describe old state).
        # Stop at the Glossary or Changelog section to exclude historical entries.
        lines = doc.splitlines()
        in_relevant_section = False
        relevant_lines: list[str] = []
        for line in lines:
            # Start capturing at the drift section or the tables above it
            if "Known drift" in line or "## KIND axis" in line or "## ASSIST axis" in line:
                in_relevant_section = True
            # Stop at changelog
            if "## Changelog" in line:
                in_relevant_section = False
            if in_relevant_section and "coincidental" in line:
                relevant_lines.append(line.strip())

        for line in relevant_lines:
            assert "CLOSED" in line or "~~" in line, (
                f"Line in drift/KIND section mentions 'coincidental' without CLOSED marker or strikethrough:\n  {line}"
            )

    def test_legend_matches_mock(self) -> None:
        """NORMAL·SLASH·OVERLAY mock legend must contain all LEGEND_ENTRIES['completion'] tokens."""
        from hermes_cli.tui.widgets.input_legend_bar import InputLegendBar

        doc = self._doc()

        # Find the legend line near the NORMAL · SLASH · OVERLAY mock
        lines = doc.splitlines()
        mock_legend_line: str | None = None
        in_overlay_mock = False
        for line in lines:
            if "NORMAL · SLASH · OVERLAY" in line:
                in_overlay_mock = True
            if in_overlay_mock and "← legend" in line:
                mock_legend_line = line.strip()
                break

        assert mock_legend_line is not None, (
            "Could not find OVERLAY mock legend line in composer-concept.md"
        )

        # The mock must contain the key tokens from LEGEND_ENTRIES["completion"]
        entries = InputLegendBar.LEGEND_ENTRIES["completion"]
        for key_or_label, desc in entries:
            token = key_or_label if key_or_label is not None else desc
            assert token is not None
            assert token in mock_legend_line, (
                f"LEGEND_ENTRIES['completion'] token {token!r} not found in mock legend line:\n"
                f"  {mock_legend_line}\n"
                f"Update the mock in composer-concept.md to match the legend."
            )


# ---------------------------------------------------------------------------
# CO-8: Misc nits — _refresh_placeholder pre-mount safety + _set_input_locked logs
# ---------------------------------------------------------------------------

class TestCO8_MiscNits:
    def test_refresh_placeholder_pre_mount(self) -> None:
        """_refresh_placeholder must not raise when called on an unmounted-like stub."""
        from hermes_cli.tui.input._assist import AssistKind
        from hermes_cli.tui.input.widget import HermesInput

        class _Stub:
            disabled = False
            assist = AssistKind.NONE
            _rev_mode = False
            _rev_query = ""
            error_state = None
            _idle_placeholder = "idle"
            placeholder = "idle"

            def has_class(self, cls: str) -> bool:
                raise RuntimeError("DOM unavailable pre-mount")

        stub = _Stub()
        # Should not propagate the RuntimeError from has_class
        HermesInput._refresh_placeholder(stub)  # type: ignore[arg-type]

    def test_set_input_locked_logs_pre_mount(self) -> None:
        """_set_input_locked must call _log.debug when is_mounted is False."""
        from hermes_cli.tui.input import widget as _widget_mod

        class _Stub:
            is_mounted = False
            _locked = False

        stub = _Stub()
        with patch.object(_widget_mod, "_log") as mock_log:
            _widget_mod.HermesInput._set_input_locked(stub, True)  # type: ignore[arg-type]
            mock_log.debug.assert_called_once()
            call_args = mock_log.debug.call_args[0]
            assert "pre-mount" in call_args[0], (
                f"Expected 'pre-mount' in debug message, got: {call_args[0]!r}"
            )
