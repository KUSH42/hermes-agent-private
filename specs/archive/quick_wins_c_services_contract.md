# Quick Wins C — Services & Contract Polish

**Status:** IMPLEMENTED — commit 4d6565e38, branch feat/textual-migration, 2026-04-27
**Date:** 2026-04-27
**Branch base:** `feat/textual-migration`
**Addresses:** convergence-plan Step 4, batch C. Audit findings H5, M3, M15, M16, M18, L8, L10, L11, L12.
**Test file:** `tests/tui/test_quick_wins_c_services.py`
**Estimated tests:** 23

---

## Summary

Nine targeted fixes across `services/tools.py`, `services/plan_sync.py`, `services/feedback.py`, `services/error_taxonomy.py`, `tool_result_parse.py`, plus one renderer-side coupling issue (H5 in `body_renderers/diff.py`), one stall-rendering issue (M3 in `tool_blocks/_streaming.py`), and one resolver-doc issue (L8 in `tool_panel/layout_resolver.py`). All concern *contract* compliance — what services promise to subscribers and the renderer pipeline.

Three of the items (M15, L10, L11) are *verify-and-document* rather than fix-the-bug: ground-truth code reads show the current implementation already complies. The spec acknowledges this and writes the tests to *enforce the contract going forward*; if the code already complies, the test passes day one and acts as a regression guard.

The unifying theme is **"contract truthfulness"**: the audit found contracts documented as one thing while code does another. Each fix either aligns code to contract or aligns contract to code (whichever is correct), with a test as the enforcement.

This batch deliberately excludes lifecycle hygiene (H6/H7/H8/H9/M17/M19/M21/L13) — those land in Step 3B (`tools_lifecycle_hygiene.md`) which has its own concurrency-test infrastructure budget.

**Concept v3.6 freeze compliance:** No new clauses, no new contract surfaces, no axis values, no role-catalogue entries. Every change here aligns with an existing v3.6 clause (renderer-purity, motion-intensity, perception-budgets, plan-group, error-recovery). SC-7 is documentation-only — no runtime contract added.

---

## SC-1 (H5) — Renderer `build()` does not post messages

### Problem

`body_renderers/diff.py:393-400`. `DiffRenderer.build()` posts `_TG.DiffStatUpdate(add=1, del_=0)` *per +/- line* during the build path. Comment at line 392 declares this as PG-3: "post incremental DiffStatUpdate per +/- line for ToolGroup header." Concept §renderer-purity rule 5: "No motion. Renderers do not call into `services/feedback.py`. Motion is owned by the panel/header in response to view-state changes." Posting messages from `build()` is a side-effect emission from a path that should be pure.

(Note: `body_renderers/log.py:166-169` does **not** emit messages — verified; LogRenderer returns counts via tuple. SC-1 is diff-only.)

The downstream subscriber (`ToolGroup` header diff-stat chip) needs incremental deltas (PG-3 design), so we cannot collapse this to a single terminal post. The fix is to keep the emission incremental but move ownership: the *panel* iterates parsed lines and posts deltas; the renderer exposes parsed lines as data.

### Fix

Three-step:

1. **Capture lines as instance state.** Inside `DiffRenderer.build()`, after `lines = raw.splitlines()` (line 388), assign `self._diff_lines: list[str] = list(lines)` so the parsed list is available to the property after build returns. (Today `lines` is a local; there is no `self._lines`.)
2. **Add a property on `DiffRenderer`:**
   ```python
   @property
   def diff_lines(self) -> "list[str]":
       """Parsed diff lines, available after build(). Panel/owner iterates
       to emit incremental DiffStatUpdate (PG-3); renderer no longer posts
       messages (concept §renderer-purity rule 5)."""
       return list(self._diff_lines)
   ```
3. **Move emission to a new owner method.** Delete the `for line in lines: ... post_message(...)` block at `diff.py:393-400`. The new emission site is a method on `ToolPanel` (the panel that owns the renderer): introduce `ToolPanel._emit_diff_stat_for_renderer(self, renderer: DiffRenderer) -> None` which iterates `renderer.diff_lines` and posts deltas via `self.app.post_message(_TG.DiffStatUpdate(...))`. Wire its single caller from the existing place `ToolPanel` finishes building a body widget — concretely the path that currently calls `renderer.build()` (today inside `ToolPanel.replace_body_widget` and the initial body-build call). Implementer locates these two call sites by grep `\.build\(\)` inside `tool_panel/_core.py` and similar; right after each `renderer.build()` invocation, branch `if isinstance(renderer, DiffRenderer): self._emit_diff_stat_for_renderer(renderer)`.

The renderer becomes a pure data producer; the panel owns the message bus. Incremental semantics are preserved (panel posts per-line, not single terminal).

### Tests (3)

- `test_diff_renderer_build_posts_no_messages` — call `DiffRenderer(payload).build()`; assert `app.post_message` was never invoked from inside build.
- `test_diff_renderer_exposes_diff_lines_property` — after `build()`, `renderer.diff_lines` returns the parsed line list with `+`/`-` markers preserved.
- `test_panel_emits_per_line_diff_stat_updates` — exercise `ToolPanel._emit_diff_stat_for_renderer` directly with a `DiffRenderer` whose `diff_lines = ["+a", "+b", "+c", "-x", "-y"]`; assert exactly 5 `DiffStatUpdate` messages posted via `app.post_message`, totalling `add=3, del_=2` across the calls.

---

## SC-2 (M3) — Stall reduced-motion fallback glyph

### Problem

`hermes_cli/tui/tool_blocks/_streaming.py:561-571` (inside the shared 250ms tick): when `stalled = True`, the code sets `self._header._pulse_paused = True`. Under `motion = full`, the header's pulse is paused (cadence change). Under `motion = reduced` or `none`, concept §motion-intensity prescribes a static `◌` glyph signal — pausing the pulse alone is invisible if the pulse already wasn't running. `reduced_motion` is read at `_streaming.py:554` for *microcopy* but is not threaded into stall signaling.

This is the channel-bleed exception documented in concept §motion-intensity stall-honest-caveat — failing it means stall is unobservable for vestibular-sensitive users (and screen-record / SSH-jittery sessions).

The render channel for the stall glyph is the **header gutter** (where the tier-keyed glyph lives — `_header.py:285-303` inside the non-child non-child-diff `else:` branch of `_render_v4`). `_pulse_paused` lives on `PulseMixin` (`animation.py:283`); pausing it suppresses motion but does not change the rendered character. We need a static `◌` in the gutter for the reduced-motion + stalled case.

### Fix

Two-step:

1. Add a public attribute `ToolHeader._stall_glyph_active: bool = False` (default False). In `_render_v4` at `_header.py:285-303` (the `else:` branch computing `raw_glyph` from `get_tier_gutter_glyphs()`), after the existing `if self._tool_icon_error:` ERR override, add a parallel branch:
   ```python
   if self._stall_glyph_active:
       raw_glyph = "◌"
   ```
   The existing focus/dim style logic at lines 297-302 then renders `◌` with the same gutter color treatment as a normal glyph. No new style, no new constant.
2. In `_streaming.py:567-570`, where `_pulse_paused` is toggled, additionally toggle `_stall_glyph_active` only when reduced motion is active:
   ```python
   reduced = getattr(getattr(self, "app", None), "_reduced_motion", False)
   if stalled and not self._header._pulse_paused:
       self._header._pulse_paused = True
       if reduced:
           self._header._stall_glyph_active = True
   elif not stalled and self._header._pulse_paused:
       self._header._pulse_paused = False
       self._header._stall_glyph_active = False
   ```

No new constants required; `◌` is referenced inline in `_render_v4`. (Concept §motion-intensity already names the glyph; we don't need a new module-level name to satisfy the freeze.)

### Tests (2)

- `test_stall_reduced_motion_sets_stall_glyph` — block with `app._reduced_motion = True`; force `stalled = True` via the tick path; assert `header._stall_glyph_active is True` and `_render_v4()` output contains `◌`.
- `test_stall_full_motion_only_pauses_pulse` — same block with `_reduced_motion = False`; force stall; assert `header._stall_glyph_active is False` and output does not contain `◌`.

---

## SC-3 (M15) — `dur_ms` ordering: regression test on existing correct code

### Problem

`services/plan_sync.py:39-41` reads `view.dur_ms or 0` to call `mark_plan_done`. The audit raised M15 as "dur_ms set after broker fires."

Code reading at `services/tools.py:780-810` (the terminal-write path inside `complete_tool_call`'s "Step 9" — the actual terminal `_set_view_state` happens via `_terminalize_tool_view` at line 700, called from `complete_tool_call` and from forced-terminate sites at lines 618 and 927) shows the mirror is *already* in the correct order: lines 804-806 set `view.is_error = is_error; view.dur_ms = dur_ms` *before* the eventual `_set_view_state(view, terminal_state)` call that fires the broker. The comment at 798-802 explicitly documents the ordering as a fixed contract: "Mirror ... onto view BEFORE the state write so the broker reads the final values when dispatching mark_plan_done/cancelled (R3-AXIS-03)."

So **M15 is already correct in current code** in the primary terminal-write path. The risk is *regression*: a future edit that splits the mirror across the state write reintroduces the bug silently. SC-3 reduces to (a) a regression test pinning the existing ordering and (b) a static lint gate that catches re-introduction.

### Fix

Two-step:

1. **Audit pass.** AST sweep on `services/tools.py`: enumerate every call site of `_set_view_state(view, <state>)` where `<state>` is in the **terminal set** `{ToolCallState.DONE, ToolCallState.ERROR, ToolCallState.CANCELLED, ToolCallState.REMOVED}`. (REMOVED is included because `_terminalize_tool_view` at line 618 and elsewhere accepts it as `terminal_state`; PG-1 broker treats REMOVED as terminal for the view's lifecycle even though `mark_plan_done/cancelled` is not fired on REMOVED.) Non-terminal writes (`STARTED`, `STREAMING`, `COMPLETING`) are explicitly excluded by filtering on the literal state name in the AST node — implementer matches `Attribute(value=Name('ToolCallState'), attr=<one of DONE|ERROR|CANCELLED|REMOVED>)`.
   Today the primary terminal-write call site is `_terminalize_tool_view` (line 700, terminal `_set_view_state` near line 826). Confirm no other terminal-state writes exist outside that helper; if found, document each.
2. **New invariant gate IL-9** (separate from IL-7; IL-7 is about axis-bus hint-clear ordering, which is a *different* invariant). IL-9 asserts: in `services/tools.py`, for every terminal `_set_view_state(...)` call (filtered as above), any `view.dur_ms = ...` and `view.is_error = ...` assignment in the same function body must precede the call (line-number AST check). Place IL-9 next to IL-7 in `tests/tui/test_invariants.py`.

This is **a new test class IL-9**, not an extension to IL-7. The two invariants differ in scope: IL-7 = axis-bus hint clear ordering; IL-9 = view-mirror-field ordering.

### Tests (3)

- `test_il9_dur_ms_mirror_before_terminal_state_write` — AST-walk every function in `services/tools.py`; for each `_set_view_state(view, terminal_state)` call where `terminal_state` matches `ToolCallState.{DONE,ERROR,CANCELLED,REMOVED}`, assert any preceding `view.dur_ms = ...` or `view.is_error = ...` in the same function body has a line number strictly less than the call's line. Test documents the enumerated call sites by function name (today: `_terminalize_tool_view`).
- `test_il9_no_post_state_view_mirror_writes` — same AST walk, same terminal-state filter; assert there is *no* `view.dur_ms = ...` or `view.is_error = ...` after a terminal `_set_view_state(...)` in the same function body. (Lives in `tests/tui/test_invariants.py` alongside the other IL gates.)
- `test_plan_sync_reads_finalized_dur_ms` — synthetic flow: drive a view through `_terminalize_tool_view` with `dur_ms=2500`; assert `mark_plan_done` receives 2500 (not 0).

---

## SC-4 (M16) — Classifier 50ms timeout

### Problem

`services/tools.py::_stamp_kind_on_completing` (def line 1497; `classify_content(payload)` call at line 1520) calls `classify_content` synchronously with no timeout. Concept §perception-budgets: classifier ≤50ms; on overrun, treat as `kind=TEXT` (the default fallback kind — see `tool_payload.ResultKind`, which has TEXT/CODE/DIFF/SEARCH/LOG/JSON/TABLE/BINARY/EMPTY but **no UNKNOWN**) and log at warning. Today a stalled classifier blocks completion; user perceives the block as stuck for the full duration. The function already wraps in `try/except` and logs; the timeout wrap goes inside that try block.

### Fix

Wrap the `classify_content` call with a soft timeout backed by a **module-level singleton** `ThreadPoolExecutor`. Single chosen path (no per-call executor — that snippet is wrong; the singleton is the one to ship).

Implementation in `services/tools.py`:

```python
import concurrent.futures
import logging

_log = logging.getLogger(__name__)
_CLASSIFIER_TIMEOUT_S = 0.050
_CLASSIFIER_EXECUTOR = concurrent.futures.ThreadPoolExecutor(
    max_workers=2,             # >1 to avoid pile-up under burst
    thread_name_prefix="hermes-classifier",
)

def _classify_with_timeout(payload):
    from hermes_cli.tui.content_classifier import classify_content
    fut = _CLASSIFIER_EXECUTOR.submit(classify_content, payload)
    try:
        return fut.result(timeout=_CLASSIFIER_TIMEOUT_S)
    except concurrent.futures.TimeoutError:
        # Concept §perception-budgets says "cancelled" — Future.result(timeout=)
        # bounds the *wait*; the worker thread keeps running until classify
        # returns, and its result is discarded. Acceptable: classifier holds
        # no locks, output is read-only payload data.
        _log.warning("classifier exceeded 50ms budget; falling back to TEXT")
        from hermes_cli.tui.content_classifier import ClassificationResult
        from hermes_cli.tui.tool_payload import ResultKind
        return ClassificationResult(kind=ResultKind.TEXT, confidence=0.0)
```

Replace `result = classify_content(payload)` at the existing site with `result = _classify_with_timeout(payload)`. The outer `try/except Exception: logger.exception(...)` block stays — it now also catches executor-submit failures.

`max_workers=2` chosen so two simultaneous slow classifiers don't block each other; rare but possible if the user runs parallel tool calls. Larger pool unnecessary at TUI scale.

### Tests (4)

- `test_classifier_returns_within_budget` — fast classifier (`time.sleep(0.001)`); result returned correctly, no warning logged.
- `test_classifier_timeout_falls_back_to_text` — slow classifier (`time.sleep(0.2)`); result has `kind=ResultKind.TEXT` and `confidence=0.0`; warning logged.
- `test_classifier_timeout_logged_at_warning` — confirm log level is `warning`, not `error` or `info`.
- `test_classifier_executor_singleton` — module-level `_CLASSIFIER_EXECUTOR` exists; reused across two consecutive calls (id stable).

---

## SC-5 (M18) — `ToolGroupState.PARTIAL` regression test

### Problem

`hermes_cli/tui/tool_group.py:252-279::_recompute_group_state`. The audit M18 claimed PARTIAL fires while STARTED siblings are still running. Verified ground truth at `tool_group.py:262-266`:

```python
terminal = {ToolCallState.DONE, ToolCallState.ERROR, ToolCallState.CANCELLED}
if not states <= terminal:
    if any(s in (ToolCallState.STARTED, ToolCallState.STREAMING,
                 ToolCallState.COMPLETING) for s in states):
        return ToolGroupState.RUNNING
    return ToolGroupState.PENDING
```

The early-return guards the PARTIAL branch behind "all children terminal." So PARTIAL only fires after every child is in DONE/ERROR/CANCELLED. **The bug claimed by M18 is not present in current code.** PG-4 (memory entry: implemented 2026-04-26) shipped this exact guard.

`PARTIAL` is a real concept-defined state (PG-4). It is **not** removed. The spec must not propose deleting it.

SC-5 reduces to a regression test pinning the all-terminal precondition.

### Fix

No code change. Add regression tests to `_recompute_group_state` to lock in the precondition.

### Tests (3)

- `test_group_running_with_one_pending_child` — children with `view_state.state` values `[DONE, ERROR, STARTED]`; `_recompute_group_state(children)` returns `ToolGroupState.RUNNING`, not `PARTIAL`.
- `test_group_partial_when_all_terminal_mixed` — children `[DONE, ERROR, DONE]`; returns `ToolGroupState.PARTIAL`.
- `test_group_error_when_all_terminal_no_done` — children `[ERROR, CANCELLED]`; returns `ToolGroupState.ERROR`. (PG-4 rule transcribed from code: PARTIAL only when `err and done`; ERROR otherwise when `err` is True. With `err=True, done=False`, the `err and done` branch is skipped, the `if err: return ERROR` branch fires.)

---

## SC-6 (L8) — Resolver ER trim path documented

### Problem

`hermes_cli/tui/tool_panel/layout_resolver.py:103-119::_trim_tail_segments` handles drop-order trimming for the regular density path; it has no branch for ERR phase. Concept §ER-cell-rule (ER-1..ER-5) says ERR cell pin happens at the header level via the 2-chip pinned tail, not in the resolver. So the resolver's silence on ERR is *correct*. But anyone reading `_trim_tail_segments` cold cannot tell whether the missing ERR branch is a bug or a deliberate design choice.

### Fix

Add a docstring note. Confirmed signature: `_trim_tail_segments` is a **module-level function** with signature `def _trim_tail_segments(segments, budget, drop_order=None, protect_hero=False)` — no `self`, no `density` kwarg. The ER pin lives in `ToolHeader._render_v4` (`tool_blocks/_header.py:258`); verify the symbol still exists at implementation time (post-RF-1..RF-6 may have renamed). If renamed, update the docstring to reference the current symbol.

```python
def _trim_tail_segments(
    segments: "list[tuple[str, Text]]",
    budget: int,
    drop_order: "list[str] | None" = None,
    protect_hero: bool = False,
) -> "list[tuple[str, Text]]":
    """Drop tail chips by name until total cell width ≤ budget.

    Note: PHASE=ERR is *not* handled here. The ERR cell rule (concept
    §ER-cell-rule, ER-1..ER-5) is enforced at the header level
    (`tool_blocks/_header.py::_render_v4`; verify symbol at edit time)
    which bypasses this trim entirely and emits a fixed 2-chip pinned
    tail (category + ERR) plus optional remediation hint. The resolver
    only governs density-driven trimming on non-ERR phases.
    """
```

This is documentation-only. No behavior change. The point is preventing the next reader from "fixing" the missing ERR branch by adding one (which would conflict with the header-level pinning).

### Tests (1)

- `test_layout_resolver_trim_docstring_mentions_err_pinning` — meta-test: `_trim_tail_segments.__doc__` contains the tokens "ERR" and "header"; future doc-removal regression fails the test.

---

## SC-7 (L10) — Settled suppression: docstring only

### Problem

`services/feedback.py:272-278` checks `_widget._settled` at line 276, *before* the preemption lock at line 283. Audit said "non-atomic" — but this code runs on the event loop (single-threaded for asyncio). Multiple `flash()` calls cannot interleave inside one event-loop turn. So in current code, this is correct.

The risk is *future* multi-threaded use: if a worker thread ever calls `flash()` directly (against the contract that motion is event-loop-only), the check could race.

### Fix

**Documentation-only.** Concept v3.6 is frozen; adding a runtime contract surface (e.g. `assert main_thread()` in `flash()`) is a freeze violation. The previous draft proposed a runtime assert — that is **out** until v3.7 explicitly opens this contract.

Single step: add a docstring noting the event-loop-only convention (a *convention*, not a contract):
```python
def flash(self, channel, message, ...) -> FlashHandle:
    """Display a flash on `channel`. Convention: called from the event
    loop only — workers should marshal via `App.call_from_thread`. The
    settled-suppression check (line ~276) and preemption-lock sequence
    (line ~283) rely on this single-threaded convention; multi-threaded
    use is undefined behavior and would need an explicit contract bump.
    """
```

No runtime guard, no new assertion. The "no worker calls" audit is performed *as a test* (see `test_no_worker_calls_to_flash` below), not as a manual grep — that gives us a permanent regression artifact instead of a one-time scan.

### Tests (2)

- `test_flash_documented_as_event_loop_only` — normalize whitespace via `" ".join(flash.__doc__.split())` then assert the substring "event loop only" (case-insensitive) is present. Pin the convention in the docstring.
- `test_no_worker_calls_to_flash` — meta: AST-walk every `@work(thread=True)` decorated function across `hermes_cli/tui/`; assert none contain a direct `feedback.flash(...)` or `_feedback.flash(...)` call.

---

## SC-8 (L11) — Feedback equal-priority `key=` replacement (verify)

### Problem

`services/feedback.py:283-302`. Audit claimed equal-priority replace doesn't honor `key=`. Code reading at line 287 shows `if key is not None and existing.key == key: cancel(existing); replace`. So key match always wins, regardless of priority. The audit appears wrong — but a regression test locks in the current correct behavior.

### Fix

Verify-and-test only. No code change. The test below pins the contract.

### Tests (2)

- `test_equal_priority_key_match_replaces` — same-key + same-priority pair; second flash replaces first; the channel's active message is "second."
- `test_distinct_keys_dont_replace_at_equal_priority` — different keys + same priority; second flash goes through the equal-priority replace path at line 292-294 (`elif priority == existing.priority: self._stop_flash_internal(channel, existing)` — the second flash stops the first by virtue of equal priority, not by key match). Asserts the active message after the second call is the second one.

If either test fails, the audit was right and code needs a fix — the spec implementer pauses, files a follow-up, and lands the test as `xfail` only after explicit user sign-off. (No silent `xfail`.)

---

## SC-9 (L12) — Error taxonomy adds ENOTDIR + EINVAL

### Problem

`services/error_taxonomy.py::_STDERR_RULES` covers ENOENT / EACCES / ENETUNREACH / TIMEOUT. Missing common file-op errors: `ENOTDIR` (not a directory) and `EINVAL` (invalid argument). These fall through to `RUNTIME` or `UNKNOWN`, losing actionable category info; concept §error-recovery: recovery hints branch on category, so coarser categorization weakens hint targeting.

### Fix

Extend the enum and the rule table. Critically: existing enum values use **mixed case** (some uppercase like `ENOENT`, some lowercase like `signal`/`runtime`/`error`). Do not re-spell existing values — that would silently break CSS class names, chip labels, and `_RECOVERY_BY_CATEGORY` lookups keyed by the string value.

In `services/error_taxonomy.py:8-16`, add only two new members:

```python
class ErrorCategory(str, Enum):
    ENOENT      = "ENOENT"
    EACCES      = "EACCES"
    ENOTDIR     = "ENOTDIR"      # NEW — keep value-form aligned with sibling uppercase errnos
    EINVAL      = "EINVAL"       # NEW
    ENETUNREACH = "ENETUNREACH"
    SIGNAL      = "signal"       # unchanged
    USAGE       = "usage"        # unchanged
    RUNTIME     = "runtime"      # unchanged
    TIMEOUT     = "timeout"      # unchanged
    UNKNOWN     = "error"        # unchanged
```

Add to `_STDERR_RULES` (case-insensitive matches):

```python
(re.compile(r"not a directory",     re.I), ErrorCategory.ENOTDIR),
(re.compile(r"invalid argument",    re.I), ErrorCategory.EINVAL),
(re.compile(r"unrecognized option", re.I), ErrorCategory.EINVAL),
```

Update `_RECOVERY_BY_CATEGORY` in **`hermes_cli/tui/tool_result_parse.py:118-142`** (the table is populated lazily at line 124; the dict literal opens at line 127 and closes at line 136 — add `ErrorCategory.ENOTDIR:` and `ErrorCategory.EINVAL:` entries inside that literal block). Both new categories inherit the `edit_args + retry` recovery set — they are user-fixable via `[e]dit-args`.

(Note: the previous draft incorrectly cited `tool_panel/tool_result_parse.py`. Correct path is `hermes_cli/tui/tool_result_parse.py` — module is at the package root, not under `tool_panel/`.)

### Tests (2)

- `test_taxonomy_classifies_enotdir` — `classify_error("not a directory: /tmp/foo", 1)` returns `ErrorCategory.ENOTDIR`.
- `test_taxonomy_classifies_einval` — `classify_error("invalid argument", 22)` returns `ErrorCategory.EINVAL`; `classify_error("unrecognized option --bogus", 2)` also returns `EINVAL`.

---

## Implementation order

1. **SC-9 first** — taxonomy growth is mechanical; sets up the recovery-hint coupling cleanly. Touches `error_taxonomy.py` + `tool_result_parse.py`.
2. **SC-5** — pure regression test on shipped PG-4 code; lands cleanly.
3. **SC-1** — renderer-purity fix; touches `diff.py` (delete emission, add property) + the panel's diff-classify completion handler (add per-line emission). Medium risk because the panel's diff-classify path may need a small new hook for emission.
4. **SC-3** — IL-9 invariant gate + regression test on `_terminalize` path. The AST audit may surface zero violations (current code is correct); document each call site by name in the test.
5. **SC-4** — classifier timeout. Singleton executor, module-level lifetime. Minor risk if executor lifecycle (shutdown on app exit) is mismanaged — concept allows the worker to outlive a single classify; full lifecycle tear-down is out of scope.
6. **SC-2** — stall reduced-motion fallback. Touches `_streaming.py` (toggle) + `_header.py::_render_v4` (render `◌`). Self-contained.
7. **SC-6, SC-7, SC-8** — verify-and-document; lowest risk; bundle in last commit.

---

## Test file layout

```python
# tests/tui/test_quick_wins_c_services.py

class TestSC1RendererPurityNoMessages: ... # 3
class TestSC2StallReducedMotion: ...       # 2
class TestSC3DurMsOrdering: ...            # 3
class TestSC4ClassifierTimeout: ...        # 4
class TestSC5GroupStatePartial: ...        # 3
class TestSC6ResolverErrDoc: ...           # 1
class TestSC7FeedbackThreadSafety: ...     # 2
class TestSC8FeedbackKeyReplace: ...       # 2
class TestSC9TaxonomyExtension: ...        # 2
# Subtotal across SC sections: 22
```

Plus one cross-section meta test placed alongside IL-9 in `tests/tui/test_invariants.py`:

- `test_il9_no_post_state_view_mirror_writes` — counted in SC-3 above (that section's 3 tests already include the meta).

**Total in test_quick_wins_c_services.py: 22 tests. Plus 1 IL-9 gate test in test_invariants.py = 23 total.** Header reflects 23.

Tests use `FeedbackService` direct instantiation, AST walks on services/tools.py source, synthetic classifier callables (monkeypatched `classify_content`), and direct calls to module-level helpers like `_recompute_group_state` and `classify_error`. No DOM mount required for any test in this batch except SC-2 (which needs a real `ToolHeader` instance to verify `_render_v4` output). Target run-time: <2 seconds total.

---

## Out of scope

- **Lifecycle hygiene** (gen-index FIFO/LIFO, adoption cleanup, lock coverage on `_tool_views_by_id` reads, COMPLETING ordering). Step 3B `tools_lifecycle_hygiene.md`.
- **`ToolGroupState.PARTIAL` semantics changes.** PARTIAL is a shipped PG-4 state and stays. SC-5 only adds regression tests; it does not deprecate or rename anything.
- **New error categories beyond ENOTDIR/EINVAL.** Concept-frozen — broader taxonomy expansion is a v3.7-class change.
- **Classifier 50ms timeout via signal/asyncio cancellation.** ThreadPoolExecutor singleton is the simplest portable path; signal/SIGALRM is Unix-only and doesn't compose with asyncio. Alternative is its own spec.
- **Renderer purity beyond `build()`.** Other renderer methods (`render`, `build_widget`) are covered by IL-6 already. Log/code/json/table renderers verified non-emitting at audit time.
- **Runtime thread-safety guards on `feedback.flash()`.** Adding a runtime assert is a contract surface, blocked by the v3.6 freeze. SC-7 is docstring-only; runtime enforcement awaits v3.7.
- **Feedback equal-priority code change.** SC-8 is verify-and-test only. If either test fails (i.e. audit is right after all), implementer files a follow-up rather than expanding scope here.

---

## Acceptance

This spec is IMPLEMENTED when:

1. `tests/tui/test_quick_wins_c_services.py` exists with 22 tests passing.
2. `tests/tui/test_invariants.py` includes IL-9 with 1 new test passing.
3. IL gates (IL-1..IL-9) + AB sweep + QW-A + QW-B tests remain green on the targeted-test list (per project CLAUDE.md).
4. Audit findings H5, M3, M15, M16, M18, L8, L10, L11, L12 are closed; the test classes above are the regression tests. M15/L10/L11 close as "verify-and-document" with no code change beyond docstrings/tests.
5. Spec header → `Status: IMPLEMENTED` with merge commit reference.
6. Memory entry under "Quick Wins C — Services & Contract" with file pointer + commit + per-SC test count + M15/L10/L11 verify-and-document outcomes (audit findings ground-truthed as already-correct).
7. tui-development skill changelog: classifier 50ms timeout + singleton executor pattern, stall reduced-motion `◌` glyph in header, taxonomy ENOTDIR/EINVAL, IL-9 view-mirror-ordering invariant, renderer-purity diff_lines property pattern, feedback event-loop-only docstring convention.
