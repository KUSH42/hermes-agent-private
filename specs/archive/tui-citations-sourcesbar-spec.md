# TUI Citations & SourcesBar (Inline Prose Log — Phase B)

**Status:** Draft v2 (reviewed, 8 issues fixed)
**Priority:** P2  
**Branch:** `feat/textual-migration`  
**Depends on:** Footnotes Phase A (implemented), response_flow.py (existing), inline_prose.py (existing)  
**Blocks:** nothing  
**Tests targeted:** ~25  
**Estimate:** 1–2 sessions

---

## 1. Problem

Web-search responses reference sources in tool results, but no structured
citation section is presented to the user. The model occasionally emits raw
URLs in prose, but:

- No systematic per-source numbering.
- URLs appear inline and are unclickable in the terminal.
- No consolidated "Sources" section below the response.
- Users can't tell which facts came from which source.

Phase B introduces a lightweight `[CITE:N ...]` tag the model emits, which
the TUI silently intercepts, strips from prose, and displays as a
bottom-mounted clickable source strip.

---

## 2. Goals

1. Teach the model a `[CITE:N Title — URL]` tag via system prompt.
2. Suppress citation tags from main prose; collect them keyed by N.
3. Mount a `SourcesBar` widget below the `MessagePanel` at end-of-turn.
4. Each source chip shows `[N] domain — Title` (truncated if long).
5. Clicking a chip opens the URL in the system browser via `xdg-open`/`open`.
6. Config-gated: `display.citations` (default `True` — always-on when TUI
   mode is active).
7. Citations (and footnotes) in `ReasoningFlowEngine` controlled by a separate
   `display.reasoning_rich_prose` flag (default `True` — enabled by default).
8. System-prompt hint injected only when citations are enabled.
9. Streaming-safe: tags collected mid-stream; `SourcesBar` mounted on `flush()`.

Out of scope:
- Favicon loading (network I/O; deferred to Phase C).
- Hover popups previewing source content.
- Back-links from source chip to inline citation reference site.
- Alphanumeric labels (`[CITE:appendix ...]`).
- Non-URL citations (e.g. book titles without links).

---

## 3. Architecture

```
hermes_cli/tui/response_flow.py
  _CITE_RE                       ← module-level compiled regex
  ResponseFlowEngine.__init__    ← _cite_entries: dict[int, tuple[str,str]]
                                    _cite_order: list[int]
                                    _citations_enabled: bool
  ResponseFlowEngine.process_line()  ← detect + suppress [CITE:N ...] lines
  ResponseFlowEngine.flush()         ← call _mount_sources_bar() if entries exist
  ResponseFlowEngine._mount_sources_bar()  ← call_after_refresh to mount SourcesBar

hermes_cli/tui/widgets.py
  SourcesBar(Widget)             ← new widget (see §5)
  _extract_domain() / _truncate() ← module-level helpers

hermes_cli/tui/hermes.tcss
  SourcesBar                     ← layout + chip styling
  $cite-chip-bg / $cite-chip-fg  ← new TCSS vars (declared here)

hermes_cli/tui/theme_manager.py
  COMPONENT_VAR_DEFAULTS         ← "cite-chip-bg", "cite-chip-fg"

hermes_cli/config.py
  DEFAULT_CONFIG["display"]["citations"]            ← True
  DEFAULT_CONFIG["display"]["reasoning_rich_prose"] ← True

cli.py
  _citations_enabled attr on HermesApp
  _reasoning_rich_prose attr on HermesApp
  system prompt hint (when _citations_enabled=True and TUI mode active)
```

No new files. No changes to `InlineProseLog` or `inline_prose.py`.

---

## 4. Wire Format — `[CITE:N Title — URL]`

```
[CITE:1 OpenAI — https://openai.com/research/gpt-4]
[CITE:2 Anthropic Model Card — https://anthropic.com/model-card]
```

Rules:
- One tag per line. The entire line is a citation tag.
- `N` is a positive integer (1–9999).
- Title and URL are separated by ` — ` (space-em-dash-space, **U+2014**).
- URL is the last whitespace-free token after the separator.
- Title may contain spaces; it is everything between the em-dash separator and
  the final space-separated URL.
- Lines that partially match (wrong separator, no URL scheme) are passed
  through unchanged as prose.

**Regex** (`_CITE_RE` in `response_flow.py`):

```python
_CITE_RE = re.compile(
    r'^\[CITE:(\d{1,4})\s+(.+?)\s+\u2014\s+(https?://\S+)\]$'
)
```

Use `\u2014` (U+2014 em-dash) explicitly — do not use the literal `—` character
in the source file, to avoid encoding ambiguity across editors and platforms.

Group 1 = N (str → int), Group 2 = title, Group 3 = URL.

---

## 5. `SourcesBar` Widget

**File:** `hermes_cli/tui/widgets.py`

```python
class SourcesBar(Widget):
    """Clickable source chips mounted below a MessagePanel at turn end."""

    DEFAULT_CSS = """
    SourcesBar {
        height: auto;
        padding: 0 1;
        border-top: solid $panel-border;
    }
    SourcesBar .--cite-label {
        color: $cite-chip-fg;
        padding: 0 1 0 0;
    }
    SourcesBar .--cite-chip {
        background: $cite-chip-bg;
        color: $cite-chip-fg;
        padding: 0 1;
        margin-right: 1;
    }
    SourcesBar .--cite-chip:hover {
        background: $accent;
        color: $background;
    }
    """

    def __init__(self, entries: list[tuple[int, str, str]]) -> None:
        """entries: list of (N, title, url) in display order."""
        super().__init__()
        self._entries = entries
        # Build URL lookup in __init__ — available before compose() runs
        self._urls: dict[str, str] = {f"cite-{n}": url for n, _, url in entries}

    def compose(self) -> ComposeResult:
        yield Label("Sources:", classes="--cite-label")
        for n, title, url in self._entries:
            domain = _extract_domain(url)
            label_text = f"[{n}] {domain}"
            if title:
                label_text += f" \u2014 {_truncate(title, 40)}"
            yield Button(label_text, classes="--cite-chip", id=f"cite-{n}")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        url = self._urls.get(event.button.id or "", "")
        if url:
            import sys, subprocess
            opener = "open" if sys.platform == "darwin" else "xdg-open"
            subprocess.Popen([opener, url])
```

**Helper functions** (module-level in `widgets.py`, near `SourcesBar`):

```python
def _extract_domain(url: str) -> str:
    """'https://www.example.com/path' → 'example.com'"""
    from urllib.parse import urlparse
    try:
        host = urlparse(url).netloc
        return host.removeprefix("www.") if host else url[:30]
    except Exception:
        return url[:30]

def _truncate(text: str, max_len: int) -> str:
    return text if len(text) <= max_len else text[:max_len - 1] + "\u2026"
```

---

## 6. Detection and Suppression in `ResponseFlowEngine`

### 6.1 New state fields

```python
# In ResponseFlowEngine.__init__ (after _footnote_* attrs):
self._cite_entries: dict[int, tuple[str, str]] = {}   # N → (title, url)
self._cite_order: list[int] = []                       # insertion order
self._citations_enabled: bool = getattr(panel.app, "_citations_enabled", True)
```

`ReasoningFlowEngine.__init__` must also set these three attrs (mirroring pattern
from `_footnote_defs`); `_citations_enabled` is gated by both `_citations_enabled`
and `_reasoning_rich_prose` on the app — citations in reasoning only when both are
`True`. See §11.

### 6.2 Detection in `process_line()`

Inside `if self._state == "NORMAL":`, **after** the footnote-def guard and
**before** the fence/math checks:

```python
# Citation tag detection — suppress line and collect entry
if self._citations_enabled:
    m = _CITE_RE.match(raw.strip())
    if m:
        n = int(m.group(1))
        title = m.group(2).strip()
        url = m.group(3)
        self._cite_entries[n] = (title, url)
        if n not in self._cite_order:
            self._cite_order.append(n)
        return  # suppress from main output
```

### 6.3 Mount at `flush()`

At end of `flush()`, after `_render_footnote_section()` and before clearing
footnote state:

```python
if self._cite_entries and self._citations_enabled:
    self._mount_sources_bar()   # captures entries before clear below
self._cite_entries.clear()
self._cite_order.clear()
```

**Order is critical:** `_mount_sources_bar()` builds the entries list from
`_cite_entries` synchronously before they are cleared.

### 6.4 `_mount_sources_bar()`

`ResponseFlowEngine` is **not** a Widget. `flush()` runs on the event loop thread
(called from `_consume_output` in `watch_agent_running`). Use `call_after_refresh`
to defer the DOM mutation to the next frame — do NOT use `call_from_thread`
(which is for calling from background threads only).

```python
def _mount_sources_bar(self) -> None:
    from hermes_cli.tui.widgets import SourcesBar
    entries = [(n, *self._cite_entries[n]) for n in self._cite_order]
    panel = self._panel
    def _do_mount():
        try:
            panel.mount(SourcesBar(entries))
        except Exception:
            pass
    panel.call_after_refresh(_do_mount)
```

`self._panel` is the `MessagePanel` that owns this engine. `mount()` appends
the `SourcesBar` as the last child of the panel.

---

## 7. Config

**`hermes_cli/config.py`** — add to `DEFAULT_CONFIG["display"]`:

```python
"citations": True,             # Show clickable source chips from [CITE:N ...] tags
"reasoning_rich_prose": True,  # Enable footnotes + citations inside the reasoning panel
```

**`cli.py`** — read in main() and set on `HermesApp`:

```python
app._citations_enabled      = config.get("display", {}).get("citations", True)
app._reasoning_rich_prose   = config.get("display", {}).get("reasoning_rich_prose", True)
```

Both fallbacks are `True` — matching `DEFAULT_CONFIG` and Goal 7.

---

## 8. System Prompt Hint

Injected in `cli.py` `main()` when `_citations_enabled and tui_mode`:

```python
_cite_hint = (
    "\n\n[System note: This terminal supports inline source citations. "
    "When your response references web sources or documents, emit one "
    "`[CITE:N Title \u2014 URL]` line per source (on its own line, N=1,2,3\u2026). "
    "These lines are hidden from main output and shown as clickable chips "
    "in a 'Sources' bar below your response. Use the same N to reference "
    "the source inline as [N]. Only emit CITE tags when you have a real URL.]"
)
cli.system_prompt = (cli.system_prompt or "") + _cite_hint
```

Placement: after the footnote hint, before end of system prompt assembly.

---

## 9. CSS — `hermes.tcss`

Declare variables (required — Textual raises on undeclared `$var` at parse time):

```css
/* Citation chip colors */
$cite-chip-bg: #1a2030;
$cite-chip-fg: #8899bb;
```

Also add `SourcesBar` container rule:

```css
SourcesBar {
    margin-top: 1;
}
```

---

## 10. Theme Variables

**`hermes_cli/tui/theme_manager.py`** — add to `COMPONENT_VAR_DEFAULTS`:

```python
"cite-chip-bg": "#1a2030",
"cite-chip-fg": "#8899bb",
```

---

## 11. ReasoningFlowEngine Mirror

`ReasoningFlowEngine` subclasses `ResponseFlowEngine` but does NOT call
`super().__init__()` — it manually initialises all attrs. Add the three cite
attrs after the `_footnote_*` attrs block in `ReasoningFlowEngine.__init__`:

```python
# Citations — mirrored from ResponseFlowEngine.__init__
# Gated on BOTH _citations_enabled AND _reasoning_rich_prose
_rp = getattr(panel.app, "_reasoning_rich_prose", True)
self._cite_entries: dict[int, tuple[str, str]] = {}
self._cite_order: list[int] = []
self._citations_enabled: bool = getattr(panel.app, "_citations_enabled", True) and _rp
```

`_mount_sources_bar()` is inherited from `ResponseFlowEngine` unchanged —
`self._panel` for `ReasoningFlowEngine` is the `ReasoningPanel`, so `SourcesBar`
mounts below the reasoning panel when sources appear and both flags are on.

**Footnotes in reasoning** — the existing no-op `_render_footnote_section`
override must be updated to respect `_reasoning_rich_prose`:

```python
def _render_footnote_section(self) -> None:
    if not getattr(self._panel.app, "_reasoning_rich_prose", True):
        return
    super()._render_footnote_section()
```

Note: `_footnote_defs` still accumulates entries during streaming even when the
flag is off (no detection bypass for performance). This is acceptable — the dict
is small and cleared by `flush()` regardless.

With `reasoning_rich_prose=True` (default): both footnotes and citations work in
reasoning output.  
With `False`: reasoning panel stays clean — no footnotes, no citation chips.

---

## 12. Test Plan — `tests/tui/test_citations.py` (~25 tests)

### Regex / parsing (5)

- `test_cite_re_full_match` — `[CITE:1 Title \u2014 https://example.com]` → groups (1, "Title", "https://example.com")
- `test_cite_re_multi_word_title` — title with spaces is captured intact
- `test_cite_re_no_match_missing_url` — `[CITE:1 No URL here]` → no match
- `test_cite_re_no_match_bad_scheme` — `[CITE:1 X \u2014 ftp://x.com]` → no match (ftp not captured)
- `test_cite_re_no_match_partial_brackets` — `CITE:1 X \u2014 https://x.com` (no brackets) → no match

### Domain extraction (3)

- `test_extract_domain_strips_www` — `https://www.openai.com/page` → `"openai.com"`
- `test_extract_domain_no_www` — `https://anthropic.com` → `"anthropic.com"`
- `test_extract_domain_fallback_on_bad_url` — `"notaurl"` → first 30 chars

### Detection and suppression in engine (5)

- `test_cite_line_suppressed_from_prose` — cite line not emitted to prose log
- `test_cite_collected_in_entries` — after processing, `_cite_entries[1] == ("T", "https://x.com")`
- `test_cite_order_tracked` — entries 3, 1, 2 in emit order → `_cite_order == [3, 1, 2]`
- `test_duplicate_n_uses_last` — two `[CITE:1 ...]` lines → second value wins; order unchanged
- `test_cite_inside_fence_not_suppressed` — engine in `IN_CODE` state → line goes to SCB, not collected

### SourcesBar widget (5)

- `test_sources_bar_composes_chips` — widget with 2 entries → 2 Button children
- `test_chip_label_format` — entry `(1, "OpenAI Research", "https://openai.com/r")` → label `"[1] openai.com \u2014 OpenAI Research"`
- `test_chip_label_title_truncated` — title 50 chars → truncated to 40 + "…"
- `test_chip_click_calls_xdg_open` — mock subprocess.Popen; click chip → called with `["xdg-open", url]`
- `test_chip_unknown_url_ignored` — button with unknown id → no crash

### End-of-turn integration (7)

- `test_flush_mounts_sources_bar` — engine processes cite line, flush() → `SourcesBar` mounted on panel
- `test_flush_no_bar_when_no_cites` — no cite lines → no SourcesBar mounted
- `test_flush_clears_cite_state` — after flush, `_cite_entries` and `_cite_order` are empty
- `test_reasoning_engine_citations_when_flag_on` — `ReasoningFlowEngine` with `_reasoning_rich_prose=True` processes cite line → suppressed, `SourcesBar` mounted on `ReasoningPanel` at flush
- `test_reasoning_engine_citations_flag_off` — `_reasoning_rich_prose=False` → cite line passes through unchanged, no bar mounted
- `test_reasoning_engine_footnotes_flag_on` — `_reasoning_rich_prose=True` → `_render_footnote_section` delegates to super (footnote rendered)
- `test_reasoning_engine_footnotes_flag_off` — `_reasoning_rich_prose=False` → `_render_footnote_section` is no-op

---

## 13. Implementation Checklist

1. `_CITE_RE` (using `\u2014`) at module level in `response_flow.py`.
2. `ResponseFlowEngine.__init__` — add three cite attrs (after `_footnote_*` attrs).
3. `ResponseFlowEngine.process_line()` — cite detection after footnote check, before fence check.
4. `ResponseFlowEngine.flush()` — `_mount_sources_bar()` call + clear (entries captured before clear).
5. `ResponseFlowEngine._mount_sources_bar()` — `call_after_refresh` pattern (NOT `call_from_thread`).
6. `ReasoningFlowEngine.__init__` — mirror three attrs after `_footnote_*` block; `_citations_enabled` gated by `_citations_enabled and _reasoning_rich_prose`.
7. `ReasoningFlowEngine._render_footnote_section()` — override: no-op when `_reasoning_rich_prose=False`; delegate to `super()` when `True`. Use `self._panel.app` (not `panel.app`).
8. `_extract_domain()` + `_truncate()` as module-level functions in `widgets.py`.
9. `SourcesBar(Widget)` in `widgets.py` — `_urls` dict built in `__init__`, not `compose()`.
10. `DEFAULT_CONFIG["display"]["citations"] = True` in `config.py`.
11. `DEFAULT_CONFIG["display"]["reasoning_rich_prose"] = True` in `config.py`.
12. `app._citations_enabled` + `app._reasoning_rich_prose` wiring in `cli.py` — both fallbacks `True`.
13. System prompt hint in `cli.py` (citations-gated + TUI-mode-gated).
14. `$cite-chip-bg` + `$cite-chip-fg` declared in `hermes.tcss`.
15. `SourcesBar` CSS in `hermes.tcss`.
16. `COMPONENT_VAR_DEFAULTS` additions in `theme_manager.py`.
17. Tests in `tests/tui/test_citations.py` (25 tests).
18. Update tui-development skill.
19. Update `tui-footnotes-citations-spec.md` §7.3 to reflect `_reasoning_rich_prose` flag (retroactive doc fix).
