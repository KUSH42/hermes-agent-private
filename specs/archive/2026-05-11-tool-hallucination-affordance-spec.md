# Tool Block — Hallucination-While-Dead Affordance Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-11
**Branch base:** `feat/textual-migration`
**Addresses:** H3 (assistant streams prose while all tools 0B)
**Test file:** `tests/tui/test_tool_hallucination_warning.py`
**Estimated tests:** 8

---

## Summary

The audit screenshots show the assistant streaming a fully formed news rundown
("Iran War", "Hantavirus on cruise ship", "Denver airport incident", …) while
**every** underlying tool call has produced zero bytes. The model is
hallucinating from prior context; the TUI's only signal is the orange `⚠ Matrix`
footer rule, which is easy to miss because the assistant's prose is dominant.

This spec adds a single, narrowly scoped warning: when the current assistant
turn has produced N+ tokens *while* there are ≥ 2 tool blocks with zero bytes
received and stalled for ≥ 5 seconds in the same turn, render a one-line caution
banner directly above the assistant's response panel:

```
⚠ tools returning no output - content below may be invented
```

The banner is permanently dismissed (no remount in the same turn) when any
stalled tool's first byte arrives via the streaming, close, or diff paths. The
turn-end handler removes it unconditionally and resets all flags. A watcher
`elif` branch provides a cleanup path if conditions resolve and a subsequent
LLM token fires the watcher — but if no more tokens arrive (LLM went silent
and all stalled tools completed), the banner persists until turn-end, which
is the correct fallback.

**Concept doc scope:** This is a new display element that does not require a new
axis value or perception-budget row. It uses only the existing per-block stall
expression (already in `_update_microcopy`) and the existing `turn_tokens_out`
reactive on `HermesApp`. This spec does **not** depend on STALL-ESC-1;
it uses the binary stall predicate that already exists in `_streaming.py:609–614`.

**Freeze status:** This spec introduces a new display element. Per CLAUDE.md
freeze rules, new display elements require explicit user approval during the
v3.6 freeze (active through 2026-05-11). This spec targets landing on
**2026-05-12**, the day the freeze lifts. Per CLAUDE.md, the freeze lifts after
2026-05-11; implementation may begin from 2026-05-12 00:00 local time without
freeze-period approval.

---

## TH-1 — Detect "talking-while-dead" condition

### Problem

There is no aggregate signal connecting "assistant token stream is active" to
"all my tool children are stuck at zero bytes". Each block knows its own
state; the model output knows its own progress; nothing correlates them.

### Fix — Part A: `is_stalled_zero_byte` property on `ToolStreamingBlock`

In `hermes_cli/tui/tool_blocks/_streaming.py`, add a read-only property that
mirrors the existing stall expression from `_update_microcopy` (`:609–614`) but
adds the `_bytes_received == 0` condition. The file already has `import time` at
line 6; use `time.monotonic()` for consistency with `:613`.

`_last_line_time` is initialized to `0.0` in `__init__` (`:167`) and set to
`time.monotonic()` in `on_mount` (`:209–210`). The `> 0.0` guard therefore
excludes pre-mount blocks:

```python
@property
def is_stalled_zero_byte(self) -> bool:
    return (
        not self._completed
        and not self._abandoned
        and not self._is_unmounted           # PERF-4: mirror guard used in _update_microcopy
        and self._bytes_received == 0
        and self._last_line_time > 0.0       # set in on_mount (:210); 0.0 before mount
        and time.monotonic() - self._last_line_time > 5.0  # 5s stall threshold (:613)
    )
```

The 5-second threshold matches the existing check at `_streaming.py:613`. No new
threshold constant is introduced.

### Fix — Part B: `is_talking_while_dead()` on `HermesApp`

In `hermes_cli/tui/app.py`, add module-level tuneable constants near the top of
the file alongside other module-level constants, and a method on `HermesApp`:

```python
# module-level, near the top of app.py alongside other tuneable constants:
_TWD_TOKEN_THRESHOLD: int = 80
_TWD_STALL_COUNT_THRESHOLD: int = 2
```

```python
# method on HermesApp (plain method, not a property):
def is_talking_while_dead(self) -> bool:
    if self.turn_tokens_out < _TWD_TOKEN_THRESHOLD:
        return False
    stalled = [
        b for b in self._active_streaming_blocks.values()
        if b.is_stalled_zero_byte  # type: ignore[attr-defined]
    ]
    return len(stalled) >= _TWD_STALL_COUNT_THRESHOLD
```

Note: `_active_streaming_blocks` is typed `dict[str, Any]` at `:491`. The
`# type: ignore[union-attr]` suppresses the pyright complaint; `is_stalled_zero_byte`
is safe at runtime because only `ToolStreamingBlock` instances are stored there.

Document in the `docs/concept.md` changelog (at the bottom of the file, under
the existing "Changelog" heading) as "perception-budget tuning, not a new clause".

- `self.turn_tokens_out` — existing `reactive[int]` on `HermesApp` (`app.py:371`), reset each turn.
- `self._active_streaming_blocks` — existing `dict[str, Any]` on `HermesApp` (`app.py:491`), populated by `services/tools.py`.

### Tests (3)

- `test_below_token_threshold_no_warning` — stub object with `turn_tokens_out=40`,
  `_active_streaming_blocks` containing 3 blocks where `is_stalled_zero_byte`
  returns True → `is_talking_while_dead()` returns False
- `test_only_one_stalled_no_warning` — `turn_tokens_out=200`, 1 stalled-zero-byte
  block → False
- `test_warning_fires_at_threshold` — `turn_tokens_out=200`, 2 stalled-zero-byte
  blocks → True

TH-1 tests use a plain stub object (not a full `App`) with a synthetic
`_active_streaming_blocks` dict and `turn_tokens_out` int. The `is_stalled_zero_byte`
property is tested separately by patching `time.monotonic`.

---

## TH-2 — Render and dismiss the warning banner

### Problem

No widget exists for turn-scoped non-modal warnings adjacent to the prose.

### Fix — Widget

Add `TurnWarningBanner` in `hermes_cli/tui/widgets/turn_warning_banner.py`
and export it from `hermes_cli/tui/widgets/__init__.py`:

```python
from textual.widgets import Static

class TurnWarningBanner(Static):
    DEFAULT_CSS = """
    TurnWarningBanner {
        height: 1;
        color: $warning;
        background: $warning 10%;
        padding: 0 1;
    }
    """
    DEFAULT_CONTENT = "⚠ tools returning no output - content below may be invented"

    def __init__(self) -> None:
        super().__init__(self.DEFAULT_CONTENT)
```

`$warning` is a Textual design-system token (part of the skin's color mapping —
`skin_loader.py:26`), not a project-specific `COMPONENT_VAR_DEFAULTS` entry.
It resolves from the app theme and does not need a hex fallback.

Import in `app.py` via the top-level `widgets` package import (same pattern as
`OutputPanel`, `MessagePanel`, etc.). No lazy in-function import needed.

### Fix — `OutputPanel.mount_turn_warning_banner`

Add a mount helper to `OutputPanel` in `output_panel.py` to encapsulate the
placement contract. This avoids `HermesApp` directly manipulating `OutputPanel`
internals:

```python
def mount_turn_warning_banner(self, banner: "TurnWarningBanner") -> bool:
    """Mount a turn-scoped warning banner directly before the current response panel.

    Returns True if mounted, False if skipped (no MessagePanel present yet or
    if the MessagePanel is evicted between query and mount).
    Caller is responsible for ensuring this is called from the event loop.
    """
    mp = self.current_message  # output_panel.py:297
    if mp is None:
        _log.debug("mount_turn_warning_banner: no current MessagePanel, skipping")
        return False
    try:
        self.mount(banner, before=mp)
    except Exception:
        _log.warning("mount_turn_warning_banner: mount failed (MessagePanel evicted?)", exc_info=True)
        return False
    return True
```

Mounting `before=current_message` inserts the banner above the current
`MessagePanel` while leaving `[LiveLineWidget, ThinkingWidget]` at the end,
preserving the suffix invariant.

### Fix — Lifecycle in `HermesApp`

Add to `HermesApp.__init__`:

```python
self._turn_warning_banner: TurnWarningBanner | None = None
self._banner_dismissed_this_turn: bool = False
```

**Five callsites own banner lifecycle:**

**1. Show and mid-turn cleanup** — add `watch_turn_tokens_out` watcher to
`HermesApp`. The watcher shows on condition met, and provides a cleanup path
for when conditions resolve before turn-end:

```python
def watch_turn_tokens_out(self, value: int) -> None:
    try:
        if (
            not self._banner_dismissed_this_turn
            and self._turn_warning_banner is None
            and self.is_talking_while_dead()
        ):
            self._show_turn_warning_banner()
        elif (
            self._turn_warning_banner is not None
            and not self.is_talking_while_dead()
        ):
            # Conditions resolved mid-turn. Does not set _banner_dismissed_this_turn
            # so the banner can re-appear if stall count rises to ≥2 again. Note: this
            # branch only fires when a subsequent LLM token triggers the watcher;
            # if no more tokens arrive, turn-end handler cleans up instead.
            self._dismiss_turn_warning_banner(byte_arrival=False)
    except Exception:
        _log.exception("watch_turn_tokens_out: banner check failed")
```

`_show_turn_warning_banner()` — event-loop only; wraps `query_one` with
`NoMatches` guard following the established project pattern. `_turn_warning_banner`
is set only when the banner is confirmed mounted (return-value guard prevents
storing an unmounted widget reference). The watcher's outer `except Exception`
is the error boundary — do **not** add an inner try/except inside this method:

```python
def _show_turn_warning_banner(self) -> None:
    try:
        op = self.query_one(OutputPanel)
    except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
        return
    banner = TurnWarningBanner()
    if op.mount_turn_warning_banner(banner):
        self._turn_warning_banner = banner
```

**2. Immediate dismiss on byte arrival (streaming path)** — in
`hermes_cli/tui/services/tools.py`, at the `append_streaming_line` callsite
(`:526`, event-loop only), check the zero-to-nonzero transition:

```python
prev_bytes = block._bytes_received
block.append_line(line)  # increments _bytes_received internally
if prev_bytes == 0 and block._bytes_received > 0:
    self.app._dismiss_turn_warning_banner(byte_arrival=True)
```

**3. Immediate dismiss on byte arrival (close path)** — `close_streaming_tool_block`
pops the block from `_active_streaming_blocks` before the result_lines loop (`:540`),
then loops `block.append_line(_line)` at `:544–546`. By this point the block is no
longer in `_active_streaming_blocks`, so `is_talking_while_dead()` will already
see a reduced stall count and the watcher's `elif` branch may have already fired.
The explicit dismiss here is defense-in-depth for the case where no subsequent
LLM token triggers the watcher.

Capture `_bytes_received` before the loop and check after — all lines must be
appended; do not `break` mid-loop. Preserve the existing `if result_lines:` guard
(`:544`):

```python
prev_bytes = block._bytes_received
if result_lines:
    for _line in result_lines:
        block.append_line(_line)
if prev_bytes == 0 and block._bytes_received > 0:
    self.app._dismiss_turn_warning_banner(byte_arrival=True)
```

**4. Immediate dismiss on byte arrival (diff path)** — `close_streaming_tool_block_with_diff`
at `:599` calls `block.inject_diff(diff_lines, header_stats)` which internally
loops `append_line`. Apply the before/after pattern around the whole call:

```python
prev_bytes = block._bytes_received
block.inject_diff(diff_lines, header_stats)
if prev_bytes == 0 and block._bytes_received > 0:
    self.app._dismiss_turn_warning_banner(byte_arrival=True)
```

`_dismiss_turn_warning_banner` on `HermesApp` (event-loop only — DOM mutation):

```python
def _dismiss_turn_warning_banner(self, *, byte_arrival: bool = False) -> None:
    if byte_arrival:
        self._banner_dismissed_this_turn = True  # permanent debounce for this turn
    if self._turn_warning_banner is not None:
        self._turn_warning_banner.remove()
        self._turn_warning_banner = None
```

**5. Dismiss on turn end** — register a new lifecycle handler alongside the
existing `on_turn_end_any` handlers (`app.py:1509–1515`):

```python
h.register(
    "on_turn_end_any",
    self._lc_dismiss_turn_warning_banner,
    owner=self,
    priority=100,
    name="dismiss_turn_warning_banner",
)
```

The handler (matches the `**_: object` convention of all `on_turn_end_any`
handlers, e.g. `_lc_clear_spinner_label`, `_lc_clear_active_file`):

```python
def _lc_dismiss_turn_warning_banner(self, **_: object) -> None:
    self._banner_dismissed_this_turn = False   # reset for next turn
    self._dismiss_turn_warning_banner(byte_arrival=False)
```

Priority=100 matches the other cleanup handlers. `_dismiss_turn_warning_banner`
is idempotent (`if self._turn_warning_banner is not None` guard); if the
watcher's `elif` branch already removed it, the handler is a no-op.

No changes are needed to `_lc_reset_turn_state` (registered on `on_turn_start`);
the turn-end handler is the single reset point for banner state, consistent with
how other turn-scoped widget references are managed.

### Behavior table

| Event                                              | Banner state        | `_dismissed` flag  |
|----------------------------------------------------|---------------------|--------------------|
| Turn starts                                        | hidden              | False              |
| Tokens cross 80 while 2+ stalled ≥5s/0B           | shown               | False              |
| Any stalled tool gets first byte (stream path)     | hidden immediately  | True               |
| Any stalled tool gets bytes on close path          | hidden immediately  | True               |
| Any stalled tool gets bytes via diff path          | hidden immediately  | True               |
| Token watcher fires after byte dismiss             | stays hidden        | True (blocks)      |
| One stalled tool completes (0B), count drops <2†  | hidden on next tok  | False (can re-show)|
| LLM goes silent after conditions resolve†          | shown until turn end| False              |
| Turn ends while banner visible                     | hidden + removed    | reset to False     |
| Turn ends after watcher already removed banner     | no-op (idempotent)  | reset to False     |
| New turn starts                                    | hidden              | False              |

† These two rows describe the same scenario from different vantage points. "Hidden on next tok"
applies only if a subsequent LLM token fires the watcher. If the LLM goes silent after conditions
resolve, the banner persists until the turn-end handler fires — this is correct behavior.

If stall count drops below 2 (watcher `elif` removes banner) and then rises to ≥2 again in the
same turn, but no further LLM tokens arrive, the banner stays hidden until turn-end. Acceptable —
the turn-end handler is the guaranteed cleanup path.

### Tests (5)

Test fixture for TH-2 DOM tests: a minimal `App` subclass that mounts
`OutputPanel` (with one `MessagePanel` pre-mounted) and includes the
`_show_turn_warning_banner`, `_dismiss_turn_warning_banner`, and
`mount_turn_warning_banner` methods under test. Full `HermesApp` is not
needed for DOM-order or lifecycle tests; avoid it to prevent service
initialization overhead.

- `test_banner_mounts_before_message_panel` — DOM order: after
  `_show_turn_warning_banner()`, `TurnWarningBanner` immediately precedes
  `MessagePanel` in `OutputPanel.children`; `LiveLineWidget` and `ThinkingWidget`
  still follow (suffix invariant preserved)
- `test_banner_hides_on_byte_arrival_stream_path` — directly call
  `_dismiss_turn_warning_banner(byte_arrival=True)` on the minimal App stub
  (no `ToolRenderingService` wiring required) → assert banner removed from DOM,
  `_banner_dismissed_this_turn` is True
- `test_banner_hides_on_turn_end` — `_lc_dismiss_turn_warning_banner` removes
  banner and resets `_banner_dismissed_this_turn` to False; double-dismiss is
  idempotent (clean completion and user interrupt both fire `on_turn_end_any`)
- `test_banner_does_not_remount_after_byte_dismiss` — after `byte_arrival=True`
  dismiss, `watch_turn_tokens_out` fires again with conditions still met;
  `_banner_dismissed_this_turn` blocks remount
- `test_banner_not_shown_when_stall_resolves_at_token_threshold_crossing` —
  stalled block receives its first byte in the same event cycle as `turn_tokens_out`
  crossing 80; `is_stalled_zero_byte` returns False for that block, count falls
  below threshold → `is_talking_while_dead()` → False → banner never shown

---

## Implementation order

1. **TH-1 Part A** — `is_stalled_zero_byte` on `ToolStreamingBlock` (`_streaming.py`).
2. **TH-1 Part B** — module-level constants + `is_talking_while_dead()` on `HermesApp` (`app.py`).
3. **TH-2** — `TurnWarningBanner` widget + `__init__.py` export +
   `OutputPanel.mount_turn_warning_banner` + five lifecycle callsites
   (watcher show/cleanup, stream byte-arrival, close byte-arrival, diff byte-arrival,
   turn-end handler).

No dependency on STALL-ESC-1 or STALL-CO-1. May land independently on
2026-05-12 after the freeze lifts.

---

## Test file layout

```python
# tests/tui/test_tool_hallucination_warning.py

class TestTalkingWhileDeadDetection: ...   # 3 tests (TH-1)
class TestTurnWarningBannerLifecycle: ...  # 5 tests (TH-2)
# Total: 8 tests
```

TH-1 tests use a plain stub object (not `App`). TH-2 tests use a minimal `App`
subclass with `OutputPanel` + `MessagePanel`; no full `HermesApp` initialization
required.
