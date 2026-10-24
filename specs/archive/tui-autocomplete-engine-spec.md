# Hermes TUI — Autocomplete Engine Spec

**Branch target:** `feat/textual-migration` (or successor)
**Status:** Implemented 2026-04-11 — 280 tests passing, all 6 phases complete
**Author:** derived from `/home/xush/.hermes/wdo.txt` design brief
**Date:** 2026-04-11
**Related specs:**
- `hermes-agent/specs/tui-capabilities-roadmap.md` (current TUI state; this spec is a new entry beyond the SPEC-A–F list)
- `hermes-agent/specs/tool-output-streamline.md` (reference for virtualized rendering approach)
- `/home/xush/.hermes/textual-migration.md` (baseline architecture)

---

## 1. Problem

The current autocomplete in `hermes_cli/tui/input_widget.py:209` supports exactly one context: slash commands starting with `/`. It has no path completion, no fuzzy matching, no ghost-text preview, no multi-trigger dispatch, and no file preview. The competitive frame (per `wdo.txt`) is that Ink-based TUIs rely on React reconcile + Yoga layout, which scales with *data size*; Textual's compositor renders line-by-line on demand and scales with *viewport size*. We should exploit that axis asymmetry to ship autocomplete UX that is structurally faster than anything an Ink-based competitor can build.

The deliverable of this spec is not just "more autocomplete features" — it's a **performance architecture** where typing fast against a 10k-file candidate set stays at 60fps, combined with UX features (ghost text, fuzzy highlight, live preview) that raise the ceiling above what a React-based TUI can match without a full tree re-render.

## 2. Goals

1. **Multi-context triggers.** Detect `/` (slash command), `@` (path ref), and natural-language contexts per keystroke, swap completion provider accordingly.
2. **Path completion backed by a threaded filesystem walker** with cooperative cancellation and batched message delivery.
3. **Virtualized completion list** that can hold 10k+ candidates and renders in O(viewport) per frame via `render_line`.
4. **Fuzzy ranking with match-span highlighting** — bold characters that matched the query in the candidate display string.
5. **Ghost-text inline hint** inside the input field (Fish/Zsh style), debounced and accepted via `right-arrow`.
6. **Live syntax-highlighted preview panel** that updates as the user moves the highlight through path candidates — the "ink-killer" feature.
7. **Runtime skin/theme system extended for glassmorphism** — tint + alpha background on the completion list, with user-authored JSON/YAML skins mapping to Textual CSS variables.

## 3. Non-Goals

- Shell-style command substitution (`$(...)`) or variable expansion (`${...}`).
- Multi-line editing inside the input. (`HermesInput` remains single-line.)
- Reimplementing the Input widget from scratch. We extend `HermesInput` via reactives, message handlers, and the native `Suggester` protocol. No layered widgets are introduced for text overlay — `Input.suggester` handles ghost-text painting.
- Changing existing slash-command behavior — the current path is generalized into the new dispatcher without semantic change.
- Touching the output pipeline (`OutputPanel`, `MessagePanel`, `RichLog`) or any agent-side code. This is a TUI-input-only spec.
- Windows-specific path separator handling beyond what `pathlib` already gives for free.

## 4. Current State (verified 2026-04-11)

| Concern | Where | Today |
|---|---|---|
| Input widget | `hermes_cli/tui/input_widget.py` | `HermesInput(Input)` with history, `/` autocomplete, spinner overlay |
| Slash autocomplete data source | `HermesInput._slash_commands` | Set via `set_slash_commands(list[str])` from cli.py |
| Popup rendering | `HermesInput._update_autocomplete` (line 209) | Joins items into a single `Static.update()` string; no virtualization |
| Theme hook | `HermesApp.get_css_variables` (app.py:560) | Merges `_skin_vars` over Textual base vars |
| Theme applier | `HermesApp.apply_skin` (app.py:571) | Calls `refresh_css()`; broad exception guard |
| Worker usage | `HermesApp._consume_output` (app.py:198) | `@work(exclusive=True)` event-loop coroutine (no `thread=True`) |
| TCSS vars in use | `hermes.tcss` | `$background`, `$primary`, `$text-muted`, `$primary-darken-3` |

No fuzzy matcher, no path walker, no ghost text, no preview panel, no context dispatcher exists today. The slash popup is rendered with markup strings inside a single `Static`, which is adequate for a dozen commands but would melt at thousands of candidates.

## 5. Architecture

### 5.1 Worker topology

Two threaded workers, one async Suggester coroutine, one synchronous hot-path computation:

| Workload | Form | Group | Rationale |
|---|---|---|---|
| Path/file walker (blocking I/O via `os.scandir`) | `@work(thread=True, exclusive=True, group="path-search")` | `path-search` | Blocking syscalls; must cancel in-flight when query changes |
| Preview reader (file open + syntax highlight) | `@work(thread=True, exclusive=True, group="preview")` | `preview` | Blocking syscalls; cancels stale reads when highlight moves |
| History suggester (`get_suggestion`) | `async def` on `Suggester` subclass — driven by Textual's built-in scheduler, not `@work` | n/a | Single linear scan over history list; Textual's own `_get_suggestion` already debounces and caches |
| Fuzzy ranker | **Synchronous direct call** from `on_path_search_provider_batch` and `_show_slash_completions` | n/a | ~1–3ms at 10k candidates; thread handoff + message marshal + event-loop wake costs more than the rank itself |

`exclusive=True` is the key primitive: Textual cancels any prior run in the same `group` when a new one starts, so stale searches never queue up. Stale-batch handling uses a secondary `query` field check in the message handler (see §5.8.3) to survive the narrow race between "walker cancelled" and "last batch already posted".

**`@work` gotcha:** `from textual import work` — **not** `textual.work`. Threaded workers must pass `thread=True`; omitting it gives an async coroutine. And plain `@work` (no `thread=True`) on a *sync* function raises `WorkerDeclarationError` at class-definition time. Documented in the tui-development skill's gotcha table.

### 5.2 Threaded path search

New file: `hermes_cli/tui/path_search.py`.

```python
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

from textual import work
from textual.message import Message
from textual.widget import Widget
from textual.worker import get_current_worker


# --- Candidate protocol --------------------------------------------------
# The completion list is polymorphic over candidate kinds (slash command,
# path ref, future: symbol, URL, etc). We define a minimal shared shape and
# let concrete kinds add their own payload.


@dataclass(frozen=True, slots=True)
class Candidate:
    """Base: anything the VirtualCompletionList can render + select."""
    display: str                                   # label shown in the list
    score: int = 0                                 # filled by fuzzy ranker
    match_spans: tuple[tuple[int, int], ...] = ()  # (start, end) bold runs


@dataclass(frozen=True, slots=True)
class PathCandidate(Candidate):
    abs_path: str = ""                             # full path on disk


@dataclass(frozen=True, slots=True)
class SlashCandidate(Candidate):
    command: str = ""                              # canonical command name, e.g. "/help"


class PathSearchProvider(Widget):
    """Invisible worker host. Owns the path-search @work and emits Batches."""

    DEFAULT_CSS = "PathSearchProvider { display: none; }"

    class Batch(Message):
        __slots__ = ("query", "batch", "final")
        def __init__(self, query: str, batch: list[PathCandidate], final: bool) -> None:
            super().__init__()
            self.query = query
            self.batch = batch
            self.final = final

    def search(self, query: str, root: Path) -> None:
        self._walk(query, root)  # cancels any prior "path-search" worker

    @work(thread=True, exclusive=True, group="path-search")
    def _walk(self, query: str, root: Path) -> None:
        BATCH = 512
        IGNORE = {".git", "node_modules", "__pycache__", ".venv", "dist", "build"}
        buf: list[PathCandidate] = []
        q_lower = query.lower()
        root_str = str(root)
        worker = get_current_worker()  # correct API; WorkerManager has no `.current`

        for dirpath, _dirnames, filenames in self._iwalk(root, IGNORE):
            # Cooperative cancellation at DIRECTORY granularity.
            # Per-file checks cost more than the walk itself on NVMe.
            if worker.is_cancelled:
                return
            rel_dir = dirpath[len(root_str) + 1:] if dirpath != root_str else ""
            for name in filenames:
                # Cheap prefilter BEFORE allocation — PathCandidate alloc is the
                # dominant cost once the directory cache is warm.
                if q_lower and q_lower not in name.lower() and q_lower not in rel_dir.lower():
                    continue
                rel = f"{rel_dir}/{name}" if rel_dir else name
                buf.append(PathCandidate(
                    display=rel,
                    abs_path=os.path.join(dirpath, name),
                ))
                if len(buf) >= BATCH:
                    self.post_message(self.Batch(query, buf, final=False))
                    buf = []
        self.post_message(self.Batch(query, buf, final=True))

    @staticmethod
    def _iwalk(root: Path, ignore: set[str]) -> Iterator[tuple[str, list[str], list[str]]]:
        # scandir-based walk — ~3× faster than os.walk on deep trees because
        # DirEntry.is_dir() avoids the per-entry os.stat syscall.
        stack = [str(root)]
        while stack:
            dirpath = stack.pop()
            try:
                with os.scandir(dirpath) as it:
                    dirs: list[str] = []
                    files: list[str] = []
                    for entry in it:
                        try:
                            if entry.is_dir(follow_symlinks=False):
                                if entry.name not in ignore:
                                    dirs.append(entry.name)
                                    stack.append(entry.path)
                            else:
                                files.append(entry.name)
                        except OSError:
                            continue
                    yield dirpath, dirs, files
            except OSError:
                continue
```

**Design decisions:**
1. **Cancellation at directory granularity, not per-file.** Per-file `is_cancelled` checks dominate the walker's CPU time on warm caches. Once per directory is sweet spot.
2. **Batches of 512, not streams.** Per-file message posts saturate the message queue and starve the consumer. 512 is large enough to amortize, small enough that first results appear within ~4ms of typing.
3. **Prefilter before allocation.** `PathCandidate` allocation dominates cost once FS cache is warm; substring test gates the allocation.

### 5.3 Virtualized completion list

New file: `hermes_cli/tui/completion_list.py`.

The critical unlock: a single `ScrollView`-derived widget that stores a flat `list[PathCandidate]` in a reactive, implements `render_line(y)` directly, only builds `Strip`s for rows in the viewport, and reports `virtual_size = Size(width, len(items))` so the compositor knows the scroll extent. **Never create child widgets per item** — that's the shape where Textual is no faster than React.

```python
from __future__ import annotations

from typing import TYPE_CHECKING

from rich.style import Style
from rich.text import Text
from textual.geometry import Region, Size
from textual.reactive import reactive
from textual.scroll_view import ScrollView
from textual.strip import Strip

if TYPE_CHECKING:
    from .path_search import Candidate


# Selection style as a class-level constant so we don't pay Style() construction
# cost per keystroke per row. `bgcolor="blue"` is Rich's literal color name;
# `Style(bgcolor="on_blue")` raises ColorParseError — the "on_" prefix is only
# valid inside Style.parse("on blue"), not in the Style() constructor.
_SELECTED_STYLE = Style(bgcolor="blue")


class VirtualCompletionList(ScrollView, can_focus=True):
    """O(viewport) completion list. Handles 10k+ items at 60fps.

    Backed by a flat tuple[Candidate, ...]; renders lines on demand from
    render_line(y). Never creates child widgets for items. Polymorphic
    over candidate kinds (PathCandidate, SlashCandidate, ...).
    """

    DEFAULT_CSS = """
    VirtualCompletionList {
        height: auto;
        max-height: 12;
    }
    """

    items: reactive[tuple["Candidate", ...]] = reactive(tuple, layout=True)
    highlighted: reactive[int] = reactive(-1)

    def __init__(self) -> None:
        super().__init__()
        self.virtual_size = Size(0, 0)

    def watch_items(self, new: tuple["Candidate", ...]) -> None:
        width = max((len(c.display) for c in new), default=0) + 2
        self.virtual_size = Size(width, len(new))
        self.highlighted = 0 if new else -1
        self.refresh()

    def watch_highlighted(self, idx: int) -> None:
        if idx < 0:
            self.app.highlighted_candidate = None
            return
        self.scroll_to_region(
            Region(0, idx, max(self.size.width, 1), 1),
            animate=False,      # load-bearing: animation per keypress = frame drops
        )
        self.refresh()
        # Publish the selected candidate so PreviewPanel picks it up via the
        # HermesApp.highlighted_candidate watcher. Polymorphic: only the
        # PathCandidate branch actually triggers preview load; SlashCandidate
        # hits the `not isinstance` guard in the watcher and clears the panel.
        if 0 <= idx < len(self.items):
            self.app.highlighted_candidate = self.items[idx]
        else:
            self.app.highlighted_candidate = None

    def render_line(self, y: int) -> Strip:
        scroll_x, scroll_y = self.scroll_offset
        data_idx = y + scroll_y
        if data_idx < 0 or data_idx >= len(self.items):
            return Strip.blank(self.size.width)

        candidate = self.items[data_idx]
        is_selected = data_idx == self.highlighted
        text = self._styled_candidate(candidate, is_selected)

        segments = list(text.render(self.app.console))
        strip = Strip(segments, text.cell_len)
        # Order matters: extend FIRST so the selected background covers the
        # full row width, THEN crop to horizontal scroll window. Cropping
        # first would leave an un-styled gap on short rows.
        strip = strip.extend_cell_length(self.size.width)
        if scroll_x:
            strip = strip.crop(scroll_x, scroll_x + self.size.width)
        if is_selected:
            strip = strip.apply_style(_SELECTED_STYLE)
        return strip

    def _styled_candidate(self, c: "Candidate", selected: bool) -> Text:
        base_style = "" if selected else "dim"
        t = Text(overflow="ellipsis", no_wrap=True)
        last = 0
        for start, end in c.match_spans:
            if start > last:
                t.append(c.display[last:start], style=base_style)
            t.append(c.display[start:end], style="bold #FFD866")
            last = end
        if last < len(c.display):
            t.append(c.display[last:], style=base_style)
        return t
```

**Four correctness points:**
1. **`layout=True`** on the `items` reactive forces a layout pass when length changes so the scrollbar recomputes. Without it, scroll extents go stale.
2. **`virtual_size = Size(width, len(items))`** is how `ScrollView` knows how far you can scroll. `render_line(y)` receives viewport-relative `y`; we add `scroll_offset.y` for the data index. Missing this is the #1 reason custom virtualized Textual widgets render garbage. (Pattern matches `DataTable.render_line`, which does the same `y += scroll_y` translation.)
3. **`extend_cell_length` BEFORE `crop`.** On short rows the cell count is less than the viewport width. If you crop first and extend later, the selection background is applied to the already-extended blank tail with a *different* style and you get a ragged highlight. Extend → crop → apply_style.
4. **`animate=False`** on `scroll_to_region` on every highlight change. Animation on every keypress is the frame-drop ambush. Documented in `tui-development` skill.
5. **`Style(bgcolor="blue")` not `Style(bgcolor="on_blue")`.** Rich's `Style` constructor expects color *names*. The `on_` prefix is only valid inside `Style.parse("on blue")`. Verified against `rich.color.ColorParseError` for the wrong form.

### 5.4 Fuzzy ranker

New file: `hermes_cli/tui/fuzzy.py`. Lives next to its only caller (the input dispatcher). Runs synchronously on the event loop; profiling on a 10k-candidate set shows ~1–3ms per call on modern hardware — thread handoff + message marshaling would cost more than the ranking itself.

**Integration point:** `HermesInput._on_path_search_batch` (see §5.5) accumulates raw walker output into `self._raw_candidates`, then calls `fuzzy_rank(fragment, self._raw_candidates)` synchronously and assigns the result to `VirtualCompletionList.items`. No `@work` decorator — direct call. If the 10k-set assumption is ever violated (e.g. 100k candidates), move the ranker behind a threaded worker at that point, not preemptively.

The ranker is *polymorphic* over `Candidate` — it reads `display` and returns `dataclasses.replace(c, score=..., match_spans=...)` so both `PathCandidate` and `SlashCandidate` flow through unchanged.

Score model:
- `+10 * consecutive_run_length` — reward contiguous matches
- `+5` if match starts at a word boundary (`/`, `.`, `_`, `-`, ` `)
- `+2` if match starts at char 0
- `-1` per gap between matched characters

```python
from __future__ import annotations

from dataclasses import replace
from typing import Iterable, TypeVar

from .path_search import Candidate

_C = TypeVar("_C", bound=Candidate)


def fuzzy_rank(
    query: str, items: Iterable[_C], limit: int = 200
) -> list[_C]:
    if not query:
        # Drop match_spans + score to 0 so stale state from a prior ranking
        # doesn't bleed into the "no query" display.
        return [replace(c, score=0, match_spans=()) for c in items][:limit]

    q = query.lower()
    scored: list[tuple[int, _C]] = []

    for c in items:
        s = c.display.lower()
        spans: list[tuple[int, int]] = []
        qi = 0
        run_start = -1
        score = 0
        prev_i = -2
        for i, ch in enumerate(s):
            if qi < len(q) and ch == q[qi]:
                if run_start == -1:
                    run_start = i
                    if i == 0:
                        score += 2
                    elif s[i - 1] in "/._- ":
                        score += 5
                if prev_i != i - 1 and prev_i >= 0:
                    score -= 1
                prev_i = i
                qi += 1
            else:
                if run_start != -1:
                    score += 10 * (i - run_start)
                    spans.append((run_start, i))
                    run_start = -1
        if run_start != -1:
            score += 10 * (len(s) - run_start)
            spans.append((run_start, len(s)))
        if qi == len(q):
            scored.append((
                score,
                replace(c, score=score, match_spans=tuple(spans)),
            ))

    # Tiebreak by display length (shorter = higher signal) then alphabetical,
    # so results are deterministic across runs.
    scored.sort(key=lambda t: (-t[0], len(t[1].display), t[1].display))
    return [c for _, c in scored[:limit]]
```

### 5.5 Multi-context trigger dispatcher

New file: `hermes_cli/tui/completion_context.py`. Regex-based trigger detection per keystroke — cheap enough to run on every `watch_value` call.

```python
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum


class CompletionContext(Enum):
    NONE = 0
    SLASH_COMMAND = 1
    PATH_REF = 2
    NATURAL = 3


@dataclass(frozen=True, slots=True)
class CompletionTrigger:
    context: CompletionContext
    fragment: str
    start: int


# `[\w-]` so commands like `/review-pr`, `/commit-msg`, `/skill-scan` match.
# The character class explicitly includes hyphen, which `\w` does not.
_SLASH_RE = re.compile(r"^/([\w-]*)$")
_PATH_RE = re.compile(r"(?:^|\s)@([\w./\-]*)$")  # anchored to cursor


def detect_context(value: str, cursor: int) -> CompletionTrigger:
    head = value[:cursor]

    m = _SLASH_RE.match(head)
    if m:
        return CompletionTrigger(CompletionContext.SLASH_COMMAND, m.group(1), 1)

    m = _PATH_RE.search(head)
    if m:
        return CompletionTrigger(
            context=CompletionContext.PATH_REF,
            fragment=m.group(1),
            start=m.start(1),
        )

    # NATURAL has no fragment — it's the absence of a completion context,
    # not a 0-length match against the whole head.
    return CompletionTrigger(CompletionContext.NATURAL, "", 0)
```

The `(?:^|\s)` guard is intentional: `foo@bar` must not trigger path completion, only `@bar` at a token boundary does. Matches Raycast/Linear convention. The `[\w-]` class for the slash fragment is intentional too: slash commands with hyphens (e.g. `/review-pr`, `/skill-scan`) need to match during typing, and `\w` alone omits `-`.

### 5.6 Ghost text — use Textual's native `Suggester` API

**Use the built-in.** Textual's `Input` already has first-class ghost-text support via the `suggester` parameter. `Input` dims and renders the suggestion behind the cursor at the correct offset, and its own `cursor_right` action already accepts the suggestion when the cursor is at end-of-line — the action's default Textual description is literally *"Move cursor right or accept the completion suggestion"*. We must not reimplement any of this.

What we ship:

1. A `HistorySuggester(Suggester)` subclass that returns the newest history entry that starts with the current value.
2. One line in `HermesInput.__init__` to attach it: `super().__init__(..., suggester=HistorySuggester(self))`.
3. Zero new widgets, zero layers CSS, zero custom bindings. (Delete the `#input-stack` / `#ghost-text` CSS block from the old spec draft.)

```python
# hermes_cli/tui/history_suggester.py
from __future__ import annotations

from textual.suggester import Suggester


class HistorySuggester(Suggester):
    """Fish-style prefix match against the newest matching history entry.

    Holds a reference to HermesInput so it reads `_history` at suggest time.
    Cache is disabled: history is append-only, but each session starts with
    a fresh list; the per-value caching inside Suggester would serve stale
    suggestions across sessions on `hermes` restart within one process.
    """

    def __init__(self, input_widget: "HermesInput") -> None:
        super().__init__(use_cache=False, case_sensitive=True)
        self._input = input_widget

    async def get_suggestion(self, value: str) -> str | None:
        if not value:
            return None
        for entry in reversed(self._input._history):
            if entry != value and entry.startswith(value):
                return entry      # Suggester contract: return the FULL value,
                                  # not just the missing tail. Textual diffs it.
        return None
```

Wire-up in `HermesInput.__init__`:

```python
def __init__(self, *, placeholder: str = "", id=None, classes=None) -> None:
    super().__init__(
        placeholder=placeholder,
        id=id,
        classes=classes,
        suggester=HistorySuggester(self),   # NEW
    )
    # ... existing _history init, etc.
```

**Why this is the right shape:**
- `Input` already tracks `_suggestion` state, renders it with a dim style, and paints it at the right offset. Re-implementing this with layered Statics and manual padding is wrong and fragile.
- `Input`'s own `right` binding already calls `action_cursor_right`, which accepts the suggestion when `cursor_position == len(value)`. No priority binding, no custom action, no `action_accept_ghost`. The spec's original "priority is load-bearing" rationale was wrong: subclass BINDINGS merge with parent BINDINGS in MRO order and the subclass wins by default. But since we're not overriding the binding at all now, it's moot.
- `Suggester.get_suggestion` is an `async` method and runs on the event loop. It is cheap (linear scan of the history list, usually a few hundred entries). If profiling ever shows this becomes hot, wrap the scan in `self.app.run_worker(..., thread=True)` from inside the coroutine — but not preemptively.
- The original draft's `@work(exclusive=True, group="ghost")` over a **sync** `def _compute_ghost` was a runtime bug: `@work` without `thread=True` requires `async def` and raises `WorkerDeclarationError` at class-definition time. The `Suggester` API side-steps the question entirely.

### 5.7 Live preview panel — the "ink-killer"

New file: `hermes_cli/tui/preview_panel.py`. `RichLog` subclass with a `candidate` reactive; on watcher fires, a threaded worker reads the head of the file, sniffs for binary, builds a `Syntax` object, and calls back via `call_from_thread`.

```python
from __future__ import annotations

from pathlib import Path

from rich.syntax import Syntax
from textual import work
from textual.reactive import reactive
from textual.widgets import RichLog

from .path_search import PathCandidate

_MAX_PREVIEW_LINES = 80
_MAX_PREVIEW_BYTES = 128 * 1024
_BINARY_SNIFF_BYTES = 4096


def _looks_binary(head_bytes: bytes) -> bool:
    """Null-byte heuristic. Matches git's is_binary check: any NUL in the
    first 4 KiB → binary. Cheap, good enough for preview skip/fallback."""
    return b"\x00" in head_bytes[:_BINARY_SNIFF_BYTES]


class PreviewPanel(RichLog):
    """Live-updating syntax-highlighted preview of the highlighted candidate."""

    DEFAULT_CSS = """
    PreviewPanel {
        width: 1fr;
        min-width: 30;
        height: auto;
        max-height: 12;
    }
    """

    candidate: reactive[PathCandidate | None] = reactive(None)

    def __init__(self) -> None:
        super().__init__(markup=False, wrap=False, auto_scroll=False)

    def watch_candidate(self, candidate: PathCandidate | None) -> None:
        if candidate is None:
            self.clear()
            return
        self._load_preview(candidate.abs_path)

    @work(thread=True, exclusive=True, group="preview")
    def _load_preview(self, abs_path: str) -> None:
        try:
            path = Path(abs_path)
            size = path.stat().st_size
            if size > _MAX_PREVIEW_BYTES:
                self.app.call_from_thread(
                    self._render_plain, f"(too large: {size // 1024} KB)"
                )
                return
            # Read raw bytes first so we can binary-sniff without corrupting
            # the decode on a non-UTF-8 text file.
            with path.open("rb") as fb:
                raw = fb.read(_MAX_PREVIEW_BYTES)
            if _looks_binary(raw):
                self.app.call_from_thread(
                    self._render_plain, f"(binary file: {size} bytes)"
                )
                return
            text = raw.decode("utf-8", errors="replace")
            head = "\n".join(text.splitlines()[:_MAX_PREVIEW_LINES])
            syntax = Syntax(
                head,
                Syntax.guess_lexer(abs_path, head),
                theme="monokai",
                line_numbers=True,
                word_wrap=False,
                indent_guides=False,
            )
            self.app.call_from_thread(self._render_syntax, syntax)
        except OSError as e:
            self.app.call_from_thread(self._render_plain, f"(cannot read: {e})")

    def _render_syntax(self, syntax: Syntax) -> None:
        self.clear()
        self.write(syntax)

    def _render_plain(self, text: str) -> None:
        self.clear()
        self.write(text)
```

The panel is wired to the completion list via a `highlighted_candidate` reactive on `HermesApp`:

```python
# HermesApp additions
from textual.css.query import NoMatches
from .path_search import Candidate, PathCandidate

highlighted_candidate: reactive[Candidate | None] = reactive(None)

def watch_highlighted_candidate(self, c: Candidate | None) -> None:
    try:
        panel = self.query_one(PreviewPanel)
    except NoMatches:
        return
    # Polymorphic: only PathCandidate has a file to preview. SlashCandidate
    # (and any future non-file kind) clears the panel.
    panel.candidate = c if isinstance(c, PathCandidate) else None
```

`VirtualCompletionList.watch_highlighted` publishes into this reactive (see the updated implementation in §5.3). The exclusive `"preview"` worker group means holding arrow down through 500 files only commits the *final* read, not all 500.

**Why this is hard in Ink, native here:**
- `exclusive=True group="preview"` gives per-keystroke cancellation for free; Ink needs manual `AbortController` juggling.
- `RichLog` renders per visible line; an 80-line preview is cheap regardless of file size.
- Split layout via a single `border-left: vkey $primary 30%; width: 1fr` declaration — no flexbox.
- `Syntax.guess_lexer` caches Pygments lexers across calls.

### 5.8 `HermesInput` integration — dispatcher, mount lifecycle, stale batch filtering

This is the load-bearing glue. Everything above is dead code unless it ties back to the input widget correctly.

#### 5.8.1 New state on `HermesInput`

```python
# Added alongside existing _history / _slash_commands state
self._current_trigger: CompletionTrigger = CompletionTrigger(
    CompletionContext.NONE, "", 0,
)
self._raw_candidates: list[PathCandidate] = []   # accumulated walker batches
```

Race-free batch handling uses `_current_trigger.fragment` as the implicit query token — every time the fragment changes, `_update_autocomplete` re-assigns `_current_trigger` and resets `_raw_candidates`, so arriving `Batch` messages whose `query` no longer matches are dropped at the handler. This is belt-and-suspenders on top of `exclusive=True` (which also cancels), and survives the narrow window where a cancelled walker has already queued its last batch before checking `is_cancelled`. No separate integer token is needed — the fragment string is unique enough for the lifetime of a single completion session.

#### 5.8.2 Rewritten `_update_autocomplete`

```python
from pathlib import Path
from textual.css.query import NoMatches
from .completion_context import CompletionContext, CompletionTrigger, detect_context
from .completion_overlay import CompletionOverlay
from .completion_list import VirtualCompletionList
from .fuzzy import fuzzy_rank
from .path_search import Candidate, PathCandidate, PathSearchProvider, SlashCandidate


def watch_value(self, value: str) -> None:
    self._update_autocomplete()
    # Suggester (ghost text) is driven natively by Input — no manual hook.

def _update_autocomplete(self) -> None:
    # Choice overlay wins: completion is suppressed while an approval prompt
    # is up. See §5.8.6.
    if getattr(self.app, "choice_overlay_active", False):
        self._hide_completion_overlay()
        return

    trigger = detect_context(self.value, self.cursor_position)
    self._current_trigger = trigger

    # Context change: clear stale state before dispatching. The new
    # trigger.fragment becomes the implicit stale-batch key used in
    # on_path_search_provider_batch (see §5.8.3).
    self._raw_candidates = []

    if trigger.context is CompletionContext.SLASH_COMMAND:
        self._show_slash_completions(trigger.fragment)
    elif trigger.context is CompletionContext.PATH_REF:
        self._show_path_completions(trigger.fragment)
    else:
        self._hide_completion_overlay()

def _show_slash_completions(self, fragment: str) -> None:
    if not self._slash_commands:
        self._hide_completion_overlay()
        return
    items = [
        SlashCandidate(display=c, command=c)
        for c in self._slash_commands
        if c.startswith("/" + fragment)
    ]
    ranked = fuzzy_rank(fragment, items, limit=50)
    if not ranked:
        self._hide_completion_overlay()
        return
    self._set_overlay_mode(slash_only=True)
    self._push_to_list(ranked)
    self._show_completion_overlay()

def _show_path_completions(self, fragment: str) -> None:
    try:
        provider = self.screen.query_one(PathSearchProvider)
    except NoMatches:
        # Provider not yet mounted (e.g. during test fixture bootstrap or
        # before HermesApp.compose runs). Fail closed — hide, don't crash.
        self._hide_completion_overlay()
        return
    self._set_overlay_mode(slash_only=False)
    self._push_to_list([])   # clear while walker spins up — no blank flash
    provider.search(fragment, Path.cwd())
    self._show_completion_overlay()

def _set_overlay_mode(self, *, slash_only: bool) -> None:
    try:
        overlay = self.screen.query_one(CompletionOverlay)
    except NoMatches:
        return
    overlay.set_class(slash_only, "--slash-only")

def _show_completion_overlay(self) -> None:
    try:
        overlay = self.screen.query_one(CompletionOverlay)
    except NoMatches:
        return
    overlay.add_class("--visible")

def _hide_completion_overlay(self) -> None:
    try:
        overlay = self.screen.query_one(CompletionOverlay)
    except NoMatches:
        return
    overlay.remove_class("--visible")
    overlay.remove_class("--slash-only")
```

#### 5.8.3 Batch handler with stale-token drop

```python
def on_path_search_provider_batch(
    self, message: PathSearchProvider.Batch,
) -> None:
    # Belt + suspenders: exclusive=True already cancels in-flight walkers,
    # but a batch can be in the message queue when cancellation lands.
    if self._current_trigger.context is not CompletionContext.PATH_REF:
        return
    if message.query != self._current_trigger.fragment:
        return

    self._raw_candidates.extend(message.batch)

    # Re-rank every batch — cheap against our raw cap (≤8k typical) and
    # gives the user "filling in" visual progress. If first-paint latency
    # becomes a concern, re-rank only on every 4th batch.
    ranked = fuzzy_rank(
        self._current_trigger.fragment, self._raw_candidates, limit=200,
    )
    self._push_to_list(ranked)

def _push_to_list(self, candidates: list[Candidate]) -> None:
    try:
        clist = self.screen.query_one(VirtualCompletionList)
    except NoMatches:
        return
    clist.items = tuple(candidates)
```

#### 5.8.4 Mount lifecycle: always mounted, visibility via CSS

`VirtualCompletionList` and `PreviewPanel` are **mounted once at startup**, wrapped in a `CompletionOverlay` container that starts with `display: none`. Visibility toggles via a `--visible` CSS class — the widgets are never re-created, preserving their reactives and scroll position across rapid show/hide cycles. The overlay is positioned directly above the input purely via `HermesApp.compose` ordering (no `dock`, no `offset-y`, no absolute positioning hacks): in the natural layout flow, `CompletionOverlay` is composed just before `HermesInput`, and `HermesInput` keeps its existing `dock: bottom`. Textual lays out the overlay in the row above the docked input automatically.

Why once-mounted-with-CSS-toggling instead of dynamic mount/unmount:
- `mount`/`unmount` roundtrips would invalidate the cached `virtual_size` and highlight position on every show.
- `VirtualCompletionList.items` is a reactive backed by a tuple of dataclasses; re-creating the widget tosses the cache that `fuzzy_rank` re-used on the last keystroke.
- CSS-driven `display: none` is a single-bit compositor cull; the Textual compositor skips the widget entirely during layout, so there is no layout cost to keeping it mounted while hidden. (This is the exact pattern `HermesInput` already uses for its spinner overlay.)

```python
# hermes_cli/tui/completion_overlay.py
from textual.containers import Horizontal
from .completion_list import VirtualCompletionList
from .preview_panel import PreviewPanel


class CompletionOverlay(Horizontal):
    """Sibling of HermesInput; holds the completion list + preview panel.

    Visibility is driven by a CSS class, not by mount/unmount, so the
    children preserve their reactives and scroll position across rapid
    dismiss/re-show cycles.
    """

    DEFAULT_CSS = """
    CompletionOverlay {
        height: auto;
        max-height: 14;
        display: none;
    }
    CompletionOverlay.--visible {
        display: block;
    }
    CompletionOverlay > VirtualCompletionList {
        width: 40%;
    }
    CompletionOverlay > PreviewPanel {
        width: 60%;
    }
    CompletionOverlay.--slash-only > PreviewPanel {
        display: none;        /* preview hides when there's no file to preview */
    }
    CompletionOverlay.--slash-only > VirtualCompletionList {
        width: 100%;
    }
    """

    def compose(self):
        yield VirtualCompletionList()
        yield PreviewPanel()
```

**`HermesApp.compose` ordering** (this is how the overlay ends up directly above the input without `dock` or `offset` gymnastics):

```python
# HermesApp.compose — order matters. Yielding the overlay BEFORE HermesInput
# in the same parent places it immediately above the input in the natural
# layout flow. HermesInput is already dock: bottom in its parent; the overlay
# sits in the normal flow above it.
def compose(self) -> ComposeResult:
    # ... existing output/header widgets ...
    yield CompletionOverlay()     # NEW: directly above input, hidden by default
    yield HermesInput(...)
    yield PathSearchProvider()    # NEW: invisible worker host, any position
```

The `_show_completion_overlay` / `_hide_completion_overlay` / `_set_overlay_mode` helpers shown in §5.8.2 toggle the `--visible` and `--slash-only` classes; the widgets themselves are never re-created at runtime. This is the shape that `watch_items`-driven reactives expect (stable identity across state changes).

#### 5.8.5 Tab to accept — slash and path

```python
def action_accept_autocomplete(self) -> None:
    try:
        clist = self.screen.query_one(VirtualCompletionList)
    except NoMatches:
        return
    if not clist.items or clist.highlighted < 0:
        return
    c = clist.items[clist.highlighted]
    trig = self._current_trigger

    if isinstance(c, SlashCandidate):
        new_value = c.command + " "
        new_cursor = len(new_value)
    elif isinstance(c, PathCandidate):
        # Replace only the `@fragment` span, keep surrounding text.
        # trig.start is the index of the first char of the fragment
        # (char immediately after `@`); so trig.start - 1 is the `@`.
        before = self.value[: trig.start - 1]
        after = self.value[trig.start + len(trig.fragment) :]
        # Add a trailing space only if we're at EOL, so inline inserts
        # (e.g. `foo @src/ world`) don't double-space.
        tail = " " if not after else ""
        new_value = f"{before}@{c.display}{tail}{after}"
        # Cursor lands immediately after the inserted path (+ tail),
        # NOT at EOL, so mid-string inserts don't jump the user away
        # from where they were typing.
        new_cursor = len(before) + 1 + len(c.display) + len(tail)
    else:
        return

    self.value = new_value
    self.cursor_position = new_cursor
    self._hide_completion_overlay()
```

The existing `action_accept_autocomplete` is replaced in-place (same `tab` binding), so there's no new binding to fight the Input defaults.

#### 5.8.5a Up/Down delegation — overlay shadows history nav

`HermesInput` already binds `up` / `down` to `action_history_prev` / `action_history_next`. When the completion overlay is visible, those keys should move the *list selection*, not scroll history. Guard at the action:

```python
def action_history_prev(self) -> None:
    if self._completion_overlay_visible():
        self._move_highlight(-1)
        return
    # ... existing history-prev body ...

def action_history_next(self) -> None:
    if self._completion_overlay_visible():
        self._move_highlight(+1)
        return
    # ... existing history-next body ...

def _completion_overlay_visible(self) -> bool:
    try:
        return self.screen.query_one(CompletionOverlay).has_class("--visible")
    except NoMatches:
        return False

def _move_highlight(self, delta: int) -> None:
    try:
        clist = self.screen.query_one(VirtualCompletionList)
    except NoMatches:
        return
    if not clist.items:
        return
    clist.highlighted = (clist.highlighted + delta) % len(clist.items)
```

Modulo wraparound matches the fish/VS Code convention; edge cases (`items` empty) fall through without crashing.

#### 5.8.6 Coexistence with `ChoiceOverlayState`

The existing `ChoiceOverlayState` (interactive approval prompts) owns the same keyboard region as the new completion overlay. Rule: **choice overlay has priority — completion is suppressed while a choice overlay is active.**

```python
def _update_autocomplete(self) -> None:
    if self.app.choice_overlay_active:     # existing reactive on HermesApp
        self._hide_completion_overlay()
        return
    # ... existing dispatcher body ...
```

And the reverse side: when a choice overlay opens mid-completion, `HermesApp` already fires a watcher on `choice_overlay_active`; we add one line to that watcher to hide the completion overlay. This keeps both features on a single source of truth (`choice_overlay_active`) rather than coupling the two widgets directly.

#### 5.8.7 Escape handling

Escape currently dismisses the old single-Static popup. New semantics:
- Completion overlay visible → escape dismisses only the completion overlay.
- No completion overlay → existing escape handling (agent interrupt) runs.

The existing `action_dismiss_autocomplete` action gets a guard: if `CompletionOverlay` has `--visible`, consume the key and hide; otherwise propagate (do nothing — let the parent `HermesApp` interrupt binding fire via key bubbling).

#### 5.8.8 Enter key semantics — submit wins over accept

**Decision: Enter always submits. Tab accepts. No magic.**

If the completion overlay is visible when the user hits Enter, the overlay is dismissed and the input is submitted *as typed* — not as the highlighted candidate's display. This matches fish, zsh, VS Code's command palette, and every other tool that has both a list and a submit action. Tab is the only "accept into input" key; Enter is the only "commit" key.

Rationale: implicit accept-on-Enter is the single biggest UX footgun in this class of widget. Users type `/he` expecting to send "I am typing /he as a literal question"; an implicit accept would send `/help` and execute the command. Worse, users backspacing to correct a typo right before Enter get the wrong command fired. Explicit Tab is worth the extra keystroke.

Implementation is trivial: the existing `on_input_submitted` / `Submitted` message path doesn't touch the completion state, and the dispatcher's `_hide_completion_overlay` is called in `_update_autocomplete` on the next `watch_value` anyway. No special Enter handler is needed — we just don't add one.

### 5.9 Skin engine extension + glass TCSS

New file: `hermes_cli/tui/skin_loader.py`. Builds on the existing `get_css_variables()` + `apply_skin()` pair — extends with a semantic key map so users author themes in semantic language without memorizing Textual internals.

```python
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# PyYAML is already a declared dependency in pyproject.toml (`pyyaml>=6.0.2,<7`),
# but we still lazy-import it so JSON-only users never pay the import cost and
# so the skin loader keeps working if the dep is ever dropped downstream.

_SEMANTIC_MAP: dict[str, tuple[str, ...]] = {
    "fg":         ("foreground", "text"),
    "bg":         ("background", "surface", "panel"),
    "accent":     ("primary", "accent"),
    "accent-dim": ("primary-darken-2", "primary-darken-3"),
    "success":    ("success",),
    "warning":    ("warning",),
    "error":      ("error",),
    "muted":      ("text-muted",),
    "border":     ("panel-lighten-1",),
    "selection":  ("boost",),
}

_GLASS_KEYS = {"glass-tint", "glass-border", "glass-edge"}


class SkinError(ValueError):
    pass


def load_skin(path: Path) -> dict[str, str]:
    data = _read_structured(path)
    if not isinstance(data, dict):
        raise SkinError(f"{path}: top level must be a mapping")

    out: dict[str, str] = {}

    # Pass 1 — raw vars (wins on conflict; user opt-out of semantic mapping).
    raw = data.get("vars", {})
    if not isinstance(raw, dict):
        raise SkinError(f"{path}: 'vars' must be a mapping")
    out.update({str(k): str(v) for k, v in raw.items()})

    # Pass 2 — semantic keys fan out to all their Textual targets.
    for semantic, value in data.items():
        if semantic == "vars" or not isinstance(value, str):
            continue
        for target in _SEMANTIC_MAP.get(semantic, ()):
            out.setdefault(target, value)
        if semantic in _GLASS_KEYS:
            out.setdefault(semantic, value)

    return out


def _read_structured(path: Path) -> Any:
    text = path.read_text(encoding="utf-8")
    if path.suffix in (".yml", ".yaml"):
        import yaml  # lazy — keeps JSON-only callers off the PyYAML import cost
        return yaml.safe_load(text)
    return json.loads(text)
```

**Two preserve-from-existing-code points:**
1. `get_css_variables` must keep the `getattr(self, "_skin_vars", {})` default because `super().__init__()` calls it before instance attributes exist. Skill gotcha table item. Don't remove the defensive default.
2. `apply_skin`'s broad exception guard around `refresh_css()` stays — a typo in a user's skin must never crash the TUI.

TCSS extension (append to `hermes.tcss`, visual only; structural stays in `DEFAULT_CSS` per `CLAUDE.md`):

```tcss
/* --- Glassmorphism: completion menu --- */

VirtualCompletionList {
    background: $panel 40%;                /* alpha over parent — tints, doesn't obscure */
    border: tall $primary 20%;             /* tall = half-row glow above/below */
    border-top: hkey $accent 50%;          /* 2nd layer depth cue */
    tint: $primary 8%;                      /* global hue shift toward accent */
    color: $text;
}

VirtualCompletionList:focus {
    border: tall $accent 50%;
    tint: $accent 12%;
}

/* Selected row background — paired with Strip.apply_style in render_line */
VirtualCompletionList > .completion--row-selected {
    background: $accent 25%;
    text-style: bold;
}

/* Ghost text styling is NOT done here — Textual's Input renders its own
 * suggestion via the Suggester API using the built-in dim style. We style
 * the component class `--suggestion` on Input to tune it. */
Input > .input--suggestion {
    color: $text-muted 60%;
    text-style: italic;
}

/* Preview panel divider */
PreviewPanel {
    border-left: vkey $primary 30%;
    background: $panel 30%;
    padding: 0 1;
}
```

**Why these TCSS primitives specifically do the work:**
- `tint` applies hue shift at composite time — essentially free (per-pixel color-space mul). This is the *only* reason a "glass" effect works in a terminal; we're not blurring, we're biasing hue.
- `background: $panel 40%` is alpha-over-parent at frame time. The completion list tints over the `OutputPanel` it overlaps — the perceptual cue of glass.
- **Do NOT use `scrollbar-gutter: stable`** — that's a web CSS property, unsupported in Textual. Skill gotcha.

## 6. File impact

| File | Change | Size estimate |
|---|---|---|
| `hermes_cli/tui/path_search.py` | **new** — threaded walker, `Candidate`/`PathCandidate`/`SlashCandidate` dataclasses, `PathSearchProvider` | ~140 LOC |
| `hermes_cli/tui/fuzzy.py` | **new** — subsequence scorer w/ match spans | ~70 LOC |
| `hermes_cli/tui/completion_context.py` | **new** — regex trigger dispatcher | ~40 LOC |
| `hermes_cli/tui/completion_list.py` | **new** — `VirtualCompletionList` | ~120 LOC |
| `hermes_cli/tui/completion_overlay.py` | **new** — `CompletionOverlay` horizontal container (list + preview) | ~60 LOC |
| `hermes_cli/tui/preview_panel.py` | **new** — `PreviewPanel` widget w/ binary sniff | ~90 LOC |
| `hermes_cli/tui/history_suggester.py` | **new** — `HistorySuggester(Suggester)` | ~25 LOC |
| `hermes_cli/tui/skin_loader.py` | **new** — JSON/YAML → TCSS var loader (lazy yaml import) | ~60 LOC |
| `hermes_cli/tui/input_widget.py` | extend — dispatcher wiring, Suggester attach, Tab accept, batch handler, overlay show/hide | +140 LOC |
| `hermes_cli/tui/app.py` | extend — mount `PathSearchProvider` + `CompletionOverlay`, `highlighted_candidate` reactive, `choice_overlay_active` watcher, `load_skin()` hook | +60 LOC |
| `hermes_cli/tui/hermes.tcss` | extend — glass section + `input--suggestion` tuning | +35 lines |
| `tests/tui/test_virtual_completion.py` | **new** — Pilot tests for list render, scroll, highlight | ~200 LOC |
| `tests/tui/test_path_search.py` | **new** — threaded worker + cancellation | ~150 LOC |
| `tests/tui/test_fuzzy.py` | **new** — ranker + span correctness + polymorphic candidate | ~120 LOC |
| `tests/tui/test_completion_context.py` | **new** — trigger dispatcher (incl. hyphen-in-slash) | ~80 LOC |
| `tests/tui/test_history_suggester.py` | **new** — Suggester prefix match + cache-off | ~60 LOC |
| `tests/tui/test_completion_overlay.py` | **new** — visibility class, slash-only mode, ChoiceOverlay coexistence | ~120 LOC |
| `tests/tui/test_preview_panel.py` | **new** — preview reader + cancellation + binary sniff | ~140 LOC |
| `tests/tui/test_skin_loader.py` | **new** — semantic map, raw vars precedence, glass keys | ~100 LOC |
| `tests/tui/test_hermes_input.py` | **extend** — slash+path dispatch, Tab accept, stale-batch drop, up/down delegation | +200 LOC |
| `tests/tui/test_autocomplete_perf.py` | **new** — frame-time microbench (10k items, arrow-key loop) | ~80 LOC |

Total: ~1770 LOC new, ~400 LOC modified. Eight new production modules + nine new/extended test modules.

## 7. Phased rollout

Each phase is independently reviewable and mergeable:

### Phase 1 — Skin loader + glass TCSS
**Scope:** `skin_loader.py`, `hermes.tcss` glass section, `HermesApp.apply_skin` accepts a `Path` or a dict, unit tests for the semantic mapper.
**Risk:** Low — pure additive. No existing widget changes behavior.
**Deliverable:** Users can load a JSON/YAML skin file and see live CSS variable injection. Visual verification: completion popup shows glass tint (even though completion itself is still the old single-Static popup — the CSS lands for future use).

### Phase 2 — Path search worker
**Scope:** `path_search.py`, `PathSearchProvider` widget, threaded walker tests using a temp directory fixture, cancellation tests.
**Risk:** Medium — first threaded `@work` in the codebase; must verify `is_cancelled` semantics and message batching under load.
**Deliverable:** `PathSearchProvider` can be mounted in a test harness and emits `Batch` messages for a 10k-file tree. No UI integration yet.

### Phase 3 — Fuzzy ranker + virtualized completion list
**Scope:** `fuzzy.py`, `completion_list.py`, `VirtualCompletionList` widget, tests for `render_line` output, scroll math, and highlight movement. Stress test with 10k candidates.
**Risk:** Medium — `ScrollView.render_line` is load-bearing and easy to get wrong. Test must verify output Strip dimensions and scroll extent.
**Deliverable:** A standalone demo app mounting `VirtualCompletionList` with 10k items, keyboard nav, fuzzy filtering. No input integration yet.

### Phase 4 — Context dispatcher + `HermesInput` rewire
**Scope:** `completion_context.py`, `completion_overlay.py` (list-only variant — `CompletionOverlay.compose` yields `VirtualCompletionList` without the preview panel in this phase), replace `_update_autocomplete` in `HermesInput` with the dispatcher in §5.8.2, mount `PathSearchProvider` as a sibling in `HermesApp.compose` and `CompletionOverlay` directly above the input, wire the `Batch` message handler to update `items`, wire up/down delegation and Tab accept.
**Risk:** Medium-high — behavioral change to `HermesInput`. Existing slash-command tests must still pass. Must preserve `ChoiceOverlayState` interaction, history navigation, disabled-state key guard, and escape-interrupt semantics.
**Deliverable:** Typing `/h` shows slash completions; typing `@src/` walks the filesystem and shows fuzzy-ranked paths. Tab accepts. Up/down navigates list when visible, history when not. Escape dismisses the overlay; with no overlay, escape still interrupts the agent. All existing input tests green.

### Phase 5 — Ghost text via native `Suggester`
**Scope:** `history_suggester.py`, one-line `suggester=HistorySuggester(self)` in `HermesInput.__init__`, `input--suggestion` component-class tuning in `hermes.tcss`.
**Risk:** Low — Textual's `Input.suggester` is battle-tested; we're wiring a data source, not reimplementing behavior. No new bindings.
**Deliverable:** Typing a prefix of a prior history entry shows a dim italic suggestion in-place; right-arrow accepts (via Input's own `cursor_right` action, which already handles suggestion acceptance at EOL).

### Phase 6 — Preview panel
**Scope:** `preview_panel.py`, `highlighted_candidate` reactive on `HermesApp`, extend `CompletionOverlay.compose` to also yield `PreviewPanel` (the list-only variant from phase 4 grows its second child here), wire `VirtualCompletionList.watch_highlighted` → `HermesApp.highlighted_candidate` → `PreviewPanel.candidate`, threaded reader tests with cancellation, binary sniff tests.
**Risk:** Medium — file I/O on a thread, syntax highlighting cache behavior, layout split. The `CompletionOverlay` CSS already declares the 40/60 column split from phase 4 so layout doesn't change; only the `--slash-only` class transitions become meaningful when the preview exists.
**Deliverable:** Arrow-key navigation through path completions updates a live syntax-highlighted preview to the right of the list. Slash-context completions apply `--slash-only` and the preview is hidden.

## 8. Test plan

All TUI tests use `app.run_test()` with `@pytest.mark.asyncio` and the Pilot fixture, run via `pytest -o "addopts=" tests/tui/` (xdist serialization — see `tui-development` skill, test runner config).

### Phase 1 tests
- `test_skin_loader.py::test_semantic_fan_out` — `fg` in input maps to both `foreground` and `text` outputs.
- `test_skin_loader.py::test_raw_vars_win_on_conflict` — `vars: { primary: "..." }` beats semantic `accent`.
- `test_skin_loader.py::test_yaml_and_json_parity` — same file content in both formats yields identical dict.
- `test_skin_loader.py::test_invalid_top_level_raises` — top-level list raises `SkinError`.
- `test_skin_loader.py::test_glass_keys_preserved` — `glass-tint` passes through untouched (not in semantic map, not prefixed).
- `test_skin_loader.py::test_yaml_lazy_import` — JSON-only load does not import `yaml` (assert via `sys.modules`).
- `test_skin_loader.py::test_apply_skin_updates_css_vars` — mounted `HermesApp` with a stub child has updated CSS vars after `apply_skin(load_skin(path))`.

### Phase 2 tests
- `test_path_search.py::test_walker_finds_known_files` — tmp dir with 50 files; all appear in batches.
- `test_path_search.py::test_ignore_dirs_skipped` — `.git`, `node_modules` subtrees are not walked.
- `test_path_search.py::test_cancellation_on_new_query` — starting a second search cancels the first; first produces fewer batches than it would have.
- `test_path_search.py::test_batch_size_bounded` — no batch exceeds 512 items.
- `test_path_search.py::test_final_flag_set_once` — exactly one `Batch` with `final=True` per search.

### Phase 3 tests
- `test_fuzzy.py::test_empty_query_returns_all` — `fuzzy_rank("", items)` = `items[:limit]`.
- `test_fuzzy.py::test_consecutive_run_bonus` — `fuzzy_rank("abc", ["abcxyz", "axbxc"])` ranks `abcxyz` first.
- `test_fuzzy.py::test_word_boundary_bonus` — matches after `/` or `.` score higher.
- `test_fuzzy.py::test_match_spans_correct` — spans cover exactly the matched chars in order.
- `test_virtual_completion.py::test_render_line_in_viewport` — `render_line(0)` returns the first data row when `scroll_offset == (0, 0)`.
- `test_virtual_completion.py::test_render_line_respects_scroll` — after `scroll_offset = (0, 100)`, `render_line(0)` returns data row 100.
- `test_virtual_completion.py::test_10k_items_mounts_fast` — 10k items mount in <100ms (stress test; non-strict timing).
- `test_virtual_completion.py::test_highlight_scrolls_into_view` — setting `highlighted = 500` triggers `scroll_to_region`.
- `test_virtual_completion.py::test_fuzzy_bold_spans_rendered` — row with `match_spans` has the expected bold segments in the Strip.

### Phase 4 tests
- `test_completion_context.py::test_slash_only_at_start` — `/h` → `SLASH_COMMAND`; `foo /h` → `NATURAL`.
- `test_completion_context.py::test_path_at_token_boundary` — `@src` → `PATH_REF`; `foo@bar` → `NATURAL`.
- `test_completion_context.py::test_cursor_mid_value` — `detect_context("hello @s world", 8)` → `PATH_REF` with fragment `"s"`.
- `test_hermes_input.py::test_slash_still_works` — existing slash tests still pass after rewire.
- `test_hermes_input.py::test_path_completion_triggers_walker` — typing `@` causes `PathSearchProvider.search` call.
- `test_hermes_input.py::test_path_completion_populates_list` — `Batch` handler updates `VirtualCompletionList.items`.
- `test_hermes_input.py::test_stale_batch_dropped` — batch with mismatched `query` is ignored; the handler checks `_current_trigger.fragment` and drops.
- `test_hermes_input.py::test_tab_accepts_highlighted_path` — with list focused, `Tab` inserts `@path/to/file ` at trigger start and preserves surrounding text.
- `test_hermes_input.py::test_tab_accepts_highlighted_slash` — `Tab` on a `SlashCandidate` replaces value with `"<cmd> "`.
- `test_completion_overlay.py::test_overlay_hidden_during_choice_overlay` — setting `choice_overlay_active=True` hides the completion overlay and subsequent `/h` typing does NOT show it.
- `test_completion_overlay.py::test_overlay_slash_only_mode` — `SLASH_COMMAND` context applies `--slash-only` class (hides preview).
- `test_hermes_input.py::test_escape_dismisses_completion_only` — escape during active completion dismisses popup, doesn't interrupt agent.
- `test_hermes_input.py::test_enter_submits_as_typed_with_overlay_visible` — `/he` with completion visible + Enter → Submitted event with `value="/he"`, not `"/help"`. Overlay is dismissed as a side effect but the command is NOT auto-accepted.

### Phase 5 tests
- `test_history_suggester.py::test_prefix_match_from_history` — history `["git status"]`, value `"git s"` → `get_suggestion` returns `"git status"` (full value, per Suggester contract).
- `test_history_suggester.py::test_empty_value_returns_none` — `get_suggestion("")` returns `None`.
- `test_history_suggester.py::test_self_match_excluded` — exact-match entry is never returned as its own suggestion.
- `test_history_suggester.py::test_newest_wins` — history `["git status", "git show"]`, value `"git s"` → returns `"git show"` (most recent).
- `test_hermes_input.py::test_suggester_wired` — `HermesInput().suggester` is a `HistorySuggester` instance and tracks the input's `_history`.
- `test_hermes_input.py::test_right_arrow_accepts_native` — smoke test that Input's built-in right-arrow acceptance works once `_suggestion` is populated.
- `test_hermes_input.py::test_suggestion_not_saved_on_submit` — typing `git s` then `enter` saves `"git s"`, not the suggested value.

### Phase 6 tests
- `test_preview_panel.py::test_preview_loads_text_file` — setting `candidate` with a small .py path renders syntax-highlighted lines.
- `test_preview_panel.py::test_preview_clears_on_none` — `candidate = None` clears the log.
- `test_preview_panel.py::test_preview_bails_on_large_file` — file >128KB shows "(too large: ...)" message.
- `test_preview_panel.py::test_preview_detects_binary` — file with a NUL byte in first 4KiB shows "(binary file: ...)".
- `test_preview_panel.py::test_preview_handles_oserror` — unreadable file shows "(cannot read: ...)".
- `test_preview_panel.py::test_preview_cancellation` — rapid candidate changes only commit the last read's result.

### Performance tests (hard numeric targets — the competitive claim)

The "ink-killer" pitch is load-bearing; these tests turn the claim into a guarded number. All targets are soft on CI (warn, don't fail) but hard locally to catch regressions.

- `test_autocomplete_perf.py::test_10k_items_mount_under_150ms` — building + assigning a 10k-candidate tuple and reading back `virtual_size` completes in <150ms on a bare Pilot harness. (Mount cost, not frame cost.)
- `test_autocomplete_perf.py::test_render_line_under_1ms_per_row` — for a mounted 10k list, 200 successive `render_line` calls complete in <200ms (<1ms/row amortized). Directly tests the render path without paint.
- `test_autocomplete_perf.py::test_arrow_key_loop_under_16ms_median` — Pilot simulates 200 `down` keys on a 10k list; measure per-key duration from key event to `highlighted` watcher completion; median < 16.67ms (60fps budget). This is the competitive claim in code form.
- `test_autocomplete_perf.py::test_fuzzy_rank_under_5ms` — `fuzzy_rank("abc", 10000_candidates)` completes in <5ms (the headroom for running it on the event loop).
- `test_autocomplete_perf.py::test_path_walker_first_batch_under_50ms` — on a 1k-file tmp tree, the first `Batch` arrives within 50ms of `search()` call. (First-paint latency.)

CI gates these with `@pytest.mark.slow` + `pytest -m slow` in a perf job; unit-test job skips them. A `PERF_STRICT=1` env var promotes warnings to failures for local / release testing.

## 9. Open questions

1. **Path walk root.** Use `Path.cwd()` as the walker root by default, or the git-repo root (walking up for `.git`)? Cwd is simpler and matches user intuition in a terminal; repo root is more useful in deep subdirs. **Proposal:** Cwd for v1, add a `--complete-root` config key later.

2. **Fuzzy rank cutoff.** `limit=200` in `fuzzy_rank` keeps the virtualized list fast, but cuts off items with low scores. For `@` in a 10k-file repo, is 200 enough? **Proposal:** Start at 200, make it configurable via `hermes_cli/config.yaml`.

3. **Ghost text scope.** History-only, or also include path completions (e.g., ghost the rest of the top-ranked path candidate when the user is typing `@`)? Multi-source ghost complicates the UX. **Proposal:** History-only for v1, revisit after user feedback.

4. **Preview panel visibility.** Always visible when a path candidate is highlighted, or toggled by a key? Always-visible is easier but steals horizontal real estate in narrow terminals. **Proposal:** Auto-hide below 100 columns; key toggle (`ctrl+p`) to force.

5. **Skin file discovery.** Should `HermesApp` auto-load `~/.hermes/skin.yaml` at startup? Or require explicit `/skin load <path>` command? **Proposal:** Auto-load `~/.hermes/skin.{yaml,json}` if present, fall back to default.

6. **Competing `Tab` binding.** Browse mode already uses `Tab` / `Shift+Tab` to cycle ToolBlocks (see `tui-capabilities-roadmap.md`). `Tab` in input is also used to accept autocomplete. **Resolved: disjoint by focus.** Textual bindings only fire on a focused widget, and browse mode moves focus off `HermesInput` to the scrollback area, so the `HermesInput.BINDINGS` `tab` entry is inactive in browse mode — the `HermesApp`-level browse-mode binding handles Tab instead. Conversely, when `HermesInput` is focused and the overlay is hidden, `action_accept_autocomplete` is still the action that fires but returns early (same as today's `_autocomplete_items` empty-guard behavior); Tab is simply dead-keyed in that state, which matches existing pre-spec UX. No runtime collision introduced by this spec.

## 10. Constraints honored

- **Structural CSS in `DEFAULT_CSS`, visual in `hermes.tcss`** — every snippet above respects this split per `tui-development` skill.
- **`call_from_thread` only from threaded workers** — preview and path search use it; the fuzzy ranker runs synchronously on the event loop and doesn't.
- **`Text.from_markup` never bare `str`** in `render()`; `Static.update()` uses markup strings (documented exception).
- **`@work(thread=True)` for blocking I/O**, plain `@work` only on `async def` targets. The draft's `@work(...) def _compute_ghost(...)` was a decoration-time bug and has been removed by switching to native `Suggester`.
- **Native Textual APIs beat custom re-implementations.** Ghost text uses `Input.suggester`; completion acceptance uses Input's built-in `cursor_right` action.
- **`query_one(WidgetType)` everywhere** — no new widget attributes on `HermesApp` beyond `highlighted_candidate`.
- **Reactive mutable defaults use the factory form** (`reactive(tuple)` — verified: Textual unwraps callables as factories, `len(w.items)` returns 0 on init).
- **Cancellation uses `get_current_worker()`** from `textual.worker` — `WorkerManager` has no `.current` property; the draft's `self.app.workers.current` was wrong.
- **Stale-message guard at the handler** (`query` field check) — belt-and-suspenders on top of `exclusive=True` for the race window between walker cancellation and queued batches.
- **Tests use `pytest -o "addopts="`** to suppress xdist parallelism.
- **No `scrollbar-gutter: stable`** (unsupported Textual CSS).
- **`get_css_variables` keeps the `getattr` default** for the `super().__init__()` order-of-operations gotcha.
- **`Strip.extend_cell_length` BEFORE `Strip.crop`** in `render_line`, so selection backgrounds cover short rows without ragged gaps.
- **`Style(bgcolor="blue")` not `Style(bgcolor="on_blue")`** — the `on_` prefix is only valid for `Style.parse()`, not the constructor.
- **No custom right-arrow binding.** `Input.cursor_right` already accepts the suggestion at EOL; we rely on that rather than owning a priority binding.
- **`is_cancelled` checked at directory granularity, not per-file** — performance load-bearing.
- **`animate=False` on `scroll_to_region`** — performance load-bearing.
- **Completion overlay mounted once; visibility via CSS class** — dynamic mount would invalidate `VirtualCompletionList.virtual_size` and the scroll/highlight cache on every show.
- **`[\w-]` in `_SLASH_RE`**, not `\w` — slash commands like `/review-pr` contain hyphens.

## 11. Rationale — why this wins against Ink

Ink's hot loop: Node event loop → React reconcile → Yoga C++ layout → patched ANSI. Yoga is fast, but reconcile walks the virtual DOM in JS per frame. **Work per frame scales with data size.**

Textual's hot loop: asyncio → reactive dirty bit → `render_line(y)` pull per visible row → compositor line diff. **Work per frame scales with viewport size.**

Every feature in this spec is designed to stay inside that asymmetry:
- The virtualized completion list's `render_line(y)` only runs for visible rows.
- The preview panel's `RichLog` is line-level rendered.
- The path walker runs off-thread; its output is batched messages, not per-file.
- The fuzzy ranker runs on-loop because handoff cost exceeds execution cost at typical sizes.
- Ghost text is rendered by `Input` itself via the `Suggester` protocol — no extra widget, no tree re-mount, no layered Static.
- The overlay is mounted once with visibility toggled via a CSS class — zero layout cost when hidden, zero mount cost when shown.
- The skin engine uses `refresh_css()` — no widget rebuild.
- TCSS `tint` and alpha backgrounds are composited at the compositor level, not re-rendered.

None of these tricks are available to Ink without a ground-up rewrite below React. That's the structural reason we win — not microbenchmarks, but the axis of scaling.
