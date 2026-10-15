# Tool blocks — AUD3-TB Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** H-TB-1..6, M-TB-1..12, L-TB-1..10 (see `aud3_tool_blocks.md`)
**Test file:** `tests/tui/test_aud3_tb_fixes.py`
**Estimated tests:** ~37 in test file + 2 invariant gates in test_invariants.py

**Concept doc note:** all clauses cited are v3.8 (freeze lifted 2026-05-11); this spec
proposes NO new clauses, NO version bump. All fixes implement or correct clauses already
present in the concept doc.

---

## Summary

Close 28 issues found by AUD3 in the tool-block subsystem: fix the broken per-tool retry
path (H-TB-1), remove the useless `set_axis` "validation" in retry_count increment
(H-TB-2), prune three unbounded per-turn caches (H-TB-3), bring hint microcopy into the
bracket-key + 14-char-cap contract (H-TB-4), fix the case-sensitive skill registry
mismatch (H-TB-5), remove the never-emitted PENDING enum value (H-TB-6), plus 22 MED/LOW
fixes.

---

## H-TB-1 — `action_retry` re-submits whole turn

### Problem

`hermes_cli/tui/tool_panel/_actions.py:375-393` — `action_retry` calls
`self.app._svc_commands.initiate_retry()` (`services/commands.py:933`) which replays the
entire last user turn through `HermesInput.action_submit`. It does not:

1. preempt the specific failed view (`_terminalize_tool_view(..., CANCELLED)` is never called);
2. create a new view with the same `tool_call_id` (violating "same id" contract from concept
   §"Block-level key contract" line 629);
3. set `retry_of: prior_view_state_ref` (the field does not exist on `ToolCallViewState`).

Result: `r` on a single block fires new LLM-generated tool calls instead of reissuing the
one failed call, and history-by-id cannot relate the retry to its predecessor.

### Fix

In `hermes_cli/tui/tool_panel/_actions.py:375`:

1. Add `retry_of: ToolCallViewState | None = None` field to `ToolCallViewState`
   (`services/tools.py`, near `retry_count` at line 171).
2. Add `ToolRenderingService.retry_tool_call(tool_call_id: str) -> None`
   (`services/tools.py`) that: (a) calls `_terminalize_tool_view(prior, CANCELLED)` to
   preempt the current view; (b) re-invokes the tool runtime with the original args; (c)
   sets `retry_of` on the new view pointing to the just-archived prior view.
3. Replace the `initiate_retry()` call in `action_retry` with
   `self.app._svc_tools.retry_tool_call(tool_call_id)`.
4. Keep `initiate_retry` on `CommandsService` for the session-level "redo turn" path
   (bound to a different key, not `r` on a block).

**Behavior table:**

| Scenario | Before | After |
|---|---|---|
| `r` on ERR block | Entire turn re-submitted | Only the failed tool call reissued |
| Prior view state | Not preempted, stays in `live_by_id` | Preempted (CANCELLED), moved to `history_by_id` |
| `retry_count` | Incremented on dead prior view | Incremented on new view |
| `retry_of` | Field does not exist | New view has `retry_of = prior_view` |

### Tests (4)

- `TestHTbRetry::test_action_retry_preempts_prior_view_with_same_id` — call
  `action_retry` on an ERR view; assert `live_by_id[tid]` is a new object; assert
  `history_by_id[tid]` contains the prior view with state CANCELLED.
- `TestHTbRetry::test_action_retry_sets_retry_of_link` — after retry, assert
  `new_view.retry_of is prior_view`.
- `TestHTbRetry::test_action_retry_args_equal_original_args` — assert new view is invoked
  with the same args dict as the original ERR view.
- `TestHTbRetry::test_action_retry_increments_retry_count_on_new_view` — assert
  `new_view.retry_count == 1` and `prior_view.retry_count == 0`.

---

## H-TB-2 — `retry_count` set_axis validation is a no-op

### Problem

`hermes_cli/tui/tool_panel/_actions.py:383-388` — the intent comment reads
`set_axis(_view, "state", _view.state)  # no-op to validate view still live`, but
`set_axis` (`services/tools.py:224`) returns immediately when `old == value` (before any
watcher fires), so it performs zero validation. `_view.retry_count += 1` then runs
unconditionally on dead/preempted views, violating concept §"Block-level key contract"
line 629: *"preemption-CANCELs do not increment"*.

### Fix

In `hermes_cli/tui/tool_panel/_actions.py:383-388`, replace the try/except block:

```python
# Before
try:
    from hermes_cli.tui.services.tools import set_axis
    set_axis(_view, "state", _view.state)  # no-op to validate view still live
    _view.retry_count += 1
except Exception:  # il-ex-1-exempt: retry_count increment is best-effort; intentional_fire_and_forget
    pass
```

With:

```python
# Only increment on a live ERROR view — REMOVED/CANCELLED/DONE views must not increment
# (concept §"Block-level key contract" line 629: preemption-CANCELs do not increment).
if _view.state == ToolCallState.ERROR:
    try:
        _view.retry_count += 1
    except Exception:  # il-ex-1-exempt: retry_count write on view struct; intentional_fire_and_forget
        _log.warning("action_retry: retry_count increment failed", exc_info=True)
```

Add `from hermes_cli.tui.services.tools import ToolCallState` at the top of the function
body (it is already imported lazily elsewhere in `_actions.py`).
(Note: after H-TB-1 is implemented, the increment moves into `retry_tool_call` on the new
view; this fix is the standalone guard for the interim state.)

### Tests (2)

- `TestHTbRetry::test_dead_view_retry_does_not_increment` — construct a view with
  `state=REMOVED`; call `action_retry`; assert `retry_count == 0`.
- `TestHTbRetry::test_live_error_view_retry_increments` — construct a view with
  `state=ERROR`; call `action_retry`; assert `retry_count == 1`.

---

## H-TB-3 — unbounded per-turn caches

### Problem

`hermes_cli/tui/services/tools.py:379` — three dicts are never pruned in
`lc_clear_turn_state` (`tools.py:1641-1653`):

1. `_tool_views_history_by_id` (line 379) — per-id list bounded to 10 entries but the
   dict itself grows with every unique `tool_call_id` ever seen (O(N_calls) leak across
   session).
2. `_tool_views_by_gen_index` (line 376) — GENERATED views whose tool never starts (model
   error, turn cancel) linger indefinitely.
3. `_pending_gen_by_name` (line 378) — same; stale gen_index entries remain in name deques.

`lc_clear_turn_state` already prunes `_subagent_panels` and
`_nested_child_panels_by_tool_call_id` to live ids (lines 1649-1653) — these three dicts
were missed.

### Fix

In `hermes_cli/tui/services/tools.py:lc_clear_turn_state` (line 1641), after the
existing prune block, add:

1. **History cap:** enforce a session-level `_HISTORY_MAX_IDS = 256` cap on
   `_tool_views_history_by_id` using LRU eviction: after each append (or in
   `lc_clear_turn_state`), if `len(_tool_views_history_by_id) > 256`, evict the
   oldest insertion-order key. Do NOT prune entries just because they are absent from
   `_tool_views_by_id` — history exists specifically for completed/preempted calls.
2. **GENERATED leak:** in `lc_clear_turn_state`, drop entries from
   `_tool_views_by_gen_index` whose view is still in `ToolCallState.GENERATED` state —
   these are abandoned generations where `start_tool_call` was never called. Views that
   progressed to STARTED or beyond were moved from `_tool_views_by_gen_index` to
   `_tool_views_by_id` during `start_tool_call` and are not affected.
3. **Name-deque sync:** after (2), rebuild `_pending_gen_by_name` to drop any
   gen_index no longer present in `_tool_views_by_gen_index`.

### Tests (3)

- `TestHTbCachePrune::test_history_by_id_pruned_across_turns` — run 300 fake turns each
  with a unique `tool_call_id`; call `lc_clear_turn_state` after each; assert
  `len(svc._tool_views_history_by_id) <= 256`.
- `TestHTbCachePrune::test_mid_turn_live_entries_not_pruned` — open a generation and call
  `start_tool_call` (live view) in turn N; call `lc_clear_turn_state` for turn N-1;
  assert the live view is NOT removed.
- `TestHTbCachePrune::test_stale_gen_index_pruned_on_turn_end` — open a generation
  without calling `start_tool_call`; trigger `lc_clear_turn_state`; assert both
  `_tool_views_by_gen_index` and `_pending_gen_by_name` are empty.

---

## H-TB-4 — Hint microcopy violates contract

### Problem

`hermes_cli/tui/tool_panel/_actions.py:685-733` (`_truncate_hints`, `_render_hints`) and
`:785-850` (`_collect_hints`) produce hint tuples like `("Enter", "follow")`,
`("D", "density-cycle")`, `("shift+d", "density-back")`. The rendered output omits
bracket-key form and exceeds the length cap:

- `Enter follow` → 12 chars, no brackets (concept rule 1 violated).
- `D density-cycle` → 15 chars (concept rule 3 violated: ≤14 required).
- `shift+d density-back` → 20 chars (rule 3 violated).

Concept §"Microcopy contract" line 917: bracket-key form `[c]opy`, ≤14 chars per hint.
Note: `services/chip_format.py::format_chip` (used by the footer chip renderer) does NOT
produce bracket form — it produces `"c copy"`. The hint-bar needs its own formatter.

### Fix

1. Add `_format_hint(key: str, label: str) -> str` to
   `hermes_cli/tui/tool_panel/_actions.py` (near `_collect_hints`):
   ```python
   def _format_hint(key: str, label: str) -> str:
       """Return bracket-key form, capped at 14 chars: [key]label."""
       return f"[{key}]{label}"[:14]
   ```
2. Replace all 6 call sites in `_collect_hints` / `_build_hint_text` that produce raw
   `(key, label)` tuples for the hint-bar with `_format_hint(key, label)` output. Shorten
   labels to fit the 14-char cap:
   - `"density-cycle"` → `"density↓"` (9 chars total with `[D]`).
   - `"density-back"` → `"density↑"` (10 chars with `[shift+d]`).
   - `"follow"` with key `"Enter"` → `"[Enter]follow"` = 13 chars (OK).
3. Add invariant gate `tests/tui/test_invariants.py::test_hint_microcopy_contract` that
   imports `_collect_hints`, exercises all branches, and asserts every returned string
   matches `r'^\[.+\][a-z↑↓\-]{1,}$'` and `len(s) <= 14`.

### Tests (3)

- `TestHTbMicrocopy::test_hint_format_bracket_key` — assert `_format_hint("c", "copy")`
  returns `"[c]copy"`.
- `TestHTbMicrocopy::test_hint_length_cap` — assert `_format_hint("shift+d", "density-back")`
  returns a string of length ≤ 14.
- `TestHTbMicrocopy::test_old_unbracketed_strings_absent` — call `_collect_hints` with an
  ERR view; assert no returned string matches `r'^[A-Za-z]+ [a-z]'` (the old `"Enter follow"`
  pattern).

---

## H-TB-5 — `is_skill_tool("skill")` returns False

### Problem

`hermes_cli/tui/tool_category.py:462-474` — the function checks `name == "Skill"`
(capital S, line 471). For `name = "skill"` (lowercase, the canonical registry entry at
line 557), both branches fail: `"skill" != "Skill"` and the MCP branch also fails because
`tok == name.lower()` makes the `tok != name.lower()` guard false. So
`_compose_skill_label("skill", args)` returns `None` (`services/tools.py:288-295`), and
the panel label never includes the `· <skill_name>` suffix the SkillRenderer expects.

### Fix

In `hermes_cli/tui/tool_category.py:471`, change the exact-match branch only:

```python
# Before
if name == "Skill":
    return True
```

```python
# After
if name.lower() == "skill":
    return True
```

The MCP variant branch (`tok != name.lower() and "skill" in tok`) is unaffected and
remains correct. Verify the 3 call sites (`_compose_skill_label`, `spec_for` Step 0,
`services/tools.py:288`) all want case-insensitive match — they do (all want "is this the
built-in Skill tool or an MCP skill variant").

### Tests (2)

- `TestHTbSkillCasing::test_is_skill_tool_case_variants` — assert `is_skill_tool("skill")`,
  `is_skill_tool("Skill")`, `is_skill_tool("SKILL")` all return `True`; assert
  `is_skill_tool("skil")`, `is_skill_tool("skills")`, `is_skill_tool("")` all return
  `False`.
- `TestHTbSkillCasing::test_compose_skill_label_lowercase_name` — assert
  `_compose_skill_label("skill", {"name": "my-skill"})` returns a non-None string
  containing `"my-skill"`.

---

## H-TB-6 — `PENDING` never emitted — remove dead enum value

### Problem

`hermes_cli/tui/services/tools.py:92-103` — `ToolCallState.PENDING` is declared but
never written anywhere in the service body. `open_tool_generation` (line 1283) immediately
creates a view in `GENERATED` state (line 1300). Downstream handlers in three files all
handle PENDING but the value never arrives:

- `services/plan_sync.py:57` — `case ToolCallState.PENDING: pass`
- `tool_group.py:194,200` — PENDING literal in group rollup logic
- `tool_blocks/_streaming.py` — `set_block_state(PENDING)` branch

Concept §"Cube reachability" line 517 documents PENDING as "alloc-only, no widget
mounted, no axis-bus events except the initial PENDING write." Implementing that contract
(option a) requires `ResponseFlowEngine` cooperation before any widget is mounted — a
larger change with no current call site. The safe fix is option b: remove the dead value
until a real use case surfaces.

### Fix

1. Delete `PENDING = "pending"` from `ToolCallState` enum
   (`services/tools.py:94`).
2. Remove the `case ToolCallState.PENDING: pass` branch in
   `services/plan_sync.py:57`.
3. Remove the `PENDING` literal references in `tool_group.py:194,200`.
4. Remove the `set_block_state(PENDING)` branch in
   `tool_blocks/_streaming.py` (grep for `PENDING` in that file).
5. Add invariant gate `tests/tui/test_invariants.py::test_no_unused_tool_call_state_values`
   — for each `ToolCallState` member, assert it is assigned somewhere in the service via
   AST walk (prevents re-introduction of dead values).

**Note:** if H-TB-1 introduces PENDING as an alloc-only pre-mount state in
`retry_tool_call`, that implementation must restore the enum value with a real write site
in the same commit. The implementation order below ensures H-TB-6 (removal) is done
before H-TB-1 (retry) so the retry implementation explicitly re-adds PENDING if and only
if the per-tool retry path genuinely needs it.

### Tests (3)

- `TestHTbPending::test_pending_not_in_tool_call_state` — assert
  `"PENDING"` (or `"pending"`) is not in `{m.value for m in ToolCallState}` after the
  removal.
- `TestHTbPending::test_plan_sync_broker_handles_all_states` — construct a
  `PlanSyncBroker` stub; send each remaining `ToolCallState` value; assert no `MatchError`
  is raised (i.e. `assert_exhaustive` covers all values).
- `TestHTbPending::test_tool_group_recompute_handles_all_states` — send each remaining
  `ToolCallState` to `_recompute_group_state`; assert no exception.

---

## MED-tier fixes (M-TB-1..12)

### M-TB-1 — `Binding("a", "edit_args", ...)` contradicts concept hint `[e]dit-args`

**Problem:** `hermes_cli/tui/tool_panel/_core.py:204` — `Binding("a", "edit_args", ...)`;
`e` is already bound to `copy_err` (`_core.py:193`). Concept §"Error category taxonomy"
(concept.md line 888) shows `[e]dit-args` — a bug-fix edit to an existing clause (allowed
post-freeze). The `e`/`a` clash was the original reason `a` was used; the concept doc is
wrong, not the code.

**Fix:** Update concept.md lines 888-898 (error category recovery-hint table) to show
`[a]edit-args` everywhere it currently reads `[e]dit-args`. Also update `_footer.py:91`
SHELL hint table if it references `[e]` for edit-args.

**Test:** `TestMedTb::test_m_tb1_edit_args_hint_uses_a_key` — assert `_collect_hints` on
an ERR view returns a hint with key `"a"` (not `"e"`) for the edit-args action.

---

### M-TB-2 — `set_axis` watcher loop has no per-watcher eviction on failure

**Problem:** `hermes_cli/tui/services/tools.py:234-238` — a misbehaving watcher is
re-called on every transition; its exception is logged but the watcher stays in
`view._watchers`, generating noise and potentially desynchronising subscribers.

**Fix:** Maintain a `_failed_watchers: set` on the view; after first failure log a WARNING
and remove the offending watcher from `view._watchers` so it does not fire again.

**Test:** `TestMedTb::test_m_tb2_failing_watcher_removed_after_first_exception` — register
a watcher that raises `ValueError`; fire `set_axis` twice; assert the watcher is called
exactly once (not twice) and is absent from `_watchers` after the second fire.

---

### M-TB-3 — `_set_view_state` holds `_state_lock` while firing broker

**Problem:** `hermes_cli/tui/services/tools.py:413-433` — `self._plan_broker.on_view_state`
is called inside `with self._state_lock`. The broker calls `mark_plan_*` methods that
mutate Textual reactives; a future watcher that re-enters the service would deadlock
silently. Module comment at line 384 says "holders of MUST NOT call back into
`_set_view_state`. The lock is NOT reentrant" — but there is no enforcement.

**Fix:** In `_set_view_state` (`tools.py:414`), hold `_state_lock` only around
`set_axis(view, "state", new)` and the local `old = view.state` read. Release the lock
before calling `self._plan_broker.on_view_state(view, old, new)`. The broker is
event-loop-only; serial execution is guaranteed by Textual's loop without the lock.

**Test:** `TestMedTb::test_m_tb3_broker_called_outside_lock` — subclass broker; assert
that inside `on_view_state` a second `set_axis` call (via recursion guard) does not
deadlock but is rejected by the TBM-4 recursion guard.

---

### M-TB-4 — Header chip-count cap unimplemented

**Problem:** `hermes_cli/tui/tool_panel/layout_resolver.py:34-62` — `THRESHOLDS` has no
per-tier chip-count caps. Concept §"Header scan budget" (concept.md line 1146): HERO ≤7
chips, DEFAULT ≤5, COMPACT ≤3, TRACE ≤2; drop-order fires on chip-count overflow even at
low width pressure.

**Fix:** Add to `THRESHOLDS` in `layout_resolver.py`:
`HERO_MAX_CHIPS=7, DEFAULT_MAX_CHIPS=5, COMPACT_MAX_CHIPS=3, TRACE_MAX_CHIPS=2`.
In `trim_tail_for_tier` (`layout_resolver.py:179`), after the width-pressure trim,
if `len(remaining_segments) > THRESHOLDS[f"{tier}_MAX_CHIPS"]`, invoke drop-order one
more time to reduce to the cap.

**Test:** `TestMedTb::test_m_tb4_hero_chip_count_cap` — construct a HERO block with 9
chips at a wide terminal width (no width pressure); assert
`trim_tail_for_tier(..., DensityTier.HERO)` returns ≤7 segments.

---

### M-TB-5 — `PlanSyncBroker.on_view_state` silent drop when `tool_call_id is None`

**Problem:** `hermes_cli/tui/services/plan_sync.py:41-43` — the gate `if not tid: return`
silently drops all state transitions on views with no `tool_call_id`. Correct for
GENERATED/REMOVED (no plan row); incorrect for STARTED/STREAMING where the adoption path
sets `tool_call_id` before calling `_set_view_state`. If the adoption order is wrong (a
future bug), the broker silently drops STARTED with no log.

**Fix:** In `plan_sync.py:41-43`, split the gate:
```python
SILENT_STATES = {ToolCallState.GENERATED, ToolCallState.REMOVED}
if not tid:
    if new not in SILENT_STATES:
        _log.warning("PlanSyncBroker: tool_call_id is None for state=%s view=%s", new, view)
    return
```

**Test:** `TestMedTb::test_m_tb5_broker_warns_on_none_id_for_started` — construct a view
with `state=STARTED` and `tool_call_id=None`; call `broker.on_view_state`; assert a
WARNING was logged.

---

### M-TB-6 — `_pop_pending_gen_for` does not drain stale name-queue entries

**Problem:** `hermes_cli/tui/services/tools.py:1250-1281` — the dict-walk fallback
(lines 1277-1280) deletes stale gen_index from `_tool_views_by_gen_index` but does NOT
remove it from `_pending_gen_by_name[tool_name]`. Subsequent pops encounter `None` views
and silently skip until the deque drains naturally.

**Fix:** In `tools.py:1279`, after the dict-walk success branch, also remove the matched
gen_index from `_pending_gen_by_name[view.tool_name]`:
```python
try:
    self._pending_gen_by_name[view.tool_name].remove(gi)
except (KeyError, ValueError):
    pass
```

**Test:** `TestMedTb::test_m_tb6_stale_name_queue_drained` — add a view directly to
`_tool_views_by_gen_index` (bypassing `open_tool_generation`); call
`_pop_pending_gen_for`; assert `_pending_gen_by_name` does not contain the popped
gen_index.

---

### M-TB-7 — Race-loser flash duplicated across callers instead of centralised in `_terminalize_tool_view`

**Problem:** `hermes_cli/tui/services/tools.py:1371-1395` (`start_tool_call` preemption
path) — the FC-2 race-loser flash is hand-rolled inside `start_tool_call` and gated on
`terminal_state == REMOVED`. `_terminalize_tool_view` (`tools.py:1584`) is the choke-point
for all terminalizations but does not fire the flash. Single-source-of-truth requirement
from concept §"Feedback contract" line 871.

**Fix:** Move the flash call from `start_tool_call` into `_terminalize_tool_view`, gated
on `terminal_state == ToolCallState.REMOVED`. Delete the special-case flash block from
`start_tool_call` (lines 1376-1385).

**Test:** `TestMedTb::test_m_tb7_terminalize_removed_fires_flash` — call
`_terminalize_tool_view(..., terminal_state=REMOVED, ...)`; assert `feedback.flash`
was called with tone `"err-enter"` exactly once.

---

### M-TB-8 — `_tool_views_by_gen_index` and `_pending_gen_by_name` not pruned on turn end

Covered by H-TB-3. No additional fix needed. M-TB-8 is removed from the MED list to
avoid duplicate instructions.

---

### M-TB-9 — `_compose_skill_label` uses an `or`-chain instead of `spec_for.primary_arg`

**Problem:** `hermes_cli/tui/services/tools.py:283-295` —
`args.get("skill") or args.get("name")` mixes argument key names. The canonical authority
for which kwarg holds the skill name is `ToolSpec.primary_arg` returned by `spec_for`.

**Fix:** In `_compose_skill_label` (`tools.py:283`), replace the `or` chain with
`spec_for(tool_name).primary_arg` to look up the canonical kwarg name:
```python
key = spec_for(tool_name).primary_arg or "name"
skill = (args or {}).get(key)
```

**Test:** `TestMedTb::test_m_tb9_skill_label_uses_primary_arg` — assert
`_compose_skill_label("skill", {"name": "foo"})` returns a string containing `"foo"`;
assert `_compose_skill_label("Skill", {"skill": "bar"})` returns a string containing
`"bar"` (requires H-TB-5 fix to be in place so `"Skill"` is also matched).

---

### M-TB-10 — `KIND_HIGH_CONFIDENCE` is undocumented in concept

**Problem:** `hermes_cli/tui/body_renderers/__init__.py:293` reads
`_CONF["KIND_HIGH_CONFIDENCE"]`; `content_classifier.py:32` declares it at 0.8. Concept
§"KIND - Confidence threshold" names only `KIND_MIN_CONFIDENCE` and the disclosure band;
`KIND_HIGH_CONFIDENCE` is used by the SHELL/TEXT shortcut path in `pick_renderer` but is
unnamed in the concept doc. A post-freeze bug-fix clarification to an existing clause is
allowed.

**Fix:** Add one sentence to concept.md §"KIND - Confidence threshold" (near line 549)
documenting `KIND_HIGH_CONFIDENCE = 0.8` and its role as the SHELL/TEXT shortcut gate.
Regression-pin the value:

**Test:** `TestMedTb::test_m_tb10_kind_high_confidence_value` — assert
`content_classifier.THRESHOLDS["KIND_HIGH_CONFIDENCE"] == 0.8`.

---

### M-TB-11 — `_collect_hints` ignores `error_category` — recovery hints not gated per taxonomy

**Problem:** `hermes_cli/tui/tool_panel/_actions.py:785-850` — `_collect_hints` always
emits `("r", "retry")` and `("a", "edit-args")` for any ERR view regardless of
`view.error_category`. Concept §"Error category taxonomy" (concept.md lines 886-898)
specifies per-category allowed sets (e.g. `EACCES` → no retry, `ENETUNREACH` → no
edit-args). `tool_result_parse.py:124` (`_allowed_recovery`) has this logic for injection
at parse time but `_collect_hints` never consults it for the focus-hint row.

**Fix:** In `_collect_hints` (`_actions.py:803-807`), after resolving `_view`:
```python
from hermes_cli.tui.tool_result_parse import _allowed_recovery
_view = getattr(self, "_view_state", None)
_category = getattr(_view, "error_category", None) if _view else None
_allowed = _allowed_recovery(_category)
if "retry" in _allowed:
    primary.append(("r", "retry"))
if "edit_args" in _allowed:
    contextual.append(("a", "edit-args"))
```
Replace the unconditional `primary.append(("r", "retry"))` block at line 804-805.

**Test:** `TestMedTb::test_m_tb11_eacces_suppresses_retry_hint` — construct an ERR view
with `error_category=ErrorCategory.EACCES`; call `_collect_hints`; assert `("r", "retry")`
is not in the returned primary list.

---

### M-TB-12 — `ToolHeader.set_stall_level` clear fires on unrelated pulse pause

**Problem:** `hermes_cli/tui/tool_blocks/_streaming.py:794-800` — the `elif
motion_state == MotionState.ACTIVE and self._header._pulse_paused:` branch calls
`set_stall_level(None)` whenever the header is paused by any source. Since
`_header._pulse_paused` is a public attribute, an external pause (none today) would
incorrectly clear the stall level.

**Fix:** Add `_block_owns_stall_pause: bool = False` instance flag on the streaming block.
Set it to `True` when the block sets `_header._pulse_paused = True` for stall purposes;
clear it in the `elif` branch. Gate the `set_stall_level(None)` call on
`self._block_owns_stall_pause`.

**Test:** `TestMedTb::test_m_tb12_external_pulse_pause_does_not_clear_stall_level` —
set `header._pulse_paused = True` without using the streaming block's path; trigger
`ACTIVE` motion state; assert `header.set_stall_level` is not called.

---

## LOW-tier fixes (L-TB-1..10)

### L-TB-1 — ~~`_remove_adopted_timer` missing il-timer-exempt comment~~ (ALREADY FIXED)

**Status:** `hermes_cli/tui/tool_blocks/_streaming.py:1053` already has
`# il-timer-exempt: stored in handle; _remove_adopted has is_mounted guard`.
This issue was closed before AUD3. Drop L-TB-1 from the implementation scope.

No test required.

---

### L-TB-2 — `complete()` comment about null-timer guard should have assertion

**Problem:** `hermes_cli/tui/tool_blocks/_streaming.py:555-556` — comment
`# TB4-6: null timer refs so any post-complete _replace_timer is a no-op` is
implementation lore not backed by an assertion.

**Fix:** Add `assert self._render_timer is None` immediately after line 556 (inside
`complete()`).

**Test:** `TestLowTb::test_l_tb2_render_timer_null_after_complete` — call `complete()`;
assert `block._render_timer is None`.

---

### L-TB-3 — `_recompute_group_state` loop's `assert_exhaustive` placement makes `return ToolGroupState.PENDING` unreachable

**Problem:** `hermes_cli/tui/tool_group.py:196-203` — the for-loop at line 197 iterates
`states`; when any `s` is not in the recognised set, `assert_exhaustive(s)` at line 203
raises unconditionally, making `return ToolGroupState.PENDING` at line 204 unreachable
dead code. Future readers may assume that fall-through to line 204 is possible when it
is not.

**Fix:** Replace the ambiguous `for s in states: ... assert_exhaustive(s); return ...`
pattern in `tool_group.py:197-204` with a two-step structure that makes intent clear:

```python
# Step 1: assert all remaining states are recognised (exhaustive check)
recognised_non_terminal = {
    ToolCallState.STARTED, ToolCallState.STREAMING,
    ToolCallState.COMPLETING, ToolCallState.PENDING,  # remove PENDING line after H-TB-6
    ToolCallState.GENERATED,
}
for s in states:
    if s not in terminal and s not in recognised_non_terminal:
        assert_exhaustive(s)  # type: ignore[arg-type]
# Step 2: non-terminal and unrecognised would have raised above
return ToolGroupState.PENDING
```

(The RUNNING check at line 193-195 remains before this block.)

**Test:** `TestLowTb::test_l_tb3_recompute_group_unrecognised_state_raises` — construct a
mock `ToolCallState` value not in any recognised set; call `_recompute_group_state`; assert
an `AssertionError` is raised.

---

### L-TB-4 — `_terminalize_tool_view` `dur_ms` param unused

**Problem:** `hermes_cli/tui/services/tools.py:1593` — `dur_ms: int = 0` parameter
is accepted but not assigned to `view.dur_ms` inside the method. The broker reads
`view.dur_ms` at terminalisation (`plan_sync.py:48`); if the caller computed the right
value but didn't assign it, the broker reports 0 ms.

**Fix:** In `_terminalize_tool_view` body, assign `view.dur_ms = dur_ms` (using
`object.__setattr__` or `set_axis` as appropriate for the frozen dataclass) before calling
`_set_view_state`.

**Test:** `TestLowTb::test_l_tb4_dur_ms_set_before_broker_fires` — call
`_terminalize_tool_view` with `dur_ms=42`; assert `view.dur_ms == 42` at the time
`broker.on_view_state` is invoked.

---

### L-TB-5 — `_guardrail_drop_count` is module-global, not per-turn

**Problem:** `hermes_cli/tui/services/tools.py:120-123` — `_guardrail_drop_count` is a
module-level counter that accumulates without reset across sessions.

**Fix:** At the end of `lc_clear_turn_state` (`tools.py:1641`), add:
```python
global _guardrail_drop_count
_guardrail_drop_count = 0
```
This resets the module-level counter per turn for per-turn observability.

**Test:** `TestLowTb::test_l_tb5_guardrail_drop_count_resets_on_turn_end` — increment the
counter; call `lc_clear_turn_state`; assert counter is 0.

---

### L-TB-6 — No `HINT_KEY_TOOL_SKELETON` in feedback catalogue

**Problem:** `hermes_cli/tui/services/feedback.py:50-66` — the hint-key catalogue has
`HINT_KEY_KIND_NOOP` and `HINT_KEY_DENSITY_CHANGE` but no entry for the skeleton pulse
channel used in `tool_blocks/_streaming.py:434-465`. Channel discipline requires a stable
key per long-lived flash type.

**Fix:** Add `HINT_KEY_TOOL_SKELETON = "tool-skeleton"` to the catalogue in `feedback.py`.
Update the skeleton mount code in `_streaming.py:434` to pass the key when registering
the pulse on the motion channel.

**Test:** `TestLowTb::test_l_tb6_skeleton_hint_key_in_catalogue` — assert
`feedback.HINT_KEY_TOOL_SKELETON` exists and equals `"tool-skeleton"`.

---

### L-TB-7 — `_compose_skill_label` silent fall-through when no kwarg set

**Problem:** `hermes_cli/tui/services/tools.py:293-295` — when args is empty the function
returns `base` (the display name) silently. Callers cannot distinguish "not a skill" from
"skill but no name kwarg."

**Fix:** Add `_log.debug("_compose_skill_label: no skill kwarg in args for %s", tool_name)`
before the `return base` fall-through at line 295.

**Test:** `TestLowTb::test_l_tb7_compose_skill_label_logs_debug_on_missing_kwarg` — call
`_compose_skill_label("skill", {})` with debug logging captured; assert one DEBUG record
containing `"no skill kwarg"` was emitted.

---

### L-TB-8 — `ResultKind.BINARY` missing from enum

**Problem:** `hermes_cli/tui/tool_payload.py:14-22` — `BINARY` is absent from
`ResultKind`. Concept line 75 lists `binary` as a canonical KIND value.

**Note:** `content_classifier.py:81` has a comment `# ARC2-9: BINARY removed from
ResultKind; binary content falls through to FallbackRenderer as TEXT` indicating this was
an intentional prior decision. This fix reverses ARC2-9 to align with the concept doc's
canonical KIND list.

**Fix:** Add `BINARY = "binary"` to `ResultKind` in `tool_payload.py`. Add a
`BinaryRenderer` in `body_renderers/` that produces the one-line chip described in concept
§"Canonical block mocks — Binary" (no hex dump, single chip line:
`<N bytes> · <mime?> · <sha8>`). Remove the `# ARC2-9` comment in `content_classifier.py`
and route non-printable payloads to `ResultKind.BINARY` instead of `TEXT`. Register the
renderer in the registry `__init__.py`.

**Test:** `TestLowTb::test_l_tb8_binary_renderer_registered` — assert `ResultKind.BINARY`
exists; assert the renderer registry maps `ResultKind.BINARY` to `BinaryRenderer`; assert
`BinaryRenderer.can_render` returns `True` for a payload with non-printable bytes.

---

### L-TB-9 — `action_retry` consumes `r` keypress on non-error blocks

**Problem:** `hermes_cli/tui/tool_panel/_actions.py:375-378` — on a successful block, `r`
flashes "no error" and consumes the event. Concept §"Block-level key contract" line 629:
`r` is "errored blocks only". Non-error blocks should let the keypress bubble.

**Fix:** In `action_retry` at line 375, when `rs is None or not rs.is_error`, do not
call `self._flash_header`; instead call `self.app.bell()` (Textual's convention for
unmapped keys) and return without consuming. Or remove the `show=False` guard and add a
`check_action_retry` method that returns `False` when not in ERR.

**Test:** `TestLowTb::test_l_tb9_retry_bubbles_on_non_error_block` — `r` keypress on a
DONE block; assert no "no error" flash was emitted and the event's `stop()` was not
called.

---

### L-TB-10 — `DIFF_ARROW_RE` / `DIFF_HEADER_RE` coupling from body_renderers into tool_blocks

**Problem:** `hermes_cli/tui/body_renderers/streaming.py:40` imports these from
`hermes_cli.tui.tool_blocks`. Concept §"Coupling table" does not sanction body_renderers
reaching into tool_blocks. Regex constants belong outside the tool_blocks package.

**Fix:** Move `DIFF_ARROW_RE` and `DIFF_HEADER_RE` from
`tool_blocks/_shared.py` to a new `body_renderers/_regex.py`. Re-export them from
`tool_blocks/__init__.py` as deprecated aliases (with a `# noqa: F401` comment) to avoid
breaking external importers.

**Test:** `TestLowTb::test_l_tb10_body_renderers_streaming_no_tool_blocks_import` — assert
`body_renderers/streaming.py` does not import from `hermes_cli.tui.tool_blocks` (AST
import walk).

---

## Implementation order

1. **H-TB-6** — remove PENDING from the enum first; cleans up dead branches before any
   state-machine tests.
2. **H-TB-3** — stabilise cache teardown; unblocks lifecycle tests.
3. **H-TB-5** — fix skill case matching early; unblocks M-TB-9.
4. **H-TB-2** — tighten retry_count guard before wiring new retry path.
5. **H-TB-1** — implement per-tool retry (may restore PENDING if needed; cite H-TB-6 note).
6. **H-TB-4** — microcopy; add `_format_hint` and update call sites.
7. **M-TB-1..M-TB-7, M-TB-9..M-TB-12** — MED tier in report order.
8. **L-TB-1..L-TB-10** — LOW tier in report order.

## Test file layout

```
tests/tui/test_aud3_tb_fixes.py
  TestHTbRetry            (H-TB-1: 4, H-TB-2: 2 = 6)
  TestHTbCachePrune       (H-TB-3: 3)
  TestHTbMicrocopy        (H-TB-4: 3)
  TestHTbSkillCasing      (H-TB-5: 2)
  TestHTbPending          (H-TB-6: 3)
  TestMedTb               (M-TB-1..7,9..12: 11)
  TestLowTb               (L-TB-2..10: 9; L-TB-1 already fixed in HEAD)
  # + invariant gate additions to test_invariants.py (H-TB-4, H-TB-6): not counted above
```

Total in test file: ~37; plus 2 new invariant gates in `test_invariants.py`.
