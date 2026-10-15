# AUD3 — Tool Block Audit (2026-05-18)

Scope: tool-block subsystem, audited against `docs/concept.md` v3.8.1 (frozen at v3.6 thru 2026-05-11 — freeze just lifted; still no v3.7 bump). HEAD `01e6b7360`. Filtered against recently-closed AUD-D / AUD2-ST / AUD2-SV / AUD-G work.

Files inspected:
- `hermes_cli/tui/tool_blocks/_block.py`, `_header.py`, `_streaming.py`, `_shared.py`, `_exhaustive.py`, `__init__.py`
- `hermes_cli/tui/tool_panel/_core.py`, `_actions.py`, `_footer.py`, `_completion.py`, `_child.py`, `_helpers.py`, `_keystroke_log.py`, `density.py`, `layout_resolver.py`
- `hermes_cli/tui/tool_group.py`
- `hermes_cli/tui/tool_category.py`, `tool_payload.py`, `tool_result_parse.py`
- `hermes_cli/tui/tools_overlay.py`
- `hermes_cli/tui/services/tools.py`, `services/plan_sync.py`, `services/feedback.py`, `services/error_taxonomy.py`
- `hermes_cli/tui/body_renderers/__init__.py`, `base.py`, `streaming.py`

---

## HIGH

### H-TB-1: `action_retry` re-submits the whole user turn instead of retrying a single tool call
- Location: `hermes_cli/tui/tool_panel/_actions.py:375-393`, dispatching to `hermes_cli/tui/services/commands.py:933-954` (`initiate_retry`).
- Concept clause: §"Block-level key contract" line 629 — *"`r` retry … **Same id**: prior view-state collapses to CANCEL via the preemption path before the new GENERATED enters STARTED. … The new view-state's `retry_count: int` (default 0) increments on each `r`-initiated retry."* Also §"View-state lookup contract" rule 3: *"`r` retry semantics. Same as preemption with one extra step: the new view-state inherits a `retry_of: prior_view_state_ref` link."*
- Problem: `initiate_retry()` resubmits the **last MessagePanel's `_user_text`** through `HermesInput.action_submit()` — i.e. it replays the entire user turn from scratch. It does not:
  1. cancel/preempt the specific failed tool view (no `_terminalize_tool_view(..., CANCELLED)` call);
  2. create a new view with the same `tool_call_id` (preserving "same id" contract);
  3. set up `retry_of: prior_view_state_ref` (the field does not exist anywhere in `ToolCallViewState`).
  Result: `r` on a single block ≠ what the concept advertises. The chip might say `retry × 1` but the surrounding state is wrong (multiple new tool calls fire from the LLM, not a 1:1 reissue), and history-by-id lookup cannot relate the retry to its predecessor.
- Fix sketch: split `action_retry`. Either (a) implement true per-tool retry (preempt + reissue same id) via a new `ToolRenderingService.retry_tool_call(tool_call_id)` that builds args from the existing view-state and re-invokes the tool runtime, or (b) drop the `r` binding at the block level and document that retry is turn-level only (concept doc would need a clause rewrite — but the implementation can't claim the current binding).
- Test: `tests/tui/test_tool_call_retry.py::test_action_retry_preempts_prior_view_with_same_id` — invoke `action_retry` on an ERR view, assert `live_by_id[tid]` is replaced (new view object), assert `history_by_id[tid]` contains the prior view, assert `retry_count == 1` on the new view.

### H-TB-2: `retry_count` increment in `action_retry` uses a useless `set_axis` "validation" — neither validates nor catches dead views
- Location: `hermes_cli/tui/tool_panel/_actions.py:383-388`.
- Problem: The intent comment says `set_axis(_view, "state", _view.state)  # no-op to validate view still live` — but `set_axis` (services/tools.py:227) **returns immediately** when `old == value`, before any watcher fires, so it does no validation work at all. The surrounding `try/except Exception: pass` then catches nothing meaningful, and `_view.retry_count += 1` happens unconditionally. This means:
  - dead/preempted views still increment `retry_count` (violates concept §"retry_count … preemption-CANCELs do *not* increment").
  - the comment misleads future maintainers (CLAUDE.md Rule 7: surface conflicts, don't average them).
- Fix sketch: delete the no-op `set_axis` call. Use a real liveness check (`view.state not in _TERMINAL_STATES or view.state == ERROR`). Tighten the `except` to a narrow type with `_log.warning(..., exc_info=True)` per CLAUDE.md exception discipline.
- Test: assert `retry_count` stays 0 when `action_retry` is invoked on a view whose state is REMOVED/CANCELLED.

### H-TB-3: `_tool_views_history_by_id` grows without bound across turns
- Location: `hermes_cli/tui/services/tools.py:1604-1607` (append on terminalize) + `:1641-1653` (`lc_clear_turn_state` does not prune).
- Concept clause: §"View-state lookup contract" line 791: *"`history_by_id: dict[str, list[ToolCallViewState]]` — append-only; preserves prior terminal view-states for scrollback / `c` copy / a11y replay."* — append-only **per id**, not "unbounded across session".
- Problem: the per-id list is bounded to 10 entries, but the dict itself never shrinks. Every distinct `tool_call_id` ever seen stays as a key forever; in a long session with hundreds of tool calls this leaks O(N_calls × ~1 KB of view-state). Compare against `lc_clear_turn_state` which deliberately prunes `_subagent_panels` and `_nested_child_panels_by_tool_call_id` to live ids — `_tool_views_history_by_id` was missed. Also `_tool_views_by_gen_index` and `_pending_gen_by_name` are never drained for GENERATED views that never adopt and are never cancelled (LLM errors mid-arg-generation).
- Fix sketch: in `lc_clear_turn_state`, drop history entries whose tool_call_id is no longer referenced by any currently-mounted ToolBlock; bound the entire dict by a session-level cap (e.g. 256 ids, LRU). Same pass: drain `_tool_views_by_gen_index`/`_pending_gen_by_name` entries whose gen_index is not in `_tool_views_by_id` either.
- Test: `tests/tui/test_tool_call_lifecycle_regression.py::test_history_by_id_pruned_across_turns` — run 300 fake turns, each with a unique tool_call_id; assert `len(svc._tool_views_history_by_id) <= 256`.

### H-TB-4: Hint pipeline microcopy violates concept §"Microcopy contract" — no bracket-key form, exceeds 14-char cap
- Location: `hermes_cli/tui/tool_panel/_actions.py:683-733` (`_truncate_hints`, `_render_hints`), `:785-850` (`_collect_hints`), `:852-884` (`_build_hint_text`).
- Concept clause: §"Microcopy contract" lines 915-923, rule 1: *"Bracket-key form. Bound key wraps the inner glyph: `[c]opy`, `[r]etry`, `[Esc]exit-scroll`, `[↵]expand`."* Rule 3: *"Length cap. Each rendered hint ≤ 14 chars including brackets and key."*
- Problem: render path produces strings like `Enter follow`, `c copy`, `D density-cycle`, `shift+d density-back` — none use `[key]label` form. `D density-cycle` is 15 chars; `shift+d density-back` is 20 chars (rule 3 violation). The footer's chip rendering (`tool_panel/_footer.py::format_chip` at line 61 of `_block.py`) does use `format_chip(a.hotkey, a.label)` but the **focus-hint row** rendered by `_render_hints`/`_build_hint_text` does not. Two parallel hint surfaces with inconsistent microcopy = exactly the inconsistency rule 5 forbids.
- Fix sketch: route both surfaces through `format_chip` (single sanctioned chip helper); compress labels to ≤14 chars (`density↓` / `density↑` instead of `density-cycle`/`density-back`; `expand` not `Enter follow`).
- Test: `tests/tui/test_microcopy_and_confidence.py::test_focus_hint_row_uses_bracket_keys` — assert every rendered hint matches `^\[\S+\].{0,9}$` and total cell width ≤ 14.

### H-TB-5: `is_skill_tool("skill")` returns False — drops `_compose_skill_label` for the canonical built-in skill tool
- Location: `hermes_cli/tui/tool_category.py:462-474`.
- Problem: matcher checks `name == "Skill"` (capital S, line 471) then `tok != name.lower() and "skill" in tok`. For `name = "skill"` (the lowercase registry entry at line 557), both branches fail: `"skill" != "Skill"` and `tok == name.lower() == "skill"`. So `_compose_skill_label("skill", args)` returns None (`services/tools.py:288-295`), and the panel label never includes the `· <skill_name>` suffix the SkillRenderer expects. The `TOOL_REGISTRY` (line 557) lists `name="skill"`, lowercase, with primary_arg "name" — the case mismatch was clearly accidental.
- Fix sketch: lowercase compare unconditionally — `if name.lower() == "skill": return True`. Verify no other call sites rely on the case-sensitive match (grep `is_skill_tool` — only `_compose_skill_label` and `spec_for`'s `Step 0` use it; both want lowercase too).
- Test: `tests/tui/test_skill_renderer.py::test_is_skill_tool_lowercase_matches` and `::test_compose_skill_label_returns_label_for_lowercase_name`.

### H-TB-6: `ToolCallState.PENDING` is declared but never emitted — concept's PENDING contract is unimplemented
- Location: `hermes_cli/tui/services/tools.py:92-103` (enum) vs the entire service body.
- Concept clauses:
  - §"The frame at a glance" PHASE row: *"`PENDING → GENERATED → STARTED → ...`. PENDING is alloc-only."*
  - §"Cube reachability" line 517: *"`PENDING` `?` only / none / Pre-allocation, no widget mounted. KIND unresolved; tier irrelevant; no axis-bus events except the initial PENDING write."*
- Problem: nothing in `services/tools.py` writes `PENDING` — `open_tool_generation` jumps straight to `GENERATED`. Downstream handlers (`tool_group.py:189-200`, `plan_sync.py:57`, `tool_blocks/_streaming.py:1055`) all *handle* PENDING, so the dead state is paying handler cost for a value that never arrives. Either:
  - (a) implement PENDING as the alloc-only state per concept (a real pre-mount allocation point with no widget — would require ResponseFlowEngine cooperation),
  - (b) drop the enum value and the dead handler branches.
  Today the implementation is in an unstable middle ground that misleads readers about the live state graph.
- Fix sketch: pick (b) until (a) has a real call site. Remove `ToolCallState.PENDING` from the enum, the PENDING branch in `plan_sync.py:57`, the `PENDING` literal at `tool_group.py:194,200`, and the `set_block_state(PENDING)` branch in `_streaming.py:1055`. If/when a real PENDING use case surfaces, restore as a single coherent commit.
- Test: invariant gate `tests/tui/test_invariants.py::test_no_unused_tool_call_state_values` — for each `ToolCallState` member, assert it is set somewhere in the service via grep AST walk.

---

## MEDIUM

### M-TB-1: `Binding("a", "edit_args", ...)` contradicts concept hint `[e]dit-args`
- Location: `hermes_cli/tui/tool_panel/_core.py:204` + `services/error_taxonomy.py` recovery-hint table (concept §"Error category taxonomy" line 888 — *"`ENOENT` … `[r]etry`, `[e]dit-args`"*).
- Problem: the visible concept-doc hint label is `[e]dit-args` but `e` is bound to `copy_err` (`Binding("e", "copy_err", ...)`, `_core.py:193`) and `a` carries the actual action. Two reasonable readings of the doc:
  - the doc says "use `e` for edit-args" → code is broken;
  - the doc is wrong → update doc to `[a]edit-args`.
- The hotkey clash (`e` overloaded for copy_err) explains the original choice. Pick one and fix both surfaces in the same commit.
- Fix sketch: keep the `a` binding for edit-args; bug-fix the concept doc's recovery-hint columns (`[a]edit-args` everywhere in the table at lines 886-898). Note the concept is post-freeze; this counts as a "bug-fix edit to an existing clause", allowed.
- Test: a microcopy meta-test that asserts `_collect_hints` emits `("a", "edit-args")` not `("e", "edit-args")` when phase=ERROR.

### M-TB-2: `set_axis` watcher loop swallows all exceptions — no severity escalation
- Location: `hermes_cli/tui/services/tools.py:234-238`.
- Problem: 
  ```python
  for w in list(view._watchers):
      try:
          w(view, axis, old, value)
      except Exception:
          logger.exception("axis watcher failed (axis=%s); continuing", axis)
  ```
  Logging is loud (good), but a misbehaving watcher silently desynchronises subscribers (header pulse, broker, hint pipeline). One watcher's bug breaks every subsequent block. Concept §"Concurrency invariants" line 569 — *"`set_axis` … Workers must marshal via `App.call_from_thread`. Direct `set_axis` from a worker is a contract violation."* The watcher contract should be similarly strict.
- Fix sketch: maintain a `_failed_watchers` set on the view; remove the offender after first failure with a WARN log so the system keeps moving but doesn't loop logging the same broken watcher every transition. Optionally bump to ERROR with a sentinel that the caller catches.
- Test: register a watcher that raises; assert it is removed from `_watchers` after the first transition and is not called again.

### M-TB-3: `_set_view_state` holds `_state_lock` while firing the broker — observable single-thread deadlock risk
- Location: `hermes_cli/tui/services/tools.py:413-433`.
- Problem: the lock acquire wraps `set_axis(view, "state", new)` AND `self._plan_broker.on_view_state(view, old, new)`. The broker calls `mark_plan_*` methods, which mutate `app.planned_calls` (a Textual reactive). Reactive writes can trigger watchers that may, in some failure modes, re-enter the service (e.g. a side-effectful PlanPanel `watch_planned_calls` that re-classifies). Module comment at L385 says "holders of `_state_lock` MUST NOT call back into `_set_view_state`. The lock is NOT reentrant." — but there is no enforcement, only documentation. A future watcher addition will deadlock silently.
- Fix sketch: hold the lock only around `set_axis(view, "state", new)`; release before invoking the broker. `set_axis` already serialises through `_in_set_axis`. The broker is event-loop-only per its own docstring; serial execution is already guaranteed by Textual's loop.
- Test: register a broker stub that re-enters `_set_view_state`; without the fix this deadlocks; with the fix it logs and rejects via TBM-4 recursion guard.

### M-TB-4: Header chip-count cap from concept §"Header scan budget" is unimplemented — drop-order never fires on chip-count overflow
- Location: `hermes_cli/tui/tool_panel/layout_resolver.py:34-62` (THRESHOLDS), `_header.py` (renderer).
- Concept clause: line 474 — *"a HERO header must be scannable inside a single fixation pass; chip count above 7 forces drop-order to fire even at low width pressure (Miller's 7±2). DEFAULT cap = 5 chips, COMPACT = 3, TRACE = 2."*
- Problem: no `HERO_MAX_CHIPS = 7`, no per-tier chip cap, nothing in `_header.py` calls into the drop-order on chip count. The contract is a perception budget; today it's a doc-only promise.
- Fix sketch: add to `THRESHOLDS`: `HERO_MAX_CHIPS=7, DEFAULT_MAX_CHIPS=5, COMPACT_MAX_CHIPS=3, TRACE_MAX_CHIPS=2`. In the resolver or header trim pass, after width-pressure trim, invoke drop-order one more time if `len(segments) > MAX[tier]`.
- Test: HERO block constructed with 9 chips at wide width → resolver returns ≤7 segments.

### M-TB-5: `PlanSyncBroker.on_view_state` silently drops view-state changes when `tool_call_id` is None
- Location: `hermes_cli/tui/services/plan_sync.py:41-43`.
- Problem: 
  ```python
  tid = view.tool_call_id
  if not tid:
      return
  ```
  A GENERATED view has `tool_call_id = None` (services/tools.py:1294-1308), so all transitions on it route through the broker but produce no plan update. This is correct for GENERATED/PENDING (no plan row yet). But STARTED is also reachable from the GENERATED→STARTED adoption path (`start_tool_call`:1411-1418) where `tool_call_id` is set *before* the `_set_view_state(STARTED)` call — so the gate should not trigger. If a future code path forgets to set the id first (the GENERATED-only adoption is fragile), the broker silently drops the STARTED transition with no log.
- Fix sketch: split the gate. For `new in (PENDING, GENERATED, REMOVED)` → return silently. For terminal/running states → log at WARNING when `tid is None` rather than silently drop, so adoption ordering bugs are loud.
- Test: construct a view with state=STARTED and tool_call_id=None; assert broker logs a WARNING.

### M-TB-6: `_pop_pending_gen_for` deque fallback walks the full dict but never drains stale name-queue entries
- Location: `hermes_cli/tui/services/tools.py:1250-1281`.
- Problem: the dict-walk fallback (L1277-1280) finds a stale GENERATED view and deletes it from `_tool_views_by_gen_index`, but does **not** remove the corresponding gen_index from `_pending_gen_by_name[tool_name]`. Subsequent calls to `_pop_pending_gen_for` will keep popping stale entries from the deque, hit `view is None` (gen_index already deleted), and silently skip. Slow but eventually corrects; until then the secondary index lies.
- Fix sketch: after the dict-walk success branch (L1279), also drop the matching gen_index from `_pending_gen_by_name[view.tool_name]` (`try: queue.remove(gi); except ValueError: pass`).
- Test: simulate a test stub that bypasses `open_tool_generation` (adds directly to `_tool_views_by_gen_index`); call `_pop_pending_gen_for` → assert `_pending_gen_by_name` does not contain the popped gen_index.

### M-TB-7: `_terminalize_tool_view` never fires the FC-2 race-loser flash on its own — preemption path duplicates the logic in `start_tool_call`
- Location: `hermes_cli/tui/services/tools.py:1371-1395` (preemption path) vs `:1584-1607` (`_terminalize_tool_view`).
- Concept clause: §"Feedback contract" line 871 — *"race losers feedback before the winner appears, preemption replaces an in-flight flash"*. Spec FC-2 (referenced in v3.7 changelog) was supposed to centralise this.
- Problem: the race-loser flash is hand-rolled inside `start_tool_call` (L1376-1385) and depends on `terminal_state == REMOVED` (the magic value used by the preemption branch). `_terminalize_tool_view` is also called from `complete_tool_call` (DONE/ERROR) and `cancel_tool_call` (CANCELLED); in those branches the race-loser flash correctly does NOT fire — but the contract is "preemption replaces an in-flight flash", not "REMOVED transitions flash". Today the coupling is in the caller, not the choke-point.
- Fix sketch: lift the flash into `_terminalize_tool_view` itself, gated on `terminal_state == REMOVED`. Then deletes the special case from `start_tool_call`. Single source of truth for "race loser flash", matching the FC-2 spec.
- Test: assert `_terminalize_tool_view(..., REMOVED, ...)` fires `feedback.flash(..., "↩ replaced", tone="err-enter")` exactly once.

### M-TB-8: `_tool_views_by_gen_index` and `_pending_gen_by_name` not pruned in `lc_clear_turn_state`
- Location: `hermes_cli/tui/services/tools.py:1641-1653`.
- Problem: a GENERATED view whose tool never starts (model errors out, user cancels turn mid-arg) lingers as a stale entry across turns. The `lc_drain_gen_queue` hook drains `app.cli._pending_gen_queue` (block widgets) but not the service-level dicts. Each unmaterialised generation leaks one entry indefinitely.
- Fix sketch: at the end of `lc_clear_turn_state`, drop entries from `_tool_views_by_gen_index` whose view is not in `_tool_views_by_id`; clean `_pending_gen_by_name` to match.
- Test: simulate a turn that opens a gen view and then ends without `start_tool_call` → assert both dicts are empty at next turn-start.

### M-TB-9: `_compose_skill_label` reads `args["skill"]` OR `args["name"]` but `ToolSpec(name="skill", primary_arg="name")` only declares `name`
- Location: `hermes_cli/tui/services/tools.py:283-295` + `tool_category.py:557`.
- Problem: 
  ```python
  skill = (args or {}).get("skill") or (args or {}).get("name")
  ```
  The fallback to `"name"` works for the built-in skill tool (primary_arg="name"). The MCP variants use `"skill"`. Mixing both means an unrelated MCP tool that happens to have a `"name"` argument and accidentally matches `is_skill_tool` (it won't, but the check is via `tok` containing "skill") would erroneously append the wrong label suffix.
- Fix sketch: route through `spec_for(tool_name).primary_arg` to pick the right kwarg name authoritatively; eliminate the `or` chain.
- Test: assert `_compose_skill_label("skill", {"name": "foo"})` returns `"skill · foo"`; assert `_compose_skill_label("Skill", {"skill": "bar"})` returns `"Skill · bar"`.

### M-TB-10: `KIND_HIGH_CONFIDENCE` referenced by `pick_renderer` but the constant table reads `KIND_MIN_CONFIDENCE`/`KIND_DISCLOSURE_BAND_HIGH`
- Location: `hermes_cli/tui/body_renderers/__init__.py:293` reads `_CONF["KIND_HIGH_CONFIDENCE"]`; check whether `content_classifier.THRESHOLDS` declares it.
- Concept clause: line 549 — *"`KIND_MIN_CONFIDENCE` (in `content_classifier.THRESHOLDS`, currently 0.5). … disclosure band 0.5–0.7."*
- Problem to verify in implementation: there are at least 3 named confidence thresholds in use (`KIND_MIN_CONFIDENCE`, `KIND_DISCLOSURE_BAND_HIGH`, `KIND_HIGH_CONFIDENCE`); the concept only names two (`KIND_MIN_CONFIDENCE` and the disclosure band). The third (`KIND_HIGH_CONFIDENCE`) is used for the SHELL/TEXT shortcut path in pick_renderer. Document or consolidate — concept doesn't mention it, so either (a) update concept to name it, or (b) drop it and use the disclosure band high edge.
- Fix sketch: add `KIND_HIGH_CONFIDENCE` to concept §"KIND - Confidence threshold" (post-freeze bug-fix clarification, allowed); or refactor pick_renderer Rule 1 to use the disclosure band's upper edge.
- Test: assert `_CONF["KIND_HIGH_CONFIDENCE"]` is defined; pin the value with a regression test.

### M-TB-11: `inject_recovery_actions` (referenced in `_footer.py:636` comment) but no recovery hint branches on `ErrorCategory`
- Location: `hermes_cli/tui/tool_panel/_footer.py:636`, `tool_result_parse.py:124-128` (`recovery_kinds_for_category` lookup).
- Concept clauses: §"Error category taxonomy" lines 886-898 — *each category has a specific recovery-hint set (e.g. ENETUNREACH → only `[r]etry`, EACCES → only `[e]dit-args`)*.
- Problem: `_collect_hints` (_actions.py:785) emits the same `[r]retry` + `[e]edit` pair regardless of `error_category`. There is no branch on `view.error_category` to suppress `[r]retry` for `EACCES` or to suppress `[e]edit` for `ENETUNREACH`/`TIMEOUT`. The taxonomy table is decorative.
- Fix sketch: in `_collect_hints`, branch on `view.error_category` → look up the allowed kind set in a module-level `_RECOVERY_HINTS_BY_CATEGORY` keyed on the enum; pre-filter the contextual list against it.
- Test: ERR view with `error_category=EACCES` → hints do not include `("r", "retry")`; with `error_category=ENETUNREACH` → no `("e", "stderr")` recovery branch.

### M-TB-12: `ToolHeader.set_stall_level` accepts `None` to clear but `MotionState.ACTIVE` always re-clears even from FROZEN that already cleared
- Location: `hermes_cli/tui/tool_blocks/_streaming.py:794-800`.
- Problem: 
  ```python
  if motion_state == MotionState.FROZEN and not self._header._pulse_paused:
      ...set_stall_level(self._stall_level)
  elif motion_state == MotionState.ACTIVE and self._header._pulse_paused:
      ...set_stall_level(None)
  ```
  If the header receives an external `_pulse_paused = True` from a non-streaming source (none today, but the attribute is public), the elif branch fires and clears the stall level even though the source was unrelated. Light coupling concern.
- Fix sketch: track `_block_paused_stall` as an internal flag separate from `_header._pulse_paused`; only re-clear when we set it.
- Test: synthesise a state where `_header._pulse_paused=True` but `_stall_level=NONE`; trigger ACTIVE; assert `set_stall_level(None)` is not called.

---

## LOW

### L-TB-1: `_settled_timer` is intentionally NOT registered with ManagedTimerMixin (comment at `_streaming.py:1106`) — but `_remove_adopted_timer` is also unregistered (L1053)
- Problem: same rationale (complete() would stop them prematurely) but only one has an explicit `il-timer-exempt` comment. The other (`L1053`) has it too — actually checked, both have the tag. OK if both call on_unmount paths cancel. Verify `_remove_adopted_timer` is cancelled in `on_unmount` (L518-521 — yes). Pure doc/comment LOW: add a one-liner to `_remove_adopted_timer` similar to `_arm_settled_timer`'s docstring explaining why it lives outside the managed pool.
- Fix sketch: docstring addition only.

### L-TB-2: `complete()` clears `_render_timer = None` but `_replace_timer` was already deregistering — duplicate null assignment
- Location: `hermes_cli/tui/tool_blocks/_streaming.py:556`.
- Problem: `_stop_all_managed()` at L552 already stops the timer; L556 sets `_render_timer = None` defensively. The "post-complete `_replace_timer` no-op" guard relies on this. Acceptable but the comment at L555-556 (`TB4-6: null timer refs so any post-complete _replace_timer is a no-op, not a resurrection`) is implementation lore; promote to a unit test.
- Fix sketch: add assertion in `complete()` that subsequent `_replace_timer(self._render_timer, ...)` is a no-op (`assert self._render_timer is None`).
- Test: existing TB4-6 regression test exists; verify it asserts the no-op explicitly.

### L-TB-3: `tool_group._recompute_group_state` calls `assert_exhaustive(s)` inside a loop — fires on the first non-matching child, not after the loop
- Location: `hermes_cli/tui/tool_group.py:196-203`.
- Problem: the loop iterates `states` set; if any single state is not in the recognised buckets, `assert_exhaustive(s)` raises after one iteration. Correct in spirit (a new ToolCallState would loudly fail) but the loop+return inside is awkward — the `for s in states: if s not in ... : assert_exhaustive(s); return PENDING` reads weirdly because the assert raises, so the `return PENDING` is unreachable.
- Fix sketch: restructure as `for s in states: assert s in _RECOGNISED_PENDING_STATES, ...` outside the running-check branch, or use `match` like `plan_sync.py` does.
- Test: add a synthetic ToolCallState value via mock → assert `_recompute_group_state` raises with an exhaustive-check message.

### L-TB-4: `_terminalize_tool_view`'s `dur_ms` param is unused after the `_set_view_state` call
- Location: `hermes_cli/tui/services/tools.py:1593, 1594`.
- Problem: the parameter exists but the body (L1601-1607) doesn't reference it. `dur_ms` is used upstream (caller `complete_tool_call` computes it) but the broker fetches dur from `view.dur_ms` (`plan_sync.py:48`). The param is shadowed.
- Fix sketch: assign `view.dur_ms = dur_ms` inside `_terminalize_tool_view` before calling `_set_view_state`, so the broker reads the freshly-computed value. Or drop the param if `view.dur_ms` is already set by the caller.
- Test: `tests/tui/test_tool_call_lifecycle_regression.py::test_view_dur_ms_set_at_terminal` — assert `view.dur_ms` is set before broker is notified.

### L-TB-5: `_GUARDRAIL_LINE_RE` consumes whitespace-trailing lines but the dropped-line counter (`_guardrail_drop_count`) is module-global, not per-block
- Location: `hermes_cli/tui/services/tools.py:120-123, 1199-1201`.
- Problem: observability counter is process-global; sessions with many guardrail drops accumulate forever. Concept-neutral; could be per-turn or per-block.
- Fix sketch: reset in `lc_clear_turn_state` for per-turn observability, or move to a ring-buffer.

### L-TB-6: `feedback.py:HINT_KEY_KIND_NOOP` and `HINT_KEY_DENSITY_CHANGE` are used but the catalogue doesn't include `HINT_KEY_TOOL_SKELETON` for the skeleton-pulse channel
- Location: `services/feedback.py:50-66` (catalogue), `tool_blocks/_streaming.py:434-465` (skeleton mount).
- Problem: the skeleton pulse uses `motion.register(_Ch.PULSE)` but no hint-bar key is reserved; channel discipline expects a stable key per long-lived flash type. Mostly a doc gap.
- Fix sketch: add `HINT_KEY_TOOL_SKELETON` if the skeleton ever flashes; today it only pulses on the motion channel, so this is a low-priority hygiene note.

### L-TB-7: `_compose_skill_label` returns `base` without the `· skill` suffix when neither `skill` nor `name` kwarg is set — silent fall-through
- Location: `services/tools.py:293-295`.
- Problem: when args is empty, returns `base` (the display name). The `or None` chain in callers (`start_tool_call:1398`, `open_tool_generation:1298`) then logs nothing. Callers can't distinguish "not a skill" from "skill but no name". Add `_log.debug(...)` when it returns `base` without a suffix.
- Fix sketch: one-liner debug log.

### L-TB-8: `ResultKind` enum has both `TEXT` and `EMPTY` but no `BINARY` — concept lists binary as a KIND
- Location: `tool_payload.py:14-22`.
- Concept clause: line 75 — *"KIND: `shell, code, json, diff, table, log, search, empty, binary, text, browser_navigate, browser_snapshot, browser_console`"*.
- Problem: `BINARY` is missing from `ResultKind`. Concept §"Canonical block mocks - Binary" calls out specific behaviour (no body, single-line chip). Today binary payloads route to `FallbackRenderer` and render as text — concept says binary should be its own terminal renderer with a kind-icon chip.
- Fix sketch: add `BINARY = "binary"`, add `BinaryRenderer` body renderer that produces the chip-line output per concept's binary mock. Until done, this is an unimplemented concept clause.
- Test: payload with non-printable bytes → renderer is `BinaryRenderer`, output is single chip-line.

### L-TB-9: `ToolPanel.action_retry` flashes "no error" on success — but the binding is permanently mounted; on success blocks the `r` keypress does nothing useful
- Location: `tool_panel/_actions.py:375-378`.
- Problem: minor UX. `r` is a global block binding (`_core.py:200`); on a successful block it's a no-op with a flash. Concept §"Block-level key contract" line 629 says `r` is **"errored blocks only"**. So the binding should bubble (not consume) when block is not in ERROR state. Today the keypress is consumed.
- Fix sketch: return without flash + don't consume the binding when not in error (or use `show=False` and gate the binding with a check method).

### L-TB-10: `tool_blocks/__init__.py` re-exports `DIFF_ARROW_RE` and `DIFF_HEADER_RE` from `_shared`, but `body_renderers/streaming.py:40` imports them from `hermes_cli.tui.tool_blocks`. Cross-package coupling tightened by re-export.
- Location: `body_renderers/streaming.py:40`.
- Problem: body_renderers reaches into tool_blocks for regex constants. Concept §"Coupling table" doesn't sanction this — body_renderers is a *subscriber*; regex constants belong in `_grammar.py` or a shared `_shared.py` outside `tool_blocks/`.
- Fix sketch: move `DIFF_ARROW_RE` and `DIFF_HEADER_RE` to `body_renderers/_grammar.py` (or a new `body_renderers/_regex.py`), then re-export from `tool_blocks/__init__.py` for legacy importers.

---

## Summary
H=6, M=12, L=10 (total = 28)

Top of stack to fix first: H-TB-1 (broken retry semantics), H-TB-3 (memory leak), H-TB-5 (skill-tool label dropped), H-TB-6 (PENDING enum dead).
