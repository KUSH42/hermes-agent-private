# TUI Mechanical Sweep A — Exception Logging Compliance

**Status:** IMPLEMENTED 2026-04-25
**Implemented:** fd47f51a8
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** Audit §2 (`docs/audit_tui_full_2026-04-25.md`)
**Test file:** `tests/tui/test_mech_sweep_exceptions.py`
**Estimated tests:** 27 (EXC-3 may produce fewer pinned regression tests if the
post-EXC-1 survivor list is smaller than 8; minimum 20)

**Module count anchor:** 21 modules in scope for EXC-1 (20 logger-less + 1
already-logger-having: `pane_manager.py`). Audit §2 cited "23 modules" but a
working-tree dedupe on 2026-04-25 produces 21; this spec uses the dedupe count.

---

## Summary

Bring 21 TUI modules into compliance with the project rule that every `except`
block must (a) re-raise, (b) log with `exc_info=True`, or (c) carry an explicit
comment explaining why swallowing is correct. The CLAUDE.md rule applies
strictly to `except Exception:` (and bare `except:`); narrow-type swallows
like `except NoMatches: pass` are explicitly allowed without comment when the
type is the only expected failure mode. This spec scopes its enforcement
accordingly — see EXC-1 for the lint definition.

20 of the 21 modules in scope lack any module-level logger; one
(`pane_manager.py`) already has a logger but still contains 4 silent
`except Exception` swallows. The audit listed 23 modules but de-duplication
against the working tree on 2026-04-25 yields 20 unique modules needing a new
logger plus `pane_manager.py` already-logger-having = 21 in scope. This spec:

1. Adds `_log = logging.getLogger(__name__)` to each of the 20 logger-less
   modules.
2. Replaces every silent `except Exception: pass` (or `except Exception:
   <fallback>` with no log call) with `_log.debug/warning/exception(...,
   exc_info=True)`. Sites that genuinely should keep `pass` get a same-line
   marker comment in EXC-3. Note the rewrite scope is broader than the lint
   detection scope: the AST lint (`test_no_silent_except_pass`) matches only
   the strict `body == [Pass]` form; fallback-with-no-log sites
   (e.g. `emoji_registry.py:81` `return None`, `session_widgets.py:71` `return`)
   are caught by the EXC-1 spot tests in `TestSpotLogging` rather than by
   the AST lint — the spot tests assert the `_log.<level>(...)` call is
   reached at runtime when the underlying op raises.
3. For the three `@work(thread=True)` workers identified in audit §2, adds a
   `_log.<level>(...)` call to the existing inner `except Exception:` while
   preserving the local-fallback assignment so downstream
   `call_from_thread`/UI updates still fire (see EXC-2 for the exact
   per-worker level and message).

Out of scope:

- ~241 narrow-type swallows (`except NoMatches: pass`, `except OSError: pass`,
  etc.). These are CLAUDE.md-compliant today.
- ~400 broad-Exception silent swallows in TUI files **outside** the 21
  modules listed below (e.g. `app.py`, `widgets/plan_panel.py`,
  `overlays/config.py`, `tool_panel/_actions.py`, `services/*.py`, etc.) —
  these are CLAUDE.md violations but addressing them at once would balloon
  this spec into a tree-wide refactor. The AST lints in EXC-1/EXC-2 are
  scoped to the 21 in-scope modules accordingly.
- 18 additional `@work(thread=True)` workers (the remaining 21 minus the 3
  covered by EXC-2) — `app.py` × 3, `path_search.py`, `services/sessions.py`
  × 8, `widgets/__init__.py._run_animation`, `widgets/inline_media.py` × 2,
  `widgets/media.py`, `widgets/prose.py`, `preview_panel.py`. These are
  deferred to Mech Sweep B for the same scope-creep reason as the broad-
  Exception sites above. (Some of these 18 may already be compliant; the
  audit and Mech Sweep B will partition them.)

A follow-up "Mech Sweep B" spec will widen the AST lints to the whole TUI
tree once those remaining sites are addressed. The two specs share lint
implementation; Sweep A delivers the scoped lint, Sweep B widens the scope.

No behavioural change. Failures already happen — this only makes them visible
in logs and to test assertions.

---

## EXC-1 — Add module logger + log every silent swallow (21 modules)

### Problem

The following 21 TUI modules use `except Exception: pass` (or `except
Exception:` followed by a fallback assignment with no log call). 20 of them
lack a module-level logger; `pane_manager.py` already declares one but still
swallows silently. Per `.claude/CLAUDE.md`:

> Every module that can raise must have `import logging; _log =
> logging.getLogger(__name__)` at the top. No module-level logger = no right to
> swallow exceptions.

### Affected files (line numbers verified against working tree on 2026-04-25)

Files needing **both** a new logger and silent-swallow rewrites:

| File | Lines |
|---|---|
| `tool_category.py` | 368 |
| `emoji_registry.py` | 81, 90, 122, 134, 157, 174, 187, 213, 215, 232, 303 |
| `sub_agent_panel.py` | 60, 72 |
| `animation.py` | 245, 279 |
| `session_widgets.py` | 71, 109, 114, 125, 196, 215, 222, 229, 236, 243, 250, 309, 315, 333, 360 |
| `browse_minimap.py` | 52, 64, 74 |
| `completion_list.py` | 140, 208 |
| `tooltip.py` | 81 |
| `write_file_block.py` | 88, 94, 135, 201, 227, 242, 303 |
| `overlays/_legacy.py` | 141, 181, 216, 223, 332 |
| `body_renderers/_grammar.py` | 63, 224 |
| `min_size_overlay.py` | grep file (1 site) |
| `execute_code_block.py` | grep file (14 sites) |
| `tte_runner.py` | grep file (4 sites) |
| `workspace_tracker.py` | grep file (3 sites) |
| `preview_panel.py` | grep file (1 site) |
| `io_boundary.py` | grep file (3 sites) |
| `kitty_graphics.py` | grep file (6 sites) |
| `math_renderer.py` | grep file (4 sites) |
| `tool_result_parse.py` | grep file (7 sites) |

Files that **already** have a logger but still need swallow rewrites only:

| File | Lines | Existing logger |
|---|---|---|
| `pane_manager.py` | 296, 340, 348, 407 | `_log = logging.getLogger(__name__)` (line 13) |

### Fix

For each module that lacks a logger, add at the top (after the existing
`import` block, before any class/function):

```python
import logging

_log = logging.getLogger(__name__)
```

The mandated logger name is `_log` (lowercase). Modules that already declare
`logger` (e.g. `pane_manager.py`, `app.py`) keep their existing name — do
**not** rename. The AST lint test (see Tests) accepts any of `_log`, `_LOG`,
or `logger` so existing modules stay green.

Then for each `except Exception: pass` (or `except Exception: <fallback>` with
no log call), replace with one of:

```python
except Exception:
    _log.debug("op_name failed: <reason>", exc_info=True)
    # optional fallback continues
```

or, when the swallow is genuinely correct (e.g. teardown best-effort) and
must remain as `pass`, leave the `pass` in place but EXC-3 (below) will add
the marker comment so the lint accepts it:

```python
except Exception:  # best-effort timer teardown — expected during shutdown
    pass
```

(Sites that can be narrowed to a specific subclass like
`except (RuntimeError, NoMatches): pass` are even better — narrow types are
out of scope for the EXC-1 lint and need no comment.)

### Severity rules

- `_log.exception(...)` — unexpected error; preserves traceback.
- `_log.warning(..., exc_info=True)` — recoverable but state inconsistent.
- `_log.debug(..., exc_info=True)` — best-effort, partial failure fine.
- Comment-only swallow (covered in EXC-3) — only for `except Exception:`
  (or tuple-with-Exception) sites where the failure is genuinely best-effort
  (e.g. teardown). For narrow-type swallows (`except NoMatches: pass`,
  etc.) no annotation is required by this spec.

**EXC-1/EXC-2 overlap note.** Two sites are members of *both* EXC-1's 58-site
set and EXC-2's 3-worker set: `emoji_registry.py:303` and
`overlays/_legacy.py:141`. Their handlers are written per EXC-2's per-worker
level/message (see §EXC-2 Fix), **not** the generic `_log.debug` chosen by
default in EXC-1. Do not double-edit these two lines. (`app.py:1006` is the
third EXC-2 site but is not in EXC-1's 21-module scope.)

### Tests (15)

- `test_modules_have_logger` — uses `ast.parse()` on each of the 21 listed
  files (`Path(__file__).parent.parent.parent / "hermes_cli" / "tui" / <rel>`);
  asserts each module body contains an `Assign` whose target name is `_log`,
  `_LOG`, or `logger` and whose value is a `Call` to `logging.getLogger`.
- `test_no_silent_except_pass` — AST-walks the **21 in-scope modules listed in
  the table above** (the EXC-1 affected-files set plus `pane_manager.py`).
  Construct paths via `Path(__file__).parent.parent.parent / "hermes_cli" /
  "tui" / <rel>` for each entry. For each `ExceptHandler` whose body is exactly
  `[Pass]`, the test classifies the handler type and fails per the rule below.

  **Why the lint is scoped, not global.** A static AST sweep of the working
  tree on 2026-04-25 finds **458 `except Exception: pass` (or tuple-with-
  Exception) sites across `hermes_cli/tui/`**, of which exactly 58 live in
  the 21 modules this spec rewrites. The remaining ~400 sites in unrelated
  files (`app.py`, `widgets/plan_panel.py`, `overlays/config.py`,
  `tool_panel/_actions.py`, `services/commands.py`, etc.) are CLAUDE.md
  violations too, but addressing them is a **separate sweep** outside the
  scope of Mech Sweep A. A global lint here would be permanently red and would
  block merging this PR despite the in-scope work being complete.

  A follow-up "Mech Sweep B" can widen the lint to the whole TUI tree once the
  remaining ~400 sites are addressed.

  **Scope of this lint.** Per `.claude/CLAUDE.md`, `except SomeNarrowType:
  pass` is OK without a comment **only** when that type is the only expected
  failure mode and swallowing is genuinely correct. The repo currently has
  ~241 narrow-type silent swallows (verified via `ast.walk` on the working
  tree on 2026-04-25), the overwhelming majority being `except NoMatches:
  pass` on best-effort DOM queries. Annotating all 241 is out of scope for
  this spec — that would be a separate sweep. This lint therefore enforces
  only the strict subset that CLAUDE.md calls out as **always wrong**:

  1. `ExceptHandler.type is None` (bare `except: pass`) — always fails.
  2. `ExceptHandler.type` resolves to `Exception` (or `BaseException`),
     matched as either `ast.Name(id="Exception"|"BaseException")` or
     `ast.Attribute(attr="Exception"|"BaseException")` (this Attribute form
     covers `builtins.Exception`-style imports). The handler always fails
     unless **any** source line in the handler span (from `handler.lineno`
     through the last body statement's `end_lineno`) carries a comment
     matching the case-insensitive regex
     `#\s*.*\b(expected|safe|teardown|fallback|best-effort|noop|legacy|optional)\b`.
     This explicitly accepts both the on-the-`except`-line idiom
     (`except Exception:  # teardown best-effort`) and the multi-line
     comment-block-above-`pass` idiom already used in
     `tool_blocks/_header.py:43–51`.
  3. `ExceptHandler.type` is a `Tuple` whose elements include any node
     matching the case-2 detector above (`ast.Name` *or* `ast.Attribute`
     for `Exception`/`BaseException`) — e.g.
     `except (NoMatches, Exception): pass` in
     `tool_panel/_actions.py:436` — same comment requirement as case 2.

  Narrow-type swallows whose handler type is **not** `Exception`/`BaseException`
  and is not a tuple containing one of those names are **out of scope** for
  this lint and pass without a comment. (A broader survivor-annotation sweep
  can land in a follow-up spec; do not mix it into Sweep A.)

  Implementation reads the source via `Path.read_text().splitlines()` and
  indexes `lines[handler.lineno - 1]`. The Attribute branch (case 2/3) is
  required so `import builtins; ... except builtins.Exception:` does not
  silently slip through.
- (Bare-except detection: case 1 of `test_no_silent_except_pass` already
  covers `ExceptHandler.type is None` and fails always — no separate
  `test_no_bare_except` is needed. Bare `except:` is rare in the wider TUI
  tree; a global sweep can land in the follow-up Mech Sweep B alongside the
  broad `except Exception: pass` cleanup.)
- 13 named spot tests using `caplog`. Each test forces the underlying
  operation to raise (via `monkeypatch` or `mock.patch`) and asserts at least
  one `LogRecord` is captured at the expected level (`DEBUG` for cosmetic
  fallbacks, `WARNING` for state-suspect, `ERROR`/`exception` for unexpected).
  Tests **must** call `caplog.set_level(logging.DEBUG,
  logger=<full_dotted_module_name>)` before triggering the failure (caplog
  defaults to WARNING and `_log.debug` records are otherwise filtered out).
  The dotted name is the value of `__name__` inside the module under test:
  for top-level files `hermes_cli.tui.<mod>`; for nested files the full
  package path (e.g. `hermes_cli.tui.body_renderers._grammar`,
  `hermes_cli.tui.overlays._legacy`).

  The 13 enumerated targets (one per file with the largest swallow clusters):

  1. `test_emoji_registry_logs_on_failure` — patch `PIL.Image.open` to raise
  2. `test_session_widgets_logs_on_failure` — force `query_one` to raise
  3. `test_write_file_block_logs_on_failure` — bad path argument
  4. `test_execute_code_block_logs_on_failure` — patch subprocess to raise
  5. `test_tool_result_parse_logs_on_failure` — invalid payload bytes
  6. `test_overlays_legacy_logs_on_failure` — DB raise in `_load_sessions`
  7. `test_kitty_graphics_logs_on_failure` — terminfo lookup raise
  8. `test_math_renderer_logs_on_failure` — invalid LaTeX input
  9. `test_pane_manager_logs_on_failure` — pane resolve raise
  10. `test_animation_logs_on_failure` — bad frame source
  11. `test_browse_minimap_logs_on_failure` — bad cell coords
  12. `test_grammar_logs_on_failure` — `_grammar.py` SkinColors miss
  13. `test_tte_runner_logs_on_failure` — runner subprocess raise

---

## EXC-2 — `@work(thread=True)` workers must log on exception

### Problem

Three workers swallow exceptions silently. Worker exceptions are invisible to
the Textual event loop by default, so a silent swallow makes debugging
impossible.

1. `emoji_registry.py:290–304` — `EmojiWidget.on_mount()` worker; the inner
   `try` at 295–302 wraps PIL frame decode and `except Exception: pass` at
   line 303 hides decode failures. The lines after the except (`self._frames =
   frames; self._delays = delays; self.call_from_thread(self._start_animation)`)
   must still execute on failure so the widget falls back cleanly.
2. `overlays/_legacy.py:132–142` — `_load_sessions()` worker; line 141 swallow
   sets `sessions = []` as a fallback before the subsequent
   `self.call_from_thread(self._render_rows, sessions)`.
3. `app.py:994–1009` — `_init_workspace_tracker()` worker; line 1006 sets
   `root = _os.getcwd(); is_git_repo = False` as a deliberate fallback when
   `git rev-parse` fails (which is the **expected** path when hermes runs in a
   non-git directory). Calling `_log.exception(...)` here would emit ERROR
   spam on every non-git invocation.

### Fix

Each of these three workers already has the correct **outer** structure: a
`try/except` whose `except` carries fallback assignments needed by the lines
that follow. The fix is to add a log call **inside** the existing `except`
without removing the fallback. Do **not** wrap the worker body in an
additional outer try/except — that would either double-handle the exception or
suppress the deliberate fallback path.

Per-worker treatment:

1. **`emoji_registry.py:303`** (`EmojiWidget.on_mount`): unexpected — GIF
   decode is supposed to succeed for files that already loaded as images.

   ```python
   except Exception:
       _log.exception("EmojiWidget on_mount: GIF frame decode failed")
       # frames/delays remain whatever was decoded so far; fall through
   ```

2. **`overlays/_legacy.py:141`** (`_load_sessions`): warning — DB read
   failure leaves the overlay empty; user-visible.

   ```python
   except Exception:
       _log.warning("_load_sessions: session DB read failed", exc_info=True)
       sessions = []
   ```

3. **`app.py:1006`** (`_init_workspace_tracker`): debug — non-git directory is
   a normal mode of operation, not an error.

   ```python
   except Exception:
       _log.debug(
           "_init_workspace_tracker: git rev-parse failed; falling back to cwd",
           exc_info=True,
       )
       root = _os.getcwd()
       is_git_repo = False
   ```

   Note: `app.py` already declares `logger = logging.getLogger(__name__)` at
   line 145 — use that name (not `_log`) for the fix in this file.

The ban on silent worker swallows still applies broadly: any **other**
`@work(thread=True)` whose body is a single `try/except: pass` (no fallback,
no log) violates this rule and is caught by the AST test below.

### Tests (4)

- `test_emoji_widget_worker_logs_on_crash` — patch `PIL.Image.open` to raise;
  call the worker body synchronously (or via `pilot.pause()`); assert a
  `LogRecord` at level `ERROR` (from `_log.exception`) is present in
  `caplog.records`. Use
  `caplog.set_level(logging.DEBUG, logger="hermes_cli.tui.emoji_registry")`.
- `test_legacy_load_sessions_logs_on_crash` — patch the session DB
  `list_sessions_rich` to raise; assert a `LogRecord` at level `WARNING`
  (from `_log.warning(..., exc_info=True)`).
- `test_init_workspace_tracker_logs_on_debug` — patch `subprocess.check_output`
  to raise; assert a `LogRecord` at level `DEBUG`. Note this is intentionally
  `DEBUG`, not `EXCEPTION`/`ERROR`, because non-git mode is expected.
- `test_workers_have_logging_or_raise` — restricted to the **three workers
  covered by EXC-2**: `emoji_registry.EmojiWidget.on_mount`,
  `overlays/_legacy._load_sessions`, `app.HermesApp._init_workspace_tracker`.
  The test loads each module, finds the named function via `ast.walk`,
  asserts the decorator list contains `@work(thread=True)`, and asserts every
  `ExceptHandler` directly inside the function body satisfies one of the
  conditions below.

  **Why scoped, not global.** A static AST scan on 2026-04-25 finds **21
  `@work(thread=True)` workers in the tree** (`emoji_registry.on_mount`,
  `preview_panel._load_preview`, `app.py` × 4 — `_start_bash_worker` /
  `_init_workspace_tracker` / `_run_git_poll` / `_analyze_complexity`,
  `path_search._walk`, `overlays/_legacy._load_sessions`, `services/sessions.py`
  × 8, `widgets/media._prepare`, `widgets/prose._prerender_halfblock`,
  `widgets/__init__._run_animation`, `widgets/inline_media._prepare_tgp_async`,
  `widgets/inline_media._load_strips`). The three covered by EXC-2 are
  `emoji_registry.on_mount`, `overlays/_legacy._load_sessions`, and
  `app._init_workspace_tracker`. The remaining 18 workers (silent or
  partially compliant) are out of scope for Mech Sweep A; a global lint here
  would be permanently red and is deferred to the follow-up Mech Sweep B
  alongside the broader `except Exception: pass` cleanup.

  For each named worker the test matches the decorator by inspecting the
  `Call` AST node's keywords for a `keyword(arg="thread", value=Constant(True))`
  pair (matching both `@work(thread=True)` and `@work(exclusive=True,
  thread=True)`), then fails unless **every** `ExceptHandler` directly inside
  the function body satisfies one of:

  1. Contains a `Call` whose `func` resolves to `_log.<any>` / `logger.<any>`
     / `logging.<any>` / `_LOG.<any>`.
  2. Contains a `Raise`.

  Fallback assignments without a log call are **not sufficient** for worker
  handlers — the EXC-2 audit explicitly chose to log all three worker
  fallback sites, and this asymmetry vs the broader EXC-1 lint is intentional
  (worker exceptions are invisible to the event loop by default). A
  comment-only marker is **not** accepted in worker handlers either.

  Helper-function calls inside the worker are not walked — the rule applies
  to handlers literally inside the decorated function body.

---

## EXC-3 — Annotate the in-scope `except Exception: pass` survivors

### Problem

After EXC-1 rewrites every silent `except Exception:` body into a
`_log.<level>(...)` call **except** for the small set where the swallow is
genuinely correct (mostly teardown best-effort), those genuinely-correct sites
remain as `except Exception: pass` and are flagged by the EXC-1 lint
(`test_no_silent_except_pass`, case 2 — `except Exception: pass` always
requires a comment).

This section pins the comment-required survivors so the lint stays green and
so the comment-as-contract isn't accidentally deleted in a future refactor.

### Scope

Only `except Exception:` (or tuples containing `Exception`) survivors **inside
the 21 EXC-1 modules** are in scope for EXC-3. Narrow-type swallows
(`except NoMatches: pass`, `except OSError: pass`, etc.) are explicitly
**out of scope**. Broad-Exception survivors in *other* TUI files
(e.g. `app.py`, `widgets/plan_panel.py`, `tool_panel/_actions.py:436`,
`tool_blocks/_header.py:43`) are also out of scope here — they are addressed
by the follow-up Mech Sweep B that widens the lint to the whole tree.

### Fix

For each `except Exception: pass` (or tuple-with-Exception variant) that
survives the EXC-1 sweep, add a single-line `# <reason>` comment on the
`except` line itself. The comment must contain at least one marker word from
EXC-1's regex (`expected`, `safe`, `teardown`, `fallback`, `best-effort`,
`noop`, `legacy`, `optional`).

```python
except Exception:  # best-effort timer teardown during app shutdown
    pass
```

### Authoritative survivor list

The implementer MUST regenerate this list at the start of EXC-3 by running
the EXC-1 lint against the post-EXC-1, post-EXC-2 tree and collecting every
remaining `except Exception: pass` (or `except (..., Exception, ...): pass`)
without a marker comment. Annotate exactly that set. The expected size is 0–10
sites — EXC-1 already replaces all 58 in-scope swallows (two of which —
`emoji_registry.py:303` and `overlays/_legacy.py:141` — are written per
EXC-2's per-worker level rather than the generic `_log.debug`), and EXC-2
adds the log call to one additional site outside EXC-1's scope
(`app.py:1006`); what remains is anything the implementer judged genuinely
correct to keep as `pass`.

A static AST scan on 2026-04-25 finds 58 `except Exception: pass` sites
inside the 21 listed modules. EXC-1 rewrites all of them to a `_log.<level>(...)`
call (or rewrites them by hand to a narrower handler type). After EXC-1 lands,
the implementer regenerates the survivor list by running the EXC-1 lint
against the post-EXC-1 + post-EXC-2 tree and annotates every remaining
`except Exception: pass` (or `except (..., Exception, ...): pass`) inside
the 21 in-scope modules.

If during EXC-1 the implementer judges a specific site to be genuinely
best-effort (teardown, optional decode), the choice is to keep the `pass`
+ marker comment instead of replacing it with `_log.debug`. Either form is
compliant; the choice is per-site and recorded in the implementer's diff.

The expected post-EXC-1 survivor size is **0–10 sites** (most candidates
will be rewritten to `_log.debug`; only a handful are likely to remain as
`pass` with a marker). Out-of-scope candidates worth noting for the future
Mech Sweep B (do not edit here):

- `app.py:923–930` — timer-cleanup loop. Teardown best-effort.
- `tool_blocks/_header.py:43` — already documented with a multi-line comment
  block (lines 44–50); under the relaxed EXC-1 case-2 regex this site
  *would* pass the lint as-is once Mech Sweep B widens the lint scope.
- `tool_panel/_actions.py:436` — `except (NoMatches, Exception): pass` on
  tuple. Mech Sweep B will require either a marker comment or narrowing
  the tuple.

If the regenerated list is empty, EXC-3 emits zero source edits and contributes
exactly **one** test (`test_no_remaining_exception_survivors`) that re-runs
the EXC-1 lint at runtime and asserts the survivor set is empty.

### Tests (8)

The 8 tests are pinned regression tests in `TestDocumentedSurvivors`. Each
test targets one cluster identified during the implementer's regeneration
step. Naming: `test_survivor_<file_stem>_line_<lineno>` — e.g. for an
`emoji_registry.py:303` survivor the test would be
`test_survivor_emoji_registry_line_303`. Each test re-parses the file at
runtime, finds the `ExceptHandler` at the recorded line number, asserts
(a) the body is `[Pass]`, (b) the marker-word regex from EXC-1 case 2
matches at least one source line in the handler span (`handler.lineno`
through `handler.body[-1].end_lineno`), and (c) the handler type is or
contains `Exception`. The test fails loud (printing the exact source span)
if any of (a)/(b)/(c) drift.

If the regenerated survivor list has fewer than 8 entries, the test budget
shrinks accordingly. In that case, add one **single** parameterized
`test_no_remaining_exception_survivors` that re-runs the EXC-1 lint at
runtime and asserts the actual survivor set equals the spec-pinned set.
**Do not** pad with synthetic IDs — the spec header already declares a
20–27 test range to absorb this variance.

These tests exist **in addition to** the broad `test_no_silent_except_pass`
from EXC-1 so that a single broken survivor surfaces by name (the EXC-1 test
fails with one consolidated assertion error and is harder to triage).

---

## Behavior table — log-level decision matrix

| Failure class | Handler form | Notes |
|---|---|---|
| Narrow-type best-effort (`NoMatches`, `OSError`, `ImportError`, etc.) | `except NarrowType: pass` (no comment required by this spec) | Already CLAUDE.md-compliant; out of scope for EXC-1 lint. |
| Expected race in `except Exception` form (teardown, optional dep) | `except Exception:  # teardown <reason>` then `pass` | EXC-3 annotates these. |
| Best-effort cosmetic (icon load, emoji decode) | `_log.debug(..., exc_info=True)` | User-invisible. |
| Recoverable but state suspect (CSS var miss, partial render) | `_log.warning(..., exc_info=True)` | Surface in dev. |
| Unexpected (worker crash, parse failure) | `_log.exception(...)` | Preserve traceback. |
| Programmer error (bad arg, broken contract) | `raise` (don't swallow) | — |

---

## Implementation order

1. **EXC-1** — module-by-module mechanical edit (no behaviour change). Add
   logger, replace `pass` with `debug/warning/exception`. Run targeted spot
   tests per file as you go. After EXC-1 the lint may still report some
   `except Exception: pass` survivors — that is expected and addressed in EXC-3.
2. **EXC-2** — three worker log calls + the AST worker-lint test. Spot tests
   for the three named workers.
3. **EXC-3** — annotates the remaining `except Exception: pass` sites that
   the EXC-1 lint reports after EXC-1 + EXC-2 land. Lint becomes green at
   this point.

EXC-1 and EXC-3 share `test_no_silent_except_pass`. EXC-1 may leave it red;
EXC-3 makes it green. Do not merge the spec PR until that lint is green.

---

## Test file layout

```python
# tests/tui/test_mech_sweep_exceptions.py

class TestModuleLoggers:        # 1 test  (AST walk)
class TestNoSilentSwallow:      # 1 test  (AST walk; covers bare-except via case 1)
class TestSpotLogging:          # 13 tests (caplog spot checks for HIGH files)
class TestWorkerWrappers:       # 4 tests (3 spot + 1 AST)
class TestDocumentedSurvivors:  # 1–8 tests (one per pinned `except Exception: pass`
                                #            survivor; min 1 = the lint-equivalence test)
# Total: 20–27 tests (header range)
```

All tests use `caplog`, AST walks via `ast.parse(Path(...).read_text())`, and
narrow mocks. No full-app pilot required.
