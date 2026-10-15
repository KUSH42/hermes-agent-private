# Response & Reasoning Flow Engine — Deep Audit Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Files:** `hermes_cli/tui/response_flow.py`
**Test file:** `tests/tui/test_response_flow_deep_audit.py`
**Estimated tests:** 16

---

## Summary

Full read of `response_flow.py` (1480 lines) found 9 issues across both engines.
Two HIGH issues cause visible rendering-order corruption and potential crashes in
tests. Four MEDIUM issues include unguarded `app` accesses (in
`ReasoningFlowEngine._render_footnote_section` plus the math-worker dispatch path),
a state-machine gap in `flush()`, and hot-path regex recompilation. Three LOW issues
are dead code, a stale docstring, and a minor prose ordering gap.

Split criteria: all issues touch one file → single spec.

---

## Issues Catalog

| ID     | Severity | File:Line          | Problem (one-line)                                                                  | Tests |
|--------|----------|--------------------|-------------------------------------------------------------------------------------|-------|
| HIGH-1 | HIGH     | response_flow.py:710, 718, 742, 746, 755, 765, 776 | `_code_fence_buffer` not flushed before opening code/math/inline-label blocks | 5     |
| HIGH-2 | HIGH     | response_flow.py:594               | `ResponseFlowEngine.__init__` reads `panel.app.get_css_variables()` unguarded       | 2     |
| MED-1  | MEDIUM   | response_flow.py:1220, 1224, 1228, 1475 | Unguarded `self._panel.app` in math-worker dispatch + reasoning footnote render | 2     |
| MED-2  | MEDIUM   | response_flow.py:1105–1112         | `flush()` never resets orphaned non-NORMAL `_state` when `_active_block is None`    | 2     |
| MED-3  | MEDIUM   | response_flow.py:282–310, 1083    | `_strip_ansi`/`_normalize_ansi_for_render` recompile regexes; `_mount_emoji` inline `import threading` | 2     |
| MED-4  | MEDIUM   | response_flow.py:1078–1081         | `_mount_emoji` swallows all exceptions without logging                              | 1     |
| LOW-1  | LOW      | response_flow.py:375, 382          | `is_first` dead variable in `_apply_cont_indent`                                    | 1     |
| LOW-2  | LOW      | response_flow.py:420–426           | Stale "documented exception" comment in `_DimRichLogProxy.write()`                  | 0     |
| LOW-3  | LOW      | response_flow.py:916–926           | `_code_fence_buffer` not flushed before footnote/citation drain                     | 1     |

**Severity totals:** HIGH ×2, MED ×4, LOW ×3 — total 16 tests.

Line numbers in the table are the **anchor lines** where the cited construct begins;
the fix prose below cites approximate ranges (±2 lines) for context. Re-resolve
by symbol name when applying the fix.

### Out-of-scope swallows (verified, deliberately retained)

`_resolve_log_width` (lines 195/201/209) and `_make_rule` (lines 225/230) catch
`Exception` around `log_widget.size.width` / `log_widget.app.size.width` reads.
Each `except` already carries an inline comment explaining the swallow ("widget
not yet laid out", "app not available pre-mount"). They comply with the project
swallow rule and are out of scope for this spec.

---

## HIGH-1 — `_code_fence_buffer` not flushed before code block opens

### Problem

`_dispatch_normal_state` calls `_flush_block_buf()` before opening every type of
code block, but never calls `_flush_code_fence_buffer()`. When numbered-code lines
(`^\s*\d{1,3}\s*|\s+\S`) accumulate in `_code_fence_buffer` and then a fenced,
indented, or source-like code block opens, the buffered lines are not rendered until
`flush()` at end-of-turn — which places them **after** the code block widget, not
before it as the stream ordering requires.

Reproducer:
```
1 | setup output line 1
1 | setup output line 2
```python
actual_code()
```
```

`_code_fence_buffer` holds the two numbered lines. When ` ``` python` is detected
(line 755), only `_flush_block_buf()` is called; `_flush_code_fence_buffer()` is
not. The InlineCodeFence widget for the numbered lines mounts AFTER the
StreamingCodeBlock widget — wrong DOM order.

**Affected sites in `_dispatch_normal_state`** (each anchor is the actual
`self._flush_block_buf()` line — re-confirmed via `grep -n self._flush_block_buf`):

| Line | Code path |
|------|-----------|
| 710 | `was_pending_code_intro` → `_emit_complete_code_block` |
| 718 | `_pending_source_line` → open `IN_SOURCE_LIKE` block |
| 742 | block-math oneline → `_flush_math_block` |
| 746 | block-math open → `IN_MATH` state |
| 755 | fence open → `IN_CODE` state |
| 765 | indented code → `IN_INDENTED_CODE` state |
| 776 | `inline_label` (e.g. `Foo: bar`) → `_emit_complete_code_block([value])` |

Note: `_flush_block_buf()` may itself add lines to `_code_fence_buffer` (via
`_commit_prose_line`), so the correct ordering is:
  1. `_flush_code_fence_buffer()` — drain pre-existing buffer
  2. `_flush_block_buf()` — flush block-buf (may add new numbered lines if any)
  3. `_flush_code_fence_buffer()` — drain any new additions from step 2

In practice the block buffer won't hold numbered lines (setext/table lookahead is
the only content there), so a single pre-call `_flush_code_fence_buffer()` before
`_flush_block_buf()` at each site is the correct, simple fix.

### Fix

Add `self._flush_code_fence_buffer()` immediately before every `_flush_block_buf()`
call in `_dispatch_normal_state`:

```python
# Line 710 (was_pending_code_intro branch):
self._flush_code_fence_buffer()
self._flush_block_buf()
self._emit_complete_code_block([raw])
return True

# Line 718 (pending source → IN_SOURCE_LIKE):
self._flush_code_fence_buffer()
self._flush_block_buf()
self._state = "IN_SOURCE_LIKE"
...

# Line 742 (math oneline):
self._flush_code_fence_buffer()
self._flush_block_buf()
self._flush_math_block(oneline)

# Line 746 (math open):
self._flush_code_fence_buffer()
self._flush_block_buf()
self._math_lines = []
...

# Line 755 (fence open):
self._flush_code_fence_buffer()
self._flush_block_buf()
self._state = "IN_CODE"
...

# Line 765 (indented code):
self._flush_code_fence_buffer()
self._flush_block_buf()
self._state = "IN_INDENTED_CODE"
...

# Line 776 (inline_label):
self._flush_code_fence_buffer()
self._flush_block_buf()
label = f"{inline_label[0]}:"
...
self._emit_complete_code_block([value])
return True
```

### Tests (5)

- `test_high1_numbered_lines_before_fence` — feed 2 numbered lines then ```` ```python ````;
  assert InlineCodeFence widget mounts before StreamingCodeBlock (check
  `panel._mount_nonprose_block.call_args_list` ordering)
- `test_high1_numbered_lines_before_indented_code` — same with 4-space-indented line;
  numbered buffer must flush before indented block opens
- `test_high1_numbered_lines_before_source_like` — feed numbered line, then two
  consecutive source-like lines; InlineCodeFence must appear before source block
- `test_high1_numbered_lines_before_math` — feed numbered lines then `$$expr$$`;
  buffer flushed before math path
- `test_high1_numbered_lines_before_inline_label` — feed numbered lines then
  `"Result: 42"`; assert InlineCodeFence (numbered-buffer flush) mounts before
  the inline-label `_emit_complete_code_block` widget

---

## HIGH-2 — `ResponseFlowEngine.__init__` unguarded `panel.app` access

### Problem

`response_flow.py` line 594:

```python
self._skin_vars: dict[str, str] = panel.app.get_css_variables()
```

`panel.app` raises `AttributeError` in tests that construct `ResponseFlowEngine`
with a stub panel where `.app` is a `MagicMock` property but `get_css_variables`
is not set. More importantly, if `panel.app` is `None` (detached panel), this raises
before the engine is initialized. Every other `_app` read in this same `__init__`
(lines 596–604) uses `getattr(_app, ..., default)` safely. Only line 594 is
unguarded.

`ReasoningFlowEngine.__init__` (lines 1424–1428) already uses the correct pattern:
```python
_app_b1 = getattr(panel, "app", None)
if _app_b1 is not None and hasattr(_app_b1, "get_css_variables"):
    self._skin_vars = _app_b1.get_css_variables()
else:
    self._skin_vars = {}
```

### Fix

Replace line 594 (the unguarded read):

```python
# OLD
self._skin_vars: dict[str, str] = panel.app.get_css_variables()

# NEW
_app = getattr(panel, "app", None)
self._skin_vars: dict[str, str] = (
    _app.get_css_variables()
    if _app is not None and hasattr(_app, "get_css_variables")
    else {}
)
```

Then reuse `_app` for the subsequent reads (lines 596–604), eliminating the repeated
`getattr(panel, "app", None)`:

```python
self._math_enabled = getattr(_app, "_math_enabled", True)
self._math_renderer_mode = getattr(_app, "_math_renderer", "auto")
self._math_dpi = getattr(_app, "_math_dpi", 150)
self._math_max_rows = getattr(_app, "_math_max_rows", 12)
self._mermaid_enabled = getattr(_app, "_mermaid_enabled", True)
self._citations_enabled = getattr(_app, "_citations_enabled", True)
self._emoji_registry = getattr(_app, "_emoji_registry", None)
self._emoji_images_enabled = getattr(_app, "_emoji_images_enabled", True)
```

(Verified: `_app` is local to `__init__` and not referenced after line 604, so
the rename does not collide with any later reads.)

### Tests (2)

- `test_high2_init_no_app` — construct `ResponseFlowEngine` with
  `type(panel).app = PropertyMock(return_value=None)` (so `getattr(panel, "app", None)`
  returns `None`); must not raise; `engine._skin_vars == {}`;
  `engine._math_enabled is True` (the `getattr(_app, "_math_enabled", True)` default
  fires because `_app is None`)
- `test_high2_init_app_no_get_css_variables` — `panel.app = SimpleNamespace()` (an
  empty namespace, **not** a `MagicMock` — `MagicMock` would auto-spawn
  `get_css_variables` and make `hasattr(_app, "get_css_variables")` always True,
  defeating the test); must not raise; `engine._skin_vars == {}`. Set
  `panel.app._math_enabled = False` and assert `engine._math_enabled is False`
  to confirm the subsequent `getattr` reads use the same `_app` reference.

---

## MED-1 — Unguarded `self._panel.app` in math-worker dispatch and reasoning footnote

### Problem

Two sites in `ResponseFlowEngine` / `ReasoningFlowEngine` read `self._panel.app`
without guarding for a detached panel. Either site raises `AttributeError` if
`panel.app` is `None`.

**Site A — math-worker dispatch (`ResponseFlowEngine._flush_math_block`, lines ~1220, 1224, 1228):**

```python
def _render_worker() -> None:
    path = _get_math_renderer().render_block(latex_copy, dpi=dpi)
    if path is None:
        unicode_repr = _get_math_renderer().render_unicode(latex_copy)
        self._panel.app.call_from_thread(self._mount_math_unicode, unicode_repr)   # raises
    else:
        self._panel.app.call_from_thread(self._mount_math_image, path, max_rows)   # raises

self._panel.app.run_worker(_render_worker, thread=True)   # raises
```

The worker is dispatched after `_dispatch_normal_state` matches a math-open
line. If the panel is unmounted between dispatch and worker execution (or in a
test that stubs `panel.app = None`), each `self._panel.app` read raises.

**Site B — reasoning footnote (`ReasoningFlowEngine._render_footnote_section`, line ~1475):**

```python
def _render_footnote_section(self) -> None:
    if not getattr(self._panel.app, "_reasoning_rich_prose", True):
        return
    super()._render_footnote_section()
```

`self._panel.app` raises if the panel is detached between footnote collection
and `flush()`. All other `app` reads in both engines use
`getattr(panel, "app", None)`.

### Fix

**Site A** — guard `_flush_math_block` and the worker before each `app` access:

```python
# At the top of the async-image branch (line ~1213, before "dpi = self._math_dpi"):
_app = getattr(self._panel, "app", None)
if _app is None or not hasattr(_app, "run_worker"):
    # Panel detached / app missing — fall back to synchronous unicode write.
    unicode_repr = _get_math_renderer().render_unicode(latex)
    self._sync_prose_log()
    t = Text(f"  {unicode_repr}  ", style="italic")
    self._prose_log.write_with_source(t, unicode_repr)
    return

dpi = self._math_dpi
max_rows = self._math_max_rows
latex_copy = latex

def _render_worker() -> None:
    path = _get_math_renderer().render_block(latex_copy, dpi=dpi)
    _app2 = getattr(self._panel, "app", None)
    if _app2 is None:
        return  # panel disappeared mid-render; drop result
    if path is None:
        unicode_repr = _get_math_renderer().render_unicode(latex_copy)
        _app2.call_from_thread(self._mount_math_unicode, unicode_repr)
    else:
        _app2.call_from_thread(self._mount_math_image, path, max_rows)

_app.run_worker(_render_worker, thread=True)
```

**Site B** — guard the footnote check:

```python
def _render_footnote_section(self) -> None:
    _app = getattr(self._panel, "app", None)
    if not getattr(_app, "_reasoning_rich_prose", True):
        return
    super()._render_footnote_section()
```

### Tests (2)

- `test_med1a_math_worker_no_app` — stub `panel.app = None`, call
  `engine._flush_math_block("x = 1")`; assert no raise; assert
  `panel._mount_nonprose_block` not called (synchronous unicode fallback writes
  through `_prose_log.write_with_source` instead); assert `log.write_with_source`
  called once with italic-styled text containing the unicode rendering
- `test_med1b_reasoning_footnote_no_app` — construct `ReasoningFlowEngine` with
  `panel.app = None`; call `flush()` with footnote defs populated; must not raise

---

## MED-2 — `flush()` does not reset `_state` when `_active_block is None` in non-NORMAL state

### Problem

`response_flow.py` lines 1105–1112:

```python
if self._active_block is not None and self._state == "IN_CODE":
    self._active_block.flush()
    self._active_block = None
    self._state = "NORMAL"
elif self._active_block is not None and self._state in ("IN_INDENTED_CODE", "IN_SOURCE_LIKE"):
    self._active_block.complete(self._skin_vars)
    self._active_block = None
    self._state = "NORMAL"
```

Both branches guard on `self._active_block is not None`. If `_state` is `IN_CODE`,
`IN_INDENTED_CODE`, or `IN_SOURCE_LIKE` but `_active_block` is `None` (cleared by a
prior `_dispatch_non_normal_state` path that sets the block to `None` but then fails
to deliver the subsequent close-line to NORMAL), `_state` is **never reset**. The
engine is left in a non-NORMAL state. `_flush_block_buf()` and `_pending_source_line`
flush that follow then run with `_state != "NORMAL"`, which is harmless for a
dead-after-flush engine but means any logging or diagnostic inspection would see a
wrong state.

### Fix

Add a fallback reset **between** the existing branches and the
`self._flush_block_buf()` call on line 1115. Placing the reset *before*
`_flush_block_buf` ensures the block buffer never executes with a stale
non-NORMAL `_state` (any future state-aware logic in `_flush_block_buf` would
see the post-fix `NORMAL`):

```python
if self._active_block is not None and self._state == "IN_CODE":
    self._active_block.flush()
    self._active_block = None
    self._state = "NORMAL"
elif self._active_block is not None and self._state in ("IN_INDENTED_CODE", "IN_SOURCE_LIKE"):
    self._active_block.complete(self._skin_vars)
    self._active_block = None
    self._state = "NORMAL"
# Orphaned state: _active_block was already cleared by dispatch but _state
# was not reset.  Reset BEFORE _flush_block_buf below so any state-sensitive
# buffer logic sees NORMAL.  IN_MATH is handled by the explicit branch above
# (lines 1099–1104) — exclude it here to avoid second-order interference.
if self._state not in ("NORMAL", "IN_MATH"):
    logger.debug(
        "ResponseFlowEngine.flush: unexpected state=%r with no active block; resetting",
        self._state,
    )
    self._state = "NORMAL"
# Drain any _block_buf state from process_line(_partial) above so
# _emit_prose_line starts with an empty buffer (see R-18).
self._flush_block_buf()
```

### Tests (2)

- `test_med2_flush_orphaned_in_code_state` — set `engine._state = "IN_CODE"`,
  `engine._active_block = None`; call `engine.flush()`; assert no raise, state is
  "NORMAL" after, debug log emitted
- `test_med2_flush_orphaned_in_indented_code_state` — same for "IN_INDENTED_CODE"

---

## MED-3 — Hot-path inline imports / regex recompilation

### Problem

`response_flow.py` `_strip_ansi` (lines 282–294) and `_normalize_ansi_for_render`
(lines 297–310) both do:

```python
def _strip_ansi(text: str) -> str:
    import re as _re
    _ANSI_RE = _re.compile(r"...")  # recompiled on every call
    ...
    _ORPHAN_RE = _re.compile(r"...")  # recompiled on every call
```

These functions are called once per streamed line — during active streaming this is
tens of times per second. Python caches compiled regexes internally, but the
`re.compile()` call still pays dict-lookup + object creation overhead on every
invocation. The `import re as _re` inside the function body also adds a module
lookup on every call (even though Python caches imports). The module-level `re`
import already exists at line 30.

A third inline import — `import threading` inside `_mount_emoji._do_mount`
(line 1083) — falls in the same class. Emojis are mounted once per glyph so it
is not strictly hot-path, but the fix is a single-line move and lumping it with
the regex hoist keeps the diff coherent.

### Fix

Hoist all four inline-compiled patterns to module-level constants alongside the
existing module-level regexes:

```python
# After existing _ORPHANED_CSI_RE (line 150):

_ANSI_STRIP_RE = re.compile(
    r"\x1b\[[0-9;]*[A-Za-z]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-Z\\-_]"
)
# _strip_ansi orphan — conservative: checks only ESC byte
_STRIP_ORPHAN_RE = re.compile(r"(?<!\x1b)(?:;[0-9;]+[A-Za-z]|\[[0-9;]*m)")
# _normalize orphan — guards [\x1b0-9;] to avoid stripping multi-param CSI params
_NORM_ORPHAN_RE = re.compile(r"(?<![\x1b0-9;])(?:;[0-9;]+[A-Za-z]|\[[0-9;]*m)")
```

Update the functions to use these constants and drop the inline imports.
**Keep `text.replace("\x9b", "\x1b[")` as `str.replace`** — it's faster than
`re.sub` for a single-character literal, and there is no regex benefit:

```python
def _strip_ansi(text: str) -> str:
    text = _ANSI_STRIP_RE.sub("", text)
    return _STRIP_ORPHAN_RE.sub("", text)

def _normalize_ansi_for_render(text: str) -> str:
    if not text:
        return ""
    if "\x9b" in text:
        text = text.replace("\x9b", "\x1b[")  # str.replace, not re.sub
    return _NORM_ORPHAN_RE.sub("", text)
```

Hoist the `import threading` inside `_mount_emoji._do_mount` (line ~1083) to a
top-of-file module import alongside the existing standard-library imports:

```python
# At module top (after existing `import logging`, line ~28):
import threading

# Inside _do_mount (line ~1083-1088): drop the inline import, keep the call:
if threading.get_ident() == getattr(app, "_thread_id", None):
    _do_mount()
else:
    app.call_from_thread(_do_mount)
```

### Tests (2)

- `test_med3_strip_ansi_module_constants_exist` — `import hermes_cli.tui.response_flow as m`;
  assert `hasattr(m, "_ANSI_STRIP_RE")`, `hasattr(m, "_STRIP_ORPHAN_RE")`,
  `hasattr(m, "_NORM_ORPHAN_RE")` (no `_CSI_C1_RE` — C1 collapse stays as
  `str.replace`); assert `m.threading.get_ident` is callable (verifies the
  module-level `import threading` hoist landed and the `_mount_emoji._do_mount`
  reference resolves); assert `_strip_ansi("\x1b[31mhello\x1b[0m") == "hello"`
- `test_med3_normalize_ansi_no_regression` — call `_normalize_ansi_for_render` with
  a multi-param CSI `"\x1b[1;37mtext\x1b[0m"` and assert it is not mutilated
  (i.e., `"text"` survives the orphan-stripping)

---

## MED-4 — `_mount_emoji` swallows all exceptions without logging

### Problem

`response_flow.py` lines 1078–1081:

```python
except Exception:
    # Mount may fail if panel is removed between call_from_thread scheduling
    # and execution; treat as a no-op, not an error.
    pass
```

The comment explains the intended narrow failure mode (panel removed), but the
`except Exception` guard catches every exception including import errors, attribute
errors on `entry`, and programming mistakes. No logging means bugs are invisible.
Per project rule: every swallow must either re-raise, log, or have an explicit
comment — the comment alone is insufficient because it doesn't give visibility.

### Fix

Retain the explicit comment (project rule §1 — every swallow needs comment OR
log) **and** add a `logger.debug(..., exc_info=True)` so programming errors are
visible in DEBUG logs:

```python
except Exception:
    # Panel may be removed between call_from_thread scheduling and execution;
    # treat as a no-op. Log at debug so programming errors are still visible.
    logger.debug(
        "ResponseFlowEngine._mount_emoji: mount failed for '%s'", name, exc_info=True
    )
```

### Tests (1)

- `test_med4_mount_emoji_exception_logged` — mock `panel.mount` to raise
  `RuntimeError("gone")`; call `engine._mount_emoji("smile")`; assert
  `logger.debug` called with `exc_info=True` and message containing
  `"mount failed"`; assert no re-raise

---

## LOW-1 — `is_first` dead variable in `_apply_cont_indent`

### Problem

`response_flow.py` lines 361–394 (`_apply_cont_indent` body), specifically the
two `is_first` assignments at lines 375 and 382:

```python
is_first = True                               # line 375
limit = first_width if is_first else rest_width   # line 376 — always first_width here
for word in words:
    wlen = len(word)
    if cur:
        if cur_vis + 1 + wlen > limit:
            out_lines.append(cur)
            is_first = False                  # line 382 — set, but 'limit' is updated explicitly below
            limit = rest_width                # line 383 — the real logic is here
```

`is_first` is set to `False` inside the loop, but `limit` is already set explicitly
to `rest_width` at the same point. `is_first` is never read again after that
assignment. It is dead code.

### Fix

Delete `is_first = True` (line 375) and `is_first = False` (line 382):

```python
# OLD
is_first = True
limit = first_width if is_first else rest_width

# NEW
limit = first_width
```

And inside the loop, delete `is_first = False`:

```python
if cur_vis + 1 + wlen > limit:
    out_lines.append(cur)
    limit = rest_width
    cur = indent + word
    ...
```

### Tests (1)

- `test_low1_cont_indent_wraps_correctly` — call `_apply_cont_indent` with a long
  line and `indent="  "`; assert the first line is ≤ `_LIST_WRAP_WIDTH` chars and
  subsequent lines start with `"  "`; this is a regression guard for the refactor

---

## LOW-2 — Stale docstring in `_DimRichLogProxy.write()`

### Problem

`response_flow.py` lines 420–426:

```python
def write(self, renderable, **kw) -> None:
    # Forwards without dim wrap and without _plain_list update.
    # Callers that need copy-source MUST use write_with_source.
    # Documented exception: rule emission goes through
    # ReasoningFlowEngine._emit_rule which writes to _reasoning_log
    # directly and appends to _plain_lines explicitly.
    self._log.write(renderable, **kw)
```

The "documented exception" in the comment is wrong. `ReasoningFlowEngine._emit_rule`
(line 1479) calls `super()._emit_rule()`, which calls
`self._prose_log.write_with_source(rule, "---")` — i.e., it goes through the proxy's
`write_with_source`, not by writing to `_reasoning_log` directly. The comment was
accurate before the refactor that introduced `_emit_rule()` override in
`ReasoningFlowEngine`, but is now misleading.

### Fix

Replace the stale exception note:

```python
def write(self, renderable, **kw) -> None:
    # Forwards without dim wrap and without _plain_list update.
    # Callers that need copy-source MUST use write_with_source instead.
    self._log.write(renderable, **kw)
```

### Tests (0)

Comment-only fix. No new tests required. Existing coverage of the actual
dispatch path:
- `tests/tui/test_response_flow_audit.py::test_emit_rule_appends_dash_marker_to_plain_lines_via_write_with_source`
- `tests/tui/test_response_flow_audit.py::test_reasoning_engine_emit_rule_styles_rule_dim_italic`

---

## LOW-3 — `_code_fence_buffer` not flushed before `_drain_pending_source` in footnote/citation branch

### Problem

`response_flow.py` lines 916–926:

```python
if self._handle_footnote(raw) or (
    self._citations_enabled and self._handle_citation_line(raw)
):
    self._drain_pending_source()
    return
```

`_drain_pending_source` flushes `_pending_source_line` so it appears before the
footnote footer. But `_code_fence_buffer` is not flushed here. If numbered-code
lines are buffered and then a footnote/citation line arrives, the numbered lines
will be flushed in `flush()` AFTER the footnote separator and entries — wrong order.

The scenario is uncommon (numbered-code immediately before a footnote definition),
but the fix is a single line and eliminates an ordering inconsistency.

### Fix

```python
if self._handle_footnote(raw) or (
    self._citations_enabled and self._handle_citation_line(raw)
):
    self._flush_code_fence_buffer()  # drain before footnote footer
    self._drain_pending_source()
    return
```

### Tests (1)

- `test_low3_numbered_lines_before_footnote_flush_order` — feed 2 numbered lines
  then `"[^1]: footnote text"`; call `flush()`; assert
  `panel._mount_nonprose_block` was called before any `write_with_source` call
  that contains the footnote separator `"─" * 40`

---

## Implementation order

1. **MED-3** first (pure constant extraction, no logic change, reduces noise in diffs)
2. **HIGH-2** (init guard — changes `__init__`, affects test helper in all other test classes)
3. **HIGH-1** (seven `_flush_code_fence_buffer()` insertions across `_dispatch_normal_state`)
4. **MED-1**, **MED-2**, **MED-4** (independent — any order)
5. **LOW-1**, **LOW-2**, **LOW-3** (independent — any order)

---

## Test patterns

All tests use `MagicMock` / `SimpleNamespace` stubs; no full Textual app run.

The new test file `tests/tui/test_response_flow_deep_audit.py` is **self-contained**:
do not import `_make_engine` from any other test file (cross-test imports are
fragile under the targeted-test-only run rule). Copy the helper below into the
new file:

```python
from unittest.mock import MagicMock, PropertyMock

def _make_engine(*, panel_app=True):
    from hermes_cli.tui.response_flow import ResponseFlowEngine
    log = MagicMock()
    log.write_with_source = MagicMock()
    panel = MagicMock()
    panel.response_log = log
    panel._mount_nonprose_block = MagicMock()
    if panel_app:
        panel.app.get_css_variables.return_value = {"preview-syntax-theme": "monokai"}
    else:
        type(panel).app = PropertyMock(return_value=None)
    engine = ResponseFlowEngine(panel=panel)
    engine._prose_log = log
    return engine, log, panel
```

Notes per issue:
- HIGH-1 tests: assert ordering of `panel._mount_nonprose_block.call_args_list`
  vs `log.write_with_source` calls — the InlineCodeFence mount must precede the
  block-level mount.
- HIGH-2 / MED-1b tests: use `panel_app=False` to drive the detached-app path.
- MED-1a test: stub `panel.app` with a `MagicMock` whose
  `run_worker.side_effect` is recorded; alternatively set `panel.app = None`
  to force the synchronous unicode fallback.
- MED-3 tests: `import hermes_cli.tui.response_flow` and assert the module
  attributes directly — no engine needed.
- MED-4 test: monkey-patch `hermes_cli.tui.response_flow.logger.debug` with a
  `MagicMock` and assert the call signature.
