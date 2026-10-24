# Browse Minimap — Lifecycle & State Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-03
**Branch base:** `feat/textual-migration`
**Addresses:** MMP-M4, MMP-M5, MMP-M6, MMP-M7, MMP-M8
**Test file:** `tests/tui/test_browse_minimap_lifecycle.py` (new)
**Estimated tests:** ~14

---

## Summary

`BrowseService` (`hermes_cli/tui/services/browse.py`) and `HermesApp` (`hermes_cli/tui/app.py`) hold duplicated `_browse_anchors` / `_browse_cursor` state with implicit aliasing, race on rapid `\` toggles, and use two divergent mount paths (`call_later` vs `await`). When markers are disabled the toggle binding silently consumes the keypress with no user feedback. This spec collapses state ownership to a single source on `BrowseService`, serializes the toggle on the `_browse_minimap` flag, unifies mount paths through one `_mount_minimap` coroutine helper, and surfaces a flash hint when blocked. The `\` chip in a browse help overlay is DEFERRED (no such overlay currently exists — see MMP-M8).

Out of scope: render-loop correctness (SPEC-MMP-RENDER), dock semantics / viewport rect (SPEC-MMP-VIEWPORT).

---

## MMP-M4 — Single source of truth for browse state

### Problem

`BrowseService.__init__` (`browse.py:30-31`) creates `self._browse_anchors` and `self._browse_cursor`. `HermesApp.__init__` (`app.py:507-508`) creates the same names on the app. `rebuild_browse_anchors` writes both (`browse.py:221-239`); `jump_anchor` reads the app copy via `getattr` then writes both (`browse.py:262`, `browse.py:289-290`); `BrowseMinimap.render_line` reads only `app._browse_anchors`. Anyone setting `app._browse_anchors = []` directly (e.g. `app.py:2298` during reset) does **not** update the service's copy — the next `jump_anchor` clamp can read stale length.

### Fix

Make `BrowseService` the owner. Expose `app._browse_anchors` / `app._browse_cursor` as `@property` shims that read/write through to the service.

```python
# hermes_cli/tui/app.py — class-scope property definitions (not inside __init__)

@property
def _browse_anchors(self) -> "list[BrowseAnchor]":
    return self._svc_browse._browse_anchors

@_browse_anchors.setter
def _browse_anchors(self, value: "list[BrowseAnchor]") -> None:
    self._svc_browse._browse_anchors = list(value)

@property
def _browse_cursor(self) -> int:
    return self._svc_browse._browse_cursor

@_browse_cursor.setter
def _browse_cursor(self, value: int) -> None:
    self._svc_browse._browse_cursor = int(value)
```

**Order constraint (actual):** In `HermesApp.__init__`, the bare assignments `self._browse_anchors = []` and `self._browse_cursor = 0` are at lines 507/508; `self._svc_browse = BrowseService(self)` is created at line ~640 — **after** the bare assignments. The property shims are defined at class scope (not in `__init__`), so once installed they intercept all instance assignments including the ones at 507/508. **Delete** lines 507/508 and 2298/2299 — `BrowseService.__init__` (lines 30-31) already initializes the state to `[]` / `0`, so there is no need for the app to re-initialize them.

**Pre-init audit (required before implementation):** Grep `HermesApp.__init__` between lines 256 and 637 (i.e., before `_svc_browse` is created at ~640) for any reads or writes to `_browse_anchors` or `_browse_cursor`. If any exist, either (a) move `self._svc_browse = BrowseService(self)` to before those accesses, or (b) defer those reads/writes until after line 640. The audit must confirm no access occurs in that window before the property shims can be safely installed.

In `BrowseService.rebuild_browse_anchors` and `jump_anchor`, drop the dual-write pattern — assign once to `self._browse_anchors` / `self._browse_cursor`.

### Behavior table

| Mutation site                          | Before                            | After                          |
|----------------------------------------|-----------------------------------|--------------------------------|
| `BrowseService.rebuild_browse_anchors` | writes service + `app._browse_*`  | writes service only            |
| `BrowseService.jump_anchor`            | reads `app._browse_cursor` + writes both | reads + writes service only |
| `HermesApp` reset path (`app.py:2298`) | `app._browse_anchors = []` only   | property setter forwards       |
| `BrowseMinimap.render_line`            | reads `app._browse_anchors`       | unchanged (proxied)            |

### Tests

- `test_anchors_property_proxies_to_service` — set `app._browse_anchors = [a1]`; assert `app._svc_browse._browse_anchors == [a1]`.
- `test_cursor_property_proxies_to_service` — same for cursor.
- `test_app_reset_clears_service_state` — call the reset path that previously did `app._browse_anchors = []`; assert service state cleared.
- `test_render_reads_through_property` — minimap mounted, set `service._browse_anchors = [...]`; `render_line` sees the new list (via the `app._browse_anchors` property proxy).

---

## MMP-M5 — Serialize toggle on flag, prevent double-mount

### Problem

`action_toggle_minimap` (`browse.py:74-91`) gates on a DOM query for `BrowseMinimap`. Rapid `\` presses can land before the first `await output.mount(...)` resolves: query raises `NoMatches`, second mount is enqueued; on the third press `query_one` finds two `BrowseMinimap` instances and raises `TooManyMatches` (which is caught by the bare `Exception` handler and silently drops the toggle).

### Fix

Gate on the existing `app._browse_minimap` boolean flag synchronously *before* the await. The flag flips before the await completes, so the second toggle observes the in-flight state. On the mount path, delegate to `_mount_minimap()` (defined in MMP-M6 — implement M6 first).

```python
async def action_toggle_minimap(self) -> None:
    app = self.app
    from hermes_cli.tui.browse_minimap import BrowseMinimap as _BM
    if not app.browse_mode:
        return  # defensive gate for programmatic calls; binding only fires in browse mode
    if not app._browse_markers_enabled:
        app._flash_hint("Anchor markers disabled — toggle in /config", 2.0)
        return
    if app._browse_minimap:
        # In-flight or mounted: unmount path
        app._browse_minimap = False
        try:
            existing = app.query_one(_BM)
        except NoMatches:
            return  # mount never completed; flag now consistent
        await existing.remove()
        return
    # Mount path — delegate to unified helper (MMP-M6)
    await self._mount_minimap()
```

### Tests

- `test_toggle_double_press_no_double_mount` — call `action_toggle_minimap()` twice without intervening `pilot.pause()`; final state is unmounted; only one `BrowseMinimap` ever existed concurrently.
- `test_toggle_mount_failure_reverts_flag` — patch `output.mount` to raise; flag returns to `False`.
- `test_toggle_unmount_when_query_fails` — flag is `True` but no widget in DOM; toggle clears flag without raising.

---

## MMP-M6 — Unified mount path

### Problem

Two mount sites:
- `mount_minimap_default` (`browse.py:63-73`) is a **sync** method that calls `app.call_later(output.mount, _BM())` (schedules the mount asynchronously) and synchronously sets `app._browse_minimap = True` before the mount completes — so the flag is wrong if the mount fails.
- `action_toggle_minimap` (`browse.py:88`) does `await output.mount(_BM())` and sets the flag only in the success path.

Two semantics, two failure modes.

### Fix

Single helper coroutine. Delete `mount_minimap_default` entirely.

```python
async def _mount_minimap(self) -> bool:
    """Mount BrowseMinimap inside OutputPanel. Returns True on success."""
    from hermes_cli.tui.widgets import OutputPanel
    from hermes_cli.tui.browse_minimap import BrowseMinimap as _BM
    app = self.app
    try:
        output = app.query_one(OutputPanel)
        await output.mount(_BM())
        app._browse_minimap = True
        return True
    except Exception:
        _log.warning("_mount_minimap: failed", exc_info=True)
        app._browse_minimap = False
        return False
```

`action_toggle_minimap` calls `await self._mount_minimap()` on the mount path (see MMP-M5 code block).

`on_browse_mode` replaces `app.call_after_refresh(self.mount_minimap_default)` with `app.call_after_refresh(self._mount_minimap)`. Textual 8.x `call_after_refresh` accepts a coroutine callable and awaits it after the next DOM refresh — this preserves the original refresh-gate timing that ensures `OutputPanel` is laid out before the mount attempt. Do not change to `call_later` (which fires before the next refresh and may race the layout).

**Deletion:** Remove the `mount_minimap_default` method from `BrowseService` (`browse.py:63-73`) entirely. It has no callers after this change.

**Silent mount failure:** If `_mount_minimap` fails, the flag is reset to `False`, the warning is logged with full traceback, and the user can retry by pressing `\` again. No user-facing hint is emitted on mount failure because the failure mode (OutputPanel not in DOM) is transient and a retry succeeds. This is acceptable.

### Tests

- `test_default_mount_uses_unified_path` — `_browse_minimap_default=True`, enter browse mode, `pilot.pause(0.2)`; flag is `True` and exactly one `BrowseMinimap` mounted.
- `test_default_mount_failure_resets_flag` — patch `output.mount` to raise; flag stays `False`.
- `test_mount_minimap_default_symbol_removed` — `getattr(BrowseService, "mount_minimap_default", None) is None`.

---

## MMP-M7 — User feedback when toggle is blocked

### Problem

`keys.py:517-520` always swallows `\` with `event.prevent_default()`, even when `_browse_markers_enabled=False` causes `action_toggle_minimap` to short-circuit. User sees nothing — silent no-op, easy to mistake for a broken keybinding.

### Fix

In `action_toggle_minimap`, flash a hint when blocked by disabled markers. The guard in MMP-M5 already has the correct structure; the flash is already included there. For clarity, the full blocked-path logic reads:

```python
if not app.browse_mode:
    return  # programmatic call outside browse mode — no hint
if not app._browse_markers_enabled:
    app._flash_hint("Anchor markers disabled — toggle in /config", 2.0)
    return
```

These two checks are the first two statements in `action_toggle_minimap` (before the `_browse_minimap` flag check). The `not browse_mode` check is defensive — in practice the `\` binding only fires inside browse mode (gated in `keys.py`). It guards against programmatic invocations to prevent a false hint.

### Tests

- `test_blocked_toggle_flashes_hint` — `_browse_markers_enabled=False`, browse mode on; call toggle; assert `_flash_hint` called with `"Anchor markers disabled — toggle in /config"`.
- `test_blocked_toggle_does_not_mount` — same setup; no `BrowseMinimap` mounted.
- `test_unblocked_toggle_no_hint` — markers enabled; toggle does **not** flash a hint.

---

## MMP-M8 — Discoverable `\` binding in browse help (DEFERRED)

### Current state

No browse-mode-specific help overlay exists. `ToolPanelHelpOverlay` (`hermes_cli/tui/overlays/_legacy.py`) covers tool-panel keybindings only — it does not surface `j`/`k`, `m`/`M`, `T`, or `\` browse keys. The `\` binding is discoverable only via the `"  \\ map"` suffix appended to the browse hint bar text (`browse.py:~401`).

### Deferred action

A follow-up spec **BHO** (Browse Help Overlay) should:
1. Define a browse-mode-specific help overlay listing `j`/`k`, `m`/`M`, `T`, and `\` bindings.
2. Add `\` — "Toggle anchor minimap" adjacent to `T` ("auxiliary panel toggle").

This work is out of scope for the current spec.

### Tests

- `test_browse_help_overlay_exists_or_documented` — xfail-tagged; tracks the gap until BHO spec is implemented.

---

## Implementation order

1. **MMP-M4** first — single source of truth removes most race surfaces; run pre-init audit before writing code.
2. **MMP-M6** — unified mount path; refactor before adding toggle gating in M5.
3. **MMP-M5** — toggle serialization; depends on M6's `_mount_minimap` helper existing.
4. **MMP-M7** — flash hint; already embedded in M5 code block; confirm test coverage.
5. **MMP-M8** — xfail test only; no implementation.

---

## Test file layout

```python
# tests/tui/test_browse_minimap_lifecycle.py  (new)

class TestStateOwnership:        # MMP-M4 — 4 tests
class TestToggleSerialization:   # MMP-M5 — 3 tests
class TestUnifiedMountPath:      # MMP-M6 — 3 tests
class TestBlockedToggleHint:     # MMP-M7 — 3 tests
class TestHelpOverlay:           # MMP-M8 — 1 test (xfail)
# Total: 14 tests
```
