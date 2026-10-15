# Parallel Worktree Sessions — Spec

**Branch:** `feat/parallel-sessions-impl`
**Date:** 2026-04-21
**Status:** Draft 3 (reviewed)

---

## 1. Problem and goals

Hermes currently runs one agent at a time in one working directory. Users who need
parallel work (refactor + spec writing, two independent bug branches) must manage
multiple terminals manually. This spec defines a complete, first-class parallel
session feature: create, monitor, switch, and merge sessions without leaving the app.

---

## 2. Key concepts

| Term | Definition |
|---|---|
| **Session** | A `(session_id, worktree_path, branch, PID)` tuple tracked in `sessions.json`. |
| **Active session** | The session whose TUI is in the foreground terminal. |
| **Background session** | Running Hermes process not in the foreground (headless). |
| **Orphan worktree** | Worktree exists in `session_dir`, `sessions.json` entry exists, but PID is dead. |

---

## 3. Design constraints

- Each session = one `git worktree` + one branch + one process. Active (foreground)
  sessions run `HermesApp` (full TUI). Background sessions run `HeadlessSession`
  (agent pipeline only, no TUI).
- Sessions are siblings, not nested. No tree structure.
- The existing `WorkspaceOverlay` (`w` / `/workspace`) is the anchor point for
  session management — extend it, don't add a competing surface.
- Keyboard-first. Mouse optional.
- No layout split / tiling inside one Textual process. Each session is its own
  process; the TUI shows a session *switcher*, not a side-by-side view.
- Feature-gated behind `sessions.enabled` config flag (default `false`).

---

## 4. IPC model

### Chosen approach: shared state directory + UNIX socket per session

Each session writes its state to `<session_dir>/<id>/state.json`. Communication
between sessions uses a **UNIX domain socket** at `<session_dir>/<id>/notify.sock`.

```
session_dir/
  sessions.json          ← file-locked on write; format:
                           {
                             "active_session_id": "abc123def456",
                             "sessions": [
                               {"id": "abc123def456", "branch": "main",
                                "worktree_path": "...", "pid": 12345,
                                "socket_path": ".../notify.sock"},
                               ...
                             ]
                           }
  abc123def456/
    state.json           ← {id, branch, worktree_path, pid, agent_running, last_event}
    notify.sock          ← UNIX socket; active session listens; bg sessions send here
    output.jsonl         ← ring-buffered output written while session is in background
  def456789abc/
    state.json
    notify.sock
    output.jsonl
```

**File locking**: all writes to `sessions.json` use `fcntl.flock(LOCK_EX)` to prevent
concurrent-write races between processes. Reads are opportunistic (no lock); stale reads
are tolerable for the 2s polling window.

**Creating a background session** (`subprocess.Popen`):
The active session spawns a new `hermes` process with `subprocess.Popen(...,
start_new_session=True)`. The child writes its PID + socket path to `state.json`
once its event loop is ready. The parent registers the child in `sessions.json`.

**Switching sessions** (`os.execvp`):
Before calling `os.execvp`, the active session:
1. Flushes its current output buffer to `output.jsonl` (ring-capped at
   `output_buffer_lines`).
2. Writes `active_session_id: <target_id>` to `sessions.json` (locked).
3. Closes its `notify.sock` listener.
4. Calls `os.execvp(sys.argv[0], [sys.argv[0], "--worktree-session-id", target_id])`.
   Uses `sys.argv[0]` (the actual binary path, venv-safe) rather than bare `"hermes"`
   which would break in virtualenv or custom install paths.

The new Hermes process reads its `state.json` and replays `output.jsonl` into a
read-only `HistoryPanel` (a non-interactive `RichLog` in `session_widgets.py`).
`HistoryPanel` renders **plain text only** — Rich markup, tool block formatting, code
syntax highlighting, and inline images from the background session are NOT preserved.
A dim header "── session history (plain text) ──" separates history from the live panel.
Session bar is re-rendered from `sessions.json` on startup.

There is no persistent "session manager daemon". The session bar is rendered by
whichever Hermes process currently owns the terminal. Its data comes from reading
`sessions.json` at startup and polling it every 2s (debounced file stat; re-read
only on mtime change).

**Headless mode**: background sessions are launched without a TTY. They run in
`--headless` mode: agent pipeline active, config loaded, tool execution enabled, but
`HermesApp` is replaced by `HeadlessSession`. Textual is NOT imported in headless mode.
`--headless` flag in `cli.py`; `HeadlessSession` lives in
`hermes_cli/tui/headless_session.py`.

**Background output**: every agent output line in a headless session is appended to
`output.jsonl` (`{ts, text, role}` — `text` is plain text stripped of ANSI/Rich
markup, ring-capped at `output_buffer_lines`).

**Cross-process notifications** (background → foreground):
A background session reads `active_session_id` from `sessions.json` and sends a
JSON event `{type, session_id, message}` to `<session_dir>/<active_id>/notify.sock`.
The foreground process listens on its own socket in a daemon thread; on receipt it
calls `app.call_from_thread(...)` to flash the HintBar.

**Startup race**: between `os.execvp` and the incoming process opening its socket,
notifications are silently dropped. Background sessions do not retry failed socket
sends. The session bar polling (2s) reflects the updated `agent_running` state from
`state.json` regardless.

**Who writes `active_session_id`**: only the process calling `os.execvp` writes this
field. Background sessions never write `active_session_id`.

---

## 5. UX model

### 5.1 Session bar (new persistent chrome)

Mounted at the very bottom of the app, always visible when `sessions.enabled`.
TCSS dock ordering (bottom to top physically):

```python
yield SessionBar(id="session-bar")       # lowest (outermost in bottom stack)
yield HintBar(id="hint-bar")
yield VoiceStatusBar(id="voice-status")
yield StatusBar(id="status-bar")         # highest (innermost)
```

```
 ● main  ○ feat/auth [●]  ○ fix/crash   ┤ + ├
```

- `●` filled = active session (this process)
- `○` hollow = background session (running, not in foreground)
- `[●]` pulsing = agent running in that background session
- `+` = open `NewSessionOverlay` (`Ctrl+W N`)

`Alt+1`…`Alt+9` switch to session by 1-indexed position. Clicking a session name also
switches. Note: some terminal emulators capture `Alt+N` for their own tab switching.
If `Alt+N` is not received, use `/sessions switch <name>` or click the session bar
directly as fallback.

**Alt+N implementation**: add 9 entries to `BINDINGS`:
```python
Binding("alt+1", "switch_to_session_1", show=False),
# ... through alt+9
```
and 9 action methods `action_switch_to_session_1()` through
`action_switch_to_session_9()`, each calling `_switch_to_session_by_index(n - 1)`.
These methods must be guarded: if `not self._sessions_enabled`, do nothing.

When `max_sessions` is reached, `+` shows as dim and is non-interactive; pressing
`Ctrl+W N` flashes "Max sessions reached" in HintBar.

### 5.2 WorkspaceOverlay — Sessions tab

Extend `WorkspaceOverlay` with a tab strip using Textual's built-in `ContentSwitcher`.
Tab strip = a row of `Button` widgets with `--active` CSS class on the selected tab;
clicking or left/right arrow keys cycle. (`Tab` is NOT used — it cycles focus between
overlay widgets in Textual, which conflicts.)

```
┌─ Workspace ──────────────────────────────────────────┐
│  [ Git Status ]  [ Sessions ]                        │
├──────────────────────────────────────────────────────┤
│  (ContentSwitcher swaps content below)               │
└──────────────────────────────────────────────────────┘
```

**Sessions tab** content:

```
  ● main             feat/tool-panel-v4   idle
  ○ feat/auth        feat/auth-rewrite    running  [switch] [merge] [kill]
  ○ fix/crash        fix/null-deref       idle     [switch] [merge] [kill]
  ⚠ orphan/dead      orphan-branch        orphan   [reopen] [delete]

  [ + New Session ]
```

- Active session row has no `[switch]`/`[kill]` — you can't kill your own foreground
  session from the overlay. Kill requires switching away first; a dim hint says so.
- Orphan entries: PID dead, worktree still on disk. Actions: `[reopen]` (spawn new
  process in the worktree) or `[delete]` (rm worktree + remove entry).

### 5.3 Creating a session

`Ctrl+W N` or clicking `+` in the session bar opens `NewSessionOverlay`:

```
┌─ New Session ─────────────────────────────────────────┐
│  Branch name:  [ feat/                              ] │
│  Base:         [● current branch  ○ main            ] │
│                                          [ Create ]   │
└───────────────────────────────────────────────────────┘
```

No "Task hint" field — it had no defined behavior.

On confirm:
1. Validate branch name is not empty and not already a branch in this repo. If the
   branch already exists as a worktree, show inline error: "Branch already checked
   out in another worktree."
2. Run `git worktree add <session_dir>/<id>/ -b <branch> <base>` in a worker thread;
   show spinner in the Create button. On non-zero exit, display stderr inline.
3. `subprocess.Popen([sys.argv[0], "--headless", "--worktree-session-id", new_id],
   cwd=worktree_path, start_new_session=True)`.
4. Poll `state.json` up to 3s for PID registration. On timeout: show error "Session
   failed to start", run `git worktree remove --force <path>` cleanup.
5. On success: dismiss overlay, update `sessions.json`, session bar refreshes.

### 5.4 Switching sessions

- `Alt+N`, click session name in bar, or `[switch]` in overlay.
- Active session flushes in-progress output to `output.jsonl`, writes
  `active_session_id`, closes socket, calls `os.execvp` (via `self.exit(callback=)`)
  to replace the process cleanly after Textual's event loop exits.
- The incoming process reads state, re-renders TUI, reopens its notify socket.
- Brief terminal flash during exec is acceptable.

**History replay on switch-in**: when a named session (`_own_session_id != ""`
starts, it checks if `output.jsonl` has lines. If yes, call
`_load_session_history()` (event-loop) which instantiates `HistoryPanel`, loads
lines via `OutputJSONLWriter.load_lines()`, and mounts it at the top of
`OutputPanel` (before the first live widget, using `before=` anchor).
HistoryPanel renders plain text only with a dim header
`"── session history (plain text) ──"` above the lines.

### 5.5 Merging a session

From the Sessions tab: click `[merge]` or `/sessions merge <name>`.

**Pre-condition**: session being merged must be idle. If running, `[merge]` is disabled
with tooltip "Stop agent first."

**Merge flow** (modal, `MergeConfirmOverlay`, 3 steps):

1. **Pre-merge check**: show `git diff <base>...<branch> --stat` output. Warn on
   overlap with uncommitted changes in target branch.
2. **Strategy select**: `Merge commit` / `Squash` / `Rebase`. Default: squash.
3. **Confirm**: runs merge in worker thread. Shows live git output.
   - `[ Merge + close session ]` (default): on success, kill session + delete worktree.
   - `[ Merge only ]`: on success, leave session alive; user must kill manually.
   - On conflict: show conflict file list inline. Offer `[ Open in $EDITOR ]` and
     `[ Abort merge ]`. Session NOT auto-killed on conflict.

### 5.6 Killing a session

`[kill]` in overlay or `/sessions kill <name>`.

**Kill confirm dialog**:

```
Kill session "feat/auth"?
  [ Keep worktree ]  [ Delete worktree ]  [ Cancel ]
```

Sends `SIGTERM` to PID; if still alive after 2s, `SIGKILL`. Removes entry from
`sessions.json`. Updates session bar.

**Killing the active session**: not available from `[kill]` button (disabled, dim hint:
"Switch away first to kill this session"). `/sessions kill current` is rejected with
an error message.

### 5.7 Status bar integration (cross-process notifications)

When a background session's agent completes or errors, the foreground receives a
notification on `notify.sock` and flashes the HintBar via `_SessionNotification`:

```
  feat/auth: agent finished ✓   [switch]
```

`_SessionNotification(Horizontal)` — a thin widget that overlays the HintBar slot
using `layer: overlay` + `dock: bottom` + `height: 1`. It contains a `Static` for
the message and a `Button("[switch]")`. On button press: calls session switch flow.
On 5s timeout or Esc: unmounts and HintBar resumes.

If multiple background events arrive while the notification is shown, they queue in a
`deque` and show sequentially (next event shows immediately after current one dismisses).

`_SessionNotification` does NOT use `_flash_hint_expires` (a different mechanism for
simple text hints). It is its own widget with its own timer.

**Timer pattern** — use `self.set_timer(5.0, self._auto_dismiss)` which returns a
`Timer` object; store it as `self._timer`. In `_auto_dismiss`, guard the entire body:

```python
def _auto_dismiss(self) -> None:
    try:
        self._show_next_or_hide()
    except Exception:
        pass
```

On widget unmount (`on_unmount`), call `self._timer.stop()` if `self._timer` is
not `None`. This is the Textual 8.x pattern — `.stop()` not `.cancel()`.

### 5.8 Orphan detection

On startup (if `sessions.enabled`): read `sessions.json`, check each PID with
`os.kill(pid, 0)`, and verify the process is a Hermes session by checking
`/proc/<pid>/cmdline` (Linux) or `ps -p <pid> -o args=` (macOS) for
`--worktree-session-id <id>`. This guards against PID reuse by unrelated processes.
Dead PIDs or PID mismatch → marked as orphan.

`[reopen]` = spawn a new headless Hermes process in the existing worktree, inheriting
the session ID. `output.jsonl` is preserved so history is visible on next switch-in.

`auto_prune_orphans: true` in config skips the prompt and deletes orphans + their
worktrees automatically on startup.

---

## 6. Slash commands

| Command | Action |
|---|---|
| `/sessions` | Open WorkspaceOverlay → Sessions tab |
| `/sessions new [branch]` | Open NewSessionOverlay (pre-fills branch field) |
| `/sessions list` | Print session list to output panel |
| `/sessions switch <name>` | Switch to named session |
| `/sessions merge <name>` | Run merge flow for named session |
| `/sessions kill <name>` | Kill named session (rejected if active session) |

---

## 7. Config

```yaml
sessions:
  enabled: false
  session_dir: "/tmp/hermes-sessions"   # ephemeral; survives terminal close, not reboots
  max_sessions: 8
  output_buffer_lines: 2000
  auto_prune_orphans: false
  default_merge_strategy: "squash"      # "merge" | "squash" | "rebase"
```

UNIX socket path limit: ~104 chars (macOS) / ~108 chars (Linux). With default
`/tmp/hermes-sessions/<12-char-id>/notify.sock` the path is ~53 chars — safe.
Custom `session_dir` paths deeper than ~50 chars risk exceeding the limit.
`SessionManager` validates socket path length on creation and rejects `session_dir`
values that would overflow.

---

## 8. Data model

### 8.1 SessionRecord

```python
@dataclass
class SessionRecord:
    id: str               # 12-char hex (uuid4.hex[:12])
    branch: str           # git branch name
    worktree_path: str    # absolute path to git worktree
    pid: int              # OS PID of the headless process (0 until registered)
    socket_path: str      # path to notify.sock
    agent_running: bool = False
    last_event: str = ""  # "started" | "agent_running" | "agent_complete" | "error"
```

### 8.2 SessionIndex (sessions.json)

```json
{
  "active_session_id": "abc123def456",
  "sessions": [
    {
      "id": "abc123def456",
      "branch": "main",
      "worktree_path": "/tmp/hermes-sessions/abc123def456",
      "pid": 12345,
      "socket_path": "/tmp/hermes-sessions/abc123def456/notify.sock",
      "agent_running": false,
      "last_event": "started"
    }
  ]
}
```

Writes are serialized with `fcntl.flock(LOCK_EX)`. Reads are opportunistic.

### 8.3 output.jsonl format

```json
{"ts": 1713628800.123, "text": "plain stripped text", "role": "assistant"}
```

Ring-capped at `output_buffer_lines` (default 2000). Entire file is rewritten on each
append (acceptable for 2000 lines).

### 8.4 IPC notify.sock

- Each session has a `notify.sock` UNIX domain socket.
- Active session listens via `_NotifyListener` daemon thread.
- Background sessions send `{"type": "agent_complete"|"error", "session_id": str, "message": str}` on events.
- Messages are newline-delimited JSON.

---

## 9. Gap analysis — WIP vs spec

### 9.1 WIP status

| File | Status | Notes |
|---|---|---|
| `session_manager.py` | Solid | `SessionRecord`, `SessionIndex`, `SessionManager`, `_NotifyListener`, `send_notification` all present; fcntl locking correct |
| `headless_session.py` | Solid skeleton | `HeadlessSession.run()` calls a stub `_MinimalCLI.run() → pass`; real agent pipeline NOT wired |
| `session_widgets.py` | Solid | `SessionBar`, `_SessionsTab`, `_WorktreeSessionRow`, `NewSessionOverlay`, `MergeConfirmOverlay`, `_SessionNotification`, `HistoryPanel` all present |
| `overlays.py` | WorkspaceOverlay extended | Tab strip with ContentSwitcher + `_SessionsTab` mounted; `_refresh_sessions_tab` calls `app._get_session_records()` and `app._get_active_session_id()` which do NOT exist yet |
| `app.py` | Imports only | Imports all session widgets; mounts in compose; NO session action methods, NO `_sessions_enabled` reactive, NO `_session_mgr` / `_notify_listener` |
| `cli.py` | Stub | Headless routing present but `_MinimalCLI.run()` is a no-op; no real agent pipeline wired |
| `config.py` | Complete | `sessions` block correct |

### 9.2 Issues found

**P0 — Blockers**

1. **`app._get_session_records()` / `app._get_active_session_id()` missing** —
   `WorkspaceOverlay._refresh_sessions_tab()` calls these; every Sessions tab open
   will raise `AttributeError` caught by bare `except Exception: pass`, silently
   showing empty tab.

2. **`_sessions_enabled` reactive missing from `HermesApp`** — `SessionBar` guard
   (`SessionBar.--sessions-enabled`) never toggled; bar always hidden. `Alt+1–9`
   branch checks `self._sessions_enabled` → `AttributeError`.

3. **All session action methods missing from `HermesApp`** — `_create_new_session`,
   `_switch_to_session`, `_switch_to_session_by_index`, `_open_new_session_overlay`,
   `_flash_sessions_max`, `_run_merge`, `_kill_session_prompt`, `_reopen_orphan_session`,
   `_delete_orphan_session` — all referenced from `session_widgets.py` but absent.
   Every button press crashes silently.

4. **`HeadlessSession.run()` calls a no-op** — background sessions do nothing. Real
   agent pipeline must be wired.

5. **`_session_mgr` / `_notify_listener` not initialized in `HermesApp`** — the
   notify infrastructure exists in `session_manager.py` but is never started.

6. **`action_new_worktree_session` binding `ctrl+w+n` has no implementation** —
   binding declared but no method exists → Textual binding failure log spam.

**P1 — Important gaps**

7. **Session bar dock ordering wrong** — `SessionBar`, `HintBar`, `_SessionNotification`
   all use `dock: bottom`. Only one per dock slot is stable in Textual. Fix: compose
   order is `SessionBar` (lowest) → `HintBar` → `VoiceStatusBar` → `StatusBar`
   (highest). `_SessionNotification` uses `layer: overlay` + `dock: bottom`.

8. **`NewSessionOverlay` TCSS vars missing from `hermes.tcss`** — color vars won't be
   resolved if not declared in `.tcss`. Must verify all TCSS vars are declared.

9. **`MergeConfirmOverlay._strategy` parsing bug** — `btn_id[3:]` on `"mg-squash"`
   yields `"uash"` (wrong). Fix: `btn_id[len("mg-"):]`.

10. **No session polling (2s) implemented** — spec says session bar refreshes on
    `sessions.json` mtime change polling every 2s. Missing entirely.

11. **`_verify_cmdline` flag name mismatch** — reads `/proc/{pid}/cmdline` checking
    for `--session-id`, but actual CLI flag is `--worktree-session-id`. Must match.

**P1 — Additional missing methods in `HermesApp`**

11a. **`_refresh_session_records_from_index()` missing** — called by
     `_handle_session_event()` (Phase F). Must be added in Phase C or F. See section
     10.5 for full definition.

**P1 — WIP code structural issues (must fix in Phase C)**

12. **Duplicate `_sessions_enabled` definition** — WIP `app.py` has both an
    `@property _sessions_enabled` (reads `CLI_CONFIG` on every call) AND a reactive
    assignment `self._sessions_enabled = True` in `_init_sessions()`. Remove the
    `@property`; use only the reactive attribute.

13. **Duplicate session getter methods** — WIP `app.py` has `_get_session_records()` /
    `_get_active_session_id()` defined twice: once as cached versions (correct) and once
    as `SessionIndex`-reading versions (wrong — causes file I/O on every overlay refresh).
    Remove the `SessionIndex`-reading versions; keep only the cached versions.

14. **`session_id` kwarg not wired in `cli.py`** — WIP `cli.py` instantiates `HermesApp`
    without passing `worktree_session_id`. `_own_session_id` stays `""` → notify listener
    never starts for named sessions. Fix: pass `session_id=worktree_session_id or ""`
    to `HermesApp` constructor call.

**P2 — Polish**

15. **`_SessionNotification` timer race** — if unmounted before timer fires, callback
    references detached self. Guard timer callbacks with `try/except NoMatches`.

16. **`OutputJSONLWriter.write()` markup regex** — ALREADY FIXED in WIP; current regex
    `\[[^\[\]\n]*\]` correctly handles `[bold red]`, `[link=x]`, `[#ff0000]`. No action.

17. **`HeadlessSession._get_branch()` cwd** — ALREADY FIXED in WIP; `cwd=str(self._session_dir)`
    already set. No action.

18. **`MergeConfirmOverlay` strategy parse** — ALREADY FIXED in WIP; uses
    `btn_id[len("mg-"):]`. No action.

19. **`Input` import inside `NewSessionOverlay.compose()`** — works but unusual; move
    to module-level.

20. **`_WorktreeSessionRow` status "idle" hardcoded** — should read `last_event` from
    `SessionRecord`.

---

## 10. HermesApp session integration

### 10.1 New reactives / attrs

```python
_sessions_enabled: reactive[bool] = reactive(False)  # mirrors config
_session_mgr: Optional[SessionManager] = None
_notify_listener: Optional[_NotifyListener] = None
_sessions_poll_timer: Optional[object] = None  # Textual timer
_session_records_cache: list[SessionRecord] = []
_session_active_id: str = ""  # ID of active (foreground) session; "" if primary
_own_session_id: str = ""     # This process's session ID; "" if not a named session
```

**Session ID propagation**: add `session_id: str = ""` kwarg to `HermesApp.__init__`
and set `self._own_session_id = session_id`. `cli.py` passes `worktree_session_id`
when launching `HermesApp` (see section 11.1).

**WIP cleanup required**: the WIP code has partial implementation with conflicting
patterns. Phase C must:
- Remove the `_sessions_enabled` `@property` definition (reads `CLI_CONFIG` on every
  call) and use only the `reactive[bool]` attribute.
- Remove the duplicate `_get_session_records()` and `_get_active_session_id()` method
  definitions that read `SessionIndex` on every call. Use only the cached-version
  methods described in section 10.3.

### 10.2 Startup sequence (on_mount)

1. Read `sessions.enabled` from config.
2. If enabled:
   a. Init `_session_mgr` with `session_dir` and `max_sessions`.
   b. Read `sessions.json`; update `_session_records_cache`.
   c. Set `_session_active_id` from `SessionIndex.get_active_id()`.
   d. Determine own session ID from `self._own_session_id` (passed via constructor
      kwarg from `cli.py` — see section 11.1).
   e. If `_own_session_id != ""`: start `_notify_listener` on own `notify.sock`.
   f. Add `--sessions-enabled` CSS class to `SessionBar` to make it visible.
   g. Update `SessionBar` with initial records.
   h. Start polling timer (2s) to refresh `sessions.json`.
   i. If `_own_session_id != ""`: call `_load_session_history()` to replay background
      output into `HistoryPanel`.
   j. Run orphan detection in a worker thread (`@work(thread=True)`); if
      `auto_prune_orphans`, remove dead entries + worktrees; otherwise mark as orphan
      in `_session_records_cache` and refresh bar.

### 10.3 Session action methods

All heavy work (subprocess, git, fcntl I/O) must run in worker threads. DOM updates
via `call_from_thread`.

#### `_get_session_records() → list[SessionRecord]`
Returns `_session_records_cache`. Called on event-loop thread.

#### `_get_active_session_id() → str`
Returns `_session_active_id`.

#### `_open_new_session_overlay() → None`
Dismisses all info overlays. Shows `NewSessionOverlay` via `show_overlay()`.

#### `_flash_sessions_max() → None`
Calls `_flash_hint("Max sessions reached", duration=2.0)`.

#### `action_new_worktree_session() → None`
Calls `_open_new_session_overlay()`. Bound to `ctrl+w+n`.

#### `@work(thread=True) _create_new_session(branch: str, base: str, overlay: NewSessionOverlay) → None`

1. Validate branch not empty; if empty, `call_from_thread(overlay._set_error, "Branch name required")` and return.
2. Check branch doesn't already exist: run `git show-ref --verify --quiet refs/heads/<branch>`
   (subprocess, `check=False`). If exit code 0, the branch already exists as a local branch;
   `call_from_thread(overlay._set_error, f"Branch '{branch}' already exists")` and return.
   (Note: `git worktree add -b` also rejects existing branches, but pre-checking gives a
   cleaner error message before any dir or worktree is created.)
3. Generate `new_id = _session_mgr.new_id()`.
4. Validate socket path length via `_session_mgr.validate_socket_path(new_id)`.
5. Create session dir: `_session_mgr.create_session_dir(new_id)`.
6. Determine base ref: current branch HEAD or `"main"`.
7. Run `git worktree add <session_dir>/<new_id> -b <branch> <base>` (subprocess,
   `check=True`, `capture_output=True`). On error, call
   `call_from_thread(overlay._set_error, stderr_text)` and return.
8. Spawn: `subprocess.Popen([sys.argv[0], "--headless", "--worktree-session-id",
   new_id], cwd=worktree_path, start_new_session=True)`.
9. Poll `state.json` up to 3s for PID > 0.
10. On timeout: `call_from_thread(overlay._set_error, "Session failed to start")`;
    run `git worktree remove --force <path>` cleanup; return.
11. Add record to `sessions.json` via `_session_mgr.index.add_session(record)`.
12. `call_from_thread(_on_session_created, new_id, overlay)`.

#### `_on_session_created(new_id: str, overlay: NewSessionOverlay) → None` (event-loop)

Dismiss overlay. Refresh session records cache. Update `SessionBar`.

#### `_switch_to_session(session_id: str) → None` (event-loop)

1. If `session_id == _session_active_id`: no-op.
2. Flush in-progress output to `output.jsonl` (plain text, best-effort).
3. Write `active_session_id = session_id` to `sessions.json` (locked; acceptable here
   since `execvp` immediately follows — event-loop blocking is brief).
4. Stop `_notify_listener` synchronously (sets stop event; daemon thread dies shortly).
5. Stop polling timer.
6. `self.exit(callback=lambda: os.execvp(sys.argv[0], [sys.argv[0], "--worktree-session-id", session_id]))`.
   Using `exit(callback=)` avoids calling `execvp` from inside the Textual event loop;
   the callback fires after the event loop exits cleanly.

#### `_switch_to_session_by_index(n: int) → None` (event-loop)

Looks up `_session_records_cache[n]`. If exists and not active, calls
`_switch_to_session(rec.id)`.

#### `_load_session_history() → None` (event-loop)

Called in `on_mount` if `_own_session_id != ""`. Reads `output.jsonl` via
`OutputJSONLWriter(session_dir / _own_session_id, buffer_lines).load_lines()`.
If list is non-empty: creates `HistoryPanel()`, calls `history_panel.load(lines)`,
mounts it into `OutputPanel` using `before=` anchor (the first non-pending widget).
No-op if list is empty or file missing.

#### `@work(thread=True) _kill_session_prompt(session_id: str) → None`

Look up record. If not found, flash hint "Session not found". Otherwise post message
to show kill confirm (use `_flash_hint` + `y` key guard, similar to UndoConfirmOverlay
pattern). After user confirms: `_session_mgr.kill_session(rec)`; remove from
`sessions.json`; refresh cache + session bar.

#### `@work(thread=True) _open_merge_overlay(session_id: str) → None`

Fetch `git diff <base>...<branch> --stat` in worker.
`call_from_thread(_show_merge_overlay, session_id, diff_stat)`.

#### `_show_merge_overlay(session_id: str, diff_stat: str) → None` (event-loop)

Query `MergeConfirmOverlay` and call `show_for(session_id, diff_stat)`.

#### `@work(thread=True) _run_merge(session_id: str, strategy: str, close_on_success: bool, overlay: MergeConfirmOverlay) → None`

1. Look up record.
2. Run merge subprocess based on strategy:
   - `"squash"`: `git merge --squash <branch>`
   - `"merge"`: `git merge <branch>`
   - `"rebase"`: `git rebase <branch>`
3. On success: if `close_on_success`, kill session + remove worktree + update index.
4. On conflict: collect conflict files; `call_from_thread(overlay._set_error, conflict_msg)`.

#### `@work(thread=True) _reopen_orphan_session(session_id: str) → None`

Find worktree path from cached record. Spawn new headless process in that path.
Poll for PID. Update `sessions.json`. Refresh bar.

#### `@work(thread=True) _delete_orphan_session(session_id: str) → None`

Kill PID if alive. Remove `sessions.json` entry.
Run `git worktree remove --force <path>`. Refresh bar.

### 10.4 Session bar refresh

```python
def _refresh_session_bar(self) -> None:
    try:
        bar = self.query_one(SessionBar)
        bar.update_sessions(
            self._session_records_cache,
            self._session_active_id,
            self._session_mgr._max_sessions if self._session_mgr else 8,
        )
    except NoMatches:
        pass
```

### 10.5 Notify listener callback

```python
def _on_session_notify_event(self, event: dict) -> None:
    """Called from _NotifyListener daemon thread — must use call_from_thread."""
    self.call_from_thread(self._handle_session_event, event)

def _handle_session_event(self, event: dict) -> None:
    """Event-loop: route IPC notification."""
    try:
        notif = self.query_one(_SessionNotification)
        notif.push(event)
    except NoMatches:
        pass
    self._refresh_session_records_from_index()

def _refresh_session_records_from_index(self) -> None:
    """Event-loop: re-read sessions.json and update cache + session bar."""
    if not self._session_mgr:
        return
    records = self._session_mgr.index.get_sessions()
    active_id = self._session_mgr.index.get_active_id()
    self._session_records_cache = records
    self._session_active_id = active_id
    self._refresh_session_bar()
```

### 10.6 Polling loop (2s)

```python
def _start_session_poll(self) -> None:
    self._sessions_poll_timer = self.set_interval(2.0, self._poll_session_index)

def _poll_session_index(self) -> None:
    """Event-loop: read sessions.json and update cache if changed."""
    if not self._session_mgr:
        return
    records = self._session_mgr.index.get_sessions()
    active_id = self._session_mgr.index.get_active_id()
    if (records != self._session_records_cache or
            active_id != self._session_active_id):
        self._session_records_cache = records
        self._session_active_id = active_id
        self._refresh_session_bar()
```

`SessionIndex.read()` at a 2s interval with a small JSON file (≤8 sessions) takes
~0.1ms — within Textual's acceptable event-loop budget. If `session_dir` is on a slow
filesystem (NFS, encrypted), move to `@work(thread=True)` with `call_from_thread`.

---

## 11. CLI integration

### 11.1 Flags and HermesApp launch

- `--headless` → `bool`, routes to `HeadlessSession`
- `--worktree-session-id` → `str`, session ID

When NOT in headless mode but `--worktree-session-id` is given, `cli.py` must pass
it to `HermesApp`:

```python
_app = HermesApp(cli=self, ..., session_id=worktree_session_id or "")
```

This is a single-line change to the `HermesApp` constructor call in `cli.py`. The
constructor must accept `session_id: str = ""` as a kwarg and set
`self._own_session_id = session_id` before `on_mount` runs.

### 11.2 HeadlessSession real pipeline wiring

Replace `_MinimalCLI` stub with real CLI passthrough:

```python
if headless and worktree_session_id:
    from pathlib import Path as _Path
    from hermes_cli.tui.headless_session import HeadlessSession as _HS
    _sessions_cfg = CLI_CONFIG.get("sessions", {})
    _session_dir = _Path(_sessions_cfg.get("session_dir", "/tmp/hermes-sessions"))
    _buf_lines = int(_sessions_cfg.get("output_buffer_lines", 2000))
    _hs = _HS(cli_instance, worktree_session_id, _session_dir, _buf_lines)
    _hs.run()
    return
```

Output capture uses a module-level hook in `cli.py`:

1. `cli.py` defines `_output_hook: Optional[Callable[[str], None]] = None`.
2. `_cprint(text, ...)` calls `_output_hook(text)` if set, after its normal output.
3. `HeadlessSession.__init__` sets `hermes_cli.cli._output_hook = self._writer.write`.
4. On `HeadlessSession` teardown (`_on_complete`), clear `_output_hook = None`.

`OutputJSONLWriter.write()` strips markup before persisting.

---

## 12. TCSS

```css
/* Add to hermes.tcss */
SessionBar .--active-session { color: $accent; }
SessionBar .--bg-running { color: $warning; }
SessionBar .--add-btn { color: $text-muted; }
SessionBar .--add-btn-disabled { color: $surface-dim; }
```

`_SessionNotification` DEFAULT_CSS:
```python
DEFAULT_CSS = """
_SessionNotification {
    layer: overlay;
    dock: bottom;
    height: 1;
}
"""
```

`layer: overlay` alongside `dock: bottom` places the widget in the overlay rendering
layer at the bottom dock position, avoiding stacking conflict with the three regular
bottom-docked bars.

All color vars used (`$accent`, `$warning`, `$text-muted`, `$surface-dim`) must be
declared in `hermes.tcss` before use. Check for existing declarations before adding.

---

## 13. Textual gotchas

1. **`fcntl` I/O on event loop is acceptable for 2s polling** — `sessions.json` is
   tiny. Move to worker if it grows.

2. **`os.execvp` replaces the process** — Textual's event loop, all timers, all
   running workers, all open file handles are destroyed. `on_unmount` will NOT run
   after `execvp`. Stop `_notify_listener` and flush output before `execvp`; Textual
   cleanup is not needed.

3. **`subprocess.Popen(start_new_session=True)`** — detaches the child from the
   parent's process group. Without this, `Ctrl+C` in the parent kills the child too.

4. **Headless mode must NOT import Textual** — `HeadlessSession` and
   `session_manager.py` are already clean. Keep it that way.

5. **`Timer.stop()` not `.cancel()`** — polling timer uses `.stop()` (Textual 8.x API).

6. **ContentSwitcher pane IDs** — `ContentSwitcher` requires each child to have a
   unique `id`. The panes (`ws-git-pane`, `ws-sessions-pane`) must be correctly ID'd.

7. **Button rebuild in `SessionBar._rebuild()`** — calls `inner.remove_children()`
   then `inner.mount(*widgets)`. `remove_children()` is synchronous; `mount()` from
   sync context goes through the internal message queue. Do NOT await.

8. **`_verify_cmdline` subprocess timeout** — Linux `/proc` path is sync file read;
   no timeout needed. macOS path already has `timeout=2`.

9. **`_NotifyListener` is a daemon thread** — killed automatically on `os.execvp`.
   No explicit stop needed before `execvp` for correctness, but stop it anyway for
   clean socket cleanup.

10. **`@work(thread=True)` return value** — returns a `Worker` object. Do not await.
    UI updates happen via `call_from_thread`.

---

## 14. Phasing

| Phase | Scope | Tests |
|---|---|---|
| A | `SessionRecord` + `SessionManager` + `SessionIndex` (flock) + config + `_NotifyListener` stub + fix `_verify_cmdline` flag name | ~22 |
| B | `HeadlessSession` + `--headless` CLI flag + `output.jsonl` writer + ring-cap; wire real CLI pipeline (`_output_hook`); `_get_branch(cwd=)` already fixed | ~16 |
| C | Remove duplicate `_sessions_enabled` `@property` + duplicate `_get_session_records`/`_get_active_session_id` defs from WIP `app.py`; add `session_id` kwarg to `HermesApp.__init__` + pass from `cli.py`; add `_sessions_enabled` reactive + startup sequence; fix compose order (`SessionBar` lowest, then `HintBar`, `VoiceStatusBar`, `StatusBar`); `Alt+1..9` bindings + 9 action methods + `Ctrl+W N` binding + polling timer | ~31 |
| D | `NewSessionOverlay` + create/switch/kill flows (incl. branch pre-validation) + orphan detection in startup worker + `HistoryPanel` load on switch-in + wire `/sessions` slash commands (6 commands) | ~31 |
| E | Merge flow (`MergeConfirmOverlay` strategy already fixed; `_run_merge` worker + conflict display) | ~20 |
| F | Cross-process notifications (`_notify_listener` startup + `_SessionNotification` timer guard + `_handle_session_event`) | ~16 |

**Total: ~136 tests** across 3 test files.

Phase A: pure data layer. Phase B: headless pipeline. Phase C: WIP cleanup + app
wiring (no subprocess). Phase D adds subprocess (mocked in tests). Phase F adds UNIX
socket IPC (mock socket in tests). Each phase ships independently behind the feature
flag. Phases A–C require no subprocess calls in tests.

---

## 15. Test plan

### Phase A — `tests/tui/test_session_manager.py` (22 tests)

- `SessionRecord` round-trip (to_dict / from_dict)
- `SessionRecord.from_dict` tolerates missing optional fields
- `SessionIndex.read()` on missing file
- `SessionIndex.read()` on corrupt JSON
- `SessionIndex.write()` creates parent dirs
- `SessionIndex.add_session()` deduplicates by ID
- `SessionIndex.remove_session()` by ID
- `SessionIndex.update_active()` field write
- `SessionIndex.get_sessions()` skips malformed entries
- `SessionIndex.get_active_id()` returns empty string on missing
- `SessionManager.new_id()` returns 12-char hex string
- `SessionManager.validate_socket_path()` passes for normal path
- `SessionManager.validate_socket_path()` raises for overly long path
- `SessionManager.is_alive()` returns False for PID 0 / dead PID
- `SessionManager._verify_cmdline()` checks `--worktree-session-id` (not `--session-id`)
- `SessionManager.get_orphans()` returns records with dead PIDs
- `SessionManager.kill_session()` calls SIGTERM then SIGKILL (mocked)
- `_NotifyListener.start()` creates socket at path
- `_NotifyListener.stop()` cleans up socket file
- `send_notification()` returns True on success (mock socket)
- `send_notification()` returns False on connection refused
- `OutputJSONLWriter` ring cap enforces max_lines

### Phase B — `tests/tui/test_headless_session.py` (16 tests)

- `OutputJSONLWriter.write()` strips ANSI escape codes
- `OutputJSONLWriter.write()` strips Rich markup tags `[bold]`, `[bold red]`, `[link=x]`
- `OutputJSONLWriter.write()` persists to jsonl file
- `OutputJSONLWriter.load_lines()` returns list of dicts
- `OutputJSONLWriter.load_lines()` returns empty list for missing file
- `OutputJSONLWriter.load_lines()` skips malformed lines
- `OutputJSONLWriter.write()` ring-caps at max_lines (write 2001 → only 2000 kept)
- `HeadlessSession.__init__()` creates session dir
- `HeadlessSession._register_pid()` writes state.json with correct fields
- `HeadlessSession._get_branch()` uses session_dir as cwd
- `HeadlessSession.write_output()` calls writer.write
- `HeadlessSession.load_history()` returns writer.load_lines()
- `HeadlessSession._on_complete()` sends notification to active session socket (mocked)
- `HeadlessSession._on_complete()` skips notify if active_id == own id
- `HeadlessSession._on_complete()` skips notify if no active_id
- `HeadlessSession.run()` calls cli.run() and then _on_complete()

### Phase C — `tests/tui/test_session_widgets.py` part A (31 tests)

- `SessionBar` hidden when `--sessions-enabled` class absent
- `SessionBar` visible when `--sessions-enabled` class present
- `SessionBar` shows `●` for active session
- `SessionBar` shows `○` for background session
- `SessionBar` shows `[●]` suffix for running background session
- `SessionBar._rebuild()` with empty list shows only `+` button
- `SessionBar` at max capacity shows dim `+` button
- `SessionBar` `+` click calls `app._open_new_session_overlay()`
- `SessionBar` session button click calls `app._switch_to_session(id)`
- `SessionBar` active session button click is no-op
- `_sessions_enabled` reactive on `HermesApp` defaults `False`
- `HermesApp` on_mount with `sessions.enabled=False` leaves bar hidden
- `HermesApp` `action_new_worktree_session` calls `_open_new_session_overlay`
- `HermesApp` alt+1 with sessions disabled does nothing
- `HermesApp._get_session_records()` returns cache list
- `HermesApp._get_active_session_id()` returns active id string
- `HermesApp._flash_sessions_max()` flashes hint bar
- `_SessionsTab` shows empty message when no records
- `_SessionsTab.refresh_sessions()` renders `_WorktreeSessionRow` per record
- `_WorktreeSessionRow` active row has `--active` class
- `_WorktreeSessionRow` orphan row has `--orphan` class
- `_WorktreeSessionRow` active row shows dim hint, no kill/switch buttons
- `_SessionNotification.push()` shows notification
- `_SessionNotification.push()` queues when already visible
- `_SessionNotification` auto-dismisses after 5s timer
- `HistoryPanel.load()` renders lines from output.jsonl dicts
- `HistoryPanel.load()` with empty list shows no text
- `HistoryPanel.load()` skips entries missing `"text"` key
- `HermesApp` with `session_id=""` does NOT start `_notify_listener`
- `HermesApp` duplicate `_sessions_enabled` property removed (only reactive remains)
- `HermesApp._get_session_records()` returns cache, does NOT read SessionIndex on call

### Phase D — `tests/tui/test_session_widgets.py` part B (31 tests)

- `NewSessionOverlay.show_overlay()` focuses branch input
- `NewSessionOverlay.action_dismiss()` hides overlay
- `NewSessionOverlay._do_create()` shows error if branch empty
- `NewSessionOverlay._do_create()` calls `app._create_new_session()`
- `_create_new_session` rejects branch that already exists (mocked git show-ref exit 0)
- `_create_new_session` calls git worktree add (mocked subprocess)
- `_create_new_session` on git failure sets overlay error
- `_create_new_session` polls state.json for PID (mocked)
- `_create_new_session` on timeout shows error, cleans up worktree
- `_create_new_session` on success registers in sessions.json
- `_create_new_session` on success dismisses overlay
- `_switch_to_session` with same ID is no-op
- `_switch_to_session` writes active_session_id to sessions.json (mocked execvp)
- `_switch_to_session_by_index(0)` switches to first session
- `_switch_to_session_by_index(99)` with no session does nothing
- `_kill_session_prompt` with unknown ID flashes hint
- `_kill_session_prompt` sends SIGTERM via kill_session (mocked)
- `_kill_session_prompt` removes from sessions.json on success
- `_reopen_orphan_session` spawns new Popen in worktree (mocked)
- `_delete_orphan_session` calls worktree remove (mocked subprocess)
- Orphan detection on startup marks dead PIDs as orphan
- Orphan detection with `auto_prune_orphans=True` removes dead entries
- `HistoryPanel` loads from `output.jsonl` on named-session startup
- `HistoryPanel` shows dim header above history lines
- `HistoryPanel` no-op when `output.jsonl` missing or empty
- `/sessions` slash command opens WorkspaceOverlay Sessions tab
- `/sessions new` slash command opens NewSessionOverlay
- `/sessions list` prints session list to output panel
- `/sessions switch <name>` calls `_switch_to_session` by name lookup
- `/sessions merge <name>` calls `_open_merge_overlay` by name lookup
- `/sessions kill <name>` calls `_kill_session_prompt` by name lookup

### Phase E — merge flow (20 tests)

- `MergeConfirmOverlay.show_for()` renders session_id and diff_stat
- `MergeConfirmOverlay.action_dismiss()` hides overlay, refocuses input
- `MergeConfirmOverlay` strategy buttons toggle `_strategy` attribute
- `MergeConfirmOverlay` `mg-merge` button → strategy `"merge"` (not `"erge"`)
- `MergeConfirmOverlay` `mg-squash` button → strategy `"squash"` (not `"uash"`)
- `MergeConfirmOverlay` `mg-rebase` button → strategy `"rebase"`
- `_run_merge` squash calls `git merge --squash` (mocked)
- `_run_merge` merge calls `git merge` (mocked)
- `_run_merge` rebase calls `git rebase` (mocked)
- `_run_merge` on conflict surfaces error in overlay
- `_run_merge` close_on_success=True kills session on success (mocked)
- `_run_merge` close_on_success=False leaves session alive
- `_open_merge_overlay` fetches diff stat in worker (mocked git)
- `_open_merge_overlay` on git error still opens overlay with error text
- `MergeConfirmOverlay` `mg-confirm` calls `_run_merge` with close_on_success=True
- `MergeConfirmOverlay` `mg-merge-only` calls `_run_merge` with close_on_success=False
- `_show_merge_overlay` calls overlay.show_for with correct args
- Merge disabled when session agent_running=True (overlay body shows warning)
- `[merge]` button in `_WorktreeSessionRow` calls `app._open_merge_overlay(id)`
- `[switch]` button in `_WorktreeSessionRow` calls `app._switch_to_session(id)`

### Phase F — cross-process notifications (16 tests)

- `_NotifyListener` daemon thread starts and accepts connections (mock)
- `_NotifyListener` calls `on_event` callback on receipt (mock)
- `_NotifyListener` handles corrupt JSON gracefully
- `_NotifyListener.stop()` unblocks accept loop
- `send_notification()` delivers message to running listener (integration)
- `HermesApp._on_session_notify_event()` calls call_from_thread
- `HermesApp._handle_session_event()` pushes to `_SessionNotification`
- `HermesApp._handle_session_event()` triggers session records refresh
- `_SessionNotification` switch button calls `app._switch_to_session`
- `_SessionNotification` auto-dismiss fires after 5s
- `_SessionNotification` timer stop guard on unmounted widget
- Multiple queued notifications display sequentially
- `_SessionNotification.push()` while timer active doesn't reset timer
- Notification for current active session shows special message
- Background session `_on_complete()` triggers notify to foreground (integration)
- `HeadlessSession._on_complete()` sends error notification on exception

---

## 16. Files that move together

- `hermes_cli/tui/session_manager.py` — fix `_verify_cmdline` flag name
- `hermes_cli/tui/headless_session.py` — fix `_get_branch(cwd=)`, fix markup regex, wire real CLI
- `hermes_cli/tui/session_widgets.py` — fix `MergeConfirmOverlay` strategy parse; move Input import
- `hermes_cli/tui/overlays.py` — already patched; no additional changes
- `hermes_cli/tui/app.py` — add all session action methods and reactive attrs (Phases C, D, F)
- `hermes_cli/tui/hermes.tcss` — session bar color vars
- `cli.py` — replace `_MinimalCLI` stub with real CLI passthrough (Phase B)
- `tests/tui/test_session_manager.py` (NEW)
- `tests/tui/test_headless_session.py` (NEW)
- `tests/tui/test_session_widgets.py` (NEW)

---

## 17. Out of scope

- Side-by-side split view within one terminal
- Windows support (`fcntl`, `os.execvp`, UNIX sockets are POSIX-only)
- Session persistence across machine reboots (intentional — `/tmp` is ephemeral)
- Remote sessions (SSH)
- Auto-spawning sessions based on agent task type
- Shared/collaborative sessions
