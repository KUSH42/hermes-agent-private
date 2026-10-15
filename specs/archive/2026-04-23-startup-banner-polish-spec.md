# Startup Banner & TTE Polish Spec

**Date:** 2026-04-23  
**Source audit:** `2026-04-23-startup-idle-states-audit.md` Themes A + B  
**Findings addressed:** A-1, A-2, A-3, A-5, A-6, B-1, B-3, G-1 (cli.py portion)  
**Note:** A-4 (skin gradient threading) is pre-existing behavior — `tte_runner.py` already reads `get_active_skin()` and applies `banner_title`/`banner_accent`/`banner_dim` to effect gradient stops before the loop. No fix needed.  
**Status:** IMPLEMENTED

---

## Summary

Seven targeted fixes to the TTE startup animation path and the static banner handoff. All changes are confined to `cli.py` plus one call-site in `services/keys.py`. No new HermesApp reactives, no TCSS changes. The biggest risk is Phase 3 (hold-frame beat — changes the queue state model and `_set_tui_startup_banner_static` contract).

---

## Phase 1 — Pre-flight static frame (A-1)

**Problem:** `StartupBannerWidget` mounts with `Text("")`. There is a compositor pass between mount and the first `_drain_latest` callback from the TTE thread. The user sees a blank rectangle.

**Fix:** Immediately after `template = self._build_startup_banner_template(plain_hero)` (cli.py:3471), queue a pre-flight frame using the fully-rendered static banner. This gives the compositor a real frame to paint while the TTE thread warms up; TTE frames then overwrite the hero region on their first tick.

```python
# cli.py: _play_tte_in_output_panel, after template = ... (line 3471)

# Pre-flight: paint static banner before TTE starts so widget is never blank.
# Use _render_startup_banner_text (not _splice_startup_banner_frame) because
# it applies skin coloring; plain_hero is uncolored ANSI-free text.
_preflight = self._render_startup_banner_text(print_hero=True)
_queue_frame(_preflight)
# template may be None if placeholder marker wasn't found — that's fine;
# the preflight still ran and TTE will fall back to plain Text.from_ansi frames.
```

**Tests:**
- `T-SBP-01` — `_play_tte_in_output_panel` calls `_queue_frame` at least once even if `iter_frames` yields nothing (pre-flight fires unconditionally).
- `T-SBP-02` — With a 0-frame effect iterator, widget receives a non-empty `Text` from `_render_startup_banner_text`.

---

## Phase 2 — Wall-clock cap (A-5)

**Problem:** `MAX_FRAMES = 3000` allows ~100 s on a 30 fps effect. No wall-clock cap.

**Fix — two separate insertion points:**

**Insertion 1:** Alongside the existing `MAX_FRAMES = 3000` at cli.py:3466, add `MAX_WALL_S`:
```python
# cli.py:3466 — add immediately after the existing MAX_FRAMES line:
MAX_WALL_S = 6.0
```

**Insertion 2:** After the pre-flight `_queue_frame(_preflight)` call (new code from Phase 1), initialize the timer:
```python
# cli.py — after _queue_frame(_preflight):
_tte_start = time.monotonic()   # time imported at module level (cli.py:23)
```

```python
# cli.py:3506 — replace:
if i >= MAX_FRAMES:
    break

# with:
if i >= MAX_FRAMES or (time.monotonic() - _tte_start) >= MAX_WALL_S:
    break
```

**Tests:**
- `T-SBP-03` — Mock `iter_frames` to yield 10000 frames. Patch `time.monotonic` via `monkeypatch.setattr("cli.time.monotonic", ...)` to return a value 7.0 s past the start on every call after the first. Assert loop exits well before frame 10000.
- `T-SBP-04` — `MAX_FRAMES` guard still works: mock `time.monotonic` to return a constant (no wall-time advance); assert loop exits at frame ≥ MAX_FRAMES.

---

## Phase 3 — Hold-frame beat after TTE (B-1)

**Problem:** After `_play_startup_text_effect` returns `True`, `show_banner_with_startup_effect` calls `_set_tui_startup_banner_static` immediately. The final TTE frame and the static frame are dispatched via separate `call_from_thread` paths and can arrive out of order or with no perceptible pause between the last animated frame and the static one.

**Fix:** Route the static banner through the same `_queue_frame` coalescing path already used by TTE frames, with a 250 ms sleep after the loop to hold the final animated frame. `_set_tui_startup_banner_static` becomes the fallback-only path (called when TTE was not played).

**In `_play_tte_in_output_panel`**, after the `try/except` block (cli.py:3517), before `return rendered_any`:

```python
if rendered_any:
    # Hold final TTE frame for 250 ms, then queue the static banner through
    # the same coalescing path — guarantees static arrives after last TTE frame.
    time.sleep(0.25)   # time is module-level; do not re-import as _t
    static_banner = self._render_startup_banner_text(print_hero=True)
    _queue_frame(static_banner)
```

**In `_set_tui_startup_banner_static`** — keep the existing body intact (it still calls `call_from_thread(_apply)`). Add a docstring note:

```python
def _set_tui_startup_banner_static(self) -> None:
    """Render the static startup banner into StartupBannerWidget.

    Called ONLY when TTE was not played (disabled, compact terminal, no hero).
    When TTE was played, the static frame is enqueued inside
    _play_tte_in_output_panel via _queue_frame instead.
    """
    # ... existing body unchanged ...
```

**In `show_banner_with_startup_effect`** — remove the `_set_tui_startup_banner_static` call after TTE; only call it in the `not played` branch:

```python
if tui:
    self._ensure_tui_startup_message()
    played = self._play_startup_text_effect(tui=True)
    if not played:
        # played=False covers: (a) TTE disabled in config, (b) compact terminal,
        # (c) no plain_hero — all need static banner painted via this path.
        self._set_tui_startup_banner_static()
    self._postamble_pending = True  # Phase 7
    return
```

**Ordering guarantee:** `_drain_latest` runs entirely on the event loop thread and loops: reads `latest_frame`, sets it to `None`, calls `widget.set_frame(frame)`, then repeats until `latest_frame` is `None`. All `widget.set_frame` calls are therefore serialized on the event loop thread — no TTE frame and the static frame can interleave.

When the daemon calls `_queue_frame(static_banner)` after `time.sleep(0.25)`:
- The daemon writes `latest_frame = static_banner` under `state_lock`.
- If `update_in_flight` is `True` at that instant, no new `call_from_thread` fires; the currently-running `_drain_latest` will read the static frame on its next loop iteration.
- If `update_in_flight` is `False`, `_queue_frame` sets it to `True` and dispatches a new `_drain_latest`.

In either case the static banner reaches `widget.set_frame()` after all prior TTE frames. The 250 ms sleep is not required for ordering — it provides the visible hold between the final animated frame and the static frame.

`time.sleep(0.25)` in the daemon thread is fine — the event loop is unaffected. `call_from_thread` uses `call_soon_threadsafe` and returns immediately.

**Tests:**
- `T-SBP-05` — When `iter_frames` yields ≥ 1 frame, `_play_tte_in_output_panel` calls `_render_startup_banner_text` and `_queue_frame` after the loop.
- `T-SBP-06` — When `iter_frames` yields nothing (`rendered_any = False`), `_render_startup_banner_text` is NOT called inside `_play_tte_in_output_panel`. `show_banner_with_startup_effect` calls `_set_tui_startup_banner_static` instead.
- `T-SBP-07` — `_set_tui_startup_banner_static` is not called when `played = True`.

---

## Phase 4 — Reduced-motion TTE skip (G-1 cli.py)

**Problem:** `tui.reduced_motion: true` config and `HERMES_REDUCED_MOTION` env var suppress in-turn animations (handled in Spec 2), but the startup TTE still plays regardless.

**Fix:** Add two early-return checks at the top of `_get_startup_text_effect_config` (cli.py:3262), before the existing `config` assignment at L3264. The checks use `config` which is already loaded on the instance — no fresh YAML parse needed.

```python
def _get_startup_text_effect_config(self) -> tuple[str, dict[str, object]] | None:
    # Reduced motion: skip TTE on both TUI and non-TUI paths.
    # config is getattr(self, "config", CLI_CONFIG) — already loaded; no I/O.
    _cfg = getattr(self, "config", {}) or {}
    if _cfg.get("tui", {}).get("reduced_motion"):
        return None
    if os.environ.get("HERMES_REDUCED_MOTION"):
        return None

    # Existing code continues unchanged from here:
    config = getattr(self, "config", CLI_CONFIG)
    display_cfg = (config.get("display") or {}) if isinstance(config, dict) else {}
    # ...
```

`_cfg` is a shallow alias for the already-loaded config dict — no file I/O. The `os.environ` check needs no guard — env var access cannot raise.

**Tests:**
- `T-SBP-08` — `tui.reduced_motion: true` in config causes `_get_startup_text_effect_config` to return `None`.
- `T-SBP-09` — `HERMES_REDUCED_MOTION=1` env var causes the same early return.
- `T-SBP-10` — When `getattr(self, "config", {})` returns `None` (i.e., `self.config = None`), the `or {}` fallback prevents `AttributeError`; function continues to the env var check and the existing effect config path.
- `T-SBP-11` — Neither flag set: function returns a valid `(effect_name, params)` tuple as before.

---

## Phase 5 — Padding color smear fix (B-3)

**Problem:** In `_splice_startup_banner_frame` (cli.py:3415), when a TTE frame line is shorter than `hero_width`, the padding `" " * delta` spaces are appended with no style argument. Rich carries the style of the preceding span into unstyled appends — producing a color smear on the right edge of the hero on certain TTE effects (`print`, `wipe`).

**Fix:** Append with explicit `style=""`. Rich 15 produces a zero-span segment for empty-style appends, causing the terminal ANSI renderer to emit no SGR codes for those characters — effectively breaking the style carry from the preceding segment.

```python
# cli.py — in _splice_startup_banner_frame, locate the padding append:
# (exact line varies; search for: hero_line.append(" " * delta) or similar)

# Replace:
hero_line.append(" " * delta)
# with:
hero_line.append(" " * delta, style="")
```

**Tests:**
- `T-SBP-12` — A TTE frame line 5 chars shorter than `hero_width` produces a spliced `Text` whose final 5 characters have empty style (verified via `t._spans` — the last span either covers them with `Style()` or they are in the unstyled tail).
- `T-SBP-13` — A full-width TTE frame line produces no extra padding (delta == 0; the append is never called).

---

## Phase 6 — Pane-aware banner width (A-3)

**Problem:** `_render_startup_banner_text` computes `capture_width` from `shutil.get_terminal_size().columns` or `app.size.width`. In R2 three-pane layout the OutputPanel is narrower — the banner renders at app width then gets clipped.

**Fix:** Cache the OutputPanel width on the app object during `OutputPanel.on_mount` (event-loop context, safe). Read it from `_render_startup_banner_text` via a plain attribute read (GIL-safe on CPython for integer reads, and the value is written once before any daemon threads start).

In `hermes_cli/tui/widgets/output_panel.py` (or wherever `OutputPanel` is defined), **create a new `on_mount` method** (OutputPanel currently has none):

```python
def on_mount(self) -> None:
    # Cache width for the startup banner daemon thread.
    # Written once from the event loop; read as a Python int from the daemon thread
    # (GIL-safe on CPython for integer attribute reads).
    try:
        self.app._startup_output_panel_width = self.size.width
    except Exception:
        pass
```

**Startup race note:** `OutputPanel.on_mount` fires during the first compositor layout pass. The banner daemon thread is started from `show_banner_with_startup_effect`, which runs concurrently. On typical hardware `on_mount` fires before the daemon reads `_startup_output_panel_width`, but this is not guaranteed. If the daemon reads first it gets `0` (or `AttributeError` caught by `getattr(..., 0)`) and falls back to app/terminal width — acceptable behavior.

In `_render_startup_banner_text` (cli.py:3327, after the `app_width` computation at ~L3354):

```python
# Prefer OutputPanel width when available (set by OutputPanel.on_mount before
# daemon thread starts — safe to read from daemon thread on CPython).
panel_w = getattr(app, "_startup_output_panel_width", 0)
if panel_w > 0:
    capture_width = panel_w
```

**Affected files:** `cli.py` + `hermes_cli/tui/widgets/output_panel.py` (one attr set in `on_mount`).

**Tests:**
- `T-SBP-14` — When `app._startup_output_panel_width = 60`, `_render_startup_banner_text` uses 60 as capture width.
- `T-SBP-15` — When `app._startup_output_panel_width = 0` (attribute absent or zero), falls back to app/terminal width.

---

## Phase 7 — Postamble deferred (A-6)

**Problem:** `_show_banner_postamble()` prints context warnings into `MessagePanel` immediately during startup, causing a 3–5 row layout shift as the banner finishes painting.

**Fix:** Defer postamble to after first user submission.

**In `show_banner_with_startup_effect`** (Phase 3 already removes the call and sets `_postamble_pending = True`).

**In `hermes_cli/tui/services/keys.py`**, `dispatch_input_submitted` — add a one-shot guard before the existing submit logic. The method reads `event.value` and has a bash-passthrough early return — the postamble guard must go before those, so it fires on the first submit regardless of whether the user typed `!cmd` or a normal message:

```python
def dispatch_input_submitted(self, event: Any) -> None:  # existing signature uses Any
    # One-shot: flush any deferred startup postamble before first real turn.
    try:
        cli = self.app.cli
        if getattr(cli, "_postamble_pending", False):
            cli._postamble_pending = False
            cli._show_banner_postamble()
    except Exception:
        pass
    # ... existing dispatch logic (text = event.value, bash-passthrough, etc.) ...
```

`_postamble_pending` is owned by `HermesCLI` (set in `cli.py`). Access via `self.app.cli` from `keys.py` — same pattern as other cli method calls in that service.

**Tests:**
- `T-SBP-16` — `show_banner_with_startup_effect(tui=True)` does not call `_show_banner_postamble`. Sets `cli._postamble_pending = True`.
- `T-SBP-17` — `dispatch_input_submitted` calls `cli._show_banner_postamble()` once and resets `_postamble_pending = False`.
- `T-SBP-18` — On second `dispatch_input_submitted`, `_show_banner_postamble` is NOT called again.

---

## Phase 8 — Clarifying comment (A-2)

After Phase 3's rewrite, `show_banner_with_startup_effect` has the `if not played:` branch with the inline comment already added (see Phase 3 code block). No separate edit needed.

---

## Test file

`tests/tui/test_startup_banner_polish.py` — 18 tests (T-SBP-01 through T-SBP-18).

**Fixture pattern — critical: patch `_hermes_app` module global:**

`cli.py` lives at the **repository root** — import as `import cli` (not `hermes_cli.cli`). All monkeypatch paths use `"cli.*"`.

```python
import pytest
from unittest.mock import MagicMock, patch

@pytest.fixture
def mock_app():
    app = MagicMock()
    app.size.width = 120
    app._startup_output_panel_width = 0
    return app

@pytest.fixture
def cli_instance(mock_app):
    import cli as cli_module          # root-level cli.py — NOT hermes_cli.cli
    cli = MagicMock()
    # Bind real methods under test
    cli._play_tte_in_output_panel = cli_module.HermesCLI._play_tte_in_output_panel.__get__(cli)
    cli._get_startup_text_effect_config = cli_module.HermesCLI._get_startup_text_effect_config.__get__(cli)
    cli._render_startup_banner_text = MagicMock(return_value=MagicMock())
    # Template dict must use the keys _splice_startup_banner_frame actually reads:
    cli._build_startup_banner_template = MagicMock(return_value={
        "lines": [], "hero_row": 0, "hero_col": 0, "hero_width": 10, "hero_height": 5
    })
    cli._splice_startup_banner_frame = MagicMock(return_value=MagicMock())
    # CRITICAL: stub call_from_thread to invoke the callback synchronously in tests.
    # Without this, _queue_frame dispatches to a non-running event loop and hangs.
    mock_app.call_from_thread = MagicMock(side_effect=lambda fn: fn())
    # CRITICAL: patch the module-level _hermes_app global so _play_tte_in_output_panel
    # doesn't immediately return False.
    with patch.object(cli_module, "_hermes_app", mock_app):
        yield cli
```

For T-SBP-03 (wall-clock cap): patch `time.monotonic` at the `cli` module level:

```python
def test_wall_clock_cap(cli_instance, monkeypatch):
    calls = [0]
    def fake_monotonic():
        calls[0] += 1
        # First call (_tte_start): return 0. All subsequent: return 7.0 (past cap).
        return 0.0 if calls[0] == 1 else 7.0
    monkeypatch.setattr("cli.time.monotonic", fake_monotonic)

    frame_count = [0]
    def many_frames(name, text, params):
        for _ in range(10000):
            frame_count[0] += 1
            yield "frame"
    with patch("cli.iter_frames", many_frames):
        cli_instance._play_tte_in_output_panel("matrix", "hero", {})
    assert frame_count[0] < 10000
```

---

## Affected files

| File | Changes |
|------|---------|
| `cli.py` | Phase 1: pre-flight frame; Phase 2: wall-clock cap; Phase 3: hold-frame sleep + static via queue + docstring; Phase 4: reduced-motion early exit; Phase 5: padding style=""; Phase 6: read `_startup_output_panel_width`; Phase 7: `_postamble_pending = True` in `show_banner_with_startup_effect` |
| `hermes_cli/tui/widgets/output_panel.py` | Phase 6: `on_mount` sets `app._startup_output_panel_width` |
| `hermes_cli/tui/services/keys.py` | Phase 7: `dispatch_input_submitted` one-shot postamble flush |
| `tests/tui/test_startup_banner_polish.py` | New — 18 tests |

No TCSS changes. No new CSS vars. No new HermesApp reactives.
