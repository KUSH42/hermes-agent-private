# Workspace Overlay — Git Numstat Stat Bar

**Status:** IMPLEMENTED
**Date:** 2026-05-03
**Branch base:** `feat/textual-migration`
**Addresses:** workspace overlay diff stat coloring per git log --stat
**Test file:** `tests/tui/test_workspace_stat.py`
**Estimated tests:** 9

---

## Summary

`WorkspaceOverlay` currently shows `+N -N` only for Hermes-touched files, using
write-call counters rather than real line deltas. This spec adds a
`git diff --numstat HEAD` pass to `GitPoller.poll()` so every modified file displays
accurate, colour-coded line-delta bars matching the style of `git log --stat`.

---

## WSO-STAT-1 — Add numstat to GitSnapshot

### Problem

`GitSnapshot` (`workspace_tracker.py:64-75`) has no field for per-file line-delta data.
`GitPoller.poll()` (`workspace_tracker.py:271`) runs only `git status --porcelain=v1`
and parses XY codes; it never queries line counts.

### Fix

**Step A — update the dataclasses import** (`workspace_tracker.py` line 18):

```python
# Before
from dataclasses import dataclass
# After
from dataclasses import dataclass, field
```

**Step B — add field to `GitSnapshot`** (after the last existing field, `is_git_repo`):

```python
@dataclass
class GitSnapshot:
    branch: str
    dirty_count: int
    entries: list[GitSnapshotEntry]
    staged_count: int
    untracked_count: int
    modified_count: int
    deleted_count: int
    renamed_count: int
    conflicted_count: int
    is_git_repo: bool = True
    numstat: dict[str, tuple[int, int]] = field(default_factory=dict)
```

**Step C — add subprocess call in `GitPoller.poll()`** after the existing porcelain
parse block (i.e. after the `while i < len(tokens):` loop closes, before the
`return GitSnapshot(...)` statement):

```python
numstat_map: dict[str, tuple[int, int]] = {}
try:
    ns_out = subprocess.check_output(
        ["git", "diff", "--numstat", "HEAD"],
        cwd=self._repo_root,
        timeout=5,
        stderr=subprocess.DEVNULL,
    ).decode(errors="replace")
    for line in ns_out.splitlines():
        parts = line.split("\t", 2)
        if len(parts) == 3:
            added_s, removed_s, path_s = parts
            if added_s == "-" or removed_s == "-":
                continue  # binary file — no line counts
            numstat_map[path_s.strip()] = (int(added_s), int(removed_s))
except Exception:
    _log.debug("GitPoller: numstat failed", exc_info=True)
```

Pass `numstat=numstat_map` to the `return GitSnapshot(...)` at the end of `poll()`.

### Tests (2)

- `test_numstat_populated_from_git_output` — mock `subprocess.check_output` to return
  `b"5\t3\tfoo.py\n"` for the numstat call; verify `snapshot.numstat == {"foo.py": (5, 3)}`
- `test_numstat_binary_line_skipped` — mock returns `b"-\t-\tfoo.bin\n"`; verify
  `snapshot.numstat == {}` (binary line excluded)

---

## WSO-STAT-2 — Propagate numstat into FileEntry

### Problem

`FileEntry` (`workspace_tracker.py:44-61`) has `session_added` / `session_removed`
(Hermes write counters) but no git-sourced line-delta fields.

Three call sites reconstruct `FileEntry` objects without these fields:

1. `WorkspaceTracker.apply_snapshot()` (`workspace_tracker.py:148`) — builds a fresh
   `FileEntry` per snapshot row.
2. `WorkspaceTracker._merge_entry()` (`workspace_tracker.py:240`) — called by
   `record_write()` when Hermes writes to a tracked file; rebuilds `FileEntry` from an
   existing entry but drops any fields not explicitly forwarded.
3. `WorkspaceTracker.set_complexity()` (`workspace_tracker.py:192`) — rebuilds
   `FileEntry` for an existing tracked path.

If only site 1 is patched, a subsequent `record_write()` call will zero out
`git_added` / `git_removed` on that entry because site 2 does not forward them.

### Fix

**Step A — add two fields to `FileEntry`** (after `complexity_warning`):

```python
@dataclass
class FileEntry:
    path: str
    rel_path: str
    git_xy: str
    git_index_status: str
    git_worktree_status: str
    git_status: str
    git_staged: bool
    git_untracked: bool
    git_conflicted: bool
    git_renamed: bool
    session_added: int
    session_removed: int
    git_renamed_from: str | None = None
    hermes_touched: bool = False
    last_write: float = 0.0
    complexity_warning: str | None = None
    git_added: int = 0
    git_removed: int = 0
```

**Step B — populate in `apply_snapshot()`**: inside the `for row in snapshot.entries:`
loop, after building the `FileEntry` keyword arguments but before `new_entries[row.path] = FileEntry(...)`:

```python
git_added, git_removed = snapshot.numstat.get(row.rel_path, (0, 0))
```

Then pass `git_added=git_added, git_removed=git_removed` to the `FileEntry(...)` call.

**Step C — forward in `_merge_entry()`**: add `git_added=entry.git_added,
git_removed=entry.git_removed` to the `FileEntry(...)` return value so a
`record_write()` call does not zero out the git-sourced deltas.

**Step D — forward in `set_complexity()`**: the `FileEntry(...)` rebuild on
`workspace_tracker.py:192` must also include `git_added=e.git_added,
git_removed=e.git_removed`.

### Tests (3)

- `test_apply_snapshot_sets_git_added_removed` — build a `GitSnapshot` with
  `numstat={"foo.py": (5, 3)}` and a matching `GitSnapshotEntry(rel_path="foo.py", ...)`;
  call `tracker.apply_snapshot(snapshot)`; assert `tracker.entries()[0].git_added == 5`
  and `git_removed == 3`
- `test_apply_snapshot_numstat_missing_key_defaults_zero` — snapshot with
  `numstat={}` (empty); assert resulting `FileEntry.git_added == 0` and
  `git_removed == 0`, no exception raised
- `test_record_write_preserves_git_added` — call `apply_snapshot` with
  `numstat={"foo.py": (5, 3)}`; then call `tracker.record_write("/repo/foo.py", 1, 0)`;
  assert `tracker.entries()[0].git_added == 5` (not zeroed by `_merge_entry`)

---

## WSO-STAT-3 — Render stat bar for all modified files

### Problem

`WorkspaceOverlay.refresh_data()` (`overlays/reference.py:743-747`) renders delta text
only when `e.hermes_touched or e.session_added or e.session_removed`. Files
git-modified by bash commands or external editors — where Hermes never called
`record_write()` — are silently omitted from the diff column.

The condition also uses session counters directly, so a file touched by
`record_write(path, 0, 0)` shows `+0 -0` noise.

### Fix

Replace the current delta block at `overlays/reference.py` lines 743-747:

```python
# Current (lines 743-747)
delta_text = ""
if e.hermes_touched or e.session_added or e.session_removed:
    delta_text = (
        f"  [green]+{e.session_added}[/green] [red]-{e.session_removed}[/red]"
    )
```

With:

```python
added = e.git_added or e.session_added
removed = e.git_removed or e.session_removed
if e.git_untracked:
    delta_text = ""  # untracked files have no meaningful diff vs HEAD
elif added or removed:
    delta_text = (
        f"  [green]+{added}[/green] [red]-{removed}[/red]"
    )
else:
    delta_text = ""
```

Priority rule: `git_added` / `git_removed` win when non-zero; session counters are
fallback (covers Hermes-written files whose git diff hasn't been polled yet).

### Behavior table

| File state | `git_added/removed` | `session_added/removed` | Rendered |
|---|---|---|---|
| Git-modified, Hermes-written | `5 / 3` | `2 / 0` | `+5 -3` (git wins) |
| Git-modified, bash-written | `10 / 4` | `0 / 0` | `+10 -4` |
| Hermes-written, pre-poll | `0 / 0` | `3 / 1` | `+3 -1` (session fallback) |
| Untracked | n/a | any | (hidden) |
| Binary file | `0 / 0` (skipped) | `0 / 0` | (hidden) |
| Zero delta both sources | `0 / 0` | `0 / 0` | (hidden) |

### Tests (4)

WSO-STAT-3 tests exercise `refresh_data()`. Because `refresh_data()` calls
`self.query_one(...)` to obtain DOM widgets, it cannot be invoked directly on an
unmounted overlay. Tests must use `pytest-textual` async pilots that mount the
overlay inside a minimal `App`. Use the pattern established in
`tests/tui/test_workspace_overlay.py`: construct a `HermesApp`, run it as a pilot,
inject a `WorkspaceTracker` with the desired `FileEntry` state, call
`overlay.refresh_data(tracker, snapshot)` from within `pilot.pause()`, then query
resulting `Static` widget text to assert the rendered markup.

- `test_render_git_wins_over_session` — tracker whose entry has `git_added=5,
  git_removed=3, session_added=2, session_removed=0`; assert rendered line contains
  `+5` and `-3`
- `test_render_session_fallback` — entry with `git_added=0, git_removed=0,
  session_added=3, session_removed=1`; assert rendered line contains `+3` and `-1`
- `test_render_untracked_no_delta` — entry with `git_untracked=True, session_added=5,
  session_removed=0, git_added=0, git_removed=0`; assert the rendered `Static` text
  does not contain `[green]+` (i.e. no delta markup is emitted)
- `test_render_zero_both_hidden` — entry with `git_added=0, git_removed=0,
  session_added=0, session_removed=0`; assert the rendered `Static` text does not
  contain `[green]+` (no delta markup emitted)

---

## Implementation order

1. WSO-STAT-1 — update import, add `numstat` field to `GitSnapshot`, add subprocess
   call in `poll()` (no callers broken; `numstat` defaults to empty dict)
2. WSO-STAT-2 — add `git_added`/`git_removed` to `FileEntry`; populate in
   `apply_snapshot()`; forward in `_merge_entry()` and `set_complexity()` (depends on
   WSO-STAT-1 for `snapshot.numstat`)
3. WSO-STAT-3 — update render logic in `refresh_data()` (depends on WSO-STAT-2 for
   new fields on `FileEntry`)

---

## Test file layout

```python
# tests/tui/test_workspace_stat.py

class TestNumstatSnapshot:        # 2 tests — WSO-STAT-1
class TestFileEntryPropagation:   # 3 tests — WSO-STAT-2
class TestOverlayRender:          # 4 tests — WSO-STAT-3
# Total: 9 tests
```

WSO-STAT-1 and WSO-STAT-2 tests are plain synchronous unit tests using
`unittest.mock.patch` and direct dataclass/class instantiation — no DOM mount required.

WSO-STAT-3 tests require `pytest-textual` async pilots (see WSO-STAT-3 above).
