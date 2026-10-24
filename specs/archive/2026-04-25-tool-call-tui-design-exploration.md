# Tool call TUI design exploration

## 1. The job the tool call surface does

The tool call surface answers the questions a user asks while watching an agent
work: "What is it doing now?", "Did that work?", "What did it touch?", "Is it
stuck?", "Can I interrupt?", "Can I inspect or reuse the output?", and "How much
work is left?" In a long session, most users scan more than they read. The
surface must make state, outcome, target, elapsed time, and risk legible before
the user expands anything.

The user makes decisions from those signals: interrupt a runaway command, open a
touched file, copy a result, retry a failure, trust that a plan step completed,
or scroll past noise. A successful design treats every tool as an event in a
timeline, not a mini app. The event has a primary signal, such as "grep found 50
matches," and secondary signals, such as path, args, bytes, duration, and
actions.

The hardest job is not rendering one beautiful block. It is keeping hundreds of
heterogeneous events readable as a transcript. The design must preserve rhythm
when tools are empty, verbose, streaming, errored, nested, or adjacent to
reasoning and prose.

## 2. What the current implementation gets right

The current system has several load-bearing ideas worth preserving. The header
already contains most of the right information: category icon, tool label,
primary target, state, result hero, line or byte count, duration, and chevron.
The drop-order work in `docs/project_header_signal_hardening.md` correctly
recognizes that not all metadata has equal value at narrow widths. The binary
collapse model is also a good default for a terminal transcript. Users need
"show me the block" and "hide it," not a third abstract detail level.

The body renderer split is the right direction. Search results, diffs, shell
output, JSON, logs, and tables have different reading tasks. The shared grammar
from `docs/project_render_visual_grammar.md` is valuable because renderer bodies
need common path headers, gutters, rules, and skin-resolved colors. The
OmissionBar and 200-line cap are also correct: transcript tools must be bounded.

The PlanPanel is a useful second view of the same work. It is not a replacement
for tool rows, but it gives a queue-level answer: "what is running and what is
next?" The April 25 bidirectional focus spec is directionally right because long
agent sessions need cross-navigation between local transcript evidence and the
global plan.

## 3. What the current implementation gets wrong

The recurring issue is the absence of a single visual grammar for "an agent
event." The screenshots show useful headers buried in extra body lines:
`completed 1m ago`, duplicated `11.8kb`, duplicated `__init__.py`, and action
chips starting at column zero. Reasoning rows, tool rows, body renderers, and
footer actions each use a slightly different alignment model. The result is not
one transcript rhythm; it is a pile of local widget decisions.

The current block has no stable column grid. The eye cannot rely on a fixed
state column, tool column, target column, and right meta column. Color also
carries decoration and semantics at once: orange filenames pull more attention
than success or error. The tactical color role spec addresses the symptom; the
strategic problem is that each row needs a primary signal and a small set of
secondary channels.

Finally, the design confuses affordance visibility with persistent chrome.
Actions are important, but `[o] open first [c] copy body` on every expanded tool
turns the transcript into controls rather than evidence. Prior art points the
other way: lazygit uses dense rows and contextual keybindings for selected
items, Git log and Magit privilege stable event rhythm, and newer agent CLIs
such as Goose and GitHub Copilot CLI expose agent work as terminal-native,
inspectable events rather than permanent cards for every action.

## 4. Three candidate redesigns

### Candidate A: Compact ledger

**Design thesis:** Every tool is a single ledger row by default; expansion is a
focused inspection mode, not the normal transcript shape.

**ASCII mockup**

```text
> on startup nameplate is scrambled

│ think  1L                                                      0.4s  ▸
│ ● grep   class AssistantNameplate  in widgets/__init__.py     18s   Esc
│   /home/xush/.hermes/hermes-agent/hermes_cli/tui/widgets/__... 1 hit
│ ✓ grep   class AssistantNameplate                              1 hit 24.9s
│ ✗ read   /home/xush/.hermes/.../widgets/__init__.py:935        exit 1 0.2s
│   error: path moved; use search result path
│ ! fetch  https://financialpost.com/pm...                       2 ok 17.8s
│ - read   __init__.py                                           cancelled
│ ✓ read   __init__.py offset 685 limit 250                      11.8k 1.3s
│   [o] open  [y] copy  [p] path  [?] keys

The nameplate seems to have moved. Let me search for the current widget.
```

**Anatomy callout**

The grid is: left state rail, state glyph, tool name, primary target, right
metadata. A single optional preview line appears under streaming, error, and
focused rows. Color is semantic only: rail and glyph carry state; target paths
use link role; warnings use warning role. The background stays mostly neutral.

**State model**

Pending uses a dim `?` or queued marker. Streaming uses `●` plus elapsed time;
reduced motion swaps pulse for a static running glyph. Success uses `✓`, warning
uses `!`, error uses `✗`, and cancelled uses `-`. State is also in text for
screen readers: `running`, `ok`, `warn`, `error`, `cancelled`.

**Interaction model**

Up/down moves between rows. Enter expands the focused row inline. `y` copies
body, `o` opens primary target, `r` retries failures, `?` opens a local keymap.
Action chips appear only on focus. Mouse click focuses; double-click or Enter
expands. No mouse-only actions.

**What it costs**

Median completed tool: 1 line. P95: 4 lines, because focused errors and streaming
previews get one to three child lines. It asks the skin system for state rail,
link, muted, warning, error, and success roles. It replaces most persistent
FooterPane chrome with a focus action row. It introduces a `ToolLedgerRow`
abstraction and a body preview adapter for renderers.

**Where it breaks**

At 60 columns, targets truncate aggressively and many rows become
`tool target... meta`. Long commands need a horizontal strategy or a second
preview line. Burst streaming of 30 tools is excellent for density but weak for
watching one command's live output. Screen readers benefit from row summaries,
but nested sub-agent transcripts may become too flat.

### Candidate B: Disciplined inline block

**Design thesis:** Keep the current card-with-body model, but enforce one
shared row anatomy and make body chrome conditional.

**ASCII mockup**

```text
> on startup nameplate is scrambled

│ think  Reasoning                                      1L  0.4s  ▸
│ run    grep  class AssistantNameplate                 1 file 24.9s ▼
│        path /home/xush/.hermes/hermes-agent/hermes_cli/tui/widgets/__...
│        685 │ class AssistantNameplate(Widget):
│        [y] copy  [o] open  [?] keys
│ ok     read  __init__.py                              11.8k 1.3s ▸
│ err    read  /home/xush/.hermes/.../missing.py        exit 1 0.2s ▼
│        No such file or directory
│        [r] retry  [e] stderr  [?] keys
│ warn   fetch  financialpost.com/pm...                 2 ok 17.8s ▸

Now let me inspect the decrypt constants.
```

**Anatomy callout**

Every event uses a shared collapsed row: rail, state word, category/tool label,
primary target, right tail, chevron. Expanded body starts at the same content
column. Footer actions are inside that content column and appear only when
actionable. Color supports the state word and rail; state words make color
non-essential.

**State model**

Pending is `todo` with dim rail. Streaming is `run` with active rail and elapsed
tail. Success is `ok`; warning is `warn`; error is `err`; cancelled is `stop`.
Shape changes are minimal: only expanded rows gain body and actions. Motion is
limited to the streaming rail or spinner and has a static fallback.

**Interaction model**

Binary collapse stays. Enter toggles. Tab moves between focusable event rows.
Actions use existing single-key commands and visible chips on focus or hover.
`g p` and `g t` connect PlanPanel and tool rows, matching the tactical focus
spec. Mouse click on path opens only if the row is focused, to avoid accidental
opens.

**What it costs**

Median completed tool: 1 line collapsed, 2 to 3 lines expanded. P95: 8 lines
for errors, diffs, and search previews. It asks the skin system for the same
roles as current plus a clearer `state_rail_*` set. It keeps ToolPanel,
ToolBlock, body renderers, and PlanPanel. It introduces a shared `EventRow`
composer used by tools and reasoning.

**Where it breaks**

It still consumes more vertical space than Candidate A when users leave many
rows expanded. The shared row has to handle rich targets without becoming a
second header-tail engine. At 60 columns, state words cost four to six cells;
the fallback may need compact glyph-only mode. Implementation risk is moderate
because it threads through existing widgets rather than replacing them.

### Candidate C: Stream tape

**Design thesis:** Remove per-tool framing from the default transcript; render
agent activity as a continuous tape with subtle event markers and explicit
inspection anchors.

**ASCII mockup**

```text
> on startup nameplate is scrambled

┆ thinking 0.4s  The user says "on startup nameplate is scrambled"...
┆ run grep  pattern: class AssistantNameplate  path: /home/xush/.hermes/...
┆   /home/xush/.hermes/hermes-agent/hermes_cli/tui/widgets/__init__.py
┆   685 │ class AssistantNameplate(Widget):
┆ ok grep  1 match · 1 file · 24.9s                         [#12]
┆ run read  __init__.py  offset 685 limit 250
┆ ok read  11.8kb · 1.3s                                    [#13]
┆ err read  /home/xush/.hermes/.../missing.py · exit 1       [#14]
┆   No such file or directory
┆ cancel read __init__.py                                   [#15]

Now let me inspect the decrypt constants.
```

**Anatomy callout**

There are no blocks by default. A left tape rail marks agent events; each event
line starts with state and tool. Body output is just indented transcript text.
Inspection anchors such as `[#13]` open a detail drawer or temporarily expand
the event. Color is sparse: rail and state word only. Body renderer grammar
still applies to output lines.

**State model**

Pending appears in PlanPanel, not the tape, until it starts. Streaming writes
`run tool...` and then live output lines. Success, warning, error, and cancelled
write terminal summary lines. There is no persistent spinner once output starts;
elapsed time updates in place only on the active running summary.

**Interaction model**

Navigation is anchor-based: `[` and `]` jump event anchors; Enter opens the
focused anchor detail. `/tool 13` jumps by ID. Single-key actions work only in
the detail drawer or when an event anchor is focused. Mouse users click anchors.
This is closer to `git log --graph` and `tig` than to a dashboard.

**What it costs**

Median completed tool: 1 line. P95: 6 lines because streaming output is not
boxed. It asks the skin system for very few roles. It replaces ToolPanel as the
primary surface and moves actions into a detail drawer. It introduces an
append-only `EventTape` model with anchor indexing and optional detail overlays.

**Where it breaks**

Live streaming can blur tool boundaries, especially when multiple tools run in
parallel. Discoverability of actions is weakest because controls are hidden
behind anchors. It may be poor for users who rely on visible affordances. Nested
sub-agent work needs careful indentation or the tape becomes a wall of lines.
It also challenges the current PlanPanel, because plan and tape overlap heavily.

## 5. Scorecard

| Axis | Candidate A | Candidate B | Candidate C |
|------|-------------|-------------|-------------|
| Glanceability: done in <1s | **5** | 4 | **5** |
| Glanceability: succeeded in <1s | **5** | **5** | 4 |
| Density: tools per screen at 80x24 | **5** | 3 | **5** |
| Density: tools per screen at 200x60 | **5** | 4 | **5** |
| Cohabitation with reasoning blocks | 4 | **5** | 4 |
| Cohabitation with prose / code blocks | 4 | **5** | 3 |
| Streaming legibility mid-tool | 3 | **5** | 4 |
| Error prominence | 4 | **5** | 4 |
| Discoverability of actions | 3 | **5** | 2 |
| Accessibility | 4 | **5** | 3 |
| Implementation effort relative to current | 3 | **4** | 1 |
| Skin author burden | **4** | 3 | **4** |

## 6. Recommendation

Advance a hybrid led by Candidate B, with Candidate A's one-line default
density as the pressure test. In practice: every tool and reasoning block gets
one shared event row; completed low-content tools stay one line; focused or
expanded tools reveal a disciplined body and contextual actions.

This accepts lower maximum density than the pure ledger because Hermes already
has strong body renderers, binary collapse, PlanPanel navigation, and rich
tool-specific actions. Throwing that away for a tape would be expensive and
risky. The winning trade-off is consistency over novelty: one row anatomy,
one content column, one state vocabulary, no duplicate body metadata, and
actions only when they target something real.

The uncertainty is how aggressive auto-collapse can be before users feel the
agent is hiding work. A prototype should dogfood three flows: a search-heavy
debugging session, a file-edit session with diffs, and a long-running shell
session. Measure whether users leave rows expanded, whether PlanPanel still
earns its screen space, and whether one-line successful tools feel trustworthy
or too terse.

## 7. Open questions for the spec author

1. Does PlanPanel remain separate if each event row already shows position,
   state, and target?
2. Should the state column use words (`ok`, `err`, `run`) at all widths, or
   collapse to glyphs below 80 columns?
3. Which tools are allowed to auto-expand on completion: errors only, warnings,
   short search results, or all tools with body content under three lines?
4. Should sub-agent dispatch render as a normal tool row with nested body, or as
   a grouped transcript with its own rail?
5. Do action chips appear on focus only, or also on hover for mouse users?
6. What happens to the existing `--completing` 250ms transition: keep it, remove
   it, or replace it with a state rail change?
7. Should the right tail include plan position, such as `3/8`, or does that
   duplicate PlanPanel too much?
8. How much text must be exposed to screen readers for collapsed tool rows:
   header only, first body line, or full summary metadata?

## 8. Out of scope

This exploration does not redesign the input bar, bottom status bar, interrupt
overlay, PlanPanel internals, skin authoring tools, approval flows, or renderer
algorithms. It only considers how tool and reasoning events appear in the main
response transcript and how their collapsed, streaming, completed, and focused
states cohabit with prose and code. It cites current tactical specs by filename
as constraints, not as implementation plans.

Sources considered: `/home/xush/.hermes/2026-04-25-tool-call-system-ux-audit.md`,
the five April 25 tactical specs, current screenshots from April 25, 2026,
`docs/project_render_visual_grammar.md`,
`docs/project_header_signal_hardening.md`,
`docs/project_audit1_phase_legibility.md`, Goose CLI docs
<https://goose-docs.ai/docs/guides/goose-cli-commands/>, GitHub Copilot CLI docs
<https://docs.github.com/copilot/concepts/agents/copilot-cli/about-copilot-cli>,
and lazygit's terminal UI framing <https://lazygit.dev/>.

**Status:** EXPLORATION — pending spec author review.
