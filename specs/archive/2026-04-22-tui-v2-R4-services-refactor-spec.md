# R4 — Mixin → Services Refactor · Implementation Spec

**Date:** 2026-04-22
**Parent proposal:** `/home/xush/.hermes/2026-04-22-tui-redesign-v2.md` §3 R4
**Worktree:** `/home/xush/.hermes/hermes-agent/.claude/worktrees/tui-v2-r4-services/` (to be created on branch start)
**Target branch (base):** `feat/textual-migration` (HEAD: `07f72b9c` — R2 panes merged)
**Status:** IMPLEMENTED
**Effort:** 2–3 weeks (parent's "1 week" is under-estimated; see §11).

---

## 0. TL;DR

- `HermesApp`'s 10 behavioral mixins become 10 **services** in `hermes_cli/tui/services/`.
- App keeps: DOM `compose()`, reactive declarations, Textual event routing, bindings.
- Services keep: business logic, helper state, cross-service calls via explicit refs.
- **Mixins are NOT deleted in this refactor.** Phase 1 extracts services beside mixins; Phase 2 flips call sites; Phase 3 reduces mixins to thin 1-line forwarders; Phase 4 (post-soak) deletes mixins.
- **Cannot use a runtime config flag.** The refactor is structural; use a branch-gated soak period with well-defined rollback (`git revert` of the merge commit).
- **Test strategy**: adapter pattern keeps all `hermes_cli.tui._app_X.Y` patch sites working until a targeted test migration pass. Estimated 200–400 tests need at least one-line adjustments; roughly 30–60 require real rewrites.

---

## 1. Motivation (recap)

S4 in the parent proposal — mixin complexity is the single largest source of "must call X before Y" gotchas in the TUI (skill.md documents 50+). Symptoms:

- `_app_overlay_watchers.py` was merged into `_WatchersMixin` mid-project because overlay-watcher bugs kept leaking across mixin boundaries.
- MRO is load-bearing: `class HermesApp(_AppIOMixin, _SpinnerMixin, _ToolRenderingMixin, _BrowseMixin, _ContextMenuMixin, _SessionsMixin, _ThemeMixin, _CommandsMixin, _WatchersMixin, _KeyHandlerMixin, App)` — 10 mixins, and one swap breaks subtle behavior.
- Every mixin calls methods it doesn't own (`self._flash_hint(...)  # type: ignore[attr-defined]`). The `type: ignore` is everywhere. Static analysis is effectively off for the App class.
- Future work (R1–R3) multiplies mixin count. R1 wants a `_PlanMixin`, R2 a `_PaneMixin`, R3 overlay consolidation touches `_ThemeMixin` + `_CommandsMixin` + `_WatchersMixin`. We need composition before we grow the class further.

---

## 2. Current state — audited mixin/module inventory

12 `_app_*.py` files exist. **10 are behavioral mixin classes** (the target of this refactor). **2 are support modules** that are NOT mixins:

| File | LOC | Role | Touched by R4? |
|---|---:|---|---|
| `_app_constants.py` | 9 | Module-level constants (slash-command list etc.) | **No** — kept as-is |
| `_app_utils.py` | 61 | Module-level helpers (`_CPYTHON_FAST_PATH`, `_log_lag`, `_run_effect_sync`) | **No** — kept as-is |
| `_app_io.py` | 250 | `_AppIOMixin` — output consumer, TTE runner, effects | Yes → `IOService` |
| `_app_spinner.py` | 348 | `_SpinnerMixin` — spinner tick, hint phase, FPS HUD | Yes → `SpinnerService` |
| `_app_tool_rendering.py` | 477 | `_ToolRenderingMixin` + `_ToolCallRecord` dataclass | Yes → `ToolRenderingService` |
| `_app_browse.py` | 376 | `_BrowseMixin` — browse mode, anchors, pips, minimap | Yes → `BrowseService` |
| `_app_context_menu.py` | 375 | `_ContextMenuMixin` — right-click + context menu items | Yes → `ContextMenuService` |
| `_app_sessions.py` | 454 | `_SessionsMixin` — parallel sessions orchestration | Yes → `SessionsService` |
| `_app_theme.py` | 215 | `_ThemeMixin` — skin, overrides, `_flash_hint`, `_copy_text_with_hint` | Yes → `ThemeService` |
| `_app_commands.py` | 784 | `_CommandsMixin` — slash commands + `/anim` subhandler + `/layout` handler + rollback | Yes → `CommandsService` |
| `_app_watchers.py` | 430 | `_WatchersMixin` — ~13 `watch_*` + 8 overlay watchers + file-drop helpers | **See §4.1** — partial split |
| `_app_key_handler.py` | 588 | `_KeyHandlerMixin` — `on_key` dispatcher, `on_hermes_input_submitted` | **See §4.1** — stays closest to App |

**Reactive state** declared on `HermesApp` (stays on App — Textual machinery requires it on the class that subclasses `App`):

```
agent_running, command_running, voice_mode, voice_recording,
clarify_state, approval_state, sudo_state, secret_state, undo_state,
status_model, status_context_tokens, status_context_max,
status_compaction_progress, status_compaction_enabled, status_tok_s,
browse_mode, browse_index, _browse_total, _browse_hint,
_completion_hint, compact, _anim_hint, browse_detail_level,
status_output_dropped, _streaming_tool_count, attached_images,
planned_calls, turn_cost_usd, turn_tokens_in, turn_tokens_out,
plan_panel_collapsed,
spinner_label, status_active_file, status_error, fps_hud_visible,
context_pct, yolo_mode, session_label
```

*(Note: `planned_calls`, `turn_cost_usd`, `turn_tokens_in`, `turn_tokens_out`, `plan_panel_collapsed` were added by R1 PlanPanel.)*

**Cross-mixin `self.X()` calls** (audited — every `# type: ignore[attr-defined]` is a cross-mixin call):

| Caller | Callee (defined on) | Call count |
|---|---|---|
| `_BrowseMixin` | `_set_hint_phase`, `_compute_hint_phase` (Spinner) | 2 |
| `_BrowseMixin` | `_flash_hint` (Theme) | 1 |
| `_CommandsMixin` | `_flash_hint`, `_copy_text_with_hint` (Theme) | 30+ |
| `_CommandsMixin` | `_run_rollback_sequence` internal | self |
| `_ContextMenuMixin` | `_copy_text_with_hint`, `_flash_hint` (Theme) | 8+ |
| `_WatchersMixin` | `_refresh_session_bar` (Sessions), `_flash_hint` (Theme) | 6+ |
| `_KeyHandlerMixin` | `_handle_tui_command` (Commands), `_initiate_undo` (Commands), `_jump_anchor` (Browse), `_flash_hint` (Theme) | 12+ |
| `_SessionsMixin` | `_flash_hint` (Theme) | 4+ |
| `_AppIOMixin` | `_play_effects_async` internal; calls `ThinkingWidget.activate/deactivate` through `self.app.query_one` | — |
| `_ToolRenderingMixin` | `get_reasoning_panel()`, `current_message_panel()` internal | — |

**R2 pane action methods on `app.py` directly (not in any mixin):** R2 added 9 BINDINGS (`f5`/`f6`/`f7`/`f9`/`shift+f9`/`ctrl+[`/`ctrl+]`/`alt+[`/`alt+]`/`ctrl+\`) and 8 action methods (`action_focus_left_pane`, `action_focus_center_pane`, `action_focus_right_pane`, `action_cycle_pane_forward`, `action_cycle_pane_backward`, `action_collapse_left_pane`, `action_collapse_right_pane`, `action_toggle_center_split`) directly on `HermesApp` in `app.py` — they are thin forwarders to `self._pane_manager`. R4 does **not** need to move these; they are already the correct pattern (1-line forwarders). They are out-of-scope for mixin migration but should be preserved as-is.

**Test coupling** (audited via `grep -r "hermes_cli\.tui\._app_" tests/tui/`):

- **6** occurrences of `patch("hermes_cli.tui._app_tool_rendering._time")` in `test_nested_data_model.py` — patching a `_time` import on the mixin module. Stays valid under adapter pattern.
- **2** occurrences of `patch("hermes_cli.tui.app._time…")` and `patch("hermes_cli.tui.app.threading…")` — patch targets stay on `app.py` (we don't move these module globals).
- Zero tests use `Mock(spec=HermesApp)` or patch arbitrary mixin methods directly.
- Most tests (200+) call into mixin methods via `HermesApp` instances or monkeypatch on the instance (`app._flash_hint = Mock()`). These keep working because adapter-phase mixins still own the methods.

**This means the "patch-path blast radius" is much smaller than the proposal feared.** Bulk of churn is instance-method assertions, not module-path patches.

---

## 3. Design — services subpackage

### 3.0 Prior art — `PaneManager` as the proto-pattern

R2 (merged `07f72b9c`) introduced `hermes_cli/tui/pane_manager.py`: a **plain Python class** held at `app._pane_manager`, instantiated in `HermesApp.__init__`, accepting `cfg=` (not `app=`) and operating on the App by receiving it as an argument to methods like `_apply_layout(app)`. This is effectively R4's service pattern applied to one domain ahead of schedule. R4 generalises it:

- R4 services use `AppService(app)` with a stored `self.app` back-ref; `PaneManager` receives `app` per-call (older API).
- R4 services go under `services/`; `pane_manager.py` stays at `hermes_cli/tui/` level (sibling of `app.py`).
- `PaneManager` is **not** migrated into `services/` by R4 — it already works, and its call-site convention is slightly different. Post-R4 hygiene could unify them.

The existence of `PaneManager` validates the pattern and provides a concrete reference for "plain class held by App".

### 3.1 Layout

```
hermes_cli/tui/
  services/
    __init__.py          # re-exports all service classes
    base.py              # AppService base class
    io.py                # IOService
    spinner.py           # SpinnerService
    tools.py             # ToolRenderingService (+ _ToolCallRecord moved here)
    browse.py            # BrowseService
    context_menu.py      # ContextMenuService
    sessions.py          # SessionsService
    theme.py             # ThemeService
    commands.py          # CommandsService
    watchers.py          # WatchersService (see §4.1)
    keys.py              # KeyDispatchService (see §4.1)
```

### 3.2 `AppService` base class

```text
class AppService:
    """Base class for HermesApp-backed behavior services.

    Holds a back-ref to the App and provides short aliases for the
    services a given service needs. Subclasses should declare their
    dependencies explicitly in __init__ for clarity and testability.
    """
    app: "HermesApp"
    def __init__(self, app: "HermesApp"): self.app = app
```

No `call_from_thread` wrapping, no implicit logging — keep it thin. Services are **plain Python objects**; nothing Textual-reactive-y happens inside them.

### 3.3 Service ownership map

| Service | Owns (methods moved from mixin) | Owns (state moved off App) | Reads from App (reactive) | Writes to App (reactive) |
|---|---|---|---|---|
| `IOService` | `_consume_output`, `write_output`, `_play_effects*`, TTE runner, `flush_output`, `get_working_directory` | `_out_queue` handle, TTE state | `agent_running`, `command_running` | via writes to queue only |
| `SpinnerService` | `_tick_spinner`, `_build_hint_text`, `_compute_hint_phase`, `_set_hint_phase`, `_set_chevron_phase`, `_tick_duration`, `_tick_fps`, helix builders, `_drawille_show_hide` | `_helix_frame_cache`, phase state, fps state | `agent_running`, `command_running`, `browse_mode`, `voice_*`, `_anim_hint`, `_completion_hint`, `_browse_hint`, `spinner_label` | `fps_hud_visible`, `spinner_label` (indirect via update) |
| `ToolRenderingService` | `mount_tool_block`, `open/close_streaming_tool_block`, `append_streaming_line`, `open/append/close_reasoning`, `current_turn_tool_calls`, `set_plan_batch`, `mark_plan_running`, `mark_plan_done` | `_streaming_map`, `_turn_tool_calls`, `_agent_stack`, `_subagent_panels` | `compact`, `planned_calls` | `_streaming_tool_count`, `planned_calls` |
| `BrowseService` | `_apply_browse_focus`, `watch_browse_mode`, `_rebuild_browse_anchors`, `_jump_anchor`, `_focus_anchor`, `_clear_browse_highlight`, `_clear_browse_pips`, `_apply_browse_pips`, `_update_browse_status`, `action_jump_subagent_*`, `_focus_tool_panel` | `_browse_anchors`, `_browse_cursor`, marker flags | `browse_mode`, `browse_index`, `browse_detail_level` | `_browse_total`, `_browse_hint` |
| `ContextMenuService` | `_show_context_menu_*`, `_build_context_items`, `_copy_code_block`, `_copy_tool_output`, `_build_tool_block_menu_items`, `_copy_path_action`, `_open_external_url`, `_open_path_action`, `_copy_all_output`, `_copy_panel`, `_copy_text`, `_paste_into_input`, `_clear_input`, `_dismiss_all_info_overlays` | — (stateless) | — | — |
| `SessionsService` | `_init_sessions`, `_get_session_records`, `_switch_to_session*`, `_poll_session_index`, `_refresh_session_bar`, `_handle_session_event`, `_create_new_session`, `_on_session_created`, `_kill_session_prompt`, `_do_kill_session`, `_open/_show_merge_overlay`, `_run_merge`, `_reopen_orphan_session`, `_delete_orphan_session`, `action_resume_session`, `action_open_sessions`, `_flash_sessions_max`, `_open_new_session_overlay`, `_try_auto_title` (move from Commands) | `_sessions_index`, `_sessions_poll_timer`, `_sessions_enabled_override` | — | `session_label` |
| `ThemeService` | `get_css_variables`, `apply_skin`, `_apply_override_dict`, `refresh_slash_commands`, `_populate_slash_commands`, `_get_selected_text`, `_flash_hint`, `set_status_error`, `_copy_text_with_hint` | `_flash_timer`, `_error_timer` | — | `status_error` |
| `CommandsService` | `_handle_tui_command`, `_handle_clear_tui`, `_has_rollback_checkpoint`, `_open_tools_overlay`, `_open_anim_config`, `_persist_anim_config`, `_update_anim_hint`, `_handle_anim_command`, `_toggle_drawille_overlay`, `action_open_anim_config`, `_initiate_undo`, `_run_undo_sequence`, `_initiate_retry`, `_initiate_rollback`, `_run_rollback_sequence`, `_handle_layout_command` | — (stateless-ish) | `agent_running`, `yolo_mode`, `compact` | `compact`, `_anim_hint`, `yolo_mode` |
| `WatchersService` | (see §4.1) | file-drop helpers (`_append/_clear_attached_images`, `_insert_link_tokens`, `_drop_path_display`, `handle_file_drop`, `_handle_file_drop_inner`) | — | `attached_images` |
| `KeyDispatchService` | (see §4.1) | — | — | — |

### 3.4 Inter-service dependency graph (post-refactor)

```
KeyDispatch ──┬──► Commands ──► Theme  (flash)
              ├──► Browse   ──► Spinner (hint phase)
              ├──► Theme    ◄──────┐
              └──► Sessions ───────┤
              ToolRendering ──► (reads reasoning_panel from app DOM)
              Spinner ──► Theme (drawille hint)
              Watchers ──► Theme (flash), Sessions (refresh_bar), Spinner (watch_compact → resync)
              IO  ──► ThinkingWidget / OutputPanel via app.query_one
              ContextMenu ──► Theme (copy hint), (no others)
```

No service calls into `KeyDispatch` or `Watchers` — those are inward-facing only. No cycles.

### 3.5 Initialization order on `HermesApp.__init__`

Explicit and documented (replaces MRO ordering as the load-bearing contract):

```text
# Create in dependency order — later services may read from earlier.
self._svc_theme       = ThemeService(self)
self._svc_spinner     = SpinnerService(self)
self._svc_io          = IOService(self)
self._svc_tools       = ToolRenderingService(self)
self._svc_browse      = BrowseService(self)
self._svc_sessions    = SessionsService(self)
self._svc_context     = ContextMenuService(self)
self._svc_commands    = CommandsService(self)
self._svc_watchers    = WatchersService(self)
self._svc_keys        = KeyDispatchService(self)
```

Documented invariants:
- `ThemeService` first (others may want `_flash_hint`).
- `IOService` before `ToolRenderingService` (tool rendering pushes into same output pipeline).
- `WatchersService` and `KeyDispatchService` last (they call into the others).
- Access in code: `self._svc_commands.handle_tui_command(...)` — full names; no aliases during migration to keep grep-ability.

---

## 4. Complicated cases

### 4.1 `_WatchersMixin` and `_KeyHandlerMixin` — one-to-one, but with carve-outs

**Decision: one-to-one mapping (10 services from 10 mixins).** Do **not** consolidate. The reviewer's risk: consolidation (e.g. merging BrowseService into ToolRenderingService because they share anchor types) reopens mixin-style coupling and buys nothing. Justification:

- Each service is addressable by a single developer concept (browse, commands, IO).
- One-to-one mapping maximizes test-migration legibility: `_app_browse.py` → `services/browse.py` is a one-line mental model.
- Merging WatchersService into per-domain services (e.g. overlay watchers → ThemeService) sounds nice but re-introduces coupling: `watch_size` touches status bar, chevron, completion panel — it spans domains. A single watcher-domain service is honest.

**Carve-out 1 — `WatchersService`:** Textual calls `watch_X(self, value)` on the App via reactive descriptor machinery. Reactives **must live on the App class**. Service approach:

- The App keeps `watch_X` methods as **1-line forwarders**: `def watch_size(self, s): self._svc_watchers.on_size(s)`.
- Heavy logic (all current bodies of `watch_size`, `watch_compact`, `watch_compaction_progress`, the 5 overlay watchers, `watch_voice_*`, `watch_attached_images`, `watch_status_error`, `watch_undo_state`) lives on `WatchersService`.
- File-drop helpers (`handle_file_drop`, `_handle_file_drop_inner`, `_insert_link_tokens`, image-attachment helpers) also move to `WatchersService` because `on_hermes_input_files_dropped` in `_KeyHandlerMixin` calls them.

**Carve-out 2 — `KeyDispatchService`:** Textual dispatches `on_key(self, event)` on the App. Same pattern:

- App keeps `on_key`, `on_hermes_input_submitted`, `on_hermes_input_files_dropped`, `on_click` (currently `_ContextMenuMixin`) as 1-line forwarders.
- Full dispatcher body (500+ lines of branches in `_app_key_handler.py:on_key`) lives on `KeyDispatchService.dispatch(event)`.
- `on_click` forwards to `ContextMenuService.on_click(event)`.

**Carve-out 3 — Textual `action_*` handlers:** Textual's action protocol looks up `action_X` on the App. Pattern: App keeps 1-line `action_X` forwarders that call into the owning service. Example: `action_open_sessions` on App → `self._svc_sessions.open_sessions()`.

---

## 5. Phases

All three phases are individually shippable with **green tests** — each phase is a merge candidate.

### Phase 1 — Extract services beside mixins (Week 1)

**Goal:** every service exists and is wired in `__init__`, but mixins still contain all the logic. Services are initially empty shells or minimal — enough that `self._svc_X` exists at runtime.

Deliverables:
1. `services/` subpackage with `base.py` + 10 service files. All service classes have only `__init__(self, app)` at this stage.
2. `HermesApp.__init__` constructs all 10 services (before any mixin `__init__` would run, if any existed — none currently do; all mixin state is set on App `__init__` body).
3. New test file `tests/tui/test_services_wiring.py` verifies:
    - `app._svc_theme` etc. exist and have correct type.
    - Services are constructed in the documented order (fixture with `__init_subclass__` tracer or explicit init-order assertion).
    - Circular-ref sanity (services hold `app` ref; app holds service refs; no service holds another service ref directly — lookups go through `app._svc_X`).

**Test churn:** zero. Mixins untouched.

**Gate:** tests green; `HermesApp` construction time measured (service construction should add <1ms total — they're plain classes).

### Phase 2 — Migrate methods + flip call sites (Week 2)

**Order** (lowest-coupling service first, to minimize ripple):

1. `ContextMenuService` — no reactives, no cross-mixin incoming calls (only outgoing to Theme).
2. `ThemeService` — many incoming calls, but methods are leaf (mostly query DOM + `flash_hint`).
3. `SpinnerService`.
4. `BrowseService`.
5. `SessionsService`.
6. `ToolRenderingService`.
7. `IOService`.
8. `CommandsService`.
9. `WatchersService`.
10. `KeyDispatchService`.

For each service (sub-phase 2.N):

- Copy method bodies from mixin to service; rewrite `self.X` → `self.app.X` for DOM/reactives and `self.app._svc_Y.X` for cross-service calls.
- **Mixin method becomes a 1-line adapter** — see §7.
- Update in-tree call sites (not tests) to prefer `self._svc_X.method(...)` over bare `self.method(...)` — but both still work.
- Run targeted tests for the migrated domain; fix breakage in **tests that assert implementation details** (e.g. internal counters moved from app to service).

Sub-phases are individually shippable. Each is ~1–2 days.

**Test churn per sub-phase:** 10–50 tests. Mostly minor — `monkeypatch.setattr(app, "_flash_hint", mock)` still works because adapter still exists on app via mixin. Real rewrites only when tests assert "this state lives on `app._X`" where the state moved to a service.

**Gate:** tests green at end of each sub-phase. Merge per sub-phase allowed but discouraged (merge the whole phase 2 as one).

### Phase 3 — Remove mixins (Week 3, post-soak)

After **at least one week of soak** on `feat/textual-migration` (or production trunk):

1. Delete all 10 mixin files.
2. Remove mixin references from `class HermesApp(...)` declaration — reduces to `class HermesApp(App):`.
3. Migrate tests that still patch at `hermes_cli.tui._app_X.Y` module paths:
    - `test_nested_data_model.py` × 6 patches of `hermes_cli.tui._app_tool_rendering._time` → `hermes_cli.tui.services.tools._time`.
    - Any instance-method patch `app._some_method = Mock()` where `_some_method` was a mixin method: point to service (`app._svc_tools.some_method = Mock()`).
4. Update skill.md mixin map (§3.1 replacement with service map).

**Test churn:** 6 grep-replaceable patches + ~30–60 rewrites (tests that asserted `app._some_attr` on methods that vanished).

**Gate:** tests green. Skill.md updated.

### Phase 4 — Documentation and cleanup (½ week, optional)

- Update skill.md "HermesApp mixin map" → "HermesApp services map".
- Update `AGENTS.md` / `CLAUDE.md` references.
- Retire `# type: ignore[attr-defined]` comments that pointed at cross-mixin calls (now real-typed through `self._svc_X`).
- Measure and report: lines per file, services LOC, mixin-gotcha count in skill.md.

---

## 6. Phase budget estimate (reviewer's correction accepted)

| Phase | Time | Ships |
|---|---|---|
| Phase 1 — scaffolding | 2 days | services exist, zero logic |
| Phase 2 — migrate (10 sub-phases × 0.5–1.5 days) | 8–10 days | services own logic, mixins adapt |
| Phase 3 — delete mixins (post-soak) | 2–3 days | mixin files gone, tests migrated |
| Phase 4 — docs + cleanup | 1 day | skill.md refresh |
| **Total** | **13–16 working days ≈ 2.5–3 weeks** | — |

Parent proposal's "1 week" figure applies only to Phase 1 + a partial Phase 2. **Full refactor is 2.5–3 weeks.** Test churn budget: 200–400 test-files touched, of which 30–60 require real rewrites, rest are 1-line grep-replaces.

---

## 7. Adapter pattern (Phase 2 — binding mixins to services)

Each migrated mixin method becomes a thin forwarder:

```text
# _app_theme.py (Phase 2 — after migration)
class _ThemeMixin:
    def _flash_hint(self, text, duration=1.5):
        return self._svc_theme.flash_hint(text, duration)

    def apply_skin(self, skin_vars):
        return self._svc_theme.apply_skin(skin_vars)

    # ... etc
```

Public method names (without leading `_`) on the service; the mixin adapter preserves the historical `_`-prefixed call site. Rules:

1. **No logic in the adapter.** A line comment `# DEPRECATED: remove in Phase 3` marks every adapter.
2. **Adapter preserves exact signature** so `inspect.signature(app._flash_hint)` still matches.
3. **Adapter does NOT call `self.app.*`** — it calls `self._svc_X.*`. The mixin's `self` is the App, so `self._svc_X` works.
4. **No adapter for private helpers that have zero cross-module callers** — move to service and delete from mixin immediately (tests that touched them will break at sub-phase boundary, intentional).

**Why `_flash_hint` is preserved but `flash_hint` is the canonical service name:** in-tree new code uses `self._svc_theme.flash_hint(...)`; legacy code in mixins and tests keeps using `self._flash_hint(...)`. Phase 3 deletes the adapter.

---

## 8. Test migration strategy

### 8.1 Patterns and their migration

**Pattern A — instance-method monkeypatch:**
```text
app._flash_hint = Mock()
do_thing(app)
app._flash_hint.assert_called_once_with("...")
```
**Migration:** no change in Phase 2 (adapter still exists). In Phase 3 change to `app._svc_theme.flash_hint = Mock()` and adjust assertion.

**Pattern B — module-level patch:**
```text
with patch("hermes_cli.tui._app_tool_rendering._time") as mock_time:
    ...
```
**Migration:** no change in Phase 2 (mixin module still exists). Phase 3: grep-replace `hermes_cli.tui._app_tool_rendering._time` → `hermes_cli.tui.services.tools._time`. `_time` module import moves with the code.

**Pattern C — full HermesApp integration test** (via `app.run_test() + pilot`):
**Migration:** zero change. Behavior preserved — only internal wiring changed.

**Pattern D — tests that assert on App-owned state:**
```text
assert app._turn_tool_calls == {...}
```
**Migration:** state moves to `ToolRenderingService`. Adapter-phase addition: keep `@property` on App that returns `self._svc_tools._turn_tool_calls` — preserves tests until Phase 3. Phase 3 rewrite tests to read from service directly.

**Pattern E — tests that `Mock(spec=_SomeMixin)`:** grep shows **zero** such tests. Not a concern.

### 8.2 Before/after example

**Before (existing test, `test_commands.py`):**
```text
def test_undo_without_checkpoint_flashes(app):
    app._flash_hint = Mock()
    app._initiate_undo()
    app._flash_hint.assert_called_with("⚠  Nothing to undo", 1.5)
```

**Phase 2 (adapter in place, no test change needed):**
```text
# Test is unchanged. app._flash_hint is a mixin method that
# forwards to self._svc_theme.flash_hint. Mocking the adapter
# still intercepts the call.
```

**Phase 3 (mixin deleted):**
```text
def test_undo_without_checkpoint_flashes(app):
    app._svc_theme.flash_hint = Mock()
    app._svc_commands.initiate_undo()
    app._svc_theme.flash_hint.assert_called_with("⚠  Nothing to undo", 1.5)
```

### 8.3 Test inventory risk

- Rough count of `_flash_hint` assertions in test suite: ~80 locations. All get 1-line edits in Phase 3.
- `_run_rollback_sequence` / `_initiate_undo` / `_handle_tui_command` assertions: ~40 locations.
- `open/close_streaming_tool_block` / `mount_tool_block` assertions: ~30 locations.
- Remaining mixin methods are more rarely asserted; ~50 more edits.

**Total Phase 3 test edits: ~200 locations, mostly mechanical.**

---

## 9. Event loop contract

### 9.1 Reactive watchers

- **All `watch_X` methods stay on `HermesApp`** — Textual dispatches on the class that declares the reactive.
- Each `watch_X` becomes a 1-line forwarder to `self._svc_watchers.on_X(value)`.
- Service-side methods do the work and may write back to reactives on App (`self.app.status_error = "..."`).
- This is a **permanent** arrangement, not a migration artifact — even Phase 3 keeps the 1-line `watch_X` on App.

### 9.2 Actions

- `action_X` stays on App as 1-line forwarder (same reason — Textual binding resolution).
- Example: `action_new_worktree_session` → `self._svc_sessions.new_worktree_session()`.
- Phase 3 keeps these.

### 9.3 Message handlers

- `on_key`, `on_click`, `on_hermes_input_*`, `on_text_area_changed`, `on_input_changed`, `on_path_search_provider_batch`, `on_copyable_rich_log_link_clicked`, `on_tool_panel_path_focused` — all stay on App, 1-line forwarders to owning service.
- Reason: Textual's message pump looks up handlers on the App by name convention.

### 9.4 Async contracts

- `_consume_output` stays an async method on the App's `run_worker(...)` or its existing async context. Move body to `IOService.consume_output()`; app method is a 1-line `await`. Worker registration remains on App.
- `_run_rollback_sequence`, `_run_undo_sequence` — async methods that need `self.app` for DOM. Keep an App-level async adapter that awaits `self._svc_commands.run_rollback_sequence(n)`.

---

## 10. State split (reactive vs. service)

Rule: **state that Textual observes lives on `HermesApp`; state that's purely behavioral lives on the service.**

| Belongs on App (reactives, must stay) | Belongs on service (plain state) |
|---|---|
| `compact`, `agent_running`, `command_running`, `voice_mode`, `voice_recording` | `_browse_anchors: list`, `_browse_cursor: int` (BrowseService) |
| `clarify_state`, `approval_state`, `sudo_state`, `secret_state`, `undo_state` | `_helix_frame_cache`, phase timers (SpinnerService) |
| `browse_mode`, `browse_index`, `_browse_total`, `_browse_hint` | `_streaming_map: dict[str, StreamingTool]` (ToolRenderingService) |
| `status_*` fields | `_turn_tool_calls: dict[str, _ToolCallRecord]`, `_agent_stack` (ToolRenderingService) |
| `attached_images: reactive[list]` | `_sessions_index`, poll timer (SessionsService) |
| `spinner_label`, `_anim_hint`, `_completion_hint` | `_flash_timer`, `_error_clear_timer` (ThemeService) |
| `fps_hud_visible`, `context_pct`, `yolo_mode`, `session_label` | file-drop helpers' internal (WatchersService) |

**Rule for mutation:** services mutate App reactives by direct assignment (`self.app.status_error = "..."`). Textual fires the watcher → forwarder calls back into WatchersService → WatchersService may read from any service. No circular write path required; writes are event-scoped.

**Backward-compatible `@property` trick:** if a test asserts `app._turn_tool_calls`, Phase 2 adds:

```text
@property
def _turn_tool_calls(self) -> dict:
    return self._svc_tools._turn_tool_calls
```

Read-only view. Phase 3 removes the property; tests get updated.

---

## 11. Effort — why "1 week" is wrong

The parent proposal's "1 week" figure assumed:

1. 10 services extracted in a mechanical sweep.
2. One pass of grep-replace on tests.
3. MRO bug cleanup happens for free.

The reviewer flagged (correctly) that **realistic 1-week estimates always ignore tests.** This spec's 2.5–3 week estimate counts:

- Phase 1 alone is 2 days (wiring, test fixture, init order verification).
- Each of 10 service sub-phases in Phase 2 is ~0.5–1.5 days because **cross-service calls get rewritten** (`self._flash_hint(...)` → `self._svc_theme.flash_hint(...)` hundreds of places — mostly mechanical but needs care around adapter invariants).
- Test migration is gated by whether a test asserts on moved state (~30–60 real rewrites) — each needs thought, not grep.
- Soak period is mandatory: do **not** delete mixins in the same merge that adds services. Ship Phase 1+2, run for a week on trunk, then ship Phase 3 separately. Rollback path = `git revert` of Phase 3 merge, not a runtime flag.

---

## 12. Rollback and soak

### 12.1 Why not a runtime config flag

The reviewer noted parent §5's "each R-item behind a config flag" was written for user-facing changes (layouts, overlays). A structural refactor has no meaningful runtime bifurcation: you cannot run the same App with `compact: reactive[bool]` split across two implementations simultaneously. Mixins vs services is compile-time.

### 12.2 Branch-gated soak

- Phase 1 + 2 merge to `feat/textual-migration` as one commit range.
- Soak on trunk for ≥1 week while other R-items (e.g. R5 command palette) run against it. Observe test flake rate, gotcha count, import check.
- **Rollback:** `git revert <services-intro-merge-commit>`. Because Phase 1+2 is additive (mixins still exist, services added, call sites optional), revert is safe.
- Phase 3 ships as a **separate** commit range. Rollback of Phase 3 restores mixin files from revert; more invasive because test patches migrated. Keep a pre-Phase-3 tag (`pre-services-mixin-removal`) for fast recovery.

### 12.3 Soak exit criteria (to trigger Phase 3)

- Zero new "cross-service" bugs reported in the soak week.
- Test suite stable.
- `self._svc_X.` usage count >50 in new code written during soak — proves the layer is genuinely in use, not just scaffolding.

---

## 13. Risks

**R-A. Textual reactive watchers silently skip on the App.**
If a watcher becomes a 1-line forwarder and the forwarder raises, the exception is swallowed by Textual's watcher machinery and the reactive still mutates. Mitigation: include `traceback.print_exc()` in every forwarder body during Phase 2; remove in Phase 4 after logging no hits. Add test asserting each watcher's forwarder has no silent except path.

**R-B. MRO dependency assumed to be gone — isn't.**
Some tests may rely on a mixin's method being on the App class at import time (rare but possible via `hasattr(HermesApp, "_flash_hint")` checks). Audit: grep `hasattr(HermesApp` and `HermesApp\.` in tests. Expected: zero hits; confirmed via audit (§2).

**R-C. Service-held state lost on App restart (session switch).**
App-level reactives persist nothing; session switch does `execvp`, so state restarts. Service state is the same (reconstructed on `__init__`). No regression — but confirm `_browse_anchors` and `_streaming_map` are not expected to survive restart (they aren't in the current design).

**R-D. Circular import between services.**
Example: `ContextMenuService` wants to call `ThemeService._copy_text_with_hint`. Both live under `services/`. Resolved by using `self.app._svc_theme` at call time, not an import-time import. Service files import **only** from `services.base` and `hermes_cli.tui` leaf modules.

**R-E. `action_X` late binding.**
Textual resolves `action_X` with `getattr(self, "action_X")`. If someone forgets to add the App-level 1-line forwarder for a new action, the action silently fails. Mitigation: add a runtime self-check in `HermesApp.on_mount` that enumerates service methods starting with `action_` and asserts App has matching forwarders.

**R-F. Mixin-adapter pattern makes `self._flash_hint` appear in autocomplete but be "deprecated".**
Tag each adapter with `# DEPRECATED: Phase 3 removes this` and add a runtime `warnings.warn(..., DeprecationWarning, stacklevel=2)` during the soak week? **No** — warnings pollute test output. Use a lint rule in Phase 3 prep: grep for `self\._flash_hint\b` across code (not tests) and replace with `self._svc_theme.flash_hint`.

**R-G. _ToolCallRecord dataclass import location.**
Currently `hermes_cli.tui._app_tool_rendering._ToolCallRecord`. Moving to `hermes_cli.tui.services.tools._ToolCallRecord` breaks 6 test patches of `_time` at the mixin module. Mitigation: adapter-phase re-export `from hermes_cli.tui.services.tools import _ToolCallRecord, _time` in `_app_tool_rendering.py` so the old path resolves.

---

## 14. Gotchas (from skill.md and this audit)

- **`_app_overlay_watchers.py` was already deleted** mid-project in favor of consolidation into `_WatchersMixin`. Precedent: don't split behaviors too finely. OverlayWatcherService and ResizeWatcherService were considered (§4.1) and rejected — single `WatchersService` is the analog.
- **MRO stops mattering but init order matters instead.** Document init order in `app.py` as a code comment pointing at §3.5 of this spec.
- **`# type: ignore[attr-defined]` goes away** — services have real attributes, not MRO-dispatched names. Each removed `# type: ignore` is a small static-analysis win.
- **`call_later` has no delay param in Textual 8.x** (skill.md) — not affected by this refactor but several migrated methods use `set_timer` + timers; preserve timer cleanup in service teardown if services acquire lifecycle hooks (they shouldn't in this phase).
- **`Widget.app` is a read-only ContextVar property** (skill.md). Tests that use `PropertyMock` for `app` on widgets still work; services don't subclass Widget so not affected.
- **ReasoningFlowEngine re-declares parent fields** (skill.md precedent) — services should NOT inherit from each other to avoid reintroducing this class of bug. Flat list of 10 services under `AppService`; no deeper hierarchy.
- **Mixin `self.X  # type: ignore` appears ~80 times** across the 10 files. Phase 2 removes each one by rewriting to `self._svc_Y.X`.
- **`_app_utils.py::_CPYTHON_FAST_PATH` is imported by 4 other mixins** — keep `_app_utils.py` as a plain module, reference from services as `from hermes_cli.tui._app_utils import _CPYTHON_FAST_PATH`.

---

## 15. Non-goals

- **Not changing App's public API.** `app.write_output`, `app.apply_skin`, `app.mount_tool_block` are observable from outside (cli.py calls these). Public entry-point methods remain on App as forwarders to services **permanently** (not just during Phase 2).
- **Not renaming user-facing commands.** `/anim`, `/density`, `/skin` etc. all keep their names. CommandsService.handle_tui_command dispatches identically.
- **Not merging mixins.** One-to-one mapping to services (§3.3). Future R-items may add new services; they don't consolidate.
- **Not touching `_app_constants.py` or `_app_utils.py`.** Module-level support stays.
- **Not altering the reactive schema.** All 38 reactives on `HermesApp` stay in place with identical names and types (33 original + 5 added by R1: `planned_calls`, `turn_cost_usd`, `turn_tokens_in`, `turn_tokens_out`, `plan_panel_collapsed`).
- **Not refactoring widgets.** This is App-level only. Widgets in `hermes_cli/tui/widgets/` unchanged.
- **Not migrating `pane_manager.py`.** `PaneManager` (introduced by R2) already follows the service pattern and stays at `hermes_cli/tui/pane_manager.py`. Moving it into `services/` is post-R4 hygiene. R2-added pane action methods on `app.py` are already thin forwarders and are out of scope.
- **Not refactoring `body_renderers/`, `tool_blocks/`, `input/`.** Those are separately structured subpackages.
- **Not addressing R14 file-splits for oversized files.** `_app_commands.py` at 784 lines stays one service file; internal split (e.g. `CommandsService` + `AnimCommandsHandler`) is post-R4 hygiene.
- **Not changing test framework or fixtures.** `app.run_test()` + `pilot` stays.
- **Not altering `HermesApp.compose()`.** DOM composition untouched.

---

## 16. Deliverables summary

**Phase 1 (week 1):**
- `hermes_cli/tui/services/` (12 files: `__init__.py` + `base.py` + 8 domain service files (`io.py`, `spinner.py`, `tools.py`, `browse.py`, `context_menu.py`, `sessions.py`, `theme.py`, `commands.py`) + placeholder `watchers.py` + placeholder `keys.py`).
- `HermesApp.__init__` constructs 10 services in documented order.
- `tests/tui/test_services_wiring.py` — 6–8 tests.

**Phase 2 (week 2):**
- 10 services own their methods; mixins become 1-line-per-method adapter shells (still ~50–100 LOC each).
- In-tree callers updated to `self._svc_X.method(...)` style.
- Targeted test fixes (~10–50 per sub-phase).

**Phase 3 (week 3, post-soak):**
- 10 mixin files deleted.
- `class HermesApp(App):` (no mixin bases).
- Test migration pass: ~200 1-line edits + 30–60 rewrites.
- Skill.md updated: "HermesApp services map" replaces "HermesApp mixin map" table.

**Phase 4:**
- Docs pass in `CLAUDE.md`, `AGENTS.md`, any internal docs referencing mixin layer.
- Retire surviving `# type: ignore[attr-defined]` comments.

---

## 17. Open questions

1. **Do we want to keep `action_X` forwarders on the App in Phase 3, or can Textual be taught to look up actions on a namespaced object?** Textual 8.x does not support action lookup on objects other than the App; decision: keep forwarders permanently. Noted in §9.2.
2. **Service naming — `IOService` vs `OutputService` vs `TerminalIOService`?** This spec uses `IOService` (matches `_AppIOMixin`). Revisit if a second IO-shaped service shows up.
3. **Tests that mock the entire mixin class — do any exist?** Audit says no (`grep -r "Mock(spec=_.*Mixin)" tests/`). Confirmed safe.
4. **Should `BrowseService` own `_browse_anchors` while the reactive `browse_index` stays on App?** Yes — see §10. The reactive is the cursor; the anchor list is derived state.
5. **~~Can we do this in parallel with R2 (panes)?~~** **Resolved.** R2 merged at `07f72b9c` on 2026-04-22 into `feat/textual-migration`. R4 branches from that merge. No parallelism concern.

6. **F9 binding conflict (pre-existing, out of R4 scope):** R1 (`_app_key_handler.py:457`) binds F9 to toggling `plan_panel_collapsed` inside the `on_key` dispatcher body. R2 (`app.py` BINDINGS) binds F9 to `action_cycle_pane_forward`. The BINDINGS-level Textual action takes priority over `on_key` dispatch, so R2's binding silently wins and the R1 toggle is unreachable via F9. This conflict pre-dates R4 and should be fixed in a separate clean-up commit (rename the R1 shortcut to, e.g., `ctrl+p`), but R4 should **not** introduce additional F9 uses.

---

*End of spec. No code written. Effort budget: 2–3 weeks. Reviewer notes on scope, effort, and soak strategy incorporated.*
