# Banner — Truncation Consistency Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-01
**Branch base:** `feat/textual-migration`
**Addresses:** Startup screen audit MED-5, MED-7, MED-8
**Test file:** `tests/tui/test_banner_truncation.py`
**Estimated tests:** 14

---

## Summary

Three different ellipsis patterns coexist in the banner overflow rendering: `…+5 more` (skill overflow, correct), `(and 9 more toolsets...)` (toolset overflow, ASCII dots), and bare `...` (per-toolset tool overflow with no count). CWD path is mid-segment truncated (`/home/xush/.hermes/hermes-age…`) hiding the leaf directory the user cares about most. Session ID is rendered as-is (12-char uuid hex via `SessionManager.new_id() = uuid.uuid4().hex[:12]`); it usually fits but should be guarded against future format changes. Standardize the ellipsis pattern and the cwd-truncation strategy; add a defensive guard for session ID width.

---

## BT-1 — Standardize overflow ellipsis to `…+N more`

### Problem

`hermes_cli/banner.py` has three overflow renderings:

```python
# banner.py:506 — skills overflow (correct form)
return ", ".join(rendered) + f" …+{remaining} more"

# banner.py:662 — toolsets overflow (ASCII dots, no chip prefix)
right_lines.append(f"[dim {dim}](and {remaining_toolsets} more toolsets...)[/]")

# banner.py:638-657 — per-toolset tool overflow (bare "...", no count)
short_names.append("...")
# rendered as: tool1, tool2, tool3, ...
```

### Fix

Use `…+N more` everywhere.

**Toolsets overflow (line 662):**

```python
right_lines.append(f"[dim {dim}]…+{remaining_toolsets} more toolsets[/]")
```

**Per-toolset tool overflow (lines 638-657):** rewrite to compute `remaining` and emit a single trailing chip with the count. **Unify the outer guard threshold with the inner per-name budget:** the existing source uses 45 (outer) vs 42 (inner), creating a 3-char dead zone where joined names enter the truncation block but no name actually overflows (silent no-op). Use 42 for both.

```python
sorted_names = sorted(tool_names)
if len(", ".join(sorted_names)) > 42:
    short_names = []
    length = 0
    overflow_count = 0
    for i, name in enumerate(sorted_names):
        if length + len(name) + 2 > 42:
            overflow_count = len(sorted_names) - i  # includes current name
            break
        short_names.append(name)
        length += len(name) + 2
    colored_names = []
    for name in short_names:
        if name in disabled_tools:
            colored_names.append(f"[red]{name}[/]")
        elif name in lazy_tools:
            colored_names.append(f"[yellow]{name}[/]")
        else:
            colored_names.append(f"[{text}]{name}[/]")
    if overflow_count > 0:
        colored_names.append(f"[dim {dim}]…+{overflow_count} more[/]")
    tools_str = ", ".join(colored_names)
```

**Note on first-item budget:** the loop tests `length + len(name) + 2 > 42` even on the first iteration when `length == 0` and no separator is needed. This over-counts the budget by 2 chars for the first name. The behavior is preserved from the existing code (line 641) deliberately — fixing it would change which tools fit and risk visual regressions across all banners. Treat as intentional carry-over.

### Behavior table

| Site | Before | After |
|------|--------|-------|
| Skill list (already correct) | `…+5 more` | unchanged |
| Toolset overflow | `(and 9 more toolsets...)` | `…+9 more toolsets` |
| Tool list overflow (illustrative: N fit out of 15) | `tool1, tool2, toolN, ...` (existing code appends a single `...` sentinel as the LAST element after the fitting names; no count, no mid-list ellipsis. Exact N depends on name lengths and the first-item over-count noted below) | `tool1, tool2, toolN, …+(15-N) more` |
| Tool list, no overflow | `tool1, tool2, tool3` | unchanged |

### Tests (5)

- `test_toolset_overflow_uses_ellipsis_chip` — with 12 toolsets, joined `right_lines` contains `…+4 more toolsets` and does NOT contain `(and `
- `test_tool_list_overflow_shows_count` — toolset with 20 long tool names → rendered string contains `…+N more` where N equals exact remaining count (assert N matches `20 - len(fit_names)`)
- `test_no_overflow_no_chip` — toolset with 2 short tools renders without any `…` substring
- `test_skills_overflow_unchanged` — `_format_skill_list(["a"]*100, width=20)` still returns string ending with `…+N more`
- `test_overflow_chip_styled_dim` — overflow chip in tool list renders with `dim` color (not `text` / `yellow` / `red`)

---

## BT-2 — Session ID width guard

### Problem

`banner.py:601-602`:

```python
if session_id:
    left_renderables.append(Text.from_markup(f"[dim {session_color}]Session: {session_id}[/]"))
```

Current ID format is `uuid.uuid4().hex[:12]` (12 lowercase hex chars, e.g. `a3f8c1d9b20e`) per `SessionManager.new_id()` at `tui/session_manager.py:138-139`. With the `Session: ` prefix that is 21 chars total, which fits inside `_hero_width` (~30) on every realistic terminal — so today the user never sees truncation and the screenshot's `…` was caused by upstream code that prefixed a date that no longer exists.

A defensive width guard is still warranted because:
- Custom `--session` CLI args can be arbitrary length (free-form user input).
- Any future format change won't silently degrade.

### Fix

Add a generic helper that truncates by keeping the **tail** of the ID (since uuid hex tails are the disambiguator). For ID short enough, return as-is.

```python
def _format_session_id(sid: str, max_len: int) -> str:
    """Width-cap a session id, preserving the tail (the discriminator).

    Returns sid if short enough; otherwise emits "…<tail>" up to max_len chars.
    Empty input returns empty.
    """
    if not sid:
        return ""
    max_len = max(1, max_len)
    if len(sid) <= max_len:
        return sid
    if max_len == 1:
        return "…"
    tail_len = max_len - 1  # 1 char for the leading ellipsis
    return "…" + sid[-tail_len:]
```

Apply in builder:

```python
if session_id:
    sid_budget = max(1, _hero_width - len("Session: "))
    sid_display = _format_session_id(session_id, max_len=sid_budget)
    left_renderables.append(
        Text.from_markup(f"[dim {session_color}]Session: {sid_display}[/]")
    )
```

`_hero_width` is already computed at `banner.py:567`. Subtracting `len("Session: ")` (= 9) gives the budget for the ID itself.

### Behavior table

| sid                    | max_len | Output |
|------------------------|---------|--------|
| `""` (empty)           | any     | `""` |
| `a3f8c1d9b20e` (12)    | 21      | `a3f8c1d9b20e` (fits) |
| `a3f8c1d9b20e` (12)    | 8       | `…1d9b20e` (7-char tail) |
| `verylongcustomid`     | 5       | `…omid` (4-char tail) |
| any                    | 1       | `…` |
| any                    | 0 / negative | `…` (clamped via max(1, max_len)) |

### Tests (4)

- `test_session_id_short_unchanged` — `_format_session_id("abc123def456", 21)` → `"abc123def456"`
- `test_session_id_long_keeps_tail` — `_format_session_id("verylongcustomidstring", 8)` → `"…dstring"` (8 chars total: leading `…` + last 7 chars of input. With `max_len=8`, `tail_len = 8 - 1 = 7`, and `"verylongcustomidstring"[-7:] == "dstring"`)
- `test_session_id_zero_max_len_does_not_expand` — `_format_session_id("abc", 0)` returns a string of length ≤ 1 (no expansion bug)
- `test_session_id_empty_input` — `_format_session_id("", 10)` → `""`

---

## BT-3 — CWD truncation: keep tail, drop middle

### Problem

`banner.py:600`:

```python
left_renderables.append(Text.from_markup(f"[dim {dim}]{cwd}[/]"))
```

Mid-segment terminal truncation produces `/home/xush/.hermes/hermes-age…` — the leaf directory (`hermes-agent`) is exactly the one the user cares about. The home prefix is the least informative part.

### Fix

Replace `$HOME` with `~`, strip trailing slashes, then if still over budget elide middle path components keeping first segment marker and last 1-2 segments.

**Platform scope:** this helper is Linux-only. All path operations use the `"/"` string literal directly (in `startswith`, `rstrip`, `split`). `os.path.expanduser` is used only to resolve `~`. Windows path separators (`\`) are NOT supported — the project runs on Linux only (per shell/OS in environment). Do NOT substitute `os.sep` for the `"/"` literals; on Linux they are equal but the explicit literal makes the platform assumption visible.

```python
def _format_cwd(cwd: str, max_len: int) -> str:
    """Compact cwd: ~ for home, drop middle segments, keep last 1-2."""
    if not cwd:
        return ""
    home = os.path.expanduser("~")
    if cwd == home:
        return "~"
    # Linux-only project: home + "/" is sufficient. The `os.sep` form is only
    # listed for parity in case the project ever runs on Windows; on Linux
    # `os.sep == "/"` so the second clause is redundant.
    if cwd.startswith(home + "/"):
        cwd = "~" + cwd[len(home):]
    # Strip trailing separator (but preserve a bare "/" for root). os.sep is "/" on Linux.
    if len(cwd) > 1:
        cwd = cwd.rstrip("/")
    if len(cwd) <= max_len:
        return cwd
    parts = cwd.split("/")
    # parts[0] is "~" for home-relative, "" for absolute, or the first segment for relative
    if len(parts) <= 3:
        # Not enough segments to elide meaningfully; tail-truncate
        return "…" + cwd[-(max(1, max_len) - 1):]
    head = parts[0] if parts[0] else "/"
    # Try last 2 segments
    tail2 = "/".join(parts[-2:])
    candidate = f"{head}/…/{tail2}" if head != "/" else f"/…/{tail2}"
    if len(candidate) <= max_len:
        return candidate
    # Fall back to last segment only
    candidate = f"{head}/…/{parts[-1]}" if head != "/" else f"/…/{parts[-1]}"
    if len(candidate) <= max_len:
        return candidate
    # Nothing fits the structured form; tail-truncate raw
    return "…" + cwd[-(max(1, max_len) - 1):]
```

Apply in builder:

```python
cwd_display = _format_cwd(cwd, max_len=_hero_width)
left_renderables.append(Text.from_markup(f"[dim {dim}]{cwd_display}[/]"))
```

### Behavior table

| cwd                                          | max_len | Output |
|----------------------------------------------|---------|--------|
| `""`                                         | any     | `""` |
| `/home/xush` (= $HOME)                       | 30      | `~` |
| `/home/xush/proj`                            | 30      | `~/proj` |
| `/home/xush/proj/`  (trailing slash)         | 30      | `~/proj` |
| `/home/xush/.hermes/hermes-agent`            | 30      | `~/.hermes/hermes-agent` |
| `/home/xush/.hermes/hermes-agent/sub/dir`    | 24      | `~/…/sub/dir` |
| `/very/deep/nested/path/leaf`                | 16      | `/…/path/leaf` |
| `/very/deep/nested/path/leaf`                | 10      | `/…/leaf` |
| `/short`                                     | 30      | `/short` |

### Tests (5)

- `test_cwd_home_collapsed_to_tilde` — path equal to or under `$HOME` gets `~` prefix
- `test_cwd_short_path_unchanged` — path within budget returned as-is
- `test_cwd_long_path_keeps_last_two_segments` — deep path collapses to `~/…/parent/leaf` when budget allows
- `test_cwd_very_long_path_keeps_only_leaf` — when even 2 segments overflow, only leaf is kept (`~/…/leaf` or `/…/leaf`)
- `test_cwd_trailing_slash_handled` — `_format_cwd("/home/xush/proj/", 30)` → `"~/proj"` (no trailing slash, not `~/proj/`)

---

## Implementation order

All three are independent. Suggested order:

1. **BT-1** first — string-replace, no helpers
2. **BT-2** — adds `_format_session_id` helper near `_format_skill_list`
3. **BT-3** — adds `_format_cwd` helper near `_format_skill_list`; needs `import os` (verify present)

---

## Test file layout

```python
# tests/tui/test_banner_truncation.py

class TestBT1OverflowEllipsis:  ...   # 5 tests
class TestBT2SessionId:         ...   # 4 tests (helper-level, sid generator format-agnostic)
class TestBT3Cwd:               ...   # 5 tests (helper-level)
# Total: 14 tests
```

Helper tests (BT-2, BT-3) call the helper directly with synthetic inputs. BT-1 tests build the banner via `build_welcome_banner` with mocked tool/skill lists and inspect `right_lines`.

NOTE on test count: spec text says 12 in the header but the test file layout sums to 14. Authoritative count is **14** (header updated accordingly).
