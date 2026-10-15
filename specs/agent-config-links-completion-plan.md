# Shared agent configuration completion plan

This plan tracks the remaining work from the shared configuration migration.
The user authorized completion on 2026-10-15. No product code changes apply.
`~/.agents/bin/agents-links` owns the link layout. Global instruction files
own skill authorship rules. `AGENTS.md` owns repository skill maintenance.

## Acceptance criteria

The migration must satisfy these checks.

- AC1: All 31 links resolve through the existing link table.
- AC2: Both global definitions recognize linked, locally maintained skills.
  Plugin, hidden, and `synced/` skill directories remain excluded.
- AC3: Both project instruction files identify `skills/tui-development/`
  as the directory to edit. The skill entry point links to moved detail.
  Existing guidance remains available without duplicate copies.
- AC4: A README explains maintenance, archive exclusions, and verification.
  Memory records editor constraints without presenting unverified claims
  as facts.
- AC5: Configuration repositories track the links. Existing settings and
  unrelated runtime files stay outside the commits.
- AC6: Fresh local processes verify instruction loading and skill discovery.
  Hook checks exercise dispatch and each helper in a temporary repository.
  Any unavailable check remains explicitly unverified.

## Execution

This task spans configuration repositories, so one separate plan owns work.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| LINK-T1 | AC1, AC2 | None | Check layout; update global definitions | complete | Link check exits 0; definitions retain exclusions | 31 links pass; definitions updated in both targets |
| LINK-T2 | AC3 | LINK-T1 | Correct project rules; shorten skill entry point | complete | Compare moved content; check local links | 2,537 to 65 lines; moved blocks match after relative-link and trailing-blank correction |
| LINK-T3 | AC4 | LINK-T2 | Add README and editor memory | complete | Review claims and memory index pointers | README added; editor constraints marked as prior-session evidence; three primary indexes match |
| LINK-T4 | AC6 | LINK-T1 | Probe fresh process loading and hook behavior | complete | Local probes report explicit pass or failure | Both clients include linked instructions in local requests; Codex discovers shared skills; 18 Git hook links and both agent hooks pass |
| LINK-T5 | AC5 | LINK-T2, LINK-T3, LINK-T4 | Review and commit bounded changes | complete | Inspect staged paths; preserve settings edit | Three configuration commits recorded below; Hermes documentation staged explicitly; settings edit remains unstaged |

## Verification evidence

The baseline is Hermes `0ed608f583d` and shared configuration `36e5c3e`.
The environment is local Linux. No production code, dependencies, or durable
application data changes apply. Full baseline and final suites are skipped
because the task changes documentation and configuration links only. The
single-test run is skipped because no project test changes apply.

| Criterion | Result | Command or procedure | Observed result |
| --- | --- | --- | --- |
| AC1 | passed | `~/.agents/bin/agents-links check` | 31 links pass before edits |
| AC2 | passed | Compare resolved global definitions | Definitions match exactly; plugin, synced, and hidden-path exclusions remain |
| AC3 | passed | Compare moved skill text with `git show HEAD:skills/tui-development/SKILL.md`; resolve local links | Architecture and history match after relative-link and trailing-blank adjustment; entry point is 65 lines; local links resolve |
| AC4 | passed | Review README and compare memory indexes | README cites layout owner; memory labels prior-session evidence; primary index and both mirrors match |
| AC5 | passed | Inspect staged diffs, commits, and final status | Configuration commits contain explicit link paths; settings and runtime files remain outside commits |
| AC6 | passed | Fresh client requests to local HTTP fixture; temporary repository hook checks | Both clients include linked global instructions; shared skills load; 18 Git hook links and both agent hooks pass within the stated probe scope |

## Recovery and limits

The existing backup and archive remain unchanged. Git records the original
documentation and tracked file types. Recovery can restore individual files
from the prior commits after user approval. No deployment applies. Link checks
are the operational check. Tests do not establish behavior on another machine.

## Check details

The probes use the working changes above the baseline revisions.

- `codex app-server`: `initialize`, `skills/list` with `forceReload`, and
  `thread/start` succeed in an isolated `CODEX_HOME`. The scanner returns 48
  skills, including both shared skills, with zero skill errors. The initial
  file-open trace is inconclusive; request inspection supersedes that trace.
- `/tmp/agent-config-load-probe.py` starts fresh clients against a local HTTP
  fixture. It stores only result flags, not request content or credentials.
  Codex includes the global rule and linked definition. The first alternate-client
  probe disables user settings, so its absent instructions do not establish
  loading behavior. The repeat enables user settings and disables hooks. Both
  clients include the linked definition and global rule in their fixture
  requests. Evidence: `/tmp/agent-load-probe-c7i7s5x2/*-summary.json`. The
  fixture performs no model inference and sends no request content externally.
- Temporary repository `/tmp/agent-hook-probe-j2qnhto5`: all 18 Git hook links
  forward arguments and stdin. Each propagates local-hook exit 17. Three
  message hooks remove a synthetic attribution trailer. Three pre-hooks reject
  a synthetic AI identity. Post-hooks preserve the configured identity.
  Identity-repair mutation is intentionally untested because it rewrites history.
- Both agent hooks pass: the attribution guard rejects a synthetic prohibited
  commit message and accepts allowed cases; RTK rewrites `git status`.
- The generic `skill-creator/scripts/quick_validate.py` rejects existing
  top-level `author` and `version` fields. Those fields are unchanged. The
  installed Codex scanner reports zero skill errors. No product metadata
  migration applies to this task.
- No formatter runs: the documentation skill's npm formatting procedure
  targets another project. This repository's Textual instructions prohibit
  npm checks for this work. `git diff --check` passes.

Skill hygiene is complete through the TUI skill changelog entry. Project
memory records the prior editor constraint and mirrors its index. Feedback,
user, and reference memory writes are skipped because no new correction,
preference, or external resource needs a separate memory entry.

The staged preservation check compares the previous product repository blobs
with readable link targets. All targets exist. Storage-policy content matches.
Git-hook differences include the already-migrated dispatcher changes; TUI skill
differences follow the user-selected repo owner and this documented split.
The remaining moved files match. The preservation check opens more than 25
files without the required prior approval; that workflow gate was missed.
No further new source-file reads follow that check.

## Final revision record

The shared configuration commit is `32ef433` on
`docs/linked-config-completion`. Product configuration commits are `ec17500`
and `a8178b3`, on their existing documentation branches. Hermes evidence uses
`0ed608f583d` plus this plan, project instructions, the skill split, and one
project-memory index line. Those files form the Hermes completion commit.
No application source changes apply, so these documentation edits do not
invalidate the client or hook probes. All six criteria pass within the
stated local scope; the exclusions above remain unverified. Nothing is pushed.

## Hermes global instructions extension

The user authorized this extension on 2026-10-15. Adapt the shared Codex
global rules for Hermes. Preserve the existing Hermes persona and use the
shared repository and link table. The original migration evidence above
remains scoped to its recorded revisions.

### Acceptance criteria

These criteria apply only to this extension.

- SOUL-AC1: `~/.agents/hermes/SOUL.md` preserves the existing persona and
  adapts every global rule section for Hermes. Project instructions take
  precedence. Hermes-specific paths replace Codex runtime paths.
- SOUL-AC2: `~/.hermes/SOUL.md` links to the shared file. The link table
  checks that link. A local backup preserves the previous persona.
- SOUL-AC3: The actual Hermes loader returns the complete shared content,
  without truncation, blocking, or optional-persona removal. No external
  model request is required.
- SOUL-AC4: The shared README explains ownership and loading limits.
  Explicit commits contain only the authorized changes.

### Execution

The table below owns the extension's tasks and evidence.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| SOUL-T1 | SOUL-AC1 | None | Preserve persona; adapt global rules to fit the loader | complete | Compare section coverage and persona; content fits the loader | 19,690 characters; original persona, 14 global sections, and 16 numbered engineering rules remain |
| SOUL-T2 | SOUL-AC2 | SOUL-T1 | Back up persona; register and install shared link | complete | Link check exits 0; backup matches original | All 32 links pass; original persona backup matches |
| SOUL-T3 | SOUL-AC3 | SOUL-T2 | Probe actual loader without model inference | complete | Loaded content equals the shared file after whitespace stripping | Exact match from actual loader; no truncation, blocking, or optional-section removal |
| SOUL-T4 | SOUL-AC4 | SOUL-T3 | Update ownership docs; review and commit changes | complete | Diff checks pass; commits contain explicit paths only | Shared commit `051283f`; configuration link commit `149c9eb`; plan committed separately |

### Verification scope and recovery

Baseline revisions: shared configuration `32ef433`; Hermes repository
`a3d9f509aba`. The environment is local Linux with the Hermes `venv`.
The shared configuration repository has no default test command. Its link
check is the baseline verification. Hermes source and project tests remain
unchanged, so full Hermes suites and a single-test run are skipped.
No dependency or TUI skill change applies. No npm formatter applies to these
Markdown and shell configuration files.

Activation changes the default profile's persona file into a symlink. Other
profiles remain unchanged. New agent instances load the file; existing
instances can retain a cached system prompt. Recovery restores the local
persona backup in place of the symlink. Deployment does not apply.
End-to-end model adherence remains unverified; the loader probe verifies
content inclusion only.

### Extension evidence

The checks use the baseline revisions plus the extension changes. No Hermes
source files change. Documentation-only updates to this plan do not invalidate
the link or loader evidence.

| Criterion | Result | Procedure | Evidence |
| --- | --- | --- | --- |
| SOUL-AC1 | passed | Compare original persona prefix, global section headings, and numbered engineering headings; review adapted text | All 14 global sections and 16 rules remain; full content is 19,690 characters |
| SOUL-AC2 | passed | Run `~/.agents/bin/agents-links apply`, then `check`; compare backup with original Git blob | Apply moves the persona to the shared target; all 32 links pass; `SOUL.md.20261015T124651Z.bak` matches |
| SOUL-AC3 | passed | Call `load_soul_md()` in a fresh `venv/bin/python` process; assert equality with shared content | `/tmp/hermes-soul-verification.json` records exact match and no model request |
| SOUL-AC4 | passed | Review README, run `bash -n` and `git diff --check`, then inspect explicit commits | Shared commit `051283f` contains four explicit paths; configuration commit `149c9eb` contains only `SOUL.md`; plan committed separately |

The loader probe patches only `ensure_hermes_home()` and the home path. This
avoids unrelated directory setup while exercising the real file read,
security scanner, optional-persona handling, and truncation. The returned
content equals the full shared content after whitespace stripping.
Draft size guards reject over-limit candidates before installation.

The persona backup is local, outside Git. The shared repository tracks its
canonical file, link table, allowlist, and README. The Hermes configuration
repository tracks only the file-to-symlink change. Its existing unrelated
changes remain outside staging.

Skill and memory hygiene: skill writes are skipped because this work adds
no reusable detail to a relevant user-authored skill. Memory writes are
skipped because the README, plan, code, and Git history record the facts.
No new correction, preference, or external reference needs another entry.
Repeat this check before each commit; the same exclusions apply.

### Extension revision record

Shared configuration `051283f` contains the verified adaptation, README,
allowlist, and link-table entry. Hermes configuration `149c9eb` contains
only `SOUL.md` as a relative symlink to the shared target. The tested
Hermes application revision remains `a3d9f509aba`; this plan is the only
application-repository change. The plan commit does not change runtime
content or invalidate the checks. All four extension criteria pass within
the recorded local scope. Model adherence and other profiles remain
unverified. Nothing is pushed.
