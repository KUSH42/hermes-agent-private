# OSC writer SVC3-8 contract enforcement Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-16
**Branch base:** `feat/textual-migration`
**Addresses:** TUI audit T1; app+widgets H4, M7
**Test file:** `tests/tui/test_osc_writer_enforcement.py`
**Estimated tests:** 8

---

## Summary

`_osc_writer.write_osc(seq, app=...)` is the canonical serialized escape-sequence writer (SVC3-8). Five call sites bypass it with raw `os.write` / `sys.stdout.write`, risking interleaved sequences during concurrent image transmission + clipboard copy + progress reporting. This spec migrates every bypassing site to `write_osc` and adds an invariant gate that flags new bypasses.

---

## OSC-1 — Migrate `osc52.copy_to_clipboard` to canonical writer

### Problem
`hermes_cli/tui/osc52.py:93` writes OSC52 clipboard escape sequence via `os.write(sys.stdout.fileno(), seq.encode("ascii"))` outside any lock. Module-level function called from app + clipboard service.

### Fix
Accept an optional `app=None` kwarg. Control flow is **conditional, not try/except**:

```python
if app is not None:
    _osc_writer.write_osc(seq, app=app)
else:
    _log.debug("osc52 raw fallback")
    os.write(sys.stdout.fileno(), seq.encode("ascii"))
```

Do NOT use a `try/except` to switch paths — if `write_osc` raises (e.g. writer is shut down), that is an unexpected error and should propagate so it is visible.

### Tests
- `test_copy_to_clipboard_uses_write_osc_when_app_given` — patch `_osc_writer.write_osc`; call `copy_to_clipboard(text, app=mock_app)`; assert `write_osc` was called exactly once and that the positional `seq` argument contains the OSC52 escape prefix (`\x1b]52;`). Assert `os.write` was NOT called.
- `test_copy_to_clipboard_falls_back_to_raw_when_no_app` — call `copy_to_clipboard(text, app=None)`; patch `os.write` and assert it was called once with the UTF-8 / ASCII-encoded OSC52 sequence; also assert `_log.debug` was called with a message containing `"raw fallback"`. Do NOT assert `write_osc` was called (it must NOT be called).

---

## OSC-2 — Migrate `kitty_graphics` probe + sentinel writes

### Problem
`hermes_cli/tui/kitty_graphics.py:190` (sentinel write) and `:240` (probe). Both raw stdout, no lock.

### Fix
Apply the same conditional pattern as OSC-1 (not try/except) to the two affected functions in `kitty_graphics.py`:

- **Sentinel write** (line ~190) — the function that writes the APC/kitty sentinel. Add `app=None` kwarg; if `app is not None` call `write_osc(seq, app=app)`, else call existing `os.write` path.
- **Probe** (line ~240) — the module-level terminal-capability probe function. Add `app=None` kwarg; always `app=None` at its call sites during startup, so it always takes the raw `os.write` path. Add an exemption comment at the raw-write line: `# il-osc-exempt: startup — no app handle exists during terminal capability probe`.

If the exact function names differ from "sentinel write" / "probe" (look for the functions containing the lines at ~190 and ~240 respectively), apply the pattern to those functions.

### Tests
- `test_probe_uses_writer_when_app_present` — call the sentinel-write and probe functions with a mock `app`; patch `_osc_writer.write_osc` and assert it was called at least once with the sentinel sequence; assert `os.write` was NOT called.
- `test_probe_raw_fallback_early_boot` — call the probe function with `app=None`; patch `os.write` and assert it was called at least once; assert `_osc_writer.write_osc` was NOT called. Asserts the early-boot path is preserved unchanged.

---

## OSC-3 — Migrate `InlineImage._emit_raw` (TGP)

### Problem
`hermes_cli/tui/widgets/inline_media.py:373-376` writes terminal-graphics-protocol transmission sequences via `sys.stdout.write` then `flush()`. High volume (per-image, can be 50+ KB per frame for large images). Single biggest bypasser of WriterThread serialization.

### Fix
Replace `sys.stdout.write(seq); sys.stdout.flush()` with `write_osc(seq, app=self.app)`. Widget always has `self.app` during normal operation; no conditional fallback needed. If `write_osc` raises (e.g. app is tearing down), let the exception propagate — `_emit_raw` is already called from a worker context whose top-level handler will log it.

### Tests
- `test_inline_image_emit_routes_through_write_osc` — patch `_osc_writer.write_osc`; mount `InlineImage` in a Textual pilot; call `widget._emit_raw(seq)` where `seq` is a synthetic TGP sequence string; assert `write_osc` was called exactly once with that sequence as first positional argument. Assert `sys.stdout.write` was NOT called.
- `test_concurrent_inline_image_emits_serialized` — fire two `_emit_raw` calls simultaneously from two Python threads (use `threading.Barrier` to synchronise launch); capture all `write_osc` calls via a list-appending mock; assert `len(calls) == 2` and that no two calls overlap (i.e. the mock is called sequentially — achieved by virtue of `write_osc` being called from the serialized WriterThread, so the mock records calls in FIFO order without interleaving). Do NOT assert a specific ordering of thread 1 vs thread 2; assert only that exactly two complete calls were recorded and that the mock was never entered re-entrantly (use a threading.Lock inside the mock to detect concurrent entry and fail if lock was already held).

---

## OSC-4 — Migrate `app._write_osc` body

### Problem
`hermes_cli/tui/app.py:1392-1402` acquires `self._osc_lock`, then calls `os.write` directly. The `_osc_lock` is redundant if you use `write_osc` (already serialized via WriterThread) and insufficient because OSC-1/2/3 sites bypass the lock entirely.

### Fix
Replace body of `app._write_osc` (lines 1392-1402) with `write_osc(seq, app=self)`. Before deleting `self._osc_lock`:

1. `grep -n "_osc_lock"` in `app.py` to find all references (expected: the `__init__` assignment and the `acquire`/`release` inside `_write_osc`). Delete every reference found — if any other method references `_osc_lock`, delete that usage too and note it as a surprise in the commit message.
2. Delete the `self._osc_lock = threading.Lock()` (or equivalent) line in `__init__`.

### Tests
- `test_app_write_osc_routes_through_writer` — patch `_osc_writer.write_osc`; instantiate or mock `HermesApp`; call `app._write_osc(seq)` with a synthetic sequence string; assert `write_osc` was called exactly once with that sequence as first positional argument. Assert `os.write` was NOT called.
- `test_osc_lock_removed` — `assert not hasattr(app, "_osc_lock")` (regression gate).

---

## OSC-5 — Invariant gate: no raw `os.write(fd, ...)` or `sys.stdout.write(...)` for OSC/ESC sequences

### Problem
New code can re-introduce bypasses silently.

### Fix
Add gate to `tests/tui/test_invariants.py`:
```python
def test_no_raw_osc_writes_outside_writer():
    # Recursively scan all hermes_cli/tui/**/*.py (including subdirectories)
    # for sys.stdout.write or os.write calls.
    # Flag any occurrence NOT inside _osc_writer.py and NOT carrying a
    # same-line or immediately-preceding-line comment matching:
    #   # il-osc-exempt: <known_keyword>
    # Known keywords: "startup", "detached", "unavailable", "safe to skip",
    #   "expected", "intentional", "teardown safe"
```

#### Known exempt sites (must be tagged `# il-osc-exempt: <keyword>` in the same commit as the gate)

| File | Line (approx) | Raw-write call | Exempt keyword | Reason |
|---|---|---|---|---|
| `hermes_cli/tui/kitty_graphics.py` | ~240 | `os.write(sys.stdout.fileno(), ...)` probe | `startup` | No app handle exists at probe time; raw write is the only option |
| `hermes_cli/tui/_osc_writer.py` | (whole file) | All raw writes | allowed file — excluded from scan scope entirely |  |

All other raw-write occurrences (at `osc52.py:93`, `kitty_graphics.py:190`, `inline_media.py:373-376`, `app.py:1392-1402`) must be **migrated** by OSC-1 through OSC-4 before the gate is committed; they must produce zero hits.

Test helper sites in `tests/` are excluded from the scan scope (gate scans `hermes_cli/tui/` only).

### Tests
- Embedded in the gate itself (lives in `test_invariants.py`).

---

## Implementation order

1. OSC-5 gate FIRST (red), then migrate OSC-1, OSC-2, OSC-3, OSC-4 to make gate green.
2. Verify `tests/tui/test_osc_writer_enforcement.py` + `tests/tui/test_inline_media*.py` pass. (`test_image_bar*.py` is not directly affected; run only if `inline_media.py` changes cause import errors there.)

## Test file layout

```python
# tests/tui/test_osc_writer_enforcement.py
class TestOSC1: ...  # 2 tests
class TestOSC2: ...  # 2 tests
class TestOSC3: ...  # 2 tests
class TestOSC4: ...  # 2 tests
# Total: 8
# OSC-5 invariant lives in test_invariants.py
```
