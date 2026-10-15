# Widgets — 2026-05-16 HIGH remediation spec

**Status:** IMPLEMENTED
**Date:** 2026-05-16
**Branch base:** `feat/textual-migration`
**Addresses:** `audit_2026-05-16_widgets.md` H-1, H-2 (HIGH); L-1, L-2, L-4 (LOW; folded in because they touch the same files)
**Test file:** `tests/tui/test_widgets_high_2026_05_16.py`
**Estimated tests:** 17

---

## Summary

Two concrete state-tracking leaks in the widget layer plus three low-severity
adjacencies on the same files. H-1 makes `app._active_media_count` monotonically
grow whenever a `MediaWidget` is unmounted while still playing (pane swap, turn
eviction, chip removal, app shutdown) because only the natural `_on_end` path
decrements; eventually the `max_concurrent` gate permanently rejects new playback.
H-2 lets `AttachmentBar`'s outgoing tracking dicts (`_chips_by_key`,
`_chip_order`, `_paths`) drift from the DOM because `remove_image` and
`ImageBar.update_images` mutate widgets but skip the dicts, so `_dedupe_key`
silently treats re-added paths as duplicates. L-1/L-2/L-4 are small follow-ups
on the same modules (engine teardown placeholder, swap-failure recovery,
NoMatches log) and ship together to avoid revisiting the files.

Out of scope: M-1..M-6 (separate spec), other audit issues.

---

## H-1 — `MediaWidget.on_unmount` must decrement `_active_media_count` when playing

### Problem

`hermes_cli/tui/widgets/media.py:226-281`. `_start_playback` increments
`app._active_media_count` at line 242-245; `_on_end` decrements at line 262-268.
`on_unmount` (line 276-280) stops the poller and the controller but does **not**
decrement the counter. Any forced teardown while `state == "playing"` leaks one
slot:

```python
def on_unmount(self) -> None:
    if self._poller:
        self._poller.stop()
    if self._ctrl:
        self._ctrl.stop()
```

Leak paths (all reach `on_unmount` with `state == "playing"`):

- Pane swap (`pane_manager.swap`) detaches the OutputPanel subtree.
- Turn eviction (`OutputPanel.evict_old_turns`) removes the owning message panel.
- App shutdown (`App.exit`) unmounts the whole DOM.
- User removes the URL chip / clears the attachment bar mid-play.

After enough leaked widgets `_start_playback`'s gate at line 230
(`>= max_concurrent`) latches closed.

### Fix

In `on_unmount`, before the existing stop calls, decrement the counter exactly
once when the widget was actively counted. Mirror the `_on_end` form so the two
sites stay textually identical:

```python
# il-super-chain-1-exempt: pre-existing leaf widget; parent has no on_mount/on_unmount to chain
def on_unmount(self) -> None:
    if self.state == "playing":
        app = self.app
        if hasattr(app, "_dec_active_media"):
            app._dec_active_media()
        else:
            app._active_media_count = max(0, getattr(app, "_active_media_count", 0) - 1)  # type: ignore[attr-defined]
        self.state = "stopped"
    if self._poller:
        self._poller.stop()
    if self._ctrl:
        self._ctrl.stop()
```

Also update `_on_end` to guard against double-decrement when an event-loop
callback fires after `on_unmount` has already decremented:

```python
def _on_end(self) -> None:
    if self.state != "playing":
        return
    self.state = "stopped"
    app = self.app
    if hasattr(app, "_dec_active_media"):
        app._dec_active_media()
    else:
        app._active_media_count = max(0, getattr(app, "_active_media_count", 0) - 1)  # type: ignore[attr-defined]
    self.post_message(self.PlaybackEnded())
```

The two-site pattern: `on_unmount` sets `state = "stopped"` before stopping
the poller. If `_on_end` was already posted to the Textual event queue
before `_poller.stop()` ran, it will fire after `on_unmount` completes.
The early-return guard in `_on_end` (`if self.state != "playing": return`)
ensures that scenario cannot double-decrement the counter.

### Behavior table

| Trigger | `state` at unmount | Counter delta | `_ctrl.stop()` called |
|---|---|---|---|
| Natural end → `_on_end` then GC | `stopped` (set by `_on_end`) | already −1 in `_on_end`; `on_unmount` skips (state check) | yes (idempotent) |
| Pane swap mid-play | `playing` | −1 in `on_unmount` | yes |
| Turn eviction mid-play | `playing` | −1 in `on_unmount` | yes |
| App shutdown mid-play | `playing` | −1 in `on_unmount` | yes |
| Unmount before `_start_playback` ran | `idle` | 0 | no (`_ctrl is None`) |
| Unmount in `error` state | `error` | 0 (never incremented) | yes if `_ctrl` exists |
| `on_unmount` mid-play then `_on_end` fires from event queue | `stopped` after `on_unmount` | −1 in `on_unmount`; `_on_end` returns early | N/A (poller already stopped) |

### Tests (6)

- `test_unmount_during_play_decrements_counter` — call `_start_playback` on a
  stub widget with a fake `_ctrl` and poller, assert `app._active_media_count == 1`,
  then call `on_unmount`, assert counter back to 0 and `_ctrl.stop()` was called.
- `test_unmount_after_natural_end_does_not_double_decrement` — drive `_on_end`
  first (counter → 0), then call `on_unmount`, assert counter is still 0
  (not −1, since `state` is `"stopped"` and the unmount branch is skipped).
- `test_unmount_pane_swap_simulates_forced_eviction` — set `state = "playing"`
  with a fake controller, simulate pane-swap by calling `on_unmount` without
  `_on_end` ever firing; assert counter decremented and `max_concurrent` gate
  reopens (a fresh `_start_playback` on a second widget succeeds).
- `test_unmount_idle_widget_no_counter_change` — widget where `_start_playback`
  never ran (`_ctrl is None`, `state == "idle"`); on_unmount must not touch
  the counter (assert counter unchanged from baseline).
- `test_unmount_shutdown_multiple_widgets_counter_floors_at_zero` — three
  playing widgets, increment counter to 3, then unmount all three in sequence;
  assert counter is 0 (never negative; `max(0, …)` fallback exercised by
  pre-seeding `app._active_media_count` to 2 in one variant to confirm the
  floor).
- `test_on_end_after_unmount_does_not_double_decrement` — simulate the
  event-queue race: call `on_unmount` (counter: 1→0, state→stopped), then
  call `_on_end` directly (simulating a late event-loop callback); assert
  counter stays at 0 (not −1) and `post_message` is NOT called.

---

## H-2 — `AttachmentBar` outgoing tracking dicts must stay in lockstep with the DOM

### Problem

`hermes_cli/tui/widgets/inline_media.py:573-609` and
`hermes_cli/tui/widgets/image_bar.py:126-149`. `AttachmentBar.add_image`
populates `self._chips_by_key`, `self._chip_order`, and `self._paths` for both
inbound and outgoing directions. The outgoing mutation paths skip them:

- `remove_image` (line 600-609) deletes the DOM chip but never pops
  `_chips_by_key[key]`, `_chip_order`, or `_paths`.
- `ImageBar.update_images` (line 126-149) — the primary outgoing entry point
  per its own class comment — mounts `AttachmentChip` directly and never
  touches the three dicts at all.

Result: outgoing `_chips_by_key` only grows (or is wiped by `clear()`). The
dedupe check at `inline_media.py:578` (`if key in self._chips_by_key: return`)
silently treats a re-added path as a duplicate after a remove. `_chip_order`
and `_paths` carry the same drift.

We pick **option (a)** from the audit: maintain the dicts in lockstep. Option
(b) (gate dict mutations on `inbound` and remove the `outgoing` branch from
`add_image`) is rejected because callers in tests and `watchers.py:234` still
call `add_image`/`remove_image` directly for outgoing in some paths, and the
dedupe behaviour is wanted there too.

```python
# inline_media.py:600
def remove_image(self, path: "Path") -> None:
    """Remove an outgoing chip by path."""
    if self._direction == "inbound":
        raise ValueError("remove_image is not supported for inbound direction")
    from hermes_cli.tui.widgets.status_bar import AttachmentChip
    for chip in list(self.query(AttachmentChip)):
        if chip._path == path:
            chip.remove()
            break
    self._recompute_visibility()
```

```python
# image_bar.py:126
def update_images(self, images: list) -> None:
    """Diff-mount AttachmentChips for each path; remove stale chips."""
    current = {chip._path: chip for chip in self.query(AttachmentChip)}
    desired = list(images)
    desired_set = set(desired)
    for path, chip in current.items():
        if path not in desired_set:
            chip.remove()
    for i, path in enumerate(desired):
        ...
```

### Fix

**`inline_media.py:600` — `remove_image`:**

```python
def remove_image(self, path: "Path") -> None:
    if self._direction == "inbound":
        raise ValueError("remove_image is not supported for inbound direction")
    from hermes_cli.tui.widgets.status_bar import AttachmentChip
    key = self._dedupe_key(str(path))
    for chip in list(self.query(AttachmentChip)):
        if chip._path == path:
            chip.remove()
            break
    # H-2: keep dicts in lockstep with the DOM. Pop unconditionally — a missing
    # key here is benign (already gone) and must not raise.
    self._chips_by_key.pop(key, None)
    if key in self._chip_order:
        self._chip_order.remove(key)
    str_path = str(path)
    if str_path in self._paths:
        self._paths.remove(str_path)
    self._recompute_visibility()
```

**`image_bar.py:126` — `update_images`** (rewrite to reconcile dicts; preserves
existing diff-mount semantics):

```python
def update_images(self, images: list) -> None:
    """Diff-mount AttachmentChips and keep tracking dicts in sync."""
    current = {chip._path: chip for chip in self.query(AttachmentChip)}
    desired = list(images)
    desired_set = set(desired)

    # Remove stale chips and drop their dict entries.
    for path, chip in current.items():
        if path not in desired_set:
            chip.remove()
            key = self._dedupe_key(str(path))
            self._chips_by_key.pop(key, None)
            if key in self._chip_order:
                self._chip_order.remove(key)
            sp = str(path)
            if sp in self._paths:
                self._paths.remove(sp)

    # Add / reorder.
    for i, path in enumerate(desired):
        if path in current:
            current[path]._index = i
            continue
        live = self.query(AttachmentChip)
        anchor = live[i] if i < len(live) else None
        chip = AttachmentChip(path=path, index=i)
        if anchor:
            self.mount(chip, before=anchor)
        else:
            self.mount(chip)
        key = self._dedupe_key(str(path))
        self._chips_by_key[key] = chip
        if key not in self._chip_order:
            self._chip_order.append(key)
        sp = str(path)
        if sp not in self._paths:
            self._paths.append(sp)

    self._recompute_visibility()
    self.recompute_visibility()
```

**`inline_media.py:573` — `add_image`** is already correct (it writes the
dicts on the outgoing branch). No change.

Invariant after this spec, asserted in tests:
`len(self._chips_by_key) == len(self._chip_order) == len(self._paths) == len(self.query(AttachmentChip))` for outgoing bars after every public mutation.

### Behavior table

| Operation | DOM chip count | `_chips_by_key` | `_chip_order` | `_paths` | Re-add same path dedupes |
|---|---|---|---|---|---|
| Before spec: `add → remove → add` | 1 | grew to 1, never popped | grew, never popped | grew, never popped | yes (incorrectly) |
| After spec: `add → remove → add` | 1 | 0 after remove, 1 after re-add | same | same | no — re-add mounts |
| `update_images([a,b]) → update_images([b,c])` (before) | 2 | stale `{a,b}` (a never popped) | stale | stale | a treated as dup |
| `update_images([a,b]) → update_images([b,c])` (after) | 2 (b,c) | `{b,c}` | `[b,c]` | `[b,c]` | a may re-add |
| `add(p); add(p)` (dup, both before & after) | 1 | 1 | 1 | 1 | yes (correct) |
| Inbound `remove_image` call | raises | unchanged | unchanged | unchanged | n/a |

### Tests (7)

- `test_outgoing_add_remove_add_re_mounts` — outgoing `AttachmentBar`, call
  `add_image("a.png")`, assert one chip + dicts have one entry; `remove_image(Path("a.png"))`,
  assert zero chips + dicts empty; `add_image("a.png")` again, assert one chip
  + dicts have one entry (not silently deduped).
- `test_outgoing_duplicate_add_is_no_op` — two `add_image("a.png")` calls;
  assert exactly one chip and `len(_chips_by_key) == 1` (dedupe still works).
- `test_outgoing_remove_unknown_path_does_not_raise` — `remove_image(Path("ghost.png"))`
  on empty bar: no exception; dicts remain empty.
- `test_outgoing_invariant_dicts_match_dom_after_each_op` — sequence
  add/add/remove/add; after each step assert
  `len(_chips_by_key) == len(_chip_order) == len(_paths) == len(query(AttachmentChip))`.
- `test_update_images_replaces_and_syncs_dicts` — seed with
  `update_images([Path("a"), Path("b")])`; assert dicts contain both keys;
  call `update_images([Path("b"), Path("c")])`; assert dicts contain only `b`
  and `c`; assert `a`'s key is no longer in `_chips_by_key`.
- `test_update_images_then_add_image_dedupes_correctly` — `update_images([Path("a")])`
  populates dicts; then `add_image("a")` is a no-op (one chip remains); then
  `add_image("b")` mounts a second chip.
- `test_inbound_remove_image_raises` — inbound bar: `remove_image(Path("x"))`
  raises `ValueError` (regression guard on the existing contract).

---

## L-1 — `MessagePanel._reasoning_engine` teardown hook

### Problem

`hermes_cli/tui/widgets/message_panel.py:87-96` (`ReasoningPanel` class,
despite the module name). `on_mount` constructs a `ReasoningFlowEngine`
with a back-reference to the panel. There is no `on_unmount` symmetry. Today the engine has no timers, so GC is safe; future
engine state would leak silently with no surfaced contract.

### Fix

Add a defensive teardown hook so the engine has a single known release point.
This is a no-op today and exists purely as a contract surface.

```python
# message_panel.py — add after on_mount
def on_unmount(self) -> None:
    engine = self._reasoning_engine
    if engine is not None:
        teardown = getattr(engine, "teardown", None)
        if callable(teardown):
            try:
                teardown()
            except Exception:
                _log.debug("ReasoningFlowEngine.teardown failed", exc_info=True)
        self._reasoning_engine = None
```

`ReasoningFlowEngine` does **not** need a `teardown()` method added in this
spec — the `getattr` guard is forward-compatible. If/when the engine acquires
timers, adding the method will route through this hook automatically.

### Tests (1)

- `test_message_panel_unmount_clears_reasoning_engine` — set
  `panel._reasoning_engine` to a `Mock(spec=["teardown"])`; call `on_unmount`;
  assert `teardown` was called once and `panel._reasoning_engine is None`.
  Second variant: assign a `Mock()` with no `teardown` attribute; assert
  `on_unmount` does not raise and the attribute is cleared.

---

## L-2 — `ThinkingWidget.swap_engine` must not freeze the surface on init failure

### Problem

`hermes_cli/tui/widgets/thinking.py:243-248`. `swap_engine` calls
`_init_engine`, which on exception (line 225-227) sets `self._engine = None`.
`tick_anim` then early-returns and `_frame_lines` holds the previous engine's
last frame indefinitely; the surface visibly freezes.

### Fix

On `_init_engine` failure, fall back to the default engine. If the default
itself fails, clear `_frame_lines` so the surface goes blank instead of
freezing on the prior frame.

```python
def _init_engine(self) -> None:
    from hermes_cli.tui.drawbraille_overlay import _ENGINES
    cls = _ENGINES.get(self._engine_key)
    if cls is None:
        logger.debug("ThinkingWidget: engine %r not in _ENGINES", self._engine_key)
        cls = _ENGINES.get("dna")
    if cls is None:
        logger.warning("ThinkingWidget: dna engine not found; clearing surface")
        self._engine = None
        self._frame_lines = []
        return
    try:
        self._engine = cls()
        if hasattr(self._engine, "on_mount"):
            class _Shim:
                def __init__(self, widget: Widget) -> None:
                    self.app = widget.app
            self._engine.on_mount(_Shim(self))
    except Exception:
        logger.warning("ThinkingWidget: engine init failed for %r, falling back to dna", self._engine_key, exc_info=True)
        fallback = _ENGINES.get("dna")
        if fallback is not None and fallback is not cls:
            try:
                self._engine = fallback()
            except Exception:
                logger.exception("ThinkingWidget: fallback engine 'dna' also failed")
                self._engine = None
                self._frame_lines = []
        else:
            self._engine = None
            self._frame_lines = []
```

### Tests (2)

- `test_swap_engine_failure_falls_back_to_dna` — monkeypatch `_ENGINES` so
  `_ENGINES["broken"]` raises on instantiation; call
  `widget.swap_engine("broken")`; assert `widget._engine` is a `dna` instance
  (not `None`).
- `test_swap_engine_double_failure_clears_frame_lines` — monkeypatch both
  the target key and `_ENGINES["dna"]` to raise; seed `_frame_lines = ["stale"]`;
  call `swap_engine("broken")`; assert `_engine is None` and
  `_frame_lines == []` (no zombie frame).

---

## L-4 — `_mount_inline_media_widget` NoMatches swallow must log

### Problem

`hermes_cli/tui/app.py:1636`. The `except NoMatches` block swallows the error
with a bare `pass` and no log output. An `il-ex-1-exempt` comment is already
present, so the gate is satisfied; what's missing is a debug trace.
When ThinkingWidget hasn't composed yet, media widgets silently fail to mount
with no diagnostic.

### Fix

Replace the bare `pass` with a debug log so regression triage has a trail.
This is a tactical fix; M-3 (use `output._live_anchor()`) is a separate spec
that supersedes the swallow entirely.

```python
except NoMatches:  # il-ex-1-exempt: best-effort DOM query; ThinkingWidget may not be mounted yet
    _log.debug("_mount_inline_media_widget: ThinkingWidget anchor not yet mounted; skipping mount of %s", kind)
```

### Tests (1)

- `test_mount_inline_media_widget_logs_when_anchor_missing` — call
  `app._mount_inline_media_widget("image", "file://x.png")` against an app
  stub whose `OutputPanel` has no ThinkingWidget; assert a debug record was
  emitted containing `"anchor not yet mounted"` and no exception escaped.

---

## Files Changed

| File | Change |
|---|---|
| `hermes_cli/tui/widgets/media.py` | H-1: add decrement + state reset to `on_unmount`; add early-return state guard to `_on_end` |
| `hermes_cli/tui/widgets/inline_media.py` | H-2: pop dicts in `remove_image`; `add_image` unchanged |
| `hermes_cli/tui/widgets/image_bar.py` | H-2: rewrite `update_images` to sync tracking dicts |
| `hermes_cli/tui/widgets/message_panel.py` | L-1: add `on_unmount` teardown hook |
| `hermes_cli/tui/widgets/thinking.py` | L-2: add fallback + frame-clear to `_init_engine` |
| `hermes_cli/tui/app.py` | L-4: add debug log to `_mount_inline_media_widget` `NoMatches` branch |
| `tests/tui/test_widgets_high_2026_05_16.py` | New test file (17 tests) |

---

## Implementation order

1. **H-1** first — isolated to `media.py`, no cross-file dependencies; closes
   the most visible leak (the `max_concurrent` latch-up).
2. **H-2** second — touches two files (`inline_media.py`, `image_bar.py`) but
   they are tightly coupled; land together to keep the invariant assertion
   meaningful.
3. **L-1 / L-2 / L-4** in any order after the HIGHs — all small, single-file,
   no dependencies between them.

---

## Test file layout

```python
# tests/tui/test_widgets_high_2026_05_16.py

class TestH1MediaCounter: ...        # 6 tests
class TestH2AttachmentBarSync: ...   # 7 tests
class TestL1MessagePanelTeardown: ...# 1 test (two variants in one method, or split if cleaner)
class TestL2SwapEngineFallback: ...  # 2 tests
class TestL4MountMediaLog: ...       # 1 test
# Total: 17 tests
```

All tests use stub apps (`types.SimpleNamespace`-backed) and targeted mocks
for `_ctrl` / `_poller` / `_ENGINES`. No full app runs; `AttachmentBar` tests
use the existing `_FakeInput` / pilot harness only where DOM queries are
unavoidable (`query(AttachmentChip)`), in which case follow
`test_attachment_bar_unified.py`'s existing pilot pattern.
