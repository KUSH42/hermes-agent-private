# Workspace Overlay — Stat Bar + Auto-Pop Suppression

**Status:** DRAFT
**Date:** 2026-05-03
**Branch base:** `feat/textual-migration`
**Addresses:** workspace overlay diff stat coloring, auto-popup suppression
**Test file:** `tests/tui/test_workspace_stat_autopop.py`
**Estimated tests:** 17

---

## Summary

Two related improvements to `WorkspaceOverlay`. First, show real per-file line-delta
bars (`+N −N`) drawn from `git diff --numstat HEAD` for every modified file, not just
Hermes-touched files, matching the style of `git log --stat`. Second, auto-show the
overlay when an agent run completes with file writes, but suppress that auto-popup for
the rest of the run once the user dismisses it via Esc (so it never re-opens
uninvited after a deliberate close).

---

## WSO-STAT — Git numstat diff bar per file

### Problem

`refresh_data()` in `overlays/reference.py:744-747` renders `+N -N` only when
`e.hermes_touched or e.session_added or e.session_removed`. These counters come from
`WorkspaceTracker.record_write()` which is called by the Hermes file-write path. Files
modified by bash tool invocations, external editors, or git operations never get
counted even if they appear in `git status`.

Additionally, the counts are write-call counters, not actual line deltas. A single
`record_write(path, added=0, removed=0)` call marks a file as touched but shows `+0 -0`.

The result: the overlay's diff column is incomplete and misleading compared to what
`git log --stat` would show.

### Fix

**Step 1 — `GitPoller.poll()` (`workspace_tracker.py:271`)**

Add a second subprocess call after the existing `git status --porcelain=v1` call:

```python
# After parsing porcelain status, collect numstat deltas
numstat_map: dict[str, tuple[int, int]] = {}
try:
    ns_out = subprocess.check_output(
        ["git", "diff", "--numstat", "HEAD"],
        cwd=self._root,
        timeout=5,
        stderr=subprocess.DEVNULL,
    ).decode(errors="replace")
    for line in ns_out.splitlines():
        parts = line.split("\t", 2)
        if len(parts) == 3:
            added_s, removed_s, path_s = parts
            # Binary files use "-" — skip them
            if added_s == "-" or removed_s == "-":
                continue
            numstat_map[path_s.strip()] = (int(added_s), int(removed_s))
except Exception:
    _log.debug("GitPoller: numstat failed", exc_info=True)
    # numstat failure is non-fatal; entries get (0, 0) defaults
```

Store `numstat_map` on `GitSnapshot`:

```python
@dataclass
class GitSnapshot:
    ...
    numstat: dict[str, tuple[int, int]] = field(default_factory=dict)
```

**Step 2 — `WorkspaceTracker.apply_snapshot()` (`workspace_tracker.py:137`)**

When building `FileEntry` objects, populate `git_added` / `git_removed` from
`snapshot.numstat` using `rel_path` as key. Add two new fields to `FileEntry`:

```python
@dataclass
class FileEntry:
    ...
    git_added: int = 0
    git_removed: int = 0
```

Assignment in `apply_snapshot`:

```python
git_added, git_removed = snapshot.numstat.get(entry.rel_path, (0, 0))
```

**Step 3 — `WorkspaceOverlay.refresh_data()` (`overlays/reference.py:744-747`)**

Replace the current conditional delta rendering with one that shows stats for all
non-untracked files that have either git or session deltas:

```python
# Prefer git numstat; fall back to session counters if git has no data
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

CSS classes `ws-added` (`$success`) and `ws-removed` (`$error`) already exist on the
overlay; the inline Rich markup above matches those colours.

### Behavior table

| File state | git numstat | session counters | Rendered delta |
|---|---|---|---|
| Git-modified, Hermes-written | `+5 -3` | `+2 -0` | `+5 -3` (git wins) |
| Git-modified, bash-written | `+10 -4` | `+0 -0` | `+10 -4` |
| Hermes-written, no git change | `+0 -0` | `+3 -1` | `+3 -1` (session fallback) |
| Untracked | n/a | any | (hidden) |
| Binary file | `-` (skipped) | `+0 -0` | (hidden) |
| Zero delta | `+0 -0` | `+0 -0` | (hidden) |

### Tests (8)

- `test_numstat_populates_fileentry_fields` — `apply_snapshot` sets `git_added`/`git_removed` from snapshot numstat map
- `test_numstat_key_is_rel_path` — lookup uses `rel_path`, not absolute path
- `test_numstat_binary_skipped` — lines with `-\t-` are excluded from numstat_map
- `test_numstat_failure_non_fatal` — subprocess error leaves numstat empty, entries still built
- `test_render_git_wins_over_session` — when `git_added > 0`, session counter not used
- `test_render_session_fallback` — when `git_added == 0`, session counters shown
- `test_render_untracked_no_delta` — untracked file gets no delta column regardless of session data
- `test_render_zero_delta_hidden` — file with `+0 -0` git and session shows no delta text

---

## WSO-AUTO — Auto-popup on run complete, ESC-dismissed suppression

### Problem

After an agent run that writes files, the overlay stays hidden. Users must
press `w`/`f4` to discover what changed. There is currently no auto-popup, and
therefore no suppression mechanism either.

If a naive auto-popup is added, it would reopen on every polling cycle even after
the user has deliberately closed it, creating an annoying pop-loop.

### Fix

**Step 1 — Suppression flag on `HermesApp` (`app.py`)**

Add two new instance variables near `_workspace_hint_shown` (`app.py:574`):

```python
self._workspace_auto_suppressed: bool = False
# Set True by ESC-dismiss of an auto-shown overlay; cleared on next run start.
```

**Step 2 — Auto-show on run complete**

In `watch_agent_running` (`app.py:1537`), at the `value == False` branch, after all
existing teardown, add:

```python
tracker = getattr(self, "_workspace_tracker", None)
if (
    tracker is not None
    and tracker.entries()                       # something changed
    and not self._workspace_auto_suppressed     # user hasn't dismissed this run
    and not self._focus_blocking_overlay_visible()
):
    try:
        ov = self.query_one(WorkspaceOverlay)
        if not ov.has_class("--visible"):
            ov.refresh_data(tracker, self._last_git_snapshot)
            ov.show_overlay()
            self._sync_workspace_polling_state()
    except NoMatches:
        pass
```

**Step 3 — Mark ESC-dismiss as suppression**

`WorkspaceOverlay.action_dismiss()` (`overlays/reference.py:688`) currently calls
`self.app._sync_workspace_polling_state()`. Add suppression flag set:

```python
def action_dismiss(self) -> None:
    try:
        app = self.app
        app._workspace_auto_suppressed = True
        app._sync_workspace_polling_state()
    except Exception:
        pass
    self.dismiss_overlay()
```

Only `action_dismiss` (Esc) sets the flag. The `w`/`f4` toggle path
(`action_toggle_workspace`) calls `ov.action_dismiss()` directly when visible, which
would also set suppression — this is intentional: if the user actively closes via `w`,
they also don't want it popping back up.

**Step 4 — Clear suppression on run start**

In `watch_agent_running`, at the `value == True` branch:

```python
self._workspace_auto_suppressed = False
```

This resets suppression for each new run. The overlay auto-shows again after the
next run if there are writes.

**Toggle always works:** `action_toggle_workspace` (`app.py:1308`) unconditionally
shows or hides the overlay when the user presses `w`/`f4`. It does not read
`_workspace_auto_suppressed`. The flag only gates the *automatic* show path
in `watch_agent_running`.

### Behavior table

| Scenario | `_workspace_auto_suppressed` | Overlay auto-shows? |
|---|---|---|
| Run ends, files written, first time | `False` | Yes |
| User presses Esc | → `True` | No (rest of run) |
| User presses `w` after Esc | (ignored for toggle) | Yes (manual always works) |
| Next run starts | → `False` | Reset |
| Run ends, no file writes | `False` | No (no entries) |
| Focus-blocking overlay visible | `False` | No (guard) |

### Tests (9)

- `test_auto_show_fires_on_run_end_with_entries` — `watch_agent_running(False)` with tracker entries and `_workspace_auto_suppressed=False` calls `show_overlay()`
- `test_auto_show_skipped_if_suppressed` — `_workspace_auto_suppressed=True` prevents auto-show
- `test_auto_show_skipped_if_no_entries` — empty tracker entries prevent auto-show
- `test_auto_show_skipped_if_already_visible` — overlay already `--visible` skips show call
- `test_auto_show_skipped_if_focus_blocking` — `_focus_blocking_overlay_visible()=True` prevents auto-show
- `test_esc_sets_suppressed` — `action_dismiss()` sets `app._workspace_auto_suppressed = True`
- `test_suppressed_clears_on_run_start` — `watch_agent_running(True)` resets `_workspace_auto_suppressed = False`
- `test_toggle_key_shows_regardless_of_suppression` — `action_toggle_workspace` shows overlay even when suppressed (manual intent)
- `test_toggle_key_closes_sets_suppressed` — `action_toggle_workspace` closing calls `action_dismiss` which sets suppression

---

## Implementation order

1. **WSO-STAT** first — pure data pipeline and render change, no new state on app; can be tested in isolation
2. **WSO-AUTO** second — adds app-level state; depends on stable overlay render from step 1

---

## Test file layout

```python
# tests/tui/test_workspace_stat_autopop.py

class TestNumstatPipeline:   # 8 tests — WSO-STAT data + render
class TestAutoPopup:         # 9 tests — WSO-AUTO show/suppress lifecycle
# Total: 17 tests
```

All tests use `types.SimpleNamespace` stubs for `GitSnapshot`, `FileEntry`, `WorkspaceTracker`.
`TestAutoPopup` mounts a minimal `HermesApp` stub (or uses `MagicMock`) to test
`watch_agent_running` and `action_dismiss` without a full DOM.
