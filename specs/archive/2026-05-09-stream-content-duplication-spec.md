# Streaming Renderer — Content Duplication Spec

**Status:** IMPLEMENTED (2026-05-09)
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** Audit issue B (`2026-05-09-streaming-render-audit.md`)
**Test file:** `tests/tui/test_response_flow_no_duplication.py`

---

## Summary

During streaming, a logical prose line is occasionally committed to the log
twice — once with partial content, once with the final content. The two
copies often differ in inline-image content (the duplicate keeps a trailing
emoji, the original loses it, or vice versa). Root cause is the **late-arriving
emoji-image mount path** racing against the live-line→log promotion. Fix by
making any `call_from_thread` write path idempotent per logical line: a
late-arriving write that arrives *after* its host line has already been
promoted must update that existing line in place, not append a new one.

**Terminology:** "late-arriving write" means a callback scheduled via
`call_from_thread()` from a worker thread. `call_from_thread` is a
thread-safety bridge — its callbacks execute on the **main thread** in the
Textual event loop. Consequently, all accesses to `_log_texts` (in both
`_write_prose` and the mounted callbacks) happen on the main thread; no
locking is required.

This spec is investigation-driven — first repro, then patch. Land the repro
test red before implementing the fix.

---

## Background — two emoji paths

The streaming renderer has two paths for emoji content:

1. **Synchronous path:** `_write_prose_inline_emojis()` renders emojis as
   inline images and strips the `:name:` token from prose text before writing
   to `_prose_log`. Runs on the main thread before line promotion. This path
   does not cause duplication because it writes exactly once before the
   `\n` commit.

2. **Late-arriving path:** Some emoji or math content is dispatched via
   `call_from_thread` from a worker thread. When this callback fires *after*
   its host line has been committed, the callback currently calls
   `_prose_log.write(...)` or `_prose_log.write_with_source(...)`, appending
   a new log entry and producing a text duplicate.

   **Pre-impl verification required:** Confirm which of the three audit sites
   (§ Step 4) actually call `_prose_log.write*` (prose text duplication) vs.
   mounting a DOM widget only. The idempotency fix applies exclusively to
   sites that call `_prose_log.write*`. Sites that only call `panel.mount(widget)`
   do not produce text duplicates and are out of scope for this fix; document
   them as verified-clean in a comment.

Math image mounts follow this pattern via `call_from_thread` at the sites
listed in Step 4.

---

## Definitions

- **Logical line:** a single prose chunk delimited by `\n`. Each `\n` in the
  stream triggers a commit.
- **Commit / promotion:** the moment a complete logical line is appended to
  `_prose_log`. After this point the line has a stable `logical_index`.
  The `logical_index` is a renderer-maintained counter (incremented on each
  commit), **not** a visual-row index in `RichLog` (which can differ due to
  text wrapping and reflow).
- **Commit site:** the exact method where `_prose_log.write(...)` is called
  for a logical line. This is `_write_prose`, `_commit_lines`, or `feed` —
  whichever actually calls `_prose_log.write`. Identified during pre-impl
  (see §Pre-implementation prerequisite, item 3).
- **Uncommitted line buffer:** the in-progress partial line accumulated before
  a `\n` arrives. The actual variable name is code-dependent; do not assume
  `_live_line`.
- **`_prose_log`:** the persistent `CopyableRichLog` or `InlineProseLog`
  widget that holds committed lines.
- **`_log_texts`:** a new `list[Text]` owned by the streaming renderer, one
  entry per committed logical line, appended in lock-step with each commit.

---

## Pre-implementation prerequisite

Before writing any test or production code, resolve these three questions and
record findings in a code comment:

**1. Copy-on-write behaviour of RichLog and existing parallel state.**
Inspect `CopyableRichLog` (in `hermes_cli/tui/widgets.py`) and `InlineProseLog`
to answer:
- Does `write()` / `write_with_source()` store the `Text` object by reference
  or call `text.copy()` before storage?
- Does the log already expose a committed-line count (e.g., `len(log.lines)` or
  `log._plain_list`)? Document for awareness, but always maintain the renderer's
  own `_log_plains` list regardless — reading `_plain_list` during a
  clear+rewrite cycle is not safe (the log is being cleared at that moment).

**Mandate the clear+rewrite fallback** regardless of copy behaviour.
Rationale: Textual's `RichLog.write()` renders the `Text` object into internal
`Strip` / segment form — it does not retain the original `Text` reference.
Consequently, mutating `_log_texts[i]` after write has no effect on what the
log displays, even if the Text object was not copied. The only way to update
a committed line is to clear the log and re-write all entries from `_log_texts`.
On in-place update always use:
`_prose_log.clear(); [_prose_log.write(t) for t in _log_texts]`.
`_prose_log.refresh()` alone is NOT sufficient. Document this finding.

Maintain both `_log_texts` (styled `Text` objects) and `_log_plains`
(`str` of plain text) in lock-step. The fallback rewrite must use the same
API as the original commit site — if the site calls `write_with_source(styled,
plain)`, the rewrite calls `write_with_source(t, p)` for each entry; if it
calls `write(text)` only, the rewrite calls `write(t)`. Confirm which API the
commit site uses during pre-impl and record it. Do not use `write()` in the
rewrite when the commit site used `write_with_source()` — that discards the
`link` / source metadata.

**2. Audit which sites call `_prose_log.write*`.**
For each of the three sites in the audit table (Step 4), determine:
- Does the callback call `_prose_log.write(...)` or `_prose_log.write_with_source(...)`? → in scope, apply the idempotency fix.
- Does the callback only call `panel.mount(widget)` with no prose write? → out of scope; mark as verified-clean.

**3. Identify all commit sites.**
Locate every method that calls `_prose_log.write*` or `prose_log.write_inline()`
for a prose logical line. There may be more than one (e.g., `_write_prose` for
regular lines, `_write_prose_inline_emojis` / `write_inline()` for emoji-inline
paths, footnote/citation helpers, math unicode fallback). For each candidate,
determine:
- Is it a **primary prose line commit** (one per `\n`-delimited chunk)? →
  instrument with `_logical_index` increment and `_log_texts.append`.
- Is it an **ancillary write** (footnotes, separators, non-prose blocks)? →
  leave uninstrumented; these don't produce the observed duplication.

Record all identified sites and the decision for each in a code comment.
Do not assume a single commit site.

**4. Trailing-word symptom root cause.**
Before implementing Step 5, reproduce the `behavior\nbehavior` symptom using
the `TestTrailingChunkBehavior` repro sequence and determine:
- Does the trailing word arrive via a `call_from_thread` callback (late-arriving
  write)? → Step 3's `_apply_write_to_log` will handle it; no Step 5 guard needed.
- Does it arrive via the synchronous feed path (direct re-emit in `feed()` or
  `_commit_lines()`)? → Step 3 does NOT handle it; a targeted buffer-reset
  guard at the accumulator flush site is required.

Record the finding. Run `test_trailing_word_chunk_after_line_commit_does_not_duplicate`
after Step 3 is implemented — if GREEN, Step 5 investigation is done. If still
RED, proceed with the feed-loop investigation.

**API uniformity mandate:** All primary commit sites must use
`write_with_source(styled: Text, plain: str)` — not bare `write(text)`. This
ensures the fallback rewrite in `_apply_write_to_log` can always call
`write_with_source(t, p)` without branching. If a commit site currently uses
`write(text)`, add a `plain` argument (extract via `text.plain`) and switch it
to `write_with_source` as part of this spec's implementation.

---

## R-B1 — No prose line is committed twice during streaming

**Invariant R-B1:** For every logical line committed during a streaming
response, `_log_texts` contains exactly one entry. After N newlines,
`len(_log_texts) == N`. A late-arriving write must never increase that count.

### Problem

Observed in two screenshots (`Screenshot from 2026-05-09 20-01-20.png`,
`20-01-06.png`):

```
• Keir Starmer / Labour got COOKED in local elections 🍳
• Keir Starmer / Labour got COOKED in local elections
```

And separately: `... villain behavior\nbehavior`.

The duplicate differs from the original (emoji present/absent, trailing word).
This rules out a pure feed-loop double-call. The late-arriving `call_from_thread`
callback calls `_prose_log.write*` after the host line has been committed,
appending a second copy.

### Fix

**Steps 1+2 — Stable logical index and index capture.**

Add fields to the streaming renderer (`__init__`):

```python
self._logical_index: int = 0       # incremented on each line commit
self._log_texts: list[Text] = []   # parallel to _prose_log committed lines
self._log_plains: list[str] = []   # plain-text mirror for fallback rewrite
```

At each primary commit site (identified in pre-impl item 3), replace the bare
`_prose_log.write*` call with the following pattern — order is critical:

```python
# 1. Capture the index BEFORE appending (this line's index = current _logical_index):
committed_idx = self._logical_index

# 2. Write to the prose log (the existing call; keep its API unchanged):
self._prose_log.write_with_source(text_obj, plain_str)  # or write(text_obj)

# 3. Record in parallel tracking:
self._log_texts.append(text_obj)
self._log_plains.append(plain_str)
self._logical_index += 1
# After step 3: committed_idx == len(self._log_texts) - 1 (always valid)

# 4. If a late-arriving callback is associated with this line, schedule it
#    here using the captured committed_idx — NOT from the worker thread:
self.app.call_from_thread(
    lambda: self._apply_write_to_log(committed_idx, updated_text)
)
```

The worker thread never reads `_logical_index` — index capture always happens
on the main thread at step 1. After step 3, `committed_idx < len(_log_texts)`
is always `True`, so the idempotency guard in `_apply_write_to_log` works
correctly for any validly committed line.

Reset all three fields with:

```python
def _reset_log_state(self) -> None:
    self._logical_index = 0
    self._log_texts.clear()
    self._log_plains.clear()
```

**Where to call `_reset_log_state()`:**
- In `_sync_prose_log()` itself, **before** reassigning `self._prose_log`.
  This is the single safe hook — callers need not be audited individually.
  Pending late-arriving callbacks for the previous log will capture a stale
  index (`>= len(_log_texts) == 0`) and be dropped silently — correct.
- In `__init__` (implicit: fields are initialized to zero/empty).
- In any explicit conversation-reset path that also calls `_prose_log.clear()`.

`_log_texts` is NOT cleared on `flush()` — it persists for the panel
lifetime within one `_prose_log` instance. The renderer's `_logical_index`
is the authoritative counter; do not sync it with any internal log counter.

**Step 3 — Mutate-or-drop via shared helper.**

All late-arriving write callbacks that are in scope (i.e., they call
`_prose_log.write*` — confirmed in pre-impl item 2) must route through:

```python
def _apply_write_to_log(self, logical_index: int, new_text: Text) -> None:
    if logical_index < len(self._log_texts):
        # Line committed — update in place via fallback rewrite
        self._log_texts[logical_index] = new_text   # replace entry
        self._log_plains[logical_index] = new_text.plain
        self._prose_log.clear()
        for t, p in zip(self._log_texts, self._log_plains):
            self._prose_log.write_with_source(t, p)  # same API as commit site
    else:
        if len(self._log_texts) == 0:
            # Log was explicitly cleared — expected, drop silently
            _log.debug(
                "Late write for logical_index=%d dropped (log cleared)",
                logical_index,
            )
        else:
            # Index is out of range on a non-empty log — likely an indexing bug
            _log.warning(
                "Late write for logical_index=%d out of range (log size=%d); "
                "possible bug: _logical_index not incremented at all commit sites",
                logical_index,
                len(self._log_texts),
            )
```

Never call `_prose_log.write*` directly inside a late-arriving callback that
targets an already-committed line. Never append to `_log_texts` inside such a
callback.

**Step 4 — Audit all late-arriving write sites.**

| Site | Scheduling location | Action |
|------|---------------------|--------|
| `_mount_emoji` | response_flow.py:1316–1365 (scheduling) | Confirm via code inspection: does it call `_prose_log.write*`? If yes → in scope. If no → verified-clean. |
| `_mount_math_unicode` | response_flow.py:1540 (scheduling) | Confirm via code inspection: does it call `_prose_log.write_with_source`? If yes → in scope. |
| `_mount_math_image` | response_flow.py:1546 (scheduling) | Confirm via code inspection: does it only call `panel._mount_nonprose_block`? If yes → verified-clean. |

Do NOT implement Step 3 or route any site through `_apply_write_to_log` until
all three have been confirmed by actual code inspection — not assumed from names.
Line numbers refer to scheduling (`call_from_thread`) call sites; method
definitions are at higher line numbers. Verify during pre-impl.

**Recording format for each site (add as a code comment at the scheduling site):**

```python
# _mount_emoji: inspected response_flow.py:<actual_line>; calls <actual_call> only
# → OUT OF SCOPE (no _prose_log.write* call) / IN SCOPE (routes through _apply_write_to_log)
```

**Step 5 — Trailing-word duplicate (`behavior\nbehavior`).** This is a
distinct sub-case from the emoji race. The symptom (`behavior\nbehavior`)
suggests a content chunk was re-emitted after a line was already committed.
Investigate as a separate root cause before adding any guard:

1. First confirm whether the Step 3 idempotency fix resolves this symptom. If
   the trailing word is being re-emitted via a late-arriving write, the
   mutate-or-drop helper will handle it without any additional guard.
2. If the symptom persists after Step 3, locate where the trailing word is
   re-emitted. It may be a distinct feed-loop bug (e.g., a buffer that isn't
   reset after a line commit). Do NOT add a blanket empty-line filter at the
   commit site — empty lines are semantically meaningful in Markdown (paragraph
   breaks) and an unconditional `if not plain_str.strip(): return` guard would
   suppress them.
3. If after investigation the cause is confirmed to be a double-`\n` with no
   intervening content, locate the chunk/line accumulator variable in `feed()`
   or `_commit_lines()` — the buffer that accumulates content before a `\n`
   causes a commit. Add a guard at the point where that buffer is flushed:
   `if not accumulated_chunk.strip(): return  # skip empty flush`. This is a
   single targeted site, not the generic `_prose_log.write*` commit path.
   Add a comment naming the buffer variable and the condition.

### Behaviour table

| Scenario | Expected outcome |
|----------|-----------------|
| Emoji mount fires synchronously (before line `\n`) | Handled by `_write_prose_inline_emojis()`; no late path triggered |
| Late-arriving write fires while line still uncommitted | Not expected in practice: `committed_idx` is captured at commit time (after `\n`), so by the time any callback fires, the line is already committed. If this case occurs, `committed_idx < len(_log_texts)` is True and the callback updates the just-committed entry in place. |
| Late-arriving write fires after line committed (in-scope site) | `_apply_write_to_log(committed_idx, …)` updates entry, rewrite `_prose_log`; `len(_log_texts)` unchanged |
| Late-arriving write fires after `_prose_log` cleared | `logical_index >= len(_log_texts)` → dropped; debug log emitted; no new entry |
| Two late-arriving writes on the same logical line | Both call `_apply_write_to_log(committed_idx, …)` in order; each replaces the prior entry (last-write-wins); total line count unchanged |
| Trailing-word duplicate (`behavior\nbehavior` symptom) | Investigate root cause; if a late-arriving write, Step 3 handles it; if a feed-loop bug, fix separately without a blanket empty-line guard |

### Tests (8)

| Class | Test name | Asserts |
|-------|-----------|---------|
| `TestEmojiMountTiming` | `test_emoji_mount_before_promotion_mutates_live_line` | `len(_log_texts) == 0`; uncommitted buffer updated (content check) |
| | `test_emoji_mount_after_promotion_mutates_log_no_append` | `len(_log_texts) == N`; `_log_texts[committed_idx].plain` contains the updated content |
| | `test_emoji_mount_after_log_cleared_is_dropped` | `len(_log_texts) == 0` after clear; `_log.debug` called once; `_log.warning` NOT called |
| | `test_two_emoji_mounts_on_same_line_no_duplication` | `len(_log_texts) == N`; `_log_texts[committed_idx]` reflects the **last** mount (last-write-wins); `len == N` not N+1 or N+2 |
| `TestMathImageMountTiming` | `test_math_image_mount_after_promotion_mutates_log_no_append` | `len(_log_texts) == N`; `_log_texts[committed_idx].plain` contains the math content |
| `TestTrailingChunkBehavior` | `test_trailing_word_chunk_after_line_commit_does_not_duplicate` | See repro below; `len(_log_texts) == 1` (not 2) |
| `TestRepro` | `test_repro_bbc_bullet_duplication_red_then_green` | `len(_log_texts) == 1`; `_log_texts[0].plain != ""` |
| `TestLineIdInvariant` | `test_line_id_assigned_unique_per_logical_line` | After N commits, `len(_log_texts) == N`; `_log_texts[i]` is non-empty for each i |

**Repro sequence for `test_repro_bbc_bullet_duplication_red_then_green`:**

```
Test steps (using SchedulerMock to control call_from_thread timing):

1. renderer.feed("• Keir Starmer / Labour got COOKED in local elections :cooked_food:")
   → emoji ref extracted; SchedulerMock.call_from_thread queues the late-arriving write.
   → No commit yet (no \n); len(renderer._log_texts) == 0.

2. renderer.feed("\n")
   → Line committed: _log_texts[0] = Text("...elections "), _logical_index = 1.
   → len(renderer._log_texts) == 1.

3. scheduler.trigger_all()  — fires the queued late-arriving write.
   BEFORE FIX: write appends new line → len(_log_texts) == 2  (BUG).
   AFTER FIX:  _apply_write_to_log(0, updated_text) → len(_log_texts) == 1,
               _log_texts[0] contains the updated content.

Assertions:
  assert len(renderer._log_texts) == 1
  assert renderer._log_texts[0].plain != ""   # not an empty duplicate
```

**Repro sequence for `test_trailing_word_chunk_after_line_commit_does_not_duplicate`:**

```
Test steps (using SchedulerMock):

1. renderer.feed("villain behavior")
   → Content buffered; no commit yet; len(renderer._log_texts) == 0.

2. renderer.feed("\n")
   → Line committed: _log_texts[0] = Text("villain behavior"), _logical_index = 1.
   → len(renderer._log_texts) == 1.

3. renderer.feed("behavior")   # trailing word re-emitted (the observed symptom)
   → If unfixed: appends or re-commits → len(_log_texts) == 2 (BUG).

4. scheduler.trigger_all()  — fire any pending late-arriving writes.
   AFTER FIX (Step 3 handles it OR separate guard):
   len(renderer._log_texts) == 1.

Assertions:
  assert len(renderer._log_texts) == 1

Note: this test starts RED. If Step 3 alone resolves it (the "behavior" re-emit
is a late-arriving write), the test goes GREEN after implementing _apply_write_to_log.
If it remains RED after Step 3, investigate the feed-loop as per Step 5.
```

---

## Implementation order

1. **Pre-impl:** Resolve all four prerequisite items (copy-on-write, audit
   scope, commit sites, trailing-word root cause). Record findings. The fallback
   strategy is always `_log_plains` + clear+rewrite.
2. Add `_logical_index`, `_log_texts`, `_log_plains` to renderer; wire into
   the commit site and all `clear()` / reset paths. No behaviour change yet.
3. Add `SchedulerMock` (see below) to the test file.
4. Write all 8 tests; confirm the 2 repro tests fail on HEAD.
5. Implement `_apply_write_to_log`; route in-scope late-arriving callbacks
   through it. Run `test_trailing_word_chunk_after_line_commit_does_not_duplicate`;
   if still RED, apply the targeted guard per Step 5 investigation.
6. Run targeted suites: `test_response_flow_no_duplication.py`,
   `test_renderer_registry_streaming.py`, `test_tool_body_renderer_regression.py`.

**Success criteria:** All 8 new tests pass (count AND content assertions: both
`len(_log_texts) == expected` and content of the updated entry verified). No
regressions in targeted suites.

---

## Test file layout

```python
# tests/tui/test_response_flow_no_duplication.py

class TestEmojiMountTiming: ...     # 4 tests
class TestMathImageMountTiming: ... # 1 test
class TestTrailingChunkBehavior: .. # 1 test
class TestRepro: ...                # 1 test
class TestLineIdInvariant: ...      # 1 test
# Total: 8 tests
```

Tests use a stubbed `_prose_log` and `SchedulerMock` so `call_from_thread`
callbacks can be triggered synchronously in either order relative to line
promotion. No real Textual app, no `run_test` / pilot.

**`SchedulerMock` stub:**

```python
class SchedulerMock:
    def __init__(self):
        self.pending: list[tuple] = []
        self.call_args_list: list[tuple] = []  # for assertion on args

    def call_from_thread(self, fn, *args, **kwargs):
        self.pending.append((fn, args, kwargs))
        self.call_args_list.append((fn, args, kwargs))

    def trigger_all(self):
        for fn, args, kwargs in self.pending:
            fn(*args, **kwargs)
        self.pending.clear()
```

Patch `self.app.call_from_thread` with `scheduler.call_from_thread` in test
setup. Provide a minimal `app` stub with `_thread_id = threading.get_ident()`
so any thread-identity guards in the renderer pass correctly.

**Stubbed `_prose_log` interface required:**
- `write(text: Text) -> None` — records the call; does not render.
- `write_with_source(styled: Text, plain: str) -> None` — records the call.
- `clear() -> None` — resets internal call log.
- `call_count` property — number of `write*` calls since last `clear()`.
