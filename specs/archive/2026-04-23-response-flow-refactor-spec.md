# response_flow.py Refactor Spec

**Status:** IMPLEMENTED

**Branch:** `cleanup/response-flow-refactor` (from `feat/textual-migration`)  
**File:** `hermes_cli/tui/response_flow.py` (1262 lines → target ~950 lines)  
**Goal:** Method extraction only — no API change, no behavioral change, no module split.

---

## 1. Problem Statement

`ResponseFlowEngine` has two structural problems:

### 1.1 `process_line()` is 232 lines of deeply nested state dispatch

Lines 522–753. Five sequential sub-state-machines crammed into one method body:

| Phase | Lines | What it does |
|---|---|---|
| Footnote detection | 534–547 | Regex match, collect, early-return |
| Citation detection | 549–559 | Regex match, collect, early-return |
| Code-intro / source-like heuristics | 561–651 | Pending source line flush + fence/indented open |
| Non-NORMAL state dispatch | 653–701 | IN_CODE / IN_INDENTED_CODE / IN_SOURCE_LIKE / IN_MATH |
| Prose rendering | 703–753 | SBB → inline math → block/inline markdown → write |

No sub-state is independently testable. Adding a detection path (e.g. a new block type) requires reading all 232 lines to find the right insertion point and understand which early-returns interact.

### 1.2 `ReasoningFlowEngine.__init__` duplicates every field from `ResponseFlowEngine.__init__`

Lines 1186–1231: 45 lines re-declaring all 26 instance attributes that `ResponseFlowEngine.__init__` sets. This is a known gotcha documented in TUI gotchas reference: *"ReasoningFlowEngine manually re-declares all ResponseFlowEngine fields — any new field added to ResponseFlowEngine.__init__ must ALSO be added to ReasoningFlowEngine.__init__."*

Consequence: every time a new feature adds a field to `ResponseFlowEngine.__init__`, the developer must remember to add it to `ReasoningFlowEngine.__init__` with appropriate defaults. This has caused `AttributeError` in the past (the `_prose_callback` incident documented in Pass 10 notes).

---

## 2. Scope

**In scope:**
- Extract `_LineClassifier` helper from `process_line()` (§3)
- Fix `ReasoningFlowEngine.__init__` duplication via `super().__init__()` + overrides (§4)

**Out of scope:**
- Module split (keep single `response_flow.py`)
- API changes to `ResponseFlowEngine` public methods (`process_line`, `flush`, `feed`, `refresh_skin`)
- Behavioral changes of any kind
- Moving `InlineCodeFence`, `_DimRichLogProxy`, or module-level helpers

---

## 3. `_LineClassifier` extraction

### 3.1 What gets extracted

A new **plain Python class** (no Widget, no Textual deps) that centralises all line-type detection predicates currently scattered through `process_line()`. It wraps the module-level functions and adds stateful detection for sequential patterns (footnote continuation, source-like two-line detection).

```python
class _LineClassifier:
    """Pure line classification for ResponseFlowEngine.process_line().

    Holds no engine state. Receives raw line strings and returns
    classification results. All methods are pure functions except
    _pending_source_line which tracks the lookahead buffer.
    """
```

### 3.2 Methods on `_LineClassifier`

All detection logic that currently lives inline in `process_line()` or as standalone module functions:

| Method | Currently | Description |
|---|---|---|
| `is_footnote_def(raw) -> tuple[str,str] \| None` | inline in process_line | Matches `_FOOTNOTE_DEF_RE`; returns `(label, body)` or `None` |
| `is_footnote_continuation(raw) -> bool` | inline in process_line | 4-space/tab indent when footnote open |
| `is_citation(raw) -> tuple[int,str,str] \| None` | inline in process_line | Matches `_CITE_RE`; returns `(n, title, url)` or `None` |
| `is_fence_open(raw) -> tuple[str,str,int] \| None` | inline in process_line | Matches `_FENCE_OPEN_RE`; returns `(lang, fence_char, fence_depth)` or `None` |
| `is_fence_close(raw, fence_char, fence_depth) -> bool` | inline in process_line | Matches `_FENCE_CLOSE_RE` with param validation |
| `is_indented_code(raw) -> str \| None` | inline in process_line | Matches `_INDENTED_CODE_RE`; returns stripped line or `None` |
| `is_block_math_oneline(raw) -> str \| None` | inline in process_line | Matches `_BLOCK_MATH_ONELINE_RE` and `_BLOCK_MATH_ONELINE_BRACKET_RE`; returns inner expr or `None` |
| `is_block_math_open(raw) -> bool` | inline in process_line | Matches `_BLOCK_MATH_OPEN_RE` |
| `is_block_math_close(raw) -> bool` | inline in process_line | Matches `_BLOCK_MATH_CLOSE_RE` |
| `is_inline_code_label(raw) -> tuple[str,str] \| None` | inline in process_line | Matches `_INLINE_CODE_LABEL_RE`; returns `(label, value)` or `None` |
| `is_code_intro_label(raw) -> bool` | wraps `_is_code_intro_label()` | |
| `is_horizontal_rule(raw) -> bool` | wraps `_is_horizontal_rule()` | |
| `looks_like_source_line(raw) -> bool` | wraps `_looks_like_source_line()` | |

**The classifier does NOT own any engine mutable state.** Footnote continuation tracking (the `_footnote_def_open` flag) stays on the engine — the classifier just takes `footnote_open: bool` as a parameter to `is_footnote_continuation`.

### 3.3 How `process_line()` changes

Before extraction: 232-line monolith.

After extraction: sequence of readable single-responsibility blocks, each calling `self._clf` methods. Approximate structure:

```python
def process_line(self, raw: str) -> None:
    from agent.rich_output import apply_block_line, apply_inline_markdown
    clf = self._clf

    if self._state == "NORMAL" and self._mount_media_callback is not None:
        self._scan_media_urls(raw)

    if self._state == "NORMAL":
        if result := clf.is_footnote_def(raw):
            return self._handle_footnote_def(*result)
        if clf.is_footnote_continuation(raw, bool(self._footnote_def_open)):
            self._footnote_defs[self._footnote_def_open] += " " + raw.strip()
            return
        self._footnote_def_open = None

        if self._citations_enabled:
            if result := clf.is_citation(raw):
                return self._handle_citation(*result)

        if self._dispatch_normal_state(raw, clf):
            return

    if not self._dispatch_non_normal_state(raw, clf):
        self._dispatch_prose(raw)
```

The three private dispatch methods (`_dispatch_normal_state`, `_dispatch_non_normal_state`, `_dispatch_prose`) each become ~25–40 lines — independently readable, independently testable.

### 3.4 New private helpers extracted from `process_line()`

| Helper | Lines extracted from | Body description |
|---|---|---|
| `_handle_footnote_def(label, body)` | process_line ~537–542 | Update `_footnote_defs`, set `_footnote_def_open` |
| `_handle_citation(n, title, url)` | process_line ~553–559 | Update `_cite_entries`, `_cite_order` |
| `_dispatch_normal_state(raw, clf) -> bool` | process_line ~561–651 | Pending-source-line flush, fence open, indented, inline label, source-like; returns True if handled |
| `_dispatch_non_normal_state(raw, clf) -> bool` | process_line ~653–701 | IN_CODE / IN_INDENTED_CODE / IN_SOURCE_LIKE / IN_MATH dispatch; returns True if handled |
| `_dispatch_prose(raw)` | process_line ~703–753 | Inline math → SBB → block/inline markdown → write |

**None of these change any observable behavior.** They are pure method extractions — same code, different call site.

### 3.5 `_clf` instantiation

`_LineClassifier` is instantiated once in `ResponseFlowEngine.__init__`:

```python
self._clf = _LineClassifier()
```

`ReasoningFlowEngine.__init__` does NOT need to set `self._clf` — it inherits the one from `super().__init__()` (see §4).

---

## 4. Fix `ReasoningFlowEngine.__init__` duplication

### 4.1 Root cause

`ReasoningFlowEngine.__init__` cannot call `super().__init__()` today because `ResponseFlowEngine.__init__` needs `panel: MessagePanel` which has `panel.app`, `panel.response_log`, etc. `ReasoningPanel` has a different API — `panel._reasoning_log`, `panel._plain_lines`.

The current workaround: manually re-declare all 26 fields with `ReasoningPanel`-appropriate defaults.

### 4.2 Fix: split `ResponseFlowEngine.__init__` into two phases

**Phase A — app-independent init** (new `_init_fields()` method):

Sets all fields that don't require `panel.app` or `panel.response_log`:

```python
def _init_fields(self) -> None:
    from agent.rich_output import StreamingBlockBuffer
    self._block_buf = StreamingBlockBuffer()
    self._state: Literal[...] = "NORMAL"
    self._fence_char = "`"
    self._fence_depth = 3
    self._active_block = None
    self._math_lines: list[str] = []
    self._math_env = ""
    self._pending_source_line = None
    self._pending_code_intro = False
    self._prose_section_counter = 0
    self._list_cont_indent = ""
    self._footnote_defs: dict[str, str] = {}
    self._footnote_order: list[str] = []
    self._footnote_def_open = None
    self._partial = ""
    self._cite_entries: dict[int, tuple[str, str]] = {}
    self._cite_order: list[int] = []
    self._mount_media_callback = None
    self._emitted_media_urls: set[str] = set()
    self._emitted_emoji_anchors: set[int] = set()
    self._code_fence_buffer: list[str] = []
    self._prose_callback = None
    self._clf = _LineClassifier()
```

**Phase B — app-dependent init** (stays in `ResponseFlowEngine.__init__`):

```python
def __init__(self, *, panel: "MessagePanel") -> None:
    self._init_fields()
    self._panel = panel
    getter = getattr(type(panel), "current_prose_log", None)
    self._prose_log = (
        panel.current_prose_log() if callable(getter) else panel.response_log
    )
    _app = getattr(panel, "app", None)
    self._skin_vars = panel.app.get_css_variables()
    self._pygments_theme = self._skin_vars.get("preview-syntax-theme", "monokai")
    self._math_enabled = getattr(_app, "_math_enabled", True)
    self._math_renderer_mode = getattr(_app, "_math_renderer", "auto")
    self._math_dpi = getattr(_app, "_math_dpi", 150)
    self._math_max_rows = getattr(_app, "_math_max_rows", 12)
    self._mermaid_enabled = getattr(_app, "_mermaid_enabled", True)
    self._citations_enabled = getattr(_app, "_citations_enabled", True)
    self._emoji_registry = getattr(_app, "_emoji_registry", None)
    self._emoji_images_enabled = getattr(_app, "_emoji_images_enabled", True)
```

**`ReasoningFlowEngine.__init__`** after the fix (45 lines → ~20 lines):

```python
def __init__(self, *, panel: "ReasoningPanel") -> None:
    self._init_fields()
    self._panel = panel
    self._prose_log = _DimRichLogProxy(panel._reasoning_log, panel._plain_lines)
    self._skin_vars = {}
    self._pygments_theme = "monokai"
    # Math disabled in reasoning output
    self._math_enabled = False
    self._math_renderer_mode = "unicode"
    self._math_dpi = 150
    self._math_max_rows = 12
    self._mermaid_enabled = False
    # Citations — gated on _reasoning_rich_prose
    _rp = getattr(panel.app, "_reasoning_rich_prose", True)
    self._citations_enabled = getattr(panel.app, "_citations_enabled", True) and _rp
    # Emoji — gated on _emoji_reasoning
    _rp_emoji = getattr(panel.app, "_emoji_reasoning", True)
    _app = getattr(panel, "app", None)
    self._emoji_registry = getattr(_app, "_emoji_registry", None) if _rp_emoji else None
    self._emoji_images_enabled = getattr(_app, "_emoji_images_enabled", True) and _rp_emoji
```

The `_clf` is now set by `_init_fields()` — `ReasoningFlowEngine` inherits it automatically.

### 4.3 Invariant enforced by test

A new test `test_reasoning_engine_no_duplicate_fields` uses `inspect.getsource` to assert that `ReasoningFlowEngine.__init__` does NOT contain assignment for any field that is set in `_init_fields()`. This catches future drift before it becomes a runtime `AttributeError`.

---

## 5. Tests

### 5.1 New test file: `tests/tui/test_response_flow_refactor.py`

All pure-unit tests — no `run_test`, no async, no Textual app.

**`_LineClassifier` tests (R01–R15):**

| ID | Test |
|---|---|
| R01 | `is_footnote_def` — valid `[^1]: text` returns `("1", "text")` |
| R02 | `is_footnote_def` — non-match returns `None` |
| R03 | `is_footnote_continuation` — 4-space indent with `footnote_open=True` returns True |
| R04 | `is_footnote_continuation` — same indent, `footnote_open=False` returns False |
| R05 | `is_citation` — valid `[CITE:1 Title — https://x.com]` returns `(1, "Title", "https://x.com")` |
| R06 | `is_citation` — non-match returns None |
| R07 | `is_fence_open` — ` ```python ` returns `("python", "\`", 3)` |
| R08 | `is_fence_open` — `~~~` returns `("", "~", 3)` |
| R09 | `is_fence_open` — prose line returns None |
| R10 | `is_fence_close` — ` ``` ` with matching char/depth returns True |
| R11 | `is_fence_close` — wrong char returns False |
| R12 | `is_block_math_oneline` — `$$expr$$` returns `"expr"` |
| R13 | `is_block_math_oneline` — `\[expr\]` returns `"expr"` |
| R14 | `is_block_math_oneline` — prose returns None |
| R15 | `is_indented_code` — 4-space line returns stripped content |

**`_init_fields` / `ReasoningFlowEngine` deduplication tests (D01–D04):**

| ID | Test |
|---|---|
| D01 | `_init_fields` sets `_block_buf`, `_state`, `_clf`, `_code_fence_buffer` on a mock instance |
| D02 | `ReasoningFlowEngine.__init__` does NOT override `_block_buf`, `_clf`, `_code_fence_buffer` |
| D03 | New field added to `_init_fields` appears on `ReasoningFlowEngine` without any `ReasoningFlowEngine` edit |
| D04 | `inspect.getsource(ReasoningFlowEngine.__init__)` contains no assignment for any `_init_fields` field |

**Process-line dispatch tests (P01–P06) — smoke tests via `_FakePanel`:**

```python
class _FakePanel:
    """Minimal MessagePanel stub for process_line unit tests."""
    def __init__(self):
        self._lines: list[str] = []
        self.app = None

class _FakeLog:
    def __init__(self):
        self.written: list[str] = []
        self._plain_lines: list[str] = []
    def write_with_source(self, rich_text, plain):
        self.written.append(plain)
    def write(self, renderable, **kw):
        pass
    def __getattr__(self, name):
        return None
```

| ID | Test |
|---|---|
| P01 | Footnote def line suppressed from prose log, stored in `_footnote_defs` |
| P02 | Citation line suppressed, stored in `_cite_entries` |
| P03 | Fence open → state transitions to `IN_CODE` |
| P04 | Fence open + lines + fence close → state returns to NORMAL |
| P05 | Block math oneline → `_math_lines` untouched, `_flush_math_block` called (monkeypatched) |
| P06 | Normal prose line passes through to prose log |

### 5.2 Existing tests must still pass

Run after implementation:

```bash
python -m pytest tests/tui/test_response_flow_parser.py -x -q --override-ini="addopts="
```

This is the 17-test suite from Pass 6 that covers F1–F7 parser behaviors. All 17 must continue to pass unchanged.

---

## 6. Implementation order

1. Add `_LineClassifier` class (above `ResponseFlowEngine`, below `_DimRichLogProxy`)
2. Add `_init_fields()` to `ResponseFlowEngine` — move field assignments from `__init__`
3. Update `ResponseFlowEngine.__init__` to call `_init_fields()` first
4. Extract `_handle_footnote_def`, `_handle_citation`, `_dispatch_normal_state`, `_dispatch_non_normal_state`, `_dispatch_prose` from `process_line()`
5. Rewrite `process_line()` to call the extracted methods via `self._clf`
6. Rewrite `ReasoningFlowEngine.__init__` to call `self._init_fields()` and only set overrides
7. Write tests (R01–R15, D01–D04, P01–P06)
8. Run `tests/tui/test_response_flow_parser.py` — all 17 must pass

---

## 7. Line count targets

| Section | Before | After |
|---|---|---|
| `_LineClassifier` | 0 | ~80 |
| `ResponseFlowEngine.__init__` | 45 | ~25 |
| `_init_fields()` | 0 | ~30 |
| `process_line()` | 232 | ~35 (delegating) |
| `_dispatch_normal_state` | 0 | ~55 |
| `_dispatch_non_normal_state` | 0 | ~55 |
| `_dispatch_prose` | 0 | ~35 |
| `_handle_footnote_def` | 0 | ~8 |
| `_handle_citation` | 0 | ~8 |
| `ReasoningFlowEngine.__init__` | 45 | ~22 |
| **Total file** | **1262** | **~980** |

---

## 8. Non-goals

- Do not rename any public method
- Do not change `flush()` — it is already well-structured
- Do not move `InlineCodeFence` to a widgets file (separate concern)
- Do not refactor `_flush_math_block` / math rendering path
- Do not touch `_DimRichLogProxy`
- Do not add `__all__` or change any import

---

## 9. Risk

**Low.** The only change with any risk is step 6 (rewriting `ReasoningFlowEngine.__init__`). The `_init_fields()` approach is straightforward but requires care that `ReasoningFlowEngine`-specific defaults (math disabled, dim proxy log, citations gated on `_reasoning_rich_prose`) are still applied AFTER `_init_fields()` runs. The test D02 catches any field that gets reset by `ReasoningFlowEngine.__init__` to the wrong value.

All other steps are pure method extraction — same bytecode, different call tree.
