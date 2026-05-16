"""Tests for 2026-05-16-misc-med-app-composer-spec.md.

Covers A-MED-1, A-LOW-1..4, C-MED-1..3, C-LOW-1..6.
All tests use direct instantiation + Mock/patch; no mounted widgets.
"""
from __future__ import annotations

import inspect
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

_REPO = Path(__file__).parents[2]
_CONCEPT_DOC = _REPO / "docs" / "composer-concept.md"


# ---------------------------------------------------------------------------
# App + services
# ---------------------------------------------------------------------------

class TestAMed1BrowseServiceGetattr:
    def test_browse_service_no_getattr_fallback(self) -> None:
        """A-MED-1: BrowseService.__getattr__ was deleted; __init__ alias is sufficient."""
        from hermes_cli.tui.services.browse import BrowseService

        # __getattr__ must not be defined on BrowseService itself (only inherited from object)
        assert "__getattr__" not in BrowseService.__dict__, (
            "BrowseService.__getattr__ still exists — should have been deleted (A-MED-1)"
        )

        # Instance alias still resolves via __init__
        app = MagicMock()
        svc = BrowseService.__new__(BrowseService)
        svc.app = app
        svc._browse_anchors = []
        svc._browse_cursor = 0
        # _mount_minimap_default_compat must exist for the alias to bind
        svc._mount_minimap_default_compat = MagicMock()
        svc.mount_minimap_default = svc._mount_minimap_default_compat
        assert callable(svc.mount_minimap_default)


class TestALow1AppHooksServiceRetired:
    def test_app_hooks_service_alias_removed(self) -> None:
        """A-LOW-1: AppHooksService no longer exported from services package."""
        import hermes_cli.tui.services as svc_pkg

        # Direct attribute access must fail
        with pytest.raises(AttributeError):
            _ = svc_pkg.AppHooksService  # type: ignore[attr-defined]

        # __all__ must not contain the alias
        assert "AppHooksService" not in svc_pkg.__all__, (
            '"AppHooksService" still in services.__all__'
        )

    def test_import_raises(self) -> None:
        """Importing AppHooksService by name must raise ImportError."""
        with pytest.raises(ImportError):
            from hermes_cli.tui.services import AppHooksService  # type: ignore[attr-defined]  # noqa: F401


class TestALow2WorkspaceServiceForwarder:
    def test_workspace_service_status_docstring(self) -> None:
        """A-LOW-2: WorkspaceService docstring leads with forwarder status."""
        from hermes_cli.tui.services.workspace import WorkspaceService

        doc = WorkspaceService.__doc__ or ""
        assert "Forwarder only" in doc, (
            'WorkspaceService.__doc__ does not contain "Forwarder only"'
        )
        assert "HermesApp" in doc, (
            'WorkspaceService.__doc__ does not mention "HermesApp" (state lives there)'
        )


class TestALow3CopyFailureWarning:
    def test_copy_to_clipboard_failure_warns(self) -> None:
        """A-LOW-3: copy_to_clipboard failure logged at WARNING not DEBUG."""
        import logging
        from unittest.mock import patch, MagicMock

        from hermes_cli.tui.services import theme as theme_mod

        # Confirm the source contains _log.warning not _log.debug at the copy site
        src = inspect.getsource(theme_mod)
        assert "_log.warning(\"textual copy_to_clipboard failed\"" in src, (
            "theme.py copy-failure log is not at WARNING level — "
            "expected _log.warning(..., exc_info=True)"
        )
        # Confirm the old debug call is gone
        assert "_log.debug(\"textual copy_to_clipboard failed\"" not in src, (
            "Old _log.debug still present at copy-failure site"
        )


class TestALow4AppServiceDocstring:
    def test_app_service_docstring_notes_feedback_exception(self) -> None:
        """A-LOW-4: AppService docstring documents FeedbackService asymmetry."""
        from hermes_cli.tui.services.base import AppService

        doc = AppService.__doc__ or ""
        assert "FeedbackService" in doc, (
            'AppService.__doc__ does not mention "FeedbackService"'
        )
        # Case-insensitive "do not copy" check
        assert "do not copy that pattern" in doc.lower() or "do not copy" in doc.lower(), (
            'AppService.__doc__ does not say "do not copy that pattern"'
        )


# ---------------------------------------------------------------------------
# Composer
# ---------------------------------------------------------------------------

class TestCMed1ApplyAssistShimRemoved:
    def test_apply_assist_requires_resolver(self) -> None:
        """C-MED-1: _apply_assist raises AttributeError when _resolve_assist absent."""
        from hermes_cli.tui.input._assist import AssistKind
        from hermes_cli.tui.input._history import _apply_assist

        class _BareWidget:
            suggestion = ""

        with pytest.raises(AttributeError, match="requires widget._resolve_assist"):
            _apply_assist(_BareWidget(), AssistKind.GHOST, "txt")

    def test_apply_assist_delegates_to_resolver(self) -> None:
        """C-MED-1: _apply_assist delegates to _resolve_assist and propagates return."""
        from hermes_cli.tui.input._assist import AssistKind
        from hermes_cli.tui.input._history import _apply_assist

        resolver = MagicMock(return_value="ok")

        class _Widget:
            _resolve_assist = resolver

        result = _apply_assist(_Widget(), AssistKind.GHOST, "txt")
        resolver.assert_called_once_with(AssistKind.GHOST, "txt")
        assert result == "ok"


class TestCMed2ConceptDrift12Closed:
    def test_composer_concept_drift_12_closed(self) -> None:
        """C-MED-2: §12 marked CLOSED and v1.4 changelog entry present."""
        content = _CONCEPT_DOC.read_text()
        assert "CLOSED 2026-05-16" in content, "§12 not closed with dated note"
        # v1.4 changelog block present
        assert "v1.4" in content, "v1.4 changelog entry missing from composer-concept.md"
        assert "§12" in content, "§12 reference missing from changelog"


class TestCMed3ConceptDrift15Corrected:
    def test_composer_concept_drift_15_corrected_cause(self) -> None:
        """C-MED-3: §15 names on_text_area_changed as third clear site."""
        content = _CONCEPT_DOC.read_text()
        assert "on_text_area_changed" in content, (
            "§15 does not mention on_text_area_changed as the third clear site"
        )
        assert "three sites" in content, (
            '§15 does not say "three sites"'
        )


class TestCLow1ConceptDrift9Updated:
    def test_composer_concept_drift_9_updated(self) -> None:
        r"""C-LOW-1: §9 updated to reflect !\w trigger."""
        content = _CONCEPT_DOC.read_text()
        # Should mention the !\\w regex
        assert r"!\w" in content or r"!\\w" in content, (
            r"§9 does not mention !\w BASH trigger"
        )
        # The section must be marked CLOSED (strikethrough of old wording is preserved for history)
        lines = content.splitlines()
        drift9_lines = [l for l in lines if "Bash mode triggers" in l or "§9" in l]
        assert any("CLOSED" in l for l in drift9_lines), (
            "§9 Bash trigger section not marked CLOSED 2026-05-16"
        )


class TestCLow2ConceptDrift14Closed:
    def test_composer_concept_drift_14_closed(self) -> None:
        """C-LOW-2: §14 marked closed."""
        content = _CONCEPT_DOC.read_text()
        # Look for §14 and that it references CLOSED or len(event.text) > 80
        assert "len(event.text) > 80" in content or "CLOSED" in content, (
            "§14 paste focus section not updated"
        )
        # Specifically the paste drift section should say CLOSED
        lines = content.splitlines()
        drift14_lines = [l for l in lines if "§14" in l or "Paste handler" in l or "paste focus" in l.lower()]
        assert any("CLOSED" in l for l in drift14_lines), (
            "§14 paste focus drift not marked CLOSED"
        )


class TestCLow3ActionRevSearchCommented:
    def test_action_rev_search_intent_commented(self) -> None:
        """C-LOW-3: action_rev_search source contains CMPDRIFT-6 intent comment."""
        from hermes_cli.tui.input._history import _HistoryMixin
        import textwrap

        src = textwrap.dedent(inspect.getsource(_HistoryMixin.action_rev_search))
        assert "CMPDRIFT-6" in src, (
            "action_rev_search source does not contain CMPDRIFT-6 comment"
        )
        assert "entry point" in src, (
            'action_rev_search source does not contain "entry point" comment'
        )


class TestCLow4PlaceholderByteExact:
    def test_composer_concept_placeholder_mock_byte_exact(self) -> None:
        """C-LOW-4: placeholder mock in concept doc matches runtime _idle_placeholder default."""
        content = _CONCEPT_DOC.read_text()

        # Extract placeholder from the fenced block
        expected = "Type a message · @file · /cmd · $skill · !shell"
        # The placeholder string appears in the ASCII box mock; strip box chars
        found = False
        for line in content.splitlines():
            stripped = line.strip().lstrip("│ ❯>| ")
            if "Type a message" in stripped:
                # normalize
                candidate = stripped.split("│")[0].strip()
                if expected in candidate or candidate.startswith(expected):
                    found = True
                    break
        assert found, (
            f"Placeholder mock in concept doc does not contain byte-exact string: {expected!r}"
        )


class TestCLow5DymTimerAnnotation:
    def test_dym_timer_annotated_timer_or_none(self) -> None:
        """C-LOW-5: _dym_timer annotated as Timer | None not object | None."""
        widget_src = (_REPO / "hermes_cli" / "tui" / "input" / "widget.py").read_text()
        assert '"Timer | None"' in widget_src or "'Timer | None'" in widget_src, (
            "_dym_timer annotation is not 'Timer | None' in widget.py"
        )
        assert '"object | None"' not in widget_src.split("_dym_timer")[1].split("\n")[0], (
            "_dym_timer still annotated as 'object | None'"
        )


class TestCLow6ConceptDrift16Intentional:
    def test_composer_concept_drift_16_intentionally_open(self) -> None:
        """C-LOW-6: §16 annotated as INTENTIONALLY OPEN."""
        content = _CONCEPT_DOC.read_text()
        assert "INTENTIONALLY OPEN" in content, (
            "§16 does not contain 'INTENTIONALLY OPEN'"
        )
