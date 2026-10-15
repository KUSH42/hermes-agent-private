# Approval Callbacks — Fail-Closed Spec (APV-B)

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** H-APV-2 (write proceeds without consent on exception path)
**Test file:** `tests/test_approval_fail_closed.py`
**Estimated tests:** ~10

---

## Summary

Multiple approval callbacks in `cli.py` default to `"allow"` when the TUI setattr raises — including the write-file approval callback. This is a **fail-open** failure mode: any transient error in the overlay state pipeline (overlay torn down, `call_from_thread` racing teardown, etc.) silently approves the write without showing the user a prompt. This is security-relevant — combined with APV-A (overlay never paints), it explains why the write in the screenshot completed before the user could deny it: `setattr` likely succeeded but the overlay never appeared, *or* `setattr` failed silently and we fell through to a fail-open return path. APV-B closes that gap by making every approval callback default-deny on any unexpected error, with explicit logging.

---

## APV-B-1 — `_write_approval_callback` must default-deny on `setattr` failure

### Problem

`cli.py:12583-12588`:

```python
try:
    tui.call_from_thread(setattr, tui, "approval_state", state)
    _wcblog.warning("write_approval SET-OK approval_state=%r", ...)
except Exception:
    _wcblog.exception("write_approval SET-FAIL")
    return "allow"
```

If `call_from_thread` raises, the function returns `"allow"` — the write proceeds without the user ever seeing a prompt. This is exactly the failure mode the user reported ("approval overlay has never worked"). Even if the overlay rendered correctly, an exception here would silently approve.

### Fix

Return `"deny"` on the exception path. Log at WARNING (not just exception, since this is a security-relevant fail-closed event):

```python
try:
    tui.call_from_thread(setattr, tui, "approval_state", state)
except Exception:
    _wcblog.warning(
        "write_approval: failed to display approval prompt for %s — defaulting to DENY",
        path, exc_info=True,
    )
    return "deny"
```

Apply the same pattern to the `_command_approval_callback` exception block at `cli.py:12462-12464` (which currently swallows with `pass` and continues into the `while True` loop — a separate hazard since the loop will then hang on a queue that nothing will populate).

### Tests (3)

- `test_apv_b_1_setattr_exception_returns_deny` — monkeypatch `tui.call_from_thread` to raise; call `_write_approval_callback("foo.txt", "...")`; assert return is `"deny"`.
- `test_apv_b_1_setattr_exception_logs_warning` — caplog WARNING level; assert log mentions `path` and `defaulting to DENY`.
- `test_apv_b_1_command_setattr_exception_returns_deny` — same for `_command_approval_callback`.

---

## APV-B-2 — `tui is None` headless path: deny by default, opt-in allow

### Problem

`cli.py:12546-12548`:

```python
if tui is None:
    return "allow"  # headless: no TUI to show approval
```

This means batch / scripted runs always auto-approve dangerous writes. While this may be intentional, it should be gated by an explicit opt-in env var (`HERMES_HEADLESS_AUTO_APPROVE`) or config key, not silently default-allow.

### Fix

```python
if tui is None:
    # YOLO must be checked FIRST inside this block — it overrides headless-deny.
    # Without this, setting HERMES_YOLO_MODE while running headless would deny instead of allowing.
    if _os.getenv("HERMES_YOLO_MODE"):
        _log.warning("write_approval: HERMES_YOLO_MODE headless — auto-approving %s", path)
        return "allow"
    if _os.getenv("HERMES_HEADLESS_AUTO_APPROVE") or CLI_CONFIG.get(
        "approvals", {}
    ).get("headless_auto_approve", False):
        _log.warning("write_approval: headless auto-approve for %s", path)
        return "allow"
    _log.warning("write_approval: headless and no auto-approve flag — defaulting to DENY for %s", path)
    return "deny"
```

The existing `HERMES_YOLO_MODE` check at line 12550-12551 (after the `tui is None` block) remains as-is for the non-headless case (`tui is not None`). Execution is linear: when `tui is None` we enter the block and YOLO is checked first; when `tui is not None` we skip the block entirely and reach the standalone YOLO check at 12550. No ambiguity.

New config key `CLI_CONFIG["approvals"]["headless_auto_approve"]` is a boolean. Add a comment in `config.example.yaml` (or equivalent) documenting it. Do not add schema validation in this spec — just add a lookup comment.

### Tests (2)

- `test_apv_b_2_headless_no_flag_denies` — `_hermes_app = None`, no env var; assert `"deny"` returned and warning logged.
- `test_apv_b_2_headless_with_flag_allows` — set `HERMES_HEADLESS_AUTO_APPROVE=1`; assert `"allow"`.

---

## APV-B-3 — `HERMES_YOLO_MODE` must log

### Problem

`cli.py:12550-12551`:

```python
if _os.getenv("HERMES_YOLO_MODE"):
    return "allow"
```

Silent auto-approve. No audit trail for which writes were yolo'd.

### Fix

```python
if _os.getenv("HERMES_YOLO_MODE"):
    _log.warning("write_approval: HERMES_YOLO_MODE — auto-approving %s", path)
    return "allow"
```

### Tests (1)

- `test_apv_b_3_yolo_mode_logs` — env set; assert warning logged with path.

---

## APV-B-4 — Audit all `return "allow"` paths

### Problem

There are multiple `return "allow"` sites in `_write_approval_callback` and `_command_approval_callback`. Each represents a way for a write to succeed without explicit approval. They need to be enumerated and justified.

### Fix

Audit (do not code-change; this section produces a checklist) and either annotate each with a comment explaining why the early-allow is safe, or convert ambiguous ones to deny. Initial inventory:

- `cli.py:12548` — headless + no TUI (APV-B-2 fixes)
- `cli.py:12551` — yolo mode (APV-B-3 logs)
- `cli.py:12556` — path in session allowlist (legitimate; user previously chose "session")
- `cli.py:12559` — path in config write_allowlist (legitimate; user previously chose "always")
- `cli.py:12588` — setattr failure (APV-B-1 fixes)
- `cli.py:12597` — `result == "session"` (legitimate; user chose this)
- `cli.py:12602` — `result == "always"` (legitimate; user chose this)
- `cli.py:12603` — `result == "once"` (legitimate; user chose this)

After APV-B-1/2/3, every remaining `return "allow"` represents a positive user choice or a documented prior-approval.

### Tests (1)

- `test_apv_b_4_no_silent_allow_paths_remain` — annotation presence test: every `return "allow"` in `cli.py` inside `_write_approval_callback` / `_command_approval_callback` must have an inline comment on the same line matching `# apv-b: <reason>` (e.g. `# apv-b: user-chose-once`). The implementation must add these annotations to all legitimate `return "allow"` sites. The test reads the source file and asserts every `return "allow"` inside the two functions has the annotation; this is simpler and more robust than a "within N lines" window approach.

---

## APV-B-5 — Surface fail-closed denials to the user

### Problem

When fail-closed kicks in (APV-B-1, B-2), the user sees a generic tool error from the agent but has no clear signal that the overlay failed to display. They cannot distinguish "I denied it" from "the overlay broke and we denied for safety."

### Fix

Use `app._flash_hint` (or whatever the canonical flash is) to surface a transient banner:

```python
try:
    # _FLASH_WARN = 20 (matches app.py:32 _FLASH_WARN constant; hardcoded here to
    # avoid cross-module import from cli.py into hermes_cli/tui/)
    tui.call_from_thread(
        tui._flash_hint,
        "⚠ approval prompt unavailable — write denied (see log)",
        4.0,
        level=20,
    )
except Exception:
    _log.debug("write_approval: flash_hint also failed", exc_info=True)
return "deny"
```

### Tests (3)

- `test_apv_b_5_flash_hint_on_setattr_failure` — assert `_flash_hint` called with the deny message.
- `test_apv_b_5_flash_hint_failure_is_swallowed_with_log` — `_flash_hint` itself raises; assert return is still `"deny"` and debug logged.
- `test_apv_b_5_flash_message_format` — message contains "denied" and "log".

---

## Behavior table

| Condition | Old behavior | New behavior |
|---|---|---|
| TUI present, `setattr` succeeds | Show overlay → user choice | Same |
| TUI present, `setattr` raises | `return "allow"` (FAIL-OPEN) | `return "deny"` + flash + log warning |
| `tui is None`, no flag | `return "allow"` | `return "deny"` + log warning |
| `tui is None`, `HERMES_HEADLESS_AUTO_APPROVE=1` | `return "allow"` | `return "allow"` + log warning |
| `HERMES_YOLO_MODE=1` | `return "allow"` (silent) | `return "allow"` + log warning |
| Path in session allowlist | `return "allow"` | Same |
| Path in config write_allowlist | `return "allow"` | Same |
| Timeout (queue.Empty + deadline passed) | `return "deny"` | Same |

---

## Implementation order

1. **APV-B-1** first — closes the highest-risk fail-open path.
2. **APV-B-2** second — closes the headless silent-allow.
3. **APV-B-3** third — adds yolo audit logging.
4. **APV-B-5** fourth — user-facing surfacing.
5. **APV-B-4** last — audit + regex test to lock the invariant.

---

## Test file layout

```python
# tests/test_approval_fail_closed.py

class TestApvB1SetattrFailure: ...       # 3 tests
class TestApvB2HeadlessDeny: ...         # 2 tests
class TestApvB3YoloLogging: ...          # 1 test
class TestApvB4NoSilentAllow: ...        # 1 test
class TestApvB5FlashHint: ...            # 3 tests
# Total: 10 tests
```

Tests use `unittest.mock.patch` for `tui.call_from_thread`, env var manipulation, and the `caplog` fixture.

---

## Notes

- This spec touches `cli.py` only; no TUI rendering code. Can be implemented in parallel with APV-A.
- Per project rule "No bare `except Exception: pass`": every changed block conforms by either logging with `exc_info=True` or having an explicit comment.
