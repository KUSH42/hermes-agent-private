# Tool blocks — AUD4-TB Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** H-TB2-1..3, M-TB2-1..10, L-TB2-1..10 (see `/home/xush/.hermes/audit_2026_05_18_v2/partial_tool_blocks.md`)
**Test file:** `tests/tui/test_aud4_tb_fixes.py`
**Estimated tests:** 27 in test file + 2 invariant gates in `test_invariants.py`
**Repo HEAD verified:** `fc7975c38`

**Concept doc note:** all clauses cited are v3.8 (freeze lifted 2026-05-11). This spec
proposes NO new clauses and NO version bump. All fixes implement or correct clauses
already present in `docs/concept.md`.

**Convergence clock note:** Per `.claude/CLAUDE.md` ("Tool block subsystem — definition
of done") criterion (3) requires no skipped/xfail tests and zero MED+HIGH against the
frozen concept on the six owner paths. The AUD4 audit produced **3 HIGH + 10 MED**
findings against the six owner paths, all verified live against `fc7975c38`. Criterion
(3) is therefore **breached**; the 14-day convergence clock restarts on the merge commit
of this spec. The convergence plan
(`/home/xush/.hermes/tool_block_convergence_plan.md`) re-opens until the next 14-day
green window.

---

## Summary

Close 23 issues found by AUD4 in the tool-block subsystem: fix the `ToolCallState.PENDING`
`AttributeError` re-introduced after AUD3-AL removed the enum value (H-TB2-1), wire the
already-defined `_format_hint` into the hint pipeline so the 14-char bracket-key
microcopy contract has working enforcement (H-TB2-2), populate
`block._renderer_output_raw` so the streaming classifier sees the untruncated payload
(H-TB2-3), plus 10 MED and 10 LOW fixes covering recovery-hint table drift, binary
predicate false positives, renderer-tier mixing, group rollup semantics for REMOVED, and
several diagnostic / hygiene cleanups.

---

## H-TB2-1 — `ToolCallState.PENDING` AttributeError in `_compute_tier`

### Problem

`hermes_cli/tui/tool_panel/layout_resolver.py:525-530`:

```python
elif inp.phase in (
    ToolCallState.GENERATED,
    ToolCallState.PENDING,    # ← AttributeError: enum has no PENDING
    ToolCallState.REMOVED,
    ToolCallState.ERROR,
):
```

AUD3-AL removed `PENDING` from `ToolCallState` (`services/tools.py:101-110`; verified
HEAD has only 8 members: `GENERATED, STARTED, STREAMING, COMPLETING, DONE, ERROR,
CANCELLED, REMOVED`). The tuple is built on every call to `_compute_tier`; any GENERATED,
REMOVED or ERROR phase resolve hits this branch and raises `AttributeError` immediately.

**Concept clause:** §"PHASE transition model" (concept.md line 779 ff.) — resolver phase
routing must use only the canonical 8-state set.

### Fix

Drop `ToolCallState.PENDING,` from the tuple in `layout_resolver.py:525-530`. The
remaining members (`GENERATED, REMOVED, ERROR`) cover the "pre-start / error / removed
→ DEFAULT" intent. The downstream `else: assert_exhaustive(inp.phase)` branch (line 534)
already covers `STARTED/STREAMING` paths (they are matched by the prior `if/elif`
chain), and `DONE/CANCELLED` are matched by the explicit branches at lines 504/522. No
other phases exist after PENDING removal.

```python
elif inp.phase in (
    ToolCallState.GENERATED,
    ToolCallState.REMOVED,
    ToolCallState.ERROR,
):
    base = DensityTier.DEFAULT
```

### Tests (2)

- `TestHTb2Pending::test_compute_tier_error_phase_no_attr_error` — call `_compute_tier`
  with `inp.phase=ToolCallState.ERROR`; assert returns `DensityTier.DEFAULT` and no
  `AttributeError`.
- `TestHTb2Pending::test_compute_tier_generated_and_removed_phases` — call with
  `inp.phase=ToolCallState.GENERATED` and again with `REMOVED`; assert both return
  `DensityTier.DEFAULT`.

### Invariant gate (1, added to `tests/tui/test_invariants.py`)

- `test_no_referenced_tool_call_state_pending` — AST-walk every `*.py` file under the
  six owner paths (`tool_blocks/`, `tool_panel/`, `body_renderers/`, `services/tools.py`,
  `services/plan_sync.py`, `services/feedback.py`); assert no
  `Attribute(value=Name('ToolCallState'), attr='PENDING')` node exists.

---

## H-TB2-2 — `_format_hint` 14-char microcopy contract has zero call sites

### Problem

`hermes_cli/tui/tool_panel/_actions.py:788-800` defines `_format_hint(key, label)` as a
`@staticmethod` claiming to enforce the bracket-key + 14-char rule from concept §"Microcopy
contract" rules 1 and 3 (concept.md lines 917, 919). Grep over the entire `hermes_cli/`
tree confirms **zero callers**:

```
$ grep -rn "_format_hint" hermes_cli/tui/
hermes_cli/tui/tool_panel/_actions.py:789:    def _format_hint(key: str, label: str) ...
```

All hint tuples in `_collect_hints` (lines 824-883) are constructed as raw `(key, label)`
pairs without brackets and without length enforcement. `_render_hints` (line 709) then
renders them as `f"{key} {label}"` (no brackets, no truncation by the 14-char rule).
At HEAD the bar visibly contains `D density↓` (10 chars, no brackets) and
`shift+d density↑` (16 chars, no brackets) — both violating rules 1 and 3.

**Concept clause:** §"Microcopy contract" rule 1 — bracket-key form `[c]opy` (concept.md
line 917). Rule 3 — ≤14 chars per rendered hint (line 919). Concept calls violations
"a review block, not a style nit" (line 923).

### Fix

Wire `_format_hint` into the actual render path. Two-part change:

1. In `tool_panel/_actions.py:_render_hints` (line 709-736), replace the
   `t.append(key, style="bold"); t.append(f" {label}", style="dim")` pattern with bracket
   form. Use a helper that builds a single `Text` segment per hint:

```python
def _append_hint(t: "Text", key: str, label: str) -> None:
    """Append `[key]label` to t with bracket-key form, ≤14 chars."""
    rendered = _format_hint_render(key, label)  # returns plain string ≤14 chars
    t.append("[", style="dim")
    t.append(key, style="bold")
    t.append("]", style="dim")
    t.append(rendered[len(key) + 2:], style="dim")
```

Where `_format_hint_render` is a module-level helper (extracted from the existing
`_format_hint` static method, returning the full rendered string capped at 14):

```python
def _format_hint_render(key: str, label: str) -> str:
    """Return `[key]label`, truncated so the whole string is ≤14 chars."""
    full = f"[{key}]{label}"
    if len(full) <= 14:
        return full
    # Truncate label to fit; preserve `[key]` prefix and at least 1 label char.
    keep = max(1, 14 - len(key) - 2)
    return f"[{key}]{label[:keep]}"
```

Delete the existing `_format_hint` static method and the now-unreachable
`return (key, label)` shape — `_collect_hints` still returns tuples (it must, the rest
of the pipeline keys on `(key, label)`), but `_render_hints` is now the single render
chokepoint that converts tuples to bracket form. Update `_truncate_hints` (line 686)
similarly: it currently computes `chunk_cells` from `f"{key} {label}"`; change to
`_format_hint_render(key, label)` so cell budgeting matches the rendered output.

2. Shorten labels in `_collect_hints` that exceed the cap after bracketing:
   - `("shift+d", "density↑")` → `[shift+d]density↑` = 16 chars → drop to
     `("shift+d", "dens↑")` = 13 chars.
   - `("D", "density↓")` → `[D]density↓` = 11 chars (OK).
   - `("Enter", "follow")` → `[Enter]follow` = 13 chars (OK).
   - `("Enter", "expand")` / `("Enter", "collapse")` → `[Enter]collapse` = 15 chars →
     drop to `("Enter", "collap")` = 14 chars exactly. (Choose `collap` not `close` to
     preserve the verb match with `expand`.)

### Behavior table

| Input tuple | Old render | New render | Length |
|---|---|---|---|
| `("c", "copy")` | `c copy` | `[c]copy` | 7 |
| `("r", "retry")` | `r retry` | `[r]retry` | 8 |
| `("D", "density↓")` | `D density↓` | `[D]density↓` | 11 |
| `("shift+d", "density↑")` | `shift+d density↑` (16) | `[shift+d]dens↑` (13) | 13 |
| `("Enter", "collapse")` | `Enter collapse` (14) | `[Enter]collap` (13) | 13 |

### Tests (3)

- `TestHTb2Microcopy::test_format_hint_render_bracket_form` — assert
  `_format_hint_render("c", "copy")` returns `"[c]copy"`.
- `TestHTb2Microcopy::test_format_hint_render_length_cap` — assert
  `_format_hint_render("shift+d", "density-back")` returns a string of length ≤ 14.
- `TestHTb2Microcopy::test_all_collected_hints_satisfy_contract` — drive a mocked
  `_FakeToolPanel` through the streaming, completed, error, and override-set branches
  of `_collect_hints`; for every `(key, label)` tuple in either returned list, assert
  `len(_format_hint_render(key, label)) <= 14`. Today fails on `("shift+d", "density↑")`.

---

## H-TB2-3 — Classifier reads truncated `_all_plain` because `_renderer_output_raw` is never written

### Problem

`hermes_cli/tui/tool_panel/_completion.py:198-218`:

```python
_untrunc = getattr(block, "_renderer_output_raw", None)
if _untrunc:
    output_raw = _untrunc
else:
    for attr in ("_all_plain", "_content_lines", "_plain_lines"):
        lines = getattr(block, attr, None)
        ...
```

Grep confirms `_renderer_output_raw` is **only read**, never assigned:

```
$ grep -rn "_renderer_output_raw" hermes_cli/tui/
hermes_cli/tui/tool_panel/_completion.py:206:                # Prefer _renderer_output_raw ...
hermes_cli/tui/tool_panel/_completion.py:210:                _untrunc = getattr(block, "_renderer_output_raw", None)
```

So `_untrunc` is always `None`. The classifier always reads `_all_plain`, which
line-truncates at `_LINE_BYTE_CAP = 2000 B` per line. Single-blob results (a web-search
JSON response on one line, or a tool that emits one giant line) become one truncated
line in `_all_plain` → invalid JSON → classifier returns `(TEXT, low_confidence)` → no
specialised renderer swap.

The misleading comment ("set in `close_streaming_tool_block`") describes intended
behaviour that was never implemented.

**Concept clause:** §"The renderer dispatch contract" (concept.md line 586). Classifier
input is the canonical signal for KIND axis routing (line 212, "KIND owns recognition").
Truncated input silently demotes specialised KINDs to TEXT, violating the dispatch
contract.

### Fix

Populate `block._renderer_output_raw` from the streaming-block close path. In
`services/tools.py::close_streaming_tool_block` (line 970 ff.) and
`close_streaming_tool_block_with_diff` (line 1027 ff.), before calling `block.complete(...)`:

```python
# H-TB2-3: cache the untruncated joined payload for the classifier in _completion.py.
# Per-line _LINE_BYTE_CAP=2000 in _all_plain truncates single-blob results and
# breaks JSON/SEARCH/diff classification. Stash the raw join on the block so
# _update_kind_from_classifier can use it.
try:
    _content_lines = getattr(block, "_content_lines", None)
    if isinstance(_content_lines, list):
        block._renderer_output_raw = "\n".join(_content_lines)
except Exception:  # il-ex-1-exempt: best-effort cache; classifier falls back to _all_plain; safe to skip
    _log.debug("close_streaming_tool_block: _renderer_output_raw cache failed", exc_info=True)
```

`_content_lines` (not `_all_plain`) holds the raw lines before byte-cap normalisation
(verified in `tool_blocks/_streaming.py::append_line`, which writes `_content_lines`
before `_all_plain`).

### Tests (2)

- `TestHTb2Classifier::test_close_streaming_writes_renderer_output_raw` — build a fake
  block, register it in `_active_streaming_blocks`, append a single 5000-char line,
  call `close_streaming_tool_block`; assert `block._renderer_output_raw` is a string of
  length ≥ 4500 (within rounding for newline joins).
- `TestHTb2Classifier::test_completion_classifier_sees_untruncated_payload` — drive
  `_update_kind_from_classifier` with a block whose `_renderer_output_raw` is a 5000-char
  JSON blob and whose `_all_plain` is the truncated 2000-char version; assert the
  classifier receives the 5000-char version (assert via a captured `output_raw` arg on
  a patched `_classify_with_timeout`).

---

## M-TB2-1 — `_allowed_recovery` drifts from concept §"Error category taxonomy"

### Problem

`tool_result_parse.py:129-140` recovery-hint map disagrees with concept §"Error category
taxonomy" (concept.md lines 886-897) on three categories:

| Category | Impl (HEAD) | Concept |
|---|---|---|
| `EINVAL` | `{edit_args, retry}` | `{edit_args}` only |
| `SIGNAL` | `{retry, edit_args}` | `{retry}` only |
| `RUNTIME` | `{retry, edit_args}` | `{retry}` only |

### Fix

Align impl to concept (concept is canonical):

```python
_EC.EINVAL:      frozenset({"edit_args"}),
...
_EC.SIGNAL:      frozenset({"retry"}),
...
_EC.RUNTIME:     frozenset({"retry"}),
```

(Concept-doc bug-fix-class edit is not needed — the impl is wrong, not the doc.)

### Tests (1)

- `TestMedAud4::test_m_tb2_1_recovery_hints_match_concept` — parametrised over the 10
  categories; assert `_allowed_recovery(cat)` equals the hard-coded table copied verbatim
  from concept.md lines 888-897.

---

## M-TB2-2 — `BinaryRenderer._is_binary` flags ANSI-laden text

### Problem

`body_renderers/binary.py:23-28`:

```python
def _is_binary(raw: str) -> bool:
    return any(
        ord(c) < 32 and c not in ("\t", "\n", "\r")
        for c in raw
    )
```

`\x1b` (ESC, start of ANSI sequences) qualifies. Non-SHELL outputs that happen to carry
ANSI (e.g. a `web_search` tool returning a coloured snippet) route to BinaryRenderer in
the Phase-C walk (registry position 13, `body_renderers/__init__.py:134`, after
EmptyStateRenderer), producing a misleading `N bytes · <sha8>` chip instead of the real
body. SHELL is shielded by Rule 1 short-circuit in `pick_renderer`; FILE/AGENT/WEB are
not.

**Concept clause:** §"The renderer dispatch contract" — KIND axis selection must reflect
content semantics, not transport encoding. ANSI is a transport artefact, not a binary
KIND.

### Fix

Strip ANSI before the predicate. In `body_renderers/binary.py`:

```python
def _is_binary(raw: str) -> bool:
    """Return True if raw contains non-printable bytes (excluding common whitespace
    and ANSI escape sequences)."""
    from hermes_cli.tui.ansi import strip_ansi
    stripped = strip_ansi(raw)
    return any(
        ord(c) < 32 and c not in ("\t", "\n", "\r")
        for c in stripped
    )
```

(`hermes_cli.tui.ansi.strip_ansi` already exists and is used elsewhere — verify via
quick grep when implementing.)

### Tests (2)

- `TestMedAud4::test_m_tb2_2_binary_ignores_ansi` — call
  `_is_binary("\x1b[31mhello\x1b[0m\n")`; assert returns `False`.
- `TestMedAud4::test_m_tb2_2_binary_detects_null_bytes` — call `_is_binary("\x00\x01\x02")`;
  assert returns `True`.

---

## M-TB2-3 — `SkillRenderer.kind` is a bare string, breaks `ResultKind` typing

### Problem

`body_renderers/base.py:20` declares `kind: ClassVar[ResultKind]`. `body_renderers/skill.py:18`
declares `kind: ClassVar  # set at module level below`, and `_set_kind()` at line 108
assigns `SkillRenderer.kind = KIND_SKILL` where `KIND_SKILL = "skill"` (a bare string in
`constants.py:84`). `ResultKind` enum has no `SKILL` member (`tool_payload.py:14-23`).

Equality `SkillRenderer.kind == ResultKind.X` is governed by `str.__eq__` (ResultKind is
`str, Enum`), so it silently returns False. Auto-kind detection by KIND-cycling code
that compares `rk.value == result_value` folds SKILL to PLAIN because no `RendererKind`
has value `"skill"`.

**Concept clause:** §"KIND owns recognition" (concept.md line 212). The canonical KIND
list in concept.md does NOT include `skill` — `skill` is treated as a `tool_name`-keyed
renderer that overrides the KIND axis, not a KIND value. The impl annotation
`ClassVar[ResultKind]` is therefore the source of confusion; the renderer is
tool-name-keyed.

### Fix

Treat `SkillRenderer` as the documented exception: a tool-name-keyed renderer whose
`kind` annotation is informational. Change the annotation and add an opt-out marker:

```python
class SkillRenderer(BodyRenderer):
    # M-TB2-3: SkillRenderer is keyed on tool_name (is_skill_tool), not KIND axis.
    # Its `kind` attribute is a bare string sentinel, not a ResultKind member.
    kind: ClassVar[str] = "skill"  # type: ignore[assignment]  # ResultKind has no SKILL member
    _kind_axis_keyed: ClassVar[bool] = False  # tool_name-keyed renderer; KIND comparison must use _kind_axis_keyed
```

Delete the `_set_kind()` function and its call at line 113. Add to
`body_renderers/__init__.py::pick_renderer` a defensive skip in the KIND-equality loop:

```python
# M-TB2-3: tool_name-keyed renderers (SkillRenderer) bypass KIND comparison.
if not getattr(cls, "_kind_axis_keyed", True):
    if cls.can_render(cls_result, payload):
        return cls
    continue
```

(Place this guard before the `cls.kind == cls_result.kind` comparison in
`pick_renderer`.)

### Tests (1)

- `TestMedAud4::test_m_tb2_3_skill_renderer_kind_axis_keyed_false` — assert
  `SkillRenderer._kind_axis_keyed is False` and `pick_renderer` for a SKILL-tool payload
  returns `SkillRenderer` regardless of `cls_result.kind`.

---

## M-TB2-4 — Dead `_CHIP_STARTING` / `_CHIP_FINALIZING` constants violate microcopy rule 5

### Problem

`tool_blocks/_header.py:41-42`:

```python
_CHIP_STARTING   = "…STARTING"
_CHIP_FINALIZING = "…FINALIZING"
```

Neither is referenced anywhere. Both violate concept §"Microcopy contract" rule 5
(line 921, "uppercase short forms, never sentence-case or long forms") — the `…` prefix
is sentence-case lead-in, not a status-chip token.

### Fix

Delete both module-level constants from `tool_blocks/_header.py`. Add an AST-based gate
to `tests/tui/test_invariants.py::test_no_ellipsis_prefix_status_chips` that rejects any
module-level string constant in `tool_blocks/_header.py` whose value matches
`r"^[…\.]+[A-Z]+"`.

### Tests (1)

- `TestMedAud4::test_m_tb2_4_dead_chip_constants_removed` — `import _header` and assert
  `not hasattr(_header, "_CHIP_STARTING")` and `not hasattr(_header, "_CHIP_FINALIZING")`.

---

## M-TB2-5 — `retry_tool_call` does not guard against terminalised prior

### Problem

`services/tools.py:1657-1688` (`retry_tool_call`) guards on `prior is None` but does not
guard on `prior.state in _TERMINAL_STATES`. If two `r` keypresses arrive in the same
frame, the second sees `prior` still in `_tool_views_by_id` (the first hasn't returned
from the synchronous chain yet, or the new view replaced the entry but with same id),
and `_terminalize_tool_view` runs on a now-CANCELLED view. The lookup-by-id semantics
also break: `prior.tool_name` could be `None` if the prior was a still-GENERATED view
that never got `tool_name` populated. `start_tool_call` then fails opaquely.

**Concept clause:** §"Block-level key contract" (concept.md line 618-639) — retry is
event-sourced and idempotent on terminal state.

### Fix

In `services/tools.py:1657-1688`, after the `prior is None` check:

```python
if prior.state in _TERMINAL_STATES:
    logger.debug("retry_tool_call: prior view %s already terminal (%s); ignoring",
                 tool_call_id, prior.state)
    return
if prior.tool_name is None:
    logger.warning("retry_tool_call: prior view %s has no tool_name; cannot retry",
                   tool_call_id)
    return
```

### Tests (2)

- `TestMedAud4::test_m_tb2_5_retry_idempotent_on_terminal` — set
  `prior.state = ToolCallState.CANCELLED`; call `retry_tool_call`; assert
  `start_tool_call` was NOT invoked.
- `TestMedAud4::test_m_tb2_5_retry_warns_on_none_tool_name` — set `prior.tool_name = None`;
  call `retry_tool_call`; assert a WARNING log fires and `start_tool_call` was NOT invoked.

---

## M-TB2-6 — `cancel_tool_call` clobbers `kind=EMPTY` over a classified stream

### Problem

`services/tools.py:1592-1606`:

```python
if view.kind is None:
    set_axis(view, "kind", ResultKind.EMPTY)
self._terminalize_tool_view(...)
```

In the streaming branch, `pick_renderer` keys on `payload.category` (not `view.kind`), so
`view.kind` may remain `None` even when a specialised streaming renderer is live. The
EMPTY clobber forces post-cancel renderer resolution to route through `EmptyStateRenderer`
in the Phase-C walk, diverging from the renderer the user just saw — visual surprise on
cancel.

**Concept clause:** §"The renderer dispatch contract" — renderer resolution at
terminalisation should use the same path as the live block.

### Fix

Drop the EMPTY clobber. Renderer resolution post-cancel uses `payload.category` (the
streaming-tier path) when `view.kind is None`, mirroring the live block:

```python
if tool_call_id is not None:
    view = self._tool_views_by_id.get(tool_call_id)
    if view is not None:
        # M-TB2-6: do NOT clobber view.kind on cancel; renderer routing falls back
        # to payload.category (streaming-tier path), matching what the user just saw.
        self._terminalize_tool_view(
            tool_call_id,
            terminal_state=ToolCallState.CANCELLED,
            ...
        )
```

### Tests (1)

- `TestMedAud4::test_m_tb2_6_cancel_preserves_kind_none` — register a view with
  `kind=None` and a category implying ShellRenderer; call `cancel_tool_call`; assert
  `view.kind is None` after cancel (not `ResultKind.EMPTY`).

---

## M-TB2-7 — ToolGroup rollup treats REMOVED as DONE-equivalent

### Problem

`tool_group.py:186-190` includes REMOVED in the terminal set:

```python
terminal = {
    ToolCallState.DONE, ToolCallState.ERROR, ToolCallState.CANCELLED,
    ToolCallState.REMOVED,
}
```

Then `not states <= terminal` falls through to the CANCEL-or-DONE classification at line
205-207:

```python
if ToolCallState.CANCELLED in states:
    return ToolGroupState.CANCELLED
return ToolGroupState.DONE
```

A preempted child that goes STARTED→REMOVED can tip a group into DONE if it was the
last non-terminal sibling. Concept §"ToolGroup / PlanSyncBroker" (concept.md line 804
ff.) says DONE requires "all children DONE, none ERR/CANCEL" — REMOVED is not mentioned
and conceptually overlaps preemption-CANCEL.

**Concept clause:** §"ToolGroup / PlanSyncBroker" rollup table, and §"Block-level key
contract" line 629 (preemption-CANCELs do not increment, and are CANCEL-flavoured).

### Fix

Map REMOVED into the CANCEL bucket for rollup. In `tool_group.py:186-207`:

```python
# M-TB2-7: REMOVED is a preemption flavour; counts as CANCEL for group rollup
# (concept §"ToolGroup / PlanSyncBroker"). A group with {DONE, REMOVED} resolves
# to CANCELLED, not DONE.
terminal = {
    ToolCallState.DONE, ToolCallState.ERROR, ToolCallState.CANCELLED,
    ToolCallState.REMOVED,
}
if not states <= terminal:
    ...

if ToolCallState.CANCELLED in states or ToolCallState.REMOVED in states:
    return ToolGroupState.CANCELLED
return ToolGroupState.DONE
```

### Tests (2)

- `TestMedAud4::test_m_tb2_7_group_rollup_done_removed_cancelled` — group with children
  `{DONE, REMOVED}`; assert `_recompute_group_state` returns `ToolGroupState.CANCELLED`.
- `TestMedAud4::test_m_tb2_7_group_rollup_all_done_still_done` — group with children
  `{DONE, DONE}`; assert `_recompute_group_state` returns `ToolGroupState.DONE` (no
  regression).

---

## M-TB2-8 — `append_tool_output` silently drops late chunks on terminal views

### Problem

`services/tools.py:1238-1239`:

```python
if view.state in _TERMINAL_STATES:
    return
```

Silent drop, no log. The next branch (line 1242) WARNs on non-streaming-permitted phase;
the inconsistency hides late-chunk leakage that may indicate a producer bug.

**Concept clause:** §"PHASE transition model" — terminal-state events are no-ops *logged
and dropped*, not silently dropped (consistent with the WARN on line 1242 for other
unexpected phases).

### Fix

Add a debug log:

```python
if view.state in _TERMINAL_STATES:
    logger.debug("append_tool_output: late chunk on terminal view %s state=%s; dropped",
                 tool_call_id, view.state)
    return
```

### Tests (1)

- `TestMedAud4::test_m_tb2_8_late_chunk_terminal_logs` — terminalise a view; call
  `append_tool_output(tid, "stray line")`; capture logs via `caplog.at_level(DEBUG)`;
  assert one DEBUG record names the tool_call_id and the terminal state.

---

## M-TB2-9 — `BinaryRenderer` missing from `body_renderers/__all__`

### Problem

`body_renderers/__init__.py:320-361` — `BinaryRenderer` is imported (line 75), included
in `_PHASE_C_RENDERERS` (line 134), and used by tests / external code. The public
`__all__` list omits it. `from hermes_cli.tui.body_renderers import *` will not pull it,
inconsistent with the rest of the public renderer surface.

### Fix

Add `"BinaryRenderer"` to `__all__` between `"FallbackRenderer"` and `"REGISTRY"` in
`body_renderers/__init__.py`.

### Tests (1)

- `TestMedAud4::test_m_tb2_9_binary_renderer_in_all` — `import hermes_cli.tui.body_renderers
  as br`; assert `"BinaryRenderer" in br.__all__`.

---

## M-TB2-10 — `_render_diff_line` mixes renderer tiers (streaming-tier used for static blocks)

### Problem

`tool_blocks/_block.py:236-247` (`_render_diff_line`) calls `_get_streaming_renderer_map()`
(which returns `_STREAMING_RENDERER_BY_CATEGORY` — streaming-tier `FileRenderer` etc.)
and invokes `renderer.render_diff_line(plain)` on the result. But `_render_diff_line` is
called from a static, post-completion `ToolBlock` context (line 306). Static blocks
should use the Phase-C tier (`DiffRenderer`), not streaming-tier (`FileRenderer`).

**Concept clause:** §"The renderer dispatch contract" — "pick_renderer phase argument
selects the renderer tier" (concept.md line 586 ff.).

### Fix

Use the Phase-C `DiffRenderer.render_diff_line` directly for completed blocks. In
`tool_blocks/_block.py:236-247`:

```python
def _render_diff_line(self, plain: str) -> "ConsoleRenderable | None":
    try:
        # M-TB2-10: static ToolBlock uses Phase-C tier (DiffRenderer), not streaming.
        from hermes_cli.tui.body_renderers.diff import DiffRenderer
        return DiffRenderer.render_diff_line_static(plain)
    except Exception:
        _log.exception("diff-line render failed")
        return None
```

Add a `@classmethod` shim on `DiffRenderer` in `body_renderers/diff.py` (since
`DiffRenderer` is currently instance-keyed but we want a stateless line renderer for the
static use case):

```python
@classmethod
def render_diff_line_static(cls, plain: str) -> "ConsoleRenderable | None":
    """M-TB2-10: Phase-C-tier diff-line render for static ToolBlock.

    Mirrors the streaming-tier render_diff_line in FileRenderer but lives on the
    Phase-C renderer to keep the static block on the correct tier.
    """
    from hermes_cli.tui.body_renderers.streaming import FileRenderer
    return FileRenderer.render_diff_line_static(plain)
```

Move the actual `render_diff_line` logic from `FileRenderer` (streaming.py:369) into a
shared module-level helper, and have BOTH `FileRenderer.render_diff_line` and the new
`DiffRenderer.render_diff_line_static` delegate to it. This keeps the static block on
Phase-C tier (per concept) while reusing the existing rendering logic.

### Tests (1)

- `TestMedAud4::test_m_tb2_10_static_diff_uses_phase_c_renderer` — call
  `tool_blocks._block._render_diff_line` indirectly via a static `ToolBlock` instance
  with diff content; assert `DiffRenderer.render_diff_line_static` was the entry point
  (via a `mocker.spy`), not `FileRenderer.render_diff_line` on an instance.

---

## L-TB2-1 — `SkillRenderer.kind` ClassVar annotation untyped

### Problem

`body_renderers/skill.py:18` — `kind: ClassVar  # set at module level below`. No actual
type. Base class declares `ClassVar[ResultKind]`. mypy/pyright accepts only because
subclass narrowing isn't enforced.

### Fix

Covered by M-TB2-3's annotation change: `kind: ClassVar[str] = "skill"  # type: ignore[assignment]`.
No additional test needed beyond M-TB2-3 coverage.

### Tests (0)

---

## L-TB2-2 — `_pop_pending_gen_for` mismatched-name path consumes wrong queue entries

### Problem

`services/tools.py:1282-1316` — when `gen_index` is given but the view's
`tool_name != tool_name`, the exact-match branch does NOT return, and control falls
through to the FIFO walk (line 1295), which pops the queue head — but that head belongs
to a DIFFERENT view, not the mismatched-name one. The fallback dict-walk at line 1306
cleans up eventually, but the queue can lose entries that belong to other tool_names.

### Fix

In `services/tools.py:1282-1294`, when `gen_index` is given but `view.tool_name != tool_name`,
return `None` immediately (do not fall through to FIFO):

```python
if gen_index is not None:
    view = self._tool_views_by_gen_index.get(gen_index)
    if view is not None and view.tool_name == tool_name and view.state == ToolCallState.GENERATED:
        ...
        return view
    # L-TB2-2: exact-match by gen_index but tool_name mismatch — do NOT fall through
    # to FIFO walk; that would consume queue entries belonging to other tool_names.
    if view is not None and view.tool_name != tool_name:
        return None
    # No view at this gen_index — fall through to FIFO walk per concept v3.6.1
```

### Tests (1)

- `TestLowAud4::test_l_tb2_2_mismatched_gen_index_does_not_consume_queue` — set up two
  GENERATED views: gen_index=5 with tool_name="a", queue["b"] = [10]. Call
  `_pop_pending_gen_for("b", gen_index=5)`; assert returns None and queue["b"] still
  has `[10]`.

---

## L-TB2-3 — Skeleton timer DEAD guard ordering

### Problem

`tool_blocks/_streaming.py:436-441`:

```python
def _maybe_mount_skeleton(self) -> None:
    from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti
    self._skeleton_timer = None   # ← nulls timer ref first
    if self._stall_level == StallLevel.DEAD:
        return
```

Timer ref is cleared *before* the DEAD guard. In the test-only path where
`HERMES_TOOL_SKELETON_DELAY_MS > 90000`, the callback runs, nulls the timer, *then*
notices DEAD. Cheap waste of one ref clear; the early-return after is correct otherwise.

### Fix

Move the timer-ref null below the DEAD guard:

```python
def _maybe_mount_skeleton(self) -> None:
    from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti
    if self._stall_level == StallLevel.DEAD:
        return
    self._skeleton_timer = None
```

### Tests (0)

Documentation-grade fix. No test.

---

## L-TB2-4 — Recovery hints dropped on narrow width

### Problem

`tool_panel/_actions.py:717, 724`:

```python
narrow = width < 50
...
shown_contextual = contextual[:2] if not narrow else []
```

If narrow, ALL contextual hints are dropped — including recovery hints (`[r]etry`,
`[a]edit-args`) which concept §"Hint priority order" rule 1 (concept.md line 907) says
are highest priority and "never dropped while ERR remains" (line 913). Recovery hints
are inserted into contextual (line 858-864), so error blocks <50 cells lose retry
visibility.

### Fix

In `_render_hints`, before applying the `narrow` empty-list rule, split contextual into
recovery-set and other-set; always keep recovery, drop other under narrow:

```python
_RECOVERY_KEYS = frozenset({"r", "a"})  # retry, edit-args — concept §Hint priority rule 1
recovery_ctx = [(k, l) for (k, l) in contextual if k in _RECOVERY_KEYS]
other_ctx = [(k, l) for (k, l) in contextual if k not in _RECOVERY_KEYS]
if narrow:
    shown_contextual = recovery_ctx[:1]  # keep at most 1 recovery hint under narrow
else:
    shown_contextual = (recovery_ctx + other_ctx)[:2]
```

### Tests (1)

- `TestLowAud4::test_l_tb2_4_narrow_keeps_recovery_hint` — drive `_render_hints` with
  `primary=[]`, `contextual=[("r", "retry"), ("o", "open")]`, `width=40`; assert the
  rendered Text contains `[r]retry` (or with the new bracket form per H-TB2-2).

---

## L-TB2-5 — `_format_duration_v4` re-export naming

### Problem

`tool_blocks/_shared.py` re-export pattern (`format_duration_v4 = _format_duration_v4`)
duplicates a function reference. Low priority renaming. **Out of scope for this spec** —
flagged for a future housekeeping pass; included in the audit but no fix here, as a
rename would touch ~10+ downstream consumers across multiple owner paths.

### Fix

None. Documented as deferred.

### Tests (0)

---

## L-TB2-6 — `complete()` early-return swallows duplicate calls silently

### Problem

`tool_blocks/_streaming.py:546-547`:

```python
if self._completed:
    return
```

Silent. Duplicate `complete()` may indicate a producer bug (cf. the AUD3-AL stack
fix).

### Fix

Add debug log:

```python
if self._completed:
    _log.debug("complete() called twice on tool_call_id=%s; ignoring",
               getattr(self, "_tool_call_id", "?"))
    return
```

### Tests (1)

- `TestLowAud4::test_l_tb2_6_double_complete_logs_debug` — call `complete()` twice on a
  StreamingToolBlock; capture logs; assert one DEBUG record contains `"called twice"`.

---

## L-TB2-7 — `_compose_skill_label` silent fallthrough on missing kwarg

### Problem

`services/tools.py:283-295` — for arbitrary MCP skill tools where
`spec_for(tool_name).primary_arg` returns the default and `(args or {}).get(key)` misses,
the function falls through to return `base` with no diagnostic.

### Fix

Add a debug log before the fallthrough return:

```python
if skill is None and is_skill_tool(tool_name):
    _log.debug("_compose_skill_label: no skill kwarg in args for %s (probed %r); "
               "label will be base only", tool_name, key)
```

### Tests (1)

- `TestLowAud4::test_l_tb2_7_compose_skill_logs_missing_kwarg` — call
  `_compose_skill_label("skill", {})`; capture DEBUG logs; assert one record contains
  `"no skill kwarg"`.

---

## L-TB2-8 — `mark_plan_done` with `dur_ms=0` debug case unlogged

### Problem

`services/tools.py:1528` — the `view is None` defensive fallback calls `mark_plan_done`
with `dur_ms=0`. The plan row finalises with no duration. Concept §"Per-tier behavior
contract" expects a duration chip. No log; the orphan-complete path is invisible.

### Fix

Add a warning log:

```python
if view is None:
    _log.warning("complete_tool_call: no view for %s; recording dur=0 on plan",
                 tool_call_id)
    self.mark_plan_done(tool_call_id, is_error=is_error, dur_ms=0)
    return
```

### Tests (1)

- `TestLowAud4::test_l_tb2_8_orphan_complete_logs_warning` — call `complete_tool_call`
  with a tool_call_id that has no view; capture WARNING logs; assert one record names
  the tool_call_id and "dur=0".

---

## L-TB2-9 — `_build_streaming_lookup` swallows AttributeError silently

### Problem

`body_renderers/__init__.py:155-186` — `try/except Exception` in the probe loop
treats AttributeError on `payload.X` as "renderer doesn't accept this category". A real
bug in a renderer's `can_render` (e.g. AttributeError on `payload.output_raw`) silently
maps to "no streaming renderer for category X" → all streaming for that category falls
into PlainBodyRenderer.

### Fix

Narrow the except to genuine no-match exceptions, and log AttributeError as a probe
failure that needs attention:

```python
try:
    matched = cls.can_render(_STREAMING_EMPTY_CLS, _FakePayload())  # type: ignore[arg-type]
except AttributeError as exc:
    # L-TB2-9: renderer probe needs more than `category` — surface as build error,
    # do not silently demote to PlainBodyRenderer.
    _log.warning(
        "_build_streaming_lookup: %s.can_render for %r raised AttributeError "
        "(probe payload only sets `category`): %s",
        cls.__name__, cat, exc,
    )
    matched = False
except Exception:  # il-ex-1-exempt: non-Attribute probe failure is genuine no-match; safe to skip
    _log.debug(
        "_build_streaming_lookup: can_render probe for %s/%r raised; treated as no-match",
        cls.__name__, cat, exc_info=True,
    )
    matched = False
```

### Tests (1)

- `TestLowAud4::test_l_tb2_9_probe_attribute_error_warns` — define a fake
  `BodyRenderer` subclass whose `can_render` accesses `payload.nonexistent_field`; place
  in a copy of `_STREAMING_TIER_RENDERERS`; call `_build_streaming_lookup`; capture
  WARNING logs; assert one record names the renderer class and AttributeError.

---

## L-TB2-10 — `_action_class` paints `copy_err` chip as error-tinted

### Problem

`tool_blocks/_block.py:30-37`:

```python
def _action_class(kind: str) -> str:
    if kind.startswith("copy") and kind != "copy_err":
        return "copy"
    if kind in ("retry", "reconnect"):
        return "retry"
    if kind == "copy_err":
        return "error"
    return ""
```

`copy_err` is a copy action (concept §Hint priority, KIND-specific). Painting it
`-error` colours it red over an otherwise-DONE block — false signalling per the
redundant-signal table.

### Fix

Map `copy_err` to `"copy"` (action kind is the load-bearing semantic; the *target*
stderr is conveyed by the label text, not the colour class):

```python
def _action_class(kind: str) -> str:
    # L-TB2-10: copy_err is a copy action; colour it as copy, not error.
    # Action chip colour reflects action kind, not action target.
    if kind.startswith("copy"):
        return "copy"
    if kind in ("retry", "reconnect"):
        return "retry"
    return ""
```

### Tests (1)

- `TestLowAud4::test_l_tb2_10_copy_err_uses_copy_class` — assert
  `_action_class("copy_err") == "copy"` and `_action_class("copy") == "copy"`.

---

## Implementation order

1. **H-TB2-1** first — one-character delete; unblocks any test that touches the resolver
   on GENERATED/REMOVED/ERROR phases (currently raises AttributeError, so existing tests
   may already be papering over).
2. **M-TB2-1** — recovery-hint table alignment is a data fix with no downstream
   dependency; do it before any test that asserts hint sets.
3. **H-TB2-3** — populate `_renderer_output_raw`; classifier behaviour change has no
   collateral; needed before H-TB2-2 because the bracket-form rendering touches the same
   `_collect_hints` path that H-TB2-3 doesn't read.
4. **H-TB2-2** — microcopy wiring. Touches `_render_hints`, `_truncate_hints`, and label
   strings in `_collect_hints`. Do after H-TB2-1 (since the resolver feeds into hint
   rendering) and H-TB2-3 (classifier-driven kind hints).
5. **M-TB2-3** — SkillRenderer typing fix. Touches `pick_renderer` (a high-traffic
   chokepoint); do before any tier-mixing change (M-TB2-10).
6. **M-TB2-7** — group rollup REMOVED semantics. Behaviour change, but localized to
   `tool_group.py`.
7. **M-TB2-10** — diff-line tier fix. Requires a `DiffRenderer.render_diff_line_static`
   shim added in `body_renderers/diff.py`.
8. **M-TB2-2, M-TB2-4, M-TB2-5, M-TB2-6, M-TB2-8, M-TB2-9** — independent MED fixes in
   report order.
9. **L-TB2-1..L-TB2-10** — LOW tier in report order. L-TB2-1 is a no-op (covered by
   M-TB2-3); L-TB2-5 is deferred (no code change).

---

## Test file layout

```python
# tests/tui/test_aud4_tb_fixes.py

class TestHTb2Pending:        # H-TB2-1: 2 tests
class TestHTb2Microcopy:      # H-TB2-2: 3 tests
class TestHTb2Classifier:     # H-TB2-3: 2 tests
class TestMedAud4:            # M-TB2-1..10 (10 issues, 13 tests):
                              #   M-TB2-1: 1, M-TB2-2: 2, M-TB2-3: 1, M-TB2-4: 1,
                              #   M-TB2-5: 2, M-TB2-6: 1, M-TB2-7: 2, M-TB2-8: 1,
                              #   M-TB2-9: 1, M-TB2-10: 1
class TestLowAud4:            # L-TB2-1..10 (7 tests):
                              #   L-TB2-1: 0 (covered by M-TB2-3),
                              #   L-TB2-2: 1, L-TB2-3: 0 (doc-grade),
                              #   L-TB2-4: 1, L-TB2-5: 0 (deferred),
                              #   L-TB2-6: 1, L-TB2-7: 1, L-TB2-8: 1,
                              #   L-TB2-9: 1, L-TB2-10: 1

# Total in test file: 27
# Plus 2 invariant gates in tests/tui/test_invariants.py:
#   test_no_referenced_tool_call_state_pending (H-TB2-1 gate)
#   test_no_ellipsis_prefix_status_chips (M-TB2-4 gate)
# Invariant gates: 2
# Grand total: 29
```

All tests use `_FakeInput` / `types.SimpleNamespace` / targeted mocks. No full app
runs. Concept-clause citations are tested against the literal text where verbatim
tables are reproduced (M-TB2-1 recovery hints).

---

## Convergence implications

This spec restarts the 14-day tool-block convergence clock. The clock cannot turn green
again until:

1. All issues above are merged.
2. No new HIGH and ≤3 MED findings appear against the frozen concept on the six owner
   paths in any audit run during the 14 days following merge.
3. Targeted tests for the six owner paths remain green on every PR during that window.

Implementation owner must update
`/home/xush/.hermes/tool_block_convergence_plan.md` after merge:

- Re-open convergence record.
- Note the AUD4 closure and the new 14-day clock start commit.
- The plan stays open until 14 consecutive green days are observed.
