# E2E Seed Plan — keystroke.jsonl → Pilot replay

**Status:** DRAFT
**Date:** 2026-04-28
**Scope:** Plan only. No implementation in this pass.

## Source

`~/.hermes/keystroke.jsonl` written by `hermes_cli/tui/tool_panel/_keystroke_log.py`. Activation: `HERMES_KEYSTROKE_LOG=1` (or `~/.hermes/config.toml [debug] keystroke_log = true`); suppressed by `HERMES_CI=1`. Rotation at 5 MB into `keystroke.jsonl.1`.

## Schema today

Three event types share a base row built by `_base_row(event_type, block_id, phase, kind, density, focused)`:

| Field      | Type           | Source                                                     |
|------------|----------------|------------------------------------------------------------|
| `ts`       | float (3-dp s) | `time.time()`                                              |
| `event_type` | str          | `"key" \| "mouse" \| "component"`                          |
| `block_id` | str            | `vs.tool_call_id` → `gen-{vs.gen_index}` → `"unknown"`     |
| `phase`    | str            | view-state phase value (`STARTED`, `STREAMING`, `DONE`, …) |
| `kind`     | str \| null    | classifier or override kind                                |
| `density`  | str            | tier value (`compact`/`default`/`hero`/`trace`)            |
| `focused`  | bool           | `panel.has_focus`                                          |

Per-type extensions:
- `key`: `key` (allowlist-redacted to `"<other>"`)
- `mouse`: `button` (`"left/middle/right/scroll_up/scroll_down"`), `x`, `y`, `widget`
- `component`: `action` (catalogue), `widget`, `extra` (dict; e.g. `{"from": tier, "to": tier}` for density toggle)

## Live audit observation — coverage gap

The `2026-04-28` live audit pressed ~25 keys (typing in input, `/` slash, F1, ctrl+r, escape, density d/t/shift+d/f, Tab × 8) under `HERMES_KEYSTROKE_LOG=1`. No JSONL was written. Cause: every recorder hook lives on `ToolPanel`. App-level keystrokes (input typing, F1/ctrl+r overlays, escape interrupts, session toggles) bypass `ToolPanel.on_key` and are invisible to the log.

**Implication:** The current JSONL is a record of *intra-block* interactions only. A whole-flow replay needs more.

## What's missing for replay

1. **App-level key events.** Add a recorder at `KeyDispatchService.dispatch_key` (or `HermesApp.on_key`) gated by `ENABLED`. Use `block_id=""` + `phase="app"` as the sentinel so analysis tools can filter. Fields: `key`, `widget=type(focused).__name__ if focused else None`.
2. **Active overlay snapshot.** When a key fires while an overlay is visible (F1, ctrl+r, config, skill picker, interrupt), record `overlay=<class-name>` so replay can assert overlay state, not just dispatch keys blindly.
3. **Input text deltas.** A `<other>`-redacted JSONL cannot replay `"hello"` typed into the input. Either (a) record a `text_input` event with the post-paste/post-key value (plus optional redaction of secret patterns) when `_locked=False` and the key is allowlisted, or (b) record a `submit` event with the full text on Enter so the replay can synthesize the typing path with `pilot.press(*chars)`.
4. **Focus snapshot.** `focused: bool` is per-event; replay needs a focus *target* to assert against (e.g. `focus_class="HermesInput"`). Add `focus_class` field on every row.
5. **Screen content hash.** For replay assertions ("at this point the screen showed N tool blocks, K of them error"), persist a coarse hash of the tree state — class counts of mounted widgets, status_phase, mounted overlays. One row written every N events plus at every overlay open/close. Field: `state_hash: dict`.
6. **Wall-clock-aware timing.** `ts` exists but the replay tool needs to decide whether to drop or honor delays. A `pause_ms_to_next: int | null` field is friendlier than diffing `ts` post-hoc. Skip when `< 50 ms`; honor when `>= 50 ms` (animation sync, debounce surfaces).
7. **Session boundary markers.** Emit a synthesized `event_type="session"` row at app `on_mount` (with hostname, terminal size, branch, commit) and at `on_unmount`. Lets the replay tool segment recordings.

## Proposed schema additions (additive, back-compat)

```jsonc
// Base row — unchanged
{ "ts": ..., "event_type": "...", "block_id": "...", ... }

// New optional fields on every row
"focus_class": "HermesInput" | null,
"overlay": "ConfigOverlay" | null,
"pause_ms_to_next": 1234 | null,

// New event types
{ "event_type": "session", "kind": "boot" | "shutdown",
  "size": [120, 36], "branch": "feat/textual-migration", "commit": "00954d743" },

{ "event_type": "submit", "text": "hello" /* secret-redacted */,
  "via": "enter" | "ctrl+enter" },

{ "event_type": "state_hash",
  "hash": { "phase": "tool_exec", "panels": 2, "errors": 1, "overlays": [] }, },
```

## Replay tool sketch — `tools/replay_keystroke_log.py`

Single CLI consuming a JSONL file, driving Pilot. Stays under 200 lines. Skeleton:

```python
"""Replay a keystroke.jsonl recording against HermesApp under Pilot.

Usage:
    python tools/replay_keystroke_log.py PATH [--speed 2.0] [--dry-run] [--strict]
"""
from __future__ import annotations
import asyncio, json, sys, argparse, os
from pathlib import Path
from unittest.mock import MagicMock

# Replay mode disables the recorder so it doesn't self-stomp
os.environ["HERMES_CI"] = "1"

from hermes_cli.tui.app import HermesApp


async def replay(rows: list[dict], speed: float, dry_run: bool, strict: bool) -> None:
    cli = MagicMock()
    cli.config = {"display": {}, "tui": {}}
    app = HermesApp(cli=cli)
    size = next((r["size"] for r in rows if r.get("event_type") == "session"), [120, 36])
    async with app.run_test(size=tuple(size)) as pilot:
        for i, row in enumerate(rows):
            await dispatch(app, pilot, row, dry_run=dry_run, strict=strict)
            pause = row.get("pause_ms_to_next") or 0
            if pause >= 50:
                await pilot.pause(delay=(pause / 1000.0) / speed)
            else:
                await pilot.pause()


async def dispatch(app, pilot, row, *, dry_run, strict):
    et = row["event_type"]
    if dry_run:
        print(f"[dry] {et} {row.get('key') or row.get('action') or row.get('button')}")
        return
    if et == "key":
        if row["key"] == "<other>":
            return  # redacted; cannot replay precisely
        await pilot.press(row["key"])
    elif et == "mouse":
        await pilot.click(offset=(row["x"], row["y"]))
    elif et == "submit":
        # Synthesize typing: pilot.press for each char, then enter
        for ch in row["text"]:
            await pilot.press(ch)
        await pilot.press("enter")
    elif et == "component":
        # No direct replay path; assert reachability or skip
        return
    elif et == "state_hash":
        actual = compute_state_hash(app)
        if actual != row["hash"] and strict:
            raise AssertionError(f"state hash mismatch at row {row}: actual={actual}")
    # session events are markers; nothing to dispatch


def compute_state_hash(app) -> dict:
    return {
        "phase": getattr(app, "status_phase", None),
        "panels": len(list(app.query("ToolPanel"))),
        "errors": len(list(app.query("ToolPanel.tool-panel--error"))),
        "overlays": [o.__class__.__name__ for o in app.query(".--visible")],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("path", type=Path)
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--strict", action="store_true",
                    help="fail on state_hash mismatch")
    args = ap.parse_args()
    rows = [json.loads(l) for l in args.path.read_text().splitlines() if l.strip()]
    asyncio.run(replay(rows, args.speed, args.dry_run, args.strict))
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

## Limitations the plan acknowledges

- Component events (`density_toggle`, `kind_override`, `expand_toggle`) cannot be replayed cleanly — they're after-effects of key presses. The replay relies on the antecedent key event firing the same action.
- Redacted (`<other>`) keys are effectively gaps. Strict replays fail at the next state-hash check.
- Mouse coordinates are widget-relative; replay should resolve them via `pilot.click(widget, offset=(x, y))` if the recorder also captured a unique widget selector. Today only `widget=type(...).__name__` is captured, which is non-unique. Optional schema add: `widget_id` if the widget has a DOM id.
- `state_hash` mismatch on legitimately-stochastic UI (cursor blink phase, tip rotation index) is brittle. Hash should ignore animation-only state.

## Definition of "seed sufficient"

The seed JSONL is sufficient for replay when:
1. Cold-mount + a single tool turn replays end-to-end with `--strict` green on `state_hash` rows.
2. No `<other>` redaction events occur in the recording (the activated allowlist covers the user's keystrokes).
3. `pause_ms_to_next` values smaller than 50 ms can be coalesced without divergence.

Until those hold, the JSONL is a debugging aid, not a regression artifact.

## Out of scope for this plan

- The replay tool itself (sketch above is illustrative).
- The decision on whether to record full text in `submit` rows (depends on secret-handling policy — `services/feedback.py` and `_locked` flag conventions need a sweep before we decide).
- A pytest harness wrapping the replay tool. Adding the replay tool first; CI integration is next.
