# Sub-spec C — ResultSummary Parsers (8 categories)

**Status:** Draft 1 — 2026-04-19
**Parent:** `tui-tool-panel-v4-spec.md`
**Blocks phase:** P4 (ResultSummary v2 — chips, actions, artifacts).
**Depends on:** sub-spec A §3 (`ToolComplete` event), §5 (`error_kind`), §7.2 (retry matrix), §10 (export schema). Sub-spec B (ToolSpec / category).
**Elaborates:** v4 §4 (ResultSummary v2), §2 (header chips), §16.5–§16.7, §16.14–§16.15, §16.21, §13.5.

**Consumer:** overlay (sub-spec E) renders `ResultSummary.chips / actions / artifacts` read-only. Widget tree changes are **not** in scope here; sub-spec C defines only the data artifact produced on `ToolComplete`.

---

## §0 v3 post-mortem — MANDATORY review criterion (quoted verbatim from v4 §13.5)

> Attach this to every sub-spec review prompt and every phase-impl prompt. A sub-spec or PR that drifts toward any of these patterns must be rejected, not patched.
>
> **What v3 got wrong (why it was reverted):**
>
> 1. **ToolAccent left rail.** A permanent 2-cell colored rail to the left of every tool panel. Looked noisy in dense turns, stole horizontal budget, duplicated information already in the icon. v4 bans rails; category color lives in icon + optional MCP chip only.
> 2. **TurnPhase state machine.** A global reactive sequencing tool lifecycle across the turn (PREPARING → TOOLS → RESPONDING → DONE). Produced cascading re-renders, scroll jank, and coupling between unrelated widgets. v4 bans global phase reactives; every tool panel owns its own lifecycle.
> 3. **ResultPill chrome.** A large pill widget under each tool summarizing the result with icon + chip + actions — dominated the visual weight of the panel more than the actual output. v4 keeps a single compact line (hero chip + actions row) and hides everything behind focus/hover.
> 4. **Mandatory Header/Body/Footer three-widget tree.** Every tool always mounted three children even when the body was 1 line. Inflated layout cost and broke snapshot parity. v4 mounts optional widgets lazily on first use.
> 5. **Reparenting tool panels mid-turn.** v3's grouping moved panels between containers during streaming. Produced layout thrash, focus loss, scroll jumps. v4 only permits reparenting in one place (ToolGroup creation at the moment of grouping, never mid-stream), and only behind a spike gate (§16.9).
> 6. **Big-bang landing.** v3 shipped all visual changes together; regressions were hard to isolate. v4 ships one behavior change per phase behind an independent config flag.
>
> **Reviewer heuristic:** if a sub-spec proposes a new persistent chrome widget, a turn-level reactive, a cross-panel coupling, or a reparenting path that isn't §16.9 — reject it.

**Reviewer heuristic for sub-spec C specifically:** reject any parser that mounts widgets, reads DOM state, mutates shared registries, or produces a wrapper object with methods instead of data. Parsers are **pure functions**: `(ToolComplete, ToolSpec) → ResultSummary`.

---

## §1 Scope

**In:** per-category result-to-`ResultSummary` transformation; chip typing taxonomy; hero-chip composition priority; artifact URI detection; error-row content; retry availability; `[edit cmd]` content; `mcp_result` parser (new).

**Out:** widget mounting / rendering (overlay E, P4 impl), classification (B), event bus (A), grouping (D), actions implementation — only action **availability + labels** are fixed here.

### §1.1 Entry points

```python
def parse(event: ToolComplete, spec: ToolSpec) -> ResultSummary: ...
```

Dispatch by `spec.category`:

| Category | Parser              |
|----------|---------------------|
| FILE     | `file_result`       |
| SHELL    | `shell_result`      |
| CODE     | `code_result`       |
| SEARCH   | `search_result`     |
| WEB      | `web_result`        |
| AGENT    | `agent_result`      |
| MCP      | `mcp_result`        |
| UNKNOWN  | `generic_result`    |

No custom-registered parsers in v4. Deferred to post-v4.

### §1.2 Purity / thread rules

- Stateless. No I/O. No clock. No regex compile outside module scope.
- Safe to call from any thread (overlay may call on export).
- Byte caps: `raw_result` is truncated to 64 KiB before parsing (upstream in orchestrator already caps at 2 MiB for safety; parsers themselves defensively truncate).

---

## §2 ResultSummary schema — FINAL

> **Review (sonnet iter-1):** Three type aliases (`ChipKind`, `ChipTone`, `ActionKind`, `ArtifactKind`) are referenced in the dataclass signatures but never defined in this spec. Impl cannot determine whether these are `Literal[...]` unions or plain `str`. Fixed inline below.
>
> **Review (sonnet iter-1):** `primary: str | None` intentionally diverges from v4 §4.1's `primary: Text | None`. This is the correct design for a pure parser (no Textual/Rich imports); renderer resolves styling. Added note to make the override explicit.

```python
# Type aliases — authoritative definitions for this sub-spec
ChipKind  = Literal["diff+","diff-","bytes","count","status","exit","mcp-source","mcp-error"]
ChipTone  = Literal["success","warning","error","neutral","accent"]
ActionKind = Literal["copy_err","retry","edit_cmd","open_first","copy_paths",
                     "copy_body","copy_json","open_url","reconnect"]
ArtifactKind = Literal["file","url","image"]

@dataclass(frozen=True, slots=True)
class Chip:
    text: str            # pre-formatted glyph-free text, e.g. "+12" or "200 OK"
    kind: ChipKind       # see §2.1
    tone: ChipTone = "neutral"

@dataclass(frozen=True, slots=True)
class Action:
    label: str                      # "copy err"
    hotkey: str                     # single char — 'c', 'r', 'e', 'o'
    kind: ActionKind
    payload: str | None             # pre-computed string (stderr text, command text, url, JSON blob); None for actions that read artifacts at click time
    payload_truncated: bool = False # True when payload was cut to 64 KiB; renderer appends "(truncated)" to label

@dataclass(frozen=True, slots=True)
class Artifact:
    label: str           # "src/app.py" | "plot_1.png" | "https://…"
    path_or_url: str     # absolute resolved path OR full URL
    kind: ArtifactKind   # "file" | "url" | "image"

@dataclass(frozen=True, slots=True)
class ResultSummary:
    # NOTE: primary is str (not Rich Text) — parsers are pure; renderer resolves styling.
    # This intentionally overrides v4 §4.1 which used Text; the master spec is updated by C.
    primary: str | None              # hero chip cell, e.g. "✓ 6 lines". None → fallback to stats chips.
    exit_code: int | None
    chips: tuple[Chip, ...]          # header right-tail chips, in render order
    stderr_tail: str                 # last non-empty line of stderr, ≤80 chars
    actions: tuple[Action, ...]      # visible action row (order = render order)
    artifacts: tuple[Artifact, ...]  # produced paths/urls
    is_error: bool
    error_kind: str | None           # mirrors event.error_kind verbatim
```

All tuples (immutable) — ResultSummary is hashable and safely exportable.

### §2.1 Chip taxonomy

| kind         | tone     | example    | rendered style                  | emitted by                  |
|--------------|----------|------------|---------------------------------|-----------------------------|
| `diff+`      | success  | `+12`      | `bold $tool-file-accent`        | file (write/patch)          |
| `diff-`      | warning  | `-3`       | `bold $tool-file-accent-dim`    | file (write/patch)          |
| `bytes`      | neutral  | `4.2kb`    | `dim`                           | file (read), web            |
| `count`      | neutral  | `17 matches` | `dim`                         | search, mcp (`N results`)   |
| `status`     | success  | `200 OK`   | `bold $tool-web-accent`         | web                         |
| `status`     | error    | `404`      | `bold $error`                   | web                         |
| `exit`       | success  | `exit 0`   | `dim`                           | shell/code                  |
| `exit`       | error    | `exit 1`   | `bold $error`                   | shell/code                  |
| `mcp-source` | accent   | `mcp:github` | `$tool-mcp-accent`            | mcp (always on complete)    |
| `mcp-error`  | error    | `mcp · timeout` | `bold $error`              | mcp (on error_kind)         |

Tone→color mapping owned by TCSS variables — parsers only set `kind` + `tone`. Renderer (P4) resolves.

### §2.2 ActionKind → v4 §16.14 `[edit cmd]` payload

| ActionKind     | Label        | Hotkey | Payload source                         |
|----------------|--------------|--------|----------------------------------------|
| `copy_err`     | `copy err`   | `c`    | `stderr_tail` or last 2kb of raw       |
| `retry`        | `retry`      | `r`    | `None` (orch hook via A §7.1)          |
| `edit_cmd`     | `edit cmd`   | `e`    | see §6 per-category                    |
| `open_first`   | `open first` | `o`    | `artifacts[0].path_or_url`             |
| `copy_paths`   | `copy paths` | `p`    | `\n`.join(a.path_or_url for files)     |
| `copy_body`    | `copy body`  | `c`    | raw_result (truncated to 64 KiB)       |
| `copy_json`    | `copy json`  | `j`    | raw_result (MCP JSON)                  |
| `open_url`     | `open url`   | `o`    | artifacts[0].path_or_url (url)         |
| `reconnect`    | `reconnect`  | `R`    | `None` (mcp_reconnect hook)            |

Hotkey `c` is reused when `copy_err` is absent (non-error WEB/MCP rows where `copy body`/`copy json` is the primary copy action).

---

## §3 Per-category parsers

### §3.1 `file_result`

**Sources:**
- `spec.primary_result ∈ {"bytes","lines","diff"}`.
- `event.raw_result`: for read → full file bytes; for write/patch → unified diff or OK message.
- `event.is_error`, `error_kind`.

**Rules:**

| Case                             | primary             | chips                   | artifacts                         | actions (non-error)   |
|----------------------------------|---------------------|-------------------------|-----------------------------------|-----------------------|
| `read_file`, success             | `✓ {bytes}`         | `(bytes)`               | `[file: <path from args>]`        | `open first`, `copy body` |
| `read_file`, error               | `✗ error`           | `()`                    | `()`                              | `copy err`            |
| `write_file`/`patch`, success    | `✓ +{A} -{D}`       | `(diff+ +A, diff- -D)`  | `[file: <path>]`                  | `open first`          |
| `write_file`/`patch`, no changes | `✓ no changes`      | `()`                    | `()`                              | `open first`          |
| `write_file`/`patch`, error      | `✗ error`           | `()`                    | `()`                              | `copy err`            |

**Retry:** FILE is **not** retryable (v4 §16.13 / A §7.2). `retry` omitted. `edit cmd` omitted.

**Diff parsing:** scan `raw_result` for `^[+-]` hunk lines (skip `+++ ` / `--- ` headers). `A` = count of `+` lines, `D` = count of `-` lines. If neither found and result non-empty, fall back to `✓ wrote {N} lines` with one `count` chip.

**Example I/O:**

```
raw_result:
--- a/foo.py
+++ b/foo.py
@@ -1,3 +1,4 @@
 import os
-import sys
+import sys
+import asyncio
 x = 1
```
→ `ResultSummary(primary="✓ +2 -1", chips=(Chip("+2","diff+","success"), Chip("-1","diff-","warning")), artifacts=(Artifact("foo.py","/abs/foo.py","file"),), is_error=False)`

### §3.2 `shell_result`

| Case                        | primary             | chips                              | actions                                              |
|-----------------------------|---------------------|------------------------------------|------------------------------------------------------|
| `exit_code == 0`            | `✓ {N} lines`       | `(exit:exit 0 suppressed)`         | `copy body` (focus/hover)                            |
| `exit_code != 0`            | `✗ exit {code}`     | `(exit:exit {code} error)`         | `copy err`, `retry`, `edit cmd` (**always visible**) |
| `error_kind == "timeout"`   | `✗ timeout`         | `(exit:timeout error)`             | `copy err`, `retry`, `edit cmd`                      |

`N` = count of non-empty stdout lines (post-ANSI-strip). `stderr_tail` = last non-empty line of combined stream, ≤80 chars.

**`edit cmd` payload:** `args.command` or `args.cmd` verbatim (no quoting).

**Artifacts:** none for shell (paths mentioned in output are not auto-linkified; v4 §4.4 limits artifacts to tool-emitted).

**Example:**

```
args = {"command": "pytest tests/failing.py"}
event.exit_code = 1
raw_result = "... FAILED tests/failing.py::test_it\nassert 1 == 2\n"
```
→ `primary="✗ exit 1"`, `chips=(Chip("exit 1","exit","error"),)`, `stderr_tail="assert 1 == 2"`, `actions=(Action("copy err","c","copy_err",stderr_tail), Action("retry","r","retry",None), Action("edit cmd","e","edit_cmd","pytest tests/failing.py"))`, `is_error=True`.

### §3.3 `code_result` (execute_code)

Behaves like `shell_result` with three differences:
- `primary` on success: `✓ {duration_ms}ms · stdout {N} lines` (v4 §16.7; `duration_ms` from event).
- `edit cmd` payload: `args.code` verbatim (multiline retained).
- Artifacts: scan `raw_result` for `MEDIA:` lines (existing hermes convention `MEDIA: <path>`) → `Artifact(label=basename, path_or_url=abs, kind="image" if ext ∈ {png,jpg,gif,svg,webp} else "file")`.

**Retry** wired (CODE in A §7.2).

### §3.4 `search_result`

Covers grep / glob / search_files / web_search.

**Rules:**

| Sub-case         | primary                          | chips                                    | artifacts                                 |
|------------------|----------------------------------|------------------------------------------|-------------------------------------------|
| grep/glob/files  | `✓ {M} matches · {F} files`      | `(count: "{M} matches")`                 | up to 5 distinct file paths (kind=file)   |
| web_search       | `✓ {M} results`                  | `(count: "{M} results")`                 | up to 5 urls (kind=url)                   |
| zero results     | `✓ 0 matches`                    | `()`                                     | `()`                                      |
| error            | `✗ error`                        | `()`                                     | `()`                                      |

**`F` (file count) derivation** (v4 §16.7): split each result line on `:`; take prefix if prefix looks like a path (matches `^[\w./_-]+\.[\w]+$` or starts with `/` or `./`); distinct set size. If no line matches, `F` = 0 and the `· F files` suffix is omitted.

**Actions:** `open first` (o), `copy paths` (p). `edit cmd` wired for SEARCH (payload: `args.query` or `args.pattern` bare).

> **Review (sonnet iter-1):** v4 §16.14 specifies only `args.query` for SEARCH `[edit cmd]`. The `args.pattern` fallback is a reasonable extension for grep-style tools but is not in §16.14. This sub-spec extends §16.14 — noted explicitly so the impl is not surprised. NEEDS-AUTHOR to either update §16.14 or accept this as a C extension.

**`copy_paths` payload:** `"\n".join(a.path_or_url for a in artifacts if a.kind=="file")`. Empty set → action hidden.

**Example:**

```
raw_result =
src/tui/app.py:124: # TODO move this
src/tui/widgets.py:88: # TODO: adopt theme
src/tui/widgets.py:312: # TODO wrap=True
... 14 more
```
→ `primary="✓ 17 matches · 2 files"` (2 distinct files), `artifacts=(Artifact("src/tui/app.py",…,"file"), Artifact("src/tui/widgets.py",…,"file"))`, `actions=(open_first, copy_paths, edit_cmd="TODO")`.

### §3.5 `web_result`

**Status extraction:** orchestrator should forward `last_status` on `ToolStreamProgress`; completed event has authoritative `exit_code` and `error_kind`. Parser reads:
1. `event.raw_result` is dict-or-str; if dict with `status_code`/`content_length` fields, use them.
2. Else scan str prefix for `^HTTP/\d\.\d (\d{3}) (.+)$` and `Content-Length: (\d+)` headers.
3. Else size = `len(raw_str)` bytes.

| Case                              | primary                    | chips                                      |
|-----------------------------------|----------------------------|--------------------------------------------|
| 2xx                               | `✓ {code} {reason} · {sz}` | `(status success, bytes)`                  |
| 3xx                               | `✓ {code} {reason} · {sz}` | `(status neutral, bytes)`                  |
| 4xx/5xx                           | `✗ {code} {reason}`        | `(status error)`                           |
| `error_kind == "timeout"`         | `✗ timeout`                | `(status error text="timeout")`            |
| `error_kind == "auth"`            | `✗ auth · {code}`          | `(status error)`                           |

**Artifacts:** always `[Artifact(label=url_host, path_or_url=args.url, kind="url")]`.

**Actions:** `open url` (o), `copy body` (c). On error: `copy err`, `retry`, `edit cmd` (payload: `args.url` bare).

**Example:**

```
args = {"url": "https://api.github.com/repos/foo/bar"}
event.raw_result = "HTTP/1.1 200 OK\r\nContent-Length: 14540\r\n\r\n{...json...}"
```
→ `primary="✓ 200 OK · 14.2kb"`, `chips=(Chip("200 OK","status","success"), Chip("14.2kb","bytes","neutral"))`, `artifacts=(Artifact("api.github.com","https://api.github.com/repos/foo/bar","url"),)`, `actions=(open_url, copy_body)`.

### §3.6 `agent_result`

Intentionally quiet (v4 §0.11).

- `primary = None` (no hero chip ever).
- `chips = ()`.
- `actions = ()`  (no copy, no retry; AGENT not retryable per A §7.2).
- `artifacts = ()`.
- `is_error` set iff `event.is_error`; in that case `primary = "✗ error"` and `actions = (copy_err,)`.

### §3.7 `generic_result`

Fallback for UNKNOWN category.

- `primary = "✓" if not is_error else "✗ error"`.
- `chips = ()`.
- `actions = (copy_body,)` on success; `(copy_err,)` on error.
- No artifacts.
- `stderr_tail = _last_nonempty_line(raw_result)` when error.

### §3.8 `mcp_result` (NEW)

**Input contract:** MCP response body is JSON with at minimum:
```json
{
  "isError": false,
  "content": [{"type":"text","text":"..."} , {"type":"resource","resource":{"uri":"file:///…"}}]
}
```
Parser reads the dict. If `event.raw_result` is str, attempt `json.loads`; on failure, treat whole thing as text content and `isError=event.is_error`.

**Rules:**

| Case                              | primary                       | chips                                                  |
|-----------------------------------|-------------------------------|--------------------------------------------------------|
| success, content items = N ≥ 2    | `✓ {N} results`               | `(count, mcp-source "mcp:{server}")`                   |
| success, content items = 1 (text) | `✓ done`                      | `(mcp-source "mcp:{server}")`                          |
| success, content items = 0        | `✓ empty`                     | `(mcp-source,)`                                        |
| `isError` true, exception         | `✗ error`                     | `(mcp-source, mcp-error "mcp · error")`                |
| `error_kind == "timeout"`         | `✗ mcp · timeout · {server}`  | `(mcp-error "mcp · timeout")`                          |
| `error_kind == "auth"`            | `✗ mcp · auth · {server}`     | `(mcp-error "mcp · auth")`                             |
| `error_kind == "disconnect"`      | `✗ mcp · disconnected · {srv}`| `(mcp-error "mcp · disconnected")`                     |

**`server` source:** `spec.provenance` parsed per v4 §16.5 (`"mcp:{server}"`); fallback: `event.name` pattern `mcp__{server}__{tool}`.

**Content text extraction:** concatenate all `content[i].text` (type=="text") joined by `\n\n`; take first 3 lines for body-preview — **but parser does not mount body**; it just sets `primary` correctly. Body rendering is overlay/renderer concern.

**Artifacts:** iterate `content` items and extract by `type`:

| `content[i].type` | URI source | Classification |
|---|---|---|
| `"resource"` | `content[i].resource.uri` (MCP 2024-11 §resource-content) | `file://…` → kind=`file`; `http(s)://…` → kind=`url`; other → kind=`file` |
| `"image"` | reconstruct `data:image/{mimeType};base64,{content[i].data}` | kind=`image`, label=`"inline image {i}"`. Writing base64 to `./.hermes/mcp_cache/{tool_call_id}_{i}.png` deferred to P4 impl; parser sets `path_or_url = data_uri` and renderer handles. |
| `"text"` | (no artifact — text goes to body-preview) | skipped |
| `"file"` (non-standard extension) | `content[i].resource.uri` if present, else skip | same as `"resource"` |

`resource.uri` is always a string; `content[i].data` is a base64 string per MCP spec. Never read `data.uri` — that key does not exist in the MCP 2024-11 spec.

- Any URI scheme not listed → kind=`file`, label=uri stripped of scheme.
- `file://` → `path_or_url = uri.removeprefix("file://")`, label=`os.path.basename(path_or_url)`.
- `http(s)://` → kind=`url`, label=host portion only.

Top 5 artifacts kept; beyond that, renderer adds `[+N more]` overflow chip (v4 §14 open question; parser truncates at 5).

**Actions:**
- Success: `copy json` (j payload = raw JSON), `open first` iff artifacts, `copy paths` iff artifacts has ≥2 files.
- Error (`disconnect` | `auth`): `reconnect` (R) + `copy err`.
- Error (`timeout` | `exception`): `copy err`, `retry` (MCP retryable per A §7.2 iff server connected).
- `edit cmd` hidden for MCP (v4 §16.14).

**Example:**

```
spec.provenance = "mcp:github"
event.raw_result (dict) = {
  "isError": false,
  "content": [
    {"type":"text","text":"python-sandbox (⭐ 1.2k) — sandboxed python exec"},
    {"type":"text","text":"py-sandbox    (⭐ 340)  — yet another sandbox"},
    {"type":"text","text":"sandboxie     (⭐ 88)   — win32 sandbox"}
  ]
}
```
→ `primary="✓ 3 results"`, `chips=(Chip("3 results","count","neutral"), Chip("mcp:github","mcp-source","accent"))`, `artifacts=()`, `actions=(copy_json,)`, `is_error=False`.

---

## §4 Hero chip priority

When a parser would set `primary` but multiple candidates exist, apply this **priority** (first match wins):

> **Review (sonnet iter-1):** Priority rule #8 (`primary_result == "none"`) fires before rule #9 (MCP category). An unclassified MCP ToolSpec would have `primary_result="none"` (inherited from AGENT/UNKNOWN defaults), causing rule #8 to return `None` and rule #9 to be unreachable. Fix: rule #8 adds an explicit `category != MCP` guard. Fixed inline below.

| # | Condition                                             | Format                         |
|---|-------------------------------------------------------|--------------------------------|
| 1 | `is_error and error_kind in {timeout,auth,disconnect}`| `✗ {error_kind} [· {server}]`  |
| 2 | `is_error` (exception)                                | `✗ exit {code}` if code else `✗ error` |
| 3 | `primary_result == "diff"` and A+D > 0                | `✓ +{A} -{D}`                  |
| 4 | `primary_result == "matches"` and M > 0               | `✓ {M} matches [· {F} files]`  |
| 5 | `primary_result == "status"` (web)                    | `✓ {code} {reason} · {sz}`     |
| 6 | `primary_result == "bytes"`                           | `✓ {humanize bytes}`           |
| 7 | `primary_result == "lines"`                           | `✓ {N} lines`                  |
| 8 | `primary_result == "none"` **and `category != MCP`** (agent/unknown) | `None` |
| 9 | MCP category                                          | §3.8 rules                     |
| 10| fallback                                              | `✓` or `✗ error`               |

**`display.result_hero = false`** → parser STILL produces `primary` (for overlay export); header just falls back to `chips` for rendering (v4 §4.2, §16.2). The **data** is unconditional; the **render** is flag-gated.

### §4.1 Byte/lines humanization

| Bytes        | Rendered  |
|--------------|-----------|
| < 1024       | `{N}b`    |
| < 1024²      | `{N.N}kb` |
| < 1024³      | `{N.N}mb` |
| else         | `{N.N}gb` |

Decimals: 1 place for kb/mb/gb, 0 places for `b`. Round-half-to-even.

---

## §5 Error-row rendering (data rules)

Widget (`ErrorActionRow`) is owned by P4; this sub-spec specifies **what it contains**.

When `ResultSummary.is_error == True`:
- `stderr_tail` rendered as one dim line immediately above the action row (≤80 chars, ellipsized).
- `primary` chip replaces the stats chip in header (unconditional on error — ignores `result_hero` flag per v4 §16.6).
- Action row contents = `actions` tuple in order, rendered as `[label]` chips. Always visible on error (v4 §16.6), never gated by focus/hover.
- `error_kind` surfaces an **additional** inline chip in the action row when MCP: `[mcp · {kind}]` with `mcp-error` tone — purely cosmetic (not an Action).

Non-error focus/hover rows: `actions` is populated but widget's `display` toggles; parser output unchanged.

---

## §6 Actions per category — authoritative table

Reconciles v4 §16.13 (retry matrix) + §16.14 (edit cmd) + A §7.2.

| Category | Success actions              | Error actions                                          | `[edit cmd]` payload |
|----------|------------------------------|--------------------------------------------------------|----------------------|
| FILE     | `open_first`, `copy_body`    | `copy_err`                                             | — (hidden)           |
| SHELL    | `copy_body` (focus only)     | `copy_err`, `retry`, `edit_cmd`                        | `args.command`       |
| CODE     | `copy_body` (focus only)     | `copy_err`, `retry`, `edit_cmd`                        | `args.code`          |
| SEARCH   | `open_first`, `copy_paths`, `edit_cmd` (focus only) | `copy_err`, `retry`, `edit_cmd` | `args.query` or `args.pattern` |
| WEB      | `open_url`, `copy_body`      | `copy_err`, `retry`, `edit_cmd`                        | `args.url`           |
| AGENT    | —                            | `copy_err`                                             | — (hidden)           |
| MCP      | `copy_json`, `open_first?`, `copy_paths?` | `copy_err`, `retry` (if connected), `reconnect` (if disconnect/auth) | — (hidden per §16.14) |
| UNKNOWN  | `copy_body`                  | `copy_err`                                             | — (hidden)           |

Hotkey collisions resolved at render time: if `copy_err` and `copy_body` both present (impossible here, reserved for future), `c` binds to `copy_err`.

---

## §7 Artifacts — URI detection

### §7.1 Local paths

Absolute path resolution: if path starts with `/`, keep as-is. Relative → join with `ctx.start.cwd or os.getcwd()`.

**`cwd` sourcing — RESOLVED:** Sub-spec A §3 `ToolStart` now has `cwd: str | None = None` (added 2026-04-19, author pass). Parsers receive `ToolStart` alongside `ToolComplete` via the `ParseContext` struct:

```python
@dataclass(frozen=True)
class ParseContext:
    complete: ToolComplete
    start: ToolStart          # for cwd + args; always present (guaranteed by §9.3 ordering)
    spec: ToolSpec             # from registry; always present
```

`cwd = ctx.start.cwd or os.getcwd()` is the canonical resolution. Parsers accept `ParseContext`, not raw events.

**Windows path scope:** `C:\…` / `C:/…` paths from remote Windows MCP servers are **out of scope for v4** — hermes runs on Linux/WSL; all native tools emit POSIX paths. Windows path normalization is post-v4. The `search_result` regex remains `^[\w./_-]+\.[\w]+$` (POSIX only); backslash paths fall through to `other_scheme` artifact classification harmlessly.

Validation: do **not** stat the file; emission is purely textual. Missing-file handling is renderer's concern (OSC8 open will fail silently; acceptable).

### §7.2 URLs

Pattern: `^https?://` with standard host. Label = host (`urlparse(url).hostname` or first 40 chars).

### §7.3 MCP resource URIs

Per §3.8 MCP rules. Kind mapping:

| Scheme / type        | ArtifactKind |
|----------------------|--------------|
| `file://`            | `file`       |
| `http(s)://`         | `url`        |
| `data:image/…`       | `image`      |
| MIME starts `image/` | `image`      |
| other                | `file`       |

### §7.4 Cap

Top 5 artifacts per ResultSummary. Overflow marker is renderer concern (v4 §14 OQ; parser output stays truncated with no marker).

---

## §8 Testing outline (~30 tests)

Target file: `tests/tui/test_result_summary_v2.py`.

### §8.1 Schema & dispatch (4)

1. `ResultSummary` frozen + hashable.
2. `get_parser("file_result")` returns `file_result`; unknown → `generic_result`.
3. Parser dispatch by `spec.category` (all 8 categories).
4. `parse()` returns `is_error=True, error_kind="timeout"` when event has it regardless of category.

### §8.2 file_result (4)

5. read_file success → `primary="✓ 4.2kb"`, artifact = args.path.
6. write_file with diff → `primary="✓ +12 -3"`, two diff chips.
7. write_file no-op → `primary="✓ no changes"`, no chips.
8. read_file error → no artifact, copy_err action, no retry.

### §8.3 shell_result (3)

9. exit 0 → `✓ {N} lines`, no error actions.
10. exit 1 → `✗ exit 1`, three actions, `edit_cmd` payload = command.
11. timeout error_kind → `primary="✗ timeout"`, stderr_tail preserved.

### §8.4 code_result (2)

12. success with MEDIA lines → image artifacts emitted.
13. `edit_cmd` payload = multi-line code verbatim.

### §8.5 search_result (4)

14. grep 17 matches 2 files → `primary="✓ 17 matches · 2 files"`, 2 file artifacts.
15. zero matches → `✓ 0 matches`, no artifacts.
16. web_search → artifacts kind=url.
17. `copy_paths` payload = newline-joined file paths.

### §8.6 web_result (3)

18. 200 OK → status success chip, bytes chip, open_url action.
19. 404 → `primary="✗ 404 Not Found"`, status error chip.
20. error_kind auth → `primary="✗ auth · 401"`.

### §8.7 agent_result / generic_result (2)

21. agent success → `primary=None`, empty chips/actions/artifacts.
22. generic error → copy_err only.

### §8.8 mcp_result (6)

23. success N=3 content items → `primary="✓ 3 results"`, mcp-source chip.
24. single text content → `primary="✓ done"`.
25. isError true → `✗ error`, mcp-source + mcp-error chips.
26. error_kind=disconnect → `reconnect` action present, no retry.
27. resource URIs → artifacts with correct kind (file/url/image).
28. `provenance` parses server name (`"mcp:github"` → `github`); malformed → server name falls back to event.name parse.

### §8.9 Hero priority (2)

29. FILE diff primary_result dominates even if byte count known.
30. Error hero always shown regardless of `result_hero` flag (parser-level data unconditional).

---

## §9 Open questions

1. **`copy body` size cap.** Parser truncates payload at 64 KiB; OSC52 has its own ~100 KiB cap. Parser cap is authoritative. `payload_truncated: bool = False` is now in §2 Action schema (author pass). **Call-site rule (mandatory):** any parser that truncates a payload to 64 KiB MUST construct the Action with `payload_truncated=True`. Specifically: `copy_body` when `len(raw_result) > 65536`, and `copy_err` when `stderr_tail` was trimmed from a longer stderr. Impl must not rely on `payload_truncated` defaulting to `False` — the parsers must set it explicitly when truncation occurs.
   > **Review (sonnet iter-1):** NEEDS-AUTHOR — `payload_truncated` field accepted into §2. RESOLVED.
   > **Review (sonnet iter-2):** FIXED-INLINE — call-site rule added above. No parser in §3.x was setting `payload_truncated=True`; field was dead code. Rule now mandates it.
2. **`data:image/…` persistence.** §3.8 defers writing base64 images to `./.hermes/mcp_cache/`. Owner: P4 impl or sub-spec E? *Proposal:* E, since overlay is the one that needs to open images.
3. **`search_result` file-count heuristic.** Regex `^[\w./_-]+\.[\w]+$` rejects paths without extensions (e.g. `Makefile`). Tighten? *Proposal:* also accept bare basenames that contain `/`; validate in tests.
4. **Non-MCP `mcp-source` chip.** If `spec.provenance` is set for a non-MCP tool (future `plugin:…` per A §16.5), should `mcp_result`-style provenance chip render elsewhere? *Proposal:* no — other categories emit no provenance chip in v4; reconsider when plugin provenance ships.
5. **Artifact sort order.** File artifacts from grep are emitted in result-line order. Should we sort by frequency (most-matched file first)? *Proposal:* order-of-appearance; frequency is already implicit in grep ranking.
6. **Retry under `is_error and error_kind == "disconnect"` for non-MCP.** Only MCP disconnect triggers `reconnect` action; for WEB disconnect (rare), do we want a reconnect-like affordance? *Proposal:* no — WEB retry is sufficient.

---

**END sub-spec C.**

---

## Sonnet Review — Iter 1

**Reviewer:** claude-sonnet-4-6 | **Date:** 2026-04-19 | **Target:** 0 issues in ≤3 iterations

### Issues found

1. **[FIXED-INLINE] §2 — Type aliases undefined (`ChipKind`, `ChipTone`, `ActionKind`, `ArtifactKind`)**
   The schema referenced four type aliases that were never defined anywhere in the spec. An implementer could not determine whether these are `Literal` unions, `str`, or enums. All four are now defined inline as `Literal` unions above the dataclasses in §2.

2. **[FIXED-INLINE] §2 — `primary: str | None` vs v4 §4.1 `primary: Text | None`**
   The master spec §4.1 typed `primary` as `Text | None` (Rich object). C upgrades this to `str | None` — correct for a pure parser — but without documenting the divergence. Implementers reading §4.1 first would use `Text`; implementers reading C first would use `str`. Added explicit note in §2 that C intentionally overrides §4.1 and the reason (purity, no Textual/Rich imports in parsers).

3. **[FIXED-INLINE] §4 — Hero chip priority rule #8 blocks rule #9 (MCP dead path)**
   Rule #8 fires on `primary_result == "none"`. Unclassified MCP tools have `primary_result="none"` (no ToolSpec field maps MCP to any other value at UNKNOWN fallback). This makes rule #9 (MCP category) unreachable for uncategorized MCP tools, silently producing `primary=None` instead of `"✓ done"` or `"✓ N results"`. Fixed inline: rule #8 now reads `primary_result == "none" and category != MCP`.

4. **[NEEDS-AUTHOR] §7.1 — `event.cwd` referenced but absent from A's `ToolComplete` event**
   §7.1 reads `event.cwd` for relative path resolution. Sub-spec A §3 defines `ToolComplete` with no `cwd` field. `ToolStart.args_partial` is not a reliable substitute. Either A must add `cwd: str | None` to `ToolStart`, or the resolution strategy must change (e.g. always `os.getcwd()`, or derive from `args["path"]` parent). Added review note inline. Action: author updates A §3 or changes C §7.1 resolution rule.

5. **[NEEDS-AUTHOR] §3.8 — `data.uri` for image content items is ambiguous**
   The MCP protocol places base64 image data in `content[i].data` (not a sub-field `.uri`). The `uri` field belongs to `resource` objects (`content[i].resource.uri`). The phrase "data.uri" is internally contradictory. The spec needs to distinguish: for `type=="resource"` → use `content[i].resource.uri`; for `type=="image"` → use `content[i].data` (base64) to reconstruct a `data:image/…` URI. Added review note inline.

6. **[NEEDS-AUTHOR] §9 OQ#1 — `payload_truncated` deferral risks API break at P4**
   The Action dataclass is `frozen=True, slots=True`. If `payload_truncated: bool` is added post-P4, it is a breaking change to all callsites that construct `Action(...)` positionally or without the field. Deferring until after P4 is riskier than accepting `payload_truncated: bool = False` now. Added review note inline. Recommend author accepts the field into §2 in the next draft.

7. **[FIXED-INLINE] §3.4 / §6 — `edit cmd` for SEARCH: `args.pattern` undocumented extension of §16.14**
   v4 §16.14 specifies `args.query` for SEARCH `[edit cmd]`. Sub-spec C adds `args.pattern` as a fallback (appropriate for grep-style tools) without noting the divergence. Not a correctness bug, but reviewers of §16.14 would see a mismatch. Added note inline flagging this as a C extension requiring either a §16.14 update or explicit acknowledgment.

8. **[OPEN-QUESTION-RESOLVED] Windows backslash paths in `search_result` heuristic**
   The prompt checklist asked whether the artifact URI detection handles Windows paths. §7.1 mentions drive-letter paths, but the `search_result` file-count regex `^[\w./_-]+\.[\w]+$` does not match backslash paths. On hermes' target environment (Linux/WSL), tools emit POSIX paths so this is **not a runtime blocker**. MCP tools on remote Windows hosts could produce backslash paths — added explicit scope note inline. Verdict: out-of-scope for v4; no fix required.

### Summary

- 3 issues fixed inline (type aliases, `primary` type note, MCP priority deadlock)
- 3 issues require author action before gate passes (cwd field in A, `data.uri` ambiguity, `payload_truncated` timing)
- 1 issue acknowledged with inline note (SEARCH edit cmd extension)
- 1 OQ resolved as out-of-scope (Windows paths)

**Gate status: NOT PASSED — 3 NEEDS-AUTHOR items block iter-2 author pass.**

---

## Sonnet Review — Iter 2

**Reviewer:** claude-sonnet-4-6 | **Date:** 2026-04-19 | **Target:** verify iter-1 NEEDS-AUTHOR fixes; check for new issues.

### Verification of author-pass fixes

| # | Item | Verdict |
|---|------|---------|
| A | `ParseContext` struct added | PASS — defined in §7.1; `frozen=True` dataclass; `spec: ToolSpec` from B (no circular import — B does not import C). Module ownership not named; acceptable since `parse()` dispatch table lives in `tool_result_parse.py` by spec convention. |
| B | MCP image/resource URI disambiguation (§3.8) | PASS — table now correctly routes `type=="resource"` → `content[i].resource.uri` and `type=="image"` → `content[i].data` (base64). `"file"` non-standard extension handled. "Never read `data.uri`" note present. |
| C | `payload_truncated: bool = False` in §2 `Action` | PASS — field is present in §2 schema. |
| D | `cwd` via `ctx.start.cwd` in §7.1 | PARTIAL — see issue #2 below. |
| E | Hero chip priority rule #8 guard (`category != MCP`) | PASS — guard present in §4 table row #8. |
| F | Retry matrix matches A §7.2 | PASS — SHELL/CODE/SEARCH/WEB/MCP yes; FILE/AGENT no. UNKNOWN absent from both (consistent). |
| G | §13.5 compliance | PASS — no v3 anti-patterns; all parsers are pure functions returning frozen dataclasses. |

### Issues found in iter 2

1. **[FIXED-INLINE] §7.1 — `start_event.cwd` residual in opening sentence**
   The `ParseContext` block (author pass) correctly uses `ctx.start.cwd`. However, the first sentence of §7.1 still read `start_event.cwd or os.getcwd()` — a stale reference to the pre-author-pass naming that no longer matches either the `ParseContext` struct or the `parse(ctx: ParseContext)` signature. Fixed inline to `ctx.start.cwd or os.getcwd()`.

2. **[FIXED-INLINE] §9 OQ#1 / §3.x — `payload_truncated` is dead code (no call site sets it True)**
   `payload_truncated: bool = False` was added to `Action` in §2 (correct), but no parser in §3.1–§3.8 ever constructed `Action(..., payload_truncated=True)`. The §2.2 table says `copy_body` payload is "truncated to 64 KiB" but gave no instruction to set the flag. Without a call site, the renderer's `"(truncated)"` label-append would never fire — the field would be permanently False at runtime. Fixed inline in §9 OQ#1: added an explicit mandatory call-site rule requiring parsers to set `payload_truncated=True` when `len(raw_result) > 65536` (for `copy_body`) or when `copy_err` payload is trimmed from a longer stderr.

### Summary

- 2 new issues found and fixed inline.
- All 3 iter-1 NEEDS-AUTHOR items confirmed resolved by author pass (cwd field in A §3, `data.uri` ambiguity §3.8, `payload_truncated` field §2).
- 0 remaining open issues.

**GATE PASSED — iter 2**
