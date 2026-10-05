# Expanded source comparison

The newly found folders contain Textual source and local edits. The active
Hermes source matches the supplied `another copy`. Runtime compatibility,
installed Textual versions, and acceptance remain unverified. No source is
restored, executed, or changed during this comparison.

## Scope and evidence

Snapshot time: `2026-10-05T20:16:54Z`.

The scan hashes 33,322 source and dependency-manifest files across 11 source
roots. The [focused CSV](textual-source-comparison-2026-10-05.csv) records
Textual modules, Textual tests, and selected integration and dependency files.
The CSV includes original copies and the current checkout as references.
Hash comparisons use exact relative paths and raw bytes. An absent path can
reflect a moved module; it does not establish missing behavior.

Git repositories supply tracked and non-ignored untracked candidates. Plain
source folders supply matching files through a filesystem scan. Included
extensions cover Python, TypeScript, JavaScript, CSS, Textual CSS, shell,
PowerShell, Rust, Go, and C. The scan includes dependency manifests and skin
YAML files. It excludes symlinks, nested worktrees from their parent scans,
dependency environments, caches, user-state directories, and generated Ink
output. Discovered Hermes worktrees receive separate source labels.
Third-party helper repositories are outside this Hermes-source comparison.

The earlier [archive inventory](spec-source-inventory-2026-10-05.md) covers
only the two supplied copies and the checkout. The broader filename scan
also finds specs under the active home, `~/prog/hermes-agent/`,
`~/hermes-agent/`, and `~/llm/hermes/`. The `prog` checkout has 22 candidate
documents; 20 have hashes absent from the earlier archive inventory. Its
September modification times do not establish newer contracts. Its tracked
`docs/specs/` commit is dated April 27, 2026. Those contracts remain references.

## Source locations

Resolve CSV source labels against these roots. Git commit times use UTC.

| Label | Root | Git revision | Commit time | Source files |
| --- | --- | --- | --- | --- |
| `checkout` | `~/OnlyFakes/hermes-agent` | `d079800367488d278631a62f37c2cf218dad553a` | `2026-10-05T20:13:14Z` | 12480 |
| `copy` | `~/.hermes (copy)/hermes-agent` | `76fedfa100e4e97eb3a57bd3918dafd79487dcd5` | `2026-05-08T23:30:07Z` | 2428 |
| `another-copy` | `~/.hermes (another copy)/hermes-agent` | `85d2ec3a0bb62c634467557961c6d7adcdc8ac56` | `2026-05-20T14:27:47Z` | 3313 |
| `active` | `~/.hermes/hermes-agent` | `85d2ec3a0bb62c634467557961c6d7adcdc8ac56` | `2026-05-20T14:27:47Z` | 3313 |
| `active-worktree` | `~/.hermes/hermes-agent/.claude/worktrees/sync-main-and-wiring-specs` | `a7df9d4482c0967b6b4764eda939f1e40c6a8593` | `2026-05-20T13:29:14Z` | 3304 |
| `prog` | `~/prog/hermes-agent` | `9e232aaa8a0af3b76f35a21b72c9b8d7fb9685a8` | `2026-04-27T12:05:07Z` | 1271 |
| `prog-worktree` | `~/prog/hermes-agent/.claude/worktrees/tcs-hint-row-polish` | `205787f2fc0ecb48d0e3409c96bf847ab5f86679` | `2026-04-27T11:15:56Z` | 1271 |
| `home` | `~/hermes-agent` | `42ad1d06457a17a8bc563ce061311d82397dac34` | `2026-05-09T20:52:26Z` | 2699 |
| `home-worktree` | `~/hermes-agent/.claude/worktrees/tcs-hint-row-polish` | `205787f2fc0ecb48d0e3409c96bf847ab5f86679` | `2026-04-27T11:15:56Z` | 1271 |
| `managed` | `~/.hermes/installs/707db99680c8993c/environments/ffdf9a637c6c4ae0b976984dfdc9decc/workspace` | `unversioned` | Unverified | 1971 |
| `llm` | `~/llm/hermes` | `unversioned` | Unverified | 1 |

## Changed and added source

These counts compare each candidate against `another-copy` at revision
`85d2ec3a0bb62c634467557961c6d7adcdc8ac56`. A changed file has the same
relative path and different bytes. An added file has no matching reference
path. Neither classification establishes that the candidate is preferable.

| Candidate | Identical | Changed | Added | Reference files absent in candidate |
| --- | --- | --- | --- | --- |
| `active` | 3313 | 0 | 0 | 0 |
| `active-worktree` | 3231 | 69 | 4 | 13 |
| `prog` | 316 | 872 | 83 | 2125 |
| `prog-worktree` | 316 | 872 | 83 | 2125 |
| `home` | 1630 | 1005 | 64 | 678 |
| `home-worktree` | 316 | 872 | 83 | 2125 |
| `managed` | 10 | 474 | 1487 | 2829 |
| `llm` | 0 | 0 | 1 | 3313 |

The active `~/.hermes/hermes-agent/` has the same Git revision and all 3,313
scanned source hashes as `another-copy`. No additional source update is found
in that active checkout within the scan's scope.

The active worktree has 69 changed files and four added files. Nine existing
Textual module or test paths have different contents. Its HEAD is an ancestor
of the active HEAD. The worktree is an earlier committed candidate, not a
newer revision inferred from copy times.

The `prog` checkout has one uncommitted source change:
`hermes_cli/tui/session_widgets.py` comments out the session-add button.
The comparison preserves the local edit and makes no claim about its intent
or correctness. The `prog` and home hint-row worktrees have identical scanned
source hashes. Their ancestry relative to the active HEAD is unverified
because the active repository does not contain the required commit objects.

The home checkout HEAD is an ancestor of the active HEAD. Its working tree
has 12 unmerged source or test paths and two staged test changes. Confirmed
conflict markers appear in `tool_blocks/_header.py` and
`tool_panel/_completion.py`. These working files are conflicted candidates;
they cannot establish a tested source revision. The local files remain intact.

The managed source workspace has 1,971 scanned files. Every scanned file
matches the current checkout at its relative path. The managed workspace
contains no `hermes_cli/tui/` or `tests/tui/` files. The `llm` folder contains
one scanned script and no Textual source. Neither location supplies missing
Textual modules within this scan's scope.

## Textual version and compatibility gaps

The active, `prog`, and home checkouts contain `HermesApp(App)` under
`hermes_cli/tui/app.py`. Their source imports Textual. This establishes source
availability, not successful execution.

The skill at `~/.hermes/skills/tui-development/SKILL.md` describes Textual 8.x.
The active checkout declares `textual==1.0.0` in `pyproject.toml`. The `prog`
and home checkouts declare `textual>=1.0.0,<9`. These declarations do not
establish the installed framework version. Verify the actual environment
before using version-specific skill guidance or selecting restoration code.

The current checkout has no scanned Textual source or tests. Source adoption
must reconcile the historical modules with the current entry points and
contracts. The newest dated source is useful provenance; date order alone
does not establish compatibility or authorize restoration.

## Verification and skipped checks

Verification checks the focused CSV against the full source snapshot, current
candidate hashes and sizes, unique paths, UTC timestamps, source labels,
comparison classifications, Markdown links, and Git whitespace rules.
Git ancestry checks establish the active worktree and home HEAD relationships.
Uncommitted edits and conflict markers are recorded without modifying them.

Code suites, runtime imports, mounted-widget checks, and real-terminal
acceptance are skipped because this task inventories source without changing
production code. The comparison does not approve or implement contracts.
No review loop runs. Dependency files remain unchanged. Skill and memory
updates are skipped because no qualifying user-authored skill was found and
this report records the source facts.
