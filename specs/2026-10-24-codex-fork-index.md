# Codex fork — index

**Status:** APPROVED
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
| [CXF-R: repository setup](2026-10-24-codex-fork-repo-setup-spec.md) | New repository, upstream tracking and sync rules, agent instruction files, spec and concept templates, CI, benchmark harness transfer, baseline evidence | D1–D8 |
| [CXF-B: self-hosted backend compatibility](2026-10-24-codex-fork-backend-spec.md) | Leading developer messages, namespace tools, network defaults | CXF-R1, CXF-R6, CXF-R7 |

## Implementation order

1. Resolve the open decisions below. Approval of the child specs waits for them.
2. CXF-R1 to CXF-R5: create the repository and its working files.
3. CXF-R7-T0: build the unmodified fork. Then CXF-R6 verifies the moved
   harness; CXF-R7-T1 records baseline evidence on the Runpod endpoint.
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
| Runpod idle shutdown beacon (`agent/turn_beacon.py`) | none | No port in this milestone; a later shutdown design must account for live agent turns |

## Decisions

Unresolved decisions block approval of the affected child specs. The
recommendation is advice until the user accepts it. Decisions below record
the user's answers on 2026-10-24; they authorize no implementation.

| ID | Decision | Recommendation |
| --- | --- | --- |
| D1 | DECIDED: private GitHub repository `KUSH42/rift`, separate from the public fork network. | Use a separate local checkout; no repository is created by this review. |
| D2 | DECIDED: pin `rust-v0.164.0` at `6aaac694803004a63c6f393d153c96d22521a6b9`. ACE evidence used `rust-v0.162.1`. | Record a new baseline under CXF-R7; changing this tag requires new source checks. |
| D3 | DECIDED: small patches and manual release-tag merges. | Keep explicit provider flags and a change list. The user starts each sync; check the merge before promotion; preserve merge history and do not rebase. |
| D4 | DECIDED: Codex becomes the product base; Rift stays the working name. Preserve the self-hosted focus and permissive open-source TUI and local harness. | Transfer the vision's ownership to the new repository during setup; leave a pointer here. This review records approval, not the migration. |
| D5 | DECIDED: transfer the harness to the new repository's `eval/` after successful verification there. | Copy and verify the fork binary and comparison agents first; remove the old harness in a separate Hermes commit. Preserve historical evidence and a pointer. |
| D6 | DECIDED: no Hermes ports in the backend milestone. | Assess Codex behavior after the baseline before proposing feature-port specs. Keep gateways excluded. No slots-only idle watcher is approved. |
| D7 | DECIDED: Apache-2.0, retained upstream license and attribution, per-file modification notices, and independent Rift branding before publication. Public naming clearance remains open. | Keep `LICENSE` and `NOTICE`, add prominent change notices inside modified upstream files, and maintain `FORK.md`. Resolve public naming before publication. |
| D8 | DECIDED: move the three CXF specs to the new repository; keep the historical eval plan and evidence here. | Keep one editable CXF copy and pointers here. Start a fork evaluation plan that links to the historical evidence. |

D7 follows [Apache-2.0 sections 4 and 6](https://www.apache.org/licenses/LICENSE-2.0).
A central change list does not replace notices in modified files. Public
naming clearance is a publication gate, not an approval of the name.

The repository task dependencies cite D4 as well as D1–D3 and D5–D8. D6
sets the current milestone's scope; later feature choices do not block the
repository baseline. The crate-name table proves no behavior parity.

The user also decided on 2026-10-24 to disable Codex's built-in hosted
search by default, with Exa or Firecrawl selected explicitly. CXF-B3 owns
that change. CXF-B2-AC3 retains the task pass-count gate, records tokens
separately, and leaves a token budget for work after the baseline.

## Review pass 1 — 2026-10-24

A fresh reviewer checked the three specs once and returned 7 HIGH and
2 MEDIUM findings. No review loop ran. The reviewed lengths were 109,
359, and 282 lines (750 total); revision `a6afdd70d1f` owns those locations.
After fixes: index 152, repository 413, backend 314 lines (879 total).
No finding was rejected.

| Finding | Severity | Disposition and owner |
| --- | --- | --- |
| Review-1: harness replaces acceptance configs | HIGH | Addressed in CXF-R6-AC5 and the backend setup; exact config injection preserves flags and absent defaults. |
| Review-2: no check proves operation without a relay | HIGH | Addressed in CXF-R6-AC6 and CXF-B2-AC2; direct mode must start no relay. |
| Review-3: tracing includes relay connections | HIGH | Addressed in CXF-B3-AC1; direct tracing checks recorded server and resolver destinations. |
| Review-4: sync checks use the initial upstream base | HIGH | Addressed in CXF-R2; `FORK.md` owns the advancing base and sync checks use the incoming tag. |
| Review-5: conflict rule needs missing table data | HIGH | Addressed in CXF-R2; rows identify symbols or config keys and their owning requirements. |
| Review-6: first push precedes workflow suppression | HIGH | Addressed in CXF-R1-AC4, CXF-R2, and CXF-R5: remove inherited definitions before any push, verify repository disablement and remote trees, and repeat on sync. GitHub execution remains unverified. |
| Review-7: D6 timing conflicts with approval order | HIGH | Resolved by D6: no ports in this milestone; later feature selection follows the baseline. |
| Review-8: transferred Hermes executable path breaks | MEDIUM | Addressed in CXF-R6-AC4 with an explicit executable and all-agent smoke checks before deletion. |
| Review-9: token ceiling lacks a measurement definition | MEDIUM | Resolved by user decision in CXF-B2-AC3: retain pass counts, record tokens and requests, and set a budget later. |

The primary review also corrected D7's missing per-file notices and removed
the unapproved slots-only idle-watcher recommendation. The fork-boundary
concept remains a recommendation; no concept is created or changed.

Verification uses `git diff --check` and relative-link checks in this Hermes
checkout on `dev`. Builds, tests, benchmarks, source behavior at 0.164.0,
and GitHub settings checks are not run. Review-6's procedure is revised
in pass 2. Acceptance remains unverified for both children.

## Review pass 2 — 2026-10-24

A fresh reviewer checked all three specs after the CI procedure fix.
The pass returned 1 HIGH, 3 MEDIUM, and 0 LOW findings. Reviewed lengths:
index 151, repository 450, backend 314 lines (915 total). No finding was
rejected. This is one additional review; no review loop ran.

| Finding | Severity | Disposition and owner |
| --- | --- | --- |
| Review-2-1: direct PASS blocks the baseline needed for backend fixes | HIGH | Addressed in CXF-R6-AC6 and the backend setup: CXF-R7-T0 builds before harness checks; wiring accepts a recorded baseline rejection; CXF-B2-AC2 owns direct PASS after fixes. |
| Review-2-2: sync checks inspect main instead of the candidate | MEDIUM | Addressed in CXF-R5 steps 4–5: verify each remote ref and exact commit tree while disabled; enable once after all checks. |
| Review-2-3: CI comparison and crate selection lack rules | MEDIUM | Addressed in CXF-R5: explicit event commits, first-run handling, metadata-based package selection, and all-workspace fallback for shared paths. |
| Review-2-4: migration leaves historical links broken | MEDIUM | Addressed in CXF-R4: immutable Hermes links and file-and-anchor checks for all transferred documents, plans, specs, and pointers. |

The reviewer accepted the inherited-workflow removal gate. GitHub's
workflow syntax and permissions API document the required file location
and repository switch; CXF-R5 cites those sources. The revised procedure
requires no inherited workflow registration before enablement.

At the end of pass 2, all four findings had edits awaiting fresh review.
The specs remained DRAFT. Implementation and acceptance fields were unchanged.
Final lengths: index 178, repository 489, backend 316 lines (983 total).
Verification in this checkout covers relative file links and whitespace.
Code tests, builds, benchmarks, GitHub execution, and public naming checks
are not run. Skill and memory changes are skipped under spec-only scope.

## Review pass 3 — 2026-10-24

The user requested a review loop after pass 2. This continuation allows at
most five additional passes; pass 3 uses one. A fresh reviewer without the
prior conversation checked the three specs and shared contracts at
`973cc71d425`: index 178, repository 489, backend 316 lines (983 total).

Result: 0 HIGH, 0 MEDIUM, and 0 LOW findings. No findings were rejected.
The loop stops at zero findings. All three specs are APPROVED;
implementation remains not started and acceptance remains unverified.
Approval authorizes no implementation or push.

Verification uses relative-file-link checks and `git diff --check` in the
Hermes checkout on `dev`. All seven relative file links resolve and
whitespace checks pass. The status and review-record edits change no
behavior requirements. Code tests, builds, benchmarks, GitHub settings and
execution checks, runtime behavior, and public naming clearance are not
verified by this loop. Each child's evidence table retains its unverified
acceptance criteria. Skill and memory edits are skipped under spec-only
scope; unrelated catalog changes remain outside this review.

Final lengths: index 201, repository 489, backend 316 lines (1006 total).

## Out of scope

Hermes code changes; gateway support; publication and the demand test in
`docs/product-vision.md`; a chat-completions wire API (see CXF-B "Scope").

## Change control

A change to the split, the owners, or the order updates this index and the
affected child spec in the same commit.
