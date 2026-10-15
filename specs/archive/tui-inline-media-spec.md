# TUI Inline Media — audio + video player with timeline

**Status:** Draft 7 — 2026-04-19  
**Scope:** `hermes_cli/tui/widgets.py`, `hermes_cli/tui/tool_blocks.py`,
`hermes_cli/tui/response_flow.py`, `hermes_cli/tui/app.py`, `hermes_cli/config.py`  
**New file:** `hermes_cli/tui/media_player.py`  
**Tests targeted:** ~45 tests in `tests/tui/test_inline_media.py`

---

## 0. Problem + scope

Agent responses contain audio/video URLs (direct links, YouTube). Currently
they render as plain text. Goal: detect these URLs, show a compact inline
player widget, and play via mpv subprocess with optional seek timeline.

**In scope:**
- Audio URLs (`.mp3 .wav .ogg .flac .aac .m4a .opus`)
- Video URLs (`.mp4 .mkv .webm .mov`)
- YouTube URLs (`youtube.com/watch?v=…`, `youtu.be/…`)
- Video thumbnails via existing kitty/sixel/halfblock pipeline
- Optional seek timeline (`SeekBar` custom widget)
- mpv IPC for position polling + seeking

**Out of scope (Phase 1):**
- In-terminal video frames (mpv `--vo=sixel` / `--vo=tct`) — deferred to Phase 2
- Playlists, queue management
- Non-mpv players (config override provided but not tested)

---

## 1. Config

New block under `display`:

```yaml
display:
  inline_media:
    enabled: false           # master gate
    audio: true              # audio URL detection
    video_thumbs: true       # video/YouTube thumbnail display
    show_timeline: true      # SeekBar below player
    timeline_auto_s: 30      # show timeline only if duration > N sec; 0 = always show
    player: "mpv"            # player binary; "mpv" | "ffplay" | "afplay"
    player_extra_args: []    # appended to player invocation
    youtube: true            # YouTube URL detection (requires yt-dlp in PATH)
    max_concurrent: 2        # max simultaneous players
```

`DEFAULT_CONFIG["display"]["inline_media"]` populated with above defaults.

`InlineMediaCfg` dataclass mirrors these fields. `_inline_media_config()` reads
from `read_raw_config()` with fallback to defaults.

---

## 2. URL detection

### 2a. Regex patterns

Defined once at module level in `media_player.py`, imported by both
`response_flow.py` and `tool_blocks.py`:

```python
_AUDIO_EXT_RE = re.compile(
    r'https?://\S+\.(?:mp3|wav|ogg|flac|aac|m4a|opus)(?:\?[^\s]*)?', re.I)
_VIDEO_EXT_RE = re.compile(
    r'https?://\S+\.(?:mp4|mkv|webm|mov)(?:\?[^\s]*)?', re.I)
_YOUTUBE_RE   = re.compile(
    r'https?://(?:www\.)?(?:youtube\.com/watch\?[^\s]*v=|youtu\.be/)[\w\-]+'
    r'(?:[&\?][^\s]*)?')
```

### 2b. Two detection paths

Media URL detection happens in **two separate places** (not one):

**Path A — Model prose text** (`response_flow.py`): `ResponseFlowEngine.process_line()`
scans each `NORMAL`-state line. On match, calls `self._mount_media_callback(kind, url)`
— a callable set on the engine by `HermesApp` at construction, same pattern as
`_mount_code_block`. This callback mounts `InlineMediaWidget` in the output panel
directly. Does not emit any text to `_output_sink`.

**Path B — Tool result text** (`tool_blocks.py`): `StreamingToolBlock._try_mount_media()`
already scans `complete()` text for `MEDIA: /path` image lines. Extend it to also
scan for audio/video URLs (same regexes). On match, mount `InlineMediaWidget`
directly (same as existing image mount logic).

### 2c. Deduplication

`ResponseFlowEngine` tracks `_emitted_media_urls: set[str]` (reset in `reset()`).
Same URL in the same turn is mounted at most once. Tool blocks deduplicate
naturally (each STB processes its own result text once).

---

## 3. `media_player.py` — new module

### 3a. `MpvController`

Manages a single mpv subprocess + JSON IPC socket.

```python
class MpvController:
    def __init__(self, url: str, kind: str, cfg: InlineMediaCfg,
                 resolved_url: str | None = None): ...
        # self._url          = url           (original URL, for display/label)
        # self._resolved_url = resolved_url or url  (actual URL passed to mpv)
        # self._kind         = kind
        # self._cfg          = cfg
        # self._ipc_path     = f"/tmp/hermes-mpv-{uuid.uuid4().hex[:8]}.sock"
        # self._proc         = None

    def start(self) -> None:
        # Uses self._resolved_url (pre-resolved in _prepare worker, never blocks here)
        # Audio: mpv <_resolved_url> --no-video --input-ipc-server=<_ipc_path>
        #        --really-quiet --term-status-line=no + cfg.player_extra_args
        # Video/YouTube: same but without --no-video (thumbnail shown separately)
        # Launched via subprocess.Popen, stored as self._proc

    def stop(self) -> None:
        # Sends {"command":["quit"]} via IPC; kills self._proc if IPC fails

    def pause(self) -> None:
        # {"command": ["set_property", "pause", True]}

    def resume(self) -> None:
        # {"command": ["set_property", "pause", False]}

    def seek(self, pos_s: float) -> None:
        # {"command": ["seek", pos_s, "absolute"]}

    def get_position(self) -> float | None:
        # {"command": ["get_property", "time-pos"]}
        # Returns float or None on IPC error / property unavailable

    def get_duration(self) -> float | None:
        # {"command": ["get_property", "duration"]}

    def is_alive(self) -> bool:
        # self._proc is not None and self._proc.poll() is None

    def _ipc_send(self, cmd: list) -> object | None:
        # Opens UNIX socket, sends JSON, reads one-line response
        # Short timeout (0.2s); returns parsed data or None on any error
```

IPC note: socket won't exist until mpv starts and creates it. `_ipc_send` must
retry briefly (up to 1s with 0.1s sleep) on initial `FileNotFoundError` after
`start()`. Subsequent failures return `None` silently.

YouTube URL resolution happens in `_prepare` (worker thread, not event loop):
```python
# In InlineMediaWidget._prepare(), before constructing MpvController:
resolved_url = None
if kind == "youtube":
    resolved_url = _resolve_youtube_url(url)   # yt-dlp -g <url>; None on failure

ctrl = MpvController(url=url, kind=kind, cfg=cfg, resolved_url=resolved_url)
```
`start()` uses `self._resolved_url` which is already set — no blocking I/O
at playback time.

### 3b. `MpvPoller`

Background polling daemon thread:

```python
class MpvPoller:
    POLL_HZ = 4

    def __init__(self,
                 ctrl: MpvController,
                 on_tick: Callable[[float, float], None],
                 on_end: Callable[[], None]) -> None: ...

    def start(self) -> None:
        # Starts daemon thread internally; no return value needed
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def _run(self) -> None:
        while not self._stop_event.is_set():
            if not self._ctrl.is_alive():
                self._on_end()
                return
            pos = self._ctrl.get_position()
            dur = self._ctrl.get_duration()
            if pos is not None and dur is not None:
                self._on_tick(pos, dur)
            self._stop_event.wait(1.0 / self.POLL_HZ)
```

`on_tick(pos_s, dur_s)` and `on_end()` are called from the polling thread —
callers must wrap them with `app.call_from_thread(...)` before passing in.

---

## 4. `SeekBar(Widget)` — in `widgets.py`

Custom seek bar (no native Textual Slider in 8.2.3).

```python
class SeekBar(Widget):
    """Horizontal seek bar — click to seek, ←→ for ±5s, space to pause/resume."""

    can_focus = True

    DEFAULT_CSS = """
    SeekBar { height: 1; }
    """

    BINDINGS = [
        Binding("left",  "seek_back",    "−5s",  show=False),
        Binding("right", "seek_forward", "+5s",  show=False),
        Binding("space", "play_pause",   "Play", show=False),
    ]

    position: reactive[float] = reactive(0.0)
    duration: reactive[float] = reactive(0.0)
    playing:  reactive[bool]  = reactive(False)

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        # Instance attributes — NOT class-level (would be shared across instances)
        self.on_seek:       Callable[[float], None] | None = None
        self.on_play_pause: Callable[[], None] | None = None

    # ── Layout constants (fixed widths for icon and time display) ────────────
    _ICON_COLS = 2    # "▶ " or "⏸ "
    _TIME_COLS = 14   # " 0:42 / 3:21" — worst case; padded to fixed width
```

**Rendering:** `render()` returns a `Rich.Text` line. Layout:

```
▶  ━━━━━━━━━━━━━━━╸━━━━━━━━  0:42 / 3:21
^^                            ^^^^^^^^^^^^^
_ICON_COLS                    _TIME_COLS (right-aligned)
```

The progress bar occupies `self.size.width - _ICON_COLS - _TIME_COLS` columns.
If width is too small (< 10), render icon + time only (no bar).

**Mouse seek:** `on_click(event)` calculates bar-relative position:

```python
bar_x    = event.x - self._ICON_COLS
bar_cols = self.size.width - self._ICON_COLS - self._TIME_COLS
if bar_cols > 0 and self.duration > 0 and 0 <= bar_x < bar_cols:
    pos = (bar_x / bar_cols) * self.duration
    if self.on_seek:
        self.on_seek(pos)
```

**Keyboard actions:**
- `action_seek_back`: `on_seek(max(0, position - 5))` if `on_seek`
- `action_seek_forward`: `on_seek(min(duration, position + 5))` if `on_seek`
- `action_play_pause`: `on_play_pause()` if `on_play_pause`

---

## 5. `InlineMediaWidget(Widget)` — in `widgets.py`

```python
class InlineMediaWidget(Widget):
    """Inline audio/video player. Mounts in output pane when media URL detected."""

    class PlaybackEnded(Message): pass

    can_focus = True

    BINDINGS = [
        Binding("enter", "play_pause", "Play/Pause", show=False),
    ]

    state:    reactive[str]   = reactive("idle")
    title:    reactive[str]   = reactive("")
    position: reactive[float] = reactive(0.0)
    duration: reactive[float] = reactive(0.0)

    def __init__(self, url: str, kind: str, **kwargs) -> None:
        super().__init__(**kwargs)
        self._url  = url
        self._kind = kind   # "audio" | "video" | "youtube"
        self._cfg  = _inline_media_config()
        self._ctrl:   MpvController | None = None
        self._poller: MpvPoller     | None = None
        # _show_timeline set here (before compose) — True if show_timeline=True,
        # but SeekBar always composed; initial display state handled in on_mount
        self._show_timeline = self._cfg.show_timeline
```

### 5a. `compose()`

```python
def compose(self) -> ComposeResult:
    yield Static("", id="media-controls")
    yield SeekBar(id="media-seekbar")   # always composed; display toggled later
```

`SeekBar` is always composed so `query_one("#media-seekbar")` never raises.
Visibility is controlled via `sb.display = True/False`.

### 5b. `on_mount()`

Single merged definition:

```python
def on_mount(self) -> None:
    self.state = "loading"
    # Hide SeekBar until we know duration (or immediately if timeline disabled)
    sb = self.query_one("#media-seekbar", SeekBar)
    sb.display = False   # revealed in _on_tick once duration known (or in _on_ready)
    if self._show_timeline and self._cfg.timeline_auto_s == 0:
        sb.display = True   # "always show" mode — show immediately
    # Wire SeekBar callbacks — _ctrl may be None; callbacks guard for None
    sb.on_seek       = lambda pos: self._ctrl.seek(pos) if self._ctrl else None
    sb.on_play_pause = self.action_play_pause
    # Start async preparation — @work(thread=True) handles threading
    self._prepare()
```

### 5c. `_prepare` worker

```python
@work(thread=True)
def _prepare(self) -> None:
    cfg = self._cfg
    # 1. Resolve YouTube stream URL (blocking yt-dlp call — worker thread only)
    resolved_url: str | None = None
    if self._kind == "youtube":
        resolved_url = _resolve_youtube_url(self._url)  # None → mpv gets raw URL
    # 2. Create MpvController with pre-resolved URL
    ctrl = MpvController(url=self._url, kind=self._kind, cfg=cfg,
                         resolved_url=resolved_url)
    # 3. Fetch thumbnail (video/YouTube only)
    thumb_path: str | None = None
    if self._kind == "youtube" and cfg.video_thumbs:
        thumb_path = _fetch_youtube_thumbnail(self._url)
    elif self._kind == "video" and cfg.video_thumbs:
        thumb_path = _extract_video_thumbnail(self._url)
    # 4. Hand results to event-loop thread
    self.app.call_from_thread(self._on_ready, ctrl, thumb_path)
```

### 5d. `_on_ready`

```python
def _on_ready(self, ctrl: MpvController, thumb_path: str | None) -> None:
    self._ctrl = ctrl
    if thumb_path:
        # InlineThumbnail reuses existing kitty/sixel/halfblock pipeline
        from hermes_cli.tui.widgets import InlineThumbnail
        self.mount(InlineThumbnail(thumb_path), before="#media-controls")
    self.state = "idle"
    # Update controls label to show title/URL now that ctrl is ready
    ctrl_label = self.query_one("#media-controls", Static)
    ctrl_label.update(f"◉ {_short_url(self._url)}")
```

### 5e. Playback control

```python
def action_play_pause(self) -> None:
    if self.state == "idle":      self._start_playback()
    elif self.state == "playing": self._ctrl.pause();  self.state = "paused"
    elif self.state == "paused":  self._ctrl.resume(); self.state = "playing"

def _start_playback(self) -> None:
    if self._ctrl is None:
        return
    # Concurrent player limit check (app-level counter)
    app = self.app
    if getattr(app, "_active_media_count", 0) >= self._cfg.max_concurrent:
        self._set_error("max players active")
        return
    self._ctrl.start()
    self._poller = MpvPoller(
        self._ctrl,
        on_tick=lambda pos, dur: app.call_from_thread(self._on_tick, pos, dur),
        on_end=lambda: app.call_from_thread(self._on_end),
    )
    self._poller.start()
    app._active_media_count = getattr(app, "_active_media_count", 0) + 1
    self.state = "playing"

def _on_tick(self, pos: float, dur: float) -> None:
    self.position = pos
    self.duration = dur
    sb = self.query_one("#media-seekbar", SeekBar)
    sb.position = pos
    sb.duration = dur
    sb.playing = (self.state == "playing")
    # Auto-reveal timeline once duration known and threshold exceeded
    if self._show_timeline and not sb.display:
        if self._cfg.timeline_auto_s == 0 or dur > self._cfg.timeline_auto_s:
            sb.display = True

def _on_end(self) -> None:
    self.state = "stopped"
    app = self.app
    app._active_media_count = max(0, getattr(app, "_active_media_count", 0) - 1)
    self.post_message(self.PlaybackEnded())

def _set_error(self, msg: str) -> None:
    self.state = "error"
    self.title = msg

def on_unmount(self) -> None:
    if self._poller: self._poller.stop()
    if self._ctrl:   self._ctrl.stop()
```

---

## 6. Integration into output pipeline

### 6a. Path A — Model prose text (`response_flow.py`)

`ResponseFlowEngine` gains a `_mount_media_callback` attribute, set by
`HermesApp` at construction. **Important:** `process_line()` runs inside
`_consume_output` which is a `@work(thread=True)` worker — the callback must
therefore use `call_from_thread` to perform DOM mutations:

```python
# Inside HermesApp — wherever ResponseFlowEngine is constructed/configured:
# (nested function captures self cleanly; no standalone helper needed)
def _media_cb(kind: str, url: str) -> None:
    # Called from _consume_output worker thread → must use call_from_thread
    self.call_from_thread(self._mount_inline_media_widget, kind, url)

engine._mount_media_callback = _media_cb

def _mount_inline_media_widget(self, kind: str, url: str) -> None:
    """Mount InlineMediaWidget in output panel. Event-loop only."""
    cfg = _inline_media_config()
    if not cfg.enabled:
        return
    widget = InlineMediaWidget(url=url, kind=kind)
    output = self.query_one(OutputPanel)
    tool_pending = output.query_one(ToolPendingLine)
    output.mount(widget, before=tool_pending)
```

In `ResponseFlowEngine.process_line()` (state `NORMAL`):

```python
if self._mount_media_callback is not None:
    cfg = _inline_media_config()
    if cfg.enabled:
        for url in _YOUTUBE_RE.findall(line):
            if url not in self._emitted_media_urls:
                self._emitted_media_urls.add(url)
                self._mount_media_callback("youtube", url)
        for url in _VIDEO_EXT_RE.findall(line):
            if url not in self._emitted_media_urls:
                self._emitted_media_urls.add(url)
                self._mount_media_callback("video", url)
        for url in _AUDIO_EXT_RE.findall(line):
            if url not in self._emitted_media_urls:
                self._emitted_media_urls.add(url)
                self._mount_media_callback("audio", url)
```

`_emitted_media_urls: set[str]` initialized in `__init__`, reset in `reset()`.

### 6b. Path B — Tool result text (`tool_blocks.py`)

`StreamingToolBlock._try_mount_media()` already handles `MEDIA: /path` (images).
Extend it to also scan for audio/video URLs using the same regexes. Check order:
1. Existing `MEDIA: /path` image detection (unchanged)
2. New: audio URL scan → `InlineMediaWidget(url, "audio")`
3. New: video URL scan → `InlineMediaWidget(url, "video")`
4. New: YouTube URL scan → `InlineMediaWidget(url, "youtube")`

Mount directly (no synthetic `MEDIA_PLAYER:` lines needed — STB already has a
`mount()` method). Config-gated: check `_inline_media_config().enabled` first.

### 6c. `app.py` cleanup

`on_unmount`: query all `InlineMediaWidget` instances and call
`widget.on_unmount()` explicitly as safety net (Textual calls this normally but
belt-and-suspenders for subprocess cleanup):

```python
for w in self.query(InlineMediaWidget):
    try:
        if w._poller: w._poller.stop()
        if w._ctrl:   w._ctrl.stop()
    except Exception:
        pass
```

`_active_media_count: int = 0` initialized in `HermesApp.__init__`.

---

## 7. Thumbnail helpers — `media_player.py`

```python
def _fetch_youtube_thumbnail(url: str) -> str | None:
    """Fetch YouTube thumbnail to a temp file. Returns path or None."""
    # 1. Extract video ID from url (youtube.com/watch?v=ID or youtu.be/ID)
    # 2. Fetch https://img.youtube.com/vi/<ID>/mqdefault.jpg via urllib
    # 3. Write to tempfile.mkstemp(suffix=".jpg")[1]
    # 4. Return path; return None on any network/parse failure

def _extract_video_thumbnail(path_or_url: str) -> str | None:
    """Extract first frame from video via ffmpeg. Returns path or None."""
    # subprocess: ffmpeg -i <url> -vframes 1 -ss 00:00:01 <tmpfile.jpg> -y -loglevel quiet
    # Returns tmpfile path; returns None if ffmpeg not in PATH or subprocess fails
```

Both return a local path that feeds directly into `InlineThumbnail(path)` in
`_on_ready()`. Temp files are not cleaned up — acceptable for session lifetime.

---

## 8. `_inline_media_config()` — `config.py`

```python
@dataclass
class InlineMediaCfg:
    enabled: bool = False
    audio: bool = True
    video_thumbs: bool = True
    show_timeline: bool = True
    timeline_auto_s: int = 30
    player: str = "mpv"
    player_extra_args: list = field(default_factory=list)
    youtube: bool = True
    max_concurrent: int = 2

def _inline_media_config() -> InlineMediaCfg:
    try:
        from hermes_cli.config import read_raw_config
        d = read_raw_config().get("display", {}).get("inline_media", {})
    except Exception:
        d = {}
    return InlineMediaCfg(
        enabled=bool(d.get("enabled", False)),
        audio=bool(d.get("audio", True)),
        video_thumbs=bool(d.get("video_thumbs", True)),
        show_timeline=bool(d.get("show_timeline", True)),
        timeline_auto_s=int(d.get("timeline_auto_s", 30)),
        player=str(d.get("player", "mpv")),
        player_extra_args=list(d.get("player_extra_args", [])),
        youtube=bool(d.get("youtube", True)),
        max_concurrent=int(d.get("max_concurrent", 2)),
    )
```

---

## 9. Files that move together

| Changed | Test file |
|---|---|
| `hermes_cli/tui/media_player.py` (new) | `tests/tui/test_inline_media.py` |
| `hermes_cli/tui/widgets.py §SeekBar,InlineMediaWidget` | `tests/tui/test_inline_media.py` |
| `hermes_cli/tui/tool_blocks.py §_try_mount_media` | `tests/tui/test_inline_media.py` |
| `hermes_cli/tui/response_flow.py §process_line,reset` | `tests/tui/test_inline_media.py` |
| `hermes_cli/tui/app.py §__init__,on_unmount,BrowseAnchorType,_rebuild_browse_anchors,on_key,_mount_inline_media_widget` | `tests/tui/test_inline_media.py` |
| `hermes_cli/tui/media_player.py §_short_url` (also imported by `app.py`) | `tests/tui/test_inline_media.py` |
| `hermes_cli/config.py §DEFAULT_CONFIG,InlineMediaCfg` | `tests/tui/test_inline_media.py` |
| `cli.py §CliAgent.__init__` (system prompt hint) | `tests/tui/test_inline_media.py` |

---

## 10. Test plan (~45 tests in `tests/tui/test_inline_media.py`)

### `TestUrlDetection` (7)
```
test_audio_url_detected_mp3
test_audio_url_detected_ogg
test_audio_url_not_detected_non_audio
test_video_url_detected_mp4
test_youtube_url_detected_watch
test_youtube_url_detected_short
test_url_deduplication_same_url_twice
```

### `TestMpvController` (8) — mock subprocess + socket
```
test_start_builds_correct_args_audio
test_start_builds_correct_args_video
test_ipc_send_quit_on_stop
test_pause_sends_correct_command
test_resume_sends_correct_command
test_seek_sends_absolute_command
test_get_position_returns_float
test_ipc_failure_returns_none
```

### `TestMpvPoller` (3)
```
test_poller_calls_on_tick
test_poller_calls_on_end_when_process_exits
test_poller_stops_on_stop_event
```

### `TestSeekBar` (7)
```
test_render_shows_play_icon_when_not_playing
test_render_shows_pause_icon_when_playing
test_render_progress_proportional
test_click_seeks_proportional_accounting_for_icon_width
test_left_arrow_seeks_back_5s
test_right_arrow_seeks_forward_5s
test_seek_clamps_at_zero_and_duration
```

### `TestInlineMediaWidget` (7)
```
test_state_loading_on_mount
test_seekbar_always_composed
test_seekbar_hidden_when_timeline_auto_s_nonzero
test_seekbar_visible_immediately_when_timeline_auto_s_zero
test_on_tick_reveals_seekbar_when_duration_exceeds_threshold
test_on_end_transitions_to_stopped_decrements_count
test_unmount_stops_poller_and_ctrl
```

### `TestThumbnailFetch` (2)
```
test_youtube_thumbnail_url_constructed_correctly
test_video_thumbnail_skips_if_ffmpeg_missing
```

### `TestInlineMediaConfig` (4)
```
test_config_defaults
test_config_enabled_false_skips_detection
test_config_max_concurrent_respected
test_system_prompt_hint_appended_when_enabled
```

### `TestMediaPlayerIntegration` (2)
```
test_tool_block_mounts_widget_on_audio_url
test_response_flow_calls_mount_callback_on_audio_url
```

### `TestBrowseAnchorMedia` (5)
```
test_media_anchor_type_exists_in_enum
test_rebuild_anchors_includes_inline_media_widget
test_rebuild_anchors_media_label_audio
test_rebuild_anchors_media_label_youtube
test_jump_anchor_media_filter_skips_non_media
```

---

## 11. Implementation order

| Step | Work |
|---|---|
| 1 | `InlineMediaCfg` + `_inline_media_config()` + `DEFAULT_CONFIG` entry |
| 2 | `_AUDIO_EXT_RE` / `_VIDEO_EXT_RE` / `_YOUTUBE_RE` in `media_player.py`; `_resolve_youtube_url()` helper |
| 3 | `media_player.py` — `MpvController` (`resolved_url`, IPC socket retry) + `MpvPoller` + thumbnail helpers |
| 4 | `SeekBar` — `can_focus`, instance callbacks, click-seek with icon-offset calculation |
| 5 | `InlineMediaWidget` — `__init__`, `compose`, `on_mount`, `_prepare`, `_on_ready`, playback control |
| 6 | Path A: `ResponseFlowEngine._mount_media_callback` + `_emitted_media_urls` + `HermesApp._mount_inline_media_widget` |
| 7 | Path B: extend `STB._try_mount_media()` for audio/video/YouTube URLs |
| 8 | `app.py`: `_active_media_count`, `on_unmount` cleanup |
| 9 | Browse-mode anchor wiring (§12) |
| 10 | 45 tests (including §14 hint test) |

---

## 12. Browse-mode support

### 12a. `BrowseAnchorType.MEDIA`

```python
class BrowseAnchorType(enum.Enum):
    TURN_START = "turn_start"
    CODE_BLOCK = "code_block"
    TOOL_BLOCK = "tool_block"
    MEDIA      = "media"
```

### 12b. `_rebuild_browse_anchors()` — one new `elif`

```python
elif isinstance(widget, InlineMediaWidget):
    anchors.append(BrowseAnchor(
        anchor_type=BrowseAnchorType.MEDIA,
        widget=widget,
        label=f"Media · {widget._kind} · {_short_url(widget._url)}",
        turn_id=turn_id,
    ))
```

### 12c. `_short_url()` helper — module-level in `media_player.py`

Defined in `media_player.py` (not `app.py`) — both `app.py` and `widgets.py`
import it from there. Avoids circular import (`widgets.py` ← `app.py`).

```python
def _short_url(url: str) -> str:
    """Return last path segment or YouTube ID. Max 24 chars."""
    from urllib.parse import urlparse, parse_qs
    parsed = urlparse(url)
    # YouTube: extract v= param
    qs = parse_qs(parsed.query)
    if "v" in qs:
        return qs["v"][0][:24]
    # youtu.be/ID
    if "youtu.be" in parsed.netloc:
        return parsed.path.lstrip("/")[:24]
    # Generic: last path segment
    seg = parsed.path.rstrip("/").rsplit("/", 1)[-1]
    return (seg[:21] + "…") if len(seg) > 24 else seg
```

### 12d. Keybindings

In `on_key` browse-mode block:

```python
elif key == "m":
    self._jump_anchor(+1, BrowseAnchorType.MEDIA)
elif key == "M":
    self._jump_anchor(-1, BrowseAnchorType.MEDIA)
```

`m` / `M` — forward/back through media anchors. Consistent with `{`/`}` for
code blocks, `Alt+↑↓` for turns.

### 12e. Playback activation from browse mode

When focused on a media anchor in browse mode, `Enter` activates the widget
(standard Textual focus behavior — triggers `action_play_pause` if the widget
has that binding). No auto-play on jump — unexpected audio starting while
navigating would be disruptive.

No additional `p` binding needed; `Enter` on a focused widget is sufficient.

---

## 13. Constraints

- No blocking I/O on event loop. All mpv subprocess, IPC, and thumbnail fetches
  in `@work(thread=True)` or daemon threads.
- `call_from_thread` for all DOM mutations from worker threads.
- IPC socket retry: up to 1s after `start()` before giving up on IPC availability.
- mpv IPC uses UNIX socket — Linux/macOS only. Windows: `_ipc_send` always
  returns `None`; no seek timeline (SeekBar stays hidden); play/stop only.
- `yt-dlp` optional: if not in PATH, pass YouTube URL directly to mpv.
- `ffmpeg` optional: if not found, `_extract_video_thumbnail` returns `None`
  (no thumbnail; widget still functions for playback).
- Temp files from thumbnail extraction not cleaned up — acceptable for session
  lifetime. Future: add `tempfile` tracking + cleanup on app `on_unmount`.
- Concurrent limit: hard cap at `max_concurrent`. Enforced in `_start_playback`;
  `_active_media_count` is event-loop-only (no lock needed).
- `enabled: false` default — zero overhead, no URL scanning, no subprocess
  activity when off.

---

## 14. Agent system prompt hint

When `inline_media.enabled = true`, append a short capability hint to
`self.system_prompt` in `CliAgent.__init__` (same place other config-driven
prompt fragments are assembled):

```python
# In CliAgent.__init__, after self.system_prompt is set from config/env:
_media_cfg = _inline_media_config()
if _media_cfg.enabled:
    _kinds: list[str] = []
    if _media_cfg.audio:
        _kinds.append("audio files (mp3, wav, ogg, flac, aac, m4a, opus)")
    if _media_cfg.video_thumbs:
        _kinds.append("video files (mp4, mkv, webm, mov)")
    if _media_cfg.youtube:
        _kinds.append("YouTube URLs")
    if _kinds:
        _hint = (
            "The terminal supports inline media playback. "
            "When referencing " + ", ".join(_kinds) + ", "
            "include the bare URL on its own line so the player renders automatically. "
            "Example: \"Here's the track:\\nhttps://example.com/song.mp3\""
        )
        self.system_prompt = (
            (self.system_prompt + "\n\n" + _hint).strip()
        )
```

**Rules:**
- Injected only when `enabled = true` — zero prompt overhead when off.
- Appended after user-configured `system_prompt` (never prepended — user's
  prompt takes precedence in tone/priority).
- Hint is dynamic: only mentions enabled sub-features (`audio`, `video_thumbs`,
  `youtube`). If user disables e.g. `youtube: false`, hint omits it.
- No new config field needed — controlled entirely by existing sub-flags.
- `_inline_media_config()` import in `cli.py` comes from `media_player.py`
  (same import as elsewhere).

**Tests:** no new test class needed — covered by existing
`TestInlineMediaConfig.test_config_enabled_false_skips_detection`. Add one
test to `TestInlineMediaConfig`:

```
test_system_prompt_hint_appended_when_enabled
    _inline_media_config returns enabled=True, audio=True, youtube=True
    → self.system_prompt contains "inline media playback"
    → hint mentions "audio files" and "YouTube URLs"
    → hint NOT present when enabled=False
```

Update test count: **45 tests**.
