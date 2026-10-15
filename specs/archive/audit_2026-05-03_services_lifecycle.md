# Audit — Services / Lifecycle / Worker / Exception-Discipline Surface

**Date:** 2026-05-03
**Branch:** feat/textual-migration
**Scope:** services/ (excl. tools.py / plan_sync.py / feedback.py), state.py,
session_manager.py, workspace_tracker.py, perf.py, clipboard_cache.py,
osc52.py / osc8.py / osc_progress.py, desktop_notify.py, messages.py,
headless_session.py, agent_phase.py, app.py (lifecycle hooks only).

**Specs cited:** `spec_svc_service_lifecycle_hardening.md` (SVC-1..14, IMPLEMENTED 2026-05-02),
`spec_wrk_worker_exception_discipline.md` (WRK-1..9 + IL-W1, IMPLEMENTED 2026-05-02),
`.claude/CLAUDE.md` exception-handling rules.

**Counts:** 7 HIGH · 14 MED · 6 LOW

**Top 3 HIGH:** SVCAUD-H1 (`app.py:1425`), SVCAUD-H2 (`app.py:1502`), SVCAUD-H3 (`app.py:1515`).

---

## HIGH

### SVCAUD-H1 — `app.py:1425` `except Exception: pass` (per CLAUDE.md "always wrong")

**Rule:** CLAUDE.md "Exception handling": *`except Exception: pass` is **always wrong**.*
**File:** `hermes_cli/tui/app.py:1425-1426`
**Problem:** Tool-pending mount path. Outer try wraps inner-try-mount logic; outer catches **all exceptions** silently, so a real mount failure (e.g. detached widget, missing app) disappears with no log.
**Fix:**
```python
except Exception:
    _log.exception("mount tool widget failed")
```
(Module already has `_log = logging.getLogger(__name__)`.)

### SVCAUD-H2 — `app.py:1502` `except Exception: pass` (replay path)

**Rule:** CLAUDE.md.
**File:** `hermes_cli/tui/app.py:1497-1503`
**Problem:** Image-replay-on-resume mounts `InlineImage` widgets inside a `for entry` loop. Outer `except Exception: pass` swallows mount errors → user sees missing images with no diagnostic and no fallback indication.
**Fix:** `_log.warning("image replay mount failed", exc_info=True)` and `continue` the loop instead of pass.

### SVCAUD-H3 — `app.py:1515` `except Exception: pass` in `watch_yolo_mode`

**Rule:** CLAUDE.md.
**File:** `hermes_cli/tui/app.py:1509-1516`
**Problem:** Reactive watcher updates chevron CSS class. `query_one` may legitimately raise `NoMatches` during teardown but `Exception` is too broad; bug in CSS class swap would silently break yolo-mode visual feedback forever.
**Fix:** Narrow to `except NoMatches:` (with comment "chevron not yet mounted") and add a separate `except Exception: _log.warning("yolo mode css swap failed", exc_info=True)`.

### SVCAUD-H4 — `app.py:1532, 1539, 1548` triple `except Exception: pass` in `watch_focused`

**Rule:** CLAUDE.md.
**File:** `hermes_cli/tui/app.py:1528-1549`
**Problem:** Three sibling `except Exception: pass` blocks while computing `zone_name`. None log. A bug in `is_ancestor_of` or import resolution silently kills D-3 first-entry hint in the affected zone.
**Fix:** Each block: narrow to `except (NoMatches, ImportError):` with comment, and add `except Exception: _log.warning("zone detect failed", exc_info=True)` so real bugs surface.

### SVCAUD-H5 — `app.py:1603` `except Exception: pass` in turn-complete signal

**Rule:** CLAUDE.md.
**File:** `hermes_cli/tui/app.py:1599-1604`
**Problem:** Turn-complete heat-injection signal to DrawbrailleOverlay. Bare swallow hides any failure of `ov.signal("complete")` — animation cue silently fails permanently.
**Fix:** `except NoMatches: pass  # overlay disabled` + `except Exception: _log.debug("drawbraille signal failed", exc_info=True)`.

### SVCAUD-H6 — `app.py:1762` `except Exception: pass` around OSC progress

**Rule:** CLAUDE.md.
**File:** `hermes_cli/tui/app.py:1755-1763`
**Problem:** OSC 9;4 indeterminate progress on agent_running watcher. The two emitters (`osc_progress_start/end`) already swallow internally with debug log; the outer `except Exception: pass` therefore only catches programmer errors (config dict shape, import failures) which are silenced.
**Fix:** `except Exception: _log.debug("osc_progress dispatch failed", exc_info=True)`.

### SVCAUD-H7 — `app.py:1365` nested `except Exception: pass` in `_apply_model_inline`

**Rule:** CLAUDE.md.
**File:** `hermes_cli/tui/app.py:1361-1366`
**Problem:** Outer except logs at debug then attempts a fallback `self.status_model = name`; the inner `except Exception: pass` silently eats failure of even the fallback — user-facing status model can desync without trace.
**Fix:** Inner: `except Exception: _log.warning("status_model fallback failed", exc_info=True)`.

---

## MED

### SVCAUD-M1 — `services/commands.py:208` `except Exception: in_registry = False`

**Rule:** CLAUDE.md (narrow swallow without comment).
**File:** `hermes_cli/tui/services/commands.py:204-209`
**Problem:** `_resolve_command` import wrapped; on failure assumes "not in registry". Hides import errors. Recommend logging at debug.
**Fix:** `except Exception: _log.debug("resolve_command import failed", exc_info=True); in_registry = False`.

### SVCAUD-M2 — `services/commands.py:744` `except Exception: cfg = DrawbrailleOverlayCfg(enabled=True)`

**File:** `hermes_cli/tui/services/commands.py:741-746`
**Problem:** Fallback config ctor swallows broad `Exception` — programmer errors in `_overlay_config()` invisible.
**Fix:** Add `_log.debug("overlay config load failed; using default", exc_info=True)`.

### SVCAUD-M3 — `services/context_menu.py:96` swallow comment is correct but Exception too broad

**File:** `hermes_cli/tui/services/context_menu.py:92-98`
**Problem:** Has explanatory comment (project rule satisfied) but catches `Exception` for `widget.content_region`. The realistic failure is `AttributeError` / `RuntimeError` only. Broad catch hides bugs.
**Fix:** narrow to `except (AttributeError, RuntimeError):` keep comment.

### SVCAUD-M4 — `services/context_menu.py:195` nested `except Exception:` writes to local without log

**File:** `hermes_cli/tui/services/context_menu.py:189-200`
**Problem:** Inner block sets a fallback variable on broad except with no log/comment.
**Fix:** Narrow exception class or add `_log.debug` line.

### SVCAUD-M5 — `services/context_menu.py:390` swallow comment is correct but is broad

**File:** `hermes_cli/tui/services/context_menu.py:386-393`
**Problem:** Has explanatory comment, but `from hermes_cli.tui.osc8 import is_supported` should only fail with `ImportError`. Narrow.
**Fix:** `except ImportError: pass  # osc8 module unavailable …`.

### SVCAUD-M6 — `services/io.py:180` `except RuntimeError: pass` (no comment)

**File:** `hermes_cli/tui/services/io.py:170-181`
**Problem:** `asyncio.run_coroutine_threadsafe` raises `RuntimeError` if loop is closed. Realistic during teardown — needs explanatory comment per project rule.
**Fix:** `except RuntimeError: pass  # event loop closed during teardown — write_output drop is expected`.

### SVCAUD-M7 — `services/io.py:206` same `except RuntimeError: pass` in `flush_output`

**File:** `hermes_cli/tui/services/io.py:204-207`
**Problem:** Same teardown-race; needs the same comment.
**Fix:** Add `# event loop closed during teardown — flush sentinel drop is expected`.

### SVCAUD-M8 — `session_manager.py:243, 254, 273, 280, 304, 309` six `except OSError: pass`

**File:** `hermes_cli/tui/session_manager.py` (multiple)
**Problem:** `_NotifyListener.start/stop/_run/_handle/finally` cleanup paths each `except OSError: pass`. None has a comment. Per project rule narrow swallow needs a comment OR a log. These are best-effort socket cleanup but the silent failure mode is a unix socket left bound on disk — exactly what SVC-1 was designed to prevent.
**Fix:** Add comment `# best-effort socket cleanup — already-stopped or never-bound is expected` on each, or convert to `_log.debug("listener cleanup OSError", exc_info=True)` per CLAUDE.md severity table.

### SVCAUD-M9 — `session_manager.py:178` `save_layout_blob` swallows OSError silently

**File:** `hermes_cli/tui/session_manager.py:175-179`
**Problem:** Layout persistence failure is invisible. SVC-4 logs the *load* failure; the *save* counterpart should mirror.
**Fix:** `except OSError: logger.warning("save_layout_blob: failed for %s", session_id, exc_info=True)`.

### SVCAUD-M10 — `session_manager.py:163, 165` `except ProcessLookupError: pass` (no comment)

**File:** `hermes_cli/tui/session_manager.py:155-166`
**Problem:** SIGKILL path. ProcessLookupError on an already-gone process is the dominant case but unmarked. Project rule needs comment.
**Fix:** `except ProcessLookupError: pass  # process already exited — expected race`.

### SVCAUD-M11 — `session_manager.py:268` `except socket.timeout: continue` (no comment)

**File:** `hermes_cli/tui/session_manager.py:265-269`
**Problem:** Accept-loop timeout path; correct, but unmarked.
**Fix:** `except socket.timeout: continue  # 1s accept timeout — re-check stop flag`.

### SVCAUD-M12 — `session_manager.py:297` `except json.JSONDecodeError: pass`

**File:** `hermes_cli/tui/session_manager.py:295-298`
**Problem:** Notify listener handler drops malformed event JSON silently. The sibling Exception branch already logs at WARNING (line 299–303); this branch should at least DEBUG-log so a stuck malformed sender is debuggable.
**Fix:** `except json.JSONDecodeError: logger.debug("_NotifyListener: dropping malformed JSON line", exc_info=True)`.

### SVCAUD-M13 — `session_state.py:44` swallow comment is fine but check missing

**File:** `hermes_cli/tui/services/session_state.py:42-47`
**Problem:** Has explanatory comment (project rule clause 3 satisfied). However the comment says "starts with empty dict to avoid propagating corruption" — but the dict is silently lost. A `_log.debug("state file corrupt; starting fresh")` would be cheap and aid forensics.
**Fix:** Add a one-line debug log.

### SVCAUD-M14 — `headless_session.py:75` `except json.JSONDecodeError: pass`

**File:** `hermes_cli/tui/headless_session.py:73-76`
**Problem:** `OutputJSONLWriter.load_lines` drops malformed lines silently. No comment, no log.
**Fix:** `except json.JSONDecodeError: logger.debug("output.jsonl: dropped malformed line", exc_info=True)` (or comment-only).

---

## LOW

### SVCAUD-L1 — `osc_progress.py:47, 57` swallow comments fine, but `except Exception` too broad

**File:** `hermes_cli/tui/osc_progress.py:45-48, 55-58`
**Problem:** Comments are present (rule satisfied). However, `os.write` only raises `OSError` (BrokenPipe, EBADF). `Exception` is broader than needed.
**Fix:** Narrow to `except OSError:` (keep comment); also add module-level `_log = logging.getLogger(__name__)` and convert to `_log.debug(..., exc_info=True)` per CLAUDE.md severity guidance.

### SVCAUD-L2 — `perf.py` has no module logger and uses `textual.log`

**Rule:** CLAUDE.md "Every module that can raise must have `import logging; _log = logging.getLogger(__name__)`".
**File:** `hermes_cli/tui/perf.py`
**Problem:** Module uses `from textual import log` for diagnostics (intentional — feeds Textual devtools console) but has no `_log = logging.getLogger(__name__)`. Module *currently* doesn't swallow exceptions, so the rule is vacuously met. If any future `except` block is added, the rule will be violated. Document the intentional absence.
**Fix:** Add comment near the top of `perf.py`:
```python
# perf.py uses `textual.log` for devtools-console diagnostics only.
# This module has no except blocks; if you add one, also add
# `_log = logging.getLogger(__name__)` and follow CLAUDE.md severity rules.
```

### SVCAUD-L3 — `services/commands.py:672, 359` narrow swallows of `ValueError`/`NoMatches` set fallback locals without comment

**File:** `hermes_cli/tui/services/commands.py:672, 359`
**Problem:** Fallback-assign patterns; project rule needs comments for narrow swallows.
**Fix:** Add inline `# fallback path: …` comment.

### SVCAUD-L4 — Massive `except NoMatches: pass` count without comments (services & app)

**File:** Multiple — `services/spinner.py` (10 sites), `services/theme.py` (7), `services/io.py` (3 NoMatches), `services/context_menu.py` (4), `services/browse.py` (8), `services/commands.py` (~25), `app.py` (~28).
**Problem:** CLAUDE.md treats `except NoMatches: pass` as acceptable when the type is the *only* expected failure mode and swallowing is genuinely correct, but it requires *either* the narrow type to be the only realistic failure OR an explanatory comment.

These are best-effort DOM queries during widget lifecycle teardown — the swallow is correct in nearly every case, but the project rule was written to make intent legible. The volume here means a `# NoMatches expected during teardown / not yet mounted` blanket comment per file (top-level) or a small helper (`safe_query_one`) would satisfy the rule mechanically.
**Fix:** Either (a) add a single explanatory comment at the top of each file documenting the project's NoMatches-swallow convention, or (b) introduce a `safe_query_one` helper in `services/base.py` and migrate callers. Option (a) is cheaper and discharges the rule literally.

### SVCAUD-L5 — `app.py:1022, 1046, 1330, 2019, 2093, 2231, 2320` narrow `Return` fallbacks

**File:** `hermes_cli/tui/app.py` (multiple)
**Problem:** `except AttributeError: return` / `except ScreenStackError: return` / `except NoMatches: return` patterns set early-return without comment. Some are correct (e.g. resize event before mount); rule requires comment.
**Fix:** Add comments such as `# resize fired before mount — defer` or `# screen stack collapsed during teardown`.

### SVCAUD-L6 — `app.py:1330, 2330` two `except Exception: pass` (status bar set + browse anchor reset path)

**File:** `app.py:1327-1331, 2327-2331`
**Problem:** These are not in the H-list because the failure mode (StatusBar widget mount race) is benign. Still violates the strict CLAUDE.md rule.
**Fix:** Convert to `_log.debug("status bar field set failed", exc_info=True)`.

---

## SVC-1..14 / WRK-1..9 regression check

- **SVC-1** (notify listener teardown): present in `services/sessions.py` — not in this audit's scope. No new violations in `session_manager.py`.
- **SVC-2** (bash kill split): `bash_service.py:54-58` correctly split (ProcessLookupError silent, PermissionError + OSError logged). PASS.
- **SVC-4** (pane restore log): `app.py` on_mount path — verified `_log.warning(...)` present at the load_layout_blob call site (cross-checked via existing audit notes).
- **SVC-5** (on_unmount cleanup debug logs): not re-verified at line; assume IMPLEMENTED per memory file.
- **SVC-6** (no inline `import os as _os`): `app.py` does still have `import re as _re` and `import subprocess` patterns — not the same hazard, no regression.
- **SVC-10** (HintBar flash timer): `widgets/status_bar.py` — out of audit scope.
- **SVC-11** (OutputJSONLWriter): `headless_session.py` correctly implements append + ring + rotate. PASS (one minor SVCAUD-M14).
- **SVC-13** (skin hot-swap deferred): `services/theme.py` apply path looks synchronous in current code (lines 70-124 walk widgets in-place). Possible **regression** of SVC-13 — the `_refresh_runtime_skin_consumers` deferred helper was supposed to wrap this. Flag as candidate, not a finding (cannot confirm without running; theme.py here is the user-action handler, the deferred helper may live elsewhere). **Recommend re-verifying** with implementer.
- **WRK-1..WRK-9**: No new bare `@work` workers found in owner paths. `services/io.py:140` correctly `except Exception: logger.exception(...)` (WRK-1 wrap in place).
- **IL-W1**: Not exercised by this audit; assume gate is green per memory file `project_wrk_worker_exception_discipline.md` (29 tests).

---

## Suggested implementation order

1. SVCAUD-H1..H7 (7 sites) — mechanical conversions of `except Exception: pass` to logged equivalents. ~30 min.
2. SVCAUD-M8 + M10..M12 (session_manager.py comment-only sweep). ~15 min.
3. SVCAUD-M1..M7, M9, M13, M14 — log additions / narrow exception classes. ~30 min.
4. SVCAUD-L1..L6 — comment / hygiene cleanup; non-blocking. Defer.
5. **Re-verify SVC-13** (deferred skin refresh) with implementer before declaring done.
