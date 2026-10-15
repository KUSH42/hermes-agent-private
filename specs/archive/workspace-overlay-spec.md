# Workspace Overlay Spec

**Status:** Draft 3 — 2026-04-18  
**Scope:** New `WorkspaceOverlay` widget + `WorkspaceTracker` data model + git
polling + complexity badges. Follows the info overlay pattern established in
`hermes_cli/tui/overlays.py`.

---

## Goal

Give the user a live, glanceable summary of what the agent has done to the
filesystem and repo during the current session — without interrupting the
output stream. Answer: "what is the blast radius of this session right now?"

---

## Non-goals

- Does not inject observations into the agent context (agent-architecture
  territory, out of scope).
- Does not replace the existing diff view inside tool blocks.
- Does not implement full `git log` or commit history browsing.
- Complexity badges inform the human; they do not guide the agent.

---

## UI layout

```
╭─ Workspace ──────────── feat/textual-migration ── ● 4 dirty ─╮
│  Session  +234 -87  ·  3 modified  ·  1 new  ·  0 deleted    │
│                                                               │
│  M  hermes_cli/tui/app.py          +89  -12   ●              │
│  M  hermes_cli/tui/overlays.py     +38   -0   ●              │
│  M  cli.py                         +12  -31   ○ staged        │
│  A  tests/tui/test_overlays2.py    +95   -0   ?              │
│                                                               │
│  ⚠  hermes_cli/tui/app.py  ·  1,847 lines  ·  class HermesApp 1,203L │
╰───────────────────────────────────────────────────────────────╯
  w / esc to close
```

**Header row**: overlay title, current branch, dirty count chip. When no git
repo is detected (`snapshot is None`), header shows only "Workspace" with no
branch/dirty chip.  
**Summary row**: session-total +/- lines, counts by status type.  
**File rows**: one per touched file, sorted by last-write time (most recent
first). Columns: git status char, relative path (cwd-stripped), session
+/- (from tool intercepts), dot indicator (● dirty / ○ staged / space clean).  
**Complexity rows**: appear after file rows, only for files that exceed
thresholds. Separated by blank line.  
**Footer**: key hint, single row.

Width: same centered-top pattern as other overlays (`width: 1fr; max-width: 80;
margin: 1 2`). Height: auto up to 20 rows, scrollable.

> **Layout note**: a narrow top-right floating panel requires `layer: overlay`
> without `dock` — but that loses auto-height and requires hard-coded offsets.
> For v1, use the same centered-top layout as `UsageOverlay`. A true top-right
> float is a v2 refinement.

---

## Data model

### `FileEntry` dataclass

```python
@dataclass
class FileEntry:
    path: str                  # absolute path
    rel_path: str              # relative to repo root
    git_status: str            # M / A / D / ? / ' '
    session_added: int         # lines added this session (from tool intercepts)
    session_removed: int       # lines removed this session
    git_staged: bool           # True if in index
    last_write: float          # time.monotonic() of last agent write
    complexity_warning: str | None  # e.g. "class HermesApp 1,203L" or None
```

### `WorkspaceTracker`

New class in `hermes_cli/tui/workspace_tracker.py`.

```python
class WorkspaceTracker:
    def __init__(self, repo_root: str) -> None: ...

    # Called from cli.py on every file-tool complete (event loop thread)
    def record_write(self, path: str, added: int, removed: int) -> None: ...

    # Called after git poll completes (event loop thread)
    def apply_git_status(self, status_lines: list[str]) -> None: ...

    # Called from HermesApp._analyze_complexity worker via call_from_thread
    # or directly from event loop — updates complexity_warning on matching entry
    def set_complexity(self, path: str, warning: str | None) -> None: ...

    # Returns entries sorted by last_write desc
    def entries(self) -> list[FileEntry]: ...

    # Summary totals
    def session_totals(self) -> tuple[int, int]: ...  # (added, removed)
    def counts_by_status(self) -> dict[str, int]: ...  # {'M': 2, 'A': 1, ...}
```

`repo_root` is passed in at construction time (already resolved by app.py in a
worker thread — see Integration §2). Falls back to `os.getcwd()` if empty.

`record_write` creates or updates the `FileEntry` for `path`. `added`/`removed`
are cumulative across multiple writes to the same file in one session. `last_write`
always updated to `time.monotonic()`.

`apply_git_status` parses `git status --short` output (two-char codes + path)
and updates `git_status`/`git_staged` on matching entries. Files in git status
that are NOT in the session set are ignored (workspace overlay is session-scoped,
not whole-repo status).

**Rename handling**: `git status --short` rename lines have the format
`R  old -> new`. `apply_git_status` must detect this format (second char is
space, remainder contains ` -> `) and skip those lines entirely for v1 — open
question #2 tracks full rename support.

---

## Git polling

### `GitPoller`

New small class, also in `workspace_tracker.py`.

```python
class GitPoller:
    def __init__(self, repo_root: str) -> None: ...
    def poll(self) -> GitSnapshot: ...  # sync, runs subprocess

@dataclass
class GitSnapshot:
    branch: str
    dirty_count: int
    status_lines: list[str]        # raw `git status --short` lines
```

`poll()` runs two subprocess calls:
1. `git rev-parse --abbrev-ref HEAD` → branch name
2. `git status --short` → status lines + dirty count

> **Removed**: `diff_stat: str` field dropped — it was never populated. If
> per-file diff counts are needed in future, add a third subprocess call then.

Runs in a `@work(thread=True, group="git-poll")` worker on `HermesApp`. Worker
method (`_run_git_poll`) calls `self._git_poller.poll()` then
`self.post_message(WorkspaceUpdated(snapshot))`. Worker is triggered:
- On every file-tool complete (immediate refresh via `_trigger_git_poll()`)
- Every 5 s while `agent_running` is True (background refresh — see §Background poll)
- Once on `/workspace` open

Not triggered when `agent_running` is False and no write has happened.

### Background poll

`watch_agent_running` starts/stops the repeating poll:

```python
def watch_agent_running(self, value: bool) -> None:
    ...
    if value:
        self._git_poll_h = self.set_interval(5.0, self._trigger_git_poll)
    else:
        if self._git_poll_h is not None:
            self._git_poll_h.stop()
            self._git_poll_h = None
```

`self._git_poll_h: Timer | None = None` initialized in `__init__` (see Integration §3).

---

## Widget: `WorkspaceOverlay`

New class in `hermes_cli/tui/overlays.py` (alongside existing info overlays).

### Compose structure

```
WorkspaceOverlay
├── #ws-header         Static (branch + dirty chip)
├── #ws-summary        Static (session totals)
├── #ws-scroll         ScrollableContainer
│   ├── #ws-files      Vertical (one Static per FileEntry)
│   └── #ws-complexity Vertical (one Static per warning, hidden if empty)
└── #ws-footer         Static (key hint)
```

### CSS (`DEFAULT_CSS` on class)

Matches the centered-top pattern of `UsageOverlay`. All existing overlays use
`DEFAULT_CSS` on the class — do not add to `hermes.tcss` (inconsistent):

```python
DEFAULT_CSS = """
WorkspaceOverlay {
    display: none;
    layer: overlay;
    dock: top;
    height: auto;
    max-height: 22;
    width: 1fr;
    max-width: 80;
    margin: 1 2;
    padding: 0 1;
    background: $surface;
    border: tall $primary 15%;
}
WorkspaceOverlay.--visible { display: block; }
WorkspaceOverlay #ws-scroll { height: auto; max-height: 16; overflow-y: auto; }
WorkspaceOverlay .ws-file { color: $text; }
WorkspaceOverlay .ws-file-dirty { color: $warning; }
WorkspaceOverlay .ws-complexity { color: $warning; }
WorkspaceOverlay .ws-added { color: $success; }
WorkspaceOverlay .ws-removed { color: $error; }
"""
```

> **CSS note**: `dock: top` overrides `align` — they cannot be combined.
> `color: $warning 70%` (alpha modifier) is also dropped; `$warning` direct.
> v2 can explore floating placement.

### `refresh_data(tracker, snapshot)`

```python
def refresh_data(
    self,
    tracker: WorkspaceTracker,
    snapshot: GitSnapshot | None,
) -> None: ...
```

Called every time a new `GitSnapshot` arrives or a write is recorded. When
`snapshot is None` (first call before git poll returns), header shows only
"Workspace" without branch or dirty count. Rebuilds `#ws-header`, `#ws-summary`,
`#ws-files` content. Does not remount widgets — updates `Static` renderables in
place via `widget.update(markup)`.

### `show_overlay()` / `action_dismiss()`

Same pattern as `UsageOverlay`:

```python
def show_overlay(self) -> None:
    self.add_class("--visible")

def action_dismiss(self) -> None:
    self.remove_class("--visible")
    try:
        from hermes_cli.tui.input_widget import HermesInput
        self.app.query_one(HermesInput).focus()
    except (NoMatches, ImportError):
        pass
```

No Input child → escape handled in `app.py §on_key` Priority -2 block (add
`WorkspaceOverlay` to the existing loop alongside `HelpOverlay`, `UsageOverlay`,
`CommandsOverlay`, `ModelOverlay`).

---

## Complexity analysis

### `analyze_complexity(path: str) -> str | None`

Free function in `workspace_tracker.py`. Called from `HermesApp._analyze_complexity`
`@work(thread=True, group="complexity")` worker — NOT from `WorkspaceTracker`
directly (`@work` requires a `Widget`/`App` subclass).

Uses stdlib `ast` only — no radon dependency:

```python
def analyze_complexity(path: str) -> str | None:
    if not path.endswith(".py"):
        return None
    try:
        src = Path(path).read_text(encoding="utf-8", errors="ignore")
        tree = ast.parse(src)
    except Exception:
        return None

    # Track worst class and worst function separately (different thresholds)
    worst_class: tuple[int, str] | None = None   # (size, name)
    worst_fn: tuple[int, str] | None = None      # (size, name)

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            end = getattr(node, "end_lineno", None)
            if end is None:
                continue
            size = end - node.lineno
            if isinstance(node, ast.ClassDef):
                if worst_class is None or size > worst_class[0]:
                    worst_class = (size, node.name)
            else:
                if worst_fn is None or size > worst_fn[0]:
                    worst_fn = (size, node.name)

    total = src.count("\n") + 1

    # Thresholds
    if total > 800:
        label = f"class {worst_class[1]} {worst_class[0]}L" if worst_class else ""
        return f"{total:,} lines · {label}".rstrip(" ·")
    if worst_class is not None and worst_class[0] > 300:
        return f"{total:,} lines · class {worst_class[1]} {worst_class[0]}L"
    if worst_fn is not None and worst_fn[0] > 150:
        return f"{total:,} lines · fn {worst_fn[1]} {worst_fn[0]}L"
    return None
```

Thresholds:
- File total > 800 lines → flag (shows largest class if present)
- Largest class > 300 lines → flag
- Largest function > 150 lines → flag

Only Python files (`.py`) are analyzed. Other extensions: return `None` early.

Result stored on `FileEntry.complexity_warning` via `call_from_thread(tracker.set_complexity, path, warning)` on the event loop. No message posted — refresh triggered via `call_from_thread(_refresh_workspace_overlay)`.

### Worker on `HermesApp`

```python
@work(thread=True, group="complexity")
def _analyze_complexity(self, path: str) -> None:
    tracker = getattr(self, "_workspace_tracker", None)
    if tracker is None:
        return
    warning = analyze_complexity(path)
    # All tracker mutations happen on event loop thread — use call_from_thread
    self.call_from_thread(tracker.set_complexity, path, warning)
    # DOM query also deferred to event loop via helper
    self.call_from_thread(self._refresh_workspace_overlay)

def _refresh_workspace_overlay(self) -> None:
    """Refresh WorkspaceOverlay content if visible. Must run on event loop."""
    tracker = getattr(self, "_workspace_tracker", None)
    if tracker is None:
        return
    try:
        ov = self.query_one(WorkspaceOverlay)
        if ov.has_class("--visible"):
            ov.refresh_data(tracker, self._last_git_snapshot)
    except NoMatches:
        pass
```

`WorkspaceTracker.set_complexity(path, warning)` updates
`entry.complexity_warning` for the matching entry (no-op if path not in set).

---

## Messages

Defined in `workspace_tracker.py` (no separate `messages.py` — codebase pattern
is messages defined in their owning module):

```python
from textual.message import Message

class WorkspaceUpdated(Message):
    def __init__(self, snapshot: GitSnapshot) -> None:
        super().__init__()
        self.snapshot = snapshot
```

> **Pattern note**: Textual `Message` subclasses use explicit `__init__` +
> `super().__init__()`. Do NOT use `@dataclass` on Message subclasses —
> conflicts with `Message.__init_subclass__` in Textual 8.x.

> **Removed**: `ComplexityResult` message dropped — complexity results are
> applied directly via `call_from_thread(tracker.set_complexity, ...)` + a
> subsequent `call_from_thread(_refresh_workspace_overlay)` in the worker.
> No message handler needed.

---

## Integration points

### `hermes_cli/tui/app.py`

1. Import `WorkspaceOverlay` at top alongside other overlay imports.
   Import `WorkspaceTracker`, `GitPoller`, `GitSnapshot`, `WorkspaceUpdated`
   from `hermes_cli.tui.workspace_tracker`.

2. Resolve `repo_root` in a worker thread, not `on_mount`:

   ```python
   @work(thread=True)
   def _init_workspace_tracker(self) -> None:
       import subprocess, os as _os
       try:
           root = subprocess.check_output(
               ["git", "rev-parse", "--show-toplevel"],
               stderr=subprocess.DEVNULL,
           ).decode().strip()
       except Exception:
           root = _os.getcwd()
       tracker = WorkspaceTracker(root)
       poller = GitPoller(root)
       # Set attributes on event loop thread — never assign from worker thread
       self.call_from_thread(self._set_workspace_tracker, tracker, poller)

   def _set_workspace_tracker(
       self, tracker: WorkspaceTracker, poller: GitPoller
   ) -> None:
       self._workspace_tracker = tracker
       self._git_poller = poller
   ```

   Called from `on_mount`. All references to `_workspace_tracker` and
   `_git_poller` must guard with `getattr(self, "_workspace_tracker", None)`.

3. Add to `__init__`:
   ```python
   self._last_git_snapshot: GitSnapshot | None = None
   self._git_poll_h: Timer | None = None  # from textual.timer import Timer
   self._workspace_hint_shown: bool = False
   ```

4. Compose: `yield WorkspaceOverlay(id="workspace-overlay")` after other info
   overlays.

5. Add `w` binding — handled in `on_key` (not `BINDINGS`) to avoid firing when
   HermesInput has focus and the user is mid-message:

   ```python
   # In on_key, after undo overlay block, before ctrl+c block:
   if key == "w":
       try:
           from hermes_cli.tui.input_widget import HermesInput as _HI
           inp = self.query_one(_HI)
           if inp.has_focus:
               return  # let w type normally into input
       except NoMatches:
           pass
       self.action_toggle_workspace()
       event.prevent_default()
       return
   ```

6. `action_toggle_workspace()`:

   ```python
   def action_toggle_workspace(self) -> None:
       try:
           ov = self.query_one(WorkspaceOverlay)
       except NoMatches:
           return
       if ov.has_class("--visible"):
           ov.action_dismiss()
       else:
           self._dismiss_all_info_overlays()
           tracker = getattr(self, "_workspace_tracker", None)
           if tracker is not None:
               ov.refresh_data(tracker, self._last_git_snapshot)
           ov.show_overlay()
           self._trigger_git_poll()
   ```

7. Add `WorkspaceOverlay` to `_dismiss_all_info_overlays()` loop.

8. Add `WorkspaceOverlay` to escape Priority -2 block in `on_key`.

9. Handle `WorkspaceUpdated` message:

   ```python
   def on_workspace_updated(self, event: WorkspaceUpdated) -> None:
       self._last_git_snapshot = event.snapshot
       tracker = getattr(self, "_workspace_tracker", None)
       if tracker is None:
           return
       tracker.apply_git_status(event.snapshot.status_lines)
       try:
           ov = self.query_one(WorkspaceOverlay)
           if ov.has_class("--visible"):
               ov.refresh_data(tracker, event.snapshot)
       except NoMatches:
           pass
   ```

10. `watch_agent_running` starts/stops 5s background poll (see §Background poll).

    Define `_trigger_git_poll` and `_run_git_poll` on `HermesApp`:

    ```python
    def _trigger_git_poll(self) -> None:
        if getattr(self, "_git_poller", None) is not None:
            self._run_git_poll()

    @work(thread=True, group="git-poll")
    def _run_git_poll(self) -> None:
        poller = getattr(self, "_git_poller", None)
        if poller is None:
            return
        snapshot = poller.poll()
        self.post_message(WorkspaceUpdated(snapshot))
    ```

11. Flash hint on first write — in `on_workspace_updated`, after applying
    git status, check if any entries exist (not `== 1` — multiple rapid writes
    before first poll would leave `entries()` > 1, missing the hint):

    ```python
    if not self._workspace_hint_shown and tracker.entries():
        self._workspace_hint_shown = True
        self._flash_hint("w  workspace changes", 3.0)
    ```

### `cli.py §_on_tool_complete`

After any `patch` / `write_file` / `create_file` tool completion, extract the
path and line delta and call:

```python
if tui := self._hermes_app:
    tracker = getattr(tui, "_workspace_tracker", None)
    if tracker is not None:
        tui.call_from_thread(
            tracker.record_write,
            path, added_lines, removed_lines,
        )
    tui.call_from_thread(tui._trigger_git_poll)
    if getattr(tui, "_workspace_tracker", None) is not None:
        tui._analyze_complexity(path)  # @work, non-blocking; guard avoids early-init race
```

`added_lines` / `removed_lines`: available from the `header_stats` dict already
passed to `close_streaming_tool_block_with_diff`. Fallback to 0 if not present.

### `_handle_tui_command` extension

```python
if stripped == "/workspace":
    self.action_toggle_workspace()
    return True
```

---

## Files that move together

| New | Purpose |
|-----|---------|
| `hermes_cli/tui/workspace_tracker.py` | `WorkspaceTracker`, `GitPoller`, `GitSnapshot`, `FileEntry`, `analyze_complexity`, `WorkspaceUpdated` |
| `tests/tui/test_workspace_overlay.py` | All overlay tests |
| `tests/tui/test_workspace_tracker.py` | Tracker unit tests (no app needed) |

| Modified | What changes |
|----------|-------------|
| `hermes_cli/tui/overlays.py` | Add `WorkspaceOverlay` class (with `DEFAULT_CSS`) |
| `hermes_cli/tui/app.py` | Compose, on_key `w` guard, toggle action, message handler, git poll trigger, `__init__` fields |
| `cli.py` | `_on_tool_complete` record_write + trigger poll |

> **Removed from modified list**: `hermes_cli/tui/messages.py` — file does not
> exist; messages defined in `workspace_tracker.py`.

---

## Tests

Target: **~33 tests**

### `test_workspace_tracker.py` (no app, pure unit)

1. `record_write` creates entry with correct path + counts
2. `record_write` second call to same path accumulates adds/removes
3. `record_write` updates `last_write` to most recent
4. `entries()` sorted by `last_write` descending
5. `session_totals()` sums across all entries
6. `counts_by_status()` correct counts per status char
7. `apply_git_status` sets `git_status` on matching entry
8. `apply_git_status` ignores paths not in session set
9. `apply_git_status` sets `git_staged=True` for index-staged files
10. `apply_git_status` skips rename lines (`R  old -> new` format)
11. `set_complexity` updates `complexity_warning` on matching entry; no-op if path not in set
12. `analyze_complexity` returns None for small file
13. `analyze_complexity` returns warning string for large class (>300L)
14. `analyze_complexity` returns warning string for large function (>150L)
15. `analyze_complexity` returns warning string for file >800 total lines
16. `analyze_complexity` returns None for non-Python file
17. `analyze_complexity` returns None on parse error (bad syntax)

### `test_workspace_overlay.py` (Pilot tests)

18. `WorkspaceOverlay` hidden by default
19. `/workspace` shows overlay
20. `w` key shows overlay (input NOT focused)
21. `w` key does NOT open overlay when HermesInput has focus
22. Esc hides overlay, restores input focus
23. `refresh_data` updates file rows
24. Modified files show `M` status char
25. Added files show `A` status char
26. `+N -N` counts rendered from FileEntry
27. Dirty indicator `●` shown for dirty files
28. Complexity warning row appears when `complexity_warning` is set
29. Complexity section hidden when no warnings
30. `_dismiss_all_info_overlays` hides WorkspaceOverlay
31. Agent start (`watch_agent_running True`) dismisses WorkspaceOverlay
32. Flash hint shown once on first file write (not twice)
33. `refresh_data(tracker, snapshot=None)` renders header without branch/dirty chip

---

## Open questions

1. **Staged vs working-tree delta**: should `+/-` counts come from `git diff
   --stat` (repo-relative) or from tool intercepts (session-relative)? Spec uses
   tool intercepts for session counts. If user has pre-existing dirty files, git
   diff would conflate them with agent writes. Session-scoped is cleaner.

2. **Rename detection**: `git status --short` shows `R  old -> new`. For now,
   `apply_git_status` skips rename lines. Full rename display (show new path +
   old path indicator) is a v2 item.

3. **Non-repo directories**: if `git rev-parse` fails, `_init_workspace_tracker`
   falls back to `os.getcwd()`. Git-status section is disabled (no branch/dirty
   chip in header). Show only tool-intercept file list with no status chars.

4. **Large repos / slow git**: if `git status` takes > 500ms (detected by timing
   the subprocess call), increase poll interval to 15s and show a dim
   "(git slow)" note in header.

5. **Top-right float (v2)**: true floating top-right panel requires `layer:
   overlay` without `dock` and hard-coded `offset`. Deferred — needs Textual
   layout investigation for correct auto-height behavior without dock.
