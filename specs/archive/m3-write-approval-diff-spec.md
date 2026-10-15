# M3 — Write Approval with Inline Diff

**Status:** SPEC — not started  
**Branch target:** `feat/textual-migration`  
**Complexity:** 1–2 sessions  
**Spec date:** 2026-04-21

---

## 1. Goal

Before `write_file`, `create_file`, or `patch` executes, show the user a
unified diff of what will change and ask for approval — using the same
`ApprovalWidget` / `ChoiceOverlayState` infrastructure already in place for
shell command approval.

YOLO mode skips the **approval prompt** only. The diff still appears in the
tool block body via the existing `_on_tool_complete` / `_pending_edit_snapshots`
rendering path — YOLO does not suppress that output.

---

## 2. Architecture Overview

```
tools/file_tools.py  (verify filename — grep for write_file in tools/)
  └── calls _request_write_approval(path, new_content)
        └── module-global _write_approval_callback (plain global, NOT ContextVar)
              └── cli._write_approval_callback(path, new_content)
                    └── sets tui.approval_state = ChoiceOverlayState(diff_text=...)
                          └── ApprovalWidget renders diff via DiffRenderer
```

Touch points:

| Layer | File | Change |
|-------|------|--------|
| State | `hermes_cli/tui/state.py` | Add `diff_text: str \| None` to `ChoiceOverlayState` |
| Widget | `hermes_cli/tui/widgets/overlays.py` | Extend `ApprovalWidget.compose()` + `update()` + CSS |
| CLI | `cli.py` | Add helpers + `_write_approval_callback`; wire setup/teardown |
| Tool | `tools/file_tools.py` (verify) | Plain global callback slot + hook before write syscall |
| Config | `hermes_cli/config.py` | Add `"write_allowlist": []` to `DEFAULT_CONFIG` |
| Key handler | `hermes_cli/tui/_app_key_handler.py` | Diff-scroll branch in approval section |
| Tests | `tests/tui/test_write_approval.py` | New (~14 tests) |

---

## 3. State Extension

**File:** `hermes_cli/tui/state.py`

Add one optional field to `ChoiceOverlayState`:

```python
@dataclass
class ChoiceOverlayState(OverlayState):
    question: str = ""
    choices: list[str] = field(default_factory=list)
    selected: int = 0
    diff_text: str | None = None   # unified diff; shown in ApprovalWidget diff panel
```

No other state changes. The existing `approval_state` reactive on `HermesApp`
is typed `ChoiceOverlayState | None` already — no app-level changes needed.

---

## 4. ApprovalWidget Diff Panel

**File:** `hermes_cli/tui/widgets/overlays.py`

`CopyableRichLog` is already imported in this file — no new import required.

### 4.1 Compose

Add a `CopyableRichLog` (id `"approval-diff"`) between the question and
choices rows. Hidden by default; shown only when `state.diff_text` is set.

```python
def compose(self) -> ComposeResult:
    yield Static("", id="approval-question")
    yield CopyableRichLog(id="approval-diff", highlight=False,
                          max_lines=40, wrap=False)
    yield Static("", id="approval-choices")
    yield Static("", id="approval-countdown")
```

CSS addition (in `hermes.tcss` or `DEFAULT_CSS` block):

```css
ApprovalWidget > CopyableRichLog#approval-diff {
    display: none;
    max-height: 20;
    overflow-y: auto;
    border: hkey $panel-lighten-1 20%;
    margin: 0 2;
}
```

`overflow-y: auto` is required so scroll calls inside the widget work.
Without it the widget has no scrollbar and `.scroll_up()` / `.scroll_down()`
are no-ops. Note: CopyableRichLog normally uses `overflow-y: hidden` to
avoid capturing parent scroll events, but inside ApprovalWidget the parent
is not an OutputPanel, so this override is safe.

### 4.2 Update

Extend `update()` to populate the diff log when `state.diff_text` is set.

**ToolPayload constructor requires 5 fields:** `tool_name`, `category`, `args`,
`input_display`, `output_raw`. Provide minimal values.
**ClassificationResult requires** both `kind` and `confidence`.

```python
def update(self, state: ChoiceOverlayState) -> None:
    self.display = True
    self._countdown_total = max(1, state.remaining)
    try:
        self.query_one("#approval-question", Static).update(
            f"[dim]![/dim]  {state.question}"
        )
        diff_log = self.query_one("#approval-diff", CopyableRichLog)
        if state.diff_text:
            diff_log.display = True
            diff_log.clear()
            from hermes_cli.tui.body_renderers.diff import DiffRenderer
            from hermes_cli.tui.tool_payload import (
                ToolPayload, ClassificationResult, ResultKind,
            )
            payload = ToolPayload(
                tool_name="diff",
                category=None,
                args={},
                input_display=None,
                output_raw=state.diff_text,
            )
            cls_result = ClassificationResult(kind=ResultKind.DIFF, confidence=1.0)
            renderable = DiffRenderer(payload, cls_result).build()
            if renderable is not None:
                diff_log.write(renderable)
        else:
            diff_log.display = False
        choices_markup = "  ".join(
            f"[bold #FFD700]\\[ {c} ←\\][/bold #FFD700]" if i == state.selected
            else f"[dim]\\[ {c} \\][/dim]"
            for i, c in enumerate(state.choices)
        )
        self.query_one("#approval-choices", Static).update("     " + choices_markup)
    except NoMatches:
        pass
```

### 4.3 Hide

`hide()` is unchanged — sets `self.display = False` on the whole widget.

---

## 5. CLI — Write Approval Callback

**File:** `cli.py`

### 5.1 Diff generation helper (module-level)

```python
def _compute_write_diff(path: str, new_content: str) -> str:
    """Return a unified diff string of old vs new file content.

    For patch tool, pass the already-applied result as new_content; the
    old content is read from disk (pre-patch snapshot is available via
    _pending_edit_snapshots but is not passed through the callback
    signature — disk read is equivalent and simpler).
    """
    import difflib, os
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            old_lines = f.readlines()
    except FileNotFoundError:
        old_lines = []
    new_lines = [l if l.endswith("\n") else l + "\n"
                 for l in new_content.splitlines()]
    diff = difflib.unified_diff(
        old_lines, new_lines,
        fromfile=f"a/{os.path.basename(path)}",
        tofile=f"b/{os.path.basename(path)}",
        lineterm="",
    )
    return "".join(diff)
```

### 5.2 Permanent allowlist helper (module-level)

```python
def _add_to_write_allowlist(abs_path: str) -> None:
    """Persist abs_path to config write_allowlist."""
    from hermes_cli.config import save_config
    allowlist = CLI_CONFIG.setdefault("write_allowlist", [])
    if abs_path not in allowlist:
        allowlist.append(abs_path)
        save_config(CLI_CONFIG)
```

Note: uses `CLI_CONFIG` directly (same module) — no `from cli import` needed.

### 5.3 `_write_approval_callback` method

Add to the CLI class alongside `_approval_callback`. Initialise
`_write_session_allowlist: set[str] = set()` in `__init__` alongside
`_approval_lock`.

**YOLO detection:** use `os.getenv("HERMES_YOLO_MODE")` — the env var is the
canonical source; the CLI class may not have a `yolo_mode` attribute.

```python
def _write_approval_callback(self, path: str, new_content: str) -> str:
    """Approval prompt for write_file / create_file / patch with inline diff.

    Returns "allow" or "deny". "deny" means the caller must raise a tool
    error so the agent can explain the refusal to the user.

    Choices:
      once    — allow this write only
      session — allow all future writes to this path this session
      always  — add path to config write_allowlist (permanent)
      deny    — reject

    Prompt is skipped (returns "allow") when YOLO mode is active, or the
    path is already in the session or permanent allowlist.
    """
    import time as _time
    import os as _os

    tui = _hermes_app
    if tui is None:
        return "allow"   # PT / headless: no TUI to show approval

    if _os.getenv("HERMES_YOLO_MODE"):
        return "allow"

    norm = _os.path.abspath(path)

    if norm in self._write_session_allowlist:
        return "allow"

    if any(norm == _os.path.abspath(p)
           for p in CLI_CONFIG.get("write_allowlist", [])):
        return "allow"

    with self._approval_lock:
        timeout = 60
        response_queue = queue.Queue()

        diff_text = _compute_write_diff(path, new_content)
        question = f"Write to {_os.path.relpath(path)}"
        if not diff_text.strip():
            question += "  [no changes]"

        from hermes_cli.tui.state import ChoiceOverlayState as _COS
        state = _COS(
            deadline=_time.monotonic() + timeout,
            response_queue=response_queue,
            question=question,
            choices=["once", "session", "always", "deny"],
            selected=0,
            diff_text=diff_text or None,
        )
        try:
            tui.call_from_thread(setattr, tui, "approval_state", state)
        except Exception:
            return "allow"

        while True:
            try:
                result = response_queue.get(timeout=1)
                tui.call_from_thread(setattr, tui, "approval_state", None)
                if result == "session":
                    self._write_session_allowlist.add(norm)
                    return "allow"
                if result == "always":
                    _add_to_write_allowlist(norm)
                    return "allow"
                return "allow" if result == "once" else "deny"
            except queue.Empty:
                remaining = state.deadline - _time.monotonic()
                if remaining <= 0:
                    break
                tui.call_from_thread(tui.invalidate)

        tui.call_from_thread(setattr, tui, "approval_state", None)
        return "deny"   # timeout → deny
```

### 5.4 Wire setup / teardown

**Setup** (near `set_approval_callback(self._approval_callback)`, line ~9271 —
verify exact location):

```python
try:
    from tools.file_tools import set_write_approval_callback as _set_wac
    _set_wac(self._write_approval_callback)
except ImportError:
    pass
```

**Teardown** (near `set_approval_callback(None)`, line ~10765 — verify):

```python
try:
    from tools.file_tools import set_write_approval_callback as _set_wac
    _set_wac(None)
except ImportError:
    pass
```

> **Before implementing:** verify the actual module name by grepping
> `tools/` for `write_file`. It may be `file_tools.py`, `write_tool.py`,
> or split across multiple files.

---

## 6. Tool Side — file_tools.py

**Pattern:** plain module global (same as `terminal_tool.py`'s `_approval_callback`).
Do **not** use `ContextVar` — the callback is set once at CLI startup and is
not context-scoped.

```python
# module-level global
_write_approval_callback = None

def set_write_approval_callback(cb) -> None:
    global _write_approval_callback
    _write_approval_callback = cb

def _request_write_approval(path: str, new_content: str) -> str:
    cb = _write_approval_callback
    if cb is None:
        return "allow"
    return cb(path, new_content)
```

Call `_request_write_approval(path, new_content)` **before** the file write
syscall in each of `write_file_tool()`, `create_file_tool()`, and
`patch_tool()` (or however these are named — verify against the live file).

If the return value is `"deny"`, return a tool error string such as:

```python
return f"Write to {path!r} denied by user."
```

Do not raise an exception — the tool result string is what the agent sees.

---

## 7. Key Handler: diff scroll + Tab focus

**File:** `hermes_cli/tui/_app_key_handler.py`

### 7.1 Diff scroll (Up/Down when diff log has focus)

In the existing approval key section, add before the choice-navigation block:

```python
try:
    diff_log = approval_widget.query_one(
        "CopyableRichLog#approval-diff", CopyableRichLog
    )
    if diff_log.display and diff_log.has_focus:
        if key == "up":
            diff_log.scroll_up()
            event.stop()
            return
        if key == "down":
            diff_log.scroll_down()
            event.stop()
            return
except NoMatches:
    pass
```

`query_one()` raises `NoMatches` if the widget hasn't been composed yet (e.g.
no diff present). The try/except makes this branch a no-op in that case.

### 7.2 Tab focus cycling

Add a `"tab"` branch in the same approval section:

```python
if key == "tab":
    try:
        diff_log = approval_widget.query_one(
            "CopyableRichLog#approval-diff", CopyableRichLog
        )
        if diff_log.display:
            if diff_log.has_focus:
                approval_widget.focus()   # return focus to widget (choices row)
            else:
                diff_log.focus()
            event.stop()
            return
    except NoMatches:
        pass
```

---

## 8. YOLO bypass

When `HERMES_YOLO_MODE` env var is set, `_write_approval_callback` returns
`"allow"` immediately without setting `approval_state`. No approval prompt is
shown and no diff is computed. The diff **still appears** in the tool block
body via the existing `_on_tool_complete` rendering path
(`_pending_edit_snapshots`) — YOLO does not suppress that output.

---

## 9. Edge Cases

| Scenario | Behaviour |
|----------|-----------|
| `create_file` (file doesn't exist) | `_compute_write_diff` catches `FileNotFoundError`, old=[] → diff is all additions |
| `patch` tool | `_request_write_approval` called with the post-patch content; old content read from disk (pre-patch state). Disk read is safe because `patch` hasn't written yet at call time |
| No diff (content unchanged) | `diff_text=None` → diff panel hidden; question shows "[no changes]" |
| Timeout (60 s) | Returns `"deny"`, same as shell command approval |
| PT / headless (`_hermes_app is None`) | Returns `"allow"` silently — no TUI to show prompt |
| YOLO mode | Skips prompt; diff still visible in tool block via `_on_tool_complete` |
| Session allowlist hit | Returns `"allow"` immediately; no prompt, no diff recomputed |
| Always allowlist hit | Returns `"allow"` immediately; path in `config["write_allowlist"]` |
| Concurrent writes (parallel agent tasks) | `_approval_lock` serialises prompts — each write gets its own turn |

---

## 10. Config

**File:** `hermes_cli/config.py`

Add to `DEFAULT_CONFIG` near `command_allowlist` (~line 679):

```python
"write_allowlist": [],   # abs paths permanently approved for write without prompt
```

---

## 11. Tests

**File:** `tests/tui/test_write_approval.py`

| Test | Description |
|------|-------------|
| `test_compute_write_diff_basic` | `_compute_write_diff` returns valid unified diff for changed file |
| `test_compute_write_diff_new_file` | Non-existent path → all additions |
| `test_compute_write_diff_no_changes` | Identical content → empty diff |
| `test_approval_state_has_diff_text` | `_write_approval_callback` sets `approval_state.diff_text` |
| `test_once_allows_without_session_add` | "once" → returns "allow"; path NOT in `_write_session_allowlist` |
| `test_session_adds_to_allowlist` | "session" → returns "allow"; path added to `_write_session_allowlist` |
| `test_session_allowlist_skips_prompt` | Second call same path after "session" → returns "allow" without setting `approval_state` |
| `test_always_persists_to_config` | "always" → path added to `CLI_CONFIG["write_allowlist"]` |
| `test_always_allowlist_skips_prompt` | Path in config allowlist → returns "allow" without prompting |
| `test_deny_returns_deny` | "deny" → returns "deny" |
| `test_yolo_skips_prompt` | `HERMES_YOLO_MODE=1` → returns "allow" without setting `approval_state` |
| `test_timeout_returns_deny` | Deadline expired → returns "deny" |
| `test_diff_panel_visible_when_diff_present` | `ApprovalWidget.update(state)` with `diff_text` → `#approval-diff` display=True |
| `test_diff_panel_hidden_when_no_diff` | `diff_text=None` → `#approval-diff` display=False |
| `test_no_changes_question_suffix` | Empty diff → question string contains "[no changes]" |

15 tests.

---

## 12. Files Modified

| File | Change |
|------|--------|
| `hermes_cli/tui/state.py` | Add `diff_text: str \| None = None` to `ChoiceOverlayState` |
| `hermes_cli/tui/widgets/overlays.py` | Extend `ApprovalWidget.compose()` + `update()` + CSS |
| `hermes_cli/tui/_app_key_handler.py` | Diff-scroll + Tab-focus branches in approval section |
| `cli.py` | `_compute_write_diff`, `_add_to_write_allowlist`, `_write_approval_callback`, `_write_session_allowlist`; wire setup/teardown |
| `hermes_cli/config.py` | Add `"write_allowlist": []` to `DEFAULT_CONFIG` |
| `tools/file_tools.py` (verify name) | Plain global callback slot + `_request_write_approval` hook before write syscall |
| `tests/tui/test_write_approval.py` | New — 15 tests |
