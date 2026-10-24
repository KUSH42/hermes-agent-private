# Streaming Pipeline — Exception Sweep Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** H1, H3, H4, M11 from `docs/audit_streaming_typewriter_2026-04-25.md` (M3 dropped — see § Audit-issue resolution below)
**Test file:** `tests/tui/test_streaming_exception_sweep.py`
**Estimated tests:** 11

---

## Summary

Three `except: pass` blocks in the streaming hot path silently swallow exceptions, and one
"silent fallback" in `LiveLineWidget._commit_lines` bypasses classifier dispatch when the
response engine is missing. Project rule (`.claude/CLAUDE.md` + global) requires every
`except` to re-raise, log with full traceback, or have an explicit comment justifying the
swallow. This spec normalizes the three swallow sites to the log-and-continue pattern
plus a justification comment, and rewires the engine-missing branch to buffer-and-replay
through the engine when it attaches.

**Behavior change disclosure (H4 only):** When `engine is None`, lines are now both
written directly to the `RichLog` (existing visible-output guarantee, preserved) **and**
buffered for later replay through `engine.process_line` once the engine attaches. On
attach, buffered lines are re-routed through the classifier — the engine's `_write_prose`
writes them to the **same** prose log, so prose lines that already appeared as direct
writes will appear a second time. This duplication is an acceptable cost of recovering
structural routing for Code/Markdown blocks; see § H4 Behavior table for the full case
matrix.
H1/H3 are pure error-path additions and do not alter non-error behavior.

### Severity-level matrix (project rule § Exception handling)

| Site | Level chosen | Rationale |
|---|---|---|
| H1 — `services/io.py:107` inner try (record_raw + getattr + engine.feed) | `logger.warning(..., exc_info=True)` | Per-chunk failure is recoverable; stream continues. Loud enough to be diagnosable, not an `exception`-level alarm per chunk. |
| H3a — `response_flow.py:611` `_write_prose` callback | `logger.exception(...)` | Lost prose lines are user-visible content; escalate. |
| H3b — `response_flow.py:1029` `_write_prose_inline_emojis` callback | `logger.exception(...)` | Same: dropped emoji-prose lines are content loss. |

**H3 throttling note:** Per-line, no rate limiter. If the prose callback raises every line
(e.g. user attached a permanently-broken sink), every failure is logged with full
traceback. Acceptable because the prose callback is normally a no-op or a fast write; a
flooding scenario is itself the diagnostic signal. Adding a latch would mask repeated
failures with different chunk content. If a future need for throttling arises, treat as a
follow-up — out of scope here.
| H4 — `widgets/renderers.py:391` engine-None fallback | `logger.warning(...)` (one-shot per LiveLineWidget instance, latched via `_pre_engine_warned`) | Expected during pre-mount window; warn once per widget instance so the condition is diagnosable but does not flood the log on every commit. No external rate-limiter — the latch is the throttle. |
| Meta-test | n/a | AST regression check, see § Meta-test. |

---

## Audit-issue resolution

| Audit ID | Disposition | Reason |
|---|---|---|
| H1 | Fix in this spec | Real swallow at `services/io.py:107-108`. |
| H3 | Fix in this spec — **2 sites only** | The third site originally listed (`response_flow.py:1072-1075` inside `_do_mount`) **already has an explanatory comment** (`# Mount may fail if panel is removed between call_from_thread scheduling and execution; treat as a no-op, not an error.`). That satisfies project rule option 3 (explicit comment). No change required there. |
| H4 | Fix in this spec | Engine-None fallback misroutes structured content. |
| M3 | **Dropped from spec** | Audited concern was "`render_stream_line` dispatch has no exception contract." Verification (`grep -rn render_stream_line` over `hermes_cli/`) shows the **only** non-ABC call site outside test code is `hermes_cli/tui/write_file_block.py:203`, and that site **already** wraps the call in `try/except` with `_log.debug(..., exc_info=True)` plus a fallback `Text(line)` write. There is no dispatch site in `services/tools.py.append_streaming_line` — that method calls `block.append_line(line)`, not the renderer protocol. M11's meta-test will catch any new unprotected call sites if they are added. |
| M11 | Satisfied by H1 fix-in-place + meta-test (see § Meta-test). | Project rule already requires explicit comments for swallows; H1's replacement supplies one, meta-test enforces it. |

---

## H1 — IOService consume loop swallows engine.feed errors

### Problem

`hermes_cli/tui/services/io.py:107-108` catches all errors from a three-call inner block
(`msg.record_raw`, `getattr(msg, "_response_engine", None)`, `engine.feed(chunk)`) and
continues silently. A bug in any of those becomes an invisible per-chunk stall with no
signal.

```python
# current (lines 99-111)
try:
    msg = panel.current_message
    if msg is not None:
        msg.record_raw(chunk)
        engine = getattr(msg, "_response_engine", None)
        if engine is not None:
            engine.feed(chunk)
except Exception:
    pass
panel.refresh(layout=True)
```

### Fix

Replace the `except Exception: pass` with a logged-and-continue handler. **Do not** add a
`continue` statement — control must fall through to `panel.refresh(layout=True)` at the
next line; that is part of every-chunk maintenance, not error recovery. The module
already declares `logger = _logging.getLogger(__name__)` at line 19; reuse it.

```python
# replacement (lines 107-110)
except Exception:
    # Suppress per-chunk record_raw / engine.feed failures so the stream stays alive;
    # log full traceback so the failure is recoverable from the log.
    logger.warning(
        "io.consume: per-chunk msg.record_raw / engine.feed failed: chunk_len=%d head=%r",
        len(chunk), chunk[:80], exc_info=True,
    )
```

No new import needed.

### Behavior table

| Scenario | Before | After |
|---|---|---|
| `engine.feed` raises on chunk N | silent stall, panel refreshes | warning logged with traceback + chunk head, panel refreshes |
| `msg.record_raw` raises | silent | warning logged |
| No exception | unchanged | unchanged |
| `msg is None` | unchanged | unchanged |

### Tests (3)

- `test_io_consume_warns_on_engine_feed_exception` — patch engine.feed to raise on second chunk; assert `logger.warning` called once with `exc_info=True`, `chunk_len`/`head` formatted in message, third chunk delivered.
- `test_io_consume_continues_after_feed_error` — feed three chunks, middle one raises; assert third chunk delivered AND `panel.refresh(layout=True)` invoked after the failing chunk (proves no stray `continue` was inserted).
- `test_io_consume_does_not_reraise` — feed raises; assert `consume_output` returns normally, no exception bubbles to caller.

---

## H3 — `_write_prose` callback swallow (2 sites)

### Problem

Two sites in `hermes_cli/tui/response_flow.py` swallow prose-callback exceptions without
logging:

- `:609-612` — inside `_write_prose`
- `:1027-1030` — inside `_write_prose_inline_emojis`

```python
try:
    self._prose_callback(plain)
except Exception:
    pass
```

### Fix

Both sites convert to `logger.exception` (the module already declares `logger` at line
152; reuse it):

```python
try:
    self._prose_callback(plain)
except Exception:
    logger.exception("prose callback failed in <site>")
```

`<site>` is `_write_prose` and `_write_prose_inline_emojis` respectively. Use
`logger.exception` (not `warning`) because lost prose lines are user-visible content
loss; the level reflects severity per § Severity-level matrix.

### Behavior table

| Scenario | Before | After |
|---|---|---|
| `_prose_callback` raises | swallowed, callback dropped | exception-level log with traceback, callback dropped, dispatch continues |
| `plain.strip()` empty | callback skipped | callback skipped (unchanged) |
| `_prose_callback is None` | callback skipped | callback skipped (unchanged) |

### Tests (3)

- `test_write_prose_logs_callback_exception` — install `_prose_callback` that raises; call `_write_prose(rich, plain)`; assert `logger.exception` called with substring `_write_prose`, `_prose_log.write_with_source` was called before the raise (write happens unconditionally first; only the callback is wrapped).
- `test_write_prose_inline_emojis_logs_callback_exception` — same shape but exercises the emoji-render branch in `_write_prose_inline_emojis`; assert log substring `_write_prose_inline_emojis`.
- `test_prose_callback_failure_does_not_advance_state` — `_response_engine` state-machine fields (e.g. `_state`, `_in_code_block`) untouched when callback raises; the `feed` post-condition must not regress on the log path.

---

## H4 — LiveLineWidget `_commit_lines` engine-None fallback bypasses classifier

### Problem

`hermes_cli/tui/widgets/renderers.py:375-403` (`_commit_lines`) checks `engine` per-line
inside a loop. When `engine is None`, the line is written directly to the `RichLog`
fallback, bypassing classifier/dispatch. Mid-stream Code/Markdown blocks that should have
been mounted as `CodeBlock` widgets render as plain text and remain unstructured even
after the engine attaches (lines committed before init are not re-routed).

This is technically not a swallow — it is a **silent fallback path** that loses
structural content. It is grouped here because the fix is the same shape: log the
unexpected-state branch, do not silently diverge.

```python
# current (lines 388-398, inside _commit_lines)
for committed in lines[:-1]:
    engine = getattr(msg, "_response_engine", None)
    if engine is not None:
        engine.process_line(committed)
    else:
        plain = _strip_ansi(committed)
        if isinstance(rl, CopyableRichLog):
            rl.write_with_source(Text.from_ansi(committed), plain)
        else:
            rl.write(Text.from_ansi(committed))
```

### Fix

Three changes. `LiveLineWidget` (renderers.py:320) **does not define `__init__`** — it
follows the established pattern of class-level reactives (`_buf`, `_animating` at lines
333-334) plus first-touch initialization in `on_mount` (line 336). The buffer fields
follow the same pattern.

1. **Add module-level logger and `ClassVar` import** at top of `widgets/renderers.py`.
   The existing import line 15 reads `from typing import TYPE_CHECKING, Any`; extend it
   to `from typing import TYPE_CHECKING, Any, ClassVar` (used for `_PRE_ENGINE_CAP` in
   step 3). Then after the existing imports block (ending around line 31):
   ```python
   import logging
   logger = logging.getLogger(__name__)
   ```
   File currently has no module-level logger; the existing `self._log` attribute
   (renderers.py:280) is an `InlineProseLog` instance and unrelated. Use `logger`
   (matches naming in `services/io.py` and `response_flow.py`).

2. **Initialize buffer fields in `on_mount`.** `LiveLineWidget` (renderers.py:320) does
   not define `__init__`; per the existing comment near line 346 ("initialized here
   (not __init__) to avoid" mount-order issues), per-instance state lives in `on_mount`.
   Insert at the **top** of `on_mount` (renderers.py:336), **before** the
   `if self._tw_enabled:` branch so the buffer is initialized regardless of
   typewriter mode (`_commit_lines` is reachable from both `feed` and `append`):
   ```python
   def on_mount(self) -> None:
       self._pre_engine_lines: list[str] = []
       self._pre_engine_warned: bool = False  # one-shot warning latch
       # ... existing body (typewriter init, blink state, etc.) ...
   ```

   To guard against `_commit_lines` running before `on_mount` (defensive — should not
   happen because `_commit_lines` is only called via `feed`/`append` which require the
   widget to be mounted, but explicit > implicit), use `getattr(self, ..., default)`
   inside `_commit_lines`:
   ```python
   buf = getattr(self, "_pre_engine_lines", None)
   if buf is None:
       buf = self._pre_engine_lines = []
       self._pre_engine_warned = False
   ```

3. **Rewire the per-line loop** in `_commit_lines` to **always** keep the existing
   direct-write fallback (so no content is ever invisible) **and** also buffer when
   engine is missing, draining through `process_line` when the engine attaches:
   ```python
   for committed in lines[:-1]:
       engine = getattr(msg, "_response_engine", None)
       if engine is None:
           # Existing fallback — preserve visible output. Lines remain visible
           # in the prose log regardless of replay outcome.
           plain = _strip_ansi(committed)
           if isinstance(rl, CopyableRichLog):
               rl.write_with_source(Text.from_ansi(committed), plain)
           else:
               rl.write(Text.from_ansi(committed))
           # Also buffer for replay through the engine when it attaches, so
           # mid-stream Code/Markdown blocks recover their structural routing.
           # Replay through engine.process_line will re-emit prose to the same
           # log — duplicate prose output is an acceptable cost of structural recovery
           # and is preferable to losing CodeBlock/Markdown widget mounts.
           buf = getattr(self, "_pre_engine_lines", None)
           if buf is None:
               buf = self._pre_engine_lines = []
               self._pre_engine_warned = False
           if len(buf) < self._PRE_ENGINE_CAP:
               buf.append(committed)
           # else: cap hit — drop replay candidate; line is still visible
           # via the direct write above. Capped silently after the one-shot
           # warning below already fired.
           if not self._pre_engine_warned:
               logger.warning(
                   "LiveLineWidget._commit_lines: engine missing; line "
                   "rendered direct + buffered for replay (one-shot warning)"
               )
               self._pre_engine_warned = True
           continue
       # Engine attached. Drain any buffered lines first, in arrival order.
       buf = getattr(self, "_pre_engine_lines", None)
       if buf:
           for buffered in buf:
               engine.process_line(buffered)
           buf.clear()
       engine.process_line(committed)
   ```

   Add class constant near other class-level fields on `LiveLineWidget`:
   ```python
   _PRE_ENGINE_CAP: ClassVar[int] = 2000
   # Memory math: 2000 lines × ~512 B/line typical ≈ 1 MiB; ANSI-heavy
   # worst case ~5 MiB. Chosen because the pre-engine window is normally
   # zero lines and at most a handful before mount completes; 2000 is a
   # generous ceiling that bounds pathological scenarios without truncating
   # any realistic stream. 500 would also be defensible; 5000+ risks tens
   # of MiB in worst case.
   ```

   Preserved behaviors: outer `try/except NoMatches: pass` guard, `OutputPanel`
   lookup, `msg.show_response_rule()`, `_strip_ansi`, deferred-render flush
   (`if rl._deferred_renders: ...`), and `self._buf = lines[-1]` post-update.

### Behavior table

| Scenario | Before | After |
|---|---|---|
| Engine attached at first commit | engine routes every line | engine routes every line (unchanged) |
| Engine never attaches, ≤ cap lines | direct rl write per line, visible | direct rl write per line, visible (unchanged) + buffered (drained-on-attach is a no-op since attach never happens) |
| Engine never attaches, > cap lines | direct rl write per line, visible | direct rl write per line, visible (unchanged); buffer freezes at 2000 entries |
| Engine attaches mid-stream, N≤cap buffered | first N orphaned in rl as plain text, no Code/Markdown structure | first N already visible in rl as plain text; on attach those N are also re-routed through `engine.process_line`. Code/Markdown blocks mount as widgets; prose lines re-emit to the same log → **prose duplication for the pre-attach window** (acceptable cost of recovering structural routing). |
| Engine attaches mid-stream, > cap lines buffered | same | first 2000 replayed through engine; lines beyond cap stay as plain rl text only (no replay) — visible but unstructured. |
| `_msg` swap mid-stream | new MessagePanel, no buffer concept | `_pre_engine_lines` lives on `LiveLineWidget`, not on `_msg`; replay drains into whichever `panel.current_message` the next call observes. Matches existing semantics — `_commit_lines` already re-resolves `panel.current_message` each call. |
| Cap reached | n/a | one-shot warning already logged at first buffer; further overflow lines stay direct-only (no replay) without further logging. |

### Tests (4)

- `test_commit_lines_engine_attached_skips_buffer_path` — feed two lines with `current_message._response_engine` already set to a `MagicMock`; assert `engine.process_line` called twice in order, `_pre_engine_lines == []` (untouched), and no `logger.warning` emitted. Pins the "Engine attached at first commit" behavior-table row so the buffer path stays inert in the common case.
- `test_commit_lines_buffers_and_writes_directly_when_engine_missing` — call `_commit_lines` via `feed("…\n")` with `current_message._response_engine` absent; assert (a) `rl.write_with_source` invoked once per line (visible direct write preserved), (b) lines also stored in `_pre_engine_lines` in order, (c) exactly one `logger.warning` emitted across multiple calls (one-shot latch holds across the LiveLineWidget instance lifetime).
- `test_commit_lines_drains_buffer_on_engine_attach` — buffer 3 lines (engine None) — assert direct writes happened — then attach engine, then commit one new line; assert `engine.process_line` called 4 times in arrival order (3 buffered + 1 fresh), `_pre_engine_lines` empty after drain. The 3 buffered lines have already been written to `rl` once and will be re-emitted through `process_line`; this test verifies the duplication contract without inspecting downstream prose-log state.
- `test_commit_lines_caps_buffer_but_keeps_direct_writes` — `monkeypatch.setattr(LiveLineWidget, "_PRE_ENGINE_CAP", 2)`; feed 4 lines with engine None; assert lines 1-2 in `_pre_engine_lines`, lines 3-4 NOT in buffer, **all four** lines visible via `rl.write_with_source` (direct write is unconditional), exactly one warning logged total.

---

## Meta-test (1)

### Scope restriction (load-bearing)

A naive AST walk over `services/io.py`, `response_flow.py`, and `widgets/renderers.py`
would fail on day one — verified count of pre-existing `except` handlers in those three
files (via `grep -n '^[[:space:]]*except'`):

- `services/io.py` — 15 handlers, several without inline comments
- `response_flow.py` — 6+ in this scan range, plus more deeper in the file
- `widgets/renderers.py` — 17 handlers, most are short `except NoMatches: pass` /
  `except asyncio.QueueEmpty: pass` and similar

Auditing every existing handler is **out of scope** for this spec. Two enforcement
options were considered and rejected:

- "Scan everything, fix every offender" — would balloon spec to 30+ unrelated edits.
- "Scan everything, whitelist offenders" — whitelist becomes a loophole; new offenders
  added inside an already-whitelisted handler would not be caught.

### Adopted approach: targeted regression test (no whitelist)

`test_streaming_exception_sweep_sites_have_logging` — assert that the **specific call
sites changed by this spec** still match the post-fix shape. This catches a future
regression where a refactor accidentally restores `except: pass` at one of the four
spec-touched sites, without taking on responsibility for unrelated handlers.

For each of the four touched sites, the meta-test:

1. Reads the source of the containing function via `inspect.getsource(...)`.
2. Asserts the source string contains the exact log call pattern this spec installed:

| Site | Required substring |
|---|---|
| `services.io.IOService.consume_output` | `logger.warning(` followed within 6 lines by `exc_info=True` |
| `response_flow.ResponseFlowEngine._write_prose` | `logger.exception(` containing the literal `_write_prose` |
| `response_flow.ResponseFlowEngine._write_prose_inline_emojis` | `logger.exception(` containing the literal `_write_prose_inline_emojis` |
| `widgets.renderers.LiveLineWidget._commit_lines` | `logger.warning(` containing the literal `engine missing` |

Implementation: import the function, `src = inspect.getsource(func)`, then
`assert <pattern> in src` per row. No AST walk needed; substring match is sufficient
because the log call sites are uniquely identifiable.

### What this meta-test does NOT do

It does not enforce the project-wide "every except must log/comment" rule across the
entire codebase. A separate lint sweep (out of scope here, candidate for a future spec)
should adopt the AST walker described in the original draft once the existing-handler
audit is funded. M11's project-rule enforcement is therefore **partial**: H1's fix
supplies the comment-and-log pair on its own line, and this targeted regression test
guards the four specific sites; broader enforcement is a follow-up.

---

## Implementation order

1. **H1 + M11 inline comment** — single file (`services/io.py`), single edit, lowest risk. Verify `logger` already imported (it is, line 19).
2. **H3** — mechanical sweep of two call sites in `response_flow.py`. Verify `logger` already imported (it is, line 152).
3. **H4** — touches state machine and adds new fields (`_pre_engine_lines`, `_pre_engine_warned`, `_PRE_ENGINE_CAP`) on `LiveLineWidget`; also adds module-level `logger` to `widgets/renderers.py`. Highest risk in this spec — land last so any regression is isolatable.
4. **Meta-test** — `test_streaming_exception_sweep_sites_have_logging`. Lands after H1/H3/H4 are committed; failures here gate the merge. Substring-match only against the four touched sites; no codebase-wide lint.

---

## Test file layout

```python
# tests/tui/test_streaming_exception_sweep.py

class TestH1IOServiceConsumeLoop: ...      # 3 tests
class TestH3WriteProseCallback: ...        # 3 tests
class TestH4LiveLineEngineMissing: ...     # 4 tests (engine-present / buffer / drain / cap)
class TestMetaSweepSitesHaveLogging: ...   # 1 test (substring regression check)
# Total: 11 tests
```

Total: **11 tests**. Matches `Estimated tests` in spec header.

Tests use targeted mocks. Engine and callback mocked via `MagicMock(side_effect=…)`. No
full app run required.
