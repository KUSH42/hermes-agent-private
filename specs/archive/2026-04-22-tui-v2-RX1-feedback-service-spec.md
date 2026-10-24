# TUI v2 — RX1: Unify Feedback / Flash Service

**Date:** 2026-04-22
**Parent proposal:** `/home/xush/.hermes/2026-04-22-tui-redesign-v2.md`
**Status:** IMPLEMENTED
**Scope:** `hermes_cli/tui/` — consolidate 7+ ad-hoc flash implementations behind a single `FeedbackService`.
**Non-goal:** no code in this document; flash copy/tone/visual design untouched; HintBar is not merged with StatusBar chips.

---

## 1. Motivation and evidence

Every recent audit keeps catching the same class of bug: flashes are racy, their timers are not cancellable, their restore functions close over stale values, and their lifecycle is entangled with agent-running transitions. There is no owner. Each widget rolled its own.

Concrete citations:

- **full2 D3 (P1)** — `_flash_hint` overwrite race. `app.py` `_flash_hint()` captures `prior = bar.hint` at call time and schedules a `set_timer(..., lambda: setattr(bar, "hint", prior))`. A second `_flash_hint("B", 3.0)` arriving 0.2s after `_flash_hint("A", 5.0)` still lets A's timer fire at 5.0s and overwrite B. (spec `tui-ux-audit-full2-spec.md` lines 462–492.)
- **full2 D5 (P2)** — lambda capture creates a reference cycle. Timers aren't cancelled when a new flash fires; they accumulate in long sessions. (same spec, 526–538.)
- **full E3 (P1)** — `watch_agent_running(False)` unconditionally clears `HintBar.hint`, erasing an in-progress flash. Partial fix committed (`_flash_hint_expires` guard, `app.py:1300`), but it only covers the HintBar channel; no general lifecycle hook. (spec `tui-ux-audit-full-spec.md` lines 500–538.)
- **pass9 A1 (P1)** — `CodeBlockFooter` copy had *no* flash at all; added `flash_copy` with its own `_copy_flash_timer` and `_restore_copy`. Yet another private implementation. (spec `tui-ux-audit-pass9-spec.md` lines 16–20, 277–303.)
- **pass9 A2 (P1)** — `'r'` rerun was silent; required a *new* `flash_rerun()` on ToolHeaderBar with its own 600ms timer and `_restore_after_rerun`. (same spec, 21–24, 305–336.)
- **pass10 §10 (systemic)** — audit recommends "replace bare `except: pass` with `_flash_header('…failed')` pattern" across `tool_panel.py`, `_header.py`, `_block.py`, via a `ToolPanel._safe()` helper. That helper is re-inventing channel 3 of a feedback service. (spec `2026-04-22-tool-ux-audit-pass10-spec.md` lines 396–401.)

The pattern is unmistakable: each audit re-discovers flash-feedback bugs, patches one site, and leaves the rest. RX1 is the strategic fix.

---

## 2. Verify: current state inventory

The following enumerates every flash-capable surface in `hermes_cli/tui/` as of commit `c330aada` (feat/thinking-widget-v2 worktree). Each row documents timer owner, cancel logic, restore logic, priority, and known bugs.

### 2.1 HintBar channel (app-level)

| Field | Value |
|---|---|
| Entry point | `_ThemeMixin._flash_hint(self, text, duration=1.5)` at `_app_theme.py:155–183` |
| Timer owner | `HermesApp._flash_hint_timer` (app.py:493), `HermesApp._flash_hint_expires` (app.py:491) |
| Cancel | New flash stops prior timer (lines 160–165). Added **after** D3/D5 — earlier version had no cancel. |
| Restore closure | `_restore()` inner function captures `prior` by closure (line 173). `prior` is read from `bar.hint` on the first call, then reused via `self._flash_hint_prior` on subsequent calls. |
| Priority | None. FIFO by caller. Last-write-wins for content; duration isn't considered. |
| Lifecycle entanglement | `watch_agent_running(False)` clears `HintBar.hint` unless `monotonic() >= _flash_hint_expires`. E3 fix is *defensive*, not architectural. |
| Call sites | ~55+ (grep `_flash_hint`): `_app_commands.py` (33), `_app_watchers.py` (5), `_app_key_handler.py` (2), `_app_context_menu.py` (10+), `_app_sessions.py` (3 via `call_from_thread`), `tools_overlay.py` (7). |
| Bugs fixed but locally | D3 (overwrite race) fixed Apr 2026 in this mixin; D5 (ref cycle) partially fixed. |

### 2.2 ToolHeader channel (per-widget)

| Field | Value |
|---|---|
| Entry points | `ToolHeader.flash_copy()` (`tool_blocks/_header.py:359`), `flash_success()` (368), `flash_error()` (372). All three use CSS class toggling (`_copy_flash` bool + `--flash-success`/`--flash-error` classes); they do **not** use the `_flash_msg`/`_flash_expires`/`_flash_tone` fields (those belong to the §2.3 ToolPanel channel). |
| Timer owner | Each method calls `self.set_timer(...)` without holding the handle; no cancellation. `flash_copy` uses 1.5s via `_end_flash`; `flash_success/error` use 0.45s via `lambda: self.remove_class(...)`. |
| Restore | `_end_flash` (`_header.py:364–366`) clears `_copy_flash` bool and calls `refresh()`; `flash_success/error` use inline lambdas that remove the CSS class. |
| Priority | None. A later `flash_error` overlaps `flash_copy` and whichever restore fires last wins. |
| Bugs | No cancel → the D5 lambda-capture class of bug exists here too. Not audited. |
| Note | `flash_rerun` (referenced in pass9 spec) was never merged into the current codebase. §4 Phase B and §8c traceability table references to `flash_rerun` are accordingly removed. |

### 2.3 ToolPanel header-message channel

| Field | Value |
|---|---|
| Entry points | `ToolPanel._flash_header(self, msg, tone="success")` at `tool_panel.py:1036–1045` (the wrapper). **Also**: a direct write at `tool_panel.py:880–881` — `header._flash_msg = "done"; header._flash_expires = monotonic() + 0.5` — which bypasses `_flash_header()` entirely and has *no timer* (expiry checked only by `_render_v4`'s `now < _flash_expires` guard). Phase B must wrap both sites. |
| Fields written | `header._flash_msg` (`_header.py:85`), `header._flash_tone` (`_header.py:108`), `header._flash_expires` (`_header.py:86`). These are distinct from §2.2's `_copy_flash` bool. |
| Mechanism | `_flash_header` writes the three fields, then `self.set_timer(1.2, lambda: setattr(header, "_flash_msg", None) or header.refresh())`. The direct write at line 880 sets 0.5s expiry with no timer at all — relies purely on `_render_v4` checking `now < _flash_expires`. |
| Cancel | None. A second `_flash_header` before the first's 1.2s timer fires leaves **two** timers pending. The second sets new fields, and the first timer later nulls them. D3-equivalent race. |
| Priority | None. Pass10 §10 wants to reuse this pattern broadly — which scales the race. |
| Tone | `"success"`, `"error"`, `"accent"` — but the `_render_v4` flash-style dict is missing the `"accent"` key (pass10 line 286). Indicates that tone-knowledge is also duplicated. |

### 2.4 CodeBlockFooter channel

| Field | Value |
|---|---|
| Entry | `CodeBlockFooter.flash_copy(self, flash_label="✓ Copied", duration=1.5)` at `widgets/code_blocks.py:87–99`. |
| Timer owner | `self._copy_flash_timer` (line 65). Cancels prior timer on new call (89–93). |
| Restore | `_restore_copy` clears class + label (101–105). |
| Priority | None. |
| Good hygiene | This one cancels — it is the local best practice. But the restore-copy-label field `_copy_original` (66) is set once in `set_actions`; if `set_actions` is called during a pending flash, the restore value becomes stale (similar to D3). Not currently exercised. |

### 2.5 StreamingCodeBlock channel

| Field | Value |
|---|---|
| Entry | `StreamingCodeBlock.flash_copy()` at `widgets/code_blocks.py:361`. Uses `_copy_flash` bool + `--copy-flash` class. |
| Timer owner | Implicit — delegates to `CodeBlockFooter` above; but also sets its own class. Unclear ownership. |

### 2.6 Session notification channel

| Field | Value |
|---|---|
| Entry | `session_widgets.py` — `_SessionNotification` (line 439 comment: "Does NOT use `_flash_hint_expires` — independent timer"). |
| Ownership | Own widget, own timer. Acknowledges it is deliberately separate. |
| Scope | Cross-session notify; different UX (dock bottom floating). Treat as a separate channel; service should expose it but not force single-widget reuse. |

### 2.7 `_flash_sessions_max` shim

`_SessionsMixin._flash_sessions_max()` at `_app_sessions.py:132–134` is a one-line alias that calls `_flash_hint`. Proof that "add a new flash" already means "add a new method"; service should subsume.

### 2.8 Count

7 distinct flash implementations (§2.7 `_flash_sessions_max` is a call-site shim, not a new mechanism — the 7 includes it for completeness as a symptom). ~200+ call sites (grep: 190 with `_flash`/`flash_` in non-test code). Four of the seven have no cancel. Six of the seven have no priority. All seven restore via ad-hoc logic (inner closure, bound method, lambda, field reset, class toggle). The undocumented direct write at `tool_panel.py:880` is a hidden eighth call pattern (no wrapper, no timer) that must be migrated in Phase B.

---

## 3. Design — `FeedbackService`

### 3.1 Placement

New module: `hermes_cli/tui/services/feedback.py`. Registered on `HermesApp` as `self.feedback: FeedbackService` inside `__init__`, alongside the other R4 services. RX1 is explicitly one of the R4 services; see §8.

### 3.2 Public surface

Conceptual API (signatures only — no code):

- `feedback.flash(channel, message, *, duration=2.0, priority=NORMAL, tone="info", on_expire=None, key=None) -> FlashHandle`
- `feedback.cancel(channel, key=None) -> bool`
- `feedback.cancel_all(channel=None) -> int`
- `feedback.peek(channel) -> FlashState | None`
- `feedback.register_channel(name, adapter: ChannelAdapter) -> None`

`FlashHandle` is an opaque object returned to callers that want to cancel their own flash without touching the channel. Holding it does not extend lifetime. Public attributes: `.displayed: bool` — `True` if the flash was actually applied to the channel; `False` if it was blocked by a higher-priority active flash (§3.5).

### 3.3 Data model

Central state per active flash (`FlashState`):

- `id: str` — unique identifier (e.g. auto-incrementing counter as string). Stable for the lifetime of the flash; captured by the one service-internal lambda in §8a.
- `channel: str` — `"hint-bar"`, `"tool-header"`, `"code-footer"`, or `"tool-header::<block-id>"`, etc.
- `message: str`
- `duration: float`
- `priority: int` — `LOW=0`, `NORMAL=10`, `WARN=20`, `ERROR=30`, `CRITICAL=40`. Higher preempts lower.
- `tone: str` — passthrough to adapter (`info`, `success`, `warn`, `error`, `accent`).
- `expires_at: float` — monotonic.
- `key: str | None` — optional dedupe / replace key within a channel (e.g. `"copy"` so a second copy flash replaces the first regardless of priority). No `restore_fn` field — restore is always delegated to the channel's adapter (§3.4/§3.8); callers never supply their own restore.
- `token: CancelToken | None` — wraps the `Scheduler`-returned cancel token (§8a). Never a raw Textual `Timer`; never a lambda closing over mutable state. `None` between construction and first `scheduler.after()` call.

### 3.4 Channels and adapters

Each channel is registered with a `ChannelAdapter` — a small object with two bound methods:

- `apply(state: FlashState) -> None` — write the message into the target widget (`HintBar.hint = ...`, `header._flash_msg = ...`, `footer._copy.update(...)`).
- `restore() -> None` — return the widget to its resting state.

The adapter owns *how* to paint; the service owns *when* to paint and *how long*. No adapter owns a timer.

Initial channels (registered during `HermesApp.__init__` or in each service's `__init__` under R4):

| Channel | Adapter target | Resting state source |
|---|---|---|
| `hint-bar` | `HintBar` widget | `app._default_hint_text()` (new helper), not a closure snapshot |
| `tool-header::<block-id>` | `ToolHeader` widget (per-block, registered when block mounts) | header's normal render |
| `code-footer::<block-id>` | `CodeBlockFooter` widget (per-block, registered when footer mounts) | `_copy_original` field |

`session-notify` is **not** an initial channel (see §9 open question, resolved as Option B). The `_SessionNotification` widget retains its own independent timer. `feedback.notify_session(...)` is a thin convenience wrapper that delegates to the widget directly, not a full channel registration.

Note: per-block channel adapters hold a widget reference. When a `ToolPanel` or `CodeBlockFooter` unmounts, Phase C's `on_unmount` hook calls `self.app.feedback.deregister_channel(channel_id)` which cancels any active flash (reason `UNMOUNTED`) **and** removes the adapter from the registry, preventing a stale widget reference from lingering.

Widgets under `tools_overlay.py` and `_app_context_menu.py` continue to use `hint-bar` — they don't get their own channel. The per-widget channels are *widget classes that visibly display a flash on themselves*, not callers.

### 3.5 Priority semantics

A `flash(channel, ..., priority=P1)` request on a channel currently displaying priority `P0`:

- If `P1 > P0` → preempt. Cancel the current timer, apply the new flash, set up a new timer. When the new flash expires, the service does **not** revive the preempted lower-priority flash — they are not queued.
- If `P1 == P0` → replace (last-write-wins at equal priority, preserves today's feel).
- If `P1 < P0` → ignored; existing flash continues. `flash()` returns a handle whose `.displayed` attribute is `False`.

Equal-priority replace uses the same preempt mechanics — the prior timer is cancelled, the prior restore never fires. This is the core fix for D3.

`key=` provides a special case: a flash with the same `(channel, key)` always replaces its predecessor regardless of priority. Used for "a given action always shows its own feedback" (e.g., `flash("hint-bar", ..., key="copy")`).

### 3.6 Cancellation contract

Four invariants:

- **I1 (cancel stops timer).** `cancel()` must call `state.token.stop()` and drop the reference.
- **I2 (no restore after cancel).** The restore function for a cancelled flash never runs. The service achieves this by owning the timer; the restore is invoked from *inside* a service method, not from a lambda registered with `set_timer`.
- **I3 (preempt == cancel-then-apply).** A preempted flash runs I1+I2; no restore of the preempted flash runs. Callers that care about "I was interrupted" subscribe via `on_expire(reason: ExpireReason)` where `reason ∈ {NATURAL, CANCELLED, PREEMPTED, UNMOUNTED}`.
- **I4 (no restore after service shutdown).** On app shutdown or service reset, `cancel_all()` runs with reason `UNMOUNTED`; adapters are not called.

### 3.7 Lifecycle integration (fixes E3)

Today `watch_agent_running(False)` in `app.py:1300` checks `_flash_hint_expires` to avoid clobbering a timed flash. That's a single-channel hack. The service generalises it:

- `watch_agent_running(False)` calls `self.feedback.on_agent_idle()` instead of touching `HintBar.hint` directly.
- `feedback.on_agent_idle()` walks channels registered as "agent-lifecycle-aware" (default: `hint-bar`). For each such channel, if a flash is active it is left alone; if no flash is active, the adapter's `restore()` is called to set the resting state.
- Similarly for `on_agent_active()`, `on_turn_start()`, `on_session_switch()`.

This ties directly into the "R4 lifecycle hooks" concept: the service becomes a consumer of lifecycle events rather than being interrupted by them. Note: the exact lifecycle-hook surface is the subject of a separate spec (RX4 if promoted). RX1 need only commit to *having* a hook call; its exact signature can evolve.

### 3.8 No lambda capture

All restore callbacks are bound methods on the service, parameterised by `FlashState.id`:

- `service._on_expire(flash_id)` — resolve to `FlashState`, call adapter `restore()`, fire `on_expire(NATURAL)`, drop state.
- No inner function captures `prior` or `bar`. `bar` is looked up via the adapter each time.

Stale-value risk is eliminated because the "resting state" is *not* snapshotted at flash-time — it is re-derived at restore-time from `adapter.restore()`. This also fixes the `_copy_original` staleness risk in §2.4.

---

## 4. Migration plan (phased, shippable)

### Phase A — build service beside existing flashes

- Add `services/feedback.py`, adapters for `hint-bar`, `tool-header::<id>`, `code-footer::<id>`. Session-notify is Option B (not a full adapter).
- Register on `HermesApp.__init__`. No existing call sites touched.
- Unit-test the service in isolation (§5).
- Ship. No behaviour change.

### Phase B — adapter layer preserves old signatures

- `_ThemeMixin._flash_hint(text, duration)` becomes a 3-line forwarder: `self.feedback.flash("hint-bar", text, duration=duration, priority=NORMAL, key="hint")`.
- `ToolPanel._flash_header(msg, tone)` → `self.feedback.flash(f"tool-header::{self.id}", msg, duration=1.2, tone=tone, priority=NORMAL)`.
- `CodeBlockFooter.flash_copy(label, duration)` → `self.app.feedback.flash(f"code-footer::{self.id}", label, duration=duration, key="copy")`.
- `ToolHeader.flash_copy/flash_success/flash_error` → each forwards to the `tool-header::<id>` channel with appropriate tone + priority. (`flash_rerun` was never merged into the current codebase and is not listed here.)
- The direct write at `tool_panel.py:880` (`header._flash_msg = "done"; header._flash_expires = ...`) is replaced with a `feedback.flash(f"tool-header::{self.id}", "done", duration=0.5, tone="success")` call — this is the one Phase B migration that requires touching a call site that bypassed `_flash_header()`.
- `_flash_sessions_max` unchanged (already an alias for `_flash_hint`).
- No call sites change. `# type: ignore[attr-defined]` patterns on `self._flash_hint` survive.
- Ship. Behaviour improves (cancellation, priority) without touching callers.

### Phase C — delete per-widget timer logic

- Remove `_copy_flash_timer`, `_copy_original` snapshot logic, `_flash_hint_timer`, `_flash_hint_expires`, `_flash_hint_prior` fields. The service owns them.
- Remove `_restore_copy`, `_end_flash`, and the ad-hoc lambdas in `flash_success`/`flash_error`. (`_restore_after_rerun` was never merged; nothing to remove.)
- Remove the E3 guard in `watch_agent_running` — replaced by `on_agent_idle` hook.
- `_app_theme.py:155–183` shrinks from ~30 lines to ~3.
- Audit & fix: pass10 §10 systemic bare-`except: pass` replacement now calls `self.app.feedback.flash(...)` directly — no new `_safe()` helper needed.
- Ship. Each deletion is a separate commit so a regression is bisectable to one channel.

### Phase D (optional) — `FlashService`-aware widget mixin

- Add `FeedbackMixin` with convenience methods `self.flash_here(msg, **kw)` that pick the widget's registered channel. Opt-in; adoption can be gradual.

Phases A, B, C each pass their targeted test files and ship independently. Never run `python -m pytest tests/tui/` — the full suite exceeds 16 minutes. Targeted test commands per phase are in §10.

---

## 5. Test plan — service is a plain class

The service must be testable without running Textual. No `App` subclass, no `run_test`, no `pilot`. Adapters are replaced with `FakeAdapter` that records `apply`/`restore` calls.

### 5.1 Unit tests (target: ~15)

1. **T1 — basic flash applies then restores.** `flash("c1", "hi", duration=0.5)`; advance clock; `apply` called with `"hi"`; after 0.5s `restore` called.
2. **T2 — second flash at equal priority cancels first timer.** `flash("c1", "A", 1.0)`; advance 0.2s; `flash("c1", "B", 1.0)`; advance past 1.0s from A's start. `restore` called exactly once, after B's expiry. Prevents D3.
3. **T3 — preempted flash's restore does not run.** T2 variant; assert `on_expire(PREEMPTED)` fires for A, `on_expire(NATURAL)` fires for B, and restore is not double-called.
4. **T4 — cancel() stops the timer.** `flash("c1", "A", 5.0)`; `cancel("c1")`; advance 10s. `restore` called once at cancel time; `on_expire(CANCELLED)` fires; no further calls.
5. **T5 — higher priority preempts lower.** `flash("c1", "info", priority=NORMAL, duration=5)`; `flash("c1", "err", priority=ERROR, duration=1)`; advance. `ERROR` message is applied; at 1s `restore` called; `info` is not resurrected.
6. **T6 — lower priority blocked.** Reverse: ERROR active, NORMAL flash request. `apply` not called for NORMAL; handle `.displayed == False`; ERROR continues to its natural expiry.
7. **T7 — channels are isolated.** `flash("c1", "A")` and `flash("c2", "B")` run concurrently without interference.
8. **T8 — cancel on unmount.** `feedback.shutdown()` / `cancel_all()` stops all timers and fires `on_expire(UNMOUNTED)`; no `restore` called on adapters.
9. **T9 — key replaces regardless of priority.** High-prio ERROR active; same-`key` low-prio flash replaces it (explicit caller intent).
10. **T10 — `peek` reflects active state.** Before/after flash/cancel.
11. **T11 — `on_agent_idle` does not clear an active flash.** Analogue of E3: with active flash on `hint-bar`, calling `on_agent_idle()` is a no-op for the flash.
12. **T12 — `on_agent_idle` restores resting state when no flash active.** Calls adapter `restore()`.
13. **T13 — no reference cycle.** Create 1000 flashes, each preempted; after last expires, gc; assert service has no lingering `FlashState` references. Prevents D5.
14. **T14 — restore pulls live resting state.** Adapter's `restore()` is called; it returns whatever the *current* resting-value source says, not a snapshot from flash-time. Prevents `_copy_original` staleness.
15. **T15 — `cancel_all(channel="c1")` leaves other channels.** Two channels, each with active flash; selective cancel.

Optional integration tests (under `tests/tui/`, uses `run_test`):

- **I1** — `HermesApp` with real `HintBar`: two rapid `_flash_hint` calls, assert B's message survives for its full duration. Regression test for D3.
- **I2** — `_flash_header` preempted by `_flash_header("error", tone="error")`: assert error wins and is visible for full duration.
- **I3** — `watch_agent_running(False)` with active flash: flash survives.

### 5.2 Test fixtures

- `FakeAdapter` records tuples `(event, channel, message)` plus current resting value.
- `FakeScheduler` (named consistently with §8a) holds a sorted list of `(fire_at, cb, token)`. Test drives time forward with `scheduler.advance(dt)`. When clock passes `fire_at`, `cb` is called synchronously; if `token.stopped` is `True`, `cb` is dropped. The service receives the `FakeScheduler` via constructor injection and calls `scheduler.after(delay, cb) -> CancelToken` — no Textual `set_timer` is involved.
- `FakeCancelToken` is the test-side `CancelToken` returned by `FakeScheduler.after()`; `.stop()` sets `token.stopped = True`.

This scheduler abstraction is the key to testability and is the service's single Textual dependency. Do not name the test fixture `FakeClock` or `FakeTimer` — use `FakeScheduler` and `FakeCancelToken` to stay consistent with §8a terminology.

---

## 6. Gotchas

All from the TUI skill (`~/.claude/skills/tui-development/SKILL.md`) and codebase memory.

- **`set_timer` vs `call_later`.** Textual 8.x `call_later` has no delay parameter. The service must use `set_timer` (app.set_timer, widget.set_timer). Adapters that run inside a widget pass the widget; otherwise the service uses `self._app.set_timer`. Do not migrate any existing `set_timer` call to `call_later`.
- **Mixin self-reference.** Existing `_flash_hint` call sites use `self._flash_hint(...)  # type: ignore[attr-defined]`. The Phase B forwarder on `_ThemeMixin` preserves this signature so the `type: ignore` remains valid. The service itself is accessed as `self.app.feedback` inside widgets and `self.feedback` on `HermesApp`.
- **AnimationClock divisor.** Irrelevant to the service, but if an adapter for ThinkingWidget-style surfaces is added later, clamp divisors >= 1.
- **Widget unmount during pending flash.** Widgets can unmount before a timer fires. Adapters must check `widget.is_attached` (or `is_mounted`) in `apply` and `restore`; if False, the service treats it as `on_expire(UNMOUNTED)` and stops. Phase C adds a `Widget.on_unmount` hook that calls `self.app.feedback.cancel(self._feedback_channel)` where applicable.
- **Thread-safety.** Several flash call sites are under `call_from_thread` (e.g. `_app_sessions.py:272`). The service API must be called from the event loop only; threads continue to route through `call_from_thread(self._flash_hint, ...)` which lands in the Phase B forwarder.
- **`HERMES_DETERMINISTIC`.** CI path: service still fires callbacks synchronously via `FakeClock`, but the production adapter should respect the env var if visual-only flashes should be suppressed in deterministic test runs (out of scope; flag in design review).
- **`_flash_hint_expires` removal.** Any external tooling that reads this attribute (should not exist — internal) breaks. Grep audit confirms 2 readers, both in `app.py`, both replaced in Phase C.
- **`_SessionNotification`** has its own widget and its own independent timer. Phase B registers `session-notify` channel but keeps the widget's existing timer API. Full integration deferred.

---

## 7. Non-goals

- **No flash copy/tone/visual redesign.** Durations, messages, emoji glyphs, tones, colors are all unchanged. RX1 is architectural.
- **No merging HintBar and StatusBar chips.** They remain distinct widgets with distinct channels.
- **No queueing.** Preempted flashes are dropped, not queued for later display. (Could be a future extension; not in RX1.)
- **No new flash surfaces.** Phases A and B add no new flash call sites; they only route existing ones through the service. Phase C replaces bare `except: pass` noise with `feedback.flash(...)` — these are not new *surfaces*, they are fixing previously-silent failure paths that should always have had feedback. Phase C is a cleanup pass, not a feature addition.
- **No overlay-level feedback.** Overlays already have their own hint patterns; the service is only for ephemeral line-level feedback.

---

## 8. Integration with R4 (services refactor)

R4 (parent proposal lines 152–173) proposes `HermesApp.__init__` holding references to plain service classes: `self.io = IOService(self)`, `self.tools = ToolRenderingService(self)`, etc.

`FeedbackService` is one such service. Compatibility requirements:

- **Construction order.** `FeedbackService` depends only on `App.set_timer` (via injected `Scheduler`) and widget queries. No dependency on `io`, `tools`, `browse`, etc. Construct it *early* so other services can register channels in their own `__init__`.
- **Channel registration by service.** `SessionsService` registers `session-notify`. `ToolRenderingService` registers `tool-header::*` (wildcard via block id). `ThemeService` registers `hint-bar`. Each service owns its adapter.
- **Lifecycle hook API.** `FeedbackService` exposes `on_agent_idle / on_agent_active / on_turn_start / on_session_switch` — other services call these from their own watchers. No direct coupling to `HermesApp.watch_agent_running`.
- **Shutdown order.** `FeedbackService.shutdown()` runs *before* other services tear down their widgets (otherwise cancel-on-unmount races). App shutdown protocol: `app._shutdown_services()` calls services in reverse registration order with `feedback` registered first → torn down last. Document in R4.
- **Testing.** R4 expects one test file per service; `tests/tui/services/test_feedback_service.py` hosts T1–T15 above.

If R4 is not adopted, RX1 still stands — the service can be constructed on `HermesApp.__init__` directly, bypassing the `services/` package. In that case the module lives at `hermes_cli/tui/feedback_service.py`.

---

## 8a. Scheduler protocol (the one Textual seam)

The service's only Textual dependency is scheduling delayed callbacks. Everything else (querying widgets, reading reactive values) happens inside adapters. This boundary is load-bearing for testability.

**Protocol**

`Scheduler` exposes one method: `after(delay: float, cb: Callable[[], None]) -> CancelToken`. `CancelToken` has `.stop()`. Nothing else.

**Production implementation** wraps `app.set_timer`. `CancelToken` wraps the returned `Timer` and delegates `.stop()`. Any Textual-side cleanup (reference removal) is done inside `CancelToken.stop()`.

**Test implementation** (`FakeScheduler`) holds a sorted list of `(fire_at, cb, token)`. Test drives a clock forward with `advance(dt)`. When clock passes `fire_at`, `cb` is called synchronously; if `token.stopped` is True, `cb` is dropped.

**Why this matters**

Every prior flash bug came from timer-handle management being spread across call sites. Centralising to one protocol with exactly two operations (`after`, `stop`) makes the whole reasoning local to `FeedbackService`. Adapters never touch timers; widgets never touch timers; the test layer never touches Textual.

**What the service does with the protocol**

On `flash()`:
1. Resolve or create channel state.
2. Run preemption logic (§3.5): if preempting, call `state.token.stop()`, synthesise `on_expire(PREEMPTED)`, drop state.
3. Create new `FlashState` (with a new unique `id: str`, monotonic expiry, `token=None`).
4. Call `adapter.apply(state)`. If `ChannelUnmountedError` is raised (internal to `services/feedback.py`; not exported), treat as `on_expire(UNMOUNTED)`, drop state, return a handle with `.displayed = False`.
5. Call `token = self._scheduler.after(duration, lambda: self._on_expire(state.id))`. This is the *only* lambda in the service, and it captures the primitive `state.id` string (stable for the lifetime of that flash), not a closure over mutable state.
6. Store `state.token = token`.

On `_on_expire(flash_id)`:
1. Look up state by id; if missing, return (cancelled by another code path — I2).
2. Call `adapter.restore()`.
3. Fire `state.on_expire(NATURAL)` if registered.
4. Drop state from channel.

---

## 8b. Adapter contract (expanded)

An adapter is a plain class with three responsibilities:

- **Resolve target widget.** Usually `self._app.query_one(Foo)` or `self._widget` if the adapter was constructed with a widget handle (per-block case).
- **Apply flash.** Write the flash message / tone into whatever widget state drives rendering. May be a reactive (`HintBar.hint = ...`), a field plus `refresh()` (`header._flash_msg = ...; header.refresh()`), or a child widget's `.update()` (`footer._copy.update(label)`).
- **Restore.** Undo the apply. Must be idempotent: calling `restore()` twice with no intervening `apply()` is a no-op.

Adapters do *not*:
- Schedule timers.
- Track priority.
- Know about other channels.
- Hold references to `FlashState` (they receive it only as a read-only argument to `apply`).

**Widget lifecycle.**

`apply` must handle `widget.is_mounted == False` by raising `ChannelUnmountedError` (an internal exception class defined inside `services/feedback.py`; not part of the public API). The service catches this in step 4 of §8a, fires `on_expire(UNMOUNTED)`, drops state. `restore` must silently no-op on unmounted widgets (they don't need restoring; they're gone).

**Resting-state source.**

`restore` reads the resting value from the widget's live state each time. Never snapshot at `apply` time. For `HintBar` this means `HintBar` exposes a `_default_hint_text()` method that computes the current idle hint (based on `agent_running`, `browse_mode`, etc.). This helper already exists implicitly inside `_app_watchers.py:280`; Phase A makes it explicit.

For `CodeBlockFooter`, `restore` reads `self._widget._copy_original` — but `_copy_original` is a resting field, not a snapshot of an earlier flash, so staleness is not introduced.

---

## 8c. Bindings to specific audits (traceability)

| Audit | Item | Invariant / phase that fixes it |
|---|---|---|
| `tui-ux-audit-full2-spec.md` | D3 (overwrite race) | I1, I2, I3 — preempt cancels timer; restore never runs post-cancel. Regression: T2, T3, I1. |
| `tui-ux-audit-full2-spec.md` | D5 (ref cycle) | Service owns references; `_on_expire` drops state. No lambda capture of widgets. Regression: T13. |
| `tui-ux-audit-full-spec.md` | E3 (watch_agent_running clears flash) | Lifecycle hooks (§3.7); `on_agent_idle` is a no-op during active flash. Regression: T11, I3. |
| `tui-ux-audit-pass9-spec.md` | A1 (CodeBlockFooter silent copy) | `code-footer` channel; Phase B adapter already exists. |
| `tui-ux-audit-pass9-spec.md` | A2 (rerun silent) | `tool-header::*` channel with `key="rerun"`; `flash_rerun` was never merged, so no removal needed — Phase B simply ensures the rerun action calls `feedback.flash(...)` with `key="rerun"` directly. |
| `2026-04-22-tool-ux-audit-pass10-spec.md` | §10 systemic bare-except | Phase C; replace `except: pass` with direct `feedback.flash(...)` — no `_safe()` helper needed. |
| (implied by §2.3) | `_flash_header` double-timer race | Same as D3 via I1+I3. Not previously audited; fixed "for free". |

---

## 9. Risks and open questions

- **Risk: large-scale behaviour drift.** Phase B is a forwarder, but even a correctly-implemented service may change timing by a few ms. Integration tests I1–I3 are mandatory.
- **Risk: per-block tool-header/code-footer channel cardinality.** Potentially thousands of short-lived channels per long session. Mitigation: `FlashState` is garbage-collected when `on_expire` fires. Adapter registry entry is removed when `deregister_channel()` is called from `on_unmount` (Phase C) — this prevents adapters from holding stale widget references after ToolPanel/CodeBlockFooter removal. In Phase A/B before Phase C lands, adapters accumulate; this is acceptable because they are tiny and bounded by the number of tool calls in a session.
- **Question: priority of errors vs ongoing flashes.** Current code sometimes uses HintBar as an error surface (`set_status_error`) via `_flash_hint`. In the new model, `WARN` / `ERROR` priorities apply — but should `set_status_error` also set `status_error` reactive independently? Proposal: yes, it is two channels; error chip is a StatusBar reactive, and the flash is a secondary surface. Keep both, as today.
- **Question: should `key=` default to the caller's function name?** Tempting (auto-dedupe) but magic. Proposal: no; explicit keys only.
- **Question: do we need a visual "preempted" indicator?** Some UX guides want a subtle cue when an important message interrupts a minor one. Proposal: out of scope for RX1; revisit when ERROR-priority usage grows.
- **Question: does `session-notify` really fit?** Resolved as **Option B** (see §3.4). `_SessionNotification` keeps its own timer; `feedback.notify_session(...)` is a thin wrapper that delegates to the widget. Revisit if session-notify flash races become audited bugs.

---

## 10. Acceptance criteria

- Phase A: `services/feedback.py` exists, targeted run `python -m pytest tests/tui/services/test_feedback_service.py -x -q --override-ini="addopts="` passes all 15 unit tests. No production call site changed. Import check `python3 -c "from hermes_cli.tui.services.feedback import FeedbackService; print('OK')"` passes.
- Phase B: all `_flash_hint`, `_flash_header`, `flash_copy`, `flash_success`, `flash_error`, and the `tool_panel.py:880` direct write route through the service. Integration tests I1–I3 pass (`python -m pytest tests/tui/test_feedback_integration.py -x -q --override-ini="addopts="`). No widget's own timer field is removed yet.
- Phase C: per-widget timer fields deleted. `watch_agent_running` no longer reads `_flash_hint_expires`. Targeted runs for all modified modules pass. Mem/ref-cycle test T13 passes.
- Verified: D3 race has a regression test; D5 ref cycle has a regression test; E3 premature-clear has a regression test; each cites the originating audit.

---

## 11. Review checklist (for iterate-review-loop)

- [x] Every flash implementation in `hermes_cli/tui/` is enumerated in §2 with file + line — including the direct write at `tool_panel.py:880` and the note that `flash_rerun` was never merged.
- [x] §2.2 ToolHeader channel correctly lists only CSS-class-based flash fields; `_flash_msg`/`_flash_expires`/`_flash_tone` correctly placed in §2.3.
- [x] D3, D5, E3, pass9 A1/A2, pass10 §10 are each mapped to a specific invariant (I1–I4) or phase change (§8c).
- [x] No code in the spec (signatures and field descriptions only).
- [x] Priority model has explicit `==` / `<` / `>` semantics (§3.5).
- [x] `key=` semantics specified (§3.5).
- [x] Cancellation invariants I1–I4 listed (§3.6).
- [x] `on_expire` reasons `NATURAL / CANCELLED / PREEMPTED / UNMOUNTED` defined.
- [x] Lifecycle hooks named and their fix target (E3) cited.
- [x] Phases A/B/C each shippable independently.
- [x] R4 compatibility documented, plus standalone fallback.
- [x] Textual gotchas (`set_timer` vs `call_later`, unmount, `type: ignore`) addressed.
- [x] 15 unit tests enumerated with rationale to originating bug where applicable.
- [x] Non-goals explicit (copy/visual, HintBar/StatusBar merge, queueing, "no new flash *surfaces*").
- [x] Risks / open questions flagged for review; `session-notify` resolved to Option B explicitly.
- [x] `FlashState.id` field defined (§3.3); `restore_fn` removed; `token: CancelToken` replaces `timer_handle`.
- [x] `FlashHandle.displayed` attribute defined in §3.2.
- [x] `FakeScheduler`/`FakeCancelToken` terminology consistent between §5.2 and §8a.
- [x] Acceptance criteria use targeted test commands, not `pytest tests/tui/`.
- [x] Per-block adapter memory leak addressed (§9 risk + §3.4 `deregister_channel`).
- [x] `ChannelUnmountedError` scoped as internal to `services/feedback.py` (§8a, §8b).
