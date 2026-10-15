# R1 — Plan / Action Queue Surface — Implementation Spec

**Status:** IMPLEMENTED
**Author:** Hermes Agent
**Date:** 2026-04-22
**Parent proposal:** `/home/xush/.hermes/2026-04-22-tui-redesign-v2.md` §3 R1
**Repo:** `/home/xush/.hermes/hermes-agent/`
**Worktree for this spec's implementation:** `/home/xush/.hermes/hermes-agent/.claude/worktrees/thinking-widget-v2/` (branch `feat/thinking-widget-v2`)
**Related skill:** `~/.claude/skills/tui-development/SKILL.md` (load-bearing reference — all gotchas cited below by section name)
**Fixes:** S1 (no plan / step visibility) and L9 (cost not visible inline) from the v2 audit.
**Severity:** H (ship-blocker for v2 framing).

---

## 0. Executive summary

Introduce a `PlanPanel` that surfaces the agent's immediate work queue as first-class UI state (target placement: left pane once R2 ships; fallback placement: bottom-docked strip above `StatusBar`). Split into four sections:

1. **Now** — currently-executing tool(s), elapsed timer, cancel affordance.
2. **Next** — queued tool calls *within the current assistant message* (see §1 — these exist, are not speculative, and can be surfaced deterministically after careful reading of the agent runtime).
3. **Done this turn** — compact list of completed calls since the last user input (tool, ✓/✗, duration).
4. **Budget** — turn token in/out, cost so far, rolling session total. Click → opens existing `UsageOverlay`.

Data flow is unidirectional: agent runtime → existing `_on_tool_start / _on_tool_complete` hooks in `cli.py` → new methods on `_ToolRenderingMixin` → reactive state on `HermesApp` → `PlanPanel` reads via watchers.

R1 ships **standalone** — it does not require R2 (pane layout). If R2 is not yet live, `PlanPanel` mounts as a *bottom-docked, collapsible* strip above `StatusBar`; when R2 lands it relocates into the left pane.

---

## 1. Current-state verification (read the code, not the audit)

The parent audit claims `planned_calls` can be sourced from "agent's most recent plan/batch". This must be verified before writing a widget against it — prior passes (see MEMORY: *Spec review process*) repeatedly found audit counts and invariants wrong.

### 1.1 Where tool calls originate

Evidence from `/home/xush/.hermes/hermes-agent/run_agent.py` (verified 2026-04-22):

- `_execute_tool_calls(assistant_message, ...)` at line 6166 dispatches to either
  `_execute_tool_calls_sequential` (line 6487) or `_execute_tool_calls_concurrent` (line 6263), based on `_should_parallelize_tool_batch(tool_calls)` (line 267).
- **Both paths receive the complete batch `assistant_message.tool_calls` at entry.** The list is fully known *before* any `tool_start_callback` fires.
- In the concurrent path, `parsed_calls` is assembled at lines 6284–6323 (list of `(tool_call, function_name, function_args)` tuples). Line 6338 starts a `for tc, name, args in parsed_calls:` loop that fires `tool_progress_callback("tool.started", ...)` (line 6342); line 6346 starts a second loop that fires `tool_start_callback(tc.id, name, args)` (line 6349). So the batch is complete and enumerable at line 6325 — before any callback fires.
- In the sequential path (line 6489 `for i, tool_call in enumerate(...)`), `tool_start_callback` fires at line 6542 inside the per-call loop — one at a time — but `assistant_message.tool_calls` is still in scope at entry and has length ≥ 1 with known names, so a pre-pass to build the batch list is trivial.

### 1.2 How the TUI sees them today

Evidence from `/home/xush/.hermes/hermes-agent/cli.py` (verified 2026-04-22):

- `_on_tool_gen_start(idx, tool_name)` at line 7014 — fires when the model *begins streaming arguments* for a tool. Single tool per invocation. Args not yet complete.
- `_on_tool_start(tool_call_id, function_name, function_args)` at line 7135 — fires when the batch entry's args are parsed and the tool is about to execute. Single tool per invocation.
- `_on_tool_complete(tool_call_id, function_name, function_args, function_result)` at line 7301 — fires after the tool returns.
- These are wired into the agent at `cli.py` line 3174 via `self.agent = AIAgent(... tool_start_callback=self._on_tool_start, tool_complete_callback=self._on_tool_complete, tool_gen_callback=self._on_tool_gen_start, ...)`. **Class is `AIAgent`, not `Agent`** — important when grepping the codebase.

Neither receives "the batch". The TUI sees tool calls *as if* they streamed one at a time, even though at the runtime layer the full batch is known.

### 1.3 Conclusion — Next is real, but requires a new callback

"Next" is **not speculative**. It is hidden information that exists in `run_agent.py` but is never exposed to the UI. Two shapes are possible:

- **Shape A (preferred):** add a new `tool_batch_callback(batch: list[tuple[str, str, dict]])` fired *once* immediately before the first `tool_start_callback` in both execution paths. Carries `(tool_call_id, function_name, function_args)` tuples for every call in the batch. Matches existing callback-wiring conventions (`tool_start_callback`, `tool_progress_callback`, `tool_gen_callback`).
- **Shape B (fallback, if R1 must ship without `run_agent.py` changes):** derive "Next" in the TUI from the difference between `_on_tool_gen_start` fires and `_on_tool_start` completions. This is imperfect — it only populates as each tool begins streaming args, not up-front — and therefore gives a one-tool-ahead look instead of a full-batch view.

This spec assumes **Shape A**. Shape B is documented as a degraded fallback in §6 risk section.

### 1.4 Streaming providers / non-batching models

Some providers (local llama-cpp, older OpenAI function-calling API) do not emit all `tool_calls` entries until the assistant message is fully buffered; others emit them incrementally. The batch callback (Shape A) fires *once* per assistant message and so is model-agnostic — it always fires at the point `assistant_message.tool_calls` is a complete list. Providers that stream deltas of argument JSON still produce a complete batch at the boundary where `_execute_tool_calls` is called.

Providers/configs that emit zero tool calls in an assistant message (pure prose reply) simply never fire the batch callback; `PlanPanel`'s Now/Next sections show empty-state placeholders. Done/Budget sections remain populated from prior turn's records.

### 1.5 Reasoning vs tool plan

`ReasoningFlowEngine` and `ResponseFlowEngine` emit prose deltas and have no concept of a "plan" distinct from the user-visible text. They are orthogonal to R1 and do not need modification.

---

## 2. Concrete architecture

### 2.1 Data model

New file: `hermes_cli/tui/plan_types.py` (small — co-located types, avoids circular imports).

```
PlannedCall (frozen dataclass)
  tool_call_id: str
  tool_name: str
  label: str                  # display name from tool_icons.get_display_name
  category: str               # ToolCategory.value (agent, shell, file, …)
  args_preview: str           # <= 60 chars — reuse build_tool_preview from agent.display
                              # (run_agent.py imports it as _build_tool_preview at line 99)
  state: PlanState            # PENDING | RUNNING | DONE | ERROR | CANCELLED | SKIPPED
  started_at: float | None    # monotonic; None while PENDING
  ended_at: float | None      # monotonic; None until DONE/ERROR
  parent_tool_call_id: str | None   # mirrors _ToolCallRecord (Phase 4 only; Phase 1 always None)
  depth: int                  # 0 for top-level (Phase 1 always 0; Phase 4 introduces depth 1, capped at 2)

PlanState (StrEnum): PENDING / RUNNING / DONE / ERROR / CANCELLED / SKIPPED
```

`PlannedCall` is immutable; state transitions replace the dataclass instance inside a new list assigned to the reactive (Textual reactive equality requires a new list object to fire watchers — see SKILL §*Reactive timing*).

### 2.2 New reactive on `HermesApp`

Add to the reactives block in `app.py` (~line 310, alongside `agent_running`):

```
planned_calls: reactive[list[PlannedCall]] = reactive(list, repaint=False)
turn_cost_usd: reactive[float] = reactive(0.0, repaint=False)
turn_tokens_in: reactive[int] = reactive(0, repaint=False)
turn_tokens_out: reactive[int] = reactive(0, repaint=False)
plan_panel_collapsed: reactive[bool] = reactive(False)
```

`repaint=False` because `PlanPanel` owns its own watcher (SKILL §*status_error is `repaint=False`*).

**Initialisation timing gotcha:** these reactives must be declared as *class attributes* (not set in `__init__`), per SKILL §*Reactive timing*. Setting them in `__init__` will silently bypass Textual's reactive descriptor.

### 2.3 Hook points in the TUI

#### `_app_tool_rendering.py` (`_ToolRenderingMixin`)

Three new methods, matching existing event-loop-only conventions:

- `set_plan_batch(batch: list[tuple[str, str, str, dict]])` — `(tool_call_id, tool_name, label, args)`. Called once per assistant message. Seeds `planned_calls` with PENDING entries. Clears any stale PENDING entries from *prior assistant messages within the same user turn* (multi-turn tool-use loops); DONE/ERROR entries from the current user turn are preserved and appear in "Done". Authoritative cross-turn clear happens at `on_hermes_input_submitted` (§2.4) — this per-batch pruning is defensive and covers the multi-assistant-message-per-turn case.
- `mark_plan_running(tool_call_id)` — transition PENDING → RUNNING, set `started_at`. Called from the existing `open_streaming_tool_block` path (§2.4).
- `mark_plan_done(tool_call_id, is_error, dur_ms)` — transition to DONE/ERROR, set `ended_at`. Called from `close_streaming_tool_block` / `close_streaming_tool_block_with_diff`.

All three mutate a local list, then assign it back to `self.planned_calls` to fire watchers:

```
items = list(self.planned_calls)
# ... mutate ...
self.planned_calls = items
```

Never mutate the reactive list in place — watchers won't fire. Documented in SKILL §*reactive(list) mutation*.

#### `cli.py` — callback wiring

Four edits:

- `cli.py` line 3211 area (inside the `AIAgent(...)` constructor call at line 3174): add `tool_batch_callback=self._on_tool_batch,` alongside `tool_start_callback`, `tool_gen_callback`, `tool_complete_callback`.
- `cli.py`: new method `_on_tool_batch(self, batch: list[tuple[str, str, dict]])` — for each entry in `batch`, build a label via the existing `self._build_tool_label(function_name, function_args)` (cli.py line 6899), produce 4-tuples `(tool_call_id, function_name, label, function_args)`, then `tui.call_from_thread(tui.set_plan_batch, four_tuples)`. **Must use `call_from_thread` — `tool_batch_callback` fires on the agent thread** (SKILL §*Thread-safety of streaming updates*). Build the 4-tuple list *before* `call_from_thread` so the agent thread is not closing over dicts the TUI thread will mutate.
- `cli.py` `_on_tool_start` (line 7135) — after existing work, call `tui.call_from_thread(tui.mark_plan_running, tool_call_id)`.
- `cli.py` `_on_tool_complete` (line 7301) — after existing `close_streaming_tool_block_*` calls, call `tui.call_from_thread(tui.mark_plan_done, tool_call_id, is_error, dur_ms)`.

#### `run_agent.py` — new callback plumbing

Three edits (Shape A):

- `__init__` accepts `tool_batch_callback: callable = None`; store on `self.tool_batch_callback`; register alongside other callback attrs at line ~623.
- `_execute_tool_calls_sequential` (line 6487) — fire `self.tool_batch_callback(batch)` once just before the `for i, tool_call in enumerate(assistant_message.tool_calls, 1):` loop (line 6489). `batch` is a list of `(tool_call.id, function_name, function_args_dict)` built in a short pre-pass that mirrors the existing `_build_tool_preview` args-parsing logic.
- `_execute_tool_calls_concurrent` — fire the same callback once immediately after `parsed_calls` is fully assembled (line 6325, before the debug-print loop at line 6329). Payload: `[(tc.id, name, args) for tc, name, args in parsed_calls]`. Earlier fire here is correct because both subsequent callback loops (progress at 6338, start at 6346) are still downstream.

Callback failure is caught with the existing `try/except cb_err: logging.debug` pattern — same as `tool_start_callback`. A broken TUI must never crash the agent thread.

### 2.4 Cost telemetry wiring

`agent/usage_pricing.py:estimate_usage_cost` already exists and is already used by `UsageOverlay` (`hermes_cli/tui/overlays.py:373`) and by the agent itself (`run_agent.py:7977`). **Important:** there is currently **no per-turn** token reactive on the TUI, and **no `on_token_usage` callback** in cli.py — token totals live on the agent as `session_prompt_tokens / session_completion_tokens` (monotonically-increasing session counters, see `run_agent.py:7955-7956`). The snapshot path at `cli.py:1994-1995` reads these counters once per periodic refresh into `tui.status_context_tokens`. This means per-turn cost must be derived from **deltas between successive snapshots around each turn boundary**, not from a direct per-turn hook.

Concrete plan:

- **New agent callback (preferred):** add `usage_callback: callable = None` to `AIAgent.__init__` next to the existing tool callbacks (~line 623 in `run_agent.py`). Fire it right after the `self.session_*_tokens` update block at `run_agent.py:7955-7961` with `usage_callback(prompt_tokens, completion_tokens, cost_result.amount_usd)` — **per API call**, not per turn. Same `try/except logging.debug` wrapping as `tool_start_callback`.
- **cli.py side:** new `_on_usage(self, prompt, completion, cost_usd)` — accumulates into `self._turn_prompt / self._turn_completion / self._turn_cost` ints on the cli wrapper object, then `tui.call_from_thread(setattr, tui, 'turn_tokens_in', self._turn_prompt)` (same for out and cost). Why accumulate on the agent thread before marshalling: multi-API-call turns (tool-use loops) must sum contributions from every round-trip in the same turn.
- **Reset on user submit:** in `_app_key_handler.py:on_hermes_input_submitted` (line 511), reset `turn_tokens_in / turn_tokens_out / turn_cost_usd = 0` and clear `planned_calls` **only when the submission actually starts a new agent turn**. That means *after* the existing `_handle_tui_command` early-return and *after* the `/queue` / `/btw` branches (which append to the queue without advancing the turn). Skip the reset for config-only slash commands that never reach the agent. Implementation detail: hoist the reset into a helper `_reset_turn_state()` called from each code path that genuinely kicks an agent turn.
- **Fallback if `usage_callback` cannot land:** poll-delta inside the existing snapshot path — `_get_status_bar_snapshot` at `cli.py:1961` (reads `session_prompt_tokens` at line 1994). On each snapshot, compute `delta_prompt = agent.session_prompt_tokens - self._snapshot_last_prompt` and similarly for completion; if either > 0, push via `call_from_thread`. Slightly laggy (tied to snapshot cadence, currently ~0.25 s via `_invalidate` at line 1935) but no run_agent.py changes needed.
- Cost derivation at watcher time: `estimate_usage_cost(self.agent.model, CanonicalUsage(input_tokens=..., output_tokens=...), provider=..., base_url=..., api_key=...)` — same signature as `cli.py:6659`. Cache the result on the reactive; do not recompute on every render.

### 2.5 Widget: `PlanPanel`

New file: `hermes_cli/tui/widgets/plan_panel.py`.

Class hierarchy:

```
PlanPanel(Vertical)                  # top-level; id="plan-panel"
├── _PlanPanelHeader(Horizontal)     # title + collapse chevron
├── _NowSection(Vertical)            # one line: current tool + elapsed timer
├── _NextSection(Vertical)           # one line per pending tool (max 5 before +N more)
├── _DoneSection(Vertical)           # one line per completed tool this turn (max 5)
└── _BudgetSection(Horizontal)       # "$0.12 · 4.3k↑ 12.1k↓"
```

- `_NowSection` uses `self.set_interval(1.0, self._tick)` (elapsed counter is monotonically increasing, not a countdown — so the existing `CountdownMixin` at `widgets/overlays.py:41` is a poor fit). The timer is started on first RUNNING entry and stopped when `_NowSection` empties. Under `HERMES_DETERMINISTIC=1` the tick is suppressed (pin elapsed at `0s`), matching `ThinkingWidget`'s contract at `widgets/thinking.py:345`.
- Section children are `Static` instances updated via `update(Text(...))` in watchers.
- Max 5 visible per section; excess collapses into a `… +N more` `Static` line. Click (or `Enter` when focused) on that line expands the section inline to show all entries for the rest of the turn; no overlay. Second click re-collapses. Tracked via per-section `_expanded: reactive[bool]`.
- Click target on `_BudgetSection` → action that opens `UsageOverlay` (existing overlay).
- Uses `reactive[bool] _collapsed` with `watch__collapsed` toggling a `--collapsed` CSS class. Collapsed shows only a one-line title bar with counts (e.g. `Plan · 2▸ · 3✓`).

**TCSS:** additions to `hermes.tcss`. Declare two new variables in the TCSS prelude (SKILL §*TCSS custom variable declaration gotcha*):

```
$plan-now-fg: $accent-interactive;
$plan-pending-fg: #777777 60%;
```

Without explicit declaration, TCSS parse will fail even if `get_css_variables()` returns them. These are new tokens not present in existing skins — add to `COMPONENT_VAR_DEFAULTS` and all 4 bundled skins (see SKILL §*Hermes skin skill + reference — checklist for new component vars*).

### 2.6 Placement / compose order

`PlanPanel` is mounted in `HermesApp.compose()` as follows:

**Fallback placement (R2 not yet landed):**

- Mounted **after** `yield OutputPanel(id="output-panel")` and **before** `yield TTEWidget(...)` in `HermesApp.compose()`.
- `dock: bottom` (sits above `StatusBar` / `HintBar`, consistent with §0 "bottom-docked, collapsible strip"); `layer: default`; `height: auto` (max 12 rows); `width: 1fr`. Collapsed state: `height: 1`.
- **Internal layout at full-width bottom strip:** subsections stack vertically inside a `Vertical` container in the default case. At ≥ 140 columns expanded, the layout flips to a top-row `Horizontal` of [Now | Next | Done | Budget] to use the horizontal real estate. Tested with `run_test` at 120 / 140 / 200 columns. After R2 lands and `PlanPanel` moves into the left pane, the layout stays vertical regardless of width.
- On `compact == True` (the app-wide narrow reactive, which flips at `w <= 120` per `app.py:1622` with a hard floor at `w < 30`), `PlanPanel` renders in its collapsed 1-row chip form (see §5.1) rather than hiding entirely. No new threshold introduced; reuses the existing `compact` reactive and its CSS class `density-compact`.

**Target placement (after R2 ships):**

- Moves into the left pane yielded by `pane_manager.py`. No code changes inside `PlanPanel` itself — only its parent container changes.

**Mount-order contract (SKILL §*Textual mount() anchor resolution*):** `PlanPanel` is mounted *by name* via a stable `id="plan-panel"`. Do not use `before=other` anchors against sibling widgets — siblings reorder when R2 lands. Use direct `compose()` ordering.

### 2.7 Interaction with existing widgets

- **`ThinkingWidget`** (v2, just merged): unchanged. `ThinkingWidget` now covers the "micro-moment between tool calls" — `PlanPanel` covers "what's queued". Both can be visible simultaneously. When `planned_calls` has ≥ 1 PENDING or RUNNING entry, `ThinkingWidget` remains in LINE mode (minimal). When `planned_calls` is empty but reasoning is flowing, `ThinkingWidget` uses its full configured mode. Logic lives in `watch_planned_calls` on `HermesApp` — adds/removes an app-level class `plan-active` (single-hyphen, matching the existing `thinking-active` convention documented in SKILL §*V2 — Hide AssistantNameplate while thinking*). `hermes.tcss` adds `HermesApp.plan-active ThinkingWidget.--active { height: 1; }` — reuses the verified `--mode-line`-equivalent sizing (see `widgets/thinking.py:232`). No change to `ThinkingWidget` class.
- **`SubAgentPanel`** (nested agents): child agents *also* have tool plans. Phase 1 ships with **top-level plans only** — sub-agent tool calls appear in Done ("nested: X + 3 more") but not Next. Phase 3 extends `PlannedCall.parent_tool_call_id` rendering into an indented sub-list. This matches how `_agent_stack` already exposes hierarchy.
- **`StatusBar`**: R1 is the first consumer to introduce `turn_cost_usd` as an app reactive. If R9 lands later, StatusBar's cost segment reads the same reactive (both read, neither writes). Current `widgets/status_bar.py` already reads `status_context_tokens`, `status_model`, etc. from the app via `getattr` (line 407–422); the same pattern extends to `turn_cost_usd` with no coupling.
- **`OutputPanel` mount order**: unaffected. `PlanPanel` sits **outside** `OutputPanel`; the documented `OutputPanel` mount-order contract (SKILL §*OutputPanel mount order contract*) is untouched.

### 2.8 Keyboard

Added in `_app_key_handler.py`:

- `F9` — toggle `plan_panel_collapsed`. Chosen over `F9` because `F9` is bound by GNU readline in some shells (bash default: send-telnet-escape-like behavior can mis-fire inside tmux). `F9` is free across the current binding map, across bash/zsh/fish, and across tmux with no prefix. Resolves §7 Q6.
- No binding for cancel — Phase 2 deferred; see §5.

Avoid `Ctrl+P` (reserved for R5 command palette), `Alt+↑↓` (taken by browse mode — SKILL §*Overlay drag*), `F10` (reserved for R8 quiet-mode cycle).

---

## 3. Phases

Each phase is separately shippable. Tests use targeted runs (SKILL §*TUI test scope — targeted only*).

### Phase 1 — Data plumbing (2 days, ~22 tests)

- New `plan_types.py` with `PlannedCall` + `PlanState`.
- New reactives on `HermesApp` (default values only; no watchers yet).
- `_ToolRenderingMixin.set_plan_batch / mark_plan_running / mark_plan_done`.
- `run_agent.py` `tool_batch_callback` plumbing.
- `cli.py` `_on_tool_batch` + wiring inside `_on_tool_start` / `_on_tool_complete`.
- No widget yet — validated via direct reactive inspection.
- Tests: `tests/tui/test_plan_types.py` (6), `tests/tui/test_plan_state_transitions.py` (10), `tests/agent/test_tool_batch_callback.py` (6).

### Phase 2 — PlanPanel widget (3 days, ~28 tests)

- `widgets/plan_panel.py` with four subsections.
- Compose wiring in `app.py`.
- TCSS additions; declare variables; update `COMPONENT_VAR_DEFAULTS`; skin file updates.
- Collapse binding `F9`.
- Narrow-terminal hide rule.
- Tests: `tests/tui/test_plan_panel.py` (18), `tests/tui/test_plan_panel_narrow.py` (4), `tests/tui/test_plan_panel_collapse.py` (6).

### Phase 3 — Budget + cost integration (2 days, ~12 tests)

- Token usage watcher → `turn_tokens_in / turn_tokens_out`.
- `_BudgetSection` render via `estimate_usage_cost`.
- Click-to-open `UsageOverlay`.
- Reset-on-submit hook.
- Tests: `tests/tui/test_plan_panel_budget.py` (9), `tests/tui/test_plan_panel_usage_link.py` (3).

### Phase 4 — Sub-agent nesting (2 days, ~10 tests)

- `PlannedCall.parent_tool_call_id` surfaced via 1-level indent in `_NextSection` / `_DoneSection`.
- Top-level always flat; children only if non-empty.
- Tests: `tests/tui/test_plan_panel_nested.py` (10).

### Phase 5 — Polish + docs (1 day, ~6 tests)

- Help-overlay line added (`F9 · toggle plan panel`).
- Skin showcase update.
- Perf audit: confirm `watch_planned_calls` does not repaint `PlanPanel` more than 60× / turn on a 20-call batch.
- Tests: `tests/tui/test_plan_panel_perf.py` (3), `tests/tui/test_help_overlay_plan_entry.py` (3).

**Totals: ~10 days, ~78 tests.**

---

## 4. Non-goals (explicit)

These are valuable but **not in R1** — list exists so reviewers can push back early:

- No cancel-individual-tool UI (needs an interrupt mechanism in `run_agent.py`; covered by R6-adjacent work). Phase 2 reserves a `cancel_affordance` slot in Now but renders it read-only for now.
- No drag-to-reorder of Next. Agent decides order.
- No per-provider cost override UI — `estimate_usage_cost` is the source of truth.
- No persistence of plan history across sessions — plan resets on each user input. Multi-turn historical view is R6 territory.
- No multi-session aggregation — PlanPanel always shows the *foreground* session. Parallel-session cost is R7.
- No fancy animation (spinners, shimmers) in `_NowSection`. The existing `ToolPanel` header already spins; duplicating here creates flicker. `_NowSection` shows a static `●` glyph + elapsed seconds.
- No modification of `ThinkingWidget` internals — only a class toggle.
- No new overlay. R1 is a persistent surface; R3 is where modal reduction happens.
- No change to `_ToolCallRecord` in `_app_tool_rendering.py` — `PlannedCall` is a parallel, UI-facing type.

---

## 5. Risks

Each has a mitigation. Review gate: every risk has an owner and a signal.

### 5.1 Narrow-terminal handling

- `compact == True` (i.e. `w <= 120` per `app.py:1622`, hard floor at `w < 30`): `PlanPanel` collapses to a 1-row chip form rendering `[Plan ▸ 2·3]` (Now-count · Done-count). Panel is never fully hidden — chip is always visible while `planned_calls` is non-empty.
- Chip click (mouse) or `F9` (keyboard) expands into a fullscreen temporary overlay at narrow widths (reuses existing `--visible` toggle pattern). Overlay dismisses on `Esc` / second `F9`.
- **Mitigation:** implemented in Phase 2; tests in `test_plan_panel_narrow.py` assert chip appears at 80 cols, full panel at 160 cols, expand/collapse transitions, and overlay mount/dismiss.

### 5.2 Providers that never emit multi-call batches

- Single-call batches are the overwhelming case for some providers.
- **Mitigation:** `_NextSection` renders nothing when batch has only one entry (since that entry is immediately RUNNING and displayed in Now). No empty "Next:" label.

### 5.3 Providers that emit zero tool calls

- Pure prose reply — no `tool_batch_callback` fires.
- **Mitigation:** on user submit (the authoritative turn-boundary signal), `on_hermes_input_submitted` clears `planned_calls` entirely *and* resets budget reactives. This supersedes any per-batch clearing and guarantees no stale PENDING entries from a prior prose-only turn persist. Per-batch `set_plan_batch` clears PENDING entries on arrival of a *new* batch; the two mechanisms together cover both "pure prose" and "new batch" cases without contradiction.

### 5.4 `run_agent.py` changes rejected / deferred

- If `tool_batch_callback` cannot land in `run_agent.py` (frozen API, external consumers), fall back to Shape B.
- **Shape B mitigation:** derive Next from `_on_tool_gen_start` fires that have no matching `_on_tool_start` yet. Accuracy varies by path: in the **concurrent** path (`_execute_tool_calls_concurrent`), multiple `tool_gen_callback` fires can be buffered before the first `tool_start_callback` fires at line 6349, producing a short lookahead list; in the **sequential** path, each tool's gen fires immediately before that tool's start, so lookahead collapses to ≤1 entry. Document degradation in help text (`Next (partial)`).

### 5.5 Conflict with `ThinkingWidget` semantics

- Both widgets claim real estate while the agent is thinking.
- **Mitigation (§2.7):** `HermesApp.plan-active` CSS class forces `ThinkingWidget` to LINE mode while PlanPanel has entries. Verified in `test_thinking_plan_coexistence.py` (part of Phase 2 tests).

### 5.6 Sub-agent (SubAgentPanel) interaction

- Nested agents also have plans. Showing both inline could double-book the real estate.
- **Mitigation:** Phase 4 only; top-level plan is canonical; sub-agent tool calls appear indented under their parent `Task`/`delegate` entry. No separate sub-agent plan panel — matches how `SubAgentPanel` already collapses nested activity.

### 5.7 Reactive churn / frame budget

- A 20-call batch × 2 state transitions × 20 char args preview = 800 character diffs / turn. At 60fps this is trivial, but naïve implementations (rebuild all Static widgets on every change) can thrash.
- **Mitigation:** `watch_planned_calls` diffs old vs new and updates only the minimum changed `Static` set. Phase 5 perf test asserts < 60 `Static.update` calls per turn on a 20-call batch.

### 5.8 Thread safety

- All `set_plan_batch / mark_plan_running / mark_plan_done` entry points are reachable *only* via `call_from_thread`. The methods themselves touch reactives directly — safe, because they always run on the event loop.
- **Mitigation:** methods are documented "event-loop only"; `cli.py` callers are `call_from_thread`-wrapped. Verified by contract tests that call the methods directly on a `run_test()`-piloted app and assert no exceptions (entry is already on the event loop), plus a test that calls them via `app.call_from_thread` from a worker thread and asserts the reactive updates land. Avoid asserting on private Textual loop identity — no public API for "Textual loop".

### 5.9 Callback failure during agent execution

- If `_on_tool_batch` crashes, agent must not stop.
- **Mitigation:** `run_agent.py` wraps fire-site in `try/except logging.debug(...)` matching existing `tool_start_callback` pattern.

---

## 6. Gotchas (cross-referenced to SKILL.md)

### 6.1 Reactive patterns

- **List-reactive mutation**: `self.planned_calls.append(x)` does NOT fire watchers — assign a new list (SKILL §*reactive(list) mutation*). All three mutation methods (§2.3) rebuild the list.
- **`repaint=False` reactives**: PlanPanel subsections register their own `watch_*` and call `update()` explicitly. Do not rely on auto-repaint.
- **Class-level declaration**: reactives declared in `__init__` silently bypass Textual's descriptor. Declare at class level (SKILL §*Reactive timing*). Verified pattern in current codebase: `attached_images: reactive[list] = reactive(list)` at `app.py:370` (factory form — safe for mutable default).

### 6.2 Threading

- `tool_batch_callback` fires on the agent thread — wrap with `call_from_thread` at the cli.py boundary, never inside `_ToolRenderingMixin` methods.
- Inside `_on_tool_batch`, compute the batch representation *before* `call_from_thread` to avoid closing over mutable structures the agent thread may modify (e.g. `function_args` dicts).

### 6.3 Mount / compose order

- `PlanPanel` uses direct `compose()` ordering; never `before=<sibling>` (SKILL §*Textual mount() anchor resolution*). Sibling order churns when R2 lands.
- Must mount **outside** `OutputPanel`; OutputPanel's internal mount-order contract is untouched (SKILL §*OutputPanel mount order contract*).

### 6.4 TCSS

- New vars (`plan-now-fg`, `plan-pending-fg`) MUST appear in `hermes.tcss` as `$name: value;` declarations, even if `COMPONENT_VAR_DEFAULTS` has them (SKILL §*TCSS custom variable declaration*).
- `border-left: vkey $text-muted` fails at parse time — use hex literal (SKILL §*CSS gotchas* from Nested Agent Tool Tree).
- Add to all 4 bundled skins at `/home/xush/.hermes/hermes-agent/skins/*.yaml` (catppuccin, matrix, solarized-dark, tokyo-night — verified via `ls skins/`) and to `COMPONENT_VAR_DEFAULTS` in `hermes_cli/tui/theme_manager.py` (line 98, verified) (SKILL §*Hermes skin skill*).

### 6.5 Widget internals

- `Static.content`, not `.renderable`, in Textual 8.x (SKILL §*Static content access*).
- (N/A — PlanPanel uses no `Button`s; `+N more` is a bare `Static` with plain text. Kept here for reviewer awareness only.)
- `compose()` body must yield; if a subsection is conditionally rendered, mount dynamically in `on_mount`, do not skip in `compose` (SKILL §*ThinkingWidget v2 compose gotcha*).

### 6.6 No mixin — composition

- Per v2 design principle (and R4 direction), PlanPanel does **not** add a new mixin to `HermesApp`. New methods go into the existing `_ToolRenderingMixin` to avoid growing the MRO. MRO is already 10 mixins deep (SKILL §*HermesApp mixin map*).

### 6.7 Testing

- Run only `tests/tui/test_plan_*.py` targeted; never `tests/tui/` (SKILL §*TUI test scope — targeted only*).
- Prefer `Widget.__init__` over `Widget.__new__(Widget)` — `__new__` breaks reactive storage (SKILL §*__new__-created objects*).
- Patch `estimate_usage_cost` at `agent.usage_pricing.estimate_usage_cost` — function-local import in `_BudgetSection` (SKILL §*Patching function-local imports*).
- Use `MagicMock(spec=PlanPanel)` only for assertions that don't touch unspecced attrs (SKILL §*MagicMock gotchas*).
- For the text-content assertion pattern, expose a pure-function helper `_format_plan_line(call: PlannedCall, width: int) → str` on `plan_panel.py` module scope (mirroring UsageOverlay's `_build_chart` pure function); tests assert on its output directly without mounting the widget.

### 6.8 Deterministic mode

- `HERMES_DETERMINISTIC=1` disables animations. PlanPanel has none; ignores the flag. `_NowSection` elapsed timer *does* tick regardless — but value under deterministic mode is pinned to 0 (same contract as `ThinkingWidget` — SKILL §*HERMES_DETERMINISTIC guard*).

### 6.9 Accessibility

- `accessibility_mode()` (SKILL §*accessibility_mode*) swaps `●` / `▸` / `✓` / `✗` for ASCII `*` / `>` / `[ok]` / `[X]`. Read from glyph helpers, not hardcoded.

### 6.10 Import order

- `PlannedCall` must be imported in `plan_types.py`, not `_app_tool_rendering.py` — avoids cycle with `tool_category.py` which `_app_tool_rendering.py` already depends on.

---

## 7. Open questions for review

1. **Shape A vs Shape B for batch discovery**: user preference? Shape A requires `run_agent.py` edits; cleaner but widens the change surface. Shape B keeps TUI-only but shows degraded Next.
2. ~~Narrow terminal behavior~~ — **resolved** (§5.1): always chip, never hide. ~20 LOC extra for visibility preservation.
3. **Cost unit**: `$0.12` vs `12.4¢` vs config-toggle? Default to `$`; config `display.cost_unit`.
4. **Phase 4 sub-agent indentation**: 1-level only (depth 0 + depth 1) or full depth (capped at 2 in §2.1, or extend to match `_ToolCallRecord.depth` cap)? Default recommendation: 1-level in Phase 4; broader nesting deferred.
5. **Cancel affordance**: defer entirely to R6, or stub a non-functional `✗` in Phase 2 for visual completeness? Stubs invite bug reports.
6. ~~`F9` vs `Ctrl+]`~~ — **resolved** (§2.8): `F9` chosen; free across bash/zsh/fish and tmux.
7. ~~Session reset timing~~ — **resolved**: on user submit (see §2.4, §5.3). Documented as the authoritative turn boundary.

---

## 8. Definition of done (Phase-5 gate)

- All 5 phases merged into `feat/thinking-widget-v2` (or rebased target).
- Targeted test runs (`tests/tui/test_plan_*.py` + `tests/agent/test_tool_batch_callback.py`) pass 100%.
- No regression in targeted runs for `test_thinking_widget_v2.py`, `test_tool_rendering.py`, `test_tool_panel.py`, `test_sub_agent_panel.py`, `test_usage_overlay_chart.py`.
- Help overlay shows `F9  Plan panel`.
- Docs: SKILL.md `Recent changes` entry added; ROADMAP entry for R1 marked DONE.
- Perf: `test_plan_panel_perf.py` asserts < 60 Static.update calls per 20-tool turn; asserts < 1ms median `watch_planned_calls` runtime.
- Manual smoke: a 5-tool `terminal + read_file + terminal + write_file + terminal` turn shows Now/Next/Done transitions correctly in all 4 skins at `COLUMNS=120` and `COLUMNS=80`.
- Shape-B fallback path tested manually with a provider stub that omits `tool_batch_callback`.

---

## 9. File-touch summary

**New source files (2):**

- `hermes_cli/tui/plan_types.py`
- `hermes_cli/tui/widgets/plan_panel.py`

**New test files (12):**

- `tests/tui/test_plan_types.py`, `test_plan_state_transitions.py`, `test_plan_panel.py`, `test_plan_panel_narrow.py`, `test_plan_panel_collapse.py`, `test_plan_panel_budget.py`, `test_plan_panel_usage_link.py`, `test_plan_panel_nested.py`, `test_plan_panel_perf.py`, `test_help_overlay_plan_entry.py`, `test_thinking_plan_coexistence.py`
- `tests/agent/test_tool_batch_callback.py`

**Modified files (~8):**

- `hermes_cli/tui/app.py` — reactives + compose.
- `hermes_cli/tui/_app_tool_rendering.py` — three new methods.
- `hermes_cli/tui/_app_key_handler.py` — `F9`.
- `hermes_cli/tui/hermes.tcss` — two new vars + `PlanPanel` rules.
- `hermes_cli/tui/theme_manager.py` — `COMPONENT_VAR_DEFAULTS`.
- `skins/*.yaml` (×4 — `skins/` is repo-root-adjacent, not under `hermes_cli/tui/`) — add new vars to catppuccin.yaml, matrix.yaml, solarized-dark.yaml, tokyo-night.yaml.
- `cli.py` — `_on_tool_batch`, `_on_tool_start` / `_on_tool_complete` additions.
- `run_agent.py` — `tool_batch_callback` plumbing.

No deletions. No renames.

---

*End of spec. Ready for review loop (see MEMORY: *Spec review process* — iterate until 0 issues / 10/10).*
