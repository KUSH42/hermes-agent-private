# AUD6-ARG — Tool Header Args-Preview Redundancy

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** M-ARG-1, M-ARG-2, L-ARG-1
**Test file:** `tests/tui/test_aud6_arg_fixes.py`
**Estimated tests:** ~10

---

## Summary

Screenshots show a two-line head under each tool block:

```
▸ | ⊕ scroll  ✓ browser_scroll · 1.4s
   direction: down
✓ Scrolled  down
```

Line 2 (`direction: down`) is the header's `_format_arg_summary`. Line 3
(`✓ Scrolled  down`) is `BrowserNavigateRenderer._build_action` output. They
duplicate the same datum. The same redundancy appears for `browser_snapshot`
(`full: False` arg line vs the snapshot body that already implies fullness)
and `skill` (`name: news` arg line vs the renderer's `✦ news` header).

This spec suppresses the args-preview line when the body renderer already
restates the same field, and reformats one-bool / one-flag args from verbose
`key: value` into a compact chip (`partial`, `full`, …) when no body
restatement exists.

This is purely cosmetic — no axis changes, no concept-doc edits — but it
removes the visible noise that is now the dominant signal in browser-tool
output.

---

## M-ARG-1 — Suppress args-preview line when body renderer restates the field

### Problem

`hermes_cli/tui/tool_panel/_completion.py:183-192`:

```python
def _format_arg_summary(self) -> str:
    args = self._tool_args or {}
    if not args:
        return ""
    for key in ("command", "cmd", "shell_command", "path", "pattern", "query", "url"):
        val = args.get(key)
        if val is not None:
            return str(val)
    first = next(iter(args.values()), None)
    return str(first) if first is not None else ""
```

For `browser_scroll(direction="down")` this returns `"down"` — but the body
renderer (`BrowserNavigateRenderer._build_action`) already displays `✓ Scrolled
down`. Visible redundancy.

For `browser_snapshot(full=False)` it returns `"False"` — shown as `full:
False` by the header — but the body shows the full a11y tree which makes
`full=False` self-evident.

For `skill(name="news", args="...")` it returns `"news"` — but the
`SkillRenderer` build() shows `✦ news` as the body header. Three places
showing the same string.

### Fix

File: `hermes_cli/tui/tool_panel/_completion.py`

Per tool name, declare a set of arg keys that the body renderer is known to
restate; skip them in `_format_arg_summary`. Use a module-level
`_BODY_RESTATES_ARG` map:

```python
# Keys whose values are visually restated by the body renderer for this tool.
# The header arg-preview line is suppressed for these keys to avoid duplicate
# signal directly under the tool name.
_BODY_RESTATES_ARG: dict[str, frozenset[str]] = {
    "browser_scroll":   frozenset({"direction"}),
    "browser_click":    frozenset({"ref"}),
    "browser_type":     frozenset({"ref", "text"}),
    "browser_press":    frozenset({"key"}),
    "browser_navigate": frozenset({"url"}),
    "browser_snapshot": frozenset({"full"}),
    "skill":            frozenset({"skill", "name"}),
}


def _arg_summary_skip_keys(tool_name: str) -> frozenset[str]:
    from hermes_cli.tui.tool_category import strip_mcp_prefix
    return _BODY_RESTATES_ARG.get(strip_mcp_prefix(tool_name or "").lower(), frozenset())


def _format_arg_summary(self) -> str:
    args = dict(self._tool_args or {})
    skip = _arg_summary_skip_keys(self._tool_name or "")
    for k in skip:
        args.pop(k, None)
    if not args:
        return ""
    for key in ("command", "cmd", "shell_command", "path", "pattern", "query", "url"):
        val = args.get(key)
        if val is not None:
            return str(val)
    first = next(iter(args.values()), None)
    return str(first) if first is not None else ""
```

### Behavior table

| tool_name | args | Old preview | New preview |
|-----------|------|-------------|-------------|
| `browser_scroll` | `{"direction":"down"}` | `direction: down` | _(suppressed → no line)_ |
| `browser_navigate` | `{"url":"https://apnews.com"}` | `https://apnews.com` | _(suppressed; body shows URL chip)_ |
| `browser_snapshot` | `{"full": False}` | `full: False` | _(suppressed)_ |
| `browser_snapshot` | `{"full": False, "selector": ".main"}` | `full: False` | `.main` |
| `skill` | `{"skill":"news"}` | `news` | _(suppressed; body shows `✦ news`)_ |
| `skill` | `{"name":"news", "args":"top stories"}` | `news` | `top stories` |
| `Bash` | `{"command":"ls -la"}` | `ls -la` | `ls -la` (unchanged) |
| any | `{}` | `""` | `""` (unchanged) |

### Tests

1. `test_m_arg_1_browser_scroll_direction_suppressed`
2. `test_m_arg_1_browser_navigate_url_suppressed`
3. `test_m_arg_1_browser_snapshot_full_bool_suppressed`
4. `test_m_arg_1_skill_name_suppressed`
5. `test_m_arg_1_skill_with_args_kwarg_shows_args` — `skill` with both `name`
   and `args` → preview shows the `args` value.
6. `test_m_arg_1_bash_command_unchanged` — `Bash` is not in the skip map.
7. `test_m_arg_1_mcp_prefixed_tool_name_normalized` — `mcp__playwright__browser_scroll`
   resolves to the same skip set as `browser_scroll`.

---

## M-ARG-2 — Boolean / flag args render as compact chip, not `key: False`

### Problem

When the args-preview line *is* shown and the only value is a boolean (e.g.
`full=True`), the rendered preview is `True` or `full: True` (varies by
formatter call site). Neither is human-readable. A chip-style preview
(`full snapshot` / `partial snapshot`) is more readable, but adding chip
formatting widens scope — instead, this spec normalizes the bool to a short
adjective ONLY when the key is the only arg.

### Fix

In `_format_arg_summary`, after the `first` extraction, normalize booleans:

```python
first = next(iter(args.values()), None)
if first is True:
    return "yes"
if first is False:
    return "no"
return str(first) if first is not None else ""
```

This is a fallback for unknown tools whose only arg is a bool. For tools in
`_BODY_RESTATES_ARG`, the key is already suppressed (M-ARG-1) so this branch
never runs.

### Behavior table

| args | Old | New |
|------|-----|-----|
| `{"verbose": True}` (unknown tool) | `True` | `yes` |
| `{"flag": False}` (unknown tool) | `False` | `no` |
| `{"count": 0}` (unknown tool) | `0` | `0` (unchanged — int) |
| `{"count": 5}` (unknown tool) | `5` | `5` (unchanged) |
| `{"name": ""}` (unknown tool) | `""` | `""` (unchanged) |

### Tests

8. `test_m_arg_2_bool_true_renders_yes`
9. `test_m_arg_2_bool_false_renders_no`
10. `test_m_arg_2_int_zero_unchanged`

---

## L-ARG-1 — Strip embedded newlines from preview

### Problem

`_format_arg_summary` returns `str(val)` for any arg. Multi-line args
(rare — `Edit(new_string="line1\nline2")`) render with embedded `\n` glyphs
in the single-line header.

### Fix

Replace `\n` with a single space in the returned string, trim leading/trailing
whitespace, and truncate to 120 chars + `…` (matching `SkillRenderer._args_blurb`
which already does this for the body header — alignment of conventions).

```python
def _fmt_preview(s: str) -> str:
    s = str(s).replace("\n", " ").strip()
    return s[:120] + ("…" if len(s) > 120 else "")
```

Apply at every `return str(...)` site inside `_format_arg_summary`.

### Tests

(Folded into existing tests; no new test required — verify in
`test_m_arg_1_skill_with_args_kwarg_shows_args` that a multi-line value
collapses to a single line.)

---

## Implementation order

1. M-ARG-1 — add `_BODY_RESTATES_ARG` map + `_arg_summary_skip_keys` + modify
   `_format_arg_summary`.
2. M-ARG-2 — bool normalization (same function).
3. L-ARG-1 — newline strip + 120-char truncation helper (same function).
4. Targeted tests: `pytest tests/tui/test_aud6_arg_fixes.py
   tests/tui/test_tool_panel.py tests/tui/test_invariants.py`.

## Verification

- Manual: `browser_scroll` block shows ONE line under header (`✓ Scrolled
  down`), no `direction: down`.
- Manual: `browser_snapshot` block shows ONE line under header (a11y tree
  start), no `full: False`.
- Manual: `skill` block shows `✦ news` only, no `name: news` duplicate above.
- Targeted-test green on every PR (CLAUDE.md criterion 3).

## Out of scope

- Renderer swap regression — covered by `aud6-renderer-swap-early-return-spec.md`.
- Body renderer overflow when no swap occurs — symptom of H-RND-1; root fix
  is in the sibling spec.
- Concept doc updates — none. The args-preview line is presentation, not a
  named contract surface.
