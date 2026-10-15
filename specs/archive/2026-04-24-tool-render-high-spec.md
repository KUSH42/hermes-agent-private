# Tool Rendering — HIGH Issues Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** H1 (chip tone contract), H2 (shell-pipeline false positives), H3 (read+write grouping), H4 (collapsed-group append), H5 (`_reset_label` missing)
**Test file:** `tests/tui/test_tool_render_high.py`
**Estimated tests:** 34

---

## Summary

Five HIGH-severity issues in the tool call rendering pipeline surfaced by the 2026-04-24 design audit. All five degrade the trust the user places in the inline tool display: chip colors mean different things in different categories (H1), the shell-pipeline rule groups unrelated commands (H2), the most common agent pattern (read→write same file) shows as two disconnected panels (H3), appending to a collapsed group silently hides the new call (H4), and a live `AttributeError` is swallowed by a bare `except Exception: pass` in `refresh_skin` (H5). This spec fixes each at the source and adds tests that lock the corrected semantics.

---

## H1 — Chip tone contract is inconsistent across categories

### Problem

`Chip.tone` values are assigned ad-hoc per parser. Same semantic state gets different colors across categories.

- `hermes_cli/tui/tool_result_parse.py:~800-805` — `web_result_v4` sets HTTP 4xx chip to `"neutral"` (gray). 4xx is a failure.
- `hermes_cli/tui/tool_result_parse.py:~365-367` — `file_result_v4` uses `"warning"` (yellow) for diff-deletions. Yellow collides with web `"warning"` (3xx redirect), which has unrelated meaning.
- `hermes_cli/tui/tool_result_parse.py:445` — `shell_result_v4` uses `"error"` for non-zero exit. ✓ correct.
- `hermes_cli/tui/tool_result_parse.py:866, 908` — `mcp_result_v4` uses `"accent"` for source chip (ok) and `"error"` for failure (ok).

Result: user cannot learn "red = failure, yellow = partial, green = ok" because parsers lie.

### Fix

**1. Pin the contract in `Chip` docstring (`tool_result_parse.py:180-185`):**

```python
@dataclass(frozen=True, slots=True)
class Chip:
    """Summary chip rendered in header / footer.

    Tone contract (do not violate):
      - "error"   : failure (exit != 0, HTTP >= 400, exception, disconnect)
      - "warning" : recoverable / partial (stderr with exit=0, HTTP 3xx,
                    artifacts_truncated, diff deletions, retry succeeded)
      - "success" : confirmed ok (exit=0 with output, HTTP 2xx, diff additions)
      - "accent"  : provenance / source tag (mcp server, tool name)
      - "neutral" : count-only (match counts, byte counts, sizes)
    """
    text: str
    kind: ChipKind
    tone: ChipTone = "neutral"
    remediation: str | None = None  # A2: hint shown in footer for error chips
```

**2. Rewrite offenders:**

`web_result_v4` (`tool_result_parse.py:~795-810`):

```python
# before
if 200 <= status < 300:
    tone = "success"
elif 300 <= status < 400:
    tone = "warning"
else:
    tone = "neutral"  # BUG

# after
if 200 <= status < 300:
    tone = "success"
elif 300 <= status < 400:
    tone = "warning"
elif 400 <= status:
    tone = "error"
else:
    tone = "neutral"  # status unknown / not extracted
```

`file_result_v4` (`tool_result_parse.py:~360-370`):

```python
# before
chips.append(Chip(f"+{added}", "diff+", "success"))
chips.append(Chip(f"-{removed}", "diff-", "warning"))

# after — deletions are not warnings; they are the counterpart to additions.
chips.append(Chip(f"+{added}", "diff+", "success"))
chips.append(Chip(f"-{removed}", "diff-", "error"))
```

(Rationale: in unified diffs, `+` = add line = green, `-` = del line = red. "warning" yellow is reserved for partial/recoverable outcomes, not routine diff lines.)

**3. Add module-level `_TONE_BY_KIND` near `Chip` definition (`tool_result_parse.py:~186`) and `__post_init__` in `ResultSummaryV4` (`tool_result_parse.py:~204-214`):**

`_TONE_BY_KIND` must be module-level (not defined inside `__post_init__`) to avoid re-creating the dict on every instantiation:

```python
# module-level, after Chip definition (~line 186)
_TONE_BY_KIND: dict[ChipKind, set[ChipTone]] = {
    "diff+":      {"success"},
    "diff-":      {"error"},
    "bytes":      {"neutral"},
    "count":      {"neutral", "success"},
    "status":     {"success", "warning", "error", "neutral"},
    "exit":       {"error", "success"},
    "mcp-source": {"accent"},
    "mcp-error":  {"error"},
}
```

```python
# inside ResultSummaryV4 class
def __post_init__(self) -> None:
    for chip in self.chips:
        allowed = _TONE_BY_KIND.get(chip.kind)
        if allowed is not None and chip.tone not in allowed:
            raise ValueError(
                f"Chip(kind={chip.kind!r}) cannot have tone={chip.tone!r}; "
                f"allowed: {sorted(allowed)}"
            )
```

### Behavior table

| kind       | allowed tones                            |
|------------|------------------------------------------|
| diff+      | success                                  |
| diff-      | error                                    |
| bytes      | neutral                                  |
| count      | neutral, success                         |
| status     | success, warning, error, neutral         |
| exit       | error, success                           |
| mcp-source | accent                                   |
| mcp-error  | error                                    |

### Tests (8)

- `test_web_4xx_chip_tone_is_error` — HTTP 404 → `Chip.tone == "error"`
- `test_web_5xx_chip_tone_is_error` — HTTP 503 → `Chip.tone == "error"`
- `test_web_3xx_chip_tone_is_warning` — HTTP 301 → `Chip.tone == "warning"`
- `test_web_2xx_chip_tone_is_success` — HTTP 200 → `Chip.tone == "success"`
- `test_file_diff_del_tone_is_error` — patch with 3 deletions → `Chip(kind="diff-").tone == "error"`
- `test_file_diff_add_tone_is_success` — patch with 3 additions → `Chip(kind="diff+").tone == "success"`
- `test_result_summary_v4_rejects_bad_tone` — constructing `ResultSummaryV4(chips=(Chip("+1","diff+","error"),))` raises `ValueError`
- `test_result_summary_v4_accepts_tone_contract` — each `(kind, tone)` in `_TONE_BY_KIND` constructs without error

---

## H2 — Shell-pipeline grouping false-positives on unrelated commands

### Problem

`hermes_cli/tui/tool_group.py:637-656` — Rule 3 groups any two SHELL calls when either:
- both are within `shell_pipeline_ms` (default 500 ms), OR
- **previous** command contains `&&`, `||`, `;`, `|`.

Temporal-only path is the bug. Two unrelated `bash(ls)` + `bash(echo hi)` calls 100 ms apart group under header "shell pipeline · ls". Summary names only the first command — actively misleading.

### Fix

**1. Add `RULE_SHELL_BATCH = 32` constant alongside existing `RULE_SHELL_PIPE = 3` (`tool_group.py:48-51`):**

```python
RULE_DIFF_ATTACH  = 1
RULE_SEARCH_OPEN  = 2
RULE_SHELL_PIPE   = 3
RULE_SEARCH_BATCH = 31  # "3b" in spec
RULE_SHELL_BATCH  = 32  # temporal cluster without pipeline operators
```

**2. Add module-level regex and update Rule 3 in `_find_rule_match` (`tool_group.py:634-654`):**

```python
_PIPELINE_OPS_RE = re.compile(r"(?:&&|\|\||;|(?<!\|)\|(?!\|))")

# Rule 3: Shell pipeline / batch
if (
    _is_category(new_panel, ToolCategory.SHELL)
    and _is_category(prev, ToolCategory.SHELL)
):
    prev_cmd = _get_header_label(prev) or ""
    new_cmd  = _get_header_label(new_panel) or ""
    has_operator = bool(
        _PIPELINE_OPS_RE.search(prev_cmd) or _PIPELINE_OPS_RE.search(new_cmd)
    )
    prev_start = getattr(prev, "_start_time", None)
    new_start = getattr(new_panel, "_start_time", None)
    try:
        from hermes_cli.config import read_raw_config
        pipeline_ms = int(read_raw_config().get("display", {}).get("shell_pipeline_ms", 500))
    except Exception:
        pipeline_ms = 500
    within_window = (
        prev_start is not None
        and new_start is not None
        and abs(new_start - prev_start) < pipeline_ms / 1000.0
    )
    wide_window = (
        prev_start is not None
        and new_start is not None
        and abs(new_start - prev_start) < pipeline_ms * 4 / 1000.0
    )
    if has_operator and (within_window or wide_window):
        return prev, RULE_SHELL_PIPE   # true pipeline
    if within_window:
        return prev, RULE_SHELL_BATCH  # temporal cluster only
```

**3. Update `_build_summary_text` (`tool_group.py:555-579`) to handle `RULE_SHELL_BATCH`:**

```python
elif rule == RULE_SHELL_PIPE:
    if children:
        cmd = _get_header_label(children[0])
        if cmd:
            return f"shell pipeline · {cmd[:40]}"
    return "shell pipeline"
elif rule == RULE_SHELL_BATCH:
    n = len(children)
    first = _get_header_label(children[0])[:24] if children else ""
    last  = _get_header_label(children[-1])[:24] if children else ""
    if n > 2 and first and last:
        return f"{n} shell calls · {first} … {last}"
    elif first and last and first != last:
        return f"shell · {first} · {last}"
    return f"{n} shell calls"
```

### Behavior table

| prev cmd            | new cmd      | dt    | Rule outcome                              |
|---------------------|--------------|-------|-------------------------------------------|
| `ls \| head`        | `wc -l`      | 200ms | `RULE_SHELL_PIPE` → "shell pipeline · ls..."|
| `ls && make`        | `make test`  | 800ms | `RULE_SHELL_PIPE` (ops allow 4× window)   |
| `ls`                | `echo hi`    | 100ms | `RULE_SHELL_BATCH` → "2 shell calls · ls · echo" |
| `ls`                | `echo hi`    | 800ms | no group                                  |
| `true`              | `false`      | 50ms  | `RULE_SHELL_BATCH` (no operators)         |
| `find . \| grep x`  | `grep y`     | 300ms | `RULE_SHELL_PIPE`                         |

### Tests (7)

- `test_shell_pipeline_with_operator_groups_long_window` — `ls && make` + `make test` 800 ms apart → rule `RULE_SHELL_PIPE`
- `test_shell_pipeline_summary_names_pipeline` — `RULE_SHELL_PIPE` → summary starts with `"shell pipeline"`
- `test_shell_temporal_only_groups_as_batch` — two unrelated cmds 100 ms apart → rule `RULE_SHELL_BATCH`, summary starts with `"2 shell calls"` not `"shell pipeline"`
- `test_shell_temporal_batch_names_first_and_last` — `RULE_SHELL_BATCH` summary contains both first and last command previews
- `test_shell_no_operator_outside_window_no_group` — two unrelated cmds 800 ms apart → no group
- `test_shell_pipeline_operator_only_in_new_cmd` — `ls` + `ls | wc` 300 ms → `RULE_SHELL_PIPE`
- `test_shell_single_pipe_detected_not_double` — `a | b` detected, `a || b` detected, `a ||| b` does not double-match

---

## H3 — Read + Write on same path does not group

### Problem

`hermes_cli/tui/tool_group.py` — no rule pairs a FILE-read with a subsequent FILE-write/patch on the same path. Rule 1 (diff-attach) matches only when the **new** tool is a diff tool and the **prev** is any completed tool; `_find_diff_target` (`tool_group.py:495-509`) scans backward for write candidates, but the inverse — read-then-write — has no handler. Widget-path Rule 4 (same-path chain) was explicitly dropped (`response_flow.py:21` comment).

Result: `Read("x.py")` + `Edit("x.py")` render as two disconnected panels, even though they are semantically one edit session.

### Fix

**1. Add `RULE_FILE_EDIT = 4` constant (`tool_group.py:48-52`):**

```python
RULE_DIFF_ATTACH  = 1
RULE_SEARCH_OPEN  = 2
RULE_SHELL_PIPE   = 3
RULE_SEARCH_BATCH = 31
RULE_SHELL_BATCH  = 32
RULE_FILE_EDIT    = 4
```

**2. Add module-level sets and Rule 4 in `_find_rule_match` before Rule 1 (`tool_group.py:601-620`):**

```python
_FILE_WRITE_TOOLS = frozenset({"patch", "write_file", "create_file", "edit_file", "str_replace_editor"})
_FILE_READ_TOOLS  = frozenset({"read_file", "view"})

# Rule 4: File-edit pairing (read followed by write on same path)
# Evaluated BEFORE Rule 1 so a subsequent patch doesn't diff-attach to the
# write instead of forming a proper read→write→patch trio under Rule 1.
prev_name = getattr(prev, "_tool_name", "") or ""
new_name  = getattr(new_panel, "_tool_name", "") or ""
if prev_name in _FILE_READ_TOOLS and new_name in _FILE_WRITE_TOOLS:
    prev_path = _get_header_label(prev)
    new_path  = _get_header_label(new_panel)
    if prev_path and new_path and prev_path == new_path:
        prev_start = getattr(prev, "_start_time", None)
        new_start  = getattr(new_panel, "_start_time", None)
        try:
            from hermes_cli.config import read_raw_config
            attach_window = float(
                read_raw_config().get("display", {}).get("diff_attach_window_s", 15.0)
            )
        except Exception:
            attach_window = 15.0
        gap = (
            abs(new_start - prev_start)
            if prev_start is not None and new_start is not None
            else 0.0
        )
        if gap <= attach_window:
            return prev, RULE_FILE_EDIT
```

Reuses existing `diff_attach_window_s` (default 15.0) config key.

**3. Update `_build_summary_text` (`tool_group.py:555-579`) to handle `RULE_FILE_EDIT`:**

```python
elif rule == RULE_FILE_EDIT:
    label = _get_header_label(children[-1]) if children else None
    basename = os.path.basename(label) if label else ""
    return f"edited {basename}" if basename else "edited file"
```

**4. Evaluate Rule 4 (file-edit) before Rule 1 (diff-attach) in `_find_rule_match`** — already captured in the placement in step 2.

### Behavior table

| prev tool         | new tool      | same path? | dt    | outcome                       |
|-------------------|---------------|------------|-------|-------------------------------|
| `read_file(a.py)` | `edit(a.py)`  | yes        | 2 s   | group "edited a.py"           |
| `read_file(a.py)` | `edit(b.py)`  | no         | 2 s   | no group                      |
| `read_file(a.py)` | `edit(a.py)`  | yes        | 30 s  | no group (outside window)     |
| `read_file(a.py)` | `bash(cat)`   | —          | 2 s   | no group                      |
| `view(a.py)`      | `patch(a.py)` | yes        | 5 s   | group "edited a.py"           |

### Tests (6)

- `test_read_then_edit_same_path_groups` — `read_file(a.py)` + `edit_file(a.py)` → rule integer `RULE_FILE_EDIT`
- `test_read_then_edit_summary_names_basename` — summary text == `"edited a.py"`
- `test_read_then_edit_different_paths_no_group` — different paths → no group
- `test_read_then_edit_outside_window_no_group` — 30 s gap → no group
- `test_read_then_shell_no_group` — read + bash on same path → no group
- `test_view_then_patch_groups` — `view` is read alias; `patch` is write alias; group formed

---

## H4 — Appending to a collapsed ToolGroup leaves the new panel invisible

### Problem

`hermes_cli/tui/tool_group.py:735-749` — `_do_append_to_group` mounts the new ToolPanel inside the existing `GroupBody` but does not modify `group.collapsed`. When the group was collapsed before the append, the new panel lands in a hidden container. User sees no visual change; assumes the tool call was dropped.

### Fix

**Auto-expand the group and flash the GroupHeader on append:**

```python
# tool_group.py: _do_append_to_group (~line 733)
async def _do_append_to_group(
    group: "ToolGroup",
    new_panel: Widget,
    message_panel: Widget,
) -> None:
    if new_panel.parent is message_panel:
        await new_panel.remove()
    if group._body is not None:
        await group._body.mount(new_panel)
    group.recompute_aggregate()
    if group.collapsed:
        group.collapsed = False          # reveal the new panel
        if group._header is not None:
            group._header.add_class("--group-appended")
            group.set_timer(0.6, lambda: group._header.remove_class("--group-appended"))
    try:
        group.app._svc_browse.rebuild_browse_anchors()
    except Exception:
        pass
```

TCSS (`hermes_cli/tui/hermes.tcss`):

```tcss
GroupHeader.--group-appended {
    background: $accent 20%;
    transition: background 300ms in_out_cubic;
}
```

### Behavior table

| state before append | action        | state after                                 |
|---------------------|---------------|---------------------------------------------|
| collapsed           | append panel  | expanded, header flashes 600 ms             |
| expanded            | append panel  | expanded, no flash                          |
| collapsed, no focus | append panel  | expanded, focus unchanged                   |

### Tests (4)

- `test_append_to_collapsed_group_expands` — group collapsed → append → `group.collapsed is False`
- `test_append_to_expanded_group_no_flash` — group expanded → append → header does not gain `--group-appended`
- `test_append_to_collapsed_group_flashes_header` — collapsed → append → header has `--group-appended` class within one tick
- `test_flash_class_removed_after_timer` — advance 700 ms → class gone

---

## H5 — `OmissionBar._reset_label()` missing, call swallowed

### Problem

`hermes_cli/tui/tool_blocks/_streaming.py:612-616` — `refresh_skin` iterates over both omission bars and calls `btn.label = OmissionBar._reset_label()`, treating `_reset_label` as a class-level callable returning a string. `OmissionBar` (`hermes_cli/tui/tool_blocks/_shared.py:480-703`) defines no such method. The two-line block is caught by `except Exception: pass` at line 615, swallowing `AttributeError` silently. The reset button label stays stale after `refresh_skin`; user sees wrong label.

Actual call site (`_streaming.py:610-616`):
```python
for bar in (self._omission_bar_top, self._omission_bar_bottom):
    if bar is not None and bar.is_mounted:
        try:
            btn = bar.query_one(".--ob-cap", Button)
            btn.label = OmissionBar._reset_label()
        except Exception:
            pass
```

Violates project rule: every `except` must re-raise, `log(exc_info=True)`, or carry an explanatory comment (`.claude/CLAUDE.md` → "Code quality").

### Fix

**1. Define `_reset_label` as `@staticmethod` in `OmissionBar` (`_shared.py`) returning the canonical button label string:**

The call site already accesses it as `OmissionBar._reset_label()` and assigns the result to `btn.label`, so the method must return a string:

```python
# _shared.py — OmissionBar class
@staticmethod
def _reset_label() -> str:
    """Return the canonical label for the reset ([reset]) button."""
    return "[reset]"
```

(The reset button is the `.--ob-cap` button yielded in `compose()` at line 536 with initial label `[reset]`.)

**2. Replace the bare swallow in `_streaming.py:610-616` with targeted handling:**

```python
# before
for bar in (self._omission_bar_top, self._omission_bar_bottom):
    if bar is not None and bar.is_mounted:
        try:
            btn = bar.query_one(".--ob-cap", Button)
            btn.label = OmissionBar._reset_label()
        except Exception:
            pass

# after
for bar in (self._omission_bar_top, self._omission_bar_bottom):
    if bar is not None and bar.is_mounted:
        try:
            btn = bar.query_one(".--ob-cap", Button)
            btn.label = OmissionBar._reset_label()
        except NoMatches:
            logger.debug("omission bar reset button not found during skin refresh", exc_info=True)
        except AttributeError as exc:
            logger.warning("omission bar API drift in refresh_skin: %s", exc, exc_info=True)
```

### Behavior table

| scenario                                  | outcome                                        |
|-------------------------------------------|------------------------------------------------|
| `refresh_skin` called, bar mounted        | `.--ob-cap` label reset to `"[reset]"`         |
| `refresh_skin` called, bar not mounted    | `is_mounted` guard skips; no exception         |
| `.--ob-cap` button missing (future drift) | `NoMatches` caught, debug log                  |
| `_reset_label` removed (API break)        | `AttributeError` caught, warning log           |

### Tests (5)

- `test_reset_label_returns_string` — `OmissionBar._reset_label()` returns `"[reset]"`
- `test_refresh_skin_resets_cap_button_label` — mount bar, mutate `.--ob-cap` label, call `refresh_skin` → label restored to `"[reset]"`
- `test_refresh_skin_skips_unmounted_bar` — bar not mounted → no exception raised
- `test_streaming_swallow_logs_on_nomatches` — monkeypatch bar.query_one to raise NoMatches → `logger.debug` called with exc_info
- `test_streaming_swallow_logs_on_attribute_error` — monkeypatch bar.query_one to raise AttributeError → `logger.warning` called

---

## Implementation order

1. **H5 first** — live `AttributeError` under a bare swallow. Staticmethod + targeted exception handling; stabilises test baseline for the rest.
2. **H1** — add `_TONE_BY_KIND` module-level constant + `ResultSummaryV4.__post_init__` validator + fix `web_result_v4` 4xx tone + fix `file_result_v4` diff- tone. Rerunning existing parser tests after H1 verifies the whole v4 surface against the tone contract.
3. **H2 + H3 together** — both touch `tool_group.py` constants, `_find_rule_match`, and `_build_summary_text`. Add `RULE_SHELL_BATCH = 32` and `RULE_FILE_EDIT = 4`; land Rule 4 block before Rule 1 in `_find_rule_match`; add `RULE_SHELL_BATCH` / `RULE_FILE_EDIT` branches to `_build_summary_text`.
4. **H4** — smallest; depends on `tool_group.py` being stable after H2/H3.

---

## Test file layout

```python
# tests/tui/test_tool_render_high.py

class TestH1ChipToneContract: ...      # 8 tests
class TestH2ShellPipelineGrouping: ... # 7 tests
class TestH3FileEditPairing: ...       # 6 tests
class TestH4CollapsedGroupAppend: ...  # 4 tests
class TestH5OmissionBarReset: ...      # 5 tests
# Regression slice:
class TestHighRegressions: ...         # 4 tests (cross-rule ordering, Rule4-before-Rule1, validator off-path, flash timer unit)
# Total: 34 tests
```

All tests use targeted mocks (`_FakeInput`, `SimpleNamespace`, `MagicMock` for widget queries). H4 flash-timer test uses Textual `Pilot.pause(0.7)` with a minimal mounted DOM (`_header` / `_body` attributes). No full-app runs.
