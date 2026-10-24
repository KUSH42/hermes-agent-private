# Codex fork — Repository setup Spec

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-24
**Branch base:** `main` of the new repository (D1); this draft lives on hermes-agent `dev`
**Source revision:** hermes-agent `42068ba82d7`; upstream `rust-v0.164.0` (`6aaac694803`)
**Concept owners:** none; the index recommends `docs/fork-boundary-concept.md`
**Addresses:** [Codex fork index](2026-10-24-codex-fork-index.md), decisions D1–D8
**Test file:** none; each criterion is a command or procedure check
**Estimated tests:** 0

---

## Summary

Create a separate repository that starts from an upstream Codex release tag
and carries this project's working rules: agent instruction files, spec and
concept templates, the spec workflow, CI limited to the fork's needs, and the
benchmark harness. Record baseline evidence for the unmodified fork, so that
later changes (CXF-B) have a measured starting point.

## Scope and owners

In scope: repository creation, upstream tracking, the fork boundary rules,
the files in the adaptation table (CXF-R3, CXF-R4), CI, the harness
transfer, and a baseline build and benchmark.

Excluded: Codex code changes (CXF-B), Hermes feature ports (index D6),
publication, and changes to hermes-agent other than the verified harness
transfer (D5), approved product-vision transfer (D4), and spec pointers (D8).

Owners cited, not copied: the working rules belong to `~/.agents/policy/`
(rendered by `~/.agents/bin/agents-policy`); the spec lifecycle belongs to
`AGENTS.md` "Specs" in each repository; the product direction belongs to
`docs/product-vision.md` (index D4).

---

## CXF-R1 — Create the repository from a release tag

### Problem

No repository exists for the fork. A GitHub fork of the public
`openai/codex` repository cannot be private (index D1).

### Fix

1. Clone `https://github.com/openai/codex.git` at the D2 tag into the D1 path.
2. Rename the remote `origin` to `upstream`, and set its fetch refspec to
   release tags only: `+refs/tags/rust-v*:refs/tags/rust-v*`.
3. Create the private D1 destination with GitHub Actions disabled before
   any push. Read back that setting. Create branch `main` at the tag, add
   the destination as `origin`, and push `main`. Push no upstream tags.
   Keep Actions disabled until CXF-R5 completes its workflow checks.
4. Keep upstream `LICENSE` and `NOTICE` unchanged (Apache-2.0 section 4).

### Acceptance criteria

- **CXF-R1-AC1:** Precondition: D1 and D2 are decided. Action:
  `git -C <repo> log --format=%H -1 main` and
  `git -C <repo> rev-parse <D2 tag>^{commit}`. Result: the first `main`
  commit is the tag commit or a descendant whose only additions are files
  from CXF-R2 to CXF-R6. Failure: any other parent. Verification:
  `git log --first-parent main`, recorded in "Verification evidence".
- **CXF-R1-AC2:** Action: `git -C <repo> remote -v` and
  `gh repo view <D1> --json visibility,isFork`. Result: `upstream` points to
  `openai/codex`; `origin` points to D1; visibility matches D1;
  `isFork` is `false`. Failure: a mismatch.
- **CXF-R1-AC3:** Action: `git diff <D2 tag> main -- LICENSE NOTICE`.
  Result: empty output.
- **CXF-R1-AC4:** Before the first push, record the repository Actions
  setting through the GitHub API. Result: Actions disabled. After the push,
  list workflow runs. Result: no inherited workflow ran. Failure: an
  enabled setting or any inherited run. Keep Actions disabled on failure.

### Tests (0)

Procedure checks only; the criteria name the commands.

---

## CXF-R2 — Fork boundary and upstream sync rules

### Problem

Upstream released 6 tags between 2026-10-01 and 2026-10-23 and accepts no
external pull requests (`docs/contributing.md` at `rust-v0.164.0`). Without
written rules, fork changes spread through upstream files, and each sync
costs more.

### Fix

Write `FORK.md` at the repository root. It owns these rules until a
fork-boundary concept is approved:

| Rule | Content |
| --- | --- |
| Fork-owned paths | `FORK.md`, `AGENTS.md`, `CLAUDE.md`, `.claude/`, `docs/fork-*`, `docs/spec-*`, `docs/concept-template.md`, `docs/README-fork.md`, `docs/product-vision.md`, `specs/`, `eval/`, `.github/workflows/fork-*.yml`, and new crates under `codex-rs/fork-*/`. |
| Upstream-owned paths | Every other path. A change to one is allowed only for a CXF spec issue, and needs a row in the change table below. |
| Current upstream base | `FORK.md` owns the current base tag and full commit ID. Initially D2; after each verified sync, the incoming tag. D2 remains the historical starting revision. |
| Change table | One row per changed upstream file: path, owning spec issue ID, affected symbol or config key, and one-line reason. Compare the fork candidate against the current base commit. |
| Modification notices | Each modified upstream file carries a prominent notice that the fork changed it; preserve upstream attribution and notices. The change table supplements these notices (D7). |
| Sync method | Per D3: the user explicitly authorizes a sync branch and tag merge. Merge with `--no-ff`, compare the candidate against the incoming tag, run CXF-R5 and CXF-R7 checks plus affected CXF-B tests, then promote with the user's push authorization. Record the incoming tag as current base in the candidate. No rebase of `main`. |
| Sync trigger | The user starts a sync. A sync does not start automatically. |
| Conflict rule | For a conflict in a table-listed symbol or config key, preserve the named spec requirement and verify its tests. For other conflicts, use upstream. If both requirements cannot hold, stop and record the conflict for the user; do not silently drop either requirement. |

The existing upstream file `codex-rs/tui/src/bottom_pane/AGENTS.md` stays
upstream-owned and unchanged.

### Behavior table

| Change | Condition | Expected |
| --- | --- | --- |
| Edit a fork-owned path | Any | No change-table row needed. |
| Edit an upstream-owned path | Linked to a CXF issue | Add a change-table row in the same commit. |
| Edit an upstream-owned path | No CXF issue | Rejected in review. |
| Sync to a new tag | Change table and diff disagree | Stop; fix the table before merging. |

### Acceptance criteria

- **CXF-R2-AC1:** Action: compare
  `git diff --name-only <current base commit> <candidate>` with the fork-owned path list and
  the change table in `FORK.md`. Result: each changed path is fork-owned or
  has exactly one row. Failure: one unlisted path. Verification: a
  procedure recorded in "Verification evidence"; CXF-R5 later automates it.
  On initial setup, the base is D2. On a sync, use the incoming tag and
  verify that the base recorded in the candidate resolves to that commit.
  Inspect each modified upstream file for the D7 notice; a missing notice
  fails this criterion.

### Tests (0)

CXF-R5 adds the automated check `fork-boundary`.

---

## CXF-R3 — Agent instruction files

### Problem

Codex at `rust-v0.164.0` has no root `AGENTS.md`. The new repository needs
the same precedence, language, git, spec, and data rules as this project,
with Python and Textual rules replaced by Rust rules.

### Fix

Create the files in this table. "Copy" means the text is unchanged except
for paths. Sources are hermes-agent at `42068ba82d7`.

| Source | Destination | Adaptation |
| --- | --- | --- |
| `CLAUDE.md` (mirror of `~/.claude/CLAUDE.md`) | `CLAUDE.md` | Re-copy from the owner on the creation day; keep the mirror header comment and its one intended difference (subagent exception). |
| `AGENTS.md` "Project memory" | `AGENTS.md` "Project memory" | Name the new memory paths: `~/.claude/projects/<encoded repo path>/memory/` and `~/.codex/memories/<repo name>-project-memory.md`. No repo-local mirror until the user asks. |
| `AGENTS.md` "Commit and PR language" | same section | Copy. |
| `AGENTS.md` "Product direction" | same section | Point to the D4 owner. |
| `AGENTS.md` "Skills" | same section | Keep the Snyk Agent Scan rule. Drop the `tui-development` rules (Textual). |
| `AGENTS.md` "Agents / subagents" | same section | Copy. |
| `AGENTS.md` "Specs", "Spec structure and concepts", "Quality bar" | same sections | Copy; paths point to the new `docs/` and `specs/`. Keep the mirror comment that names `~/.codex/AGENTS.md`. |
| `AGENTS.md` "Testing workflow" | same section | Keep the resource-limit bullet. Replace the pytest and TUI bullets: run `cargo test -p <crate>` for each changed crate (from `codex-rs/`); `just test` (nextest, all crates) only with the user's approval because of build cost; single test with `cargo test -p <crate> <test_name>`. |
| `AGENTS.md` "Native tools" | same section | Keep the first paragraph; drop the hermes-agent facts. |
| `AGENTS.md` "Runpod idle shutdown" | same section | State that the fork has no turn beacon and no approved idle-shutdown integration (D6). Do not recommend the Hermes watcher for this fork: `/slots` alone cannot detect a live agent turn between model requests. |
| `AGENTS.md` "Concept docs" | same section | An empty owner table. |
| `AGENTS.md` "Code quality" | same section | Rust rules: a `Result` is propagated with `?`, handled, or logged with `tracing::error!` or `tracing::warn!` including the error; `let _ =` on a `Result` needs a comment that explains why the drop is correct; upstream workspace lints (`expect_used = "deny"` in `codex-rs/Cargo.toml`) stay unchanged; run `just fmt` and `just clippy` before commit. |
| `AGENTS.md` "Dependency Pinning Policy" | same section | Cargo form: exact `=x.y.z` versions for fork-added crates, `Cargo.lock` committed, GitHub Actions pinned by commit SHA plus a version comment. Upstream dependencies keep upstream's ranges; report the difference (working rule 13). |
| `.claude/CLAUDE.md` | `.claude/CLAUDE.md` | Keep only the error-handling rule in Rust form and a pointer to the "Testing workflow" section. Drop the Textual test map, the tool-block rules, and the UX freeze. |
| `.claude/agents/spec-reviewer.md`, `.claude/agents/spec-reviewer-opus-high.md` | same paths | Copy; neither file names hermes-agent, the TUI, or pytest. |
| Hermes-only sections ("Scope: gateway support", "Background terminal processes", "Tool call system" and its subsections, and everything from "Project Structure" on) | none | Not copied. |

### Acceptance criteria

- **CXF-R3-AC1:** Action:
  `rg -n -i 'hermes|textual|pytest|tui_gateway|scripts/run_tests.sh' AGENTS.md CLAUDE.md .claude/`.
  Result: matches only in the "Runpod idle shutdown" script paths and the
  Hermes skill-path lines of the `CLAUDE.md` mirror. Failure: any other match.
- **CXF-R3-AC2:** Action: `diff` the `CLAUDE.md` body (after its first
  line) against `~/.claude/CLAUDE.md`. Result: only the subagent exception
  differs. Failure: any other difference.
- **CXF-R3-AC3:** Action: start a Claude Code session in the new repository
  and ask which test command applies to a change in `codex-rs/core`.
  Result: the answer names `cargo test -p codex-core`. Verification:
  transcript excerpt in "Verification evidence".

### Tests (0)

Procedure checks only.

---

## CXF-R4 — Spec and concept templates and the spec workflow

### Problem

The new repository needs the same spec lifecycle and templates. The
hermes-agent templates name pytest, Textual, and `scripts/run_tests.sh`.

### Fix

| Source | Destination | Adaptation |
| --- | --- | --- |
| `docs/spec-template.md` | `docs/spec-template.md` | Header field `Test file`: `codex-rs/<crate>/src/<module>_tests.rs` (upstream's sibling `*_tests.rs` convention, for example `model-provider-info/src/model_provider_info_tests.rs`). Verification: `cargo test -p <crate>` instead of `scripts/run_tests.sh`. Replace the Pilot and Textual paragraphs with: a TUI criterion that depends on terminal output needs a real PTY check (tmux), else it stays unverified. Replace "Test file layout" with a Rust `#[cfg(test)] mod tests` example. |
| `docs/concept-template.md` | `docs/concept-template.md` | Copy; anchors to `AGENTS.md#code-quality` and `AGENTS.md#spec-structure-and-concepts` stay valid because CXF-R3 keeps those section names. |
| `docs/spec-workflow.md` | `docs/spec-workflow.md` | Drop the links to `.handoff/HANDOVER.md` and `specs/tool-placement-completion-plan.md`. |
| `docs/spec-catalog.md` | `docs/spec-catalog.md` | New, with the same columns and no rows except the moved CXF specs. |
| `docs/README.md` | `docs/README-fork.md` | New reading order: `FORK.md`, `AGENTS.md`, `docs/spec-workflow.md`, the catalog. Upstream already owns `docs/`, so the fork uses a fork-owned file name. |
| `docs/product-vision.md` | `docs/product-vision.md` | Apply D4: Codex is the base; Rift stays the working name; preserve the self-hosted focus and permissive open-source TUI and local harness. After verification, replace the Hermes copy with a pointer to the new owner. |
| These three CXF specs | `specs/` | Per D8: move the editable copies and leave pointers here. Keep the historical eval plan and evidence in Hermes; create a fork evaluation plan linking to them. |

### Acceptance criteria

- **CXF-R4-AC1:** Action:
  `rg -n -i 'pytest|textual|run_tests.sh|Pilot|HANDOVER' docs/spec-template.md docs/concept-template.md docs/spec-workflow.md`.
  Result: no match. Failure: any match.
- **CXF-R4-AC2:** Action: check every relative link in the four `docs/`
  files with `rg -o '\]\(([^)#]+)' -r '$1'`, then test that each target
  exists. Result: every target exists.

### Tests (0)

Procedure checks only.

---

## CXF-R5 — CI limited to the fork

### Problem

Upstream has 28 workflow files (`*.yml`) in `.github/workflows/` at `rust-v0.164.0`,
including release, signing, SDK publication, CLA, and issue-bot workflows
that need OpenAI secrets or act on OpenAI infrastructure. Editing them
breaks the fork boundary (CXF-R2).

### Fix

1. Disable every upstream workflow on `origin` with `gh workflow disable`,
   without changing the files. Keep repository Actions disabled from R1
   while recording the per-workflow disabled state. If GitHub requires
   Actions enabled to register workflows, stop and resolve that sequence
   before enabling Actions; do not expose active inherited workflows.
2. Add `.github/workflows/fork-ci.yml`. On pull requests and pushes to
   `main`, it runs `just fmt-check`, `just clippy`, and `cargo test -p` for
   each crate changed against the merge base, plus the `fork-boundary`
   check (CXF-R2-AC1 as a script in `eval/` or `scripts/fork/`).
3. Pin each action by commit SHA with a version comment (CXF-R3 pinning rule).
4. Before enabling repository Actions, verify every inherited workflow is
   disabled. Enable only `fork-ci.yml`; read back workflow states. At each
   upstream sync, repeat this gate for newly introduced workflows before
   pushing the candidate to a remote with Actions enabled.

### Acceptance criteria

- **CXF-R5-AC1:** Action: `gh workflow list --all --repo <D1>`. Result:
  only `fork-ci` is active.
  Record the Actions setting and the workflow states before enabling it;
  inspect workflow runs afterwards. Any inherited run fails the check.
- **CXF-R5-AC2:** Action: open a pull request that changes an
  upstream-owned file without a change-table row. Result: the
  `fork-boundary` job fails and names the file. Then add the row; the job
  passes.

### Tests (0)

The `fork-boundary` script is checked by CXF-R5-AC2.

---

## CXF-R6 — Benchmark harness transfer

### Problem

`scripts/agent-cli-eval/` in hermes-agent owns the tasks, metrics, and
relay that produced the decision. It runs Codex only from
`node_modules/.bin/codex` (`run.sh` line 104), so it cannot run a fork
build.

### Fix

1. Copy `scripts/agent-cli-eval/` to `eval/` in the new repository (D5),
   with `package.json` and `package-lock.json` for the three npm agents.
   Verify all comparison agents in the destination before deleting the
   old harness in a separate Hermes commit that cites the new location.
   Keep a location pointer and the historical evidence in Hermes.
2. Add `EVAL_CODEX_BIN` to `run.sh`: when set, `run.sh` runs that binary
   instead of `$bin/codex`. Document it in the usage text, which `run.sh`
   owns.
3. Keep the historical eval plan in Hermes (D8). Link it from the fork
   evaluation plan. Add `EVAL_HERMES_BIN`, an explicit executable path for
   the retained Hermes comparison; remove the old directory-depth lookup.
   Validate a selected binary before starting proxies. Codex overrides
   must work without an installed npm Codex binary.
4. Add `EVAL_CODEX_CONFIG`, a path to a complete test config. When set,
   copy it verbatim into the isolated Codex home instead of generating a
   config; fail before launch if unreadable. Keep generated defaults when
   unset. Record the effective config without credentials or personal data.
5. Add `EVAL_CODEX_DIRECT=1` for Codex acceptance runs: start no relay or
   compatibility proxy. The config's provider URL must equal
   `EVAL_BASE_URL`; reject a mismatch before launch. With a supplied
   config, the caller sets that URL; otherwise generate it from the URL.
   Keep the existing relay route by default for comparison measurements.
   Direct runs prove server compatibility; relay runs own request and
   token logging. Do not claim direct token logs exist.

### Behavior table

| `EVAL_CODEX_BIN` | Agent `codex` runs |
| --- | --- |
| unset | `eval/node_modules/.bin/codex` (pinned 0.162.1, upstream npm build) |
| path to an executable | that file |
| path that is not executable | `run.sh` exits 1 with `EVAL_CODEX_BIN is not executable: <path>` |

### Acceptance criteria

- **CXF-R6-AC1:** Action: `EVAL_CODEX_BIN=<fork build> ./smoke.sh codex`
  against the local server (wiring check only, per the eval plan). Result:
  `PASS`, and the usage log shows requests. Failure: `FAIL` or no requests.
- **CXF-R6-AC2:** Action: `EVAL_CODEX_BIN=/nonexistent ./run.sh codex exec x`.
  Result: exit 1 with the message from the behavior table.
- **CXF-R6-AC3:** Action: `git -C hermes-agent ls-files scripts/agent-cli-eval`.
  Result: empty, and the deleting commit names the new location.
- **CXF-R6-AC4:** Run `smoke.sh` for each retained comparison agent from
  `eval/`; set `EVAL_HERMES_BIN` to the Hermes checkout's executable.
  Result: all four report PASS and the invoked paths match the selected
  builds. Only after this check and AC1 passes, remove the old harness.
- **CXF-R6-AC5:** Supply a config with the B1/B2 flags enabled, then one
  with all B3 settings absent, then one with analytics explicitly enabled.
  Verify each effective config before launching. Result: each supplied
  config is preserved; generated defaults remain unchanged when unset.
  An unreadable config fails before any proxy or agent starts.
- **CXF-R6-AC6:** Set `EVAL_CODEX_DIRECT=1` and the fork config pointing
  to the local server. Run `smoke.sh codex`. Result: PASS, no relay process,
  and the agent connects to the configured server. A URL mismatch fails
  before launch. Repeat AC1 without the npm Codex binary installed.

### Tests (0)

Procedure checks only; the harness has no test suite.

---

## CXF-R7 — Baseline build and evidence

### Problem

ACE-6 and ACE-7 measured the npm build of 0.162.1. CXF-B needs a baseline
for the fork's own build at the D2 tag before any code change.

### Fix

1. Before building, check CPU, RAM, and swap, and build with low priority
   and limited jobs (CXF-R3 "Testing workflow").
2. Build: `cd codex-rs && cargo build --release -p codex-cli`; the binary
   is `codex-rs/target/release/codex` (`[[bin]] name = "codex"` in
   `codex-rs/cli/Cargo.toml`).
3. On the Runpod endpoint (read `~/.agents/skills/runpod-storage-policy/SKILL.md`
   before starting the pod), run `smoke.sh codex` and
   `bench.sh codex` with `EVAL_CODEX_BIN` set, `EVAL_ROUNDS=3`, all 8 tasks.
4. Record the results, server build, and model in `eval/` evidence, and
   reproduce the two known defects that CXF-B fixes (CXF-B1-T1, CXF-B2-T1).

### Acceptance criteria

- **CXF-R7-AC1:** Action: the build command above. Result: exit 0 and
  `target/release/codex --version` prints the D2 version.
- **CXF-R7-AC2:** Action: the bench run above. Result: `results.jsonl` has
  24 lines and `meta.json` names the server build and the fork revision.
  The pass count is recorded as observed; the baseline has no pass
  threshold.

### Tests (0)

Procedure checks only.

---

## Implementation order

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| CXF-R1-T1 | CXF-R1-AC1 to AC4 | D1, D2 | Create the repository and remotes with Actions disabled. | pending | Commands in the criteria; expected results there. | D1 and D2 decided; explicit implementation and push authorization still required. |
| CXF-R2-T1 | CXF-R2-AC1 | CXF-R1-T1, D3, D7 | Write `FORK.md`. | pending | Procedure in CXF-R2-AC1. | D3 and D7 decided; implementation not started. |
| CXF-R3-T1 | CXF-R3-AC1, AC2, AC3 | CXF-R1-T1 | Write the instruction files. | pending | Commands in the criteria. | Not run. |
| CXF-R4-T1 | CXF-R4-AC1, AC2 | CXF-R3-T1, D4, D8 | Write the templates and workflow docs; transfer vision ownership and CXF specs. | pending | Commands in the criteria plus D4 content and owner-link checks. | D4 and D8 decided; not run. |
| CXF-R5-T1 | CXF-R5-AC1, AC2 | CXF-R2-T1 | Disable upstream workflows; add `fork-ci.yml`. | pending | Commands in the criteria. | Not run. |
| CXF-R6-T1 | CXF-R6-AC1 to AC6 | CXF-R1-T1, D5 | Transfer and verify the harness and test configurations. | pending | Commands in the criteria. | D5 decided; not run. |
| CXF-R7-T1 | CXF-R7-AC1, AC2 | CXF-R6-T1 | Build and record the baseline. | pending | Commands in the criteria. | Needs the pod; the user starts it. |

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| CXF-R1-AC1 to CXF-R7-AC2 | unverified | Not run | Not recorded | See each criterion. | No evidence yet. | Run after the tasks. |

## Rollout and recovery

Creating the remote repository and pushing to it publishes code to the
host chosen in D1. Deleting the harness from hermes-agent (CXF-R6) is
reversible through git history. Recovery for a wrong repository setting:
change visibility or delete the repository with the user's approval; the
local clone keeps all commits.

## Open decisions

D1–D8 are recorded in the [index](2026-10-24-codex-fork-index.md#decisions).
R5 still needs a verified GitHub procedure that keeps inherited workflows
disabled during initial registration and later syncs. Approval waits for
that procedure; stating a gate alone does not prove GitHub supports it.

---

## Change control

Follow the template rules in `docs/spec-template.md` "Change control".
