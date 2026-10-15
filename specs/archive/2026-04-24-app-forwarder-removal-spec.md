# TUI — app.py Deprecated Forwarder Removal Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** M-1, R-1 (from tui-audit-2026-04-24.md)
**Test files:** `tests/tui/test_app_forwarder_removal.py` + updates to ~40 existing test files
**Estimated tests:** 43 new absence tests + ~40 existing test call-site updates

---

## Summary

43 DEPRECATED forwarder methods remain in `app.py` after the D7 cleanup. They
fall into two groups:

- **Phase A (10 methods)**: Zero external callers — delete immediately (two
  have internal `app.py` self-calls that are updated as part of the same
  deletion; no other files change).
- **Phase B (33 methods)**: Live production and/or test call sites that must
  be migrated to the service layer before deletion.

Phase A can ship as one PR. Phase B requires reading each call site; it can
ship as a second PR. Both are specified here with precise file+line callout.

---

## Phase A — Delete 10 zero-external-caller methods

### Problem

10 DEPRECATED methods in `app.py` have no external callers in production
code or tests. Two (`_init_sessions`, `_tick_duration`) have internal
`app.py` self-calls — those are updated inline as part of the same deletion.

**Sessions service forwarders (6 methods — zero external callers)**

| Method | Line | Forwards to |
|--------|------|-------------|
| `_refresh_session_bar` | 2428 | `_svc_sessions.refresh_session_bar()` |
| `_refresh_session_records_from_index` | 2434 | `_svc_sessions.refresh_session_records_from_index()` |
| `_on_session_notify_event` | 2453 | `_svc_sessions._on_session_notify_event()` |
| `_on_session_created` | 2462 | `_svc_sessions.on_session_created()` |
| `_do_kill_session` | 2468 | `_svc_sessions.do_kill_session()` |
| `_show_merge_overlay` | 2474 | `_svc_sessions.show_merge_overlay()` |

**Sessions service forwarders with internal app.py self-calls (2 methods)**

| Method | Line | Forwards to | Internal call site to update |
|--------|------|-------------|------------------------------|
| `_init_sessions` | 2419 | `_svc_sessions.init_sessions()` | `app.py:804 self._init_sessions()` → `self._svc_sessions.init_sessions()` |
| `_tick_duration` | 2191 | `_svc_spinner.tick_duration()` | `app.py:746 self.set_interval(1.0, self._tick_duration)` → `self.set_interval(1.0, self._svc_spinner.tick_duration)` |

Note: `_tick_duration` grep hits in `theme_manager.py`, `perf.py`, and `_streaming.py` are docstring references or a widget's own `_tick_duration` method — not calls to the app forwarder.

**Tools service forwarders (2 methods — zero external callers)**

| Method | Line | Forwards to |
|--------|------|-------------|
| `_get_output_panel` | 2211 | `_svc_tools._get_output_panel()` |
| `_current_message_panel` | 2214 | `_svc_tools.current_message_panel()` |

Note: `services/tools.py` calls `self._get_output_panel()` on the
`ToolRenderingService` — the service has its own `_get_output_panel` method
at `tools.py:51`; those are NOT calls to the app forwarder.

### Fix

Delete all 10 method bodies. For `_init_sessions` and `_tick_duration`,
also update the two internal app.py call sites in the same commit (lines 746
and 804). No other files change.

### Tests (10)

```python
@pytest.mark.parametrize("method", [
    "_refresh_session_bar", "_refresh_session_records_from_index",
    "_on_session_notify_event", "_on_session_created",
    "_do_kill_session", "_show_merge_overlay",
    "_init_sessions", "_tick_duration",
    "_get_output_panel", "_current_message_panel",
])
def test_deprecated_method_absent(method):
    assert not hasattr(HermesApp, method)
```

---

## Phase B — Migrate 33 methods with live callers

### Problem

33 DEPRECATED methods have active call sites in production modules and/or test
files. Each must be migrated before deletion.

#### B-1: Spinner service methods (5 methods)

Call sites span `app.py`, `services/watchers.py`, and `services/commands.py`.
Replace `self.app._xxx()` with the direct service call:

**`_tick_spinner`** — 1 production caller (internal app.py self-call); 4 test files  
Forwards to: `self._svc_spinner.tick_spinner()`

Production call site to update in `hermes_cli/tui/app.py`:
```
L744: self.set_interval(0.14, self._tick_spinner)  →  self.set_interval(0.14, self._svc_spinner.tick_spinner)
```

**`_build_hint_text`** — 0 production callers; 8 test files  
Forwards to: `self._svc_spinner.build_hint_text()`

**`_compute_hint_phase`** — 6 production callers (all in `services/watchers.py`); 1 test file  
Forwards to: `self._svc_spinner.compute_hint_phase()`

Production call sites to update in `hermes_cli/tui/services/watchers.py`:
```
L189: self.app._compute_hint_phase()  →  self.app._svc_spinner.compute_hint_phase()
L377: self.app._compute_hint_phase()  →  self.app._svc_spinner.compute_hint_phase()
L397: self.app._compute_hint_phase()  →  self.app._svc_spinner.compute_hint_phase()
L429: self.app._compute_hint_phase()  →  self.app._svc_spinner.compute_hint_phase()
L442: self.app._compute_hint_phase()  →  self.app._svc_spinner.compute_hint_phase()
L455: self.app._compute_hint_phase()  →  self.app._svc_spinner.compute_hint_phase()
```

**`_set_hint_phase`** — 8 production callers (all in `services/watchers.py`); 2 test files  
Forwards to: `self._svc_spinner.set_hint_phase()`

Production call sites in `hermes_cli/tui/services/watchers.py`:
```
L46:  self.app._set_hint_phase(...)  →  self.app._svc_spinner.set_hint_phase(...)
L64:  self.app._set_hint_phase(...)  →  self.app._svc_spinner.set_hint_phase(...)
L189: self.app._set_hint_phase(...)  →  self.app._svc_spinner.set_hint_phase(...)
L377: self.app._set_hint_phase(...)  →  self.app._svc_spinner.set_hint_phase(...)
L397: self.app._set_hint_phase(...)  →  self.app._svc_spinner.set_hint_phase(...)
L429: self.app._set_hint_phase(...)  →  self.app._svc_spinner.set_hint_phase(...)
L442: self.app._set_hint_phase(...)  →  self.app._svc_spinner.set_hint_phase(...)
L455: self.app._set_hint_phase(...)  →  self.app._svc_spinner.set_hint_phase(...)
```

**`_drawbraille_show_hide`** — 3 production callers (all in `services/commands.py`); 1 test file  
Forwards to: `self._svc_spinner.drawbraille_show_hide()`

Production call sites in `hermes_cli/tui/services/commands.py`:
```
L381: app._drawbraille_show_hide(...)  →  app._svc_spinner.drawbraille_show_hide(...)
L410: app._drawbraille_show_hide(...)  →  app._svc_spinner.drawbraille_show_hide(...)
L612: app._drawbraille_show_hide(...)  →  app._svc_spinner.drawbraille_show_hide(...)
```

---

#### B-2: Browse service methods (3 methods)

**`_rebuild_browse_anchors`** — 3 production callers (all in `tool_group.py`); 7 test files  
Forwards to: `self._svc_browse.rebuild_browse_anchors()`

Production call sites in `hermes_cli/tui/tool_group.py`:
```
L308: self.app._rebuild_browse_anchors()   →  self.app._svc_browse.rebuild_browse_anchors()
L728: group.app._rebuild_browse_anchors()  →  group.app._svc_browse.rebuild_browse_anchors()
L747: group.app._rebuild_browse_anchors()  →  group.app._svc_browse.rebuild_browse_anchors()
```

**`_jump_anchor`** — 6 production callers (all in `services/keys.py`); 2 test files  
Forwards to: `self._svc_browse.jump_anchor()`

Production call sites in `hermes_cli/tui/services/keys.py`:
```
L432: self.app._jump_anchor(+1)                         →  self.app._svc_browse.jump_anchor(+1)
L436: self.app._jump_anchor(-1)                         →  self.app._svc_browse.jump_anchor(-1)
L440: self.app._jump_anchor(+1, BrowseAnchorType.CODE_BLOCK) → self.app._svc_browse.jump_anchor(+1, BrowseAnchorType.CODE_BLOCK)
L444: self.app._jump_anchor(-1, BrowseAnchorType.CODE_BLOCK) → self.app._svc_browse.jump_anchor(-1, BrowseAnchorType.CODE_BLOCK)
L456: self.app._jump_anchor(+1, BrowseAnchorType.MEDIA) →  self.app._svc_browse.jump_anchor(+1, BrowseAnchorType.MEDIA)
L460: self.app._jump_anchor(-1, BrowseAnchorType.MEDIA) →  self.app._svc_browse.jump_anchor(-1, BrowseAnchorType.MEDIA)
```

**`_focus_tool_panel`** — 2 production callers (all in `services/keys.py`); 0 test files  
Forwards to: `self._svc_browse.focus_tool_panel()`

Production call sites in `hermes_cli/tui/services/keys.py`:
```
L322: self.app._focus_tool_panel(+1)  →  self.app._svc_browse.focus_tool_panel(+1)
L326: self.app._focus_tool_panel(-1)  →  self.app._svc_browse.focus_tool_panel(-1)
```

---

#### B-3: Commands service methods (6 methods)

**`_handle_tui_command`** — 2 production callers; 11 test files  
Forwards to: `self._svc_commands.handle_tui_command()`

Production call sites:
```
hermes_cli/tui/overlays/_legacy.py:222  self.app._handle_tui_command("/new")  →  self.app._svc_commands.handle_tui_command("/new")
hermes_cli/tui/services/keys.py:569     self.app._handle_tui_command(text)    →  self.app._svc_commands.handle_tui_command(text)
```

Test files (11): test_turn_undo_retry.py, test_session_overlay.py, test_tools_overlay.py,
test_startup_banner_polish.py, test_schedule_fast_commands.py, test_services_wiring.py,
test_ux_gaps.py, test_bash_passthrough.py, test_ux_audit_pass9.py,
test_slash_command_dispatch.py, test_slash_command_overlays.py

**`_handle_clear_tui`** — 1 production caller; 2 test files  
Forwards to: `self._svc_commands.handle_clear_tui()`

Production call site:
```
hermes_cli/tui/services/commands.py:155  app._handle_clear_tui()  →  app._svc_commands.handle_clear_tui()
```

Note: `app.py` wraps `handle_clear_tui` with `@work(thread=False, group="clear")`.
`CommandsService.handle_clear_tui` is `async`. The call site at `commands.py:155`
relies on this decorator to schedule execution without blocking. After deletion,
the call site must be updated to:
```python
app.run_worker(app._svc_commands.handle_clear_tui(), thread=False, group="clear")
```
Do NOT use `app.call_later(...)` — `call_later` invokes the callable but does not
await the returned coroutine, so the async body would be silently dropped.

Test files (2): test_slash_command_dispatch.py, test_slash_command_overlays.py

**`_open_tools_overlay`** — 1 production caller; 1 test file  
Forwards to: `self._svc_commands.open_tools_overlay()`

Production call site:
```
hermes_cli/tui/services/keys.py:468  self.app._open_tools_overlay()  →  self.app._svc_commands.open_tools_overlay()
```

**`_persist_anim_config`** — 3 production callers; 3 test files  
Forwards to: `self._svc_commands.persist_anim_config()`

Production call sites:
```
hermes_cli/tui/drawbraille_overlay.py:1239        self.app._persist_anim_config({...})  →  self.app._svc_commands.persist_anim_config({...})
hermes_cli/tui/widgets/anim_config_panel.py:557   self.app._persist_anim_config(vals)   →  self.app._svc_commands.persist_anim_config(vals)
hermes_cli/tui/services/keys.py:349               self.app._persist_anim_config({...})  →  self.app._svc_commands.persist_anim_config({...})
```

**`_update_anim_hint`** — 2 production callers; 2 test files  
Forwards to: `self._svc_commands.update_anim_hint()`

Production call sites:
```
hermes_cli/tui/services/tools.py:302  self.app._update_anim_hint()  →  self.app._svc_commands.update_anim_hint()
hermes_cli/tui/services/tools.py:352  self.app._update_anim_hint()  →  self.app._svc_commands.update_anim_hint()
```

**`_initiate_retry`** — 1 production caller; 3 test files  
Forwards to: `self._svc_commands.initiate_retry()`

Production call site:
```
hermes_cli/tui/tool_panel/_actions.py:178  self.app._initiate_retry()  →  self.app._svc_commands.initiate_retry()
```

---

#### B-4: Watchers service methods (2 methods)

**`_sync_compact_visibility`** — 2 production callers; 0 test files  
Forwards to: `self._svc_watchers.sync_compact_visibility()`

Production call sites:
```
hermes_cli/tui/services/sessions.py:62   self.app._sync_compact_visibility()  →  self.app._svc_watchers.sync_compact_visibility()
hermes_cli/tui/services/sessions.py:122  self.app._sync_compact_visibility()  →  self.app._svc_watchers.sync_compact_visibility()
```

**`_clear_attached_images`** — 1 production caller; 0 test files  
Forwards to: `self._svc_watchers.clear_attached_images()`

Production call site:
```
hermes_cli/tui/services/keys.py:580  self.app._clear_attached_images()  →  self.app._svc_watchers.clear_attached_images()
```

---

#### B-5: Session service widget callers (10 methods)

All callers are in `hermes_cli/tui/session_widgets.py`, `hermes_cli/tui/overlays/interrupt.py`,
and `hermes_cli/tui/services/keys.py`. Replace `app._xxx(...)` with the direct service call:

**`_open_new_session_overlay`** — 2 production callers; 1 test file  
Forwards to: `self._svc_sessions.open_new_session_overlay()`

Production call sites in `hermes_cli/tui/session_widgets.py`:
```
L108: self.app._open_new_session_overlay()  →  self.app._svc_sessions.open_new_session_overlay()
L214: app._open_new_session_overlay()       →  app._svc_sessions.open_new_session_overlay()
```

**`_flash_sessions_max`** — 1 production caller; 1 test file  
Forwards to: `self._svc_sessions.flash_sessions_max()`

Production call site in `hermes_cli/tui/session_widgets.py`:
```
L113: self.app._flash_sessions_max()  →  self.app._svc_sessions.flash_sessions_max()
```

**`_switch_to_session`** — 3 production callers; 1 test file  
Forwards to: `self._svc_sessions.switch_to_session()`

Production call sites in `hermes_cli/tui/session_widgets.py`:
```
L124: self.app._switch_to_session(target_id)  →  self.app._svc_sessions.switch_to_session(target_id)
L221: app._switch_to_session(sid)             →  app._svc_sessions.switch_to_session(sid)
L332: self.app._switch_to_session(sid)        →  self.app._svc_sessions.switch_to_session(sid)
```

**`_kill_session_prompt`** — 1 production caller; 0 test files  
Forwards to: `self._svc_sessions.kill_session_prompt()`

Production call site in `hermes_cli/tui/session_widgets.py`:
```
L228: app._kill_session_prompt(sid)  →  app._svc_sessions.kill_session_prompt(sid)
```

**`_open_merge_overlay`** — 1 production caller; 0 test files  
Forwards to: `self._svc_sessions.open_merge_overlay()`

Production call site in `hermes_cli/tui/session_widgets.py`:
```
L235: app._open_merge_overlay(sid)  →  app._svc_sessions.open_merge_overlay(sid)
```

**`_reopen_orphan_session`** — 1 production caller; 0 test files  
Forwards to: `self._svc_sessions.reopen_orphan_session()`

Production call site in `hermes_cli/tui/session_widgets.py`:
```
L242: app._reopen_orphan_session(sid)  →  app._svc_sessions.reopen_orphan_session(sid)
```

**`_delete_orphan_session`** — 1 production caller; 0 test files  
Forwards to: `self._svc_sessions.delete_orphan_session()`

Production call site in `hermes_cli/tui/session_widgets.py`:
```
L249: app._delete_orphan_session(sid)  →  app._svc_sessions.delete_orphan_session(sid)
```

**`_create_new_session`** — 1 production caller; 1 test file  
Forwards to: `self._svc_sessions.create_new_session()`

Production call site in `hermes_cli/tui/overlays/interrupt.py`:
```
L916: self.app._create_new_session(branch, self._ns_base, self)  →  self.app._svc_sessions.create_new_session(branch, self._ns_base, self)
```

**`_run_merge`** — 1 production caller; 0 test files  
Forwards to: `self._svc_sessions.run_merge()`

Production call site in `hermes_cli/tui/overlays/interrupt.py`:
```
L924: self.app._run_merge(...)  →  self.app._svc_sessions.run_merge(...)
```

**`_switch_to_session_by_index`** — 1 production caller; 1 test file  
Forwards to: `self._svc_sessions.switch_to_session_by_index()`

Production call site in `hermes_cli/tui/services/keys.py`:
```
L70: self.app._switch_to_session_by_index(n)  →  self.app._svc_sessions.switch_to_session_by_index(n)
```

Note: `test_session_widgets.py` monkeypatches several B-5 forwarders directly as
`app._xxx = lambda ...` (e.g. `app._open_new_session_overlay = lambda: ...`,
`app._switch_to_session = lambda sid: ...`, `app._create_new_session = lambda ...: ...`).
Those lambda assignments must also be updated to target the service method instead:
`app._svc_sessions.open_new_session_overlay = lambda: ...`, etc.

---

#### B-6: Session service test-only callers (4 methods)

These forwarders have no production callers but are used in test fixtures.
Replace in `tests/tui/test_session_widgets.py`:

**`_get_session_records`** — 0 production callers; 1 test file  
Forwards to: `self._svc_sessions.get_session_records()`

Test call sites in `tests/tui/test_session_widgets.py`:
```
L339: app._get_session_records()  →  app._svc_sessions.get_session_records()
L871: app._get_session_records()  →  app._svc_sessions.get_session_records()
```

**`_get_active_session_id`** — 0 production callers; 1 test file  
Forwards to: `self._svc_sessions.get_active_session_id()`

Test call site in `tests/tui/test_session_widgets.py`:
```
L354: app._get_active_session_id()  →  app._svc_sessions.get_active_session_id()
```

**`_poll_session_index`** — 0 production callers; 1 test file  
Forwards to: `self._svc_sessions.poll_session_index()`

Test call sites in `tests/tui/test_session_widgets.py`:
```
L1070: app._poll_session_index()  →  app._svc_sessions.poll_session_index()
L1090: app._poll_session_index()  →  app._svc_sessions.poll_session_index()
```

**`_handle_session_event`** — 0 production callers; 1 test file  
Forwards to: `self._svc_sessions.handle_session_event()`

Test call sites in `tests/tui/test_session_widgets.py`:
```
L979: app._handle_session_event(event)   →  app._svc_sessions.handle_session_event(event)
L996: app._handle_session_event(event)   →  app._svc_sessions.handle_session_event(event)
```

---

#### B-7: Tools service forwarders with test callers (3 methods)

**`_open_gen_block`** — 0 production callers; 5 test files  
Forwards to: `self._svc_tools.open_gen_block()`

Test files: `test_tool_panel.py`, `test_tool_accent.py`, `test_tool_header_bar.py`,
`test_tool_blocks.py`, `test_diff_affordance.py`

Replace all `app._open_gen_block(name)` → `app._svc_tools.open_gen_block(name)`.

**`_open_execute_code_block`** — 0 production callers; 2 test files  
Forwards to: `self._svc_tools.open_execute_code_block()`

Test files: `test_tool_panel.py`, `test_tool_blocks.py`

Replace all `app._open_execute_code_block(idx)` → `app._svc_tools.open_execute_code_block(idx)`.

**`_open_write_file_block`** — 0 production callers; 1 test file  
Forwards to: `self._svc_tools.open_write_file_block()`

Test file: `test_tool_panel.py`

Replace `app._open_write_file_block(idx, path)` → `app._svc_tools.open_write_file_block(idx, path)`.

---

### Test call-site migrations (Phase B)

All test files using `app._xxx(...)` get a simple search-and-replace to the
service layer. Methods with **0 test callers** require only production
call-site updates (documented per method above).

The mapping for all methods with test callers:

| Deprecated | Replace with |
|-----------|--------------|
| `app._tick_spinner()` | `app._svc_spinner.tick_spinner()` |
| `app._build_hint_text()` | `app._svc_spinner.build_hint_text()` |
| `app._compute_hint_phase()` | `app._svc_spinner.compute_hint_phase()` |
| `app._set_hint_phase(p)` | `app._svc_spinner.set_hint_phase(p)` |
| `app._drawbraille_show_hide(b)` | `app._svc_spinner.drawbraille_show_hide(b)` |
| `app._rebuild_browse_anchors()` | `app._svc_browse.rebuild_browse_anchors()` |
| `app._jump_anchor(d, t)` | `app._svc_browse.jump_anchor(d, t)` |
| `app._handle_tui_command(t)` | `app._svc_commands.handle_tui_command(t)` |
| `app._persist_anim_config(d)` | `app._svc_commands.persist_anim_config(d)` |
| `app._initiate_retry()` | `app._svc_commands.initiate_retry()` |
| `app._handle_clear_tui()` | `app._svc_commands.handle_clear_tui()` (see note above) |
| `app._open_tools_overlay()` | `app._svc_commands.open_tools_overlay()` |
| `app._update_anim_hint()` | `app._svc_commands.update_anim_hint()` |
| `app._open_new_session_overlay()` | `app._svc_sessions.open_new_session_overlay()` |
| `app._flash_sessions_max()` | `app._svc_sessions.flash_sessions_max()` |
| `app._switch_to_session(sid)` | `app._svc_sessions.switch_to_session(sid)` |
| `app._switch_to_session_by_index(n)` | `app._svc_sessions.switch_to_session_by_index(n)` |
| `app._create_new_session(b, base, ov)` | `app._svc_sessions.create_new_session(b, base, ov)` |
| `app._get_session_records()` | `app._svc_sessions.get_session_records()` |
| `app._get_active_session_id()` | `app._svc_sessions.get_active_session_id()` |
| `app._poll_session_index()` | `app._svc_sessions.poll_session_index()` |
| `app._handle_session_event(ev)` | `app._svc_sessions.handle_session_event(ev)` |
| `app._open_gen_block(name)` | `app._svc_tools.open_gen_block(name)` |
| `app._open_execute_code_block(idx)` | `app._svc_tools.open_execute_code_block(idx)` |
| `app._open_write_file_block(idx, path)` | `app._svc_tools.open_write_file_block(idx, path)` |

### Phase B tests (33)

33 absence tests — one per deleted method:

```python
@pytest.mark.parametrize("method", [
    # B-1 spinner
    "_tick_spinner", "_build_hint_text", "_compute_hint_phase",
    "_set_hint_phase", "_drawbraille_show_hide",
    # B-2 browse
    "_rebuild_browse_anchors", "_jump_anchor", "_focus_tool_panel",
    # B-3 commands
    "_handle_tui_command", "_handle_clear_tui", "_open_tools_overlay",
    "_persist_anim_config", "_update_anim_hint", "_initiate_retry",
    # B-4 watchers
    "_sync_compact_visibility", "_clear_attached_images",
    # B-5 session widget callers
    "_open_new_session_overlay", "_flash_sessions_max",
    "_switch_to_session", "_kill_session_prompt", "_open_merge_overlay",
    "_reopen_orphan_session", "_delete_orphan_session",
    "_create_new_session", "_run_merge", "_switch_to_session_by_index",
    # B-6 session test-only callers
    "_get_session_records", "_get_active_session_id",
    "_poll_session_index", "_handle_session_event",
    # B-7 tools test callers
    "_open_gen_block", "_open_execute_code_block", "_open_write_file_block",
])
def test_deprecated_method_absent(method):
    assert not hasattr(HermesApp, method)
```

---

## Implementation order

1. **Phase A first** — 10 method deletes + 2 inline app.py call-site updates; run targeted tests; one PR
2. **Phase B.4** — watchers (2+1 prod callers, 0 test files); lowest risk
3. **Phase B.1 spinner** — update app.py:744 + services/watchers.py + services/commands.py;
   update 4 test files (tick_spinner) + 8 test files (build_hint_text)
4. **Phase B.2 browse** — update tool_group.py + services/keys.py; update 9 test files
5. **Phase B.5** — session widget callers: update session_widgets.py + interrupt.py + keys.py;
   update test_session_widgets.py monkeypatches
6. **Phase B.6** — session test-only callers: update test_session_widgets.py
7. **Phase B.7** — tools test callers: update 5 test files (test_tool_panel.py, etc.)
8. **Phase B.3 commands** — most test churn (11 files for _handle_tui_command)

---

## Test file layout

```python
# tests/tui/test_app_forwarder_removal.py

class TestPhaseAAbsent:    # 10 tests — parametrize over Phase A list
class TestPhaseBAbsent:    # 33 tests — parametrize over Phase B list

# Total new: 43 tests
```

Existing test files updated (Phase B call-site migrations):
- Spinner (B-1): test_agent_running_ux.py, test_spinner_identity.py,
  test_tui_ux_audit_f.py, test_status_widgets.py (tick_spinner);
  test_ux_phase4_p3.py, test_ux_phase4_p1.py, test_tool_ux_pass7_c.py,
  test_hint_row_cap.py, test_tool_panel.py, test_tool_ux_pass5_d.py,
  test_tool_ux_pass7_d.py, test_tool_ux_pass8_a.py (build_hint_text);
  test_interrupt_hardening.py, test_services_wiring.py
- Browse (B-2): test_browse_nav_markers.py, test_scroll_integration.py,
  test_nested_browse_overlay.py, test_tui_ux_audit_d.py,
  test_tool_group_widget.py, test_inline_media.py, test_browse_markers.py,
  test_services_wiring.py
- Commands (B-3): test_turn_undo_retry.py, test_session_overlay.py,
  test_tools_overlay.py, test_startup_banner_polish.py,
  test_schedule_fast_commands.py, test_services_wiring.py, test_ux_gaps.py,
  test_bash_passthrough.py, test_ux_audit_pass9.py,
  test_slash_command_dispatch.py, test_slash_command_overlays.py,
  test_drawbraille_overlay.py, test_anim_engines_new.py, test_anim_overlay.py,
  test_nested_data_model.py, test_tool_panel.py
- Session widget callers (B-5): test_session_widgets.py
- Session test-only callers (B-6): test_session_widgets.py
- Tools test callers (B-7): test_tool_panel.py, test_tool_accent.py,
  test_tool_header_bar.py, test_tool_blocks.py, test_diff_affordance.py
