# Tool nerdfont glyph spec

This spec replaces tool progress emoji with nerd font glyphs across Hermes'
interactive surfaces. It keeps current behavior intact for users without nerd
font support, and it avoids scattering literal icons across tool files, skins,
and TUI widgets.

## Current state

Hermes currently treats tool icons as emoji strings.

- `tools.registry.register()` stores an `emoji` field on each tool entry.
- `agent.display.get_tool_emoji()` resolves skin override first, then registry
  value, then a hardcoded fallback.
- Prompt-toolkit and TUI progress surfaces render that value directly.
- TUI `ToolBlock` headers do not render per-tool icons today. They show only
  the tool label, line count, diff stats, and expand or collapse affordances.

The current model has three problems:

- Emoji width is inconsistent across terminals, which makes progress lines less
  stable than they need to be.
- Emoji semantics are soft. `✍️` and `🔎` are readable, but they do not match
  code editor chrome or terminal workflows.
- The code and config model call everything an "emoji," which makes a nerd
  font migration awkward even though the UI now needs a more general glyph
  system.

## Goals

This change standardizes tool icons around semantic glyphs instead of emoji.

- Use nerd font symbols for tool progress, pending lines, and related status
  surfaces.
- Keep one canonical glyph mapping per tool, with skin-level overrides.
- Preserve clean fallback behavior for users without nerd font support.
- Make later TUI work able to reuse the same glyph source for `ToolBlock`
  headers, status bars, and context menus.

## Non-goals

This spec only covers tool-identifying glyphs.

- It does not redesign existing TUI affordance icons such as `▸`, `▾`, or `⎘`.
- It does not change response markdown icons, file icons, or brand glyphs such
  as `⚕`.
- It does not require automatic terminal font detection. Reliable detection is
  not practical.

## Design overview

Hermes will move from a literal emoji field to a semantic icon model with an
explicit output mode and a compatibility bridge for existing skins and tool
registrations.

### Semantic tool icon metadata

Each tool will expose a semantic icon entry instead of a raw emoji-only value.

- Add `icon` to `ToolEntry` and `ToolRegistry.register()`.
- Treat `icon` as the canonical field for new code.
- Keep `emoji` as a deprecated alias for one migration window.
- Add `registry.get_icon(name, default="")`.
- Keep `registry.get_emoji()` as a thin compatibility wrapper during the
  migration window.

`icon` stores the rendered glyph string, not an enum. Hermes does not need a
second lookup layer to translate symbolic names into glyphs at runtime. The
semantic part comes from centralizing assignment by tool meaning rather than by
arbitrary per-call literals.

### Display mode and fallback chain

Hermes needs an explicit icon mode because nerd font support is user- and
terminal-dependent.

Add `display.tool_icon_mode` with these values:

- `auto`: use nerd font glyphs when configured skins or built-ins provide
  them; fall back to emoji when only legacy values exist.
- `nerdfont`: force nerd font glyphs and fall back to ASCII-safe generic
  symbols only when no nerd font glyph exists for that tool.
- `emoji`: use legacy emoji mapping.
- `ascii`: use plain ASCII-safe toolset-level fallbacks such as `>`, `?`, `*`,
  or `~`.

Resolution order in the new `get_tool_icon()` helper:

1. Active skin `tool_icons` override.
2. Registry `icon`.
3. If mode is `emoji`, active skin `tool_emojis`.
4. If mode is `emoji`, registry `emoji`.
5. Toolset or generic fallback for the active mode.

This avoids tofu boxes in conservative environments while still letting nerd
font users opt into a tighter, editor-native look.

### Skin and config changes

Skins need first-class support for tool glyph overrides.

- Add `tool_icons: Dict[str, str]` to `SkinConfig`.
- Keep `tool_emojis` as deprecated input, with a warning in docs and comments.
- Update built-in skins to define `tool_icons` instead of `tool_emojis`.
- Keep user YAML backward-compatible by reading both keys.

The compatibility rule is:

- If `tool_icons` exists, use it.
- Else if `tool_emojis` exists, treat it as legacy icon input.

This lets existing user skins continue to work unchanged.

### UI surfaces in scope

This migration applies to every live tool-identifying surface that currently
pulls from `get_tool_emoji()`.

- Prompt-toolkit pending tool line in `cli.py::_on_tool_gen_start`.
- Spinner label in `cli.py::_on_tool_progress`.
- Cute tool completion lines in `agent.display.get_cute_tool_message()`.
- Delegate progress lines in `tools.delegate_tool`.

The migration should also add per-tool glyphs to TUI streaming block headers,
because that surface already identifies a tool by label but currently drops the
tool identity icon entirely.

- `HermesApp.open_streaming_tool_block()` must accept `tool_name` plus label.
- `StreamingToolBlock` and `ToolHeader` must render the resolved glyph before
  the label.
- Static `ToolBlock` mounts from `cli.py::_on_tool_complete()` must pass a
  tool-aware header label for `diff`, `read_file`, `execute_code`, and other
  preview blocks.

`ToolBlock` affordance icons remain unchanged. Only the tool identity glyph
before the label changes.

## Initial glyph mapping

Hermes must start with a curated mapping for common built-in tools. The exact
glyph string should come from nerd font families already common in developer
terminals, with Codicons preferred where they are specific and Material Design
Icons used where Codicons are too sparse.

Recommended initial mapping:

| Tool | Current | Nerd font target |
| --- | --- | --- |
| `terminal` | `💻` | VS Code terminal bash glyph |
| `read_file` | `📖` | file-document glyph |
| `write_file` | `✍️` | file-edit glyph |
| `patch` | `🔧` | file-replace or wrench glyph |
| `search_files` | `🔎` | file-search glyph |
| `web_search` | `🔍` | search glyph |
| `web_extract` | `📄` | document import or note-text glyph |
| `browser_navigate` | `🌐` | browser or globe glyph |
| `browser_click` | `👆` | cursor-click glyph |
| `browser_type` | `⌨️` | keyboard glyph |
| `image_generate` | `🎨` | sparkle-image glyph |
| `vision_analyze` | `👁️` | eye glyph |
| `execute_code` | `🐍` | code-braces or play-box glyph |
| `delegate_task` | `🔀` | source-branch glyph |
| `skills_list` and `skill_view` | `📚` | book-open glyph |
| `clarify` | `❓` | help-circle glyph |

Selection rules:

- Prefer tool-specific editor glyphs over generic emoji replacements.
- Prefer single-cell glyphs where possible.
- Avoid glyphs that depend on color to be recognizable.
- Avoid visually similar pairs for different tools, such as using the same
  search icon for both `search_files` and `web_search` without a file or web
  cue.

## Implementation plan

This migration is safest as a two-phase rollout.

### Phase 1: compatibility layer

Phase 1 adds the new API without changing user-visible defaults.

1. Add `icon` and `tool_icons` support.
2. Introduce `get_tool_icon(mode=...)`.
3. Update call sites to use `get_tool_icon()`.
4. Keep built-in defaults equivalent to today's emoji output when
   `display.tool_icon_mode` is unset or set to `emoji`.
5. Add nerd font mappings to built-in skins or registry entries.

### Phase 2: default switch

Phase 2 changes the default mode to `auto`.

1. Make built-in skins prefer nerd font glyphs.
2. Keep `emoji` and `ascii` as opt-out modes.
3. Update setup and docs to mention nerd font recommendation.
4. Deprecate new writes to `tool_emojis` in examples and templates.

## Testing

Tests need to cover both compatibility and new behavior.

Add or update tests for:

- `tools.registry` new `icon` field and `get_icon()` resolution.
- `agent.display.get_tool_icon()` fallback order.
- Skin loading when only `tool_emojis` exists.
- Skin loading when both `tool_icons` and `tool_emojis` exist.
- Prompt-toolkit and TUI progress surfaces rendering nerd font glyphs in
  `nerdfont` mode.
- TUI `StreamingToolBlock` headers showing a tool glyph.
- `ascii` mode producing safe one-cell output with no emoji or nerd font
  dependency.

## Open questions

This design leaves two decisions for implementation review.

- Whether `execute_code` should use a language-specific glyph, such as Python,
  or a language-neutral code glyph. This spec recommends a language-neutral
  default because the tool is not Python-only.
- Whether Hermes should expose `display.tool_icon_mode` in setup immediately or
  keep it config-only until the default flips to `auto`.

## Review

Review against live code found these constraints and this spec accounts for
them:

- Constraint: `ToolBlock` headers do not currently carry tool icons.
  Response: the spec explicitly adds that path instead of assuming it exists.
- Constraint: user skins already expose `tool_emojis`.
  Response: the spec keeps read compatibility during migration.
- Constraint: nerd font support cannot be detected reliably.
  Response: the spec uses explicit mode selection instead of font probing.

Open issues after review: 0.
