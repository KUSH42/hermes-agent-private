# Codex fork — index

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-24
**Branch base:** `dev` (this repository, until CXF-R1 creates the new repository)
**Source revision:** hermes-agent `42068ba82d7`; upstream `openai/codex` tag `rust-v0.164.0` (`6aaac694803004a63c6f393d153c96d22521a6b9`)
**Concept owners:** none; see "Concept recommendation"
**Addresses:** the decision under "Decision" in [the agent CLI comparison plan](2026-10-24-agent-cli-eval-plan.md#decision)

---

## Summary

The user decided on 2026-10-24 to build the high-performance agent CLI on
Codex. This index splits the work into two child specs: a new repository
with the project's working rules adapted from hermes-agent, and Codex
changes that make self-hosted model servers work without a relay. It lists
the decisions that block approval. It authorizes no implementation.

## Why the work is split

The work touches two independent subsystems with separate rollback: the
repository and its process files (CXF-R), and Rust code in the Codex
request path (CXF-B). `AGENTS.md` "Specs" requires a split above two
subsystems or for a risky phase; CXF-B changes model requests, so it needs
its own rollback.

| Child spec | Owns | Depends on |
| --- | --- | --- |
| [CXF-R: repository setup](2026-10-24-codex-fork-repo-setup-spec.md) | New repository, upstream tracking and sync rules, agent instruction files, spec and concept templates, CI, benchmark harness transfer, baseline evidence | D1, D2, D3, D5, D7, D8 |
| [CXF-B: self-hosted backend compatibility](2026-10-24-codex-fork-backend-spec.md) | Leading developer messages, namespace tools, network defaults | CXF-R1, CXF-R6, CXF-R7 |

## Implementation order

1. Resolve the open decisions below. Approval of the child specs waits for them.
2. CXF-R1 to CXF-R5: create the repository and its working files.
3. CXF-R6 and CXF-R7: move the benchmark harness, build the unmodified fork,
   and record baseline evidence on the Runpod endpoint.
4. CXF-B1 to CXF-B3, each reproduced first on the baseline binary.
5. Hermes feature ports, each in its own spec after D6.

Each child spec owns its task table. This index keeps no second task list.

## Shared contracts and owners

| Contract | Owner |
| --- | --- |
| Working rules (precedence, language, engineering, git, data) | `~/.agents/policy/` rendered by `~/.agents/bin/agents-policy` into `~/.codex/AGENTS.md` and `~/.claude/CLAUDE.md` |
| Fork boundary: which paths the fork owns, how upstream changes enter | CXF-R2, until a concept is approved (see below) |
| Provider capability flags added by the fork | CXF-B |
| Product direction | `docs/product-vision.md` in this repository; see D4 |
| Benchmark tasks, metrics, and comparison evidence | `scripts/agent-cli-eval/` and the eval plan here, until CXF-R6 moves them |

## Concept recommendation

Recommend a concept document `docs/fork-boundary-concept.md` in the new
repository. Every later change must follow the fork boundary rules, so they
apply beyond this change: fork-owned paths, the record of changed upstream
files, the sync procedure, and conflict rules. CXF-R2 holds these rules
until the user authorizes the concept. No concept is created by these specs.

## Hermes features: port decision (D6)

Mapping from the Hermes section in `AGENTS.md` to a Codex crate. The Codex
column comes from crate names in `codex-rs/` at `rust-v0.164.0`; behavior
parity is not checked.

| Hermes feature | Codex crate with a similar name | Decision needed |
| --- | --- | --- |
| Skills (`AGENTS.md` "Skills") | `skills` | Keep Codex skills, or port Hermes skill format |
| Memory providers and project memory | `memories` | Keep, port, or drop |
| Delegation (`delegate_task`) | `agent-roles`, `thread-manager-sample` | Keep Codex sub-agents (CXF-B2) or port |
| Cron jobs | none found | Port or drop |
| Kanban work queue | `message-board` | Port or drop |
| Curator (skill lifecycle) | none found | Port or drop |
| Plugins | `plugin`, `core-plugins` | Keep Codex plugins or port |
| Skins and themes | none found in crate names | Port or drop |
| Profiles (multi-instance) | `codex-home` (`CODEX_HOME`) | Keep or port |
| Messaging gateways | none | Out of scope since 2026-10-11 (`AGENTS.md` "Scope: gateway support") |
| Native tools (`docs/native-tools-concept.md`) | `file-search` | Port the concept or drop |
| Runpod idle shutdown beacon (`agent/turn_beacon.py`) | none | Port the beacon or rely on llama.cpp `/slots` only |

## Open decisions

Each decision blocks approval of the child spec named in the table above.
The recommendation is advice, not a decision.

| ID | Decision | Recommendation |
| --- | --- | --- |
| D1 | Repository name, host, owner, and visibility. A GitHub fork of a public repository cannot be private. | A new private GitHub repository under the configured account, not a GitHub fork. Name: the product name from D4. |
| D2 | Upstream base tag. ACE evidence used `rust-v0.162.1`; `rust-v0.164.0` is the newest tag on 2026-10-24. | The newest `rust-v*` release tag on the creation day, with new baseline evidence (CXF-R7). |
| D3 | Fork depth and sync method. Upstream released 6 tags between 2026-10-01 and 2026-10-23 and accepts no external pull requests (`docs/contributing.md`), so every fix stays in the fork. | Narrow fork: changes behind provider capability flags or fork-owned crates; merge upstream release tags into `main`, no rebase. |
| D4 | Product direction. `docs/product-vision.md` names Rift as a Hermes fork; it changes only with user approval. | Update the vision to name the Codex fork as the base, then move it to the new repository. |
| D5 | Benchmark harness ownership. | Move `scripts/agent-cli-eval/` to the new repository; delete it here in the same change; git history keeps the ACE evidence. |
| D6 | Hermes features to port (table above). | Decide after CXF-R7; port none before the backend works. |
| D7 | Apache-2.0 section 4 notices for modified upstream files, and use of the "Codex" and "OpenAI" names (section 6 grants no trademark rights). This needs the user's legal judgment. | Keep `LICENSE` and `NOTICE`; list every changed upstream file in `FORK.md` (CXF-R2); rename the binary and product under D4 before publication. |
| D8 | Where these specs live after CXF-R1. | Move them to the new repository's `specs/`; leave a one-line pointer here. |

## Out of scope

Hermes code changes; gateway support; publication and the demand test in
`docs/product-vision.md`; a chat-completions wire API (see CXF-B "Scope").

## Change control

A change to the split, the owners, or the order updates this index and the
affected child spec in the same commit.
