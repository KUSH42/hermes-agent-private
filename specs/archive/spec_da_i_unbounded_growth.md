# Spec DA-I — Unbounded-growth audit + cache discipline

Status: **IMPLEMENTED**
Owner: app / services
Audit issues: M1, M2, M3, M4, M5 (overlap with DA-H)

## Problem

Long-lived TUI sessions accumulate state in containers with no eviction:

- **M1** `app.py:533` — `_emitted_guardrail_keys: set` adds `(code, tool_call_id)`
  tuples in `show_guardrail_banner`; never trimmed per turn.
- **M2** `app.py:524` / `services/browse.py:374-432` — `_browse_badge_widgets: list`
  capped at 200 inside `apply_browse_pips` (in browse.py) but only cleared on
  browse exit or `clear_browse_pips`. Retains refs to potentially-unmounted widgets.
- **M3** `services/feedback.py:309-310` — `_channels` / `_active` dicts have no
  auto-deregister on widget unmount; relies on every widget calling
  `deregister_channel` in `on_unmount`.
- **M4** `services/clipboard.py:56-69` — fresh `ThreadPoolExecutor` per
  `read_text()` call; resource churn (1 OS thread per ctrl+v paste).
- **M5** `app.py:2395-2406` — `get_css_variables()` allocates fresh dict every
  call; hot path (overlap with DA-H #7).

Also cross-cutting pattern #14: `_skin_consumers` (services/theme.py:41,
module-level list), `_emoji_mounts` counter only reset per turn,
`_active_streaming_blocks` (unaudited but same pattern).

## Acceptance criteria

1. **Per-turn key sets clear on turn boundary.** `_emitted_guardrail_keys`
   resets inside `ResponseFlowEngine.flush()` (`response_flow.py:~2083`) alongside
   the existing `_emoji_mounts` reset — this is the canonical turn-boundary site.
   (`on_turn_start` is fired via `self.hooks.fire("on_turn_start")` and is not a
   direct method; do not rely on it.) Document the chosen eviction point with a
   comment.
2. **`_browse_badge_widgets`** stores `WeakRef`s and prunes dead refs on each
   `apply_browse_pips` call.
3. **FeedbackService auto-deregister** on widget unmount: `register_channel`
   captures a `weakref.ref` to the widget; on each `flash()` call, prune
   channels whose widget ref is dead before dispatching.
4. **`ClipboardService.read_text`** reuses a single per-service
   `ThreadPoolExecutor` created in `__init__`; no new executor per call.
5. **`get_css_variables()` memoised** with invalidation on skin change.
   `watch_theme`, `_on_skin_changed`, and `ThemeChanged` do not exist in app.py.
   The canonical skin-change entry point is `ThemeService.apply_skin()` and
   `ThemeService.apply_named_skin()` in `services/theme.py`, both of which call
   `_refresh_runtime_skin_consumers()`. Add `app._css_variables_cache = None` at
   the top of `_refresh_runtime_skin_consumers()` to invalidate the cache on every
   skin change.
6. **`_skin_consumers` dead-entry pruning**: `refresh_skin_consumers()` in
   `services/theme.py` already dereferences `WeakMethod` entries and skips `None`
   (lines ~94-96). Verify this path is exercised on every skin broadcast and
   no stale non-WeakMethod callables accumulate. If module-level strong refs exist,
   migrate them to `WeakMethod` or remove them.
7. New invariant gate `test_invariants.py::test_no_unbounded_session_state`:
   - Heuristic AST sweep: any instance attribute in `HermesApp` / `*Service`
     whose type annotation is `set | dict | list` and is written via `.add` /
     `.append` / item-assignment in more than one method, but never read via
     `.clear()` / `.pop()` / item-delete — surface as warning (not hard fail)
     with a justification tag for legitimate growth.

## Files Changed

**Modified:**
- `hermes_cli/tui/app.py` — fix `_browse_badge_widgets` to store `WeakRef` (AC #2);
  memoize `get_css_variables()` (AC #5)
- `hermes_cli/tui/response_flow.py` — fix `_emitted_guardrail_keys` eviction in
  `flush()` via `self._panel.app` reference (AC #1)
- `hermes_cli/tui/services/feedback.py` — add `weakref.ref` capture in
  `register_channel`; add prune loop in `flash()` (AC #3)
- `hermes_cli/tui/services/clipboard.py` — move `ThreadPoolExecutor` to
  `__init__`; reuse in `read_text()` (AC #4)
- `hermes_cli/tui/services/theme.py` — add cache invalidation call in
  `_refresh_runtime_skin_consumers()` (AC #5); verify `_skin_consumers` all use
  WeakMethod (AC #6)
- `tests/tui/test_invariants.py` — add `test_no_unbounded_session_state` gate

**New:**
- `tests/tui/test_unbounded_growth.py` — synthetic-session + browse + clipboard
  + CSS cache tests

## Implementation Plan

1. **Fix `_emitted_guardrail_keys` eviction** (`response_flow.py`):
   `_emitted_guardrail_keys` lives on the app object (`app.py:533`).
   `ResponseFlowEngine` accesses app via its panel: `self._panel.app` (or
   `getattr(self._panel, "app", None)`). In `flush()` at the `_emoji_mounts`
   reset site (~line 2083), add:
   `_app = getattr(self._panel, "app", None); if _app: _app._emitted_guardrail_keys.clear()`
   Add a comment citing the per-turn eviction rule.

2. **Fix `_browse_badge_widgets` WeakRef** (`app.py` + `services/browse.py`):
   Change storage to `list[weakref.ref]`. In `apply_browse_pips` (browse.py),
   prune dead refs first (`[r for r in self._browse_badge_widgets if r() is not None]`),
   then append `weakref.ref(widget)`. Update all dereference sites to call the ref.

3. **Fix `ClipboardService`** (`services/clipboard.py`):
   Move `ThreadPoolExecutor(max_workers=1)` to `__init__` as `self._executor`.
   In `read_text()`, replace the local `executor = ...` with `self._executor`.
   Add shutdown in `__del__` or a `close()` method.

4. **Fix `FeedbackService`** (`services/feedback.py`):
   Add a `widget_ref: weakref.ref | None` field to `_ChannelRecord`. In
   `register_channel`, store `weakref.ref(widget)` if the widget is a DOMNode.
   In `flash()` (line ~384), before the per-channel access, prune `_channels`
   entries whose `widget_ref()` returns `None`.

5. **Memoize `get_css_variables()`** (`app.py`):
   Add `_css_variables_cache: dict | None = None` field. In `get_css_variables()`,
   return cached dict if set. Identify the existing skin-change handler in app.py
   (grep for `ThemeChanged` or `_on_skin_refresh`); call `self._css_variables_cache = None`
   there. Do NOT create `watch_theme` or `_on_skin_changed` — use existing hooks.

6. **Verify `_skin_consumers` prune** (`services/theme.py`):
   `refresh_skin_consumers()` already skips dead `WeakMethod` entries (lines ~94-96).
   Confirm all registrations use `WeakMethod`; if any use strong callable refs,
   migrate them. No new logic needed if all paths use `WeakMethod`.

7. **Add invariant gate** in `test_invariants.py`:
   `test_no_unbounded_session_state`: AST heuristic over `app.py` and
   `services/*.py`; surface attributes that grow without a clear site.

8. **Write `test_unbounded_growth.py`**:
   - 1000-turn synthetic session → `_emitted_guardrail_keys` size ≤ 1 after each
     turn boundary.
   - 5 nested browse entries → `_browse_badge_widgets` does not grow
     monotonically (dead refs pruned).
   - 1000 `read_text()` calls → thread count does not grow.
   - Two `get_css_variables()` calls on same skin → identical object returned
     (cache hit).

## Test plan

- 1 000-turn synthetic session: assert `_emitted_guardrail_keys` size bounded
  per turn.
- Browse mode in 5 nested folders: `_browse_badge_widgets` does not grow
  monotonically; dead refs pruned.
- 1 000 `read_text()` pastes: no new OS thread per call; thread count stable.
- `get_css_variables()` benchmark: second call returns same dict object.
- `test_no_unbounded_session_state` gate green on all `*Service` files.
