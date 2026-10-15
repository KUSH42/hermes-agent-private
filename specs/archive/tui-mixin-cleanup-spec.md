# TUI Mixin Cleanup Spec

**Items:** 5 (session actions) + 6 (overlay watcher merge)  
**Branch:** `worktree-tui-audit-fixes` → merge to `feat/textual-migration`  
**Risk:** Low — pure code motion, no behavioral change

---

## Background

Two organisational issues identified in the mixin audit:

1. `action_resume_session` and `action_open_sessions` live in `app.py` despite being session-domain logic. `_app_sessions.py` already owns all other session behaviour (`_init_sessions`, `_switch_to_session`, etc.).

2. `_app_overlay_watchers.py` (166 L, 8 methods) and `_app_watchers.py` (239 L, 13 methods) are separate files for no technical reason — both hold `watch_*` and event-handler methods on `HermesApp`. The split adds a mixin slot (`_OverlayWatchersMixin`) to the 11-mixin MRO with no payoff.

---

## Phase A — Move session actions to `_app_sessions.py`

### What moves

From `app.py` lines 1643–1671:

```python
@work(thread=True)
def action_resume_session(self, session_id: str) -> None: ...

def action_open_sessions(self) -> None: ...
```

### Required imports in `_app_sessions.py`

`action_resume_session` needs:
- `work` decorator — already imported in `_app_sessions.py` (uses `@work` for `_switch_to_session`)

`action_open_sessions` needs:
- `SessionOverlay` — **not yet imported in `_app_sessions.py`**; add: `from hermes_cli.tui.overlays import SessionOverlay`
- `NoMatches` — already imported via `textual.css.query`
- `self._dismiss_all_info_overlays()` — defined in `_app_commands.py`; access via `self` at runtime, no import needed

### Changes to `app.py`

- Delete the two method bodies (lines 1642–1671, including the `@work` decorator)
- Delete the placeholder comment `# --- Sessions: in _app_sessions.py ---` that follows (line 1673) — it will now be accurate but redundant with the actual code location

### Validation

```bash
python3 -c "from hermes_cli.tui.app import HermesApp; print('OK')"
grep -n "action_resume_session\|action_open_sessions" hermes_cli/tui/app.py  # expect 0 hits
grep -n "action_resume_session\|action_open_sessions" hermes_cli/tui/_app_sessions.py  # expect 2 defs
```

---

## Phase B — Merge `_app_overlay_watchers.py` into `_app_watchers.py`

### What moves

All of `_OverlayWatchersMixin` from `_app_overlay_watchers.py`:

| Method | Lines |
|---|---|
| `watch_clarify_state` | 18–36 |
| `watch_approval_state` | 38–61 |
| `watch_highlighted_candidate` | 63–80 |
| `watch_sudo_state` | 82–92 |
| `watch_secret_state` | 94–104 |
| `watch_status_error` | 106–124 |
| `_auto_clear_status_error` | 126–130 |
| `watch_undo_state` | 132–166 |

Plus imports from `_app_overlay_watchers.py`:
```python
from hermes_cli.tui.state import ChoiceOverlayState, SecretOverlayState, UndoOverlayState
```

### Changes to `_app_watchers.py`

1. Merge the import above into the existing imports block.
2. Append all 8 methods to `_WatchersMixin` (after the existing `_handle_file_drop_inner` method).
3. No name conflicts — all 8 method names are unique across the merged class.

### Changes to `app.py`

1. Remove `_OverlayWatchersMixin` from the import line:
   ```python
   # Before
   from hermes_cli.tui._app_overlay_watchers import _OverlayWatchersMixin
   # After — delete this line entirely
   ```
2. Remove `_OverlayWatchersMixin` from the MRO:
   ```python
   # Before
   class HermesApp(
       _AppIOMixin, _SpinnerMixin, _ToolRenderingMixin,
       _BrowseMixin, _ContextMenuMixin, _SessionsMixin,
       _ThemeMixin, _CommandsMixin,
       _OverlayWatchersMixin, _WatchersMixin, _KeyHandlerMixin,
       App
   ):
   # After
   class HermesApp(
       _AppIOMixin, _SpinnerMixin, _ToolRenderingMixin,
       _BrowseMixin, _ContextMenuMixin, _SessionsMixin,
       _ThemeMixin, _CommandsMixin,
       _WatchersMixin, _KeyHandlerMixin,
       App
   ):
   ```
3. Delete the placeholder comment `# --- Overlay watchers: in _app_overlay_watchers.py ---` (line 1675).

### Delete `_app_overlay_watchers.py`

After the merge, `_app_overlay_watchers.py` is empty of meaningful content. Delete the file.

### Validation

```bash
python3 -c "from hermes_cli.tui.app import HermesApp; print('OK')"
python3 -c "from hermes_cli.tui._app_watchers import _WatchersMixin; print(dir(_WatchersMixin))" | tr ',' '\n' | grep watch
# expect: watch_clarify_state, watch_approval_state, watch_highlighted_candidate,
#         watch_sudo_state, watch_secret_state, watch_status_error, watch_undo_state,
#         watch_size, watch_status_compaction_progress, watch_voice_mode, watch_voice_recording, watch_attached_images
ls hermes_cli/tui/_app_overlay_watchers.py  # expect: No such file
```

---

## Tests

No new tests required — this is pure code motion. Existing tests exercise all moved methods through `HermesApp`. Run targeted test files that exercise session and overlay behaviour:

```bash
python -m pytest tests/tui/test_overlays.py tests/tui/test_sessions.py tests/tui/test_app_watchers.py -x -q --override-ini="addopts="
```

If `test_app_watchers.py` does not exist, run tests that import `HermesApp` and trigger `watch_clarify_state` / `watch_approval_state` / `action_open_sessions`.

---

## Acceptance criteria

- [ ] `action_resume_session` and `action_open_sessions` defined in `_app_sessions.py`, absent from `app.py`
- [ ] `_WatchersMixin` contains all 8 overlay watchers (merged)
- [ ] `_app_overlay_watchers.py` deleted
- [ ] `HermesApp` MRO has 10 mixins (was 11)
- [ ] `python3 -c "from hermes_cli.tui.app import HermesApp"` exits 0
- [ ] Targeted test suite passes
