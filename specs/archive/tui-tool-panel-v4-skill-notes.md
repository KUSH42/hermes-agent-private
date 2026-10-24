# Tool Panel v4 — Skill Notes (merge into tui-development)

Generated: 2026-04-19. Covers P1 + P2 + P3 implementation.
Target merge location: `references/` or inline in SKILL.md §Tool Panel v4.

---

## New modules

### `hermes_cli/tui/tool_category.py` (expanded from ~70 → ~520 lines)

Owns all tool classification, icon resolution, and MCP server metadata.
**Do not duplicate this logic elsewhere** — always call `spec_for()`.

Key exports:
| Symbol | What it does |
|--------|-------------|
| `ToolSpec` | Frozen dataclass — canonical per-tool descriptor. Immutable after construction. |
| `ToolCategory` | Enum: FILE / SHELL / CODE / SEARCH / WEB / AGENT / MCP / UNKNOWN |
| `CategoryDefaults` | Frozen dataclass: accent_var, glyph_var, ascii_fallback, args_formatter, result_parser, default_detail, default_collapsed_lines, icon_nf |
| `MCPServerInfo` | Frozen dataclass for MCP server metadata (icon, default_category) |
| `spec_for(name, args, schema)` | Full lookup: registry → MCP unwrap → arg heuristic → schema → UNKNOWN |
| `classify_tool(name)` | Back-compat shim → `spec_for(name).category` |
| `resolve_icon_final(spec, nerd_font)` | Public icon resolver. Always prefer over internal `_resolve_icon`. |
| `register_tool(spec, overwrite)` | Thread-safe registry insert. Raises on duplicate unless `overwrite=True`. |
| `register_mcp_server(server, ...)` | Register MCP server icon/category. Rejects names containing `__` or empty `icon_nf=""`. |
| `TOOL_REGISTRY` | `dict[str, ToolSpec]` — module-level, thread-safe behind `_REGISTRY_LOCK`. |
| `MCP_SERVER_REGISTRY` | `dict[str, MCPServerInfo]` — same. |
| `_SEED_SPECS` | 20 built-in tool specs registered at import time. |
| `_MCP_SERVER_ICON_SEED` | 10 known MCP servers (github, gitlab, notion, slack, linear, …). |

---

## Gotchas

### `spec_for("")` must not raise
Empty tool name reaches `ToolSpec(name="")` → `ValueError("non-empty")`.
**Fix:** guard at top of `spec_for`: return UNKNOWN sentinel when `name` is falsy.
`_tool_name or ""` pattern exists across the codebase (ToolPanel, ToolHeader) —
callers frequently pass `None`/`""` for tools with no name. Guard is load-bearing.

### `_category_glyph` must NOT call `ThemeManager.instance()`
Early implementation called `ThemeManager.instance().get(...)` for icon lookup.
`ThemeManager` has no `.instance()` classmethod — silently returns `""` on `AttributeError`.
**Fix:** `return _CATEGORY_DEFAULTS[cat].icon_nf` — reads from the module-level dict directly.
ThemeManager is for runtime color overrides, not static glyph lookup.

### MCP server names must NOT contain `__`
`register_mcp_server` rejects names with `__` because MCP canonical names are
`mcp__{server}__{tool}` — double-underscore is the delimiter. A server named
`"my__server"` would make tool names ambiguous.
Test server names that look like sentinel IDs (`"__test_svc__"`) will fail.
Use hyphen-delimited names in tests: `"test-svc"`, `"svr-icon"`.

### `_derive_mcp_spec` result must NOT be written to `TOOL_REGISTRY`
Derived MCP specs are ephemeral — computed on demand via `spec_for`.
Writing them to the registry would shadow explicit overrides registered later.
`test_mcp_derived_not_in_tool_registry` verifies this invariant.

### `ToolSpec` validation raises at construction time
`name=""` → ValueError, `provenance="bad provenance!"` → ValueError,
`primary_result="INVALID"` → ValueError.
Validation is in `__post_init__` (frozen dataclass). No lazy validation.

### TCSS variable declaration is required for new `$var` refs
Any new `$my-var` used in `.tcss` files must be declared at file scope in `hermes.tcss`.
`get_css_variables()` injection alone is insufficient — Textual's CSS parser rejects
undeclared `$var` refs at parse time with no error (silently missing).
Added `$tool-glyph-mcp: "󰡨";` for P1.

### WEB/MCP `emit_heartbeat` default
`ToolSpec.emit_heartbeat` defaults `False`. For MCP-derived WEB/MCP specs,
always set `emit_heartbeat=True` — MCP tools have no `streaming` annotation in
their schema and can run for minutes. The `_derive_mcp_spec` condition
`elif category in (WEB, MCP) and not inner_spec.streaming` was never True
because `inner_spec.streaming` defaults `True`. Fix: `elif category in (WEB, MCP)`.

---

## Patterns

### ToolSpec lookup chain
```
spec_for(name, args, schema)
    1. TOOL_REGISTRY.get(name) → explicit entry wins
    2. _parse_mcp_name(name) → recurse on inner + _derive_mcp_spec
    3. _classify_args(args) if args provided
    4. _classify_by_schema(schema) if schema provided
    5. ToolSpec(name=name, UNKNOWN, …)  ← fallback
```
Never shortcut past step 1. Explicit registry always wins (allows overrides).

### Classification priority (§4.1)
SHELL → CODE → SEARCH → WEB → AGENT → FILE → UNKNOWN
Exact key names only: `{"command", "cmd"}` / `{"code"}` / `{"query", "pattern"}` /
`{"url"}` / `{"thought", "description", "task"}` / `{"path", "file", "filename"}`.
Extra keys like `"search_query"`, `"file_path"`, `"shell"` are NOT in the set.

### `_classify_by_schema` vs `_classify_args`
`_classify_by_schema`: reads `schema["properties"]` keys (JSON schema).
`_classify_args`: reads live arg keys from the actual invocation.
`spec_for` prefers live args (step 3) over schema (step 4) for accuracy.

### Config flag guard pattern
```python
def _tool_panel_v4_enabled() -> bool:
    try:
        from hermes_cli.config import read_raw_config
        return bool(read_raw_config().get("display", {}).get("tool_panel_v4", False))
    except Exception:
        return False
```
Same pattern as `_tool_gutter_enabled()`, `_tool_panel_v2_enabled()`.
`read_raw_config()` is cached — safe to call in `render()` (60fps).

### Thread-safe registry access
All registry mutations use `_REGISTRY_LOCK` (threading.Lock).
`register_tool` and `register_mcp_server` acquire the lock.
`TOOL_REGISTRY.get()` reads are safe without the lock (CPython GIL + dict reads
are atomic for simple gets). Don't write registry entries outside the helpers.

---

## v4 P2 patterns

### `header_label_v4(spec, args, full_label, full_path, available, accent_color)`
Module-level function in `tool_blocks.py`. Returns `rich.text.Text`.
- `primary_arg="path"` → `_render_path_label` logic inline; `:{start}-{end}` from `args`
- `primary_arg="command"` → italic; `$` prefix only when `category == SHELL` AND `accent_color` non-empty
- `primary_arg="query"` → `bold italic` in `"quotes"`
- `primary_arg="url"` → dim scheme + bold host + dim path
- `primary_arg` in `{"thought", "description", "task"}` → italic dim, max 40 cells
- `primary_arg=None` → plain fallback

**SHELL `$` prefix is category-gated:** `accent_color` arg alone is not enough —
check `spec.category == ToolCategory.SHELL` too. Otherwise non-SHELL command tools
(e.g. hypothetical `run_command` in MCP) get `$` prefix incorrectly.

### `_format_duration_v4(elapsed_ms: float) -> str`
```
< 50 ms  →  ""          (omit entirely)
50–5000  →  "NNNms"     (integer ms)
> 5000   →  "N.Ns"      (one decimal second)
```
Streaming ticker still runs at 10Hz (0.1s interval). The streaming duration
uses this format while `_spinner_char` is set. On completion, `_elapsed_ms`
is computed from `_stream_started_at` and formatted once.

### `ToolHeader._elapsed_ms` and `_header_args`
Two new v4 fields on `ToolHeader`:
- `_elapsed_ms: float | None` — raw elapsed time; set by `_tick_duration` and `complete()`
- `_header_args: dict` — live tool args; set via `set_args()`; used by `header_label_v4`
  for line_range display and future primary-arg lookups.

### v4 render path is a separate method
`_render_v4()` is a separate method returning `Text | None`. Returns `None` on
import errors to fall back to v2. This isolates v4 code from the v2 render path
and makes the v4/v2 split explicit:
```python
def render(self):
    if _tool_panel_v4_enabled():
        result = self._render_v4()
        if result is not None:
            return result
    # v2 path continues…
```

### v2 flags remain functional when v4 off
`_hidden`, `_bold_label`, `_shell_prompt`, `_hide_duration`, `_compact_tail` —
all preserved and checked in the v2 code path. Do NOT remove them until v4 is
stable and the flag is flipped default-on.

---

## Files that move together (v4 additions)

- `hermes_cli/tui/tool_category.py` with `tests/tui/test_tool_spec.py`
- `hermes_cli/tui/tool_blocks.py` (header_label_v4, _format_duration_v4, ToolHeader._render_v4)
  with `tests/tui/test_tool_header_v4.py`
- `hermes_cli/tui/app.py` (MCPServerRegistered/Disconnected messages)
  with appropriate integration tests
- `hermes_cli/tui/hermes.tcss` for any new `$var` declarations
- `hermes_cli/config.py` for new display flags

---

## Config flags added (v4)

| Key | Default | What it gates |
|-----|---------|---------------|
| `display.tool_panel_v4` | `False` | Master v4 switch: header_label_v4, _render_v4, _format_duration_v4 |
| `display.mcp_microcopy` | `True` | MCP provenance line in microcopy (P3) |

---

## Test invariants

- `test_v2_parity` must pass with `tool_panel_v4=False` before each phase lands.
- Seed specs (`read_file`, `bash`, `web_search`, `terminal`) must always be in TOOL_REGISTRY.
- `terminal` must have `render_header=False` and `terminal_inline=True`.
- `_derive_mcp_spec` result must NOT appear in TOOL_REGISTRY after `spec_for`.
- Thread-safety test: 20 concurrent `register_tool(overwrite=True)` calls must not corrupt registry.
- TCSS var test: `$tool-glyph-mcp` must appear in `hermes.tcss` content.

---

## P3 pre-notes (streaming microcopy + adaptive flush)

### Architecture decision: Static in ToolBodyContainer
Microcopy row goes inside `ToolBodyContainer`, above `CopyableRichLog`.
Always composed (not dynamically mounted) but hidden via CSS until
`elapsed_s >= 0.5`. Dynamic mounting mid-stream risks `before=` anchor
resolution gotcha (see `reference_textual_mount_order.md`).

### Adaptive flush: stop + restart timer
Textual timer intervals are fixed at creation. To change rate:
```python
self._render_timer.stop()
self._render_timer = self.set_interval(1/hz, self._flush_pending)
```
Track `_flush_slow: bool` to avoid stopping/restarting on every tick.
Reset to 60Hz on any `append_line()` call; drop to 10Hz after 2s idle.
Spinner timer stays at 0.25s regardless.

### MCP provenance line stays after complete()
All other category microcopy clears on `complete()`.
MCP line `▸ mcp · {server} server` persists (it's informational metadata,
not progress feedback).

### `_bytes_received` tracking
`self._bytes_received: int = 0` in `StreamingToolBlock.__init__`.
Incremented in `append_line(raw)` via `self._bytes_received += len(raw)`.
`len(raw)` (char count) is good enough for progress display.

### `ToolSpec.primary_result` valid values
`"text"` is NOT a valid `primary_result`. The valid set is:
`['bytes', 'diff', 'done', 'lines', 'matches', 'none', 'results', 'status']`
FILE read tools use `"lines"` or `"bytes"`. FILE write tools use `"done"`.
`streaming_microcopy.py` distinguishes read vs write via `primary_result in ("lines", "bytes")`.

### `ToolBodyContainer` always composes the microcopy Static
The `.--microcopy` Static is always in the DOM — never dynamically mounted.
Hidden (`display: none`) by default; shown by adding `--active` class.
This avoids the `before=` anchor resolution gotcha when mounting mid-stream.
`StreamingToolBlock.on_mount()` caches the ref: `_microcopy_widget = self._body.query_one(".--microcopy")`.

### Adaptive flush: stop + restart, not modify
Textual timer intervals are immutable. To change rate:
```python
self._render_timer.stop()
self._render_timer = self.set_interval(1/hz, self._flush_pending)
```
Guard with `_flush_slow: bool` to avoid stop/restart on every tick.
Calling `stop()` from within the timer callback (i.e., from `_flush_pending`) is safe.

### MCP provenance line persists; all others clear on `complete()`
`_clear_microcopy_on_complete()` checks `spec.category == ToolCategory.MCP`
and skips clearing. All non-MCP categories: remove `--active`, clear text.

---

## v4 P4 patterns

### `ResultSummaryV4` schema
Frozen dataclass (slots=True). Fields: `primary: str | None`, `exit_code`, `chips`,
`stderr_tail`, `actions`, `artifacts`, `is_error`, `error_kind`.
`chips/actions/artifacts` are `tuple[..., ...]` (immutable). Never use lists — `tuple()` not `[]`.

### `ParseContext` input struct
```python
ParseContext(complete: ToolComplete, start: ToolStart, spec: ToolSpec)
```
`ToolComplete.raw_result` is `object` (str | dict). Always call `_raw_str(raw)` before
string operations. Never assume it's a str.

### Payload cap: 64 KiB
`Action.payload` must go through `_truncate_payload(text)` which returns `(text, truncated: bool)`.
Set `payload_truncated=True` if truncated. Cap is `_PAYLOAD_CAP = 65536`.

### `"text"` is NOT a valid `primary_result`
Valid set: `['bytes', 'diff', 'done', 'lines', 'matches', 'none', 'results', 'status']`.
FILE read → `"lines"` or `"bytes"`. FILE write → `"done"`. MCP → `"results"`.

### `_humanize_bytes` vs `_kb`
- `_humanize_bytes(b)` in `tool_result_parse.py`: returns `"Nb"` / `"N.Nkb"` / `"N.Nmb"` / `"N.Ngb"` (lowercase)
- `_kb(b)` in `streaming_microcopy.py`: returns `"NB"` / `"N.NkB"` (B uppercase, only two scales)
These are separate functions — don't cross-import.

### Hero chip: `_primary_hero` field on `ToolHeader`
`ToolHeader._primary_hero: str | None` is set by `ToolPanel.set_result_summary_v4()`.
Displayed in `_render_v4()` tail between line count and duration.
Gate: `result_hero=True` config flag (default True) AND `_primary_hero is not None`.
Style: `"bold red"` on error, `"dim green"` on success.

### `FooterPane.update_summary_v4()` owns all v4 chip rendering
Chips → colored spans. Stderr tail → dim red. Actions → `[hotkey] label` dim hints.
Artifacts → icon + label dim cyan. Do NOT re-use `update_summary()` (v2 method) for v4 — they
have different input shapes.

### `ToolPanel.set_result_summary_v4()` wiring pattern
```python
panel.set_result_summary_v4(summary)
# → sets _block._header._primary_hero = summary.primary
# → calls _footer_pane.update_summary_v4(summary)
# → auto-level: error promotes L0→L1; non-error calls _apply_complete_auto_level()
# → footer visibility: show when chips/stderr/actions/artifacts present AND level > 0
```
Access header via `getattr(self._block, "_header", None)` — `_block` may be any Widget.

### `parse(ctx)` dispatch is category-keyed
```python
_V4_PARSERS = {"file": file_result_v4, "shell": shell_result_v4, ...}
cat = ctx.spec.category.value  # "file", "shell", etc.
```
`ToolCategory.value` returns the lowercase string (`"shell"`, not `"SHELL"`).
Fallback: `generic_result_v4` for unknown/unregistered categories.

### Flaky test: `test_highlighted_removed_after_timeout`
In `test_history_search.py`. Passes in isolation; fails under full async suite
due to timing sensitivity. Pre-existing — not caused by v4 changes. Skip or
`--deselect` if blocking CI. Root cause: async timer races between tests.

### Config flags added (P4)
| Key | Default | What it gates |
|-----|---------|---------------|
| `display.result_hero` | `True` | Show `_primary_hero` in ToolHeader tail after completion |

---

## v4 P5 patterns (ToolGroup widget)

### ToolGroup DOM structure
```
ToolGroup
├── GroupHeader     (1 line; render() → Text; not focusable)
└── GroupBody       (height auto; padding-left 2; vertical layout)
    ├── ToolPanel   (child 1)
    └── ToolPanel   (child 2+)
```

### _maybe_start_group vs _schedule_group_widget
- `_maybe_start_group(message_panel, new_panel)` — called BEFORE mount; CSS path only when `tool_group_widget=False`
- `_schedule_group_widget(new_panel)` — called AFTER normal mount when `tool_group_widget=True`; fires `_group_reparent_worker`
- Both always apply CSS classes for compatibility (§9.3 invariant)

### `_group_reparent_worker` guards
1. `_find_rule_match` returns None → skip
2. `existing_panel` is streaming (`_is_streaming`) → skip
3. Either panel not attached → skip
4. `_get_tool_group(existing)` is not None → `_do_append_to_group` (3b path)
5. Else → `_do_apply_group_widget` (3c path: create new group)
Exception → swallow silently (CSS already applied)

### Browse mode ToolGroup integration
- `_rebuild_browse_anchors`: ToolGroup adds 1 TOOL_BLOCK anchor with label `"Group▾/▸ · {summary} (N)"`
- ToolHeaders inside a **collapsed** ToolGroup are skipped from anchors
- ToolHeaders inside an **expanded** ToolGroup ARE added as individual anchors
- `Enter` on focused ToolGroup → toggle collapsed; expand → `focus_first_child()`
- `Esc` while child of GroupBody is focused → pop focus to parent ToolGroup (first press)
- `Esc` while ToolGroup itself is focused → exit browse mode (second press)

### `ToolGroup.on_tool_panel_completed`
Stops the event (so it doesn't bubble past the group) and calls `recompute_aggregate()`.
Fires whenever a child ToolPanel posts `ToolPanel.Completed`.

### `recompute_aggregate` N>20 bound
Skips recompute when `len(children) > 20` — O(N²) guard. Aggregate may be stale.

### Rule 4 dropped in widget path
`_find_rule_match` (widget path) omits Rule 4 (same-dir chain).
`_find_rule_match_css` (CSS path) includes Rule 4. Both used independently.

### Config flags added (P5)
| Key | Default | What it gates |
|-----|---------|---------------|
| `display.tool_group_widget` | `False` | Real ToolGroup widget (opt-in; battle-tested before flip) |

---

## v4 P6 patterns (OmissionBar keyboard + focused-panel hint row)

### OmissionBar keyboard — ToolPanel BINDINGS
Three new bindings added to `ToolPanel.BINDINGS`:
```python
Binding("+", "action_expand_lines", ...)
Binding("-", "action_collapse_lines", ...)
Binding("*", "action_expand_all_lines", ...)
```
Actions delegate to `_get_omission_bar()` → `bar._do_expand_one/collapse_one/expand_all`.
All three are no-ops when no OmissionBar is present (guard in `_get_omission_bar`).

### `_get_omission_bar()` guard
```python
def _get_omission_bar(self):
    from hermes_cli.tui.tool_blocks import OmissionBar as _OB
    block = self._block
    bar = getattr(block, "_omission_bar", None)
    if isinstance(bar, _OB) and getattr(block, "_omission_bar_mounted", False):
        return bar
    return None
```
Checks both `_omission_bar` type AND `_omission_bar_mounted` flag. Both must be True.

### Focused-panel hint row
`_hint_row: Static` composed into `ToolPanel` after FooterPane (always in DOM).
Content updated via `watch_has_focus` — content-only update, no `display` change.
This avoids layout refreshes that interfere with click hit-testing (documented gotcha).

```python
def watch_has_focus(self, value: bool) -> None:
    if self._hint_row is None:
        return
    if value:
        self._hint_row.update(self._build_hint_text())
    else:
        self._hint_row.update("")
```

**Do NOT use `on_focus`/`on_blur`** — they trigger layout refreshes that break child
click hit-testing. `watch_has_focus` is safe because it only updates Static content.

### `_build_hint_text()` content
Returns a `rich.text.Text` object (not a plain str). Content:
- Always: `d/D detail  0-3 level  Enter toggle  c copy`
- When OmissionBar present: adds `+/- lines  * all` between Enter and c

### CSS for hint row
```css
ToolPanel .--focus-hint {
    height: auto;
    color: $text-muted;
    padding: 0 2;
}
```
`height: auto` — empty content = 0 height, so no wasted line when unfocused.
No `display: none` toggle needed — empty content collapses the widget.

---

## v4 P7 patterns (/tools timeline overlay)

### New module: `hermes_cli/tui/tools_overlay.py`

`ToolsScreen(Screen)` — full `Screen` (not a Widget overlay), pushed via `push_screen`.
Snapshot is **frozen at construction** — no live reactives inside the Screen.

Key exports:
| Symbol | Role |
|--------|------|
| `ToolsScreen(snapshot)` | Full-screen timeline. `snapshot = app.current_turn_tool_calls()` at activation. |
| `render_tool_row(entry, cursor, turn_total_s, term_w)` | Pure function → `rich.Text`, no DOM access. |
| `_split_flex(flex)` | Returns `(label_w, gantt_w)`; mandatory post-clamp: `gantt_w = min(gantt_w, flex - label_w)`. |
| `_compute_turn_total_s(snapshot)` | `max(start_s + dur_ms/1000, default=0)` floored at 0.001. |

### Turn tracking in `HermesApp`

Two new attrs in `__init__` (near `_active_streaming_blocks`):
```python
self._turn_tool_calls: list[dict] = []
self._turn_start_monotonic: float | None = None
```

**`open_streaming_tool_block`:** records entry with `dur_ms=None`; sets
`_turn_start_monotonic` on first call of the turn; assigns `id=f"tool-{tool_call_id}"`
to the `ToolPanel` via `MessagePanel.open_streaming_tool_block(panel_id=...)`.

**Duplicate ID guard:** if a panel with `id="tool-{tool_call_id}"` already exists in DOM
(same `tool_call_id` reused), `panel_id` is set to `None` to avoid Textual `DuplicateIds`.
The old panel keeps its ID; jump-to-panel from the overlay may not resolve — acceptable.

**`close_streaming_tool_block` + `_with_diff`:** update matching `_turn_tool_calls` entry
with `dur_ms` (parsed from `"Xs"` format → `int(float(s[:-1]) * 1000)`) and `is_error`.

**`watch_agent_running(True)`:** resets both attrs to `[]` / `None`.

**`current_turn_tool_calls()`:** returns `list(self._turn_tool_calls)` — shallow copy.
Never return the live list; caller may iterate from event loop while orchestrator appends
from worker thread (GIL doesn't make that safe for `list[:]` iteration).

### `MessagePanel.open_streaming_tool_block` signature change

```python
def open_streaming_tool_block(self, label, tool_name=None, panel_id=None) -> Widget:
    ...
    panel = _ToolPanel(block, tool_name=tool_name, id=panel_id)
```

`panel_id=None` → no ID assigned (Textual `Widget(id=None)` is valid, means no ID).

### Activation

**`/tools`** in `_handle_tui_command`:
```python
if stripped == "/tools":
    self._open_tools_overlay()
    return True
```

**`T`** in browse mode `on_key` block (after `M` branch, before printable catch-all):
```python
elif key == "T":
    self._open_tools_overlay()
    event.prevent_default()
    return
```

`_open_tools_overlay()`: config gate → `_dismiss_all_info_overlays()` → empty guard →
`push_screen(ToolsScreen(snapshot))`. Does NOT check `agent_running` — overlay is valid
mid-stream.

### Screen vs Widget — first `push_screen` in hermes-agent

`ToolsScreen` is the first `Screen` pushed via `push_screen` / `pop_screen` in this repo.
Key differences from Widget overlays:
- Owns focus stack completely — no `inp.disabled=True` hack needed.
- `_dismiss_all_info_overlays()` does **NOT** affect it (no `--visible` CSS class).
- Dismissed only via `self.app.pop_screen()` in `action_dismiss_overlay`.
- `Escape` is `priority=True` in BINDINGS; `action_dismiss_overlay` is `async def`.

### `on_key` in ToolsScreen — async escape handler

Filter-input escape is handled in `async def on_key`:
```python
async def on_key(self, event):
    if event.key == "escape":
        fi = self.query_one("#filter-input", Input)
        if fi.display:
            fi.display = False; fi.value = ""
            await self._apply_filter()   # MUST await — async coroutine
            event.prevent_default()
            return
    # falls through → BINDINGS escape → action_dismiss_overlay
```
First Escape closes filter; second Escape closes overlay.

### Timer cancellation in `on_unmount`

```python
def on_unmount(self):
    if self._stale_timer is not None:
        self._stale_timer.stop()
```
Without this, `_update_staleness_pip` fires after Screen unmount → `NoMatches` on DOM queries.

### `_apply_filter` / `_rebuild` must be `async def`

Both call `await listview.clear()` / `await listview.append(...)`.
A bare `self._apply_filter()` (without `await`) silently discards the coroutine and the
ListView never repopulates. All call sites must `await`.

### Gantt bar width math

Fixed column total: 26 cells (`1+5+3+3+2+2+9+1`).
`flex = term_w - 26`. Width guard: `flex < 26` → fallback message, no rows rendered.
`render_tool_row` calls `_, gantt_w = _split_flex(flex)` internally — `gantt_cells` must
equal `gantt_w`, not a hardcoded value.

For in-progress (`dur_ms=None`): `bar_cells=1`, bar string `"━⠋"`, dur_col `" ⠋ …     "`.
All-in-progress degenerate: `turn_total_s=0.001`; `offset_cells` forced to 0 (not derived
from `start_s / turn_total_s` which would overflow).

### Export path

```python
ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
path = hermes_root / ".hermes" / f"tools_{ts}.json"
```
`hermes_root` detected by walking up from `Path.cwd()` looking for `.hermes/` dir.
`json.dumps` + `path.write_text` is synchronous — acceptable for ≤200 calls (≤50kb).
No `@work` needed. Error paths: `PermissionError`, `OSError` → `_flash_hint`.

---

## v4 P8 — DONE (2026-04-19)

All feature guards deleted, v2 dead paths removed, config keys stripped.
1989 tests passing post-graduation.

**What was deleted:**
- `_tool_panel_v4_enabled()`, `_tool_panel_v2_enabled()`, `_group_widget_enabled()`, `_tool_gutter_enabled()` — all guard functions gone
- `_apply_group_css()`, `_find_rule_match_css()`, `_maybe_start_group()` — CSS grouping path removed; widget path (`_schedule_group_widget`) is now always active
- Config keys `display.tool_panel_v4`, `display.tool_panel_v2`, `display.tool_group_widget`, `display.result_hero` — stripped from `DEFAULT_CONFIG`
- `TestV2Parity` class in test files → replaced with `TestV4DurationFormat` / `TestV4BaselineFormat`

**Invariants after graduation:**
- `ToolHeader.render()` always calls `_render_v4()`; v2 path gone
- `_format_duration_v4` always active: `<50ms → ""`, `50–5000ms → "Nms"`, `>5s → "N.Ns"`
- Widget grouping (`ToolGroup` reparent) always runs; CSS class path is dead
- `ToolPanel.on_mount()`: `add_class("tool-panel--accent")` unconditional

**Stale test pattern fixed (3 places):**
Tests asserting `block._header._duration == "2.3s"` break because `_on_stream_complete`
always computes actual elapsed from `_stream_started_at` (set in `on_mount`), not the
`duration` string argument. Pattern: `assert isinstance(block._header._duration, str)`.

---

## Post-graduation UX quick wins (2026-04-19)

Filed via deep UX review session. All shipped same session as P8.

### AGENT visibility fixes
- `_CATEGORY_DEFAULTS[AGENT].default_detail` changed `0 → 1` — body visible by default
- AGENT gutter opacity `20% → 40%` in `hermes.tcss`
- `agent_result_v4` success: `primary=None → "✓ done"` — header shows completion signal
- Test `TestAgentResultV4.test_success_no_primary` → `test_success_primary_done`

### Icon always colored after complete()
`ToolHeader._is_complete: bool = False` added. Set `True` in `_on_stream_complete` when
`_spinner_char = None`. Render check: `elif self._is_complete or self._duration:` → green.
Before: tools completing in <50ms (where `_format_duration_v4` returns `""`) showed dim icon.
Icon now always settles to green/red regardless of duration.

### Media mount preserves body
`_try_mount_media()`: removed `self._body.remove_children()` before `mount(InlineImage)`.
Image now appended after RichLog content, not replacing it.

### FILE diff collapse threshold 20 lines
`_on_stream_complete()` now calls `spec_for(self._tool_name)` and uses
`_collapse_threshold = 20` when `spec.primary_result == "diff"` (else global `COLLAPSE_THRESHOLD=3`).
Tools: `write_file`, `edit_file`, `create_file`, `str_replace_editor`, `patch`.

### Uniform microcopy — CODE, AGENT, UNKNOWN
`streaming_microcopy.py` additions:
- `CODE` → `▸ N lines · NkB` (same as SHELL)
- `AGENT` → `▸ thinking…` (static, no counters)
- `UNKNOWN` → `▸ N lines`

Tests: `TestMicrocopyNoOp` class replaced with `TestMicrocopyCode`, `TestMicrocopyAgent`, `TestMicrocopyUnknown`.

### FooterPane stderr split row
`FooterPane` now has two Static children: `.footer-main` and `.footer-stderr`.
When `summary.stderr_tail` is non-empty, `has-stderr` class added → second row visible.
`stderr: {tail}` in dim red, up to 120 chars.
CSS: `height: auto; layout: vertical` on `FooterPane` (was `height: 1; layout: horizontal`).
`FooterPane.compact > .footer-stderr { display: none; }` preserves compact mode.

### Header-tail chips promotion
`ToolHeader._header_chips: list[tuple[str, str]] = []` — promoted chip text+style pairs.
Rendered in `_render_v4()` tail after `_primary_hero`.
`set_result_summary_v4()` in `ToolPanel` filters `summary.chips` — skips chips whose text
appears in `_primary_hero` (already shown), promotes up to 2 non-redundant chips.
MCP source chip (`mcp:server`) is the primary beneficiary — shows in header at all levels.

### Stale duration test pattern
`test_streaming_tool_block.py` + `test_tool_output_integration.py`: exact duration string
assertions changed to `assert isinstance(block._header._duration, str)`. See P8 stale test
section above — same root cause.

---

## Binary collapse — DONE (2026-04-19)

Spec: `/home/xush/.hermes/tui-tool-panel-spec-binary-collapse.md` (Draft 5 final).
Tests: 1958 passing post-impl.

### What changed

- `detail_level: reactive[int]` (L0–L3) **replaced** with `collapsed: reactive[bool]` on `ToolPanel`
- `ArgsPane` class **deleted** from `tool_panel.py`
- `tool_args_format.py` **deleted** (module + test file)
- `CategoryDefaults`: removed `args_formatter` (was field 4) and `default_detail` (was field 6)
  Fields are now: `accent_var, glyph_var, ascii_fallback, result_parser, default_collapsed_lines, icon_nf`
- `ToolPanel.BINDINGS`: removed `d/D/0/1/2/3`; kept `enter/+/-/*`
- `_apply_complete_auto_level` → `_apply_complete_auto_collapse`; fires at `set_result_summary_v4` only
- `STB.complete()` inner collapse block removed; ToolPanel drives collapse instead

### Binary collapse architecture invariant

**`watch_collapsed` hides `block._body` (ToolBodyContainer), NOT BodyPane.**
BodyPane always stays visible so ToolHeader (inside BodyPane → ToolBlock) remains
clickable for expand. Previously, hiding BodyPane also hid ToolHeader → second click impossible.

```python
def watch_collapsed(self, old: bool, new: bool) -> None:
    body_container = getattr(self._block, "_body", None)
    if body_container is not None:
        body_container.styles.display = "none" if new else "block"
    # FooterPane separately controlled...
```

CSS `ToolPanel ToolBodyContainer { display: block; }` in `hermes.tcss` ensures
ToolBodyContainer starts visible inside ToolPanel (overrides DEFAULT_CSS `display: none`).
Python inline `styles.display` then overrides the CSS rule when collapsed.

### Browse a/A key handler — ToolPanel queries

After binary collapse, `block._body.has_class("expanded")` is no longer the collapse
signal. Browse mode `a`/`A` handler in `app.py` now queries **ToolPanel**, not ToolBlock:

```python
elif key == "a":
    from hermes_cli.tui.tool_panel import ToolPanel as _TP
    for panel in self.query(_TP):
        if panel.collapsed:
            panel.action_toggle_collapse()
elif key == "A":
    from hermes_cli.tui.tool_panel import ToolPanel as _TP
    for panel in self.query(_TP):
        if not panel.collapsed:
            panel.action_toggle_collapse()
```

### ToolBlock.toggle() delegation

When `header._panel` is set (block inside ToolPanel), `toggle()` delegates:
```python
panel = getattr(self._header, "_panel", None)
if panel is not None:
    panel.action_toggle_collapse()
    return
```
`_body.has_class("expanded")` and `_header.collapsed` are no longer toggled for in-panel blocks.
For bare ToolBlocks (no ToolPanel), old behavior still applies.

### Error promotion

`_apply_complete_auto_collapse()`: if `rs.is_error and self.collapsed → self.collapsed = False`.
Errors always force-expand regardless of threshold. User override respected first (unless error).

### Auto-collapse threshold

Default: `_CATEGORY_DEFAULTS[category].default_collapsed_lines`.
Diff special-case: `primary_result == "diff"` → threshold = 20 lines.
Never auto-collapses at mount — only fires in `set_result_summary_v4()`.

### Test patterns after binary collapse

- Check `panel.collapsed is True/False` instead of `block._body.has_class("expanded")`
- Check `block._body.styles.display == "none"` when collapsed (not BodyPane display)
- `BodyPane.styles.display` is always `"block"` or `""` (never `"none"`)
- Tests for `a/A` browse key must create ToolPanels via `mount_tool_block()` — bare ToolBlock
  mounts (legacy path) are NOT affected by the ToolPanel-querying key handler
