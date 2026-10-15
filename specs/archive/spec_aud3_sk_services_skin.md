# Services + Skin/Theme — AUD3-SK Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** H-SK-1..4, M-SK-1..11, L-SK-1..9 (see `aud3_services_skin.md`)
**Test file:** `tests/tui/test_aud3_sk_fixes.py`
**Estimated tests:** ~22

---

## Summary

Close 24 services + skin/theme issues. HIGHs: add outer try/except logger to
`start_workspace_tracker` worker body (H-SK-1), add `ThemeService.teardown()`
to cancel dangling timers and stop hot-reload (H-SK-2), cap
`WorkspaceTracker._session_meta` at 512 entries with OrderedDict FIFO eviction
(H-SK-3), and delete the dead `$spinner-shimmer-dim` TCSS duplicate declaration
(H-SK-4). MEDs cover session-switch interrupt timeout, revert-timer race
documentation, MotionService thread guard, animation-consumer double-registration,
hot-reload watcher double-read comment, skin-consumer failure pruning, lifecycle
Registration name compare order, clipboard executor lifecycle docs, missing
`services/__init__.py` exports, on_compact swallow narrowing, and paste generation
counter. LOWs cover dead imports, RuntimeError differentiation, cross-service
spinner index write, dead TODO comment, late lru_cache import, two shim
retirements, commands resolve_command except narrowing, and desktop_notify test
helper.

---

## H-SK-1 — `start_workspace_tracker` worker missing outer try/except logger

### Problem

`WatchersService.start_workspace_tracker`
(`hermes_cli/tui/services/watchers.py:51`) runs inside a `@work(thread=True)`
worker on `app.py:1046`. The inner `except Exception` at L77 catches
`WorkspaceTracker`/`GitPoller` construction failures. However a
`UnicodeDecodeError` (or any exception) raised by
`_sp.check_output(...).decode()` at L68 is caught by the outer except only
because both the decode and the WorkspaceTracker construction are in the same
`try` block. The critical gap: there is **no outer try/except that logs an
`_log.exception` if the entire body crashes**. Per CLAUDE.md rules, every
`@work(thread=True)` body must wrap its top-level logic in a try/except that
logs — worker exceptions are invisible to the event loop by default. The pattern
`_run_git_poll_body` (L155-173) uses an outer `_log.exception` crash logger;
`start_workspace_tracker` omits it.

### Fix

Wrap the entire body of `start_workspace_tracker` in an outer
`try: … except Exception: _log.exception("start_workspace_tracker worker crashed")`.
The inner `except Exception` at L77 (with `_log.warning`) handles the
construction-failure path; add one more catch-all outside the existing block.

```python
def start_workspace_tracker(self) -> None:
    try:
        # ... existing body (lines 59-91) unchanged ...
    except Exception:
        _log.exception("start_workspace_tracker worker crashed")
```

### Tests (2)

- `test_start_workspace_tracker_logs_on_crash` — patch `subprocess.check_output`
  to raise `UnicodeDecodeError`; assert `_log.exception` called with a message
  containing `"start_workspace_tracker worker crashed"`.
- `test_start_workspace_tracker_success_unchanged` — patch
  `subprocess.check_output` to return `b"/repo\n"`; assert
  `safe_call_from_thread` is called (success path unaffected).

---

## H-SK-2 — `ThemeService` has no teardown

### Problem

`ThemeService` (`hermes_cli/tui/services/theme.py:144`) inherits the no-op
`AppService.teardown()`. `_refresh_runtime_skin_consumers` (L189) calls
`self.app.call_after_refresh(self._do_refresh_runtime_skin_consumers)`. If
`app.exit()` fires before the deferred callback drains, the callback runs
against widgets being unmounted. Additionally, `self._flash_timer` (L162) and
`self._auto_clear_token` (L165) are set but never explicitly cancelled in
teardown, leaving timers running after service shutdown. `ThemeService` is
registered in `TEARDOWN_ORDER` as `"_svc_theme"` (L66) but its teardown is
a no-op.

### Fix

Add `def teardown(self) -> None:` to `ThemeService` that:
1. Cancels `self._flash_timer` if not None (call `.stop()`, then set to `None`).
2. Cancels `self._auto_clear_token` if not None (call `.stop()`, then set to `None`).
3. Cancels `self._error_clear_timer` if not None (call `.stop()`, then set to `None`).
4. Calls `self.app._theme_manager.stop_hot_reload()` to consolidate
   hot-reload lifecycle ownership here rather than in `app.on_unmount`.

```python
def teardown(self) -> None:
    for attr in ("_flash_timer", "_auto_clear_token", "_error_clear_timer"):
        tok = getattr(self, attr, None)
        if tok is not None:
            try:
                tok.stop()
            except Exception:  # il-ex-1-exempt: timer may already be expired; safe to ignore
                pass
            setattr(self, attr, None)
    try:
        self.app._theme_manager.stop_hot_reload()
    except Exception:  # il-ex-1-exempt: theme_manager may not exist in test stubs; safe to ignore
        pass
```

### Tests (2)

- `test_theme_service_teardown_cancels_timers` — construct `ThemeService` stub;
  assign mock objects with `.stop()` to `_flash_timer`, `_auto_clear_token`,
  `_error_clear_timer`; call `teardown()`; assert all three `.stop()` called
  and all three attributes are `None` after teardown.
- `test_theme_service_teardown_stops_hot_reload` — construct stub with a mock
  `_theme_manager`; call `teardown()`; assert `_theme_manager.stop_hot_reload`
  was called once.

---

## H-SK-3 — `WorkspaceTracker._session_meta` grows unbounded

### Problem

`WorkspaceTracker._session_meta` (`hermes_cli/tui/workspace_tracker.py:108`)
is a `dict[str, _SessionMeta]` keyed by path. `record_write` (L137) and
`set_complexity` (L196) insert entries. Nothing evicts entries — in a long
session with many touched files (e.g. agent generating test files in `/tmp`),
the dict grows without bound. `clear_complexity_memo()` (called in
`lc_session_switch_cleanup`) clears the LRU cache but not `_session_meta`.

### Fix

Replace the plain `dict` with `collections.OrderedDict`; add
`_MAX_SESSION_META: int = 512` class constant. After each insertion in
`record_write` and `set_complexity`, pop the oldest entry when length exceeds
the cap:

```python
from collections import OrderedDict
_MAX_SESSION_META = 512

# in __init__:
self._session_meta: OrderedDict[str, _SessionMeta] = OrderedDict()

# after each self._session_meta[path] = meta:
if len(self._session_meta) > _MAX_SESSION_META:
    self._session_meta.popitem(last=False)
```

Both write sites are `workspace_tracker.py:137` (`record_write`) and
`workspace_tracker.py:196` (`set_complexity`).

### Tests (2)

- `test_session_meta_bounded` — create `WorkspaceTracker` stub; call
  `record_write` 1000 times with distinct paths; assert
  `len(tracker._session_meta) == 512`.
- `test_session_meta_lru_order` — insert paths A, B, C; assert A is evicted
  first when capacity exceeded (FIFO `popitem(last=False)`).

---

## H-SK-4 — dead `$spinner-shimmer-dim` TCSS duplicate declaration

### Problem

`hermes.tcss` declares both `$shimmer-dim: #555555;` (L124, canonical via
`COMPONENT_VAR_DEFAULTS` / TOK-11) and `$spinner-shimmer-dim: #555555;` (L129,
deprecated alias). The `$spinner-shimmer-dim` declaration is dead in CSS: a
grep of `hermes.tcss` for `$spinner-shimmer-dim` returns only its declaration
site — no CSS selector consumes it. Python reads it via
`_cvars.get("spinner-shimmer-dim")` in `spinner.py:105` as a fallback, but
`validate_skin_payload` already writes `shimmer-dim` from the alias (TOK-11
L208). Per `reference_single_level_css_var.md`, `$var: $other-var` silently
falls back to `#00d7ff`, so aliasing is unsafe. The canonical token is
`$shimmer-dim`; `$spinner-shimmer-dim` is a dead TCSS declaration that creates
confusion and shadow risk on future skin tweaks.

### Fix

Delete the `$spinner-shimmer-dim: #555555;` line from `hermes.tcss:129`. Do
**not** add any `$spinner-shimmer-dim` alias. Verify `spinner.py:105`'s
`_cvars.get("shimmer-dim") or _cvars.get("spinner-shimmer-dim", "#555555")`
still resolves via the canonical path (first branch).

### Tests (1)

- `test_tcss_shimmer_declarations_unique` — read `hermes.tcss`; assert exactly
  one line matching `r"^\$.*shimmer-dim\s*:"` (the canonical `$shimmer-dim`
  declaration); assert `$spinner-shimmer-dim` does not appear as a declaration.

---

## MED-tier fixes (M-SK-1..11)

### M-SK-1 — `lc_session_switch_cleanup` calls `agent.interrupt()` without timeout

**File/line:** `hermes_cli/tui/services/sessions.py:640-645`

**Problem:** `lc_session_switch_cleanup` calls `app.cli.agent.interrupt()` on
the event loop. If the agent thread is blocked on a long subprocess,
`interrupt()` has no documented bound. No timer/timeout guards the hook fire,
potentially wedging session switch for seconds.

**Fix:** Wrap `agent.interrupt()` in a `threading.Timer` watchdog: start a
0.5s timer before calling interrupt; cancel it if interrupt returns promptly.
If the timer fires first, log a warning and proceed anyway (the new execvp
process will not inherit the agent thread):

```python
import threading as _threading
_fired = [False]
def _watchdog():
    _fired[0] = True
    _log.warning("lc_session_switch_cleanup: agent.interrupt() timed out; proceeding")
t = _threading.Timer(0.5, _watchdog)
t.start()
try:
    app.cli.agent.interrupt()
finally:
    t.cancel()
```

**Tests (1):**
- `test_session_switch_interrupt_timeout` — mock `agent.interrupt` to block
  on `threading.Event().wait()`; call `lc_session_switch_cleanup`; assert it
  returns within 1.0 s without raising.

---

### M-SK-2 — `CommandsService._revert_timers` race undocumented

**File/line:** `hermes_cli/tui/services/commands.py:53-60,546-559`

**Problem:** `teardown()` (L53) iterates `_revert_timers` and calls `.stop()`,
then reassigns `self._revert_timers = []`. A timer callback that fires during
teardown calls `.remove(...)` on a list that teardown is iterating, potentially
yielding `ValueError`. The existing code avoids this via the `_unmounting`
guard at L546, but the race is undocumented and the guard relies on
`app._unmounting` being set before teardown fires.

**Fix:** Add a one-line comment in `teardown()` explaining why the race is
benign:

```python
def teardown(self) -> None:
    # Callbacks guard with `if getattr(app, "_unmounting", False): return` at
    # L546 so they won't call .remove() after teardown begins; safe to iterate.
    for _t in self._revert_timers:
        ...
```

**Tests (1):**
- `test_revert_timers_teardown_no_exception` — schedule 2 mock timers;
  call `teardown()`; assert no exception and `_revert_timers == []`.

---

### M-SK-3 — `MotionService.set_reduced_motion` missing thread-marshal guard

**File/line:** `hermes_cli/tui/services/motion.py:80`

**Problem:** `set_reduced_motion` writes `self._reduced_motion` and calls
`app.add_class`/`app.post_message` without a thread-marshal guard. The
`register`/`unregister` methods (L120, L129) raise `RuntimeError` if called
off-loop; `set_reduced_motion` is inconsistent.

**Fix:** Add a thread check at the top of `set_reduced_motion`:

```python
import threading as _threading
if _threading.current_thread() is not _threading.main_thread():
    raise RuntimeError(
        "MotionService.set_reduced_motion must be called from the event loop thread"
    )
```

**Tests (1):**
- `test_set_reduced_motion_raises_off_loop` — call `set_reduced_motion(True)`
  from a `threading.Thread`; assert `RuntimeError` is raised.

---

### M-SK-4 — `ThemeService.__init__` double-registers animation skin consumers

**File/line:** `hermes_cli/tui/services/theme.py:168-169`,
`hermes_cli/tui/animation.py:161`

**Problem:** `ThemeService.__init__` calls
`_animation._register_animation_skin_consumers()` unconditionally. Tests that
instantiate `ThemeService` multiple times leak duplicate registrations into
the module-level `_skin_consumers` list.

**Fix:** Add a module-level flag to `animation.py`:

```python
_animation_consumers_registered: bool = False

def _register_animation_skin_consumers() -> None:
    global _animation_consumers_registered
    if _animation_consumers_registered:
        return
    _animation_consumers_registered = True
    # ... existing registrations ...
```

**Tests (1):**
- `test_animation_consumers_registered_idempotent` — call
  `_register_animation_skin_consumers()` twice; record `len(_skin_consumers)`
  after each call; assert count unchanged on second call.

---

### M-SK-5 — `theme_manager._watch_loop` double-read is undocumented

**File/line:** `hermes_cli/tui/theme_manager.py:889-925`

**Problem:** `_watch_loop` reads `self._source_path` under `_source_lock`
(L897-898), then performs `_is_changed(path)` and `load_skin_full(path)`
without re-locking. A concurrent `_swap_source` rebind would create a stale
read. `_apply_hot_reload_payload` mitigates via epoch check (L935-941); `OSError`
from deleted/renamed files is caught at L904. The double-read is safe but
undocumented.

**Fix:** Add a comment at `theme_manager.py:909` explaining the safety
contract:

```python
# Double-read is safe: _apply_hot_reload_payload skips payloads whose
# path != current _source_path (epoch check at L935). Mid-file reads
# produce SkinError (caught at L912) since writers use atomic replace.
```

**Tests (0):** Already covered by `_apply_hot_reload_payload` epoch check
tests. No new test required.

---

### M-SK-6 — `refresh_skin_consumers` does not prune persistently failing callbacks

**File/line:** `hermes_cli/tui/services/theme.py:134-141`

**Problem:** A consumer that consistently raises logs `_log.warning(...)` on
every skin swap without eviction, flooding the log in dev hot-reload sessions.

**Fix:** Remove the failing entry from `_skin_consumers` after a warning. A
one-shot removal is simpler and sufficient (the callback is probably a stale
closure):

```python
with _skin_consumers_lock:
    snapshot = list(_skin_consumers)
for entry in snapshot:
    cb = entry() if isinstance(entry, weakref.WeakMethod) else entry
    if cb is None:
        continue
    try:
        cb()
    except Exception:
        logger.warning("skin consumer %r failed; removing from registry", cb, exc_info=True)
        with _skin_consumers_lock:
            try:
                _skin_consumers.remove(entry)
            except ValueError:
                pass  # already removed by concurrent prune
```

**Tests (1):**
- `test_skin_consumer_pruned_on_failure` — register a callback that raises;
  call `refresh_skin_consumers()` twice; assert the callback is called only
  once (pruned after first failure) and `_skin_consumers` does not contain it
  after second call.

---

### M-SK-7 — `_Registration.name` participates in sort order unintentionally

**File/line:** `hermes_cli/tui/services/lifecycle_hooks.py:48-54`

**Problem:** `_Registration` is `@dataclass(order=True)`. Only `priority` and
`reg_order` should determine sort order; since `reg_order` is a monotonic
counter, ties are impossible — but `name` still participates in comparison
if priority ties with a different `reg_order` (impossible in practice but
accidental). The intent is insertion-order semantics on ties.

**Fix:** Mark `name` as `field(compare=False)`:

```python
@dataclass(order=True)
class _Registration:
    priority: int
    reg_order: int
    name: str = field(compare=False)
    _cb_ref: Any = field(compare=False)
    _owner_id: int | None = field(compare=False)
```

**Tests (1):**
- `test_registration_sort_insertion_order` — register two callbacks with the
  same priority but different names; assert they appear in registration
  (insertion) order after sort.

---

### M-SK-8 — `PromptToolkitClipboardService` executor lifecycle undocumented

**File/line:** `hermes_cli/tui/services/clipboard.py:174`

**Problem:** `PromptToolkitClipboardService` inherits `_probe_executor` from
`ClipboardService.__init__` (L47). If the prompt_toolkit shell exits without
calling `.close()` or `.teardown()`, the executor lives until interpreter
exit. This is benign (daemon threads in Python 3.9+) but undocumented.

**Fix:** Add a docstring to `PromptToolkitClipboardService.__init__` (or class
body) documenting that callers are responsible for calling `.close()` /
`.teardown()`:

```python
class PromptToolkitClipboardService(ClipboardService):
    """ClipboardService for prompt_toolkit event loops.

    Lifecycle: caller must call .close() or .teardown() before process
    exit to cleanly shut down _probe_executor. In practice, daemon threads
    exit with the interpreter, but explicit shutdown avoids atexit delays.
    """
```

**Tests (0):** Documentation-only fix; no new test required.

---

### M-SK-9 — `services/__init__.py` missing exports

**File/line:** `hermes_cli/tui/services/__init__.py:1-21`

**Problem:** `ClipboardService`, `TextualClipboardService`, and `FeedbackService`
are not imported in `__init__.py` at all, and are absent from `__all__`. Callers
must import directly from `.clipboard` and `.feedback` respectively. The
asymmetry is drift — other services (SpinnerService, ToolRenderingService, etc.)
are exported from `__init__`.

**Fix:** Add the missing imports and `__all__` entries:

```python
from .clipboard import ClipboardService, TextualClipboardService
from .feedback import FeedbackService

__all__ = [
    ...,
    "ClipboardService", "TextualClipboardService", "FeedbackService",
]
```

Verify no circular import with `python3 -c "from hermes_cli.tui.services import TextualClipboardService"`.

**Tests (1):**
- `test_services_init_exports` — `from hermes_cli.tui.services import
  TextualClipboardService, FeedbackService, ClipboardService` succeeds without
  ImportError.

---

### M-SK-10 — `WatchersService.on_compact` chevron `except Exception` too broad

**File/line:** `hermes_cli/tui/services/watchers.py:314-318`

**Problem:** The chevron update at L315-318 uses
`except Exception: pass` (justified as `intentional_fire_and_forget`).
However `chev.update()` raising beyond a mount-race scenario (e.g. during
TCSS reflow) leaves the chevron stuck in the wrong phase indefinitely — no
subsequent compact toggle re-triggers this path in the current session.

**Fix:** Narrow the `except` to `NoMatches` (the only expected transient
failure mode — widget not yet mounted). Let other exceptions propagate:

```python
try:
    chev = self.app.query_one("#input-chevron", Static)
    chev.update("❯" if value else "❯ ")  # il-glyph-exempt: pre-DSR literal
except NoMatches:  # il-ex-1-exempt: widget not mounted yet; next compact fire will retry
    pass
```

Update the `il-ex-1-exempt` comment accordingly. The same narrowing applies to
the `ToolPanel.set_class` block (L322-325) and `sync_compact_visibility` call
(L328-330) — narrow both to `NoMatches`.

**Tests (1):**
- `test_on_compact_narrow_except` — patch `query_one` to raise `ValueError`;
  assert `ValueError` propagates (not swallowed).

---

### M-SK-11 — `ContextMenuService.paste_into_input` race on rapid double-paste

**File/line:** `hermes_cli/tui/services/context_menu.py:352-388`

**Problem:** `paste_into_input` uses `self._paste_done: bool` as a sentinel
(L51, L360). Two rapid paste invocations share the same flag — the second
paste's `_show_checking` timer may fire after the first paste already set
`_paste_done = True`, skipping the "checking…" flash but still proceeding to
paste twice.

**Fix:** Replace the bool flag with a generation counter:

```python
self._paste_gen: int = 0  # in __init__

def paste_into_input(self) -> None:
    self._paste_gen += 1
    gen = self._paste_gen
    def _show_checking():
        if self._paste_gen == gen:
            # show checking hint only if this invocation is still current
            ...
```

**Tests (1):**
- `test_paste_rapid_double_no_duplicate_hint` — call `paste_into_input` twice
  in rapid succession; assert "checking…" hint fires at most once (second call's
  timer is superseded by first completion).

---

## LOW-tier fixes (L-SK-1..9)

### L-SK-1 — `plan_types.py` dead `auto` import and Python <3.11 `StrEnum` fallback

**File/line:** `hermes_cli/tui/plan_types.py:13,17-23`

**Problem:** `from enum import auto` (L13) is imported but unused. The
`try: from enum import StrEnum / except ImportError` block (L17-22) is a
Python <3.11 fallback; the project requires 3.12+. Dead code.

**Fix:** Remove `from enum import auto` (L13). Replace the `try/except` block
with a direct `from enum import StrEnum`.

**Tests (1):**
- `test_plan_types_no_dead_import` — `import ast; ast.parse(open("plan_types.py").read())`
  and assert `auto` does not appear in the AST names.

---

### L-SK-2 — `_thread_utils.py` swallows `RuntimeError` without distinguishing shutdown vs wrong-loop

**File/line:** `hermes_cli/tui/services/_thread_utils.py:31-37`

**Problem:** The `except RuntimeError` swallow at L31-37 is logged at DEBUG
only. Textual raises `RuntimeError` both for shutdown ("App is not running")
and "no active App" (unit-test stub). The latter hides real bugs silently.

**Fix:** Inspect `str(exc)` and route to `_log.warning` if the message does
not contain known shutdown substrings:

```python
except RuntimeError as exc:
    msg = str(exc)
    if any(s in msg for s in ("is not running", "has no active app")):
        _log.debug("safe_call_from_thread: app shut down; dropping call", exc_info=True)
    else:
        _log.warning("safe_call_from_thread: unexpected RuntimeError; dropping call", exc_info=True)
```

**Tests (1):**
- `test_safe_call_from_thread_unknown_runtime_error_warns` — patch
  `call_from_thread` to raise `RuntimeError("unexpected problem")`; assert
  `_log.warning` is called (not `_log.debug`).

---

### L-SK-3 — `ThemeService._refresh_branding` writes `app._spinner_idx` directly

**File/line:** `hermes_cli/tui/services/theme.py:351-352`

**Problem:** `app._spinner_idx = 0` (L351) writes a `SpinnerService`-owned
attribute from inside `ThemeService`. If `SpinnerService` moves the index off
`app`, this write silently no-ops.

**Fix:** Add `SpinnerService.reset_frame_index()` and call it:

```python
# in SpinnerService:
def reset_frame_index(self) -> None:
    self.app._spinner_idx = 0  # single owner

# in ThemeService._refresh_branding:
svc = getattr(self.app, "_svc_spinner", None)
if svc is not None:
    svc.reset_frame_index()
```

**Tests (1):**
- `test_theme_refresh_branding_resets_via_service` — construct stubs; assert
  `SpinnerService.reset_frame_index` is called (not `app._spinner_idx` directly).

---

### L-SK-4 — `hermes.tcss:425` dead `rev-search-accent` TODO

**File/line:** `hermes_cli/tui/hermes.tcss:425-426`

**Problem:** Comment `/* TODO(post-A-freeze): replace with rev-search-accent … */`
promises a token that is never defined in `COMPONENT_VAR_DEFAULTS`. The
selector uses a literal `white` keyword. Either define the token or remove
the TODO.

**Fix:** Remove the TODO comment (L425). The `border-left: wide white;` literal
is acceptable as-is until the token is formally added. No functional change.

**Tests (1):**
- `test_no_rev_search_accent_todo` — read `hermes.tcss`; assert `rev-search-accent`
  does not appear in a `TODO` comment (confirming removal).

---

### L-SK-5 — `workspace_tracker.py` late `lru_cache` import

**File/line:** `hermes_cli/tui/workspace_tracker.py:447`

**Problem:** `from functools import lru_cache as _lru_cache` is imported at
L447 inside the module body rather than at the top. `functools` is a stdlib
module with no circular-import risk; the late import is style-noise.

**Fix:** Move the import to the top of the file alongside other stdlib imports
(after `from pathlib import Path`).

**Tests (0):** Import-check only:
`python3 -c "from hermes_cli.tui.workspace_tracker import WorkspaceTracker; print('OK')"`.

---

### L-SK-6 — `types/skill_candidate.py` back-compat shim retirement

**File/line:** `hermes_cli/tui/types/skill_candidate.py:1-4`

**Problem:** `skill_candidate.py` is a 4-line shim re-exporting from
`hermes_cli.tui.types`. One test references it. The shim adds no value.

**Fix:** Update `test_skill_namespace_phase1.py:237` (and any other importer)
to import from `hermes_cli.tui.types` directly; delete
`hermes_cli/tui/types/skill_candidate.py`.

**Tests (1):**
- `test_skill_candidate_import_from_types` — `from hermes_cli.tui.types import
  SkillCandidate` succeeds; `from hermes_cli.tui.types.skill_candidate import
  SkillCandidate` raises `ImportError` (shim deleted).

---

### L-SK-7 — `_browse_types.py` back-compat shim: schedule retirement

**File/line:** `hermes_cli/tui/_browse_types.py:1`

**Problem:** Shim comment says "Retire when: 2026-06-01". Three tests reference
it. No code change needed yet — retirement is post-2026-06-01.

**Fix:** No code change. Add a `# RETIRE-2026-06-01` marker comment at top of
`_browse_types.py` so it is findable by grep. Track in memory.

**Tests (0):** No test change needed.

---

### L-SK-8 — `commands.py:245` `resolve_command` swallows broad `Exception`

**File/line:** `hermes_cli/tui/services/commands.py:242-246`

**Problem:** `except Exception: in_registry = False` (L245) swallows any
exception from `resolve_command(cmd_name)`, not just `ImportError`. A real
`AttributeError` or `TypeError` from a misconfigured command would silently
show "Unknown command" instead of propagating.

**Fix:** Narrow to `ImportError` only:

```python
try:
    from hermes_cli.commands import resolve_command as _resolve_command
    in_registry = _resolve_command(cmd_name) is not None
except ImportError:  # il-ex-1-exempt: hermes_cli.commands may not be installed; fallback to False
    in_registry = False
```

**Tests (1):**
- `test_resolve_command_non_import_error_propagates` — patch
  `resolve_command` to raise `AttributeError`; call `handle_tui_command("/foo")`
  with a command name not in registry; assert `AttributeError` propagates.

---

### L-SK-9 — `desktop_notify._last_fired` global leaks across test instances

**File/line:** `hermes_cli/tui/desktop_notify.py:43`

**Problem:** `_last_fired: dict[tuple[str, str], float]` is process-global.
Tests that instantiate two `HermesApp` instances in one process share the
dedup window, causing notification tests to silently suppress expected
notifications.

**Fix:** Add a `_reset_for_testing()` helper:

```python
def _reset_for_testing() -> None:
    """Clear the dedup cache for test isolation. Do not call in production."""
    _last_fired.clear()
```

**Tests (1):**
- `test_desktop_notify_reset_for_testing` — fire a notification; call
  `_reset_for_testing()`; fire same notification again; assert it fires
  twice total (dedup window cleared).

---

## Implementation order

1. H-SK-4 (TCSS dup) — single-line deletion, no dependencies.
2. H-SK-3 (cache bound) — pure `workspace_tracker.py` change.
3. H-SK-1 (outer try/except logger) — pure `watchers.py` change.
4. H-SK-2 (teardown) — references `stop_hot_reload`; no other H-SK dependency.
5. M-SK-4 (animation idempotent guard) — `animation.py` module-level flag.
6. M-SK-7 (`_Registration.name` compare=False) — `lifecycle_hooks.py`.
7. M-SK-9 (services exports) — `services/__init__.py`; do circular-import
   check before adding `FeedbackService`.
8. M-SK-6 (skin consumer prune) — must not break M-STA-2 WeakMethod prune;
   review interaction.
9. Remaining MEDs and LOWs in any order.

---

## Test file layout

```python
# tests/tui/test_aud3_sk_fixes.py

class TestHSkWorkspaceFlash:   # 2 tests  (H-SK-1)
class TestHSkThemeTeardown:    # 2 tests  (H-SK-2)
class TestHSkSessionMetaBound: # 2 tests  (H-SK-3)
class TestHSkTcssDedup:        # 1 test   (H-SK-4)
class TestMedSkSessionInterrupt:   # 1 test (M-SK-1)
class TestMedSkRevertTimers:       # 1 test (M-SK-2)
class TestMedSkMotionGuard:        # 1 test (M-SK-3)
class TestMedSkAnimationDedup:     # 1 test (M-SK-4)
class TestMedSkSkinConsumerPrune:  # 1 test (M-SK-6)
class TestMedSkRegistrationSort:   # 1 test (M-SK-7)
class TestMedSkServicesExports:    # 1 test (M-SK-9)
class TestMedSkOnCompact:          # 1 test (M-SK-10)
class TestMedSkPasteGen:           # 1 test (M-SK-11)
class TestLowSkPlanTypes:          # 1 test (L-SK-1)
class TestLowSkThreadUtils:        # 1 test (L-SK-2)
class TestLowSkSpinnerReset:       # 1 test (L-SK-3)
class TestLowSkRevSearchTodo:      # 1 test (L-SK-4)
class TestLowSkSkillCandidateShim: # 1 test (L-SK-6)
class TestLowSkResolveCommand:     # 1 test (L-SK-8)
class TestLowSkDesktopNotify:      # 1 test (L-SK-9)
# Total: 22 tests
# M-SK-5 (0 tests), M-SK-8 (0 tests), L-SK-5 (import-check only),
# L-SK-7 (no test needed)
```

All tests use `types.SimpleNamespace` / targeted mocks. No full app runs unless
the widget requires a mounted DOM.
