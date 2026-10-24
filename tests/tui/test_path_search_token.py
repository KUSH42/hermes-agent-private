"""TAUD-12: monotonic token + schedule-time cwd for path completion batch keys.

Tests exercise _PathCompletionMixin in isolation — no full Textual pilot.
Common harness: subclass the mixin, stub Textual plumbing so unit tests stay fast.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch, call

import pytest

from hermes_cli.tui.completion_context import CompletionContext, CompletionTrigger
from hermes_cli.tui.path_search import PathCandidate, PathSearchProvider
from hermes_cli.tui.input._path_completion import _PathCompletionMixin


# ---------------------------------------------------------------------------
# Minimal harness — subclass mixin with all Textual plumbing stubbed out
# ---------------------------------------------------------------------------

class _MinimalMixin(_PathCompletionMixin):
    """Thin host for _PathCompletionMixin that avoids needing a running app."""

    def __init__(self, working_dir: Path = Path("/proj")) -> None:
        self._working_dir = working_dir
        self._raw_candidates: list = []
        self._path_debounce_timer = None
        self._path_search_token: int = 0
        self._current_batch_key: str = ""
        self._current_search_cwd = None  # pinned by _show_path_completions; released on final batch
        self._current_trigger = CompletionTrigger(
            CompletionContext.PATH_REF, "", 0
        )
        self._captured_timers: list = []  # callbacks captured by set_timer stub

        # Stub provider mock — accessible via self.screen.query_one(PathSearchProvider)
        self._provider_mock = MagicMock()
        self._clist_mock = MagicMock()
        self._clist_mock.items = ()
        self._clist_mock.current_query = ""

        self.screen = MagicMock()

        def _query_one(widget_type: type, *args, **kwargs):  # noqa: ANN001
            if widget_type is PathSearchProvider:
                return self._provider_mock
            # VirtualCompletionList and any other widget
            return self._clist_mock

        self.screen.query_one.side_effect = _query_one

        # app stub — _working_directory() calls app.get_working_directory()
        self.app = MagicMock()
        self.app.get_working_directory.side_effect = lambda: self._working_dir

    def set_timer(self, delay: float, callback, *, name: str = "") -> MagicMock:  # type: ignore[override]
        """Capture the callback instead of scheduling it."""
        handle = MagicMock()
        self._captured_timers.append(callback)
        return handle

    # Stub out overlay helpers that touch DOM
    def _set_overlay_mode(self, *, slash_only: bool) -> None:
        pass

    def _set_searching(self, value: bool) -> None:
        pass

    def _push_to_list(self, candidates: list) -> None:
        pass

    def _resolve_assist(self, kind) -> None:  # type: ignore[override]
        pass


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_stale_token_batch_dropped() -> None:
    """Batch whose query carries an old token is silently dropped."""
    mixin = _MinimalMixin()
    # Simulate: two searches fired; second is current
    mixin._path_search_token = 2
    mixin._current_batch_key = "2:src/"
    mixin._current_trigger = CompletionTrigger(
        CompletionContext.PATH_REF, "src/", 1
    )

    stale_batch = PathSearchProvider.Batch(
        query="1:src/",
        batch=[PathCandidate(display="src/old.py", abs_path="/proj/src/old.py")],
        final=True,
    )
    mixin.on_path_search_provider_batch(stale_batch)

    assert mixin._raw_candidates == [], (
        "Stale batch (old token) must not append to _raw_candidates"
    )


def test_same_fragment_different_cwd_isolated() -> None:
    """Batch for a prior cwd with the same fragment must be dropped."""
    mixin = _MinimalMixin(working_dir=Path("/a"))
    mixin._current_trigger = CompletionTrigger(
        CompletionContext.PATH_REF, "src/", 1
    )

    # First search from /a (token=1, key="1:src/")
    mixin._show_path_completions("src/")
    mixin._captured_timers[0]()  # fire first callback → token=1, cwd=/a

    # Change cwd and fire second search (token=2, key="2:src/")
    mixin._working_dir = Path("/b")
    mixin._show_path_completions("src/")
    mixin._captured_timers[1]()  # fire second callback → token=2, cwd=/b

    # Now a batch arrives for the first search
    stale_batch = PathSearchProvider.Batch(
        query="1:src/",
        batch=[PathCandidate(display="src/old.py", abs_path="/a/src/old.py")],
        final=True,
    )
    mixin.on_path_search_provider_batch(stale_batch)

    assert mixin._raw_candidates == [], (
        "Batch keyed to prior cwd (token 1) must not populate _raw_candidates"
    )


def test_backspace_retype_does_not_merge_stale_candidates() -> None:
    """In-flight worker from prior fragment must not append to current results."""
    mixin = _MinimalMixin()
    mixin._current_trigger = CompletionTrigger(
        CompletionContext.PATH_REF, "s", 1
    )

    # First search: fragment "s" (token=1)
    mixin._show_path_completions("s")
    mixin._captured_timers[0]()  # fire → token=1, key="1:s"

    # Second search: same fragment after backspace+retype (token=2)
    mixin._show_path_completions("s")
    mixin._captured_timers[1]()  # fire → token=2, key="2:s"

    # Batch arrives for the first search
    stale_batch = PathSearchProvider.Batch(
        query="1:s",
        batch=[PathCandidate(display="s/old.py", abs_path="/proj/s/old.py")],
        final=False,
    )
    mixin.on_path_search_provider_batch(stale_batch)

    assert mixin._raw_candidates == [], (
        "Stale in-flight batch (token 1 vs current token 2) must be dropped"
    )


def test_cwd_captured_at_schedule_time() -> None:
    """root passed to provider.search must derive from the schedule-time cwd, not fire-time cwd.

    Use /tmp (exists) vs /nonexistent-xyzzy (does not exist) so the resolved
    root differs: /tmp → root=/tmp, /nonexistent-xyzzy → root walks up to /.
    Fragment is bare "docs" (no trailing slash, no slash prefix) so the anchor is cwd.
    """
    mixin = _MinimalMixin(working_dir=Path("/tmp"))
    mixin._current_trigger = CompletionTrigger(
        CompletionContext.PATH_REF, "docs", 1
    )

    # Schedule with cwd=/tmp
    mixin._show_path_completions("docs")

    # Change cwd to a nonexistent path before the debounce fires
    mixin._working_dir = Path("/nonexistent-xyzzy-hermes")

    # Fire the captured callback — cwd was closed over as /tmp at schedule time
    mixin._captured_timers[0]()

    assert mixin._provider_mock.search.called, "provider.search must be called"
    call_args = mixin._provider_mock.search.call_args
    root_arg = call_args[0][1]  # second positional: root
    # With schedule-time cwd=/tmp, root resolves to /tmp (exists).
    # With fire-time cwd=/nonexistent-xyzzy-hermes, root would walk up to /.
    assert root_arg == Path("/tmp"), (
        f"Expected schedule-time cwd /tmp as root, got {root_arg!r} — "
        "cwd must be captured at schedule time, not fire time"
    )


def test_token_increments_monotonically() -> None:
    """Each call to _show_path_completions must increment the token by exactly 1."""
    mixin = _MinimalMixin()
    mixin._current_trigger = CompletionTrigger(
        CompletionContext.PATH_REF, "notes/", 1
    )
    assert mixin._path_search_token == 0

    mixin._show_path_completions("notes/")
    assert mixin._path_search_token == 1

    mixin._show_path_completions("notes/")
    assert mixin._path_search_token == 2

    mixin._show_path_completions("notes/")
    assert mixin._path_search_token == 3


def test_request_batch_key_includes_token() -> None:
    """batch_key passed to provider.search must be prefixed with the token."""
    mixin = _MinimalMixin(working_dir=Path("/proj"))
    mixin._current_trigger = CompletionTrigger(
        CompletionContext.PATH_REF, "notes/", 1
    )

    mixin._show_path_completions("notes/")  # token → 1
    mixin._captured_timers[0]()            # fire callback

    assert mixin._provider_mock.search.called, "provider.search must be called"
    call_args = mixin._provider_mock.search.call_args
    batch_key = call_args[0][0]  # first positional: batch_key
    assert batch_key.startswith("1:"), (
        f"batch_key must start with '1:' (token prefix), got {batch_key!r}"
    )
