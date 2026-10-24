# TUI Tool Call System — UX Review
**Date:** 2026-04-20  
**Scope:** `tool_blocks.py`, `tool_panel.py`, `body_renderer.py`, `tool_result_parse.py`, `streaming_microcopy.py`, `tool_category.py`, `execute_code_block.py`  
**Excludes from backlog:** browse mode markers, MD footnotes/citations

---

## Executive Summary

The tool call display system is more sophisticated than any comparable terminal AI agent TUI. The core architecture (binary collapse, microcopy streaming, body renderers, per-category result parsing) is sound. But at this level of maturity, the remaining gaps are visible to power users and hurt daily usability: error states look identical to each other, tool invocations are opaque (secondary args invisible), copy/paste is lossy, and there is no accessibility story.

This review identifies **25 issues** across 5 severity tiers. Issues are grouped into 8 themes and each includes a concrete proposal.

---

## Severity Classification

| Tier | Label | Meaning |
|------|-------|---------|
| P0 | **Critical** | Causes data loss, silent failure, or security concern |
| P1 | **High** | Breaks common user workflow; happens every session |
| P2 | **Medium** | Degraded UX; noticeable friction |
| P3 | **Low** | Polish / consistency gaps |
| P4 | **Enhancement** | New capabilities unlocking power-user workflows |

---

## Theme A — Error Distinguishability

### A1 · P1 — Timeout vs exit vs auth errors look identical

**Current:** All failure states (`timeout`, `exit NNN`, `signal NNN`, `auth`, `disconnected`) render with the same icon color + error text format. Visual distinction is only the text label buried in the header tail.

**Impact:** User cannot tell at a glance if a tool hung vs crashed vs had a permission failure vs hit a rate limit.

**Fix:**
- Add `error_kind` to `ResultSummaryV4` rendering pipeline (it's already parsed, just not used in display)
- Assign distinct icon suffixes following nerdfont > emoji > ascii hierarchy:

| Error kind | Nerdfont | Emoji | ASCII |
|------------|----------|-------|-------|
| timeout | `󰔛` (nf-md-timer_sand) | `⏳` | `[T]` |
| exit NNN | `󰅙` (nf-md-close_circle) | `💢` | `[X]` |
| killed/signal | `󱐋` (nf-md-lightning_bolt) | `⚡` | `[K]` |
| auth | `󰌾` (nf-md-lock) | `🔑` | `[A]` |
| network | `󰤮` (nf-md-wifi_off) | `📡` | `[W]` |

- Colors use CSS vars: `$error-timeout` (amber), `$error-critical` (red, covers exit + killed), `$error-auth` (yellow), `$error-network` (orange) — declared in `hermes.tcss`, mapped to skin palette values.
- CSS vars cannot be passed directly to Rich — resolve to hex first via `app.get_css_variables()` (returns keys **without** `$` prefix).
- Helper: `_error_kind_display(kind, detail, icon_mode) -> tuple[str, str, str]` returns `(icon, label, css_var_name)` where `label = detail` (the already-formatted error text such as `"exit 1"` or `"timeout"` — passed through unchanged). Callers resolve var name to hex via `app.get_css_variables()`.

**Tests:** 5 — one per error_kind confirming correct icon per icon_mode, label passthrough, and CSS var name returned

---

### A2 · P1 — MCP disconnect/auth errors have no remediation hint

**Current:** MCP errors show `✗ mcp · disconnected · server-name` in header. User doesn't know if the server crashed, auth expired, or they need to restart hermes.

**Fix:** Add `remediation: str | None = None` field to `Chip`. For MCP errors:
- `disconnected` chip: `remediation = "restart or check server logs"`
- `auth` chip: `remediation = "re-authenticate with /mcp auth"`

Render remediation as dim subtitle in footer below `stderr_tail` when any chip with non-None remediation is present. No new widget — append to the FooterPane body-update render pass (check actual method name in `tool_panel.py` at implementation time).

**Tests:** 3 — remediation field populated for disconnected/auth, absent for non-MCP chips, renders in footer

---

### A3 · P2 — Silent failures in rendering pipeline

**Locations:**
- `ToolHeader._render_v4()` returns `None` → renders empty header
- `BodyPane.__init__` renderer init catches all exceptions → `_renderer = None` (note: renderer lives on `BodyPane`, not `ToolBodyContainer`)
- `ToolHeader._refresh_tool_icon()` catches all exceptions → blank space where icon was
- Diff path extraction fails silently → path not clickable

**Fix:**
- `_render_v4` None → render ASCII fallback header `"[tool] {label}"`, add class `--header-degraded`
- Renderer init fail in `BodyPane.__init__` → `logging.getLogger(__name__).debug(...)` + fall back to `PlainBodyRenderer()` instance (create `PlainBodyRenderer` in `body_renderer.py` if absent — empty subclass of `BodyRenderer` that passes lines through unstyled)
- Icon fail in `_refresh_tool_icon()` → fall back to `_CATEGORY_DEFAULTS[category].icon_ascii` (via `spec_for()` + `_CATEGORY_DEFAULTS`); if that also fails, use `"?"`; never empty
- Diff path None → suppress underline; no annotation (avoids noise on valid non-diff tools)

**Tests:** 4 — one per failure location confirming fallback visible + no exception raised

---

## Theme B — Information Completeness

### B1 · P1 — Secondary tool args completely invisible

**Current:** `header_label_v4()` shows only the primary arg. A `write_file` call with `{path: "/foo.py", content: 4200 chars}` shows only `/foo.py` — content size and all other args are hidden.

**Fix:** Add a secondary args line rendered in the **microcopy slot** (`ToolBodyContainer .--microcopy` Static). Content per category:

| Category | Secondary content |
|----------|------------------|
| FILE write | `content: {N chars} · {N lines}` |
| FILE read | `offset: N · limit: N` (only if present; if both absent, no secondary shown) |
| SHELL | `env: KEY=val` if non-empty env; `cwd: /path` if non-default cwd — plain dim text, no bash highlight (command already shown highlighted in primary label) |
| SEARCH | `glob: {pattern}` if file-type filter set |
| WEB | `headers: N` if custom headers present |
| AGENT | first 80 chars of `task` or `thought` arg (try both keys; if neither present, no secondary shown); append `…` if truncated |
| MCP | `args: {k}: {v}, …` (first 2 key-value pairs from tool input; skip internal meta-keys) |

**Lifecycle:**
- Before streaming starts: secondary args shown dim (class `--secondary-args`, no `--active`)
- During streaming: microcopy shown in same slot, secondary args suppressed (microcopy takes precedence — single slot, one content at a time)
- After `complete()`: microcopy cleared, secondary args restored as permanent dim annotation

`ToolBodyContainer` gains:
- `_secondary_text: str = ""`
- `_microcopy_active: bool = False`
- `update_secondary_args(text: str)`: stores `_secondary_text`; if `not _microcopy_active` and text is non-empty, updates Static content + shows dim (no `--active`). If text is empty, no-op.
- `set_microcopy(text: str)`: sets `_microcopy_active = True`, updates Static content, removes `--secondary-args` class, adds `--active` (`_secondary_text` untouched) — **must remove `--secondary-args`** to prevent CSS conflict when both classes are present
- `clear_microcopy()`: sets `_microcopy_active = False`; removes `--active`; if `_secondary_text` non-empty → restore content, add `--secondary-args` (dim, no `--active`); else → no-op (remains hidden)

CSS: add `ToolBodyContainer .--microcopy.--secondary-args` rule in `hermes.tcss` — `display: block; color: $text-muted; opacity: 0.6` (visible without `--active`). Existing `--active` rule keeps its current style unchanged.

**Constructor change:** `StreamingToolBlock.__init__` gains `tool_input: dict | None = None` parameter (already available at call site in `app.py`'s `open_streaming_tool_block`). `on_mount()` extracts secondary args from `tool_input` and calls `_body.update_secondary_args(...)`.

**Tests:** 7 — FILE write/read, SHELL with env, SHELL without extras (no secondary shown), SEARCH with glob, AGENT task text with `…`, secondary persists after complete()

---

### B2 · P2 — Streaming stats incomplete; no rate display

**Current:** `StreamingState.total_lines`, `total_bytes`, `last_status` exist in `streaming_microcopy.py` but `_update_microcopy()` in `tool_blocks.py` never populates them. No transfer rate shown.

**Fix:**
- Add `rate_bps: float | None = None` field to `StreamingState` dataclass in `streaming_microcopy.py`
- For `WEB`: populate `last_status` from last HTTP status line in `append_line` via regex `^HTTP/\S+ (\d+ .+)$`
- Track streaming rate: `_rate_samples: deque[tuple[float, int]]` (maxlen=20), append `(monotonic(), len(raw))` on each `append_line`. `_bytes_per_second()` sums bytes within last 2s window / 2.0. Pass as `StreamingState.rate_bps`.
- SHELL/FILE microcopy shows rate when `rate_bps is not None and rate_bps > 0`: `▸ 42 lines · 2.0kB · 12 kB/s`. When None or 0, omit rate segment entirely. Rate display: `f"{rate_bps / 1024:.0f} kB/s"` (divide by 1024 to convert bytes/s → kB/s).
- Elapsed suffix (all categories, when `elapsed_s > 2.0`): append `· 5.2s` at end. Segment order: lines · bytes · rate (if present) · elapsed (if >2s).
- Use `_human_size()` (see D1) throughout.

**Tests:** 5 — WEB last_status populated, rate calc from samples, rate=None when no samples, elapsed appended when >2s, elapsed absent when ≤2s

---

### B3 · P2 — Artifact cap (5) not indicated in UI

**Current:** `_ARTIFACT_CAP = 5` silently drops excess artifacts. User sees 5 chips; no indicator of truncation.

**Fix:** Remove parse-time cap: store all artifacts in `ResultSummaryV4.artifacts` (uncapped) and add `artifacts_truncated: bool = False` field to `ResultSummaryV4`; set to `True` when total > `_ARTIFACT_DISPLAY_CAP`. Rename constant to `_ARTIFACT_DISPLAY_CAP = 5` — it now governs render-time display, not parse. `FooterPane` renders first 5 chips plus a `Button(f"+{n} more", classes="--artifact-overflow")` as the 6th item in the chips row. `FooterPane.on_button_pressed()` handles this button: sets `_show_all_artifacts = True`, calls `_rebuild_chips()` which renders all artifacts without the overflow button. No new widget class needed — reuses `Button` + rebuild pattern.

**Tests:** 2 — overflow produces `--artifact-overflow` Button, clicking it shows all artifacts

---

### B4 · P3 — Hard limits not user-configurable

**Fix:** Make display limits configurable via `config.py → display`:
```python
tool_visible_cap: int = 200
tool_line_byte_cap: int = 2000
tool_page_size: int = 50
tool_collapse_thresholds: dict[str, int] = {"verbose": 15, "normal": 10, "compact": 6}
```
`StreamingToolBlock.on_mount()` reads from `app.cfg`. No in-UI explanation text added.

**Tests:** 1 — config values propagate to block attrs on mount

---

## Theme C — Interaction Gaps

### C1 · P1 — No keyboard path to open file from tool header

**Current:** File path in header opens via mouse click only (`ToolHeader.on_click()`). Keyboard-only users have no equivalent. ToolPanel already has `Binding("o", "open_first", ...)` for opening the first artifact path.

**Fix:** Add `action_open_primary()` on `ToolPanel` (replaces the `o` key binding, keeps `action_open_first()` as a helper):
1. If `header._path_clickable` (attribute on `ToolHeader`): open `header._full_path` via `self.app._open_path_action(header, header._full_path, opener, False)` — same call used in `ToolHeader.on_click()`
2. Otherwise fall back to `action_open_first()` logic (first file artifact from `_result_paths_for_action()`)

Key notes:
- `_path_clickable` is the actual attribute name on `ToolHeader` (not `_is_path_clickable`)
- `_full_path` is the actual attribute name on `ToolHeader` (not `_label_path`)
- `action_open_first()` must be **kept** — do not delete it. It is called as fallback from `action_open_primary()` AND `"open_first"` must remain in `_IMPLEMENTED_ACTIONS` (governs footer result-action chip display — orthogonal to the keyboard binding)
- Binding changes from `"open_first"` → `"open_primary"` key only; `_IMPLEMENTED_ACTIONS` frozenset unchanged
- ToolHeader is never independently focused — binding lives on ToolPanel

Hint row shows `o open` when either a header path or file artifact is present.

**Tests:** 3 — opens header path when clickable, falls back to artifact when not, no-op when neither present

---

### C2 · P1 — No keyboard scroll within expanded tool body

**Current:** `CopyableRichLog` has `can_focus=False`. Keyboard-only users cannot scroll tool output.

**Fix:**
- Add `Binding("j", "scroll_body_down", "↓", show=False)` and `Binding("k", "scroll_body_up", "↑", show=False)` to `ToolPanel`
- `action_scroll_body_down()`: `self.query_one(CopyableRichLog).scroll_down(animate=False)`
- `action_scroll_body_up()`: same for up
- Guard: only active when `not self.collapsed` (the reactive attribute — no underscore prefix)
- Show `j/k scroll` in hint row when block is expanded

**Tests:** 2 — j/k scroll methods call scroll_down/up on log, no-op when collapsed

---

### C3 · P2 — Right-click on path header does nothing visible

**Current:** Right-click on tool header bubbles to `HermesApp` with no handler.

**Fix:** Handle `on_click` with `event.button == 3` in `ToolHeader` (Textual right-click pattern — same as existing path context menu in `tool_blocks.py`). Mount `ContextMenu` from `context_menu.py` with options conditional on tool type:
- "Open file" — if `self._path_clickable`; opens `self._full_path` via `self.app._open_path_action(self, self._full_path, opener, False)`
- "Copy path" — if `self._path_clickable` or `self._diff_file_path is not None`; copies the applicable path string (`_full_path` or `_diff_file_path`)
- "Copy full command" — if SHELL category; copies full command from tool input
- "Reveal in file manager" — if `_path_clickable`; opens `str(Path(self._full_path).parent)` via the same `_open_path_action()` call (no direct xdg-open calls)

Correct attribute names on `ToolHeader`: `_path_clickable` (not `_is_path_clickable`), `_full_path` (not `_label_path`).

**Tests:** 3 — right-click mounts ContextMenu, options conditional on category/path availability, Copy path puts path in clipboard

---

### C4 · P3 — OmissionBar reset button label confusing

**Current:** `Button("\\[reset]")` — label confusing, no keyboard shortcut shown.

**Fix:** Follow nerdfont > emoji > ascii pattern:

| Mode | Label |
|------|-------|
| nerdfont | `󰦨 reset` (nf-md-restore) |
| emoji | `🔄 reset` |
| ascii | `[reset]` |

Render via `get_tool_icon_mode()` (from `agent/display.py`), same as other icons. No keyboard shortcut in label — shortcut shown in hint row via BINDINGS.

**Tests:** 1 — label renders correctly for each icon mode

---

### C5 · P3 — Copy always strips markup; no rich export

**Current:** `copy_content()` returns `_all_plain` only.

**Fix:** Three copy modes, all gated behind `ToolPanel` bindings. `terminal_width = self.app.size.width` used throughout:

| Binding | Output | Method |
|---------|--------|--------|
| `c` | Plain text | `_all_plain` joined — existing behaviour |
| `C` (shift+c) | ANSI color | Reconstruct from `_all_rich: list[Text]` — a new parallel list added to `CopyableRichLog` (alongside `_plain_lines`), populated at the same call site with the original `Text` object passed to `write()`. Render: `Console(force_terminal=True, width=terminal_width, file=StringIO())` → `console.print(t, highlight=False)` per line → `file.getvalue()`. Copy via xclip/xsel/wl-copy (not OSC-52 — most terminals strip ANSI from OSC-52 clipboard; fall back to writing `/tmp/hermes_ansi_{ts}.txt` and showing path if no clipboard tool available) |
| `H` (shift+h) | HTML | `Console(record=True, width=terminal_width)` → `console.print()` per line → `console.export_html(inline_styles=True)`. Inject skin background by replacing `<pre style="` with `<pre style="background:{bg_hex}; ` (replace first occurrence only) where `bg_hex = app.get_css_variables().get("base", "#1e1e2e")`. Write to `/tmp/hermes_copy_{int(time())}.html`; show path in status bar. |

Unified hint row: `c copy · C +color · H html · I invocation` (I from G1).

Plain `c` continues to use OSC-52 (existing path).

**Tests:** 4 — plain unchanged, ANSI output contains `\x1b` escape codes, HTML contains `<pre style="background:` with skin colour, HTML file written to `/tmp`

---

## Theme D — Streaming Microcopy Polish

### D1 · P2 — Byte unit stuck at kB; no MB support

**Current:** `_kb()` shows `"5120.0kB"` for large values. No MB/GB.

**Fix:** Replace `_kb()` with `_human_size()` in `streaming_microcopy.py`:
```python
def _human_size(b: int) -> str:
    if b < 1024:      return f"{b}B"
    if b < 1_048_576: return f"{b/1024:.1f}kB"
    return f"{b/1_048_576:.1f}MB"
```
Replace all `_kb()` call sites. GB not needed — tool outputs rarely exceed 100 MB.

**Tests:** 4 — boundaries at 1023/1024/1_048_575/1_048_576

---

### D2 · P3 — AGENT microcopy ignores reduced-motion

**Current:** `_thinking_shimmer()` animates unconditionally. `execute_code_block.py` already checks `app._reduced_motion` but microcopy doesn't.

**Fix:** Add `reduced_motion: bool = False` parameter to `microcopy_line()`. When `True`, AGENT branch returns `Text("▸ thinking…")` (static, no shimmer). Wire via `STB._update_microcopy()`: pass `getattr(self.app, "_reduced_motion", False)`.

`HERMES_REDUCED_MOTION=1` env var sets `app._reduced_motion = True` at startup — implemented as part of F2. This same flag already governs spinner/pulse — no new machinery needed beyond F2.

**Tests:** 2 — reduced_motion=True returns static Text, reduced_motion=False returns animated Text

---

### D3 · P3 — No elapsed time in MCP/WEB microcopy

**Current:** MCP/WEB microcopy omits elapsed time; only SHELL/FILE show it implicitly via rate.

**Fix:** All categories append `· {N.N}s` when `state.elapsed_s > 2.0`. Implemented in `microcopy_line()` as a final append step after category-specific content. Combined SHELL/FILE example: `▸ 42 lines · 2.0kB · 12 kB/s · 5.2s`. Combined MCP example: `▸ mcp · github server · 3.1s`.

**Tests:** 2 — elapsed shown when >2s, absent when ≤2s (across two different categories)

---

## Theme E — Visual Consistency

### E1 · P2 — Error vocabulary inconsistent across categories

**Current:** SHELL/FILE/CODE/WEB/MCP each build error primary strings independently with inconsistent icons and capitalization.

**Fix:** Define `_error_kind_display(kind, detail, icon_mode)` in `tool_result_parse.py` (same function used by both `_render_v4()` in `tool_blocks.py` and the result parsers for primary string generation):

```python
# icon_mode: "nerdfont" | "emoji" | "ascii"
_ERROR_DISPLAY: dict[str, tuple[str, str, str, str]] = {
    # kind:      (nerdfont,   emoji,  ascii,  css_var)
    "timeout":  ("󰔛",        "⏳",   "[T]",  "error-timeout"),
    "exit":     ("󰅙",        "💢",   "[X]",  "error-critical"),
    "signal":   ("󱐋",        "⚡",   "[K]",  "error-critical"),
    "auth":     ("󰌾",        "🔑",   "[A]",  "error-auth"),
    "network":  ("󰤮",        "📡",   "[W]",  "error-network"),
    "parse":    ("󰋽",        "❓",   "[?]",  "error-network"),
}
_MODE_IDX = {"nerdfont": 0, "emoji": 1, "ascii": 2}

def _error_kind_display(kind: str, detail: str, icon_mode: str) -> tuple[str, str, str]:
    entry = _ERROR_DISPLAY.get(kind, _ERROR_DISPLAY["network"])  # unknown kind → network orange
    icon = entry[_MODE_IDX.get(icon_mode, 2)]                   # unknown mode → ascii
    return (icon, detail, entry[3])                              # (icon, label, css_var_name)
```

Each category calls `_error_kind_display(kind, detail, icon_mode)` to get `(icon, label, css_var_name)` instead of building strings inline.

**Tests:** 7 — one per error_kind (6 named kinds) confirming icon per mode and css_var; plus 1 unknown-kind falls back to network

---

### E2 · P3 — Auto-collapse thresholds unpredictable

**Current:** Thresholds vary: FILE=10, SHELL=8, CODE=5, SEARCH=6, WEB=6, AGENT=15, MCP=6. Plus diff override=20.

**Fix:** Rationalize to 3 tiers (mapped via `_CATEGORY_DEFAULTS`):
- **Verbose** (AGENT, FILE): 15 lines
- **Normal** (SHELL, SEARCH, WEB, MCP): 10 lines
- **Compact** (CODE, UNKNOWN): 6 lines

(ECB uses `ToolCategory.CODE` — already covered by the CODE entry above.)

Configurable via `config.py → display.tool_collapse_thresholds` dict (see B4). Diff override stays at 20 — diffs are navigational and intentionally show more before collapsing.

**Tests:** 3 — verbose/normal/compact tiers produce correct thresholds; diff override still 20

---

### E3 · P3 — MCP/AGENT header lacks visual identity

**Current:** MCP and AGENT tools have no visual prefix in header label.

**Fix:**
- MCP: `header_label_v4()` formats as `server::method()` — e.g. `github::search_repos()`. Extract: `server = spec.provenance[4:]` (strips `"mcp:"` prefix); `method = spec.name.split("__", 2)[-1]` (last segment after `mcp__{server}__`). Append `()` suffix.
- AGENT: show first 60 chars of `task` or `thought` arg (try `task` first; append `…` if truncated; if neither key present, fall back to raw tool name)
- UNKNOWN: show raw tool name, dim style

**Tests:** 3 — MCP server::method format, AGENT truncated task with `…`, UNKNOWN raw name

---

## Theme F — Accessibility

### F1 · P1 — Color-only status indicators

**Current:** Icon color is sole indicator of streaming/success/error state.

**Fix:**
- In low-color mode or when `HERMES_ACCESSIBLE=1` env var is set: prepend text state prefix to header — `[>]` streaming, `[+]` done, `[!]` error
- Detect low-color via `app.console.color_system` (Textual 8.x Rich `Console` attribute) — if `color_system` is `None` or `"standard"` (≤16 colours), enable accessible mode
- Add `_accessible_mode() -> bool` method on `ToolHeader`: returns `True` when `os.environ.get("HERMES_ACCESSIBLE")` is set or when `app.console.color_system in (None, "standard")`
- Accessible-mode prefix is derived from `ToolHeader` private state at `_render_v4()` time: `_spinner_char is not None` → `[>]`; `_tool_icon_error` → `[!]`; `_is_complete` → `[+]`. **Do not** look for CSS classes `--completed` or `--error` — those don't exist on `ToolHeader`.
- `HERMES_ACCESSIBLE=1` also forces `icon_mode = "ascii"` globally — requires `get_tool_icon_mode()` in `agent/display.py` to check `os.environ.get("HERMES_ACCESSIBLE")` and return `"ascii"` if set

**Tests:** 3 — accessible mode prefixes correct per state, normal mode has no prefix, env var sets mode

---

### F2 · P2 — Reduced-motion env var missing

**Current:** `app._reduced_motion` config flag exists but no env var override.

**Fix:** At `HermesApp.__init__`, check `os.environ.get("HERMES_REDUCED_MOTION")` and set `self._reduced_motion = True` if set. Applies to spinner, pulse icons, shimmer, and (via D2) microcopy. Spinner replaced with static `…`, shimmer replaced with static text, pulse icons static.

(D2 implements microcopy-specific wiring that reads this flag; F2 adds the env var entry point — complementary, not duplicate.)

**Tests:** 2 — env var sets _reduced_motion=True, unset leaves it at config value

---

### F3 · P3 — Icon resolution failure leaves blank space

See A3 — icon fallback is already specified there. F3 is covered by A3's fix.

*(Retained as named item for traceability; no additional implementation needed.)*

---

## Theme G — Copy/Export

### G1 · P2 — Tool invocation not copyable

**Current:** `copy_content()` only returns output. Tool name and args are excluded.

**Fix:** Add `Binding("I", "copy_invocation", "Copy invocation", show=False)` (shift+i) to `ToolPanel`. `terminal_width = self.app.size.width`. Output format (plain text) — prefix varies by category:

```
# SHELL:
bash (shell)  $  git diff --stat HEAD~3
────────────────────────────────────────
[output body]

# FILE / WEB / other:
read_file (file)    /path/to/file.py
────────────────────────────────────────
[output body]
```

No `$` prefix for non-SHELL categories. `─` separator repeated to `min(40, terminal_width - 4)` chars. Body from `self.copy_content()` (the joined plain-text string — avoids accessing the internal list directly).

Hint row when copy options shown: `c copy · C +color · H html · I invocation`

**Tests:** 3 — SHELL output includes `$` prefix, non-SHELL output has no `$`, separator width respects terminal width

---

### G2 · P3 — Artifact URLs not directly copyable

**Current:** URL artifacts shown as chips in footer; no direct copy.

**Fix:** Add `Binding("u", "copy_urls", "Copy URLs", show=False)` to `ToolPanel`. Copies newline-joined list of artifacts where `artifact.kind == "url"`. No-op if no such artifacts. Show `u urls` in hint row when URL artifacts present.

**Tests:** 2 — copies newline-joined URLs from `kind == "url"` artifacts, no-op when none present

---

## Theme H — Multi-Turn / Grouping

### H1 · P4 — Repeated same-tool calls not grouped

**Current:** Five sequential `grep` calls produce five identical-looking ToolPanels.

**Fix:** Add `ToolGroup` widget that collapses sequential same-tool calls. Group header: `grep × 5  ·  23 results  ·  0.4s`. Toggle to expand/collapse all.

**Note:** Larger feature — P4. Specced in Tool Panel v4 spec.

**Tests:** 4

---

### H2 · P4 — No parent-child tool visualization for agents

**Current:** Agent child tools appear at same indent level as parent.

**Fix (design):**
- Add `parent_tool_id: str | None` to `StreamingToolBlock`
- When set: indent body 2 chars, add `--child-tool` CSS class to ToolHeader (which applies dimming via TCSS `opacity: 0.7`), draw `╰─` connector from parent header
- `HermesApp.open_streaming_tool_block()` accepts optional `parent_id`

**Note:** Requires CLI bridge changes. P4.

**Tests:** 3

---

## Implementation Priority

### Phase 1 — P1 Quick Wins (1 session, ~24 tests)
| Issue | Effort | Tests |
|-------|--------|-------|
| A1 — Error kind distinct icons | M | 5 |
| A3 — Silent failure fallbacks | S | 4 |
| B1 — Secondary args in microcopy slot | L | 7 |
| C1 — Unified open_primary action | S | 3 |
| C2 — j/k scroll in body | S | 2 |
| F1 — Color + text status indicators | S | 3 |

### Phase 2 — P2 Polish (1 session, ~29 tests)
| Issue | Effort | Tests |
|-------|--------|-------|
| A2 — MCP remediation hints | S | 3 |
| B2 — Streaming stats + rate display | M | 5 |
| B3 — Artifact cap indicator | S | 2 |
| C3 — Right-click context menu | M | 3 |
| D1 — Byte unit scaling (_human_size) | XS | 4 |
| E1 — Error vocabulary unification | M | 7 |
| F2 — Reduced-motion env var | S | 2 |
| G1 — Copy invocation | S | 3 |

### Phase 3 — P3 Consistency (0.5 session, ~18 tests)
| Issue | Effort | Tests |
|-------|--------|-------|
| B4 — Config-driven limits | XS | 1 |
| C4 — OmissionBar reset label | XS | 1 |
| C5 — Copy with color + HTML | S | 4 |
| D2 — Agent reduced-motion microcopy | XS | 2 |
| D3 — Elapsed time in MCP/WEB microcopy | XS | 2 |
| E2 — Collapse threshold rationalize | S | 3 |
| E3 — MCP/AGENT header identity | S | 3 |
| G2 — Copy URLs | XS | 2 |
| F3 — (covered by A3) | — | — |

### Phase 4 — P4 Major Features (multi-session)
| Issue | Effort |
|-------|--------|
| H1 — ToolGroup same-tool collapse | XL |
| H2 — Parent-child agent nesting | XL |

---

## Architecture Notes

### Error Display Pipeline

Current: `tool_result_parse.py → ResultSummaryV4.primary → ToolHeader._render_v4() tail`

Proposed: Single `_error_kind_display()` function defined in `tool_result_parse.py`, imported by `tool_blocks.py`. `ToolPanel.set_result_summary_v4()` wires `header._error_kind = summary.error_kind`. Then `_render_v4()` uses the stored state — `rs` (ResultSummaryV4) is **not** available inside `ToolHeader._render_v4()`:

```python
# ToolPanel.set_result_summary_v4():
if header is not None:
    if summary.primary is not None:
        header._primary_hero = summary.primary
    header._error_kind = summary.error_kind   # ← wire error kind to header

# ToolHeader._render_v4() — builds the hero chip in tail:
if self._primary_hero:
    if self._tool_icon_error and self._error_kind:
        from hermes_cli.tui.tool_result_parse import _error_kind_display
        from agent.display import get_tool_icon_mode
        ek_icon, _, ek_var = _error_kind_display(self._error_kind, "", get_tool_icon_mode())
        ek_hex = self.app.get_css_variables().get(ek_var, "#ef4444")
        tail.append(f"  {ek_icon} {self._primary_hero}", style=f"bold {ek_hex}")
    elif self._tool_icon_error:
        tail.append(f"  {self._primary_hero}", style="bold red")
    else:
        tail.append(f"  {self._primary_hero}", style="dim green")
```

`app.get_css_variables()` returns keys **without** `$` prefix (e.g. `"error-timeout"` not `"$error-timeout"`). `ToolHeader.__init__` gains `self._error_kind: str | None = None`.

### Secondary Args Slot

Secondary args share the `ToolBodyContainer .--microcopy` Static with streaming microcopy. Exactly one content shows at a time.

Lifecycle:
1. `StreamingToolBlock.on_mount()` → extract secondary args from `tool_input` → `_body.update_secondary_args(text)` → Static shows secondary args dim (via `--secondary-args` class), no `--active`
2. First `_update_microcopy()` call → `set_microcopy(text)` replaces Static content, sets `_microcopy_active = True`, **removes `--secondary-args`**, adds `--active` (`_secondary_text` preserved)
3. `complete()` → `clear_microcopy()` sets `_microcopy_active = False`; removes `--active`; if `_secondary_text` non-empty → update content, **add `--secondary-args`** (dim); else → hide (no classes)

`ToolBodyContainer` API:
- `_secondary_text: str = ""`
- `_microcopy_active: bool = False`
- `update_secondary_args(text)`: stores `_secondary_text`; shows dim if not microcopy-active and text non-empty (adds `--secondary-args` class, no `--active`)
- `set_microcopy(text)`: `_microcopy_active = True`; update content; remove `--secondary-args`; add `--active`
- `clear_microcopy()`: `_microcopy_active = False`; remove `--active`; if `_secondary_text` non-empty → update content, add `--secondary-args`; else → hide (no classes)

TCSS addition in `hermes.tcss`:
```css
ToolBodyContainer .--microcopy.--secondary-args {
    display: block;
    color: $text-muted;
    opacity: 0.6;
}
```
(The existing `--active` rule remains unchanged. The two rules never coexist: `set_microcopy()` removes `--secondary-args` before adding `--active`; `clear_microcopy()` removes `--active` before adding `--secondary-args`. No cascade conflict.)

Constructor: `StreamingToolBlock.__init__` adds `tool_input: dict | None = None`. `app.py open_streaming_tool_block()` already holds the tool input dict and passes it through.

### Streaming Rate Calculation

```python
# StreamingToolBlock.__init__:
self._rate_samples: deque[tuple[float, int]] = deque(maxlen=20)

# append_line():
self._rate_samples.append((time.monotonic(), len(raw)))

# _bytes_per_second() -> float | None:
now = time.monotonic()
window = [(t, b) for t, b in self._rate_samples if now - t <= 2.0]
if len(window) < 2:
    return None   # ← None, not 0.0 — "not started" differs from "zero rate"
return sum(b for _, b in window) / 2.0
```

Rate is passed as `StreamingState.rate_bps: float | None` (new field added to `StreamingState` dataclass in `streaming_microcopy.py`). The helper returns `None` (not `0.0`) when window has fewer than 2 samples, letting `microcopy_line()` distinguish "not started" from "genuine zero rate".

### CSS Variable Resolution for Rich Text

Textual CSS vars cannot be passed as strings to Rich — must resolve first:

```python
# Pattern used throughout:
css_vars = self.app.get_css_variables()  # keys have no $ prefix
hex_color = css_vars.get("error-timeout", "#f59e0b")
text.stylize(Style(color=hex_color), start, end)
```

---

## Test Count Summary

| Phase | New Tests |
|-------|-----------|
| Phase 1 | 24 |
| Phase 2 | 29 |
| Phase 3 | 18 |
| Phase 4 | 7 |
| **Total** | **78** |

Current passing: ~1753. After full implementation: **~1831**.

---

*End of review. Start with Phase 1: A1 + A3 + B1 + C1 + C2 + F1.*
