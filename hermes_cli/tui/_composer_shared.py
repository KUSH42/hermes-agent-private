"""Shared composer helpers used across input/, overlays/, services/, widgets/.

Lives at the top-level tui/ namespace (no subpackage) so cross-subpackage importers
do not trip ARC2-3 (private cross-subpackage imports). Per Spec 38 A4.
"""
from __future__ import annotations

import logging

_log = logging.getLogger(__name__)


def _normalize_slash_key(s: str) -> str:
    """CMO5-3: single canonical form for slash-command identity checks (lowercase + strip)."""
    return s.strip().lower()


class _DraftStashMixin:
    """Mixin: stash and restore HermesInput draft text around command injection."""

    _draft_before_inject: "str | None" = None  # per-instance; class-level None is sentinel only

    def _stash_draft_before_inject(self) -> None:
        """CMO5-2: save live draft before injecting a /command that overwrites composer text."""
        try:
            from hermes_cli.tui.input.widget import HermesInput
            inp = self.app.query_one(HermesInput)  # type: ignore[attr-defined]
            history_idx = getattr(inp, "_history_idx", None)
            text = getattr(inp, "text", None)
            if history_idx == -1 and text is not None:
                self._draft_before_inject = text
            else:
                self._draft_before_inject = None
        except Exception:
            _log.warning("_stash_draft_before_inject failed; draft not stashed", exc_info=True)
            self._draft_before_inject = None

    def _restore_draft_after_dismiss(self) -> None:
        """CMO5-2: restore draft after submit; clears _draft_before_inject."""
        draft = self._draft_before_inject
        try:
            if draft is not None:
                from hermes_cli.tui.input.widget import HermesInput
                inp = self.app.query_one(HermesInput)  # type: ignore[attr-defined]
                inp.load_text(draft)
            self._draft_before_inject = None  # only clear on success path
        except Exception:
            _log.warning("_restore_draft_after_dismiss failed; stash preserved for retry", exc_info=True)
            # Do NOT clear _draft_before_inject — preserve for potential retry
