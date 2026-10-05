"""History and ghost-text mixin for HermesInput."""
from __future__ import annotations

import logging
import bisect
import os
import threading
import tempfile

from ._assist import AssistKind
from ._constants import _HISTORY_FILE, _MAX_HISTORY
from hermes_cli.tui._composer_shared import _normalize_slash_key  # noqa: F401 — re-export for back-compat

_log = logging.getLogger(__name__)


def _serialize_history_entries(entries: list[str]) -> str:
    """Serialize history entries in prompt_toolkit FileHistory wire format."""
    blocks: list[str] = []
    for entry in entries:
        blocks.append("".join(f"+{line}\n" for line in entry.split("\n")))
    return "\n".join(blocks)



def _compute_last_line(entry: str) -> str:
    """H-CMP-2: Extract the last line of a history entry for O(1) caching."""
    return entry.rsplit("\n", 1)[-1]

def _show_ghost_legend(widget: object) -> None:
    """A12: show ghost legend on first suggestion; one-per-session."""
    if getattr(widget, "_ghost_legend_shown", False):
        return
    try:
        from hermes_cli.tui.widgets.input_legend_bar import InputLegendBar
        widget.screen.query_one(InputLegendBar).show_legend("ghost")  # type: ignore[attr-defined]
        widget._ghost_legend_shown = True  # type: ignore[attr-defined]
    except Exception:  # il-ex-1-exempt: InputLegendBar absent — ghost legend not shown, intentional_fire_and_forget
        pass


def _hide_ghost_legend(widget: object) -> None:
    """A12: hide ghost legend when suggestion cleared.

    CMP-5: if the legend is currently showing a mode-owned legend (not a ghost legend),
    restore the mode legend instead of blindly hiding — prevents flicker during BASH mode.
    """
    try:
        from hermes_cli.tui.widgets.input_legend_bar import InputLegendBar
        legend = widget.screen.query_one(InputLegendBar)  # type: ignore[attr-defined]
        if not legend.has_class("--legend-ghost"):
            # Legend is mode-owned; restore mode legend instead of hiding
            mode = getattr(widget, "_mode", None)
            if mode is not None:
                try:
                    sync = getattr(widget, "_sync_legend_to_mode", None)
                    if callable(sync):
                        sync(mode)
                    return
                except Exception:  # il-ex-1-exempt: sync failure — fallback to hidden state, intentional_fire_and_forget
                    pass
            return
        legend.hide_legend()
    except Exception:  # il-ex-1-exempt: InputLegendBar absent — ghost legend not hidden, intentional_fire_and_forget
        pass


def _apply_assist(widget: object, kind: AssistKind, suggestion: str = "") -> None:
    """Apply an assist-kind change to *widget* via ``widget._resolve_assist``.

    ``_resolve_assist`` is the single write site for ASSIST state (concept §CC-12).
    Tests must provide ``_resolve_assist`` on their widget stub (e.g. via Mock).
    """
    resolver = getattr(widget, "_resolve_assist", None)
    if resolver is None:
        raise AttributeError(
            "_apply_assist requires widget._resolve_assist; "
            "test setup must provide it"
        )
    return resolver(kind, suggestion)


class _HistoryMixin:
    """Mixin: persistent command history + Fish-style ghost-text suggestion."""

    # State initialised by HermesInput.__init__
    _history: list[str]
    _history_idx: int
    _slash_commands: list[str]
    _rev_mode: bool = False

    def _load_history(self) -> None:
        """Load history from disk in a worker thread to avoid blocking first paint (M-IC-10).

        Widget starts with empty _history; entries are populated via safe_call_from_thread
        once the worker resolves.
        """
        if self._history_disk_lock is None:  # H-CMP-3: initialize on first load
            import threading
            self._history_disk_lock = threading.Lock()
        
        _self = self

        def _read_fn() -> None:  # il-w1: thread worker; errors handled inside
            loaded: list[str] = []
            try:
                if _HISTORY_FILE.exists():
                    all_entries: list[str] = []
                    current_entry: list[str] = []
                    for raw_line in _HISTORY_FILE.read_text(errors="replace").splitlines():
                        if raw_line.startswith("+"):
                            current_entry.append(raw_line[1:])
                        elif current_entry:
                            all_entries.append("\n".join(current_entry))
                            current_entry = []
                    if current_entry:
                        all_entries.append("\n".join(current_entry))
                    # Dedup: last occurrence wins, preserve relative order of last occurrences
                    seen: dict[str, int] = {}
                    for i, e in enumerate(all_entries):
                        seen[e] = i  # last index wins
                    deduped = [e for i, e in enumerate(all_entries) if seen[e] == i]
                    loaded = deduped[-_MAX_HISTORY:]
            except OSError:
                _log.warning("failed to load history from %s; starting fresh", _HISTORY_FILE, exc_info=True)
                try:
                    import os as _os
                    _os.rename(_HISTORY_FILE, str(_HISTORY_FILE) + ".bak")
                except OSError:  # il-ex-1-exempt: best-effort .bak rename; history still resets cleanly, intentional_fire_and_forget
                    pass

            def _apply() -> None:
                pending = [e for e in _self._history if e not in loaded]  # type: ignore[attr-defined]
                _self._history = (loaded + pending)[-_MAX_HISTORY:]  # type: ignore[attr-defined]
                _self._history_last_lines = [_compute_last_line(e) for e in loaded]  # H-CMP-2
                _self._history_loading = False  # type: ignore[attr-defined]
                if not loaded:
                    _self._ghost_legend_shown = False  # type: ignore[attr-defined]

            from hermes_cli.tui.services._thread_utils import safe_call_from_thread as _scft
            _scft(_self.app, _apply)  # type: ignore[attr-defined]

        self._history_loading = True  # type: ignore[attr-defined]
        try:
            self.app.run_worker(  # type: ignore[attr-defined]
                _read_fn,
                thread=True,
                group="history-load",
                exclusive=True,
            )
        except Exception:
            _log.warning("history load worker scheduling failed; history empty this session", exc_info=True)
            self._history_loading = False  # type: ignore[attr-defined]

    def _save_to_history(self, text: str) -> None:
        """Append an entry to the history file and in-memory list.

        Deduplicates globally — removes any prior identical entry then promotes to end.
        File I/O is dispatched to a worker thread (DA-F criterion 3) to avoid event-loop stalls.
        """
        if not text.strip():
            return
        # H-IC-2: bump generation before any mutation so stale rollback closures can detect they're outdated.
        self._history_write_gen += 1  # type: ignore[attr-defined]
        _gen_cap = self._history_write_gen  # type: ignore[attr-defined]
        # COMP-AUDIT-M11: track the removal index so we can roll back on disk failure.
        _removed_idx: int | None = None
        try:
            _removed_idx = self._history.index(text)
            self._history.remove(text)
            if _removed_idx is not None: self._history_last_lines.pop(_removed_idx)  # H-CMP-2
        except ValueError:  # il-ex-1-exempt: ValueError expected when text absent; index+remove pair is intentionally idempotent
            pass
        _prev_history_idx = self._history_idx
        _pre_clamp_snapshot = list(self._history)  # M-CMP-9: capture for sync-fallback rollback
        self._history_idx = -1  # CMO4-8: reset cursor to "no current index" before appending the new entry; single-thread invariant for the subsequent navigation reads
        self._history.append(text)
        self._history_last_lines.append(_compute_last_line(text))  # H-CMP-2
        # L-IC-9: clamp in-memory list to _MAX_HISTORY after append
        if len(self._history) > _MAX_HISTORY:
            self._history = self._history[-_MAX_HISTORY:]  # H-CMP-2: clamp both lists
            self._history_last_lines = self._history_last_lines[-_MAX_HISTORY:]

        # DA-F criterion 3: dispatch file write off the event loop; coalesced by exclusive=True.
        # Capture rollback state before the closure so any I/O failure can undo in-memory mutation.
        _removed_idx_cap = _removed_idx
        _text_cap = text
        _self = self

        # L-CMP-23: snapshot on main thread at scheduling time
        _snapshot = list(self._history)  # cheap list copy; capture before the closure
        
        def _write_fn() -> None:  # il-w1: thread worker; OSError handled inside via rollback and user flash
            payload = _serialize_history_entries(_snapshot)
            tmp_path: str | None = None
            try:
                _HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(
                    "w",
                    encoding="utf-8",
                    dir=_HISTORY_FILE.parent,
                    delete=False,
                ) as fh:
                    tmp_path = fh.name
                    fh.write(payload)
                # H-CMP-3: stale-gen check before os.replace to prevent overwriting newer state
                with _self._history_disk_lock:  # type: ignore[attr-defined]
                    if _self._history_write_gen != _gen_cap:  # type: ignore[attr-defined]
                        # newer worker scheduled; abandon this write
                        if tmp_path is not None:
                            try:
                                os.unlink(tmp_path)
                            except OSError:  # il-ex-1-exempt: best-effort tmp file cleanup; nothing to recover if delete fails here
                                pass
                        _log.debug("history write skipped: stale gen=%d (current=%d)",
                                   _gen_cap, _self._history_write_gen)  # type: ignore[attr-defined]
                        return
                    os.replace(tmp_path, _HISTORY_FILE)
                _self._write_fail_warned = False  # type: ignore[attr-defined]
            except OSError as exc:
                _log.debug("history write failed: %s", exc, exc_info=True)
                if tmp_path is not None:
                    try:
                        os.unlink(tmp_path)
                    except OSError:  # il-ex-1-exempt: best-effort tmp cleanup
                        pass
                from hermes_cli.tui.services._thread_utils import safe_call_from_thread as _scft
                _exc_cap = exc  # capture before except-scope ends (Python deletes 'exc' on exit)

                def _rollback() -> None:  # il-w1: marshalled to main thread via _scft below
                    # H-IC-2: discard rollback from a stale worker; a newer save already committed.
                    if _self._history_write_gen != _gen_cap:  # type: ignore[attr-defined]
                        return  # stale rollback — a newer save succeeded; do not corrupt
                    # COMP-AUDIT-M11: roll back the in-memory mutation so the stale entry
                    # doesn't accumulate across repeated failed saves.
                    # M-IN-8: list mutation and _history_idx restore run on main thread (not worker).
                    # L-IC-8: match-and-pop by identity — only pop if the tail equals the captured text.
                    try:
                        if _self._history and _self._history[-1] == _text_cap:  # type: ignore[attr-defined]
                            _self._history.pop()  # type: ignore[attr-defined]
                        else:
                            _log.warning(
                            "history rollback skipped: tail mismatch; expected=%r tail=%r history_len=%d",
                            _text_cap,
                            _self._history[-1] if _self._history else None,
                            len(_self._history),
                        )
                            _self._on_history_write_error(_exc_cap)  # type: ignore[attr-defined]
                            return
                        if _removed_idx_cap is not None:
                            _self._history.insert(_removed_idx_cap, _text_cap)  # type: ignore[attr-defined]
                        _self._history_idx = _prev_history_idx  # type: ignore[attr-defined]
                    except (IndexError, ValueError):
                        _log.warning("history rollback failed; resetting in-memory history to avoid corruption", exc_info=True)
                        _self._history = []  # type: ignore[attr-defined]
                    _self._on_history_write_error(_exc_cap)  # type: ignore[attr-defined]  # already on main thread

                _scft(_self.app, _rollback)  # type: ignore[attr-defined]

        try:
            self.app.run_worker(  # type: ignore[attr-defined]
                _write_fn,
                thread=True,
                group="history-save",
                exclusive=True,
            )
        except Exception:
            _log.warning(
                "history write worker scheduling failed; rolling back in-memory mutation",
                exc_info=True,
            )
            # M-CMP-9: restore full pre-append snapshot (includes clamp-dropped head)
            try:
                self._history = _pre_clamp_snapshot  # M-CMP-9: restore full pre-append state
                self._history_last_lines = [_compute_last_line(e) for e in _pre_clamp_snapshot]  # M-CMP-9
                self._history_idx = _prev_history_idx
            except (IndexError, ValueError):
                _log.warning(
                    "history rollback failed; resetting in-memory history", exc_info=True
                )
                self._history = []
                self._history_last_lines = []
            # Do NOT fall back to synchronous write — DA-F criterion 3 forbids event-loop disk I/O.

    def _on_history_write_error(self, exc: Exception) -> None:
        """Called when history file write fails. Shows a toast (once per session)."""
        if getattr(self, "_write_fail_warned", False):
            return
        self._write_fail_warned = True
        import logging
        logging.getLogger(__name__).error("history write failed", exc_info=True)
        try:
            from hermes_cli.tui.services.feedback import WARN
            self.app.feedback.flash(  # type: ignore[attr-defined]
                "hint-bar",
                "history write failed — recent entries won't persist",
                duration=6.0,
                priority=WARN,
            )
        except Exception:  # il-ex-1-exempt: feedback service absent — warning shown only in log, intentional_fire_and_forget
            pass

    def set_slash_commands(self, commands: list[str]) -> None:
        """Set the available slash commands for autocomplete.

        CMO5-3: normalise all keys to lowercase so registry is always
        case-consistent with _is_known_slash_command comparison.
        """
        self._slash_commands = sorted(_normalize_slash_key(c) for c in commands)

    def set_skills(self, candidates: "list") -> None:
        """Set the available skill candidates (for picker + KNOWN_SKILLS).

        Separated from _slash_commands so built-in list stays pure.
        """
        self._skills: list = list(candidates)

    def set_slash_descriptions(self, descriptions: dict[str, str]) -> None:
        self._slash_descriptions: dict[str, str] = descriptions

    def set_slash_args_hints(self, hints: dict[str, str]) -> None:
        self._slash_args_hints: dict[str, str] = hints

    def set_slash_keybind_hints(self, hints: dict[str, str]) -> None:
        self._slash_keybind_hints: dict[str, str] = hints

    def set_slash_subcommands(self, subcommands: dict[str, list[str]]) -> None:
        # CMO5-3/CMO5-6: normalise keys so _is_known_slash_command lookups are case-consistent.
        # M-IC-1: values (subcommand names such as model IDs) must stay verbatim — only keys are normalised.
        self._slash_subcommands: dict[str, list[str]] = {
            _normalize_slash_key(k): list(vals)
            for k, vals in subcommands.items()
        }

    def set_slash_subcommand_descriptions(
        self, descriptions: dict[str, dict[str, str]],
    ) -> None:
        self._slash_subcommand_descriptions: dict[str, dict[str, str]] = descriptions

    def action_rev_search(self) -> None:
        """Reverse-search history (Ctrl+R)."""
        if getattr(self, "disabled", False):  # RSG-8: ignore while locked
            return
        current = getattr(self, "text", "")  # type: ignore[attr-defined]
        if not self._rev_mode:
            # RSG-2: check for multi-line query BEFORE setting _rev_mode
            if "\n" in current:
                try:
                    from hermes_cli.tui.services import feedback as _fb
                    self.app.feedback.flash(  # type: ignore[attr-defined]
                        "hint-bar",
                        "rev-search: single-line query only",
                        duration=3000,
                        priority=_fb.NORMAL,
                        key=_fb.HINT_KEY_REV_SEARCH_STATUS,
                    )
                except Exception:  # il-ex-1-exempt: feedback absent during startup/test teardown, intentional_fire_and_forget
                    pass
                return
            self._draft_stash = None  # CO-2: clear stale stash on rev-search entry (concept §15 v1.5)
            self._rev_saved_value = current
            self._rev_query = current
            self._rev_mode = True
            self._rev_match_idx = len(self._history)
            self._rev_total_matches = 0  # CMP-9: initialise counter; updated by _rev_search_find
            self.add_class("--rev-search")  # type: ignore[attr-defined]
            self._refresh_placeholder()  # type: ignore[attr-defined]
            try:
                from hermes_cli.tui.services import feedback as _fb
                self.app.feedback.flash(  # type: ignore[attr-defined]
                    "hint-bar",
                    "Ctrl+G abort · Esc accept · ↑↓ cycle",
                    duration=9999,
                    priority=_fb.NORMAL,
                    key=_fb.HINT_KEY_REV_SEARCH,
                )
            except Exception:  # il-ex-1-exempt: swallow, intentional_fire_and_forget
                pass  # feedback service absent during startup or test teardown — hint not shown
            # Recompute mode so watch__mode handles legend/chevron
            try:
                self._mode = self._compute_mode()  # type: ignore[attr-defined]
            except AttributeError as exc:
                _log.debug("rev-search mode sync skipped: %s", exc, exc_info=True)
            self._rev_search_find(direction=-1)  # RSG-2: find first match, set ghost
            return
        # Already in rev-mode: Ctrl+R again = cycle older (same as ↑)
        self._rev_search_find(direction=-1)

    def _rev_apply_match(self) -> None:
        """RSG-2: apply the current _rev_match_idx as prefix/suffix ghost on HermesInput."""
        hist: list[str] = self._history
        idx = self._rev_match_idx
        query: str = self._rev_query

        if not (0 <= idx < len(hist)):
            # No match: clear ghost and flash no-match status
            self.suggestion_prefix = ""  # type: ignore[attr-defined]
            _apply_assist(self, AssistKind.NONE)
            try:
                from hermes_cli.tui.services import feedback as _fb
                self.app.feedback.flash(  # type: ignore[attr-defined]
                    "hint-bar",
                    "rev-search: no match",
                    duration=9999,
                    priority=_fb.NORMAL,
                    key=_fb.HINT_KEY_REV_SEARCH_STATUS,
                )
            except Exception:  # il-ex-1-exempt: feedback absent during startup/test teardown, intentional_fire_and_forget
                pass
            return

        entry = hist[idx]
        pos = entry.find(query) if query else 0
        self.suggestion_prefix = entry[:pos] if pos > 0 else ""  # type: ignore[attr-defined]
        # M-IC-5: use grapheme-aware slice so suffix begins on a cluster boundary.
        from hermes_cli.tui.widgets._grapheme import grapheme_len, grapheme_slice
        q_graphemes = grapheme_len(query)
        entry_prefix_graphemes = grapheme_len(entry[:pos]) + q_graphemes
        suffix = grapheme_slice(entry, entry_prefix_graphemes)
        # Use _resolve_assist instead of direct suggestion assignment to keep status_ghost_suggestion in sync
        try:
            self._resolve_assist(AssistKind.GHOST, suffix)  # type: ignore[attr-defined]
        except (AttributeError, RuntimeError):  # il-ex-1-exempt: pre-mount or NoActiveAppError teardown — fallback to direct suggestion assignment
            _log.debug("_rev_apply_match: _resolve_assist unavailable; using direct suggestion fallback", exc_info=True)
            try:
                self.suggestion = suffix  # type: ignore[attr-defined]
            except (AttributeError, RuntimeError):  # il-ex-1-exempt: pre-mount fallback — suggestion descriptor not yet bound, intentional_fire_and_forget
                pass

        # RSG-5: compute ordinal (1-indexed, newest=1) and flash match count
        # M-IC-6: use cached _rev_match_positions (computed once per query in _rev_search_find)
        match_positions: list[int] = getattr(self, "_rev_match_positions", [])
        total = len(match_positions)
        try:
            # M-CMP-5: use bisect instead of O(N) linear scan
            zero_based = bisect.bisect_left(match_positions, idx)
            # defensive: confirm position holds (idx must be present by construction)
            if zero_based == total or match_positions[zero_based] != idx:
                _log.warning("rev_apply_match: idx=%d not in positions; falling back to linear scan", idx)
                try:
                    zero_based = match_positions.index(idx)
                except ValueError:  # il-ex-1-exempt: idx not in match_positions list; ordinal fallback to zero is safe — feedback flash skipped
                    zero_based = -1
            ordinal = total - zero_based  # newest (highest idx) = 1
        except ValueError:  # il-ex-1-exempt: intentional_fire_and_forget — idx not in match_positions; ordinal stays zero and feedback flash skipped
            ordinal = 0
        try:
            from hermes_cli.tui.services import feedback as _fb
            self.app.feedback.flash(  # type: ignore[attr-defined]
                "hint-bar",
                f"rev-search: {ordinal}/{total} matches",
                duration=9999,
                priority=_fb.NORMAL,
                key=_fb.HINT_KEY_REV_SEARCH_STATUS,
            )
        except Exception:  # il-ex-1-exempt: feedback absent during startup/test teardown, intentional_fire_and_forget
            pass

    def _exit_rev_search(self) -> None:
        self._exit_rev_mode(accept=True)

    def _exit_rev_mode(self, accept: bool = True) -> None:
        """Exit reverse-search mode. If accept=False, restore the pre-search value."""
        saved = self._rev_saved_value
        # Capture match_idx before clearing state (used in accept path below)
        match_idx = self._rev_match_idx
        hist = getattr(self, "_history", [])
        accepted_entry: str | None = None
        if accept and 0 <= match_idx < len(hist):
            accepted_entry = hist[match_idx]

        # Clear rev state
        self._rev_mode = False
        self.remove_class("--rev-search")  # type: ignore[attr-defined]
        self._rev_query = ""
        self._rev_match_idx = -1
        self._rev_total_matches = 0  # CMP-9: reset counter
        self._rev_match_positions = []  # M-IC-6: invalidate cached positions on mode exit
        self._draft_stash = None  # type: ignore[attr-defined]

        # RSG-4: clear ghost before materialising
        self.suggestion_prefix = ""  # type: ignore[attr-defined]
        _apply_assist(self, AssistKind.NONE)

        if not accept:
            self._history_loading = True  # type: ignore[attr-defined]
            try:
                self.load_text(saved)  # type: ignore[attr-defined]
                self.cursor_pos = len(saved)  # type: ignore[attr-defined]
            except Exception:  # il-ex-1-exempt: TextArea API unavailable — draft restore skipped, intentional_fire_and_forget
                pass
            finally:
                self._history_loading = False  # type: ignore[attr-defined]
            self._history_idx = -1  # type: ignore[attr-defined]
        else:
            # RSG-4: materialise accepted entry or restore draft (CMP-2 path)
            if accepted_entry is not None:
                self._history_idx = match_idx  # type: ignore[attr-defined]
                self._history_loading = True  # type: ignore[attr-defined]
                try:
                    self.load_text(accepted_entry)  # type: ignore[attr-defined]
                    self.cursor_pos = len(accepted_entry)  # type: ignore[attr-defined]
                except Exception:  # il-ex-1-exempt: TextArea API unavailable — acceptance skipped, intentional_fire_and_forget
                    pass
                finally:
                    self._history_loading = False  # type: ignore[attr-defined]
            else:
                # No match found — restore original draft (CMP-2)
                self._history_idx = -1  # type: ignore[attr-defined]
                self._history_loading = True  # type: ignore[attr-defined]
                try:
                    self.load_text(saved)  # type: ignore[attr-defined]
                    self.cursor_pos = len(saved)  # type: ignore[attr-defined]
                except Exception:  # il-ex-1-exempt: TextArea API unavailable — draft restore skipped, intentional_fire_and_forget
                    pass
                finally:
                    self._history_loading = False  # type: ignore[attr-defined]

        # Cancel both persistent rev-search hints (RSG-5)
        try:
            from hermes_cli.tui.services import feedback as _fb
            self.app.feedback.cancel("hint-bar", key=_fb.HINT_KEY_REV_SEARCH)  # type: ignore[attr-defined]
            self.app.feedback.cancel("hint-bar", key=_fb.HINT_KEY_REV_SEARCH_STATUS)  # type: ignore[attr-defined]
        except Exception:  # il-ex-1-exempt: swallow, intentional_fire_and_forget
            pass  # feedback service absent during startup or test teardown — cancel skipped
        # Restore idle placeholder
        try:
            self._refresh_placeholder()  # type: ignore[attr-defined]
        except Exception:  # il-ex-1-exempt: swallow
            try:
                self.placeholder = self._idle_placeholder  # type: ignore[attr-defined]
            except Exception:  # il-ex-1-exempt: swallow, intentional_fire_and_forget
                pass
        # Recompute mode so watch__mode handles legend/chevron
        try:
            self._mode = self._compute_mode()  # type: ignore[attr-defined]
        except AttributeError as exc:
            _log.debug("rev-search exit mode sync skipped: %s", exc, exc_info=True)

    def _rev_search_count_matches(self, query: str) -> int:
        """CMP-9: count how many history entries match *query* (used for placeholder counter)."""
        if not query:
            return 0
        return sum(1 for e in self._history if query in e)

    def _rev_search_find(self, query: str | None = None, direction: int = -1) -> str | None:
        """Find history entry matching query, updating _rev_match_idx then calling _rev_apply_match.

        RSG-2: no longer calls load_text; delegates to _rev_apply_match for ghost updates.
        direction=-1 searches backward (older), direction=1 searches forward (newer).

        Caller contract: set ``self._rev_match_idx = len(self._history)`` before
        the first backward search (entry sentinel). ``action_rev_search`` does this;
        direct callers must replicate it.
        """
        if query is None:
            query = self._rev_query
        # M-IC-6: compute match positions once per _rev_search_find call and cache them.
        # _rev_apply_match reads _rev_match_positions for the ordinal lookup (avoids rebuild per call).
        if query:
            self._rev_match_positions: list[int] = [i for i, e in enumerate(self._history) if query in e]
            self._rev_total_matches = len(self._rev_match_positions)
        else:
            self._rev_match_positions = list(range(len(self._history)))
            self._rev_total_matches = len(self._rev_match_positions)
        idx = self._rev_match_idx + direction
        found = False
        if direction < 0:
            while idx >= 0:
                if query in self._history[idx]:
                    self._rev_match_idx = idx
                    found = True
                    break
                idx -= 1
        else:
            while idx < len(self._history):
                if query in self._history[idx]:
                    self._rev_match_idx = idx
                    found = True
                    break
                idx += 1
        if found:
            self._rev_apply_match()
            try:
                self._refresh_placeholder()  # type: ignore[attr-defined]
            except Exception:  # il-ex-1-exempt: placeholder refresh unavailable, intentional_fire_and_forget
                pass
            return self._history[self._rev_match_idx]
        # Not found: distinguish "never had a match" (initial) from "cycling past boundary"
        had_match = bool(self._rev_match_positions)  # M-CMP-10: zero positions => zero matches for current query
        if had_match:
            # Cycling boundary hit — preserve current ghost, flash "no more"
            try:
                from hermes_cli.tui.services import feedback as _fb
                self.app.feedback.flash(  # type: ignore[attr-defined]
                    "hint-bar",
                    "rev-search: no more matches",
                    duration=3000,
                    priority=_fb.NORMAL,
                    key=_fb.HINT_KEY_REV_SEARCH_STATUS,
                )
            except Exception:  # il-ex-1-exempt: feedback absent, intentional_fire_and_forget
                pass
        else:
            # No match at all (initial entry or query edit with zero matches)
            self._rev_apply_match()
        return None

    def _history_load(self, text: str) -> None:
        """Load a history entry into the input field and position cursor at end."""
        self._history_loading = True  # type: ignore[attr-defined]
        try:
            self.load_text(text)  # type: ignore[attr-defined]
            self.cursor_pos = len(text)  # type: ignore[attr-defined]
        finally:
            self._history_loading = False  # type: ignore[attr-defined]

    def _show_subcommand_completions(self, command: str, fragment: str) -> None:
        """Show subcommand completion overlay for a slash command."""
        from hermes_cli.tui.path_search import SlashCandidate
        subcommands = getattr(self, "_slash_subcommands", {})
        descs_by_cmd = getattr(self, "_slash_subcommand_descriptions", {})
        # CMO5-3/CMO5-6: normalise lookup key so case policy is consistent
        key = _normalize_slash_key(f"/{command}")
        options = subcommands.get(key, [])
        if not options:
            self._set_overlay_mode(slash_only=False)  # type: ignore[attr-defined]  # M-IC-4: reset commands-only flag
            _apply_assist(self, AssistKind.NONE)
            return
        if fragment:
            # M-IC-1: options are verbatim (not normalised); compare using lowercase to preserve display case
            norm_frag = _normalize_slash_key(fragment)
            options = [o for o in options if o.lower().startswith(norm_frag)]
        sub_descs = descs_by_cmd.get(key, {})
        candidates = [
            SlashCandidate(
                display=o,
                command=f"/{command} {o}",
                description=sub_descs.get(o, ""),
            )
            for o in options
        ]
        if not candidates:
            self._set_overlay_mode(slash_only=False)  # type: ignore[attr-defined]  # M-IC-4: reset commands-only flag
            _apply_assist(self, AssistKind.NONE)
            return
        # COMP-AUDIT-M3: subcommand overlay is NOT commands-only; Up should navigate
        # the list, not dismiss. Only slash/skill completions use slash_only=True.
        self._set_overlay_mode(slash_only=False)  # type: ignore[attr-defined]
        self._push_to_list(candidates)  # type: ignore[attr-defined]
        _apply_assist(self, AssistKind.OVERLAY)

    def update_suggestion(self) -> None:
        """Set ghost text from history. Called by TextArea after every edit."""
        if getattr(self, "disabled", False):
            return
        if self._rev_mode:
            # H-IN-5: rev_mode takes priority over OVERLAY — rev-mode query update must not be
            # silently dropped when a path-completion batch briefly sets assist=OVERLAY.
            # RSG-2: query has changed; re-run search from the top.
            # RSR-1: reset counters before reactive write so watch__rev_query sees clean state
            self._rev_match_idx = len(self._history)
            self._rev_total_matches = 0
            self._rev_match_positions = []  # M-IC-6: query changed; invalidate cached positions
            self._rev_query = self.text  # type: ignore[attr-defined]
            if "\n" in self.text:  # L-CMP-1: use self.text directly instead of re-reading _rev_query
                # query became multi-line (paste); exit rev-mode preserving query
                self._exit_rev_mode(accept=False)
                return
            self._rev_search_find(direction=-1)
            return
        if self.assist in (AssistKind.OVERLAY, AssistKind.PICKER):  # type: ignore[attr-defined]
            return
        current = self.text  # type: ignore[attr-defined]
        row, col = self.cursor_location  # type: ignore[attr-defined]

        import unicodedata as _ud
        from hermes_cli.tui.widgets._grapheme import grapheme_len
        if grapheme_len(current) < 2:
            _apply_assist(self, AssistKind.NONE)
            _hide_ghost_legend(self)
            return

        if "\n" in current:
            lines = current.split("\n")
            last_row = len(lines) - 1
            last_line = lines[-1]
            if not last_line or row != last_row or col != len(last_line):
                _apply_assist(self, AssistKind.NONE)
                _hide_ghost_legend(self)
                return
            # M-IC-5: refuse to suggest when last_line ends at an isolated codepoint (not NFC)
            if last_line != _ud.normalize("NFC", last_line):
                _apply_assist(self, AssistKind.NONE)
                _hide_ghost_legend(self)
                return
            _need = len(last_line)  # H-CMP-2: early-length skip
            for entry_last in reversed(self._history_last_lines):
                if len(entry_last) <= _need:  # H-CMP-2: skip shorter entries
                    continue
                if entry_last.startswith(last_line) and entry_last != last_line:
                    _apply_assist(self, AssistKind.GHOST, entry_last[_need:])
                    _show_ghost_legend(self)
                    return
            _apply_assist(self, AssistKind.NONE)
            _hide_ghost_legend(self)
            return

        if not current:
            _apply_assist(self, AssistKind.NONE)
            _hide_ghost_legend(self)
            return
        if row != 0 or col != len(current):
            _apply_assist(self, AssistKind.NONE)
            _hide_ghost_legend(self)
            return
        # M-IC-5: refuse to suggest when current ends at an isolated codepoint that breaks a grapheme cluster
        if current != _ud.normalize("NFC", current):
            _apply_assist(self, AssistKind.NONE)
            _hide_ghost_legend(self)
            return
        _need = len(current)  # H-CMP-2: early-length skip
        for entry in reversed(self._history):
            if len(entry) <= _need:  # H-CMP-2: skip shorter entries
                continue
            if entry.startswith(current) and entry != current:
                _apply_assist(self, AssistKind.GHOST, entry[_need:])
                _show_ghost_legend(self)
                return
        _apply_assist(self, AssistKind.NONE)
        _hide_ghost_legend(self)
