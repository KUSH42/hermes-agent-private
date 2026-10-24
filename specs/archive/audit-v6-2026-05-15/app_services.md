# v6 App/services audit — survivors after Spec 36 (ILSERVICE-1 + SVC5-1..16)

**Date:** 2026-05-15
**Baseline:** branch `feat/textual-migration`; Spec 36 (SVC5-1..16 + ILSERVICE-1) implemented as commit `ca94f9ad4`'s predecessor; v5 report at `/home/xush/.hermes/audit-v5-2026-05-15/app_services.md`.
**Method:** read-only review of `hermes_cli/tui/app.py`, `hermes_cli/tui/services/**`, `osc52.py`, `_timer_handle.py`, `theme_manager.py`, `session_manager.py`, `io_boundary.py`, and `tests/tui/test_app_services_v.py`.

**Counts:** HIGH=2, MED=5, LOW=5

---

## v5 gate verdict — did ILSERVICE-1 close the theme?

**Partially.** The runtime mechanism is sound — `register_service` is the canonical write path, `shutdown_services` iterates `_service_registry` and pops entries, the hardcoded `_svc_*` teardown tuple is gone (app.py:1162-1164). All thirteen services constructed in `__init__` route through `register_service`, and `feedback` is in there. SVC5-1..16 line-item fixes are all landed (verified in source: paste→`_svc_clipboard.read_text`, theme `_auto_clear_token`, sessions teardown chain to `index.teardown`, `app._write_osc` + `_osc_lock`, notify executor.shutdown after join, io.consume_output `_unmounting` guard, theme_manager + io.play_tte/stop_tte + commands.try_auto_title → `safe_call_from_thread`, `app_hooks.py` deleted, `cancel_all` skip-sleep, `TimerHandle.one_shot/.interval` RuntimeError, BashService.kill clears `_running` after SIGKILL, `_TimerCancelToken._stopped` idempotent).

**But the gate has structural holes** (see SVC6-1, SVC6-2 below): the AST check is one-sided — it asserts ten-plus `register_service("_svc_*", …)` literals exist in `app.py`, plus `feedback`, but it does **not** enforce that every `*Service`/`*Manager` instantiation site is registered. Three concrete bypasses survive in tree.

---

## Findings

### SVC6-1 [HIGH] `SessionsService.init_sessions` constructs `SessionManager` via direct attribute assignment — bypasses `register_service`, breaks ILSERVICE-1 exclusivity claim

**Location:** `hermes_cli/tui/services/sessions.py:60`
**Problem:** `self.app._session_mgr = SessionManager(_Path(session_dir), …)` at L60 is a direct attribute write, not `self.app.register_service("_session_mgr", SessionManager(…))`. The spec text in Spec 36 §ILSERVICE-1 lists `_session_mgr` as one of the three names that "becomes" a `register_service` call ("Every existing service-creation site (`self._svc_bash = BashService(self)`, `self.feedback = FeedbackService(self)`, `self._session_mgr = SessionManager(self)`) becomes …"). The first two were migrated; this one was not. The site is in `sessions.py` (not `app.py`), so the AST gate — which only scans `app.py` for `register_service(...)` literals — never sees it.

Consequence: `SessionManager` is not in `_service_registry`. `shutdown_services()` does not call its teardown. The chain works in practice only because `SessionsService.teardown()` reaches into `self.app._session_mgr.index.teardown()` manually (sessions.py:106). The chain is undocumented and fragile — any future `SessionManager.teardown()` (e.g. flushing a socket cache) would be silently skipped.

**Why it bites:** Future-proofing failure; also makes the gate slogan ("`register_service` is the sole assignment path") false. If a maintainer adds new disposable state to `SessionManager`, they will assume `shutdown_services` covers it.
**Fix sketch:** Replace L60 with `self.app.register_service("_session_mgr", SessionManager(…))`. Widen ILSERVICE-1 AST gate to scan **all** `services/*.py` for `app._session_mgr = …`/`app._notify_listener = …`-style writes to known service-owning names. Alternatively, add a runtime check at `shutdown_services` entry that diffs `dir(self)` for unregistered `*Manager`/`*Service` instances.

---

### SVC6-2 [HIGH] `_theme_manager` and `_pane_manager` constructed via direct attribute assignment — escape registry; teardown is still hardcoded in `on_unmount`

**Location:** `hermes_cli/tui/app.py:486` (`self._theme_manager = ThemeManager(self)`); `app.py:613` (`self._pane_manager = PaneManager(cfg=_display_cfg)`); teardown call at `app.py:1161` (`self._theme_manager.stop_hot_reload()`).
**Problem:** ILSERVICE-1's invariant gate (per spec §"Invariant gate") says: "for every class ending in `Service` or `Manager` (excluding: `@abstractmethod`, leading-underscore names, and `AppService` base class), assert at least one `register_service(...)` call site exists." `ThemeManager` and `PaneManager` are both public, non-abstract `*Manager` classes. Neither is registered. The gate test as actually implemented (`test_ilservice_1_all_services_registered`) only counts the `feedback` literal plus ≥10 `_svc_*` literals — it never enumerates the `*Manager` class set. So the spec's stated invariant and the test's implemented check disagree.

Consequence: `_theme_manager.stop_hot_reload()` survives as a hand-curated call at app.py:1161, sitting outside `shutdown_services()`. If a future hygiene pass deletes the explicit call (believing `shutdown_services` covers it), the hot-reload thread leaks. `_pane_manager` has no teardown today, but `save_layout_blob` at L1211 manually persists state — same pattern, equally hand-curated.

**Why it bites:** Gate slogan vs. implementation drift. The next maintainer reading "no hardcoded service names" in `on_unmount` will be misled — `_theme_manager.stop_hot_reload()` IS a hardcoded call, just in a different shape than the old tuple.
**Fix sketch:** Either (a) register both via `register_service("_theme_manager", ThemeManager(self))` and add a `teardown()` method on `ThemeManager` that calls `stop_hot_reload()`; or (b) tighten the AST gate to literally exclude `Manager` subclasses with a `# il-registry-exempt` marker. (a) is the cleaner read of the spec.

---

### SVC6-3 [MED] `_inc_active_media`, `_dec_active_media`, and `_track_timer` still use bare `assert` for thread-discipline — SVC5-13's `if … raise` migration only covered `TimerHandle.one_shot/.interval`

**Location:** `hermes_cli/tui/app.py:1302-1304`, `1309-1311`, `1393-1395`.
**Problem:** SVC5-13 converted the two `TimerHandle` factory entry points from `assert` to `if not is_main_thread: raise RuntimeError(...)`. Three sibling sites in `app.py` that enforce the same contract still use raw `assert`:
- `_inc_active_media` (line 1302)
- `_dec_active_media` (line 1309)
- `_track_timer` (line 1393)

Under `python -O` all three asserts disappear. A worker thread that wrongly calls `_track_timer` appends to `app._app_timers` from off-loop — Textual's `set_timer` is not thread-safe, the list mutation races the loop-thread iteration in `on_unmount`.

v5 report SVC5-13 fix sketch explicitly named both _track_timer and the two media counters. Spec 36 narrowed the scope to TimerHandle only. The carry-forward is now a third generation of the same issue (SVC4-13 → SVC5-13 → SVC6-3).

**Fix sketch:** Apply the SVC5-13 pattern to all three sites — replace `assert threading.current_thread() is threading.main_thread(), "..."` with `if threading.current_thread() is not threading.main_thread(): raise RuntimeError("...")`. Add a one-line AST gate that flags any `assert threading.current_thread()` in `hermes_cli/tui/**`.

---

### SVC6-4 [MED] `osc52.write` is now dead code in main tree — only `app._write_osc` writes OSC 52, but the standalone function and its 80-line implementation linger

**Location:** `hermes_cli/tui/osc52.py:48-95` (`write` function).
**Problem:** Per SVC5-5, all OSC 52 emission routes through `HermesApp._write_osc` (app.py:1341-1383), which inlines the encoding rather than delegating to `osc52.write`. A repo-wide grep (`osc52.write` / `from …osc52 import.*write`) returns zero non-worktree, non-changelog hits. The function is now genuinely orphaned, same shape as SVC5-10's `app_hooks.py`.

Cost: `osc52.write` still contains a direct `os.write(sys.stdout.fileno(), …)` without lock acquisition — anyone who reaches for "the obvious OSC 52 helper" gets the un-serialized path back, reintroducing SVC5-5. The fix kept the wrong API alive.

**Fix sketch:** Either (a) delete `osc52.write` and inline its `_MAX_RAW_BYTES`/`_TRUNCATE_WARN_INTERVAL_S` constants into `app._write_osc`; or (b) refactor `osc52.write` to take `app` and call `app._write_osc(text)`, making it the public API and inlining only the inverse. Add an ILDEAD-style gate: `os.write(sys.stdout.fileno(), …)` outside `app._write_osc` is a violation.

---

### SVC6-5 [MED] `shutdown_services` pops registry entries inside the iteration but the `setattr`'d attribute is never deleted — service objects remain reachable as `app._svc_*` post-shutdown; watch_* methods that route through services will hit torn-down state

**Location:** `hermes_cli/tui/app.py:1316-1337` (`register_service`/`shutdown_services`).
**Problem:** `register_service` does `setattr(self, name, instance)`. `shutdown_services` does `self._service_registry.pop(name, None)` but leaves the `setattr` in place. After `on_unmount`:
- `app._service_registry == {}` (empty)
- `app._svc_bash`, `app._svc_theme`, `app.feedback`, etc. — still bound to torn-down instances

Several `watch_*` reactives in `app.py` route through these services without `_unmounting` guards: `watch_yolo_mode` (L1700), `watch_agent_running` (L1716, calls `self._svc_spinner.drawbraille_show_hide`), `watch_turn_tokens_out` (L1953), `watch_spinner_label` (L2153). Textual fires terminal reactive cleanup AFTER `on_unmount` in some teardown paths; these watchers can dispatch into a torn-down `_svc_spinner` whose internal timers were already stopped.

**Fix sketch:** Either (a) extend `shutdown_services` to also `delattr(self, name)` so post-shutdown access raises `AttributeError` (loud + traceable), or (b) audit `watch_*` methods that touch services and add `if self._unmounting: return` at top (consistent with the existing pattern at watch_size/watch_compact/etc. starting L2601). (b) is the smaller change and matches the existing convention.

---

### SVC6-6 [MED] `FeedbackService.teardown` is alphabetically ordered first in registry-iteration; flash on_expire callbacks fire while other services are still live, but no documented contract prevents on_expire from reaching into a (still-registered) `_svc_*`

**Location:** Registration order is insertion order: `feedback` registered first (app.py:623), then `_svc_theme`/`_svc_spinner`/.../`_svc_clipboard`. `shutdown_services` iterates registration order; `feedback.shutdown()` runs first; on_expire callbacks run during this loop while all other services are still live.
**Problem:** This is currently correct behaviour (on_expire callbacks need the rest of the app intact), but there is no test or invariant that pins the ordering. A future maintainer could add `register_service("feedback", …)` AFTER the `_svc_*` block and break on_expire semantics: feedback would shut down after, e.g., `_svc_theme` is gone, and any `on_expire` that triggers a hint flash via theming would raise.

Symmetric risk: `_svc_lifecycle.teardown()` calls `self.hooks.shutdown()` which clears `_registrations`. If `feedback.on_expire` callback indirectly fires a hook, the registration is gone but feedback's `_active` snapshot still references the old callable.

**Fix sketch:** Add a test asserting that `feedback` appears as the FIRST entry in the registry iteration order (i.e. `list(app._service_registry.keys())[0] == "feedback"`). Document the ordering invariant in the `register_service` docstring.

---

### SVC6-7 [MED] `lc_schedule_error_autoclear` and `set_status_error._auto_clear_token` still co-arm — SVC5-2 self-cancel reduces clobber risk but two timers still race on a single `app.status_error = msg` write

**Location:** `services/theme.py:445-463` (`set_status_error`); `services/lifecycle_hooks.py:277-290` (`lc_schedule_error_autoclear`).
**Problem:** `set_status_error(msg, auto_clear_s=2.5)` does `app.status_error = msg` at L448 — that fires the `watch_status_error` reactive (app.py:2660) which routes to `_svc_watchers.on_status_error(value)` which (per the lifecycle hook chain) calls `lc_schedule_error_autoclear`. So a 10s timer is armed in `app._status_error_timer`. Then theme.py:459 arms a second 2.5s timer in `self._auto_clear_token`.

Both timers self-cancel **their own** prior handle. They do not cancel each other. After 2.5s, the theme timer fires `setattr(app, "status_error", "")` — but `lc_schedule_error_autoclear` already saw the empty string at that mutation? No: `setattr(app, "status_error", "")` re-triggers `watch_status_error` → `lc_schedule_error_autoclear(error="")` → falls into the `if error:` branch (empty string is falsy), so the 10s lifecycle timer is just stopped. So the outcome IS correct, but it leans on the empty-string falsy-branch behaviour as an undocumented coupling.

Concrete risk: if a future caller does `set_status_error("ok", auto_clear_s=0)` (with empty auto_clear) it still triggers a 10s lifecycle timer that no one cancels. The two-paths-one-state-machine pattern is brittle.

**Fix sketch:** Spec 36's SVC5-2 fix sketch (a) was "make set_status_error route through `lc_schedule_error_autoclear` (one source of truth) and drop the lambda-track-timer line". That option was not taken. Land it now: delete the theme.py auto-clear block, and have `set_status_error` pass `auto_clear_s` as a kwarg through the lifecycle hook.

---

### SVC6-8 [LOW] `_svc_app_hooks = self._svc_lifecycle` aliasing at app.py:654 is not registered — third dead-alias survivor of the Spec 04 alias culling

**Location:** `hermes_cli/tui/app.py:654` (`self._svc_app_hooks = self._svc_lifecycle  # backward-compat alias`).
**Problem:** Spec 04 (app shrink) removed several passthrough aliases. This one survives as a "backward-compat" assignment but no callers in the live tree reference `_svc_app_hooks` except the AgentLifecycleHooks registration block at app.py:1906 (`ah = self._svc_app_hooks`). Since `_svc_lifecycle` is registered and accessible, the indirection is purely cosmetic. Risk: it makes ILSERVICE-1 look incomplete (an extra `_svc_*` attribute outside the registry).

**Fix sketch:** Replace the single `ah = self._svc_app_hooks` site at L1906 with `ah = self._svc_lifecycle` and delete the alias at L654. Saves one attribute and aligns with the ILSERVICE-1 exclusivity rule.

---

### SVC6-9 [LOW] Test `test_ilservice_1_all_services_registered` accepts ≥10 `_svc_*` registrations as the bar — does not enumerate the actual service class set; will not catch a service that is *forgotten* (only added then dropped to <10)

**Location:** `tests/tui/test_app_services_v.py:79-80`.
**Problem:** The assertion is `len(svc_names) >= 10`. Today there are 13 `_svc_*` registrations; the threshold leaves slack of 3. A maintainer who silently drops `_svc_motion` or `_svc_keys` from the registration block still passes the gate. The spec text (Invariant gate) says "for every class ending in Service…" — the spec asks for a *class-set* enumeration, but the test asserts on a count.

**Fix sketch:** Replace with: collect the set of class names in `services/__init__.py`'s exports filtered by the AppService base + the `*Service` suffix, and assert each appears in `reg_calls`. The set is small (≤15) and stable.

---

### SVC6-10 [LOW] `register_service` overwrite is silent — calling it twice with the same name replaces the prior instance without warning; the old instance leaks (no teardown)

**Location:** `hermes_cli/tui/app.py:1316-1322`.
**Problem:** `register_service("_svc_bash", BashService(self))` called twice in __init__ (e.g. from a copy-paste merge mistake) silently replaces the first instance. The first BashService instance is unreachable; its eventual GC may not run `teardown()` because nothing references it. No log, no warning.

**Fix sketch:** Add a one-liner: `if name in self._service_registry: raise RuntimeError(f"service already registered: {name}")` — or at minimum log a warning. Cheap defensive check, plus catches the next-spec mistake.

---

### SVC6-11 [LOW] `ILSERVICE-1` gate `test_ilservice_1_teardown_iterates_registry` patches `logging.getLogger("hermes_cli.tui.app").warning` but `shutdown_services` uses the module-level `logger` import — the patch only works because both resolve to the same logger object

**Location:** `tests/tui/test_app_services_v.py:101-105`; `app.py:1336` (`logger.warning(...)`).
**Problem:** Subtle test-fixture coupling. The patch targets `logging.getLogger("hermes_cli.tui.app")` and relies on `logger = logging.getLogger(__name__)` in `app.py` resolving to the same object. True today, but if someone refactors `app.py` to use `_log = logging.getLogger("hermes.app")` or similar, the test silently stops catching warnings. Carry-forward from the bare-thread-closure-testing pattern noted in feedback memory.

**Fix sketch:** Patch the symbol directly: `with patch("hermes_cli.tui.app.logger") as mock_log:` — bound to the module attribute, not a string lookup.

---

## Coverage notes

- **Spec 36 (SVC5-1..16 + ILSERVICE-1) landed cleanly at the line-item level.** All 16 numbered fixes verified in source.
- **The IL gate is one-sided.** `test_ilservice_1_all_services_registered` only inspects `app.py` and only counts literals. The spec's stated invariant ("for every class ending in `Service`/`Manager`…") is *not* what the test checks. SVC6-1 and SVC6-2 are direct consequences.
- **Three rooms for `register_service` to bypass survived:** `_session_mgr` (in sessions.py), `_theme_manager` and `_pane_manager` (in app.py before the registry block exists). All three have lifecycles handled by hand-curated teardown calls.
- **No new HIGH crash paths.** Both HIGHs are correctness-of-the-gate, not crash bugs.
- **Carry-forward:** SVC5-13's `assert→raise` only covered the two TimerHandle factories; three sibling asserts in app.py survive as SVC6-3 — same regression class as SVC4-13 → SVC5-13.
- **Not covered (deferred):** `services/keys.py`, `services/plan_sync.py`, `services/tool_tips.py`, `services/browse.py`, `services/error_taxonomy.py`, `services/session_state.py`, `services/chip_format.py`, `services/tools.py`, `services/tool_microcopy.py`, `services/watchers.py` (interior bodies — only their `teardown()` presence was checked).
