# TAUD-13 — Submit-Time Slash Command Validation Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** COMP-8, COMP-10
**Test file:** `tests/tui/test_submit_slash_validation.py`
**Estimated tests:** 6

---

## Summary

Two related issues at submit time:
1. `_is_known_slash_command` validates only the first token. `/skills nonsense` is accepted silently while `/skills search` and `/notreal` both produce visible hints.
2. The composer maintains two slash-command registries: `_slash_commands` (set via `populate_slash_commands` in `services/theme.py`) and `hermes_cli.commands.resolve_command` (queried at submit). They can diverge — a command appearing in completion may be flagged Unknown on submit.

---

## COMP-10 — Single source of truth

### Problem

`dispatch_input_submitted` in `services/keys.py` (line ~636) calls `_is_known_slash_command(text)`, which queries `hermes_cli.commands.resolve_command` directly. Meanwhile, `populate_slash_commands` in `services/theme.py` populates `inp._slash_commands` from `COMMAND_REGISTRY`. Both paths are in sync for built-in commands, but plugin commands registered via `register_plugin_command` update `_COMMAND_LOOKUP` immediately while `inp._slash_commands` only updates on the next `refresh_slash_commands` call. This creates a window where a plugin command appears in completion but fails the submit gate.

### Fix

Remove the direct `resolve_command` call from `_is_known_slash_command`. The function must instead read from `inp._slash_commands` (already maintained by `populate_slash_commands`). This makes the widget's own completion list the single source of truth for submit-time validation.

`iter_commands` does **not** exist in `hermes_cli.commands`. Do not add it. The widget fields `_slash_commands` and `_slash_subcommands` are already populated by `services/theme.py:populate_slash_commands` — no changes to `widget.py:on_mount` are needed.

**`set_slash_commands` callers:** Grep confirms one live external caller: `services/theme.py:populate_slash_commands` (line 273). Do **not** delete `set_slash_commands` from `input/_history.py`. The method must remain.

### Tests (3)

- `test_completion_and_submit_agree` — stub `inp._slash_commands` to contain `["/testcmd"]` and `inp._slash_subcommands` to `{}`; assert `_is_known_slash_command("/testcmd", inp)` returns `(True, None)`.
- `test_no_set_slash_commands_external_callers` — this test is **removed from scope**. The grep already confirms `set_slash_commands` has a live caller in `services/theme.py`; the method is not being deleted.
- `test_iter_commands_populates_subcommands` — removed from scope; COMP-10 no longer touches `on_mount`.

**Replacement tests (2):**
- `test_unknown_command_uses_widget_registry` — stub `inp._slash_commands = []`, call `_is_known_slash_command("/help", inp)`; assert returns `(False, "Unknown command: /help")`.
- `test_plugin_command_accepted_after_register` — stub `inp._slash_commands = ["/myplugin"]`, call `_is_known_slash_command("/myplugin", inp)`; assert returns `(True, None)`.

---

## COMP-8 — Subcommand validation at submit

### Problem

`_is_known_slash_command` in `services/keys.py` only checks `parts[0]` (the base command). `/skills nonsense` passes validation because `/skills` is known. The unknown subcommand `nonsense` is silently accepted and dispatched.

### Fix

Change `_is_known_slash_command` signature from `(text: str) -> bool` to `(text: str, inp: HermesInput) -> tuple[bool, str | None]`.

```python
# services/keys.py

def _is_known_slash_command(text: str, inp: "HermesInput") -> tuple[bool, str | None]:
    """Validate a slash command token against the widget's live registry.

    Returns (is_valid, error_message_or_None).
    Reads from inp._slash_commands and inp._slash_subcommands so the
    submit gate stays in sync with the completion overlay.
    """
    parts = text.split()
    if not parts:
        return False, None
    cmd = parts[0].lower()  # already includes leading slash, e.g. "/skills"
    known = getattr(inp, "_slash_commands", [])
    if cmd not in known:
        return False, f"Unknown command: {cmd}"
    subs = getattr(inp, "_slash_subcommands", {}).get(cmd, [])
    if subs and len(parts) > 1:
        first_sub = parts[1].lower()
        if first_sub not in subs:
            return False, f"Unknown subcommand: {first_sub}"
    return True, None
```

Key facts:
- `_slash_commands` stores entries with leading slash (e.g. `"/skills"`), matching `parts[0]` from `text.split()` when text is `"/skills search"`.
- `_slash_subcommands` keys also use leading slash (e.g. `"/skills": ["search", "browse", ...]`), matching `SUBCOMMANDS` key format set by `services/theme.py:populate_slash_commands`.
- `HermesInput` is imported under `TYPE_CHECKING` only to avoid circular imports. The parameter type annotation is a string literal `"HermesInput"`.

**Call site update required — `services/keys.py:dispatch_input_submitted`:**

The existing call at approximately line 636:
```python
if not _is_known_slash_command(text):
    self.app._flash_hint(f"Unknown command: {cmd}  (F1 for help)", 3.0)
    return
```

Must become:
```python
try:
    from hermes_cli.tui.input_widget import HermesInput as _HI
    inp = self.app.query_one(_HI)
except Exception:
    inp = None  # degrade gracefully: skip subcommand check
is_valid, err_msg = _is_known_slash_command(text, inp) if inp is not None else (True, None)
if not is_valid:
    self.app._flash_hint(f"{err_msg}  (F1 for help)", 3.0)
    return
```

Rationale for degrading gracefully: if `HermesInput` is not mounted yet (startup race), a false-negative rejection would be worse than skipping subcommand validation.

**Ordering dependency:** COMP-10 changes the body of `_is_known_slash_command`; COMP-8 changes the signature and call site. Both touch the same function. Apply COMP-10 first (remove `resolve_command` from the body), then apply COMP-8 (add `inp` parameter and subcommand check).

### Tests (3)

- `test_unknown_subcommand_flagged` — set `inp._slash_commands = ["/skills"]` and `inp._slash_subcommands = {"/skills": ["search", "browse", "inspect", "install"]}`; call `_is_known_slash_command("/skills nonsense", inp)`; assert returns `(False, "Unknown subcommand: nonsense")`.
- `test_known_subcommand_passes` — same setup; call `_is_known_slash_command("/skills search", inp)`; assert returns `(True, None)`.
- `test_command_without_subcommands_unchanged` — set `inp._slash_commands = ["/help"]` and `inp._slash_subcommands = {}`; call `_is_known_slash_command("/help anything", inp)`; assert returns `(True, None)` (no false negative when command has no registered subcommands).

---

## Implementation order

1. COMP-10 first: update `_is_known_slash_command` body to read from `inp` instead of calling `resolve_command`. At this step, temporarily keep the old signature `(text: str) -> bool` and pass `None` as `inp`; or apply both steps atomically.
2. COMP-8: change signature to `(text: str, inp: "HermesInput") -> tuple[bool, str | None]`, add subcommand check, update call site in `dispatch_input_submitted`.

---

## Scope boundary

- Do **not** change `set_slash_commands`, `set_slash_subcommands`, or `populate_slash_commands` in `services/theme.py` — they are working correctly and are out of scope.
- Do **not** add `iter_commands` to `hermes_cli/commands.py` — it does not exist and is not needed.
- Do **not** modify `input/widget.py:on_mount` — subcommand data comes from `theme.py:populate_slash_commands` which already runs at startup.
