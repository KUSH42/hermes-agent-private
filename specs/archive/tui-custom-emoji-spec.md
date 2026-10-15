# Custom Emoji Support

**Status:** Draft v2 (reviewed)  
**Priority:** P1  
**Depends on:** math-charts (implemented), kitty-graphics (implemented)  
**Goal:** Allow users to define custom emoji images in `$HERMES_HOME/emojis/` with descriptions; agent learns when to use them via system prompt injection; `:name:` references in agent responses render as inline images when the terminal supports them.

---

## 2. Problem

The agent has no persona-specific reaction vocabulary. Users can't make the agent express nuanced emotional context (platform-style emojis) or maintain a consistent expressive identity. Twitch/Discord-style custom emotes are the standard solution — small named images with usage context injected into the model's context window.

Three gaps:
1. No mechanism to define named image-backed reactions
2. No system prompt injection pathway to teach the agent emoji names + usage context
3. No `:name:` substitution in TUI response rendering

---

## 3. Goals

1. `$HERMES_HOME/emojis/` directory stores emoji images; filenames (without extension) are emoji names.
2. `$HERMES_HOME/emojis.md` is the housekeeping file: one line per emoji, format `:name: - description`.
3. When `display.custom_emojis` is `on` or `auto`, `EmojiRegistry` is loaded at startup and emoji descriptions are injected into the system prompt.
4. `:name:` tokens in agent prose responses are detected and replaced with inline images when the terminal supports real image rendering (TGP or Sixel only).
5. When images are unavailable but emojis are enabled, the agent still receives the emoji context; `:name:` in responses is displayed as-is (colons preserved as fallback text).
6. Config-gated: `display.custom_emojis: auto|on|off`. `auto` = behaves like `on` — emoji context always injected, images rendered only when terminal supports them.

---

## 4. Non-Goals

- Emoji autocomplete in `HermesInput` (future).
- Downloading emoji packs from remote sources.
- Serving emoji over HTTP or any network path.
- Enforcing a specific image format — any PIL-readable format works.

---

## 5. Design

### 5.1 Directory layout

```
$HERMES_HOME/
  emojis/
    pepeLaugh.png
    pepeCry.png
    pepeCool.webp
    monkaS.png
  emojis.md          # housekeeping file
```

`emojis.md` format:
```markdown
# Custom Emojis

:pepeLaugh: - Use when something is genuinely funny or absurd
:pepeCry: - Use when sad or expressing disappointment
:pepeCool: - Use when acting smug or unbothered
:monkaS: - Use when something is tense or concerning
```

Lines not matching `:name: - description` are ignored (allows headings, comments, blank lines).

### 5.2 EmojiRegistry

New module `hermes_cli/tui/emoji_registry.py`.

```python
@dataclass
class EmojiEntry:
    name: str        # canonical name, lowercase for lookup
    path: Path       # absolute path to image file
    description: str # from emojis.md, empty string if not in md

class EmojiRegistry:
    def __init__(self, emojis_dir: Path, md_path: Path | None = None): ...
    def load(self) -> None: ...               # scans dir, parses md
    def get(self, name: str) -> EmojiEntry | None: ...  # case-insensitive
    def all_entries(self) -> list[EmojiEntry]: ...
    def system_prompt_block(self) -> str: ...  # formatted for injection
    def is_empty(self) -> bool: ...
```

**`load()` algorithm:**
1. Scan `emojis_dir` for files with PIL-readable extensions (`.png`, `.jpg`, `.jpeg`, `.gif`, `.webp`, `.bmp`).
   GIFs are included. Animated GIFs (`n_frames > 1`) render via `AnimatedEmojiWidget`; single-frame GIFs use `InlineImage`.
   Build `name → path` map (key = `stem.lower()`).
2. If `md_path` exists, parse it: for each line matching `^:([a-zA-Z0-9_-]+):\s*-\s*(.+)`, record `(name.lower(), description.strip())`.
3. Build `EmojiEntry` list: union of dir names + md names (dir is authoritative for path; md-only entries with no file are skipped; file entries with no md entry get `description=""`).

**`system_prompt_block()`** returns:
```
[Custom emojis available — use these in your responses by writing :name: exactly:]
:pepeLaugh: — Use when something is genuinely funny or absurd
:pepeCry: — Use when sad or expressing disappointment
:pepeCool: — Use when acting smug or unbothered
:monkaS: — Use when something is tense or concerning
```
Entries with empty description are included with `(no description)`.

**Case-insensitive lookup**: `get("PepeLaugh")` → same as `get("pep​elaugh")`.

### 5.3 System prompt injection

In `cli.py main()`, after the math/mermaid hint block:

```python
# Custom emoji context injection
if getattr(cli, "_custom_emojis_enabled", False):
    registry = EmojiRegistry(
        Path(os.environ.get("HERMES_HOME", str(Path.home() / ".hermes"))) / "emojis",
        Path(os.environ.get("HERMES_HOME", str(Path.home() / ".hermes"))) / "emojis.md",
    )
    registry.load()
    if not registry.is_empty():
        cli._emoji_registry = registry
        cli.system_prompt = (cli.system_prompt or "") + "\n\n" + registry.system_prompt_block()
```

`cli._emoji_registry` stored on the `CliAgent` instance for later use by the TUI app.

In `CliAgent.__init__`, after math config:
```python
self._custom_emojis_enabled: bool = CLI_CONFIG["display"].get("custom_emojis", "auto") != "off"
self._emoji_registry: "EmojiRegistry | None" = None
```

Pass registry and flags to TUI app when setting up `_tui_app`:
```python
_tui_app._emoji_registry = self._emoji_registry
_tui_app._emoji_reasoning_enabled = CLI_CONFIG.get("emoji", {}).get("reasoning", True)
_tui_app._emoji_images_enabled = _has_image_support()  # import from response_flow.py or duplicate inline
```

### 5.4 Response-line emoji substitution in ResponseFlowEngine

`ResponseFlowEngine.__init__` gains:
```python
_app = getattr(panel, "app", None)
self._emoji_registry: "EmojiRegistry | None" = getattr(_app, "_emoji_registry", None)
self._emoji_images_enabled: bool = _has_image_support()  # checks terminal caps
```

Where `_has_image_support()`:
```python
def _has_image_support() -> bool:
    from hermes_cli.tui.kitty_graphics import get_caps, GraphicsCap
    caps = get_caps()
    return caps in (GraphicsCap.TGP, GraphicsCap.SIXEL)
```
Halfblock (`GraphicsCap.HALFBLOCK`) is not sufficient — emoji rendering is either a real image (TGP/Sixel) or text fallback. No halfblock intermediate.

**Regex (module-level):**
```python
_EMOJI_RE = re.compile(r":([a-zA-Z0-9_-]+):")
```

**In `process_line()` NORMAL state**, after inline math, before `_block_buf.process_line()`:
```python
if self._emoji_registry is not None:
    raw, emoji_refs = self._extract_emoji_refs(raw)
else:
    emoji_refs = []
```

After `write_with_source(text, prose_log)`:
```python
for name, original_token in emoji_refs:
    self._mount_emoji(name)
```

**`_extract_emoji_refs(raw)`**: scans `raw` for `:name:` tokens. For each match, if `self._emoji_registry.get(name)` returns an entry:
- If `self._emoji_images_enabled`: replace token with `""` (empty — image will appear below), collect `(name, token)`.
- Else: leave token as-is (fallback text), do NOT collect.
Returns `(modified_raw, refs_list)`.

**`_mount_emoji(name)`**: `process_line()` runs in a `_consume_output` worker (off event loop).
All DOM mutations must go through `call_from_thread`:
```python
def _mount_emoji(self, name: str) -> None:
    entry = self._emoji_registry.get(name)
    if entry is None or not entry.path.exists():
        return
    from hermes_cli.tui.widgets import InlineImage
    from hermes_cli.tui.emoji_registry import AnimatedEmojiWidget
    panel = self._panel
    app = panel.app
    cell_h = getattr(entry, "cell_height", 1)
    is_animated = (
        entry.path.suffix.lower() == ".gif"
        and getattr(entry, "n_frames", 1) > 1
    )
    def _do_mount() -> None:
        try:
            widget = (
                AnimatedEmojiWidget(entry)
                if is_animated
                else InlineImage(image=entry.path, max_rows=cell_h)
            )
            panel.mount(widget, before=panel._thinking_widget)
        except Exception:
            pass
    app.call_from_thread(_do_mount)
```

Images mount on the `MessagePanel` before `_thinking_widget` (same position contract as math
blocks and mermaid diagrams). They appear in sequence after the prose text on the line where
`:name:` occurred. `InlineImage` has no `max_cols` param — width is determined by the pixel
dimensions of the normalized image (TGP/Sixel protocols transmit exact pixel dimensions).

### 5.5 Animated GIF playback

GIFs with `n_frames > 1` use `AnimatedEmojiWidget` instead of `InlineImage`.
Static GIFs (`n_frames == 1`) and all non-GIF formats use `InlineImage` (existing path).

**`AnimatedEmojiWidget(Widget)`** — new class in `emoji_registry.py`:

```python
class AnimatedEmojiWidget(Widget):
    """Cycles through GIF frames using TGP image-replace or Sixel re-render."""
    DEFAULT_CSS = "AnimatedEmojiWidget { height: 1; }"

    def __init__(self, entry: EmojiEntry, **kwargs) -> None:
        super().__init__(**kwargs)
        self._entry = entry
        self._frames: list[PIL.Image.Image] = []
        self._delays: list[float] = []       # per-frame duration in seconds
        self._current_frame: int = 0
        self._timer: Timer | None = None
```

**`on_mount()`** — `@work(thread=True)`:
1. Open GIF with PIL: `img = Image.open(entry.path)`.
2. Extract all frames + delays: iterate `range(getattr(img, "n_frames", 1))`, call `img.seek(i)`, copy frame with `img.convert("RGBA")`, read `img.info.get("duration", 100)` ms delay.
3. Store in `self._frames`, `self._delays`.
4. `call_from_thread(self._start_animation)`.

**`_start_animation()`** (event-loop thread):
- If only 1 frame or TGP/Sixel unavailable: mount `InlineImage(image=entry.path, max_rows=entry.cell_height)` as child and return.
- Else: start `self._timer = self.set_interval(self._delays[0], self._advance_frame)`.

**`_advance_frame()`** (event-loop, called by timer):
1. Advance `_current_frame = (_current_frame + 1) % len(_frames)`.
2. Cancel timer, restart with `self._delays[_current_frame]` (per-frame delay from GIF).
3. Force repaint: `self.refresh()`.

**`render()`**: returns an `InlineImageRenderable` (or calls the TGP/Sixel render path) for `self._frames[self._current_frame]` at `entry.cell_width × entry.cell_height` cells.

**Terminal cap gate**: TGP supports in-place image update (most faithful). Sixel re-renders each frame — acceptable at low frame rates but may flicker. `HALFBLOCK` cap → fall back to static first frame (no animation).

**`_mount_emoji` selection logic** (in `_do_mount`):
```python
if entry.path.suffix.lower() == ".gif" and getattr(entry, "n_frames", 1) > 1:
    widget = AnimatedEmojiWidget(entry)
else:
    widget = InlineImage(image=entry.path, max_rows=entry.cell_height)
panel.mount(widget, before=panel._thinking_widget)
```

`entry.n_frames` is populated by `load()` after PIL open (set alongside `pil_image`); defaults to 1 for non-GIF and PIL-unavailable paths.

### 5.6 User message emoji resolution

When a user message is echoed in `UserMessagePanel`, `:name:` tokens in the message text
are resolved the same way as agent responses — known names mount `InlineImage` /
`AnimatedEmojiWidget` siblings; unknown tokens pass through as plain text.

**Implementation** — in `app.py`, after `UserMessagePanel` is mounted:

```python
def _echo_user_message(self, text: str) -> None:
    panel = UserMessagePanel(text)
    self.output_panel.mount(panel, before=self.output_panel._thinking_widget)
    if self._emoji_registry is not None and self._emoji_images_enabled:
        self._resolve_user_emoji(text, panel)
```

**`_resolve_user_emoji(text, panel)`** — synchronous, called on event-loop thread:
```python
def _resolve_user_emoji(self, text: str, panel: UserMessagePanel) -> None:
    for m in _EMOJI_RE.finditer(text):
        name = m.group(1)
        entry = self._emoji_registry.get(name)
        if entry is None or not entry.path.exists():
            continue
        try:
            if entry.path.suffix.lower() == ".gif" and getattr(entry, "n_frames", 1) > 1:
                panel.mount(AnimatedEmojiWidget(entry))
            else:
                panel.mount(InlineImage(image=entry.path, max_rows=entry.cell_height))
        except Exception:
            pass
```

`_EMOJI_RE` is imported from `response_flow.py` (module-level, shared). `_emoji_images_enabled` is the same attr read from `HermesApp` (set in `cli.py` alongside registry). No `before=` anchor needed here — all emoji widgets mount at end of `UserMessagePanel` (after the text).

`_resolve_user_emoji` is called on the event-loop thread (inside `_echo_user_message` which is always called via `call_from_thread` from the agent thread), so direct DOM mutation is safe.

### 5.7 ReasoningFlowEngine

Emoji substitution is **enabled in reasoning panels by default**, config-gated by
`emoji.reasoning: true` (mirrors `browse_markers.reasoning` and `display.citations` pattern).

```python
_app = getattr(panel, "app", None)
_reasoning_emojis = getattr(_app, "_emoji_reasoning_enabled", True)
self._emoji_registry: "EmojiRegistry | None" = (
    getattr(_app, "_emoji_registry", None) if _reasoning_emojis else None
)
self._emoji_images_enabled: bool = (
    _has_image_support() if _reasoning_emojis else False
)
```

`_emoji_reasoning_enabled` is a plain attr on `HermesApp`, set from config in `cli.py` alongside
`_custom_emojis_enabled`. When `emoji.reasoning: false`, both fields become `None`/`False` and
`_extract_emoji_refs` short-circuits (registry is None).

### 5.8 Config

In `hermes_cli/config.py` `DEFAULT_CONFIG["display"]`:
```yaml
custom_emojis: "auto"   # auto|on|off — "off" disables entirely; "auto"/"on" both enable
```

In `DEFAULT_CONFIG["emoji"]`:
```yaml
emoji:
  max_cell_width: 4    # max rendered width in terminal cells
  max_cell_height: 1   # FIXED at 1 — clamped regardless of user value
  disk_cache: true
  reasoning: true      # enable emoji substitution in ReasoningPanel (default on)
```

### 5.9 emojis.md housekeeping UX

The file is user-managed. No auto-generation. When `emojis/` dir exists but `emojis.md` is absent, registry still loads files (descriptions are empty strings, agent gets `(no description)` entries). This is intentional — emojis with no descriptions are still usable.

### 5.10 Image normalization — oversized and weird-aspect-ratio handling

Raw emoji images may be any size (512×512 common, wide banners, tall portraits). Left untreated, they render as enormous halfblock grids or are distorted by naive cell-size assumptions. Normalization runs once on `EmojiRegistry.load()` and produces a `PIL.Image` + computed `(cell_width, cell_height)` tuple stored on `EmojiEntry`.

**`EmojiEntry` gains two fields:**

```python
@dataclass
class EmojiEntry:
    name: str
    path: Path
    description: str
    pil_image: "PIL.Image.Image | None" = None   # normalized first frame; None if PIL unavailable
    cell_width: int = 2                           # computed from aspect ratio; default 2×1
    cell_height: int = 1
    n_frames: int = 1                             # >1 for animated GIFs; 1 for all others
```

`n_frames` is populated by `load()` after PIL open: `getattr(img, "n_frames", 1)`. For non-GIF formats PIL does not expose `n_frames`; `getattr` defaults to 1 correctly.

**Line-height constraint (non-negotiable):** emoji `cell_height` is always 1. An emoji must occupy exactly one terminal row — the same vertical space as a character in the surrounding text. This ensures prose lines with emoji take identical height to plain text lines. `max_cell_height` in config is accepted but clamped to 1.

**`normalize_emoji(path, cfg, cell_px) -> tuple[PIL.Image.Image, int, int]`**

New function in `emoji_registry.py`:

```python
def normalize_emoji(
    path: Path,
    max_cell_width: int,   # from config emoji.max_cell_width (default 4)
    max_cell_height: int,  # always 1 (line-height constraint); config value ignored beyond clamping
    cell_px_w: int,        # terminal cell width in pixels (from _cell_px(); fallback 8)
    cell_px_h: int,        # terminal cell height in pixels (from _cell_px(); fallback 16)
) -> "tuple[PIL.Image.Image, int, int]":
    """
    Load + resize image to fit within the max cell budget while preserving aspect ratio.
    cell_height is always 1 (line-height invariant).
    Returns (normalized_pil_image, cell_width, cell_height=1).
    """
    from PIL import Image
    img = Image.open(path).convert("RGBA")
    px_w, px_h = img.size

    # Compute optimal cell dimensions from image pixel dimensions
    # cell_px_w/h are never 0 here (caller passes fallback 8/16)
    raw_cw = max(1, round(px_w / cell_px_w))
    raw_ch = max(1, round(px_h / cell_px_h))

    # Apply aspect ratio preservation: scale uniformly so neither axis exceeds the max
    scale = min(max_cell_width / raw_cw, max_cell_height / raw_ch)
    cell_w = max(1, round(raw_cw * scale))
    cell_h = max(1, round(raw_ch * scale))

    # Clamp to config limits
    cell_w = min(cell_w, max_cell_width)
    cell_h = min(cell_h, max_cell_height)

    # Resize to exact terminal pixel dimensions for the computed cell count
    target_px = (cell_w * cell_px_w, cell_h * cell_px_h)
    img = img.resize(target_px, resample=Image.LANCZOS)
    return img, cell_w, cell_h
```

**Examples at 8×16 px/cell, max_cell_width=4, max_cell_height=1 (always):**

| Input (px) | AR | raw cw/ch | scale=min(4/cw,1/ch) | output cells | output px |
|---|---|---|---|---|---|
| 512×512 | 1:1 | 64×32 | min(0.0625, 0.03125)=0.03125 → cw=2,ch=1 | 2×1 | 16×16 |
| 512×128 | 4:1 | 64×8 | min(0.0625, 0.125)=0.0625 → cw=4,ch=1 | 4×1 | 32×16 |
| 128×512 | 1:4 | 16×32 | min(0.25, 0.03125)=0.03125 → cw=1,ch=1 | 1×1 | 8×16 |
| 64×64 | 1:1 | 8×4 | min(0.5, 0.25)=0.25 → cw=2,ch=1 | 2×1 | 16×16 |
| 16×16 | 1:1 | 2×1 | min(2.0, 1.0)=1 → cw=2,ch=1 | 2×1 | 16×16 |
| 32×8 | 4:1 | 4×1 | min(1.0, 1.0)=1 → cw=4,ch=1 | 4×1 | 32×16 |

All outputs are single-row (cell_height=1 enforced). Width varies by aspect ratio within [1,4] cells.

**Disk thumbnail cache:**

When `emoji.disk_cache: true` (default), normalized thumbnails are persisted to `$HERMES_HOME/emojis/.cache/{name}_{cell_w}x{cell_h}_{cell_px_w}x{cell_px_h}.png`. On `load()`, if a cached thumbnail exists and is newer than the source file (`mtime` check), it is loaded directly (PIL open, no resize). On cell-px change (font resize between sessions), cached filename differs → re-normalizes automatically.

Cache directory is created automatically; ignored by `.gitignore` if the dir is inside a repo. Max cache entries: unbounded (each emoji produces 1 cached file per cell-px configuration; in practice ≤ 1 per emoji per machine).

### 5.11 High-frequency rendering — caching and fast path

**No halfblock pre-render.** Emoji rendering uses TGP or Sixel only (§5.4). `InlineImage` already handles TGP image-id caching and Sixel sequence caching internally. No separate Strip pre-render pipeline is needed.

**What pre-render means here:** §5.10's disk cache of normalized PIL thumbnails is the only pre-computation required. A warm session loads the cached thumbnail directly (PIL open ~1ms). Cold first load is 5–15ms per emoji, but `InlineImage` dispatches large images to a background thread (Phase D `_prepare_tgp_async`), keeping event-loop stall bounded.

**Fast path for repeated same emoji (e.g. 10× `:pepeLaugh:` in one response):**

`InlineImage` widgets with the same `image` path share their TGP image ID via `KittyRenderer` (path-keyed lookup in the renderer). Sixel sequences for the same path are computed once by the first widget and reused. No additional caching layer needed; `entry.path` is the cache key.

**Resize invalidation:**

On cell_px change (`HermesApp.on_resize` detecting `_cell_px() != _last_known_cell_px`), disk-cached thumbnails become stale. `EmojiRegistry.reload_normalized(cell_px_w, cell_px_h)` re-runs normalization for all entries (writes new thumbnails, updates `entry.pil_image + entry.cell_width`).

**Threading**: `reload_normalized` does PIL I/O — must NOT run on the event loop. Schedule via `app.run_worker(lambda: registry.reload_normalized(cpw, cph), thread=True)`. On completion, no DOM mutation is needed (existing `InlineImage` widgets path-key cache remains valid; new emoji mounts after resize will pick up updated `cell_height/width` from entry).

**Throughput characteristics:**

| Phase | Cold | Warm (disk cache hit) |
|---|---|---|
| PIL load + normalize | 5–15ms/emoji | ~1ms/emoji (thumbnail load only) |
| TGP transmission | async thread (Phase D) | ID cached, no retransmit |
| Sixel encoding | ~2–5ms/emoji first | cached per image path |
| Event-loop stall per emoji (TGP) | <1ms (async) | <0.1ms |
| Event-loop stall per emoji (Sixel) | 2–5ms first only | <0.1ms after first |

---

## 6. Design Decisions

**D1: `auto` = always inject, images conditional on caps.**  
Rationale: The agent context hint has value even in terminals without image support. `off` is the only way to suppress both injection and rendering.

**D2: Images appear below the line, not inline within text.**  
Rationale: Terminal image protocols (TGP/Sixel) cannot embed images within a Rich text line. Mounting `InlineImage` siblings is the same pattern used for math blocks and mermaid diagrams. True inline-in-text would require a custom Rich renderable — out of scope.

**D3: `:name:` left as-is in text when images unavailable.**  
Rationale: The token is human-readable. Stripping it silently would remove signal; replacing with `[name]` is arbitrary. Agent-typed `:pepeLaugh:` is self-explanatory.

**D4: `EmojiRegistry` created in `main()`, not in `CliAgent.__init__`.**  
Rationale: `$HERMES_HOME` needs to be resolved at startup when the config is also loaded. `main()` is already the canonical place for system prompt assembly (math hint, worktree note).

**D5: Case-insensitive lookup, case-preserving storage.**  
Rationale: Agent might write `:PepeLaugh:` or `:pepelau​gh:` inconsistently. Lookup normalises to lowercase. The `EmojiEntry.name` stores original casing from the directory.

**D6: `_extract_emoji_refs` skips unknown names.**  
Rationale: `:smile:` and other standard markdown/text emoji are common. Only names that exist in the registry trigger substitution.

---

## 7. Configuration

In `hermes_cli/config.py`:
```yaml
# $HERMES_HOME/hermes_config.yaml  (display section)
display:
  custom_emojis: "auto"   # auto|on|off
  # auto: inject emoji context into system prompt; render as images when terminal supports
  # on:   same as auto
  # off:  disable entirely (no context injection, no image rendering)

emoji:
  max_cell_width: 4        # max rendered width in terminal cells (aspect-ratio scaling stays within this)
  max_cell_height: 1       # FIXED at 1 — emojis must never exceed normal text line height
  disk_cache: true         # persist normalized thumbnails to emojis/.cache/ for fast warm loads
  reasoning: true          # emoji substitution active in ReasoningPanel (default on)
```

`HERMES_HOME` defaults to `~/.hermes/`. Emoji images: `$HERMES_HOME/emojis/*.{png,jpg,webp,...}`. Housekeeping file: `$HERMES_HOME/emojis.md`. Thumbnail cache: `$HERMES_HOME/emojis/.cache/`.

---

## 8. Files Changed

**New files:**
- `hermes_cli/tui/emoji_registry.py` — `EmojiEntry`, `EmojiRegistry`, `normalize_emoji`, `AnimatedEmojiWidget`
- `tests/tui/test_emoji_registry.py` — 50 tests

**Modified files:**
- `hermes_cli/config.py` — add `display.custom_emojis: "auto"` and `emoji:` block (with `reasoning: true`)
- `cli.py` — `CliAgent.__init__` emoji attrs; `main()` registry init + system prompt injection; TUI app attr passthrough (`_emoji_registry`, `_emoji_reasoning_enabled`, `_emoji_images_enabled`)
- `hermes_cli/tui/response_flow.py` — `_EMOJI_RE`, `_has_image_support()`, `_extract_emoji_refs()`, `_mount_emoji()`, emoji fields in `ResponseFlowEngine.__init__` and `ReasoningFlowEngine.__init__`
- `hermes_cli/tui/app.py` — `_echo_user_message` gains `_resolve_user_emoji()`; `on_resize` / cell_px change handler schedules `registry.reload_normalized()` via `run_worker(thread=True)`

---

## 9. Implementation Plan

**Step 0 — Config scaffolding**
- Add `"custom_emojis": "auto"` to `DEFAULT_CONFIG["display"]` and `"emoji"` block (`max_cell_width`, `max_cell_height`, `disk_cache`) in `hermes_cli/config.py`.

**Step 1 — EmojiRegistry + normalization**
- Create `hermes_cli/tui/emoji_registry.py` with `EmojiEntry` dataclass (add `pil_image`, `cell_width`, `cell_height` fields) and `EmojiRegistry` class.
- Implement `load()`: dir scan, md parse, merge; for each entry call `normalize_emoji()` if PIL available; store `pil_image`, `cell_width`, `cell_height` on entry; if `disk_cache=True`, persist thumbnail and check mtime on subsequent loads.
- Implement `normalize_emoji(path, max_cell_width, max_cell_height, cell_px_w, cell_px_h) -> (Image, cw, ch)` per §5.10 algorithm.
- Implement `get()` (case-insensitive), `all_entries()`, `system_prompt_block()`, `is_empty()`.
- Implement `EmojiRegistry.reload_normalized(cell_px_w, cell_px_h)` for resize invalidation per §5.11.

**Step 2 — CliAgent wiring**
- Add `_custom_emojis_enabled` and `_emoji_registry` attrs to `CliAgent.__init__`.
- In `main()` after math hint: instantiate `EmojiRegistry` (read `emoji.*` config for normalization params), call `load()`, append `system_prompt_block()` to `cli.system_prompt` when non-empty.
- Pass `_emoji_registry` to `_tui_app`.
- In `app.py`: add cell_px change check in resize handler → schedule `registry.reload_normalized(cell_px_w, cell_px_h)` via `run_worker(thread=True)` (PIL I/O must stay off event loop).

**Step 3 — ResponseFlowEngine emoji substitution**
- Add `_EMOJI_RE` module-level regex to `response_flow.py`.
- Add `_has_image_support()` helper (imports `get_caps` lazily).
- Add `_emoji_registry` and `_emoji_images_enabled` fields to `ResponseFlowEngine.__init__`.
- Add same fields to `ReasoningFlowEngine.__init__` per §5.7 (enabled by default, gated by `emoji.reasoning`).
- Implement `_extract_emoji_refs(raw)` and `_mount_emoji(name)`.
- In `_mount_emoji`: use `entry.cell_height` as `max_rows` (always 1); width is implicit in normalized pixel dims. Select `AnimatedEmojiWidget` for animated GIFs, `InlineImage` for all others. All mounts via `call_from_thread(_do_mount)` — `process_line` runs in worker.
- Wire into `process_line()` NORMAL state: call extract, write prose, then call `_mount_emoji` for each collected ref.

**Step 4 — AnimatedEmojiWidget**
- Implement `AnimatedEmojiWidget(Widget)` in `emoji_registry.py` per §5.5 (frame extraction `@work(thread=True)`, `set_interval` frame cycling, TGP/Sixel cap gate, Sixel/HALFBLOCK static fallback).
- Add `n_frames` field to `EmojiEntry`; populate in `load()`.

**Step 5 — User message emoji resolution**
- Add `_resolve_user_emoji(text, panel)` to `HermesApp` per §5.6.
- Wire into `_echo_user_message` after `UserMessagePanel` mount.
- Pass `_emoji_images_enabled` to app from `cli.py`.

**Step 6 — Tests**
- Write `tests/tui/test_emoji_registry.py` (50 tests, see §16).

---

## 10. State Changes

| Field | Owner | Type | Set by | Read by |
|---|---|---|---|---|
| `_custom_emojis_enabled` | `CliAgent` | `bool` | `__init__` from config | `main()` |
| `_emoji_registry` | `CliAgent` | `EmojiRegistry \| None` | `main()` | `main()`, `_tui_app` |
| `_tui_app._emoji_registry` | `HermesApp` | `EmojiRegistry \| None` | `main()` via passthrough | `ResponseFlowEngine.__init__` |
| `_emoji_registry` | `ResponseFlowEngine` | `EmojiRegistry \| None` | `__init__` from `panel.app` | `process_line()` |
| `_emoji_images_enabled` | `ResponseFlowEngine` | `bool` | `__init__` via `_has_image_support()` | `_extract_emoji_refs()` |
| `_emoji_reasoning_enabled` | `HermesApp` | `bool` | `cli.py` passthrough from config | `ReasoningFlowEngine.__init__` |
| `_emoji_images_enabled` | `HermesApp` | `bool` | `cli.py` via `_has_image_support()` | `_resolve_user_emoji()` |

---

## 11. Capabilities Required

No new capability gates. Emoji images use the existing `InlineImage` widget path (already gated on terminal caps). Config opt-out via `display.custom_emojis: off`.

---

## 12. Cost Impact

- System prompt addition: ~50–200 tokens per turn (proportional to number of emojis × description length). For 10 emojis at 10 words each ≈ 100 tokens/turn.
- No additional tool calls or API overhead.
- `EmojiRegistry.load()` runs once at startup: filesystem scan + md parse + normalization. Per emoji: ~1ms PIL open + ~2ms resize (disk cache hit: ~0.5ms). For 20 emojis: ~30–60ms (one-time, synchronous on startup path, acceptable).
- Disk cache: ~1–5KB per thumbnail; `.cache/` grows by at most 1 file per emoji per cell-px configuration.
- Memory: `EmojiEntry.pil_image` holds normalized PIL image. For 20 emojis at 32×32 RGBA = 20 × 4KB = ~80KB total; negligible.
- Per-token rendering (warm): InlineImage path-based TGP/Sixel cache hit. Event-loop stall < 0.1ms per emoji after first render.

---

## 13. Error Conditions

| Condition | Handling |
|---|---|
| `emojis/` dir absent | `EmojiRegistry.is_empty()` returns True; no injection; no substitution |
| `emojis.md` absent | Dir scan proceeds; all entries get `description=""` |
| Corrupt/unreadable image file | `InlineImage` handles gracefully (existing error path); `_mount_emoji` catches exception |
| PIL not installed | `normalize_emoji()` skipped; `pil_image=None`, `cell_height/width` default (1/2). `InlineImage(image=entry.path)` still renders for TGP (reads raw bytes). Token stripped from prose text as normal. `AnimatedEmojiWidget` falls back to static display (can't extract frames). |
| `:name:` in code blocks | `_extract_emoji_refs` not called for `IN_CODE` / `IN_INDENTED_CODE` / `IN_SOURCE_LIKE` / `IN_MATH` states — raw lines pass through unchanged |
| Large emoji image (e.g. 512×512) | `normalize_emoji()` downscales to fit within `max_cell_width × max_cell_height` cells, preserving aspect ratio via uniform scale; pixel output is always `cell_w × cell_px_w` by `cell_h × cell_px_h` |
| Weird aspect ratio (e.g. 512×8 banner) | Uniform scale → one dimension hits min(1 cell); other fits; result may be 4×1 or 1×1 cells |
| PIL not available | `normalize_emoji()` skipped; `pil_image=None`; `_mount_emoji` falls through to `InlineImage` (shows placeholder); text token preserved as fallback |
| disk_cache dir unwritable | Cache write silently skipped; normalization re-runs on next load (slower warm start, correct behavior) |
| Disk cache stale (source file newer than cache) | mtime check in `load()` detects staleness → re-normalizes + overwrites cache |
| HALFBLOCK-only terminal (no TGP/Sixel) | `_has_image_support()` returns False; `:name:` tokens left as text; emoji context still injected into system prompt |
| Animated GIF, PIL unavailable | `AnimatedEmojiWidget.on_mount` can't extract frames; falls back to `InlineImage(image=entry.path)` (TGP renders first frame from raw bytes) |
| Animated GIF, Sixel-only terminal | `AnimatedEmojiWidget._start_animation` detects non-TGP cap; falls back to static first-frame display via `InlineImage` |
| `:name:` in user message, images disabled | `_resolve_user_emoji` short-circuits (`_emoji_images_enabled=False`); token left in message text |
| cell_px=(0,0) from ioctl | `normalize_emoji` uses fallback (8,16); on first successful `_cell_px()` call (after font load), `on_resize` triggers `reload_normalized()` + re-render |
| `_emoji_registry` not set on app | `getattr(_app, "_emoji_registry", None)` returns None; all emoji paths short-circuit |

---

## 14. Determinism Impact

No effect on deterministic mode. Emoji substitution is output-side only. System prompt injection is deterministic (same registry → same block).

---

## 15. Backward Compatibility

- `display.custom_emojis` defaults to `"auto"`. When `emojis/` dir is absent (the common case for new installs), `EmojiRegistry.is_empty()` = True and nothing changes — zero behaviour delta for existing users.
- `emojis.md` absent is valid; no error.
- `ReasoningFlowEngine` gains two new attrs (both disabled), no behaviour change.

---

## 16. Test Plan

| Step | Tests | Focus |
|---|---|---|
| 1 (EmojiRegistry) | 10 | load() dir scan, md parse, merge, case-insensitive get, empty dir, absent md, unknown extension skipped, gif/webp included, is_empty(), system_prompt_block() format |
| 2 (CLI wiring) | 5 | system prompt appended when registry non-empty; not appended when empty; _emoji_registry passed to TUI app; config `off` suppresses; `_emoji_reasoning_enabled` passed to app |
| 3 (ResponseFlowEngine) | 13 | _extract_emoji_refs known name → stripped + collected; unknown name → unchanged; no-op in IN_CODE; no-op when registry None; no-op when images disabled (fallback text preserved); _mount_emoji dispatches via call_from_thread; _mount_emoji path-not-found no-ops; multiple emojis in one line; emoji regex doesn't match empty `::` ; ReasoningFlowEngine fields present + enabled by default; reasoning disabled when emoji.reasoning=false |
| 4 (normalize_emoji) | 8 | 512×512 → 2×1 cells at 8×16px/cell (cell_h=1 enforced); 512×128 → 4×1; 128×512 → 1×1; 16×16 → 2×1 (up-scale to max); aspect-ratio preservation; `cell_height` always 1; PIL unavailable → skips normalization, defaults used; output pixel dims = cell_w×cell_px_w by 1×cell_px_h |
| 5 (disk cache) | 4 | cache written on first load; cache hit skips PIL resize on re-load; stale cache (source newer) triggers re-normalize; cache dir creation is automatic |
| 6 (image support detection) | 3 | `_has_image_support()` returns True for TGP; True for Sixel; False for HALFBLOCK-only cap |
| 7 (AnimatedEmojiWidget) | 4 | n_frames > 1 GIF selects AnimatedEmojiWidget; n_frames == 1 selects InlineImage; _mount_emoji selects correct widget class; PIL-unavailable falls back to InlineImage |
| 8 (user message emoji) | 3 | _resolve_user_emoji called on echo; known token mounts InlineImage; unknown token skipped |

**Total: 10+5+13+8+4+3+4+3 = 50 tests** in `tests/tui/test_emoji_registry.py`.

Integration scenario: load registry with 2 entries (one animated GIF, one PNG) → process line containing both `:name1:` and `:name2:` with TGP caps → verify text has tokens removed, `AnimatedEmojiWidget` mounted for GIF, `InlineImage` for PNG; verify same tokens in user message echo resolve correctly.

---

## 17. Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| `:smile:` collides with common markdown | Low | Medium | Lookup only fires for names in registry; unregistered tokens pass through |
| Large emoji dir causes startup lag | Low | Low | Disk cache makes warm loads ~0.5ms/emoji; 100 emojis ≈ 50ms total (one-time); for very large dirs, defer normalization to a background task |
| PIL images held in memory across session | Low | Low | 20 emojis × 32×32 RGBA ≈ 80KB; not released until `EmojiRegistry` is GC'd (session end). Acceptable. |
| Disk cache accumulates stale files after emoji rename/delete | Low | Low | Files orphaned in `.cache/` are inert (not read unless source exists); add periodic cleanup in `load()` (remove `.cache/` entries with no matching source) |
| `_has_image_support()` imports `get_caps()` at ResponseFlowEngine init — caps not yet detected | Low | Low | `get_caps()` returns cached result after first detection; if called too early returns `NONE` (safe fallback) |
| System prompt grows too large with many emojis | Medium | Low | User controls the registry size; `system_prompt_block()` is compact (one line/emoji) |
| Animated GIF with many frames causes high memory usage | Low | Low | Frames stored as PIL RGBA images; 100 frames at 32×16px = ~200KB. Acceptable. |
| Animated GIF frame timer fires after widget unmount | Low | Low | `AnimatedEmojiWidget._advance_frame` calls `self.refresh()` which is a no-op for unmounted widgets; Textual handles gracefully |
| `process_line()` mounts image on wrong parent | Low | Medium | Same `self.parent.mount(..., after=prose_log)` pattern used for math blocks and mermaid — already validated |

---

## Interaction with Other Specs

**In:**
- `kitty-graphics` (implemented) — `GraphicsCap`, `InlineImage`, `_has_image_support()` reads `get_caps()`
- `math-charts` (implemented) — `ResponseFlowEngine.process_line()` NORMAL block; emoji substitution added in the same phase as inline math, same guard pattern

**Out:**
- Future `emoji-autocomplete` — would read `EmojiRegistry` from app to populate completions
- Future `inline-image-bar` extension — could show emoji thumbnails in the bar
