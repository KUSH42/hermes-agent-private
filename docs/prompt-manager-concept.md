# Prompt manager concept

**Status:** DRAFT

Hermes could provide a prompt manager for composing, inspecting, and sharing
the instructions that guide an agent. Named task presets would let users
adapt Hermes to specialized work without maintaining separate installations.

This document records a product direction for future consideration. The
capabilities below are proposals, not descriptions of shipped behavior or
approval to implement them. File layouts, APIs, commands, and screen designs
remain open so the concept can survive code refactoring.

## Problem and opportunity

An agent receives instructions from several sources: harness defaults,
project rules, skills, user preferences, and the current task. Users can find
it difficult to understand the combined instructions or reuse a successful
configuration elsewhere.

Different tasks also need different working methods. A reviewer needs to
prioritize findings. An implementation agent needs to make and verify
changes. A research agent needs to distinguish evidence from inference.
Repeating those expectations in each conversation creates maintenance work.

The product hypothesis is that visible, reusable instruction composition
makes specialized work easier and more consistent. Better task results need
evaluation; more customization does not establish better performance.

## Product direction

Use the [SillyTavern Prompt Manager][sillytavern] as an interaction reference
for visible prompt composition. Adapt the idea to an agent that uses tools,
maintains sessions, and works under project instructions.

The main user feature is a named task preset. The prompt manager lets users
inspect and edit the modules behind that preset. Users who accept the Hermes
defaults can continue without configuring either feature.

For a competitor to established coding agents, the proposed value is clear
control over agent behavior: users can see the active instructions, explain
their sources, and share a known configuration. A text editor alone does not
provide that value.

## Core concepts

Use distinct terms for configuration objects with different responsibilities.

| Concept | Responsibility |
| --- | --- |
| Instruction module | A named instruction block with one purpose, such as verification practice or response style |
| Task preset | A saved selection of modules and their supported settings |
| Instance profile | An isolated Hermes environment with its own configuration and state |
| Effective instructions | The instructions actually assembled for an agent request, with source information |
| Session snapshot | The selected preset revision and resolved module revisions used by a session |

A task preset belongs within an instance profile. Selecting a preset does
not require moving credentials, memory, or conversation history. “Profile”
remains the term for environment isolation unless a later product decision
changes the naming.

Skills remain the source of reusable task procedures. A preset can select or
reference relevant skills through the existing skill system. The prompt
manager must not create a second copy of each skill's instructions.

## User experience

Users start with a default preset and can create variants for recurring work.
The following examples illustrate direction, not a required preset catalog.

| Preset | Instruction emphasis |
| --- | --- |
| Implementation | Make scoped changes, verify results, and report unresolved work |
| Review | Inspect evidence, prioritize defects, and report actionable findings |
| Research | Cite sources, compare evidence, and identify uncertainty |
| Documentation | Use agreed terminology, preserve meaning, and check examples |

The central workflow is to select a preset, inspect its modules, adjust the
selection, preview the result, and save a named revision. Users can compare
the revision with the default and restore the default without losing their
saved variant.

Each module exposes its purpose, source, active state, and editability. The
interface distinguishes modules selected for a future session from modules
active in the current session.

The initial interactive surface fits the supported Textual interface. A
command-line interface can expose the same underlying operations for scripts.
Other entry points consume the same preset model rather than defining their
own interpretation.

## Composition and authority

The prompt manager participates in the existing instruction architecture.
It does not create a separate instruction hierarchy.

The conceptual flow is:

```text
Harness defaults + task preset + project and session context
                            |
                 Shared instruction assembly
                            |
          Effective instructions + source information
                            |
                     Model request
```

Instruction assembly owns ordering and placement. Provider integration owns
the mapping to supported message roles. Modules declare their intended
purpose; users do not grant a module greater authority by moving it upward
in a list or labeling its text as a system instruction.

The proposed first version provides supported insertion points and toggles
for optional harness guidance. It keeps instructions required for tool
protocols and runtime operation under harness ownership. Users can inspect
those instructions even when the manager does not expose an edit control.

Project instructions retain their defined authority. A preset must not
silently replace them. The manager shows where preset and project
instructions meet, and identifies explicit configuration conflicts.

Configuration validation is deterministic. An optional model-assisted review
can flag possible contradictions in prose, but cannot prove that all
instructions agree or that the agent will follow them.

## Visibility and diagnosis

The preview explains what Hermes sends and why each instruction is present.
It distinguishes saved module text from the resolved instructions used for a
specific request.

Users can inspect active sources, composition order, disabled modules, and
differences from the default. Token estimates can help users understand the
cost of long instruction sets, provided the interface labels estimates.

Some context arrives during a session. The interface must distinguish an
initial preview from later requests that include newly loaded instructions.
It must also distinguish Hermes-controlled instructions from any
provider-controlled instructions that Hermes cannot inspect.

Reproducibility means preserving the configuration used for a run. It does
not promise identical model output. Evaluation also needs the model,
available tools, task inputs, and relevant environment information.

## Session behavior

The recommended first version resolves a preset when a new session starts.
Edits apply to future sessions, and the active session retains its snapshot.
Resuming a session preserves that selection rather than silently adopting
the latest preset revision.

This approach keeps behavior understandable and respects the project's
[prompt caching policy][cache-policy]. Editing a saved preset does not
rewrite conversation history.

Live switching remains a later design question. A future proposal needs to
define what happens to earlier instructions, pending tool work, retained
context, and caching. Compression and delegated work also need explicit
rules for preserving or intentionally changing the selected instructions.

## Runtime controls and sharing

Instructions guide model behavior. Runtime controls enforce permissions,
tool access, resource limits, and other deterministic constraints. The
prompt manager must preserve that distinction.

For example, a review preset can ask the model to avoid edits. A product
promise of read-only execution also requires runtime enforcement. Whether
presets can reference separately configured runtime modes remains open.

Import and export operate on versioned task presets and their portable
instruction content. They exclude credentials, conversation history, and
private memory. The export view shows the included text so users can inspect
project-specific information before sharing it.

Imports remain inactive until selected. They do not execute setup scripts,
install tools, or grant permissions. Missing module or skill dependencies
must be visible before activation; imports must not silently substitute a
different configuration.

Shared presets declare intended uses and compatibility expectations. Moving
the same instructions between models does not establish equivalent behavior.
Updates create identifiable revisions so users can retain or restore a known
configuration.

## Initial scope and later options

A useful first version provides a complete path from customization to reuse.
The recommended scope is:

- Named task presets with a default and user-created variants.
- Instruction module editing and supported toggles.
- Effective-instruction previews with source information and comparisons.
- Versioned import and export with dependency visibility.
- Session snapshots and activation for new sessions.

Defer automatic preset selection, live switching, a public preset marketplace,
and arbitrary replacement of the entire harness prompt. Each adds separate
questions about behavior, compatibility, or maintenance.

Model and tool recommendations can be metadata initially. Binding a preset
to runtime configuration requires a separate decision about ownership and
how the user sees those changes.

## Open decisions and evaluation

Before implementation, resolve the decisions that determine the first
version's behavior:

- Which optional harness instructions can users toggle or replace?
- Which composition rules apply when modules disagree?
- Where do user and project presets live, and how are names resolved?
- How are referenced skills and module revisions packaged or resolved?
- How do resumed sessions, compression, and delegated agents use snapshots?
- What information is retained for diagnosis, and who can access it?
- Which model families and entry points define the initial support scope?

Evaluate the concept with representative implementation, review, research,
and documentation tasks. Compare presets with the default using the same
model, tools, and task inputs. Assess task quality, instruction adherence,
setup effort, token use, and the user's ability to explain active behavior.

The next design stage can turn the chosen scope into implementation specs
using the [specification workflow][spec-workflow]. Keep source locations,
schemas, named tests, and rollout details in those specs. This concept owns
the proposed product direction and architectural boundaries.

[sillytavern]: https://docs.sillytavern.app/usage/prompts/prompt-manager/
[cache-policy]: ../AGENTS.md#prompt-caching-must-not-break
[spec-workflow]: spec-workflow.md
