# Spec: Textual TUI Migration

**Status:** Implemented (2026-04-10) — 149 tests passing; autocomplete engine added 2026-04-11 bringing total to 280 tests  
**Priority:** P1  
**Depends on:** typewriter-streaming (implemented or dropped)  
**Textual version:** `>=1.0,<9.0` (current stable: 8.2.3, 2026-04-05)  
**Goal:** Replace the prompt_toolkit Application in `cli.py` with a Textual App, gaining guaranteed reactive rendering, a proper async event loop, and elimination of the StdoutProxy/sleep-as-sync hacks — while preserving every user-visible behaviour.

---

## 1. Problem

The current TUI is built on prompt_toolkit and exhibits several structural problems that grow worse as features are added.

### 1.1 StdoutProxy batching defeats animation guarantees

All background-thread output routes through `_cprint()` → `print_formatted_text(ANSI(...))` → StdoutProxy. StdoutProxy buffers writes and flushes them only when the renderer paints. A character written at t=0 and a character written at t=20 ms appear simultaneously if no paint cycle fires between them. The typewriter-streaming spec works around this with `sleep(char_delay_ms)` as a synchronisation primitive — probabilistic, not guaranteed, and fragile under CPU load.

### 1.2 Cursor-state fighting on partial lines

`print_formatted_text(end="")` writes a partial line via StdoutProxy. prompt_toolkit does not document or guarantee cursor position across `run_in_terminal` cycles when the write ends mid-line. The risk is low normally but rises during heavy streaming or when multiple widgets repaint simultaneously.

### 1.3 Threading complexity without an async backbone

Five daemon threads (spinner, process loop, agent, background tasks, voice) coordinate via `queue.Queue` objects and throttled `_app.invalidate()` calls. All callers must guard `hasattr(self, "_app") and self._app` before touching the application. The guard is repeated in at least 7 locations; a missing guard causes a silent no-op or AttributeError depending on timing.

### 1.4 Height and layout recalculation is manual

Every widget height is a Python lambda re-evaluated each render: `_input_height()`, `get_spinner_height()`, `get_hint_height()`. These functions replicate terminal-width math that Textual would handle automatically via CSS sizing.

### 1.5 Style system is stringly-typed

The 50+ style classes in `_tui_style_base` are plain dicts assembled by string concatenation. Skinning calls `self._app.style = PTStyle.from_dict(...)` at runtime, which can fail silently if the dict keys contain typos. Textual CSS files are parsed at startup and errors surface immediately.

---

## 2. Goals

1. Textual `App` subclass replaces prompt_toolkit `Application`; `app.run()` call in `cli.py:run()` routes to Textual.
2. All four modal overlays (clarify, approval, sudo, secret) and two persistent status widgets (HintBar with spinner, VoiceStatusBar) render as Textual widgets with reactive state.
3. The reasoning panel renders as a Textual `Widget` updated via `call_from_thread()` — no sleep-based synchronisation.
4. Agent streaming thread pushes output via `asyncio.Queue` consumed by a Textual worker; no StdoutProxy dependency.
5. `_cprint()` is preserved as a shim that routes to the new Textual output mechanism — all ~206 existing call sites continue to compile without change.
6. Status bar, input area (history, autocomplete, password masking), and image bar are feature-complete equivalents.
7. All existing key bindings function identically.
8. Single-query mode (no TUI) continues to work without instantiating a Textual App.
9. Skin/theme application at runtime works via Textual CSS variable injection.

---

## 3. Non-Goals

- **Rewriting the agent layer.** `agent/`, `tools/`, and all non-TUI code are untouched.
- **Porting to Textual's built-in Input widget immediately.** The existing autocomplete, history, and placeholder logic is complex; input is re-implemented as a custom `HermesInput` widget in step 5 of the implementation plan. Steps 1–4 ship a working TUI with a compatibility shim for the input area.
- **Dropping Python 3.10 support.** Textual supports Python ≥ 3.8; no version floor change.
- **Full async agent loop.** The agent runs in a `threading.Thread`; this spec does not convert it to a coroutine. Thread → Textual bridging via `call_from_thread()` is sufficient.
- **Pixel-perfect visual parity on first pass.** Minor layout differences (1-cell padding, colour rounding) are acceptable in the first implementation.

---

## 4. Design

### 4.1 High-level architecture

```
┌─────────────────────────────────────────────────────────┐
│  HermesApp(textual.App)                                 │
│                                                         │
│  ┌──────────────────────────────────────────────────┐   │
│  │  OutputPanel (ScrollableContainer)               │   │
│  │    ├── MessagePanel* (one per assistant turn)     │   │
│  │    │     ├── ReasoningPanel (display:none)        │   │
│  │    │     │     └── RichLog(markup=False)          │   │
│  │    │     └── ResponseContent (RichLog/Static)     │   │
│  │    └── LiveLineWidget ← in-progress streaming    │   │
│  ├──────────────────────────────────────────────────┤   │
│  │  OverlayLayer (Vertical)                         │   │
│  │    ├── ClarifyWidget   (display:none reactive)   │   │
│  │    ├── ApprovalWidget  (display:none reactive)   │   │
│  │    ├── SudoWidget      (display:none reactive)   │   │
│  │    └── SecretWidget    (display:none reactive)   │   │
│  ├──────────────────────────────────────────────────┤   │
│  │  HintBar (Static, reactive content)              │   │
│  ├──────────────────────────────────────────────────┤   │
│  │  ImageBar (Static, display:none reactive)        │   │
│  ├──────────────────────────────────────────────────┤   │
│  │  TitledRule ("⚕ Hermes", left-aligned)           │   │
│  ├──────────────────────────────────────────────────┤   │
│  │  InputArea (HermesInput)                         │   │
│  ├──────────────────────────────────────────────────┤   │
│  │  VoiceStatusBar (Static, display:none reactive)  │   │
│  ├──────────────────────────────────────────────────┤   │
│  │  StatusBar (Widget, height=1)                    │   │
│  └──────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────┘

**MessagePanel model:** Each assistant turn produces a `MessagePanel` inside `OutputPanel`. A `MessagePanel` groups a `ReasoningPanel` (hidden by default, shown when reasoning arrives) with response content. This keeps reasoning visually attached to the response it belongs to, and allows multiple reasoning+response pairs to coexist in the scrollback. The `RichLog` used for committed output lines lives inside `MessagePanel`'s response area, not as a bare child of `OutputPanel`.
```

### 4.2 Thread → App communication

All agent/spinner/background threads run outside the Textual event loop. They communicate via two mechanisms:

**A. Direct reactive mutation (simple scalar state)**

```python
# From any thread:
app.call_from_thread(setattr, app, "agent_running", True)
# or equivalently, if the setter is a method:
app.call_from_thread(app.set_agent_running, True)
```

`call_from_thread(fn, *args)` schedules `fn` on the event loop and returns immediately. Raises `RuntimeError` if called from the app's own thread or if the app is not running. The reactive `watch_` method fires on the next event loop iteration — guaranteed, no sleep needed.

> **Thread-safe queue writes:** The producer uses `loop.call_soon_threadsafe(queue.put_nowait, chunk)` where `loop` is the running event loop captured in `HermesApp.on_mount` (see §4.5). This is safe on all Python runtimes. A CPython-only shortcut (`queue.put_nowait(chunk)` directly, relying on GIL-atomic `deque.append`) is acceptable as a performance optimisation but is **not** the default.

**B. Async queue for streaming output (bounded)**

The output queue uses bounded backpressure to prevent unbounded memory growth when the agent produces faster than the UI renders (e.g., large tool output dumps):

```python
# Producer (agent thread — safe on all runtimes; see note above):
app._event_loop.call_soon_threadsafe(app._output_queue.put_nowait, chunk)

# Consumer (Textual worker, async).
# NOTE: @work requires explicit thread=True for threaded workers (all Textual >=1.0).
# This consumer is async, so thread=True is NOT needed here.
@work(exclusive=True)
async def _consume_output(self) -> None:
    panel = self.query_one(OutputPanel)
    while True:
        chunk = await self._output_queue.get()
        if chunk is None:
            panel.flush_live()
            continue  # ready for the next turn — do NOT break
        panel.live_line.append(chunk)
        panel.scroll_end(animate=False)
```

The queue is created with `asyncio.Queue(maxsize=4096)`. If the queue is full, `put_nowait` raises `QueueFull` — the `_cprint` shim catches this and drops the chunk (the UI is already 4096 chunks behind; dropping is preferable to unbounded memory growth). See §4.6.

This replaces the StdoutProxy + sleep pattern entirely.

### 4.3 OutputPanel, MessagePanel, and LiveLineWidget

`OutputPanel` is the main scrollable area. It contains zero or more `MessagePanel` widgets (one per assistant turn) and a single `LiveLineWidget` at the bottom for in-progress streaming.

Each `MessagePanel` groups a `ReasoningPanel` with a `RichLog` for response content. This keeps reasoning visually attached to the response it belongs to and allows multiple turns to coexist in scrollback.

`LiveLineWidget` holds the single in-progress streaming chunk. Once a line is committed (newline received), it moves into the current `MessagePanel`'s `RichLog`.

```python
from rich.text import Text  # Text.from_ansi strips escape codes into Rich styles

class LiveLineWidget(Widget):
    """Renders the current in-progress streaming chunk before it is committed."""

    _buf: reactive[str] = reactive("", repaint=True)

    def render(self) -> RenderResult:
        return Text.from_ansi(self._buf) if self._buf else Text("")

    def append(self, chunk: str) -> None:
        """Append chunk; commit complete lines to the current MessagePanel's RichLog."""
        self._buf += chunk
        if "\n" in self._buf:
            lines = self._buf.split("\n")
            log = self.app.query_one("#output-log", RichLog)
            for committed in lines[:-1]:
                log.write(Text.from_ansi(committed))
            self._buf = lines[-1]


class MessagePanel(Widget):
    """Groups a ReasoningPanel + response RichLog for one assistant turn.

    Created at the start of each turn and mounted into OutputPanel.
    """

    DEFAULT_CSS = """
    MessagePanel { height: auto; }
    """

    def compose(self) -> ComposeResult:
        yield ReasoningPanel()
        yield RichLog(markup=False, highlight=False, classes="response-log")


class OutputPanel(ScrollableContainer):
    """Scrollable output area containing message panels + live in-progress line."""

    DEFAULT_CSS = """
    OutputPanel { height: 1fr; overflow-y: auto; overflow-x: hidden; }
    LiveLineWidget { height: auto; }
    """

    def compose(self) -> ComposeResult:
        yield RichLog(markup=False, highlight=False, id="output-log")
        yield LiveLineWidget(id="live-line")

    @property
    def live_line(self) -> LiveLineWidget:
        return self.query_one(LiveLineWidget)

    def flush_live(self) -> None:
        """Commit any in-progress buffered line to RichLog (called on turn end)."""
        live = self.live_line
        if live._buf:
            self.query_one(RichLog).write(Text.from_ansi(live._buf))
            live._buf = ""
```

> **Note:** The current implementation still uses a single `RichLog` + `LiveLineWidget` inside `OutputPanel` (no `MessagePanel` yet). The `MessagePanel` model is the target architecture — it will be implemented when per-turn reasoning attachment is wired up. The interim approach (flat `RichLog` + sibling `ReasoningPanel`) works but loses reasoning-to-response association in scrollback.

**Why `Text.from_ansi`:** `_cprint` output carries raw ANSI escape sequences. Passing a raw ANSI string to `RichLog` with `markup=False` renders the escape bytes literally. `Text.from_ansi` converts them into Rich style spans, preserving colours while keeping the `RichLog` safe from markup injection.

Update `_consume_output` in `HermesApp` to use `query_one` (not the undefined `self.output_panel` attribute). The consumer uses `continue` (not `break`) on the `None` sentinel so it stays alive across turns:

```python
@work(exclusive=True)
async def _consume_output(self) -> None:
    panel = self.query_one(OutputPanel)
    while True:
        chunk = await self._output_queue.get()
        if chunk is None:
            panel.flush_live()   # commit any trailing partial line
            continue             # ready for the next turn
        panel.live_line.append(chunk)
        panel.scroll_end(animate=False)
```

### 4.4 Typed overlay state protocol

All overlay state is typed via dataclasses — not raw dicts. This catches key typos at write time instead of runtime `KeyError`:

```python
from __future__ import annotations
import queue
import time
from dataclasses import dataclass, field

@dataclass
class OverlayState:
    """Base for all timed overlay states."""
    deadline: float                           # time.monotonic() timestamp for auto-dismiss
    response_queue: queue.Queue = field(repr=False)  # put answer here to unblock agent thread

    @property
    def remaining(self) -> int:
        return max(0, int(self.deadline - time.monotonic()))

    @property
    def expired(self) -> bool:
        return time.monotonic() >= self.deadline


@dataclass
class ChoiceOverlayState(OverlayState):
    """State for overlays with selectable choices (clarify, approval)."""
    question: str = ""
    choices: list[str] = field(default_factory=list)
    selected: int = 0


@dataclass
class SecretOverlayState(OverlayState):
    """State for overlays with masked text input (sudo, secret)."""
    prompt: str = ""
```

Usage from the agent thread:
```python
state = ChoiceOverlayState(
    question="Allow tool execution?",
    choices=["approve", "deny"],
    selected=0,
    deadline=time.monotonic() + 30,
    response_queue=queue.Queue(),
)
app.call_from_thread(setattr, app, "approval_state", state)
answer = state.response_queue.get()  # blocks agent thread until user responds or timeout
```

### 4.5 Reactive state model

```python
class HermesApp(App):
    CSS_PATH = "hermes.tcss"

    # Replaces the flag + _invalidate() pattern
    agent_running:    reactive[bool]                       = reactive(False)
    command_running:  reactive[bool]                       = reactive(False)
    voice_mode:       reactive[bool]                       = reactive(False)
    voice_recording:  reactive[bool]                       = reactive(False)
    clarify_state:    reactive[ChoiceOverlayState | None]  = reactive(None)
    approval_state:   reactive[ChoiceOverlayState | None]  = reactive(None)
    sudo_state:       reactive[SecretOverlayState | None]  = reactive(None)
    secret_state:     reactive[SecretOverlayState | None]  = reactive(None)
    status_tokens:    reactive[int]                        = reactive(0)
    status_model:     reactive[str]                        = reactive("")
    status_duration:  reactive[float]                      = reactive(0.0)
    # NOTE: reactive(list) passes the type as a factory — avoids shared mutable default
    attached_images:  reactive[list]                       = reactive(list)
    # hint_text is NOT on HermesApp — HintBar.hint is the single source of truth.
    # _tick_spinner writes to query_one(HintBar).hint directly.

    _skin_vars: dict[str, str] = {}

    def __init__(self, cli: "ChatCLI") -> None:
        super().__init__()
        self.cli = cli
        # Bounded queue: prevents unbounded memory growth when agent produces
        # faster than UI renders. 4096 chunks ≈ ~1MB of text at ~256 bytes/chunk.
        self._output_queue: asyncio.Queue[str | None] = asyncio.Queue(maxsize=4096)
        self._spinner_idx = 0
        self._event_loop: asyncio.AbstractEventLoop | None = None  # set in on_mount

    def compose(self) -> ComposeResult:
        yield OutputPanel(id="output-panel")       # contains MessagePanel(s) + LiveLineWidget
        with Vertical(id="overlay-layer"):
            yield ClarifyWidget(id="clarify")
            yield ApprovalWidget(id="approval")
            yield SudoWidget(id="sudo")
            yield SecretWidget(id="secret")
        yield HintBar(id="hint-bar")
        yield ImageBar(id="image-bar")
        yield TitledRule(title="⚕ Hermes", id="input-rule")
        yield HermesInput(id="input-area")
        yield VoiceStatusBar(id="voice-status")
        yield StatusBar(id="status-bar")

    def on_mount(self) -> None:
        self._event_loop = asyncio.get_running_loop()
        self._consume_output()           # starts the @work consumer
        self.set_interval(0.1, self._tick_spinner)

    def watch_agent_running(self, value: bool) -> None:
        self.query_one("#input-area").disabled = value

    def watch_clarify_state(self, value: ChoiceOverlayState | None) -> None:
        self.query_one(ClarifyWidget).display = value is not None
        if value is not None:
            self.query_one(ClarifyWidget).update(value)

    def watch_approval_state(self, value: ChoiceOverlayState | None) -> None:
        self.query_one(ApprovalWidget).display = value is not None
        if value is not None:
            self.query_one(ApprovalWidget).update(value)

    def watch_sudo_state(self, value: SecretOverlayState | None) -> None:
        self.query_one(SudoWidget).display = value is not None
        if value is not None:
            self.query_one(SudoWidget).update(value)

    def watch_secret_state(self, value: SecretOverlayState | None) -> None:
        self.query_one(SecretWidget).display = value is not None
        if value is not None:
            self.query_one(SecretWidget).update(value)

    def watch_voice_mode(self, value: bool) -> None:
        self.query_one(VoiceStatusBar).set_class(value, "active")

    def watch_voice_recording(self, value: bool) -> None:
        bar = self.query_one(VoiceStatusBar)
        if value:
            bar.update_status("● REC")
        elif self.voice_mode:
            bar.update_status("🎤 Voice mode")
        # If voice_mode is also False, watch_voice_mode hides the bar entirely.

    def watch_attached_images(self, value: list) -> None:
        self.query_one(ImageBar).update_images(value)
```

**State types** for all four overlays are defined as typed dataclasses in §4.4. Summary:

- `ChoiceOverlayState` — used by `clarify_state` and `approval_state` (question, choices, selected, deadline, response_queue)
- `SecretOverlayState` — used by `sudo_state` and `secret_state` (prompt, deadline, response_queue)

Both inherit from `OverlayState` which provides `remaining` (seconds left) and `expired` (bool) properties.

Every `_invalidate()` call site in `cli.py` is replaced by a `call_from_thread` that sets one of these reactives. The `watch_` method fires synchronously on the event loop — no interval, no throttle, no guard needed.

### 4.6 `_cprint()` shim

The shim preserves all ~206 call sites without change:

```python
# cli.py — replaces current _cprint (cli.py:1170)
# Module-level reference; set in run(), cleared in finally block
_hermes_app: "HermesApp | None" = None

def _cprint(text: str) -> None:
    """Route ANSI text to Textual output panel from any thread."""
    app = _hermes_app
    if app is not None and app._event_loop is not None:
        try:
            app._event_loop.call_soon_threadsafe(app._output_queue.put_nowait, text)
        except asyncio.QueueFull:
            # Backpressure: UI is 4096 chunks behind — drop rather than OOM.
            # This is a recoverable condition; the UI will catch up.
            pass
        except RuntimeError:
            # Event loop closed or not yet started — fall through to stdout
            sys.stdout.write(text)
    else:
        # Single-query / no-TUI mode: fall through to stdout
        sys.stdout.write(text)
```

**Lifecycle of `_hermes_app`:**

```python
# In cli.py:run() — the only TUI entry point
def run(self, ...):
    global _hermes_app
    app = HermesApp(cli=self)
    _hermes_app = app
    try:
        app.run()
    finally:
        _hermes_app = None   # clear before any atexit handlers fire
```

The `is not None` guard is the single replacement for every `hasattr(self, "_app") and self._app` guard currently scattered through the codebase.

### 4.7 ReasoningPanel widget

`ReasoningPanel` lives **inside** each `MessagePanel` (see §4.3). It is hidden by default and toggled visible when reasoning output arrives for that turn. This keeps reasoning visually attached to the response it belongs to.

```python
class ReasoningPanel(Widget):
    """Scrollable reasoning display with bordered header.

    Lives inside a MessagePanel — one per assistant turn.
    Hidden by default; shown when reasoning arrives.
    """

    DEFAULT_CSS = """
    ReasoningPanel {
        display: none;
        border: round $primary-darken-2;
        height: auto;
        max-height: 12;
        overflow-y: auto;
    }
    ReasoningPanel.visible {
        display: block;
    }
    """

    def compose(self) -> ComposeResult:
        # markup=False: reasoning deltas are plain text. Header styling uses Text.from_markup().
        yield RichLog(markup=False, highlight=False, id="reasoning-log")

    def open_box(self, title: str) -> None:
        self.add_class("visible")
        # Use Text.from_markup() for styled header — RichLog.write() does not accept a markup kwarg.
        self.query_one("#reasoning-log").write(Text.from_markup(f"[dim]─ {title} ─[/dim]"))

    def append_delta(self, text: str) -> None:
        # Plain string is safe with markup=False; no markup kwarg exists on write().
        self.query_one("#reasoning-log").write(text)

    def close_box(self) -> None:
        self.remove_class("visible")
        self.query_one("#reasoning-log").clear()
```

The streaming thread calls these methods via `call_from_thread` (this is correct for ReasoningPanel — unlike `_cprint`'s queue-based path, these are infrequent discrete calls, not high-throughput streaming).

Error boundary: `query_one()` raises `NoMatches` if the widget was removed (e.g., during teardown). The helper wraps the query + call in a try/except:

```python
# hermes_cli/tui/app.py — helper for safe cross-thread widget calls
from textual.css.query import NoMatches

def _safe_widget_call(app: "HermesApp", widget_type: type, method: str, *args) -> None:
    """Query a widget and call a method on it, swallowing NoMatches during teardown."""
    try:
        getattr(app.query_one(widget_type), method)(*args)
    except NoMatches:
        pass  # widget removed during teardown — safe to ignore

# Replaces _cprint calls in _stream_reasoning_delta / _close_reasoning_box.
# IMPORTANT: query_one must also run on the event loop — the DOM is owned by
# the event loop thread. call_from_thread ensures both the query and the
# method call execute on the event loop:
app.call_from_thread(_safe_widget_call, app, ReasoningPanel, "open_box", "Reasoning")
app.call_from_thread(_safe_widget_call, app, ReasoningPanel, "append_delta", delta)
app.call_from_thread(_safe_widget_call, app, ReasoningPanel, "close_box")
```

`self._reasoning_shown_this_turn` is **not** migrated into the widget. It is a turn-scoped flag on `ChatCLI` that prevents duplicate reasoning when the agent calls tools mid-turn and `_stream_reasoning_delta` is re-entered. It stays on the controller and is reset at the start of each user turn, as today.

### 4.8 Modal overlay widgets

All four modals share countdown logic via `CountdownMixin`, eliminating the copy-paste pattern:

```python
class CountdownMixin:
    """Shared countdown logic for timed overlays.
    
    Subclasses must define:
      - _state_attr: str — the HermesApp reactive attribute name (e.g., "clarify_state")
      - _timeout_response: Any — value to put on response_queue on expiry (e.g., None, "deny")
      - A Static with id="{prefix}-countdown" in compose()
    """
    _state_attr: str
    _timeout_response: object = None
    _countdown_prefix: str = ""  # set by subclass, used for countdown widget ID

    def _start_countdown(self) -> None:
        """Call from on_mount(). Starts the 1-second tick timer."""
        self.set_interval(1.0, self._tick_countdown)

    def _tick_countdown(self) -> None:
        state: OverlayState | None = getattr(self.app, self._state_attr)
        if state is None:
            return
        countdown_id = f"#{self._countdown_prefix}-countdown"
        self.query_one(countdown_id, Static).update(f"[dim]({state.remaining}s)[/dim]")
        if state.expired:
            self._resolve_timeout(state)

    def _resolve_timeout(self, state: OverlayState) -> None:
        """Put timeout response on queue and clear state. Runs on event loop."""
        state.response_queue.put(self._timeout_response)
        # _tick_countdown runs on the event loop (set_interval callback) —
        # direct mutation is correct here; call_from_thread would be wrong.
        setattr(self.app, self._state_attr, None)
```

**ClarifyWidget** — choice overlay with countdown:

```python
class ClarifyWidget(CountdownMixin, Widget):
    _state_attr = "clarify_state"
    _timeout_response = None
    _countdown_prefix = "clarify"

    DEFAULT_CSS = """
    ClarifyWidget { display: none; border: round $warning; padding: 1 2; }
    """

    def compose(self) -> ComposeResult:
        yield Static("", id="clarify-question")
        yield Static("", id="clarify-choices")
        yield Static("", id="clarify-countdown")

    def on_mount(self) -> None:
        self._start_countdown()

    def update(self, state: ChoiceOverlayState) -> None:
        """Populate content from typed state and make visible."""
        self.display = True
        self.query_one("#clarify-question", Static).update(state.question)
        choices_markup = "\n".join(
            f"[bold]→[/bold] {c}" if i == state.selected else f"  {c}"
            for i, c in enumerate(state.choices)
        )
        self.query_one("#clarify-choices", Static).update(choices_markup)

    def hide(self) -> None:
        self.display = False
```

**ApprovalWidget** — choice overlay with "deny" timeout:

```python
class ApprovalWidget(CountdownMixin, Widget):
    _state_attr = "approval_state"
    _timeout_response = "deny"
    _countdown_prefix = "approval"

    DEFAULT_CSS = """
    ApprovalWidget { display: none; border: round $error; padding: 1 2; }
    """

    def compose(self) -> ComposeResult:
        yield Static("", id="approval-question")
        yield Static("", id="approval-choices")
        yield Static("", id="approval-countdown")

    def on_mount(self) -> None:
        self._start_countdown()

    def update(self, state: ChoiceOverlayState) -> None:
        self.display = True
        self.query_one("#approval-question", Static).update(state.question)
        choices_markup = "\n".join(
            f"[bold]→[/bold] {c}" if i == state.selected else f"  {c}"
            for i, c in enumerate(state.choices)
        )
        self.query_one("#approval-choices", Static).update(choices_markup)

    def hide(self) -> None:
        self.display = False
```

**SudoWidget** and **SecretWidget** — both use `CountdownMixin` and require masked `Input` for credential capture:

```python
class SudoWidget(CountdownMixin, Widget):
    _state_attr = "sudo_state"
    _timeout_response = None
    _countdown_prefix = "sudo"

    DEFAULT_CSS = """
    SudoWidget { display: none; border: round $warning; padding: 1 2; }
    """

    def compose(self) -> ComposeResult:
        yield Static("", id="sudo-prompt")
        yield Input(password=True, placeholder="sudo password", id="sudo-input")
        yield Static("", id="sudo-countdown")

    def on_mount(self) -> None:
        self._start_countdown()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """User pressed Enter in the password field."""
        state = self.app.sudo_state
        if state is None:
            return
        state.response_queue.put(event.value)
        self.app.sudo_state = None

    def update(self, state: SecretOverlayState) -> None:
        self.display = True
        self.query_one("#sudo-prompt", Static).update(state.prompt)
        self.query_one("#sudo-input", Input).clear()
        self.query_one("#sudo-input", Input).focus()

    def hide(self) -> None:
        self.display = False


class SecretWidget(CountdownMixin, Widget):
    """Captures a secret value (API key, token, etc.) with masked input."""
    _state_attr = "secret_state"
    _timeout_response = None
    _countdown_prefix = "secret"

    DEFAULT_CSS = """
    SecretWidget { display: none; border: round $warning; padding: 1 2; }
    """

    def compose(self) -> ComposeResult:
        yield Static("", id="secret-prompt")
        yield Input(password=True, placeholder="enter secret value", id="secret-input")
        yield Static("", id="secret-countdown")

    def on_mount(self) -> None:
        self._start_countdown()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """User pressed Enter in the secret field."""
        state = self.app.secret_state
        if state is None:
            return
        state.response_queue.put(event.value)
        self.app.secret_state = None

    def update(self, state: SecretOverlayState) -> None:
        self.display = True
        self.query_one("#secret-prompt", Static).update(state.prompt)
        self.query_one("#secret-input", Input).clear()
        self.query_one("#secret-input", Input).focus()

    def hide(self) -> None:
        self.display = False
```

State transitions still go through `queue.Queue` response queues (same as today); only the display layer changes.

### 4.9 Input area

Textual's built-in `Input` widget does not support: file-history auto-suggest, slash-command completer, placeholder processor, or password masking with a toggle. Two options:

**Option A (fragile):** Keep prompt_toolkit's `TextArea` embedded inside Textual via a custom `Widget` that spawns a minimal PT PromptSession in a thread and blits its output into a Textual region. This creates competing event loops (PT's asyncio event loop vs. Textual's) and is unsupported by either library.

**Option B (correct):** Implement `HermesInput(Widget)` that owns a plain content model and re-implements:
- History: backed by the existing `~/.hermes/.hermes_history` file via `prompt_toolkit.history.FileHistory` read directly (no PT runtime or event loop needed — FileHistory is pure file I/O)
- Autocomplete: custom `on_key` handler populating a `ListView` popup
- Placeholder: conditional `Static` overlay shown when content is empty
- Password masking: reactive `masked: bool` that replaces display chars with `●`

**Decision: Option B.** Option A creates competing event loops — a maintenance trap. Option B is more code but correctly owned.

The `HermesInput` widget is a **separate deliverable** (see Implementation Plan step 5). In the interim (steps 1–4), the input row is rendered as a minimal `TextArea` from Textual's standard library with history disabled; full feature parity lands in step 5.

### 4.10 Spinner and hint bar

```python
class HintBar(Static):
    """Single-line hint / countdown display below the overlay layer."""

    DEFAULT_CSS = "HintBar { height: 1; }"

    hint: reactive[str] = reactive("")

    def watch_hint(self, value: str) -> None:
        self.update(value)
```

The existing spinner daemon thread is replaced by a Textual `set_interval` timer:

```python
# In HermesApp — _spinner_idx is initialized in __init__; on_mount starts the timer.
# self.set_interval(0.1, self._tick_spinner)  — already in on_mount (see §4.5)

def _tick_spinner(self) -> None:
    # set_interval callbacks must not be async unless they contain await expressions.
    # _COMMAND_SPINNER_FRAMES is the module-level list in cli.py (set at line 163,
    # overridable via config/skin). _build_hint_text() is a new HermesApp method
    # that extracts the logic currently inside the get_hint_text() closure (cli.py:8258):
    # it reads clarify/approval/sudo deadline countdowns and returns a hint string.
    if self.agent_running or self.command_running:
        self._spinner_idx = (self._spinner_idx + 1) % len(_COMMAND_SPINNER_FRAMES)
        self.query_one(HintBar).hint = _COMMAND_SPINNER_FRAMES[self._spinner_idx] + self._build_hint_text()
```

No daemon thread, no `_invalidate()`, no sleep.

`_build_hint_text()` extracts the logic currently inside the `get_hint_text()` closure (cli.py:8258). It reads overlay deadline countdowns and assembles a context-dependent hint string:

```python
def _build_hint_text(self) -> str:
    """Build the hint suffix shown beside the spinner.

    Reads overlay deadlines and agent state to assemble context hints
    (e.g. " — waiting for approval (12s)"). This replaces the inline
    logic in the get_hint_text() closure (cli.py:8258).
    """
    parts: list[str] = []
    for label, state_attr in [
        ("approval", "approval_state"),
        ("clarify", "clarify_state"),
        ("sudo", "sudo_state"),
        ("secret", "secret_state"),
    ]:
        state = getattr(self, state_attr)
        if state is not None:
            parts.append(f" — waiting for {label} ({state.remaining}s)")
    return "".join(parts)
```

### 4.11 Voice status bar

`VoiceStatusBar` replaces the existing `voice_status_bar = ConditionalContainer(...)` (cli.py:8551). It is a persistent status widget, not a modal overlay.

```python
class VoiceStatusBar(Widget):
    DEFAULT_CSS = """
    VoiceStatusBar { display: none; height: 1; color: $error; }
    VoiceStatusBar.active { display: block; }
    """

    def compose(self) -> ComposeResult:
        yield Static("", id="voice-status-text")

    def update_status(self, text: str) -> None:
        self.query_one("#voice-status-text", Static).update(text)
```

The `HermesApp.watch_voice_mode` and `watch_voice_recording` reactives drive the `active` CSS class and update the status text ("● REC", "◉ Transcribing...", "🎤 Voice mode...").

### 4.12 Image bar

`ImageBar` displays the list of attached image filenames. It is hidden when no images are attached.

```python
class ImageBar(Static):
    """Displays attached image filenames; hidden when empty."""

    DEFAULT_CSS = """
    ImageBar { display: none; height: auto; color: $text-muted; padding: 0 1; }
    """

    def update_images(self, images: list) -> None:
        """Update the displayed image list and toggle visibility."""
        if images:
            self.display = True
            names = ", ".join(getattr(img, "name", str(img)) for img in images)
            self.update(f"📎 {names}")
        else:
            self.display = False
            self.update("")
```

The `watch_attached_images` watcher in `HermesApp` calls `bar.update_images(value)` (not `bar.update(value)` — `Static.update()` takes a `str`, not a `list`):

```python
def watch_attached_images(self, value: list) -> None:
    self.query_one(ImageBar).update_images(value)
```

### 4.13 Status bar (widget)

> **CSS precedence rule:** `DEFAULT_CSS` on widget classes defines structural defaults (display, height, overflow) that the widget needs to function. The external `hermes.tcss` file holds cosmetic rules (colours, margins, padding) that skins may override. Textual's precedence order is: `DEFAULT_CSS` < `CSS` class variable < external `.tcss` < inline styles. Keep structural properties in `DEFAULT_CSS` and visual properties in `hermes.tcss` to avoid precedence surprises.

```python
class StatusBar(Widget):
    DEFAULT_CSS = "StatusBar { height: 1; dock: bottom; }"

    def render(self) -> RenderResult:
        # Reads directly from the App's reactives — no duplicated state.
        # Build a Text object explicitly: returning a raw f-string with [dim]...[/dim]
        # does NOT parse as Rich markup — Widget.render() treats plain str as literal text.
        app = self.app
        t = Text()
        t.append(app.status_model, style="dim")
        t.append(f"  {app.status_tokens} tok  {app.status_duration:.1f}s")
        return t
```

`StatusBar` reads `status_tokens`, `status_model`, and `status_duration` from `HermesApp` directly — no duplicated reactive fields on the widget itself. All three must be watched so any change triggers a re-render:

```python
def on_mount(self) -> None:
    self.watch(self.app, "status_tokens",  self.refresh)
    self.watch(self.app, "status_model",   self.refresh)
    self.watch(self.app, "status_duration", self.refresh)
```

(`RenderResult` is imported from `textual.app`, not `textual.widget` or `rich.console.RenderableType`.)

### 4.14 CSS theme file

```tcss
/* hermes_cli/tui/hermes.tcss
 *
 * This file holds VISUAL properties (colours, margins, padding) only.
 * Structural properties (height, overflow, display, dock) belong in
 * each widget's DEFAULT_CSS — see CSS precedence rule in §4.13.
 */
HermesApp {
    background: $background;
}
/* OutputPanel structural rules (height, overflow) are in DEFAULT_CSS — not duplicated here. */
ReasoningPanel {
    margin: 0 1;
}
#input-rule {
    color: $primary-darken-3;
}
HintBar {
    color: $text-muted;
}
StatusBar {
    background: $primary-darken-3;
    color: $text;
    padding: 0 1;
}
ClarifyWidget, ApprovalWidget, SudoWidget, SecretWidget {
    margin: 0 1;
}
```

Dynamic skin application uses Textual's `get_css_variables()` hook, which allows subclasses to inject additional CSS variables into the stylesheet resolver:

```python
# HermesApp
_skin_vars: dict[str, str] = {}

def get_css_variables(self) -> dict[str, str]:
    """Merge runtime skin overrides into Textual's CSS variable resolution.
    
    Confirmed stable: `App.get_css_variables() -> dict[str, str]` is unchanged
    from Textual 1.0 through 8.x. Textual auto-generates CSS variables from
    11 base theme colors (primary, secondary, accent, etc.).
    """
    return {**super().get_css_variables(), **self._skin_vars}

def apply_skin(self, skin_vars: dict[str, str]) -> None:
    """Apply a skin dict as CSS variable overrides. Safe to call via call_from_thread."""
    self._skin_vars = skin_vars
    self.refresh_css()
```

This replaces `self._app.style = PTStyle.from_dict(...)`. Skin keys must be valid Textual CSS variable names (e.g., `"primary"`, `"background"`).

### 4.15 Single-query mode (no TUI)

`cli.py:chat()` is called directly without `run()` in single-query mode. Because `_hermes_app` is never set, all `_cprint` calls fall through to stdout — identical behaviour to today. No `HermesApp` is instantiated.

---

### 4.16 File Picker Overlay (@ context attachment)

`FilePickerOverlay` is a compact, keyboard-driven file browser that appears above the input separator when the user types `@` in `HermesInput`. It supersedes the prompt_toolkit `CompletionsMenu` / `_path_completions` path, providing directory traversal, fuzzy filtering, multi-select, and inline token insertion — all within the existing visual language.

#### Layout contract

```
┌──────────────────────────────────────────────────────────────┐
│  OutputPanel                                                 │
│  ...                                                         │
├── file ──────────────── hermes_cli/ ──────────── 1 selected ─┤  ← two-tone header
│  ▌ .. (parent)                                               │  ← parent nav, dim
│  ▌ ▶ tests/                                                  │  ← directory, ▶ glyph
│  ▌ ● widgets.py                                   14.2 KB    │  ← selected (●, $primary)
│  ▌   app.py                                        8.7 KB    │  ← cursor row, reverse
│  ▌   hermes.tcss                                   1.1 KB    │
│  ▌   input_widget.py                              12.1 KB    │
├── ● hermes_cli/widgets.py ───────────────────────────────────┤  ← selection chip bar
│  ── ⚕ Hermes ─────────────────────────────────────────────── │  ← TitledRule (unchanged)
│  ❯ @widget█                                                  │  ← HermesInput (query mirror)
│  [↑↓] nav  [spc] sel  [tab] enter dir  [↵] attach  [esc] ✕  │  ← HintBar key guide
└──────────────────────────────────────────────────────────────┘
```

The picker sits between `ImageBar` and `TitledRule` in the layout stack — no floating layer, no z-index fighting. When hidden its height is zero; when visible it expands up to 14 rows, pushing nothing below it (the input area is always the bottom anchor).

#### FileEntry model

```python
# hermes_cli/tui/widgets.py — alongside other widget definitions
from dataclasses import dataclass
from pathlib import Path
from rich.markup import escape as rich_escape   # used by _update_header / _update_selection_bar

@dataclass(frozen=True)
class FileEntry:
    path: Path
    is_dir: bool
    size_bytes: int | None = None   # None for directories

    @property
    def display_name(self) -> str:
        return (self.path.name + "/") if self.is_dir else self.path.name

    @property
    def size_label(self) -> str:
        if self.is_dir:
            return "        "
        b = self.size_bytes or 0
        if b < 1024:        return f"  {b} B"
        if b < 1_048_576:   return f"{b/1024:5.1f} KB"
        return                     f"{b/1_048_576:5.1f} MB"

    @property
    def glyph(self) -> str:
        """Directory indicator glyph used by _build_entry_text."""
        return "▶" if self.is_dir else " "
```

#### Widget structure

`FilePickerOverlay` uses `compose()` (composite widget — not `render()`):

```python
class FilePickerOverlay(Widget):
    """Keyboard-driven file browser triggered by @ in HermesInput.

    Sits between ImageBar and TitledRule in the layout stack.
    Steals focus when open; returns focus to HermesInput on confirm/cancel.
    """

    DEFAULT_CSS = """
    FilePickerOverlay {
        display: none;
        height: auto;
        max-height: 14;
    }
    FilePickerOverlay.visible {
        display: block;
    }
    #picker-list {
        height: auto;
        max-height: 10;
        overflow-y: auto;
        overflow-x: hidden;
    }
    #picker-selection {
        display: none;
    }
    """

    # All instance state initialised in __init__ — no class-level mutable defaults.
    # (class-level = would be shared across all instances of the widget)
    _cwd: Path
    _query: str
    _entries: list[FileEntry]
    _highlight: int
    _selected: set[Path]
    _insert_pos: int

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._cwd = Path(".").resolve()
        self._query = ""
        self._entries = []
        self._highlight = 0
        self._selected = set()
        self._insert_pos = 0

    def compose(self) -> ComposeResult:
        yield Static("", id="picker-header")     # two-tone rule with path + count
        yield ListView(id="picker-list")          # one ListItem per FileEntry
        yield Static("", id="picker-selection")  # selection chip bar (hidden when empty)

    def open(self, cwd: Path, insert_pos: int) -> None:
        """Populate entries, show the overlay, and steal focus.

        Called directly from HermesInput.on_key (not from watch_file_picker_active —
        the watcher only handles close because open() requires cwd + insert_pos that
        the watcher cannot know).
        """
        self._cwd = cwd.resolve()
        self._insert_pos = insert_pos
        self._selected = set()
        self._query = ""
        self._highlight = 0
        self._refresh_entries()
        self.add_class("visible")
        self.focus()

    def close(self) -> None:
        """Remove visible class, clear list, return focus to HermesInput."""
        self.remove_class("visible")
        self._selected = set()
        try:
            self.query_one("#picker-list", ListView).clear()
        except NoMatches:
            pass
        try:
            self.app.query_one(HermesInput).focus()
        except NoMatches:
            pass
```

#### Directory loading

```python
    def _load_entries(self, directory: Path, query: str) -> list[FileEntry]:
        """Return sorted FileEntry list for directory, filtered by query.

        Sort order: directories first (alpha), then files (alpha).
        Filter: case-insensitive substring match when query is non-empty.
        Hidden files excluded unless query starts with '.'.
        """
        try:
            children = sorted(
                directory.iterdir(),
                key=lambda p: (not p.is_dir(), p.name.lower()),
            )
        except OSError:
            # Covers PermissionError, FileNotFoundError, NFS timeouts, broken
            # symlinks, and any other IO failure — return empty list so the
            # overlay stays open without crashing.
            return []

        show_hidden = query.startswith(".")
        entries: list[FileEntry] = []
        q_lower = query.lower()

        for child in children:
            if not show_hidden and child.name.startswith("."):
                continue
            if q_lower and q_lower not in child.name.lower():
                continue
            size = None
            if child.is_file():
                try:
                    size = child.stat().st_size
                except OSError:
                    size = 0
            entries.append(FileEntry(path=child, is_dir=child.is_dir(), size_bytes=size))

        return entries
```

#### Entry rendering

Each entry row is a `ListItem` containing a `Static` whose content is a `Text` object built with `Text()` and styled via `.append()` and `.stylize()` calls. The method never returns a plain `str` — consistent with the Widget.render() rule that plain strings are literal text.

```python
    def _build_entry_text(self, entry: FileEntry, selected: bool, highlighted: bool) -> Text:
        """Build a styled Text object for one file entry row.

        Format:  ▌ [●|▶|·] name ················ size_label
        Columns: gutter(2) indicator(2) name(fills) size(10 right-aligned)

        Note: overflow/no_wrap are NOT Text constructor kwargs (they are render-time
        console properties). Overflow is handled by overflow-x: hidden in DEFAULT_CSS.
        Text() takes no layout kwargs.
        """
        t = Text()

        # Left gutter — dim vertical mark matching ReasoningPanel style
        t.append("▌ ", style="dim")

        # Selection / directory indicator — use entry.glyph for dirs
        if selected:
            t.append("● ", style="bold")          # $primary applied via CSS on the widget
        else:
            t.append(entry.glyph + " ", style="dim" if entry.is_dir else "")

        # Name — fuzzy-matched characters highlighted in accent colour
        t.append_text(self._highlight_matches(entry.display_name, self._query))

        # Right-aligned size label (blank for dirs)
        label = entry.size_label
        if label.strip():
            t.append(label.rjust(10), style="dim")

        # Invert entire row when highlighted (cursor)
        if highlighted:
            t.stylize("reverse")

        return t

    def _highlight_matches(self, name: str, query: str) -> Text:
        """Return Text with query characters bolded (sequential char match)."""
        if not query:
            return Text(name)
        t = Text()
        q = query.lower()
        n = name.lower()
        j = 0
        for i, ch in enumerate(name):
            if j < len(q) and n[i] == q[j]:
                t.append(ch, style="bold")
                j += 1
            else:
                t.append(ch)
        return t
```

#### Header rule

`picker-header` mirrors the `TitledRule` two-tone style — dim rule, bold path segment, dim count:

```python
    def _update_header(self) -> None:
        try:
            rel = self._cwd.relative_to(Path.cwd())
        except ValueError:
            rel = self._cwd
        # rich_escape prevents filenames containing '[' or ']' from being
        # misinterpreted as Rich markup tags by Static.update().
        path_str = rich_escape(str(rel) + "/")
        sel_count = len(self._selected)
        sel_str = f"  {sel_count} selected" if sel_count else ""
        markup = (
            f"[dim]── file ─────── [/dim]"
            f"[bold]{path_str}[/bold]"
            f"[dim]{sel_str} ──[/dim]"
        )
        try:
            self.query_one("#picker-header", Static).update(markup)
        except NoMatches:
            pass
```

#### Selection chip bar

Shown below the entry list when `_selected` is non-empty. Format mirrors the existing TitledRule two-tone style with selected filenames as inline chips:

```
── ● widgets.py  ● tests/ ────────────────────────────────────────
```

```python
    def _update_selection_bar(self) -> None:
        try:
            sel_widget = self.query_one("#picker-selection", Static)
        except NoMatches:
            return
        if not self._selected:
            sel_widget.display = False
            return
        sel_widget.display = True
        # rich_escape each filename — names with '['/']' would corrupt markup.
        chips = "  ".join(
            f"● {rich_escape(p.name)}"
            for p in sorted(self._selected, key=lambda p: p.name)
        )
        sel_widget.update(f"[dim]── [/dim]{chips}[dim] ──[/dim]")
```

#### Internal list refresh

```python
    def _refresh_entries(self) -> None:
        """Reload directory, rebuild ListView, update header. Called on any state change."""
        self._entries = self._load_entries(self._cwd, self._query)
        self._highlight = min(self._highlight, max(0, len(self._entries) - 1))

        try:
            lv = self.query_one("#picker-list", ListView)
        except NoMatches:
            return

        lv.clear()
        for i, entry in enumerate(self._entries):
            selected = entry.path in self._selected
            highlighted = i == self._highlight
            text = self._build_entry_text(entry, selected, highlighted)
            item = ListItem(Static(text))
            lv.append(item)

        self._update_header()
        self._update_selection_bar()

    def _refresh_list(self) -> None:
        """Redraw existing ListView rows in place (highlight or selection changed).

        Does NOT reload entries from disk and does NOT update the header. Callers
        that change _selected must call _update_header() separately if the selection
        count displayed in the header needs to reflect the change (see _toggle_selection).
        Use _refresh_entries() when the directory or query has changed.
        """
        try:
            lv = self.query_one("#picker-list", ListView)
        except NoMatches:
            return
        items = list(lv.query(ListItem))
        for i, item in enumerate(items):
            if i >= len(self._entries):
                break
            entry = self._entries[i]
            selected = entry.path in self._selected
            highlighted = i == self._highlight
            text = self._build_entry_text(entry, selected, highlighted)
            try:
                item.query_one(Static).update(text)
            except NoMatches:
                pass
        self._update_selection_bar()
```

#### Keyboard handling

`on_key` owns all navigation within the overlay. Printable characters extend the filter query. `Backspace` contracts it or navigates to the parent directory.

```python
    def on_key(self, event: Key) -> None:
        match event.key:
            case "up":
                if self._entries:
                    self._highlight = max(0, self._highlight - 1)
                    self._refresh_list()
                event.stop()

            case "down":
                # Guard: if _entries is empty len()-1 == -1; min(-1, n) would set
                # _highlight = -1, making subsequent _entries[-1] silently wrong.
                if self._entries:
                    self._highlight = min(len(self._entries) - 1, self._highlight + 1)
                    self._refresh_list()
                event.stop()

            case "space":
                self._toggle_selection()
                event.stop()

            case "tab":
                self._enter_or_complete()
                event.stop()

            case "enter":
                self._confirm()
                event.stop()

            case "escape":
                self._cancel()
                event.stop()

            case "backspace":
                if self._query:
                    self._query = self._query[:-1]
                    self._refresh_entries()
                elif self._cwd.parent != self._cwd:   # not filesystem root
                    self._cwd = self._cwd.parent
                    self._refresh_entries()
                event.stop()

            case _:
                ch = event.character or ""
                if len(ch) == 1 and ch.isprintable():
                    self._query += ch
                    self._highlight = 0
                    self._refresh_entries()
                    event.stop()
```

#### Navigation actions

```python
    def _enter_or_complete(self) -> None:
        """Tab: enter highlighted directory, or autocomplete filename into query."""
        if not self._entries:
            return
        entry = self._entries[self._highlight]
        if entry.is_dir:
            self._cwd = entry.path
            self._query = ""
            self._highlight = 0
            self._refresh_entries()
        else:
            self._query = entry.path.name
            self._refresh_entries()

    def _toggle_selection(self) -> None:
        """Space: toggle highlighted entry in/out of _selected."""
        if not self._entries:
            return
        path = self._entries[self._highlight].path
        if path in self._selected:
            self._selected.discard(path)
        else:
            self._selected.add(path)
        self._refresh_list()       # internally calls _update_selection_bar()
        self._update_header()      # selection count in header changes on toggle

    def _confirm(self) -> None:
        """Enter: build @file: / @folder: tokens and insert into HermesInput."""
        if self._selected:
            targets = self._selected
        elif self._entries:
            targets = {self._entries[self._highlight].path}
        else:
            self._cancel()
            return

        # Sort: dirs first (not p.is_dir() → False < True → files first when True),
        # so negate is_dir() to achieve dirs-before-files, consistent with _load_entries.
        tokens = " ".join(
            f"@folder:{p}" if p.is_dir() else f"@file:{p}"
            for p in sorted(targets, key=lambda p: (not p.is_dir(), p.name))
        )
        try:
            self.app.query_one(HermesInput).replace_at_token(self._insert_pos, tokens)
        except NoMatches:
            pass
        self.app.file_picker_active = False   # triggers watch_ → self.close()

    def _cancel(self) -> None:
        """Escape: remove @ token and dismiss without inserting."""
        try:
            self.app.query_one(HermesInput).remove_at_token(self._insert_pos)
        except NoMatches:
            pass
        self.app.file_picker_active = False
```

#### HermesInput additions

Two new methods on `HermesInput` (in `input_widget.py`):

```python
# hermes_cli/tui/input_widget.py — additions to HermesInput

def replace_at_token(self, at_pos: int, tokens: str) -> None:
    """Replace the @<query> fragment starting at at_pos with the given token string.

    Scans forward from at_pos to the next whitespace or end-of-content,
    replaces that range with tokens, then positions the cursor at the end
    of the insertion.
    """
    content = self._content
    end = at_pos + 1
    while end < len(content) and content[end] not in (" ", "\n"):
        end += 1
    self._content = content[:at_pos] + tokens + content[end:]
    self._cursor = at_pos + len(tokens)
    self.refresh()

def remove_at_token(self, at_pos: int) -> None:
    """Remove the @<query> fragment at at_pos (called on picker cancel)."""
    content = self._content
    if at_pos >= len(content) or content[at_pos] != "@":
        return
    end = at_pos + 1
    while end < len(content) and content[end] not in (" ", "\n"):
        end += 1
    self._content = content[:at_pos] + content[end:]
    self._cursor = at_pos
    self.refresh()
```

`HermesInput.on_key` triggers the picker on `@`:

```python
# Addition to HermesInput.on_key — insert before the default character-append branch:
case "@":
    pos = self._cursor
    self._content = self._content[:pos] + "@" + self._content[pos:]
    self._cursor = pos + 1
    self.refresh()
    # Open picker; it steals focus — HermesInput becomes passive until confirm/cancel.
    self.app.file_picker_active = True
    try:
        self.app.query_one(FilePickerOverlay).open(Path.cwd(), pos)
    except NoMatches:
        pass
    event.stop()
```

#### HermesApp additions

New reactive and watcher in `HermesApp` (`app.py`):

```python
# New reactive field alongside existing overlay reactives:
file_picker_active: reactive[bool] = reactive(False)

def watch_file_picker_active(self, value: bool) -> None:
    """Drive picker close when file_picker_active is set to False.

    Drives close only — open() is called directly by HermesInput.on_key because
    it requires cwd + insert_pos args that the watcher cannot know. This split
    is intentional: the watcher is the correct place to react to programmatic
    False-setting (confirm/cancel both do `self.app.file_picker_active = False`),
    while open() is the explicit entry point for the one code path that knows
    where the cursor is.
    """
    if not value:
        try:
            self.query_one(FilePickerOverlay).close()
        except NoMatches:
            pass

def _build_hint_text(self) -> str:
    """Extend existing hint logic to show picker key guide when picker is open.

    Return value is appended after the spinner frame string and passed to
    HintBar.hint → Static.update(), which DOES parse Rich markup. Spinner
    frames in _COMMAND_SPINNER_FRAMES must therefore not contain bare '[' or ']'
    characters (escape them as '\\[' if needed to avoid markup misinterpretation).
    """
    if self.file_picker_active:
        # Use \[ escape so Rich renders bracket terms as literal text, not markup tags.
        # [tab], [esc] etc. are not Rich styles but relying on unknown-tag fallback
        # behaviour is fragile across Rich versions.
        return (
            r"  [dim]\[↑↓\] nav  \[spc\] select  \[tab\] enter dir"
            r"  \[↵\] attach  \[esc\] cancel[/dim]"
        )
    # ... existing countdown / agent hint logic (unchanged) ...
    parts: list[str] = []
    for label, state_attr in [
        ("approval", "approval_state"),
        ("clarify", "clarify_state"),
        ("sudo", "sudo_state"),
        ("secret", "secret_state"),
    ]:
        state = getattr(self, state_attr)
        if state is not None:
            parts.append(f" — waiting for {label} ({state.remaining}s)")
    return "".join(parts)
```

New entry in `compose()` — between `ImageBar` and `TitledRule`:

```python
def compose(self) -> ComposeResult:
    yield OutputPanel(id="output-panel")
    with Vertical(id="overlay-layer"):
        yield ClarifyWidget(id="clarify")
        yield ApprovalWidget(id="approval")
        yield SudoWidget(id="sudo")
        yield SecretWidget(id="secret")
    yield HintBar(id="hint-bar")
    yield ImageBar(id="image-bar")
    yield FilePickerOverlay(id="file-picker")     # ← NEW
    yield TitledRule(title="⚕ Hermes", id="input-rule")
    yield HermesInput(id="input-area")
    yield VoiceStatusBar(id="voice-status")
    yield StatusBar(id="status-bar")
```

#### CSS additions (hermes.tcss)

```tcss
/* File picker overlay — VISUAL properties only.
 * Structural rules (display, height, overflow, max-height) live in
 * FilePickerOverlay.DEFAULT_CSS per §4.13 precedence rule.
 *
 * Note: Textual CSS does not support the > child combinator. Use
 * descendant selectors (space) only.
 *
 * Note: Row highlight is managed via Text.stylize("reverse") in
 * _build_entry_text — NOT via a CSS class. There is no .--highlight
 * rule here; that class is never set on ListItems.
 */
FilePickerOverlay {
    margin: 0 1;
}
#picker-header {
    color: $text-muted;
}
#picker-list ListItem {
    padding: 0;
    background: $background;
}
#picker-selection {
    color: $primary;
}
```

#### Interaction with existing @ syntax

The existing `@file:path` and `@folder:path` tokens produced by the picker feed directly into `preprocess_context_references()` (`agent/context_references.py`) — no agent-layer changes required. The picker is purely a UX affordance that produces the same token format the agent already understands.

Users who prefer typing `@file:path` manually can still do so — the picker only triggers on bare `@` (no immediately following alphanumeric colon prefix). A typed `@f` opens the picker with `f` as the initial query; a typed `@file:` should bypass the picker (implementation note: check `content[pos+1:]` for a `<word>:` pattern in `HermesInput.on_key` and skip picker activation if matched).

---

## 5. Design Decisions

| Decision | Chosen | Rejected | Reason |
|---|---|---|---|
| Framework | Textual ≥1.0 | Rich Live, blessed, urwid | Textual has reactive state, CSS, async-native, active maintenance; 8.x is stable |
| Thread→App bridge | `call_from_thread()` + `asyncio.Queue` | Signals, shared mutex + poll | Both are Textual's documented cross-thread patterns; no custom synchronisation |
| `_cprint` preservation | Module-level shim | Rewrite all ~206 call sites | Zero risk of missed call sites; easy to audit |
| Input widget | Custom `HermesInput` | Embedded PT PromptSession | Competing event loops in Option A are a maintenance trap |
| Input widget timing | Phased (shim → full) | Big bang rewrite | Reduces blast radius; TUI shell usable before input is complete |
| Reasoning panel | Textual widget, `call_from_thread` | Keep in _cprint stream | Widget gives scroll, border, clear — without cursor fighting |
| Spinner | `set_interval` timer | Daemon thread | Daemon thread eliminated; event loop owns timing |
| Skin/theme | `get_css_variables()` override | PTStyle dict | Type-safe, Textual-native theming API; no string concatenation |
| Overlay state | Typed `@dataclass` hierarchy | Raw `dict` with string keys | Catches key typos at write time; enables IDE autocomplete; `remaining`/`expired` properties |
| Countdown logic | `CountdownMixin` base class | Copy-paste per widget | 4 identical countdown implementations → 1; all inherit `_tick_countdown` + `_resolve_timeout` |
| Queue backpressure | Bounded `asyncio.Queue(maxsize=4096)` | Unbounded queue | Prevents OOM on large tool output dumps; `QueueFull` → drop is recoverable |
| Error boundaries | `_safe_widget_call` + `try/except NoMatches` | Bare `query_one` | Teardown races cause `NoMatches`; swallowing is safe during shutdown |
| File picker trigger | `@` character in `HermesInput` | Dedicated keybinding (Ctrl+F) | Consistent with existing `@file:` / `@folder:` syntax; muscle memory transfers |
| File picker focus model | Picker steals focus on open | Input retains focus; keys intercepted in app | Single clear state machine; testable with `Pilot.press()` |
| File picker confirmation | Enter (or with multi-select) | Auto-insert on Tab | Allows multi-select before committing; matches modal overlay pattern |
| File picker entry sort | Dirs first, then files (alpha) | Files only / flat list | Directory traversal is the primary navigation mode |
| Fuzzy highlight | Sequential char match | Full `difflib.SequenceMatcher` | Simpler; sufficient for filename lengths; SequenceMatcher is O(n²) per keystroke |
| Hidden files | Excluded unless query starts with `.` | Always shown | Sane default; dotfiles accessible when needed without cluttering normal navigation |
| File picker position in layout | Between `ImageBar` and `TitledRule` | Floating absolute overlay | No z-index fighting; rule-separated section fits existing visual language |
| Token format on confirm | `@file:path` / `@folder:path` | Bare paths | Consistent with existing context reference system; agent layer already parses these |

---

## 6. Configuration

No new YAML config keys. Existing `~/.hermes/config.yaml` keys for TUI (skin, theme, colours) are read by the `apply_skin()` method and injected as CSS variables via `get_css_variables()`. Key mapping stays identical.

---

## 7. Files Changed

**New files:**
```
hermes_cli/tui/__init__.py
hermes_cli/tui/app.py              # HermesApp(App) — main Textual app
hermes_cli/tui/widgets.py          # All widget classes + CountdownMixin + FilePickerOverlay + FileEntry
hermes_cli/tui/state.py            # OverlayState, ChoiceOverlayState, SecretOverlayState dataclasses
hermes_cli/tui/hermes.tcss         # CSS theme file
hermes_cli/tui/input_widget.py     # HermesInput — history, autocomplete, masking, @ trigger (step 5)
```

**Modified files:**
```
cli.py                         # _cprint shim, remove PT Application, wire HermesApp
requirements.txt               # add textual>=1.0,<9.0
requirements-dev.txt           # add pytest-asyncio (required for tests/tui/ async tests)
```

**Deleted (after migration complete):**
```
# No files deleted in phase 1; PT remains as a dependency for FileHistory
# prompt_toolkit removed from requirements.txt in a follow-on cleanup PR
```

---

## 8. Implementation Plan

### Step 0 — Dependency + scaffold

1. Add `textual>=1.0,<9.0` to `requirements.txt`.
2. Create `hermes_cli/tui/__init__.py` (empty), `hermes_cli/tui/app.py` (stub `HermesApp(App)` with `compose()` returning a placeholder `Static`).
3. Add `_hermes_app: "HermesApp | None" = None` module-level variable to `cli.py`; add the `run()` lifecycle wrapper (set on entry, clear in `finally`).
4. Gate: `python -c "from hermes_cli.tui.app import HermesApp"` succeeds.

### Step 1 — Output pipeline

1. Implement `OutputPanel` with `RichLog` and `LiveLineWidget` in `hermes_cli/tui/widgets.py`.
2. Implement `asyncio.Queue`-based `_consume_output` worker in `HermesApp`.
3. Replace `_cprint` body with the module-level shim (§4.6).
4. Wire `_hermes_app` assignment in `cli.py:run()`.
5. Smoke test: start TUI, type a message, verify output appears in `RichLog`.

### Step 2 — Reasoning panel + MessagePanel model

1. Implement `MessagePanel` widget that groups `ReasoningPanel` + response `RichLog` (see §4.3).
2. Implement `ReasoningPanel` widget as a child of `MessagePanel`.
3. `OutputPanel` creates a new `MessagePanel` at the start of each assistant turn; reasoning and response content are routed into the current `MessagePanel`.
4. Replace `_stream_reasoning_delta`, `_emit_reasoning_preview`, `_close_reasoning_box` call sites with `app.call_from_thread(...)` targeting the current turn's `ReasoningPanel`.
5. Remove `self._reasoning_buf` and `self._reasoning_box_opened` flags (now owned by the widget). **Do not remove `self._reasoning_shown_this_turn`** — it is a turn-scoped controller flag; leave it on `ChatCLI` and reset it at the start of each user turn as today.
6. Test: run a streaming turn with reasoning enabled; verify bordered box opens above the response, fills, closes correctly. Run a tool-calling turn (multi-step) and verify reasoning only renders once per turn. Scroll back and verify reasoning stays attached to its response.

### Step 3 — Spinner, hint bar, status bar, voice status bar, image bar

1. Implement `HintBar`, `StatusBar`, `VoiceStatusBar`, `ImageBar` widgets.
2. Extract hint-building logic from the `get_hint_text()` closure (cli.py:8258) into a `HermesApp._build_hint_text()` method. This method assembles deadline countdowns and context hints that currently live inside a prompt_toolkit closure.
3. Replace spinner daemon thread with `set_interval` in `HermesApp.on_mount`; use `_COMMAND_SPINNER_FRAMES` (cli.py:163).
4. Wire `status_tokens`, `status_model`, `status_duration` reactives to agent completion callback.
5. Wire `voice_mode` / `voice_recording` reactives to `VoiceStatusBar` display.
6. Remove `_invalidate()` calls from spinner thread code (thread no longer exists).
7. Test: spinner animates at 10 fps; status bar updates after agent responds; VoiceStatusBar shows/hides correctly.

### Step 4 — Modal overlays

1. Implement `CountdownMixin`, `ClarifyWidget`, `ApprovalWidget`, `SudoWidget`, `SecretWidget` — all using typed `ChoiceOverlayState`/`SecretOverlayState` dataclasses (§4.4).
2. Wire `watch_clarify_state`, `watch_approval_state`, etc. to show/hide widgets.
3. Key bindings for Up/Down/Enter/Esc inside overlays via Textual's `on_key` or `action_*` methods.
4. Response queues preserved unchanged — widgets call `state.response_queue.put(answer)` on submit.
5. Test each overlay independently: clarify, approval (including countdown auto-deny), sudo prompt, secret panel.

### Step 5 — HermesInput widget (input area)

1. Implement `HermesInput(Widget)` with `on_key`, history cycling (via `FileHistory` read from `~/.hermes/.hermes_history`), slash-command autocomplete popup, placeholder overlay, masked mode.
2. Wire to `HermesApp` layout, replacing the interim `TextArea`.
3. Test: history navigation (↑↓), slash-command autocomplete, multiline paste, password masking, large paste detection.

### Step 5b — FilePickerOverlay (@ context attachment)

1. Implement `FileEntry` dataclass and `FilePickerOverlay(Widget)` in `widgets.py` per §4.16.
2. Add `FilePickerOverlay` to `HermesApp.compose()` between `ImageBar` and `TitledRule`.
3. Add `file_picker_active: reactive[bool]` and `watch_file_picker_active` to `HermesApp`.
4. Add `replace_at_token()` and `remove_at_token()` to `HermesInput`; add `@` trigger in `HermesInput.on_key`.
5. Wire `_build_hint_text()` to show key guide when `file_picker_active` is `True`.
6. Add CSS rules for `FilePickerOverlay`, `#picker-header`, `#picker-list`, `#picker-selection` to `hermes.tcss`.
7. Gate: `@file:` / `@folder:` tokens produced by picker pass through `preprocess_context_references()` without changes.
8. Test per §15 — 10 tests in `tests/tui/test_file_picker.py`.

### Step 6 — Theme / skin system

1. Implement `get_css_variables()` and `apply_skin()` in `HermesApp` (§4.14).
2. Wire existing skin-application call sites to `app.call_from_thread(app.apply_skin, skin_dict)`.
3. Test: switch skin at runtime; verify colours update immediately without crash.

### Step 7 — Integration pass + testing

1. **Unit tests:** Each widget gets `async def test_*` using `app.run_test(size=(80, 24))` + `await pilot.pause()`. Test reactive state transitions, countdown expiry, and `query_one` access patterns. All tests in `tests/tui/`, all `@pytest.mark.asyncio`.
2. **Snapshot tests:** Use Textual's snapshot testing to capture rendered output of each widget in key states (empty, active, expired). Catches CSS regressions.
3. **Streaming pipeline test:** Feed 10,000 chunks through `_output_queue` and verify all arrive in `RichLog` with correct ordering. Test backpressure by filling queue to `maxsize` and verifying `QueueFull` is handled gracefully.
4. **Error boundary tests:** Verify `_safe_widget_call` swallows `NoMatches` during teardown. Verify `_cprint` falls through to stdout when `_hermes_app is None`.
5. **Manual smoke test:** voice mode, background tasks, Ctrl+C interrupt, single-query mode, image attach.
6. Remove `_invalidate()` method and all `hasattr(self, "_app")` guards (now dead code).
7. **Performance check:** verify Textual does not introduce perceptible input latency vs. PT baseline. Target: <16ms from keypress to character render.

---

## 9. State Changes

| Field | Old owner | New owner | Notes |
|---|---|---|---|
| `_app` | `ChatCLI` instance | `_hermes_app` module var | Module var eliminates guard boilerplate |
| `_agent_running` | `ChatCLI` bool flag + invalidate | `HermesApp.agent_running` reactive | watch_ drives spinner + input lock |
| `_command_running` | same | `HermesApp.command_running` reactive | |
| `_clarify_state` | `ChatCLI` dict | `HermesApp.clarify_state: ChoiceOverlayState \| None` | watch_ shows/hides ClarifyWidget |
| `_approval_state` | `ChatCLI` dict | `HermesApp.approval_state: ChoiceOverlayState \| None` | watch_ shows/hides ApprovalWidget |
| `_approval_deadline` | `ChatCLI` float | `ChoiceOverlayState.deadline` | CountdownMixin polls via set_interval |
| `_sudo_state` | `ChatCLI` dict | `HermesApp.sudo_state: SecretOverlayState \| None` | |
| `_secret_state` | `ChatCLI` dict | `HermesApp.secret_state: SecretOverlayState \| None` | |
| `_reasoning_buf` | `ChatCLI` string | `ReasoningPanel` internal | Widget owns its own buffer |
| `_reasoning_box_opened` | `ChatCLI` bool | `ReasoningPanel.has_class("visible")` | CSS class is the source of truth |
| `_reasoning_shown_this_turn` | `ChatCLI` bool | `ChatCLI` bool (unchanged) | Turn-scoped guard — prevents duplicate reasoning on tool-calling turns; not a display flag, stays on the controller |
| `_spinner_idx` | spinner daemon thread | `HermesApp._spinner_idx` | Owned by event loop via set_interval |
| `_attached_images` | `ChatCLI` list | `HermesApp.attached_images` reactive | watch_ shows/hides ImageBar |
| `_voice_mode` | `ChatCLI` bool | `HermesApp.voice_mode` reactive | watch_ drives VoiceStatusBar |
| `_voice_recording` | `ChatCLI` bool | `HermesApp.voice_recording` reactive | watch_ drives VoiceStatusBar status text |
| `_clarify_deadline` | `ChatCLI` float | `ChoiceOverlayState.deadline` | CountdownMixin polls via set_interval |
| `_sudo_deadline` | `ChatCLI` float | `SecretOverlayState.deadline` | CountdownMixin polls via set_interval |
| `_secret_deadline` | `ChatCLI` float | `SecretOverlayState.deadline` | CountdownMixin polls via set_interval |
| (new) `hint_text` | inline in `get_hint_text()` closure | `HintBar.hint` reactive (written by `_tick_spinner`) | `HermesApp` has no `hint_text` reactive; `HintBar` owns it. Logic extracted to `HermesApp._build_hint_text()` (from cli.py:8258) |
| (new) `status_tokens` | inline in status bar lambda | `HermesApp.status_tokens` reactive | Driven by agent completion callback |
| (new) `status_model` | inline in status bar lambda | `HermesApp.status_model` reactive | Driven by model selection / agent start |
| (new) `status_duration` | inline in status bar lambda | `HermesApp.status_duration` reactive | Driven by agent completion callback |
| (new) `file_picker_active` | N/A | `HermesApp.file_picker_active` reactive | `True` while picker is open; `watch_` calls `FilePickerOverlay.open/close`; resets on confirm or cancel |
| (new) `_insert_pos` | N/A | `FilePickerOverlay._insert_pos: int` | Character offset of the `@` in HermesInput content; used by `replace_at_token` / `remove_at_token` |

---

## 10. Capabilities Required

None. No profile gating. Textual is a terminal library; no network, no execution.

---

## 11. Cost Impact

Zero token overhead. The migration is purely a rendering layer change.

---

## 12. Error Conditions

| Scenario | Current behaviour | New behaviour |
|---|---|---|
| Textual import fails (not installed) | N/A | `ImportError` with message "Install textual: pip install textual>=1.0,<9.0" |
| `call_from_thread` called before event loop starts | N/A (no PT equivalent) | `RuntimeError` from `call_soon_threadsafe` — caught in `_cprint` shim's `try/except RuntimeError`, falls back to stdout |
| `call_from_thread` called from app's own thread | N/A | `RuntimeError` — should never happen; indicates a bug in caller code |
| `asyncio.Queue.put_nowait` called after app exits | Silent StdoutProxy drop | `_hermes_app` is `None` (cleared in `finally`), so `_cprint` falls through to stdout — no error |
| `asyncio.QueueFull` (backpressure) | N/A (unbounded) | `_cprint` shim catches `QueueFull` and drops the chunk — recoverable; UI catches up |
| `query_one` during teardown | N/A | `NoMatches` — caught by `_safe_widget_call`; swallowed during shutdown |
| Textual CSS parse error in `apply_skin()` / `get_css_variables()` | N/A | `textual.css.errors.StylesheetError` logged as warning; previous skin remains |
| HermesInput history file missing | `FileHistory` creates file | Same — HermesInput reads same `~/.hermes/.hermes_history` via `FileHistory` |
| Ctrl+C during Textual run | PT `KeyboardInterrupt` propagated | Textual intercepts; expose via `action_quit` bound to Ctrl+Q (Textual 1.0+ default) |

---

## 13. Determinism Impact

None. The TUI is not part of agent determinism. Reasoning output and response content are unchanged.

---

## 14. Backward Compatibility

- **Single-query mode (`-q` / `--query`):** `_cprint` shim falls through to stdout. No `HermesApp` instantiated. Zero behaviour change.
- **Existing config keys:** All `~/.hermes/config.yaml` TUI keys interpreted identically; `apply_skin()` maps them to CSS variables via `get_css_variables()`.
- **prompt_toolkit dependency:** Remains in `requirements.txt` through the migration (used by `HermesInput` for `FileHistory`). Removed only in a follow-on cleanup.
- **Wrapper CLIs using `_get_extra_tui_widgets()`:** The hook will be re-exposed as `HermesApp.extra_widgets()` returning a list of Textual widgets. Existing overrides must be updated; the PT-widget-returning signature is not forward-compatible.

---

## 15. Test Plan

| Step | Tests | Focus |
|---|---|---|
| 1 — Output pipeline | `tests/tui/test_output_panel.py` (5) | `_cprint` routes to queue; `RichLog` receives ANSI; no-TUI mode falls through to stdout; queue sentinel flushes live line and consumer remains ready for next turn; concurrent writers don't interleave lines |
| 2 — Reasoning panel | `tests/tui/test_reasoning_panel.py` (4) | open_box sets visible class; append_delta writes to log; close_box clears + hides; `call_from_thread` calls arrive on event loop |
| 3 — Spinner/hint/status/voice/image | `tests/tui/test_status_widgets.py` (7) | `set_interval` fires at 10 Hz; hint text updates reactively; status bar renders tokens+model+duration; spinner stops when agent_running=False; VoiceStatusBar shows/hides on voice_mode reactive; ImageBar shows/hides on attached_images reactive; agent_running disables input area |
| 4 — Overlays | `tests/tui/test_overlays.py` (6 per overlay × 4 = 24) | Each overlay: hidden by default; visible when state set; key bindings work; response_queue populated on submit; Esc hides; approval timeout auto-denies |
| 5 — HermesInput | `tests/tui/test_hermes_input.py` (8) | History up/down cycles; slash-command autocomplete popup; multiline paste; password masking; placeholder shown when empty; Enter submits; Ctrl+C interrupts; large paste detection |
| 5b — FilePickerOverlay | `tests/tui/test_file_picker.py` (16) | Hidden by default; opens on `@` keypress and steals focus; ↑↓ moves highlight; `↓` on empty list does not set `_highlight = -1`; space toggles selection; Tab enters directory; Tab on file completes name into query; Enter with single-file selection inserts `@file:` token; Enter with multi-select inserts multiple tokens dirs-first; Enter with dir selection inserts `@folder:` token; Esc removes `@` token and returns focus; hidden-file filter (`.` prefix exposes dotfiles); OSError on directory read returns empty list without crash; `@file:` typed manually in HermesInput does NOT trigger picker; masked input (`_masked=True`) does NOT trigger picker; `replace_at_token` handles `@` at position 0 and at end-of-string; `_confirm()` with no entries and no selection calls `_cancel()` |
| 6 — Theme | `tests/tui/test_theme.py` (3) | apply_skin injects CSS vars via get_css_variables; refresh_css fires; bad CSS logs warning and does not crash |
| 7 — Integration | `tests/tui/test_integration.py` (5) | Full agent turn renders output; reasoning panel lifecycle; Ctrl+C during agent run; single-query no-TUI mode; skin switch mid-session |

**Total: 72 tests**

**Testing approach:** All Textual widget tests use `App.run_test()` with Textual's built-in `Pilot` fixture. `Pilot` drives key presses, widget queries, and reactive state changes synchronously within an `async with` block:

```python
import pytest
from unittest.mock import MagicMock
from hermes_cli.tui.app import HermesApp

@pytest.mark.asyncio
async def test_example():
    app = HermesApp(cli=MagicMock())
    async with app.run_test() as pilot:
        await pilot.press("enter")
        await pilot.pause()           # flush pending reactive updates
        widget = app.query_one("#output-log")
        # assert widget state here
```

`pytest-asyncio` is required (`pip install pytest-asyncio`). All tests in `tests/tui/` must be `async def` and decorated with `@pytest.mark.asyncio`. Do not import or call `textual.testing` directly — `App.run_test()` manages the event loop lifecycle and cleans up reliably.

Existing CLI tests (`tests/cli/`) continue to run unchanged — they mock the TUI layer at the `_cprint` level, which the shim preserves.

---

## 16. Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Textual event loop conflicts with agent `asyncio` usage | Medium | High | Agent runs in `threading.Thread`; no shared event loop. `call_from_thread` is the only bridge. Verify with `asyncio.get_running_loop()` assertions in tests. |
| `HermesInput` reimplementation is larger than estimated | High | Medium | Phased plan — interim TextArea shim keeps TUI usable while HermesInput is built. Ship steps 1–4 independently. |
| Output queue backpressure under heavy streaming | Low | Medium | Bounded `asyncio.Queue(maxsize=4096)`. `_cprint` shim catches `QueueFull` and drops the chunk — recoverable; UI catches up. Monitor queue depth in step 7 integration test. |
| Textual version API instability | Low | Medium | Pin `textual>=1.0,<9.0`. Core APIs (`get_css_variables`, `call_from_thread`, `reactive`, `@work`, `set_interval`) confirmed stable from 1.0 through 8.2.3. Review changelog on major version bumps. |
| Wrapper CLI `_get_extra_tui_widgets()` hook breakage | Medium | Low | Document new API in release notes; provide a one-release compatibility shim. |
| Textual render latency perceptible vs. PT | Low | High | Textual renders at 60 fps by default. Benchmark keypress-to-display latency in step 7; fallback to PT if >30 ms degradation. |
| `get_css_variables()` method renamed or removed in a Textual version update | Low | Low | Confirmed stable: `App.get_css_variables() -> dict[str, str]` is unchanged from Textual 1.0 through 8.2.3. No rename or deprecation observed across 8 major versions. |
| `asyncio.Queue.put_nowait` not thread-safe on non-CPython runtimes | N/A (mitigated) | N/A | Resolved: the default producer pattern uses `loop.call_soon_threadsafe(queue.put_nowait, chunk)` (see §4.2), which is safe on all runtimes. No action needed. |
| `FilePickerOverlay` focus steal conflicts with overlay layer | Low | Low | `FilePickerOverlay` is below `OverlayLayer` in the layout stack; Textual focus stack is ordered by DOM position. Overlays take precedence because they appear earlier in compose() — no conflict. |
| Large directories (>1000 entries) cause slow `_refresh_entries` | Low | Low | `_load_entries` sorts synchronously. For directories >500 entries, add a `max_entries=500` cap with a dim `"… (N more)" ` trailer and a note to narrow the query. |
| `@` typed in password-masked input opens picker unintentionally | Low | Low | Check `HermesInput._masked` in the `@` branch of `on_key`; skip picker activation when masking is active. |

---

## 17. Interaction with Other Specs

**Depends on (inbound):**
- `typewriter-streaming` — if implemented on top of PT, the `_TypewriterPump` must be ported to use `asyncio.Queue` output instead of `_cprint(char, end="")`. If not yet implemented, this spec supersedes it: the `LiveLineWidget` in `OutputPanel` handles in-progress line display natively.

**Feeds (outbound):**
- Any spec that currently calls `self._invalidate()`, `self._app.invalidate()`, or `_cprint()` becomes simpler: those primitives are replaced by `call_from_thread` + reactive setters.
- The `@file:` / `@folder:` context reference system (`agent/context_references.py`) is unchanged — `FilePickerOverlay` is purely a UX affordance that produces tokens the agent already understands.
- The path completion logic in `hermes_cli/commands.py` (`_path_completions`, `_context_completions`) can be removed after step 5b ships — all path completion is now handled by `FilePickerOverlay`. The `@diff`, `@staged`, `@git:`, `@url:` completions remain in `HermesInput`'s slash-command autocomplete popup (non-file @ references, handled separately).

---

## Appendix: Migration Checklist (per call site)

Before marking Implemented, verify each category is migrated:

| Category | Actual count | Done |
|---|---|---|
| `_cprint(...)` calls | ~206 | — |
| `self._invalidate()` calls | ~17 | — |
| `self._app.invalidate()` / `_app.invalidate()` calls | ~12 | — |
| `hasattr(self, "_app")` / `getattr(self, "_app", None)` guards | ~7 | — |
| `patch_stdout()` context manager | 1 | — |
| `app.run()` call | 1 | — |
| `PTStyle.from_dict(...)` calls | ~2 | — |
| `FormattedTextControl` instances | ~10 | — |
| `ConditionalContainer` instances | ~7 | — |
| `_COMMAND_SPINNER_FRAMES` references migrated to HermesApp | ~4 | — |
| `get_hint_text()` closure logic extracted to `_build_hint_text()` | 1 | — |
| `_path_completions` / `_context_completions` in `commands.py` removed (superseded by FilePickerOverlay) | 1 | — |
| `@file:` / `@folder:` static completion entries in `SlashCommandCompleter` removed | 2 | — |
| `CompletionsMenu` call with `max_height` removed from PT layout assembly | 1 | — |
