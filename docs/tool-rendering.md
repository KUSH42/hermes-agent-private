# Textual tool rendering and visual style

Use this guide for the custom tool-rendering pipeline in `hermes_cli/tui/`.
Textual is the only supported TUI in this fork. Ink is prohibited. Existing
`ui-tui/` and `tui_gateway/` files do not establish a supported development path.

This guide maps existing owners. It does not introduce a rendering contract or
approve a redesign. The [2026-10-08 assessment](reports/2026-10-08-tool-rendering-assessment.md)
records whole-pipeline source traces, headless captures, 745 passing tests,
20 failing tests, and the remaining verification gaps.

## Read the owners in order

Read the smallest set that covers the proposed change.

1. Read [the tool block concept](concept.md) for PHASE × KIND × DENSITY.
2. Read [the renderer contract](renderers-concept.md) for the author surface.
3. Read [the shared visual grammar spec](../../2026-04-24-render-visual-grammar-spec.md)
   for the existing renderer style work.
4. Read [the streaming contract](streaming-concept.md) if prose and tool output interact.
5. Read [the spec workflow](spec-workflow.md) before proposing new behavior.

The [spec catalog](spec-catalog.md) locates historical work. Read current source
before treating a historical spec as an implementation guide.

## Locate the source owner

All source paths below are under `hermes_cli/tui/` unless stated otherwise.
The table maps responsibilities; the linked code owns definitions and defaults.

| Concern | Source owner | Change boundary |
| --- | --- | --- |
| Textual application | [app.py](../hermes_cli/tui/app.py) | Application and service integration |
| CLI integration | [cli.py](../cli.py) | `HermesCLI.run()` constructs `HermesApp` |
| Tool identity and category | [tool_category.py](../hermes_cli/tui/tool_category.py) | Tool-name routing metadata |
| Payload and classification data | [tool_payload.py](../hermes_cli/tui/tool_payload.py) | Input and classification structures |
| Result interpretation | [tool_result_parse.py](../hermes_cli/tui/tool_result_parse.py), [content_classifier.py](../hermes_cli/tui/content_classifier.py) | Result parsing and KIND classification |
| PHASE and per-call view state | [services/tools.py](../hermes_cli/tui/services/tools.py) | `ToolCallState`, `ToolCallViewState`, `ToolRenderingService` |
| Renderer selection | [body_renderers/__init__.py](../hermes_cli/tui/body_renderers/__init__.py) | `pick_renderer()` and registry order |
| Renderer author API | [body_renderers/base.py](../hermes_cli/tui/body_renderers/base.py) | `BodyRenderer` constructor and lifecycle |
| Renderer swap | [tool_panel/_completion.py](../hermes_cli/tui/tool_panel/_completion.py) | `_swap_renderer()` and mounting |
| Live output | [tool_blocks/_streaming.py](../hermes_cli/tui/tool_blocks/_streaming.py) | Streaming block updates |
| DENSITY and layout | [tool_panel/layout_resolver.py](../hermes_cli/tui/tool_panel/layout_resolver.py) | `ToolBlockLayoutResolver`, `LayoutDecision`, `THRESHOLDS` |
| Shared visual grammar | [body_renderers/_grammar.py](../hermes_cli/tui/body_renderers/_grammar.py) | `SkinColors`, glyphs, headers, and rules |
| Theme defaults and validation | [theme_manager.py](../hermes_cli/tui/theme_manager.py) | `COMPONENT_VAR_DEFAULTS` and `validate_skin_payload()` |
| Screen styling | [hermes.tcss](../hermes_cli/tui/hermes.tcss) | Textual CSS (TCSS) |
| Coupled behavior | [services/plan_sync.py](../hermes_cli/tui/services/plan_sync.py), [services/feedback.py](../hermes_cli/tui/services/feedback.py) | Plan synchronization and feedback |

Trace a failing tool from its result envelope through category, classification,
renderer selection, swap, and layout. Then inspect visual grammar and theme
resolution. A JSON-looking body can result from routing or parsing; changing
colors cannot establish correct renderer selection.

## Separate content correctness from visual style

Record the expected semantic presentation before proposing a style change.
Use the existing concept for axis values and channel rules.

| Question | Owner to inspect |
| --- | --- |
| Does the result envelope parse correctly? | Tool producer and result parser |
| Is the content KIND correct? | Classifier and classification structures |
| Does the intended renderer win? | Registry predicates and selection |
| Does content survive completion or a swap? | View state, streaming, and swap code |
| Is the body too tall or missing information? | Layout resolver and clamp policy |
| Are headers, rules, glyphs, and colors consistent? | Shared grammar and theme tokens |
| Are errors, omissions, and user actions understandable? | Concept channels and microcopy |

Read the renderer contract's failure-mode catalog before changing swaps or
registry specificity. Use the shared grammar instead of adding renderer-local
copies of colors, separators, or layout limits.

## First work items

The first work item already has a draft. The second needs a baseline before a
new change spec can name precise visual fixes.

| Order | Work item | Completion evidence |
| --- | --- | --- |
| 1 | Review [tool envelope rendering](../../2026-10-06-tool-envelope-rendering-spec.md) against current source | Reproduce or reject each reported gap with a named tool, payload, phase, density, and selected renderer |
| 2 | Record the current visual baseline | Dated captures tied to revision, terminal size, skin, and input fixture |
| 3 | Write bounded visual change specs | Each change names its contract owner, expected before/after behavior, and acceptance assertions |
| 4 | Update references after implementation | Owner docs match verified behavior and link the dated evidence |

The envelope draft reports gaps for `read_file`, truncated `search_files`,
file/count search modes, and empty search results. The 2026-10-08 assessment
completed item 1 and did not adopt the draft. N1 and N2 are implemented. The
remaining gaps are drafted as
[file-tool result interpretation](../specs/spec_file_tool_result_interpretation.md)
(DRAFT, 2026-10-15).

For the visual baseline, cover file, shell, search, JSON, diff, and fallback
bodies. Include live output, completion, errors, cancellation, empty output,
truncation, narrow widths, density changes, approval preview, reduced motion,
and ASCII fallbacks. Select representative cases; avoid a full Cartesian
product. Record the exact configuration for each capture.

## Verify a scoped change

[AGENTS.md](../AGENTS.md#testing-workflow) owns the targeted test mapping and
[the test wrapper requirement](../AGENTS.md#testing). Use that mapping for the
affected owner paths. Never run the whole `tests/tui/` directory as a suite.

For a registry or renderer change, the existing owner checks include:

```bash
scripts/run_tests.sh tests/tui/test_tool_body_renderer_regression.py tests/tui/test_renderer_registry_streaming.py tests/tui/test_invariants.py
```

The visual grammar and search acceptance files are
[visual grammar tests](../tests/tui/test_render_visual_grammar.py) and
[search overhaul tests](../tests/tui/test_render_search_overhaul.py).
Run a changed or added test by its exact node ID between baseline and
verification runs. Test passes establish only the exercised scope. Retain
visual captures for appearance claims.

## Authority conflicts to resolve

The following conflicts remain visible. This guide does not silently change
the concept or approve an implementation.

| Conflict | Evidence | Current reading |
| --- | --- | --- |
| Concept freeze/version | `AGENTS.md` names v3.6; `concept.md` declares v3.9 and a lifted freeze | `AGENTS.md` has the later tracked commit: 2026-05-20 versus 2026-05-19. Follow its restrictions until the discrepancy is explicitly resolved |
| Affordance freeze | `AGENTS.md` calls Spec C `DRAFT`; the source spec header says `IMPLEMENTED` | Treat the header as a historical status claim; retain the instruction-file restriction pending reconciliation |
| Palette reference | `project_skin_palette_spec.md` says `DRAFT`; its source spec says `SUPERSEDED` | Follow the source spec's explicit replacement pointer, then verify the replacement against code |
| TUI routing | `hermes_cli/main.py` retains an Ink launcher; `cli.py` constructs `HermesApp` | Follow the user's Textual-only instruction. Do not use `hermes --tui` as a Textual acceptance command without checking dispatch |

The historical palette replacement is
[the skin rework spec](../../2026-04-24-design-md-skin-rework-spec.md).
The [convergence plan](../../tool_block_convergence_plan.md) contains the
existing convergence work. Neither status headers nor this guide establish
that its completion criteria passed.
