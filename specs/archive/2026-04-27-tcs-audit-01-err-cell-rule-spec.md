# Tool Call System — ERR Cell Rule Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-27
**Branch base:** `feat/textual-migration`
**Addresses:** H4, H9, M4 from `feat/textual-migration` UX audit (2026-04-27)
**Test file:** `tests/tui/test_err_cell_rule.py`
**Estimated tests:** 31

---

## Existing infrastructure (must be reconciled with, not duplicated)

- `tool_result_parse.py:92` — `ResultSummaryV4.stderr_tail: str` (a *string*, not a list); populated for ER summaries.
- `tool_panel/_completion.py:417–418` — `body.set_stderr_tail(summary.stderr_tail or None)` already wires
  the result-summary stderr into `ToolBodyContainer.set_stderr_tail` (widget-side method, not view-state).
- `tool_panel/_footer.py:52–53` — `_RECOVERY_KINDS: tuple[str,...] = ("retry", "copy_err")` and
  `_RECOVERY_ORDER` map; `_footer.py:546` already sorts recovery hints first via
  `filtered.sort(key=lambda a: (_RECOVERY_ORDER.get(a.kind, len(_RECOVERY_KINDS)), a.kind))`.
- Hint-kind naming convention is **underscore** (`copy_err`, `open_first`, `copy_paths`). This spec
  follows that — `edit_args` (new), `retry`/`copy_err` (existing). No hyphenated kind names.
- `view.error_category` and `view.stderr_tail` (on `ToolCallViewState`) do **not** yet exist; both
  must be added by this spec. They are distinct from `ResultSummaryV4.stderr_tail` (string, parser-side)
  and `ToolBodyContainer.set_stderr_tail` (widget-side wiring).

---

## Summary

The `(PHASE = ERR, *, *)` cell rule in `docs/concept.md` (lines 397–406, 845–855)
promises a fixed three-row contract — exactly two header chips (closed-enum
category + `ERR`), `set_stderr_tail` evidence body, and recovery-first footer
hints. Today the implementation honours pieces of this contract but enforces
none of them end-to-end: the error category is free-form (no closed taxonomy);
the header runs through normal `_DROP_ORDER` trim instead of pinning to two
chips at every tier including HERO; the footer has a `_RECOVERY_KINDS` tuple
but no enforced sort that puts recovery hints before generic affordances.
This spec lands the closed taxonomy, the 2-chip header pin, and the
recovery-first footer sort as one coherent change.

---

## ER-1 — Error category taxonomy (closed enum)

### Problem

`docs/concept.md:849–855` mandates a closed-enum chip vocabulary derived
deterministically by stderr-regex → exit-code class → bare `"error"` fallback.
Today no enum exists; chip text is whatever
`services/tools.py` puts in `view.error_category` (free-form / `None`).
Recovery hints in `tool_panel/_footer.py:32–62` cannot branch on category
because there is no category to branch on.

```python
# services/tools.py — current ERR transition (representative)
view.error_category = stderr_first_line  # free-form, can be None or raw text
view.set_axis("phase", ToolCallState.ERROR)
```

### Fix

**1. New module** `hermes_cli/tui/services/error_taxonomy.py` containing:

- `class ErrorCategory(str, Enum)` — closed enum (definitions below).
- `STDERR_TAIL_ROWS: int = 12` — module-level constant; tail size for stderr body.
- `_STDERR_RULES: tuple[tuple[re.Pattern, ErrorCategory], ...]` — closed regex table.
- `def classify_error(stderr: str | None, exit_code: int | None) -> ErrorCategory` —
  deterministic three-stage resolver: stderr-regex → exit-code class → `UNKNOWN`.
- `def split_stderr_tail(stderr: str | None, *, rows: int = STDERR_TAIL_ROWS) -> list[str]` —
  helper used by the ER transition; splits on `\n` and returns the last `rows` non-empty lines.

**2. Field addition on `ToolCallViewState`** (`services/tools.py`):

```python
# services/tools.py — ToolCallViewState dataclass
error_category: ErrorCategory | None = None       # set only in ER transition
stderr_tail: tuple[str, ...] = ()                 # last N stderr lines; empty until ER
```

Both fields are plain dataclass attributes, **not** axis-bus channels (header reads them
synchronously inside `_render_v4`; no watcher needs to fire). `AxisName` Literal is
unchanged — these are *non-axis* fields.

**3. ER transition** (`services/tools.py`) writes both fields via the classifier — never
free-form:

```python
# services/error_taxonomy.py (new)
class ErrorCategory(str, Enum):
    ENOENT = "ENOENT"          # not found / ambiguous arg
    EACCES = "EACCES"          # permission denied
    ENETUNREACH = "ENETUNREACH"  # network unreachable / refused
    SIGNAL = "signal"          # killed by signal
    USAGE = "usage"            # exit 2 / argparse class
    RUNTIME = "runtime"        # generic non-zero
    TIMEOUT = "timeout"        # timed out
    UNKNOWN = "error"          # bare fallback chip text

_STDERR_RULES: tuple[tuple[re.Pattern[str], ErrorCategory], ...] = (
    (re.compile(r"fatal: ambiguous argument", re.I), ErrorCategory.ENOENT),
    (re.compile(r"(?:command )?not found", re.I), ErrorCategory.ENOENT),
    (re.compile(r"permission denied", re.I), ErrorCategory.EACCES),
    (re.compile(r"connection refused", re.I), ErrorCategory.ENETUNREACH),
    (re.compile(r"timed out|timeout", re.I), ErrorCategory.TIMEOUT),
)

def classify_error(stderr: str | None, exit_code: int | None) -> ErrorCategory:
    if stderr:
        for pat, cat in _STDERR_RULES:
            if pat.search(stderr):
                return cat
    if exit_code is not None:
        if exit_code < 0:           return ErrorCategory.SIGNAL
        if exit_code in (2, 64):    return ErrorCategory.USAGE
        if exit_code != 0:          return ErrorCategory.RUNTIME
    return ErrorCategory.UNKNOWN
```

```python
# services/tools.py — replace free-form assignment
from .error_taxonomy import classify_error, split_stderr_tail, ErrorCategory

stderr_text = self._stderr_buffer_for(view)   # existing aggregated stderr buffer
                                              # (reuses whatever `tool_result_parse` reads
                                              # to populate ResultSummaryV4.stderr_tail).
view.error_category = classify_error(stderr_text, exit_code)
view.stderr_tail    = tuple(split_stderr_tail(stderr_text))
view.set_axis("phase", ToolCallState.ERROR)
```

The `_stderr_buffer_for` accessor must already be the source consumed by
`tool_result_parse`'s `_last_n_chars_v4`; spec does not introduce a new buffer.

### Behavior table

| Stderr signal              | Exit | Category |
|---------------------------|------|----------|
| `fatal: ambiguous argument` | any | `ENOENT` |
| `permission denied`        | any  | `EACCES` |
| `connection refused`       | any  | `ENETUNREACH` |
| `timed out`                | any  | `TIMEOUT` |
| (no match)                 | -9   | `signal` |
| (no match)                 | 2    | `usage`  |
| (no match)                 | 1    | `runtime`|
| (no match)                 | None | `error`  |

### Tests (10)

- `test_stderr_enoent_match` — `classify_error("fatal: ambiguous argument 'X'", 128)` returns `ENOENT`
- `test_stderr_eacces_match` — `permission denied` returns `EACCES`
- `test_stderr_timeout_match` — `Timed out after 30s` returns `TIMEOUT` (case-insensitive)
- `test_stderr_overrides_exit_class` — stderr match wins over exit-code class
- `test_exit_signal` — `classify_error(None, -9)` returns `SIGNAL`
- `test_exit_usage_2_or_64` — `classify_error(None, 2)` and `classify_error(None, 64)` both `USAGE`
- `test_exit_unknown_nonzero` — `classify_error(None, 7)` returns `RUNTIME`
- `test_unknown_fallback_never_blank` — `classify_error(None, None)` returns `UNKNOWN`; `cat.value == "error"`, never empty string
- `test_split_stderr_tail_keeps_last_n` — input with 30 newline-separated lines → returns last 12, in order
- `test_split_stderr_tail_drops_empty_lines` — trailing blank lines are skipped so the tail is N populated lines

---

## ER-2 — Header pinned to exactly 2 chips at every tier on ERR

### Problem

`tool_blocks/_header.py:295–437` builds `tail_segments` and runs the standard
`trim_header_tail()` for every phase. Concept §ER override (line 402, M1 v3.4)
says ERR re-binds the header to exactly two chips: error category + outcome
(`ERR`); every other chip dropped at every tier including HERO; category never
truncates. Currently a long category string can be elided and width pressure
can drop the outcome chip.

### Fix

In `_header.py::_render_v4()`, branch before the normal drop-order trim. When
`view.phase == ToolCallState.ERROR` (or the equivalent `_tool_icon_error`
flag), short-circuit to a fixed two-segment tail.

```python
# _header.py::_render_v4 — before trim_header_tail call
if self._tool_icon_error:
    tail_segments = [
        ("error-category", self._error_category_text()),  # never truncated/elided
        ("outcome", "ERR"),
    ]
    # Skip trim_header_tail entirely; ERR cell pin is non-negotiable.
else:
    tail_segments = trim_header_tail(tail_segments, ...)
```

`_error_category_text` is an **instance method on `ToolHeader`**, alongside the
other private chip-text helpers in `tool_blocks/_header.py`. Definition:

```python
# _header.py — ToolHeader
def _error_category_text(self) -> str:
    cat = getattr(self._view, "error_category", None)
    if isinstance(cat, ErrorCategory):
        return cat.value
    return ErrorCategory.UNKNOWN.value   # defensive: never blank, never raw stderr
```

`view.error_category` is the dataclass field added in ER-1 — `ErrorCategory | None`.
The helper handles `None` (early/non-error states) and any non-enum drift safely.

### Behavior table

| Tier   | Width pressure | Tail segments rendered |
|--------|----------------|------------------------|
| HERO   | low            | `[category, ERR]` exactly |
| HERO   | high (>1.0)    | `[category, ERR]` exactly — no elision |
| DEFAULT| any            | `[category, ERR]` exactly |
| COMPACT| any            | `[category, ERR]` exactly |
| TRACE  | any            | `[category, ERR]` exactly — TRACE row contract restored |

### Tests (6)

- `test_err_header_two_chips_hero` — fixture: ERR + HERO + 200-col viewport → exactly 2 segments
- `test_err_header_two_chips_trace` — ERR + TRACE → 2 segments (TRACE override)
- `test_err_category_never_truncates` — fixture: 40-char category text, narrow viewport → category renders in full
- `test_err_skips_drop_order` — patch `hermes_cli.tui.tool_blocks._header.trim_header_tail` with a spy; render an ERR header; assert spy not called
- `test_err_unknown_category_renders_error` — `view.error_category=ErrorCategory.UNKNOWN` → chip reads `"error"`
- `test_err_overrides_streaming_kind_hint` — both `_streaming_kind_hint` set and ERR — ERR wins, no `~kind` chip

---

## ER-3 — Body wired through `set_stderr_tail`

### Problem

Concept (line 403) — body in ERR cell shows stderr evidence, never collapsed
by clamp. Today the wiring exists *post-completion* (`_completion.py:417–418`
copies `summary.stderr_tail` into `ToolBodyContainer.set_stderr_tail`), but
nothing populates an authoritative tail on the live `ToolCallViewState`
during the streaming → ER transition. Consequently the live tool panel keeps
its raw payload through the ER swap and may collapse it under COMPACT/TRACE
density.

### Fix

**1. `view.stderr_tail`** (added by ER-1) is the canonical live source. It is
populated *before* `set_axis("phase", ERROR)` so any phase watcher sees a
non-empty tail by the time it reads. No new `set_stderr_tail` method on
`ToolCallViewState` — direct attribute write is sufficient (it is not on the
axis bus).

**2. New helper** `tool_panel/_core.py::pick_err_body_widget(view) -> Widget`
(module-level function, not a method) selects the body widget for ERR rows:

```python
# tool_panel/_core.py
def pick_err_body_widget(view: ToolCallViewState) -> Widget:
    if view.stderr_tail:                          # tuple of lines, ≥1
        return StderrTailWidget(view.stderr_tail) # static, clamp-bypassing
    if view.payload:                              # stderr-on-stdout fallback
        return PayloadTailWidget(view.payload)
    return EmptyOutputWidget()                    # renders muted "(no output)"
```

`StderrTailWidget` and `EmptyOutputWidget` are thin `Static` subclasses living
alongside the existing body widgets in `tool_panel/_core.py`. They render the
last `STDERR_TAIL_ROWS` lines and the placeholder respectively.

**Clamp-bypass mechanism.** `BodyPane.apply_density` (`_footer.py:207`) drives
clamp/COMPACT routing through its `_renderer` (a `BodyRenderer`). To guarantee
ERR bodies are never collapsed, `_core.py` short-circuits `BodyPane` for ERR
rows: when `view.phase == ToolCallState.ERROR`, the panel calls
`body_pane.mount_static(pick_err_body_widget(view))` (a small new method on
`BodyPane` that bypasses the renderer pipeline entirely — it removes existing
children and mounts the supplied widget verbatim) and stops calling
`apply_density` on that pane until the row leaves ERR. The widget therefore
never sees `_clamp_for_tier` and never gets swapped for a `summary_line()`
under COMPACT.

**3. ToolBodyContainer reconciliation:** the existing
`_completion.py:417–418` post-completion wiring continues to operate; it now
reads `view.stderr_tail` (tuple) and joins it for the legacy
`ToolBodyContainer.set_stderr_tail(str | None)` API. No behaviour change at
that surface; spec adds the live-side source only.

### Behavior table

| `view.stderr_tail`     | `view.payload` | Body widget               |
|------------------------|----------------|---------------------------|
| populated (≥1 line)    | any            | `StderrTailWidget` (last 12 lines, clamp-bypass) |
| empty                  | populated      | `PayloadTailWidget` (existing path) |
| empty                  | empty          | `EmptyOutputWidget` (muted `"(no output)"`) |

### Tests (5)

- `test_err_body_uses_stderr_tail` — view with `stderr_tail=("line1","line2")` → `pick_err_body_widget` returns `StderrTailWidget`, renders both lines verbatim, ignores payload
- `test_err_body_falls_back_to_payload` — empty stderr_tail, populated payload → `PayloadTailWidget`
- `test_err_body_placeholder_when_both_empty` — both empty → `EmptyOutputWidget` rendering `"(no output)"`
- `test_err_body_clamp_bypassed` — fixture: ToolPanel with ERR view and `StderrTailWidget` mounted via `mount_static`; assert that subsequent `apply_density(COMPACT)` calls are not made (panel guard) and the widget tree still contains the `StderrTailWidget` with all lines
- `test_err_body_truncation_already_capped` — `view.stderr_tail` is the post-`split_stderr_tail` tuple (≤ `STDERR_TAIL_ROWS`); `StderrTailWidget` does no further trimming and renders all received lines

---

## ER-4 — Footer recovery hints sorted first

### Problem

`tool_panel/_footer.py:52–53` already defines
`_RECOVERY_KINDS = ("retry", "copy_err")` and an `_RECOVERY_ORDER` map, and
`_footer.py:546` already partitions actions with
`filtered.sort(key=lambda a: (_RECOVERY_ORDER.get(a.kind, len(_RECOVERY_KINDS)), a.kind))`.
What is missing per Concept §Hint priority (line 861, M2):

1. The new `edit_args` recovery action introduced by ER-5 is not in `_RECOVERY_KINDS`,
   so it sorts as a normal action and can be dropped under width pressure.
2. There is no test coverage asserting recovery-first ordering across truncation.
3. F1 pinning (per HF-C) and recovery pinning interact; current code does not
   make the recovery / body / F1 contract explicit in one place.

### Fix

**1. Extend** `_RECOVERY_KINDS` in `_footer.py:52` from `("retry", "copy_err")`
to `("retry", "edit_args", "copy_err")` (underscore convention). `_RECOVERY_ORDER`
auto-derives. The extra kind costs nothing for non-error rows because no action
of kind `edit_args` is emitted unless ER-5 inserts one.

**2. Make the recovery / body / F1 contract explicit** by replacing the inline
sort at `_footer.py:546` with a dedicated helper:

```python
# _footer.py
def _sort_actions_for_render(actions: Sequence[Action]) -> list[Action]:
    """Recovery first (in _RECOVERY_ORDER), then non-F1 body, then F1 pinned last.
    F1 is identified by `action.kind == "help"` (existing convention)."""
    recovery = [a for a in actions if a.kind in _RECOVERY_KINDS]
    recovery.sort(key=lambda a: _RECOVERY_ORDER[a.kind])
    rest     = [a for a in actions if a.kind not in _RECOVERY_KINDS]
    f1       = [a for a in rest if a.kind == "help"]
    body     = [a for a in rest if a.kind != "help"]
    return recovery + body + f1
```

The existing truncation pass (drop bottom-up under width pressure) is unchanged;
recovery and F1 are protected by virtue of head/tail position.

### Behavior table

Action `kind` values used below: `c=copy_body`, `t=tail`, `r=retry`, `e=edit_args`, `h=help` (F1).

| Phase | Candidates              | Rendered order |
|-------|-------------------------|----------------|
| ERR   | `[c, t, r, e, h]`       | `r, e, c, t, h` |
| ERR (narrow) | same             | `r, e, h` (c,t dropped bottom-up) |
| DONE  | `[c, t, h]`             | `c, t, h` (no recovery) |

### Tests (4)

- `test_recovery_hints_lead_in_err` — `_sort_actions_for_render` over ERR action set → first two are `retry, edit_args` in that order
- `test_recovery_hints_protected_under_width_pressure` — apply existing truncation to sorted ERR actions at narrow width → `copy_body`/`tail` dropped, `retry` + `edit_args` retained
- `test_no_recovery_in_done_phase` — DONE action set has no `retry`/`edit_args`/`copy_err` → sorted output equals input order modulo F1-last
- `test_f1_stays_pinned_with_recovery` — ERR + narrow → output ends with `help`; starts with `retry`; both survive truncation

---

## ER-5 — Recovery hints branch on category

### Problem

Today recovery actions are static (`retry`, `copy_err`) regardless of
category. Concept (line 855, 863) — recovery actions branch on
`ErrorCategory`. `EACCES` should not offer `retry` (will fail again);
`ENOENT` benefits from `edit_args`; `TIMEOUT` should offer `retry` only.

`copy_err` is **always** present when stderr exists (it predates this spec
and is emitted unconditionally by `tool_result_parse._make_copy_err`). It is
listed in `_RECOVERY_KINDS` so it sorts with the recovery cluster, but it is
**not** category-gated — the table below governs only the
`retry` / `edit_args` pair.

### Fix

**1. New action kind `edit_args`** — three coordinated changes:

- `tool_result_parse.py` `ActionKind` Literal (line ~31) extended with `"edit_args"`.
- `_footer.py` `_implemented_actions` set (line ~46) extended with `"edit_args"`.
- `_actions.py` gets:

```python
def action_edit_args(self) -> None:
    """Recovery action: re-opens the user prompt with the failed tool's
    arguments pre-filled. Emits `EditToolArgsRequested(tool_call_id)`;
    orchestrator-side pre-fill is out of scope for this spec — emission only."""
    self.post_message(EditToolArgsRequested(self._view.id))
```

The corresponding action is appended by a new helper `_make_edit_args(view)`
in `tool_result_parse.py`, called from the ER-summary path next to
`_make_copy_err`:

```python
# tool_result_parse.py
def _make_edit_args(view) -> Action:
    return Action(label="edit args", hotkey="a", kind="edit_args", payload=None)
```

**Hotkey rationale.** `copy_err` already owns `"e"` (`tool_result_parse.py:130`),
and `ResultSummaryV4.__post_init__` (lines 100–116) raises `ValueError` on
collision. `edit_args` therefore uses **`"a"`** (mnemonic: *args*). `"a"` is
not currently claimed by any built-in action in `tool_result_parse.py` (audit
of `hotkey=` literals: `r`, `e`, `o`). The spec must keep this constraint
under review whenever new actions land.

**2. Category gate** — `_make_edit_args` and `_make_retry` consult a new
module-level table:

```python
# tool_result_parse.py
from hermes_cli.tui.services.error_taxonomy import ErrorCategory

_RECOVERY_BY_CATEGORY: dict[ErrorCategory, frozenset[str]] = {
    ErrorCategory.ENOENT:      frozenset({"retry", "edit_args"}),
    ErrorCategory.EACCES:      frozenset({"edit_args"}),     # retry pointless
    ErrorCategory.TIMEOUT:     frozenset({"retry"}),         # args likely fine
    ErrorCategory.ENETUNREACH: frozenset({"retry"}),
    ErrorCategory.SIGNAL:      frozenset({"retry", "edit_args"}),
    ErrorCategory.USAGE:       frozenset({"edit_args"}),
    ErrorCategory.RUNTIME:     frozenset({"retry", "edit_args"}),
    ErrorCategory.UNKNOWN:     frozenset({"retry", "edit_args"}),
}
_DEFAULT_RECOVERY: frozenset[str] = frozenset({"retry", "edit_args"})

def _allowed_recovery(cat: ErrorCategory | None) -> frozenset[str]:
    if cat is None:
        return _DEFAULT_RECOVERY
    return _RECOVERY_BY_CATEGORY.get(cat, _DEFAULT_RECOVERY)
```

`.get(...)` ensures a future enum addition without a table entry degrades to
the default pair instead of raising `KeyError`. `cat is None` returns the
same default (covers any pre-classification or non-error path that
nonetheless reaches the action builder).

The ER-summary builder appends `retry` and `edit_args` only when their kind
is in `_allowed_recovery(view.error_category)`. `copy_err` continues to be
appended whenever `stderr_tail` is non-empty, regardless of category.

### Tests (5)

- `test_eacces_no_retry_action` — `_allowed_recovery(EACCES) == {"edit_args"}`; ER-summary built with EACCES has no `retry` action, retains `copy_err`
- `test_timeout_only_retry` — TIMEOUT → `retry` only, no `edit_args`; `copy_err` still present
- `test_unknown_category_default_recovery` — UNKNOWN → both `retry` and `edit_args`
- `test_none_category_defaults_safely` — `_allowed_recovery(None) == _DEFAULT_RECOVERY` (no KeyError)
- `test_copy_err_always_present_when_stderr_nonempty` — across all `ErrorCategory` values (parametrized), `copy_err` action is present whenever `stderr_tail` is non-empty
- `test_edit_args_hotkey_no_collision_with_copy_err` — build an ER summary that includes both `copy_err` and `edit_args` (e.g. `RUNTIME` with non-empty stderr); `ResultSummaryV4.__post_init__` does **not** raise; hotkeys are `e` and `a` respectively

---

## Implementation order

1. **ER-1** first — closed taxonomy is the foundation; ER-2/3/5 read the enum
2. **ER-2** — pin header (visible regression risk; small change but high impact)
3. **ER-3** — body wiring (depends on `view.set_stderr_tail` already existing in service)
4. **ER-4** — footer sort (uses ER-5 keys but works alone before ER-5 lands)
5. **ER-5** — category-driven recovery (closes the contract; lowest risk last)

---

## Test file layout

```python
# tests/tui/test_err_cell_rule.py

class TestErrorTaxonomy: ...        # 10 tests (ER-1, incl. split_stderr_tail)
class TestHeaderTwoChipPin: ...     # 6 tests (ER-2)
class TestStderrBodyWiring: ...     # 5 tests (ER-3)
class TestRecoveryFirstSort: ...    # 4 tests (ER-4)
class TestCategoryRecovery: ...     # 6 tests (ER-5)
# Total: 31 tests
```

All tests use `_FakeView` view-state stubs and the existing `ToolHeader`
`run_test`-free render pattern. No full app run.

---

## Concept.md updates

Append note to §Error category taxonomy (line 849) — taxonomy now lives in
`services/error_taxonomy.py::ErrorCategory`. The `_RECOVERY_BY_CATEGORY` map
in `tool_result_parse.py` (next to `_make_copy_err`/`_make_edit_args`) is the
canonical category-to-recovery-action surface; `_actions.py` only carries the
`action_edit_args` keybind handler.
