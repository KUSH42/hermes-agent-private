# R10 — Header-only collapse

**Status:** IMPLEMENTED
**Size:** S (< 1 day)  
**Branch:** feat/textual-migration  
**Files:** `hermes_cli/tui/tool_blocks/_header.py`, `hermes_cli/tui/tool_panel.py`, `hermes.tcss` (no changes)

---

## 1. Problem

Pass 10 collapsed L0–L3 to a binary `collapsed: bool`. The semantics are correct — `collapsed=True` hides the body and keeps the ToolHeader visible — but the collapsed header lacks an explicit exit code. Users reviewing a list of collapsed panels cannot tell at a glance which ones failed, forcing them to expand every red-icon panel.

Specifically:
- Exit code is implied by icon colour (red = non-zero, green = zero) only; the number is never shown.
- Footer chips (which contain exit code) are hidden when collapsed per `watch_collapsed`.
- The `stderrwarn` segment ("⚠ stderr (e)") conveys stderr presence but not the exit code.

**Non-goal:** adding a third state. Binary stays. `collapsed=True` becomes more informative.

---

## 2. Current behaviour (accurate description)

`collapsed: bool = reactive(False, layout=False)` on `ToolPanel`.

`watch_collapsed(new=True)`:
- Hides `self._block._body` (ToolBodyContainer) via `styles.display = "none"`
- Hides `self._footer_pane` when `not _has_footer_content()` OR always when new=True (result: footer always hidden on collapse)
- ToolHeader stays visible at all times — it is NOT inside `_block._body`

`ToolHeader._render_v4` — when `panel.collapsed is True`:
- Appends `stderrwarn` segment ("⚠ stderr (e)") only when `_tool_icon_error AND rs_v4.stderr_tail` is non-empty
- Does NOT append an explicit exit code value

`ToolHeader` has no `_exit_code` attribute today.

---

## 3. Design

### 3.1 Collapsed header examples (after R10)

```
  ┊  bash  $ echo hello       ok  0.3s  ▸
  ┊  bash  $ git push         exit 1  ⚠ stderr  0.8s  ▸
  ┊  read_file  file.py       ✓ 142L  0.1s  ▸
  ┊  web_search  my query     ✓ 3 results  0.9s  ▸
  ┊  bash  $ npm test         exit 1  2.1s  ▸
```

**The only change from current behaviour is:** explicit exit code text added to the collapsed header.

### 3.2 Segment insertion rules

The `exit` segment is appended inside the existing `else` block (non-spinner, completed path) in `_render_v4`, **after and outside** the `stderrwarn` try-except block (lines 299–310 of current `_header.py`). Insertion point: immediately after the `except Exception: pass` that closes the stderrwarn block, and before the `tail_budget` calculation (line ~314). This placement ensures stderrwarn exceptions never suppress the exit segment.

Exit code display logic (only when `is_collapsed AND _is_complete`):

```python
is_collapsed = self._panel.collapsed if self._panel is not None else self.collapsed
if is_collapsed and self._is_complete:
    code = getattr(self, "_exit_code", None)
    if code is not None:
        if code == 0:
            if not self._primary_hero:
                # no hero → show explicit ok
                tail_segments.append(("exit", Text("  ok", style="dim green")))
            # hero present → hero already implies success; skip ok
        else:
            # non-zero exit always shown, even alongside hero
            # (hero may be an error summary; exit N is the machine fact)
            tail_segments.append(("exit", Text(f"  exit {code}", style="bold red")))
```

**Precedence rules:**

| _primary_hero | exit_code | Renders |
|---|---|---|
| set (any) | 0 | hero only (`ok` suppressed — hero implies success) |
| set (any) | non-zero | hero AND `exit N` |
| None | 0 | `ok` |
| None | non-zero | `exit N` |
| None | None | nothing new (exit block skipped) |

Hero (`_primary_hero`) is a free-text summary that can be a success or error message (e.g. `✓ 3 results`, `Error: ENOENT`). Truthiness check: `if not self._primary_hero` — empty string or `None` is "no hero" (Python falsy). `_primary_hero` is always set from `summary.primary` (a controlled parser output, never whitespace-only), so `.strip()` is not needed. When exit_code is non-zero, hero + exit_code together give the complete picture; when exit_code is 0, hero alone is sufficient.

**Exit segment style:** always `"bold red"` for non-zero exit, always `"dim green"` for zero. Does NOT vary by `_error_kind` — exit code is a machine fact; the number conveys the severity without extra colour-coding.

**`_is_complete` timing:** `_is_complete` is set to `True` in `set_result_summary` (Tick 0), which runs on the event loop. At that same point `_spinner_char` is cleared (spinner stops). Both happen before the two-tick auto-collapse fires. The exit segment guard `if is_collapsed and self._is_complete` is therefore accurate: a streaming panel has `_is_complete=False`, a completed panel has `True`, with no mid-render races (all mutations are event-loop-synchronous).

### 3.3 `_DROP_ORDER` update

`stderrwarn` and `exit` are placed **late** in the drop order — preserved in narrow terminals until only chevron remains:

```python
_DROP_ORDER = ["flash", "linecount", "chip", "hero", "diff", "stderrwarn", "exit", "chevron"]
```

This means in a very narrow terminal, exit code drops before chevron but after all other content. `stderrwarn` drops one step before `exit`.

### 3.4 New attribute on `ToolHeader`

In `ToolHeader.__init__`, after `self._error_kind`:
```python
self._exit_code: int | None = None
```

### 3.5 `set_result_summary` in `tool_panel.py`

After the block that sets `header._tool_icon_error` (around line 885), add:
```python
header._exit_code = getattr(summary, "exit_code", None)
```

`ResultSummaryV4.exit_code: int | None` is declared in `tool_result_parse.py:207`. It is populated by shell-category parsers (`shell_result`, `execute_code_result`) and is `None` for most other tool types (file, web, search, etc.). When `None`, no `exit` segment is rendered — correct; non-shell tools don't have POSIX exit codes.

### 3.6 Tail budget

The existing `tail_budget` calculation (line ~314 of `_header.py`) and `_trim_tail_segments` call (line ~315) run after all tail segments are assembled. The `exit` segment insertion point is before line ~314, so trimming covers it automatically. No budget adjustment needed.

### 3.7 `stderrwarn` kept

The existing `stderrwarn` segment (⚠ stderr (e)) is **not** removed. It stays in both code and `_DROP_ORDER`. The `exit` segment is purely additive.

### 3.8 TCSS

No changes. The collapsed panel's visual layout is already correct — ToolHeader is `height: 1` and body is hidden via `styles.display`.

---

## 4. Key bindings

No changes. Existing bindings:
- `space` / left-click on header → `action_toggle_collapse`
- `enter` on focused collapsed panel → expand (already works)

---

## 5. Auto-collapse

No changes to thresholds or trigger logic.

---

## 6. Backward compatibility

- `_exit_code` defaults to `None` — panels that never call `set_result_summary` render no exit segment. No behaviour change for in-flight (streaming) panels.
- `detail_level` compat shim (0→collapsed, nonzero→expanded) unchanged.
- ChildPanel / SubAgentPanel: both read `panel.collapsed` — no changes needed.
- Non-shell tools: `exit_code` is `None` on their `ResultSummaryV4`; no exit segment rendered. By design — POSIX exit code is only meaningful for shell/execute-code tools.

---

## 7. Tests

**New file:** `tests/tui/test_r10_header_only.py`

All tests use a plain `_H` helper class (no `Widget.__new__`, no running app) for `_render_v4` assertions. Tests that need `watch_collapsed` use a minimal `_App` fixture with `run_test`.

| ID | Description |
|----|-------------|
| T01 | Collapsed+complete: `exit 1` segment present for exit_code=1, no hero |
| T02 | Collapsed+complete: `ok` segment present for exit_code=0, no hero |
| T03 | Collapsed+complete: hero only shown (no `ok`) when hero set and exit_code=0 |
| T04 | Collapsed+complete: hero AND `exit N` shown when hero set and exit_code != 0 |
| T05 | Collapsed+complete: no `exit` segment when `_exit_code is None` (non-shell tool) |
| T06 | Not collapsed (expanded): no `exit` segment regardless of exit_code |
| T07 | Not complete (`_is_complete=False`): no `exit` segment |
| T08 | Narrow terminal (size.width=30): render with exit_code=1 and stderr_tail set; assert `exit 1` present and `⚠ stderr` absent (stderrwarn squeezed out first) |
| T09 | `stderrwarn` segment still appended in collapsed+error+has-stderr case |
| T10 | `exit` AND `stderrwarn` both appear when exit_code != 0 AND stderr_tail present |
| T11 | `_exit_code` set on header by `set_result_summary` from `summary.exit_code` |
| T12 | `_exit_code` defaults to `None` on `ToolHeader.__init__` |
| T13 | Body hidden when `collapsed=True` (regression guard) |
| T14 | Footer hidden when `collapsed=True` (regression guard) |
| T15 | Body and footer restored when `collapsed=False` (regression guard) |
| T16 | `action_toggle_collapse` flips binary state (regression guard) |
| T17 | `_panel is None` fallback: uses `self.collapsed` (standalone header safety) |

---

## 8. Out of scope

- Third collapse state (explicitly rejected)
- Changing auto-collapse thresholds
- Changing key bindings
- SubAgentPanel / ChildPanel collapse behaviour
- Showing exit code in expanded state (already in FooterPane chips)
- Extending exit code parsing to non-shell tool types
