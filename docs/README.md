# Hermes development reference

Start here for development on this Textual-only fork. Use the guides to find
an owner, then read the owning contract, source, and tests together. Ink is
prohibited for this project.

## Find the right reference

The following documents have separate responsibilities.

| Need | Start here | Purpose |
| --- | --- | --- |
| Custom tool rendering and visual style | [Tool rendering](tool-rendering.md) | Source map, contract owners, checks, and first work items |
| Start the whole-pipeline assessment | [Assessment handover](plans/2026-10-08-tool-rendering-assessment-handover.md) | Sol evidence collection, scope, and deliverables |
| Write or maintain a spec | [Spec workflow](spec-workflow.md) | Separate lasting contracts, change specs, and evidence |
| Draft a shared contract | [Concept template](concept-template.md) | Vocabulary, ownership, lifecycle, invariants, and open decisions |
| Plan and verify a change | [Spec template](spec-template.md) | Requirements, tasks, verification evidence, and recovery |
| Resume current work | [Current handover](../.handoff/HANDOVER.md) | Active owners, open work, and stopped reviews |
| Find an existing spec | [Spec catalog](spec-catalog.md) | Searchable filename and status-header snapshot |
| Tool call identity contract | [Shared identity concept](tool-call-identity-concept.md) | Shared protocol, ownership, response retirement, and delivery invariants; reconciliation maps concrete specs and open runtime checks |
| Tool block behavior | [Tool block concept](concept.md) | PHASE × KIND × DENSITY and surrounding channels |
| Add or change a body renderer | [Renderer contract](renderers-concept.md) | Registry, lifecycle, and swap contracts |
| Prose streaming | [Streaming contract](streaming-concept.md) | The prose pipeline around tool blocks |
| Output archive, navigation, and sessions | [Output history C](output-history-c.md) | Stable targets, snapshots, session barriers, and rollout evidence |
| Composer behavior | [Composer contract](composer-concept.md) | Input modes and assistance |
| Product direction | [Product vision](product-vision.md) | Self-hosted coding on local hardware or rented GPUs; open harness, Docker execution, and demand testing |
| Future prompt customization | [Prompt manager concept](prompt-manager-concept.md) | Draft direction for task presets, instruction visibility, and sharing |
| User-facing wording | [Microcopy](microcopy-voice.md) | Message wording |
| Project instructions | [Development rules](../AGENTS.md) | Required workflow and test commands |
| Durable context | [Project memory](project-memory.md) | Facts that source and git history do not preserve |

Specs and plans live in the tracked `specs/` directory. Archived material
lives in `specs/archive/`. Templates live in `docs/`. Catalog links use
repository-relative paths and work outside the original checkout location.

## Evidence limits

The catalog is a discovery tool. A spec's own header owns its status. A dated
`IMPLEMENTED` label does not prove behavior on the current branch. Read source
and run the relevant tests before changing the behavior.

The catalog covers tracked Markdown files under `specs/`, including nested
archives and evidence notes. A missing status header stays explicit. The
catalog also retains unresolved entries from the historical outer-directory
inventory. No source spec is approved or reclassified by catalog maintenance.

## Improve the library in bounded steps

Begin with tool rendering. Keep each change small enough to review.

1. Read the tool-rendering guide and reproduce the existing envelope gaps.
2. Review the existing envelope spec against current source and tests.
3. Capture a visual baseline before proposing style changes.
4. Update the owning reference after each verified implementation.
5. Add a guide for the next subsystem when development reaches that subsystem.

Keep implementation evidence in dated reports with the revision, command,
result, and skipped checks. Keep open work in the relevant subsystem guide.
If several work items share a requirement, link to the owning contract rather
than copying the requirement into each spec.
