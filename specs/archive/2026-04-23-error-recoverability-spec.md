# Tool Block Error Recoverability Spec

**Issues addressed:** B-2, C-1, C-2, D-2 from 2026-04-23-tool-block-ux-audit.md  
**Priority:** P1 (C-1, C-2) and P2 (B-2, D-2)  
**Status:** IMPLEMENTED

---

## Summary

Four changes that keep error information accessible across collapse state changes
and add visual continuity to the two-tick completion sequence. Files touched:
`_header.py`, `tool_panel.py`, `sub_agent_panel.py`.

---

## B-2 — `--completing` class: visible pause between Tick 0 and auto-collapse

**File:** `hermes_cli/tui/tool_panel.py:859–993`

**Problem:** `set_result_summary` (Tick 0) and `_post_complete_tidy` (Tick 1) run
within a single frame boundary via `call_after_refresh`. The user sees: spinner
→ final header → auto-collapse flash, all appearing simultaneously. Fast tools
that auto-collapse give the user no time to read the hero.

**Fix:** Replace `call_after_refresh` with `set_timer(0.25, ...)` and bookend
with `--completing` CSS class.

```python
# set_result_summary, near end (around line 963):

# Before:
try:
    self.call_after_refresh(self._post_complete_tidy, summary)
except Exception:
    self._post_complete_tidy(summary)

# After:
self.add_class("--completing")
self.set_timer(0.25, lambda: self._post_complete_tidy(summary))
```

Note: `set_timer` does not raise in Textual 8.x — no try/except wrapper needed.
The `HERMES_DETERMINISTIC` guard (below) handles the inline-fallback path.

```python
# _post_complete_tidy, first line:
def _post_complete_tidy(self, summary: "ResultSummaryV4") -> None:
    self.remove_class("--completing")  # ← add this
    # ... rest unchanged ...
```

**CSS in `hermes.tcss`:**

```css
/* B-2: completing flash — subtle accent border signals result has landed */
ToolPanel.--completing > ToolAccent {
    background: $primary 25%;
}
```

`ToolAccent` is the left-border accent widget already in the panel DOM.
A 25% primary background for 250ms is visible without being distracting.

**Deterministic guard:** replace the entire scheduling block with:

```python
import os as _os
_det = _os.environ.get("HERMES_DETERMINISTIC")
if _det:
    self._post_complete_tidy(summary)
else:
    self.add_class("--completing")
    self.set_timer(0.25, lambda: self._post_complete_tidy(summary))
```

Tests that use `HERMES_DETERMINISTIC=1` are unaffected.

---

## C-1 — `(e)` key affordance visible in expanded state

**File:** `hermes_cli/tui/tool_panel.py:282–297`

**Problem:** When a tool has stderr output, the `⚠ stderr (e)` chip appears in
the collapsed header. On expand, the chip disappears (only shown when
`collapsed and _tool_icon_error`). The expanded footer shows the stderr content
in `_stderr_row` but gives no `(e)` key reminder.

**Fix:** In `FooterPane._render_footer`, the action row is already rendered at
lines 282–289 — actions from `actions_to_render` are printed as `[hotkey] label`.
The `copy_err` action already appears when present. The missing piece is that
on error, `(e)` should show in the action row even when no explicit `copy_err`
action is in `summary.actions`.

In `_render_footer` (around line 279, after the existing retry-injection block),
add `copy_err` to `actions_to_render` when `stderr_tail` is present and
`copy_err` is not already there:

```python
# C-1: ensure [e] copy err appears in action row when stderr_tail present
if summary.stderr_tail and not any(a.kind == "copy_err" for a in actions_to_render):
    from hermes_cli.tui.tool_result_parse import Action as _Action
    actions_to_render.append(_Action(
        label="copy err",
        hotkey="e",
        kind="copy_err",
        payload=None,
    ))
```

This reuses the existing action-row rendering path (`[e] copy err`) so the
key hint appears inline with other actions whenever stderr is present, in
both collapsed and expanded states (footer is hidden when collapsed, but
the key label now also appears in the collapsed header's `stderrwarn` chip
which already says `(e)`). The net effect is the hint is now present in
the expanded footer action row.

`_render_stderr` returns a multi-line `Rich.Text` object; it is not
prefixed — the action row (`.footer-main`) and the stderr content row
(`.footer-stderr`) remain separate widgets.

---

## C-2 — Remediation hint in collapsed+error header

**Files:** `hermes_cli/tui/tool_panel.py:859–944`,
`hermes_cli/tui/tool_blocks/_header.py`

**Problem:** The remediation hint (`increase timeout_sec`, `check auth`, etc.)
lives only in `FooterPane._remediation_row`, which is hidden when collapsed.
A user who collapses an error panel to scan further loses the actionable text.

### Part A — Store remediation on ToolPanel

Declare in `ToolPanel.__init__` (alongside other instance attrs):
```python
self._header_remediation_hint: str | None = None
```

Declare in `ToolHeader.__init__` (alongside other instance attrs):
```python
self._remediation_hint: str | None = None
```

In `set_result_summary` (around line 930), after the existing remediation_row
write block, store the short form and pass it to the header:

```python
# C-2: store short remediation hint for collapsed header
if summary.is_error and summary.error_kind is not None:
    remediation = next(
        (c.remediation for c in (summary.chips or ()) if c.remediation),
        None,
    )
    if remediation:
        # short form for header: first clause only, ≤28 chars
        short = remediation.split(";")[0].split(".")[0].strip()
        self._header_remediation_hint = short[:28] + ("…" if len(short) > 28 else "")
    else:
        self._header_remediation_hint = None
    # Pass to header for _render_v4 access:
    header = getattr(self._block, "_header", None)
    if header is not None:
        header._remediation_hint = self._header_remediation_hint
```

### Part B — Append as tail segment in `_render_v4`

In `_header.py`, after the exit-code block and before `_trim_tail_segments`:

```python
# C-2: remediation hint when collapsed+error
if is_collapsed and self._is_complete and self._tool_icon_error:
    _rh = getattr(self, "_remediation_hint", None)
    if _rh:
        tail_segments.append(("remediation", Text(f"  hint:{_rh}", style="dim yellow")))
```

### Part C — Add `"remediation"` to `_DROP_ORDER`

The current value in `_header.py` (line 32) is:

```python
_DROP_ORDER = ["flash", "linecount", "chip", "hero", "diff", "stderrwarn", "exit", "chevron"]
```

Insert `"remediation"` between `"stderrwarn"` and `"exit"` — remediation is
more valuable than stderrwarn (stderrwarn is a signal; remediation is the fix),
less valuable than exit code:

```python
_DROP_ORDER = ["flash", "linecount", "chip", "hero", "diff",
               "stderrwarn", "remediation", "exit", "chevron"]
```

This is a one-element insertion only; no other entries change position.

**Interaction with width pressure:** on a very narrow terminal, flash drops
first, then linecount, then chip/hero/diff, then stderrwarn, then remediation,
then exit code, then chevron last.

---

## D-2 — SubAgentPanel collapsed header: per-kind error glyphs

**File:** `hermes_cli/tui/sub_agent_panel.py:40–77`

**Problem:** Collapsed `SubAgentPanel` shows `N errors` badge in aggregate.
A 12-call sub-agent with 1 timeout vs 1 auth error are visually identical.
The distinct error_kind is only visible by expanding.

### Part A — Track error kinds on SubAgentPanel

```python
# sub_agent_panel.py: in __init__ (after `_completed_child_count`):
self._child_error_kinds: list[str] = []   # parallel to error_count
```

In `_notify_child_complete`:

```python
def _notify_child_complete(self, tool_call_id: str, is_error: bool, dur_ms: int | None) -> None:
    ...
    if is_error:
        # Extract error_kind from the ChildPanel that just completed
        _ek = self._extract_error_kind(tool_call_id)
        if _ek and _ek not in self._child_error_kinds:
            self._child_error_kinds.append(_ek)
    ...

def _extract_error_kind(self, tool_call_id: str) -> str | None:
    for child in self._body.children:
        child_id = getattr(getattr(child, "_block", None), "_tool_call_id", None)
        if child_id == tool_call_id:
            rs = getattr(child, "_result_summary_v4", None)
            if rs is not None:
                return getattr(rs, "error_kind", None)
    return None
```

### Part B — Render mini-glyphs in `SubAgentHeader.update`

Add a `error_kinds: list[str]` param to `SubAgentHeader.update`:

```python
def update(self, child_count: int, error_count: int, elapsed_ms: int,
           done: bool, error_kinds: list[str] | None = None) -> None:
    ...
    if error_count > 0:
        err_word = "error" if error_count == 1 else "errors"
        segments.append(("errors", _Text(f"  {error_count} {err_word}", style=f"bold {warn_color}")))
        # D-2: show up to 3 distinct error_kind glyphs
        if error_kinds:
            _GLYPHS = {"timeout": "⏱", "auth": "🔒", "network": "🌐",
                       "signal": "💀", "exit": "✗"}
            glyphs = "".join(_GLYPHS.get(k, "✗") for k in error_kinds[:3])
            segments.append(("error-kinds", _Text(f" {glyphs}", style=f"bold {warn_color}")))
```

Pass `error_kinds=self._child_error_kinds` from all four `watch_*` calls on
`SubAgentPanel`.

**Accessible fallback:** the accessible path (line 43–45) builds a plain
string badge directly. Append error_kinds info there when `error_count > 0`
and `error_kinds` is non-empty:

```python
# accessible path, after setting badge string:
if _accessibility_mode():
    badge = f"calls:{child_count} err:{error_count} dur:{elapsed_str}"
    if error_count > 0 and error_kinds:
        badge += f" err-kinds:{','.join(error_kinds[:3])}"
    self._badges.update(badge)
```

**`_child_error_kinds` reset:** reset to `[]` when `SubAgentPanel` is
re-used (none today — panels are single-use), and when `error_count` reactive
resets to 0 (also doesn't happen today). No reset logic needed.

---

## Tests

**File:** `tests/tui/test_error_recoverability.py` (new)

| ID | Test | Assertion |
|----|------|-----------|
| ER-B2-01 | `set_result_summary` adds `--completing` class | `panel.has_class("--completing")` immediately after call |
| ER-B2-02 | `_post_complete_tidy` removes `--completing` class | removed when called |
| ER-B2-03 | `HERMES_DETERMINISTIC=1`: no timer, no `--completing` | class absent; `_post_complete_tidy` called inline |
| ER-B2-04 | Auto-collapse fires inside tidy, not before | `panel.collapsed==False` right after `set_result_summary` (before timer fires) |
| ER-B2-05 | Error path: `--completing` added at Tick 0, removed when timer fires at Tick 1 (error always expands in tidy) | `has_class("--completing")` True after `set_result_summary`, False after `_post_complete_tidy` runs |
| ER-C1-01 | `copy_err` action injected into `actions_to_render` when `stderr_tail` present and no existing `copy_err` | `"copy_err"` in kinds list after `_render_footer` |
| ER-C1-02 | No duplicate `copy_err` injected when one already exists in `summary.actions` | only one `copy_err` action rendered |
| ER-C1-03 | Re-render on second summary update with stderr_tail keeps `[e]` in footer action row | idempotent |
| ER-C2-01 | Error+remediation: `_header_remediation_hint` set on ToolPanel | `panel._header_remediation_hint is not None` |
| ER-C2-02 | `_header._remediation_hint` matches panel's hint | equal strings |
| ER-C2-03 | Hint truncated at 28 chars with `…` | `len(hint) <= 29` |
| ER-C2-04 | `collapsed+is_error+_remediation_hint`: `"remediation"` in tail | via `_H` render helper |
| ER-C2-05 | Not-collapsed: `"remediation"` absent from tail | empty when expanded |
| ER-C2-06 | No error: no remediation segment | `"remediation"` absent |
| ER-C2-07 | `"remediation"` in `_DROP_ORDER` between `stderrwarn` and `exit`; list length is 9 | position and length assertions |
| ER-D2-01 | `_child_error_kinds` updated on `_notify_child_complete(is_error=True)` | list contains extracted kind |
| ER-D2-02 | Duplicate kinds not added twice | `len` invariant |
| ER-D2-03 | `SubAgentHeader.update` renders glyphs for known kinds | `"⏱"` in badges text |
| ER-D2-04 | Max 3 glyphs rendered (4th dropped) | `len(glyphs) <= 3` |
| ER-D2-05 | Accessible mode: text form `err-kinds:timeout,auth` | glyph-free assertion |
| ER-D2-06 | `error_count==0`: no glyphs appended | segments list has no `"error-kinds"` |

**Total: 21 tests.**

---

## Implementation order

1. `--completing` class + `set_timer` in `set_result_summary` (B-2)
2. `HERMES_DETERMINISTIC` guard (B-2)
3. `ToolAccent` CSS for `--completing` in `hermes.tcss` (B-2)
4. Inject synthetic `copy_err` action into `actions_to_render` when `stderr_tail` present (C-1)
5. `_header_remediation_hint` storage on ToolPanel + header (C-2A)
6. `"remediation"` tail segment in `_render_v4` (C-2B)
7. `"remediation"` in `_DROP_ORDER` (C-2C — part of F-1/F-2 combined line change)
8. `_child_error_kinds` list + `_extract_error_kind` on SubAgentPanel (D-2A)
9. `SubAgentHeader.update` mini-glyphs (D-2B)
10. Tests
