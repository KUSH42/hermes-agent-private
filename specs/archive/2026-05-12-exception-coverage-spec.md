# Exception coverage — module loggers + ILEX-3 worker gate spec

**Status:** IMPLEMENTED (2026-05-13)
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** EXC-H1, EXC-H2, EXC-H3, EXC-H4, EXC-M1
**Test file:** `tests/tui/test_exception_coverage_round2.py`
**Estimated tests:** 18

---

## Summary

Four high-traffic modules in `hermes_cli/tui/` lack module-level loggers despite containing many `except` blocks: `services/watchers.py`, `services/sessions.py`, `build_skin_vars.py`, `overlays/interrupt.py`. One user-facing "see log for details" message in `watchers.py:294` is unbacked by any log call. Additionally, 8 `@work(thread=True)` workers in `services/sessions.py` lack top-level try/except AND lack the `il-w1` exempt marker (one worker, `resume_session`, already has a top-level try/except). Adds module loggers, escalates broad-swallow blocks to `_log.warning(..., exc_info=True)` where partial-failure-with-divergence is the real cost, and introduces an ILEX-3 AST gate that flags worker bodies missing both try-wrapper and `il-w1` tag.

---

## EXC-H1 — watchers.py: "see log" promise empty

### Problem

`hermes_cli/tui/services/watchers.py`:
- No `_log = logging.getLogger(__name__)` anywhere.
- L294 user-facing: `_flash_hint("file drop failed — see log for details", 2.0)` — preceding `except Exception:` is tagged `il-ex-1-exempt` but never logs, so the promise is empty.
- All 28 other except handlers already carry `il-ex-1-exempt` tags; none can log.

### Fix

1. Add at module top: `import logging; _log = logging.getLogger(__name__)`.
2. At L291-294, change:
   ```python
   except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
       self.app._flash_hint("file drop failed — see log for details", 2.0)
   ```
   to:
   ```python
   except Exception:
       _log.exception("handle_file_drop_inner failed")
       self.app._flash_hint("file drop failed — see log for details", 2.0)
   ```
   (Remove the `il-ex-1-exempt` tag since the block now logs.)
3. All other swallows are already tagged `il-ex-1-exempt`; no further promotion needed.

### Tests (3)

- `test_watchers_has_module_logger` — `import hermes_cli.tui.services.watchers as m; assert m._log is logging.getLogger("hermes_cli.tui.services.watchers")`.
- `test_file_drop_failure_logs_exception` — patch `handle_file_drop_inner` to raise; assert `_log.exception` called with "handle_file_drop_inner failed".
- `test_flash_hint_see_log_promise_is_truthful` — sweep `services/watchers.py` for `"see log"` string literals; for each occurrence, assert there is a `_log.exception/.warning(..., exc_info=True)` call in the enclosing function body.

---

## EXC-H2 — sessions.py: zero logger, 8 unhardened workers

### Problem

`hermes_cli/tui/services/sessions.py`:
- No module-level `_log`.
- 8 `@work(thread=True)` workers: `create_new_session`, `kill_session_prompt`, `do_kill_session`, `open_merge_overlay`, `run_merge`, `reopen_orphan_session`, `delete_orphan_session`, `resume_session`.
- 7 of 8 have no top-level try/except and no `il-w1` exempt comment. `resume_session` has a top-level try/except (L451-468) but L450 (`cli = self.app.cli`) precedes it, so the first non-docstring statement is NOT `ast.Try` — it will fail the ILEX-3 gate. Add `# il-w1: cli bind precedes try; exception coverage complete` to `resume_session` rather than restructuring it.
- 27 broad `except Exception: pass` tagged `il-ex-1-exempt`; some are partial-failure-with-divergence (e.g. L270: `git worktree add` succeeded, `index.add_session` failed → state diverges silently).

### Fix

1. Add `import logging; _log = logging.getLogger(__name__)` at top.
2. Wrap the 7 unhardened `@work(thread=True)` bodies in a top-level try/except matching `app.py:1028`:
   ```python
   @work(thread=True)
   def create_new_session(self):
       try:
           # existing body
       except Exception:
           _log.exception("create_new_session worker crashed")
   ```
3. For `resume_session`: add `# il-w1: cli bind precedes try; exception coverage complete` as a comment in the function body (do NOT restructure — `cli = self.app.cli` before the try is intentional for readability).
4. Promote the three partial-failure-with-divergence swallows — `except Exception` at L270 (after `index.add_session`), L394 (after `kill_session` + worktree remove + `index.remove_session` in `run_merge`), L443 (after `index.remove_session` in `delete_orphan_session`) — from exempt-pass to `_log.warning("session state may have diverged: ...", exc_info=True)`. (L459 in `resume_session` guards a read — `db.get_session` — not a state mutation; leave it tagged `il-ex-1-exempt`.)
5. Leave non-divergence swallows (e.g. UI tear-down best-effort cleanups) as-is with `il-ex-1-exempt`.

### Tests (5)

- `test_sessions_module_has_logger`.
- `test_all_sessions_workers_have_try_wrapper` — AST sweep: for every `@work(thread=True)` function in `services/sessions.py`, first non-docstring body statement is `ast.Try` OR the function body contains an `# il-w1:` comment.
- `test_create_new_session_logs_exception_on_crash` — patch internal helper to raise; assert `_log.exception` called.
- `test_session_state_divergence_swallow_promoted_to_warning` — patch `index.add_session` to raise (exercises L270 divergence path); assert `_log.warning` called with `exc_info=True`.
- `test_eight_workers_present_and_hardened` — explicit count: 8 workers in the module, 8 try-wrappers.

---

## EXC-H3 — build_skin_vars.py: no logger

### Problem

7 `except` blocks; no `_log`. Skin-build failures invisible.

### Fix

Add `import logging; _log = logging.getLogger(__name__)`. All 7 existing `except` blocks are already either narrow-typed (`AssertionError`, `OSError`, `ImportError`, `_SE`) or carry `il-ex-1-exempt` tags — no promotion needed. The only change is adding the module logger.

### Tests (2)

- `test_build_skin_vars_has_logger`.
- `test_all_excepts_in_build_skin_vars_either_log_or_exempt` — AST sweep.

---

## EXC-H4 — interrupt.py: inline getLogger anti-pattern

### Problem

`hermes_cli/tui/overlays/interrupt.py`:
- L283: `logging.getLogger(__name__).warning(...)` (inline).
- 37 except blocks total; all already carry `il-ex-1-exempt` tags. L286 and L360 swallow bare `pass`; L263, L275, L299, L321 use `self._activate(...)` as fallback; L372 nests a further try/except. None need promotion — the only change is hoisting the logger.


### Fix

Hoist to module top:
```python
import logging
_log = logging.getLogger(__name__)
```

Replace the inline L283 call (`logging.getLogger(__name__).warning(...)`) with `_log.warning(...)`. Leave all `il-ex-1-exempt` swallows as-is.

### Tests (2)

- `test_interrupt_has_module_level_logger`.
- `test_no_inline_getLogger_in_interrupt_module` — grep for `logging.getLogger\(__name__\)` outside the module-top binding.

---

## EXC-M1 — ILEX-3 worker gate

### Problem

No invariant enforces TAUD-1's "worker bodies wrap top-level logic in try/except". H2 + M1 only surfaced via this audit.

### Fix

Add `tests/tui/test_invariants.py::TestILEX3Gate`:
```python
class TestILEX3Gate:
    """ILEX-3: @work(thread=True) bodies must have top-level Try OR il-w1 exempt tag."""
    def test_all_thread_workers_compliant(self):
        offenders = _ast_walk_workers()
        assert offenders == [], f"ILEX-3 violations: {offenders}"
```

`_ast_walk_workers(root=None)` walks all `*.py` files under `root` (defaults to `Path(__file__).parents[2] / "hermes_cli"`). For every function decorated with `@work` having a `thread=True` keyword argument, it checks whether:
1. First non-docstring statement is `ast.Try`, OR
2. The function's source lines contain a `# il-w1:` comment.

If neither, emit `(str(file), lineno, func_name)`.

### Tests (6)

- `test_ilex3_passes_on_empty_codebase` — sanity.
- `test_ilex3_flags_worker_missing_try` — fixture: a fake worker without try; ILEX-3 flags it.
- `test_ilex3_accepts_il_w1_tagged_worker` — fixture with `# il-w1: reason`; not flagged.
- `test_ilex3_accepts_top_level_try` — fixture with `try:` first; not flagged.
- `test_ilex3_runs_against_real_codebase_and_passes_after_h2_fix` — depends on H2 implementation.
- `test_ilex3_detects_async_worker_distinct` — `@work(thread=True)` vs `@work()` async — only thread-mode is gated.

---

## Implementation order

1. EXC-H1 — quickest win, smallest change.
2. EXC-H3, EXC-H4 — independent, parallel.
3. EXC-H2 — largest diff, do after H1 to settle the pattern.
4. EXC-M1 — ILEX-3 gate added LAST so it lands green.

---

## Test file layout

```python
# tests/tui/test_exception_coverage_round2.py

class TestWatchersLogger: ...           # 3 tests
class TestSessionsWorkers: ...          # 5 tests
class TestBuildSkinVarsLogger: ...      # 2 tests
class TestInterruptLogger: ...          # 2 tests
# Total: 12 tests
```

```python
# tests/tui/test_invariants.py  (appended after TestILEX1)

class TestILEX3Gate: ...                # 6 tests
```

Grand total: 18 tests across both files.
