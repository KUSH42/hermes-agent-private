# Codex fork — Repository setup Spec

**Status:** APPROVED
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
3. Create the private D1 destination without an initial commit. Before any
   push, disable Actions and read back the setting using CXF-R5. Create
   branch `main` at the tag, then commit the workflow removals required by
   CXF-R5 before pushing `main`. Add the destination as `origin`; push only
   the prepared branch. Push no upstream branches or tags. Keep Actions
   disabled until CXF-R5 completes its checks.
4. Keep upstream `LICENSE` and `NOTICE` unchanged (Apache-2.0 section 4).

### Acceptance criteria

- **CXF-R1-AC1:** Precondition: D1 and D2 are decided. Action:
  `git -C <repo> log --format=%H -1 main` and
  `git -C <repo> rev-parse <D2 tag>^{commit}`. Result: the first `main`
  commit is the tag commit or a descendant whose only additions are files
  from CXF-R2 to CXF-R6 and the workflow removals required by CXF-R5.
  Failure: an unrelated change or ancestry that excludes the tag. Verification:
  `git log --first-parent main`, recorded in "Verification evidence".
- **CXF-R1-AC2:** Action: `git -C <repo> remote -v` and
  `gh repo view <D1> --json visibility,isFork`. Result: `upstream` points to
  `openai/codex`; `origin` points to D1; visibility matches D1;
  `isFork` is `false`. Failure: a mismatch.
- **CXF-R1-AC3:** Action: `git diff <D2 tag> main -- LICENSE NOTICE`.
  Result: empty output.
- **CXF-R1-AC4:** Before the first push, record the repository Actions
  setting through the GitHub API. Result: Actions disabled. After the push,
  inspect the remote `main` tree and list workflow runs using CXF-R5-AC1.
  Result: no inherited workflow definition or run. Failure: an enabled
  setting, an inherited definition, or any inherited run. Keep Actions
  disabled on failure.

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
| Inherited workflow removal | CXF-R5 is the sole exception that removes upstream-owned workflow files. List each removed path in the change table, with CXF-R5 as owner and workflow-file removal as the affected scope. Keep originals in upstream git history; add no archive copy. Repeat after every sync. |
| Modification notices | Each modified upstream file carries a prominent notice that the fork changed it; preserve upstream attribution and notices. The change table supplements these notices (D7). |
| Sync method | Per D3: the user explicitly authorizes a sync branch and tag merge. Merge with `--no-ff`, compare the candidate against the incoming tag, apply CXF-R5 before any candidate push, run CXF-R7 checks plus affected CXF-B tests, then promote with the user's push authorization. Record the incoming tag as current base in the candidate. No rebase of `main`. |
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
| These three CXF specs | `specs/` | Per D8: move the editable copies and leave pointers here. Keep the historical eval plan and evidence in Hermes; create a fork evaluation plan linking to them. Rewrite cross-repository links as described below. |

Before migration, record the Hermes repository URL and full source commit
in the new fork evaluation plan. Rewrite links to retained Hermes files
as immutable URLs at that commit, including the index and backend links
to the historical evaluation plan. Preserve section anchors. Links between
transferred files remain relative; the Hermes pointers name the new owner.

### Acceptance criteria

- **CXF-R4-AC1:** Action:
  `rg -n -i 'pytest|textual|run_tests.sh|Pilot|HANDOVER' docs/spec-template.md docs/concept-template.md docs/spec-workflow.md`.
  Result: no match. Failure: any match.
- **CXF-R4-AC2:** Check every link in all transferred documents and specs,
  the new fork evaluation plan, and the Hermes pointers. Resolve relative
  file targets in the destination checkout and verify section anchors.
  Fetch each rewritten historical URL with authenticated access when
  required; verify the file and anchor at the recorded Hermes commit.
  Result: every link resolves to its named owner. A broken or inaccessible
  target fails this criterion; record the URL without credentials.

### Tests (0)

Procedure checks only.

---

## CXF-R5 — CI limited to the fork

### Problem

Upstream has 28 workflow files (`*.yml`) in `.github/workflows/` at `rust-v0.164.0`,
including release, signing, SDK publication, CLA, and issue-bot workflows
that need OpenAI secrets or act on OpenAI infrastructure. Per-workflow
disabling depends on registration. The fork must prevent inherited
workflow execution before registration can occur.

### Fix

GitHub requires workflow definitions in `.github/workflows/` with `.yml`
or `.yaml` extensions ([workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax)).
Use file removal to prevent inherited registration. Repository disablement
adds a second gate; it does not replace the tree check.

1. Before the first push, disable repository Actions with
   `gh api --method PUT repos/<D1>/actions/permissions -F enabled=false`.
   Read back with `gh api repos/<D1>/actions/permissions --jq .enabled`;
   require `false`. A failed request or readback stops the push. These
   endpoints require repository administration permission
   ([Actions permissions API](https://docs.github.com/en/rest/actions/permissions#set-github-actions-permissions-for-a-repository)).
2. Before pushing any branch, remove every inherited `.yml` and `.yaml`
   file from `.github/workflows/` in the local candidate. Record each
   removal under CXF-R2's exception. Inspect the committed candidate with
   `git ls-tree -r --name-only <candidate> -- .github/workflows`.
   Initially require no workflow definitions; after step 3, allow only
   `.github/workflows/fork-ci.yml`. Never push an intermediate sync commit,
   upstream branch, or tag whose tree contains inherited definitions.
3. Add `.github/workflows/fork-ci.yml`, named `fork-ci`, in a later setup
   commit. On pull requests and pushes to `main`, run `just fmt-check`,
   `just clippy`, and `cargo test -p` for each selected crate, plus
   `fork-boundary` in `eval/` (CXF-R2-AC1). Select crates using the
   comparison rules below. The boundary check also rejects every other workflow definition, including new
   upstream files after a sync. Pin actions per CXF-R3.
4. With Actions still disabled, push the prepared branch. Read its remote
   ref with `gh api repos/<D1>/git/ref/heads/<branch>`; require the expected
   full candidate commit ID. Check that commit's tree with
   `gh api 'repos/<D1>/git/trees/<candidate-commit>?recursive=1'`; require
   `truncated=false` and only the allowed workflow definition. Check each
   pushed candidate branch and final `main` before enabling Actions once.
   Use the step 1 PUT command with `enabled=true`; require `true` on
   readback. Allow `fork-ci` to register on the next prepared push. No
   per-workflow registration or disable operation precedes enablement.
5. For each later upstream sync, disable Actions and verify `false` before
   the first remote update. Repeat steps 2 and 4 for the candidate branches
   and final `main`, keeping Actions disabled through all remote checks.
   Restore Actions once after all checks pass. Inspect runs with
   `gh api --paginate 'repos/<D1>/actions/runs?per_page=100'`; any inherited
   run fails acceptance, even if cancelled. On failure, leave Actions
   disabled and record the offending ref and run ID. Do not merge or push
   further candidates until the tree checks pass.

The CI comparison and crate selection use these deterministic rules:

- For a pull request, fetch its base and head commit IDs from the event;
  compare the head against their merge base. For a push to `main`, compare
  the event's `before` and `after` commits. Fetch enough history to resolve
  both; an unavailable commit fails the check.
- For a push with `github.run_number == 1` or an all-zero `before`, use
  D2 as the comparison base and select every workspace crate. For the
  first pull-request run, keep its merge-base comparison but select every
  crate. Record comparison commits and selected packages.
- Read workspace member directories and package names from
  `cargo metadata --locked --no-deps --format-version 1` in `codex-rs/`.
  For each changed path, select the package with the deepest containing
  member directory. Include both paths for renames and the old path for
  deletions. If any changed path is outside all member directories,
  select every workspace package. Thus workspace manifests, lockfiles,
  shared configuration, and CI changes select every package. Run selected
  packages once each, in package-name order, with one test worker and the
  resource controls from CXF-R3. Record an empty selection explicitly.

### Acceptance criteria

- **CXF-R5-AC1:** Record the setting readbacks, local candidate tree,
  remote tree, and paginated runs from the procedure above. Result: no
  inherited workflow definition in a pushed ref's tree and no inherited
  run. After the first prepared push with Actions enabled,
  `gh workflow list --all --repo <D1>` lists only active `fork-ci`, and
  its run succeeds. Repeat after a sync candidate that introduces a new
  inherited workflow; remove that file before pushing. Failure leaves
  Actions disabled. GitHub execution remains unverified until these checks
  run on D1; the documentation establishes the procedure, not execution.
- **CXF-R5-AC2:** Open a pull request that changes an upstream-owned file
  without a change-table row. Result: `fork-boundary` fails and names the
  file. Add the row; the job passes. Check workflow rejection locally by
  adding a synthetic `.github/workflows/upstream-check.yaml` fixture to a
  temporary candidate tree; require rejection naming that path. Never
  push this fixture. Removing it restores a passing local boundary check.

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
- **CXF-R6-AC6:** Set `EVAL_CODEX_DIRECT=1` and supply the exact fork
  config pointing to the local server. Run `smoke.sh codex` on the
  unmodified baseline. Verify config preservation, no relay process, the
  selected executable, and a connection to the configured server. Record
  the smoke result and any server rejection; PASS is not required before
  CXF-R7. A URL mismatch must fail before launch. Repeat AC1 without the
  npm Codex binary installed. Direct-server PASS belongs to CXF-B2-AC2
  after the backend fixes; this criterion verifies harness wiring only.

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
| CXF-R1-T1 | CXF-R1-AC1 to AC4 | D1, D2 | Create the repository and remotes; remove inherited workflows before the first push. | pending | Commands in the criteria; expected results there. | D1 and D2 decided; explicit implementation and push authorization still required. |
| CXF-R2-T1 | CXF-R2-AC1 | CXF-R1-T1, D3, D7 | Write `FORK.md`. | pending | Procedure in CXF-R2-AC1. | D3 and D7 decided; implementation not started. |
| CXF-R3-T1 | CXF-R3-AC1, AC2, AC3 | CXF-R1-T1 | Write the instruction files. | pending | Commands in the criteria. | Not run. |
| CXF-R4-T1 | CXF-R4-AC1, AC2 | CXF-R3-T1, D4, D8 | Write the templates and workflow docs; transfer vision ownership and CXF specs. | pending | Commands in the criteria plus D4 content and owner-link checks. | D4 and D8 decided; not run. |
| CXF-R5-T1 | CXF-R5-AC1, AC2 | CXF-R2-T1 | Apply the workflow tree gate; add `fork-ci.yml`. | pending | Commands in the criteria. | Not run. |
| CXF-R7-T0 | CXF-R7-AC1 | CXF-R1-T1 | Build the unmodified D2 binary for harness wiring. | pending | Build and version check in CXF-R7-AC1. | Run before CXF-R6 verification; this task starts no server. |
| CXF-R6-T1 | CXF-R6-AC1 to AC6 | CXF-R1-T1, CXF-R7-T0, D5 | Transfer and verify the harness and test configurations. | pending | Commands in the criteria. | D5 decided; not run. |
| CXF-R7-T1 | CXF-R7-AC2 | CXF-R6-T1, CXF-R7-T0 | Record the baseline using the verified harness and D2 binary. | pending | Commands in the criteria. | Needs the pod; the user starts it. |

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
No product decisions remain open. CXF-R5 specifies workflow removal before
any push; GitHub settings and execution checks remain unverified acceptance
work. Public naming clearance remains a publication gate (D7).

---

## Change control

Follow the template rules in `docs/spec-template.md` "Change control".
