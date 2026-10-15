# Copy — Truthful Outcome Feedback Spec (SPEC-CP-FEEDBACK)

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** CP-BHV-1, CP-BHV-2 (audit `AUDIT_imagebar_paste_drop_2026-05-09.md`)
**Test file:** `tests/tui/test_copy_feedback.py`
**Estimated tests:** ~10

---

## Summary

`copy_text_with_hint` flashes `"⎘  N chars copied"` unconditionally — even
when OSC 52 silently truncated the payload, even when xclip subprocess
failed and `set_status_error` already fired a contradictory `"copy failed"`
message. Replace the `bool` outcome of `osc52.write` with a structured
`CopyResult` so callers compose accurate hints. When all channels fail,
no positive flash; when truncation happened, the hint says so.

**Out of scope:** CP-BHV-3 (thread safety of `os.write` from `@work(thread=True)` paths) is tracked separately under SPEC-CP-CHANNELS and is not addressed here.

---

## CP-FB-1 — `CopyResult` dataclass

### Problem

```python
# osc52.py:24
def write(text: str) -> bool:
    raw = text.encode("utf-8", errors="replace")
    if len(raw) > _MAX_RAW_BYTES:
        _log.warning("OSC 52 payload truncated: %d → %d", len(raw), _MAX_RAW_BYTES)
        raw = ...
    ...
    return True
```

Caller has no way to know if truncation happened, only success/failure.

### Fix

```python
# osc52.py
from dataclasses import dataclass

@dataclass(frozen=True)
class CopyResult:
    success: bool
    bytes_written: int
    bytes_input: int
    truncated: bool

    @property
    def truncation_ratio(self) -> float:
        # Returns the fraction of input bytes that were written.
        # Returns 1.0 when bytes_input == 0 (empty string; nothing to truncate).
        return self.bytes_written / self.bytes_input if self.bytes_input else 1.0


def write(text: str) -> CopyResult:
    input_bytes = text.encode("utf-8", errors="replace")
    truncated = len(input_bytes) > _MAX_RAW_BYTES
    raw = input_bytes
    if truncated:
        _log.warning("OSC 52 payload truncated: %d → %d", len(input_bytes), _MAX_RAW_BYTES)
        raw = input_bytes[:_MAX_RAW_BYTES].decode("utf-8", errors="ignore").encode("utf-8")
    b64 = base64.b64encode(raw).decode("ascii")
    seq = f"\033]52;c;{b64}\a"
    if os.environ.get("TMUX"):
        seq = f"\033Ptmux;\033{seq}\033\\"
    try:
        os.write(sys.stdout.fileno(), seq.encode("ascii"))
        return CopyResult(success=True, bytes_written=len(raw), bytes_input=len(input_bytes), truncated=truncated)
    except OSError:
        # OSC 52 write failures are best-effort; log and report failure to caller.
        _log.debug("OSC 52 write failed", exc_info=True)
        return CopyResult(success=False, bytes_written=0, bytes_input=len(input_bytes), truncated=False)
```

### Tests (3)

- `test_osc52_write_returns_copyresult_success_no_truncation` — asserts `result.success is True`, `result.truncated is False`, `result.bytes_written == result.bytes_input` for a short ASCII string.
- `test_osc52_write_returns_copyresult_truncated` — feeds a string of `_MAX_RAW_BYTES + 1000` bytes; asserts `result.truncated is True`, `result.bytes_written <= _MAX_RAW_BYTES` (UTF-8 boundary stripping may produce slightly fewer bytes), `result.success is True`.
- `test_osc52_write_returns_copyresult_fd_failure` — patches `os.write` to raise `OSError`; asserts `result.success is False`, `result.bytes_written == 0`, `result.truncated is False`, and `_log.debug` was called with `exc_info=True`.

---

## CP-FB-2 — Per-channel outcome aggregation in `copy_text_with_hint`

### Problem

`services/theme.py:329` — `ThemeService.copy_text_with_hint` runs OSC 52 +
Textual + xclip and flashes `"⎘  N chars copied"` on every call, even when
each path failed. The xclip `on_error` callback fires
`self.set_status_error("copy failed: ...")` (same method, `services/theme.py:~358`)
which then races with the unconditional positive flash, producing two
contradictory status updates. The xclip result is never propagated back to
influence the flash.

### Fix

`copy_text_with_hint` (in `ThemeService`, `services/theme.py`) is refactored
to collect `CopyResult` outcomes per channel, then delegate to a new
`_dispatch_copy_feedback` helper. Both methods live on `ThemeService`; `self`
is the `ThemeService` instance. The flash is routed through
`self._svc_feedback.flash_hint(key=..., message=..., priority=...)` using
the `flash_hint` signature established by SPEC-HB1 (`key=` and `priority=`
are confirmed; `message=` is the text kwarg). Two new `HINT_KEY_*` constants
must be added to `services/feedback.py`: `HINT_KEY_COPY_OK = "copy-ok"` and
`HINT_KEY_COPY_TRUNCATED = "copy-truncated"`. The error path calls
`self._svc_feedback.set_status_error(...)`.

The xclip path is async (subprocess via `safe_run`). `safe_run` callbacks fire
on the Textual event loop thread (posted via `app.call_from_thread`
internally), so `sync_outcomes` — which is fully populated before `safe_run`
is called — is safe to read from within the closures. Feedback dispatch is
moved into the `on_success` / `on_error` callbacks so it fires after the
subprocess completes. OSC52 and Textual channels are synchronous and appended
to `sync_outcomes` before `safe_run` is even invoked.

```python
# services/theme.py

def copy_text_with_hint(self, text: str) -> None:
    """Copy text via all available channels and flash a truthful outcome hint."""
    app = self.app
    app._clipboard = text
    sync_outcomes: list[CopyResult] = []

    # --- Channel 1: OSC 52 (synchronous) ---
    sync_outcomes.append(_osc52.write(text))

    # --- Channel 2: Textual copy_to_clipboard (synchronous, pyperclip) ---
    if app._clipboard_available:
        input_bytes = len(text.encode("utf-8"))
        try:
            app.copy_to_clipboard(text)
            # copy_to_clipboard has no return value; assume success when no exception.
            sync_outcomes.append(CopyResult(True, input_bytes, input_bytes, False))
        except Exception:
            _log.debug("textual copy_to_clipboard failed", exc_info=True)
            sync_outcomes.append(CopyResult(False, 0, input_bytes, False))

    # --- Channel 3: xclip fallback (async subprocess) ---
    elif app._xclip_cmd:
        char_count = len(text)
        input_bytes = len(text.encode("utf-8"))

        def _on_xclip_success() -> None:
            outcomes = sync_outcomes + [
                CopyResult(True, input_bytes, input_bytes, False)
            ]
            self._dispatch_copy_feedback(outcomes, char_count)

        def _on_xclip_error(err: str) -> None:
            _log.warning("xclip copy failed: %s", err)
            outcomes = sync_outcomes + [
                CopyResult(False, 0, input_bytes, False)
            ]
            self._dispatch_copy_feedback(outcomes, char_count)

        app.safe_run(
            [*app._xclip_cmd, "-selection", "clipboard"],
            input_text=text,
            on_success=_on_xclip_success,
            on_error=_on_xclip_error,
        )
        return  # feedback dispatched in callbacks; do not fall through

    self._dispatch_copy_feedback(sync_outcomes, len(text))


def _dispatch_copy_feedback(
    self, outcomes: list[CopyResult], char_count: int
) -> None:
    """Flash a truthful hint based on the aggregated channel outcomes."""
    if not any(o.success for o in outcomes):
        self._svc_feedback.set_status_error("copy failed — see log", auto_clear_s=2.5)
        return
    truncated = any(o.success and o.truncated for o in outcomes)
    if truncated:
        worst = min(o.truncation_ratio for o in outcomes if o.success and o.truncated)
        self._svc_feedback.flash_hint(
            # HINT_KEY_COPY_TRUNCATED must be added to the HINT_KEY_* constants
            # in services/feedback.py (SPEC-HB1 pattern).
            key="copy-truncated",
            message=f"⎘  {int(char_count * worst)}/{char_count} chars copied (truncated to terminal cap)",
            priority=2,
        )
    else:
        self._svc_feedback.flash_hint(
            # HINT_KEY_COPY_OK must be added to the HINT_KEY_* constants.
            key="copy-ok",
            message=f"⎘  {char_count} chars copied",
            priority=1,
        )
```

### Behavior table

| OSC52 | Textual (assumed-success on no-exception) | xclip | Flash text |
|-------|-------------------------------------------|-------|------------|
| ✓     | ✓                                         | n/a   | `⎘  N chars copied` |
| ✓ (trunc) | ✓                                     | n/a   | `⎘  M/N chars copied (truncated to terminal cap)` |
| ✗     | ✓                                         | n/a   | `⎘  N chars copied` |
| ✗     | ✗                                         | ✓     | `⎘  N chars copied` |
| ✗     | ✗                                         | ✗     | StatusBar: `⚠ copy failed — see log` (no positive flash) |

Note: The Textual `copy_to_clipboard` call has no return value; success is
inferred from absence of exception. This is documented as a known limitation
in the Risks section.

### Tests (5)

- `test_copy_all_success_no_truncation_flash_chars_copied` — OSC52 and Textual both return success; asserts `_svc_feedback.flash_hint` called with `key="copy-ok"` and `message` matching `"⎘  N chars copied"`.
- `test_copy_truncated_flash_includes_marker_and_ratio` — OSC52 returns truncated `CopyResult`; asserts flash `message` contains `"(truncated to terminal cap)"` and the `M/N` ratio is correct.
- `test_copy_osc52_failed_textual_succeeded_flash_positive` — OSC52 returns `success=False`; Textual path returns `success=True`; asserts `flash_hint` still fires with positive text (not `set_status_error`).
- `test_copy_all_failed_no_positive_flash_status_error_set` — all channels return `success=False`; asserts `_svc_feedback.set_status_error` called with `"copy failed — see log"` and `flash_hint` is NOT called.
- `test_copy_xclip_failure_does_not_double_message_when_osc52_succeeded` — OSC52 returns `success=True`; xclip `on_error` fires; asserts `set_status_error` is NOT called and `flash_hint` fires exactly once with positive text.

---

## CP-FB-3 — Remove duplicate xclip status_error path

### Problem

`services/theme.py:~358` — the `on_error` callback inside `copy_text_with_hint`
currently calls `self.set_status_error("copy failed: {err}")` directly, without
checking whether OSC 52 or Textual already succeeded. This produces two
contradictory status messages when OSC 52 succeeds but xclip fails, and also
prevents the aggregator (introduced in CP-FB-2) from having sole ownership of
the outcome decision.

```python
# current services/theme.py — on_error fires unconditionally
def _on_error(err: str) -> None:
    _log.warning("xclip copy failed: %s", err)
    self.set_status_error(f"copy failed: {err}", auto_clear_s=2.5)  # ← remove this line
```

### Fix

Delete the `self.set_status_error(...)` call from the xclip `on_error`
callback. The callback must only log at WARNING and push a failure
`CopyResult` into the aggregator (as shown in CP-FB-2). The log line is
preserved; the status-error side-effect is removed. The aggregator in
`_dispatch_copy_feedback` becomes the single write-site for `set_status_error`.

### Tests (2)

- `test_copy_xclip_failure_callback_does_not_set_status_error` — patches `safe_run` to invoke `on_error` synchronously; asserts `_svc_feedback.set_status_error` is NOT called during the xclip error callback itself (only the aggregator may call it).
- `test_copy_xclip_failure_logged_at_warning` — same setup; asserts `_log.warning` is called once with a message containing `"xclip copy failed"`.

---

## Implementation order

1. **CP-FB-1** first — introduces `CopyResult`; all downstream code depends on this type being available.
2. **CP-FB-3** second — strips the direct `set_status_error` side-effect from the xclip callback before CP-FB-2 wires up the aggregator; prevents a window where both the old and new error paths co-exist.
3. **CP-FB-2** last — replaces `copy_text_with_hint` body and introduces `_dispatch_copy_feedback`; depends on CP-FB-1 (`CopyResult` type) and CP-FB-3 (no competing `set_status_error` in the xclip path).

---

## Test file layout

```python
# tests/tui/test_copy_feedback.py

class TestCopyResultStruct:           # 3 tests
    test_osc52_write_returns_copyresult_success_no_truncation
    test_osc52_write_returns_copyresult_truncated
    test_osc52_write_returns_copyresult_fd_failure

class TestCopyAggregator:             # 5 tests
    test_copy_all_success_no_truncation_flash_chars_copied
    test_copy_truncated_flash_includes_marker_and_ratio
    test_copy_osc52_failed_textual_succeeded_flash_positive
    test_copy_all_failed_no_positive_flash_status_error_set
    test_copy_xclip_failure_does_not_double_message_when_osc52_succeeded

class TestXclipNoStatusErrorBypass:   # 2 tests
    test_copy_xclip_failure_callback_does_not_set_status_error
    test_copy_xclip_failure_logged_at_warning

# Total: 10 tests
```

All tests use `unittest.mock.patch` and `types.SimpleNamespace` stubs for
`ThemeService`. No full app runs required — `_dispatch_copy_feedback` and
`copy_text_with_hint` are tested by calling them directly on a stub instance
with mocked `_svc_feedback` and `app`.

---

## Risks

- Caller signature change for `osc52.write` ripples; verify single in-tree
  caller (`services/theme.py:329`) and tests in `tests/tools/test_osc52.py`.
- Wave-of-error scenarios where OSC 52 partially succeeds at the terminal
  edge (e.g. tmux passthrough trimmed) cannot be detected without readback;
  spec accepts this is best-effort.
- `CopyResult.success` for the Textual path is approximated (no return value
  from `copy_to_clipboard`); document as such.
