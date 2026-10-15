# TUI — Wire MCP Picker Overlay + /mcp + /reload-mcp Slash

**Status:** IMPLEMENTED
**Date:** 2026-05-20
**Branch base:** `feat/textual-migration`
**Addresses:** TUI-WIRE-2 (MCPPickerOverlay + slash entries)
**Test file:** `tests/tui/test_mcp_picker_overlay.py`
**Estimated tests:** 28

---

## Summary

`/reload-mcp` is registered in `hermes_cli/commands.py:314` (with alias
`reload_mcp` on :315) but `hermes_cli/tui/services/commands.py::handle_tui_command`
(line 64) has no branch for it — the slash falls through to the agent, which
silently ignores it. There is no MCP overlay in `hermes_cli/tui/overlays/`
(only `config.py`, `skill_picker.py`, `interrupt.py`, `reference.py`,
`proposed_preview.py`, `_legacy.py`). This spec adds `MCPPickerOverlay`
mirroring `SkillPickerOverlay` shape (modal `Widget` + `ModalOverlayMixin`,
two-pane list/detail), wires `/mcp [connect|disconnect <name>]` and
`/reload-mcp` slash dispatch, and reads server state from
`tools.mcp_tool._servers` (module-level `Dict[str, MCPServerTask]`, declared
at `tools/mcp_tool.py:1709`, guarded by `_lock` at `:2085`).

The reload action delegates to existing CLI logic at `cli.py:11633`
(`Hermes._reload_mcp`) via `app.cli._reload_mcp()` (same call shape used by
`_confirm_and_reload_mcp` at `cli.py:11587`). This avoids duplicating the
reconcile/diff/agent-tool-refresh logic.

**Out of scope:** optional `Ctrl+Shift+M` keybind — `app.py:302-330`
shows `ctrl+shift+a`, `ctrl+shift+h` but no `ctrl+shift+m`; the chord is
free. Deferred to a follow-up because it adds modal-routing concerns
orthogonal to overlay correctness.

**Architectural choice (justify):** `SkillPickerOverlay` is the closer
mirror than `ConfigOverlay` — both pickers list a homogeneous set of
named entities with a detail pane, support live filter, and are dismissed
on Esc. `ConfigOverlay` is tabbed and reactive to a config dict and is the
wrong shape for "list servers + show status".

---

## WIRE-MCP-OVERLAY-CLASS — Add MCPPickerOverlay widget

### Problem

No `MCPPickerOverlay` exists. `ls hermes_cli/tui/overlays/` returns
`config.py interrupt.py proposed_preview.py reference.py skill_picker.py`
(plus `_legacy.py`, `_modal_mixin.py`, `_adapters.py`, `_aliases.py`).

### Fix

Create `hermes_cli/tui/overlays/mcp_picker.py` containing
`class MCPPickerOverlay(ModalOverlayMixin, Widget)`. Structure mirrors
`SkillPickerOverlay` (`hermes_cli/tui/overlays/skill_picker.py:39`):

- `DEFAULT_CSS` — same dock/layer/border idiom as SkillPickerOverlay:49
- `compose()` — `Horizontal` with `picker-left` (Input filter + OptionList of
  servers) and `picker-right` (Static detail pane: name, transport, tools count,
  state, last error).
- `on_mount()` — populate via `_refresh_rows()`.
- Methods:
  - `_refresh_rows()` — under `_lock`, take a snapshot
    `snapshot = list(tools.mcp_tool._servers.items())` and also
    `errors = dict(tools.mcp_tool._server_error_counts)`; release the lock
    before rendering. Each row text = `f"{glyph} {name}"` where glyph =
    `"●"` connected (`server._ready.is_set()`) / `"○"` disconnected
    (`_ready` clear and `errors.get(name, 0) == 0`) / `"!"` error
    (`errors.get(name, 0) > 0`). `_server_error_counts` is the module-level
    `Dict[str, int]` declared at `tools/mcp_tool.py:1728`, mutated by
    `_bump_server_error()` at `:1741`. There is **no** per-instance
    `_consecutive_errors` attribute.
  - `_render_detail(name)` — show transport (stdio/http), tool count from
    `len(server._registered_tool_names)` (same pattern used at
    `tools/mcp_tool.py:3271,3319`), state, and "last error count"
    `_server_error_counts.get(name, 0)`. If `name is None` AND the
    snapshot is empty, render the empty-state line
    `"No MCP servers configured (see ~/.hermes/config.yaml)"`.
  - `action_connect()` / `action_disconnect()` — bound to `c` / `d`; call
    `app.cli._reload_mcp()` after toggling enabled state? **Open question:**
    `tools/mcp_tool.py` has no per-server `connect()` / `disconnect()`
    public API exposed today; only `shutdown_mcp_servers()` +
    `discover_mcp_tools()`. **Decision:** mark per-server connect/disconnect
    actions out of scope; the overlay is read-only + reload-all only.
- Triggered via `app._open_mcp_picker()` (new method, parallels
  `app._open_skill_picker` referenced at skill_picker.py:42).

### Tests (10)

- `test_overlay_class_exists_and_imports`
- `test_compose_yields_horizontal_with_filter_and_list`
- `test_refresh_rows_reads_mcp_servers_under_lock` — mocks `tools.mcp_tool._servers` with two fake `MCPServerTask` stubs; asserts `_lock.__enter__` called
- `test_glyph_connected_when_ready_event_set`
- `test_glyph_disconnected_when_ready_event_clear`
- `test_glyph_error_when_server_error_counts_gt_zero` — patches module-level `tools.mcp_tool._server_error_counts[name] = 3`; asserts glyph `"!"` (NOT a per-instance `_consecutive_errors` attribute — that does not exist)
- `test_refresh_rows_snapshots_under_lock_then_releases` — assert `_lock.__exit__` is called before any widget mutation (render runs from snapshot, not from live `_servers`)
- `test_render_detail_shows_tool_count_from_registered_tool_names`
- `test_render_detail_empty_when_no_selection`
- `test_esc_dismisses_overlay`
- `test_filter_input_narrows_list`

---

## WIRE-MCP-SLASH-BASE — `/mcp` opens overlay

### Problem

`handle_tui_command` (`hermes_cli/tui/services/commands.py:64`) has no
`/mcp` branch. The bare command falls through to the agent.

### Fix

Insert after the `/tools` block (line 118-120):

```python
if stripped == "/mcp":
    self.open_mcp_picker()
    return True
if stripped.startswith("/mcp "):
    args = stripped[len("/mcp "):].strip().split()
    self.handle_mcp_subcommand(args)
    return True
```

Add `open_mcp_picker()` and `handle_mcp_subcommand(args)` methods on the
same service class. `open_mcp_picker` calls `app.ctx.dismiss_all_info_overlays()`
then mounts/queries `MCPPickerOverlay` and calls `.show_overlay()`
(mirror the `/help` pattern at commands.py:132-139).

`handle_mcp_subcommand`: for now, only `list` is supported (alias of bare
`/mcp` — flashes "use bare /mcp" and opens overlay). `connect` / `disconnect`
flash `"Per-server connect/disconnect not implemented; use /reload-mcp"` —
see Open question in WIRE-MCP-OVERLAY-CLASS.

### Tests (6)

- `test_slash_mcp_returns_true_and_opens_overlay`
- `test_slash_mcp_calls_dismiss_all_info_overlays_first`
- `test_slash_mcp_list_opens_overlay`
- `test_slash_mcp_connect_flashes_unsupported`
- `test_slash_mcp_disconnect_flashes_unsupported`
- `test_unknown_mcp_subcommand_flashes_help`

---

## WIRE-MCP-SLASH-RELOAD — `/reload-mcp` slash branch

### Problem

`/reload-mcp` registered in `hermes_cli/commands.py:314` with alias `reload_mcp`
on :315 — but `handle_tui_command` has zero branches matching either form.

### Fix

In `handle_tui_command` (`hermes_cli/tui/services/commands.py`), insert after
the `/tools` branch:

```python
if stripped in ("/reload-mcp", "/reload_mcp"):
    self.handle_reload_mcp()
    return True
```

Add `handle_reload_mcp()`:

1. Check `app.cli` exists (attribute set at `app.py:465` —
   `self.cli = cli`) and has `_reload_mcp` attribute; else
   `app._flash_hint("No active CLI session", 2.0, level=_WARN)` and return.
2. Call `app.cli._reload_mcp()` (synchronous — same call site as
   `cli.py:11587, 11631`) inside a worker thread via
   `app.run_worker(..., thread=True, group="mcp-reload")` to avoid blocking
   the event loop (the method does blocking IO in `discover_mcp_tools`).
3. After the reload returns, the worker computes post-state **under
   `_lock`** with a snapshot pattern (do NOT hold `_lock` across render
   or flash):

   ```python
   with tools.mcp_tool._lock:
       new_count = len(tools.mcp_tool._servers)
       tool_count = sum(
           len(getattr(s, "_registered_tool_names", []))
           for s in tools.mcp_tool._servers.values()
       )
   ```

   `_registered_tool_names` pattern verified at
   `tools/mcp_tool.py:3271, 3319, 3374`.
4. Marshal the flash back to the event loop via
   `app.call_from_thread(app._flash_hint, f"MCP reloaded: {new_count} server(s), {tool_count} tool(s)", 2.0)`.

### Tests (6)

- `test_slash_reload_mcp_returns_true`
- `test_slash_reload_mcp_underscore_alias_handled`
- `test_handle_reload_mcp_calls_cli_reload`
- `test_handle_reload_mcp_runs_in_worker_thread` — assert `app.run_worker` called with `thread=True`
- `test_handle_reload_mcp_flashes_count_summary_on_success`
- `test_handle_reload_mcp_flashes_warning_when_no_cli`

---

## WIRE-MCP-LIST-LOAD + WIRE-MCP-STATUS-RENDER — Consolidated

These are realised inside `_refresh_rows()` and `_render_detail()` in
WIRE-MCP-OVERLAY-CLASS and are tested under that section. Not separate spec
issues; consolidating avoids the per-method test bloat that pushed estimate
over 35.

### Tests (3) — additional integration

- `test_refresh_rows_empty_list_when_no_servers_configured` — shows
  empty-state line "No MCP servers configured (see ~/.hermes/config.yaml)"
- `test_status_glyph_falls_back_to_disconnected_when_ready_attr_missing`
- `test_status_column_width_capped_at_2_cells`

---

## WIRE-MCP-SLASH-CONNECT / DISCONNECT — Deferred (out of scope)

`tools/mcp_tool.py` exposes only `shutdown_mcp_servers()` and
`discover_mcp_tools()` as the lifecycle surface (verified at
`tools/mcp_tool.py:1709,2085` + `cli.py:11633` import). No per-server
connect/disconnect public function exists. Adding one is a backend change
outside the TUI wiring spec scope.

`/mcp connect <name>` and `/mcp disconnect <name>` are intercepted by
`handle_mcp_subcommand` and flash a not-implemented hint
(see WIRE-MCP-SLASH-BASE tests). **Mark as out-of-scope:
requires MCP service module API extension.**

---

## WIRE-MCP-KEYBIND — Optional, deferred

`Ctrl+Shift+M` is unbound in `hermes_cli/tui/app.py:302-330`
(no collision with `ctrl+shift+a`, `ctrl+shift+h`). Wiring it is a one-line
`Binding` entry, but it adds modal-routing tests (priority, focus-stealing,
overlay-stacking with other modals). **Deferred to a follow-up spec** to keep
this one tight; once the overlay lands, the binding is a 1-issue micro-spec.

---

## Implementation order

1. **WIRE-MCP-OVERLAY-CLASS** first — the overlay must exist before slash entries can open it. Pure UI; no dependency on backend changes.
2. **WIRE-MCP-SLASH-BASE** — once the overlay class is callable from `app._open_mcp_picker`.
3. **WIRE-MCP-SLASH-RELOAD** — independent of overlay; can land in parallel with (2). Listed after for review-order simplicity.

---

## Test file layout

```python
# tests/tui/test_mcp_picker_overlay.py

class TestMCPPickerOverlayClass:        # 10 tests (WIRE-MCP-OVERLAY-CLASS)
class TestMCPSlashBase:                 # 6 tests  (WIRE-MCP-SLASH-BASE)
class TestMCPSlashReload:               # 6 tests  (WIRE-MCP-SLASH-RELOAD)
class TestMCPListLoadAndStatus:         # 3 tests  (LIST-LOAD + STATUS-RENDER)
class TestMCPOverlayLifecycle:          # 3 tests  (mount/show/dismiss integration)
# Total: 28 tests
```

All tests stub `tools.mcp_tool._servers` with `SimpleNamespace` fakes and
patch `_lock` to a no-op context manager. Overlay tests mount only the
overlay widget against a `_FakeInput` app stub — no full `HermesApp` boot.
Slash dispatch tests construct the `CommandsService` directly with a
`SimpleNamespace` app and assert return value + side effects.

---

## Review responses (pass 1)

### Reviewer-correct (fixes applied)

- **H-5 — `_consecutive_errors` does not exist.** Verified via grep:
  `MCPServerTask.__slots__` (`mcp_tool.py:1026`) lists no
  `_consecutive_errors`. Real signal is module-level
  `_server_error_counts: Dict[str, int]` at `:1728`, mutated by
  `_bump_server_error()` at `:1741`. `_refresh_rows()` and
  `_render_detail()` rewritten to snapshot
  `dict(_server_error_counts)` under `_lock` and inspect
  `errors.get(name, 0)`. Test renamed
  `test_glyph_error_when_server_error_counts_gt_zero` and patches the
  module-level dict directly.
- **H-6 — `cli.py:3271` was wrong file.** The
  `len(server._registered_tool_names)` pattern lives in
  `tools/mcp_tool.py:3271, 3319, 3374` (not `cli.py`). Spec re-cited.
- **M-1 / M-2 — Reload-while-modal-open + lock-across-render races.**
  `_refresh_rows()` now mandates explicit snapshot pattern
  (`with _lock: snapshot = list(_servers.items()); errors = dict(...)`)
  then releases the lock before any widget mutation. Added
  `test_refresh_rows_snapshots_under_lock_then_releases`.
- **M-3 — `/reload-mcp` count source pinned.** Spec now specifies
  worker computes `new_count = len(_servers)` and
  `tool_count = sum(len(s._registered_tool_names) ...)` **under
  `_lock`**, then marshals the flash via `app.call_from_thread`.
- **M-4 — Empty-state copy.** `_render_detail()` now renders
  `"No MCP servers configured (see ~/.hermes/config.yaml)"` when
  `name is None` AND snapshot is empty. Already covered by
  `test_refresh_rows_empty_list_when_no_servers_configured`.
- **L-1 — `app.cli` attribute verified.** Set at `hermes_cli/tui/app.py:465`
  (`self.cli = cli`); used at `services/commands.py:141, 188, 266, 267`.
  Citation added to WIRE-MCP-SLASH-RELOAD step 1.

### Reviewer checked the wrong tree (no action)

The pass-1 reviewer's HIGH-1 through HIGH-4 line-number objections all
target the root repo's pre-merge HEAD, not the worktree at
`5aad12a30`. Manually verified in the worktree at HEAD `5aad12a30`:

- `/reload-mcp` registered at `hermes_cli/commands.py:314` — confirmed.
- `_servers: Dict[str, MCPServerTask]` at `tools/mcp_tool.py:1709` — confirmed.
- `_lock = threading.Lock()` at `tools/mcp_tool.py:2085` — spec said
  `:2083`, real is `:2085`. **Off-by-2 corrected below.**
- `Hermes._reload_mcp` at `cli.py:11633` — confirmed.
- `_confirm_and_reload_mcp` at `cli.py:11562`; nested
  `self._reload_mcp()` at `cli.py:11587` — confirmed (`11631` also a
  valid call site inside the same method).

Worktree citations stand. The `:2083 → :2085` minor correction below
is the only line-number adjustment.
