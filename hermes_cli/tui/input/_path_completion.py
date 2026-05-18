"""Path-resolver, overlay-visibility, and batch-handler mixin for HermesInput."""
from __future__ import annotations

from dataclasses import dataclass
from functools import partial
import logging
from pathlib import Path
from typing import Any

from textual.css.query import NoMatches

from hermes_cli.tui.completion_context import CompletionContext
from hermes_cli.tui.completion_list import VirtualCompletionList
from hermes_cli.tui.completion_overlay import CompletionOverlay
from hermes_cli.tui.path_search import Candidate, PathSearchProvider
from hermes_cli.tui.perf import measure

_log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class _PathSearchRequest:
    batch_key: str
    match_query: str
    root: Path
    insert_prefix: str


class _PathCompletionMixin:
    """Mixin: path resolution, overlay visibility, and batch result handling."""

    # State initialised by HermesInput.__init__
    _current_trigger: Any
    _raw_candidates: list
    _path_debounce_timer: Any
    _path_search_token: int  # monotonic; per-instance init in HermesInput.__init__  # CMO5-12
    _current_batch_key: str  # token-prefixed key of the last dispatched search  # CMO5-12
    _current_search_cwd: "Path | None"  # cwd pinned at debounce-schedule time  # CMO5-12
    # COMP-AUDIT-M2/M3: state variable tracking whether current overlay is commands-only
    # (True → Up dismisses; False → Up navigates the list).
    _overlay_commands_only: bool  # per-instance init in HermesInput.__init__  # CMO5-12
    # COMP-AUDIT-M9: True between _show_path_completions() and first batch arrival;
    # defers assist=OVERLAY transition to avoid routing Up to empty list.
    _path_overlay_pending: bool  # per-instance init in HermesInput.__init__  # CMO5-12

    # --- Overlay visibility helpers ---

    def _set_searching(self, value: bool) -> None:
        try:
            clist = self.screen.query_one(VirtualCompletionList)  # type: ignore[attr-defined]
            clist.searching = value
        except Exception:  # il-ex-1-exempt: VirtualCompletionList absent — searching indicator not shown, intentional_fire_and_forget
            pass

    def _set_overlay_mode(self, *, slash_only: bool) -> None:
        # COMP-AUDIT-M3: track commands-only as state, not just DOM class.
        # slash_only=True  → slash/skill completions; Up dismisses rather than navigates.
        # slash_only=False → path/subcommand completions; Up navigates the list.
        self._overlay_commands_only = slash_only  # type: ignore[attr-defined]
        # CMO5-16: cancel pending path batch when switching to slash-only mode so
        # stale path results don't race with the incoming slash completions.
        if slash_only and hasattr(self, "_path_search_token"):
            self._path_search_token += 1  # type: ignore[attr-defined]
        try:
            overlay = self.screen.query_one(CompletionOverlay)  # type: ignore[attr-defined]
        except NoMatches:  # il-ex-1-exempt: swallow
            return
        overlay.set_class(slash_only, "--slash-only")

    def _show_completion_overlay(self) -> None:
        """Show the completion overlay (CSS/DOM side effects only; does NOT write self.assist).

        Mode sync is intentionally omitted here — watch_assist() calls _compute_mode()
        after self.assist = target is committed, avoiding a stale-read cycle (CMP-M5).
        """
        try:
            overlay = self.screen.query_one(CompletionOverlay)  # type: ignore[attr-defined]
        except NoMatches:  # il-ex-1-exempt: swallow
            return
        overlay.add_class("--visible")
        try:
            self.app._completion_hint = "Tab accept  ·  ↑↓ navigate  ·  Esc dismiss"  # type: ignore[attr-defined]
        except Exception:  # il-ex-1-exempt: app._completion_hint absent — hint not shown, intentional_fire_and_forget
            pass

    def _hide_completion_overlay(self) -> None:
        """Hide the completion overlay (CSS/DOM side effects only; does NOT write self.assist).

        Mode sync is intentionally omitted here — watch_assist() calls _compute_mode()
        after self.assist = target is committed, avoiding a stale-read cycle (CMP-M5).
        """
        if self._path_debounce_timer is not None:
            self._path_debounce_timer.stop()
            self._path_debounce_timer = None
        self._set_searching(False)
        self._overlay_commands_only = False  # type: ignore[attr-defined]  # COMP-AUDIT-M2/M3: reset state
        self._path_search_token += 1  # M-CMP-3: bump token FIRST before clearing pending
        self._path_overlay_pending = False  # type: ignore[attr-defined]  # COMP-AUDIT-M9: cancel pending promotion
        # CMO3-13: cancel any pending auto-close timer so a deferred bubble doesn't
        # fire under a modal.
        try:
            from hermes_cli.tui.completion_list import VirtualCompletionList
            clist = self.screen.query_one(VirtualCompletionList)  # type: ignore[attr-defined]
            clist._cancel_auto_close()
        except Exception:  # il-ex-1-exempt: list absent or app unmounted; timer benign, intentional_fire_and_forget
            pass
        try:
            overlay = self.screen.query_one(CompletionOverlay)  # type: ignore[attr-defined]
        except NoMatches:  # il-ex-1-exempt: swallow
            return
        overlay.remove_class("--visible")
        overlay.remove_class("--slash-only")
        try:
            self.app._completion_hint = ""  # type: ignore[attr-defined]
        except Exception:  # il-ex-1-exempt: app._completion_hint absent — hint clear skipped, intentional_fire_and_forget
            pass

    def _completion_overlay_active_for_navigation(self) -> bool:
        """CO-5: returns True only when assist==OVERLAY (not during the _path_overlay_pending
        window per CMO3-10a — Up/Down route to history navigation during that window)."""
        from ._assist import AssistKind
        return self.assist == AssistKind.OVERLAY  # type: ignore[attr-defined]

    def _completion_overlay_slash_only(self) -> bool:
        # COMP-AUDIT-M2: read state variable, not DOM, so both methods agree under teardown.
        # COMP-AUDIT-M3: _overlay_commands_only is True only for slash/skill completions;
        # subcommand completions set slash_only=False so Up navigates the list.
        if not self._completion_overlay_active_for_navigation():
            return False
        return self._overlay_commands_only  # type: ignore[attr-defined]

    def _move_highlight(self, delta: int) -> None:
        try:
            clist = self.screen.query_one(VirtualCompletionList)  # type: ignore[attr-defined]
        except NoMatches:  # il-ex-1-exempt: swallow
            return
        if not clist.items:
            return
        clist.highlighted = max(0, min(len(clist.items) - 1, clist.highlighted + delta))

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        # DA-F criterion 7: per-instance cache; prevents false hits across stubs in tests.
        self._cached_wd: "Path | None" = None
        self._cached_wd_key: str = ""  # (cursor_position, fragment_prefix) key

    # --- Path resolution ---

    def _working_directory(self) -> Path:
        """Return working directory, cached per search invocation (DA-F criterion 7)."""
        trig = self._current_trigger
        cursor = getattr(self, "cursor_position", 0)
        fragment = getattr(trig, "fragment", "") if trig else ""
        cache_key = f"{cursor}:{fragment}"
        if self._cached_wd is not None and self._cached_wd_key == cache_key:
            return self._cached_wd
        app = getattr(self, "app", None)
        getter = getattr(app, "get_working_directory", None)
        if callable(getter):
            result = getter()
        else:
            # Spec 04 moved get_working_directory off HermesApp onto _svc_io.
            svc_io = getattr(app, "_svc_io", None)
            getter = getattr(svc_io, "get_working_directory", None)
            result = getter() if callable(getter) else Path.cwd()
        self._cached_wd = result
        self._cached_wd_key = cache_key
        return result

    def _resolve_path_search_request(self, cwd: Path | None = None) -> _PathSearchRequest:
        trig = self._current_trigger
        cwd = cwd if cwd is not None else self._working_directory()
        if trig.context is CompletionContext.PATH_REF:
            raw = trig.fragment
        else:
            raw = self.value[trig.start:self.cursor_position]  # type: ignore[attr-defined]

        if not raw:
            return _PathSearchRequest("", "", cwd, "")

        if raw.startswith("~/"):
            anchor = Path.home()
            remainder = raw[2:]
        elif raw.startswith("/"):
            anchor = Path("/")
            remainder = raw[1:]
        else:
            anchor = cwd
            remainder = raw

        if raw.endswith("/"):
            dir_part = remainder.rstrip("/")
            leaf = ""
        else:
            dir_part, _, leaf = remainder.rpartition("/")

        # COMP-AUDIT-M10: use .absolute() to avoid following symlinks.
        # The previous .resolve() call would dereference symlinks (e.g. node_modules -> /);
        # .absolute() keeps the logical path without resolving them.
        intended_base = (anchor / dir_part).absolute() if dir_part else anchor
        base = intended_base
        missing_parts: list[str] = []
        while not (base.exists() and base.is_dir()):
            part = base.name
            parent = base.parent
            if part:
                missing_parts.append(part)
            if parent == base:
                break
            base = parent
        if not (base.exists() and base.is_dir()):
            base = anchor
        query_parts = list(reversed(missing_parts))
        if leaf:
            query_parts.append(leaf)
        match_query = "/".join(part for part in query_parts if part)
        from hermes_cli.tui.widgets._grapheme import grapheme_len, grapheme_slice
        insert_prefix = grapheme_slice(raw, 0, grapheme_len(raw) - grapheme_len(match_query)) if match_query else raw
        return _PathSearchRequest(raw, match_query, base, insert_prefix)

    def _fire_path_search(self, fragment: str, token: int, cwd: Path) -> None:
        self._path_debounce_timer = None
        self._current_search_cwd = cwd  # pin cwd for batch-arrival re-rank
        if token != self._path_search_token:
            return  # stale; user has moved on
        if getattr(self, "_locked", False):
            # CMP-8/11: debounce fired after LOCKED entry — suppress; mode is locked.
            return
        if self._current_trigger.context not in (
            CompletionContext.PATH_REF,
            CompletionContext.PLAIN_PATH_REF,
            CompletionContext.ABSOLUTE_PATH_REF,
        ):
            return
        if self._current_trigger.fragment != fragment:
            return
        try:
            provider = self.screen.query_one(PathSearchProvider)  # type: ignore[attr-defined]
        except NoMatches:  # il-ex-1-exempt: swallow
            return
        request = self._resolve_path_search_request(cwd=cwd)
        request = _PathSearchRequest(
            batch_key=f"{token}:{request.batch_key}",
            match_query=request.match_query,
            root=request.root,
            insert_prefix=request.insert_prefix,
        )
        self._current_batch_key = request.batch_key
        # CMP-7: clear the list now (at debounce fire time), not on each keystroke,
        # so mid-navigation selection highlight is preserved until results arrive.
        self._raw_candidates.clear()  # L-IC-4: drop stale candidates from prior search
        self._push_to_list([])
        provider.search(
            request.batch_key,
            request.root,
            match_query=request.match_query,
            insert_prefix=request.insert_prefix,
        )

    def _show_path_completions(self, fragment: str) -> None:
        # M-IC-3: stop debounce timer and bump token FIRST (before the locked guard) so
        # a live timer is never left running under lock. _fire_path_search re-checks
        # _locked as a second layer of defence against racing lock/unlock transitions.
        if self._path_debounce_timer is not None:
            self._path_debounce_timer.stop()
            self._path_debounce_timer = None
        self._path_search_token += 1
        # CMP-8/9/10/11: never start path completion while stream is active.
        if getattr(self, "_locked", False):
            return
        token = self._path_search_token
        cwd = self._working_directory()
        self._set_overlay_mode(slash_only=False)
        self._set_searching(True)           # shimmer FIRST
        # CMP-7: do NOT clear the list here — defer the clear to _fire_path_search
        # so mid-navigation selections are preserved across keystrokes until results arrive.
        # COMP-AUDIT-M9: defer assist=OVERLAY transition until first batch arrives.
        # Setting it now would route Up to _move_highlight on an empty list for ~170ms.
        # _path_overlay_pending=True signals on_path_search_provider_batch to promote.
        self._path_overlay_pending = True  # type: ignore[attr-defined]
        self._path_debounce_timer = self.set_timer(  # type: ignore[attr-defined]  # il-timer-exempt: debounce; stored in handle
            0.12, partial(self._fire_path_search, fragment=fragment, token=token, cwd=cwd)
        )

    # --- Batch handler ---

    def on_path_search_provider_batch(
        self, message: PathSearchProvider.Batch,
    ) -> None:
        """Accumulate walker batches and re-rank candidates."""
        from hermes_cli.tui.fuzzy import fuzzy_rank

        if self._current_trigger.context not in (
            CompletionContext.PATH_REF,
            CompletionContext.PLAIN_PATH_REF,
            CompletionContext.ABSOLUTE_PATH_REF,
        ):
            return
        if message.query != self._current_batch_key:
            return
        if message.batch_index == 0:  # M-CMP-7: clear at first batch boundary
            self._raw_candidates.clear()
            self._push_to_list([])
        
        if self._current_search_cwd is None:
            return  # M-IN-1: batch arrived after search completed; discard stale re-rank
        request = self._resolve_path_search_request(cwd=self._current_search_cwd)

        if len(self._raw_candidates) < 4096:
            self._raw_candidates.extend(message.batch)
        with measure("path_completion.fuzzy_rerank", budget_ms=4.0, silent=True):
            ranked = fuzzy_rank(
                request.match_query or self._current_trigger.fragment,
                self._raw_candidates,
                limit=200,
            )
        self._push_to_list(ranked)
        # COMP-AUDIT-M9: promote assist=OVERLAY on first batch (or empty final fallthrough).
        # Deferred from _show_path_completions to prevent Up routing to empty list.
        if getattr(self, "_path_overlay_pending", False):
            if ranked or message.final:
                self._path_overlay_pending = False  # type: ignore[attr-defined]
                from ._assist import AssistKind
                self._resolve_assist(AssistKind.OVERLAY)  # type: ignore[attr-defined]
        if message.final:
            self._set_searching(False)
            self._current_search_cwd = None  # release pinned cwd after search completes

    def _push_to_list(self, candidates: list[Candidate]) -> None:
        try:
            clist = self.screen.query_one(VirtualCompletionList)  # type: ignore[attr-defined]
        except NoMatches:  # il-ex-1-exempt: swallow
            return
        request = self._resolve_path_search_request(cwd=self._current_search_cwd)
        new_query = request.match_query or self._current_trigger.fragment
        new_items = tuple(candidates)
        # Guard: avoid triggering watch_items when nothing changed.
        if new_items == clist.items and new_query == clist.current_query:
            return
        clist.current_query = new_query
        clist.items = new_items
