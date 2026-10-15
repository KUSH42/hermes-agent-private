# ExecuteCodeBlock — Python execute_code Tool UX Redesign

**Status:** Implemented
**Author:** Claude + user (UX direction)
**Date:** 2026-04-17
**Target branch:** `feat/textual-migration`
**Repo:** `hermes-agent`

## 1. Problem

Screenshot of two consecutive `execute_code` tool calls shows two visual
artifacts per call:

1. `--- ⬡ import yaml  3.3s` — the useful header (shows first code line)
2. `| 🐍 exec  3.3s` — an apparent duplicate. Root cause not
   independently verified during spec drafting; the most plausible
   candidates are (a) the `_on_tool_start` fallback branch creating a
   second `StreamingToolBlock` when `_pending_gen_queue` is empty due to
   a gen/tool race, and (b) the icon resolution chain falling back to
   the registry emoji (`🐍`) when nerd-font is unavailable. The
   redesign removes both conditions by design (single factory, hardcoded
   python glyph, no parallel allocation path).

Additionally:

- Both headers use `style="dim"` for the label, making them hard to read.
- Duration is inline immediately after the label → misaligned column.
- Icon resolution for `execute_code` uses cod-code (``) via nerd-font
  registry OR `🐍` via emoji fallback, neither of which is a Python-specific
  nerd-font glyph.
- No preview of the Python source — user can't see what was executed without
  expanding the streaming body that only shows stdout.
- Success/error signaling is weak (only icon color tints green/red briefly).
- No click-to-expand for structured inspection (input + output).

## 2. Scope

In-scope (single PR):

- New `ExecuteCodeBlock` widget replacing `StreamingToolBlock` for
  `execute_code` tool calls.
- Guaranteed single-block lifecycle (no gen_start/tool_start duplication).
- Python-specific nerd-font icon (`` nf-dev-python, U+E235) with emoji
  fallback (`🐍`) and ASCII fallback (`P`).
- Normal-color labels for streaming + completed states.
- Right-aligned duration + stats column in `ToolHeader.render()`.
- Success/error flash (green/red header background pulse, CSS transition 400ms / class removal timer 450ms).
- **True per-chunk streaming** of the Python `code` arg as the model
  generates it. New `tool_gen_args_delta_callback` wired through
  `CognitiveCoder` → `cli.py` → TUI. Partial-JSON code-field extractor
  surfaces clean python text from OpenAI `tc_delta.function.arguments`
  chunks and Anthropic `input_json_delta.partial_json` events.
- Optional typewriter pacer (`display.execute_code_typewriter_cps` config,
  default 0 = pass-through) to smooth bursty streams at a configured
  chars-per-second rate.
- Click-to-toggle body: `[Syntax-highlighted code] + [streaming output]`.
- Output capped at 200 lines (existing `_VISIBLE_CAP`), full copy preserves
  all lines.
- Tests in `tests/tui/test_execute_code_block.py` + extractor tests in
  `tests/test_partial_json_extractor.py` + callback wiring tests in
  `tests/agent/test_tool_gen_args_delta.py`.

Out-of-scope (follow-up):

- Similar redesign for `terminal` / `read_file` blocks. Terminal may inherit
  some of the same header polish (right-align fix is already shared).

## 3. Architecture

### 3.1 Class hierarchy

```
Widget
 └── ToolBlock
      └── StreamingToolBlock
           └── ExecuteCodeBlock           # NEW
```

`ExecuteCodeBlock` extends `StreamingToolBlock` — reuses flush timers,
spinner, line cap, and completion flow; overrides body composition and
header behavior.

**Code vs stdout streaming paths** — these are entirely separate:
- Code args (`feed_delta` → extractor → pacer → `append_code_chars`) go to
  **CodeSection** via `_emit_code_line`.
- Stdout/stderr lines (inherited `append_line` → `_flush_pending`) go to
  **OutputSection** via the overridden `_flush_pending`.
Neither path goes through `append_line` / `_flush_pending` for the other.

**Line placement** — first code line (line 0) updates the header label only;
it does NOT appear in the CodeSection body. Lines 1+ are written to the
CodeSection body log. If the canonical `code` argument has exactly 1 line,
the CodeSection body remains empty (only the header label shows the code).
This is intentional: the header is the primary code preview for short scripts.

### 3.2 Lifecycle

```
GEN_START ──► GEN_STREAMING ──► TOOL_START ──► EXEC_STREAMING ──► COMPLETED
 (mount)      (code chunks        (code arg     (stdout chunks     (flash +
               reveal python)      finalized)    append to body)    collapse)
```

**GEN_START** (cli.py `_on_tool_gen_start(idx, tool_name="execute_code")`):
- Queue `tui._open_execute_code_block(idx)` via `call_from_thread` — allocates
  `ExecuteCodeBlock(initial_label="python")` on the event loop and wraps it in
  a `ToolPanel` before mounting in the OutputPanel. The "python" label is the
  constructor default.
  Record in `_gen_blocks_by_idx[idx] = block`. ExecuteCodeBlock is NOT pushed
  onto `_pending_gen_queue` — that queue is for non-execute_code tools only.
  Note: `_gen_blocks_by_idx` is also used for `write_file`/`create_file`
  blocks — it is not ECB-exclusive.
- Mount in OutputPanel, record in `_gen_blocks_by_idx[idx] = block`.
- Header: pulse icon (python glyph), spinner, live duration.
- Block is **expanded by default** during GEN/EXEC (so user sees the
  stream). Collapse decision happens at COMPLETED per line-count rule.
- CodeSection: empty `CopyableRichLog` ready to receive lines.
- OutputSection: `display: none` (no output yet).

**GEN_STREAMING** (cli.py `_on_tool_gen_args_delta(idx, name, delta, acc)`):
- Look up `block = _gen_blocks_by_idx.get(idx)`. If None
  (non-execute_code tool, or delta arrived after `tool_start` swapped
  the block into `_active_streaming_blocks[tool_call_id]`), fall back:
  check `_active_execute_blocks_by_idx[idx]` (kept alive across the
  swap; see §3.3). If still None, ignore the delta.
- `tui.call_from_thread(block.feed_delta, delta)`.
- Inside `feed_delta`:
  1. Pass chunk to `PartialJSONCodeExtractor.feed(delta)`; extractor
     returns decoded python characters.
  2. Pass those characters into `CharacterPacer` — pass-through by
     default, paced at `display.execute_code_typewriter_cps` cps if
     configured.
  3. Pacer emits characters via `on_reveal(chars)` →
     `ExecuteCodeBlock.append_code_chars(chars)`. That method buffers
     chars into `_line_scratch`; on `\n`, flush the complete line via
     `_emit_code_line(line)` using per-line Pygments highlight via
     `BodyRenderer.for_category(ToolCategory.CODE).highlight_line(line, theme)`.
  4. Update header label **exactly once**: when the first non-empty
     line is flushed, label becomes that line truncated to 60ch. No
     subsequent label updates.
  5. Blinking cursor — see §6.6 for mechanics.

**TOOL_START** (cli.py `_on_tool_start(tool_call_id, "execute_code", args)`):
- Retrieve the ExecuteCodeBlock via the gen correlation (see §3.3 for
  the swap logic). Keep the idx→block mapping alive during EXEC for
  any late-arriving deltas (bounded by tool_complete).
- Flush any residual buffered characters in the pacer (`pacer.flush()`).
- Extract `code` safely: `code = args.get("code") if isinstance(args.get("code"), str) else ""`.
  A missing or non-string `code` value should not crash — the block
  renders an empty CodeSection (no Syntax widget written) and proceeds
  to stdout streaming. Log a warning.
- Call `block.finalize_code(code)` — clears CodeSection; if `code` is
  non-empty, writes a single `rich.Syntax` renderable to the
  CodeSection's RichLog via `log.write(renderable)`. The renderable
  is produced by `BodyRenderer.for_category(ToolCategory.CODE).finalize_code(code, theme=theme, bg=bg)`,
  which builds a `rich.Syntax` object from `code.splitlines()[1:]`
  (lines 1+; line 0 stays in the header). `rich.Syntax` is a
  **Rich renderable, not a Textual widget** — write via `log.write()`.
  This replaces any per-line reconstruction with the canonical code.
- Reveal OutputSection (`display: block`), register stdout streaming
  callback.
- Header label stays at first-non-empty line. If no line was ever
  emitted (extractor never transitioned to `in_string`, or code is
  empty), header falls back to "python".

**EXEC_STREAMING** (tool stdout callback):
- stdout lines arrive via inherited `append_line()` → OutputSection's
  RichLog at 60fps flush cadence (unchanged from StreamingToolBlock)
- Code body is frozen (finalized Syntax widget)

**COMPLETED** (cli.py `_on_tool_complete(tool_call_id, ...)`):
- `block.complete(duration, is_error)`
- Fire success/error flash (green / success-color OR red / error-color,
  CSS 400ms transition / 450ms class removal) — §7
- Header: stop spinner, lock duration, show `▾`/`▸` affordance
- Collapse logic based on total body line count (code lines + output
  lines): >3 → collapsed; ≤3 → expanded

### 3.3 Single allocation path + idx correlation

`ExecuteCodeBlock` instances are allocated exactly once per idx:

- **gen_start path** (`cli.py._on_tool_gen_start`): queues
  `tui._open_execute_code_block(idx)` via `call_from_thread`. The event-loop
  callback captures a reference to `_gen_blocks_by_idx` and sets
  `gen_blocks[idx] = block` directly from within the callback — avoiding the
  previous race where `result[0]` was checked before the event loop had run.
  That TUI method (defined in `app.py`) allocates
  `ExecuteCodeBlock(initial_label="python")`, wraps it in a `ToolPanel`,
  mounts it in the OutputPanel, and returns the block.
- **tool_start fallback**: if `_gen_blocks_by_idx` has no entry for the
  idx at tool_start time (race or out-of-order delivery), cli.py
  iterates `_gen_blocks_by_idx` items to find an unmatched ECB. If still
  no block found, a new `ExecuteCodeBlock` is created inline via a
  `_create_ecb_fallback` closure queued via `call_from_thread`. The
  fallback wraps the ECB in a `ToolPanel` (matching the gen_start path)
  and schedules `finalize_code` via `call_after_refresh` from inside the
  closure — ensuring mount completes before finalization runs.

No StreamingToolBlock is ever created for execute_code.

**Correlation maps:**

- `_gen_blocks_by_idx: dict[int, ExecuteCodeBlock]` — populated at
  gen_start, queried by delta callback.
- `_active_execute_blocks_by_idx: dict[int, ExecuteCodeBlock]` — a
  parallel map kept alive during EXEC_STREAMING so deltas that arrive
  after tool_start's swap can still route. Cleared at tool_complete.
- `_active_streaming_blocks[tool_call_id]` — existing dict; retains the
  block keyed by tool_call_id for stdout routing + cleanup.

At tool_start: move block from `_gen_blocks_by_idx[idx]` →
`_active_streaming_blocks[tool_call_id]`; **additionally** set
`_active_execute_blocks_by_idx[idx] = block` so late delta lookups
succeed. At tool_complete: delete from both idx maps + the
tool_call_id map.

**Non-execute_code tools** (terminal, read_file, …): gen_start still
goes through the existing `_open_gen_block` path; those blocks are NOT
tracked in `_gen_blocks_by_idx`. The delta callback looks up that map
first and no-ops when idx is absent. No behavior change for other
tools.

**Icon**: hardcoded nerd-font python glyph at the ExecuteCodeBlock
level. Skin override via `tool_icons.execute_code` still respected
(so matrix skin etc. can customize). Emoji fallback
(`tool_emojis.execute_code`) applies only in emoji icon mode.

## 4. Widget composition

```
ToolPanel (wraps ExecuteCodeBlock at mount time)
└── ExecuteCodeBlock
    ├── ToolHeader (with right-aligned duration — see §5)
    ├── ExecuteCodeBody (ToolBodyContainer subclass — overrides compose)
    │   ├── CodeSection      (Widget; height: auto)
    │   │   └── CopyableRichLog (Python syntax highlight)
    │   ├── OutputSeparator  (Widget; height: 1; display: none until tool_start)
    │   │   └── Static "  ─── output" (dim label between code and stdout)
    │   └── OutputSection    (Widget; height: auto; display: none until tool_start)
    │       └── CopyableRichLog (stdout/stderr streaming)
    └── ToolTail
```

`_open_execute_code_block` in `app.py` wraps every ECB in a `ToolPanel`
before mounting (same as other tool blocks) — `ToolPanel` handles
focus, J/K navigation, and browse anchor registration.

`ExecuteCodeBody` must **override `compose()`** entirely — the parent
`ToolBodyContainer.compose()` yields a single CopyableRichLog and is not
useful here. `CodeSection` and `OutputSection` are thin `Widget`
subclasses with `height: auto` and their own default CSS so they can
toggle display independently (future: separate collapse of code vs.
output).

Inherited `StreamingToolBlock` APIs that read/write
`self._body.query_one(CopyableRichLog)` — specifically `append_line()`
→ `_flush_pending()` — are **overridden** to write to OutputSection's
log, not a default log. `copy_content()` is overridden to concatenate
code + output plain text (with a blank-line separator).

`on_unmount()` override: call `super().on_unmount()` (stops flush,
spinner, duration timers from StreamingToolBlock), then additionally:
- `self._pacer.stop()` — kill the pacer drain timer
- `self._cursor_timer.stop()` if set — kill cursor blink timer
- Break extractor reference (plain state object, GC will handle)

## 5. Header layout — right-align fix

**Problem:** current `ToolHeader.render()` appends duration inline after
label:

```python
t.append(f" {label_str}  {duration}  {n}L  {toggle}", style=...)
```

Result: duration shifts based on label length.

**Fix:** compute `available = widget_width - fixed_tail_width` where
`fixed_tail_width = cell_width(duration) + cell_width(stats) +
cell_width(toggle) + padding`. Truncate label to fit; pad to fill;
right-flush tail. Use `rich.Text.cell_len` for tail width (handles
double-wide glyphs). Use `wcswidth` for icon width (nerd-font glyphs
may be 1 or 2 cells depending on terminal; fall back to 2 if
`wcswidth` returns negative — the same pattern used in
`agent/display.py:get_cute_tool_message`).

Pseudocode:

```python
def render(self):
    t = Text()
    t.append_text(gutter)                              # cell width: 3
    t.append("   ╌╌", style="dim")                     # cell width: 5
    icon_cell_w = _safe_cell_width(self._tool_icon)    # 0, 1, or 2
    t.append(f" {self._tool_icon}" if self._tool_icon else "", style=icon_style)

    tail = Text()
    # ... (stats, line_count, duration, toggle appended with styles)
    tail_cell_w = tail.cell_len

    term_w = self.size.width
    if term_w <= 0:
        # Pre-mount render — skip padding, produce best-effort output.
        # render() will be called again post-mount with a real width.
        t.append(f" {self._label}", style=label_style)
        return t

    FIXED_PREFIX_W = 3 + 5 + icon_cell_w + 1   # gutter + dashes + icon + space
    MIN_LABEL_W = 8                             # truncate to this minimum
    available = max(MIN_LABEL_W, term_w - FIXED_PREFIX_W - tail_cell_w - 2)

    label_str = self._label
    if len(label_str) > available:
        label_str = label_str[:available - 1] + "…"
    pad = max(0, available - _safe_cell_width(label_str))
    t.append(f" {label_str}{' ' * pad}", style=label_style)
    t.append_text(tail)
    return t
```

Label style (`label_style`):
- Streaming: `""` (terminal default color, not dim)
- Completed success: `""` (default)
- Completed error: `"#ef5350"` (red)
- Gutter/dashes/tail stay dim (chrome stays recessive)

Sizing invariants:
- `self.size.width == 0` pre-mount → emit best-effort; Textual re-renders
  on first size event.
- `available < MIN_LABEL_W` → label truncated to that minimum with `…`;
  tail may overflow (extremely narrow terminal; accepted).

## 6. Per-chunk code streaming

### 6.1 Agent-loop callback wiring

**Existing callback signature change** — `tool_gen_callback` must
emit `idx` so cli.py can correlate deltas to the gen slot. Update
signature + all call sites:

```python
# Before: cb(tool_name: str) -> None
# After:  cb(idx: int, tool_name: str) -> None
```

New callback on `CognitiveCoder.__init__`:

```python
tool_gen_args_delta_callback: callable | None = None
#   signature: (idx: int, tool_name: str, delta: str, accumulated_args: str) -> None
#   fires once per streaming delta while tool-call arguments are being generated
#   idx is the tool-call slot index (1:1 with _fire_tool_gen_started's ordering)
#   tool_name may be "" if the name hasn't arrived yet on this provider
```

**OpenAI chat_completions** (run_agent.py around line 4543, inside the
streaming parse loop, after the existing `entry["function"]["arguments"]
+= ...` accumulation):

```python
if tc_delta.function.arguments:
    entry["function"]["arguments"] += tc_delta.function.arguments
    # Gate deltas on gen_start having fired (otherwise bridge has no
    # block to route to — see ordering note below).
    if idx in tool_gen_notified:
        self._fire_tool_gen_args_delta(
            idx,
            entry["function"]["name"],
            tc_delta.function.arguments,
            entry["function"]["arguments"],
        )
```

**Ordering guarantee** — OpenAI streams `tc_delta.function.name` in
chunks too, which means arg deltas can arrive before the name is
complete. `_fire_tool_gen_started` only fires once the name is
complete (line 4553-4556 existing condition). To avoid losing args
that arrive before gen_start, **replay accumulated args right after
firing gen_start**:

```python
# existing (line 4552-4556), extended:
name = entry["function"]["name"]
if name and idx not in tool_gen_notified:
    tool_gen_notified.add(idx)
    _fire_first_delta()
    self._fire_tool_gen_started(idx, name)     # signature change: +idx
    # Replay accumulated args so deltas pre-name aren't lost. The
    # bridge treats this as a single "catch-up" delta.
    args_so_far = entry["function"]["arguments"]
    if args_so_far:
        self._fire_tool_gen_args_delta(idx, name, args_so_far, args_so_far)
```

**Anthropic messages** (run_agent.py around line 4620+, inside the
`content_block_delta` handler — extend it). Existing handler only
processes `text_delta` and `thinking_delta`; **add tool_use
accumulation**:

```python
# New: per-content-block argument accumulation map
# Populated at content_block_start when type == "tool_use"
# _tool_blocks_by_idx: dict[int, dict] = {}  # event.index → {"name", "args"}

elif event_type == "content_block_start":
    block = getattr(event, "content_block", None)
    block_idx = getattr(event, "index", None)
    if block and getattr(block, "type", None) == "tool_use":
        tool_name = getattr(block, "name", "")
        if block_idx is not None:
            _tool_blocks_by_idx[block_idx] = {"name": tool_name, "args": ""}
        has_tool_use = True
        if tool_name:
            _fire_first_delta()
            self._fire_tool_gen_started(block_idx, tool_name)

elif event_type == "content_block_delta":
    delta = getattr(event, "delta", None)
    block_idx = getattr(event, "index", None)
    if delta:
        delta_type = getattr(delta, "type", None)
        if delta_type == "input_json_delta":
            partial = getattr(delta, "partial_json", "")
            if partial and block_idx is not None and block_idx in _tool_blocks_by_idx:
                entry = _tool_blocks_by_idx[block_idx]
                entry["args"] += partial
                self._fire_tool_gen_args_delta(
                    block_idx, entry["name"], partial, entry["args"],
                )
        elif delta_type == "text_delta":
            # ... existing handling
            ...
        elif delta_type == "thinking_delta":
            # ... existing handling
            ...
```

`_tool_blocks_by_idx` is a stream-scoped local dict (reset per
`_call_anthropic` invocation).

**Codex responses**: `_run_codex_stream` currently normalizes codex
events into the OpenAI chat.completions shape before re-entering the
shared parse loop. Verify during impl that `function.arguments` deltas
are forwarded (they should already be, since the existing tool-call
accumulation at line 4543 works for codex). If not, extend the shim;
do not special-case.

`_fire_tool_gen_args_delta` is a 5-line method mirroring
`_fire_tool_gen_started` (try/except around `cb(...)` to swallow
callback errors so a TUI bug doesn't kill the agent loop).

### 6.2 cli.py bridge

`_on_tool_gen_args_delta(idx, tool_name, delta, accumulated)` (new
method, fires on agent thread):

- Look up `block = self._gen_blocks_by_idx.get(idx)
    or self._active_execute_blocks_by_idx.get(idx)`.
- If `block is None`: delta is for a non-execute_code tool, or gen_start
  didn't register a block for this idx → ignore.
- Call `tui.call_from_thread(block.feed_delta, delta)`.

`_on_tool_gen_start(idx, tool_name)` (existing signature gains `idx`;
see §6.1):

- For `tool_name == "execute_code"`: queue `tui._open_execute_code_block(idx)`
  via `call_from_thread`; on return, record result in `_gen_blocks_by_idx[idx]`
  (see §3.3 for the allocation path).
- For other tools: unchanged — pushes into `_pending_gen_queue` via the
  existing `_open_gen_block` path.

At `_on_tool_start(tool_call_id, name, args)`:

- For `name == "execute_code"`:
  1. Block may or may not exist in `_gen_blocks_by_idx`. Use the
     factory again (idempotent for missing entries, logs warning).
  2. Pop `block` from `_gen_blocks_by_idx[idx]`; insert into both
     `_active_streaming_blocks[tool_call_id]` and
     `_active_execute_blocks_by_idx[idx]` (keep idx map alive for late
     deltas).
  3. Call `tui.call_from_thread(block.finalize_code, args["code"])`.
  4. Register stdout streaming callback for execute_code (existing
     path at cli.py:6929–6939).
- For other tools: unchanged dequeue from `_pending_gen_queue`.

At `_on_tool_complete(tool_call_id, …)` for execute_code:
- Drop the block from both `_active_execute_blocks_by_idx` and
  `_active_streaming_blocks`. Existing close path handles the
  transition.

### 6.3 Partial JSON code-field extractor

New module `hermes_cli/tui/partial_json.py`:

```python
class PartialJSONCodeExtractor:
    """Extracts the value of a named string field from a stream of JSON chunks.

    Given chunks like '{"code":"import ya', 'ml\\n"}', returns the decoded
    python characters in order as they become available: 'import ya' then 'ml\n'.

    Handles JSON string escapes (\\n \\t \\" \\\\ \\uXXXX) incrementally.
    Does NOT attempt to parse the full JSON structure — it's a targeted
    field extractor that seeks the opening of "<field_name>":" and then
    decodes the string body chunk by chunk until the closing unescaped ".
    """

    def __init__(self, field: str = "code") -> None:
        self._field = field
        self._seek_needle = f'"{field}"'
        self._buf = ""          # unprocessed chars
        self._state = "seek"    # seek | after_colon | before_open_quote | in_string | unicode_escape | done
        self._escape_next = False
        self._unicode_buf = ""

    def feed(self, chunk: str) -> str:
        """Append chunk, return any newly-decoded field characters."""
        ...
```

**Structural assumption**: `execute_code` arguments are a flat JSON
object with exactly one string field named `code`:
`{"code": "<python>"}`. The extractor does NOT handle nested objects,
arrays, or multiple string fields of the same name. This matches the
tool's current schema. If the tool ever gains additional fields, the
extractor's seek state can mis-match on a value that literally contains
`"code":"` — this is out-of-scope for now. Extractor validates
assumption loosely: seek scans from start looking for the field marker
outside any string context; if the seek reaches a `{` depth > 1 before
matching, it bails and returns `""` for all further feeds (future-proofing
without full parser complexity).

States (6 total):
- `seek`: scan `_buf` with `buf.find(needle)` where
  `needle = '"<field>"'`. On match, advance past needle and transition
  to `after_colon`. On no match, retain the last `len(needle)-1` chars
  of `_buf` for cross-chunk matching and wait. **Note**: seek is a
  simple substring search, not a string-literal-aware scanner. It finds
  the first occurrence of the literal bytes `"code"` anywhere in the
  JSON stream. This works for the flat `{"code":"..."}` schema; if the
  schema ever gains another field whose *value* contains the string
  `"code"`, the extractor may false-match (§15 risk note).
- `after_colon`: consume whitespace then expect `:`. On `:` → transition
  to `before_open_quote`. On any other non-whitespace char → bail back
  to `seek` (the match was inside another string's value).
- `before_open_quote`: consume whitespace then expect `"`. On `"` →
  transition to `in_string`. On other non-whitespace → bail to `seek`.
- `in_string`: consume characters one at a time. Handle `\n → \n`,
  `\t → \t`, `\r → \r`, `\" → "`, `\\ → \\`, `\/ → /`, `\b → \b`,
  `\f → \f`, `\u` → transition to `unicode_escape`. Unescaped `"` →
  transition to `done`. All other non-escape chars pass through.
  (Raw `\n` in arguments is invalid JSON; not accommodated.)
- `unicode_escape`: accumulate 4 hex digits into `_unicode_buf`, then
  emit `chr(int(_unicode_buf, 16))` and return to `in_string`.
- `done`: any subsequent feed returns `""` immediately.

Partial escape handling: if a chunk ends mid-escape (e.g. `\` at end of
chunk, or `\u00` with only 2 hex digits), retain state so the next feed
completes it. Never emit a partially-decoded unicode codepoint.

Tested against streaming shapes drawn from real OpenAI + Anthropic
traces: one char per chunk, burst chunks, mid-escape splits, Unicode
escapes in code, `code` appearing after another field, etc. See
`tests/test_partial_json_extractor.py`.

### 6.4 CharacterPacer

New helper in `hermes_cli/tui/character_pacer.py`:

```python
class CharacterPacer:
    """Paces character reveal at a configured chars-per-second rate.

    cps=0: pass-through — every feed() returns the full input immediately.
    cps>0: buffer chars, drain on a 60fps timer at `cps` chars/sec. If
    stream outpaces drain, buffer grows. If stream is slower than drain,
    pacer naturally waits on the stream.
    """

    def __init__(
        self,
        cps: int,
        on_reveal: Callable[[str], None],
        app: object | None = None,
    ) -> None:
        self._cps = max(0, int(cps)) if isinstance(cps, (int, float)) else 0
        self._on_reveal = on_reveal
        self._app = app           # required for set_interval when cps > 0
        self._buf: collections.deque[str] = collections.deque()
        self._timer = None
        self._chars_per_tick = max(1, round(self._cps / 60)) if self._cps > 0 else 0

    def feed(self, chars: str) -> None: ...
    def flush(self) -> None: ...      # emit remaining buffer immediately
    def stop(self) -> None: ...       # stop timer (called on unmount)
```

Drains `chars_per_tick = max(1, round(cps / 60))` characters per 60fps
tick. Calls `on_reveal(chars_str)` with the drained batch.

**Timer lifecycle**:
- Pacer starts **stopped** (`self._timer is None`).
- First `feed()` with cps>0 and non-empty `chars` starts the timer via
  `App.set_interval(1/60, self._tick)`.
- `_tick` drains up to `chars_per_tick` chars; on empty buffer, calls
  `self._timer.stop()` and sets `_timer = None` (timer self-stops).
- Next `feed()` restarts the timer if `_timer is None`.
- `flush()` drains everything synchronously, stops any running timer.
- `stop()` (called by widget `on_unmount`) kills the timer unconditionally.

**Thread safety**: `feed()` is called from the event loop (agent thread
goes through `call_from_thread` before reaching the widget). Timer also
fires on the event loop. Single-threaded per pacer; no locking.

**Config validation**: `cps` is clamped to `max(0, int(cps))` on
construction. Negative or non-int values in config become 0.

**Reduced-motion**: force `cps=0` (pass-through) regardless of config.

### 6.5 Per-line render + finalization

`ExecuteCodeBlock.append_code_chars(s: str)`:
- Append to `_line_scratch` buffer
- On `\n` in `s`, split: flush complete lines via `_emit_code_line(line)`,
  retain trailing partial line in `_line_scratch`

`_emit_code_line(line: str)`:
- Apply per-line Pygments highlight via
  `BodyRenderer.for_category(ToolCategory.CODE).highlight_line(line, theme)`
- Write to CodeSection RichLog with `write_with_source`
- Track `_code_lines` for later rich.Syntax re-render

`finalize_code(code: str)` (called at tool_start):
- Call `pacer.flush()` — drains any remaining buffered chars by calling
  `on_reveal` synchronously; `flush()` also stops the drain timer
  internally. Then `pacer.stop()` is called as a belt-and-suspenders
  guard (no-op if timer already stopped by `flush()`). Pacer buffer is
  **flushed** (emitted), not silently discarded. Any partial line still
  in `_line_scratch` after the flush is abandoned (canonical `code`
  supersedes it).
- Extractor is no longer fed after this point even if a late delta
  arrives (`feed_delta` gates on `_code_state != _STATE_FINALIZED`).
- Clear CodeSection's RichLog (`log.clear()`).
- If `code == ""` (missing or non-string): do not write a Syntax
  widget. The CodeSection stays empty — safety net, not the common case.
- Else if `len(code.splitlines()) > 1` (`len(self._code_lines) > 1`): call
  `renderer.finalize_code(code, theme=theme, bg=bg)` where `renderer =
  BodyRenderer.for_category(ToolCategory.CODE)`. That method internally
  slices to `lines[1:]` and builds a `rich.Syntax` renderable (returns
  `None` for single-line code). Write via `log.write(renderable)`.
  For **single-line code**, `renderer.finalize_code` returns `None` and
  CodeSection body stays empty — the header is the sole display.
  `rich.Syntax` is a **Rich renderable, not a Textual widget** —
  write via `log.write()`, do not `mount()`.
- The canonical `args["code"]` always wins over the streamed
  reconstruction (handles any extractor edge cases or provider bugs).
- Remove cursor (see §6.6).

**Late delta after tool_start**: if a delta arrives via
`_active_execute_blocks_by_idx` after `finalize_code` has run, the
block's `feed_delta` is a no-op (gated on `_state != FINALIZED`).
This prevents the finalized Syntax from being clobbered by per-line
writes.

## 6.6 Blinking cursor

Cursor `▏` sits at the tail of the last partial line currently being
streamed. Implementation:

- `_cursor_timer` (0.5s interval — 0.5s on + 0.5s off, 1s total cycle)
  toggles `_cursor_visible` bool.
- The partial line in `_line_scratch` is rendered into a dedicated
  `Static` widget mounted at the bottom of CodeSection (named
  `#code-live-cursor`). The Static's content is
  `f"{self._line_scratch}{cursor_char}"` — the raw (un-highlighted)
  partial line followed by `▏` when visible or `" "` when hidden.
  The cursor static does NOT apply Pygments highlighting to the
  partial line; only complete lines flushed via `_emit_code_line` are
  highlighted.
- The `code_section.mount(Static(...))` call in `on_mount` is wrapped
  in `try/except Exception`; if mounting fails (e.g. pre-mount state),
  the cursor feature is silently skipped with no warning logged.
- When a `\n` arrives in `append_code_chars`, the completed line is
  written to the RichLog (via `_emit_code_line`) and `_line_scratch`
  is reset to "". The Static widget's content is updated to "" (still
  shows cursor or space).
- `finalize_code()` stops `_cursor_timer` and unmounts / hides the
  Static widget (`display: none`).
- Reduced-motion: skip cursor entirely (no Static, no timer).

## 7. Success / error flash

Two new CSS classes on `ToolHeader`, dispatched by
`ExecuteCodeBlock.complete()`:

```css
ToolHeader.--flash-success {
    background: $success 35%;
    transition: background 400ms out_cubic;
}
ToolHeader.--flash-error {
    background: $error 35%;
    transition: background 400ms out_cubic;
}
```

(Uses `$success` and `$error` CSS theme vars, not `$addition-marker-fg`
/ `$deletion-marker-fg`. The CSS transition is 400ms; the class removal
timer is 450ms so the transition completes before the class is removed.)

Existing `flash_complete()` (tool_blocks.py:232) applies the
`--flash-complete` class and schedules removal after 0.45s. Refactor:

- Split `flash_complete()` into `flash_success()` and `flash_error()`,
  each applying the appropriate class and scheduling removal through
  the same existing timer pattern.
- Keep `flash_complete()` as a deprecated alias that delegates to
  `flash_success()` — prevents breaking other `StreamingToolBlock`
  callers (terminal/read_file) that don't yet know about error state.
- `ExecuteCodeBlock.complete(duration, is_error)` calls
  `flash_error()` or `flash_success()` accordingly.

Reduced-motion: skip flash class; only icon color change remains as
the completion signal.

## 8. Click-to-toggle body

Inherit `ToolHeader.on_click` (left-click) — calls `self.parent.toggle()`.

**Behaviour divergence from StreamingToolBlock**: the parent sets
`_has_affordances = False` during streaming (tool_blocks.py:461) which
suppresses the toggle affordance and short-circuits `on_click` for
streaming blocks. `ExecuteCodeBlock` **overrides** this — the user
must be able to collapse code mid-stream if it's noisy.

**Implementation detail — deferred override**: Textual dispatches
`on_mount` most-derived-first, then parent. If ECB's `on_mount` called
`super().on_mount()` then set `_has_affordances = True`, the parent's
chained `on_mount` would run *after* and overwrite it back to `False`.
Fix: ECB's `on_mount` calls `self.call_after_refresh(self._apply_execute_mount_overrides)` — a deferred callback that runs after all MRO `on_mount`
handlers complete. `_apply_execute_mount_overrides` then sets:

```python
def _apply_execute_mount_overrides(self) -> None:
    self._body = self.query_one(ExecuteCodeBody)
    self._body.add_class("expanded")
    self._header._has_affordances = True
    self._header.collapsed = False
    self._header._compact_tail = True
```

`on_mount` also initializes `_extractor` (`PartialJSONCodeExtractor`),
`_pacer` (`CharacterPacer` with `app=self.app`), mounts the
`#code-live-cursor` `Static` inside `CodeSection`, and starts the cursor
blink timer.

`ExecuteCodeBlock.toggle()` override:
- Toggle `_collapsed` reactive on the block
- `display: none` vs `display: block` on `ExecuteCodeBody`
- `▾` ↔ `▸` in header via `self._header.collapsed`

**Default expand/collapse state**:
- GEN_START / GEN_STREAMING / TOOL_START / EXEC_STREAMING: **expanded**
  by default — user sees the stream as it unfolds.
- COMPLETED: apply the line-count rule. **Counting convention**:
  `total = len(self._code_lines) + self._total_received` where
  `_code_lines` is the list of source lines (one entry per `\n` in
  the canonical `code`) and `_total_received` is the count of stdout
  lines appended (inherited from StreamingToolBlock). The
  single-written `rich.Syntax` renderable spans multiple rendered
  rows in the RichLog but counts as `len(_code_lines)` for the
  threshold decision — we measure intent-to-show, not rendered rows.
- Threshold: `total > COLLAPSE_THRESHOLD` (3) → collapsed; else →
  expanded. Note this is **aggressive** for execute_code (3-line
  script + 1 output line → collapsed by default). Acceptable because
  click-to-expand is cheap. Do NOT raise the threshold for this
  widget; stay consistent with other tool blocks.
- User-initiated toggles during streaming persist through COMPLETED —
  do not auto-override a user's collapse. Tracked via
  `self._user_toggled: bool` set inside `toggle()` when called from
  `on_click`.

When expanded: CodeSection (always shown top) and OutputSection
(shown once tool_start reveals it) are both visible.

When collapsed: only header visible. `ToolTail` badge still informs of
new output lines during streaming.

## 9. Line cap / copy

Inherited from `StreamingToolBlock`:
- Visible: 200 lines max in `OutputSection`, cap marker shown
- Copy: full output from `_all_plain` (no cap)
- Code body is never line-capped — full source always visible when expanded

## 10. Icon change

`hermes_cli/tool_icons.py`:

```python
NERD_FONT_TOOL_ICONS: dict[str, str] = {
    ...
    "execute_code": "",  # nf-dev-python U+E235 (was "" cod-code)
    ...
}
ASCII_TOOL_ICONS: dict[str, str] = {
    ...
    "execute_code": "P",  # was "{"
    ...
}
```

Registry emoji (`🐍`) remains for emoji-mode users.

## 11. Config / skin hooks

All existing CSS variables reused:
- `$success` for success flash background (35% opacity) — see §7
- `$error` for error flash background (35% opacity) — see §7
- `$status-running-color` for streaming pulse peak
- `$rule-accent-color` for focused gutter
- `$preview-syntax-theme` for `rich.Syntax` Pygments theme

No new vars needed.

## 12. Typewriter pacer config

```yaml
display:
  execute_code_typewriter_cps: 0   # 0 = raw streaming (default)
                                   # >0 = pace char reveal at this CPS
```

Single scalar. `0` = pass-through, any positive int = buffered reveal at
that rate. Negative / non-int values clamp to `0` on read (see §6.4).
Reduced-motion skin flag force-overrides to 0.

Sensible values: 40–120 cps for readable typewriter pacing; 200+ is
effectively pass-through for most scripts.

No feature flag / kill switch for the ExecuteCodeBlock itself. If the
redesign regresses, we fix it rather than maintain parallel code paths.

## 13. Tests

### 13.1 `tests/test_partial_json_extractor.py` (9 tests)

1. **test_seek_then_extract** — `{"code":"abc"}` one-shot → returns `"abc"`
2. **test_chunked_body** — chunks `'{"code":"', 'imp', 'ort"}'` → concats
3. **test_escapes_nl_tab** — `\\n\\t` → `\n\t` decoded
4. **test_escape_quote_backslash** — `\\"` → `"`; `\\\\` → `\\`
5. **test_unicode_escape** — `\\u00e9` → `é` in a single chunk
6. **test_unicode_escape_cross_chunk** — `\\u00` in chunk 1, `e9` in chunk 2 → `é`
7. **test_mid_escape_split** — chunk ends with lone `\\` → next feed completes escape
8. **test_ignores_other_fields** — `{"foo":"x","code":"y"}` → `"y"`
9. **test_closing_quote_terminates** — feed past closing `"` returns `""`

### 13.2 `tests/agent/test_tool_gen_args_delta.py` (6 tests)

*(Numbered independently — not continuing from §13.1.)*

1. **test_gen_started_signature_has_idx** — `tool_gen_callback` receives
   `(idx, name)` not `(name,)` (guard against regression)
2. **test_args_delta_fires_per_delta** — `_fire_tool_gen_args_delta` calls
   callback with `(idx, name, delta, accumulated)` — unit-level; not a
   full streaming mock
3. **test_callback_exception_swallowed** — raising callback in both
   `tool_gen_callback` and `tool_gen_args_delta_callback` doesn't propagate
4. **test_idx_stable_for_parallel_tools** — two sequential delta fires with
   idx=0 and idx=1; received callbacks keep separate idx values
5. **test_anthropic_fires_per_input_json_delta** — Anthropic partial_json
   pattern: two chunks where `delta ≠ accumulated` for second chunk
6. **test_args_before_name_replayed** — replay scenario: gen_start fires,
   then one catch-up delta where `delta == accumulated` (full args so far)

### 13.3 `tests/tui/test_execute_code_block.py` (25 tests)

1. **test_icon_resolution** — python nerd-font glyph used for execute_code
2. **test_phase_gen_start** — block mounted, spinner running, CodeSection
   empty, OutputSection hidden
3. **test_default_expanded_during_stream** — block starts expanded in GEN phase
4. **test_toggle_during_streaming** — `_has_affordances = True` even during
   streaming; block is toggleable mid-stream
5. **test_gen_streaming_appends_lines** — `feed_delta` with chunks decodes
   code chars; multi-line code: line 0 updates header label, line 1 goes to body
6. **test_label_updated_on_first_line** — first non-empty line truncated to
   60ch sets `_header._label`
7. **test_finalize_code_replaces_with_syntax** — after `finalize_code(multiline)`,
   CodeSection's RichLog is cleared and rewritten with Syntax renderable
8. **test_output_section_revealed_on_finalize** — `OutputSection.display` becomes
   True after `finalize_code` (OutputSeparator display not asserted in this test)
9. **test_args_missing_code_field** — `finalize_code("")` → no crash; CodeSection
   stays empty
10. **test_late_delta_after_finalize_is_noop** — `feed_delta` after `_code_state ==
    _STATE_FINALIZED` is a no-op (gated in `feed_delta`)
11. **test_phase_completed_success** — `complete(duration, is_error=False)` calls
    `flash_success()`, applies `--flash-success`, sets `_completed = True`
12. **test_phase_completed_error** — `complete(duration, is_error=True)` calls
    `flash_error()`, applies `--flash-error`
13. **test_collapse_rule_few_lines** — ≤3 total lines → body stays expanded at complete
14. **test_collapse_rule_many_lines** — >3 total lines → body collapsed at complete
15. **test_user_toggle_persists_to_complete** — user toggles during stream; auto
    collapse rule skipped at complete; user's choice respected
16. **test_copy_content_code_only** — `copy_content()` returns code only when no
    output lines present
17. **test_copy_content_code_and_output** — `copy_content()` returns
    `code + "\n\n" + output` separator format
18. **test_header_right_align** — width=80; render() produces Text with duration
    on right side; label fits without overflow
19. **test_header_label_normal_color** — completed header's label segment does NOT
    carry `"dim"` style
20. **test_pacer_passthrough** — `cps=0` (CharacterPacer pass-through): `feed_delta`
    reveals chars immediately via `append_code_chars`
21. **test_pacer_buffered** — `cps=80`: feed chars into pacer, call `flush()` directly
    to drain; chars appear via `on_reveal`
22. **test_single_block_per_idx** — verifies that a manually-constructed
    `_gen_blocks_by_idx` dict with idx→block mapping returns the same block
    object on repeat lookup (unit-level dict test; does not exercise cli.py
    factory or `_open_execute_code_block`)
23. **test_delta_before_gen_start_replayed** — replay pattern: bridge fires gen_start
    then one catch-up delta with `delta == accumulated`; header label set from code
24. **test_extractor_done_before_tool_start** — short code completes in one chunk;
    extractor reaches `done`; `finalize_code` flushes pacer and writes canonical Syntax
25. **test_right_align_narrow_terminal** — width=40; `render()` does not raise;
    label truncated; tail does not overflow

### 13.4 `tests/tui/test_tool_blocks.py` (2 tests — added 2026-04-20)

- **test_T48_other_tools_label_normal_color** — `bash`, `read_file`,
  `write_file`, `terminal` headers all render without `dim` on the label
  segment (regression guard for the label color refactor)
- **test_T49_right_align_preserves_affordances** — short label at width=80;
  duration and toggle char (`▾`/`▸`) appear in the right half of the
  rendered Text (tail not left-pushed by short label)

## 14. Impl status — DONE (2026-04-17)

All steps completed:

1. ✅ Icon registry (`tool_icons.py`)
2. ✅ `ToolHeader.render()` — right-align + label color fix
3. ✅ Extractor + pacer — `partial_json.py`, `character_pacer.py` (9 extractor unit tests; 2 pacer tests live in `test_execute_code_block.py`, no separate pacer test file)
4. ✅ Agent callback — `tool_gen_callback` signature `(idx, name)`,
   `tool_gen_args_delta_callback`, `_fire_tool_gen_args_delta` method,
   OpenAI + Anthropic emit sites
5. ✅ CSS — `--flash-success`, `--flash-error` in `hermes.tcss`; `flash_success()`
   / `flash_error()` on `ToolHeader`; `flash_complete()` alias kept
6. ✅ `ExecuteCodeBlock` widget — `execute_code_block.py` (see §3–8)
7. ✅ cli.py bridge — `_gen_blocks_by_idx`, `_active_execute_blocks_by_idx`,
   `tui._open_execute_code_block(idx)` factory wiring
8. ✅ Widget tests — 25 tests in `test_execute_code_block.py`
9. ✅ Agent callback tests — 6 tests in `tests/agent/test_tool_gen_args_delta.py`
10. ✅ Extractor tests — 9 tests in `tests/test_partial_json_extractor.py`
11. ✅ Skill + memory updated (memory entry in `project_execute_code_block.md`)

**Post-implementation fixes (2026-04-20):**
- Fixed `call_from_thread` race in `cli.py._on_tool_gen_start`: event-loop callback
  now sets `_gen_blocks_by_idx[idx]` directly; arg deltas now route correctly.
- Fixed `write_file`/`create_file` gen_start race with the same pattern.
- Fixed fallback ECBs: now wrapped in `ToolPanel` (J/K nav + browse anchors work);
  `finalize_code` scheduled via `call_after_refresh` inside the closure (no race).
- Added 2 regression tests in `test_tool_blocks.py` (T48 + T49) from §13.4.

Deferred: visual pass with real agent session.

## 15. Risk / tradeoffs

- **Per-chunk render perf** — each newline triggers a Pygments highlight
  + RichLog write. For 5kB code in 200 chunks with ~30 newlines: ~30
  highlights × ~2ms = ~60ms of CPU over the stream window. Well under
  budget.
- **Partial-JSON seek false-matches** — extractor assumes flat top-level
  `{"code": "..."}` shape. If the schema ever changes, extractor must
  be extended (§6.3). Covered by a test that asserts the assumption.
- **Codex responses path** — verify during impl that the shim forwards
  argument deltas. If it doesn't, fix the shim; don't special-case.
- **Scroll jitter during fast reveal** — rapid chunk arrivals may fight
  auto-scroll; mitigated by OutputPanel `_user_scrolled_up` check
  (existing) and 60fps flush batching inside RichLog writes.
- **Pacer timer under test** — mock `time.monotonic` and manually drive
  the timer via `Pilot.pause(interval)`; don't rely on wallclock.
- **Idx → tool_call_id correlation** — OpenAI assigns tool_call_id in a
  delta; Anthropic assigns via `content_block_start`. cli.py bridge
  uses idx as stable key during gen; at tool_start, block is moved
  into `_active_streaming_blocks[tool_call_id]` while idx map
  (`_active_execute_blocks_by_idx`) is kept alive for late deltas.
  Both maps are cleared at tool_complete. Covered by test 28.
- **Existing `tool_gen_callback` signature change** — adding `idx` is a
  breaking API change for any external consumer of that callback.
  In-tree consumers verified (grep `tool_gen_callback` +
  `_fire_tool_gen_started`): **only cli.py** (`_on_tool_gen_start` at
  cli.py:6816, wired at cli.py:3120). One fire site per provider:
  run_agent.py:4556 (OpenAI) and 4629 (Anthropic). No test mocks, no
  gateway consumers, no external callers. Docs line
  (`website/docs/developer-guide/agent-loop.md:174`) updated in same
  PR. No backwards-compat shim planned.
- **Cursor Static widget mount/unmount thrash** — mounting a Static
  on every stream is cheap but not free. Alternative: keep it always
  mounted, toggle visibility. Impl detail for phase 7.

## 16. Out of scope / follow-ups

- Similar redesign for `terminal` blocks
- Inline exit code badge (e.g. `exit 1` red chip on error)
- Code copy button specific to CodeSection (inherits rich-log ctx menu
  copy today)
- Re-syntax on skin change for Pygments theme swap on live block
- Applying delta streaming to other tools that take large code/text args
  (write_file, patch)
