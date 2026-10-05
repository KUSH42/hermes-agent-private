# Instruction and specification comparison

The comparison adds a local spec workflow and makes Textual the primary UI.
It changes documentation only. Historical Textual restoration and runtime
acceptance remain unverified. The comparison uses selected specs, not a full
contract audit or a feature-to-code acceptance audit.

## Sources

The comparison inspected these source groups. Paths beginning with `~/` are
external reference locations, not portable repository links.

| Source | Relevant evidence |
| --- | --- |
| Root `AGENTS.md`, revision `cbef8f8f19` | Hermes invariants, area routing, test runner, capability policy; no design-spec lifecycle |
| `~/.codex/AGENTS.md` | Controlled English, review-only scope, fresh review passes, approval gates, evidence and git rules |
| `~/tod-dl/AGENTS.md` | Contract ownership; separate implementation status, open work, and dated reports |
| `~/tod-dl/specs/INDEX.md` and `OPEN-WORK.md` | Topic navigation and explicit incomplete acceptance |
| TOD-DL console keymap, native cutover, and storage-preflight specs | Concrete key semantics, contract ownership, rollout gates, refusal behavior |
| `~/hermes-agent/latestspec/tui_audit_2026-05-02_spec_index.md` | Audit-to-spec mapping, dependency order, priorities, estimated test counts |
| Older Hermes modal-arbiter and worker-exception specs | Requirement IDs and targeted tests; implementation-shaped and source-scan checks |
| `~/hermes-agent/docs/project_output_pane_spec.md` | Pointer to external design material; not a self-contained current contract |
| `~/.claude/skills/tui-development/SKILL.md` and testing references | Textual widget, focus, worker, lifecycle, Pilot, and real-terminal guidance |
| This checkout's `tui_gateway/AGENTS.md` | Upstream Ink process model contradicts this fork's stated UI choice |

## Findings and decisions

The root guide preserves detailed Hermes rules. Copying the global guide
would duplicate general policy and hide project-specific invariants. The
change adds concise local rules and links the lifecycle's single owner.

TOD-DL's index gives each topic an owner. Its open-work register distinguishes
implemented code from missing operational evidence. The new structure keeps
that separation. Status remains in the owning spec instead of being copied
into the index, where status can drift.

The sampled older Hermes specs define requirement IDs and dependencies.
They also estimate test counts and prescribe helper or source structure.
A test count does not prove acceptance. The new template maps requirements to
observable criteria, verification methods, environments, and revision-bound
evidence. Source-text scans cannot replace behavioral acceptance under this
checkout's root testing rules. Historical proposals for such scans remain
reference material and are not adopted.

Review approval, implementation progress, and acceptance results answer
separate questions. The workflow records each independently and preserves
explicit implementation authorization. Changed contracts invalidate affected
evidence; editorial corrections preserve approval.

The older Textual audit index orders MOD before ASS in its dependency section,
but places ASS before MOD in its single-developer order. The migration does
not adopt either schedule. Each adopted contract must resolve prerequisites
before implementation. Historical indexing needs dependency review.

The user's 2026-10-05 correction makes Textual primary. Current Ink presence
cannot override that instruction. Root and backend guides now state that
boundary. The Textual skill remains useful for behavioral and test design.
Its old module paths require verification before implementation. The checked
`hermes_cli/main_tui_launch.py` launches Node;
`cli_tui_runtime_mixin.py` uses `prompt_toolkit`. Their names do not establish
Textual source availability. No historical spec is declared implemented or
approved in this checkout by this comparison.

The root guide also contained a destructive reset recipe before squash merge.
The revised rule requires an isolated comparison and permission for destructive
resets or history rewrites, consistent with the global git safety rule.

## Additional source supplied by the user

The user also supplied
`~/Untitled Folder/hermes-agent/hermes_cli/main_tui_launch.py`.
That checkout reports revision `99721dca80`. The inspected launcher builds
Node arguments in `_make_tui_argv()` and references `hermes-ink`. The source
check does not establish a Textual entry point. This result does not change
the user's explicit Textual requirement.

## Verification scope

Documentation verification checks local links, template and workflow fields,
Textual policy, and whitespace. Python and UI suites are skipped because no
production code or tests change. No Textual runtime, terminal, remote service,
or operator acceptance is claimed. No review loop was requested or run.

The workflow change does not copy specifications from other checkouts,
restore Textual source, delete Ink, change dependencies, or edit global
instructions and external skills. Those changes require their own scope.
