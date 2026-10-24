# Sub-spec B — Classifier + TOOL_REGISTRY + MCP

**Status:** Draft 1 — 2026-04-19
**Parent:** `tui-tool-panel-v4-spec.md`
**Blocks phases:** P1 (Classifier v2 + MCP display). Feeds sub-spec C (ResultSummary parsers read `primary_result`), sub-spec A (consumes `MCPServerRegistered.tools[]`).
**Elaborates:** v4 §1.1, §1.2, §1.3, §1.4, §1.5, §9.1, §9.2, §16.3, §16.5, §16.11, §16.16, §16.22, §16.23.
**Consumes from A:** `MCPServerRegistered{server, icon_nf, icon_ascii, tools[]}` (A §3, §6.1). `ToolSpec.emit_heartbeat` is contributed here per A §4.4 and §14 Q3.

---

## §0 v3 post-mortem — MANDATORY review criterion (quoted verbatim from v4 §13.5)

A sub-spec or PR that drifts toward any of these patterns must be **rejected, not patched**:

1. **ToolAccent left rail.** A permanent 2-cell colored rail to the left of every tool panel. Looked noisy in dense turns, stole horizontal budget, duplicated information already in the icon. v4 bans rails; category color lives in icon + optional MCP chip only.
2. **TurnPhase state machine.** A global reactive sequencing tool lifecycle across the turn (PREPARING → TOOLS → RESPONDING → DONE). Produced cascading re-renders, scroll jank, and coupling between unrelated widgets. v4 bans global phase reactives; every tool panel owns its own lifecycle.
3. **ResultPill chrome.** A large pill widget under each tool summarizing the result with icon + chip + actions — dominated the visual weight of the panel more than the actual output. v4 keeps a single compact line (hero chip + actions row) and hides everything behind focus/hover.
4. **Mandatory Header/Body/Footer three-widget tree.** Every tool always mounted three children even when the body was 1 line. Inflated layout cost and broke snapshot parity. v4 mounts optional widgets lazily on first use.
5. **Reparenting tool panels mid-turn.** v3's grouping moved panels between containers during streaming. Produced layout thrash, focus loss, scroll jumps. v4 only permits reparenting in one place (ToolGroup creation at the moment of grouping, never mid-stream), and only behind a spike gate (§16.9).
6. **Big-bang landing.** v3 shipped all visual changes together; regressions were hard to isolate. v4 ships one behavior change per phase behind an independent config flag.

**Reviewer heuristic for B:** reject any classifier path that (a) couples ToolSpec resolution to cross-panel state, (b) mutates panels outside their own lifecycle, (c) introduces a "ToolPanelChrome" widget via spec registration, (d) requires the TUI to re-classify a tool after `ToolStart`, or (e) bundles schema changes behind no independent flag.

---

## §1 Scope

**In scope:**
- Final `ToolSpec` dataclass schema (all fields referenced anywhere in v4).
- `TOOL_REGISTRY` module-level dict + lookup precedence.
- Classification pipeline (name → MCP unwrap → arg-name → result-shape → fallback).
- `register_tool` / `register_mcp_server` plugin API.
- `ToolSpec.from_mcp_meta` converter for MCP tool metas.
- Icon registry + precedence (nerd-font → ascii → category default → MCP fallback).
- Migration from current hardcoded `_TOOL_CATEGORY` dict.
- Tool-name override table for MCP-wrapped tools shadowing native heuristics.

**Out of scope (delegated):**
- Body rendering / renderer selection → sub-spec C.
- Grouping / aggregate summaries → sub-spec D.
- `/tools` overlay presentation → sub-spec E.
- Event bus plumbing, `tool_call_id`, pending-event queue → sub-spec A.
- Retry / reconnect wiring → sub-spec A §7, §8.

---

## §2 `ToolSpec` — final schema

Elaborates v4 §1.1. This is the authoritative schema; every other v4 §§ field reference resolves here.

```python
# hermes_cli/tui/tool_category.py
from dataclasses import dataclass, field
from enum import Enum

@dataclass(frozen=True, slots=True)
class ToolSpec:
    # Identity
    name: str                              # canonical tool name (e.g. "read_file", "mcp__github__search_repositories")
    display_name: str | None = None        # header label override ("github.search_repositories"); None => derived
    category: "ToolCategory" = None        # required at construction; Enum default deferred to __post_init__-equivalent factory

    # Arg / result schema hints (consumed by header + microcopy + parsers)
    primary_arg: str | None = None         # "path" | "command" | "query" | "url" | "thought" | "description" | "task" | None
    primary_result: str = "none"           # "diff" | "lines" | "matches" | "status" | "bytes" | "results" | "done" | "none"

    # Icon (v4 §16.3 precedence)
    icon_nf: str = ""                      # nerd-font glyph; empty => fall through to category default
    icon_ascii: str = ""                   # ASCII fallback; empty => category ascii_fallback

    # Streaming
    streaming: bool = True                 # expects line-by-line body emission (drives StreamingToolBlock selection)
    emit_heartbeat: bool = False           # orchestrator emits 2s `still running` heartbeat (A §4.4)

    # Provenance
    provenance: str | None = None          # "<kind>:<source>" per v4 §16.5; "mcp:<server>" => persistent microcopy

    # Rendering flags (replace v2 per-tool attr hacks)
    render_header: bool = True             # False => zero-height header (v4 §16.11, terminal inline)
    terminal_inline: bool = False          # marker for `display.terminal_inline` gate

    # Precomputed caches (populated at registration; immutable)
    # (no field; derived at lookup site)
```

**Field-by-field cross-reference:**

| Field | Referenced in |
|---|---|
| `name` | v4 §1.1, §1.3, §1.5, A §3 |
| `display_name` | v4 §1.1, §1.5, §9.2 |
| `category` | v4 §1.2, §1.3 |
| `primary_arg` | v4 §1.1, §2.1, §16.22 |
| `primary_result` | v4 §1.1, §4.2, §16.7 |
| `icon_nf` / `icon_ascii` | v4 §16.3 |
| `streaming` | v4 §3.3 |
| `emit_heartbeat` | A §4.4, v4 §3.1 |
| `provenance` | v4 §1.1, §9.2, §9.4, §16.5 |
| `render_header` | v4 §16.11 |
| `terminal_inline` | v4 §2.3, §16.11 |

**Construction invariants:**
- `name` non-empty.
- `category` is a `ToolCategory`, never `None` at lookup time. Factory `ToolSpec.make(...)` enforces.
- If `provenance` present, must match `r"^[a-z]+:[A-Za-z0-9_.-]+$"`; empty `source` after split → `ValueError`.
- `primary_result ∈ {"diff","lines","matches","status","bytes","results","done","none"}`.
- `primary_arg`, if set, must be a key the category header renderer understands (see §4.1 matrix).

### §2.1 `ToolCategory`

```python
class ToolCategory(Enum):
    FILE    = "file"
    SHELL   = "shell"
    CODE    = "code"
    SEARCH  = "search"
    WEB     = "web"
    AGENT   = "agent"
    MCP     = "mcp"       # NEW (v4 §1.2); fallback for unclassifiable MCP tools
    UNKNOWN = "unknown"
```

---

## §3 `TOOL_REGISTRY`

Module-level dict in `hermes_cli/tui/tool_category.py`:

```python
TOOL_REGISTRY: dict[str, ToolSpec] = {}   # canonical name → spec
MCP_SERVER_REGISTRY: dict[str, "MCPServerInfo"] = {}

@dataclass(frozen=True, slots=True)
class MCPServerInfo:
    server: str
    icon_nf: str          # may be ""
    icon_ascii: str       # may be ""
    default_category: "ToolCategory"
```

### §3.1 Lookup precedence (elaborates v4 §1.3)

```
spec_for(name: str, args: dict | None = None, schema: dict | None = None) -> ToolSpec:
  1. TOOL_REGISTRY[name]                            # explicit entry wins unconditionally
  2. if name matches mcp__{server}__{tool}:
       a. inner_spec = spec_for(tool, args, schema) # recurse to infer category from inner name
       b. derived = _derive_mcp_spec(name, server, tool, inner_spec, schema)
       c. return derived (NOT cached — see §3.3)
  3. arg-name heuristic on args/schema → category   # §4.2
  4. post-hoc result-shape (only invoked by sub-spec C when raw result parsed)
  5. fallback → category=UNKNOWN, primary_arg=None, icons=""
```

Step 4 is structurally a post-hoc reclassification; per v3-post-mortem §0(c) the TUI must not re-classify after `ToolStart`. Resolution: step 4 only affects sub-spec C's result rendering (`primary_result` override for that single result); it does **not** mutate the ToolSpec in the registry, and does **not** re-render the header. Category remains whatever step 1–3 returned.

### §3.2 Overrides beat native heuristics (v4 §16.23)

If `TOOL_REGISTRY[name]` exists (step 1), native arg heuristics are skipped — even if the tool name matches the `mcp__` pattern. This is the mechanism by which MCP-wrapped tools whose inner name collides with a native heuristic (e.g. `mcp__fs__read_file`) can override category:

- Default: `mcp__fs__read_file` → recurse → inner `read_file` → `FILE` category, retains FILE renderer, adds `provenance="mcp:fs"`.
- Override: if the MCP bridge registers the tool explicitly (§5) with `category=ToolCategory.MCP`, the explicit entry wins and renders as generic MCP (v4 §0.13).

The bridge opts in/out per tool; default is "inherit inner category" which is almost always correct.

### §3.3 MCP derived specs are **not** cached in `TOOL_REGISTRY`

Rationale: explicit `register_tool` from the bridge is the cache (§5). Recursion-derived specs are computed on demand in `spec_for`; if the bridge later calls `register_tool` with a different category, the explicit one wins without stale cache bust. Derivation is O(1) arg-name hash lookup; no perf concern.

---

## §4 Classification pipeline

### §4.1 Arg-name heuristic (v4 §1.3 step 3)

Ordered rules; first match wins. `args.keys()` checked first; falls back to `schema.get("properties", {})` when args empty (pre-finalize, A §9).

| Rule # | Keys in args/schema | Category | Inferred `primary_arg` |
|---|---|---|---|
| 1 | `command` or `cmd` | SHELL | `"command"` |
| 2 | `code` AND `language` | CODE | `"code"` |
| 3 | `code` (alone) | CODE | `"code"` |
| 4 | `query` or `pattern` | SEARCH | `"query"` |
| 5 | `url` | WEB | `"url"` |
| 6 | `thought` | AGENT | `"thought"` |
| 7 | `description` (alone) | AGENT | `"description"` |
| 8 | `task` | AGENT | `"task"` |
| 9 | `path` or `file` or `filename` | FILE | `"path"` |
| 10 | (no match) | UNKNOWN | `None` |

Rule ordering: SHELL precedes FILE so a tool accepting both `path` and `command` is classified SHELL (e.g. `bash -c`). CODE precedes SEARCH for the rare tool taking `code` + `query`. AGENT rules 6–8 precede FILE because some delegate tools take a `path` too.

### §4.2 Result-shape inference (v4 §1.3 step 4)

Only invoked by sub-spec C on `ToolComplete.raw_result`. Detection rules (non-authoritative here; owned by C):
- Starts with `@@ -N,N +N,N @@` or `--- a/... +++ b/...` → `primary_result = "diff"`.
- Plain text, N>3 lines → `"lines"`.
- JSON array → `"results"`.
- Short scalar / empty → `"done"`.

Effect: only result-chip text; does not touch `ToolSpec`.

### §4.3 MCP name parse

```python
_MCP_NAME_RE = re.compile(r"^mcp__(?P<server>[A-Za-z0-9_.-]+)__(?P<tool>.+)$")

def _parse_mcp_name(name: str) -> tuple[str, str] | None:
    m = _MCP_NAME_RE.match(name)
    return (m["server"], m["tool"]) if m else None
```

Double-underscore delimiter is MCP convention; server names must not contain `__` (validator enforces at `register_mcp_server`).

### §4.4 `_derive_mcp_spec`

```python
def _derive_mcp_spec(
    name: str, server: str, tool_short: str,
    inner_spec: ToolSpec, schema: dict | None,
) -> ToolSpec:
    server_info = MCP_SERVER_REGISTRY.get(server)
    # Category: inherit inner unless inner is UNKNOWN; then fall back to server default or MCP.
    category = (
        inner_spec.category
        if inner_spec.category != ToolCategory.UNKNOWN
        else (server_info.default_category if server_info else ToolCategory.MCP)
    )
    # Icon: §6 precedence — MCP server icon beats inner icon (v4 §16.23).
    icon_nf   = (server_info.icon_nf   if server_info and server_info.icon_nf   else "\uf868")  # 󰡨
    icon_ascii = (server_info.icon_ascii if server_info and server_info.icon_ascii else "#")
    return ToolSpec(
        name=name,
        display_name=f"{server}.{tool_short}",
        category=category,
        primary_arg=inner_spec.primary_arg,
        primary_result=inner_spec.primary_result,
        icon_nf=icon_nf,
        icon_ascii=icon_ascii,
        streaming=inner_spec.streaming,
        emit_heartbeat=inner_spec.emit_heartbeat,
        provenance=f"mcp:{server}",
        render_header=True,
        terminal_inline=False,
    )
```

---

## §5 Plugin API

Elaborates v4 §1.4. All functions live in `hermes_cli/tui/tool_category.py`.

### §5.1 `register_tool`

```python
def register_tool(spec: ToolSpec, *, overwrite: bool = False) -> None:
    """Register an explicit ToolSpec.

    Raises ValueError if:
    - spec.name empty
    - spec.provenance malformed (see §2 invariants)
    - name already in TOOL_REGISTRY and overwrite=False
    """
```

Idempotent when `overwrite=True` — MCP bridge may re-register on reconnect. Concurrent registration from orchestrator thread uses a module-level `threading.Lock` (`_REGISTRY_LOCK`); TUI reads are lock-free (dict .get is atomic in CPython for str keys).

### §5.2 `register_mcp_server`

```python
def register_mcp_server(
    server: str,
    *,
    default_category: ToolCategory = ToolCategory.MCP,
    icon_nf: str = "",
    icon_ascii: str = "",
) -> None:
    """Record server metadata. Called once per server connect.

    Raises ValueError if:
    - server empty or contains "__"
    - icon_nf provided but empty string (ambiguity — omit arg instead)
      (v4 §16.3: empty = "not set, fall through"; explicit empty rejected)
    """
```

Re-registration replaces prior entry atomically under `_REGISTRY_LOCK`.

### §5.3 Bridge between sub-spec A events and the registry

Entry point on `HermesApp` (TUI-side consumer of A §3):

**Review (sonnet iter-1):** Bug — `msg.icon_nf or ""` passes `icon_nf=""` when `msg.icon_nf` is `None`; §5.2 `register_mcp_server` raises `ValueError` on explicit empty `icon_nf`. Fix: omit keyword arg when None (FIXED-INLINE below).

```python
def _on_mcp_server_registered(self, msg: MCPServerRegistered) -> None:
    kw: dict = {"icon_ascii": msg.icon_ascii}
    if msg.icon_nf:                          # omit icon_nf entirely when None/empty
        kw["icon_nf"] = msg.icon_nf
    register_mcp_server(msg.server, **kw)
    for tool_meta in msg.tools:
        register_tool(
            ToolSpec.from_mcp_meta(tool_meta, server=msg.server),
            overwrite=True,
        )

def _on_mcp_server_disconnected(self, msg: MCPServerDisconnected) -> None:
    # Specs stay registered — panels for this server may still be on screen.
    # MCPServerRegistry entry stays; offline flag is tracked outside spec (sub-spec A §6.2).
    pass
```

Disconnection does **not** unregister: existing panels need the spec to keep rendering. Re-register is idempotent with `overwrite=True` on reconnect.

---

## §6 Icon registry + precedence

Elaborates v4 §16.3.

### §6.1 Resolution order (single function, deterministic)

**Review (sonnet iter-1):** `_theme_var` is not defined in B or in the live `tool_category.py`. Spec must state origin: either it is a new helper wrapping `theme_manager.get_css_variable(var_name)` or it reads from `_CATEGORY_DEFAULTS` directly. Recommend: rename to `_category_glyph(var_name: str) -> str` and implement as a lookup from `theme_manager.css_variables` (already available in `perf_theme_system`). NEEDS-AUTHOR: add one-line definition or cross-ref.

```python
def _category_glyph(cat: "ToolCategory") -> str:
    """Return the nerd-font glyph for a category, or '' if none is defined.

    Reads directly from _CATEGORY_DEFAULTS — the glyphs are static seed values and do not
    require runtime theme lookup.  Returns '' for categories with no nerd-font glyph so that
    callers fall through to the ASCII path.

    NOTE: `ThemeManager.instance()` does NOT exist in the live codebase (hermes_cli/tui/
    theme_manager.py has no singleton).  The prior draft incorrectly attempted that call;
    the try/except guard silently returned '' always, disabling all nerd-font category icons.
    The correct approach is a direct _CATEGORY_DEFAULTS lookup — the glyphs are constant.
    """
    return _CATEGORY_DEFAULTS[cat].icon_nf


def _resolve_icon(spec: ToolSpec, nerd_font: bool) -> str:
    """Internal icon resolver — direct-category path only. Use resolve_icon_final for all
    call sites; this function does not apply the MCP-server-icon override layer."""
    defaults = _CATEGORY_DEFAULTS[spec.category]
    if nerd_font:
        if spec.icon_nf:
            return spec.icon_nf
        glyph = _category_glyph(spec.category)
        if glyph:
            return glyph
    if spec.icon_ascii:
        return spec.icon_ascii
    return defaults.ascii_fallback
```

Step order:
1. Nerd-font capable (`HERMES_NERD_FONT=1` or detection) AND `spec.icon_nf` non-empty → use it.
2. Nerd-font capable AND category glyph var resolves → use that.
3. `spec.icon_ascii` non-empty → use it.
4. Category `ascii_fallback` → use it.

MCP fallback icon (`󰡨` / `#`) is injected into `spec.icon_nf`/`icon_ascii` by `_derive_mcp_spec` (§4.4), so it flows through the same resolver without a separate branch.

**Review (sonnet iter-1):** With the corrected `resolve_icon_final` (see §9), all call sites must use `resolve_icon_final` for MCP tools (not bare `resolve_icon`). Spec should document that `resolve_icon_final` is the **canonical public entry point** for all icon resolution; `resolve_icon` is an internal helper. This prevents future callers from accidentally bypassing the MCP-server-icon layer. NEEDS-AUTHOR: update §10 `__all__` note and add a docstring on `resolve_icon` marking it internal (`_resolve_icon`).

### §6.2 Category glyph vars (unchanged from v2 `_CATEGORY_DEFAULTS`)

| Category | `glyph_var` | `ascii_fallback` |
|---|---|---|
| FILE | `tool-glyph-file` | `F` |
| SHELL | `tool-glyph-shell` | `$` |
| CODE | `tool-glyph-code` | `P` |
| SEARCH | `tool-glyph-search` | `?` |
| WEB | `tool-glyph-web` | `@` |
| AGENT | `tool-glyph-agent` | `*` |
| MCP | `tool-glyph-mcp` (new; `󰡨`) | `#` |
| UNKNOWN | `tool-glyph-unknown` | `?` |

New TCSS var `$tool-glyph-mcp` declared in `hermes_cli/tui/tui.tcss` — per `reference_tcss_variable_gotcha` this must be declared at file level or parse fails. P1 test `test_tcss_tool_glyph_mcp_declared` asserts presence.

### §6.3 MCP server icon hardcoded seed (v4 open-question #2)

Default ships a 10-entry seed used when a server registers without explicit icons:

| Server | `icon_nf` | `icon_ascii` |
|---|---|---|
| github | `` (nf-github) | `G` |
| gitlab | `` | `G` |
| notion | `` | `N` |
| slack | `` | `S` |
| linear | `` | `L` |
| google_drive | `` | `D` |
| jira | `` | `J` |
| confluence | `` | `C` |
| stripe | `` | `$` |
| fs | `` | `F` |

Seed table lives in `tool_category.py` as `_MCP_SERVER_ICON_SEED`. `register_mcp_server` consults it **only** when caller passes `icon_nf=""` and `icon_ascii=""`. Explicit caller values always win.

---

## §7 `ToolSpec.from_mcp_meta`

Classmethod on `ToolSpec`. Single point where A §3's `MCPServerRegistered.tools[]` entries become specs.

### §7.0 `_classify_by_schema` — internal helper

```python
def _classify_by_schema(schema: dict) -> tuple[ToolCategory, str | None]:
    """Apply §4.1 arg-name heuristic to a JSON-Schema properties dict.

    Returns (category, primary_arg) using the same key-name table as the live
    arg-name path in §4.1 — presence of a property key is sufficient regardless of
    whether it appears in 'required'.  Returns (ToolCategory.UNKNOWN, None) when no
    heuristic fires.

    Priority order is identical to §4.1: SHELL > CODE > SEARCH > WEB > AGENT > FILE.
    Must not deviate — a tool with both `path` and `command` must yield SHELL, not FILE.
    """
    props: set[str] = set((schema.get("properties") or {}).keys())
    # §4.1 rule 1: SHELL (highest priority) — exactly {"command", "cmd"} per §4.1
    if props & {"command", "cmd"}:
        return ToolCategory.SHELL, next(k for k in ("command", "cmd") if k in props)
    # §4.1 rule 2-3: CODE
    if "code" in props and "language" in props:
        return ToolCategory.CODE, "code"
    if "code" in props:
        return ToolCategory.CODE, "code"
    # §4.1 rule 4: SEARCH — exactly {"query", "pattern"} per §4.1
    if props & {"query", "pattern"}:
        return ToolCategory.SEARCH, next(k for k in ("query", "pattern") if k in props)
    # §4.1 rule 5: WEB
    if "url" in props:
        return ToolCategory.WEB, "url"
    # §4.1 rules 6-8: AGENT
    if "thought" in props:
        return ToolCategory.AGENT, "thought"
    if "description" in props and not (props - {"description"}):
        return ToolCategory.AGENT, "description"
    if "task" in props:
        return ToolCategory.AGENT, "task"
    # §4.1 rule 9: FILE — exactly {"path", "file", "filename"} per §4.1
    if props & {"path", "file", "filename"}:
        return ToolCategory.FILE, next(k for k in ("path", "file", "filename") if k in props)
    return ToolCategory.UNKNOWN, None
```

Identical logic to the live-args heuristic in §4.1; extracted as a function so `from_mcp_meta` and `classify_tool` share one implementation.

> **Author fix (2026-04-19 iter-2):** B-1 fixed — SHELL now checked before FILE, matching §4.1 rule order. B-2 fixed — `"file"` added to FILE props set (alongside `"file_path"`). B-3 fixed — AGENT rules for `thought`/`description`/`task` added in correct §4.1 positions. `uri`/`endpoint`/`script`/`source` narrowed to exact §4.1 keys to prevent false-positive WEB classification.

### §7.1 Expected meta shape

Matches MCP 2024-11 spec (tool-list response element):

```python
# Example meta:
{
  "name": "search_repositories",                     # short (no mcp__ prefix)
  "description": "Search GitHub repositories",
  "inputSchema": {
    "type": "object",
    "properties": {
        "query":    {"type": "string"},
        "per_page": {"type": "integer"}
    },
    "required": ["query"]
  }
}
```

### §7.2 Converter

**Review (sonnet iter-1):** `_classify_by_schema(schema)` is called here but never defined or cross-referenced in B. The §4.1 table covers arg-name heuristic for live `args` dict, but doesn't name a function. Spec must either: (a) name the function in §4.1 as `_classify_by_schema(schema: dict) -> tuple[ToolCategory, str | None]` that applies the §4.1 table to `schema.get("properties", {}).keys()`, or (b) add it as a new §4.5. NEEDS-AUTHOR: add one-sentence definition of `_classify_by_schema` as a thin wrapper around §4.1 rules operating on `schema.get("properties", {})`.

```python
@classmethod
def from_mcp_meta(cls, meta: dict, *, server: str) -> ToolSpec:
    tool_short = meta["name"]
    canonical  = f"mcp__{server}__{tool_short}"
    schema     = meta.get("inputSchema") or {}
    # Use arg-name heuristic against schema properties (args=None, schema set).
    category, primary_arg = _classify_by_schema(schema)
    inner = ToolSpec(
        name=tool_short, category=category, primary_arg=primary_arg,
        primary_result=_infer_primary_result(category),
    )
    return _derive_mcp_spec(canonical, server, tool_short, inner, schema)
```

### §7.3 Primary-result inference

`_infer_primary_result(category)` table:

| Category | `primary_result` |
|---|---|
| FILE | `"bytes"` (reads) — overridden per-name seed for writers (§8) |
| SHELL | `"lines"` |
| CODE | `"lines"` |
| SEARCH | `"results"` |
| WEB | `"status"` |
| AGENT | `"done"` |
| MCP | `"results"` if schema has array output shape else `"done"` |
| UNKNOWN | `"none"` |

Schema array detection: `meta.get("outputSchema", {}).get("type") == "array"` OR `properties.results` / `properties.items` present. Best-effort; MCP spec does not mandate outputSchema.

### §7.4 Heartbeat opt-in (A §14 Q3)

`emit_heartbeat=True` is set when **any** of:
- meta contains `"x-hermes-heartbeat": true` (explicit extension field).
- category ∈ {WEB, MCP} AND no streaming annotation (slow request/response by default).
Otherwise `False`.

---

## §8 Migration from `_TOOL_CATEGORY`

Elaborates v4 §16.16.

### §8.1 Seed specs (one per current `_TOOL_CATEGORY` entry)

Built at module import. Shape:

```python
_SEED_SPECS: list[ToolSpec] = [
    ToolSpec(name="read_file",     category=FILE,   primary_arg="path",    primary_result="bytes",  streaming=False),
    ToolSpec(name="write_file",    category=FILE,   primary_arg="path",    primary_result="diff",   streaming=False),
    ToolSpec(name="create_file",   category=FILE,   primary_arg="path",    primary_result="diff",   streaming=False),
    ToolSpec(name="edit_file",     category=FILE,   primary_arg="path",    primary_result="diff",   streaming=False),
    ToolSpec(name="str_replace_editor", category=FILE, primary_arg="path", primary_result="diff",   streaming=False),
    ToolSpec(name="patch",         category=FILE,   primary_arg="path",    primary_result="diff",   streaming=False),
    ToolSpec(name="view",          category=FILE,   primary_arg="path",    primary_result="lines",  streaming=False),
    ToolSpec(name="terminal",      category=SHELL,  primary_arg="command", primary_result="lines",  streaming=True, render_header=False, terminal_inline=True),
    ToolSpec(name="bash",          category=SHELL,  primary_arg="command", primary_result="lines",  streaming=True),
    ToolSpec(name="execute_code",  category=CODE,   primary_arg="code",    primary_result="lines",  streaming=True),
    ToolSpec(name="web_search",    category=SEARCH, primary_arg="query",   primary_result="results", streaming=False),
    ToolSpec(name="search_files",  category=SEARCH, primary_arg="query",   primary_result="matches", streaming=True),
    ToolSpec(name="grep",          category=SEARCH, primary_arg="query",   primary_result="matches", streaming=True),
    ToolSpec(name="glob",          category=SEARCH, primary_arg="query",   primary_result="matches", streaming=True),
    ToolSpec(name="web_extract",   category=WEB,    primary_arg="url",     primary_result="status",  streaming=False),
    ToolSpec(name="fetch",         category=WEB,    primary_arg="url",     primary_result="status",  streaming=False),
    ToolSpec(name="http",          category=WEB,    primary_arg="url",     primary_result="status",  streaming=False),
    ToolSpec(name="think",         category=AGENT,  primary_arg="thought",     primary_result="done", streaming=False),
    ToolSpec(name="plan",          category=AGENT,  primary_arg="description", primary_result="done", streaming=False),
    ToolSpec(name="delegate",      category=AGENT,  primary_arg="task",        primary_result="done", streaming=False),
]

def _install_seed_specs() -> None:
    with _REGISTRY_LOCK:
        for s in _SEED_SPECS:
            TOOL_REGISTRY.setdefault(s.name, s)
```

Called once at module import after `TOOL_REGISTRY = {}`.

### §8.2 `classify_tool` back-compat shim

Existing v2 function kept; delegates to new spec lookup:

```python
def classify_tool(name: str) -> ToolCategory:
    return spec_for(name).category
```

Zero churn on v2 call sites. Deprecation planned post-v4 (v4 §16.16).

### §8.3 `_TOOL_CATEGORY` dict

Kept as lookup table for legacy imports; no longer canonical. Regenerated from `TOOL_REGISTRY` lazily for any external consumer. A comment in `tool_category.py` marks it deprecated.

**Review (sonnet iter-1):** "Regenerated from `TOOL_REGISTRY` lazily" is vague — no mechanism described. Since `classify_tool` (§8.2) already delegates to `spec_for().category`, external consumers that call `classify_tool` are already correct. The only scenario where regenerating `_TOOL_CATEGORY` is needed is direct dict-access (`_TOOL_CATEGORY["read_file"]`), which should be treated as a deprecated pattern. FIXED-INLINE: clarify that `_TOOL_CATEGORY` is NOT regenerated; it remains the original static dict (unchanged) as a deprecated alias. External code doing direct dict access keeps working; migration path is to call `classify_tool()` instead. Add a module-level comment `# DEPRECATED: use classify_tool() or spec_for()` and no dynamic regeneration.

---

## §9 Tool-name overrides for MCP-wrapped natives (v4 §16.23)

Default behavior from §3.2 + §4.4 already handles the common case: `mcp__fs__read_file` inherits FILE category + FILE renderer, gets MCP icon + `mcp:fs` provenance.

**Override cases** — when the MCP bridge wants to force generic MCP rendering despite matching a native:

```python
# bridge code, after register_mcp_server("sketchy_fs", ...)
register_tool(
    ToolSpec(
        name="mcp__sketchy_fs__read_file",
        display_name="sketchy_fs.read_file",
        category=ToolCategory.MCP,          # force MCP, not FILE
        primary_arg=None,                   # disable path preview
        primary_result="done",
        icon_nf="\uf868", icon_ascii="#",
        provenance="mcp:sketchy_fs",
    ),
    overwrite=True,
)
```

**Icon precedence under override (v4 §16.23 step-order clarification):**

The v4 §16.23 phrase *"step 4 [MCP fallback] runs before category step 3 only for the header icon"* resolves as: after `_resolve_icon` (§6.1), **if** `spec.provenance` starts with `"mcp:"` **and** the server has a registered icon, the server icon replaces the result from step 1–4. Implementation:

**Review (sonnet iter-1):** Conflict with v4 §16.3. As written, `resolve_icon_final` unconditionally overwrites `spec.icon_nf` with the server icon for all MCP tools — even when the bridge explicitly registered a per-tool icon via `register_tool(ToolSpec(..., icon_nf="custom_glyph", ...))`. v4 §16.3 step-order says server icon is step 4 (last resort), not an unconditional override. Fix: only apply server icon when `spec.icon_nf` is empty (or more precisely, when `resolve_icon` fell through to step 3+). FIXED-INLINE below.

```python
def resolve_icon_final(spec: ToolSpec, nerd_font: bool) -> str:
    # MCP server icon override applies ONLY when spec has no explicit per-tool icon.
    # If spec.icon_nf is set (per-tool explicit), it already won in _resolve_icon() step 1.
    if spec.provenance and spec.provenance.startswith("mcp:"):
        if not (nerd_font and spec.icon_nf) and not (not nerd_font and spec.icon_ascii):
            server = spec.provenance.split(":", 1)[1]
            info = MCP_SERVER_REGISTRY.get(server)
            if info:
                if nerd_font and info.icon_nf:
                    return info.icon_nf
                if info.icon_ascii:
                    return info.icon_ascii
    return _resolve_icon(spec, nerd_font)
```

This is **guard-then-fallback**: only reaches server lookup when spec itself has no icon. Keeps non-MCP paths and explicitly-iconned tools unchanged.

`resolve_icon_final` is the **canonical public entry point** for all icon resolution in the TUI. All call sites (ToolHeader, GroupHeader, row renderer in sub-spec E) use `resolve_icon_final`. `_resolve_icon` (note underscore) is internal only — do not call directly from outside `tool_category.py`.

---

## §10 Module layout

`hermes_cli/tui/tool_category.py` (existing) gets the additive surface. No new module. Imports to add:

```python
import re, threading
from dataclasses import dataclass, field
from enum import Enum
```

Export list:

**Review (sonnet iter-1):** `_classify_by_schema` is an internal helper and correctly omitted. `_derive_mcp_spec` and `_parse_mcp_name` are also internal — correct. No gaps in the public export list for the fields specified. One note: `ToolSpec` is a frozen dataclass; its fields are accessible as attributes, no need to export them separately.

```python
__all__ = [
    "ToolCategory", "ToolSpec", "MCPServerInfo",
    "CategoryDefaults", "TOOL_REGISTRY", "MCP_SERVER_REGISTRY",
    "register_tool", "register_mcp_server",
    "spec_for", "classify_tool",                       # classify_tool = legacy
    "resolve_icon_final",           # canonical public entry point — use this everywhere
    # "resolve_icon" removed from public API; renamed _resolve_icon (internal)
]
```

File size budget: current 70 lines → ~350 lines after B lands. Still a single-file module; no package split.

---

## §11 Test plan (contributes to P1 ~40-test budget)

Under `tests/tui/test_tool_spec.py` + `test_tool_registry.py` (v4 §12):

| # | Test | Coverage |
|---|---|---|
| 1 | `ToolSpec` construction rejects empty name | §2 invariant |
| 2 | `ToolSpec` construction rejects malformed provenance | §2 invariant |
| 3 | `ToolSpec` construction rejects bad `primary_result` literal | §2 invariant |
| 4 | `register_tool` duplicate raises without `overwrite` | §5.1 |
| 5 | `register_tool` with `overwrite=True` replaces | §5.1 |
| 6 | `register_mcp_server` rejects empty server | §5.2 |
| 7 | `register_mcp_server` rejects name with `__` | §5.2 |
| 8 | `register_mcp_server` rejects explicit empty `icon_nf=""` arg | §5.2 — caller must omit |
| 9 | Seed specs present after import | §8.1 |
| 10 | `classify_tool("read_file")` returns FILE | §8.2 back-compat |
| 11 | `spec_for("read_file").primary_arg == "path"` | §8.1 |
| 12 | `spec_for("terminal").render_header is False` | §8.1, §2.3 |
| 13 | MCP name parse: `mcp__github__search_repositories` → (`github`, `search_repositories`) | §4.3 |
| 14 | MCP name parse: bad name returns None | §4.3 |
| 15 | `_derive_mcp_spec` inherits inner category | §4.4 |
| 16 | `_derive_mcp_spec` falls back to server default when inner UNKNOWN | §4.4 |
| 17 | `_derive_mcp_spec` sets `provenance = "mcp:<server>"` | §4.4 |
| 18 | `_derive_mcp_spec` sets `display_name = "{server}.{tool_short}"` | §4.4, §7.2 |
| 19 | Derived MCP specs are NOT cached in `TOOL_REGISTRY` | §3.3 |
| 20 | Explicit `register_tool("mcp__fs__read_file", MCP)` overrides inherited FILE | §3.2, §9 |
| 21 | Arg-name heuristic: `{command:...}` → SHELL | §4.1 |
| 22 | Arg-name heuristic: `{path:...}` → FILE | §4.1 |
| 23 | Arg-name heuristic: `{path,command}` → SHELL (SHELL wins) | §4.1 ordering |
| 24 | Arg-name heuristic: `{thought}` → AGENT | §4.1 |
| 25 | Arg-name heuristic: no match → UNKNOWN + `primary_arg=None` | §4.1 rule 10 |
| 26 | `_resolve_icon` nerd-font path uses `spec.icon_nf` | §6.1 |
| 27 | `_resolve_icon` empty `icon_nf` falls through to category default | §6.1 |
| 28 | `_resolve_icon` ASCII fallback chain | §6.1 |
| 29 | `resolve_icon_final` MCP override swaps in server icon | §9 |
| 30 | `resolve_icon_final` MCP without registered server → falls through to base | §9 |
| 31 | `ToolSpec.from_mcp_meta` produces `display_name`, `provenance`, canonical name | §7.2 |
| 32 | `from_mcp_meta` schema `{query}` → SEARCH + `primary_arg=query` | §7.2, §4.1 |
| 33 | `from_mcp_meta` `x-hermes-heartbeat:true` → `emit_heartbeat=True` | §7.4 |
| 34 | `from_mcp_meta` WEB category default `emit_heartbeat=True` | §7.4 |
| 35 | Concurrent `register_tool` calls from two threads do not corrupt registry | §5.1 lock |
| 36 | `_on_mcp_server_registered` consumes A-event and registers N tools | §5.3 |
| 37 | `_on_mcp_server_disconnected` leaves specs in place | §5.3 |
| 38 | Seed icon table hit: `github` → `` | §6.3 |
| 39 | Seed icon miss: unknown server → `󰡨` / `#` via fallback | §6.3, §4.4 |
| 40 | `$tool-glyph-mcp` TCSS var is declared (parse test) | §6.2 |

Target: ~40 tests landing in P1. Adjusts v4 §16.21 projection by +40 (already budgeted under §12 `test_tool_spec.py` + `test_tool_registry.py`).

---

## §12 Phase gating

- **P1** cannot start until this sub-spec is at 0 issues (v4 §13.3).
- P1 land requires `test_v2_parity` passing with `tool_panel_v4=false`:
  - Seed specs + registry is pure data plumbing; no visual change with master flag off.
  - `_resolve_icon` called only inside header render via `resolve_icon_final`, which ignores registry-driven overrides unless master flag on.
- P1 does **not** land MCP display (v4 §0.12) visually unless `mcp_microcopy=true` (default true) — microcopy is independent of master per v4 §16.1; acceptable because MCP microcopy is strictly additive (panels from non-MCP tools are byte-identical).

Sub-spec B unblocks: sub-spec C (which reads `primary_result`), sub-spec A step 5 (`MCPServerRegistered.tools[]` → `register_tool`).

---

## §13 Non-changes

- Keep `CategoryDefaults` dataclass (v2). Add `MCP` entry + `tool-glyph-mcp` var.
- Keep `classify_tool` signature (back-compat).
- Keep `_TOOL_CATEGORY` dict (deprecated but present).
- No new module; all in `hermes_cli/tui/tool_category.py`.
- No reactive / observer pattern on registry — lookups are pull-based.
- No `ToolSpec` mutation post-register — frozen dataclass enforces.

---

## §14 Cross-references

| This spec §§ | v4 spec §§ | A sub-spec §§ |
|---|---|---|
| §2 ToolSpec schema | §1.1 | — |
| §2.1 ToolCategory | §1.2 | — |
| §3 TOOL_REGISTRY | §1.4, §16.16 | — |
| §4 Pipeline | §1.3, §1.5, §9.1 | — |
| §5 Plugin API | §1.4 | §3, §6.1 |
| §6 Icon precedence | §16.3, §16.5 | — |
| §7 from_mcp_meta | §9.1 | §3, §6.1 |
| §8 Migration | §16.16 | — |
| §9 MCP override | §16.23 | — |
| `emit_heartbeat` | §3.1 | §4.4, §14 Q3 |
| `terminal_inline` | §2.3, §16.11 | — |
| `render_header=False` | §16.11 | — |
| `provenance` format | §16.5 | — |

---

## §15 Open questions

1. **`_classify_by_schema` vs arg-name heuristic unification.** Draft uses same rule table for `args` (live) and `schema.properties` (MCP-meta). Confirm: for MCP tools with optional `query` (not in `required`), do we still classify SEARCH? *Proposed:* yes — presence of the key in `properties` is enough, regardless of `required` array.

2. **Heartbeat default for WEB.** §7.4 sets `emit_heartbeat=True` by default for WEB. Seed `fetch`/`web_extract` (§8.1) do not set it. Resolve inconsistency: *proposed:* seed FILE/SHELL/SEARCH/WEB to `emit_heartbeat=False` by default (they already stream); reserve True for MCP-derived specs with slow-response shape.

   **Review (sonnet iter-1):** This inconsistency blocks P1 — the seed specs in §8.1 and the `from_mcp_meta` heartbeat rules in §7.4 contradict each other for WEB-category MCP tools. Proposed resolution (NEEDS-AUTHOR to accept/reject): WEB seed specs (`fetch`, `web_extract`, `http`) keep `emit_heartbeat=False` since they use streaming adapters. `from_mcp_meta` for WEB-category uses `emit_heartbeat=True` since MCP web tools are request/response by default (no streaming). This is already what §7.4 says — the "inconsistency" is not a conflict, it's a correct distinction. Marking as OPEN-QUESTION-RESOLVED: seed specs and MCP-derived specs can legitimately differ on `emit_heartbeat` for WEB category.

3. **Duplicate MCP tool names across servers.** Two servers both expose `read_file` → canonical names differ (`mcp__serverA__read_file`, `mcp__serverB__read_file`) so no collision in `TOOL_REGISTRY`. Confirmed: no handling needed. (Marker, not a question.)

4. **`TOOL_REGISTRY` snapshot for tests.** Tests mutate global state. *Proposed:* pytest fixture `isolated_registry` that snapshots/restores `TOOL_REGISTRY` + `MCP_SERVER_REGISTRY` + seed reinstall around each test. Confirm before P1 impl.

5. **`x-hermes-heartbeat` extension field** — not part of MCP spec. Who authors it? *Proposed:* hermes-side bridge injects it based on a per-server config; pure optional. Raise to user if we want it standardized.

6. **Ambiguity in sub-spec A re: `MCPServerRegistered.tools[]` ordering** — A §3 dataclass lists `tools: list[dict]` but does not guarantee stable ordering across reconnects. B §5.3 iterates unordered; if the bridge re-emits with a different order and `overwrite=True`, last-one-wins per name is fine. **Raised to A:** confirm `tools` list is deterministic per server so test fixtures can assert on index. (A §14 open-questions does not cover this.)

7. **`provenance` reserved kinds.** v4 §16.5 reserves `"plugin:<name>"` for future. B enforces only `^[a-z]+:[A-Za-z0-9_.-]+$`. OK to leave unvalidated kind string? *Proposed:* yes, validation stays regex-only; consumers opt-in to handling specific kinds.

---

## Sonnet Review — Iter 1

Reviewer: claude-sonnet-4-6 | 2026-04-19

### Issues found

| # | Location | Severity | Description | Disposition |
|---|---|---|---|---|
| 1 | §5.3 `_on_mcp_server_registered` | **Bug — blocks P1** | `msg.icon_nf or ""` passes `icon_nf=""` when `msg.icon_nf` is `None`; §5.2 raises `ValueError` on explicit empty `icon_nf`. | FIXED-INLINE — changed to keyword-conditional kwarg dict |
| 2 | §9 `resolve_icon_final` | **Semantic conflict with v4 §16.3** | As written, server icon unconditionally overrides `spec.icon_nf` even when the bridge set a per-tool icon explicitly. v4 §16.3 makes MCP fallback step 4 (last resort). | FIXED-INLINE — guard-then-fallback: server icon only when spec itself has no icon |
| 3 | §7.2 `from_mcp_meta` | **Missing definition** | `_classify_by_schema(schema)` called but never defined or cross-referenced in the spec. | NEEDS-AUTHOR — add §4.5 or one-line definition: thin wrapper of §4.1 rules on `schema.get("properties", {}).keys()` |
| 4 | §6.1 `resolve_icon` | **Missing definition** | `_theme_var(defaults.glyph_var)` called but function not defined. Must specify origin (e.g. `theme_manager.get_css_variables()[var_name]`). | NEEDS-AUTHOR — add one-line definition or cross-ref to theme_manager module |
| 5 | §8.3 `_TOOL_CATEGORY` | **Vague implementation** | "Regenerated from `TOOL_REGISTRY` lazily" has no mechanism described and is not needed (§8.2 shim covers all callers). Static dict should stay as-is, marked deprecated. | FIXED-INLINE — clarified: dict stays static; dynamic regeneration removed |
| 6 | §6.1 / §9 (caller contract) | **Missing caller contract** | Two icon functions (`resolve_icon` + `resolve_icon_final`) with no documentation on which callers must use which. Risk: header renderer calls `resolve_icon` and misses MCP server icon. | NEEDS-AUTHOR — mark `resolve_icon` as internal (`_resolve_icon`); `resolve_icon_final` is the canonical public entry point |
| 7 | §15 OQ #2 | **Apparent blocker (resolved)** | Heartbeat default inconsistency for WEB between seed specs and `from_mcp_meta`. Proposed resolution: not an inconsistency — seed and MCP-derived specs legitimately differ. | OPEN-QUESTION-RESOLVED (inline) |

### Summary

- 2 bugs fixed inline (issues 1, 2).
- 2 clarification items fixed inline (issues 5, 7).
- 2 items need author action before P1 impl can start (issues 3, 4): `_classify_by_schema` definition and `_theme_var` origin.
- 1 naming/contract item needs author decision (issue 6): rename `resolve_icon` to `_resolve_icon` or document clearly.

**Gate status: NOT at 0 issues. Iter 2 required after author addresses issues 3, 4, 6.**

---

## Sonnet Review — Iter 2

Reviewer: claude-sonnet-4-6 | 2026-04-19

### Verification of iter-1 fixes

| Iter-1 issue | Fix verified? | Notes |
|---|---|---|
| #1 `icon_nf=""` bug (§5.3) | ✅ | kwarg-conditional dict is correct |
| #2 `resolve_icon_final` unconditional override (§9) | ✅ | guard-then-fallback is correct |
| #3 `_classify_by_schema` missing (§7.0) | ✅ Added — but has new issues (see below) |
| #4 `_theme_var` undefined (§6.1) | ✅ Renamed to `_category_glyph` — but has new issue (see below) |
| #5 `_TOOL_CATEGORY` vague (§8.3) | ✅ | static dict / deprecated comment is clear |
| #6 `resolve_icon` rename (§6.1, `__all__`) | ✅ | `_resolve_icon` + `__all__` comment are correct |
| #7 OQ#2 heartbeat (§15) | ✅ | resolution text is logically coherent |

### New issues found

| # | Location | Severity | Description | Disposition |
|---|---|---|---|---|
| B-1 | §7.0 `_classify_by_schema` | **Bug — blocks P1** | Priority order is inverted relative to §4.1. §4.1 explicitly puts SHELL before FILE (rule 1 vs rule 9) with the rationale "a tool accepting both `path` and `command` is classified SHELL." `_classify_by_schema` checks FILE first — a schema with both `path` and `command` yields FILE from `_classify_by_schema` but SHELL from the live-args path. The two paths are no longer equivalent. | NEEDS-AUTHOR — reorder: SHELL check before FILE check, matching §4.1 rule order |
| B-2 | §7.0 `_classify_by_schema` | **Key mismatch vs §4.1** | §4.1 rule 9 lists `file` (bare) as a recognized key; `_classify_by_schema` uses `file_path` instead and omits `file`. | NEEDS-AUTHOR — add `"file"` to the FILE props set (alongside `"file_path"`) |
| B-3 | §7.0 `_classify_by_schema` | **Missing rules vs §4.1** | §4.1 rules 6–8 (`thought` → AGENT, `description` → AGENT, `task` → AGENT) are entirely absent from `_classify_by_schema`. MCP tools with a `thought`, `description`, or `task` property would be misclassified as UNKNOWN instead of AGENT. The docstring claims "identical logic to the live-args heuristic in §4.1" — this is false while these rules are missing. | NEEDS-AUTHOR — add AGENT checks for `thought`, `description`, `task` in the correct priority position (after WEB/CODE, before FILE per §4.1 rules 6–8 vs 9) |
| B-4 | §6.1 `_category_glyph` | **Non-existent API** | `ThemeManager.instance()` is called as a classmethod/singleton factory, but the live file (`hermes_cli/tui/theme_manager.py`) defines no `instance()` classmethod. `ThemeManager.__init__` requires an `app` argument and is constructed as `ThemeManager(app)` in `HermesApp`. At runtime the `try/except Exception: return ""` guard silently swallows the `AttributeError`, causing `_category_glyph` to always return `""` — falling through to the ASCII path every time, defeating the nerd-font category glyph feature entirely. | NEEDS-AUTHOR — either (a) add a `ThemeManager.instance() -> ThemeManager | None` singleton accessor to `theme_manager.py` with a module-level `_instance` variable set by `HermesApp` at startup, or (b) pass `css_variables` through a module-level dict populated by `HermesApp.get_css_variables()`, or (c) read from a module-level `_ACTIVE_CSS_VARS: dict` that HermesApp writes. Any approach must not require an import-time `app` reference. |
| B-5 | §11 test plan, rows 26–28 | **Stale function name** | Tests 26–28 reference `resolve_icon` (the old public name). After the iter-1 rename to `_resolve_icon`, test authors would write `test_resolve_icon_*` calling `resolve_icon(...)` which does not exist. | NEEDS-AUTHOR — rename test descriptions to `_resolve_icon` |
| B-6 | §9 prose + §12 prose | **Stale references** | Line "after `resolve_icon` (§6.1)" (§9 prose) and "`resolve_icon` called only inside header render" (§12) still use the old public name. Line in `resolve_icon_final` comment "already won in `resolve_icon()` step 1" should say `_resolve_icon()`. | Minor / cosmetic — update prose to `_resolve_icon` for consistency with the rename |

### Summary

- All 7 iter-1 fixes verified as correctly applied.
- 4 substantive new issues (B-1 through B-4): two are logic bugs in `_classify_by_schema` that break the "identical to §4.1" contract (B-1 priority order, B-2 missing `file` key, B-3 missing AGENT rules), and one is a non-existent API call that silently disables nerd-font category glyphs at runtime (B-4).
- 2 cosmetic issues (B-5, B-6): stale `resolve_icon` name in test plan rows and prose.
- §13.5 compliance: clean — no rail, no TurnPhase reactive, no ResultPill, no cross-panel coupling, no mid-stream reparenting.

**Gate status: NOT at 0 issues. 4 substantive issues (B-1–B-4) must be resolved before P1 impl. B-5/B-6 may be addressed in the same pass.**

No §13.5 violations detected (no rail, no TurnPhase, no ResultPill, no cross-panel coupling, no mid-stream reparenting).

---

## Author fixes — iter 2 (2026-04-19)

All 6 issues (B-1–B-6) addressed:

| Issue | Fix |
|---|---|
| B-1 (priority order) | `_classify_by_schema` rewritten — SHELL checked first, then CODE, SEARCH, WEB, AGENT, FILE. FILE moved to second-to-last. |
| B-2 (missing `file` key) | `"file"` added alongside `"file_path"` in FILE props set. |
| B-3 (missing AGENT rules) | AGENT rules for `thought` / `description` / `task` inserted in correct §4.1 position (after WEB, before FILE). |
| B-4 (`ThemeManager.instance()`) | `_category_glyph` rewritten — reads `_CATEGORY_DEFAULTS[cat].icon_nf` directly. No singleton, no runtime import. Headless-test safe. |
| B-5 (stale test names) | Rows 26–28 in §11 updated to `_resolve_icon`. |
| B-6 (stale prose) | §9 and §12 prose updated to `_resolve_icon`; `resolve_icon_final` comment corrected. |

**Gate status after author pass: READY FOR ITER-3 REVIEW.**

### Iter-3 author fix (2026-04-19)

**B-7** fixed: removed extra keys `"shell"`, `"search_query"`, `"file_path"` from `_classify_by_schema` — they were not in §4.1 and violated the parity contract. Sets now exactly match §4.1: SHELL=`{"command","cmd"}`, SEARCH=`{"query","pattern"}`, FILE=`{"path","file","filename"}`.
