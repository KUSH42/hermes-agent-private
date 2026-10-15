# Startup — TTE Pipeline Correctness Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-01
**Branch base:** `feat/textual-migration`
**Addresses:** STT-H1, STT-H2, STT-H3, STT-M2, STT-M3, STT-L1, STT-L5
**Test file:** `tests/tui/test_startup_tte_pipeline.py`
**Estimated tests:** 26

---

## Summary

Tightens correctness of the inline startup logo animation: removes the visible
layout jump between pre-flight and first TTE frame, fixes the daemon-thread
race that reads `OutputPanel` width before it is set, eliminates redundant
`build_welcome_banner` invocations on every cold start, hardens the splice
template against placeholder collisions and wide-character heroes, lets the
producer loop bail when the app tears down, and adds a user-visible skip
binding. Touches `cli.py` startup banner methods and `StartupBannerWidget`
mount signaling. No public API changes.

---

## STT-H1 — Pre-flight banner must use the splice template

### Problem

`HermesCLI._play_tte_in_output_panel` (cli.py:4655) paints the pre-flight via
`self._render_startup_banner_text(print_hero=True)` — i.e. with the **real
styled caduceus** in the left column. Subsequent TTE frames are queued through
`_splice_startup_banner_frame(template, frame)` where `template` was built with
a `█` placeholder block (cli.py:4615). The two render paths differ in:

- the bytes occupying the hero rectangle (caduceus markup vs the placeholder
  block), causing span-count mismatches in the surrounding Rich Text,
- left-column width calculation (styled caduceus may occupy a different cell
  count than the placeholder block), shifting the right-column border by ≥1
  row.

Result: a one- to two-row vertical jolt and a colour pop on the first frame,
visible on every cold start that has TTE enabled.

**Existing comment context:** cli.py:4653-4654 carries the comment `"Use
_render_startup_banner_text (not _splice_startup_banner_frame) because it
applies skin coloring; plain_hero is uncolored ANSI-free text."` This comment
was correct at the time it was written but is now obsolete: the template
itself is rendered via `_render_startup_banner_text(hero_text=placeholder_text)`
(line 4505), so ALL skin coloring is already baked into `template["lines"]`.
Splicing `plain_hero` into the template therefore produces a fully-colored
outer banner with only the hero slot containing uncolored text — which is
correct, because the TTE engine also writes the hero in uncolored ANSI frames.
The comment must be replaced with the new explanation when this fix lands.

```python
# cli.py:4652-4656
_preflight = self._render_startup_banner_text(print_hero=True)
_queue_frame(_preflight)
```

### Fix

Render the pre-flight through the same splice path the animation uses, so the
static-to-animated handoff is byte-identical outside the hero rectangle. Same
fix for the post-TTE static frame at cli.py:4689.

```python
# cli.py: replace pre-flight + post-static
if template is not None:
    _preflight = self._splice_startup_banner_frame(template, plain_hero)
else:
    _preflight = self._render_startup_banner_text(print_hero=True)
_queue_frame(_preflight)
...
if rendered_any:
    time.sleep(0.25)
    if template is not None:
        static_banner = self._splice_startup_banner_frame(template, plain_hero)
    else:
        static_banner = self._render_startup_banner_text(print_hero=True)
    _queue_frame(static_banner)
```

`_set_tui_startup_banner_static` (cli.py:4715) must also prefer the splice
path when a template is available so the no-TTE fallback aligns with the
animated path used by `/anim` reruns. Pass the cached template via a new
`HermesCLI._startup_banner_template: dict | None` attribute, populated once
inside `_play_tte_in_output_panel` and `_set_tui_startup_banner_static`.

### Behavior table

| Path                           | Pre-fix             | Post-fix                    |
|--------------------------------|---------------------|-----------------------------|
| TTE enabled, normal start      | unspliced caduceus  | splice(template, plain_hero) |
| TTE enabled, template build OK | jump on frame 0     | no jump                     |
| TTE disabled (static fallback) | unspliced caduceus  | splice when template cached |
| Template build returns None    | unspliced caduceus  | `_startup_banner_static` if cached (H3), else unspliced caduceus |
| Post-TTE final static          | unspliced caduceus  | splice(template, plain_hero)       |

### Tests (5)

- `test_preflight_uses_splice_when_template_built` — monkeypatch
  `_splice_startup_banner_frame` to a sentinel-returning stub and
  `_render_startup_banner_text` to raise; pre-flight call still succeeds and
  the queued Text equals the sentinel.
- `test_preflight_falls_back_when_template_none` — force
  `_build_startup_banner_template` to return None; pre-flight still falls
  back to `_render_startup_banner_text`.
- `test_post_tte_static_uses_splice` — same harness for post-loop static.
- `test_preflight_and_first_frame_have_identical_outer_rows` — build template
  with stub plain_hero, splice plain_hero (pre-flight), splice frame 0 of
  iter_frames; assert all rows OUTSIDE `hero_row..hero_row+hero_height` are
  identical bytes.
- `test_set_tui_startup_banner_static_uses_cached_template` —
  `_set_tui_startup_banner_static` consumes `self._startup_banner_template`
  when set.

---

## STT-H2 — `OutputPanel` width race in producer thread

### Problem

`_render_startup_banner_text` (cli.py:4464) reads
`app._startup_output_panel_width` to size the captured banner. The attribute
is assigned in `OutputPanel.on_mount`. The producer waits on
`STARTUP_BANNER_READY`, which is set by `StartupBannerWidget.on_mount`
(widgets/__init__.py:818). In Textual, child `on_mount` can fire before
parent `on_mount`, so the producer can observe `_startup_output_panel_width
== 0` and fall back to terminal width. When the OutputPanel is narrower than
the terminal (split panes, future docked layouts), the captured banner
overflows the panel and is clipped.

```python
# widgets/__init__.py:817
class StartupBannerWidget(Static):
    def on_mount(self) -> None:
        STARTUP_BANNER_READY.set()
```

### Fix

Add a second `threading.Event` set from `OutputPanel.on_mount` after width
assignment, and wait on it from `_play_tte_in_output_panel` before calling
`_build_startup_banner_template`.

```python
# widgets/__init__.py — add module-level (near STARTUP_BANNER_READY)
OUTPUT_PANEL_WIDTH_READY = _threading.Event()

# OutputPanel.on_mount (existing, line ~418) — append AFTER existing width assignment
# self.app._startup_output_panel_width is already set at line 424
OUTPUT_PANEL_WIDTH_READY.set()

# OutputPanel.on_unmount (existing, line ~1012)
OUTPUT_PANEL_WIDTH_READY.clear()
```

```python
# cli.py:_play_tte_in_output_panel — after STARTUP_BANNER_READY.wait
from hermes_cli.tui.widgets import OUTPUT_PANEL_WIDTH_READY
if not OUTPUT_PANEL_WIDTH_READY.wait(timeout=2.0):
    logger.warning("TTE: OutputPanel width not ready within 2s; using terminal width")
```

`_render_startup_banner_text` keeps the `panel_w > 0` guard so the
fallback-to-terminal-width path remains correct when the second wait times
out.

### Behavior table

| State                                  | width source            |
|----------------------------------------|-------------------------|
| Both events set within 2s              | OutputPanel width       |
| `STARTUP_BANNER_READY` set, width not  | terminal width (logged) |
| Neither event                          | producer skips animation (existing 2s gate) |

### Tests (4)

- `test_output_panel_sets_width_event_on_mount` — mounted Pilot run; assert
  `OUTPUT_PANEL_WIDTH_READY.is_set()` after `on_mount` completes and that
  `_startup_output_panel_width > 0`.
- `test_width_event_cleared_on_unmount` — unmount the panel; event clears.
- `test_producer_waits_for_width_event_before_template_build` — fake widget
  that sets `STARTUP_BANNER_READY` immediately but delays the width event
  500ms; assert `_build_startup_banner_template` is not called until after
  the width event fires.
- `test_producer_proceeds_after_width_timeout_with_warning` — width event
  never set; after 2s, producer continues with terminal-width fallback and
  logs a `WARNING`-level message containing `"OutputPanel width"`. (Matches
  `logger.warning(...)` in the fix — not `debug`.)

---

## STT-H3 — Cache the rendered banner; avoid 3× full re-render

### Problem

`_render_startup_banner_text` (cli.py:4435) calls `build_welcome_banner`
which scans tool definitions, runs `get_mcp_status` (IPC), enumerates skill
files, and runs the git update check. On a cold TUI start with TTE enabled,
this happens three times: once for the splice template, once for pre-flight,
once for the post-TTE static frame. Cost is dominated by `get_mcp_status`
and skill enumeration — measured in hundreds of milliseconds per call. The
producer thread blocks on the template build before the first frame can
animate.

### Fix

Render the banner body **once** per startup. Keep two cached artefacts:

1. `self._startup_banner_template` — the dict from
   `_build_startup_banner_template` (rows + hero rectangle).
2. `self._startup_banner_static` — the `Text` produced by
   `_render_startup_banner_text(print_hero=True)` for the no-template
   fallback path only.

`_play_tte_in_output_panel` and `_set_tui_startup_banner_static` consume the
cached values. Cache lifetime is one app instance; clear on app teardown via
`_hermes_app` reset.

```python
# cli.py — MODULE SCOPE (before or after HermesCLI class definition)
_TEMPLATE_FAILED = object()   # sentinel: build was tried and returned None
```

```python
# cli.py:HermesCLI.__init__ — instance attributes only
self._startup_banner_template: dict | object | None = None  # None=untried, dict=ok, _TEMPLATE_FAILED=failed
self._startup_banner_static: "Text | None" = None
```

```python
# cli.py:HermesCLI — class method (indented under class, NOT inside __init__)
def _ensure_startup_banner_artefacts(self, plain_hero: str) -> None:
    """Build and cache banner artefacts.  Each expensive operation runs exactly once.

    _startup_banner_template states:
        None              — not yet attempted
        _TEMPLATE_FAILED  — attempted, returned None (no retry)
        dict              — successful build
    """
    if self._startup_banner_template is None:
        result = self._build_startup_banner_template(plain_hero)
        self._startup_banner_template = result if result is not None else _TEMPLATE_FAILED
    if self._startup_banner_static is None and self._startup_banner_template is _TEMPLATE_FAILED:
        self._startup_banner_static = self._render_startup_banner_text(print_hero=True)
```

Consumers that need the dict must guard `isinstance(self._startup_banner_template, dict)`.
`_build_startup_banner_template` already calls
`_render_startup_banner_text(hero_text=placeholder_text)` once. The cached
`template["lines"]` is reused for every splice, so MCP/skills scans now run
exactly once.

### Behavior table

| Phase                       | Banner builds before | Banner builds after |
|-----------------------------|----------------------|---------------------|
| Template construction       | 1                    | 1                   |
| Pre-flight                  | 1                    | 0 (uses cached splice) |
| Post-TTE static             | 1                    | 0 (uses cached splice) |
| `_set_tui_startup_banner_static` (no TTE) | 1        | 1 (cached on first call) |
| Total per cold start (TTE)  | **3**                | **1**               |

### Tests (4)

- `test_template_built_once_per_session` — patch
  `_build_startup_banner_template` with a counting wrapper; run TTE flow
  end-to-end; assert call count == 1.
- `test_render_banner_called_once_per_session` — patch
  `_render_startup_banner_text`; assert call count == 1 in TTE path.
- `test_static_fallback_caches_render` — call
  `_set_tui_startup_banner_static` twice; second call reuses cached Text.
- `test_cached_template_invalidated_on_skin_change` — **implementation note:**
  `HermesCLI` has no direct skin-change event listener. The cache reset is
  wired via the existing `/anim` re-run path: `show_banner_with_startup_effect`
  clears `_startup_banner_template` and `_startup_banner_static` to `None`
  at entry so each `/anim` invocation rebuilds with the current skin. Test:
  set `cli._startup_banner_template = {"fake": True}`, call
  `show_banner_with_startup_effect()` with mocked `_play_tte_in_output_panel`;
  assert `_startup_banner_template is None` before the inner call fires.

---

## STT-M2 — Splice placeholder must use a guaranteed-unique marker

### Problem

`_build_startup_banner_template` (cli.py:4500) uses `█` (full block) as
the placeholder character. The hero rectangle is located by
`line.plain.find(placeholder_lines[0])`. If a user's skin `banner_hero`
contains `█` characters (common in ASCII art), the search matches the user
content row instead of the placeholder row → splice rectangle is wrong →
banner is corrupted.

### Fix

Use a Private Use Area codepoint (``, U+E000) that cannot appear
in user content. Strip the marker from any user-supplied hero before
template construction (defensive — even if a user crafts a skin with PUA
content, strip it).

```python
# cli.py:_build_startup_banner_template
PLACEHOLDER_MARKER = ""  # U+E000 Private Use Area — invisible in many editors
...
sanitized_hero = plain_hero.replace(PLACEHOLDER_MARKER, "?")
hero_lines = sanitized_hero.splitlines() or [sanitized_hero]
hero_width = max((len(line) for line in hero_lines), default=1)
placeholder_lines = [PLACEHOLDER_MARKER * hero_width for _ in hero_lines]
```

### Tests (3)

- `test_placeholder_marker_not_in_typical_hero` — assert
  `PLACEHOLDER_MARKER not in HERMES_CADUCEUS` and not in any bundled skin's
  `banner_hero`.
- `test_template_locates_correct_row_when_hero_contains_full_block` — build
  template with a synthetic hero whose first row is `"████████"`; assert
  `template["hero_row"]` matches the placeholder row, not the user row.
- `test_template_strips_pua_marker_from_user_hero` — synthetic hero
  containing ``; template construction succeeds and the marker is
  replaced with `"?"` in the output rows.

---

## STT-M3 — `_splice_startup_banner_frame` must clip by terminal cells

### Problem

`_splice_startup_banner_frame` (cli.py:4549) does `hero_line[:hero_width]`.
Rich `Text.__getitem__` slices by character index, not by terminal cell
width. When a user-skin hero contains CJK or other wide characters, slicing
can keep N characters that occupy 2N cells, overflowing the right side of
the hero column and clipping right-column banner content.

### Fix

Use a cell-aware slicer. Rich exposes `rich.cells.cell_len` and
`rich.cells.set_cell_size`. Replace the char-slice with a function that
trims the hero line to `hero_width` **cells**, padding with spaces to the
exact cell count.

```python
from rich.cells import cell_len, set_cell_size

def _fit_hero_line(hero_line: Text, target_cells: int) -> Text:
    plain = hero_line.plain
    if cell_len(plain) == target_cells:
        return hero_line
    if cell_len(plain) > target_cells:
        # Find the longest prefix that fits in target_cells
        out = hero_line.copy()
        out.truncate(target_cells, overflow="crop")
        # truncate measures by cells in Rich 15.x (project pin: rich>=15.0.0,<16)
        return out
    delta = target_cells - cell_len(plain)
    out = hero_line.copy()
    out.append(" " * delta, style="")
    return out
```

`Text.truncate` with `overflow="crop"` is cell-aware. The project pins
`rich>=15.0.0,<16` (pyproject.toml), which confirms this behaviour — no
fallback loop needed. Add a single helper at module scope.

### Tests (3)

- `test_fit_hero_line_pads_when_shorter` — input `"abc"`, target 6 cells →
  output `"abc   "`.
- `test_fit_hero_line_crops_wide_chars_to_cell_budget` — input `"中国"`
  (4 cells), target 3 cells → output `"中 "` (2 cells + space) or `"中"`
  (Rich crop behaviour, asserted explicitly in test).
- `test_splice_frame_does_not_overflow_hero_width_in_cells` — build template
  with `hero_width=10`; pass a frame line whose plain text is `"中" * 10`
  (20 cells); spliced row's `cell_len` from `hero_col` to
  `hero_col+hero_width` is exactly 10.

---

## STT-L1 — Producer must yield when app tears down

### Problem

The producer loop in `_play_tte_in_output_panel` (cli.py:4661-4681) iterates
up to `MAX_FRAMES=3000` or `MAX_WALL_S=30s` regardless of whether the
Textual app is still running. On Ctrl+C / fast teardown, the producer keeps
generating frames and queuing them; the only kill path is an exception
inside `_drain_latest` which already runs on the (closing) event loop.
Bounded waste, but visible as a stuck process for up to 30s when the app is
killed early in a long effect (matrix, decrypt).

### Fix

Poll `getattr(app, "is_running", True)` once per iteration and break.

```python
for i, frame in enumerate(iter_frames(...)):
    if not getattr(app, "is_running", True):
        break
    if i >= MAX_FRAMES or (time.monotonic() - _tte_start) >= MAX_WALL_S:
        break
    ...
```

### Tests (3)

- `test_producer_breaks_when_app_not_running` — fake app with
  `is_running=False`; producer enters the loop, yields one frame, breaks
  before any further iteration.
- `test_producer_continues_while_running` — fake app with
  `is_running=True`; producer iterates to its frame budget.
- `test_producer_handles_missing_is_running_attribute` — fake app without
  the attribute; producer treats it as running (default True) and does not
  raise.

---

## STT-L5 — Esc / `s` skips the startup animation

### Problem

Long effects (matrix ≈ 21s, decrypt ≈ 15s) have no user-visible skip path.
Users start typing during animation; their input is buffered but the visual
appearance is "frozen splash screen" until TTE ends.

### Fix

Add a `threading.Event` (`STARTUP_TTE_SKIP`) consulted by the producer.
Bind two keys on `StartupBannerWidget`:

- `escape` — sets the skip event.
- `s` — alias.

Producer checks `STARTUP_TTE_SKIP.is_set()` per iteration; on skip it queues
the cached final static frame and returns immediately. Bindings remove
themselves after first use (no lingering `s` binding after startup).

```python
# widgets/__init__.py
STARTUP_TTE_SKIP = _threading.Event()

class StartupBannerWidget(Static):
    BINDINGS = [
        Binding("escape", "skip_tte", "Skip", show=False),
        Binding("s", "skip_tte", "Skip", show=False),
    ]

    def action_skip_tte(self) -> None:
        STARTUP_TTE_SKIP.set()
        self.refresh()
```

```python
# cli.py:_play_tte_in_output_panel
from hermes_cli.tui.widgets import STARTUP_TTE_SKIP
STARTUP_TTE_SKIP.clear()  # at entry, in case of /anim reruns
...
for i, frame in enumerate(iter_frames(...)):
    if STARTUP_TTE_SKIP.is_set():
        break
    ...
```

The first user keystroke into the input bar should also count as skip.
Implementation: in `HermesInput._on_key` (`input/widget.py`), at the top
of the method, add:

```python
from hermes_cli.tui.widgets import STARTUP_TTE_SKIP
if event.is_printable and not STARTUP_TTE_SKIP.is_set():
    STARTUP_TTE_SKIP.set()
```

No separate listener needed — `HermesInput._on_key` is the single entry
point for all printable key presses into the composer. The guard
`not STARTUP_TTE_SKIP.is_set()` makes the branch free after startup.

### Behavior table

| Action                                | Effect                          |
|---------------------------------------|---------------------------------|
| `Esc` during startup TTE              | skip; static banner painted     |
| `s` during startup TTE                | skip; static banner painted     |
| First printable key into composer     | skip; static banner painted     |
| Any key after TTE finished            | bindings inactive (widget done) |

### Tests (4)

- `test_skip_event_clears_at_entry` — set event before entry; assert
  cleared after `_play_tte_in_output_panel` runs preamble.
- `test_producer_breaks_on_skip_event` — set the event after frame 5;
  producer exits within 1 frame.
- `test_skip_queues_final_static_frame` — after skip, the post-loop static
  frame is queued (not just an interrupted intermediate).
- `test_first_printable_key_triggers_skip` — simulate `Key("a")` into
  composer during startup; STARTUP_TTE_SKIP gets set.

---

## Implementation order

1. **STT-H2 + STT-H3 together** — H2's `OUTPUT_PANEL_WIDTH_READY.wait()`
   call must be present in `_play_tte_in_output_panel` **before**
   `_ensure_startup_banner_artefacts` is first invoked. If H3 lands without
   H2, the cache is populated using the wrong (terminal-fallback) width.
   Implement both in the same changeset; within that changeset, place the H2
   wait call immediately before the H3 cache-population call site.
2. **STT-H1** — splice unification depends on cached template.
3. **STT-M2** + **STT-M3** — template-correctness hardening; both must land
   before the test in STT-H1
   (`test_preflight_and_first_frame_have_identical_outer_rows`) is stable.
4. **STT-L1** — independent; can land any time after H1.
5. **STT-L5** — independent; lands last so the skip path tests run against
   the final loop shape.

---

## Test file layout

```python
# tests/tui/test_startup_tte_pipeline.py

class TestSpliceUnification:        # 5 tests (STT-H1)
class TestWidthRace:                # 4 tests (STT-H2)
class TestArtefactCache:            # 4 tests (STT-H3)
class TestPlaceholderMarker:        # 3 tests (STT-M2)
class TestCellAwareSplice:          # 3 tests (STT-M3)
class TestProducerLifecycle:        # 3 tests (STT-L1)
class TestSkipBinding:              # 4 tests (STT-L5)
# Total: 26 tests
```

All tests use `_FakeInput`, `types.SimpleNamespace`, or
`unittest.mock.patch.object` against `HermesCLI`. Two tests
(`test_output_panel_sets_width_event_on_mount`,
`test_width_event_cleared_on_unmount`) require a mounted Pilot run.
