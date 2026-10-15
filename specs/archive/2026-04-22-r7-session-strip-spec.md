# R7 — Session Strip + Session Mirror Pane

**Status:** Approved  
**Priority:** P1  
**Depends on:** R2 (pane layout — implemented), R3 Phase D (SessionOverlay dropdown — this spec completes it), Parallel Sessions (implemented)  
**Goal:** Make parallel sessions first-class in the TUI — top-docked strip with live state pills, `Alt+1..9` switching, and a read-only right-pane mirror of any background session's output.

---

## 1. Problem

Parallel worktree sessions are a core Hermes feature, but the TUI barely admits they exist:

- `SessionBar` is bottom-docked, hidden unless explicitly enabled, and shows only ●/○ with no state detail (no glyph for thinking vs writing vs idle vs error).
- Background sessions emit to `output.jsonl` with no way to follow them live from the active session.
- Switching sessions requires clicking a button; no keyboard shortcut exists.
- `_SessionNotification` toasts appear in the main output area, not on the session pill.
- R3 Phase D ("SessionOverlay body → dropdown") was explicitly deferred pending this spec.
- `Ctrl+Shift+H` opens the session overlay as a modal — heavyweight for a 2-session workflow.

---

## 2. Goals

1. `SessionStrip` replaces `SessionBar`: top-docked, always visible when ≥2 parallel sessions exist.
2. Each pill shows: `name · state-glyph · turn-counter` where state-glyph is `●` thinking / `✎` writing / `⏸` idle / `✗` error.
3. `Alt+1..9` switches foreground session by pill index.
4. `_SessionNotification` flashes on the session's pill instead of in the output area.
5. `Ctrl+Shift+\` opens a read-only `SessionMirrorPanel` in the right pane, tailing the selected background session's `output.jsonl`. A second press closes it.
6. R3 Phase D: `SessionOverlay` becomes a dropdown anchored below the strip's `⊕` button.
7. All state reads use the existing 2s `_poll_session_index` cadence — no new polling loops; `turn_count` flows through `sessions.json` via `SessionRecord`.

---

## 3. Non-Goals

- Bi-directional interaction from the mirror pane (it is strictly read-only).
- inotify / filesystem watcher (2s polling is sufficient and consistent with existing cadence).
- More than one mirror pane simultaneously.
- Routing user input to a background session from the TUI.
- Per-session separate `OutputPanel` instances in the mirror (plain text from `output.jsonl` only).

---

## 4. Design

### 4.1 SessionStrip widget

```
┌─────────────────────────────────────────────────────────────────┐
│ ● main · ● · 3  ○ feat/auth · ✎ · 7  ○ fix/bug · ⏸ · 1   ⊕  │  ← dock: top, height 1
└─────────────────────────────────────────────────────────────────┘
```

**Location:** `hermes_cli/tui/session_widgets.py` — replaces `SessionBar` (class renamed, CSS class `SessionBar` in DEFAULT_CSS updated to `SessionStrip`).  
**CSS:** `dock: top; height: 1;` (was `dock: bottom`).  
**Visibility:** `display: none` default → `display: block` via `--sessions-enabled` class, applied by `SessionsService` when `len(sessions) >= 2`.

**Pill format:** `{marker} {branch_short} · {state_glyph} · {turn_n}`
- `marker`: `●` active session, `○` background.
- `branch_short`: last path component of branch name, max 14 chars, `…` suffix if truncated.
- `state_glyph` + `turn_n`: read from `SessionRecord.agent_running`, `SessionRecord.last_event`, `SessionRecord.turn_count` (all sourced from `sessions.json` — see §4.4).

**State glyph table:**

| `agent_running` | `last_event` | Glyph | Style |
|---|---|---|---|
| True | `"tool_start"` or `"stream_start"` | `●` | `$warning` |
| True | `"write_start"` or `"tool_write"` | `✎` | `$warning` |
| True | anything else | `●` | dim `$warning` |
| False | `"error"` | `✗` | `$error` |
| False | anything | `⏸` | `$text-muted` |

**Pill click:** calls `_svc_sessions.switch_to_session(session_id)` — same as existing `SessionBar` handler.

**`⊕` button (rightmost):** opens `SessionDropdown` (§4.3). At `max_sessions`, shown in dim style; click flashes "max sessions reached".

**Narrow terminal fallback (< 80 cols):** show only `marker · state_glyph` per pill, drop branch name and turn counter. Pills that don't fit are replaced with `… +N`.

### 4.2 SessionMirrorPanel widget

**Location:** `hermes_cli/tui/session_widgets.py` (new class in same file).  
**Purpose:** Read-only live tail of a background session's `output.jsonl`, hosted in `PaneContainer#pane-right`.

```
SessionMirrorPanel (Widget)
├── Static#smp-header  "── mirror: feat/auth ──"
└── RichLog#smp-log    markup=False, highlight=False, auto_scroll=True
```

**API:**
```python
class SessionMirrorPanel(Widget):
    def load_session(self, session_id: str, jsonl_path: Path) -> None:
        """Configure mirror target. Called once from action_toggle_session_mirror."""

    def _poll(self) -> None:
        """set_interval(2.0) callback. Reads new lines since _last_ts, appends to log."""
```

**Tail logic:**
```python
def _poll(self) -> None:
    for entry in tail_lines(self._jsonl_path, since_ts=self._last_ts):
        self._log.write(entry["text"])
        self._last_ts = max(self._last_ts, entry["ts"])
```

`tail_lines(path, since_ts)` is a **module-level helper in `headless_session.py`** (same file as `OutputJSONLWriter`):
```python
def tail_lines(path: Path, since_ts: float = 0.0) -> list[dict]:
    """Return entries from output.jsonl with ts > since_ts. O(n) scan; ≤2000 lines."""
    ...
```

`SessionMirrorPanel` imports it: `from hermes_cli.tui.headless_session import tail_lines`.  
No circular import: `headless_session.py` has no Textual imports; `session_widgets.py` → `headless_session.py` is a one-way dependency.

**Poll interval:** `self._poll_timer = self.set_interval(2.0, self._poll)` started in `on_mount`. When ended-session is detected, `self._poll_timer.stop()` is called to prevent further polls.  
**On target session becoming foreground:** `action_toggle_session_mirror` removes panel, collapses right pane.  
**When target session exits:** `_poll` also reads `sessions.json` via `SessionIndex.get_sessions()` each tick; if own `session_id` is no longer present, updates `#smp-header` to `"── mirror: name (ended) ──"` and stops the interval timer.

### 4.3 SessionDropdown (R3 Phase D)

**Replaces:** `SessionOverlay` modal trigger from `Ctrl+Shift+H`.  
**Location:** `hermes_cli/tui/overlays/_legacy.py` — `SessionOverlay.open_sessions()` gains `anchor: Widget | None = None`.

When `anchor` is provided, the overlay positions itself below the strip button:
```python
if anchor is not None:
    r = anchor.region          # Region(x, y, width, height) — event-loop only
    self.styles.offset = Offset(r.x, r.y + 1)
```

`SessionOverlay` is already `position: absolute` in its CSS (`layer: overlay`). The offset positions it below the strip row. Esc closes it (existing `action_dismiss` binding unchanged).

`Ctrl+Shift+H` retained as alias calling `open_sessions(anchor=None)` — preserves centered fallback.

### 4.4 `turn_count` in `SessionRecord` + `sessions.json`

**Design:** `turn_count` flows through `sessions.json` via `SessionRecord`, identical to `agent_running` and `last_event`. No separate `state.json` read needed in the strip.

**`session_manager.py` change:**
```python
@dataclass
class SessionRecord:
    id: str
    branch: str
    ...
    agent_running: bool = False
    last_event: str = ""
    turn_count: int = 0          # NEW — incremented on each agent_running True→False
```

**Active session** — `SessionsService.update_own_state(agent_running, last_event)` (new method):
- Called from `HermesApp.watch_agent_running` after the existing watcher logic.
- Reads own record from `sessions.json`, sets `agent_running`, `last_event`.
- When `agent_running=False` and previous value was `True` → increments `turn_count`.
- Writes back via `SessionIndex.write_session_record()` (new method, added in Step 2, with `fcntl.flock`).

**Background sessions** (`HeadlessSession`) — `_update_state(**kwargs)` (new method):
```python
def _update_state(self, **kwargs: object) -> None:
    """Merge kwargs into sessions.json SessionRecord for own session_id."""
    from hermes_cli.tui.session_manager import SessionIndex, SessionRecord
    idx = SessionIndex(self._session_dir.parent / "sessions.json")
    data = idx.read()   # returns dict with "sessions" list; safe concurrent read
    recs = {s.get("id"): s for s in data.get("sessions", [])}
    raw = recs.get(self._session_id, {"id": self._session_id, "branch": ""})
    if "agent_running" in kwargs:
        if not kwargs["agent_running"] and raw.get("agent_running", False):
            kwargs["turn_count"] = raw.get("turn_count", 0) + 1
    raw.update({k: v for k, v in kwargs.items()})
    recs[self._session_id] = raw
    data["sessions"] = list(recs.values())
    idx.write(data)     # write() handles fcntl.flock internally
```

`HeadlessSession` calls `_update_state(agent_running=True)` at agent loop start and `_update_state(agent_running=False, last_event="done")` at end — leveraging existing `cli.run()` entry/exit. No per-turn callback needed.

`SessionIndex` needs two new helpers:
- `get_record(session_id) -> SessionRecord | None` — finds record by id in data.
- `write_session_record(rec: SessionRecord)` — upserts record into data, locks, writes.

### 4.5 Notification flash on pill

`_NotifyListener` receives JSON payload → calls `app.call_from_thread(app._svc_sessions.on_notify_event, event)`.

In `SessionsService.on_notify_event` (existing `handle_session_event` method, renamed for clarity):
```python
from hermes_cli.tui.services.feedback import NORMAL
strip = self.app.query_one(SessionStrip)
if strip.has_class("--sessions-enabled"):
    try:
        self.app.feedback.flash(
            f"session-pill::{session_id}",
            message,
            duration=3.0,
            priority=NORMAL,
        )
    except KeyError:
        # Pill not yet registered (strip mounting race) — fall back to toast
        self._mount_session_notification(message)
else:
    # Fallback: mount _SessionNotification toast in output area (existing path)
    self._mount_session_notification(message)
```

`PillAdapter(ChannelAdapter)` registered per pill in `SessionStrip.on_mount`, deregistered in `on_unmount`. Writes to `btn.label` on flash; restores original label on expire.

### 4.6 `Ctrl+Shift+\` — toggle session mirror

Binding in `app.py` BINDINGS:
```python
Binding("ctrl+shift+\\", "toggle_session_mirror", "Session mirror", show=False, priority=True),
```

`action_toggle_session_mirror()` (on `HermesApp`):
1. If `SessionMirrorPanel` mounted in `#pane-right` → call `_svc_sessions.close_mirror()` (removes panel, collapses right pane via `_pane_manager`).
2. Else if no other sessions (no sessions with ID ≠ own session ID, whether headless or other TUI) → flash `"no other session to mirror"` and return.
3. Else if exactly one other session → call `_svc_sessions.open_mirror(session_id)`.
4. Else (multiple other sessions) → open `SessionDropdown` with a "select session to mirror" prompt.

`SessionsService.open_mirror(session_id)`:
- Resolves `jsonl_path = session_dir / session_id / "output.jsonl"`.
- Mounts `SessionMirrorPanel` into `app.query_one("#pane-right")`.
- Calls `_pane_manager.set_mirror_session(session_id)` (new method).
- Stores pre-open collapse state: `_mirror_pre_collapsed = _pane_manager.is_collapsed(PaneId.RIGHT)`.
- Expands right pane if collapsed: `_pane_manager.set_pane_collapsed(PaneId.RIGHT, False)` then `_pane_manager._apply_layout(app)` — same pattern as `action_toggle_right_pane` in `app.py`.

`SessionsService.close_mirror()`:
- `app.query_one(SessionMirrorPanel).remove()`.
- `_pane_manager.set_mirror_session(None)`.
- `_pane_manager.set_pane_collapsed(PaneId.RIGHT, self._mirror_pre_collapsed)` then `_pane_manager._apply_layout(app)` — restores prior state.

**SINGLE layout (< 120 cols):** right pane doesn't exist → flash `"widen terminal to ≥120 cols for session mirror"` and no-op.

### 4.7 PaneManager additions

```python
def set_mirror_session(self, session_id: str | None) -> None:
    self._mirror_session_id = session_id

def get_mirror_session(self) -> str | None:
    return getattr(self, "_mirror_session_id", None)

def set_pane_collapsed(self, pane_id: PaneId, collapsed: bool) -> None:
    """Set collapse flag only — caller must call _apply_layout(app) to update visuals.
    Consistent with existing toggle_left/right_collapsed() + _apply_layout() pattern."""
    if pane_id == PaneId.LEFT:
        self._left_collapsed = collapsed
    elif pane_id == PaneId.RIGHT:
        self._right_collapsed = collapsed
```

`dump_state` includes `"mirror_session_id": self._mirror_session_id`. `load_state` reads it with `state.get("mirror_session_id")` (default `None`) — backward compatible with existing `layout.json` files.

### 4.8 Multi-TUI active session set

Allows multiple simultaneous full TUI instances (one per terminal window), each watching its own session in the strip and receiving notifications from background headless sessions.

**`sessions.json` schema change:**
```json
// Before
{"active_session_id": "abc123", "sessions": [...]}

// After
{"active_session_ids": ["abc123", "def456"], "sessions": [...]}
```

**`SessionIndex` new/changed methods:**
```python
def add_active(self, session_id: str) -> None:
    """Locked — adds session_id to active_session_ids set."""

def remove_active(self, session_id: str) -> None:
    """Locked — removes session_id from active_session_ids set."""

def get_active_ids(self) -> list[str]:
    """Unlocked read — returns list; stale reads acceptable."""

# Compat accessor (existing read callers unchanged):
def get_active_id(self) -> str:
    """Returns first active ID or '' — backward compat for existing read-only callers."""
```

**Backward compat read:** `SessionIndex.read()` checks for legacy `active_session_id` (str) key; if present and `active_session_ids` absent, wraps it in a list. Written back as `active_session_ids` going forward.

**`update_active()` removed:** All existing call sites (in `SessionsService.init_sessions()` and session switch paths) are updated to `add_active()` directly. Keeping a compat alias with "clear + set" semantics would cause multi-TUI stomp: two TUI windows racing on `update_active` would each clear the other's registration. No alias — update call sites.

**`SessionsService` changes:**
- `init_sessions()`: call `index.add_active(own_session_id)` after registering own record. Also prunes stale entries: any ID in `active_session_ids` whose `notify.sock` does not exist on disk is removed (handles TUI crashes that skip `remove_active`).
- On TUI exit: register a cleanup hook via `AgentLifecycleHooks` (or `App.on_unmount`) that calls `index.remove_active(own_session_id)`.

**`HeadlessSession._on_complete()` change — broadcast to all active TUIs:**
```python
def _on_complete(self) -> None:
    from hermes_cli.tui.session_manager import SessionIndex, send_notification
    idx = SessionIndex(self._session_dir.parent / "sessions.json")
    active_ids = idx.get_active_ids()
    for active_id in active_ids:
        if active_id != self._session_id:
            send_notification(
                str(self._session_dir.parent / active_id / "notify.sock"),
                {"type": "agent_complete", "session_id": self._session_id, "message": "agent finished"},
            )
```
`send_notification` already returns `False` silently on connection failure — stale socket entries are safe.

**Strip display with multiple active TUIs:** Each TUI instance knows its own session ID and marks itself as `●` (active). Other sessions — whether headless or another TUI instance — are shown as `○` from its strip's perspective. The `active_session_ids` set is used only for notification routing, not for strip marker logic.

---

### 4.9 New CSS vars

Two new component vars (required in `COMPONENT_VAR_DEFAULTS`, `hermes.tcss` declaration block, and all 4 bundled skins):

| Var | Default | Used by |
|---|---|---|
| `session-strip-bg` | `#1a1a1a` | `SessionStrip` background |
| `session-mirror-header-color` | `#555555` | `SessionMirrorPanel` header dim text |

---

## 5. Design Decisions

**Top vs bottom dock:** R7 spec mandates top. Bottom is already crowded with 3 docked widgets (StatusBar, HintBar, VoiceStatusBar). Top placement matches VSCode/Zed tab-bar conventions.

**`turn_count` through `sessions.json` not `state.json`:** The strip's `_rebuild` is driven by `SessionRecord` objects from `sessions.json` (single dict read per 2s tick). Adding a per-session `state.json` read would require N file reads per tick (N = session count). `sessions.json` is the authoritative index; adding `turn_count` there keeps the single-read path.

**`agent_running` transition detection in `_update_state` vs per-turn callback:** `HeadlessSession` calls `cli.run()` which is opaque. Adding a per-turn callback would require changes to the agent loop. Detecting the `True→False` transition on `_update_state` is self-contained and requires no agent changes.

**`Alt+1..9` not `Ctrl+1..9`:** `Ctrl+1..9` is unreliable — many terminals (rxvt, some VTE variants) send bare digits for `Ctrl+digit`, colliding with typing in the input. `Alt+1..9` is transmitted correctly in xterm-family terminals and is consistent with the existing `Alt+[` / `Alt+]` pane bindings in R2.

**`tail_lines` in `headless_session.py`:** It logically belongs with `OutputJSONLWriter.load_lines()` (same file, same data format). The one-way import (`session_widgets → headless_session`) introduces no circular dependency.

**`SessionDropdown` via existing `SessionOverlay` + `anchor=`:** Reuses all session list rendering, keyboard navigation, and Esc handling. Only positioning changes. Adding `anchor=None` is backward compatible — `Ctrl+Shift+H` continues to call with no anchor.

**`active_session_ids` list not `active_session_id` string:** A set of active IDs allows multiple simultaneous TUI windows without coordination. Any TUI process registers itself on start and deregisters on clean exit; stale entries from crashes are pruned at the next TUI start by checking socket file existence. `send_notification` failure on a dead socket is already silent — no new error handling required.

---

## 6. Configuration

No new config keys. Existing `display.sessions.*` governs strip visibility.

```yaml
# ~/.hermes/hermes.yaml (existing keys, unchanged)
display:
  sessions:
    enabled: true          # SessionStrip visible when >= 2 sessions
    max_sessions: 8
    session_dir: ~/.hermes/sessions
```

---

## 7. Files Changed

**New files:**

| File | Purpose |
|---|---|
| `tests/tui/test_session_multi_tui.py` | Step 0: A1–A5 multi-TUI active set tests |
| `tests/tui/test_session_strip.py` | Steps 2–4: T0–T15 strip + glyph + pill tests |
| `tests/tui/test_session_mirror.py` | Steps 5–6: M1–M16 mirror panel + toggle tests |
| `tests/tui/test_session_dropdown.py` | Step 7: D1–D6 dropdown anchor tests |

**Modified files:**

| File | Change |
|---|---|
| `hermes_cli/tui/session_widgets.py` | Rename `SessionBar` → `SessionStrip`, `dock: top`; add `SessionMirrorPanel`; add `PillAdapter`; update all `SessionBar` CSS type names |
| `hermes_cli/tui/headless_session.py` | Add module-level `tail_lines(path, since_ts)` helper; add `HeadlessSession._update_state()`; update `_on_complete()` to broadcast to all `active_session_ids` |
| `hermes_cli/tui/session_manager.py` | Add `turn_count: int = 0` to `SessionRecord`; add `SessionIndex.get_record()` + `write_session_record()` + `add_active()` + `remove_active()` + `get_active_ids()`; compat read-only accessor `get_active_id`; remove `update_active` (call sites updated to `add_active`); backward compat read of legacy `active_session_id` string key |
| `hermes_cli/tui/services/sessions.py` | Add `update_own_state(agent_running, last_event)`; add `flash_pill(session_id, msg)`; add `open_mirror()` / `close_mirror()`; rename `handle_session_event` → `on_notify_event` (with compat alias); register `PillAdapter` channels; wire `Alt+1..9` dispatch; call `index.add_active(own_id)` + prune stale active IDs in `init_sessions()`; register `remove_active` cleanup hook on TUI exit |
| `hermes_cli/tui/services/watchers.py` | Update `SessionBar` → `SessionStrip` import + `query_one` call |
| `hermes_cli/tui/pane_manager.py` | Add `set_mirror_session()`, `get_mirror_session()`, `set_pane_collapsed(pane_id, collapsed)`; include `mirror_session_id` in `dump_state`/`load_state` |
| `hermes_cli/tui/overlays/_legacy.py` | `SessionOverlay.open_sessions(anchor=None)` — offset positioning when anchor provided |
| `hermes_cli/tui/app.py` | Import `SessionStrip`; update `compose()` mount order (strip before StatusBar in dock stack); add `Binding("ctrl+shift+\\", ...)` + `action_toggle_session_mirror()`; add `Alt+1..9` bindings; call `_svc_sessions.update_own_state()` from `watch_agent_running` |
| `hermes_cli/tui/hermes.tcss` | `SessionStrip` top-dock styles; `SessionMirrorPanel` styles; declare `$session-strip-bg` + `$session-mirror-header-color`; pill flash CSS |
| `hermes_cli/tui/theme_manager.py` | Add `session-strip-bg` + `session-mirror-header-color` to `COMPONENT_VAR_DEFAULTS` |
| `skins/matrix.yaml`, `catppuccin.yaml`, `solarized-dark.yaml`, `tokyo-night.yaml` | Add `session-strip-bg` + `session-mirror-header-color` to `component_vars:` |
| `tests/tui/test_session_widgets.py` | Update `SessionBar` → `SessionStrip` references; add Step 0 dock-top smoke test |

---

## 8. Implementation Plan

**Step 0 — Multi-TUI active session set (`sessions.json` schema)**
- `SessionIndex.read()`: if `active_session_id` (str) present and `active_session_ids` absent → wrap in list; always write back as `active_session_ids`.
- Add `add_active(session_id)`, `remove_active(session_id)`, `get_active_ids()` to `SessionIndex`; keep `get_active_id` as read-only compat accessor; remove `update_active` (update all call sites to `add_active`).
- Update `HeadlessSession._on_complete()` to iterate `get_active_ids()` and broadcast to each.
- `SessionsService.init_sessions()`: call `index.add_active(own_id)`; prune stale entries (missing `notify.sock`); register exit hook calling `index.remove_active(own_id)`.
- Tests: `tests/tui/test_session_multi_tui.py` A1–A5.

**Step 1 — Rename SessionBar → SessionStrip, dock: top**
- Rename class in `session_widgets.py`; update CSS type name in DEFAULT_CSS.
- Update all 4 import/query sites: `app.py`, `services/sessions.py`, `services/watchers.py`, `overlays/_legacy.py` (if any).
- Change `dock: bottom` → `dock: top`.
- Update `tests/tui/test_session_widgets.py` — rename `SessionBar` refs.
- Verify: `python -m pytest tests/tui/test_session_widgets.py -q --override-ini="addopts="`.

**Step 2 — `turn_count` in SessionRecord + `_update_state`**
- Add `turn_count: int = 0` to `SessionRecord`; update `SessionIndex.from_dict` to include it.
- Add `SessionIndex.get_record()` + `write_session_record()`.
- Add `HeadlessSession._update_state(**kwargs)` with True→False auto-increment.
- Add `SessionsService.update_own_state(agent_running, last_event)`.
- Wire call from `HermesApp.watch_agent_running`.
- Update `SessionStrip._rebuild` to render glyph + turn count from record.
- Tests: `tests/tui/test_session_strip.py` T0–T8.

**Step 3 — `Alt+1..9` session switching**
- Add 9 bindings in `app.py` (`alt+1` … `alt+9`), each calling `_svc_sessions.switch_to_session_by_index(n-1)`.
- Guard: no-op if `len(sessions) < n`.
- Tests: T9–T11.

**Step 4 — Pill flash for notifications**
- Add `PillAdapter(ChannelAdapter)` to `session_widgets.py`.
- `SessionsService`: register channels per pill in `refresh_session_bar`; deregister in bulk on strip unmount.
- Update `on_notify_event` to call `feedback.flash(...)` when strip visible, else `_mount_session_notification`.
- Tests: T12–T15.

**Step 5 — `tail_lines` + `SessionMirrorPanel`**
- Add `tail_lines(path, since_ts)` in `headless_session.py`.
- Add `SessionMirrorPanel` in `session_widgets.py`.
- Tests: `tests/tui/test_session_mirror.py` M1–M10.

**Step 6 — `Ctrl+Shift+\` + PaneManager wiring**
- Add `set_mirror_session`, `get_mirror_session`, `set_pane_collapsed` to `PaneManager`; update `dump_state`/`load_state`.
- Add `SessionsService.open_mirror()` + `close_mirror()`.
- Add `action_toggle_session_mirror` to `app.py`.
- Tests: M11–M16.

**Step 7 — R3 Phase D: SessionDropdown anchor**
- Add `anchor: Widget | None = None` to `SessionOverlay.open_sessions()`.
- When anchor provided: `self.styles.offset = Offset(anchor.region.x, anchor.region.y + 1)`.
- Update `⊕` button handler in `SessionStrip` to pass `anchor=self.query_one("#sess-add-btn")`.
- Tests: `tests/tui/test_session_dropdown.py` D1–D6.

**Step 8 — CSS vars + skin files**
- Add `session-strip-bg` + `session-mirror-header-color` to `COMPONENT_VAR_DEFAULTS` in `theme_manager.py`.
- Declare `$session-strip-bg` + `$session-mirror-header-color` in `hermes.tcss` variable block.
- Add both keys to all 4 bundled skin YAML files under `component_vars:`.

---

## 9. State Changes

No `OrchestratorState` changes. All changes are TUI-local.

| Field | Location | Change |
|---|---|---|
| `turn_count` | `SessionRecord` dataclass + `sessions.json` | New — incremented on `agent_running` True→False transition |
| `last_event` | `SessionRecord` (existing field) | Now also written by `SessionsService.update_own_state` on active session |
| `_mirror_session_id` | `PaneManager` instance | New — which session is mirrored in `#pane-right`; persisted in `layout.json` |
| `active_session_ids` | `sessions.json` top-level field | Replaces `active_session_id` (str) — list of all currently-open TUI instances; registered on TUI start, removed on clean exit |

---

## 10. Capabilities Required

None. Pure TUI chrome — no agent capabilities gated.

---

## 11. Cost Impact

None. No LLM calls.

---

## 12. Error Conditions

| Condition | Handling |
|---|---|
| `sessions.json` missing / malformed | Existing `SessionIndex.read()` catches and returns defaults; strip shows nothing (no `--sessions-enabled`) |
| `SessionRecord` for a session missing `turn_count` key (old `sessions.json`) | `from_dict` uses `d.get("turn_count", 0)` — backward compatible |
| `output.jsonl` missing for mirror target | `tail_lines` returns `[]`; `SessionMirrorPanel` shows `"(no output yet)"` |
| Mirror target session exits while mirror open | Next 2s poll gets no records from `sessions.json`; header updated to `"── mirror: name (ended) ──"` |
| `Ctrl+Shift+\` with SINGLE layout (< 120 cols) | Flash `"widen to ≥120 cols for session mirror"` and no-op |
| `Ctrl+Shift+\` with no other sessions | Flash `"no other session to mirror"` and no-op |
| `Alt+1..9` index out of range | No-op (guard: `if n >= len(records): return`) |
| `fcntl.flock` contention on `sessions.json` write | Existing timeout/retry pattern in `SessionIndex` unchanged |
| Right pane not present in DOM (v1 layout) | `action_toggle_session_mirror` guards with `try/except NoMatches` on `#pane-right` query |
| TUI crashes without calling `remove_active` | Stale ID left in `active_session_ids`; next TUI start prunes entries whose `notify.sock` path does not exist on disk |
| `send_notification` to stale active ID | Returns `False` silently (existing behavior — socket connect fails, no exception propagates) |

---

## 13. Determinism Impact

`SessionMirrorPanel._poll` uses `set_interval(2.0, ...)`. Under `HERMES_DETERMINISTIC=1`, the timer fires but fixture `output.jsonl` is empty — safe, no `RichLog` writes occur. Timer not suppressed (tests control fixture file content directly).

---

## 14. Backward Compatibility

- **`SessionBar` rename**: 4 import/query sites updated atomically in Step 1. `query_one(SessionBar)` in any external code (plugins, tests) will break; `SessionBar` has no explicit `id=` set so there is no stable CSS ID alias to fall back to — external code must update to `SessionStrip`.
- **`SessionRecord` new field**: `from_dict` uses `d.get("turn_count", 0)` — old `sessions.json` without the key loads cleanly.
- **`Ctrl+Shift+H` kept**: `open_sessions(anchor=None)` called → centered modal, no behavior change for existing users.
- **`_SessionNotification` toast**: retained as fallback when strip is hidden (single-session users unaffected).
- **`layout.json` new field**: `load_state` uses `state.get("mirror_session_id")` (default `None`) — existing files without the key load cleanly.
- **`handle_session_event` renamed**: compat alias `handle_session_event = on_notify_event` kept; all 2 external call sites (both `# DEPRECATED` forwarders in `app.py`) unchanged.
- **`active_session_id` → `active_session_ids`**: `SessionIndex.read()` auto-migrates old single-string field to a one-element list on first read. Written back as `active_session_ids` from that point on. `get_active_id()` kept as a read-only compat accessor (returns first entry or `""`). `update_active()` removed — all call sites updated to `add_active()` in this spec.

---

## 15. Test Plan

| Step | File | Tests | Focus |
|---|---|---|---|
| 0 | `test_session_multi_tui.py` | A1–A5: 5 | `add_active`/`remove_active`/`get_active_ids`, legacy `active_session_id` migration, broadcast to 2 active IDs, stale entry pruned on start, `send_notification` to dead socket is silent |
| 1 | `test_session_widgets.py` | T0: 3 | `SessionStrip` import ok, `dock: top` in CSS, `--sessions-enabled` toggle |
| 2 | `test_session_strip.py` | T1–T8: 8 | glyph table for each state, turn counter render, narrow fallback < 80 cols, `turn_count` increment on True→False |
| 3 | `test_session_strip.py` | T9–T11: 3 | `Alt+1` dispatch, out-of-range no-op, single session no-op |
| 4 | `test_session_strip.py` | T12–T15: 4 | `PillAdapter` write/restore, fallback toast when strip hidden |
| 5 | `test_session_mirror.py` | M1–M10: 10 | `tail_lines` since_ts filter, empty result, poll append, auto-scroll, "no output" empty state, ended-session header |
| 6 | `test_session_mirror.py` | M11–M16: 6 | toggle mount/unmount, SINGLE layout flash, multi-session picker, state persisted in `layout.json`, close restores right pane collapse |
| 7 | `test_session_dropdown.py` | D1–D6: 6 | anchor offset = `Offset(btn.region.x, btn.region.y + 1)`, centered when `anchor=None`, `⊕` opens dropdown, Esc closes, session switch from dropdown, `Ctrl+Shift+H` still works |

**Total: 45 tests** (A1–A5 = 5 in `test_session_multi_tui.py`, T0–T15 = 18 in `test_session_widgets.py` + `test_session_strip.py`, M1–M16 = 16 in `test_session_mirror.py`, D1–D6 = 6 in `test_session_dropdown.py`).

**Run targets (never run full suite):**
```bash
python -m pytest tests/tui/test_session_multi_tui.py tests/tui/test_session_widgets.py tests/tui/test_session_strip.py tests/tui/test_session_mirror.py tests/tui/test_session_dropdown.py -q --override-ini="addopts="
```

---

## 16. Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| `Ctrl+Shift+\` not delivered by terminal | Medium | Low — no other binding lost | Document in help overlay; `Ctrl+Shift+H` → full session picker still works |
| `Alt+1..9` conflict with terminal / tmux | Low | Low — guard no-ops if index OOB | Document; users in tmux can remap `Alt+digit` in `.tmux.conf` |
| Top-docked strip shifts `OutputPanel` layout (eats 1 row) | Medium | Medium — visual regression | Step 1 uses `run_test(size=...)` to verify output area height unchanged |
| `sessions.json` write contention (active + background both writing) | Low | Low — `fcntl.flock` guards all writes | `_update_state` uses same lock pattern; tested in M3 |
| R3 Phase D anchor offset positioning off-by-one | Medium | Low — cosmetic | D2 asserts `overlay.styles.offset == Offset(btn.region.x, btn.region.y + 1)` |
| `PillAdapter` channel leak (pill removed before deregister) | Low | Low — `FeedbackService` handles unmounted channels | `SessionStrip.on_unmount` calls `feedback.deregister_channel()` for all pill channels |
| TUI crash leaves stale entry in `active_session_ids` forever | Low | Low — next TUI start prunes it; `send_notification` to dead socket is silent | Pruning checks socket file existence (cheap); no PID check needed |
| Two TUI windows both write `active_session_ids` simultaneously | Low | Low — `fcntl.flock` serializes writes | Same lock pattern as all other `sessions.json` writes |

---

## 17. Interaction with Other Specs

**Depends on (in):**
- R2 pane layout (implemented) — `PaneContainer#pane-right` host for mirror panel
- R3 Phase A/B/C (implemented) — `SessionOverlay` in `overlays/_legacy.py` is the target for Phase D anchor
- Parallel Sessions (implemented) — `SessionManager`, `SessionIndex`, `HeadlessSession`, `_NotifyListener`, `OutputJSONLWriter` all assumed present
- RX1 FeedbackService (implemented) — `PillAdapter` uses `ChannelAdapter` API

**Depended on by (out):**
- R3 Phase D is completed by Step 7 of this spec — no further overlay consolidation work depends on it
- Any future "multi-agent diff view" would reuse `SessionMirrorPanel` as-is
