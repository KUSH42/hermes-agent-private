# Interrupt / Approval Overlay UX Audit — 2026-04-23

## Executive summary

The R3 consolidation into a single `InterruptOverlay` with variant renderers is structurally sound: one pre-mounted widget, FIFO queue, urgency border classes, adapter-built payloads. Layer ordering (`base overlay interrupt tooltip`) is correct and the diff-renderer reuse for approvals is a good call. **The biggest risk is semantic drift on resolution values**: Escape, Ctrl+C, countdown expiry, and `on_resolve("__cancel__")` each take different paths to the response queue, and for APPROVAL specifically these paths disagree — Escape puts `None`, Ctrl+C puts `"deny"`, timeout puts `"deny"`, overlay-dismiss puts `cancel_value=None`. An approval prompt is the single most consequential interaction in the app; the four dismiss paths must agree on what "user bailed" means. Second biggest risk: **preempted interrupts resume with a stale (often already-expired) deadline**, so an approval that was preempted by an undo can silently auto-deny the moment it resumes.

## Issues

### [C-1] Preempted interrupt resumes with stale/expired deadline — P0
**What:** `_activate` only sets `payload.deadline` when `deadline <= 0`. A preempted payload retains its original deadline from first activation; if the preempting interrupt (e.g. UNDO, 30 s) sits up longer than the remaining clarify/approval countdown, the resumed payload is already expired and `_tick_countdown` fires `dismiss_current("")` on the next tick — which routes through `_on_resolve("")` → for APPROVAL that's `timeout_value="deny"`.
**Why it matters:** User is interrupted by a preempting prompt, responds to it, looks back at the approval it interrupted, and watches it vanish into a silent deny. Data-loss-class: the agent now thinks the user denied a write they never saw.
**Evidence:** `hermes_cli/tui/overlays/interrupt.py:282-284` (guard `payload.deadline <= 0`); `hermes_cli/tui/overlays/_adapters.py:62-68` (`_adopt_state_deadline` copies the state's absolute epoch); preempt path `interrupt.py:233-241` queues `prior` untouched.
**Recommended fix:** On preempt-enqueue, stamp `prior.deadline = 0` (or snapshot `remaining_when_preempted` and rebase on resume). On `_activate`, if the payload was previously activated, reset the deadline from `countdown_s`. Also refresh the linked `state.deadline` via a small helper on the adapter so the legacy wire format stays in sync.

### [F-1] Four dismiss paths disagree on resolution value for APPROVAL — P0
**What:** Escape (app handler, `services/keys.py:233-239`) puts `None`. Ctrl+C (`keys.py:120-126`) puts `"deny"`. Countdown expiry (`interrupt.py:397`) puts `""` → adapter maps `timeout_value="deny"`. The overlay's own `action_dismiss` (`interrupt.py:257`) puts `"__cancel__"` → adapter `cancel_value=None`. So Escape = None, Ctrl+C = deny, expiry = deny, overlay-cancel = None.
**Why it matters:** The agent-side consumer cannot tell "user bailed" from "user denied" consistently. If `None` and `"deny"` have different downstream effects (retry vs. abort), the same user gesture produces different outcomes based on which path the key took.
**Evidence:** `services/keys.py:120-133, 233-246`; `overlays/_adapters.py:98-100` (`timeout_value="deny", cancel_value=None`).
**Recommended fix:** Define one canonical value per (kind, dismiss-reason) pair in the adapter, and route **all** dismiss paths through `InterruptOverlay.dismiss_current(...)`. Delete the direct `state.response_queue.put(...)` + `setattr(app, state_attr, None)` blocks in `keys.py` — they bypass the overlay and are the root cause. Priority binding on the overlay already intercepts Escape when visible, so those app-level blocks are partially dead code anyway (see F-3).

### [F-2] UNDO prompt advertises `[y]` / `[n]` but only Arrow+Enter works — P0
**What:** `_render_undo` prints `[y] Undo and retry   [n] Cancel`. The overlay routes only Up/Down/Enter through `select_choice`/`confirm_choice` (`services/keys.py:503-514`). Pressing literal `y` or `n` does nothing.
**Why it matters:** Contract violation. The prompt teaches a keybinding that doesn't exist. Undo is an emergency affordance; making users hunt for arrow keys defeats the point.
**Evidence:** `interrupt.py:634-655` (labels); `services/keys.py:503-514` (only arrow/enter dispatch).
**Recommended fix:** In `InterruptOverlay.on_key`, when `kind in {UNDO, CLARIFY, APPROVAL}`, accept single-character accelerators that match the first character of any choice id (`y`, `n`, `o` for once, `s` for session, `a` for always, `d` for deny) and call `dismiss_current(choice.id)`. Collision-check at payload build time.

### [G-1] replace=True swaps approval diff in place with no visual signal — P0
**What:** `watchers.on_approval_state` calls `ov.present(payload, replace=True)`. If the agent issues a second approval while the first is still pending (same kind → same-kind replace branch at `interrupt.py:226-232`), `_teardown_current` clears the body and `_activate` draws the new payload, no flash.
**Why it matters:** User may have Enter queued to approve approval #1. The diff content silently becomes approval #2, and Enter approves the wrong thing. High-blast-radius for write/exec approvals.
**Evidence:** `interrupt.py:226-232`; `services/watchers.py:341-363`.
**Recommended fix:** On same-kind replace, (a) briefly flash the border (`--flash` class for ~300 ms via `FeedbackService`), (b) reset `selected` to the safest choice (deny / cancel), and (c) ignore keypresses for ~200 ms after replace to eat any inflight Enter.

### [A-1] NEW_SESSION base / MERGE strategy buttons don't update visually on click — P1
**What:** `●` / `○` are baked into the initial button labels. `on_button_pressed` updates `self._ns_base` / `self._merge_strategy` but never reassigns labels or toggles `--selected-base` / `--selected-strategy` on the new/old buttons. After clicking "main", the UI still shows `● current branch`.
**Why it matters:** User cannot tell which option is active. They will click "Create" unsure of the base branch. Real risk of creating a branch off the wrong point.
**Evidence:** `interrupt.py:669-672, 694-697` (initial labels); `interrupt.py:717-732` (no visual sync).
**Recommended fix:** Extract a `_refresh_base_row()` / `_refresh_strategy_row()` that rewrites all button labels + classes from `_ns_base` / `_merge_strategy`. Call after every select.

### [B-1] Approval diff focus state has no visual indicator — P1
**What:** Tab cycles focus between the `#approval-diff` CopyableRichLog and the overlay root. Neither paints a visible focus ring; `CopyableRichLog` inherits Textual's default focus styling (a thin border) but the diff panel already has a `border: tall $primary 15%` at rest, so the focus delta is imperceptible.
**Why it matters:** Users learning Tab-to-scroll cannot tell when focus is in the diff vs. choice row.
**Evidence:** `interrupt.py:165-172` DEFAULT_CSS for `#approval-diff`; `services/keys.py:493-499` Tab cycle.
**Recommended fix:** Add `#approval-diff:focus { border: tall $accent 80%; }` and change choice-row text to dim when diff has focus (`_refresh_choice_static` on a reactive focused-pane flag). Also show a one-line hint under the diff when it is scrollable: `[Tab] to scroll · [Enter] confirms selection`.

### [D-1] SECRET urgency=info but SUDO=warn — P1
**What:** `make_secret_payload` sets `urgency="info"`; `make_sudo_payload` sets `urgency="warn"`. Both are masked-input variants asking for sensitive material.
**Why it matters:** Visual weight should match stakes. A secret prompt (API key, token) being rendered with the *calmest* border color teaches users that prompt is low-stakes.
**Evidence:** `overlays/_adapters.py:106-133`.
**Recommended fix:** Both should be `warn` at minimum. Reserve `info` for CLARIFY, `danger` for UNDO-with-uncommitted-work and for APPROVAL of destructive writes.

### [A-2] APPROVAL "always" / "deny" fire on first Enter — no destructive guard — P1
**What:** Selected choice resolves on Enter regardless of id. Choosing "always" grants permanent permission on a single keystroke.
**Why it matters:** "Always" is an order of magnitude more consequential than "once". A slipped Enter while "always" was selected as default is a write-access-forever event.
**Evidence:** `interrupt.py:800-807` (no guard); payloads built in `_adapters.py:87-103` take `state.selected` as-is.
**Recommended fix:** If `chosen.id in {"always", "session"}`, require double-Enter within 1.5 s (show `[Enter again to confirm 'always']` in the countdown strip). Alternative: force `selected=0` to always point at the safest (`once` or `deny`) at payload build time; the adapter currently trusts agent-side `state.selected`.

### [C-2] No queue-depth indicator — P1
**What:** `_queue` can hold arbitrary pending payloads; nothing in the rendered overlay signals "1 more waiting behind this".
**Why it matters:** User responds to an undo prompt, overlay advances to a queued approval they never saw coming. Surprise = mis-click.
**Evidence:** `interrupt.py:189, 242, 248-254`.
**Recommended fix:** When `len(self._queue) > 0`, append `  [+{n} queued]` to `border_subtitle` in `_activate`. On advance, flash that region so the user notices the transition.

### [C-3] No unbounded-queue safety valve — P1
**What:** `present(..., replace=False)` appends to `self._queue` with no cap. A buggy agent loop emitting approvals could grow the queue without bound; memory is negligible but UX is: user is trapped responding to a fire-hose.
**Why it matters:** There is no "dismiss all queued" affordance, and the user cannot exit until the queue drains (Ctrl+C only kills the current one via the direct `response_queue.put` path; the queue advances to the next).
**Evidence:** `interrupt.py:242`; `services/keys.py:120-133`.
**Recommended fix:** (a) Cap `len(self._queue)` at ~8; drop oldest and log. (b) Add `Ctrl+Shift+Esc` or similar to `dismiss_current` + clear queue (resolving each with its timeout_value). (c) Surface queue length as described in C-2.

### [D-2] Focus return after dismiss is inconsistent — P1
**What:** `on_clarify_state` / `on_approval_state` refocus `#input-area` only when `not agent_running and not command_running`. `on_sudo_state` / `on_secret_state` / `on_undo_state` do **not** refocus at all. `on_new_session` / `on_merge_confirm` have no state watcher — they resolve via button press which calls `app._create_new_session` / `_run_merge`, and focus restoration happens (or doesn't) inside those.
**Why it matters:** After a sudo prompt closes while the agent is still running, focus is stranded on the invisible overlay. Keystrokes go nowhere or to unexpected targets.
**Evidence:** `services/watchers.py:322-339, 341-363, 384-406, 435-457`.
**Recommended fix:** Consolidate a single `_post_interrupt_focus()` helper that: focus input if visible+enabled; else focus the currently-running tool's ToolPanel if present; else focus app root. Call unconditionally from every `on_*_state(None)` branch.

### [F-3] Overlay's priority Escape binding shadows app-level Escape handlers — P2
**What:** `InterruptOverlay.BINDINGS` declares `escape` with `priority=True`. When the overlay is mounted, the `action_dismiss` action fires before `keys.py` sees the key. The `for state_attr in ("approval_state", "clarify_state"): ... put(None) ...` blocks in `keys.py:233-246` are unreachable while the overlay is visible — they only run when state is set but overlay is not mounted/visible, which under R3 should never happen.
**Why it matters:** Dead code path masks F-1's real problem and creates two sources of truth for dismiss semantics.
**Evidence:** `interrupt.py:180-182`; `services/keys.py:233-246`.
**Recommended fix:** Delete the four state-attr dismiss blocks from the Escape handler. Let `action_dismiss` + adapter be the single path. Same audit for Ctrl+C (F-1).

### [E-1] Countdown shown only when `countdown_s > 0`; no urgency pulse near expiry on overlay border — P2
**What:** `_build_countdown_strip` switches bar color blue→orange→red as seconds drop, and adds `⚠` / `⚠⚠` glyphs. But the overlay border color is locked to the urgency class set at activation and never escalates.
**Why it matters:** Peripheral-vision signal is weak. User eyes-on-code misses the countdown strip; the border is static.
**Evidence:** `interrupt.py:131-160` (urgency classes), `interrupt.py:413-450` (strip).
**Recommended fix:** On `remaining <= 3`, `add_class("--urgency-danger")`; restore on payload change. Keep the static urgency as the floor (warn approval never drops below warn).

### [E-2] Countdown stops at 0 and dismisses — but `_tick_countdown` fires only on 1-second intervals; expiry can be delayed by up to 999 ms — P2
**What:** Timer is `set_interval(1.0, ...)`. `payload.expired` checks absolute epoch, so the dismiss fires on next tick, not at the epoch. Visual countdown shows `0s` for up to a second before dismiss.
**Why it matters:** Minor; users perceive the overlay as "hanging at 0".
**Evidence:** `interrupt.py:325-326, 390-398`.
**Recommended fix:** On activation, additionally `call_later(countdown_s, self._tick_countdown)` so the final tick fires at the exact deadline.

### [B-2] Diff panel uses `max-height: 16` — large diffs paginate invisibly — P2
**What:** `#approval-diff` caps at 16 rows with `overflow-y: auto`. No visible indicator that there's more above/below. CopyableRichLog scrollbars may or may not render depending on theme.
**Why it matters:** User approves based on visible portion, misses trailing changes.
**Evidence:** `interrupt.py:165-171`.
**Recommended fix:** Add a `n lines, showing X-Y` footer under the diff panel (compute from `diff_text.splitlines()` count and scroll offset). Bold when not all lines are visible.

### [G-2] Agent crash mid-approval: overlay persists until something calls `hide_if_kind` — P2
**What:** If the agent thread dies unexpectedly, `approval_state` reactive stays set (no watcher firing None), overlay stays visible, countdown eventually expires → `on_resolve("")` → `state.response_queue.put("deny")` into a queue nobody reads.
**Why it matters:** User is stuck staring at a prompt the agent will never consume, and the default-on-expiry is `deny` (see F-1) which is the safer direction, so not catastrophic, just slow.
**Evidence:** `overlays/_adapters.py:98-103`; agent lifecycle hooks in `services/lifecycle_hooks.py` (`on_agent_crash` — verify it clears `approval_state`).
**Recommended fix:** In the agent-crash lifecycle hook (RX4), iterate and clear all four state reactives and call `InterruptOverlay.dismiss_current("")`. Surface a HintBar error: `Agent crashed — interrupt cleared`.

### [G-3] No NEW_SESSION / MERGE_CONFIRM countdown — intentional but asymmetric with other variants — note
**What:** Both skip the tick path (`countdown_s=None`). This is called out in the spec as intentional.
**Recommendation:** Document in the overlay docstring's ¶4 that "session-flow kinds are intentionally untimed because they represent user-initiated flows rather than agent-driven interrupts" so future maintainers don't add countdowns thinking it's an omission.

## What's working well

- **Single pre-mounted overlay + variant dispatch** cleanly replaces the seven legacy widgets. Alias registration preserves `query_one(ClarifyWidget)` call sites without breaking tests.
- **Layer ordering** (`layers: base overlay interrupt tooltip` in `hermes.tcss:70`) correctly stacks interrupt above AnimConfigPanel/ConfigOverlay. **Leave as-is.**
- **DrawbrailleOverlay yields focus to visible InterruptOverlay** (`drawbraille_overlay.py:1787-1793`). This is the correct pattern and the model other focus-trapping widgets should follow.
- **Countdown bar lerp_color ramp** with discrete glyphs (`⚠`, `⚠⚠`) at 3 s and 1 s is good multi-modal urgency signalling. Keep the design; just extend it to the border (E-1).
- **FIFO + preempt semantics** (`preempt=True` inserts at queue front) is the right primitive. The bug is in deadline preservation (C-1), not the queue design.
- **DiffRenderer reuse for approval diffs** (`interrupt.py:533-549`) avoids a parallel diff renderer. Good.
- **`_adopt_state_deadline`** carrying the legacy epoch through to the overlay means the clock is authoritative on the agent side — right call; fix C-1 without abandoning this.
- **`call_after_refresh(self._activate, nxt)` on queue advance** (`interrupt.py:251-254, 273-276`) avoids DuplicateIds from AwaitRemove races. Load-bearing — keep.

## Open questions for the team

1. **Does the agent-side consumer treat `None` and `"deny"` the same for approvals?** If yes, F-1 is P1 polish, not P0. If no, F-1 is P0 data-loss. Confirm from the agent-loop side.
2. **"always"-scope is session or process?** Memory index says "once/session/always/deny". Is "always" persisted to disk across restarts? If so, the destructive-guard (A-2) is P0, not P1.
3. **Should preempted interrupts retain their original deadline (agent-authoritative) or rebase (user-authoritative)?** C-1's fix changes semantics. Pick a side.
4. **NEW_SESSION + MERGE_CONFIRM on top of an active APPROVAL — queue or preempt?** Current behavior is queue (they're presented via `replace=True` which only same-kind swaps, otherwise falls through to queue-append). Spec is silent on this. Session-flow interrupts are user-initiated so blocking until approval resolves may be correct; flag for explicit decision.
5. **Ctrl+C during approval = deny, during sudo = cancel-empty.** Is the asymmetry intentional (deny is a valid approval answer; sudo has no deny)? If so, document it in the overlay docstring. If not, fold both into `dismiss_current("__cancel__")` per F-1.
