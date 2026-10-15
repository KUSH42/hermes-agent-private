# response_flow — R-B1 Follow-Up: Production Dup Root-Cause Instrumentation Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** R-B1 follow-up (residual production duplication after 7bc00e7b5 merge)
**Test file:** `tests/tui/test_response_flow_dup_instrumentation.py`
**Estimated tests:** 12

---

## Summary

The R-B1 fix (commit 70b10999d, merged 7bc00e7b5) added idempotent late-write
scaffolding (`_logical_index` / `_log_texts` / `_log_plains` /
`_commit_to_log` / `_apply_write_to_log`) and made the synthetic Step 3
duplicate-line repro go GREEN. Two production symptoms remain unresolved:

1. **BBC-bullet emoji duplicate**: original screenshots show a prose line
   duplicated alongside an inline emoji. Audit confirmed `_mount_emoji` is
   mount-only (does not call `_prose_log.write*`), so it cannot be the
   write-side culprit. The actual write that produced the dup remains
   unidentified.
2. **`behavior\nbehavior` trailing-word duplicate**: Step 5 of the original
   spec instructed investigation only if Step 3's synthetic repro stayed RED.
   It went GREEN, but the synthetic repro does not exercise the real feed
   loop — it bypasses `feed` / `process_line` / `_block_buf.flush` /
   `_flush_block_buf`. The production bug may still reproduce through one of
   those paths.

This follow-up does **not** add another fix. It adds structured logging at
every `_commit_to_log` and `_apply_write_to_log` call site, plus a guarded
production-trace dump path, so the *next* live reproduction reveals which
call site emitted the duplicate. The new `_log_texts` invariant
(`len(_log_texts) == _logical_index`) is now machine-checkable, which makes
this instrumentation cheap and low-risk.

Out of scope: any change to `_commit_to_log` / `_apply_write_to_log` /
`_sync_prose_log` semantics. Out of scope: speculative fixes for paths not
yet evidenced by a real trace.

---

## I-1 — Structured commit-site logging

### Problem

`_commit_to_log` is called from 9 sites
(`hermes_cli/tui/response_flow.py:779, 1533, 1542, 1585, 1595, 1633,
1713, 1717, 1750`). A tenth commit site exists at line 1377 inside
`_write_prose_inline_emojis`, but it performs a direct three-step append
(`_log_texts.append` / `_log_plains.append` / `_logical_index += 1`) that
bypasses `_commit_to_log`; that site is **not** covered by `_dup_trace`
(adding `_commit_to_log` there is out of scope — it would change
`write_inline` semantics).

When a duplicate appears in production, there is no log
record correlating which site produced which `_logical_index`. We cannot
distinguish:

- Two commits at the same site for the same plain text (the actual bug
  shape), from
- One commit + one late `_apply_write_to_log` re-rendering an existing slot
  (correct behaviour), from
- A `_block_buf.flush()` re-emitting a line that was already committed
  through `process_line`.

### Fix

Add a single private helper `_dup_trace(site: str, plain: str)` and call it
from every `_commit_to_log` call site. Helper is gated on a class-level
`_DUP_TRACE_ENABLED` boolean (default `False`); when enabled, it logs at
DEBUG with a stable schema:

```python
# response_flow.py — near other class constants
_DUP_TRACE_ENABLED: bool = False  # flip True via env or test fixture

def _dup_trace(self, site: str, plain: str) -> None:
    if not self._DUP_TRACE_ENABLED:
        return
    snippet = plain[:60].replace("\n", "\\n")
    _log.debug(
        "dup_trace site=%s logical_index=%d len_texts=%d plain=%r",
        site,
        self._logical_index,
        len(self._log_texts),
        snippet,
    )
```

Wire one call per site immediately *before* each `_commit_to_log` call. The
`site` token is a short stable string that identifies the call site. The
site catalogue lives as a module-level constant to keep names canonical:

```python
_DUP_TRACE_SITES: tuple[str, ...] = (
    "prose_main",          # L779  _write_prose
    "prose_separator",     # L1533 _render_footnote_section — divider line
    "footnote_ref",        # L1542 _render_footnote_section — superscript + body
    "math_sync_unicode",   # L1585, L1595 _flush_math_block sync fallback
    "math_unicode_late",   # L1633 _mount_math_unicode (late via call_from_thread)
    "ansi_block_fallback", # L1713 _flush_code_fence_buffer — mount failed, multi-line
    "ansi_block_single",   # L1717 _flush_code_fence_buffer — single-line prose path
    "hr",                  # L1750 _emit_rule
)
```

Note: L1585 and L1595 are two branches of the same sync-unicode path in
`_flush_math_block`; both use site `"math_sync_unicode"` since they are
functionally equivalent for diagnostic purposes.

### Behavior table

| Mode | `_DUP_TRACE_ENABLED` | Behaviour |
|------|----------------------|-----------|
| Production default | `False` | `_dup_trace` is a noop; no log spam, no perf impact |
| Diagnostic (env `HERMES_DUP_TRACE=1` flips it on at engine init) | `True` | One DEBUG line per commit |
| Test | set in fixture | Asserted via captured log records |

Activation via env var must happen in `__init__`, not at module import, so
flipping the env between sessions does not require a restart of any module
already imported. The `__init__` assignment creates an instance-level
shadow of the class default:

```python
# Inside ResponseFlowEngine.__init__, after _init_fields():
self._DUP_TRACE_ENABLED = os.environ.get("HERMES_DUP_TRACE") == "1"
```

### Tests (5)

- `test_dup_trace_disabled_by_default_emits_no_logs` — engine ctor with
  default; commit a line; assert zero DEBUG records with `dup_trace`.
- `test_dup_trace_env_var_enables_at_init` — set `HERMES_DUP_TRACE=1`;
  instantiate engine; call `eng._write_prose(Text("hi"), "hi")` (routes
  through `_commit_to_log` with site `"prose_main"`); assert exactly one
  DEBUG record with `site=prose_main` and `logical_index=0` (pre-commit
  value at trace time) and `len_texts=0`.
- `test_dup_trace_records_every_known_site` — enable trace; trigger
  `prose_main`, `prose_separator`, `footnote_ref`, `math_sync_unicode`,
  `ansi_block_fallback`, `ansi_block_single`, and `hr` paths; assert each
  canonical site name appears at least once across the captured records.
  (`math_unicode_late` requires `call_from_thread` and is excluded from
  this synchronous test; it is implicitly exercised via
  `test_dup_trace_env_var_enables_at_init` through the sync fallback.)
- `test_dup_trace_site_strings_subset_of_catalogue` — collect all `site`
  strings from a feed-loop run; assert they are all members of
  `_DUP_TRACE_SITES`.
- `test_dup_trace_logical_index_matches_len_texts_before_commit`
  — for every captured record, `logical_index == len_texts` (records
  capture pre-commit state, since `_dup_trace` fires immediately *before*
  `_commit_to_log`; at that point both counters equal N, the slot not yet
  allocated).

---

## I-2 — Invariant guard with optional dump on violation

### Problem

The R-B1 fix introduced an invariant: after every primary commit,
`len(_log_texts) == _logical_index` and `len(_log_plains) ==
_logical_index`. Today this is implicit. If a future regression causes a
miss-increment at any site, we discover it only when a downstream
`_apply_write_to_log` index goes out of range — and even then the warning
is generic.

### Fix

Add a single `_assert_log_invariant(site: str)` helper called from inside
`_commit_to_log` and `_apply_write_to_log`. On violation it logs at WARNING
(not exception — we do not want to crash the TUI) with site, expected,
and actual. Guarded by the same `_DUP_TRACE_ENABLED` flag plus a separate
always-on cheap length-equality check.

```python
def _assert_log_invariant(self, site: str) -> None:
    # Always-on cheap parity check.
    if len(self._log_texts) != len(self._log_plains):
        _log.warning(
            "log_invariant_violation site=%s len_texts=%d len_plains=%d",
            site,
            len(self._log_texts),
            len(self._log_plains),
        )
    # Logical index parity (after a commit, indices match).
    if self._DUP_TRACE_ENABLED:
        if len(self._log_texts) != self._logical_index:
            _log.warning(
                "log_index_violation site=%s logical_index=%d len_texts=%d",
                site,
                self._logical_index,
                len(self._log_texts),
            )
```

Call from `_commit_to_log` *after* the append+increment, and from
`_apply_write_to_log` after the in-range clear+rewrite loop (lines
750-755) — the path that mutates `_log_texts`/`_log_plains` and replays
all writes. Do NOT call it from the out-of-range else branch (lines
757-768); that path makes no state change and has nothing to validate.

### Tests (3)

- `test_invariant_guard_no_warning_on_clean_commits` — feed a 50-line
  fixture; assert zero WARNING records with `log_invariant_violation` or
  `log_index_violation`.
- `test_invariant_guard_warns_on_manually_desynced_lists` — enable trace;
  manually append one entry to `_log_texts` without bumping
  `_logical_index`; call `_commit_to_log`; assert one
  `log_index_violation` WARNING.
- `test_invariant_guard_always_on_check_runs_when_trace_disabled` —
  trace disabled; manually desync `_log_texts` vs `_log_plains`; call
  `_commit_to_log`; assert `log_invariant_violation` WARNING fires.

---

## I-3 — Real-feed-loop duplicate-line probe

### Problem

The Step 3 synthetic repro from the original R-B1 spec went GREEN by
calling `_commit_to_log` directly. Production duplicates may originate
from the real feed pipeline: `feed → _commit_lines → process_line →
_flush_block_buf → _block_buf.flush() → re-emit`. We have no test
exercising the full feed loop with assertions on `_log_plains` content.

### Fix

Add a test class `TestFeedLoopNoDuplication` that drives `feed()` with
realistic chunked input shapes (single-byte streaming, mid-token splits,
trailing-word boundaries) and asserts after each `feed` call:

- `len(set(_log_plains)) == len(_log_plains)` for the prose subset (after
  filtering known-legitimate repeats like blank `""` separators), OR
- `_log_plains` matches a precomputed expected-list fixture exactly.

Use the second form; it catches both duplication and ordering bugs.

```python
def test_feed_one_byte_at_a_time_no_duplicate_trailing_word():
    eng, _, _ = _make_engine_with_stubs()  # from conftest (see Test file layout)
    text = "expected behavior\nactual behavior\n"
    for ch in text:
        eng.feed(ch)
    eng.flush()
    assert eng._log_plains == ["expected behavior", "actual behavior"]
```

### Tests (4)

- `test_feed_one_byte_at_a_time_no_duplicate_trailing_word` — as above.
- `test_feed_split_at_newline_boundary_no_duplicate` — chunks `"foo\n"`,
  `"bar\n"`; assert `_log_plains == ["foo", "bar"]`.
- `test_feed_split_mid_token_no_duplicate` — chunks `"hel"`, `"lo\nwor"`,
  `"ld\n"`; assert `_log_plains == ["hello", "world"]`.
- `test_feed_block_buf_flush_does_not_re_emit_committed_line` — use a
  panel stub where `_mount_nonprose_block` raises `Exception` (forcing the
  L1712-1713 prose fallback); feed a fenced block followed by an immediate
  non-block line; assert each fence-body line appears exactly once in
  `_log_plains` (mount-failure path is the only route by which fence lines
  enter `_log_plains` — when mount succeeds they are not tracked there, so
  a stub that succeeds cannot test this invariant).

---

## Implementation order

1. **I-1** first — pure additive logging; no semantic change. Cannot
   regress existing behaviour. Site catalogue lands the canonical names.
2. **I-2** second — depends on I-1's `_DUP_TRACE_ENABLED` flag and site
   catalogue.
3. **I-3** last — uses I-1/I-2 helpers in assertions; if a probe test goes
   RED, that is the live root cause and triggers a *separate* fix spec.

---

## Test file layout

```python
# tests/tui/test_response_flow_dup_instrumentation.py

class TestDupTraceLogging: ...           # 5 tests (I-1)
class TestInvariantGuard: ...            # 3 tests (I-2)
class TestFeedLoopNoDuplication: ...     # 4 tests (I-3)
# Total: 12 tests
```

All tests instantiate `ResponseFlowEngine` via `_make_engine_with_stubs()`
(returns `(engine, prose_log_stub, scheduler)` where `scheduler` is a
`SchedulerMock` that fires `call_from_thread` callbacks synchronously —
useful for I-3 tests that exercise late-arriving math commits) and
`ProseLogStub`, both defined in
`tests/tui/test_response_flow_no_duplication.py`. If not
already on `sys.path` / importable from a shared conftest, copy or
re-export them. No full Textual app run; no DOM mount.
Capture logs via `caplog.at_level(logging.DEBUG, logger="hermes_cli.tui.response_flow")`.

---

## Non-goals

- No change to `_commit_to_log` / `_apply_write_to_log` / `_sync_prose_log`
  semantics.
- No new fix for the BBC-bullet or `behavior\nbehavior` symptoms; this
  spec only instruments. A real reproduction in I-3 or in a captured
  production log under I-1 will trigger a separate fix spec.
- No change to default production behaviour: `_DUP_TRACE_ENABLED` is
  `False` unless `HERMES_DUP_TRACE=1` is set.

---

## Definition of done

- 12 tests green on targeted run
  (`pytest tests/tui/test_response_flow_dup_instrumentation.py`).
- Existing 9 tests in `test_response_flow_no_duplication.py` still green.
- IL-* invariant gates unaffected (no concept-doc surface touched).
- Manual smoke: set `HERMES_DUP_TRACE=1`, run TUI for one prompt, confirm
  DEBUG records appear in `tui-suite.log` with the expected schema. Unset,
  confirm no records.
