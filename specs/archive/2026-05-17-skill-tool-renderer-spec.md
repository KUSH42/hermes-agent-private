# body_renderers — SkillRenderer Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-17
**Branch base:** `feat/textual-migration`
**Addresses:** Custom rendering for the `Skill` tool (Claude Code built-in) and
`mcp__<server>__*skill*` MCP variants — currently rendered by `FallbackRenderer`
(phase C) and `MCPBodyRenderer` / `AgentRenderer` (streaming), which lose the
skill name and present raw markdown output without skill-specific framing.
**Test file:** `tests/tui/test_skill_renderer.py`
**Estimated tests:** 28

---

## Summary

Add a `SkillRenderer` body renderer that owns the `Skill` tool call (and any
`mcp__<server>__*skill*` tool whose name contains `skill`) across the streaming
tier and Phase C. The renderer:

1. Frames the body with a 2-line header: invoked-skill name (bold, accent) and
   args summary (dim, truncated). Distinct from the generic tool-panel chrome
   so the *skill identity* is legible at glance.
2. Renders output as markdown when the result looks like markdown (heading,
   list, fenced code) and falls back to plain text otherwise — Skill output is
   almost always SKILL.md-style guidance.
3. Provides a `summary_line` that collapses to `<skill-name> · <byte-count>`
   for COMPACT density.
4. Hooks `classify_tool` so Skill calls land in `ToolCategory.AGENT` (existing
   delegation semantics, agent tier glyph). No new `ToolCategory` value.

Header **chrome** (tier glyph, status, panel id) stays owned by `tool_panel`
and is untouched. The renderer owns the *body* and the *body-internal header*.

Dispatch is tool_name-keyed, identical to `BrowserNavigateRenderer`'s pattern.
`SkillRenderer` is added to both renderer tiers (`_PHASE_C_RENDERERS` and
`_STREAMING_TIER_RENDERERS`) so the same class serves streaming and post-stream;
`supports_streaming = True`.

---

## SKL-1 — `SkillRenderer` class + registry wiring

### Problem

`Skill` tool invocations currently route to:

- Streaming: `AgentRenderer` (matches `ToolCategory.AGENT`) or `MCPBodyRenderer`
  (matches `ToolCategory.MCP`), depending on `classify_tool` result.
- Phase C: `FallbackRenderer`.

Neither shows which skill was invoked. The user sees a generic body with
markdown text but no header line tying it to e.g. "caveman-commit" or "review".

### Fix

New module `hermes_cli/tui/body_renderers/skill.py`:

```python
"""SkillRenderer — body for Skill tool invocations and MCP skill variants."""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, ClassVar

from hermes_cli.tui.body_renderers.base import BodyRenderer
from hermes_cli.tui.tool_category import is_skill_tool as _is_skill_tool
from hermes_cli.tui.tool_category import strip_mcp_prefix as _strip_mcp

_log = logging.getLogger(__name__)

if TYPE_CHECKING:
    from hermes_cli.tui.tool_payload import ClassificationResult, ToolPayload


class SkillRenderer(BodyRenderer):
    kind: ClassVar  # set at module level below
    kind_icon: ClassVar[str] = "✦"  # il-glyph-exempt: pre-DSR literal
    supports_streaming: ClassVar[bool] = True
    truncation_bias: ClassVar[str] = "tail"

    @classmethod
    def accepts(cls, phase, density) -> bool:  # noqa: ARG003
        return True  # serves all phases: STARTED, STREAMING, COMPLETING, DONE

    @classmethod
    def can_render(cls, cls_result, payload) -> bool:
        return _is_skill_tool(getattr(payload, "tool_name", None) or "")

    def build(self):
        from rich.console import Group
        from rich.markdown import Markdown
        from rich.text import Text
        from rich.style import Style

        c = self.colors
        skill_name = self._skill_name()
        args_blurb = self._args_blurb()
        raw = getattr(self.payload, "output_raw", "") or ""

        header_lines: list = []
        title = Text()
        title.append(self.kind_icon + " ", style=Style(color=c.accent, bold=True))
        title.append(skill_name, style=Style(color=c.accent, bold=True))
        header_lines.append(title)
        if args_blurb:
            args_text = Text()
            args_text.append("  ")  # 2-space indent under glyph
            args_text.append(args_blurb, style=Style(color=c.muted))
            header_lines.append(args_text)

        body_renderable = self._body_renderable(raw)
        return Group(*header_lines, Text(""), body_renderable)

    def _skill_name(self) -> str:
        # Skill name comes from the tool args, not the tool_name. For the
        # built-in Skill tool the `skill` kwarg is the canonical source; for
        # mcp__<server>__<tok> we fall back to <tok>.
        args = getattr(self.payload, "args", None) or {}
        name = (
            args.get("skill")
            or args.get("name")
            or _strip_mcp(getattr(self.payload, "tool_name", "") or "")
            or "skill"
        )
        return str(name)

    def _args_blurb(self) -> str:
        args = getattr(self.payload, "args", None) or {}
        blurb = args.get("args") or args.get("input") or ""
        if not blurb:
            return ""
        s = str(blurb).strip().replace("\n", " ")
        return s[:120] + ("…" if len(s) > 120 else "")

    def _body_renderable(self, raw: str):
        from rich.markdown import Markdown
        from rich.text import Text
        if not raw.strip():
            from hermes_cli.tui.body_renderers._grammar import GLYPH_NO_DATA
            return Text(GLYPH_NO_DATA, style="dim")
        if self._looks_like_markdown(raw):
            try:
                return Markdown(raw, code_theme="ansi_dark")
            except Exception:  # il-ex-1-exempt: Markdown render failure falls back to text
                _log.debug("SkillRenderer: Markdown render failed; falling back to text", exc_info=True)
        return Text(raw)

    @staticmethod
    def _looks_like_markdown(s: str) -> bool:
        # Cheap heuristic — Skill outputs are predominantly SKILL.md style.
        head = s.lstrip()[:200]
        return (
            head.startswith("#")
            or head.startswith("- ")
            or head.startswith("* ")
            or "```" in head
        )

    def summary_line(self, *, density=None, cls_result=None) -> str:
        name = self._skill_name()
        raw = getattr(self.payload, "output_raw", "") or ""
        if not raw:
            return name
        return f"{name} · {len(raw)}B"


def _set_kind() -> None:
    from hermes_cli.tui.constants import KIND_SKILL
    SkillRenderer.kind = KIND_SKILL


_set_kind()
```

Add to `hermes_cli/tui/constants.py` alongside the other `KIND_*` constants:

```python
KIND_SKILL = "skill"
```

Registry edit in `hermes_cli/tui/body_renderers/__init__.py`:

```python
from hermes_cli.tui.body_renderers.skill import SkillRenderer

_STREAMING_TIER_RENDERERS = (
    SkillRenderer,           # tool_name-keyed; must precede AgentRenderer/MCPBodyRenderer
    ShellRenderer,
    StreamingCodeRenderer,
    FileRenderer,
    StreamingSearchRenderer,
    WebRenderer,
    AgentRenderer,
    TextRenderer,
    MCPBodyRenderer,
)

_PHASE_C_RENDERERS = (
    SkillRenderer,           # tool_name-keyed; must precede FallbackRenderer
    BrowserNavigateRenderer,
    BrowserSnapshotRenderer,
    DiffRenderer,
    BrowserConsoleRenderer,
    JsonRenderer,
    SearchRenderer,
    TableRenderer,
    CodeRenderer,
    LogRenderer,
    ShellOutputRenderer,
    EmptyStateRenderer,
    FallbackRenderer,
)
```

`SkillRenderer` appears in **both** tuples by design — same class serves both
tiers (`supports_streaming=True`). Verify `_build_streaming_lookup()` does
**not** bind any `ToolCategory` to `SkillRenderer`: the probe uses a synthetic
payload with no `tool_name`, so `can_render` returns False for every category.

### Behavior table

`_is_skill_tool` returns True only when the tool name is the exact built-in
`"Skill"` or an MCP-prefixed name whose tool token (after `strip_mcp_prefix`)
contains `"skill"` (case-insensitive). The server prefix alone does not qualify.

| `tool_name`                              | `can_render` |
|------------------------------------------|:------------:|
| `"Skill"`                                | True         |
| `"skill"` (lowercase)                    | False        |
| `"mcp__foo__skill-runner"`               | True         |
| `"mcp__foo__skill-help"`                 | True         |
| `"mcp__caveman__caveman-commit"`         | False        |
| `"mcp__caveman__caveman"`                | False        |
| `"mcp__foo__bar"` (no "skill" in tok)    | False        |
| `"my_skill_runner"` (non-MCP)            | False        |
| `""` / None                              | False        |

### Tests (13)

- `test_can_render_exact_skill` — `tool_name="Skill"` → True
- `test_can_render_lowercase_skill_rejected` — `"skill"` → False
- `test_can_render_mcp_skill_substring` — `"mcp__foo__skill-runner"` → True
- `test_can_render_mcp_no_skill_substring` — `"mcp__foo__bar"` → False
- `test_can_render_mcp_caveman_commit_rejected` — `"mcp__caveman__caveman-commit"` → False (tok `"caveman-commit"` has no `"skill"`)
- `test_can_render_non_mcp_with_skill_in_name_rejected` — `"my_skill"` → False
- `test_can_render_empty_tool_name` — `""` → False
- `test_build_header_uses_skill_arg` — payload args `{"skill": "review"}` → header text contains "review"
- `test_build_header_falls_back_to_tool_token` — args missing `skill` for MCP tool → header uses stripped tok
- `test_build_markdown_branch` — raw="# Title" → Group contains a `Markdown` renderable (check `Group._renderables`)
- `test_build_plain_text_branch` — raw="plain text" → Group contains `Text` (not Markdown)
- `test_accepts_streaming_phases` — `SkillRenderer.accepts(STARTED, density)` → True; `SkillRenderer.accepts(STREAMING, density)` → True
- `test_accepts_phase_c_phases` — `SkillRenderer.accepts(COMPLETING, density)` → True; `SkillRenderer.accepts(DONE, density)` → True

---

## SKL-2 — `classify_tool` lands Skill calls in `ToolCategory.AGENT`

### Problem

`classify_tool("Skill")` currently returns `ToolCategory.UNKNOWN` (no schema,
no name pattern match). That picks the UNKNOWN tier glyph (`.`) and AGENT
display tier, but the *category-keyed* logic elsewhere (e.g. the streaming
category-lookup map, panel timeout defaults) doesn't recognize Skill as a
delegation.

### Fix

Add a public predicate to `hermes_cli/tui/tool_category.py`:

```python
def is_skill_tool(name: str) -> bool:
    """Return True if name is the built-in Skill or an MCP skill variant.

    Matches:
      - exact "Skill" (Claude Code built-in, case-sensitive)
      - any mcp__<server>__<tok> where <tok> contains "skill" (case-insensitive)
    """
    if not name:
        return False
    if name == "Skill":
        return True
    tok = strip_mcp_prefix(name).lower()
    return tok != name.lower() and "skill" in tok
```

Wire it into `spec_for()` **as step 0, before the TOOL_REGISTRY lookup**,
so both `spec_for("Skill")` and `classify_tool("Skill")` return AGENT:

```python
def spec_for(name, args=None, schema=None):
    if not name:
        return ToolSpec(name="_unknown_", ...)
    # Step 0: Skill tool and MCP skill variants → AGENT
    if is_skill_tool(name):
        return ToolSpec(name=name, category=ToolCategory.AGENT, primary_result="done")
    # 1. Explicit registry entry wins unconditionally
    entry = TOOL_REGISTRY.get(name)
    ...
```

`skill.py` imports `is_skill_tool` from `tool_category` (no local copy).
`classify_tool` is unchanged — it remains the one-liner `return spec_for(name).category`.

### Behavior table

| `tool_name`                            | `classify_tool` result | display tier |
|----------------------------------------|------------------------|:------------:|
| `"Skill"`                              | `AGENT`                | agent        |
| `"mcp__foo__skill-runner"`             | `AGENT`                | agent        |
| `"mcp__caveman__caveman-commit"`       | `MCP` (unchanged)      | query        |
| `"mcp__foo__bar"`                      | `MCP` (unchanged)      | query        |
| `"Task"` (existing, in TOOL_REGISTRY)  | `AGENT` (unchanged)    | agent        |

### Tests (7)

- `test_classify_skill_builtin_is_agent` — `"Skill"` → AGENT
- `test_classify_mcp_skill_is_agent` — `"mcp__foo__skill-runner"` → AGENT
- `test_classify_mcp_no_skill_substring_unchanged` — `"mcp__foo__bar"` → MCP
- `test_classify_mcp_caveman_commit_unchanged` — `"mcp__caveman__caveman-commit"` → MCP (tok has no "skill")
- `test_classify_existing_task_unchanged` — `"Task"` still AGENT (from TOOL_REGISTRY, not overridden)
- `test_classify_skill_in_arg_only_not_matched` — `"foo"` with args `{"skill": "x"}` → UNKNOWN (name match only; args not consulted)
- `test_is_skill_tool_shared_with_renderer` — `is_skill_tool` agrees with `SkillRenderer.can_render` on the full behavior table from SKL-1

---

## SKL-3 — Tool-panel label shows skill name, not bare "Skill"

### Problem

`services/tools.py::open_tool_block` (and the streaming open) labels the panel
with `get_display_name(tool_name)`, which for `"Skill"` returns `"Skill"`. The
panel header reads "Skill" with no indication of *which* skill — same problem
the body header in SKL-1 solves, but the body header is only visible when the
panel is expanded.

### Fix

When the panel is opened for a Skill tool call, compose the label as
`Skill · <skill-name>` using the `skill` kwarg from args. In
`hermes_cli/tui/services/tools.py`, locate the open path that resolves
`label = get_display_name(tool_name)` (search for the existing label resolution
around `open_tool_block` / `_on_tool_call`). Add a helper:

```python
def _compose_skill_label(tool_name: str, args: dict | None) -> str | None:
    """Return composed label for skill-tool panels, else None."""
    from hermes_cli.tui.tool_category import is_skill_tool
    if not is_skill_tool(tool_name):
        return None
    # Use get_display_name for the base so MCP labels keep the server:tool format.
    base = get_display_name(tool_name)   # "Skill", "caveman:caveman-commit", etc.
    skill = (args or {}).get("skill") or (args or {}).get("name")
    if skill:
        return f"{base} · {skill}"
    return base
```

Wire it into **all three** label resolution sites:

| Site | File | Line | Original expression |
|------|------|------|---------------------|
| `open_gen_block` | `services/tools.py` | ~682 | `label=get_display_name(tool_name)` |
| gen-view adoption | `services/tools.py` | ~1167 | `label=get_display_name(tool_name)` |
| non-gen block path | `services/tools.py` | ~1287 | `label = get_display_name(tool_name)` |

At each site, replace with:

```python
_lbl = _compose_skill_label(tool_name, args)
label = _lbl if _lbl is not None else get_display_name(tool_name)
```

For `open_gen_block` (line ~682) `args` is not available at that call site;
pass `args=None` (the helper treats None args as empty, falling back to the
bare base label).

Do **not** edit `get_display_name` — its callers include subagent tools whose
label semantics differ. Keep the composition local to the tool-open path.

### Behavior table

| `tool_name`                       | args                       | panel label              |
|-----------------------------------|----------------------------|--------------------------|
| `"Skill"`                         | `{"skill": "review"}`      | `Skill · review`         |
| `"Skill"`                         | `{}`                       | `Skill`                  |
| `"mcp__caveman__caveman-commit"`  | `{}`                       | `caveman:caveman-commit` |
| `"mcp__caveman__caveman-commit"`  | `{"skill": "x"}`           | `caveman:caveman-commit · x` |
| `"Read"`                          | any                        | `Read` (unchanged)       |

(Note: MCP labels currently use `<server>:<tok>` via `get_display_name`. Match
that — don't re-derive.)

### Tests (4)

- `test_compose_label_skill_with_skill_arg`
- `test_compose_label_skill_without_skill_arg`
- `test_compose_label_non_skill_returns_none` — for `"Read"`
- `test_open_tool_block_uses_composed_label` — integration via a `_ToolPanel`
  stub that captures the label passed to `open_streaming_tool_block`

---

## SKL-4 — Invariant gate: SkillRenderer present in both tiers

### Problem

A future registry edit could drop `SkillRenderer` from either tier silently.
Per `feedback_hygiene_pass_silent_deletions.md`, we add a structural gate.

### Fix

Add to `tests/tui/test_invariants.py`:

```python
def test_skill_renderer_registered_in_both_tiers():
    from hermes_cli.tui.body_renderers import (
        _PHASE_C_RENDERERS, _STREAMING_TIER_RENDERERS,
    )
    from hermes_cli.tui.body_renderers.skill import SkillRenderer
    assert SkillRenderer in _PHASE_C_RENDERERS, \
        "SkillRenderer must be in _PHASE_C_RENDERERS to render post-stream Skill bodies"
    assert SkillRenderer in _STREAMING_TIER_RENDERERS, \
        "SkillRenderer must be in _STREAMING_TIER_RENDERERS so streaming dispatch picks it"

def test_skill_renderer_precedes_fallback_and_agent():
    from hermes_cli.tui.body_renderers import (
        _PHASE_C_RENDERERS, _STREAMING_TIER_RENDERERS,
        FallbackRenderer, AgentRenderer, MCPBodyRenderer,
    )
    from hermes_cli.tui.body_renderers.skill import SkillRenderer
    pc = list(_PHASE_C_RENDERERS)
    st = list(_STREAMING_TIER_RENDERERS)
    assert pc.index(SkillRenderer) < pc.index(FallbackRenderer)
    assert st.index(SkillRenderer) < st.index(AgentRenderer)
    assert st.index(SkillRenderer) < st.index(MCPBodyRenderer)
```

### Tests (2)

(The two gates above. Counted as new test_invariants entries.)

---

## Implementation order

1. **SKL-2** first — adds `is_skill_tool` predicate in `tool_category.py`, used
   by SKL-1 and SKL-3 below. Classification change is self-contained and tested
   in isolation.
2. **SKL-1** — renderer module + registry edit. Imports `is_skill_tool` from
   SKL-2. Renderer tests run against synthetic payloads; no app mount.
3. **SKL-3** — label composition in `services/tools.py`. Imports
   `is_skill_tool` from SKL-2. Targets the open path only.
4. **SKL-4** — invariant gates. Land last; verifies registry order from SKL-1.

---

## Test file layout

```python
# tests/tui/test_skill_renderer.py

class TestCanRender: ...           # 7 tests (SKL-1 dispatch, +caveman-commit rejected)
class TestBuild: ...               # 4 tests (SKL-1 body / markdown branch)
class TestAcceptsAllPhases: ...    # 2 tests (SKL-1 accepts override)
class TestClassifyTool: ...        # 7 tests (SKL-2, +caveman-commit unchanged)
class TestLabelComposition: ...    # 4 tests (SKL-3)
# Invariant gates live in tests/tui/test_invariants.py (SKL-4, +2 tests)
# Total: 24 in test_skill_renderer.py + 2 invariant gates = 26 + 2 = 28
```

All tests use `types.SimpleNamespace` payloads (with `tool_name`, `args`,
`output_raw`, `category`); no full app mount. Markdown rendering is asserted
by inspecting `Group._renderables` for the `Markdown` instance, not by visual
output.

---

## Out of scope (deferred)

- **Inline progress for long-running skills** — Skill currently blocks until
  the embedded execution returns; no intermediate streaming events. Revisit
  once `Skill` emits progress frames.
- **Argument schema rendering** — showing the parsed `args` field as a
  syntax-highlighted block. Header blurb suffices for v1; full pretty-print
  would duplicate `JsonRenderer` logic.
- **Skill-specific result classifiers** — e.g. detecting a commit-message
  response from `caveman-commit` and rendering as a diff header. Speculative;
  defer until two concrete cases exist.
- **New `ToolCategory.SKILL`** — rejected in favour of reusing `AGENT`. A new
  category would force changes to `CategoryDefaults`, `_DISPLAY_TIER`, MCP
  registry, and every site that switches on category. The delegation
  semantics of Skill match AGENT closely enough.
